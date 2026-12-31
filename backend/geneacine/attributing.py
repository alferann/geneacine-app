"""Whom what was noted on the records is about, so that the fan can tell it.

noting.py says what a model notes while it reads. Here the tree says of whom it is: only
of somebody that it already ties to the document, whom the text names, and with whom
nobody else can be confused. When that is not certain, no bubble says it of anybody. All
that has no bubble is given with its reason.

It proves nothing, and goes nowhere but on the screen: neither in the tree, nor to a
search or an AI, nor in an export. It follows its document: gone with it, or once its
file changed, and replaced when the page is read again.
"""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Mapping
from contextlib import closing
from typing import NamedTuple

from .ancestry import BIRTHS, DEATHS
from .application import open_application
from .captions import PAGE, current_files
from .living import LIFE
from .noting import CURIOUS, Act, is_told, stems, stems_of
from .noting import KINDS as NOTED
from .ordinary import is_common_trade
from .remarkable import Fact, Family, Found, Named
from .subjects import of_documents, people_of_records, plain, single_records
from .tree import data_folder

# Those that were lived, then what is only curious.
LIVED, CURIOSITY = "acte", "curiosite"
# Neither is grave: all the other kinds are.
MILD = {"distinction", *CURIOUS}
# Beside a name, and part of none.
BESIDE = {"dit", "dite", "des", "del", "van", "von"}
# A curiosity of more than one in so many of those whose records were read is common.
RARE = 10
# A medal can come after the death of somebody.
AFTER = 10
# What a bubble quotes of the text, in letters: the image has the rest.
QUOTED = 300
# The key of a fact: the page, the kind, its rank there, and the document.
OTHER = re.compile(rf"\d{{1,4}}\.(?:{'|'.join(NOTED)})\.\d{{1,2}}:(.+)", re.ASCII)

UNSURE = "Rien ne dit sûrement de qui il s’agit dans l’arbre."
AWAY = "C’est la personne au centre, ou quelqu’un que l’éventail ne montre pas."
TOLD = "L’arbre ou un autre acte le dit déjà."
COMMON = "C’est courant dans cette famille."
ORDINARY = "C’est un métier très courant."


def document_of(other: str) -> str | None:
    """In the key of a fact, None when it is not one of these."""
    found = OTHER.fullmatch(other)
    return found and found[1]


