"""The tree as records: a dict of its columns, and the rows it owns as lists, by table.

What an import, the GEDCOM file and the comparison of two trees share.
"""

import sqlite3
import sys
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

SCHEMA = Path(__file__).with_name("schema.sql").read_text()
# The tables whose rows belong to a record, through the column of the same name.
OWNED = {
    "person": ("name", "participant", "citation_link", "note_link", "media_link"),
    "name": ("citation_link", "note_link"),
    "family": ("child", "participant", "citation_link", "note_link", "media_link"),
    "child": ("citation_link", "note_link"),
    "event": ("citation_link", "note_link", "media_link"),
    "place": ("place_name", "citation_link", "note_link", "media_link"),
    "source": ("source_repository", "note_link", "media_link"),
    "citation": ("note_link", "media_link"),
    "media": ("citation_link", "note_link"),
    "repository": ("note_link",),
    "note": (),
    "tree": (),
}


class Column(NamedTuple):
    type: type
    default: str | int | None  # "" for a text that must be given
    target: str | None  # the table it points at


def _columns() -> dict[str, dict[str, Column]]:
    found: dict[str, dict[str, Column]] = {}
    with closing(sqlite3.connect(":memory:")) as draft:
        draft.executescript(SCHEMA)
        for table, name, kind, required, default, target in draft.execute(
            'SELECT t.name, c.name, c.type, c."notnull", c.dflt_value, f."table"'
            " FROM pragma_table_list t JOIN pragma_table_info(t.name) c"
            ' LEFT JOIN pragma_foreign_key_list(t.name) f ON f."from" = c.name'
            " WHERE t.type = 'table' AND t.name NOT LIKE 'sqlite_%'"
            " AND t.name NOT IN ('batch', 'change', 'writing')"
        ):
            kind = {"INTEGER": int, "REAL": float, "TEXT": str}[kind]
            if default is not None:
                default = kind(default.strip("'"))
            elif required and kind is str:
                default = ""
            found.setdefault(table, {})[name] = Column(kind, default, target)
    return found


COLUMNS = _columns()
# Without them, SQLite reads a whole table each time a record that others point at
# comes in or goes away: an import would take the square of its size.
INDEXES = "".join(
    f"CREATE INDEX IF NOT EXISTS {table}_by_{name} ON {table} ({name});"
    for table, columns in COLUMNS.items()
    for name, column in columns.items()
    if column.target
)


def read_records(tree: sqlite3.Connection) -> dict[str, dict]:
    """Every record of the tree, by table then by identifier, each row with its id."""
    # A trapped tree can have hundreds of thousands of links to the same record: lists
    # rather than dicts, and each text is there once.
    tree.text_factory = lambda text: sys.intern(text.decode())
    try:
        rows = {
            # The names of the tables come from the code.
            table: list(map(dict, tree.execute(f"SELECT * FROM {table} ORDER BY id")))  # noqa: S608
            for table in COLUMNS
        }
    finally:
        tree.text_factory = str
    for owner, owned in OWNED.items():
        for table in owned:
            lists = defaultdict(list)
            for row in rows[table]:
                lists[row[owner]].append(row)
            for record in rows[owner]:
                record[table] = lists.pop(record["id"], [])
                record[table].sort(key=lambda row: row["position"])
    return {
        table: {row["id"]: row for row in rows[table]}
        for table in OWNED
        if table not in ("name", "child")
    }


def columns(record: dict) -> dict:
    return {k: v for k, v in record.items() if not isinstance(v, list)}


def lists(record: dict) -> Iterator[tuple[str, list[dict]]]:
    return ((k, v) for k, v in record.items() if isinstance(v, list))


def insert(tree: sqlite3.Connection, table: str, record: dict) -> None:
    said = columns(record)
    if table == "tree":
        said["id"] = 1
    names, marks = ", ".join(said), ", ".join(f":{name}" for name in said)
    # Tables and columns come from the code, never from a file.
    row = tree.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", said)  # noqa: S608
    for owned, rows in lists(record):
        insert_owned(tree, table, record.get("id", row.lastrowid), owned, rows)


def insert_owned(tree, owner: str, key, table: str, rows: list[dict]) -> None:
    for position, row in enumerate(rows):
        insert(tree, table, {"position": position} | row | {owner: key})


def differences(one: dict[str, dict], other: dict[str, dict]) -> dict[str, list[str]]:
    """What two trees do not say alike: by table, each record and its columns.

    The rows a record owns are compared in their order, without the number SQLite
    gave them: it means nothing outside of the database.
    """
    found: dict[str, list[str]] = {}
    for table in one:
        for key in sorted(one[table].keys() | other[table].keys()):
            records = [tree[table].get(key) for tree in (one, other)]
            if None in records:
                names = ["absent d'un côté"]
            else:
                left, right = map(_unnumbered, records)
                names = [name for name in left if left[name] != right[name]]
            if names:
                found.setdefault(table, []).append(f"{key} ({', '.join(names)})")
    return found


def _unnumbered(row: dict) -> dict:
    return {
        name: [_unnumbered(owned) for owned in value]
        if isinstance(value, list)
        else value
        for name, value in row.items()
        if not (name in ("id", "name", "child") and isinstance(value, int))
    }
