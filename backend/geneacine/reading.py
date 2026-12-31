"""What a search may read of the tree, as JSON for the `geneacine` command.

Its reader is a distant AI. Of what the user marked confidential, it gets a number and a
relationship at most. Their names can hide in a text about somebody else, and their
dates in a fact that they shared: both are masked too. A text that says "her son" and
nothing else cannot be recognised.

Those who may be alive are told to the searches, and an AI reads their documents, but
nothing else leaves of them: `Mask` hides them too unless `mask_for_searches` makes it.
"""

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from datetime import date as Day
from functools import cached_property, partial
from itertools import islice, product

from . import dates
from .ancestry import BIRTHS, DEATHS, read_people, short
from .documents import document_title
from .living import LIFE, living_and_conflicts
from .person import linked_to, owners_of, read_person, told_kin
from .spelling import LETTERS, bare, readings
from .subjects import people_of_records, plain
from .undo import Fact, Refusal, refusals, refused_spots

# What a lot writes instead of a name that is not told.
NAMELESS = "masqué"
MASKED = "[masqué : pas pour les recherches]"
# After the name of the session, in what waits: the user is asked, the search is not
# told.
UNTOLD = " (à part)"
# No useful note is longer, and a trapped one could be.
LONGEST_TEXT = 10_000
SHOWN = 50
FAR = 1000
LINES = 500
# How far apart a given name and a surname are still those of one person.
WINDOW = 5
# Shorter, a first name stuck to a surname is in the middle of many words.
STUCK = 6
# What a search calls the facts, when it reads and when it writes.
FACTS = {
    "naissance": "Birth",
    "bapteme": "Baptism",
    "deces": "Death",
    "inhumation": "Burial",
    "mariage": "Marriage",
    "bans": "Marriage Banns",
    "contrat_mariage": "Marriage Contract",
    "divorce": "Divorce",
    "metier": "Occupation",
    "residence": "Residence",
    "recensement": "Census",
    "service_militaire": "Military Service",
    "testament": "Will",
    "succession": "Probate",
    "emigration": "Emigration",
    "immigration": "Immigration",
    "naturalisation": "Naturalization",
}
WORDS = {kind: word for word, kind in FACTS.items()}
ROLES = {"father": "pere", "mother": "mere", "child": "enfant"}
# How somebody can write a name so that it is not a word any more: cut at the end of a
# line or by a tag, spaced out, or stuck to what is beside it.
TAG = re.compile(r"</?[A-Za-z][^<>]{0,200}>")
HYPHENATED = re.compile(r"[-\xad\u2010\u2011\xac][^\S\n]*\n\s*")
SPACED = re.compile(r"(?<!\S)(?:[^\W\d_] ){3,}[^\W\d_](?!\w)")
PIECE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_A-Za-z]+|\d+")
WORD = re.compile(r"[^\W_]+")


def words(*texts: str | None) -> list[str]:
    """Without accents nor capitals."""
    said = plain(" ".join(filter(None, texts))).translate(LETTERS)
    return re.findall(r"[^\W_]+", said)


def near(one: str, other: str) -> bool:
    """The same word, but for a letter wrong, missing, added or swapped with the next.

    Short words and numbers have too many neighbours. As in search.ts.
    """
    if one == other:
        return True
    if min(len(one), len(other)) < 4 or not one.isalpha():
        return False
    letters = enumerate(zip(one, other, strict=False))
    at = next((i for i, (a, b) in letters if a != b), min(len(one), len(other)))
    a, b = one[at:], other[at:]
    swapped = a[:2] == b[1::-1] and a[2:] == b[2:]
    return a[1:] == b[1:] or a == b[1:] or a[1:] == b or swapped


def _spellings(name: str) -> tuple[frozenset[str], ...]:
    """The words of a first name, and the same ones without what is between them."""
    said = words(name)
    return tuple({frozenset(said), frozenset({"".join(said)})}) if said else ()


def _same(one: Refusal) -> tuple:
    """What a batch said, whoever it said it of."""
    return one.batch, one.fact.what, one.fact.detail, one.fact.value


