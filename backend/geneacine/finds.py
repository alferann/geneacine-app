"""What the searches wrote in the tree, read from its log and told as facts.

The figures of the sheet come from here: from the rows that each batch really wrote,
never from what a search says it did. The rows of one fact (a person, their name, the
link with their child, the record that proves it) make one line.
"""

import json
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import islice

from . import dates
from .ancestry import CUT, PROOFS, RELATIONS, read_parents, read_people, short
from .documents import describe, document_title
from .person import THEIRS
from .records import COLUMNS, OWNED

# Who writes, in a batch. The batches of one search have the same name, that starts
# with the first of these words: "recherche 20270103T0210".
RESEARCH = "recherche"
IMPORTS = ("import", "relecture")
UNDO, REDO = "annulation", "rétablissement"
USER = "utilisateur"
# What a batch of the user that takes back another one of theirs says, with its number.
TAKEN_BACK = "Annulation (u%)"

# The most important first. A line is in one of them.
KINDS = ("ancestor", "correction", "proof", "relative", "fact", "document", "lead")
RANKS = [*PROOFS, "candidat"]
# What one fact can be shown with; no real one has as many.
NEAR = 50

Key = tuple[str, str | int]

# What is said of a record. The other columns only count as details.
SAID = {
    "person": ("sex",),
    "name": ("given", "call", "prefix", "surname", "nick", "position"),
    "family": ("type",),
    "child": ("father_relation", "mother_relation", "father_proof", "mother_proof"),
    "place": ("label", "latitude", "longitude", "approximate"),
    "event": ("type", "date", "description", "proof"),
    "participant": ("role", "position"),
    "repository": ("name",),
    "source": ("title",),
    "citation": ("page",),
    "media": ("title", "path", "date"),
    "media_link": ("portrait",),
}
LINKED = {
    table: tuple(name for name, column in columns.items() if column.target)
    for table, columns in COLUMNS.items()
}
OWNERS = {
    table: tuple(owner for owner, owned in OWNED.items() if table in owned)
    for table in ("citation_link", "note_link", "media_link")
}
# They stand for nobody by themselves: they come and go with what refers to them.
SUPPORTS = ("place", "source", "repository", "citation", "media", "note")


def said_in(table: str, text: str) -> dict:
    """The columns that count of a row of the log, none of them long."""
    row = json.loads(text)
    kept = {"id": row["id"]}
    for name in LINKED[table]:
        value = row[name]
        kept[name] = sys.intern(value) if isinstance(value, str) else value
    for name in SAID.get(table, ()):
        value = row[name]
        if name == "date" and value:
            value = dates.say(json.loads(value))
        kept[name] = short(value) if isinstance(value, str) else value
    # Only said of somebody: elsewhere, it keeps the rest from being told.
    kept["private"] = row.get("private", 0)
    return kept


def as_json(table: str) -> str:
    """The SQL that writes a row as the log does."""
    return "json_object(" + ", ".join(f"'{c}', {c}" for c in COLUMNS[table]) + ")"


@dataclass
class Row:
    """What several batches did to one row, all together."""

    first: int  # the first change, and the last
    last: int
    batch: int  # of the first one
    before: dict | None
    after: dict | None
    was: int | None = None  # the same as hashes of the whole row
    now: int | None = None
    # All that it wrote in place of something else, as hashes of the values.
    wrote: dict[str, set[int]] = field(default_factory=dict)
    # Whether what it says in the end is one of them.
    holds: dict[str, bool] = field(default_factory=dict)
    # Somebody else wrote in between.
    shared: bool = False

    @property
    def new(self) -> bool:
        return self.before is None

    @property
    def columns(self) -> set[str]:
        return {name for name, values in self.wrote.items() if values}

    @property
    def said(self) -> dict:
        return self.after or self.before or {}


