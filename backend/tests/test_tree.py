import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from build_family import FAMILY

from geneacine import tree as module
from geneacine.importing import check_gedcom, import_gramps
from geneacine.records import SCHEMA, read_records
from geneacine.tree import LoopError, batch, open_to_read, open_tree


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def tree(data):
    connection = open_tree(data)
    with batch(connection, "test", "a mother and her son"):
        connection.executemany(
            "INSERT INTO person (id, sex) VALUES (?, ?)", [("I1", "F"), ("I2", "M")]
        )
        connection.execute("INSERT INTO family (id, mother) VALUES ('F1', 'I1')")
        connection.execute("INSERT INTO child (family, person) VALUES ('F1', 'I2')")
    yield connection
    connection.close()


def people(connection):
    return [row["id"] for row in connection.execute("SELECT id FROM person")]


def last_changes(connection):
    return [
        (record, key, before and json.loads(before), after and json.loads(after))
        for record, key, before, after in connection.execute(
            "SELECT record, record_id, before, after FROM change"
            " WHERE batch = (SELECT max(id) FROM batch) ORDER BY id"
        )
    ]


def test_a_batch_says_who_and_why_and_logs_each_row(tree):
    who, why = tree.execute("SELECT who, why FROM batch").fetchone()
    assert (who, why) == ("test", "a mother and her son")
    assert [change[:2] for change in last_changes(tree)] == [
        ("person", "I1"),
        ("person", "I2"),
        ("family", "F1"),
        ("child", 1),
    ]

    with batch(tree, "test", "a proof, and a mistake"):
        tree.execute("UPDATE child SET mother_proof = 'prouve'")
        tree.execute("UPDATE person SET sex = sex")
        tree.execute("INSERT INTO person (id) VALUES ('I3')")
        tree.execute("DELETE FROM person WHERE id = 'I3'")
    proof, added, removed = last_changes(tree)
    assert proof[2]["mother_proof"] == "sans_source"
    assert proof[3] == proof[2] | {"mother_proof": "prouve"}
    assert added[2] is None and removed[3] is None
    assert added[3] == removed[2]
    assert added[3]["id"] == "I3"


def test_replacing_a_row_logs_what_it_erased(tree):
    with batch(tree, "test", "replace"):
        tree.execute("INSERT INTO person (id, sex) VALUES ('I3', 'M')")
        tree.execute("REPLACE INTO person (id, sex) VALUES ('I3', 'F')")
    erased = last_changes(tree)[1]
    assert erased[2]["sex"] == "M" and erased[3] is None


@pytest.mark.parametrize(
    "write",
    [
        "INSERT INTO person (id) VALUES ('I3')",
        "UPDATE person SET sex = 'X'",
        "DELETE FROM child",
    ],
)
def test_writing_outside_a_batch_is_refused(tree, write):
    before = list(tree.iterdump())
    with pytest.raises(sqlite3.IntegrityError, match="change.batch"):
        tree.execute(write)
    assert list(tree.iterdump()) == before


def test_an_interrupted_batch_leaves_the_tree_as_it_was(tree):
    before = list(tree.iterdump())
    with pytest.raises(KeyboardInterrupt), batch(tree, "test", "interrupted"):
        tree.executescript("INSERT INTO person (id) VALUES ('I3');")
        raise KeyboardInterrupt
    assert list(tree.iterdump()) == before


def test_a_loop_in_the_ancestry_is_refused(tree):
    with pytest.raises(LoopError, match="I1"), batch(tree, "test", "loop"):
        tree.execute("INSERT INTO family (id, father) VALUES ('F2', 'I2')")
        tree.execute("INSERT INTO child (family, person) VALUES ('F2', 'I1')")
    assert tree.execute("SELECT count(*) FROM family").fetchone()[0] == 1


def test_an_unknown_proof_or_a_missing_person_is_refused(tree):
    for write in (
        "UPDATE child SET father_proof = 'certain'",
        "UPDATE family SET father = 'I9'",
        "INSERT INTO note_link (note) VALUES ('N1')",
    ):
        with pytest.raises(sqlite3.IntegrityError), batch(tree, "test", "wrong"):
            tree.execute(write)


