"""Every document is read without being asked, one page at a time: which page comes
next, and how far that is.

The next page is worked out from the tree each time, never queued ahead: a document that
was just added, imported or found by a search is there by itself, and what is no longer
to be read is not. Photos, what is confidential and what does not open stay out of it,
and the screen says how many and why.

The user works with the same two accounts. Nobody says how much of a quota is left, so
only the pace leaves them room: one page every quarter of an hour is 20 in the five
hours over which both count, and about a hundred a day. The searches have the time in
between: neither stops the other.
"""

import asyncio
import logging
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from heapq import heapify, heappop, heappush
from pathlib import Path

from fastapi import APIRouter, HTTPException

from .ancestry import ask_tree
from .application import open_application
from .deciphering import (
    CHANGED,
    HELD,
    MISSING,
    NAMED,
    NOT_SHOWN,
    PAGE,
    PHOTO,
    PRIVATE,
    TIED,
    Leaving,
    is_running,
    put,
    read_digest,
    read_rest,
)
from .documents import document_title
from .gallery import MOST_PAGES, UNKNOWN, UNPROTECTED
from .images import Images, Unprotected, Unreadable, file_version
from .tree import data_folder, open_to_read

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/reading")

EVERY = timedelta(minutes=15)
BLOCKED = (HELD, MISSING, NAMED, PHOTO, PRIVATE, TIED, UNKNOWN)
TEMPORARY = (*BLOCKED, CHANGED, UNPROTECTED)


class Pages:
    """What is known of each page of each document, on one state of the tree."""

    def __init__(self, tree: sqlite3.Connection, base: sqlite3.Connection):
        self.base, self.leaving = base, Leaving(tree, base)
        self.opened = {
            path: known
            for path, *known in base.execute(
                "SELECT path, version, digest, pages FROM opened"
            )
        }
        self.rows = defaultdict(list)
        for media, digest, page, *said in base.execute(
            "SELECT media, digest, page, state, found, removed, why"  # noqa: S608
            f" FROM reading WHERE {PAGE} ORDER BY id"
        ):
            state, _, removed, why = said
            # A request refused while it waited is not a failed reading. Once
            # the reason goes away, the page still needs its automatic turn.
            if state == "de_cote" and not removed and why in TEMPORARY:
                continue
            self.rows[media, digest, page].append(said)

    def file_of(self, media: str) -> tuple[str, int] | None:
        """Its digest and how many pages it has; None when nobody opened it as it is."""
        version = file_version(self.leaving.files[media])
        said, *known = self.opened.get(self.leaving.paths[media], (None,))
        return tuple(known) if version and said == version else None

    def left(self, media: str) -> int | None:
        """The first page that nobody asked for."""
        if (known := self.file_of(media)) is None:
            return 1
        digest, pages = known
        numbers = range(1, pages + 1)
        return next((n for n in numbers if (media, digest, n) not in self.rows), None)

    def open(self, media: str) -> None:
        """Look at its file, and remember it. An OSError when that is for later."""
        file = self.leaving.files[media]
        version, images = file_version(file), Images(data_folder())
        if version is None:
            raise FileNotFoundError
        try:
            digest = read_digest(file)
            pages = min(asyncio.run(images.count_pages(file)), MOST_PAGES)
        except Unreadable:
            digest, pages = "", 0
        path = self.leaving.paths[media]
        self.opened[path] = [version, digest, pages]
        self.base.execute(
            "INSERT OR REPLACE INTO opened (path, version, digest, pages)"
            " VALUES (?, ?, ?, ?)",
            (path, version, digest, pages),
        )

    def tell(self, media: str) -> tuple[str, str]:
        """What became of a document, and why."""
        known = self.file_of(media)
        said = []
        if known and self.left(media) is None:
            digest, pages = known
            if not pages:
                return "closed", NOT_SHOWN
            said = [_last(self.rows[media, digest, n]) for n in range(1, pages + 1)]
        if not said or any(one[0] == "waiting" for one in said):
            try:
                self.leaving.check(media)
            except HTTPException as refused:
                why = refused.detail
                closed = why in (MISSING, NOT_SHOWN)
                kind = "photo" if why == PHOTO else "closed" if closed else "private"
                return kind, why
            return "waiting", ""
        return next(one for kind in KINDS for one in said if one[0] == kind)


