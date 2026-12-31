"""What is new since the user last looked: a sheet to read, not a list to approve.

A search writes in the tree by itself, and this tells what it wrote. For that, it must

- give all of its batches the same name, `search_name()`;
- note where it looked for nothing with `add_searched`, and what only the user can do
  with `add_waiting`, under the same name;
- take the numbers of its new records from `tree.new_id`;
- ask `undo.refusal` before it writes a link or a fact.

Where the user stopped is in application.sqlite, so that all of their devices agree.
Reading writes nothing: only "Vu" moves it, up to what the sheet showed and no further.
"""

import json
import re
import sqlite3
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from itertools import islice
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse

from .ancestry import answer, ask_tree, short
from .application import open_application
from .bin import is_over
from .finds import (
    IMPORTS,
    KINDS,
    OWNERS,
    REDO,
    RESEARCH,
    TAKEN_BACK,
    UNDO,
    USER,
    Finds,
    Key,
    is_research,
    research_batches,
    sessions_of,
)
from .saving import changing
from .tree import data_folder
from .undo import Exact, Plan

router = APIRouter(prefix="/api/news")

# As SQLite can hold it.
Number = Annotated[int, Query(ge=1, le=2**63 - 1)]
# Of each kind: the figures are always whole, the lines are for reading.
LINES = 60
ROLES = ("father", "mother")
SHEETS = 200
WAITING = ("acte", "fusion", "paiement", "question")
STOPPED = ("refus", "morceaux")
OPEN = "done_at IS NULL AND answer IS NULL"
EMPTY = {"mark": "0-0-0-", "since": None, "new": False, "sheets": 0, "counts": {}}
EMPTY |= {"lines": [], "people": [], "sessions": [], "imports": []}
EMPTY |= {"searched": [], "waiting": [], "unsaid": 0, "yours": []}

NO_SHEET = "Cette fiche n’est plus dans l’historique."
NO_TASK = "Cette tâche n’existe plus."
NOTHING = "Cet ajout n’est pas dans l’arbre."
MOVED = "L’arbre a changé entre-temps. Regardez à nouveau avant de confirmer."
REPLACED = "L’arbre a été remplacé entre-temps. Rouvrez l’application."
TAKEN = "Un ajout plus récent a pris sa place. Rien n’a changé."
LOOP = "Quelqu’un serait son propre ancêtre. Rien n’a changé."


# What a search calls


def search_name(started: datetime) -> str:
    """The `who` of all the batches of one search."""
    return f"{RESEARCH} {started.astimezone(UTC):%Y%m%dT%H%M%S}"


def add_searched(
    base: sqlite3.Connection,
    session: str,
    place: str,
    sought: str,
    person: str | None = None,
    *,
    answered: bool = True,
    kind: str | None = None,
    found: bool = False,
) -> None:
    """It looked there and found nothing, or the site did not answer. `found`, it did
    find this `kind` of act."""
    base.execute(
        "INSERT INTO searched"
        " (made_at, session, person, place, sought, answered, kind, found)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (now(), session, person, place, sought, int(answered), kind, int(found)),
    )


def add_waiting(
    base: sqlite3.Connection,
    session: str,
    kind: str,
    said: str,
    person: str | None = None,
    address: str = "",
    why: str = "",
) -> int:
    """Something that only the user can do: see WAITING. `why` is one of STOPPED, when
    the browser could not do it."""
    return base.execute(
        "INSERT INTO waiting (made_at, session, kind, person, said, address, why)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (now(), session, kind, person, said, address, why),
    ).lastrowid


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# The sheets


class Window:
    """What one sheet covers: after `start`, up to `end` (None for the current one)."""

    def __init__(self, tree: sqlite3.Connection, marks: list[sqlite3.Row], at: int):
        """The sheet at this place in `marks`, or the one after the last."""
        self.end = marks[at] if at < len(marks) else None
        before = marks[at - 1] if at else None
        self.searched = before["searched"] if before else 0
        self.waiting = before["waiting"] if before else 0
        first = tree.execute(
            "SELECT id, made_at, who FROM batch ORDER BY id LIMIT 1"
        ).fetchone()
        # Nobody needs to be told of the whole tree.
        self.start = first["id"] if first and first["who"] in IMPORTS else 0
        self.since = first["made_at"] if self.start else None
        if before:
            self.since = before["seen_at"]
            if _is_there(tree, before):
                last = before["batch"]
            else:
                # An older copy of the tree took its place: the numbers start again.
                last = tree.execute(
                    "SELECT coalesce(max(id), 0) FROM batch WHERE made_at <= ?",
                    (before["made_at"],),
                ).fetchone()[0]
            self.start = max(self.start, last)


