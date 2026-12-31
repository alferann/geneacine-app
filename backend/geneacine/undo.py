"""Taking back what a search wrote, and putting it back.

A plan says all that goes and all that comes back, before anything is written: what
was asked, and what rests on it. It is then done in one batch, or not at all. The log
keeps every row, so that a cancelled batch can be cancelled in turn.

`refusal` tells a search that the user already said no to the same thing.
"""

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from hashlib import sha256
from typing import NamedTuple

from . import dates
from .ancestry import short
from .finds import (
    LINKED,
    NEAR,
    REDO,
    RESEARCH,
    SUPPORTS,
    TAKEN_BACK,
    UNDO,
    USER,
    Key,
    Row,
    Undone,
    as_json,
    is_research,
    last_said,
    read_rows,
    said_in,
)
from .person import THEIRS
from .records import COLUMNS, OWNED
from .subjects import plain

# What refers to a record without being attached to it, by table.
USERS: dict[str, list[tuple[str, str]]] = {table: [] for table in COLUMNS}
for _table, _columns in COLUMNS.items():
    for _name, _column in _columns.items():
        target = _column.target
        if target and _table not in OWNED.get(target, ()):
            USERS[target].append((_table, _name))
NO_PROOF = {"proof": "sans_source", "relation": "Birth"}
# What a story keeps of a row: who it refers to, and how they are linked.
KEPT = {
    table: LINKED[table]
    + tuple(name for name in columns if name.endswith(("_proof", "_relation")))
    for table, columns in COLUMNS.items()
}


class Said(NamedTuple):
    """One change of a row, without its texts: some are long."""

    change: int
    batch: int
    who: str
    before: dict | None
    after: dict | None
    # What it wrote, as hashes.
    wrote: dict[str, int]


def _kept(table: str, row: dict | None) -> dict | None:
    return row and {name: row[name] for name in KEPT[table]}


