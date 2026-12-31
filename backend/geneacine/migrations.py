"""Where the lines moved: from the birth of a parent to that of a child, and in a life.

Nobody recorded the journeys: two places and two dates only say that there was one, some
time between them. A generation without a usable place cuts the line, and is told.
"""

import sqlite3
from array import array
from collections import defaultdict
from collections.abc import Iterator
from itertools import groupby, pairwise
from operator import itemgetter

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .ancestry import (
    BIRTHS,
    CUT,
    DEATHS,
    PROOFS,
    answer,
    read_ancestry,
    read_people,
    short,
)
from .atlas import MIDDLE, read_spots, say_date
from .gaps import place_ancestors
from .living import COUPLE
from .origins import NO_BIRTH, Lines
from .person import SIDES, THEIRS
from .places import parts, plain

router = APIRouter(prefix="/api")

NOTHING = ("people", "places", "events", "trips", "cuts", "branches")


@router.get("/migrations")
def migrations(centre: str | None = None) -> JSONResponse:
    """All of them, whatever the century; the branches are those of this person, or of
    the one at the centre of the tree."""
    empty = {name: [] for name in NOTHING}
    return answer(lambda tree: read_migrations(tree, centre), empty)


def read_migrations(tree: sqlite3.Connection, centre: str | None = None) -> dict | None:
    """People, places and events are given by their index: what is shared is only
    written once. None for an unknown person."""
    found = read_ancestry(tree, centre, named=False)
    if found is None:
        return None
    atlas = Atlas(tree)
    lines = Lines(tree)
    ancestors = found["people"]
    generations, above = place_ancestors(ancestors)
    through = find_branches(ancestors, above, lines)
    people, places, events = Numbers(), Numbers(), Numbers()

    def born(key: str) -> str | None:
        """The event, when it can be put on the map."""
        event = lines.births.get(key, NO_BIRTH).event
        return event if atlas.has(event) else None

    def tell(person: str, start: str, end: str, branches: set[int]) -> dict:
        first, last = _between(atlas.events[start], atlas.events[end])
        return {
            "person": people[person],
            "start": events[start],
            "end": events[end],
            "from": first,
            "to": last,
            "branches": sorted(branches),
        }

    trips = []
    for child, links in lines.parents.items():
        for link in links.values():
            parent = link["person"]
            start, end = born(parent), born(child)
            if start and end and atlas.moved(start, end):
                said = {
                    name: link[name] for name in ("proof", "adopted") if name in link
                }
                # The same parent can reach two branches through different children.
                trip = tell(child, start, end, through[parent] & through[child])
                trips.append(trip | {"parent": people[parent]} | said)
    for person, steps in _read_lives(tree, lines):
        for start, end in pairwise(steps):
            if atlas.moved(start, end):
                trips.append(tell(person, start, end, through[person]))

    generation = {one["id"]: generations[at] for at, one in enumerate(ancestors)}
    cuts = []
    for child in generation:
        for link in lines.parents.get(child, {}).values():
            parent = link["person"]
            if bool(born(child)) == bool(born(parent)):
                continue
            # A hole is told from both of its sides.
            last, lost = (child, parent) if born(child) else (parent, child)
            known = lines.births.get(lost, NO_BIRTH)
            where = atlas.events.get(known.event, {}).get("place")
            cuts.append(
                {
                    "person": people[lost],
                    "last": people[last],
                    "birth": events[born(last)],
                    "before": last == parent,
                    "why": "unmapped" if where else known.missing,
                    "place": places[where] if where else None,
                    "generation": generation[lost],
                    "branches": sorted(through[parent] & through[child]),
                }
            )

    branches = []
    for at, person in read_grandparents(ancestors).items():
        line = [key for key in generation if at in through[key]]
        placed = [key for key in line if born(key)]
        furthest = max(placed, key=generation.get, default=None)
        known = {generation[key] for key in line}
        branches.append(
            {
                "at": at,
                "person": people[person],
                "generations": len(known),
                "empty": len(known - {generation[key] for key in placed}),
                "people": len(line),
                "unplaced": len(line) - len(placed),
                "furthest": furthest
                and {
                    "person": people[furthest],
                    "birth": events[born(furthest)],
                    "generation": generation[furthest],
                },
            }
        )

    known = read_people(tree)
    contested = {one.event for one in lines.births.values() if one.contested}
    told = [atlas.tell(key, places) for key in events]
    return {
        "people": [known[key] for key in people],
        "places": [atlas.places[key] for key in places],
        "events": [
            one | ({"contested": True} if one["id"] in contested else {})
            for one in told
        ],
        "trips": trips,
        "cuts": cuts,
        "branches": branches,
    }


class Numbers(dict):
    """The index of each in a list of the answer, given when it is first asked for."""

    def __missing__(self, key: str) -> int:
        number = self[key] = len(self)
        return number


