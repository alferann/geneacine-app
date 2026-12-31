"""What nobody knows yet: what is missing about each ancestor, and what was tried.

For the user alone: it speaks of the living too, and no search is ever given it. What a
search is told of the same is in reading.py.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from contextlib import closing
from itertools import compress

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import dates
from .ancestry import (
    BIRTHS,
    CUT,
    DEATHS,
    answer,
    read_ancestry,
    read_parents,
    short,
)
from .application import open_application
from .finds import RESEARCH
from .impossible import find_impossible
from .kinds import name_kind
from .living import living_and_conflicts
from .news import OPEN
from .person import ONCE, SIDES, THEIRS
from .reading import UNTOLD
from .research import OUTSIDE, REMOVED, REPORTS
from .tree import data_folder

router = APIRouter(prefix="/api/gaps")

# Of each kind: the figures are always whole, the lines are for reading.
LINES = 200
# The labels that say that no record was seen, as in the fan.
UNPROVED = ("recit", "sans_source")
LISTS = ("tries", "waiting", "searches")


@router.get("")
def gaps(centre: str | None = None) -> JSONResponse:
    """Those of all the ancestors of this person, or of the one at the centre."""
    noted = Noted()
    empty = {"centre": None, "ancestors": 0, "people": [], "nobody": _tell({})}
    return answer(lambda tree: read_gaps(tree, noted, centre), empty)


@router.get("/person")
def gaps_of_person(id: str) -> JSONResponse:
    noted = Noted(id)
    return answer(lambda tree: read_person_gaps(tree, noted, id))


def read_gaps(
    tree: sqlite3.Connection, noted: "Noted", centre: str | None = None
) -> dict | None:
    """Whoever lacks something, the closest first, each once. None for an unknown
    person. The interface knows their names: it has the ancestry.

    The one at the centre comes with the ancestors, in no branch: a parent of theirs
    that nobody knows would be told nowhere else.
    """
    found = read_ancestry(tree, centre, named=False)
    if found is None:
        return None
    living, _ = living_and_conflicts(tree)
    people, ends, facts = found["people"], _read_ends(tree), _find_unproved(tree)
    odd, _ = find_impossible(tree, read_parents(tree))
    traces = noted.by_person(tree)
    written = dict(tree.execute(WRITTEN, (RESEARCH,)))
    generations, branches = place_ancestors(people)
    lines = []
    for at, one in enumerate(people):
        key = one["id"]
        gaps = _find_gaps(one, ends, key in living, odd)
        unproved = len(facts.get(key, ()))
        if gaps or unproved:
            lines.append(
                {
                    "id": key,
                    "generation": generations[at],
                    "branches": sorted(branches[at]),
                    "living": key in living,
                    "gaps": gaps,
                }
                | _count(
                    traces.get(key, {}),
                    facts=unproved,
                    written=written.get(key, 0),
                )
            )
    return {
        "centre": people[0]["id"] if people else None,
        "ancestors": max(0, len(people) - 1),
        "people": lines,
        "nobody": _tell(traces.get(None, {})),
    }


def read_person_gaps(tree: sqlite3.Connection, noted: "Noted", key: str) -> dict | None:
    """The same of anybody in the tree, in detail."""
    # Without a number, it would be the one at the centre.
    found = read_ancestry(tree, key, named=False) if key else None
    if found is None:
        return None
    living = key in living_and_conflicts(tree)[0]
    unproved = _find_unproved(tree, key)[key]
    odd, _ = find_impossible(tree, read_parents(tree))
    return {
        "id": key,
        "living": living,
        "gaps": _find_gaps(found["people"][0], _read_ends(tree), living, odd),
        "facts": _read_facts(tree, unproved),
    } | _tell(
        noted.by_person(tree).get(key, {}),
        facts=len(unproved),
        written=dict(tree.execute(WRITTEN, (RESEARCH,))).get(key, 0),
    )


def place_ancestors(people: list[dict]) -> tuple[dict[int, int], list[set[int]]]:
    """The closest generation of each, 1 for the centre, and the grandparents that they
    come through: 0 to 3 as in layout.ts, where a parent has the first of their own.
    An ancestor who is there several times is in several branches."""
    above = [
        {role: one[role]["person"] for role in SIDES if role in one} for one in people
    ]
    generations = {0: 1}
    # The closest come first in the ancestry: each is reached by the shortest way.
    for at, parents in enumerate(above):
        for parent in parents.values():
            generations.setdefault(parent, generations[at] + 1)

    branches: list[set[int]] = [set() for _ in people]
    for first, role in enumerate(SIDES if people else ()):
        if (parent := above[0].get(role)) is None:
            continue
        branches[parent].add(2 * first)
        for second, side in enumerate(SIDES):
            branch = 2 * first + second
            left = [above[parent][side]] if side in above[parent] else []
            while left:
                one = left.pop()
                if branch not in branches[one]:
                    branches[one].add(branch)
                    left += above[one].values()
    return generations, branches


# What is missing


# These lists come from the code, and a tuple of words is written the same in SQL.
_THEIRS = f"role IN {THEIRS}"
_ONCE = f"type IN {ONCE}"
_BIRTH, _DEATH = (f"type IN {(*kinds,)}" for kinds in (BIRTHS, DEATHS))

# A date that is only words is still one.
# Read once for each event, and only what is needed: a trapped file can have a date or
# the name of a place as long as a book, on a birth that a crowd shares.
KNOWN_ENDS = f"""
WITH ends AS MATERIALIZED (
    SELECT id, type, proof = 'candidat' AS lead,
        concat(date_min, date_max, date ->> 'text', date ->> 'start', date ->> 'stop')
            <> '' AS dated,
        coalesce(place IN (SELECT id FROM place WHERE label <> ''), 0) AS placed
    FROM event WHERE {_BIRTH} OR {_DEATH}
)
SELECT person, iif({_BIRTH}, 'birth', 'death') AS end, max(lead), max(NOT lead),
    max(NOT lead AND dated), max(NOT lead AND placed)
