"""Taking what the folder of the old searches holds, on an invented one."""

import errno
import json
import os
import pty
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing

import pytest
from build_family import MEDIA
from test_agents import told
from test_news import records, write
from test_research import (
    DONATIEN,
    QUESTION,
    ZEPHYR,
    add,
    bear,
    instruct,
    leave,
    put,
    see,
)
from test_working import TWO

from geneacine import research, taking_over, working
from geneacine.application import open_application
from geneacine.cli import main
from geneacine.documents import find, media_folder

LOST = "O0005"  # the invented family has a document that is nowhere
ROADMAP = f"""
[[feature]]
title = "{QUESTION}"
goal = "Trouver leur mariage à Valbrume"
status = "planned"
review = "2026-12-01"

[[feature]]
title = "Le parrain de Donatien"
goal = "Lire le registre"
status = "active"

[[feature]]
title = "Le mariage de Zéphyr Aubépine"
goal = "Demander à la mairie"
status = "idea"

[[feature]]
title = "Le moulin"
goal = "Déjà trouvé"
status = "done"

[[feature]]
title = "Le télégramme"
goal = "Sans suite"
status = "retired"
"""


@pytest.fixture
def tree(ready, data, monkeypatch):
    """The invented family, with nothing lost, and somebody who may be alive."""
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
    shutil.copytree(ready, data, dirs_exist_ok=True)
    write(data, bear)
    found = "UPDATE media SET path = 'photos/moulin.jpg' WHERE id = ?"
    write(data, lambda tree: tree.execute(found, (LOST,)))
    return data


@pytest.fixture
def old(tmp_path):
    folder = tmp_path / "ancien"
    shutil.copytree(MEDIA, folder)
    for path, said in {
        "roadmap.toml": ROADMAP,
        "CLAUDE.md": "Des consignes",
        "roadmap/moulin.md": "Une fiche",
        "recherches/valbrume.txt": "Rien trouvé",
        "actes/oublie.pdf": "%PDF-1.4 oublié",
        "arbre.gramps": "x",
        "copies/arbre.zip": "x",
        "outils/piece.py": "x",
        ".git/config.md": "x",
    }.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(said)
    return folder


@pytest.fixture
def run(capsys, monkeypatch, old):
    def run(*words, folder=old):
        for stream in (sys.stdin, sys.stdout):
            monkeypatch.setattr(stream, "isatty", lambda: True, raising=False)
        capsys.readouterr()
        code = main(["reprendre", str(folder), *words])
        said = capsys.readouterr()
        return code, said.out + said.err

    return run


def contents(folder):
    return {
        str(file.relative_to(folder)): (
            os.readlink(file) if file.is_symlink() else file.read_bytes(),
            file.lstat().st_mtime_ns,
            file.lstat().st_mode,
        )
        for file in folder.rglob("*")
        if file.is_symlink() or file.is_file()
    }


def names(folder):
    return {*contents(folder)}


def lines(data):
    with closing(open_application(data)) as base:
        return base.execute(
            "SELECT question, state, report FROM research ORDER BY id"
        ).fetchall()


def cite(data, path, key="O9000"):
    write(
        data,
        lambda tree: tree.execute(
            "INSERT INTO media (id, path, mime, title) VALUES (?, ?, 'image/png', 'x')",
            (key, path),
        ),
    )


# What the user gets


def test_preview_neither_creates_nor_updates_the_application(run, tree):
    before = contents(tree)
    assert "« Recherches » : 2" in run()[1]
    assert contents(tree) == before

    assert run("--ecrire")[0] == 0
    with closing(open_application(tree)) as base:
        # An application from before instructions, still in service.
        base.execute("DROP TABLE instructions")
    before = contents(tree)
    assert "déjà dans la liste : 2" in run()[1]
    assert contents(tree) == before