class Mask:
    """Who, and what, is not to be told: what is confidential, and the living unless it
    `tells_living`."""

    def __init__(self, tree: sqlite3.Connection, *, tells_living: bool = False):
        self.tree = tree
        self.tells_living = tells_living
        self.known = read_people(tree)
        self.marked = self._private("person") | {
            key
            for (key,) in tree.execute(
                "SELECT record_id FROM change WHERE record = 'person'"
                " AND after IS NULL AND before ->> 'private'"
                " AND record_id NOT IN (SELECT id FROM person)"
            )
        }
        self.alive, self.conflicts = living_and_conflicts(tree)
        self.people = self.marked
        if not tells_living:
            self.people = self.marked | self.alive | self._gone()
        self.private = {
            table: self._private(table)
            for table in (
                "event",
                "family",
                "place",
                "source",
                "citation",
                "note",
                "media",
                "repository",
            )
        }
        # A confidential couple says who the parents of somebody are.
        self.apart, couples = set(), "SELECT id FROM family WHERE private"
        # One that the user took off is still not to be told.
        gone = (
            "SELECT record_id AS id, before FROM change WHERE record = 'family'"
            " AND after IS NULL AND before ->> 'private'"
            " AND record_id NOT IN (SELECT id FROM family)"
        )
        for row in tree.execute(
            f"SELECT person, NULL FROM child WHERE family IN ({couples})"  # noqa: S608
            " UNION ALL SELECT father, mother FROM family WHERE private"
            f" UNION ALL SELECT before ->> 'father', before ->> 'mother' FROM ({gone})"
            " UNION ALL SELECT before ->> 'person', NULL FROM change"
            " WHERE record = 'child' AND before ->> 'family'"
            f" IN ({couples} UNION SELECT id FROM ({gone}))"
        ):
            self.apart |= {*row} - {None}
        self.private["event"] |= {
            row[0]
            for row in tree.execute(
                f"SELECT event FROM participant WHERE family IN ({couples})"  # noqa: S608
            )
        }
        self.masked_events = set(self.private["event"]) | {
            row[0]
            for row in tree.execute(
                "SELECT DISTINCT participant.event FROM participant"
                " LEFT JOIN family ON family.id = participant.family"
                " WHERE participant.person IN (SELECT value FROM json_each(?1))"
                " OR family.father IN (SELECT value FROM json_each(?1))"
                " OR family.mother IN (SELECT value FROM json_each(?1))",
                (json.dumps(list(self.people)),),
            )
        }
        for (key,) in tree.execute(
            "SELECT person FROM participant JOIN event ON event.id = participant.event"
            " WHERE person IS NOT NULL AND role = 'Primary'"
            " AND event.type IN (SELECT value FROM json_each(?1))"
            " AND event.id IN (SELECT value FROM json_each(?2))",
            (json.dumps([*BIRTHS, *DEATHS]), json.dumps(list(self.masked_events))),
        ):
            # They come from facts that may be this one.
            self.known[key]["years"] = ""
        self._year = Day.today().year - LIFE
        self._kin: dict[str, set[str]] = {}
        self._read_names()

    def _gone(self) -> set[str]:
        """Those whom the user took off, when no death was left of them the last time:
        nobody can say any more that they are not alive, and a text can still name
        them. An event that is still there counts as it is now."""
        gone = dict(
            self.tree.execute(
                "SELECT record_id, batch FROM change WHERE id IN"
                " (SELECT MAX(id) FROM change WHERE record = 'person'"
                "  AND after IS NULL GROUP BY record_id)"
                " AND record_id NOT IN (SELECT id FROM person)"
            )
        )
        if not gone:
            return set()
        ends = "(SELECT value FROM json_each(?))"
        return gone.keys() - {
            key
            for key, batch in self.tree.execute(
                "SELECT part.before ->> 'person', part.batch"  # noqa: S608
                " FROM change AS part"
                " LEFT JOIN event ON event.id = part.before ->> 'event'"
                " LEFT JOIN change AS lost ON event.id IS NULL"
                "  AND lost.record = 'event' AND lost.after IS NULL"
                "  AND lost.batch = part.batch"
                "  AND lost.record_id = part.before ->> 'event'"
                " WHERE part.record = 'participant' AND part.after IS NULL"
                " AND part.before ->> 'role' = 'Primary'"
                f" AND (event.type IN {ends} AND event.proof <> 'candidat'"
                f"  OR lost.before ->> 'type' IN {ends}"
                "  AND lost.before ->> 'proof' <> 'candidat')",
                (json.dumps([*DEATHS]),) * 2,
            )
            if gone.get(key) == batch
        }

    def _read_names(self) -> None:
        """Those who are masked, by each word of their surnames: those that the user
        corrected too, and of the partners they took off. A text may still say them."""
        self._names: dict[str, set[frozenset]] = defaultdict(set)
        self._given: dict[str, set[frozenset]] = defaultdict(set)
        # A first name and a surname in a single word, by their first letters.
        self._stuck: dict[str, set[str]] = defaultdict(set)
        self._heard: dict[str, tuple[list[set[str]], bool]] = {}
        firsts, surnames = defaultdict(set), defaultdict(set)
        for key, given, *called, prefix, surname in self.tree.execute(
            "SELECT person, given, call, nick, prefix, surname FROM name"
            " UNION SELECT before ->> 'person', before ->> 'given', before ->> 'call',"
            " before ->> 'nick', before ->> 'prefix', before ->> 'surname' FROM change"
            " WHERE record = 'name' AND before IS NOT NULL"
        ):
            surnames[key].add((prefix, surname))
            if key in self.people:
                # "Marie-Claude" is one name, "Marie Claude" may be two. Alone, only
                # the first one says who it is.
                alone = {_spellings(n) for n in (*given.split()[:1], *called)}
                self._given[key] |= {one for some in alone for one in some}
                firsts[key] |= alone | {_spellings(one) for one in given.split()}
        # Whatever the row that says it: the name of birth, or the one of a partner.
        borne = {key: {*surnames[key]} for key in firsts}
        for couple in self.tree.execute(
            "SELECT father, mother FROM family"
            " WHERE father IS NOT NULL AND mother IS NOT NULL"
            " UNION SELECT before ->> 'father', before ->> 'mother' FROM change"
            " WHERE record = 'family' AND before ->> 'father' IS NOT NULL"
            " AND before ->> 'mother' IS NOT NULL"
        ):
            for one, other in (couple, reversed(couple)):
                if one in borne:
                    borne[one] |= surnames[other]
        for key, all_surnames in borne.items():
            givens = {one for some in firsts[key] for one in some}
            for prefix, surname in all_surnames:
                said = words(surname)
                if not said:
                    continue
                stuck = {"".join(said), "".join(words(prefix, surname))}
                for word in ({w for w in said if len(w) > 2} or {*said}) | stuck:
                    self._names[word] |= givens
                for given, last in product(givens, stuck):
                    if len(given) == 1 and len(first := next(iter(given))) > 2:
                        for one in (first + last, last + first):
                            if len(one) >= STUCK:
                                self._stuck[one[:4]].add(one)
        # What can be cut in the middle.
        self._whole = {*self._names}
        for some in firsts.values():
            self._whole |= set().union(*(one for said in some for one in said))
        self._longest = max(map(len, self._whole), default=0)

    @cached_property
    def shared(self) -> dict[str, set[str]]:
        """The events that say how those of a confidential family are tied, as two of
        them are there: whose own each is."""
        there, own = defaultdict(set), defaultdict(set)
        for event, role, *people in self.tree.execute(
            "SELECT event, role, person, father, mother FROM participant"
            " LEFT JOIN family ON family.id = participant.family"
        ):
            there[event] |= self.apart & {*people}
            if role == "Primary":
                own[event] |= self.apart & {*people}
        return {event: own[event] for event, some in there.items() if len(some) > 1}

    def is_told_of(self, key: str, event: str) -> bool:
        """Read on the records of two of them, its number would tie them."""
        ties = key in self.apart and event in self.shared
        return not ties or self.shared[event] == {key}

    def hidden_from(self, key: str) -> set[str]:
        """The events that the record of somebody does not show, or not whole."""
        tying = self.shared if key in self.apart else ()
        return self.masked_events | {
            one for one in tying if not self.is_told_of(key, one)
        }

    @cached_property
    def tying(self) -> set[tuple[str, str]]:
        """The records that would be read on the pages of two of a confidential family:
        their numbers, or the same page of a register, would tie them."""
        if not self.apart:
            return set()
        pages = {("person", key): {key} for key in self.apart}
        for table, query in (
            ("name", "SELECT id, person FROM name"),
            ("event", "SELECT event, person FROM participant"),
            (
                "event",
                "WITH of_two AS (SELECT event, father, mother FROM participant"
                " JOIN family ON family.id = participant.family)"
                " SELECT event, father FROM of_two"
                " UNION SELECT event, mother FROM of_two",
            ),
        ):
            for key, person in self.tree.execute(query):
                if person in self.apart and (
                    table == "name" or self.is_told_of(person, key)
                ):
                    pages.setdefault((table, key), set()).add(person)
        # Two citations of a same page are the same record.
        said = {
            key: (source, page) if page else key
            for key, source, page in self.tree.execute(
                "SELECT id, source, page FROM citation"
            )
        }
        reach = defaultdict(set)
        for key, one in self._owned("citation", ("person", "name", "event")):
            reach[said[key]] |= pages.get(one, set())
        found = {("citation", key) for key, one in said.items() if len(reach[one]) > 1}
        pages |= {
            ("citation", key): reach[one]
            for key, one in said.items()
            if ("citation", key) not in found
        }
        for kind, owners in (
            ("note", ("person", "name", "event", "citation")),
            ("media", ("citation",)),
        ):
            reach = defaultdict(set)
            for key, one in self._owned(kind, owners):
                reach[key] |= pages.get(one, set())
            found |= {(kind, key) for key, some in reach.items() if len(some) > 1}
        return found

    def _owned(self, kind: str, owners: Iterable[str]) -> Iterator[tuple]:
        for owner in owners:
            # The names of the tables and of the columns come from the code.
            for key, one in self.tree.execute(
                f"SELECT {kind}, {owner} FROM {kind}_link"  # noqa: S608
                f" WHERE {owner} IS NOT NULL"
            ):
                yield key, (owner, one)

    def hides(self, one: Refusal) -> bool:
        """Whether what was cancelled was masked, or was the same for two of a
        confidential family."""
        if one.private or not self.people.isdisjoint(one.beside):
            return True
        return len(self._cancelled.get(_same(one), ())) > 1

    @cached_property
    def _cancelled(self) -> dict[tuple, set[str]]:
        found = defaultdict(set)
        for one in refusals(self.tree) if self.apart else ():
            if one.fact.what == "event":
                found[_same(one)] |= self.apart & {one.fact.person.id}
        return found

    def _private(self, table: str) -> set[str]:
        # The names of the tables come from the code.
        found = self.tree.execute(f"SELECT id FROM {table} WHERE private")  # noqa: S608
        return {row[0] for row in found}

    def who(self, key: str) -> dict:
        if key in self.people or key not in self.known:
            return {"numero": key, "masque": True}
        said = self.known[key]
        name = " ".join(filter(None, (said.get("given"), said.get("surname"))))
        alive = {"presume_vivant": True} if key in self.alive else {}
        return {"numero": key, "nom": name, "annees": said["years"]} | alive

    def text(
        self,
        said: str | None,
        most: int = LONGEST_TEXT,
        *,
        family: Iterable[str] = (),
        years: Collection[str] | None = None,
    ) -> str:
        """The text, unless it may speak of somebody who is masked.

        Of those of the same `family`, the first name is enough. With `years`, any
        other one that somebody alive can have known counts too, when the tree has
        somebody to hide: it can be about them without their name.
        """
        said = said or ""
        # A name must not be cut before it is recognised.
        near = said[: most + 500]
        spoken = [*map(self._hear, readings(near))]
        if "<" in near:
            spoken += [self._hear(TAG.sub("", one)) for one in readings(near)]
        for found, chunks, stuck in spoken:
            there = set().union(*found)
            if (
                stuck
                or (
                    years is not None
                    and self._is_recent(there - {*years})
                    and self._has_secrets
                )
                or any(g <= there for one in family for g in self._given.get(one, ()))
            ):
                return MASKED
            if not (named := there & self._names.keys()):
                continue
            for at, some in enumerate(found):
                for word in some & named:
                    near_it = found[max(0, at - WINDOW) : at + WINDOW + 1]
                    # An address puts anything between a first name and a surname.
                    beside = set().union(*near_it, chunks[at])
                    if any(given <= beside for given in self._names[word]):
                        return MASKED
        return said if len(said) <= most else said[:most] + "…"

    @cached_property
    def _has_secrets(self) -> bool:
        """Somebody, a couple or a fact, whose dates a text could say. What is gone
        stays as masked as it was."""
        gone = (
            "SELECT 1 FROM change WHERE record IN ('person', 'family', 'event')"
            " AND before ->> 'private' LIMIT 1"
        )
        return bool(
            self.people
            or self.private["family"]
            or self.private["event"]
            or self.tree.execute(gone).fetchone()
        )

    def names_masked(self, said: str, *people: str) -> bool:
        """Whether a text of the user, about these people, is not to leave: a name, the
        number of a record, or somebody who is not in the tree any more."""
        return self.message(said, *people, most=max(LONGEST_TEXT, len(said))) == MASKED

    @cached_property
    def _numbers(self) -> set[str]:
        return {key.casefold() for key in self.people}

    def subjects(self, *people: str | None, tied: bool = True) -> set[str]:
        """Whom a text is about. When it can say how they are `tied`, and one is in a
        confidential family, also somebody who is not in the tree: nothing is told."""
        known = {*people} - {None}
        return known | {""} if tied and known & self.apart else known

    def message(self, said: str, *people: str, most: int) -> str:
        """Check the same people when a question leaves through the journal."""
        if any(
            not self._numbers.isdisjoint(words(one, bare(one)))
            for one in readings(said)
        ):
            return MASKED
        kin = set()
        for key in people:
            if key in self.people or key not in self.known:
                return MASKED
            if key not in self._kin:
                self._kin[key] = self.relatives(key)
            kin |= self._kin[key]
        return self.text(said, most, family=kin)

    def reply(self, row: sqlite3.Row, *people: str) -> dict:
        """What the user did of a line of `waiting`. Of an answer that can say something
        of somebody who is masked, only that there is one: "in 1985" is enough, after a
        question that names them. It is checked again each time, and only to hide more:
        the user was told that an answer that is not `told` never leaves."""
        answer = row["answer"]
        found = {"regle": answer is not None or row["done_at"] is not None}
        if answer == "":
            return found | {"ne_sait_pas": True}
        if answer:
            hidden = not row["told"] or any(
                self.names_masked(said, *people) for said in (row["said"], answer)
            )
            found["reponse"] = MASKED if hidden else answer
        return found

    def _is_recent(self, there: set[str]) -> bool:
        return any(
            len(word) == 4 and word.isascii() and word.isdigit()
            for word in there
            if word >= str(self._year) and word <= "2999"
        )

    def _hear(self, said: str) -> tuple[list[set[str]], list[set[str]], bool]:
        """What each word can be, whole or in pieces, all that is said without a space
        around it, and whether one of them is a first name stuck to its surname."""
        said = bare(HYPHENATED.sub("-", said))
        said = SPACED.sub(lambda one: one[0].replace(" ", ""), said)
        found, chunks, stuck = [], [], False
        for chunk in said.split():
            if chunk not in self._heard:
                self._heard[chunk] = self._take_apart(chunk)
            can_be, are_stuck = self._heard[chunk]
            found += can_be
            chunks += [set().union(*can_be)] * len(can_be)
            stuck = stuck or are_stuck
        return found, chunks, stuck

    def _take_apart(self, chunk: str) -> tuple[list[set[str]], bool]:
        """The same for what has no space, as an address or the name of a file."""
        said = WORD.findall(chunk)
        found = [{word.casefold()} for word in said]
        stuck = any(
            word.startswith(one, at)
            for (word,) in found
            for at in range(len(word) - STUCK + 1)
            for one in self._stuck.get(word[at : at + 4], ())
        )
        pieces = [
            (at, piece.casefold())
            for at, word in enumerate(said)
            for part in PIECE.finditer(word)
            # Between two letters, as in "bpt6k2345x", a number is no year.
            if not (piece := part[0]).isdigit()
            or part.start() == 0
            or part.end() == len(word)
        ]
        if len(pieces) > 1:
            for first, (at, joined) in enumerate(pieces, 1):
                found[at].add(joined)
                for _, piece in pieces[first:]:
                    joined += piece
                    if len(joined) > self._longest:
                        break
                    # Shorter, two words with an apostrophe can make one: "l'eau".
                    if len(joined) > 3 and joined in self._whole:
                        found[at].add(joined)
        return found, stuck

    def place(self, key: str | None) -> str:
        if key is None:
            return ""
        (label,) = self.tree.execute(
            "SELECT label FROM place WHERE id = ?", (key,)
        ).fetchone()
        return MASKED if key in self.private["place"] else self.text(label, 500)

    def only_masked(self) -> set[str]:
        """The places where nothing that can be told happened: somebody lives there, or
        it may be so, as when an event is of nobody or of children alone."""
        told = {
            key
            for key, event in self.tree.execute(
                "SELECT place, event.id FROM event"
                " JOIN participant ON participant.event = event.id"
                " LEFT JOIN family ON family.id = participant.family"
                " WHERE place IS NOT NULL"
                " AND coalesce(participant.person, father, mother) IS NOT NULL"
            )
            if event not in self.masked_events
        }
        places = {key for (key,) in self.tree.execute("SELECT id FROM place")}
        return self.private["place"] | places - told

    def cited(
        self, citations: Collection[str], said: str, most: int = LONGEST_TEXT
    ) -> str:
        """What `read` shows of a text of these records, on the page of anybody."""
        if self.text(said, most) == MASKED:
            return MASKED
        for one in filter(partial(self.told, "citation"), citations):
            people = set()
            for link in self.tree.execute(
                "SELECT * FROM citation_link WHERE citation = ?", (one,)
            ):
                for of, about in product(link.keys(), self._about):
                    people |= about.get((of, link[of]), set())
            for family in map(self.relatives, people) if people else [()]:
                if (shown := self.text(said, most, family=family)) != MASKED:
                    return shown
        # A source without any record is about nobody.
        return MASKED if citations else self.text(said, most)

    @cached_property
    def _about(self) -> tuple[dict, dict]:
        return people_of_records(self.tree)

    def relatives(self, key: str) -> set[str]:
        """Parents, siblings, partners and children of `key` who are masked, those of a
        link that was taken off too: a text written before still speaks of them."""
        there, homes = self._homes
        mine = homes.get(key, set())
        parents = {one for home in mine for one in there[home][0]}
        near = {home for one in parents for home in homes[one] if one in there[home][0]}
        return self.people & {
            one for home in mine | near for some in there[home] for one in some
        }

    @cached_property
    def _homes(self) -> tuple[dict[str, tuple[set, set]], dict[str, set[str]]]:
        """The parents and the children that each family has or had, and the families of
        each person."""
        there, homes = defaultdict(lambda: (set(), set())), defaultdict(set)
        for column, query in enumerate(
            (
                "SELECT id, father, mother FROM family UNION"
                " SELECT record_id, before ->> 'father', before ->> 'mother'"
                " FROM change WHERE record = 'family' AND before IS NOT NULL",
                "SELECT family, person FROM child UNION"
                " SELECT before ->> 'family', before ->> 'person'"
                " FROM change WHERE record = 'child' AND before IS NOT NULL",
            )
        ):
            for home, *people in self.tree.execute(query):
                for one in {*people} - {None}:
                    there[home][column].add(one)
                    homes[one].add(home)
        return there, homes

    def years_of(self, *people: str) -> set[str]:
        """Years in the non-masked facts of these people."""
        return set().union(*self.years_by(people).values())

    def years_by(self, people: Iterable[str]) -> dict[str, set[str]]:
        """The same of each, in one reading of the events."""
        found = {key: {*words(self.known[key]["years"])} for key in people}
        for event, raw, *those in self.tree.execute(
            "SELECT DISTINCT event.id, event.date, participant.person,"
            " family.father, family.mother FROM participant"
            " JOIN event ON event.id = participant.event"
            " LEFT JOIN family ON family.id = participant.family"
            " WHERE event.date IS NOT NULL"
            " AND (participant.person IN (SELECT value FROM json_each(?1))"
            " OR family.father IN (SELECT value FROM json_each(?1))"
            " OR family.mother IN (SELECT value FROM json_each(?1)))",
            (json.dumps(list(found)),),
        ):
            if event not in self.masked_events:
                years = {*words(self.text(dates.say(json.loads(raw)), 500))}
                for one in found.keys() & {*those}:
                    found[one] |= years
        return found

    def told(self, kind: str, one: str) -> bool:
        """Neither confidential, nor also about somebody who is masked."""
        return (kind, one) not in self._untold

    @cached_property
    def _untold(self) -> set[tuple[str, str]]:
        """All that is masked, then what is linked to it, one step after the other.

        Each link is read once: a trapped file can have many of them, in circles.
        """
        masked = {
            of
            for about in self._about
            for of, people in about.items()
            if not self.people.isdisjoint(people)
        }
        masked |= {(kind, key) for kind, keys in self.private.items() for key in keys}
        masked |= {("event", key) for key in self.masked_events}
        masked |= {
            ("child", row[0])
            for row in self.tree.execute(
                "SELECT child.id FROM child JOIN family ON family.id = child.family"
                " WHERE family.private"
                " OR child.person IN (SELECT value FROM json_each(?1))"
                " OR family.father IN (SELECT value FROM json_each(?1))"
                " OR family.mother IN (SELECT value FROM json_each(?1))",
                (json.dumps(list(self.people)),),
            )
        }
        masked |= {
            ("citation", key)
            for key, source in self.tree.execute("SELECT id, source FROM citation")
            if source in self.private["source"]
        }
        uses = defaultdict(set)
        for kind in ("citation", "media", "note"):
            # The names of the tables come from the line above.
            for row in self.tree.execute(f"SELECT * FROM {kind}_link"):  # noqa: S608
                for owner in {*row.keys()} - {"id", "position", kind}:
                    if row[owner] is not None:
                        uses[owner, row[owner]].add((kind, row[kind]))
        left = [*masked]
        while left:
            for one in uses[left.pop()] - masked:
                masked.add(one)
                left.append(one)
        return masked


