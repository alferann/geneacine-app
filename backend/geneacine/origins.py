"""Where the lines of somebody come from: which part of them, and what it rests on.

Each parent weighs a half, however many ancestors are known behind. A line has the area
where its last known ancestor was born, and nothing else says it: a death or a wedding
can come after a journey. What nobody knows stays unknown, and says why.

It speaks of cultures and places, never of blood: an adoption is followed as in the fan.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from functools import cached_property
from graphlib import TopologicalSorter
from heapq import nlargest
from typing import NamedTuple

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import dates
from .ancestry import (
    BIRTHS,
    CUT,
    DEATHS,
    PROOFS,
    answer,
    read_ancestry,
    read_parents,
    read_people,
    short,
)
from .areas import GROUPS, VERSION, Area, find_area, has_names
from .person import SIDES
from .places import plain

router = APIRouter(prefix="/api/origins")

# The links and the births that hold. `connu` is only ever said of a link.
SOLID = ("prouve", "connu")
# Cousins who marry double the paths at each generation: beyond, "many" is enough.
MOST_PATHS = 1_000_000
# A share of the fan that is smaller says nothing of what dominates.
SMALLEST = 1e-6
# No real line has so many areas: a crafted tree would take all the memory.
MOST_AREAS = 200


@router.get("")
def origins(centre: str | None = None) -> JSONResponse:
    """What dominates in each ancestor of this person, or of the one at the centre, and
    where each was born."""
    empty = _table() | {"areas": [], "people": []}
    return answer(lambda tree: read_origins(tree, centre), empty)


@router.get("/person")
def origins_of_person(id: str) -> JSONResponse:
    return answer(lambda tree: read_person_origins(tree, id))


class Birth(NamedTuple):
    area: Area | None
    place: str
    date: str
    proof: str
    # Whether an act says it, and no other act says another area.
    solid: bool
    # Without an area, what is missing: `nothing`, a `lead`, no `place`, or a place
    # whose country is `unlocated`.
    missing: str | None = None
    event: str | None = None
    # Another act, as sure, says another area.
    contested: bool = False


NO_BIRTH = Birth(None, "", "", "", False, "nothing")


class End(NamedTuple):
    """Where a line stops: at somebody, or at a parent of theirs that nobody knows."""

    weight: float
    area: Area | None
    solid: bool
    role: str | None = None


def read_origins(tree: sqlite3.Connection, centre: str | None = None) -> dict | None:
    """None for an unknown person."""
    found = read_ancestry(tree, centre, named=False)
    if found is None:
        return None
    most = {}
    lines = Lines(tree)
    for key, shares in lines.add_up({one["id"] for one in found["people"]}):
        # At most one is more than a half.
        best = next((one for one in shares.items() if one[0] and one[1][0] > 0.5), None)
        most[key] = best, shares.get(None, (0.0,))[0]
    areas: dict[tuple[str, str], int] = {}
    told: list[dict] = []
    people = []

    def show(area: Area) -> int:
        same = _same(area)
        if same not in areas:
            areas[same] = len(told)
            told.append(_tell(area))
        return areas[same]

    for key in (one["id"] for one in found["people"]):
        best, unknown = most[key]
        said = {"area": None, "share": 0.0, "solid": 0.0}
        if best:
            _, (share, solid, area) = best
            said = {"area": show(area), "share": share, "solid": solid}
        born = lines.births.get(key, NO_BIRTH).area
        said |= {"unknown": unknown, "born": born and show(born)}
        people.append({"id": key} | said)
    return _table() | {"areas": told, "people": people}


def read_person_origins(tree: sqlite3.Connection, key: str) -> dict | None:
    """Each share of somebody, and why."""
    known = read_people(tree)
    if key not in known:
        return None
    lines = Lines(tree)
    ways = lines.climb(key)
    people: dict[str, int] = {}
    shown: list[dict] = []

    def show(one: str) -> int:
        """Them, and all those between them and the centre by the closest way."""
        chain = []
        while one not in people:
            chain.append(one)
            if ways[one].child is None:
                break
            one = ways[one].child
        for one in reversed(chain):
            way = ways[one]
            people[one] = len(shown)
            below = {} if way.child is None else {"child": people[way.child]}
            shown.append(known[one] | below | way.link)
        return people[chain[0] if chain else one]

    shares: dict[tuple[str, str] | None, dict] = {}
    # The closest first: they come first in `people` too.
    for one, way in sorted(ways.items(), key=lambda pair: (pair[1].steps, pair[0])):
        for end in lines.ends(one):
            share = way.weight * end.weight
            solid = way.solid * end.weight if end.solid else 0.0
            place = shares.setdefault(
                end.area and _same(end.area),
                {"share": 0.0, "solid": 0.0, "area": end.area, "ends": []},
            )
            place["share"] += share
            place["solid"] += solid
            place["ends"].append(
                {
                    "person": show(one),
                    "share": share,
                    "solid": solid,
                    "paths": way.paths,
                }
                | lines.explain(one, end)
            )
    unknown = shares.pop(None, {"share": 0.0, "ends": []})
    told = [
        _tell(one["area"])
        | {
            "share": one["share"],
            "solid": one["solid"],
            "possible": _possible(one["ends"]),
            "ends": _heaviest(one["ends"]),
        }
        for one in shares.values()
    ]
    born = lines.births.get(key, NO_BIRTH)
    return _table() | {
        "id": key,
        "born": born.area and lines.tell_birth(key) | _tell(born.area),
        "moved": _moved(born.area, [one["area"] for one in shares.values()]),
        "adopted": any("adopted" in way.link for way in ways.values()),
        "shares": sorted(told, key=lambda one: (-one["share"], one["name"])),
        "unknown": {
            "share": unknown["share"],
            "ends": _heaviest(unknown["ends"]),
        },
        "people": shown,
    }


def _table() -> dict:
    """What the interface needs of the table. When it is not `named`, the names of the
    regions were never fetched: they are as the labels say, without any history."""
    return {"version": VERSION, "groups": GROUPS, "named": has_names()}


def _tell(area: Area) -> dict:
    return {
        "name": short(area.name),
        "country": area.country,
        "region": area.region and short(area.region),
        "group": area.group,
        "vague": area.vague,
    }


def _same(area: Area) -> tuple[str, str]:
    return area.country, plain(area.name)


def _possible(ends: list[dict]) -> list[str]:
    """The cultures that a birth there and then does not tell apart."""
    unsure = (one["cultures"] for one in ends if len(one["cultures"]) > 1)
    return [*dict.fromkeys(culture for cultures in unsure for culture in cultures)]


def _heaviest(ends: list[dict]) -> list[dict]:
    return sorted(ends, key=lambda one: -one["share"])


def _apart(one: Area, other: Area) -> bool:
    """Whether they are surely not in the same region."""
    regions = one.region != other.region and not (one.vague or other.vague)
    return one.country != other.country or regions


def _moved(born: Area | None, areas: list[Area]) -> bool:
    """Whether they were born away from all that is known of their lines."""
    return bool(born and areas) and all(_apart(born, one) for one in areas)


class Way(NamedTuple):
    """How somebody is reached from the person at the centre."""

    weight: float
    # The part of it that comes only through links that hold.
    solid: float
    paths: int
    # On the closest path, the best proved one when two are as close.
    steps: int
    doubts: int
    child: str | None
    link: dict


class Lines:
    """The parents and the birth of everybody, each read once."""

    def __init__(self, tree: sqlite3.Connection):
        self.tree = tree
        self.parents = read_parents(tree)

    @cached_property
    def births(self) -> dict[str, Birth]:
        return _read_births(self.tree)

    @cached_property
    def dead(self) -> set[str]:
        """Those whose death is known, for the lines that stop on nothing else."""
        return {
            person
            for (person,) in self.tree.execute(
                "SELECT person FROM participant JOIN event ON event.id = event"
                " WHERE person IS NOT NULL AND role = 'Primary' AND proof <> 'candidat'"
                " AND type IN (SELECT value FROM json_each(?))",
                (json.dumps([*DEATHS]),),
            )
        }

    def ends(self, key: str) -> list[End]:
        """What stops at them: all when no parent is known, a half for each unknown."""
        links = self.parents.get(key, {})
        born = self.births.get(key, NO_BIRTH)
        if not links:
            return [End(1.0, born.area, born.solid)]
        if len(links) == len(SIDES):
            return []
        (role,) = (side for side in SIDES if side not in links)
        (known,) = links.values()
        other = self.births.get(known["person"], NO_BIRTH).area
        # Both born in the same region: the other parent most likely was too.
        stayed = (
            born.area
            and other
            and not born.area.vague
            and _same(born.area) == _same(other)
        )
        return [End(0.5, born.area if stayed else None, False, role)]

    def order(self, keys: set[str] | None = None) -> list[str]:
        """The parents before their children."""
        links = {
            child: [link["person"] for link in links.values()]
            for child, links in self.parents.items()
            if keys is None or child in keys
        }
        found = [*TopologicalSorter(links).static_order()]
        return found + [key for key in keys or () if key not in links]

    def climb(self, centre: str) -> dict[str, Way]:
        """All the ancestors, each once, with the weight of all the ways to them."""
        ways = {centre: Way(1.0, 1.0, 1, 0, 0, None, {})}
        for key in reversed(self.order()):
            if key not in ways:
                continue
            way = ways[key]
            for link in self.parents.get(key, {}).values():
                holds = link["proof"] in SOLID
                other = ways.get(link["person"])
                found = Way(
                    way.weight / 2 + (other.weight if other else 0),
                    (way.solid / 2 if holds else 0) + (other.solid if other else 0),
                    min(way.paths + (other.paths if other else 0), MOST_PATHS),
                    way.steps + 1,
                    way.doubts + (not holds),
                    key,
                    {name: link[name] for name in ("proof", "adopted") if name in link},
                )
                if other and (other.steps, other.doubts) <= (found.steps, found.doubts):
                    found = other._replace(
                        weight=found.weight, solid=found.solid, paths=found.paths
                    )
                ways[link["person"]] = found
        return ways

    def add_up(self, keys: set[str]) -> Iterator[tuple[str, dict]]:
        """The shares of each of them, from those of their parents, which are only kept
        until their last child: a large tree may have many areas."""
        order = [*dict.fromkeys(self.order(keys))]
        left = Counter(
            link["person"]
            for key in order
            for link in self.parents.get(key, {}).values()
        )
        found: dict[str, dict] = {}
        for key in order:
            shares = defaultdict(lambda: (0.0, 0.0, None))
            for end in self.ends(key):
                _add(shares, end.area, end.weight, end.weight if end.solid else 0.0)
            for link in self.parents.get(key, {}).values():
                holds = link["proof"] in SOLID
                for share, solid, area in found[link["person"]].values():
                    if share > SMALLEST:
                        _add(shares, area, share / 2, solid / 2 if holds else 0.0)
                left[link["person"]] -= 1
                if not left[link["person"]]:
                    del found[link["person"]]
            if left[key]:
                found[key] = _heaviest_areas(shares)
            yield key, shares

    def explain(self, key: str, end: End) -> dict:
        """What a line that stops there rests on, or what it lacks."""
        born = self.births.get(key, NO_BIRTH)
        if end.area is None:
            why = "parent" if end.role else born.missing
            said = {"why": why, "dead": key in self.dead}
        else:
            said = {"cultures": end.area.cultures, "sources": end.area.sources}
        return said | {"role": end.role} | self.tell_birth(key)

    def tell_birth(self, key: str) -> dict:
        born = self.births.get(key, NO_BIRTH)
        return {"place": born.place, "date": born.date, "birth": born.proof or None}


def _heaviest_areas(shares: dict) -> dict:
    """What their children inherit. The unknown part always counts."""
    if len(shares) <= MOST_AREAS:
        return shares
    kept = nlargest(MOST_AREAS, shares, key=lambda same: shares[same][0])
    return {same: shares[same] for same in {*kept, None} & shares.keys()}


def _add(shares: dict, area: Area | None, share: float, solid: float) -> None:
    same = area and _same(area)
    before = shares[same]
    shares[same] = before[0] + share, before[1] + solid, area


def _read_births(tree: sqlite3.Connection) -> dict[str, Birth]:
    """The best proved birth or baptism that has a place, for each person."""
    versions = defaultdict(list)
    kinds, proofs = [*BIRTHS], (*PROOFS, "candidat")
    for person, event, kind, proof, date, *days, label, region, country in tree.execute(
        "SELECT person, event.id, event.type, proof, date, date_min, date_max,"  # noqa: S608
        f" {CUT.format('label')}, {CUT.format('region')}, country"
        " FROM participant JOIN event ON event.id = event"
        " LEFT JOIN place ON place.id = place"
        " WHERE person IS NOT NULL AND role = 'Primary'"
        " AND event.type IN (SELECT value FROM json_each(?))"
        " ORDER BY participant.position, participant.id",
        (json.dumps(kinds),),
    ):
        area = None
        if proof == "candidat":
            missing = "lead"
        elif not label:
            missing = "place"
        elif not country:
            missing = "unlocated"
        else:
            missing = None
            area = find_area(label, region, country, *days)
        said = short(dates.say(json.loads(date))) if date else ""
        # What a lead says is told in the leads, not here.
        place = short(label or "") if missing != "lead" else ""
        born = Birth(area, place, said, proof, proof in SOLID, missing, event)
        vague = area is None or area.vague
        rank = area is None, proofs.index(proof), vague, kinds.index(kind)
        versions[person].append((rank, born))
    found = {}
    for person, all_of_them in versions.items():
        rank, best = min(all_of_them, key=lambda one: one[0])
        if best.missing == "lead":
            best = best._replace(date="", proof="")
        elsewhere = best.area and any(
            one.area and _apart(one.area, best.area)
            for other, one in all_of_them
            if other[1] == rank[1]
        )
        found[person] = (
            best._replace(solid=False, contested=True) if elsewhere else best
        )
    return found
