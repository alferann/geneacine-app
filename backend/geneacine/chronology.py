"""The time of the family: what happened, once each, and the short stories that join it.

Only those whom kept links tie to the person at the centre: the record of a namesake can
be proved without him being of the family. Nothing is written, nor kept.
"""

import json
import sqlite3
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date as Day
from itertools import groupby
from threading import BoundedSemaphore, Lock
from typing import NamedTuple

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .ancestry import (
    BIRTHS,
    CUT,
    DEATHS,
    PROOFS,
    ask_tree,
    read_ancestry,
    read_people,
    short,
)
from .atlas import read_spots, say_date
from .documents import describe_all
from .gaps import place_ancestors
from .living import COUPLE
from .migrations import Numbers, find_branches, read_grandparents
from .origins import SOLID, Lines
from .person import ONCE, THEIRS, clash
from .stories import (
    UNITES,
    Event,
    Place,
    Story,
    Who,
    count_years,
    read_when,
    tell_doubt,
)

router = APIRouter(prefix="/api")

# How many dated facts make a story: below, the lines are enough.
ENOUGH = 3
# What all the stories can weigh, in letters, about: those of twenty thousand people
# hold. A small file can have millions of sentences, where one event is that of many.
MOST_TOLD = 40_000_000
LISTS = (
    *(
        "people",
        "doubts",
        "branches",
        "places",
        "events",
        "facts",
        "undated",
        "stories",
    ),
    *("citations", "sources", "documents"),
)
# Two of the same couple are two versions of one, as two births of somebody are.
WEDDING = "Marriage"
# After one of them, it is another wedding.
PARTED = ("Divorce", "Annulment")
# A big tree takes a lot of memory: one at a time, and few wait, for each of them keeps
# a thread of the server.
_reading, _waiting = Lock(), BoundedSemaphore(4)
BUSY = "L’arbre est déjà en train d’être relu. Réessayez dans un instant."
# How many events or stories are written together.
TOGETHER = 500


@router.get("/chronology")
def chronology(centre: str | None = None) -> Response:
    """All of it; the branches are those of this person, or of the one at the centre of
    the tree."""
    empty = {"centre": None, "apart": 0, "untold": 0} | {name: [] for name in LISTS}
    with alone():
        found = ask_tree(lambda tree: read_chronology(tree, centre), empty)
        body = b"".join(_write(found))
    # A family tree has no place in the cache of a browser.
    headers = {"Cache-Control": "no-store"}
    return Response(body, media_type="application/json", headers=headers)


@contextmanager
def alone() -> Iterator[None]:
    """For what reads every event of the tree."""
    if not _waiting.acquire(blocking=False):
        raise HTTPException(503, BUSY)
    try:
        with _reading:
            yield
    finally:
        _waiting.release()


def _write(found: dict) -> Iterator[bytes]:
    """As JSON. What is written is let go: both would not fit in memory."""

    def write(one: object) -> bytes:
        return json.dumps(one, ensure_ascii=False, separators=(",", ":")).encode()

    before = b"{"
    while found:
        name, value = found.popitem()
        yield before + write(name) + b":"
        before = b","
        if not isinstance(value, list):
            yield write(value)
            continue
        yield b"["
        # From the end, where a list gives its room back.
        value.reverse()
        while value:
            some = value[: -TOGETHER - 1 : -1]
            del value[-TOGETHER:]
            yield write(some)[1:-1] + (b"," if value else b"")
        yield b"]"
    yield b"}"