def mask_for_searches(tree: sqlite3.Connection) -> Mask:
    """By the choice of the user, the searches may be about the living, and what is read
    on the documents too."""
    return Mask(tree, tells_living=True)


# Finding somebody


def _distance(typed: str, word: str) -> int:
    """How far a word is from the one that is looked for."""
    if word.startswith(typed):
        return int(word != typed)
    return 3 if near(typed, word) else FAR


def find(tree: sqlite3.Connection, query: str) -> dict:
    """The closest first. Those who are masked are not found, and nothing says so."""
    mask, typed = mask_for_searches(tree), words(query)
    names = defaultdict(list)
    for key, *parts in tree.execute(
        "SELECT person, given, call, prefix, surname, nick FROM name"
    ):
        if key not in mask.people:
            names[key] += words(*map(short, parts))
    found = []
    for key, said in names.items():
        there = {*said, *words(mask.known[key]["years"])}
        far = [min(_distance(one, word) for word in there) for one in typed if there]
        if far and max(far) < FAR:
            found.append((sum(far), key))
    return {
        "personnes": [mask.who(key) for _, key in sorted(found)[:SHOWN]],
        "trouvees": len(found),
    }


# Reading somebody


def read(tree: sqlite3.Connection, key: str) -> dict | None:
    """All that the tree says of them. None when nobody has this number."""
    mask = mask_for_searches(tree)
    said = read_person(tree, key, masked=mask.masked_events)
    if said is None:
        return None
    family = _read_family(mask, key, said["family"])
    kin = None if key in mask.apart else told_kin(tree, key)
    found = {
        "personne": mask.who(key),
        "lien_avec_le_centre": kin
        and {"generations_montees": kin["up"], "generations_descendues": kin["down"]}
        | {"cote": ROLES.get(kin["side"])},
        "famille": family,
    }
    if key in mask.people:
        return found
    events = said["events"] + said["undated"] + said["leads"]["events"]
    events = [event for event in events if mask.is_told_of(key, event["id"])]
    # Python keeps the order of the others.
    events.sort(key=lambda event: _last(event["id"] in mask.masked_events, event["id"]))
    relatives = mask.relatives(key)
    years = {*words(mask.known[key]["years"])}
    facts = []
    for event in events:
        fact = _read_fact(mask, event)
        years |= {*words(fact.get("date"))}
        facts.append(fact)
    for fact in facts:
        if "description" in fact:
            fact["description"] = mask.text(
                fact["description"], family=relatives, years=years
            )
    leads = {event["id"] for event in said["leads"]["events"]}
    proved = [fact for fact in facts if fact["numero"] not in leads]
    return found | {
        "sexe": said["sex"],
        "autres_noms": [one["name"] for one in said["names"]],
        "faits": proved,
        "pistes": {
            "faits": [fact for fact in facts if fact["numero"] in leads],
            "personnes": [
                mask.who(one["id"]) | {"comme": ROLES[one["as"]]}
                for one in _in_order(mask, said["leads"]["people"])
                if key not in mask.apart
            ],
        },
        **_read_evidence(mask, key, events, relatives, years),
        "manque": _missing(proved, family, key in mask.alive),
    }