class Plan:
    """What it takes for these rows to be again as they were."""

    def __init__(
        self,
        tree: sqlite3.Connection,
        rows: dict[Key, Row],
        asked: set[Key],
        *,
        since: int,
        undone: Undone,
        strict: bool = False,
    ):
        """All of `rows` must still be as they were written; `asked` go away.

        `since` is the first batch that they are about: what an older one left alone
        stays so. Unless it is `strict`, what the user cancelled since does not count
        as a change.
        """
        self.tree, self.rows, self.asked = tree, rows, asked
        self.gone: dict[Key, dict] = {}  # each with what now() says of it
        self.back: dict[Key, dict] = {}
        # The rows that stop everything, and why: changed, missing, centre or together.
        self.stops: dict[Key, str] = {}
        self._now: dict[Key, tuple[int, dict] | None] = {}
        self._loose: dict[Key, None] = {}
        self._to_check: dict[Key, None] = {}
        self._stories: dict[Key, list] = {}
        # The rows of `back`, by what they refer to; the events that somebody left.
        self._referring: dict[tuple, dict[Key, None]] = defaultdict(dict)
        self._left: set[str] = set()
        self._used: dict[int, set[Key]] = {}
        # The batches of the searches whose last word on a row is lost, by row.
        self.lost: dict[Key, set[int]] = {}
        # The change of somebody else that would be lost, by row.
        self.blame: dict[Key, int] = {}
        self._strict, self._since, self._undone = strict, since, undone
        if all(self._hash(key) == rows[key].was for key in asked):
            return
        new = []
        for key, row in rows.items():
            now = self._hash(key)
            if now == row.was or key in self.gone:
                continue
            # For the family of somebody who goes, see _replace.
            looked = key not in asked and key[0] in ("family", "child")
            if not looked and (
                row.shared
                or (now != row.now and (strict or self._is_changed(key, row)))
            ):
                self.stops[key] = "changed"
            elif key not in asked:
                continue
            elif row.was is not None:
                self._put_back(key, self._read_before(key, row))
            else:
                new.append(key)
        for key, row in rows.items():
            if key[0] == "family" and key in self.back and not strict:
                self._part_children(key, row.batch)
        # Once nothing that was there before refers to them any more.
        for key in new:
            if key[0] in SUPPORTS:
                self._loose[key] = None
            else:
                self._remove(key)
        self._settle()
        self._check_links()
        self._check_writers()

    def _put_back(self, key: Key, row: dict) -> None:
        """What the row does not refer to any more may have nothing else."""
        table, now = key[0], self.now(*key)
        planned = self.back.get(key) or now
        self.back[key] = row
        for name in LINKED[table]:
            self._referring[table, name, row[name]][key] = None
            said = [now] if now else []
            # What it referred to in between, too.
            said += [one.after for one in self._story(key) if one.after and now]
            for one in {then[name] for then in said} - {None, row[name]}:
                self._to_check[COLUMNS[table][name].target, one] = None
        if table == "child" and planned and planned["family"] != row["family"]:
            self._back_home(key, row["family"], planned["family"])

    def _back_home(self, child: Key, home: str, left: str) -> None:
        """A parent of that family may have been cancelled while the child was away."""
        moved = self._came(child, "family", left)[0]
        story = [one for one in self._story(("family", home)) if one.batch <= moved]
        if not story or not story[-1].after or not self._is_there("family", home):
            return
        family = self._whole(("family", home))
        for role in ("father", "mother"):
            then = story[-1].after[role]
            if family[role] != then:
                steps = [*self._before(("family", home), role, then, moved + 1)]
                if steps:
                    self._part(child, role, family, steps[-1][0])

    def _read_before(self, key: Key, row: Row) -> dict:
        """The whole row: `rows` only have what is shown, sometimes backwards."""
        before = self._read_log("before", row.first)
        if self._strict or self._hash(key) in (row.now, None):
            return before
        # What was cancelled since stays so.
        now = self._whole(key)
        return now | {
            name: before[name]
            for name, values in row.wrote.items()
            if hash(now[name]) in values
        }

    def _read_log(self, column: str, change: int) -> dict | None:
        """One version at a time: some are long."""
        (text,) = self.tree.execute(
            f"SELECT {column} FROM change WHERE id = ?",  # noqa: S608
            (change,),
        ).fetchone()
        return text and json.loads(text)

    def _is_changed(self, key: Key, row: Row) -> bool:
        """By somebody else since, and that was not cancelled."""
        for one in self._story(key):
            # Marked confidential since, it stays so: nothing of the search is in that.
            if one.change > row.last and {*one.wrote} != {"private"}:
                wrote = {name: {value} for name, value in one.wrote.items()}
                said = Row(one.change, one.change, one.batch, one.before, one.after)
                said.wrote, said.holds = wrote, dict.fromkeys(wrote, True)
                if not self._undone.by(key, said):
                    return True
        return False

    def now(self, table: str, key: str | int) -> dict | None:
        """What the row says now, without what is only text."""
        self._hash((table, key))
        found = self._now[table, key]
        return found and found[1]

    def _hash(self, key: Key) -> int | None:
        """As in the rows of the log."""
        if key not in self._now:
            text = self._read(*key)
            self._now[key] = text and (hash(text), said_in(key[0], text))
        found = self._now[key]
        return found and found[0]

    def _read(self, table: str, key: str | int) -> str | None:
        found = self.tree.execute(
            f"SELECT {as_json(table)} FROM {table} WHERE id = ?",  # noqa: S608
            (key,),
        ).fetchone()
        return found and found[0]

    def _whole(self, key: Key) -> dict:
        """To write it again with something else."""
        return self.back.get(key) or json.loads(self._read(*key))

    def _then(self, table: str, column: str, key: str | int) -> dict[Key, dict]:
        """The rows that refer to this record once the plan is done."""
        found = {
            (table, row[0]): None
            for row in self.tree.execute(
                f"SELECT id FROM {table} WHERE {column} = ?",  # noqa: S608
                (key,),
            )
        }
        found |= self._referring.get((table, column, key), {})
        rows = {
            one: self.back.get(one) or self.now(*one)
            for one in found
            if one not in self.gone
        }
        return {one: row for one, row in rows.items() if row and row[column] == key}

    # What a row said before

    def _story(self, key: Key) -> list[Said]:
        """Each change since the row was added.

        Without what was cancelled and put back: it only says again what was said.
        """
        if key not in self._stories:
            self._stories[key] = self._read_story(key)
        return self._stories[key]

    def _read_story(self, key: Key) -> list[Said]:
        story = []
        for change, batch, who, *texts in self.tree.execute(
            "SELECT change.id, batch, who, before, after FROM change"
            " JOIN batch ON batch.id = batch"
            " WHERE record = ? AND record_id = ? AND who NOT IN (?, ?)"
            " ORDER BY change.id",
            (*key, UNDO, REDO),
        ):
            before, after = (json.loads(text) if text else None for text in texts)
            if before is None:
                # The number of a link can be the one of another that is gone.
                story = []
            wrote = {
                name: hash(value)
                for name, value in (after or {}).items()
                if before is None or before[name] != value
            }
            both = (_kept(key[0], row) for row in (before, after))
            story.append(Said(change, batch, who, *both, wrote))
        return story

    def _came(
        self, key: Key, column: str, value: str | int, until: int | None = None
    ) -> tuple[int, dict | None, set[str]]:
        """The last batch, before `until`, that made the row refer to this record, what
        it said before that batch (None when it was not there), and the columns that
        the batch changed."""
        story = [one for one in self._story(key) if until is None or one.batch < until]
        found = 0
        for one in story:
            before, after = one.before or {}, one.after or {}
            if after.get(column) == value != before.get(column):
                found = one.batch
        said = [one for one in story if one.batch == found]
        if not said or said[0].before is None:
            return found, None, set()
        before = self._read_log("before", said[0].change)
        after = self._read_log("after", said[-1].change) or {}
        return found, before, {c for c in before if before[c] != after.get(c)}

    def _before(
        self, key: Key, column: str, value: str | int | None, until: int | None = None
    ) -> Iterator[tuple[int, dict | None, set[str]]]:
        """As _came, one step further back as long as whoever was there is gone too.

        Always to an older batch: the same one can have come, left and come again.
        """
        target = COLUMNS[key[0]][column].target
        while value is not None and not self._is_there(target, value):
            until, before, changed = self._came(key, column, value, until)
            yield until, before, changed
            value = before and before[column]

    def _is_there(self, table: str, key: str | int) -> bool:
        return (table, key) not in self.gone and (
            (table, key) in self.back or self.now(table, key) is not None
        )

    def _let_go(self, one: Key, column: str, value: str | int) -> bool:
        """The row was there before it referred to this record: it does as before."""
        table = one[0]
        row, first = dict(self._whole(one)), 0
        for batch, before, changed in self._before(one, column, value):
            if before is None:
                return False
            row |= {name: before[name] for name in changed}
            first = batch
        if not all(
            row[name] is None or self._is_there(COLUMNS[table][name].target, row[name])
            for name in LINKED[table]
        ):
            return False
        self._put_back(one, row)
        if table == "child":
            # The records of the new parents.
            for link in self._links(one):
                if self._writer(*link) >= first:
                    self._remove(link)
        return True

    def _links(self, child: Key) -> list[Key]:
        return [link for table in OWNED["child"] for link in self._then(table, *child)]

    # What goes away

    def _remove(self, first: Key) -> None:
        left = [first]
        while left:
            table, key = one = left.pop()
            now = self.now(table, key)
            if one in self.gone or now is None:
                continue
            self.gone[one] = now
            self.back.pop(one, None)
            if table == "participant" and one not in self.rows:
                self._left.add(now["event"])
            for name in LINKED[table]:
                if now[name] is not None:
                    self._to_check[COLUMNS[table][name].target, now[name]] = None
            with_it = [(owned, table) for owned in OWNED.get(table, ())]
            with_it += [
                one
                for one in USERS[table]
                if one in (("child", "person"), ("participant", "event"))
            ]
            for user, column in with_it:
                for row in self._then(user, column, key):
                    if row in self.asked or not self._let_go(row, column, key):
                        left.append(row)
            for user, column in USERS[table]:
                if (user, column) in with_it:
                    continue
                if user == "family":
                    self._to_check |= dict.fromkeys(self._then(user, column, key))
                elif user == "tree" and self._then(user, column, key):
                    self.stops[one] = "centre"

    def _settle(self) -> None:
        """What nothing holds any more goes too, until all that is left holds."""
        people: dict[str, None] = {}
        while self._to_check or people or self._loose:
            if not self._to_check:
                if people:
                    # All at once: the same family would be read for each of them.
                    self._settle_people([*people])
                    people = {}
                else:
                    self._settle_supports()
                continue
            (table, key), _ = self._to_check.popitem()
            if (table, key) in self.gone or self.now(table, key) is None:
                continue
            if table == "family":
                self._settle_family(key)
            elif table == "event":
                self._settle_event(key)
            elif table == "person":
                people[key] = None
            elif table in SUPPORTS:
                self._loose[table, key] = None

    def _settle_event(self, key: str) -> None:
        """Without anybody, unless it was already so."""
        if self._then("participant", "event", key):
            return
        if key in self._left or self._writer("event", key) >= self._since:
            self._remove(("event", key))

    def _settle_family(self, key: str | int) -> None:
        for role in ("father", "mother"):
            family = self._whole(("family", key))
            if family[role] and not self._is_there("person", family[role]):
                self._replace(key, role)
        family = self._whole(("family", key))
        left = [r for r in ("father", "mother") if family[r]]
        children = self._then("child", "family", key)
        held = children or self._then("participant", "family", key)
        if self._writer("family", key) >= self._since and (
            not left or (not held and len(left) < 2)
        ):
            self._remove(("family", key))
            return
        # Those still in this family may no longer be linked to the rest of the tree.
        kept = [family[r] for r in left] + [c["person"] for c in children.values()]
        if kept:
            self._to_check["person", kept[0]] = None

    def _replace(self, key: str | int, role: str) -> None:
        """The parent who was there before the one who goes, if there was one."""
        one, other = ("family", key), "mother" if role == "father" else "father"
        family, first = dict(self._whole(one)), 0
        for batch, before, changed in self._before(one, role, family[role]):
            if before is None:
                family[role] = None
            else:
                if other in changed:
                    # The rest of the row is about both of them.
                    changed = {role}
                family |= {name: before[name] for name in changed}
            first = batch or first
        self._put_back(one, family)
        for child in self._then("child", "family", key):
            self._part(child, role, family, first)
        for event, row in self._then("participant", "family", key).items():
            if self._writer(*event) >= first and self._writer("event", row["event"]):
                self._remove(event)

    def _part_children(self, key: Key, first: int) -> None:
        """The family is again as before this batch: its children stay as they were."""
        now, then = self.now(*key), self.back[key]
        for role in ("father", "mother"):
            if now and now[role] and now[role] != then[role]:
                for child in self._then("child", "family", key[1]):
                    if child not in self.asked:
                        self._part(child, role, then, first)

    def _part(self, child: Key, role: str, family: dict, first: int) -> None:
        """The link of a child whose parent goes: the one with the other parent stays,
        and so does what proves it."""
        other = "mother" if role == "father" else "father"
        columns = [f"{role}_{name}" for name in NO_PROOF]
        since = [one for one in self._story(child) if one.batch >= first]
        row = self._whole(child)
        if since and since[0].before is None:
            before = {f"{role}_{name}": value for name, value in NO_PROOF.items()}
            says_other = family[other] and (
                row[f"{other}_proof"] != NO_PROOF["proof"]
                or self._writer("person", family[other]) >= self._since
            )
            if self._writer(*child) and not says_other:
                self._remove(child)
                return
            if family[role]:
                # The child of the one who goes, never of the one who comes back.
                self.stops[child] = "together"
                return
        else:
            before = since[0].before if since else row
        self._put_back(child, row | {name: before[name] for name in columns})
        for link in self._links(child):
            batch = self._writer(*link)
            if batch and batch >= first and not self._proves(link, child, other, batch):
                self._remove(link)

    def _proves(self, link: Key, child: Key, other: str, batch: int) -> bool:
        """Whether what this batch attached to the link is about the other parent."""
        row = self._whole(child)
        family = self._whole(("family", row["family"]))
        if not family[other]:
            return False
        names = {f"{other}_{name}" for name in NO_PROOF}
        said = [one for one in self._story(child) if one.batch == batch]
        for one in said:
            # Unless that was cancelled already.
            nothing = {f"{other}_{name}": value for name, value in NO_PROOF.items()}
            before, after = one.before or nothing, one.after
            if after and any(after[n] != before[n] != row[n] for n in names):
                return True
        if self._came(("family", family["id"]), other, family[other])[0] == batch:
            return True
        role = "father" if other == "mother" else "mother"
        if any(
            one.batch == batch and role in one.wrote
            for one in self._story(("family", family["id"]))
        ):
            return False
        # Nothing says it: a line only takes its own, and what proved nobody else.
        story = self._story(child)
        then = next((o.after for o in reversed(story) if o.batch <= batch), None)
        then = then or next((one.before for one in story if one.before), row)
        proved = then[f"{other}_proof"] != NO_PROOF["proof"]
        return proved and not said and link not in self.rows

    def _settle_people(self, people: list[str]) -> None:
        """Those who are only in the tree thanks to somebody who goes."""
        staying: set[str] = set()
        apart: dict[str, None] = {}
        # Each family and each event is read once, however many people are there.
        read: set[Key] = set()
        for person in people:
            if person in staying or person in apart or ("person", person) in self.gone:
                continue
            group, holds = {person: None}, False
            for one in (queue := [person]):
                holds = self._writer("person", one) < self._since or bool(
                    self._then("tree", "root", one)
                )
                near = [] if holds else dict.fromkeys(self._neighbours(one, read))
                holds |= any(other in staying for other in near)
                queue += [other for other in near if other not in group]
                group |= dict.fromkeys(near)
                if holds:
                    staying |= group.keys()
                    break
            else:
                apart |= group
        read = set()
        for person in apart:
            group, tied = {person: None}, False
            if ("person", person) in read or ("person", person) in self.gone:
                continue
            for one in (queue := [person]):
                read.add(("person", one))
                for other in self._neighbours(one, read, planned=False):
                    if other not in apart:
                        tied = True
                    elif other not in group:
                        group[other] = None
                        queue.append(other)
            # Unless they were already apart: a search left them so.
            if tied:
                for one in group:
                    self._remove(("person", one))

    def _neighbours(
        self, person: str, read: set[Key], *, planned: bool = True
    ) -> list[str]:
        """Those of the same families and events, but for the ones already `read`.

        Once the plan is done, or as things are when it is not `planned`.
        """

        def near(table: str, column: str, key: str | int) -> list[dict]:
            if planned:
                return [*self._then(table, column, key).values()]
            found = self.tree.execute(
                f"SELECT id FROM {table} WHERE {column} = ?",  # noqa: S608
                (key,),
            )
            return [self.now(table, row[0]) for row in found.fetchall()]

        found = []
        left = [
            ("family", row["id"])
            for role in ("father", "mother")
            for row in near("family", role, person)
        ]
        left += [("family", row["family"]) for row in near("child", "person", person)]
        left += [
            ("event", row["event"]) for row in near("participant", "person", person)
        ]
        while left:
            table, key = one = left.pop()
            if key is None or one in read or planned and one in self.gone:
                continue
            read.add(one)
            there = near("participant", table, key)
            if table == "event":
                found += [row["person"] for row in there]
                left += [("family", row["family"]) for row in there]
            else:
                back = self.back.get(one) if planned else None
                family = back or self.now(*one) or {}
                found += [family.get("father"), family.get("mother")]
                found += [row["person"] for row in near("child", "family", key)]
                left += [("event", row["event"]) for row in there]
        return [
            one
            for one in found
            if one and not (planned and ("person", one) in self.gone)
        ]

    def _settle_supports(self) -> None:
        """A place, a source or a document that a search added, and nobody uses."""
        while self._loose:
            (table, key), _ = self._loose.popitem()
            if (table, key) in self.gone or not self._writer(table, key):
                continue
            if any(self._then(user, name, key) for user, name in USERS[table]):
                continue
            if self._writer(table, key) < self._since and not self._served(table, key):
                # An older search left it so.
                continue
            self._remove((table, key))
            for one in [*self._to_check]:
                if one[0] in SUPPORTS:
                    self._loose[one] = None
                    del self._to_check[one]

    def _served(self, table: str, key: str | int) -> bool:
        """Whether something else used it in the batch that added it."""
        batch = self._writer(table, key)
        if batch not in self._used:
            self._used[batch] = {
                (COLUMNS[record][name].target, value)
                for record, after in self.tree.execute(
                    "SELECT record, after FROM change"
                    " WHERE batch = ? AND after IS NOT NULL",
                    (batch,),
                )
                for name, value in said_in(record, after).items()
                if value is not None
                and name in LINKED[record]
                and (record, name) in USERS[COLUMNS[record][name].target]
            }
        return (table, key) in self._used[batch]

    def _writer(self, table: str, key: str | int) -> int:
        """The batch of the search that added it; 0 for what anybody else did."""
        return self.tree.execute(
            "SELECT coalesce(max(batch), 0) FROM change"
            " JOIN batch ON batch.id = batch WHERE record = ? AND record_id = ?"
            " AND before IS NULL AND (who = ? OR who LIKE ? || ' %')",
            (table, key, RESEARCH, RESEARCH),
        ).fetchone()[0]

    # Whether it can be done

    def _check_links(self) -> None:
        for (table, key), row in self.back.items():
            for name in LINKED[table]:
                one = COLUMNS[table][name].target, row[name]
                if row[name] is None or one in self.back:
                    continue
                if one in self.gone or self.now(*one) is None:
                    self.stops[table, key] = "missing"

    def _check_writers(self) -> None:
        """Only what the searches wrote may be lost: anything else stops the plan, even
        what a search wrote over since. The link of a photo, or of a portrait, goes with
        its person: it is said, and the photo stays.
        """
        for key in (*self.gone, *self.back):
            now = json.loads(self._read(*key) or "null")
            if now is None or self._strict and key in self.rows:
                continue
            then = {} if key in self.gone else self.back[key]
            left = {name for name in now if name not in then or then[name] != now[name]}
            if key in self.gone:
                # Marked since, what goes stays hidden: see Mask in reading.py.
                left.discard("private")
            last = set(left)
            # Not kept: there can be thousands of rows, that are asked for once.
            for one in reversed(self._stories.get(key) or self._read_story(key)):
                said = left & one.wrote.keys()
                # From there on, it is what the row says again.
                again = {n for n in said if n in then and one.wrote[n] == hash(then[n])}
                left -= again
                said -= again
                if said and is_research(one.who):
                    # A value that was cancelled since is no longer theirs.
                    said = {n for n in said & last if one.wrote[n] == hash(now[n])}
                    last -= said
                    if said:
                        self.lost.setdefault(key, set()).add(one.batch)
                elif said and not (key in self.gone and key[0] == "media_link"):
                    self.stops[key] = "changed"
                    self.blame[key] = one.change
                    break

    @property
    def digest(self) -> str:
        """Another one as soon as the plan, or a row that it touches, is another."""
        said = sha256()
        # One row at a time: some are long.
        for what, rows in (("gone", self.gone), ("back", self.back)):
            for key in sorted(rows, key=str):
                then = json.dumps(self.back.get(key))
                said.update(json.dumps([what, *key, self._read(*key), then]).encode())
        return said.hexdigest()[:32]

    def apply(self) -> None:
        """Inside a batch."""
        # Records point at each other: the links are checked when the batch ends.
        self.tree.execute("PRAGMA defer_foreign_keys = ON")
        # The tables and the columns come from the code.
        for table, key in self.gone:
            self.tree.execute(f"DELETE FROM {table} WHERE id = ?", (key,))  # noqa: S608
        for (table, key), row in self.back.items():
            names = [name for name in row if name != "id"]
            if self.now(table, key) is None:
                every = ", ".join(row)
                marks = ", ".join(f":{name}" for name in row)
                query = f"INSERT INTO {table} ({every}) VALUES ({marks})"  # noqa: S608
            else:
                changes = ", ".join(f"{name} = :{name}" for name in names)
                query = f"UPDATE {table} SET {changes} WHERE id = :id"  # noqa: S608
            self.tree.execute(query, row)