def read_chronology(tree: sqlite3.Connection, centre: str | None = None) -> dict | None:
    """What is shared is written once, and given by its index in its list. None for an
    unknown person."""
    found = read_ancestry(tree, centre, named=False)
    if found is None:
        return None
    ancestors = found["people"]
    first = ancestors[0]["id"] if ancestors else None
    lines = Lines(tree)
    spots = {one["id"]: one for one in read_spots(tree)}
    happened = Happened(tree, spots)
    known = read_people(tree)
    ties = _reach(_read_ties(tree, happened), known, first)
    family = {key: at for at, key in enumerate(key for key in known if key in ties)}
    facts = _join(happened, family)

    places, events = Numbers(), Numbers()
    said: dict[str, Place] = {}
    disputed = set()
    for versions in facts:
        disputed.update(_contradictions(versions))
        for one in versions:
            one["number"] = events[one["id"]]
            spot = one["spot"]
            one["at"] = places[spot] if spot else None
            if spot and spot not in said:
                said[spot] = Place.read(one["at"], one["place"], spots[spot]["wide"])
    # Those without any date are the last.
    dated = sum(versions[0]["day"] is not None for versions in facts)
    numbered = [[one["number"] for one in versions] for versions in facts]
    who = {key: Who.read(at, known[key]) for key, at in family.items()}
    evidence, doubts = Evidence(tree, events), Numbers()
    people = _tell_people(known, family, ties, doubts, lines, ancestors)
    # Somebody is at many events, mostly with the same role: written once in memory.
    seen: dict[tuple[str, str], dict] = {}
    telling = Telling(who, happened, ties, doubts, said)
    stories = telling.tell_all(facts[:dated], lines)
    return {
        "centre": first and family[first],
        "apart": len(known) - len(family),
        "untold": telling.untold,
        "people": people,
        "doubts": [
            {
                "proof": PROOFS[tie.rank],
                "pieces": tell_doubt(
                    PROOFS[tie.rank], who[tie.one], who.get(tie.other)
                ),
            }
            for tie in doubts
        ],
        "branches": [
            {"at": at, "person": family[key]}
            for at, key in read_grandparents(ancestors).items()
        ],
        "places": [{"id": key, "label": spots[key]["label"]} for key in places],
        "events": [
            {
                "id": one["id"],
                "type": one["type"],
                "date": one["date"],
                "from": one["date_min"],
                "to": one["date_max"],
                "day": one["day"],
                "place": one["at"],
                "description": one["description"],
                "proof": one["proof"],
                "people": [
                    seen.setdefault(both, {"person": family[both[0]], "role": both[1]})
                    for both in happened.there[one["id"]].items()
                    if both[0] in family
                ],
                "citations": evidence.cited[one["id"]],
                "documents": evidence.shown["event", one["id"]],
            }
            | ({"other": True} if one["id"] in disputed else {})
            for versions in facts
            for one in versions
        ],
        "facts": numbered[:dated],
        "undated": numbered[dated:],
        "stories": stories,
        "citations": evidence.citations,
        "sources": evidence.sources,
        "documents": evidence.documents,
    }


def _tell_people(
    known: dict,
    family: dict[str, int],
    ties: dict,
    doubts: Numbers,
    lines: Lines,
    ancestors: list,
) -> list[dict]:
    """`parents` are those of the ancestry; `doubt`, the link that makes their place in
    the family uncertain, when there is one."""
    _, above = place_ancestors(ancestors)
    through = find_branches(ancestors, above, lines)
    told = []
    for key in family:
        parents = lines.parents.get(key, {}).values()
        one = known[key] | {
            "branches": sorted(through[key]),
            "parents": [family[link["person"]] for link in parents],
        }
        tie = ties[key]
        told.append(one | {"doubt": doubts[tie] if tie else None})
    return told


# What happened