def test_it_says_then_does_then_only_takes_what_is_new(run, tree, old, monkeypatch):
    before, whole = contents(old), records(tree)

    code, said = run()
    assert code == 0 and "ajouter --ecrire" in said
    assert "Documents : 12, dont 11 que l'arbre cite. À copier : 12" in said
    assert "Notes : 3. À copier : 3" in said
    assert "Questions ouvertes : 3. À mettre de côté dans « Recherches » : 2" in said
    assert "« Le mariage de Zéphyr Aubépine" in said and research.LIVING in said
    assert "dossiers cachés : 1" in said and ".gramps : 1" in said
    assert not (tree / "originaux").exists() and not (tree / "notes").exists()
    assert lines(tree) == []

    code, said = run("--ecrire")
    assert code == 0 and "peut être archivé une fois cette ligne changée" in said
    assert f'GENEACINE_MEDIA="{tree}/originaux"' in said
    assert names(tree / "originaux") == names(MEDIA) | {"actes/oublie.pdf"}
    assert names(tree / "notes") == {
        "CLAUDE.md",
        "roadmap/moulin.md",
        "recherches/valbrume.txt",
    }
    assert (tree / "originaux_non_cites.txt").read_text() == "actes/oublie.pdf\n"
    for made in (tree / "originaux", tree / "notes"):
        for one in (made, *made.rglob("*")):
            assert one.stat().st_mode & 0o777 == (0o700 if one.is_dir() else 0o600)
    assert [line[:2] for line in lines(tree)] == [
        (f"{QUESTION} : Trouver leur mariage à Valbrume", "de_cote"),
        ("Le parrain de Donatien : Lire le registre", "de_cote"),
    ]
    assert "ancien dossier, où elle était prévue" in lines(tree)[0][2]
    # Neither that folder nor the tree changed.
    assert contents(old) == before and records(tree) == whole

    copied, asked = contents(tree / "originaux"), lines(tree)
    (old / "actes" / "nouveau.png").write_bytes(b"new")
    code, said = run("--ecrire")
    assert (
        code == 0 and "Documents : 13, dont 11 que l'arbre cite. À copier : 1" in said
    )
    assert "déjà dans la liste : 2" in said and lines(tree) == asked
    now = contents(tree / "originaux")
    assert now.pop("actes/nouveau.png") and now == copied

    # The application, once its settings are changed.
    monkeypatch.setenv("GENEACINE_MEDIA", str(tree / "originaux"))
    assert media_folder() == tree / "originaux"
    shutil.rmtree(old)
    old.mkdir()
    assert (
        find("actes/registre.png").read_bytes()
        == (MEDIA / "actes" / "registre.png").read_bytes()
    )
    code, said = run("--ecrire")
    assert code == 0 and "Les réglages nomment déjà la copie" in said


def test_the_questions_wait_for_the_user(run, tree, client):
    run("--ecrire")
    assert see(client)["queue"] == []
    first = see(client)["ended"][-1]
    assert first["state"] == "de_cote"
    assert client.put("/api/research/again", params={"id": first["id"]}).is_success
    # Started again, it is still the same one.
    run("--ecrire")
    assert len(see(client)["queue"]) == 1 and len(lines(tree)) == 2


def test_the_old_questions_are_among_what_says_nobody(run, tree, client):
    run("--ecrire")
    nobody = client.get("/api/gaps").json()["nobody"]
    assert nobody["counts"]["searches"] == len(lines(tree)) == 2
    assert {one["question"] for one in nobody["searches"]} == {
        question for question, _, _ in lines(tree)
    }
    # They come with what the old folder said of them, and nothing was tried here yet.
    assert all("ancien dossier" in one["report"] for one in nobody["searches"])
    assert not nobody["noted"]


def test_only_what_the_user_starts_again_leaves_and_never_a_note(
    run, tree, old, client, plan, home, monkeypatch
):
    (old / "recherches/valbrume.txt").write_text("Donatien : motdelanote")
    monkeypatch.setattr(working, "clock", lambda: TWO)
    run("--ecrire")
    put(client, "pace", running=True, start=1, end=6, most=2)
    instruct(client, "Commencer par Valbrume")
    plan(calls=[["chercher", {"mots": "Donatien"}], ["lire", {"numero": DONATIEN}]])
    working.work(tree)
    assert not (home / "claude.log").exists()

    first = see(client)["ended"][-1]
    put(client, "again", id=first["id"])
    working.work(tree)
    log = told(home)
    asked = json.loads(log["asked"])
    assert asked["question"] == first["question"]
    assert asked["consignes"] == "Commencer par Valbrume"
    # What it was told, and what the desk answered.
    assert len(log["answers"]) == 2 and "Tisserel" in str(log["answers"])
    assert "motdelanote" not in str(log)