class Exact(Plan):
    """Only what one batch wrote, all as it was before: for what the user did.

    Nothing else goes with it: what changed since, or came to rest on it, stops it.
    """

    def __init__(self, tree: sqlite3.Connection, rows: dict[Key, Row]):
        super().__init__(tree, rows, set(), since=0, undone=None, strict=True)
        # Backwards: what took the place of a row leaves before the row comes back.
        for key, row in reversed(rows.items()):
            now = self._hash(key)
            if now == row.was:
                continue
            if now != row.now:
                self.stops[key] = "changed"
            elif row.was is None:
                self.gone[key] = self.now(*key)
            else:
                self.back[key] = self._read_log("before", row.first)
        for table, key in self.gone:
            for user, columns in COLUMNS.items():
                for name, column in columns.items():
                    if column.target == table:
                        left = self._then(user, name, key)
                        self.stops |= dict.fromkeys(left, "changed")
        for key, before in self.back.items():
            if key[0] != "family" or not (now := self.now(*key)):
                continue
            if any(before[role] != now[role] for role in ("father", "mother")):
                self._check_family(key[1], rows[key].batch)
        self._check_links()

    def _check_family(self, family: str, batch: int) -> None:
        """A parent added in place is now also the parent of any later child.
        A wedding added since would lose a partner too. Allow an intervening
        change that was itself taken back."""
        for table in ("child", "participant"):
            for key in self._then(table, "family", family):
                first = self.tree.execute(
                    "SELECT before FROM change WHERE record = ? AND record_id = ?"
                    " AND batch > ? ORDER BY id LIMIT 1",
                    (*key, batch),
                ).fetchone()
                if first and first[0] != self._read(*key):
                    self.stops[key] = "changed"