def _last(masked: bool, key: str) -> tuple[bool, str]:
    """To sort: what is masked goes last, by its number.

    Between two dates, or two brothers, its place would tell when it happened.
    """
    return masked, key if masked else ""


def _in_order(mask: Mask, people: list[dict]) -> list[dict]:
    return sorted(people, key=lambda one: _last(one["id"] in mask.people, one["id"]))


def _whose(union: dict) -> tuple[str, list[str]]:
    children = sorted(child["id"] for child in union["children"])
    return union["partner"]["id"] if union["partner"] else "", children


def _read_family(mask: Mask, key: str, said: dict) -> dict:
    if key in mask.apart:
        return {"confidentiel": True}
    return {
        "parents": [
            mask.who(one["id"])
            | {"comme": ROLES[one["role"]], "preuve": one["proof"]}
            | (
                {}
                if one["relation"] == "Birth"
                else {"par": mask.text(one["relation"], 500)}
            )
            for one in said["parents"]
        ],
        "fratrie": [
            mask.who(one["id"]) | {"demi": one["half"]}
            for one in _in_order(mask, said["siblings"])
            if one["id"] not in mask.apart
        ],
        "unions": [
            {
                "conjoint": one["partner"] and mask.who(one["partner"]["id"]),
                "enfants": [
                    mask.who(child["id"]) | {"preuve": child["proof"]}
                    for child in _in_order(mask, one["children"])
                ],
            }
            # They come in the order of dates that can be masked.
            for one in sorted(said["unions"], key=_whose)
        ],
    }