def name_him(tree):
    query = "UPDATE name SET given = 'Mélanie', surname = 'Quatrevignes'"
    tree.execute(f"{query} WHERE person = ?", (ZEPHYR,))


@pytest.mark.parametrize("older", [False, True])
def test_a_question_that_names_somebody_alive_since_does_not_leave(
    run, tree, client, older
):
    """The living of the old folder stay there: it is looked at each time, whereas a
    question that the user writes may be about them."""
    run("--ecrire")
    with closing(open_application(tree)) as base:
        base.row_factory = sqlite3.Row
        ((line, asked),) = base.execute(
            "SELECT id, question FROM research WHERE question LIKE ?", (f"{QUESTION}%",)
        ).fetchall()
        put(client, "again", id=line)
        if older:
            # Taken over by the version before, and started again there.
            base.execute("ALTER TABLE research DROP COLUMN strict")
    with closing(open_application(tree)) as base:
        base.row_factory = sqlite3.Row
        mine = add(client, f"{asked} ?")
        assert leave(tree, base, line)["question"] == asked
        write(tree, name_him)
        assert leave(tree, base, line) is None and leave(tree, base, mine)
        row = base.execute("SELECT state, report FROM research WHERE id = ?", (line,))
        assert tuple(row.fetchone()) == ("de_cote", research.LIVING)
        # Nor when it is started again.
        put(client, "again", id=line)
        assert leave(tree, base, line) is None


def test_a_question_already_there_does_not_come_twice(run, tree, client):
    asked = f"  {QUESTION.upper()} :  trouver leur MARIAGE à valbrume"
    client.post("/api/research", json={"question": asked}).raise_for_status()
    assert "déjà dans la liste : 1" in run("--ecrire")[1]
    assert [state for _, state, _ in lines(tree)] == ["a_faire", "de_cote"]


def test_a_name_cut_at_the_end_of_a_line_is_still_private(run, tree, old):
    (old / "roadmap.toml").write_text(
        '[[feature]]\nstatus = "active"\ngoal = """Demander à Zéphyr Aubé-\npine"""'
    )
    code, said = run("--ecrire")
    assert code == 0 and research.LIVING in said and lines(tree) == []


def test_blank_title_or_goal_makes_no_colon_question(run, tree, old, client):
    # A search about somebody without a question has an empty text in the queue.
    client.post("/api/research", json={"person": DONATIEN}).raise_for_status()
    (old / "roadmap.toml").write_text(
        '[[feature]]\nstatus = "idea"\ntitle = "Le moulin"\ngoal = ""\n'
        '[[feature]]\nstatus = "idea"\ntitle = ""\ngoal = "   "\n'
    )
    code, said = run("--ecrire")
    assert code == 0 and research.EMPTY in said
    assert [question for question, *_ in lines(tree)] == ["", "Le moulin"]


# What still depends on the old folder


def test_the_viewer_shows_each_cited_document_without_the_old_folder(
    run, tree, old, client, monkeypatch
):
    run("--ecrire")
    old.rename(old.with_name("parti"))
    monkeypatch.setenv("GENEACINE_MEDIA", str(tree / "originaux"))
    for number in range(12):
        asked = {"id": f"O{number:04}", "size": "small"}
        shown = client.get("/api/document/image", params=asked)
        assert shown.status_code == 200, asked


def test_it_does_not_say_that_it_compared_what_it_could_not(run, tree, old):
    """The old folder no longer has the original of a copy that was damaged since."""
    run("--ecrire")
    copy = tree / "originaux/actes/registre.png"
    whole = copy.read_bytes()
    copy.write_bytes(b"damaged")
    (old / "actes/registre.png").unlink()
    code, said = run("--ecrire")
    assert code == 1 and "Les empreintes ont été comparées" not in said
    assert "l'original n'est plus là" in said and str(copy) in said
    copy.write_bytes(whole)
    assert run("--ecrire")[0] == 0


def test_the_preview_says_what_it_will_not_be_able_to_do(run, tree, old):
    cite(tree, "actes/perdu.png")
    (old / "actes/registre.png").chmod(0)
    said = run()[1]
    assert "À copier : 11" in said and "Pas lisibles : 1" in said
    assert "dans aucun des deux dossiers : 1\n  actes/perdu.png" in said