def _is_there(tree: sqlite3.Connection, mark: sqlite3.Row) -> bool:
    return (
        mark["batch"] == 0
        or tree.execute(
            "SELECT 1 FROM batch WHERE id = ? AND made_at = ?",
            (mark["batch"], mark["made_at"]),
        ).fetchone()
        is not None
    )


def _marks(base: sqlite3.Connection) -> list[sqlite3.Row]:
    base.row_factory = sqlite3.Row
    return base.execute("SELECT * FROM sheet ORDER BY id").fetchall()


def _read_marks() -> list[sqlite3.Row]:
    with closing(open_application(data_folder())) as base:
        return _marks(base)


class Noted:
    """What application.sqlite has for one sheet, read at once.

    The tree takes longer to read: nobody could sign in or out in the meantime.
    """

    def __init__(self, base: sqlite3.Connection, marks: list, at: int):
        """The sheet at this place in `marks`, or the current one after the last."""
        self.marks, self.at = marks, at
        seen = marks[at] if at < len(marks) else None
        before = marks[at - 1] if at else None
        start = before["searched"] if before else 0
        since = before["waiting"] if before else 0
        self.until = seen["searched"] if seen else _last(base, "searched")
        self.last_task = _last(base, "waiting")
        self.counts = _count_searched(base, start, self.until)
        self.searched = base.execute(
            "SELECT id, made_at AS at, person, substr(place, 1, 501) AS place,"
            " substr(sought, 1, 501) AS sought, answered FROM searched"
            " WHERE id > ? AND id <= ? AND NOT found"
            " ORDER BY answered ASC, id DESC LIMIT ?",
            (start, self.until, LINES),
        ).fetchall()
        # All that still waits, or what an old sheet asked.
        which, values = OPEN, ()
        if seen:
            which, values = "id > ? AND id <= ?", (since, seen["waiting"])
        self.waiting = _read_waiting(base, which, values)
        count, newest = base.execute(
            f"SELECT count(*), coalesce(max(id), 0) FROM waiting WHERE {which}",  # noqa: S608
            values,
        ).fetchone()
        self.unsaid = count - len(self.waiting)
        self.new_task = newest > since


def read_news(
    tree: sqlite3.Connection, base: sqlite3.Connection, sheet: int | None = None
) -> dict | None:
    """The current sheet, or one that was seen. None when it is not there any more."""
    noted = _read_noted(base, sheet)
    return noted and _tell(tree, noted)


def _read_noted(base: sqlite3.Connection, sheet: int | None) -> Noted | None:
    marks = _marks(base)
    at = len(marks)
    if sheet is not None:
        at = next((i for i, one in enumerate(marks) if one["id"] == sheet), -1)
    return None if at < 0 else Noted(base, marks, at)


def _tell(tree: sqlite3.Connection, noted: Noted) -> dict | None:
    marks, at = noted.marks, noted.at
    if at < len(marks) and not _is_there(tree, marks[at]):
        return None
    window = Window(tree, marks, at)
    seen = window.end
    last = seen["batch"] if seen else _last(tree, "batch")
    batches = research_batches(tree, window.start, last)
    finds = Finds(tree, batches)
    kinds = {unit: finds.kind(unit) for unit in finds.units}
    cancelled = {unit for unit in finds.units if finds.cancelled(unit)}
    live = [unit for unit in finds.units if unit not in cancelled]
    searched, missed = noted.counts
    imports = _read_imports(tree, window.start, last)
    counts = Counter(kinds[unit] for unit in live)
    counts["record"] = sum(
        table == "citation" and row.new and not finds.undone.by((table, key), row)
        for (table, key), row in finds.rows.items()
    )
    counts |= {"searched": searched, "unanswered": missed}
    people = finds.people
    return {
        "mark": _mark(tree, last, noted) if not seen else None,
        "since": window.since,
        "seen": seen and seen["seen_at"],
        "new": bool(finds.units or searched or missed or imports or noted.new_task),
        "sheets": sum(_is_there(tree, one) for one in marks[-SHEETS:]),
        "counts": {kind: count for kind, count in counts.items() if count},
        "lines": [finds.line(unit) for unit in _shown(finds, kinds, cancelled)],
        # For the fan: they shine until they are seen.
        "people": sorted(
            {
                person
                for unit in live
                if kinds[unit] != "lead"
                for person in finds.whom(unit)[:3]
                if person in people
            }
        ),
        "sessions": _read_sessions(finds, kinds),
        "imports": imports,
        "searched": _with_people(people, noted.searched),
        "waiting": _with_people(people, noted.waiting),
        "unsaid": noted.unsaid,
        "yours": _read_yours(finds, window.start, last),
    }