def _read_fact(mask: Mask, event: dict) -> dict:
    fact = {
        "numero": event["id"],
        "type": WORDS.get(event["type"]) or mask.text(event["type"], 500),
        "preuve": event["proof"],
    }
    hidden = mask.apart if event["id"] in mask.shared else ()
    others = [
        mask.who(one["id"]) | _role(mask, one)
        for one in event["people"]
        if one["id"] not in hidden
    ]
    fact |= _role(mask, event) | ({"avec": others} if others else {})
    if event["id"] in mask.masked_events:
        return fact | {"masque": MASKED}
    place = mask.tree.execute(
        "SELECT place FROM event WHERE id = ?", (event["id"],)
    ).fetchone()[0]
    return fact | {
        # Without a calendar, somebody can have written anything.
        "date": mask.text(event["date"], 500),
        "lieu": mask.place(place),
        "description": event["description"],
    }


def _role(mask: Mask, said: dict) -> dict:
    own = said["role"] in ("Primary", "Family")
    return {} if own else {"role": mask.text(said["role"], 500)}


def _missing(facts: list[dict], family: dict, alive: bool) -> list[str]:
    """What a search could look for. Whoever may be alive has no death to look for."""
    there = {fact["type"] for fact in facts if fact.get("date") or "masque" in fact}
    missing = [
        name
        for name, kinds in (("naissance", BIRTHS), ("deces", DEATHS))
        if not (alive and name == "deces")
        and not there & {WORDS.get(kind, kind) for kind in kinds}
    ]
    if "parents" in family:
        parents = {one["comme"] for one in family["parents"]}
        missing += [one for one in ("pere", "mere") if one not in parents]
    return missing + [
        f"source de {fact['numero']}"
        for fact in facts
        if fact["preuve"] == "sans_source"
    ]