def test_a_file_called_the_same_elsewhere_is_not_offered(run, tree, old):
    cite(tree, "actes/perdu.png")
    (old / "cousins/actes").mkdir(parents=True)
    (old / "cousins/actes/perdu.png").write_bytes(b"another family")
    for words in ((), ("--ecrire",)):
        said = run(*words)[1]
        assert "actes/perdu.png" in said and "donner d'abord" not in said


def test_a_question_in_an_unknown_state_is_said(run, tree, old):
    with (old / "roadmap.toml").open("a") as file:
        file.write('[[feature]]\ntitle = "a"\nstatus = "blocked"\n[[feature]]\n')
    assert "sans état connu, à relire : 2" in run()[1]


def test_the_folder_that_is_read_now_comes_first(run, tree, old, monkeypatch):
    away = old / "documents"
    away.mkdir()
    for name in ("actes", "photos"):
        (old / name).rename(away / name)
    monkeypatch.setenv("GENEACINE_MEDIA", str(away))
    # Another document has the path that the tree cites.
    (old / "actes").mkdir()
    (old / "actes/registre.png").write_bytes(b"another one")
    for words in ((), ("--ecrire",)):
        code, said = run(*words)
        assert code == 1 and f"lus dans {away}, donner d'abord" in said
    assert not (tree / "originaux").exists() and lines(tree) == []
    run("--ecrire", folder=away)
    assert run("--ecrire")[0] == 0
    copy = tree / "originaux/actes/registre.png"
    assert copy.read_bytes() == (away / "actes/registre.png").read_bytes()


def test_a_document_that_is_nowhere_is_said(run, tree):
    cite(tree, "actes/perdu.png")
    code, said = run("--ecrire")
    assert code == 1 and "actes/perdu.png (O9000)" in said
    assert "Ne pas archiver" in said and "peut être archivé" not in said


def test_a_document_cited_during_the_copy_is_checked_too(tree, old):
    said = []

    def listen(line):
        said.append(line)
        if line == "Copie en cours...":
            cite(tree, "actes/perdu.png")

    assert not taking_over.take_over(tree, old, True, listen)
    assert any("actes/perdu.png (O9000)" in line for line in said)


def test_a_copy_too_large_for_the_viewer_is_kept_but_reported(
    run, tree, old, monkeypatch
):
    monkeypatch.setattr("geneacine.images.LARGEST_DOCUMENT", 1)
    code, said = run("--ecrire")
    assert code == 1 and "actes/registre.png (" in said
    assert "Ne pas archiver" in said and "peut être archivé" not in said
    path = "actes/registre.png"
    assert (tree / "originaux" / path).read_bytes() == (old / path).read_bytes()


def test_a_link_does_not_pass_for_a_copy_even_with_the_same_contents(run, tree, old):
    assert run("--ecrire")[0] == 0
    path = old / "actes/registre.png"
    path.rename(path.with_name("autre.png"))
    path.symlink_to("autre.png")
    code, said = run("--ecrire")
    assert code == 1 and "actes/registre.png (" in said
    assert "Ne pas archiver" in said


def test_what_is_only_reached_there_still_depends_on_it(run, tree, old, tmp_path):
    """A link, a whole path, a way out: none is followed, and it is said."""
    (tmp_path / "ailleurs.png").write_bytes(b"secret")
    (old / "lien.png").symlink_to(old / "actes" / "registre.png")
    (old / "dehors.png").symlink_to(tmp_path / "ailleurs.png")
    (old / "dossier").symlink_to(tmp_path)
    cite(tree, "lien.png", "O9000")
    cite(tree, str(old / "actes" / "registre.png"), "O9001")
    cite(tree, "../ailleurs.png", "O9002")
    before = contents(old)
    code, said = run("--ecrire")
    assert code == 1 and "Liens, pas suivis : 3" in said and "peut être" not in said
    for key in ("O9000", "O9001", "O9002"):
        assert key in said
    assert names(tree / "originaux") == names(MEDIA) | {"actes/oublie.pdf"}
    assert contents(old) == before


def test_what_the_tree_cites_is_taken_wherever_it_is(run, tree, old):
    for path in (".scans/a.png", "actes/lettre.txt", "actes/plan.svg"):
        (old / path).parent.mkdir(exist_ok=True)
        (old / path).write_text(path)
        cite(tree, path.replace("/", "\\"), f"O{len(path)}")
    assert run("--ecrire")[0] == 0
    assert {".scans/a.png", "actes/lettre.txt"} < names(tree / "originaux")