def _mark(tree: sqlite3.Connection, last: int, noted: Noted) -> str:
    """How far the sheet goes. An older copy of the tree may give a number again."""
    return f"{last}-{noted.until}-{noted.last_task}-{_made_at(tree, last)}"


def _made_at(tree: sqlite3.Connection, batch: int) -> str:
    found = tree.execute("SELECT made_at FROM batch WHERE id = ?", (batch,)).fetchone()
    return found[0] if found else ""


def _last(base: sqlite3.Connection, table: str) -> int:
    # The names of the tables come from the code.
    return base.execute(f"SELECT coalesce(max(id), 0) FROM {table}").fetchone()[0]  # noqa: S608


def _shown(finds: Finds, kinds: dict[Key, str], cancelled: set[Key]) -> list[Key]:
    """The closest ancestors first, then what is best proved; what is cancelled last."""

    def rank(unit: Key) -> tuple:
        whom = finds.whom(unit)
        far = min((finds.far.get(one, 1000) for one in whom), default=1000)
        return (
            KINDS.index(kinds[unit]),
            unit in cancelled,
            # Somebody who was there left with all of their ancestors.
            unit not in finds.replaced,
            far,
            finds.first(unit)[1].first,
        )

    found, room = [], Counter()
    for unit in sorted(kinds, key=rank):
        room[kinds[unit]] += 1
        if room[kinds[unit]] <= LINES:
            found.append(unit)
    return found


def _count_searched(
    base: sqlite3.Connection, start: int, until: int
) -> tuple[int, int]:
    """How many times nothing was found, and how many times nobody answered."""
    counts = dict(
        base.execute(
            "SELECT answered, count(*) FROM searched WHERE id > ? AND id <= ?"
            " AND NOT found GROUP BY answered",
            (start, until),
        ).fetchall()
    )
    return counts.get(1, 0), counts.get(0, 0)


def _read_waiting(base: sqlite3.Connection, which: str, values: tuple) -> list:
    """The last of each kind, so that none hides another. The questions come last."""
    # `which` comes from the code.
    return base.execute(
        "SELECT id, made_at AS at, kind, why, person, substr(said, 1, 501) AS said,"  # noqa: S608
        f" substr(address, 1, 2000) AS address, NOT ({OPEN}) AS done"
        " FROM (SELECT *, row_number() OVER (PARTITION BY kind ORDER BY id DESC)"
        f" AS place FROM waiting WHERE {which}) WHERE place <= ?"
        " ORDER BY kind = 'question', id DESC",
        (*values, LINES),
    ).fetchall()


def _with_people(people: dict, rows: Iterable[sqlite3.Row]) -> list[dict]:
    """What a search wrote is only text: short, and shown as it is."""
    return [
        {
            name: short(value) if name in ("place", "sought", "said") else value
            for name, value in dict(row).items()
        }
        | {"person": people.get(row["person"])}
        for row in rows
    ]


def _read_imports(tree: sqlite3.Connection, start: int, end: int) -> list[dict]:
    """One line for each, however much it brought, unless it changed nothing."""
    found = []
    for batch, at in tree.execute(
        "SELECT id, made_at FROM batch WHERE id > ? AND id <= ? AND who IN (?, ?)"
        " AND EXISTS (SELECT 1 FROM change WHERE batch = batch.id)"
        " ORDER BY id DESC LIMIT ?",
        (start, end, *IMPORTS, LINES),
    ).fetchall():
        added = dict(
            tree.execute(
                "SELECT record, count(*) FROM change WHERE batch = ?"
                " AND before IS NULL AND record IN ('person', 'media') GROUP BY record",
                (batch,),
            ).fetchall()
        )
        found.append(
            {
                "at": at,
                "people": added.get("person", 0),
                "documents": added.get("media", 0),
            }
        )
    return found