class Happened:
    """Every event but the leads, and whose it is, each read once."""

    def __init__(self, tree: sqlite3.Connection, spots: dict[str, dict]):
        self.events = {
            row["id"]: _read_event(row, spots)
            for row in tree.execute(
                f"SELECT id, {CUT.format('type')} AS type, date, date_min, date_max,"  # noqa: S608
                f" place, {CUT.format('description')} AS description, proof FROM event"
                " WHERE proof <> 'candidat' ORDER BY id"
            )
        }
        # Who was there, and what they did.
        self.there: dict[str, dict[str, str]] = defaultdict(dict)
        # Those it is about; those it is noted for by themselves; and the couples.
        self.about: dict[str, dict[str, None]] = defaultdict(dict)
        self.own: dict[str, set[str]] = defaultdict(set)
        self.couples: dict[str, dict[frozenset, tuple[str, str]]] = defaultdict(dict)
        # A crowd can share thousands of events: each name and each couple once.
        once: dict = {}
        pairs: dict[tuple[str, str], tuple[frozenset, tuple[str, str]]] = {}
        for event, role, person, father, mother in tree.execute(
            f"SELECT event, {CUT.format('role')}, person, father, mother"  # noqa: S608
            " FROM participant LEFT JOIN family ON family.id = family"
            " ORDER BY participant.position, participant.id"
        ):
            if event not in self.events:
                continue
            event, role = (once.setdefault(one, one) for one in (event, short(role)))
            there, theirs = self.there[event], role in THEIRS
            for one in filter(None, (person, father, mother)):
                one = once.setdefault(one, one)
                # A wedding stays theirs when they are also noted as a witness.
                if one not in there or theirs:
                    there[one] = role
                if theirs:
                    self.about[event][one] = None
            if person and role == "Primary":
                self.own[event].add(person)
            if theirs and father and mother and father != mother:
                both = father, mother
                couple, both = pairs.setdefault(both, (frozenset(both), both))
                self.couples[event][couple] = both
        for event, people in self.about.items():
            # Noted for each of the two, and not for their couple.
            if len(people) == 2 and self.events[event]["type"] in COUPLE:
                self.couples[event].setdefault(frozenset(people), (*people,))
        # The last day that each couple can have parted on.
        self.parted: dict[frozenset, list[str]] = defaultdict(list)
        for event, couples in self.couples.items():
            last = self.events[event]["date_max"]
            if last and self.events[event]["type"] in PARTED:
                for couple in couples:
                    self.parted[couple].append(last)
        for days in self.parted.values():
            days.sort()

    def same(self, event: dict) -> Iterator[tuple]:
        """What it is a version of."""
        key, kind = event["id"], event["type"]
        if kind in ONCE:
            yield from ((kind, person) for person in self.own[key])
        elif kind == WEDDING:
            first = event["date_min"] or ""
            for couple in self.couples[key]:
                yield kind, couple, bisect_left(self.parted.get(couple, ()), first)


def _read_event(row: sqlite3.Row, spots: dict[str, dict]) -> dict:
    first, last = row["date_min"], row["date_max"]
    date = json.loads(row["date"]) if row["date"] else {"kind": "text"}
    when, sure = read_when(date)
    label = spots[row["place"]]["label"] if row["place"] else ""
    return {
        "id": row["id"],
        "type": short(row["type"]),
        "date": say_date(row["date"]),
        "date_min": first,
        "date_max": last,
        "day": _find_day(date, first, last),
        "when": when,
        "sure": sure and bool(first and last),
        "spot": row["place"] if label else None,
        "place": label,
        "description": short(row["description"]),
        "proof": row["proof"],
    }