def test_a_changed_document_stays_as_the_tree_cited_it(run, tree, old):
    run("--ecrire")
    file, copy = old / "actes/registre.png", tree / "originaux/actes/registre.png"
    first = copy.read_bytes()
    file.write_bytes(b"another scan")
    for _ in range(2):
        code, said = run("--ecrire")
        assert code == 0 and "Différents de leur copie" in said
        assert copy.read_bytes() == first
        (beside,) = copy.parent.glob("registre-*.png")
        assert beside.read_bytes() == b"another scan"


def test_a_damaged_copy_is_not_taken_for_the_original(run, tree, old):
    run("--ecrire")
    copy = tree / "originaux/actes/registre.png"
    whole, said_at = copy.read_bytes(), copy.stat().st_mtime_ns
    copy.write_bytes(whole[:100])
    os.utime(copy, ns=(said_at, said_at))
    code, said = run("--ecrire")
    assert code == 1 and "à retirer avant de relancer" in said and str(copy) in said
    # Even once the original seems newer, or changed for good.
    (old / "actes/registre.png").touch()
    assert "à retirer avant de relancer" in run("--ecrire")[1]
    copy.unlink()
    assert run("--ecrire")[0] == 0 and copy.read_bytes() == whole


def test_what_cannot_be_read_is_said_and_the_rest_is_taken(run, tree, old):
    (old / "actes/registre.png").chmod(0)
    (old / "photos").chmod(0)
    try:
        code, said = run("--ecrire")
    finally:
        (old / "photos").chmod(0o700)
    assert code == 1 and "actes/registre.png (" in said and "Ne pas archiver" in said
    assert (tree / "originaux/actes/livret.pdf").exists()


# What goes wrong


@pytest.mark.parametrize(
    ("text", "ended", "why"),
    [
        (None, 0, "n'a pas de roadmap.toml"),
        ("[[feature", 1, "illisible"),
        ("feature = 3", 1, "illisible"),
        ("\udcff", 1, "illisible"),
    ],
)
def test_without_questions_the_rest_is_taken(run, tree, old, text, ended, why):
    (old / "roadmap.toml").unlink()
    if text:
        (old / "roadmap.toml").write_text(text, errors="surrogateescape")
    code, said = run("--ecrire")
    assert code == ended and why in said and lines(tree) == []
    # Questions that nobody could read are not lost without a word.
    assert ("Ne pas archiver" in said) == bool(ended)
    assert (tree / "notes/CLAUDE.md").exists()


def test_without_room_nothing_is_done(run, tree, monkeypatch):
    monkeypatch.setattr(taking_over, "SPARE", 2**60)
    assert "Pas assez de place" in run()[1]
    code, said = run("--ecrire")
    assert code == 1 and "rien n'a été fait" in said
    assert not (tree / "originaux").exists() and lines(tree) == []


def test_a_full_disk_stops_it(run, tree, monkeypatch):
    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(taking_over.shutil, "copyfileobj", full)
    code, said = run("--ecrire")
    assert code == 1 and "Reprise arrêtée" in said and "archivé" not in said
    assert not list(tree.glob("temporaire-*"))


def test_nothing_is_written_through_a_link(run, tree, tmp_path):
    away = tmp_path / "away"
    away.mkdir()
    (tree / "originaux").symlink_to(away)
    code, said = run("--ecrire")
    assert code == 1 and "est un lien" in said
    (tree / "originaux").unlink()
    (tree / "originaux").mkdir()
    (tree / "originaux" / "actes").symlink_to(away)
    code, said = run("--ecrire")
    assert code == 1 and "actes/registre.png" in said
    assert not list(away.iterdir())


def test_a_looping_link_in_the_copy_does_not_hang(run, tree):
    (tree / "originaux" / "actes").mkdir(parents=True)
    (tree / "originaux" / "actes" / "registre.png").symlink_to("registre.png")
    code, said = run("--ecrire")
    assert code == 1 and "actes/registre.png" in said


def test_the_copy_never_holds_the_cache(run, tree):
    (tree / "originaux" / "cache").mkdir(parents=True)
    (tree / "images").symlink_to(tree / "originaux" / "cache")
    assert run("--ecrire")[0] == 1