def _read_yours(finds: Finds, start: int, end: int) -> list[dict]:
    """What the user did, one save at a time, the last first. It is never news."""
    # By each batch that was taken back, the one that did it, unless it was too.
    undone: dict[int, sqlite3.Row] = {}
    for row in finds.tree.execute(
        "SELECT id, made_at, why FROM batch WHERE who = ? AND why LIKE ?"
        " ORDER BY id DESC",
        (USER, TAKEN_BACK),
    ):
        if row["id"] not in undone:
            undone.setdefault(int(re.sub(r"\D", "", row["why"])), row)
    rows = finds.tree.execute(
        "SELECT id, made_at, who FROM batch WHERE id > ? AND id <= ? AND who = ?"
        " AND why NOT LIKE ? AND EXISTS (SELECT 1 FROM change WHERE batch = batch.id)"
        " ORDER BY id DESC LIMIT ?",
        (start, end, USER, TAKEN_BACK, LINES),
    ).fetchall()
    found = []
    for row in rows:
        own, by = Finds(finds.tree, [row], like=finds), undone.get(row["id"])
        found.append(
            {
                "id": f"u{row['id']}",
                "at": row["made_at"],
                "lines": [own.line(unit) for unit in islice(_say_once(own), LINES)],
                "cancelled": by and {"id": f"u{by['id']}", "at": by["made_at"]},
            }
        )
    return found


def _say_once(finds: Finds) -> Iterator[Key]:
    """Without the family that a child left empty: their own line says it."""
    left = {
        row.before["family"]
        for (table, _), row in finds.rows.items()
        if table == "child" and row.before
    }
    for table, key in finds.units:
        if not (
            table == "family" and key in left and finds.state((table, key)) == "removed"
        ):
            yield table, key


def _read_sessions(finds: Finds, kinds: dict[Key, str]) -> list[dict]:
    """Each search, with what it did in these batches. The last first."""
    first = sessions_of(finds.batches.values())
    units: dict[int, list[tuple]] = {}
    for unit in kinds:
        batch = first[finds.first(unit)[1].batch]
        units.setdefault(batch, []).append((kinds[unit], finds.cancelled(unit)))
    # A line is about all that was done to somebody. What a search did to the line of
    # another is only known by reading it apart, and it has to go before that one can.
    for batch in _shared_sessions(finds, first)[:LINES]:
        its = [row for row in finds.batches.values() if first[row["id"]] == batch]
        own = Finds(finds.tree, its, like=finds)
        units[batch] = [(own.kind(unit), own.cancelled(unit)) for unit in own.units]
    found = []
    for batch, done in units.items():
        undone = {by for _, by in done}
        # Nothing is left of it. What went last comes back first.
        over = None not in undone
        if done:
            found.append(
                {
                    "id": f"s{batch}",
                    "at": finds.batches[batch]["made_at"],
                    "counts": Counter(kind for kind, by in done if not by),
                    "over": over,
                    "cancelled": f"r{max(undone)}" if over else None,
                }
            )
    return sorted(found, key=lambda one: (one["at"], int(one["id"][1:])), reverse=True)[
        :LINES
    ]


def _shared_sessions(finds: Finds, first: dict[int, int]) -> list[int]:
    """Those that wrote in the same line as another one, the last first."""
    lines = {key: unit for unit, rows in finds.units.items() for key in rows}
    whose, shared = {}, set()
    for *key, batch in finds.tree.execute(
        "SELECT record, record_id, batch FROM change"
        " WHERE batch IN (SELECT value FROM json_each(?))",
        (json.dumps([*first]),),
    ):
        owner = whose.setdefault(lines.get(tuple(key), tuple(key)), first[batch])
        if owner != first[batch]:
            shared |= {owner, first[batch]}
    return sorted(shared, reverse=True)


@router.get("")
def news(sheet: Number | None = None) -> JSONResponse:
    with closing(open_application(data_folder())) as base:
        # A single moment: what comes while the tree is read is for the next time.
        base.execute("BEGIN")
        noted = _read_noted(base, sheet)
    return answer(lambda tree: _known(noted and _tell(tree, noted)), EMPTY)


def _known(found: dict | None) -> dict:
    if found is None:
        raise HTTPException(404, NO_SHEET)
    return found


@router.get("/sheets")
def sheets() -> JSONResponse:
    """The sheets that were seen, the last first."""
    marks = _read_marks()
    return answer(lambda tree: read_sheets(tree, marks), {"sheets": []})


