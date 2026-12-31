"""Bringing a Gramps export into the tree, as many times as needed, or a GEDCOM once.

A record is recognised by its Gramps handle. One that somebody changed here since
is kept as it is, and one deleted here does not come back: only what no other batch
has touched follows the file. What the file no longer has stays, and is reported.

The portraits, and the photos sent from the browser, are only known here. They stay as
they are, and do not keep the file from changing the rest of the person.
"""

import json
import sqlite3
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path

from . import gedcom
from .application import CITED, open_application
from .documents import is_added
from .gramps import KINDS, NUMBER, BadFile, Reader, elements, parse
from .records import (
    OWNED,
    columns,
    differences,
    insert,
    insert_owned,
    lists,
    read_records,
)
from .tree import batch, open_to_read, open_tree, scratch

WHO = "import"
# Another name than an import: what the file says here is not to be overwritten by one.
WHO_RESTORES = "relecture"


@dataclass
class Report:
    in_file: dict[str, int]
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    # Records left as they are, by reason: what the file says of them was not taken.
    changed_here: list[str] = field(default_factory=list)
    # But that the file marks confidential: that is always taken.
    closed: list[str] = field(default_factory=list)
    # The other way round: they stay so, only the user lifts the mark of somebody.
    still_closed: list[str] = field(default_factory=list)
    deleted_here: list[str] = field(default_factory=list)
    # Among them, those that would come back without being confidential.
    deleted_private: list[str] = field(default_factory=list)
    not_in_file: list[str] = field(default_factory=list)
    renumbered: list[str] = field(default_factory=list)
    kept: Counter[str] = field(default_factory=Counter)
    problems: dict[str, list[str]] = field(default_factory=dict)
    # The tags of a GEDCOM file that were not read.
    unread: Counter[str] = field(default_factory=Counter)


def import_gramps(data: Path, file: Path) -> Report:
    """Write the export in the tree kept in `data`: all of it, or nothing."""
    # Before the tree is opened: a bad file does not even create it.
    root = parse(file)
    tree = open_tree(data)
    try:
        with batch(tree, WHO, f"Import de {file.name}"):
            return _merge(tree, root, _read_cited(data))
    except RecursionError:
        raise BadFile("le fichier imbrique trop d'éléments") from None
    finally:
        tree.close()


def import_gedcom(data: Path, file: Path) -> Report:
    """Write a GEDCOM file in the tree kept in `data`, which must still be empty."""
    records, unread, problems = gedcom.read(file)
    found = Report(
        {kind: len(records[kind]) for kind in KINDS}, unread=unread, problems=problems
    )
    tree = open_tree(data)
    try:
        with batch(tree, WHO_RESTORES, f"Relecture de {file.name}"):
            if any(read_records(tree).values()):
                raise BadFile(
                    "un GEDCOM se relit dans un dossier vide, pas dans un arbre"
                )
            tree.execute("PRAGMA defer_foreign_keys = ON")
            for table, rows in records.items():
                for record in rows.values():
                    insert(tree, table, record)
                    found.added += table != "tree"
    except (sqlite3.IntegrityError, OverflowError, UnicodeError) as error:
        raise BadFile(f"ses fiches ne tiennent pas dans l'arbre ({error})") from None
    finally:
        tree.close()
    return found


def check_gedcom(data: Path) -> tuple[dict[str, list[str]], bool]:
    """Write the tree as GEDCOM and read it again in a copy: the one in `data` stays.

    Gives what came back different, and whether arbre.ged says what the tree does.
    """
    tree = open_to_read(data)
    try:
        # A single moment of the tree, even if somebody writes meanwhile.
        tree.execute("BEGIN")
        records = read_records(tree)
        text = gedcom.write(records)
        current = data / "arbre.ged"
        up_to_date = current.exists() and current.read_bytes() == text
    finally:
        tree.close()
    with scratch(data) as copy:
        (copy / "relu.ged").write_bytes(text)
        import_gedcom(copy, copy / "relu.ged")
        tree = open_to_read(copy)
        try:
            return differences(records, read_records(tree)), up_to_date
        finally:
            tree.close()


def _read_cited(data: Path) -> dict[str, set[str]]:
    """The numbers that searches, tasks and turned documents cite."""
    if not (data / "application.sqlite").exists():
        return {}
    with closing(open_application(data)) as base:
        return {
            kind: {row[0] for row in base.execute(query)} - {None}
            for kind, query in CITED.items()
        }


def _merge(tree: sqlite3.Connection, root: ET.Element, cited: dict) -> Report:
    # Records point at each other: the links are checked when the batch ends.
    tree.execute("PRAGMA defer_foreign_keys = ON")
    report = Report({kind: len(elements(root, kind)) for kind in KINDS})
    stored = read_records(tree)
    sent = {key for key, row in stored["media"].items() if is_sent(row)}
    changed, deleted = _changed_here(tree, sent)
    for person in stored["person"].values():
        links = person["media_link"]
        person["media_link"] = [row for row in links if not _only_here(row, sent)]
    given = {
        kind: {
            row[0]
            for row in tree.execute(
                "SELECT record_id FROM change WHERE record = ?", (kind,)
            )
        }
        # A new tree is most often the same file, read again: it keeps its numbers.
        | (cited.get(kind, set()) if stored["person"] else set())
        for kind in KINDS
    }
    reader = Reader(root, _identifiers(root, stored, deleted, given, report))
    for table, records in reader.records().items():
        for key, record in records.items():
            before = stored[table].get(key)
            if table == "person" and before and before["private"] > record["private"]:
                report.still_closed.append(key)
                if (table, key) not in changed:
                    record["private"] = 1
            if before is None:
                insert(tree, table, record)
                report.added += table != "tree"
            elif _same(record, before):
                report.unchanged += table != "tree"
            elif (table, key) in changed:
                if record.get("private") and not before["private"]:
                    # There is no other way to say it, and what was changed here would
                    # leave with the searches. Never the other way round.
                    _update(tree, table, {"private": 1}, before)
                    before = before | {"private": 1}
                    report.closed.append(key)
                if not _same(record, before):
                    name = str(key) if table != "tree" else "réglages"
                    report.changed_here.append(name)
            else:
                _update(tree, table, record, before)
                report.updated += table != "tree"
        if table != "tree":
            report.not_in_file += [
                key
                for key, record in stored[table].items()
                if record["handle"] and key not in records
            ]
    report.kept, report.problems = reader.kept, reader.problems
    return report


