"""The photos that were deleted, kept for a while beside the tree, to be put back.

The tree alone says where the file of a photo has to be: with the others while a
document has it, in the bin once the last one was deleted. `tidy` moves what is
elsewhere. Stopped at any moment, it goes on the next time: a file is only ever moved,
until its days are over and still nothing has it.
"""

import logging
import os
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .documents import ADDED, CACHE, is_added
from .tree import data_folder, open_to_read

log = logging.getLogger(__name__)

BIN = "corbeille"
KEPT = timedelta(days=30)
# An image of the cache, under its key: see images.py.
DRAWN = re.compile(r"[0-9a-f]{64}")


def tidy(data: Path) -> None:
    """After each write of the user, when the server starts, and each time that
    `travailler` runs. Never when somebody only looks."""
    if not (data / "arbre.sqlite").exists():
        return
    try:
        with closing(open_to_read(data)) as tree:
            # Nobody writes meanwhile: what is being put back is not deleted for good.
            tree.execute("PRAGMA query_only = OFF")
            tree.execute("BEGIN IMMEDIATE")
            for act, file in _find_moves(data, tree):
                try:
                    act(file)
                except OSError as error:
                    log.error("A deleted photo cannot be moved: %s", error.errno)
    except (OSError, RuntimeError, sqlite3.Error) as error:
        log.error("The bin was not looked at: %s", type(error).__name__)


def _find_moves(data: Path, tree: sqlite3.Connection) -> Iterator[tuple]:
    photos, kept = data / ADDED, data / BIN
    # One of them would lead out of the folder that is closed and saved.
    if photos.is_symlink() or kept.is_symlink():
        log.error("%s or %s is a link: no photo is moved", ADDED, BIN)
        return
    # Only what was deleted: a copy of the tree that took its place may miss others.
    deleted = {
        path
        for (path,) in tree.execute(
            "SELECT DISTINCT before ->> 'path' FROM change"
            " WHERE record = 'media' AND before IS NOT NULL AND after IS NULL"
        )
        if is_added(path)
    }
    binned = [
        one
        for one in kept.glob("*")
        if is_added(f"{ADDED}/{one.name}") and not one.is_symlink() and one.is_file()
    ]

    def forget(file: Path) -> None:
        # First what was drawn from it: nothing says which images these are, and they
        # are all made again when they are looked at.
        for image in (data / CACHE).glob("*"):
            if DRAWN.fullmatch(image.name):
                image.unlink(missing_ok=True)
        file.unlink()

    if not deleted and not binned:
        return
    # Two documents can have the same file.
    used = {path for (path,) in tree.execute("SELECT path FROM media")}

    def throw(file: Path) -> None:
        kept.mkdir(mode=0o700, exist_ok=True)
        # Its days start now.
        os.utime(file, follow_symlinks=False)
        file.replace(kept / file.name)

    def put_back(file: Path) -> None:
        photos.mkdir(mode=0o700, exist_ok=True)
        file.replace(photos / file.name)

    for path in deleted - used:
        file = data / path
        if not file.is_symlink() and file.is_file():
            yield throw, file
    for file in binned:
        path = f"{ADDED}/{file.name}"
        if path in used:
            yield put_back, file
        elif (
            path in deleted
            and time.time() - file.stat().st_mtime > KEPT.total_seconds()
        ):
            yield forget, file


def is_over(path: str, deleted_at: str) -> bool:
    """Whether a photo that was deleted then is no longer in the bin. One whose file was
    already missing comes back as it was."""
    if datetime.now(UTC) - datetime.fromisoformat(deleted_at) <= KEPT:
        return False
    name = Path(path).name
    folders = data_folder() / ADDED, data_folder() / BIN
    return is_added(path) and not any((one / name).is_file() for one in folders)