def _find_day(date: dict, first: str | None, last: str | None) -> str | None:
    """Where it goes in time. A year goes to its first day, so that a birth is before
    the baptism; a vague date, to its middle: "about 1850" allows twenty years."""
    vague = date.get("quality") or date["kind"] not in ("exact", "span")
    if not (first and last and vague):
        return first or last
    days = [Day.fromisoformat(end).toordinal() for end in (first, last)]
    return Day.fromordinal(sum(days) // 2).isoformat()


def _join(happened: Happened, family: dict[str, int]) -> list[list[dict]]:
    """The facts, each with its versions, in the order of time; then those that nothing
    dates. The best proved version that has a date comes first."""
    same: dict[str, str] = {}
    versions: dict[tuple, str] = {}

    def find(key: str) -> str:
        while same[key] != key:
            same[key] = key = same[same[key]]
        return key

    for key, event in happened.events.items():
        if any(one in family for one in happened.about[key]):
            same[key] = key
            # Twins can share an event, and one of them have another.
            for fact in happened.same(event):
                same[find(key)] = find(versions.setdefault(fact, key))
    facts = defaultdict(list)
    for key in same:
        facts[find(key)].append(happened.events[key])
    for those in facts.values():
        those.sort(key=lambda one: (one["day"] is None, PROOFS.index(one["proof"])))
    ranks = {kind: -1 for kind in BIRTHS} | {kind: 1 for kind in DEATHS}
    return sorted(
        facts.values(),
        key=lambda those: (those[0]["day"] or "a", ranks.get(those[0]["type"], 0)),
    )


def _contradictions(versions: list[dict]) -> set[str]:
    """Which alternatives to flag on the line and tell with their own sources."""
    if len(versions) < 2:
        return set()
    best, *others = versions
    wedding = best["type"] == WEDDING

    def apart(end: str | None, start: str | None) -> bool:
        # One can marry before the mayor, then elsewhere in a church.
        if not end or not start or end >= start:
            return False
        return not wedding or count_years(end, start) > 0

    def differs(one: dict) -> bool:
        if not wedding:
            return clash(best, one)
        return apart(best["date_max"], one["date_min"]) or apart(
            one["date_max"], best["date_min"]
        )

    disputed = {one["id"] for one in others if differs(one)}
    # The best record may give only the year. Among the versions that fit it,
    # compare each with the two tightest bounds, without comparing every pair.
    if len(others) - len(disputed) >= 2:
        fit = [one for one in others if one["id"] not in disputed]
        start = max(one["date_min"] or "" for one in fit)
        end = min((one["date_max"] for one in fit if one["date_max"]), default=None)
        disputed.update(
            one["id"]
            for one in fit
            if apart(end, one["date_min"]) or apart(one["date_max"], start)
        )
    return disputed


# Who is of the family


class Tie(NamedTuple):
    """A kept link, worth this rank in PROOFS: a child and a parent, or a couple."""

    rank: int
    one: str
    # Without known parents, the family that only says who are brothers and sisters.
    other: str | tuple


def _read_ties(tree: sqlite3.Connection, happened: Happened) -> Iterator[Tie]:
    for child, family, father, mother, *proofs in tree.execute(
        "SELECT person, family, father, mother, father_proof, mother_proof"
        " FROM child JOIN family ON family.id = family"
    ):
        if father or mother:
            for parent, proof in zip((father, mother), proofs, strict=True):
                if parent and proof in PROOFS:
                    yield Tie(PROOFS.index(proof), child, parent)
        elif "candidat" not in proofs:
            yield Tie(max(map(PROOFS.index, proofs)), child, ("family", family))
    for event, couples in happened.couples.items():
        if happened.events[event]["type"] in COUPLE:
            for couple in couples.values():
                yield Tie(PROOFS.index(happened.events[event]["proof"]), *couple)
    # The father that somebody may have had is not the husband of their mother.
    for couple in tree.execute(
        "SELECT father, mother FROM family"
        " WHERE father IS NOT NULL AND mother IS NOT NULL AND (type <> 'Unknown'"
        " OR NOT EXISTS (SELECT 1 FROM child WHERE family = family.id))"
    ):
        yield Tie(PROOFS.index("sans_source"), *couple)


def _reach(
    ties: Iterable[Tie], known: Iterable[str], centre: str | None
) -> dict[str | tuple, Tie | None]:
    """Whoever is tied to the centre, by the way whose weakest link is the best: which
    it is, None when they all hold. Without a centre, the largest group."""
    near = defaultdict(list)
    for tie in ties:
        near[tie.one].append((tie.other, tie))
        near[tie.other].append((tie.one, tie))
    if centre is not None:
        return reach_from(centre, near)
    largest, seen = {}, set()
    for key in known:
        if key not in seen:
            # The nodes joining siblings without known parents are not people.
            group = {
                one: tie
                for one, tie in reach_from(key, near).items()
                if isinstance(one, str)
            }
            seen.update(group)
            if len(group) > len(largest):
                largest = group
    return largest


def reach_from(start: str, near: dict) -> dict:
    found = {}
    waiting: list[list[tuple]] = [[] for _ in PROOFS]
    waiting[0].append((start, None))
    for rank, those in enumerate(waiting):
        for key, weakest in those:  # it grows meanwhile
            if key in found:
                continue
            found[key] = weakest if PROOFS[rank] not in SOLID else None
            for other, tie in near[key]:
                if other not in found:
                    worse = tie.rank > rank
                    waiting[max(rank, tie.rank)].append(
                        (other, tie if worse else weakest)
                    )
    return found


# The stories


class Told(NamedTuple):
    """A dated fact in a story: its versions, the first of them told."""

    versions: list[dict]
    # The child of a couple whose birth it is, and what the link is worth.
    child: tuple[Who, str] | None = None

    @property
    def day(self) -> str:
        return self.versions[0]["day"]


class Telling:
    """All the stories, as long as they fit in an answer."""

    def __init__(
        self,
        who: dict[str, Who],
        happened: Happened,
        ties: dict,
        doubts: Numbers,
        places: dict[str, Place],
    ):
        self.who, self.happened, self.ties = who, happened, ties
        self.doubts, self.places = doubts, places
        self.left = MOST_TOLD
        # How many were too long.
        self.untold = 0

    def tell_all(self, facts: list[list[dict]], lines: Lines) -> list[dict]:
        """Of each person and of each couple with enough dated facts, by their first
        day."""
        who, happened = self.who, self.happened
        # The events alone, by fact: where many share many, there are millions.
        lives, unions = defaultdict(list), defaultdict(list)
        couples: dict[frozenset, tuple[str, str]] = {}
        for number, versions in enumerate(facts):
            for event in versions:
                if event["day"] is None:
                    continue
                event["fact"] = number
                key, once = event["id"], event["type"] in ONCE
                for person in happened.own[key] if once else happened.about[key]:
                    if person in who:
                        lives[person].append(event)
                for couple, both in () if once else happened.couples[key].items():
                    if both[0] in who and both[1] in who:
                        couples.setdefault(couple, both)
                        unions[couple].append(event)
        births = defaultdict(list)
        for child, both, proof in _read_children(lines):
            if birth := _find_birth(_by_fact(lives.get(child, ()))):
                couple = frozenset(both)
                couples.setdefault(couple, both)
                births[couple].append(birth._replace(child=(who[child], proof)))

        # The shortest first: one that is too long takes the place of no other.
        waiting = [(len(those), (key,), None) for key, those in lives.items()]
        waiting += [
            (len(unions.get(couple, ())) + len(births.get(couple, ())), both, couple)
            for couple, both in couples.items()
        ]
        stories, full = [], False
        for _, heroes, couple in sorted(waiting, key=lambda one: one[0]):
            if couple is None:
                life = _in_life(_by_fact(lives[heroes[0]]))
            else:
                life = [*_by_fact(unions.get(couple, ())), *births.get(couple, ())]
                life.sort(key=lambda one: one.day)
            if len(life) < ENOUGH:
                continue
            # Those after it are longer still.
            story = None if full else self._tell(heroes, life)
            if story:
                stories.append(story)
            else:
                full = True
                self.untold += 1
        return sorted(stories, key=lambda one: (one["day"], one["people"]))

    def _tell(self, heroes: tuple[str, ...], life: list[Told]) -> dict | None:
        """None when there is no room left for it."""
        story = Story(*(self.who[key] for key in heroes))
        for versions, child in life:
            if story.weight > self.left:
                return None
            event = versions[0]
            about = self.happened.about[event["id"]]
            partner = None
            if event["type"] in UNITES and len(about) == 2:
                partner = next(self.who.get(key) for key in about if key != heroes[0])
            disputed = _contradictions(versions)
            others = [self._brief(one) for one in versions if one["id"] in disputed]
            story.add(self._brief(event), others, partner, child)
        self.left -= story.weight
        # Of a couple, the least sure of the two.
        weak = [tie for key in heroes if (tie := self.ties[key])]
        return {
            "people": [one.number for one in story.heroes],
            "day": min(one.day for one in life),
            "doubt": self.doubts[max(weak, key=lambda tie: tie.rank)] if weak else None,
            "sentences": story.sentences,
        }

    def _brief(self, event: dict) -> Event:
        return Event(
            event["number"],
            event["type"],
            event["date_min"],
            event["date_max"],
            event["sure"],
            event["when"],
            event["spot"] and self.places[event["spot"]],
            event["description"],
            event["proof"],
        )


def _by_fact(events: Iterable[dict]) -> list[Told]:
    """Those of a fact follow one another."""
    return [Told([*those]) for _, those in groupby(events, lambda one: one["fact"])]


def _read_children(lines: Lines) -> Iterator[tuple[str, tuple[str, str], str]]:
    """Those born to both, as the ancestry has it, with the weakest of the two links."""
    for child, links in lines.parents.items():
        if len(links) == 2 and not any("adopted" in one for one in links.values()):
            both = links["father"]["person"], links["mother"]["person"]
            if both[0] != both[1]:
                proofs = (one["proof"] for one in links.values())
                yield child, both, max(proofs, key=PROOFS.index)


def _find_birth(life: Iterable[Told]) -> Told | None:
    """Or their baptism, when nothing dates the birth."""
    kinds = [*BIRTHS]
    births = [one for one in life if one.versions[0]["type"] in kinds]
    return min(
        births, key=lambda one: kinds.index(one.versions[0]["type"]), default=None
    )


def _in_life(life: Iterable[Told]) -> list[Told]:
    """As on their page: the birth, the life, the death, then what came after."""
    life = [*life]
    ends = {one.versions[0]["type"]: one.versions[0]["date_max"] for one in life}
    # The last day they can have died on.
    gone = next((ends[kind] for kind in DEATHS if ends.get(kind)), "9999")

    def when(one: Told) -> tuple[int, str]:
        kind, first = one.versions[0]["type"], one.versions[0]["date_min"]
        if kind == "Birth":
            return 0, ""
        if kind in DEATHS:
            return 2, str([*DEATHS].index(kind))
        return 3 if kind == "Probate" or (first or "") > gone else 1, one.day

    return sorted(life, key=when)


# What says so


class Evidence:
    """The citations of each event and the pictures of its record: those of that very
    event, never of another of the same type. Each is given by its index."""

    def __init__(
        self,
        tree: sqlite3.Connection,
        events: Numbers,
        documents: Numbers | None = None,
    ):
        """`documents`: those that are shown for another reason too."""
        citations, sources = Numbers(), Numbers()
        documents = Numbers() if documents is None else documents
        self.cited, self.shown = defaultdict(list), defaultdict(list)
        # The same link can be there many times.
        for event, citation in tree.execute(
            "SELECT event, citation FROM citation_link WHERE event IS NOT NULL"
            " GROUP BY event, citation ORDER BY min(position), min(id)"
        ):
            if event in events:
                self.cited[event].append(citations[citation])
        self.citations = [{}] * len(citations)
        for key, source, page, confidence in tree.execute(
            f"SELECT id, source, {CUT.format('page')}, confidence FROM citation"  # noqa: S608
        ):
            if key in citations:
                self.citations[citations[key]] = {
                    "source": sources[source],
                    "page": short(page),
                    "doubtful": confidence < 2,
                    "documents": self.shown["citation", key],
                }
        self.sources = [{}] * len(sources)
        for key, title in tree.execute(
            f"SELECT id, {CUT.format('title')} FROM source"  # noqa: S608
        ):
            if key in sources:
                self.sources[sources[key]] = {
                    "id": key,
                    "title": short(title),
                    "documents": self.shown["source", key],
                }
        numbers = {"event": events, "citation": citations, "source": sources}
        for kind, wanted in numbers.items():
            for media, owner in tree.execute(
                f"SELECT media, {kind} FROM media_link WHERE {kind} IS NOT NULL"  # noqa: S608
                f" GROUP BY media, {kind} ORDER BY min(position), min(id)"
            ):
                if owner in wanted:
                    self.shown[kind, owner].append(documents[media])
        rows = tree.execute("SELECT id, title, path FROM media")
        found = describe_all(row for row in rows if row["id"] in documents)
        self.documents = sorted(found, key=lambda one: documents[one["id"]])
