"""Giving its place back to a copy of the tree."""

import os
import pty
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest
from build_family import FAMILY
from test_news import records

from geneacine.application import open_application
from geneacine.cli import main
from geneacine.importing import check_gedcom, import_gramps
from geneacine.news import add_searched, add_waiting
from geneacine.portraits import WHO
from geneacine.proposal import submit
from geneacine.reading import read_journal
from geneacine.tree import batch, list_copies, new_id, open_to_read, open_tree


@pytest.fixture
def tree(ready, data):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return data


@pytest.fixture
def run(capsys, monkeypatch):
    def run(*words):
        for stream in (sys.stdin, sys.stdout):
            monkeypatch.setattr(stream, "isatty", lambda: True, raising=False)
        capsys.readouterr()
        code = main(["revenir", *map(str, words)])
        said = capsys.readouterr()
        return code, said.out + said.err

    return run


@pytest.fixture
def ask(tree, run):
    return run


def last(data):
    return list_copies(data)[0][1].name


def log(data):
    with closing(open_to_read(data)) as base:
        return [
            tuple(row)
            for table in ("batch", "change")
            for row in base.execute(
                f"SELECT * FROM {table}"  # noqa: S608
                + " WHERE who <> 'retour'" * (table == "batch")
                # The numbers that going back keeps from being given again.
                + " WHERE before IS NOT NULL OR after IS NOT NULL" * (table == "change")
            )
        ]


def add_somebody(data, who, why, key="I9000", given="Osmond"):
    with closing(open_tree(data)) as base, batch(base, who, why):
        base.execute("INSERT INTO person (id, sex) VALUES (?, 'M')", (key,))
        base.execute(
            "INSERT INTO name (person, given, surname) VALUES (?, ?, 'Tisserel')",
            (key, given),
        )
        base.execute("INSERT INTO event (id, type) VALUES (?, 'Birth')", (f"E{key}",))
        base.execute(
            "UPDATE family SET father = NULL WHERE id = (SELECT family FROM child"
            " JOIN family ON family.id = family WHERE father IS NOT NULL LIMIT 1)"
        )
        base.execute("UPDATE person SET sex = 'X' WHERE id = 'I0035'")


def test_there_and_back(ask, tree):
    before, old_log = records(tree), log(tree)
    add_somebody(tree, "recherche 20261220T021000", "Mot \x1b d'un site")
    copy = last(tree)
    add_somebody(tree, WHO, "Un ajout à la main", "I9001", "Nestor")
    after, new_log = records(tree), log(tree)

    code, said = ask()
    assert code == 0 and said.count("arbre-") == len(list_copies(tree))
    assert "avant : une recherche" in said and "d'un site" not in said
    assert "avant : Un ajout à la main" in said and "avant : ?" not in said

    code, said = ask(copy)
    assert code == 0 and "Rien n'a changé" in said and records(tree) == after
    assert "Personnes en moins : 2 (Osmond Tisserel I9000, Nestor" in said
    assert "Personnes autrement : 1 (Mélanie Quatrevignes I0035)" in said
    assert "Faits en moins : 2" in said and "Liens enfant-parent en plus" in said
    assert "1 de recherches, 0 d'imports" in said and "et perdu : 1" in said
    assert "Un ajout à la main" in said

    # Somebody has the tree open meanwhile, as the application can.
    with closing(open_tree(tree)) as other:
        assert ask(copy, "--ecrire")[0] == 0
        assert not other.execute("SELECT 1 FROM person WHERE id = 'I9000'").fetchone()
        assert other.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert records(tree) == before and log(tree) == old_log
    # arbre.ged says what the tree does.
    assert check_gedcom(tree) == ({}, True)

    kept = last(tree)
    said = ask()[1]
    assert f"avant : Retour à la copie {copy}" in said and "avant : ?" not in said
    assert "Personnes en plus : 2" in ask(kept)[1]
    assert ask(kept, "--ecrire")[0] == 0
    assert records(tree) == after and log(tree) == new_log
    assert "dit la même chose" in ask(kept)[1]


def test_it_says_who_would_not_be_confidential_any_more(ask, tree):
    with closing(open_tree(tree)) as base, batch(base, "import", "Un fichier"):
        base.execute("UPDATE person SET private = 1 WHERE id = 'I0035'")
        some = "(SELECT id FROM event WHERE NOT private LIMIT 3)"
        base.execute(f"UPDATE event SET private = 1 WHERE id IN {some}")  # noqa: S608
    said = ask(last(tree))[1]
    assert "Ne seraient plus confidentielles : 1 (Mélanie Quatrevignes I0035)" in said
    assert "Autres fiches qui ne seraient plus confidentielles : 3" in said
    assert "dit la même chose" not in said


