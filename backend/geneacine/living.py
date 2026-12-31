"""Who may still be alive: the only place in the app that decides it.

A living person never goes in an export to share, though a search may be about them and
an AI reads their documents. So a doubt always answers "living". Dead: a
death or a burial is recorded, or they were born more than LIFE years ago at the very
latest. That latest birth comes from, in this order, their birth, their first other
event, then their closest dated relatives.

Dates that cannot all be true prove nothing, neither of those they are about nor of
those between them: one is wrong, and nobody knows which. Except, by the user's choice,
a birth of their own written more than LIFE years ago: they are presumed dead, and the
verdict says that the dates contradict each other. It still says nothing of the others.

Whoever is dead by another rule than "death" is only presumed so: that is computed each
time, never written in the tree.
"""

import sqlite3
from calendar import isleap
from collections import defaultdict
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import date as Day
from typing import NamedTuple

LIFE = 110
# The most years between the births of two partners.
GAP = 60
# How old a parent by birth is when a child is born. Fathers of 90 exist, but one is far
# more often a mistake.
YOUNGEST = 12
OLDEST = {"mother": 60, "father": 80}
# How many links to follow up to a date. A contradiction is looked for much further.
LINKS = 4
FARTHEST = 100
# How many links to read at most, many times what a true tree needs: beyond, all dates
# count as contradictory rather than let a trapped tree hold the server.
WORK = 500_000
DEATHS = {"Death", "Burial", "Cremation"}
# What makes a couple of two people, even without a child of both.
COUPLE = (
    *("Marriage", "Marriage Banns", "Marriage Contract", "Marriage License"),
    *("Marriage Settlement", "Alternate Marriage", "Engagement"),
    *("Divorce", "Divorce Filing", "Annulment"),
)
# A day is counted in months of 31 days: only made to be compared, a year later is
# always the same day of the next year.
YEAR = 12 * 31


@dataclass(frozen=True)
class Verdict:
    living: bool
    # death, birth, event, relative, conflict or unknown
    rule: str
    born_by: str | None = None  # the last day they can be born on
    event: str | None = None  # the event that says so
    through: tuple[str, ...] = ()  # the relatives that lead to it, closest first
    conflict: bool = False  # presumed dead by a birth that other dates contradict

    @property
    def why(self) -> str:
        """For the user. Identifiers only, so that it can be logged."""
        if self.rule == "death":
            return f"Décès ou inhumation enregistré ({self.event})."
        if self.rule == "conflict":
            return (
                "Présumé vivant : ses dates et celles de ses proches se contredisent."
            )
        if self.rule == "unknown":
            return "Présumé vivant : aucune date utilisable, même chez ses proches."
        path = " > ".join((*self.through, self.event))
        born = f"naissance au plus tard le {self.born_by} ({path})"
        if self.living:
            return f"Présumé vivant : {born}, il y a {LIFE} ans ou moins."
        why = f"Présumé décédé : {born}, il y a plus de {LIFE} ans."
        return f"{why} Des dates se contredisent." if self.conflict else why


class _Link(NamedTuple):
    """Somebody is born from `least` to `most` years after somebody else."""

    key: str
    least: int
    most: int


class _Bound(NamedTuple):
    """The last day somebody can be born on, and where that comes from."""

    day: int
    event: str
    through: tuple[str, ...] = ()
    rule: str = "relative"
    # Without the years taken off a parent: what the other relatives start from.
    cautious: int = 0
    climbing: bool = True


@dataclass
class _Person:
    death: str | None = None
    births: list[sqlite3.Row] = field(default_factory=list)
    first_event: sqlite3.Row | None = None  # earliest upper bound outside births
    # The first day their own events let them be born on.
    born_from: int | None = None
    links: list[_Link] = field(default_factory=list)