def _read_evidence(
    mask: Mask,
    key: str,
    events: list[dict],
    relatives: set[str],
    years: set[str],
) -> dict[str, list]:
    """The records and the notes, each with what it is about."""
    tree = mask.tree
    owners = owners_of(tree, key, events)
    if key in mask.apart:
        owners |= {"child": [], "family": []}
    names = {"person": "personne", "name": "nom", "child": "filiation"}
    names |= {"family": "couple"}

    def of(places: list[tuple]) -> dict:
        return {"pour": [names.get(owner, key) for owner, key in places][:SHOWN]}

    tying = mask.tying if key in mask.apart else set()

    def linked(kind: str, owners: dict) -> dict:
        found = linked_to(tree, kind, owners)
        return {one: some for one, some in found.items() if (kind, one) not in tying}

    cited = linked("citation", owners)
    images = linked("media", {"citation": [*cited]})
    shown = defaultdict(list)
    for one, places in islice(images.items(), LINES):
        if mask.told("media", one):
            row = tree.execute(
                "SELECT title, path FROM media WHERE id = ?", (one,)
            ).fetchone()
            title = mask.text(document_title(row), family=relatives)
            for _, citation in places:
                shown[citation].append({"numero": one, "titre": title})
    records = []
    for one, places in islice(cited.items(), LINES):
        row = tree.execute(
            "SELECT source, page, confidence, citation.attributes, title, publication"
            " FROM citation JOIN source ON source.id = source WHERE citation.id = ?",
            (one,),
        ).fetchone()
        if not mask.told("citation", one):
            records.append({"numero": one, "masque": MASKED})
            continue
        records.append(
            {
                "numero": one,
                "source": row["source"],
                "titre": mask.text(row["title"], 500, family=relatives),
                "publication": mask.text(row["publication"], 500, family=relatives),
                "page": mask.text(row["page"], 500, family=relatives),
                "confiance": row["confidence"],
                "details": {
                    mask.text(said["type"], 500): mask.text(
                        said["value"], family=relatives
                    )
                    for said in json.loads(row["attributes"])[:SHOWN]
                },
                "images": shown[one][:SHOWN],
            }
            | of(places)
        )
    notes = []
    noted = linked("note", owners | {"citation": [*cited]})
    for one, places in islice(noted.items(), LINES):
        # A note about a fact that is masked would tell it.
        if mask.told("note", one):
            (text,) = tree.execute(
                "SELECT text FROM note WHERE id = ?", (one,)
            ).fetchone()
            text = mask.text(text, family=relatives, years=years)
        else:
            text = MASKED
        notes.append({"numero": one, "texte": text} | of(places))
    return {"actes": records, "notes": notes}