def test_a_number_that_went_is_never_given_again(ask, tree):
    """What was noted about somebody would become about another one."""
    add_somebody(tree, "recherche 20261220T021000", "x", "I0291")
    copy = last(tree)
    with closing(open_application(tree)) as base:
        add_searched(base, "recherche 20261220T021000", "Un site", "Un décès", "I0291")
        # As if a copy had been put back by hand, without the command.
        add_waiting(base, "recherche 20261220T021000", "acte", "Un acte", "I0292")
    assert ask(copy, "--ecrire")[0] == 0
    with closing(open_to_read(tree)) as base:
        assert new_id(base, "person", "I") == "I0292"
        assert read_journal(base, open_application(tree), None)["recherches"]
    lot = {"session": "2026-12-22T02:10", "pourquoi": "x"}
    lot["actes"] = {"a": {"source": {"titre": "x"}, "page": "1"}}
    born = {"personne": "z", "type": "naissance", "date": "1852", "preuve": "prouve"}
    lot["faits"] = [born | {"actes": ["a"]}]
    who = {"prenoms": "Zofia", "nom": "Kowalska", "sexe": "F", "actes": ["a"]}
    lot["personnes"] = {"z": who}
    assert submit(tree, lot, write=True)["numeros"]["personnes"] == {"z": "I0293"}
    # Nor by going back from there.
    assert ask(last(tree), "--ecrire")[0] == 0
    assert submit(tree, lot, write=True)["numeros"]["personnes"] == {"z": "I0294"}


@pytest.mark.parametrize("change", [None, "person", "note"])
def test_the_file_of_gramps_can_be_read_again(ask, tree, change):
    if change:
        column = {"person": "sex = 'X'", "note": "text = text || '.'"}[change]
        with (
            closing(open_tree(tree)) as base,
            batch(base, "recherche 20261219T021000", "x"),
        ):
            base.execute(
                f"UPDATE {change} SET {column}"  # noqa: S608
                f" WHERE id = (SELECT max(id) FROM {change})"
            )
    before = records(tree)
    add_somebody(tree, "recherche 20261220T021000", "y")
    assert ask(last(tree), "--ecrire")[0] == 0
    import_gramps(tree, FAMILY)
    assert records(tree) == before


def test_the_application_goes_on(ask, client, tree):
    add_somebody(tree, "recherche 20261220T021000", "x")
    with closing(open_tree(tree)) as base:
        # Nobody goes back within the second.
        base.execute("UPDATE batch SET made_at = '2026-12-20T02:12:00+00:00'")
    copy, news = last(tree), client.get("/api/news").json()
    assert news["new"] and client.get("/api/person?id=I9000").status_code == 200
    assert client.put("/api/news/seen", params={"mark": news["mark"]}).is_success
    assert ask(copy, "--ecrire")[0] == 0
    assert client.get("/api/person?id=I9000").status_code == 404
    assert client.get("/api/news").json()["new"] is False
    # What comes next is new, though a batch had this place in the tree that went.
    add_somebody(tree, "recherche 20261221T021000", "y")
    assert client.get("/api/news").json()["new"] is True