def read_sheets(tree: sqlite3.Connection, marks: list[sqlite3.Row]) -> dict:
    return {
        "sheets": [
            {
                "id": mark["id"],
                "since": Window(tree, marks, at).since,
                "seen": mark["seen_at"],
                "counts": json.loads(mark["counts"]),
            }
            for at, mark in [*enumerate(marks)][: -SHEETS - 1 : -1]
            if _is_there(tree, mark)
        ]
    }


@router.put("/seen", status_code=204)
def see(mark: str) -> None:
    """Up to this mark, the one of the sheet that was read: what came since is new."""
    said = re.fullmatch(r"(\d{1,18})-(\d{1,18})-(\d{1,18})-([\dT:.+-]{0,40})", mark)
    if not said:
        raise HTTPException(422, "Cette fiche est illisible.")
    asked = [int(part) for part in said.groups()[:3]]

    def keep(tree: sqlite3.Connection) -> dict:
        if _made_at(tree, asked[0]) != said[4]:
            # Another copy of the tree: what it has was never shown.
            raise HTTPException(409, REPLACED)
        # Another device may say it at the same time: then all is read again.
        for _ in range(5):
            if _see(tree, asked):
                return {}
        raise HTTPException(503, "Réessayez dans un instant.")

    ask_tree(keep, {})


def _see(tree: sqlite3.Connection, asked: list[int]) -> bool:
    """False when another sheet was seen while this one was read."""
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN")
        marks = _marks(base)
        window = Window(tree, marks, len(marks))
        before = window.start, window.searched, window.waiting
        most = _last(tree, "batch"), _last(base, "searched"), _last(base, "waiting")
        upto = [
            max(old, min(new, last))
            for old, new, last in zip(before, asked, most, strict=True)
        ]
        if upto == [*before]:
            return True
        names = ("batch", "searched", "waiting", "made_at", "seen_at")
        mark = dict(zip(names, (*upto, _made_at(tree, upto[0]), now()), strict=True))
        noted = Noted(base, [*marks, mark], len(marks))
    # The base is free while the tree is read.
    found = _tell(tree, noted) or {}
    if not found.get("new"):
        return True
    counts = found["counts"]
    if found["imports"]:
        counts["import"] = len(found["imports"])
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN IMMEDIATE")
        if len(_marks(base)) != len(marks):
            return False
        base.execute(
            "INSERT INTO sheet (batch, searched, waiting, made_at, seen_at, counts)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (*mark.values(), json.dumps(counts)),
        )
        base.execute("COMMIT")
    return True


@router.put("/waiting", status_code=204)
def settle(id: Number, done: bool = True) -> None:
    """The user did it, or not after all. A question that was answered stays so."""
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN IMMEDIATE")
        found = base.execute(
            "UPDATE waiting SET done_at = ? WHERE id = ? AND answer IS NULL",
            (now() if done else None, id),
        )
        if not found.rowcount:
            raise HTTPException(404, NO_TASK)
        let_go(base, id, done)
        base.execute("COMMIT")


def let_go(base: sqlite3.Connection, task: int, done: bool = True) -> None:
    """The search that was waiting for this goes on, at its place in the queue."""
    states = ("attend", "a_faire") if done else ("a_faire", "attend")
    base.execute(
        "UPDATE research SET state = ?2 WHERE state = ?1 AND asks = ?3",
        (*states, task),
    )


# Cancelling, and putting back


@router.get("/undo")
def preview(what: str) -> JSONResponse:
    """All that would go or come back, before anything is written."""
    marks = _read_marks()
    return answer(lambda tree: Asked(tree, marks, what).told())


@router.post("/undo", status_code=204)
def undo(
    response: Response,
    what: str,
    digest: str,
    confirmed: Annotated[list[str], Query()] = [],  # noqa: B006
    lifted: Annotated[list[str], Query()] = [],  # noqa: B006
) -> None:
    """Only what the preview with this digest said: all of it, or nothing.

    `confirmed` are those who may not be presumed alive any more, and `lifted` those who
    may not be confidential any more: see saving.py.
    """
    marks = _read_marks()
    ask_tree(lambda tree: Asked(tree, marks, what) and {})
    who, why = (REDO, "Rétablissement") if what[:1] == "r" else (UNDO, "Annulation")
    why = f"{why} ({what})"
    if what[:1] == "u":
        # Still something that the user did: it says no to nothing a search found.
        who = USER
    try:
        with changing(why, response, confirmed, who, lifted=lifted) as tree:
            plan = Asked(tree, marks, what).plan
            if plan.stops or plan.digest != digest:
                raise HTTPException(409, MOVED)
            try:
                plan.apply()
            except sqlite3.IntegrityError:
                raise HTTPException(409, TAKEN) from None
    except ValueError:  # a LoopError
        raise HTTPException(409, LOOP) from None