# What the user said no to


class Who(NamedTuple):
    """Somebody, by their number, their name, or both when they are not in the tree."""

    id: str | None
    name: str = ""


class Fact(NamedTuple):
    """What a search can say of somebody.

    what    parent, event or name
    detail  father or mother; the type of the event; nothing for a name
    value   the name of the parent; what dates.say() makes of the date, then the place;
            the name
    """

    what: str
    person: Who
    detail: str
    value: tuple[str, ...]
    other: str | None = None  # the number of the parent


def parent_of(child: Who, role: str, parent: Who) -> Fact:
    return Fact("parent", child, role, (parent.name,), parent.id)


def event_of(person: Who, kind: str, date: dict | None, place: str = "") -> Fact:
    said = short(dates.say(date)) if date else ""
    return Fact("event", person, kind, (said, short(place)))


def name_of(person: Who, name: str) -> Fact:
    return Fact("name", person, "", (name,))


class Refusal(NamedTuple):
    fact: Fact
    # What it was based on: the title and the page of each citation.
    proofs: frozenset[tuple[str, str]]
    at: str
    batch: int
    # Whom the event was also about, and whether it or the couple was confidential:
    # what is gone stays as masked as it was.
    beside: frozenset[str] = frozenset()
    private: bool = False


def refusal(
    tree: sqlite3.Connection, fact: Fact, proofs: Iterable[tuple[str, str]]
) -> Refusal | None:
    """The time that the user cancelled this, unless something new proves it.

    `proofs` are the title of the source and the page, for each citation. One that the
    cancelled fact did not have is a new proof, and the search may write it again.
    """
    said = {_words(*proof) for proof in proofs}
    for one in reversed(refusals(tree)):
        if said <= {_words(*proof) for proof in one.proofs} and _same(
            tree, one.fact, fact
        ):
            return one
    return None