def presume(
    tree: sqlite3.Connection,
    today: Day | None = None,
    *,
    hidden: Collection[str] = (),
    apart: Collection[str] = (),
) -> dict[str, Verdict]:
    """The verdict on everybody at once: one depends on the others. Or what it would be
    without the events that are `hidden`, nor the relatives of those set `apart`."""
    people = _read(tree, hidden, apart)
    own = {key: bound for key, one in people.items() if (bound := _own(one))}
    conflicts = _conflicts(people, own)
    bounds = {key: bound for key, bound in own.items() if key not in conflicts}
    for _ in range(LINKS):
        # All of a step before the next one, so that the closest relatives decide.
        bounds |= {
            key: bound
            for key, person in people.items()
            if key not in bounds and key not in conflicts
            if (bound := _from_relatives(person, bounds))
        }

    # Of those whose dates contradict each other, only their own birth can be used.
    bounds |= {key: own[key] for key in conflicts & own.keys()}
    limit = _number((today or Day.today()).isoformat()) - LIFE * YEAR
    return {
        key: _verdict(person, key in conflicts, bounds.get(key), limit)
        for key, person in people.items()
    }


def living_and_conflicts(tree: sqlite3.Connection) -> tuple[set[str], set[str]]:
    """Who is presumed living, and who is presumed dead despite conflicting dates."""
    verdicts = presume(tree)
    return (
        {key for key, one in verdicts.items() if one.living},
        {key for key, one in verdicts.items() if one.conflict},
    )


def _verdict(
    person: _Person, conflict: bool, bound: _Bound | None, limit: int
) -> Verdict:
    if person.death:
        return Verdict(False, "death", event=person.death)
    living = bound is None or bound.day >= limit
    if conflict and (living or bound.rule != "birth"):
        return Verdict(True, "conflict")
    if bound is None:
        return Verdict(True, "unknown")
    day = _day(bound.day)
    return Verdict(living, bound.rule, day, bound.event, bound.through, conflict)


def _own(person: _Person) -> _Bound | None:
    births = person.births
    if births and all(birth["date_max"] for birth in births):
        # Two births recorded: one of them is wrong, maybe the older one.
        last, rule = max(births, key=lambda birth: birth["date_max"]), "birth"
    elif person.first_event is not None:
        # Whatever happened to them, they were born before.
        last, rule = person.first_event, "event"
    else:
        return None
    day = _number(last["date_max"])
    return _Bound(day, last["id"], (), rule, cautious=day)


def _from_relatives(person: _Person, bounds: dict[str, _Bound]) -> _Bound | None:
    """What the closest of them say, the oldest first."""
    found = []
    for link in person.links:
        if near := bounds.get(link.key):
            # How long after the relative this one can be born.
            years = -link.least
            # From child to parent only: a mistake there would reach everybody else.
            climbing = near.climbing and years < 0
            cautious = near.cautious + max(0, years) * YEAR
            day = near.day + years * YEAR if climbing else cautious
            path = (link.key, *near.through)
            found.append(_Bound(day, near.event, path, "relative", cautious, climbing))
    return min(found, default=None)


def _conflicts(people: dict[str, _Person], own: dict[str, _Bound]) -> set[str]:
    """Those who should be born both before a day and after it.

    Everybody on the way from one date to another that it contradicts is among them.
    """
    latest = {key: bound.day for key, bound in own.items()}
    # A recorded birth decides the verdict, but an event before it is still
    # impossible. Use the tighter bound only when looking for contradictions.
    for key, bound in own.items():
        event = people[key].first_event
        if bound.rule == "birth" and event is not None:
            latest[key] = min(bound.day, _number(event["date_max"]))
    # Backwards in time, the same search finds the first day that they can be born on.
    earliest = {
        key: -person.born_from
        for key, person in people.items()
        if person.born_from is not None
    }
    endless = _spread(people, latest, lambda link: link.most)
    endless |= _spread(people, earliest, lambda link: -link.least)
    return endless | {
        key for key in latest.keys() & earliest.keys() if -earliest[key] > latest[key]
    }


def _spread(
    people: dict[str, _Person], days: dict[str, int], years: Callable[[_Link], int]
) -> set[str]:
    """Lower each day to what the relatives allow, as far as it goes.

    Gives those for whom it never ends: their links alone are impossible. Everybody
    when it is too much work.
    """
    changed, endless = set(days), set()
    work = WORK
    for step in range(2 * FARTHEST):
        lowered = set()
        for key in changed:
            work -= len(people[key].links)
            if work < 0:
                return set(people)
            for link in people[key].links:
                day = days[key] + years(link) * YEAR
                if link.key not in days or day < days[link.key]:
                    days[link.key] = day
                    lowered.add(link.key)
        changed = lowered
        if not changed:
            break
        if step >= FARTHEST:
            endless |= changed
    return endless


