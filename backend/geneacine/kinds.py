"""The kinds of act that somebody can be in: which are to be expected, and what became
of each. One table for what a search is told, and for when somebody is finished.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date as Day
from typing import NamedTuple

from .ancestry import BIRTHS, DEATHS
from .living import LIFE, presume
from .person import THEIRS
from .spelling import fold

FOUND, NOTHING, AGAIN, TO_SEEK = "trouvee", "rien", "a_refaire", "a_chercher"


class Life(NamedTuple):
    """In years. What is unknown rules nothing out."""

    sex: str = "U"
    living: bool = True
    first: int | None = None  # they were not born before
    by: int | None = None  # nor after
    last: int = 9999  # they were dead after

    def reached(self, age: int) -> bool:
        return self.first is None or self.last - self.first >= age

    def born(self, start: int, end: int, *, age: int = 0) -> bool:
        """Could one birth year fit both the period and the age required?"""
        earliest = max(start, self.first or start)
        return earliest <= min(end, self.by or end, self.last - age)


class Kind(NamedTuple):
    said: str
    # The facts of the tree that are one, once they are proved.
    facts: tuple[str, ...]
    # The words that name it, in a request that does not say its kind.
    words: tuple[str, ...]
    expected: Callable[[Life], bool]


# The years are those of what can be online, roughly, in all the countries.
KINDS = {
    "naissance": Kind(
        "naissance ou baptême",
        (*BIRTHS,),
        ("naissance", "bapteme"),
        lambda _: True,
    ),
    "mariage": Kind(
        "mariage ou bans",
        ("Marriage", "Marriage Banns", "Marriage License", "Alternate Marriage"),
        ("mariage", "bans"),
        lambda life: life.reached(15),
    ),
    "deces": Kind(
        "décès ou inhumation",
        (*DEATHS,),
        ("deces", "inhumation", "sepulture"),
        lambda life: not life.living,
    ),
    "recensement": Kind(
        "recensement",
        ("Census",),
        ("recensement",),
        lambda life: life.last >= 1790 and life.born(0, 1950),
    ),
    "armee": Kind(
        "armée : tirage au sort, registre matricule, contrôle des troupes",
        ("Military Service",),
        ("matricule", "matricules", "militaire", "militaires", "conscription"),
        lambda life: life.sex == "M" and life.born(1680, 1925, age=18),
    ),
    "notaire": Kind(
        "notaire : contrat de mariage, testament, succession",
        ("Marriage Contract", "Marriage Settlement", "Will", "Probate"),
        ("contrat", "notaire", "testament", "succession"),
        lambda life: not life.living and life.reached(18),
    ),
    "presse": Kind(
        "presse et avis de décès",
        (),
        ("presse", "journal", "journaux", "avis"),
        lambda life: life.last >= 1750,
    ),
    "cimetiere": Kind(
        "cimetière : tombe, concession",
        (),
        ("cimetiere", "tombe", "concession"),
        lambda life: not life.living and life.last >= 1780,
    ),
    "arbres": Kind(
        "arbres en ligne, comme indices seulement",
        (),
        ("arbre", "arbres"),
        lambda _: True,
    ),
}
_OF_FACT = {fact: word for word, kind in KINDS.items() for fact in kind.facts}
_NAMED = {name: word for word, kind in KINDS.items() for name in kind.words}
# What can come before the kind: "Acte de naissance", "Son décès".
_BEFORE = {*"acte actes registre registres table tables de des du d".split()}
_BEFORE |= {*"le la les l son sa ses un une".split()}
_PARENTS = {"parents", "pere", "mere"}


def name_kind(kind: str | None, sought: str) -> str | None:
    """The one that a search said, or else the one that its request starts with: those
    made before they said it count too. "Mariage de ses parents" is not their own."""
    if kind:
        return kind
    said = fold(sought[:200]).replace("’", " ").replace("'", " ").split()
    said = [word.strip(",.:;()") for word in said]
    first = next((word for word in said if word not in _BEFORE), None)
    return None if _PARENTS & {*said} else _NAMED.get(first)


def settle(
    life: Life, proved: Collection[str], tries: Iterable[Mapping]
) -> dict[str, str]:
    """What became of each kind that is expected of somebody. `proved` are those that
    the tree has, `tries` what the searches noted, each request once.

    A site that did not answer is said before one that had nothing."""
    noted = defaultdict(set)
    for one in tries:
        how = FOUND if one["found"] else NOTHING if one["answered"] else AGAIN
        noted[name_kind(one["kind"], one["sought"])].add(how)
    for word in proved:
        noted[word].add(FOUND)
    return {
        word: next(
            (how for how in (FOUND, AGAIN, NOTHING) if how in noted[word]), TO_SEEK
        )
        for word, kind in KINDS.items()
        if kind.expected(life)
    }


# As in living.py: "12 MAR 93" is of nobody knows which century.
_ENDS = f"""
WITH ends AS MATERIALIZED (
    SELECT id, type IN {(*BIRTHS,)} AS birth,
        iif(date_min < '0100', NULL, date_min) AS first,
        iif(date_max < '0110', NULL, date_max) AS last
    FROM event WHERE proof <> 'candidat' AND type IN {(*BIRTHS, *DEATHS)}
    AND id NOT IN (SELECT value FROM json_each(?))
)
SELECT person, min(iif(birth, first, NULL)), max(iif(birth, last, NULL)),
    max(iif(birth, NULL, last))
FROM participant JOIN ends ON ends.id = participant.event
WHERE person IS NOT NULL AND role = 'Primary' GROUP BY person
"""  # noqa: S608
# Each event once, then only its short type: a crowd can share it.
_PROVED = f"""
WITH proved AS MATERIALIZED (
    SELECT id, type AS fact FROM event WHERE proof = 'prouve' AND type IN {(*_OF_FACT,)}
    AND id NOT IN (SELECT value FROM json_each(?))
), theirs AS MATERIALIZED (
    SELECT DISTINCT person, family, fact FROM participant
    JOIN proved ON proved.id = participant.event WHERE role IN {THEIRS}
)
SELECT person, fact FROM theirs WHERE person IS NOT NULL
UNION SELECT father, fact FROM theirs JOIN family ON family.id = theirs.family
WHERE father IS NOT NULL
UNION SELECT mother, fact FROM theirs JOIN family ON family.id = theirs.family
WHERE mother IS NOT NULL
"""  # noqa: S608


def read_lives(
    tree: sqlite3.Connection,
    today: Day | None = None,
    *,
    hidden: Collection[str] = (),
    apart: Collection[str] = (),
) -> dict[str, Life]:
    """Of everybody at once, as presume() does."""
    today = today or Day.today()
    ends = {
        person: [day and int(day[:4]) for day in days]
        for person, *days in tree.execute(_ENDS, (json.dumps([*hidden]),))
    }
    sexes = dict(tree.execute("SELECT id, sex FROM person").fetchall())
    verdicts = presume(tree, today, hidden=hidden, apart=apart)
    found = {}
    for key, verdict in verdicts.items():
        first, by, died = ends.get(key, (None, None, None))
        by = int(verdict.born_by[:4]) if verdict.born_by else by
        last = min(filter(None, (died, by and by + LIFE, today.year)))
        found[key] = Life(sexes[key], verdict.living, first, by, last)
    return found


def read_proved(
    tree: sqlite3.Connection, hidden: Collection[str] = ()
) -> dict[str, set[str]]:
    """The kinds of act that prove a fact of the tree, by person."""
    found = defaultdict(set)
    for person, fact in tree.execute(_PROVED, (json.dumps([*hidden]),)):
        found[person].add(_OF_FACT[fact])
    return found