def last_said(tree: sqlite3.Connection, table: str, key: str | int) -> dict | None:
    """As it was when it left the tree, whatever batch took it off."""
    found = tree.execute(
        "SELECT before FROM change WHERE record = ? AND record_id = ?"
        " AND after IS NULL ORDER BY id DESC LIMIT 1",
        (table, key),
    ).fetchone()
    return found and said_in(table, found[0])


def read_rows(tree: sqlite3.Connection, batches: Iterable[int]) -> dict[Key, Row]:
    rows: dict[Key, Row] = {}
    for change, batch, table, key, before, after in tree.execute(
        "SELECT id, batch, record, record_id, before, after FROM change"
        " WHERE batch IN (SELECT value FROM json_each(?)) ORDER BY id",
        (json.dumps([*batches]),),
    ):
        was, now = (text and hash(text) for text in (before, after))
        old, new = (text and said_in(table, text) for text in (before, after))
        row = rows.get((table, key))
        if row is None or (before is None and row.after is not None):
            rows[table, key] = row = Row(change, change, batch, old, new, was, now)
        else:
            row.shared |= row.now != was
            row.last, row.after, row.now = change, new, now
        if before and after:
            for name, value in wrote_in(before, after).items():
                row.wrote.setdefault(name, set()).add(value)
                row.holds[name] = True
    # Added then taken away, or put back as it was: nothing happened.
    rows = {key: row for key, row in rows.items() if row.was != row.now}
    for row in rows.values():
        if not row.new and len(max(row.wrote.values(), key=len, default="")) > 1:
            _forget_first(tree, row)
    return rows


def _forget_first(tree: sqlite3.Connection, row: Row) -> None:
    """A value that came back to what it was is not something that was written."""
    text, last = tree.execute(
        "SELECT (SELECT before FROM change WHERE id = ?),"
        " (SELECT coalesce(after, 'null') FROM change WHERE id = ?)",
        (row.first, row.last),
    ).fetchone()
    before, after = json.loads(text), json.loads(last)
    for name, values in row.wrote.items():
        values.discard(hash(before[name]))
        row.holds[name] = after is None or hash(after[name]) in values


def wrote_in(before: str | None, after: str) -> dict[str, int]:
    left, right = json.loads(before or "{}"), json.loads(after)
    return {
        name: hash(value)
        for name, value in right.items()
        if name not in left or left[name] != value
    }


class Undone:
    """What was cancelled, and what was put back."""

    def __init__(self, tree: sqlite3.Connection):
        self.batches = {
            row["id"]: row
            for row in tree.execute(
                "SELECT id, made_at, who FROM batch WHERE who IN (?, ?)", (UNDO, REDO)
            )
        }
        # Each change, its batch, what the row said and says, and what was written.
        self.changes: dict[Key, list[tuple]] = defaultdict(list)
        # What each row said when it went away.
        self.lost: dict[Key, dict] = {}
        if not self.batches:
            return
        for change, batch, table, key, before, after in tree.execute(
            "SELECT id, batch, record, record_id, before, after FROM change"
            " WHERE batch IN (SELECT value FROM json_each(?)) ORDER BY id",
            (json.dumps([*self.batches]),),
        ):
            was, now = (text and hash(text) for text in (before, after))
            wrote = wrote_in(before, after) if after else {}
            self.changes[table, key].append((change, batch, was, now, wrote))
            if after is None:
                self.lost[table, key] = said_in(table, before)

    def by(self, key: Key, row: Row) -> int | None:
        """The batch that took the last of it away, unless it was put back since."""
        found, holds = None, dict(row.holds)
        there = None
        for change, batch, was, now, wrote in self.changes.get(key, ()):
            if change <= row.last:
                continue
            holds |= {
                name: wrote[name] in values
                for name, values in row.wrote.items()
                if name in wrote
            }
            if row.after is None or now is None:
                held = row.after is now
            else:
                held = row.new or any(holds.values())
            cancels = self.batches[batch]["who"] == UNDO
            if not held and cancels and found is None:
                found, there = batch, was
            elif not cancels and (held or now == there):
                found = None
        return found


