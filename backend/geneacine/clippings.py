"""A detail that the user cut out of a document, a signature for example: an image of
its own, that says which document and which page it comes from.

Only its frame is kept, in application.sqlite: the image is drawn from the document, by
draw.py like the others, each time that it is asked for. So it is never further from
home than its document: deleted with it, back with it, and as confidential as it,
whatever is marked later. It is not in the tree: it is neither read by a model, nor
given to a search, nor written in an export.
"""

import logging
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing

from .application import open_application
from .tree import data_folder

log = logging.getLogger(__name__)

PREFIX = "detail:"
NUMBER = re.compile(rf"{PREFIX}([0-9]{{1,18}})")
CORNERS = ("x1", "y1", "x2", "y2")


def number_of(key: str) -> int | None:
    """None for a document."""
    said = NUMBER.fullmatch(key)
    return int(said[1]) if said else None


def read_clippings(base: sqlite3.Connection) -> dict[str, dict]:
    """All of them by their identifier, which nothing else in the application has."""
    names = ("media", "digest", "page", "title", *CORNERS)
    return {
        f"{PREFIX}{number}": dict(zip(names, said, strict=True))
        for number, *said in base.execute(
            f"SELECT id, {', '.join(names)} FROM clipping ORDER BY id"  # noqa: S608
        )
    }


def load_clippings() -> dict[str, dict]:
    """The same. Without them, the documents are still there to be seen."""
    try:
        with closing(open_application(data_folder())) as base:
            return read_clippings(base)
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be read: %r", error)
        return {}


def load_clipping(key: str) -> dict | None:
    return load_clippings().get(key) if number_of(key) else None


def cut_from(document: Mapping, key: str, clipping: Mapping) -> dict:
    """A clipping, as its document is described: what is known of one is of both, but
    what it is called."""
    # Not that of a model, which would no longer say who wrote it.
    called = document["original" if document["by"] == "model" else "title"]
    title = clipping["title"] or f"Détail : {called}"
    return {
        **document,
        "id": key,
        "title": title,
        "original": title,
        "by": None,
        "kind": "detail",
        "cut": {
            "id": document["id"],
            "title": document["title"],
            "page": clipping["page"],
            "part": [clipping[corner] for corner in CORNERS],
        },
    }