def damage(file):
    with file.open("r+b") as writing:
        writing.seek(file.stat().st_size // 2)
        writing.write(b"\xff" * 20_000)


def empty(file):
    file.unlink()
    with closing(open_tree(file.parent.parent / "other")):
        shutil.copy(file.parent.parent / "other" / "arbre.sqlite", file)


def age(file):
    with closing(sqlite3.connect(file)) as copy:
        copy.execute("PRAGMA user_version = 1")


def break_link(file):
    with closing(sqlite3.connect(file, autocommit=True)) as copy:
        copy.execute("DROP TRIGGER person_DELETE")
        copy.execute("DELETE FROM person WHERE id = 'I0032'")


def lead_out(file):
    away = file.parent.parent / "away.sqlite"
    file.rename(away)
    file.symlink_to(away)


@pytest.mark.parametrize(
    ("spoil", "why"),
    [
        (damage, "abîmée"),
        (lambda file: file.write_bytes(b"not a tree"), "abîmée"),
        (break_link, "abîmée"),
        (age, "autre version"),
        (empty, "vide"),
        (lead_out, "ce nom"),
    ],
)
def test_a_copy_that_is_not_sound_is_refused(ask, tree, spoil, why):
    add_somebody(tree, WHO, "x")
    before, copy = records(tree), list_copies(tree)[0][1]
    spoil(copy)
    copies = list_copies(tree)
    for more in ((), ("--ecrire",)):
        code, said = ask(copy.name, *more)
        assert code == 1 and why in said and "L'arbre n'a pas changé" in said
    assert ask()[0] == 0
    assert records(tree) == before and list_copies(tree) == copies


def test_nothing_out_of_the_copies_is_opened(ask, tree):
    names = ["../arbre.sqlite", "arbre.sqlite", str(tree / "copies" / last(tree)), ""]
    for name in names:
        code, said = ask(name, "--ecrire")
        assert code == 1 and "aucune copie ne porte ce nom" in said


def test_without_a_tree_nothing_is_created(run, data):
    code, said = run()
    assert code == 1 and "il n'y a pas d'arbre" in said and not data.exists()


def test_only_somebody_in_a_terminal_sees_the_names(tree):
    before, copy = records(tree), last(tree)
    command = [sys.executable, "-c", "from geneacine.cli import main; import sys;"]
    command[2] += "sys.exit(main(sys.argv[1:]))"
    ours, theirs = pty.openpty()
    for words in (["revenir"], ["revenir", copy], ["revenir", copy, "--ecrire"]):
        for read, write in ((theirs, subprocess.PIPE), (subprocess.PIPE, theirs)):
            done = subprocess.run(  # noqa: S603
                [*command, *words],
                stdin=read if read == theirs else subprocess.DEVNULL,
                stdout=write,
                stderr=subprocess.PIPE,
                timeout=60,
            )
            assert done.returncode == 1 and b"dans un terminal" in done.stderr
            assert not done.stdout
    done = subprocess.run([*command, "revenir"], stdin=theirs, stdout=theirs)  # noqa: S603
    assert done.returncode == 0 and copy.encode() in os.read(ours, 10_000)
    os.close(ours)
    os.close(theirs)
    assert records(tree) == before


def test_a_tree_that_is_damaged_is_said_so(ask, tree):
    (tree / "arbre.sqlite").write_bytes(b"not a tree" * 1000)
    code, said = ask()
    assert code == 1 and "arbre.sqlite est abîmé, voir" in said


def test_a_tree_that_somebody_holds_stays(ask, tree, monkeypatch):
    add_somebody(tree, WHO, "x")
    before, copies, connect = records(tree), list_copies(tree), sqlite3.connect
    with closing(connect(tree / "arbre.sqlite", autocommit=True)) as other:
        other.execute("BEGIN")
        other.execute("SELECT * FROM person").fetchone()
        monkeypatch.setattr(
            sqlite3, "connect", lambda *a, **k: connect(*a, **k | {"timeout": 0.1})
        )
        code, said = ask(last(tree), "--ecrire")
    assert code == 1 and "l'arbre est occupé" in said
    assert records(tree) == before and list_copies(tree) == copies


KILLED = """
import os, signal, sqlite3, sys
sys.stdin.isatty = sys.stdout.isatty = lambda: True
from pathlib import Path
from geneacine import cli, tree

def die(*_):
    os.kill(os.getpid(), signal.SIGKILL)

at, copy = sys.argv[1:]
opened = cli.open_tree
def open_small(data):
    base = opened(data)
    if at == "half":
        # Little stays in memory: the file itself is half written.
        base.execute("PRAGMA cache_size = 20")
        base.set_trace_callback(
            lambda said: "INSERT INTO main.media" in said and die()
        )
    return base
cli.open_tree = open_small
if at == "commit":
    rename = Path.rename
    Path.rename = lambda *said: (rename(*said), die())
elif at == "gedcom":
    tree._write_gedcom = die
cli.main(["revenir", copy, "--ecrire"])
"""


@pytest.mark.parametrize("at", ["half", "commit", "gedcom"])
def test_killed_it_is_one_tree_or_the_other(ask, tree, at):
    old = records(tree)
    add_somebody(tree, WHO, "x")
    copy, new = last(tree), records(tree)
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", KILLED, at, copy], env=os.environ, timeout=60
    )
    assert done.returncode == -signal.SIGKILL
    assert records(tree) == (old if at == "gedcom" else new)
    with closing(open_to_read(tree)) as base:
        assert base.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not base.execute("SELECT 1 FROM writing").fetchall()
    assert ask(copy, "--ecrire")[0] == 0
    assert records(tree) == old
