"""The database of the tree: opening it, and the only way to write in it."""

import fcntl
import logging
import os
import shutil
import sqlite3
import tempfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime, timedelta
from graphlib import CycleError, TopologicalSorter
from itertools import count
from pathlib import Path

from . import gedcom
from .records import COLUMNS, INDEXES, SCHEMA, read_records

log = logging.getLogger(__name__)
VERSION = 2
BACKUPS_KEPT = 50
# And the first one of each of the last days that have one, however many came since.
DAYS_KEPT = 30
BACKUP_NAME = "arbre-%Y%m%dT%H%M%S%f.sqlite"
SCRATCH = "temporaire-"
WHO_GOES_BACK = "retour"
# What a batch did, and what happened to a record: the log is read at each visit.
LOG_INDEXES = (
    "CREATE INDEX IF NOT EXISTS change_by_batch ON change (batch);"
    "CREATE INDEX IF NOT EXISTS change_by_record ON change (record, record_id);"
)


class LoopError(ValueError):
    """Somebody would be their own ancestor."""


class BadCopy(ValueError):
    """What cannot take the place of the tree."""


def data_folder() -> Path:
    """Where the tree is, out of the repository."""
    return Path(
        os.environ.get("GENEACINE_DATA") or "~/.local/share/geneacine"
    ).expanduser()


def open_tree(data: Path) -> sqlite3.Connection:
    """Open the tree kept in this folder, creating both when they are missing."""
    tree = sqlite3.connect(closed_file(data, "arbre.sqlite"), autocommit=True)
    tree.row_factory = sqlite3.Row
    tree.execute("PRAGMA foreign_keys = ON")
    # Otherwise INSERT OR REPLACE would drop the old row without logging it.
    tree.execute("PRAGMA recursive_triggers = ON")
    if _version(tree) == 0:
        _create(tree)
    if _version(tree) == 1:
        _upgrade(tree)
    _checked(tree)
    # A tree made before they existed gets them too.
    tree.executescript(INDEXES + LOG_INDEXES)
    return tree


def closed_file(data: Path, name: str) -> Path:
    """A database of this folder. Both are for their owner only."""
    data.mkdir(parents=True, exist_ok=True)
    data.chmod(0o700)
    file = data / name
    # Before SQLite creates it, readable by others. Its journal follows.
    file.touch(0o600)
    file.chmod(0o600)
    return file


def open_to_read(data: Path) -> sqlite3.Connection:
    """Open the tree without changing it, nor creating one."""
    file = (data / "arbre.sqlite").resolve()
    # Not mode=ro: SQLite could not put back what a killed batch had begun to write.
    tree = sqlite3.connect(f"{file.as_uri()}?mode=rw", uri=True, autocommit=True)
    tree.execute("PRAGMA query_only = ON")
    tree.row_factory = sqlite3.Row
    return _checked(tree)