def _identifiers(root, stored, deleted, given, report) -> dict[str, dict[str, str]]:
    """The identifier each handle of the file has, or takes, in the tree. One that was
    `given` to a record that is gone is never given to another."""
    found: dict[str, dict[str, str]] = {}
    for kind, (_, _, letter) in KINDS.items():
        known = {row["handle"]: key for key, row in stored[kind].items()}
        taken = {*stored[kind]} | given[kind]
        reserved = {element.get("id") for element in elements(root, kind)} | taken
        numbers = (f"{letter}{number:04}" for number in count())
        free = (number for number in numbers if number not in reserved)
        found[kind] = {}
        for element in elements(root, kind):
            handle, key = element.get("handle"), element.get("id") or ""
            # What is no number can say anything, a name included: it is not repeated.
            shown = key if NUMBER.fullmatch(key) else "illisible"
            if not handle or handle in found[kind]:
                raise BadFile(f"la fiche {shown} n'a pas d'identifiant interne unique")
            source = element.find("sourceref") if kind == "citation" else None
            if handle in deleted or (
                # A citation is nothing without its source. One already here was given
                # another, and stays as it is.
                source is not None
                and source.get("hlink") in deleted
                and handle not in known
            ):
                report.deleted_here.append(shown)
                if any(one.get("priv") == "1" for one in element.iter()):
                    report.deleted_private.append(shown)
                continue
            if handle in known:
                key = known[handle]
            elif key in taken or shown != key:
                # Gramps lets two records share an identifier; the tree does not.
                new = next(free)
                report.renumbered.append(f"{shown} -> {new}")
                key = new
            taken.add(key)
            found[kind][handle] = key
    return found


def is_sent(media: dict) -> bool:
    """Whether it was sent from the browser. With a handle, it comes from a file, which
    says itself whom it shows."""
    return media["handle"] is None and is_added(media["path"])


def _only_here(link: dict, sent: set[str]) -> bool:
    """Whether it is a portrait, or the link of a photo sent from the browser."""
    return bool(link["portrait"]) or link["media"] in sent


def _changed_here(tree, sent: set[str]) -> tuple[set, set[str]]:
    """The records another batch than an import touched, and the handles it deleted."""
    changed, deleted, rows = set(), set(), {}
    sent = set(sent)
    for who, table, key, *versions in tree.execute(
        "SELECT who, record, record_id, before, after FROM change"
        " JOIN batch ON batch.id = change.batch"
        # Without a version, it is only a number that is not to be given again.
        " WHERE before IS NOT NULL OR after IS NOT NULL ORDER BY change.id"
    ):
        for version in filter(None, versions):
            rows[table, key] = row = json.loads(version)
            if table == "media" and is_sent(row):
                sent.add(key)
            if who != WHO and not (table == "media_link" and _only_here(row, sent)):
                changed.add(_record_of(table, key, row, rows))
        if who != WHO and table in KINDS:
            # Deleted, unless a later batch put it back.
            (deleted.discard if versions[1] else deleted.add)(row["handle"])
    return changed, deleted


def _record_of(table, key, row, rows) -> tuple:
    """The record a row belongs to: itself, or its owner's."""
    while owner := next(
        (o for o, owned in OWNED.items() if table in owned and row.get(o) is not None),
        None,
    ):
        table, key = owner, row[owner]
        row = rows[table, key]
    return table, key


def _same(wanted: dict, stored: dict) -> bool:
    """Whether the tree already says this. Columns only it knows do not count."""
    return all(
        len(value) == len(stored[name]) and all(map(_same, value, stored[name]))
        if isinstance(value, list)
        else value == stored[name]
        for name, value in wanted.items()
    )


# In the statements below, tables and columns come from the code, never from the file.


def _update(tree, table: str, record: dict, before: dict) -> None:
    key = before["id"]
    new = {k: v for k, v in columns(record).items() if v != before[k]}
    if new:
        changes = ", ".join(f"{name} = :{name}" for name in new)
        tree.execute(
            f"UPDATE {table} SET {changes} WHERE id = :key",  # noqa: S608
            new | {"key": key},
        )
    for owned, rows in lists(record):
        if not _same({owned: rows}, before):
            for row in before[owned]:
                _delete(tree, owned, row)
            insert_owned(tree, table, key, owned, rows)


def _delete(tree, table: str, row: dict) -> None:
    for owned, rows in lists(row):
        for inner in rows:
            _delete(tree, owned, inner)
    tree.execute(f"DELETE FROM {table} WHERE id = ?", (row["id"],))  # noqa: S608