class Atlas:
    """What happened somewhere, and which places are surely two."""

    def __init__(self, tree: sqlite3.Connection):
        self.places = {one["id"]: one for one in read_spots(tree)}
        self.events = {
            row["id"]: dict(row)
            for row in tree.execute(
                f"SELECT id, {CUT.format('type')} AS type, place, date, date_min,"  # noqa: S608
                " date_max, proof FROM event"
                " WHERE place IS NOT NULL AND proof <> 'candidat'"
            )
        }
        self._names: dict[str, array] = {}

    def names(self, key: str) -> array:
        """The parts of its label, only to be compared: read once, and small to keep."""
        if key not in self._names:
            said = parts(self.places[key]["label"])
            self._names[key] = array("q", (hash(plain(name)) for name in said))
        return self._names[key]

    def has(self, event: str | None) -> bool:
        """Whether it has a place that the map can show."""
        one = self.events.get(event)
        return one is not None and self.places[one["place"]]["latitude"] is not None

    def moved(self, start: str, end: str) -> bool:
        if not (self.has(start) and self.has(end)):
            return False
        one, other = (self.places[self.events[key]["place"]] for key in (start, end))
        point, there = ((at["latitude"], at["longitude"]) for at in (one, other))
        same = point == there or self.names(one["id"]) == self.names(other["id"])
        return not (same or self._holds(one, other) or self._holds(other, one))

    def _holds(self, wide: dict, place: dict) -> bool:
        """A village is not out of its own region: nobody surely moved."""
        if not wide["wide"]:
            return False
        names = self.names(wide["id"])
        whole = wide["region"] is None and wide["country"] == place["country"]
        return whole or self.names(place["id"])[-len(names) :] == names

    def tell(self, key: str, places: Numbers) -> dict:
        one = self.events[key]
        return {
            "id": key,
            "type": short(one["type"]),
            "place": places[one["place"]],
            "date": say_date(one["date"]),
            "from": one["date_min"],
            "to": one["date_max"],
            "proof": one["proof"],
        }


def _between(start: dict, end: dict) -> tuple[str | None, str | None]:
    """The first and the last day it can have been, None on an open side."""
    first, last = start["date_min"], end["date_max"]
    # When the events can only be in reverse order, their open sides reverse too.
    if first and last and first > last:
        return end["date_min"], start["date_max"]
    return (
        first and min(first, end["date_min"] or first),
        last and max(last, start["date_max"] or last),
    )


def read_grandparents(ancestors: list[dict]) -> dict[int, str]:
    """0 to 3 as in the fan, those who are known."""
    found = {}
    for first, role in enumerate(SIDES if ancestors else ()):
        parent = ancestors[ancestors[0][role]["person"]] if role in ancestors[0] else {}
        for second, side in enumerate(SIDES):
            if side in parent:
                found[2 * first + second] = ancestors[parent[side]["person"]]["id"]
    return found


def find_branches(
    ancestors: list[dict], above: list[set[int]], lines: Lines
) -> dict[str, set[int]]:
    """The grandparents that each comes through. A brother of an ancestor is of the same
    branch, and so are all who descend from him."""
    found = defaultdict(set)
    for one, branches in zip(ancestors, above, strict=True):
        found[one["id"]] = branches
    for first, role in enumerate(SIDES if ancestors else ()):
        if role in ancestors[0]:
            parent = ancestors[ancestors[0][role]["person"]]["id"]
            found[parent] = found[parent] | {2 * first, 2 * first + 1}
            found[ancestors[0]["id"]] = found[ancestors[0]["id"]] | found[parent]
    for key in lines.order():
        if key not in found:
            links = lines.parents.get(key, {}).values()
            found[key] = set().union(*(found[link["person"]] for link in links))
    return found


def _read_lives(
    tree: sqlite3.Connection, lines: Lines
) -> Iterator[tuple[str, list[str]]]:
    """What is dated and somewhere in the life of each, in its order: one birth, then
    what they did, then one death. A wedding is often at the home of the other."""
    for person, those in groupby(
        tree.execute(
            f"SELECT person, event.id, {CUT.format('type')} AS type, proof, place,"  # noqa: S608
            " date_min, date_max"
            " FROM participant JOIN event ON event.id = event"
            " WHERE person IS NOT NULL AND proof <> 'candidat'"
            f" AND role IN ({', '.join('?' * len(THEIRS))})"
            " AND (event.type = 'Death' OR coalesce(date_min, date_max) IS NOT NULL)"
            f" ORDER BY person, {MIDDLE}, event.id",
            THEIRS,
        ),
        itemgetter(0),
    ):
        # One event can be noted a thousand times for the same person.
        rows = [*{row["id"]: row for row in those}.values()]
        birth = lines.births.get(person, NO_BIRTH).event
        first = [birth] if any(row["id"] == birth for row in rows) else []
        # As on the person's page, a funeral can bound an undated death.
        # Neither the cemetery nor the place of probate is a stop in a life.
        ends = {}
        deaths = (row for row in rows if row["type"] in DEATHS)
        for row in sorted(deaths, key=lambda row: PROOFS.index(row["proof"])):
            ends.setdefault(row["type"], row)
        limits = (ends[kind]["date_max"] for kind in DEATHS if kind in ends)
        over = next(filter(None, limits), "9999")
        between = [
            row["id"]
            for row in rows
            if row["place"]
            and row["type"] not in (*BIRTHS, *DEATHS, *COUPLE, "Probate")
            and (row["date_min"] or "") <= over
        ]
        death = ends.get("Death")
        if death and (death["date_min"] or death["date_max"]):
            between.append(death["id"])
        yield person, [*first, *between]