def sessions_of(batches: Iterable[sqlite3.Row]) -> dict[int, int]:
    """The first batch of the search that each one belongs to."""
    first: dict[str, int] = {}
    return {
        row["id"]: first.setdefault(row["who"], row["id"])
        if " " in row["who"]
        else row["id"]
        for row in batches
    }


def research_batches(
    tree: sqlite3.Connection, start: int = 0, end: int | None = None
) -> list[sqlite3.Row]:
    """After `start`, up to `end`."""
    return [
        row
        for row in tree.execute(
            "SELECT id, made_at, who FROM batch WHERE id > ? AND id <= ?"
            " AND who >= ? AND who < ? ORDER BY id",
            (start, sys.maxsize if end is None else end, RESEARCH, RESEARCH + "!"),
        )
        if is_research(row["who"])
    ]


def is_research(who: str) -> bool:
    return who == RESEARCH or who.startswith(RESEARCH + " ")


class Finds:
    """The facts that some batches wrote, each with its rows, in `units`."""

    def __init__(
        self,
        tree: sqlite3.Connection,
        batches: Iterable[sqlite3.Row],
        *,
        backwards: bool = False,
        like: "Finds | None" = None,
    ):
        """What another one read of the same tree, `like` it, is not read again."""
        self.tree = tree
        self.batches = {row["id"]: row for row in batches}
        self.rows = read_rows(tree, self.batches)
        if backwards:
            for row in self.rows.values():
                row.before, row.after = row.after, row.before
        self.undone = like.undone if like else Undone(tree)
        self.people = like.people if like else read_people(tree)
        self._parents = like._parents if like else read_parents(tree)
        self.root = tree.execute("SELECT (SELECT root FROM tree)").fetchone()[0]
        self._live: dict[Key, dict | None] = {}
        self._near: dict[tuple, dict[int | str, dict]] = {}
        # What is no longer in the tree is only known from the log.
        self._logged: dict[tuple, dict[int | str, dict]] = defaultdict(dict)
        logged = chain_rows(self.undone.lost, self.rows)
        for (table, key), said in logged:
            for name in LINKED[table]:
                if said[name] is not None:
                    self._logged[table, name, said[name]][key] = said
        self.far = self._read_ancestors()
        self.replaced = self._read_replaced()
        self.units: dict[Key, dict[Key, Row]] = defaultdict(dict)
        for key, row in self.rows.items():
            if unit := self._unit_of(*key):
                self.units[unit][key] = row

    # What the tree says, or said

    def row(self, table: str, key: str | int) -> dict | None:
        if row := self.rows.get((table, key)):
            return row.said
        return (
            self.live(table, key)
            or self.undone.lost.get((table, key))
            or last_said(self.tree, table, key)
        )

    def live(self, table: str, key: str | int) -> dict | None:
        if (table, key) not in self._live:
            found = self.tree.execute(
                f"SELECT {as_json(table)} FROM {table} WHERE id = ?",  # noqa: S608
                (key,),
            ).fetchone()
            self._live[table, key] = found and said_in(table, found[0])
        return self._live[table, key]

    def near(self, table: str, column: str, key: str | int) -> list[dict]:
        """The rows of this table that refer to this record."""
        if (table, column, key) not in self._near:
            found = {
                row[0]: said_in(table, row[1])
                for row in self.tree.execute(
                    f"SELECT id, {as_json(table)} FROM {table}"  # noqa: S608
                    f" WHERE {column} = ? ORDER BY id LIMIT ?",
                    (key, NEAR),
                )
            }
            # What was cancelled only speaks when the tree says nothing.
            if not found:
                logged = self._logged.get((table, column, key), {})
                found = dict(islice(logged.items(), NEAR))
            self._near[table, column, key] = found
        return [*self._near[table, column, key].values()]

    def summary(self, person: str) -> dict:
        """As read_people() says them, even when they are no longer in the tree."""
        if person in self.people:
            return self.people[person]
        said = self.row("person", person) or {}
        names = self.near("name", "person", person)
        name = min(names, key=lambda one: (one["position"], one["id"]), default={})
        surname = " ".join(filter(None, (name.get("prefix"), name.get("surname"))))
        return {
            "id": person,
            "sex": said.get("sex", "U"),
            "given": name.get("given", ""),
            "call": name.get("call", ""),
            "surname": surname,
            "years": "",
        }

    def _read_ancestors(self) -> dict[str, int]:
        """How far each one is, those that were found and cancelled too."""
        parents = {
            child: {link["person"] for link in links.values()}
            for child, links in self._parents.items()
        }
        for (table, _), row in self.rows.items():
            if table == "child":
                family = self.row("family", row.said["family"]) or {}
                for role in ("father", "mother"):
                    if (
                        family.get(role)
                        and row.said[f"{role}_proof"] != "candidat"
                        and row.said[f"{role}_relation"] in RELATIONS
                    ):
                        parents.setdefault(row.said["person"], set()).add(family[role])
        far = {self.root: 0} if self.root else {}
        for one in (queue := [*far]):
            for parent in parents.get(one, ()):
                if parent not in far:
                    far[parent] = far[one] + 1
                    queue.append(parent)
        return far

    def _read_replaced(self) -> dict[Key, list[str]]:
        """Those whose place was taken: by each person, in each family or event."""
        found: dict[Key, list[str]] = defaultdict(list)
        for (table, key), row in self.rows.items():
            if row.before is None or row.after is None:
                continue
            old, new = row.before, row.after
            if table == "child" and old["family"] != new["family"]:
                left = self.rows.get(("family", old["family"]))
                old = left and left.before or self.row("family", old["family"]) or {}
                new = self.row("family", new["family"]) or {}
            elif table not in ("family", "participant"):
                continue
            roles = ("father", "mother") if table != "participant" else ("person",)
            there = [new.get(role) for role in roles]
            was = [old.get(role) for role in roles]
            for role in roles:
                gone = old.get(role)
                # Of two parents, a new one can take the place of both.
                by = new.get(role) or (
                    table == "child"
                    and next((o for o in there if o and o not in was), None)
                )
                if gone and by and gone not in there:
                    event = table == "participant"
                    fact = ("event", old["event"]) if event else (table, key)
                    for unit in (("person", by), fact):
                        if gone not in found[unit]:
                            found[unit].append(gone)
        return dict(found)

    # Which fact each row belongs to

    def _is_new(self, table: str, key: str | int | None) -> bool:
        row = self.rows.get((table, key))
        return row is not None and row.new

    def _unit_of(self, table: str, key: str | int) -> Key | None:
        """What the line is about. None for what only supports others."""
        said, new = self.rows[table, key].said, self.rows[table, key].new
        if table in ("person", "name") or table == "participant" and said["person"]:
            person = key if table == "person" else said["person"]
            if table != "participant" or not self._is_new("event", said["event"]):
                if self._is_new("person", person):
                    return "person", person
        if table == "participant":
            table, key = "event", said["event"]
            new = self._is_new(table, key)
        if table == "event" and new:
            if found := self._new_person(self.theirs(key), (table, key)):
                return found
        if table == "family":
            if found := self._new_person(
                [said["father"], said["mother"]], (table, key)
            ):
                return found
            if new:
                for child in self._logged.get(("child", "family", key), {}):
                    if ("child", child) in self.rows:
                        return self._unit_of("child", child)
        if table == "child":
            family = self.row("family", said["family"]) or {}
            changed = self.rows[table, key].columns
            # The proof of a parent who was already there is a fact of its own.
            people = [
                family.get(role)
                for role in ("father", "mother")
                if new or {f"{role}_proof", f"{role}_relation"} & changed
            ]
            if found := self._new_person([said["person"], *people], (table, key)):
                return found
            # Another parent, and what proves it.
            home = self.rows.get(("family", said["family"]))
            moved = home and not home.new
            if (
                moved
                and self._go_together((table, key), ("family", said["family"]))
                and any(
                    role in home.columns
                    and {f"{role}_proof", f"{role}_relation"} & changed
                    for role in ("father", "mother")
                )
            ):
                return self._unit_of("family", said["family"])
        if table in OWNERS:
            return self._unit_of_link(table, said)
        if table in ("place_name", "source_repository"):
            table = "place" if table == "place_name" else "source"
            key, new = said[table], self._is_new(table, said[table])
        if table == "tree" or table in SUPPORTS and new:
            return None
        return table, key

    def _unit_of_link(self, table: str, said: dict) -> Key | None:
        owner = next(name for name in OWNERS[table] if said[name] is not None)
        key = said[owner]
        if owner in SUPPORTS and self._is_new(owner, key):
            return None
        if owner == "child" and (owner, key) not in self.rows:
            home = (self.row("child", key) or {}).get("family")
            row = self.rows.get(("family", home))
            if (
                row
                and row.columns & {"father", "mother"}
                and self._go_together((table, said["id"]), ("family", home))
            ):
                return self._unit_of("family", home)
        if (owner, key) in self.rows:
            unit = self._unit_of(owner, key)
            if unit and (unit != (owner, key) or owner not in ("person", "family")):
                return unit
            if self._is_new(owner, key):
                return unit
        # Each document of somebody is a find of its own, and so is each note.
        if table != "citation_link" and owner != "event":
            kind = table.removesuffix("_link")
            return kind, said[kind]
        return owner, key

    def _go_together(self, *keys: Key) -> bool:
        """Both are there, or were cancelled at once."""
        rows = [(key, self.rows.get(key)) for key in keys]
        return all(row for _, row in rows) and (
            len({self.undone.by(key, row) for key, row in rows}) == 1
        )

    def _new_person(self, people: Iterable[str | None], key: Key) -> Key | None:
        """The first one who came with this row, or went with it.

        What stays once they are cancelled, about somebody else, is a line of its own.
        """
        by = self.undone.by(key, self.rows[key]) if key in self.rows else None
        for one in people:
            if self._is_new("person", one):
                gone = self.undone.by(("person", one), self.rows["person", one])
                if gone in (None, by):
                    return "person", one
        return None

    def theirs(self, event: str) -> list[str]:
        """Those who lived it, else those who were there."""
        lived, there = [], []
        rows = self.near("participant", "event", event) or self._last_there(event)
        for one in rows:
            people = [one["person"]]
            if one["family"]:
                family = self.row("family", one["family"]) or {}
                people = [family.get("father"), family.get("mother")]
            (lived if one["role"] in THEIRS else there).extend(filter(None, people))
        return [*dict.fromkeys(lived or there)]

    def _last_there(self, event: str) -> list[dict]:
        """Of an event that another batch took off."""
        return [
            said_in("participant", before)
            for (before,) in self.tree.execute(
                "SELECT before FROM change WHERE record = 'participant'"
                " AND after IS NULL AND before ->> 'event' = ? ORDER BY id LIMIT ?",
                (event, NEAR),
            )
        ]

    # What kind of fact it is

    def tie(self, person: str) -> dict | None:
        """What links somebody to the tree: a child first, the closest to the centre."""
        families = [
            (role, one)
            for role in ("father", "mother")
            for one in self.near("family", role, person)
        ]
        links = [
            {"as": role, "people": [child["person"]], "row": child["id"]}
            | {"proof": child[f"{role}_proof"]}
            for role, family in families
            for child in self.near("child", "family", family["id"])
        ]
        if links:
            return min(
                links,
                key=lambda one: (
                    one["proof"] == "candidat",
                    self.far.get(one["people"][0], NEAR),
                    one["row"],
                ),
            )
        for child in self.near("child", "person", person):
            if found := self.parents_of(child):
                return {"as": "child", "row": child["id"]} | found
        for role, family in families:
            other = family["mother" if role == "father" else "father"]
            if other:
                return {"as": "partner", "people": [other], "row": None, "proof": None}
        return None

    def parents_of(self, child: dict, roles: Iterable[str] = ()) -> dict | None:
        """Both of them, with the weakest of the two proofs."""
        family = self.row("family", child["family"]) or {}
        both = [one for one in ("father", "mother") if family.get(one)]
        both = [one for one in both if one in roles] or both
        proofs = [child[f"{one}_proof"] for one in both]
        return both and {
            "people": [family[one] for one in both],
            "proof": max(proofs, key=RANKS.index),
        }

    def state(self, unit: Key) -> str:
        row = self.rows.get(unit)
        if row is None or not row.said:
            return "cited"
        if row.new:
            return "new"
        return "removed" if row.after is None else "changed"

    def kind(self, unit: Key) -> str:
        table, key = unit
        state, row = self.state(unit), self.rows.get(unit)
        said = self.row(table, key) or {}
        if unit in self.replaced and (table != "person" or state == "new"):
            return "correction"
        if table == "person" and state == "new":
            tie = self.tie(key)
            if tie and tie["proof"] == "candidat":
                return "lead"
            return "ancestor" if self.far.get(key) else "relative"
        if state == "removed":
            return "correction"
        if table in ("child", "family"):
            return self._kind_of_link(table, state, said, row)
        if table == "event":
            if said.get("proof") == "candidat":
                return "lead"
            if state == "new":
                return "fact"
            if row and row.columns - {"proof"}:
                return "correction"
            if row:
                return self._firmer(row, "proof")
            only = {table for table, _ in self.units[unit]}
            return "document" if only == {"media_link"} else "proof"
        if table in ("media", "note") and state in ("new", "cited"):
            return "document" if table == "media" else "fact"
        if state == "new":
            return "fact"
        return "proof" if state == "cited" else "correction"

    def _kind_of_link(self, table: str, state: str, said: dict, row: Row | None) -> str:
        if table == "family":
            changed = row.columns & {"father", "mother"} if row else ()
            added = [said[role] for role in changed if said.get(role)]
            if added:
                return "ancestor" if set(added) & self.far.keys() else "relative"
            return {"new": "fact", "cited": "proof"}.get(state, "correction")
        parents = self.parents_of(said)
        if parents and parents["proof"] == "candidat":
            return "lead"
        if state == "new":
            family = self.row("family", said["family"]) or {}
            # As in _read_ancestors: a step-parent is not one.
            above = said["person"] in self.far and any(
                family.get(role)
                and said[f"{role}_proof"] != "candidat"
                and said[f"{role}_relation"] in RELATIONS
                for role in ("father", "mother")
            )
            return "ancestor" if above else "relative"
        if row and row.columns - {"father_proof", "mother_proof"}:
            return "correction"
        return self._firmer(row, "father_proof", "mother_proof") if row else "proof"

    def _firmer(self, row: Row, *columns: str) -> str:
        """A better proof is good news; a worse one corrects what was said."""
        weaker = any(
            RANKS.index(row.after[name]) > RANKS.index(row.before[name])
            for name in columns
        )
        return "correction" if weaker else "proof"

    # How to say it

    def whom(self, unit: Key) -> list[str]:
        """The people that the line leads to, the main one first."""
        table, key = unit
        said = self.row(table, key) or {}
        if table == "person":
            return [key]
        if table in ("name", "child"):
            return [said["person"]] if said else []
        if table == "event":
            return self.theirs(key)
        if table == "family":
            row = self.rows.get(unit)
            roles = ("father", "mother")
            first = [r for r in roles if row and r in row.columns and said.get(r)]
            return [
                *dict.fromkeys(said[r] for r in (*first, *roles) if said.get(r)),
            ]
        if table in ("media", "note"):
            links = [
                row.said
                for (kind, _), row in self.units.get(unit, {}).items()
                if kind == f"{table}_link"
            ]
            # Sent for somebody, and their portrait too.
            return [
                *dict.fromkeys(one for said in links for one in self._owners_of(said))
            ]
        return []

    def _owners_of(self, link: dict) -> list[str]:
        if link["family"]:
            family = self.row("family", link["family"]) or {}
            return [one for one in (family.get("father"), family.get("mother")) if one]
        return [link["person"]] if link["person"] else []

    def first(self, unit: Key) -> tuple[Key, Row]:
        """The row that stands for the whole line, and gives it its number."""
        rows = self.units[unit]
        return (unit, rows[unit]) if unit in rows else next(iter(rows.items()))

    def cancelled(self, unit: Key) -> int | None:
        return self.undone.by(*self.first(unit))

    def line(self, unit: Key) -> dict:
        """One find, for the interface to write in its own words."""
        table, key = unit
        said, state = self.row(table, key) or {}, self.state(unit)
        row, (_, first) = self.rows.get(unit), self.first(unit)
        rows = self.units[unit]
        people = [self.summary(one) for one in self.whom(unit)[:3]]
        line = {
            "id": f"a{first.first}",
            "kind": self.kind(unit),
            "what": table,
            "state": state,
            "person": people[0] if people else None,
            "others": people[1:],
            "at": self.batches[first.batch]["made_at"],
            "proof": said.get("proof"),
            "replaces": [self.summary(one) for one in self.replaced.get(unit, [])],
        }
        tie = None
        if table == "person":
            tie = self.tie(key)
            line["proof"] = tie and tie["proof"]
        elif table == "child":
            changed = row.columns if row else ()
            roles = [r for r in ("father", "mother") if f"{r}_proof" in changed]
            tie = self.parents_of(said, roles)
            tie = tie and {"as": "child", "row": key} | tie
            line["proof"] = tie and tie["proof"]
        if tie:
            line["tie"] = {
                "as": tie["as"],
                "people": [self.summary(one) for one in tie["people"]],
            }
        if table == "event":
            place = said.get("place") and self.row("place", said["place"])
            line |= {
                "type": said.get("type", "Unknown"),
                "date": said.get("date") or "",
                "place": place["label"] if place else "",
            }
            if state == "cited" and (gone := self._read_gone(rows.values())):
                line |= {"state": "unlinked", "gone": gone}
        elif table == "name":
            line["label"] = _name(said)
        elif table == "media":
            line["label"] = document_title(said) if said else ""
            # Taken off somebody, and not only their portrait.
            if (
                state == "cited"
                and all(one.after is None for one in rows.values())
                and any(not one.before.get("portrait") for one in rows.values())
            ):
                line["state"] = "unlinked"
            line["portrait"] = state == "cited" and all(
                one.after and one.after.get("portrait") for one in rows.values()
            )
        elif table in ("place", "source", "repository"):
            line["label"] = said.get("label") or said.get("title") or said.get("name")
        elif table == "child" and state == "changed":
            line["gone"] = self._read_lost(row)
        if state == "changed":
            line["changes"] = self._changes(table, row)
        batch = self.cancelled(unit)
        at = self.undone.batches[batch]["made_at"] if batch else None
        line["cancelled"] = {"id": f"r{batch}", "at": at} if batch else None
        return line | self._evidence(unit, tie)

    def _read_gone(self, rows: Iterable[Row]) -> list[dict]:
        """Those who were only taken off an event that stays."""
        if any("role" not in one.said or one.after for one in rows):
            return []
        gone = dict.fromkeys(who for one in rows for who in self._owners_of(one.said))
        return [self.summary(one) for one in gone]

    def _read_lost(self, row: Row) -> list[dict]:
        """The parents that a child has no more, when nobody takes their place."""
        old, new = (
            self.row("family", said["family"]) or {} for said in (row.before, row.after)
        )
        return [
            self.summary(old[role])
            for role in ("father", "mother")
            if old.get(role) and not new.get(role)
        ]

    def _changes(self, table: str, row: Row) -> list[dict]:
        """Before and after, only for what can be read."""
        both = [dict(row.before), dict(row.after)]
        for said in both:
            if table == "event":
                place = said["place"] and self.row("place", said["place"])
                said["place"] = place["label"] if place else ""
            if table == "name":
                said["name"] = _name(said)
            if table == "person":
                said["private"] = "yes" if said["private"] else ""
            if table == "place":
                said["coordinates"] = _spot(said)
            if table == "family":
                for role in ("father", "mother"):
                    name = said[role] and self.summary(said[role])
                    said[role] = _name(name) if name else ""
        names = {
            "person": ("sex", "private"),
            "name": ("name", "call", "nick"),
            "family": ("father", "mother", "type"),
            "child": ("father_relation", "mother_relation")
            + ("father_proof", "mother_proof"),
            "event": ("type", "date", "place", "description", "proof"),
            "place": ("label", "coordinates"),
            "source": ("title",),
            "citation": ("page",),
            "media": ("title", "date"),
            "repository": ("name",),
        }.get(table, ())
        before, after = both
        return [
            {"what": name, "before": before[name] or "", "after": after[name] or ""}
            for name in names
            if before[name] != after[name]
        ]

    def _evidence(self, unit: Key, tie: dict | None) -> dict:
        """The record that says it: its image when there is one, and its name."""
        rows = [
            (table, row.said)
            for (table, _), row in self.units[unit].items()
            if row.after is not None
        ]
        cited = [said["citation"] for table, said in rows if table == "citation_link"]
        shown = [said["media"] for table, said in rows if table == "media_link"]
        if tie and tie["row"] is not None:
            links = self.near("citation_link", "child", tie["row"])
            cited = [one["citation"] for one in links] + cited
        table, key = unit
        if table in OWNERS["citation_link"] and not cited:
            cited = [one["citation"] for one in self.near("citation_link", table, key)]
        if table == "event":
            shown += [one["media"] for one in self.near("media_link", "event", key)]
        cited = [*dict.fromkeys(cited)][:5]
        if table == "media":
            shown = [key]
        else:
            shown = [
                link["media"]
                for one in cited
                for link in self.near("media_link", "citation", one)
            ] + shown
        document = next(filter(None, (self.live("media", one) for one in shown)), None)
        source = self.cited(cited[0]) if cited else ""
        return {"document": document and describe(document), "source": source}

    def cited(self, citation: str) -> str:
        """The source and the page, while they are in the tree."""
        said = self.tree.execute(
            f"SELECT {CUT.format('title')}, {CUT.format('page')} FROM citation"  # noqa: S608
            " JOIN source ON source.id = source WHERE citation.id = ?",
            (citation,),
        ).fetchone()
        return ", ".join(short(text) for text in said or () if text)


def chain_rows(
    lost: dict[Key, dict], rows: dict[Key, Row]
) -> Iterator[tuple[Key, dict]]:
    yield from lost.items()
    for key, row in rows.items():
        yield key, row.said


def _name(said: dict) -> str:
    parts = (said.get("given"), said.get("prefix"), said.get("surname"))
    return " ".join(filter(None, parts))


def _spot(place: dict) -> str:
    if place["latitude"] is None:
        return ""
    both = (f"{place[name]:.6f}" for name in ("latitude", "longitude"))
    said = ", ".join(one.rstrip("0").rstrip(".") for one in both)
    return said + (" (endroit approximatif)" if place["approximate"] else "")