def _same(tree: sqlite3.Connection, one: Fact, other: Fact) -> bool:
    if (one.what, one.detail) != (other.what, other.detail):
        return False
    if not _same_person(tree, one.person, other.person):
        return False
    if one.what == "parent":
        parents = (Who(fact.other, fact.value[0]) for fact in (one, other))
        return _same_person(tree, *parents)
    return [*map(_words, one.value)] == [*map(_words, other.value)]


def _same_person(tree: sqlite3.Connection, one: Who, other: Who) -> bool:
    """By number, or by name once the one who was cancelled is gone.

    Somebody found again gets another number.
    """
    if one.id == other.id:
        return True
    row = tree.execute("SELECT 1 FROM person WHERE id = ?", (one.id,)).fetchone()
    return row is None and _words(one.name) == _words(other.name) != ()


def _words(*texts: str) -> tuple:
    """ "Vue 12" and "vue n°12" are not the same, but "Vue  12" and "vue 12" are."""
    return tuple(word for text in texts for word in re.findall(r"\w+", plain(text)))


class _Lookup:
    """Only the records a cancelled batch touches: never reads the whole tree."""

    def __init__(self, tree: sqlite3.Connection, undone: Undone):
        self.tree = tree
        self.undone = undone
        self.rows: dict[Key, Row] = {}
        self._live: dict[Key, dict | None] = {}
        self._near: dict[tuple, dict[int | str, dict]] = {}
        self._logged: dict[tuple, dict[int | str, dict]] = defaultdict(dict)
        for (table, key), said in undone.lost.items():
            for name in LINKED[table]:
                if said[name] is not None:
                    self._logged[table, name, said[name]][key] = said

    def row(self, table: str, key: str | int) -> dict | None:
        if row := self.rows.get((table, key)):
            return row.before
        if (table, key) not in self._live:
            found = self.tree.execute(
                f"SELECT {as_json(table)} FROM {table} WHERE id = ?",  # noqa: S608
                (key,),
            ).fetchone()
            self._live[table, key] = found and said_in(table, found[0])
        return (
            self._live[table, key]
            or self.undone.lost.get((table, key))
            or last_said(self.tree, table, key)
        )

    def near(self, table: str, column: str, key: str | int) -> Collection[dict]:
        if (table, column, key) not in self._near:
            found = {
                row[0]: said_in(table, row[1])
                for row in self.tree.execute(
                    f"SELECT id, {as_json(table)} FROM {table}"  # noqa: S608
                    f" WHERE {column} = ? ORDER BY id LIMIT ?",
                    (key, NEAR),
                )
            }
            self._near[table, column, key] = found or self._logged.get(
                (table, column, key), {}
            )
        return self._near[table, column, key].values()

    def who(self, person: str) -> Who:
        names = self.near("name", "person", person)
        name = min(names, key=lambda one: (one["position"], one["id"]), default={})
        parts = (name.get("given"), name.get("prefix"), name.get("surname"))
        return Who(person, " ".join(filter(None, parts)))

    def around(self, table: str, key: str | int) -> tuple[frozenset[str], bool]:
        """Everybody that an event is about, those who were taken off it too, and
        whether it says something confidential. A couple that is not known may be."""
        said = self.row(table, key)
        if table == "name" or not said:
            return frozenset(), False
        people, private = set(), bool(said.get("private"))
        there = [said] if table == "child" else [*self.near("participant", table, key)]
        there += [
            row.before
            for (name, _), row in self.rows.items()
            if table == "event" and name == "participant" and row.before["event"] == key
        ]
        for one in there:
            if table == "event":
                people.add(one["person"])
            if one["family"]:
                family = self.row("family", one["family"])
                private = private or family is None or bool(family["private"])
                if table == "event":
                    people |= {family["father"], family["mother"]} if family else set()
        return frozenset(people - {None}), private

    def theirs(self, event: str) -> list[str]:
        lived, there = [], []
        for one in self.near("participant", "event", event):
            people = [one["person"]]
            if one["family"]:
                family = self.row("family", one["family"]) or {}
                people = [family.get("father"), family.get("mother")]
            (lived if one["role"] in THEIRS else there).extend(filter(None, people))
        return [*dict.fromkeys(lived or there)]