# What a document is when its pages differ: first what lacks, then what is there.
KINDS = ("closed", "failed", "partial", "read", "illegible", "blank", "removed")
CALLED = {
    "lue": "read",
    "vide": "blank",
    "illisible": "illegible",
    "incomplete": "partial",
}


def _last(rows: list[list]) -> tuple[str, str]:
    """A page can have been asked for again: what is there to read counts first."""
    states = {state: (found, removed, why) for state, found, removed, why in rows}
    if "lue" in states:
        return CALLED[states["lue"][0]], ""
    if states.keys() & {"attend", "en_cours"}:
        return "waiting", ""
    _, removed, why = states["de_cote"]
    if why == NOT_SHOWN:
        return "closed", why
    return ("removed", "") if removed else ("failed", why)


# What comes next


def is_due(base: sqlite3.Connection, at: datetime) -> bool:
    row = base.execute("SELECT last_at FROM steady").fetchone()
    last = row and row[0]
    return is_running(base) and not (
        last and at - EVERY < datetime.fromisoformat(last) <= at
    )


def note(base: sqlite3.Connection, at: datetime) -> None:
    """One is read now, by itself: the next one waits for its time."""
    base.execute(
        "INSERT INTO steady (id, last_at) VALUES (1, ?1)"
        " ON CONFLICT (id) DO UPDATE SET last_at = ?1",
        (at.isoformat(timespec="seconds"),),
    )


def choose(data: Path, base: sqlite3.Connection) -> int | None:
    """The line of the page to read now. First the one that was begun, then the first
    page of each document before any second one, and what failed at the end."""
    with closing(open_to_read(data)) as tree:
        tree.execute("BEGIN")
        pages = Pages(tree, base)
        # Leave blocked parts in place until the document may leave again.
        # Neither discard their answers nor let them hold up other documents.
        order = [
            (0, page, media, "")
            for media in pages.leaving.paths
            if (page := pages.left(media))
        ]
        order.extend(
            (failures or -1, number, media, digest)
            for failures, number, media, digest in base.execute(
                "SELECT failures, id, media, digest FROM reading"
                " WHERE automatic AND state = 'attend'"
            )
        )
        heapify(order)
        while order:
            begun, page, media, expected = heappop(order)
            try:
                pages.leaving.check(media)
                if (known := pages.file_of(media)) is None:
                    pages.open(media)
                    known = pages.file_of(media)
                    if not begun:
                        if left := pages.left(media):
                            heappush(order, (0, left, media, ""))
                        continue
                if begun:
                    if known and known[0] == expected:
                        return page  # the number of the reading already begun
                    base.execute(
                        "DELETE FROM reading WHERE id = ? AND state = 'attend'",
                        (page,),
                    )
                    continue
            except (HTTPException, OSError):
                continue
            except Unprotected:
                # Nothing can be drawn here.
                break
            digest, total = known
            if page > total or (media, digest, page) in pages.rows:
                if left := pages.left(media):
                    heappush(order, (0, left, media, ""))
                continue
            return put(base, media, digest, page, automatic=True)
    return None


# What the user sees


@router.get("/all")
def progress() -> dict:
    """How many documents are read, how many wait, and which ones do neither."""

    def look(tree: sqlite3.Connection) -> dict:
        pages, found = Pages(tree, base), defaultdict(list)
        for row in tree.execute("SELECT id, title, path FROM media ORDER BY id"):
            kind, why = pages.tell(row["id"])
            one = {"id": row["id"], "title": document_title(row), "why": why}
            found[kind].append(one)
        return found

    with closing(open_application(data_folder())) as base:
        found = ask_tree(look, {})
        return {
            "running": is_running(base),
            "resting": read_rest(base),
            "minutes": EVERY // timedelta(minutes=1),
            "read": len(found.pop("read", ())),
            "waiting": len(found.pop("waiting", ())),
            "apart": dict(sorted(found.items())),
        }


@router.put("/all", status_code=204)
def run(running: bool) -> None:
    """Stop or start again those that nobody asks for. One that is being read stops
    too, and is asked again later."""
    with closing(open_application(data_folder())) as base:
        base.execute(
            "INSERT INTO steady (id, running) VALUES (1, ?1)"
            " ON CONFLICT (id) DO UPDATE SET running = ?1",
            (running,),
        )
