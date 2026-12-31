"""What the user changes in the tree, saved as one batch that can be taken back.

Nobody leaves the living by it without having been named: a wrong century is enough for
somebody alive to pass for dead, and to be in what is shared. Nor does anybody stop
being confidential, by an undo no more than by hand.
"""

import json
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from hashlib import sha256

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .ancestry import read_people
from .finds import USER
from .living import living_and_conflicts, presume
from .portraits import writing
from .records import OWNED

NO_PERSON = "Cette personne n’est pas dans l’arbre."
CHANGED = "L’arbre a changé pendant votre saisie. Rien n’est enregistré : comparez."
SAME = "Rien n’a changé : il n’y a rien à enregistrer."
DYING = (
    "Ces personnes ne seraient plus présumées vivantes : rien ne les garderait plus de"
    " ce que vous partagerez. Confirmez pour enregistrer."
)
LIFTING = (
    "Cette fiche ne serait plus confidentielle : elle pourrait de nouveau partir."
    " Confirmez pour enregistrer."
)


class Refused(HTTPException):
    """A 409, with what the screen needs to go on beside the sentence."""

    def __init__(self, said: str, **more):
        super().__init__(409, said)
        self.more = more


async def tell(_: Request, refused: Refused) -> JSONResponse:
    return JSONResponse({"detail": refused.detail} | refused.more, 409)


@contextmanager
def changing(
    why: str,
    response: Response,
    confirmed: Collection[str] = (),
    who: str = USER,
    *,
    lifted: Collection[str] = (),
) -> Iterator[sqlite3.Connection]:
    """A batch of the user. `confirmed` are those that they know will not be presumed
    alive any more, and `lifted` those who will not be confidential any more: one who is
    not among them, and nothing is written."""
    with writing(why, response, who) as tree:
        alive, _ = living_and_conflicts(tree)
        marked = read_marked(tree)
        yield tree
        if not tree.execute(
            "SELECT 1 FROM change JOIN writing USING (batch) LIMIT 1"
        ).fetchone():
            raise HTTPException(422, SAME)
        dead = dying(tree, alive)
        if {one["id"] for one in dead} - {*confirmed}:
            raise Refused(DYING, dead=dead)
        now = read_marked(tree)
        opened = _read_opened(tree, marked - now)
        if {one["id"] for one in opened} - {*lifted}:
            raise Refused(LIFTING, lifted=opened)
        if now - marked:
            # research.py imports news.py, which imports this file.
            from .research import withdraw_hidden

            withdraw_hidden(tree)


def read_marked(tree: sqlite3.Connection) -> set[str]:
    return {key for (key,) in tree.execute("SELECT id FROM person WHERE private")}


def _read_opened(tree: sqlite3.Connection, keys: set[str]) -> list[dict]:
    """Those of `keys` who are still in the tree: one who is gone stays masked."""
    people = read_people(tree) if keys else {}
    return [people[one] for one in sorted(keys & people.keys())]


def dying(tree: sqlite3.Connection, alive: Collection[str]) -> list[dict]:
    """Those who were `alive` before the change and are not presumed so any more."""
    verdicts = presume(tree)
    dead = {one for one in alive if one in verdicts and not verdicts[one].living}
    people = read_people(tree) if dead else {}
    # `rule` is "death" when it is recorded, anything else when presumed.
    return [people[one] | {"rule": verdicts[one].rule} for one in sorted(dead)]


def holds(tree: sqlite3.Connection, table: str, key: str | int) -> bool:
    """Whether a record is attached to it. When it is about somebody confidential, that
    is what keeps it from being read by a distant AI: see deciphering.py."""
    return any(
        tree.execute(f"SELECT 1 FROM {kind} WHERE {table} = ?", (key,)).fetchone()  # noqa: S608
        for kind in {"citation_link", "media_link"} & {*OWNED[table]}
    )


def undo_of(tree: sqlite3.Connection) -> str:
    """What news.py takes to cancel the batch that is open."""
    (number,) = tree.execute("SELECT batch FROM writing").fetchone()
    return f"u{number}"


def version_of(rows: list) -> str:
    return sha256(json.dumps([[*row] for row in rows]).encode()).hexdigest()[:32]


def update(tree: sqlite3.Connection, table: str, key: str | int, new: dict) -> None:
    """The names of the columns come from the code. A row that already says the same is
    not in the log."""
    if new:
        names = ", ".join(f"{name} = :{name}" for name in new)
        tree.execute(f"UPDATE {table} SET {names} WHERE id = :key", new | {"key": key})  # noqa: S608