def refusals(tree: sqlite3.Connection) -> list[Refusal]:
    """Every fact that was cancelled and not put back, the oldest first."""
    undone = Undone(tree)
    batches = [row for row in undone.batches.values() if row["who"] != REDO]
    # An event that they took off somebody by hand, unless they put it back.
    by_hand = tree.execute(
        "SELECT DISTINCT batch.id, made_at, who FROM change"
        " JOIN batch ON batch.id = batch WHERE who = ? AND why NOT LIKE ?"
        " AND record = 'participant' AND after IS NULL"
        " AND record_id NOT IN (SELECT id FROM participant)",
        (USER, TAKEN_BACK),
    ).fetchall()
    for row in by_hand:
        for key, one in read_rows(tree, [row["id"]]).items():
            if one.after is None:
                undone.lost.setdefault(key, one.before)
    lookup = _Lookup(tree, undone)
    found = [one for row in batches + by_hand for one in _refused_by(lookup, row)]
    return sorted([*found, *_taken_off(lookup)], key=lambda one: one.batch)


def _taken_off(lookup: _Lookup) -> Iterator[Refusal]:
    """The parents that the user took off somebody by hand, unless they are back."""
    for key, batch, at, before in lookup.tree.execute(
        "SELECT record_id, batch.id, made_at, before FROM change"
        " JOIN batch ON batch.id = batch WHERE who = ? AND why NOT LIKE ?"
        " AND record = 'child' AND before IS NOT NULL"
        " AND before ->> 'family' IS NOT after ->> 'family' ORDER BY change.id",
        (USER, TAKEN_BACK),
    ).fetchall():
        link = said_in("child", before)
        # As the family was then: it may be gone, or have other parents since.
        family = lookup.tree.execute(
            "SELECT before FROM change WHERE record = 'family' AND record_id = ?"
            " AND batch >= ? AND before IS NOT NULL ORDER BY id LIMIT 1",
            (link["family"], batch),
        ).fetchone()
        family = (
            said_in("family", family[0])
            if family
            else lookup.row("family", link["family"])
        )
        for role in ("father", "mother"):
            parent = family and family[role]
            if (
                parent
                and not lookup.tree.execute(
                    "SELECT 1 FROM child JOIN family ON family.id = family"  # noqa: S608
                    f" WHERE person = ? AND {role} = ?",
                    (link["person"], parent),
                ).fetchone()
            ):
                fact = parent_of(lookup.who(link["person"]), role, lookup.who(parent))
                yield Refusal(
                    fact,
                    _proofs_then(lookup, key, batch),
                    at,
                    batch,
                    private=bool(family["private"]),
                )


