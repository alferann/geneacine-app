"""What a document is called and what it says, in a few words: written by a model from
what it read there, or by the user, whose words nothing ever replaces.

It is shown beside the title of the tree, which stays as it is. Like the readings that
it comes from, it is only in application.sqlite: it proves nothing, and no search, no
AI and no export is given it.
"""

import json
import logging
import sqlite3
from collections.abc import Callable, Collection, Mapping
from contextlib import closing
from functools import cache

from .ancestry import short
from .application import open_application
from .documents import find
from .images import Unreadable, file_version, read_digest
from .tree import data_folder

log = logging.getLogger(__name__)

# Of `reading`, a whole page, and not a part that the user chose.
PAGE = "x1 < 1 AND y1 < 1 AND x2 > 99 AND y2 > 99"
# What the user can write.
LONGEST_TITLE, LONGEST_SUMMARY = 200, 2000
WORDS = ("title", "summary")
NOBODY = {"title": None, "summary": None, "digest": None}
NOTHING = {"title": "", "summary": "", "reading": None, "page": None, "own": NOBODY}


def read_captions(
    base: sqlite3.Connection,
    current: Callable[[str], str | None],
    media: str | Collection[str] | None = None,
) -> dict:
    """Of each document, or of these: what the models wrote, the reading that it is
    from and its page, and in `own` what the user wrote, None where they did not.

    It is that of the first page that says something: a cover has a title and nothing
    to sum up."""
    found = {}
    if media is None:
        only, own_where, values = "", "", ()
    elif isinstance(media, str):
        only, own_where, values = " AND media = ?", " WHERE media = ?", (media,)
    else:
        these = "media IN (SELECT value FROM json_each(?))"
        only, own_where = f" AND {these}", f" WHERE {these}"
        values = (json.dumps([*media]),)
    for key, number, page, digest, title, summary in base.execute(
        "SELECT media, id, page, digest, said ->> 'title', said ->> 'summary'"  # noqa: S608
        f" FROM reading WHERE state = 'lue' AND {PAGE}{only} ORDER BY page, id",
        values,
    ):
        before = found.get(key, NOTHING)
        if before["summary"] or not (summary or title and not before["title"]):
            continue
        if digest != current(key):
            continue
        found[key] = NOTHING | {
            "title": title or before["title"],
            "summary": summary or "",
            "reading": number,
            "page": page,
        }
    for key, *own in base.execute(
        f"SELECT media, title, summary, digest FROM caption{own_where}",  # noqa: S608
        values,
    ):
        own = dict(zip(NOBODY, own, strict=True))
        found[key] = found.get(key, NOTHING) | {"own": own}
    return found


def current_files(
    tree: sqlite3.Connection, base: sqlite3.Connection
) -> Callable[[str], str | None]:
    """What gives the digest of the file of a document, None without one."""

    @cache
    def current(key: str) -> str | None:
        row = tree.execute("SELECT path FROM media WHERE id = ?", (key,)).fetchone()
        if not row or not (file := find(row[0])):
            return None
        # A gallery must not hash the entire collection. Reuse the digest
        # from automatic reading unless the file has changed since.
        query = "SELECT digest FROM opened WHERE path = ? AND version = ?"
        if known := base.execute(query, (row[0], file_version(file))).fetchone():
            return known[0]
        try:
            return read_digest(file)
        except (OSError, Unreadable):
            return None

    return current


def load_captions(
    tree: sqlite3.Connection, media: str | Collection[str] | None = None
) -> dict:
    """The same. Without them, the documents are still there to be seen."""
    try:
        with closing(open_application(data_folder())) as base:
            return read_captions(base, current_files(tree, base), media)
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be read: %r", error)
        return {}


def entitle(document: dict, captions: Mapping[str, dict]) -> dict:
    """A document as documents.describe() gives it: `title` is what to call it, `by`
    who wrote it, and `original` what the tree calls it."""
    caption = captions.get(document["id"], NOTHING)
    own = caption["own"]["title"]
    title = caption["title"] if own is None else own
    return document | {
        "title": short(title) or document["title"],
        "original": document["title"],
        "by": (None if not title else "model" if own is None else "user"),
    }