def attribute(
    tree: sqlite3.Connection,
    family: Family,
    given: Mapping[str, Found],
    states: Mapping[str, str],
) -> tuple[dict[str, Found], list[dict]]:
    """The facts of the records, as remarkable.py gives those of the tree, `given`; then
    all that was noted and has no bubble. What the user kept or hid stays."""
    facts, aside, read = _read_noted(tree)
    if not facts:
        return {}, aside
    known = people_of_records(tree)
    # A lead is not enough.
    tied = of_documents(tree, known[0], single_records(tree, *known))
    names, told = _Names(tree), _Told(family, given)
    ranks = Counter()
    found: dict[str, list[tuple[str, dict]]] = {LIVED: [], CURIOSITY: []}
    for one in facts:
        person = names.find(one, tied[one["media"]])
        why = None if person else UNSURE
        if person:
            place = f"{one['page']}.{one['kind']}"
            rank = ranks[person, one["media"], place]
            ranks[person, one["media"], place] += 1
            one["other"] = f"{place}.{rank}:{one['media']}"
            kind = CURIOSITY if one["kind"] in CURIOUS else LIVED
            marked = f"{kind}~{person}~{one['other']}" in states
            if person not in family.fan:
                why = AWAY
            elif told.has(person, one) and not marked:
                why = TOLD
            else:
                told.add(person, one)
                found[kind].append((person, one))
        if why:
            aside.append(_set_aside(one, one["title"], why))
    people = {one for media in read for one in tied[media] if one in family.fan}
    most = max(2, len(people) // RARE)
    sharing = defaultdict(set)
    for person, one in found[CURIOSITY]:
        for word in stems_of(one):
            sharing[word].add(person)
    kept = []
    for person, one in found[CURIOSITY]:
        # As common as its rarest word: how many of them, or in which year, is not one.
        words = (one for one in stems_of(one) if len(one) > 2 and one.isalpha())
        many = min((len(sharing[word]) for word in words), default=0)
        ordinary = one["kind"] == "metier" and is_common_trade(one["title"])
        marked = f"{CURIOSITY}~{person}~{one['other']}" in states
        if (ordinary or many > most) and not marked:
            why = ORDINARY if ordinary else COMMON
            aside.append(_set_aside(one, one["title"], why))
        else:
            kept.append(_write(person, one, many))
    kinds = Counter(one["kind"] for _, one in found[LIVED])
    lived = [_write(person, one, kinds[one["kind"]]) for person, one in found[LIVED]]
    return {LIVED: (len(people), lived), CURIOSITY: (len(people), kept)}, aside


def _write(person: str, one: dict, many: int) -> Fact:
    when = f", en {one['year']}" if one["year"] else ""
    words = one["words"]
    quoted = words if len(words) <= QUOTED else words[:QUOTED] + "…"
    return Fact(
        person,
        [{"said": one["title"]}],
        ["Sur ", Named(person), f"{when}, une IA a lu : « ", {"said": quoted}, " »."],
        [],
        size=1 / max(1, many),
        other=one["other"],
        read=one,
        grave=one["kind"] not in MILD,
    )


def _read_noted(tree: sqlite3.Connection) -> tuple[list[dict], list[dict], set[str]]:
    """What the readings of whole pages say, of the files as they are now; what they
    left out; and the documents that were read for it."""
    data = data_folder()
    facts, aside, read = [], [], set()
    # Opening it would create it.
    if not (data / "application.sqlite").exists():
        return facts, aside, read
    with closing(open_application(data)) as base:
        base.row_factory = sqlite3.Row
        current = current_files(tree, base)
        for row in base.execute(
            "SELECT id, media, page, digest, model, said FROM reading"  # noqa: S608
            f" WHERE state = 'lue' AND {PAGE} AND said ->> '$.facts' IS NOT NULL"
            " ORDER BY media, page, id"
        ):
            if row["digest"] != current(row["media"]):
                continue
            read.add(row["media"])
            said = json.loads(row["said"])
            lines, records = [], []
            for act in said["acts"]:
                lines.extend(act["lines"])
                records.extend([Act(act["lines"])] * len(act["lines"]))
            where = {name: row[name] for name in ("media", "page", "model")}
            where["reading"] = row["id"]
            facts += (
                where
                | one
                | {
                    # The whole name, in the record of the quotation.
                    "named": _words(one["who"])
                    if records[one["line"]].names(one["who"])
                    else (),
                    "doubts": [
                        doubt
                        for line in lines[one["line"] : one["last"] + 1]
                        for doubt in line["doubts"]
                    ],
                }
                for one in said["facts"]
            )
            aside += (
                _set_aside(where, one["what"], one["why"], one["refused"])
                for one in said["left"]
            )
    return facts, aside, read


def _set_aside(where: Mapping, what: str, why: str, refused: bool = True) -> dict:
    """`refused`: by the application, and not left out by the model."""
    names = ("media", "page", "reading")
    said = {"what": what, "why": why, "refused": refused, "line": where.get("line")}
    return said | {name: where[name] for name in names}


def _words(text: str) -> set[str]:
    return {*re.findall(r"\w+", plain(text))}


class _Name(NamedTuple):
    given: set[str]
    surname: set[str]


class _Names:
    """Who bears each name, and when they lived at the most."""

    def __init__(self, tree: sqlite3.Connection):
        self.names, self.bearing = defaultdict(list), defaultdict(set)
        for person, given, surname in tree.execute(
            "SELECT person, given, surname FROM name"
        ):
            name = _Name(_long(_words(given)), _long(_words(surname)))
            if name.given and name.surname:
                self.names[person].append(name)
                for word in name.surname:
                    self.bearing[word].add(person)
        self.lives: dict[str, list[int | None]] = defaultdict(lambda: [None, None])
        for person, kind, first, last in tree.execute(
            "SELECT person, type, min(date_min), max(date_max) FROM participant"
            " JOIN event ON event.id = event WHERE person IS NOT NULL"
            " AND role = 'Primary' AND proof <> 'candidat' GROUP BY person, type"
        ):
            life = self.lives[person]
            if kind in BIRTHS and first:
                life[0] = min(int(first[:4]), life[0] or 9999)
            if kind in DEATHS and last:
                life[1] = max(int(last[:4]), life[1] or 0)

    def find(self, fact: dict, tied: set[str]) -> str | None:
        """The one it is certainly about."""
        named, year = {*fact["named"]}, fact["year"]
        if not named or fact["namesake"]:
            return None
        after = AFTER if fact["kind"] == "distinction" else 0
        alike = {
            person
            for word in named
            for person in self.bearing.get(word, ())
            if any(_fits(named, name, partial=True) for name in self.names[person])
            and (not year or self._was_there(person, year, after))
        }
        mine = alike & tied
        if len(mine) != 1:
            return None
        (person,) = mine
        # A shorter name in the tree can cast doubt on an identification, but
        # cannot establish it when the record gives another first name too.
        if not any(_fits(named, name) for name in self.names[person]):
            return None
        # The son has the name of his father, and the tree may not tie him to it yet.
        if any(year or self._met(person, other) for other in alike - mine):
            return None
        return person

    def _life(self, person: str) -> tuple[int, int]:
        first, last = self.lives[person]
        return (
            first or (last - LIFE if last else 0),
            last or (first + LIFE if first else 9999),
        )

    def _was_there(self, person: str, year: int, after: int) -> bool:
        first, last = self._life(person)
        return first <= year <= last + after

    def _met(self, one: str, other: str) -> bool:
        (first, last), (start, end) = self._life(one), self._life(other)
        return start <= last + AFTER and first <= end + AFTER


def _long(words: set[str]) -> set[str]:
    return {word for word in words if len(word) > 2} or words


def _fits(named: set[str], name: _Name, *, partial: bool = False) -> bool:
    """All of the surname, and no first name that differs: "Marie Jeanne" can be
    "Marie", and not "Marie Anne"."""
    if not name.surname <= named:
        return False
    given = _long(named - name.surname) - BESIDE
    return bool(given) and (given <= name.given or (partial and name.given <= given))


def _years(event: dict) -> tuple[int | None, int | None]:
    first, last = event["date_min"], event["date_max"]
    return int(first[:4]) if first else None, int(last[:4]) if last else None


class _Told:
    """What is said of each already: by the tree, then by the records before."""

    def __init__(self, family: Family, given: Mapping[str, Found]):
        self.family, self.read = family, defaultdict(list)
        self.found, self.known = defaultdict(list), set()
        for kind, (_, facts) in given.items():
            # To have been twenty then says nothing of what they did.
            for fact in facts if kind != "temoin" else ():
                said = " ".join(
                    piece if isinstance(piece, str) else str(*piece.values())
                    for piece in fact.title
                    if isinstance(piece, (str, dict))
                )
                # The years of the only event that it tells.
                only = len(fact.events) == 1
                years = _years(family.events[fact.events[0]]) if only else (None,) * 2
                for person in (fact.person, *fact.people):
                    self.found[person].append((stems(said), *years))

    def has(self, person: str, one: dict) -> bool:
        title, year = stems_of(one), one["year"]
        return any(
            is_told(title, words)
            and not (year and first and last and not first - 1 <= year <= last + 1)
            for words, first, last in self._said_of(person)
        ) or any(
            other["kind"] == one["kind"]
            and other["status"] == one["status"]
            and is_told(title, stems_of(other))
            and not (year and other["year"] and year != other["year"])
            for other in self.read[person]
        )

    def add(self, person: str, one: dict) -> None:
        self.read[person].append(one)

    def _said_of(self, person: str) -> list[tuple[set[str], int | None, int | None]]:
        """The words, and between which years."""
        said_of = self.found[person]
        for event in self.family.own(person) if person not in self.known else ():
            if self.family.is_lived(event) or event["type"] == "Occupation":
                said = " ".join(
                    event[name] for name in ("type", "description", "place")
                )
                said_of.append((stems(said), *_years(event)))
        self.known.add(person)
        return said_of