def _proofs_then(lookup: _Lookup, child: int, batch: int) -> frozenset[tuple[str, str]]:
    """What was attached to this link before the batch: what came since is new."""
    cited = [
        row[0]
        for row in lookup.tree.execute(
            "WITH there AS (SELECT id, citation FROM citation_link WHERE child = ?1"
            " UNION SELECT record_id, before ->> 'citation' FROM change"
            " WHERE batch >= ?2 AND record = 'citation_link'"
            " AND before ->> 'child' = ?1)"
            " SELECT citation FROM there WHERE id NOT IN (SELECT record_id FROM change"
            " WHERE batch >= ?2 AND record = 'citation_link' AND before IS NULL)",
            (child, batch),
        )
    ]
    return _titles(lookup, cited)


def refused_spots(tree: sqlite3.Connection) -> dict[str, dict[tuple, str]]:
    """The coordinates that the user cancelled, by place, and the day they did."""
    found: dict[str, dict[tuple, str]] = defaultdict(dict)
    for key, latitude, longitude, at in tree.execute(
        "SELECT record_id, before ->> 'latitude', before ->> 'longitude', made_at"
        " FROM change JOIN batch ON batch.id = batch"
        " WHERE who = ? AND record = 'place' AND before ->> 'latitude' IS NOT NULL"
        " AND after ->> 'latitude' IS NULL ORDER BY change.id",
        (UNDO,),
    ):
        found[key][latitude, longitude] = at[:10]
    return dict(found)