# Where the places are


def read_unplaced(tree: sqlite3.Connection) -> dict:
    """The places without coordinates where something happened that can be told."""
    mask, refused = mask_for_searches(tree), refused_spots(tree)
    masked, found = mask.only_masked(), []
    for row in tree.execute(
        "SELECT id, label, region, country, type, approximate FROM place"
        " WHERE latitude IS NULL ORDER BY label, id"
    ):
        key = row["id"]
        if key in masked or (label := mask.place(key)) == MASKED:
            continue
        # Read from the whole label, of which only the start was looked at.
        if (region := row["region"] and mask.text(row["region"], 500)) == MASKED:
            continue
        one = {"numero": key, "nom": label, "region": region, "pays": row["country"]}
        if row["type"] != "Unknown":
            one["type"] = mask.text(row["type"], 500)
        if row["approximate"]:
            one["approximatif"] = True
        if key in refused:
            one["annulees"] = [
                {"latitude": spot[0], "longitude": spot[1], "le": at}
                for spot, at in refused[key].items()
            ]
        found.append(one)
    return {"lieux": found[:LINES], "trouves": len(found)}


# What was already done


def whom(base: sqlite3.Connection, line: int | None = None) -> dict[int, set[str]]:
    """Whom each search is about, or this one: its people, and those of the searches
    that led to it. What each proposes can say what it learnt of them."""
    found = defaultdict(set)
    for one, *people in base.execute(
        "WITH RECURSIVE up (line, person, other, above) AS ("
        " SELECT id, person, other, proposed_by FROM research WHERE ?1 IN (id, 0)"
        " UNION SELECT line, research.person, research.other, research.proposed_by"
        " FROM up JOIN research ON research.id = above)"
        " SELECT line, person, other FROM up",
        (line or 0,),
    ):
        found[one] |= {*people} - {None}
    return found