FROM participant JOIN ends AS event ON event.id = participant.event
WHERE person IS NOT NULL AND role = 'Primary' GROUP BY person, end
"""  # noqa: S608
# The events that no record proves, each with somebody who lived it. Those of ONCE are
# versions of one fact: the best proved speaks for all, and `min` finds it, as the
# labels are in the order of the alphabet.
UNPROVED_FACTS = f"""
WITH theirs (person, event, own) AS (
    SELECT person, event, role = 'Primary' FROM participant
    WHERE person IS NOT NULL AND {_THEIRS}
    UNION ALL SELECT father, event, 0 FROM participant JOIN family ON family.id = family
    WHERE father IS NOT NULL AND {_THEIRS}
    UNION ALL SELECT mother, event, 0 FROM participant JOIN family ON family.id = family
    WHERE mother IS NOT NULL AND {_THEIRS}
)
SELECT person, event.id, min(proof) FROM theirs JOIN event ON event.id = theirs.event
WHERE proof <> 'candidat' AND ? IN (person, '')
GROUP BY person, iif(own AND {_ONCE}, type, event.id)
HAVING min(proof) IN {UNPROVED}
"""  # noqa: S608


def _read_ends(tree: sqlite3.Connection) -> dict[tuple[str, str], set[str]]:
    """What is known of the birth and of the death of each: `there`, `dated` and
    `placed`, or only a `lead`. A baptism is worth a birth, and a burial a death: often
    nothing else was ever written."""
    names = ("lead", "there", "dated", "placed")
    return {
        (person, end): {*compress(names, flags)}
        for person, end, *flags in tree.execute(KNOWN_ENDS)
    }


def _find_unproved(tree: sqlite3.Connection, key: str = "") -> dict[str, list[str]]:
    """The events of everybody, or of this person."""
    found = defaultdict(list)
    for person, event, _ in tree.execute(UNPROVED_FACTS, (key,)):
        found[person].append(event)
    return found


def _read_facts(tree: sqlite3.Connection, events: list[str]) -> list[dict]:
    found = tree.execute(
        f"SELECT event.id, {CUT.format('event.type')} AS type, proof, date,"  # noqa: S608
        f" {CUT.format('label')} AS place FROM event"
        " LEFT JOIN place ON place.id = event.place"
        " WHERE event.id IN (SELECT value FROM json_each(?))"
        " ORDER BY date_min IS NULL, date_min, event.id LIMIT ?",
        (json.dumps(events), LINES),
    )
    return [
        dict(row)
        | {
            "type": short(row["type"]),
            "date": short(dates.say(json.loads(row["date"]))) if row["date"] else "",
            "place": short(row["place"] or ""),
        }
        for row in found
    ]


def _find_gaps(one: dict, ends: dict, living: bool, odd: dict) -> dict[str, list[str]]:
    """By kind, what is missing about somebody of the ancestry, and `odd`: the dates
    that cannot be, in words. The one who may be alive has no death to look for."""
    found = defaultdict(list)
    if one["id"] in odd:
        found["odd"] = odd[one["id"]]
    for role in SIDES:
        if role not in one:
            lead = role in one.get("possible", ())
            found["lead" if lead else "absent"].append(role)
        elif one[role]["proof"] in UNPROVED:
            found["unproved"].append(role)
    for end in ("birth", "death"):
        if end == "death" and living:
            continue
        known = ends.get((one["id"], end), ())
        if "there" not in known:
            found["lead" if "lead" in known else "absent"].append(end)
            continue
        for said, missing in (("dated", "undated"), ("placed", "unplaced")):
            if said not in known:
                found[missing].append(end)
    return found


# What was tried


# In the journal of the tree: how many searches wrote about somebody. What the user
# cancelled since counts too: somebody looked, and « Quoi de neuf » says the rest.
WRITTEN = """
WITH told AS MATERIALIZED (
    SELECT who, record, record_id FROM change JOIN batch ON batch.id = change.batch
    WHERE who LIKE ? || ' %'
), about (who, person) AS (
    SELECT who, record_id FROM told WHERE record = 'person'
    UNION ALL SELECT who, person FROM told JOIN name ON name.id = record_id
    WHERE record = 'name'
    UNION ALL SELECT who, person FROM told JOIN child ON child.id = record_id
    WHERE record = 'child'
    UNION ALL SELECT who, person FROM told JOIN participant ON event = record_id
    WHERE record = 'event'
    UNION ALL SELECT who, father FROM told JOIN participant ON event = record_id
    JOIN family ON family.id = participant.family WHERE record = 'event'
    UNION ALL SELECT who, mother FROM told JOIN participant ON event = record_id
    JOIN family ON family.id = participant.family WHERE record = 'event'
)
SELECT person, count(DISTINCT who) FROM about WHERE person IS NOT NULL GROUP BY person
"""


class Noted:
    """What application.sqlite has of all the searches, or of those about one person,
    the last first, read at once: the base is free while the tree is read."""

    def __init__(self, key: str | None = None):
        self.rows: dict[str, list[sqlite3.Row]] = {name: [] for name in LISTS}
        data = data_folder()
        # Opening it would create it.
        if not (data / "application.sqlite").exists():
            return
        with closing(open_application(data)) as base:
            base.row_factory = sqlite3.Row
            base.execute("BEGIN")
            tried = f"{CUT.format('place')} AS place, {CUT.format('sought')} AS sought"
            asked = f"kind, why, {CUT.format('said')} AS said, {OPEN} AS open"
            for name, table, said in (
                ("tries", "searched", f"{tried}, answered, kind, found"),
                ("waiting", "waiting", f"{asked}, substr(address, 1, 2000) AS address"),
            ):
                # When nobody is named, it is about the one that its search was about.
                whom = (
                    f"coalesce({table}.person, (SELECT person FROM research"  # noqa: S608
                    f" WHERE session = replace({table}.session, ?1, '')))"
                )
                own = (
                    "NOT EXISTS (SELECT 1 FROM research AS its"  # noqa: S608
                    f" WHERE its.session = {table}.session"
                    f" AND its.person IS NOT {whom})"
                )
                self.rows[name] = base.execute(
                    f"SELECT id, made_at AS at, {said}, {whom} AS person, {own} AS own"  # noqa: S608
                    f" FROM {table}"
                    f" WHERE ?2 IS NULL OR {whom} = ?2 ORDER BY id DESC",
                    (UNTOLD, key),
                ).fetchall()
            self.rows["searches"] = base.execute(
                f"SELECT id, made_at AS at, person, {CUT.format('question')}"  # noqa: S608
                " AS question, state, session IS NOT NULL AS started,"
                f" {CUT.format(REPORTS)} AS report, ended_at AS ended, asks,"
                " of_climb, report IN (?2, ?3) AS removed"
                " FROM research WHERE ?1 IS NULL OR person = ?1 ORDER BY id DESC",
                (key, REMOVED, OUTSIDE),
            ).fetchall()

    def by_person(self, tree: sqlite3.Connection) -> dict[str | None, dict[str, list]]:
        """Under None, what says nobody, or somebody who left the tree.

        `own` are the tries of the searches about that very person, or from before the
        queue: what another search says of them ends nobody."""
        known = {key for (key,) in tree.execute("SELECT id FROM person")}
        found = defaultdict(lambda: {name: [] for name in (*LISTS, "own")})
        seen = set()
        own = [row for row in self.rows["tries"] if row["own"]]
        for name, rows in (*self.rows.items(), ("own", own)):
            for row in rows:
                person = row["person"] if row["person"] in known else None
                if name in ("tries", "own"):
                    # The same request on the same site: only its last answer counts.
                    said = (row["place"], row["sought"])
                    # Two people who left the tree still had their own searches.
                    asked = (
                        name,
                        row["person"],
                        name_kind(row["kind"], row["sought"]),
                        *(" ".join(one.casefold().split()) for one in said),
                    )
                    if asked in seen:
                        continue
                    seen.add(asked)
                found[person][name].append(row)
        return found


def _empty(tries: Iterable[sqlite3.Row]) -> list[sqlite3.Row]:
    """Not those that found what they looked for: the tree has it, or a report."""
    return [one for one in tries if not one["found"]]


def _count(traces: dict[str, list], **more: int) -> dict:
    """The figures, but the zeros. `noted` is false when nothing says that anybody
    looked, which is not that nobody did."""
    tries, waiting, searches = (traces.get(name, ()) for name in LISTS)
    tries = _empty(tries)
    answered = sum(one["answered"] for one in tries)
    counts = more | {
        "searched": answered,
        "unanswered": len(tries) - answered,
        "waiting": sum(one["open"] for one in waiting),
        "searches": len(searches),
    }
    started = any(one["started"] for one in searches)
    # Set aside before they began, they are not to come either.
    counts["shelved"] = sum(
        one["state"] == "de_cote" and not one["started"] for one in searches
    )
    return {
        "counts": {name: count for name, count in counts.items() if count},
        "noted": bool(tries or waiting or started or more.get("written")),
    }


def _tell(traces: dict[str, list], **more: int) -> dict:
    """The figures, then the last lines of each kind."""
    tries, waiting, searches = (traces.get(name, []) for name in LISTS)
    waiting = [one for one in waiting if one["open"]]
    return _count(traces, **more) | {
        "tries": _lines(_empty(tries), "at", "place", "sought", "answered"),
        "waiting": _lines(waiting, "id", "at", "kind", "why", "said", "address"),
        "searches": _lines(
            searches, "id", "at", "question", "state", "started", "report", "ended"
        ),
    }


def _lines(rows: list[sqlite3.Row], *names: str) -> list[dict]:
    """What a search wrote is only text: short, and shown as it is."""
    texts = ("place", "sought", "said", "question", "report")
    return [
        {name: short(row[name]) if name in texts else row[name] for name in names}
        for row in rows[:LINES]
    ]