def test_the_tree_is_copied_before_each_batch(tree, data, monkeypatch):
    with batch(tree, "test", "one more"):
        tree.execute("INSERT INTO person (id) VALUES ('I3')")
    copies = sorted((data / "copies").iterdir())
    assert len(copies) == 2
    with sqlite3.connect(copies[-1]) as copy:
        assert [row[0] for row in copy.execute("SELECT id FROM person")] == ["I1", "I2"]
    copy.close()

    monkeypatch.setattr(module, "BACKUPS_KEPT", 2)
    # The first one of each day outlives a night of many small batches.
    older = [
        data / "copies" / f"arbre-202611{at}0000000000.sqlite"
        for at in ("01T02", "01T03", "02T02")
    ]
    for file in older:
        shutil.copy(copies[0], file)
    with batch(tree, "test", "nothing"):
        pass
    left = sorted((data / "copies").iterdir())
    assert left == [older[0], older[2], copies[0], *left[-2:]] and len(left) == 5
    monkeypatch.setattr(module, "DAYS_KEPT", 1)
    with batch(tree, "test", "nothing"):
        pass
    left = sorted((data / "copies").iterdir())
    assert left == [copies[0], *left[-2:]] and len(left) == 3


def refuse(tree):
    """Each way a batch can fail: in its body, at the check for loops, at the end."""
    with pytest.raises(ZeroDivisionError), batch(tree, "test", "stopped"):
        raise ZeroDivisionError
    with pytest.raises(LoopError), batch(tree, "test", "loop"):
        tree.execute("UPDATE family SET father = 'I2'")
    with pytest.raises(sqlite3.IntegrityError), batch(tree, "test", "dangling"):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        tree.execute("UPDATE family SET father = 'I9'")


def test_a_refused_batch_leaves_no_copy_and_pushes_none_out(tree, data, monkeypatch):
    monkeypatch.setattr(module, "BACKUPS_KEPT", 1)
    before = list((data / "copies").iterdir())
    refuse(tree)
    assert list((data / "copies").iterdir()) == before and len(before) == 1
    assert {f.name for f in data.iterdir()} == {"arbre.ged", "arbre.sqlite", "copies"}
    # The next one can still be written.
    with batch(tree, "test", "one more"):
        tree.execute("INSERT INTO person (id) VALUES ('I3')")
    assert list((data / "copies").iterdir()) != before


def test_only_the_owner_can_read_the_data(data):
    data.mkdir(mode=0o755)
    (data / "arbre.sqlite").touch(0o644)
    with closing(open_tree(data)) as tree, batch(tree, "test", "one"):
        tree.execute("INSERT INTO person (id) VALUES ('I1')")
        assert (data / "arbre.sqlite-journal").stat().st_mode & 0o777 == 0o600
    modes = {f.name: f.stat().st_mode & 0o777 for f in [data, *data.rglob("*")]}
    folders = {name: modes.pop(name) for name in ("data", "copies")}
    assert set(folders.values()) == {0o700}
    assert len(modes) == 3 and set(modes.values()) == {0o600}


def test_two_first_openings_at_once_make_one_tree(tmp_path):
    for turn in range(5):
        folder, together = tmp_path / str(turn), Barrier(4)

        def first(_, folder=folder, together=together):
            together.wait()
            open_tree(folder).close()

        with ThreadPoolExecutor(4) as pool:
            assert list(pool.map(first, range(4))) == [None] * 4


def test_the_tree_is_found_again_when_reopened(tree, data):
    other = open_tree(data)
    assert people(other) == ["I1", "I2"]
    other.close()


def test_a_tree_from_another_version_is_left_alone(tree, data):
    tree.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="99"):
        open_tree(data)


def test_a_tree_of_version_1_is_read_as_it_is_then_upgraded(data, monkeypatch):
    with monkeypatch.context() as before:
        before.setattr(module, "VERSION", 1)
        before.setattr(module, "SCHEMA", SCHEMA.replace("'connu', ", ""))
        import_gramps(data, FAMILY)
    with closing(open_to_read(data)) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == 1
        records = read_records(old)
        with closing(open_tree(data)) as tree:
            assert read_records(tree) == records
            with batch(tree, "utilisateur", "known"):
                tree.execute("UPDATE child SET father_proof = 'connu' WHERE id = 1")
            with pytest.raises(sqlite3.IntegrityError), batch(tree, "test", "wrong"):
                tree.execute("UPDATE child SET father_proof = 'sur' WHERE id = 1")
            assert tree.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not tree.execute("PRAGMA foreign_key_check").fetchall()
        # A connection opened before follows.
        assert old.execute("SELECT father_proof FROM child").fetchone()[0] == "connu"
    assert check_gedcom(data) == ({}, True)