@contextmanager
def scratch(data: Path) -> Iterator[Path]:
    """A folder for a copy that does not last: never out of the closed data folder.

    What a killed command left there goes away with the next one, unless another is
    at work: each holds a lock on the data folder.
    """
    lock = os.open(data, os.O_RDONLY)
    try:
        with suppress(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for left in data.glob(f"{SCRATCH}*"):
                shutil.rmtree(left, ignore_errors=True)
        fcntl.flock(lock, fcntl.LOCK_SH)
        with tempfile.TemporaryDirectory(
            prefix=SCRATCH, dir=data, ignore_cleanup_errors=True
        ) as folder:
            yield Path(folder)
    finally:
        os.close(lock)


def _version(tree: sqlite3.Connection) -> int:
    return tree.execute("PRAGMA user_version").fetchone()[0]


def _checked(tree: sqlite3.Connection) -> sqlite3.Connection:
    version = _version(tree)
    # Version 1 only lacks `connu`: it can be read, until something is written.
    if version not in (1, VERSION):
        tree.close()
        raise RuntimeError(f"arbre.sqlite is in version {version}, not {VERSION}")
    return tree


@contextmanager
def batch(
    tree: sqlite3.Connection,
    who: str,
    why: str,
    *,
    backup: bool = True,
    backup_every: timedelta = timedelta(),
    when_late: Callable[[], object] = lambda: None,
) -> Iterator[int]:
    """Write in the tree: everything done inside is kept and logged, or nothing is.

    A copy of the tree before it is kept when it succeeds (at most once per
    `backup_every` for consecutive batches by the same `who`), and arbre.ged follows.
    What fails after that undoes nothing: `when_late` is called when arbre.ged could
    not follow.
    """
    copies = _file(tree).with_name("copies")
    with scratch(copies.parent) as folder:
        tree.execute("BEGIN IMMEDIATE")
        now = datetime.now(UTC)
        kept = copies / now.strftime(BACKUP_NAME)
        found = _set_aside(tree, now)
        try:
            if not backup or _recent_backup(tree, copies, who, now, backup_every):
                before = None
            else:
                before = folder / "avant.sqlite"
                # A second connection sees the tree as it was before this batch.
                copy_base(_file(tree), before)
            number = tree.execute(
                "INSERT INTO batch (made_at, who, why) VALUES (?, ?, ?)",
                (now.isoformat(timespec="seconds"), who, why),
            ).lastrowid
            tree.execute("INSERT INTO writing VALUES (?)", (number,))
            yield number
            refuse_loops(tree)
            tree.execute("DELETE FROM writing")
            if before is not None:
                copies.mkdir(mode=0o700, exist_ok=True)
                before.rename(kept)
            tree.execute("COMMIT")
        except BaseException:
            # Out of it, the tree was written just before a Ctrl-C.
            if tree.in_transaction:
                tree.execute("ROLLBACK")
                kept.unlink(missing_ok=True)
                if found:
                    found.unlink()
            raise
    if before is not None:
        try:
            made = list_copies(copies.parent)
            days = {f"{at:%Y%m%d}": copy for at, copy in made}
            kept = {*[*days.values()][:DAYS_KEPT]}
            for _, old in made[BACKUPS_KEPT:]:
                if old not in kept:
                    old.unlink(missing_ok=True)
        except OSError as error:
            log.warning("Des copies trop anciennes de l'arbre restent : %r", error)
    written = _write_gedcom(tree)
    if not written:
        when_late()
    file = _file(tree).with_name("arbre.ged")
    if not found:
        return
    # When the new one could not be written, the next batch will replace this one.
    with suppress(OSError):
        if written and found.read_bytes() == file.read_bytes():
            found.unlink()
    if found.exists():
        log.warning(
            "Un arbre.ged était déjà là, sans la base qui l'avait écrit. Il est gardé"
            " dans %s : le relire dans un dossier vide rend son arbre.",
            found.name,
        )


def new_id(tree: sqlite3.Connection, table: str, letter: str) -> str:
    return next(new_ids(tree, table, letter))


def new_ids(tree: sqlite3.Connection, table: str, letter: str) -> Iterator[str]:
    """The numbers that no record of this kind has, nor ever had here.

    One that was cancelled can be put back: its number is still its own.
    """
    # The names of the tables come from the code.
    taken = {row[0] for row in tree.execute(f"SELECT id FROM {table}")}  # noqa: S608
    taken |= {
        row[0]
        for row in tree.execute(
            "SELECT record_id FROM change WHERE record = ?", (table,)
        )
    }
    return (key for n in count() if (key := f"{letter}{n:04}") not in taken)


def list_copies(data: Path) -> list[tuple[datetime, Path]]:
    """Those that `batch` kept, and when. The last first."""
    found = []
    for copy in (data / "copies").glob("arbre-*.sqlite"):
        with suppress(ValueError):
            at = datetime.strptime(copy.name, BACKUP_NAME).replace(tzinfo=UTC)
            found.append((at, copy))
    return sorted(found, reverse=True)


def attach_copy(tree: sqlite3.Connection, name: str) -> None:
    """Open a copy beside the tree, as `copy`, once it is known to be sound."""
    # Found by its name among them: nothing else can be opened.
    copies = {file.name: file for _, file in list_copies(_file(tree).parent)}
    if name not in copies or copies[name].is_symlink():
        raise BadCopy("aucune copie ne porte ce nom")
    try:
        tree.execute("ATTACH ? AS copy", (str(copies[name]),))
        if tree.execute("PRAGMA copy.user_version").fetchone()[0] != VERSION:
            raise BadCopy("cette copie vient d'une autre version de l'application")
        if (
            tree.execute("PRAGMA copy.integrity_check(1)").fetchone()[0] != "ok"
            or tree.execute("PRAGMA copy.foreign_key_check").fetchone()
        ):
            raise BadCopy("cette copie est abîmée")
        if not tree.execute("SELECT 1 FROM copy.person LIMIT 1").fetchone():
            raise BadCopy("cette copie est vide")
    except sqlite3.DatabaseError:
        raise BadCopy("cette copie est abîmée") from None


def go_back(
    tree: sqlite3.Connection, name: str, when_late: Callable[[], object]
) -> None:
    """Give the tree what a copy holds, its log included.

    As a batch does: the tree that goes is kept as a copy, and it is all or nothing.
    The file stays the same one, for those who have it open.
    """
    attach_copy(tree, name)
    # The links were checked in the copy.
    tree.execute("PRAGMA foreign_keys = OFF")
    why = f"Retour à la copie {name}"
    with batch(tree, WHO_GOES_BACK, why, when_late=when_late) as number:
        (now,) = tree.execute("SELECT made_at FROM batch WHERE id = ?", (number,))
        known = (_known_numbers(tree, schema) for schema in ("main", "copy"))
        gone = next(known) - next(known)
        # The log comes last: it takes the place of what the others just wrote in it.
        for table in (*COLUMNS, "change", "batch"):
            # The names of the tables come from the code.
            tree.execute(f"DELETE FROM main.{table}")  # noqa: S608
            tree.execute(f"INSERT INTO main.{table} SELECT * FROM copy.{table}")  # noqa: S608
        # A new number, that nothing had: what was already seen stays recognised.
        tree.execute(
            "INSERT INTO batch (made_at, who, why) VALUES (?, ?, ?)",
            (*now, WHO_GOES_BACK, why),
        )
        # Never given again: the searches that were noted are about whoever had them.
        tree.executemany(
            "INSERT INTO change (batch, record, record_id)"
            " VALUES ((SELECT max(id) FROM batch), ?, ?)",
            sorted(gone),
        )


def _known_numbers(tree: sqlite3.Connection, schema: str) -> set[tuple[str, str]]:
    """Those of the records that are there, or that its log tells of."""
    # The names of the tables come from the code.
    tables = [table for table in COLUMNS if COLUMNS[table]["id"].type is str]
    queries = [f"SELECT '{table}', id FROM {schema}.{table}" for table in tables]  # noqa: S608
    queries.append(f"SELECT record, record_id FROM {schema}.change")  # noqa: S608
    found = tree.execute(" UNION ".join(queries))
    return {(table, key) for table, key in found if table in tables}


def _set_aside(tree: sqlite3.Connection, now: datetime) -> Path | None:
    """Keep the arbre.ged of a lost tree, before a new one writes its own.

    A second name for the same file: the swap that comes later leaves it alone.
    """
    file = _file(tree).with_name("arbre.ged")
    if tree.execute("SELECT 1 FROM change LIMIT 1").fetchone() or not file.exists():
        return None
    found = file.with_name(f"arbre-retrouve-{now:%Y%m%dT%H%M%S%f}.ged")
    os.link(file, found)
    return found


def _create(tree: sqlite3.Connection) -> None:
    triggers = "".join(_log_triggers(*table) for table in COLUMNS.items())
    tree.execute("BEGIN IMMEDIATE")
    # Another command may have created it while this one was waiting.
    if _version(tree) == 0:
        tree.executescript(
            f"{SCHEMA}{INDEXES}{triggers}PRAGMA user_version = {VERSION};"
        )
    tree.execute("COMMIT")


def _upgrade(tree: sqlite3.Connection) -> None:
    """From version 1: a link between a child and a parent can be `connu`.

    Only a CHECK gets wider, no row changes: https://sqlite.org/lang_altertable.html
    says to write it in the schema rather than to copy the table.
    """
    with closing(sqlite3.connect(":memory:")) as draft:
        draft.executescript(SCHEMA)
        (new,) = draft.execute(
            "SELECT sql FROM sqlite_schema WHERE name = 'child'"
        ).fetchone()
    tree.execute("BEGIN IMMEDIATE")
    try:
        if _version(tree) == 1:
            cookie = tree.execute("PRAGMA schema_version").fetchone()[0]
            tree.execute("PRAGMA writable_schema = ON")
            tree.execute(
                "UPDATE sqlite_schema SET sql = ? WHERE name = 'child'",
                (new,),
            )
            # The other connections must read the schema again.
            tree.execute(f"PRAGMA schema_version = {cookie + 1}")
            tree.execute(f"PRAGMA user_version = {VERSION}")
        tree.execute("COMMIT")
    except BaseException:
        tree.execute("ROLLBACK")
        raise
    finally:
        tree.execute("PRAGMA writable_schema = RESET")


def _log_triggers(table: str, columns: Iterable[str]) -> str:
    # Table and column names come from schema.sql, never from data.
    old, new = (
        "json_object(" + ", ".join(f"'{c}', {row}.{c}" for c in columns) + ")"
        for row in ("OLD", "NEW")
    )
    return "".join(
        f"CREATE TRIGGER {table}_{event} AFTER {event} ON {table} {when} BEGIN"  # noqa: S608
        " INSERT INTO change (batch, record, record_id, before, after) VALUES"
        f" ((SELECT batch FROM writing), '{table}', {row}.id, {before}, {after});"
        " END;\n"
        for event, when, row, before, after in (
            ("INSERT", "", "NEW", "NULL", new),
            ("UPDATE", f"WHEN {old} <> {new}", "OLD", old, new),
            ("DELETE", "", "OLD", old, "NULL"),
        )
    )


def _write_gedcom(tree: sqlite3.Connection) -> bool:
    """Bring arbre.ged up to date; False when it could not be."""
    file = _file(tree).with_name("arbre.ged")
    # Reading holds the next batch back until the file is in place, so that an older
    # tree never replaces a newer one.
    tree.execute("BEGIN")
    try:
        # A tree that never held anything must not erase the file of a lost one.
        if tree.execute("SELECT 1 FROM change LIMIT 1").fetchone():
            text = gedcom.write(read_records(tree))
            # Compared whole, whatever this batch did: an earlier one may have been
            # killed, or have found the disk full, before the file was in place.
            if not file.exists() or file.read_bytes() != text:
                write_file(file, text)
    except Exception as error:
        # The batch is kept: this must not look like it failed.
        log.error(
            "L'arbre est bien enregistré, mais arbre.ged n'a pas pu être écrit et"
            " n'est plus à jour : %r",
            error,
        )
        return False
    finally:
        tree.execute("COMMIT")
    return True


def write_file(file: Path, content: bytes | bytearray) -> None:
    """Write the whole file apart, for its owner only, then swap them."""
    with scratch(file.parent) as folder:
        new = folder / file.name
        new.touch(0o600)
        with new.open("wb") as writing:
            writing.write(content)
            writing.flush()
            os.fsync(writing.fileno())
        new.replace(file)


def _file(tree: sqlite3.Connection) -> Path:
    return Path(tree.execute("PRAGMA database_list").fetchone()["file"])


def _recent_backup(
    tree: sqlite3.Connection,
    copies: Path,
    who: str,
    now: datetime,
    every: timedelta,
) -> bool:
    """Whether this same actor already backed up the tree recently enough."""
    if not every:
        return False
    last = tree.execute("SELECT who FROM batch ORDER BY id DESC LIMIT 1").fetchone()
    if not last or last["who"] != who:
        return False
    made = list_copies(copies.parent)
    return bool(made) and timedelta() <= now - made[0][0] < every


def copy_base(file: Path, to: Path) -> None:
    """A database as it is now, even if somebody is writing in it."""
    to.touch(0o600)
    with (
        closing(sqlite3.connect(file)) as before,
        closing(sqlite3.connect(to)) as copy,
    ):
        before.backup(copy)


def refuse_loops(tree: sqlite3.Connection) -> None:
    parents: dict[str, set[str]] = {}
    for person, father, mother in tree.execute(
        "SELECT child.person, father, mother FROM child"
        " JOIN family ON family.id = child.family"
    ):
        parents.setdefault(person, set()).update({father, mother} - {None})
    try:
        TopologicalSorter(parents).prepare()
    except CycleError as error:
        raise LoopError(" > ".join(error.args[1])) from None
