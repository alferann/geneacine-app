"""What a change of the user would do, told before it is kept, and what the dates say
of it.

A link that no date allows is refused. A date is only told: when two of them are wrong,
one has to be corrected first.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Collection

from fastapi import HTTPException, Response

from . import dates
from .ancestry import read_people
from .living import living_and_conflicts, presume
from .proposal import clashes
from .saving import changing, dying, undo_of
from .tree import LoopError, refuse_loops

# How many are said at once.
MOST = 4
# The events that most lives have; the others are only told by their date.
NAMES = {
    "Birth": "naissance",
    "Baptism": "baptême",
    "Christening": "baptême",
    "Marriage": "mariage",
    "Divorce": "divorce",
    "Census": "recensement",
    "Residence": "résidence",
    "Occupation": "métier",
    "Military Service": "service militaire",
    "Death": "décès",
    "Burial": "inhumation",
    "Will": "testament",
}
IMPOSSIBLE = ("unborn", "dead")
Doubts = dict[tuple, str]


class _Previewed(Exception):
    """Out of the batch: nothing of it is kept."""


def save(
    why: str,
    response: Response,
    confirmed: Collection[str],
    preview: bool,
    put: Callable[[sqlite3.Connection], dict],
    refuse: Callable[[sqlite3.Connection, Doubts], None] = lambda tree, new: None,
) -> dict:
    """`put` changes the tree. With `preview`, what it tells is all that is left."""
    try:
        with changing(why, response, confirmed) as tree:
            before, alive = _read_doubts(tree), living_and_conflicts(tree)[0]
            done = put(tree)
            told = done.pop("told", [])
            now = _read_doubts(tree)
            new = {clash: said for clash, said in now.items() if clash not in before}
            refuse(tree, new)
            if preview:
                doubts = _say(tree, new)
                raise _Previewed(
                    {"told": told[:2], "doubts": doubts, "dead": dying(tree, alive)}
                )
            return done | {"undo": undo_of(tree)}
    except _Previewed as found:
        return found.args[0]


def refuse_impossible(tree: sqlite3.Connection, new: Doubts) -> None:
    try:
        refuse_loops(tree)
    except LoopError as error:
        people = read_people(tree)
        loop = [full_name(people[one]) for one in str(error).split(" > ")]
        why = f"Quelqu’un serait son propre ancêtre : {' > '.join(loop)}."
        raise HTTPException(422, why) from None
    for clash in new:
        if clash[0] in IMPOSSIBLE:
            (why,) = _say(tree, {clash: new[clash]})
            raise HTTPException(422, f"{why} Corrigez d’abord une date.")


def _read_doubts(tree: sqlite3.Connection) -> Doubts:
    """What the searches are told too, by what it is about."""
    found = dict(clashes(tree))
    for key, verdict in presume(tree).items():
        if verdict.conflict or verdict.rule == "conflict":
            why = f"les dates de {key} et de ses proches se contredisent"
            found["conflict", key, key] = why
    return found


def _say(tree: sqlite3.Connection, new: Doubts) -> list[str]:
    people = read_people(tree)
    said = {}
    for clash, why in new.items():
        # The searches are told numbers.
        names = {key: full_name(people[key]) for key in clash[1:3]}
        names |= {key: _name_event(tree, key) for key in clash[3:]}
        why = re.sub(
            "|".join(rf"\b{re.escape(key)}\b" for key in names),
            lambda key, names=names: names[key[0]],
            why,
        )
        said[clash] = f"{why[:1].upper()}{why[1:]}."
    # Everybody on the way from one date to the other: the reason is enough.
    plain = [why for clash, why in said.items() if clash[0] != "conflict"]
    if len(plain) > MOST:
        others = len(plain) - MOST + 1
        plain[MOST - 1 :] = [f"{others} autres dates ne vont pas ensemble."]
    return plain or [*said.values()][:1]


def _name_event(tree: sqlite3.Connection, key: str) -> str:
    """ "mariage (10 janvier 1931)"."""
    kind, date = tree.execute(
        "SELECT type, date FROM event WHERE id = ?", (key,)
    ).fetchone()
    said = NAMES.get(kind, "un événement")
    return f"{said} ({dates.say(json.loads(date))})" if date else said


def full_name(one: dict) -> str:
    said = " ".join(filter(None, (one.get("given"), one.get("surname"))))
    return said or f"quelqu’un sans nom ({one['id']})"