def test_folders_that_make_no_sense_are_refused(run, tree, tmp_path):
    for folder in (tmp_path / "none", tree, tree.parent, tree / "copies"):
        code, said = run("--ecrire", folder=folder)
        assert code == 1 and "Reprise arrêtée" in said
    assert not (tree / "originaux").exists()


def test_without_a_tree_nothing_is_created(run, data):
    code, said = run("--ecrire")
    assert code == 1 and "il n'y a pas d'arbre" in said and not data.exists()


def test_only_somebody_in_a_terminal_sees_the_names(tree, old, capsys):
    assert main(["reprendre", str(old), "--ecrire"]) == 1
    said = capsys.readouterr()
    assert not said.out and "dans un terminal" in said.err
    assert not (tree / "originaux").exists()


KILLED = """
import os, signal, sys
sys.stdin.isatty = sys.stdout.isatty = lambda: True
from geneacine import cli, taking_over

def die(*_):
    os.kill(os.getpid(), signal.SIGKILL)

at, old = sys.argv[1:]
if at == "question":
    taking_over.set_aside = die
elif at == "half":
    def half(reading, writing):
        writing.write(reading.read(10))
        writing.flush()
        die()
    taking_over.shutil.copyfileobj = half
else:
    link = os.link
    os.link = lambda *said: (link(*said), die())
cli.main(["reprendre", old, "--ecrire"])
"""


@pytest.mark.parametrize("at", ["question", "half", "link"])
def test_killed_it_leaves_nothing_half_done(run, tree, old, at):
    before = contents(old)
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", KILLED, at, str(old)],
        env=os.environ,
        timeout=60,
        stdout=subprocess.DEVNULL,
    )
    assert done.returncode == -signal.SIGKILL
    assert len(lines(tree)) == (0 if at == "question" else 2)
    for path, (content, *_) in contents(tree / "originaux").items():
        assert content == (old / path).read_bytes()
    assert run("--ecrire")[0] == 0
    assert len(lines(tree)) == 2 and not list(tree.glob("temporaire-*"))
    assert names(tree / "originaux") == names(MEDIA) | {"actes/oublie.pdf"}
    assert contents(old) == before


STOPPED = """
import fcntl, sys, termios, time
from geneacine import cli, taking_over

fcntl.ioctl(0, termios.TIOCSCTTY, 0)
real, done = taking_over.shutil.copyfileobj, []

def copy(reading, writing):
    if done:
        writing.write(reading.read(10))
        writing.flush()
        print("AU MILIEU", flush=True)
        time.sleep(60)
    done.append(real(reading, writing))

taking_over.shutil.copyfileobj = copy
sys.exit(cli.main(["reprendre", sys.argv[1], "--ecrire"]))
"""


def test_ctrl_c_in_a_real_terminal_leaves_nothing_half_done(run, tree, old):
    before = contents(old)
    ours, its = pty.openpty()
    with subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", STOPPED, str(old)],
        stdin=its,
        stdout=its,
        stderr=its,
        start_new_session=True,
    ) as process:
        os.close(its)
        with open(ours, "rb", buffering=0) as screen:
            said = b""
            while b"AU MILIEU" not in said:
                said += screen.read(4096)
            os.write(ours, b"\x03")
            assert process.wait(30) == 128 + signal.SIGINT
            said += screen.read(4096)
    assert "Interrompu" in said.decode() and "archivé" not in said.decode()
    (one,) = contents(tree / "originaux")
    assert (tree / "originaux" / one).read_bytes() == (old / one).read_bytes()
    assert not list(tree.glob("temporaire-*")) and len(lines(tree)) == 2

    assert run("--ecrire")[0] == 0 and len(lines(tree)) == 2
    assert names(tree / "originaux") == names(MEDIA) | {"actes/oublie.pdf"}
    assert contents(old) == before


def test_two_at_once_take_everything_once(tree, old):
    ended = []

    def take():
        ended.append(taking_over.take_over(tree, old, True, lambda _: None))

    both = [threading.Thread(target=take) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert ended == [True, True] and len(lines(tree)) == 2
    assert names(tree / "originaux") == names(MEDIA) | {"actes/oublie.pdf"}