def read_journal(
    tree: sqlite3.Connection, base: sqlite3.Connection, key: str | None = None
) -> dict:
    """What was looked for in vain, what waits for the user, and what they refused."""
    mask = mask_for_searches(tree)
    # Whom each search was about, even where it did not say it.
    sessions, people = base.execute("SELECT session, id FROM research"), whom(base)
    about = {session: people[line] for session, line in sessions if session}
    base.row_factory = sqlite3.Row

    def rows(table: str) -> Iterator[sqlite3.Row]:
        return base.execute(
            f"SELECT * FROM {table} WHERE (?1 IS NULL OR person = ?1)"  # noqa: S608
            " AND session NOT LIKE '%' || ?2 ORDER BY id DESC",
            (key, UNTOLD),
        )

    def is_hidden(person: str | None) -> bool:
        return bool(person and (person in mask.people or person not in mask.known))

    def subjects(row: sqlite3.Row) -> set[str]:
        return mask.subjects(row["person"], *about.get(row["session"], ()))

    def told(row: sqlite3.Row, **said: str) -> dict:
        """What is asked about somebody who is masked is for the user alone."""
        who = row["person"] and mask.who(row["person"])
        hidden = is_hidden(row["person"])
        return (
            {"quand": row["made_at"], "session": row["session"]}
            | {
                name: mask.message(row[column], *subjects(row), most=1000)
                for name, column in said.items()
            }
            | {"personne": {"masque": True} if hidden else who}
        )

    def looked(row: sqlite3.Row) -> dict:
        """What was looked for, and what became of it if all the rest is told."""
        said = told(row, ou="place", quoi="sought")
        said["a_repondu"] = bool(row["answered"])
        if is_hidden(row["person"]) or MASKED in said.values():
            return said
        kind = {"sorte": row["kind"]} if row["kind"] else {}
        return said | kind | ({"trouve": True} if row["found"] else {})

    def waits(row: sqlite3.Row) -> dict:
        said = told(row, quoi="said", adresse="address") | {"genre": row["kind"]}
        if row["why"] and MASKED not in said.values():
            said["empeche"] = row["why"]
        return said | mask.reply(row, *subjects(row))

    return {
        "recherches": [looked(row) for row in islice(rows("searched"), LINES)],
        "attentes": [
            waits(row)
            # Cut last: the length would say how many are masked.
            for row in islice(
                (one for one in rows("waiting") if not is_hidden(one["person"])), LINES
            )
        ],
        "annulations": _read_refusals(mask, key),
    }


def _read_refusals(mask: Mask, key: str | None) -> list[dict]:
    found = refusals(mask.tree)
    # A cancelled fact only keeps the words of what it cited.
    places, sources = (
        {row[0] for row in mask.tree.execute(query)}
        for query in (
            "SELECT label FROM place WHERE private",
            "SELECT title FROM source WHERE private",
        )
    )
    citations = {
        (*row,)
        for row in mask.tree.execute(
            "SELECT title, page FROM citation JOIN source ON source.id = source"
            " WHERE citation.private"
        )
    }

    def value(said: Fact) -> str:
        if said.what == "event" and said.value[1] in places:
            return MASKED
        return mask.text(", ".join(filter(None, said.value)), 1000)

    def proof(said: tuple[str, str]) -> str:
        if said[0] in sources or said in citations:
            return MASKED
        return mask.text(", ".join(filter(None, said)), 1000)

    # The wedding of somebody who is masked is also in the name of the other one.
    hidden = {_same(one) for one in found if one.fact.person.id in mask.people}
    told = (
        {
            "quand": one.at,
            "quoi": {"parent": "filiation", "event": "fait"}.get(said.what, "nom"),
            "personne": {
                "numero": said.person.id,
                "nom": mask.text(said.person.name, 500),
            },
            "detail": (ROLES | WORDS).get(said.detail) or mask.text(said.detail, 500),
            "valeur": value(said),
            "preuves": [proof(those) for those in sorted(one.proofs)[:SHOWN]],
        }
        for one in reversed(found)
        for said in [one.fact]
        if key in (None, said.person.id, said.other)
        if _same(one) not in hidden and not mask.hides(one)
        if said.what != "parent"
        or not {said.person.id, said.other} & mask.apart
        and said.other not in mask.people
    )
    return [*islice(told, LINES)]