def _read(
    tree: sqlite3.Connection, hidden: Collection[str], apart: Collection[str]
) -> dict[str, _Person]:
    people = {key: _Person() for (key,) in tree.execute("SELECT id FROM person")}
    couples = set()
    for event in tree.execute(
        # Cut: everybody at the event keeps its row, and no known type is as long.
        "SELECT event.id, substr(event.type, 1, 100) AS type, proof,"
        # "12 MAR 93" is of nobody knows which century, nor "about 99", up to 109.
        " iif(date_min < '0100', NULL, date_min) AS date_min,"
        " iif(date_max < '0110', NULL, date_max) AS date_max, role, person,"
        " family, father, mother FROM participant"
        " JOIN event ON event.id = participant.event"
        " LEFT JOIN family ON family.id = participant.family"
        " ORDER BY event.id"
    ):
        if event["id"] in hidden:
            continue
        for key in filter(None, (event["person"], event["father"], event["mother"])):
            _add_event(people[key], event)
        if event["type"] in COUPLE and event["proof"] != "candidat":
            couples.add(event["family"])

    def link(older: str, younger: str, least: int, most: int) -> None:
        if older in apart or younger in apart:
            return
        people[older].links.append(_Link(younger, least, most))
        people[younger].links.append(_Link(older, -most, -least))

    children = defaultdict(list)
    for family, child, role, parent in _births(tree):
        link(parent, child, YOUNGEST, OLDEST[role])
        children[family, child].append(parent)
    couples |= {family for (family, _), both in children.items() if len(both) == 2}
    for family, father, mother, kind, childless in tree.execute(
        "SELECT id, father, mother, type,"
        " NOT EXISTS (SELECT 1 FROM child WHERE family = family.id) FROM family"
        " WHERE father IS NOT NULL AND mother IS NOT NULL"
    ):
        # The father that somebody may have had says nothing of their mother.
        if family in couples or kind != "Unknown" or childless:
            link(father, mother, -GAP, GAP)
    return people


def _births(tree: sqlite3.Connection) -> list[tuple[str, str, str, str]]:
    """The family, the child, the role and the parent of each birth without a doubt.

    Adoption and marriage make parents of any age, and a candidate may be nobody. Of
    two fathers, one at least is not the father: neither says anything.
    """
    found = tree.execute(
        "SELECT family, person, 'father', father, father_relation FROM child"
        " JOIN family ON family.id = child.family WHERE father IS NOT NULL"
        " AND father_relation IN ('Birth', 'Unknown') AND father_proof <> 'candidat'"
        " UNION ALL"
        " SELECT family, person, 'mother', mother, mother_relation FROM child"
        " JOIN family ON family.id = child.family WHERE mother IS NOT NULL"
        " AND mother_relation IN ('Birth', 'Unknown') AND mother_proof <> 'candidat'"
    ).fetchall()
    versions = defaultdict(set)
    for _, child, role, parent, _ in found:
        versions[child, role].add(parent)
    return [
        (family, child, role, parent)
        for family, child, role, parent, relation in found
        if relation == "Birth" and len(versions[child, role]) == 1
    ]


def _add_event(person: _Person, event: sqlite3.Row) -> None:
    # A witness, or a namesake's record, proves nothing old: it only raises doubts.
    theirs = event["role"] in ("Primary", "Family") and event["proof"] != "candidat"
    birth = theirs and event["person"] and event["type"] == "Birth"
    if birth:
        person.births.append(event)
    elif theirs:
        if event["date_max"] and (
            person.first_event is None
            or event["date_max"] < person.first_event["date_max"]
        ):
            person.first_event = event
        if event["person"] and event["type"] in DEATHS:
            person.death = person.death or event["id"]
    if event["date_min"]:
        first = _number(event["date_min"]) - (0 if birth else LIFE * YEAR)
        person.born_from = max(first, person.born_from or first)


def _number(day: str) -> int:
    year, month, day = map(int, day.split("-"))
    return year * YEAR + (month - 1) * 31 + day - 1


def _day(number: int) -> str:
    year, rest = divmod(number, YEAR)
    year = min(max(year, 1), 9999)
    if rest == 59 and not isleap(year):  # 29 February
        rest = 62
    return f"{year:04}-{rest // 31 + 1:02}-{rest % 31 + 1:02}"