class Asked:
    """What the user wants to cancel or to put back.

    what    a and the number of a line, s and the one of a search, r and the one of
            the batch that cancelled something, or u and the one of what the user did
    """

    def __init__(self, tree: sqlite3.Connection, marks: list[sqlite3.Row], what: str):
        said = re.fullmatch(r"([asru])(\d{1,18})", what)
        if not said:
            raise HTTPException(422, NOTHING)
        self.tree, self.marks, self.what = tree, marks, said[1]
        number = int(said[2])
        find = {"a": self._line, "s": self._session, "r": self._cancelled}
        find["u"] = self._yours
        self.finds = find[self.what](marks, number)
        rows = {}
        for unit in self.units:
            rows |= self.finds.units[unit]
        if self.what != "a":
            rows = self.finds.rows
        if self.what in "as":
            # What is cancelled already has nothing left to give back.
            undone = self.finds.undone
            rows = {key: row for key, row in rows.items() if not undone.by(key, row)}
        asked = set(rows)
        if self.what == "a" and self.units[0] in rows and rows[self.units[0]].new:
            if self.units[0][0] == "person":
                # Their family may be the one of somebody who stays: the plan looks.
                asked = {self.units[0]}
        self.rows = rows
        self.first = first = sessions_of(self.finds.batches.values())
        # All that the same searches wrote on this sheet.
        whose = {first[row.batch] for row in rows.values()}
        self.ours = {batch for batch in first if first[batch] in whose}
        since = min((first[row.batch] for row in rows.values()), default=0)
        self.since = since
        if self.what == "u":
            self.plan = Exact(tree, rows)
            (at,) = (row["made_at"] for row in self.finds.batches.values())
            self.plan.stops |= {
                key: "over"
                for key, row in self.plan.back.items()
                if key[0] == "media" and is_over(row["path"], at)
            }
            return
        self.plan = Plan(
            tree,
            rows,
            asked,
            since=since,
            undone=self.finds.undone,
            strict=self.what == "r",
        )

    def _line(self, marks: list[sqlite3.Row], number: int) -> Finds:
        batch = self._batch_of("SELECT batch FROM change WHERE id = ?", number)
        finds = Finds(self.tree, self._shown_with(marks, batch))
        self.units = [u for u in finds.units if finds.first(u)[1].first == number]
        if not self.units:
            raise HTTPException(404, NOTHING)
        return finds

    def _shown_with(self, marks: list[sqlite3.Row], batch: int) -> list[sqlite3.Row]:
        """The batches of the sheet that shows this one: the same rows make the same
        lines, and a search only goes as far as its sheet says."""
        at = next(
            (
                i
                for i, one in enumerate(marks)
                if _is_there(self.tree, one) and batch <= one["batch"]
            ),
            len(marks),
        )
        window = Window(self.tree, marks, at)
        end = marks[at]["batch"] if at < len(marks) else None
        return research_batches(self.tree, window.start, end)

    def _session(self, marks: list[sqlite3.Row], number: int) -> Finds:
        batches = self._shown_with(marks, number)
        first = sessions_of(batches)
        found = [one for one in batches if first[one["id"]] == number]
        if not found:
            raise HTTPException(404, NOTHING)
        finds = Finds(self.tree, found)
        self.units = [*finds.units]
        return finds

    def _cancelled(self, marks: list[sqlite3.Row], number: int) -> Finds:
        return self._alone(number, UNDO, backwards=True)

    def _yours(self, marks: list[sqlite3.Row], number: int) -> Finds:
        # What took something back is asked about to put it there again.
        (back,) = self.tree.execute(
            "SELECT EXISTS (SELECT 1 FROM batch WHERE id = ? AND why LIKE ?)",
            (number, TAKEN_BACK),
        ).fetchone()
        return self._alone(number, USER, backwards=bool(back))

    def _alone(self, number: int, who: str, *, backwards: bool = False) -> Finds:
        row = self.tree.execute(
            "SELECT id, made_at, who FROM batch WHERE id = ? AND who = ?",
            (number, who),
        ).fetchone()
        if row is None:
            raise HTTPException(404, NOTHING)
        finds = Finds(self.tree, [row], backwards=backwards)
        self.units = [*finds.units]
        return finds

    def _batch_of(self, query: str, number: int) -> int:
        row = self.tree.execute(query, (number,)).fetchone()
        if row is None:
            raise HTTPException(404, NOTHING)
        return row[0]

    def _whole_search(self) -> str | None:
        """What to ask to cancel all that the same search did, on the same sheet."""
        if self.what != "a":
            return None
        batch = self.finds.first(self.units[0])[1].batch
        what = f"s{sessions_of(self.finds.batches.values())[batch]}"
        # When this line cannot go, the user is sent there: it must be of some use.
        stopped = self.plan.stops and Asked(self.tree, self.marks, what).plan.stops
        return None if stopped else what

    def _later(self) -> str | None:
        """What stops it, when it is a search that can be cancelled before."""
        if self.what == "r":
            return None
        stops, seen = self.plan.stops, set()
        for table, key, batch in self.tree.execute(
            "SELECT record, record_id, batch FROM change JOIN batch ON batch.id = batch"
            " WHERE batch > ? AND who >= ? AND who < ? ORDER BY batch DESC",
            (self.since, RESEARCH, RESEARCH + "!"),
        ):
            if (table, key) in stops and batch not in self.ours | seen:
                seen.add(batch)
                first = sessions_of(self._shown_with(self.marks, batch))[batch]
                plan = Asked(self.tree, self.marks, f"s{first}").plan
                # It can be cancelled already, or have to wait for another one.
                if plan.gone or plan.back or plan.stops:
                    return f"s{first}"
        return None

    def told(self) -> dict:
        finds, plan = self.finds, self.plan
        kinds = {unit: finds.kind(unit) for unit in self.units}
        open_units = [
            unit
            for unit in self.units
            if self.what in "ru" or not finds.cancelled(unit)
        ]
        shown = _shown(finds, {unit: kinds[unit] for unit in open_units}, set())
        also = [*self._also()]
        stops = [*islice(self._stops(), LINES)]
        nothing = not (plan.gone or plan.back or plan.stops)
        return {
            "what": {"a": "line", "s": "session", "r": "cancelled", "u": "yours"}[
                self.what
            ],
            "at": next(iter(finds.batches.values()))["made_at"],
            "digest": plan.digest,
            "nothing": nothing,
            "counts": Counter(kinds[unit] for unit in open_units),
            "lines": [finds.line(unit) for unit in shown],
            "also": also[:LINES],
            "returns": [*islice(self._returns(), LINES)],
            "more": max(0, len(also) - LINES),
            "stops": stops,
            "session": self._whole_search(),
            "later": self._later() if plan.stops else None,
        }

    def _also(self) -> Iterator[dict]:
        """What goes with it that it did not write, in the words of a line."""
        finds, gone = self.finds, self.plan.gone
        for (table, key), row in gone.items():
            if (table, key) in self.rows:
                continue
            who = self._writer(table, key)
            said = {"what": table, "yours": who[0] == USER}

            def implied(people: Iterable[str | None], who: tuple = who) -> bool:
                """It came with somebody else who is said to go."""
                there = [("person", one) for one in people if one]
                return all(one in gone for one in there) and any(
                    one not in self.rows and self._writer(*one) == who for one in there
                )

            if table == "person":
                yield said | {"person": finds.summary(key)}
            elif table == "event":
                if not implied(finds.theirs(key)):
                    yield said | self._mention(table, key)
            elif table == "child":
                family = finds.live("family", row["family"]) or {}
                parents = [one for r in ROLES if (one := family.get(r))]
                stays = ("person", row["person"]) not in gone
                ties = [finds.tie(one) for one in parents if ("person", one) in gone]
                # That of the line itself was already said.
                told = any(tie and tie["row"] == key for tie in ties)
                if parents and stays and not told and not implied(parents):
                    yield said | {
                        "person": finds.summary(row["person"]),
                        "people": [finds.summary(one) for one in parents],
                    }
            elif table == "media_link" and row["person"]:
                if not implied([row["person"]]):
                    kind = "portrait" if row["portrait"] else "photo"
                    person = finds.summary(row["person"])
                    yield said | {"what": kind, "person": person}
            elif table == "name" and not implied([row["person"]]):
                yield said | {"person": finds.summary(row["person"])}
            elif table == "citation_link" and who[1] not in self.ours:
                owner = next(one for one in OWNERS[table] if row[one] is not None)
                fact = owner, row[owner]
                # What came at once with its record is said as one thing.
                if fact not in gone or self._writer(*fact) != who:
                    record = {"what": "record", "label": finds.cited(row["citation"])}
                    yield said | record | self._about(*fact)
        if self.what == "r":
            return
        # What was only changed since, and is not as it is now any more.
        for (table, key), batches in self.plan.lost.items():
            told = (table, key) in gone and (table, key) not in self.rows
            if table not in ("person", "name", "event", "child", "family") or told:
                continue
            if not batches <= self.ours:
                yield {"yours": False, "changed": True} | self._mention(table, key)

    def _about(self, table: str, key: str | int) -> dict:
        people = self.finds.whom((table, key))
        return {"person": self.finds.summary(people[0]) if people else None}

    def _returns(self) -> Iterator[dict]:
        """Those who take back the place of somebody who goes."""
        if self.what == "r":
            return
        finds, plan = self.finds, self.plan
        for (table, key), row in plan.back.items():
            now = plan.now(table, key)
            if table == "family" and now:
                for role in ROLES:
                    if row[role] and ("person", now[role]) in plan.gone:
                        links = finds.near("child", "family", key)
                        # Those who go with it are not said, and the first ones are
                        # those whose link it was about.
                        links = [one for one in links if self._stays(one)]
                        links.sort(
                            key=lambda one: ("child", one["id"]) not in plan.back
                        )
                        children = links[:3]
                        yield {
                            "what": role,
                            "person": finds.summary(row[role]),
                            "people": [finds.summary(c["person"]) for c in children],
                        }
            elif table == "participant" and now and row["person"]:
                if ("person", now["person"]) in plan.gone:
                    said = self._mention("event", row["event"])
                    yield said | {"person": finds.summary(row["person"])}
            elif table == "child" and now and row["family"] != now["family"]:
                family = finds.live("family", row["family"]) or {}
                parents = [one for r in ROLES if (one := family.get(r))]
                yield {
                    "what": "child",
                    "person": finds.summary(row["person"]),
                    "people": [finds.summary(one) for one in parents],
                }

    def _stays(self, link: dict) -> bool:
        gone = self.plan.gone
        return ("child", link["id"]) not in gone and (
            "person",
            link["person"],
        ) not in gone

    def _stops(self) -> Iterator[dict]:
        """Why nothing can be done, each reason once for each fact."""
        seen = set()
        units = {key: unit for unit, rows in self.finds.units.items() for key in rows}
        for (table, key), why in self.plan.stops.items():
            unit = units.get((table, key), (table, key))
            if (unit, why) in seen:
                continue
            seen.add((unit, why))
            last, blamed = (
                self.tree.execute(
                    "SELECT made_at, who, batch FROM change"
                    " JOIN batch ON batch.id = batch"
                    " WHERE record = ? AND record_id = ? AND change.id <= ?"
                    " ORDER BY change.id DESC LIMIT 1",
                    (table, key, until),
                ).fetchone()
                for until in (sys.maxsize, self.plan.blame.get((table, key), 0))
            )
            # What was there before is only in the way because of what came after.
            if blamed and (blamed["batch"] >= self.since or last["batch"] in self.ours):
                last = blamed
            who = last["who"] if last else ""
            yield {
                "why": why,
                "at": last and last["made_at"],
                "by": "search" if is_research(who) else _BY.get(who, "other"),
            } | self._mention(*unit)

    def _mention(self, table: str, key: str | int) -> dict:
        finds = self.finds
        said = finds.row(table, key) or {}
        people = finds.whom((table, key))
        return {
            "what": table,
            "type": said.get("type", "") if table == "event" else "",
            "date": said.get("date") or "",
            "person": finds.summary(people[0]) if people else None,
        }

    def _writer(self, table: str, key: str | int) -> tuple[str, int]:
        """Who added it, and in which batch."""
        row = self.tree.execute(
            "SELECT who, batch FROM change JOIN batch ON batch.id = batch"
            " WHERE record = ? AND record_id = ? AND before IS NULL"
            " ORDER BY change.id LIMIT 1",
            (table, key),
        ).fetchone()
        return (row["who"], row["batch"]) if row else ("", 0)


_BY = {USER: "you", UNDO: "you", REDO: "you"} | dict.fromkeys(IMPORTS, "import")