def _refused_by(lookup: _Lookup, batch: sqlite3.Row) -> list[Refusal]:
    rows = {
        key: row
        for key, row in read_rows(lookup.tree, [batch["id"]]).items()
        if row.before is not None and not _is_back(lookup.undone, key, row)
    }
    if not rows:
        return []
    lookup.rows = rows

    # The facts, each with the citations that went away with them.
    facts = dict.fromkeys(key for key in rows if key[0] in ("event", "child", "name"))
    cited: dict[Key, list] = defaultdict(list)
    for (table, key), row in rows.items():
        if table == "citation_link":
            for owner in ("event", "child", "name"):
                if row.before[owner] is not None:
                    facts.setdefault((owner, row.before[owner]))
                    cited[owner, row.before[owner]].append(row.before["citation"])
        elif table == "family" and (
            row.after is None or row.columns & {"father", "mother"}
        ):
            for child in lookup.near("child", "family", key):
                facts.setdefault(("child", child["id"]))
    found = [
        Refusal(fact, proofs, batch["made_at"], batch["id"], *around)
        for table, key in facts
        for proofs in [_proofs(lookup, cited, table, key)]
        for around in [lookup.around(table, key)]
        for fact in _facts_of(lookup, rows, table, key)
    ]
    # Somebody who was not there after all, while the event stays.
    for (table, _), row in rows.items():
        moved = row.after is None or "person" in row.columns
        if table == "participant" and row.before["person"] and moved:
            key = row.before["event"]
            if ("event", key) not in facts and (event := lookup.row("event", key)):
                found += [
                    Refusal(
                        _event_fact(lookup, event, row.before["person"]),
                        _proofs(lookup, cited, "event", key),
                        batch["made_at"],
                        batch["id"],
                        *lookup.around("event", key),
                    )
                ]
    return found


def _proofs(
    lookup: _Lookup, cited: dict[Key, list], table: str, key: str | int
) -> frozenset[tuple[str, str]]:
    """The title and the page of each citation, those that went away too."""
    links = lookup.near("citation_link", table, key)
    gone = cited.get((table, key), [])
    return _titles(lookup, gone + [link["citation"] for link in links])


def _titles(lookup: _Lookup, citations: list[str]) -> frozenset[tuple[str, str]]:
    found = set()
    for one in citations:
        citation = lookup.row("citation", one)
        source = citation and lookup.row("source", citation["source"])
        if source:
            found.add((source["title"], citation["page"]))
    return frozenset(found)


def _is_back(undone: Undone, key: Key, row: Row) -> bool:
    return any(
        change > row.last and now == row.was
        for change, _, _, now, _ in undone.changes.get(key, ())
    )


def _facts_of(
    lookup: _Lookup, rows: dict[Key, Row], table: str, key: str | int
) -> list[Fact]:
    said = rows[table, key].before if (table, key) in rows else lookup.row(table, key)
    if not said:
        return []
    if table == "name":
        parts = (said["given"], said["prefix"], said["surname"])
        return [name_of(lookup.who(said["person"]), " ".join(filter(None, parts)))]
    if table == "event":
        return [_event_fact(lookup, said, one) for one in lookup.theirs(key)]
    home = rows.get(("family", said["family"]))
    family = home.before if home else lookup.row("family", said["family"])
    # Only the parent whose link, or its proof, is no longer the same.
    roles = {"father", "mother"}
    link = rows.get((table, key))
    if (link is None or link.after) and (home is None or home.after):
        columns = (link.columns if link else set()) | (home.columns if home else set())
        roles = {r for r in roles if {r, f"{r}_proof", f"{r}_relation"} & columns}
    return [
        parent_of(lookup.who(said["person"]), role, lookup.who(family[role]))
        for role in ("father", "mother")
        if family and family[role] and (role in roles or not roles)
    ]


def _event_fact(lookup: _Lookup, event: dict, person: str) -> Fact:
    place = event["place"] and lookup.row("place", event["place"])
    value = event["date"] or "", place["label"] if place else ""
    return Fact("event", lookup.who(person), event["type"], value)
