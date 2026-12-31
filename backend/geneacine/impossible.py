"""The dates that cannot be: an age that nobody reaches, a child of a dead mother.

One of them is a mistake, and nobody knows which: it is something to check, in « Ce que
nous ne savons pas encore », and never a remarkable fact. Only what no day that the tree
allows can make true is there: a vague date is given all its margin.
"""

import sqlite3
from collections import defaultdict

from .ancestry import BIRTHS, DEATHS
from .living import LIFE, OLDEST, YOUNGEST
from .stories import count_years

# The first and the last day that something can have been, None on an open side.
type Days = tuple[str | None, str | None]


def find_impossible(
    tree: sqlite3.Connection, parents: dict[str, dict[str, dict]]
) -> tuple[dict[str, list[str]], set[str]]:
    """What to check of each, in the words of the interface; then all those whose dates
    are in doubt by it. `parents` are those of ancestry.read_parents()."""
    births, deaths = _read_ends(tree, (*BIRTHS,)), _read_ends(tree, (*DEATHS,))
    found: dict[str, list[str]] = defaultdict(list)
    doubted = set()
    for person in births.keys() & deaths.keys():
        least = _least(births[person], deaths[person])
        if least is not None and least > LIFE:
            found[person].append(f"une vie d’au moins {least} ans")
        elif _before(deaths[person], births[person]):
            found[person].append("un décès avant la naissance")
    for child, links in parents.items():
        for role, link in links.items():
            parent = link["person"]
            if child not in births or "adopted" in link:
                continue
            said = _check(role, births.get(parent), deaths.get(parent), births[child])
            if said:
                found[child].append(said)
                doubted.add(parent)
    return dict(found), doubted | found.keys()


def _check(role: str, birth: Days | None, death: Days | None, child: Days) -> str:
    who, dead = ("un père", "mort") if role == "father" else ("une mère", "morte")
    if birth:
        least, after = _least(birth, child), _least(child, birth)
        if least is not None and least > OLDEST[role]:
            return f"{who} d’au moins {least} ans à la naissance"
        if after is not None and after >= 0:
            return f"{who} né{'' if role == 'father' else 'e'} après son enfant"
        if birth[0] and child[1] and count_years(birth[0], child[1]) < YOUNGEST:
            return f"{who} de moins de {YOUNGEST} ans à la naissance"
    # A father can die before; and a baptism, wait for some months.
    years = _least(death, child) if death else None
    return (
        f"{who} {dead} plus d’un an avant la naissance" if years and years > 0 else ""
    )


def _least(start: Days, end: Days) -> int | None:
    """The fewest years that can be between them, negative when they are reversed."""
    return count_years(start[1], end[0]) if start[1] and end[0] else None


def _before(one: Days, other: Days) -> bool:
    return bool(one[1] and other[0] and one[1] < other[0])


def _read_ends(tree: sqlite3.Connection, kinds: tuple[str, ...]) -> dict[str, Days]:
    """The birth, or else the baptism; the death, or else the burial. Of two versions,
    all the days that one of them allows."""
    found: dict[str, tuple[int, Days]] = {}
    for person, kind, first, last in tree.execute(
        "SELECT person, type, date_min, date_max FROM participant"  # noqa: S608
        " JOIN event ON event.id = event WHERE person IS NOT NULL"
        f" AND role = 'Primary' AND proof <> 'candidat' AND type IN {kinds}"
        # "12 MAR 93" is of nobody knows which century.
        " AND coalesce(date_min, date_max) >= '0100'"
    ):
        rank = kinds.index(kind)
        best, days = found.get(person, (len(kinds), (None, None)))
        if rank < best:
            found[person] = rank, (first, last)
        elif rank == best:
            low = first and days[0] and min(first, days[0])
            high = last and days[1] and max(last, days[1])
            found[person] = rank, (low, high)
    return {person: days for person, (_, days) in found.items()}
