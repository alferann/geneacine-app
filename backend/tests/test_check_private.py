"""The invented family plays the real one, in repositories made for each test."""

import bz2
import gzip
import io
import json
import lzma
import os
import shutil
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from pathlib import Path
from time import process_time

import pytest
from build_family import FAMILY, MEDIA

from geneacine.application import open_application
from geneacine.check_private import ALLOWED, main
from geneacine.importing import import_gramps
from geneacine.news import add_searched, add_waiting
from geneacine.tree import batch, go_back, list_copies, open_tree

SCRIPT = Path(__file__).parents[2] / "scripts" / "check_private.sh"


@pytest.fixture(scope="module")
def family(tmp_path_factory):
    folder = tmp_path_factory.mktemp("family")
    import_gramps(folder, FAMILY)
    with closing(open_tree(folder)) as tree, batch(tree, "test", "awkward names"):
        for key, given, surname in (
            ("X1", "Zoé", "Page"),
            ("X2", "Léo", "Roy"),
            ("X3", "A.", "Moulin"),
            ("X4", "Ida", "Brisevent-Sauvignac"),
            ("X5", "Ugo", "D'Orvanne"),
        ):
            tree.execute("INSERT INTO person (id) VALUES (?)", (key,))
            tree.execute(
                "INSERT INTO name (person, given, surname) VALUES (?, ?, ?)",
                (key, given, surname),
            )
        for key, label in (
            ("X1", "La Source, Boisvieux (12), Creuse, France"),
            ("X2", "Corvenay-sur-Isolle, France"),
            ("X3", "Saint-Ambrelin, France"),
            ("X4", "Ferme-sur-Isolle, France"),
            ("X5", "Marne-la-Corvette, France"),
        ):
            tree.execute("INSERT INTO place (id, label) VALUES (?, ?)", (key, label))
    return folder


@pytest.fixture(autouse=True)
def data(family, tmp_path, monkeypatch):
    """Never the real tree, even by mistake; nor the git settings of this machine."""
    folder = tmp_path / "data"
    folder.mkdir()
    shutil.copy(family / "arbre.sqlite", folder)
    monkeypatch.setenv("GENEACINE_DATA", str(folder))
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.invalid")
    return folder


def git(*arguments):
    return subprocess.run(["git", *arguments], capture_output=True, text=True)  # noqa: S603, S607


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """Put a file in what is about to be committed."""
    repository = tmp_path / "repository"
    repository.mkdir()
    monkeypatch.chdir(repository)
    git("init", "-b", "main")

    def stage(path, content):
        file = repository / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content if isinstance(content, bytes) else content.encode())
        git("add", "--force", path)

    return stage


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Vaudoré", "nom de famille"),
        ("le moulin de VAUDORE.", "nom de famille"),
        ("vaudore1887", "nom de famille"),
        ('{"name": "Vaudor\\u00e9"}', "nom de famille"),
        ("Vaudore\u0301", "nom de famille"),
        ("Vau\u00addoré", "nom de famille"),
        ("Serrabranca e Vinhedal", "nom de famille"),
        ("Sauvignac", "nom de famille"),  # half of a composed name
        ("O’Farrowen", "nom de famille"),
        ("Zoé Page", "nom complet"),
        ("ROY Léo", "nom complet"),
        ("Léo\nRoy", "nom complet"),
        ("Valbrume", "lieu"),
        ("kilfarrowen", "lieu"),
        ("Boisvieux", "lieu"),
        ("La Source, Boisvieux", "lieu"),
        ("voir acte_perdu.jpg", "nom de document"),
        # As a URL, a web page or somebody in a hurry write them
        ("?q=Vaudor%C3%A9&page=2", "nom de famille"),
        ("?q=vaudor%e9", "nom de famille"),
        ("?q=Vaudor%25C3%25A9", "nom de famille"),
        ("Vaudor&eacute;", "nom de famille"),
        ("Vaudor&#233; et Vaudor&#xE9;", "nom de famille"),
        ("50%41Vaudore", "nom de famille"),  # maybe no letter
        ("OFarrowen", "nom de famille"),
        ("O%27Farrowen", "nom de famille"),
        ("Dorvanne", "nom de famille"),
        ("Orvanne", "nom de famille"),
        ("Ugo d’Orvanne", "nom complet"),
        ("St-Ambrelin", "lieu"),
        ("st. ambrelin", "lieu"),
        ("Corvenay", "lieu"),
        ("Corvenay sur Isolle", "lieu"),
    ],
)
def test_a_name_of_the_tree_is_refused(stage, capsys, text, kind):
    stage("notes.md", f"Une ligne.\n{text}\n")
    assert main([]) == 1
    said = capsys.readouterr().err
    assert f"notes.md, ligne 2 : {kind} « " in said


@pytest.mark.parametrize(
    "text",
    [
        "Une page, le roi, a page, un moulin, la source.",
        "Vaudorélien, Isfjeldenite",  # only whole words
        "France, Creuse, Limousin, Haute-Vienne, Irlande",
        "Zoé a lu une page. Léo aussi.",
        "La ferme, la Marne, une corvette sur l'eau",  # parts of longer names
        "100 %, %d, 50%de, a&b, &amp;, &nbsp;, AT&T, the 1st",
        "?a=1&url=x&uacute;&u00e9, %u, %ux, \\u12",
    ],
)
def test_ordinary_words_are_accepted(stage, capsys, text):
    stage("notes.md", text)
    assert main([]) == 0
    assert capsys.readouterr().err == ""


def test_the_output_never_gives_the_name(stage, capsys):
    stage("Hortense Vaudoré/vaudore.md", "Valbrume, chez les Isfjelden")
    stage("photo.md", "vaudore, Vallombre")
    assert main([]) == 1
    said = capsys.readouterr().err.casefold()
    assert "/v***.md, ligne 1 : lieu « v*** »" in said
    for name in ("vaudor", "valbrume", "isfjelden", "vallombre"):
        assert name not in said


def test_only_what_is_staged_counts(stage):
    stage("notes.md", "rien")
    Path("notes.md").write_text("Vaudoré")
    assert main([]) == 0
    git("add", "notes.md")
    assert main([]) == 1
    # Removing it later is always possible.
    git("commit", "-m", "x")
    git("rm", "notes.md")
    assert main([]) == 0


def test_lock_files_are_not_read(stage):
    stage("frontend/package-lock.json", "vaudore")
    assert main([]) == 0
    stage("frontend/package.json", "vaudore")
    assert main([]) == 1


def test_allowed_names_stay_with_the_data(stage, data):
    stage("notes.md", "Vaudoré, Zoé Page")
    (data / ALLOWED).write_text("# mes exceptions\nvaudore\n")
    assert main([]) == 1
    (data / ALLOWED).write_text("vaudore\nZoé Page\n")
    assert main([]) == 0


# Files that have no place in the repository


@pytest.mark.parametrize(
    ("path", "content", "kind"),
    [
        ("a.gramps", "x", "arbre généalogique"),
        ("a.GED", "x", "arbre généalogique"),
        ("arbre.sqlite-wal", "x", "base de données"),
        ("a.jpeg", "x", "image"),
        ("a.pdf", "x", "PDF"),
        # Whatever the name says
        ("a.txt", FAMILY.read_bytes(), "arbre généalogique"),
        ("b.txt", gzip.decompress(FAMILY.read_bytes()), "arbre généalogique"),
        ("c.txt", "\ufeff0 HEAD\n1 CHAR UTF-8", "arbre généalogique"),
        ("d.txt", "0 HEAD\n".encode("utf-16"), "arbre généalogique"),
        ("e", (MEDIA / "photos/famille.jpg").read_bytes(), "image"),
        ("f", (MEDIA / "actes/registre.png").read_bytes(), "image"),
        ("g", (MEDIA / "actes/livret.pdf").read_bytes(), "PDF"),
        ("h", b"RIFF\0\0\0\0WEBPVP8 ", "image"),
        ("i", b"SQLite format 3\0", "base de données"),
        ("j.docx", b"PK\x03\x04", "archive compressée"),
        ("page.html", "<img src='data:image/jpeg;base64," + "A" * 4000, "image"),
        ("b.svg", "data:application/pdf;base64," + "A" * 4000, "PDF"),
        ("roadmap/a.ged", "x", "arbre généalogique"),
        ("roadmap/a.pdf", "x", "PDF"),
        ("backend/demo/a.jpg", "x", "image"),
        ("frontend/public/a.png", "x", "image"),
        ("frontend/public/icone-mariage.png", "x", "image"),
        ("frontend/public/icone-192.png/acte.png", "x", "image"),
    ],
)
def test_family_files_are_refused(stage, data, capsys, path, content, kind):
    (data / "arbre.sqlite").unlink()  # even without the names
    stage(path, content)
    assert main([]) == 1
    assert f"{path} : {kind}\n" in capsys.readouterr().err


def tar(text):
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as archive:
        file = tarfile.TarInfo("notes.txt")
        file.size = len(text)
        archive.addfile(file, io.BytesIO(text))
    return packed.getvalue()


@pytest.mark.parametrize(
    "content",
    [
        tar(b"Vaudore"),
        lzma.compress(b"Vaudore"),
        bz2.compress(b"Vaudore"),
        b"Vaudore\0",
        "Vaudoré".encode("utf-16-le"),
    ],
    ids=["tar", "xz", "bz2", "null byte", "utf-16 without its mark"],
)
def test_what_it_cannot_read_is_not_accepted_in_silence(stage, capsys, content):
    stage("notes.dat", content)
    status = main([])
    assert status == 1 or "notes.dat" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("path", "content", "kind"),
    [
        ("notes.dat", "Vaudoré".encode("latin-1"), "fichier binaire"),
        ("notes.gz", gzip.compress(b"rien"), "archive compressée"),
        ("demo/arbre.sqlite", b"SQLite format 3\0", "base de données"),
        ("demo/arbre.zip", b"PK\x03\x04", "archive compressée"),
        ("demo/arbre.ged", "0 HEAD", "arbre généalogique"),
        ("demo/arbre", b"\0", "fichier binaire"),
        # Under the name of something else
        ("demo/ged.gramps", "0 HEAD", "arbre généalogique"),
        ("demo/base.gramps", gzip.compress(b"SQLite format 3\0"), "arbre"),
        ("demo/base.jpg", b"SQLite format 3\0", "image"),
        ("roadmap/zip.png", b"PK\x03\x04", "image"),
        # Another part that nobody would see
        ("demo/a.gramps", gzip.compress(b"<x/>") + gzip.compress(b"x"), "arbre"),
        ("demo/b.gramps", gzip.compress(b"<x/>" * 99)[:-20], "arbre"),
    ],
)
def test_the_demo_is_no_way_around(stage, capsys, path, content, kind):
    stage(path, content)
    assert main([]) == 1
    assert f"{path} : {kind}" in capsys.readouterr().err


def test_git_ignores_the_same_files(stage):
    stage(".gitignore", (SCRIPT.parents[1] / ".gitignore").read_bytes())
    names = "a.gramps a.jpg media/a.png a.pdf a.ged a.gedcom a.sqlite a.db a.zip"
    paths = [f"{folder}/{n}" for folder in ("demo", "docs") for n in names.split()]
    ignored = set(git("check-ignore", *paths).stdout.split())
    assert set(paths) - ignored == {
        "demo/a.gramps",
        "demo/a.jpg",
        "demo/media/a.png",
        "demo/a.pdf",
    }


def test_the_demo_the_sheets_and_the_icons_have_their_pictures(stage, data):
    (data / "arbre.sqlite").unlink()
    stage("demo/famille.gramps", FAMILY.read_bytes())
    stage("demo/media/livret.pdf", (MEDIA / "actes/livret.pdf").read_bytes())
    stage("roadmap/carte.png", (MEDIA / "actes/registre.png").read_bytes())
    stage("frontend/public/icone-192.png", (MEDIA / "actes/registre.png").read_bytes())
    assert main([]) == 0


def test_a_real_name_in_the_demo_is_refused_even_compressed(stage, capsys):
    stage("demo/autre.gramps", gzip.compress(b"<x>\nVaudor\xc3\xa9</x>"))
    assert main([]) == 1
    assert "demo/autre.gramps, ligne 2 : nom de famille" in capsys.readouterr().err


def test_the_default_tree_counts_whatever_the_folder_of_a_trial(
    stage, home, family, data, capsys
):
    real = home / ".local/share/geneacine"
    real.mkdir(parents=True)
    shutil.copy(family / "arbre.sqlite", real)
    (data / "arbre.sqlite").unlink()
    stage("notes.md", "Vaudoré")
    assert main([]) == 1
    assert "non vérifiés" not in capsys.readouterr().err
    (real / ALLOWED).write_text("vaudore")
    assert main([]) == 0
    (real / "arbre.sqlite").write_text("broken")
    assert main([]) == 1
    assert "impossible" in capsys.readouterr().err


# Those who left the tree


def leave(data):
    """Somebody, a place and a document come, then go."""
    with closing(open_tree(data)) as tree:
        with batch(tree, "recherche 20261220T021000", "x"):
            tree.execute("INSERT INTO person (id) VALUES ('X9')")
            tree.execute(
                "INSERT INTO name (person, given, surname) VALUES ('X9', 'Zofia', 'W')"
            )
            tree.execute("UPDATE name SET surname = 'Orzelska' WHERE person = 'X9'")
            tree.execute("INSERT INTO place (id, label) VALUES ('X9', 'Zakopiec')")
            tree.execute("INSERT INTO media (id, path) VALUES ('X9', 'a/wesele.jpg')")
        with batch(tree, "annulation", "x"):
            for table in ("name", "person", "place", "media"):
                key = "person" if table == "name" else "id"
                tree.execute(f"DELETE FROM {table} WHERE {key} = 'X9'")  # noqa: S608


GONE = (
    ("Orzelska", "nom de famille"),
    ("Zakopiec", "lieu"),
    ("wesele.jpg", "nom de document"),
)


@pytest.mark.parametrize("went_back", [False, True])
def test_who_left_the_tree_is_still_refused(stage, data, capsys, went_back):
    if went_back:
        with closing(open_tree(data)) as tree, batch(tree, "test", "x"):
            tree.execute("UPDATE person SET sex = 'X' WHERE id = 'X1'")
        copy = list_copies(data)[0][1].name
        leave(data)
        with closing(open_tree(data)) as tree:
            go_back(tree, copy, lambda: None)
            log = tree.execute("SELECT group_concat(after) FROM change").fetchone()[0]
        assert "Orzelska" not in log
    else:
        leave(data)
    for text, kind in GONE:
        stage("notes.md", f"Voir {text}")
        assert main([]) == 1, text
        assert f"ligne 1 : {kind} «" in capsys.readouterr().err


def test_a_damaged_copy_is_said_and_stops_nothing(stage, data, capsys):
    (data / "copies").mkdir()
    (data / "copies/arbre-20261220T021000000000Z.sqlite").write_text("broken")
    stage("notes.md", "rien")
    assert main([]) == 0
    assert "copie de l'arbre est abîmée" in capsys.readouterr().err
    stage("notes.md", "Vaudoré")
    assert main([]) == 1


@pytest.mark.parametrize(
    ("said", "text", "refused"),
    [
        # A first name of the tree says that the rest is a surname.
        ("Décès de Clémence Orzelska, 1840 à 1880", "le moulin des Orzelska", True),
        ("Demander l'acte d'ORZELSKA Clémence", "Orzelska", True),
        ("Chercher Clémence d'Orzel", "d'Orzel", True),
        ("Mariage de Zofia Orzelska", "Zofia ORZELSKA", True),
        ("Mariage de Zofia Orzelska", "Une Zofia", False),
        ("Registres de Zakopiec Dolny", "à Zakopiec Dolny", True),
        ("Demander aux Archives Départementales", "archives départementales", False),
        ("Naissances de la Creuse, Haute-Vienne", "naissances de la Creuse", False),
        ("Chercher Clémence d'Orzel", "chercher", False),
    ],
)
def test_the_names_that_a_search_noted_are_refused(stage, data, said, text, refused):
    with closing(open_application(data)) as base:
        add_searched(base, "recherche 1", "Mairie", said)
    stage("notes.md", text)
    assert main([]) == refused
    with closing(open_application(data)) as base:
        base.execute("DELETE FROM searched")
        add_waiting(base, "recherche 1", "acte", said)
    assert main([]) == refused
    # What the user asked for, answered, and was told of it
    add = "INSERT INTO research (made_at, place, question, report) VALUES ('', 1, ?, ?)"
    for query, *values in (
        ("UPDATE waiting SET said = '', answer = ?", said),
        (add, said, ""),
        (add, "", said),
        (
            "INSERT INTO research (made_at, place, question, before)"
            " VALUES ('', 1, '', ?)",
            said,
        ),
        ("INSERT OR REPLACE INTO instructions (id, said) VALUES (1, ?)", said),
    ):
        with closing(open_application(data)) as base:
            base.execute("DELETE FROM research")
            base.execute(query, values)
            base.execute("UPDATE waiting SET answer = NULL WHERE ? LIKE 'I%'", (query,))
        assert main([]) == refused, query


def test_what_a_search_found_is_refused_before_it_is_in_the_tree(stage, data, capsys):
    """It can wait there for the reader, or for ever when the tree refused it."""
    lot = {
        "personnes": {
            "mère": {"prenoms": "Zofia", "nom": "Orzelska", "sexe": "F"},
            "père": {"numero": "I1", "nom_attendu": "Paul"},
        },
        "noms": [{"personne": "père", "prenoms": "Agathe", "nom": "Page"}],
        "lieux": {"là": {"nom": "Brzezinowka, Podlachie"}},
    }
    texts = ("Zofia Orzelska", "Orzelska", "Agathe Page", "Brzezinowka")
    for said, refused in ((None, 0), (json.dumps({"lot": lot}), 1), ('{"Orzel', 0)):
        with closing(open_application(data)) as base:
            base.execute("DELETE FROM research")
            base.execute(
                "INSERT INTO research (made_at, place, question, proposal)"
                " VALUES ('', 1, '', ?)",
                (said,),
            )
        for text in texts:
            stage("notes.md", f"Voir {text}\n")
            capsys.readouterr()
            assert main([]) == refused, (said, text)
    # The last one is damaged: it is said without its text.
    said = "".join(capsys.readouterr())
    assert "abîmée" in said and "Orzel" not in said


def test_what_a_reading_calls_an_act_is_refused_and_not_its_sentences(stage, data):
    line = {"text": "au nom de Notre Seigneur, a comparu Zofia Kowal"}
    acts = [{"title": "Mariage de Zofia Orzelska", "lines": [line]}]
    said = {"language": "français", "title": "Mariage de Brunon Wilkosz", "acts": acts}
    said |= {"summary": "Il est au nom de Notre Seigneur."}
    said |= {"facts": [{"who": "Halina Bednarek", "title": "Partie de Notre Seigneur"}]}
    said |= {"withheld": [{"who": "Adèle Montferrand"}]}
    with closing(open_application(data)) as base:
        base.execute(
            "INSERT INTO reading (made_at, media, digest, page, x1, y1, x2, y2,"
            " state, said) VALUES ('', 'O1', '', 1, 0, 0, 9, 9, 'lue', ?)",
            (json.dumps(said),),
        )
        query = (
            "INSERT INTO caption VALUES ('O1', 'Mariage de Kazimiera Dudek', '', '')"
        )
        base.execute(query)
    names = "Zofia Orzelska", "Brunon Wilkosz", "Kazimiera Dudek", "Halina Bednarek"
    for text, refused in (
        *((name, 1) for name in names),
        ("Adèle Montferrand", 1),
        ("Notre Seigneur", 0),
    ):
        stage("notes.md", f"Voir {text}\n")
        assert main([]) == refused, text


def test_whoever_is_on_the_path_to_somebody_known_is_refused(stage, data):
    """They are not in the tree, and the search can be asked again without them."""
    said = {"steps": [{"name": "Zofia Orzelska"}], "known": {"name": "Halina Bednarek"}}
    with closing(open_application(data)) as base:
        base.execute("INSERT INTO kinship VALUES (1, '', ?)", (json.dumps(said),))
    for text in ("Zofia Orzelska", "Halina Bednarek"):
        stage("notes.md", f"Voir {text}\n")
        assert main([]) == 1, text


def test_the_files_taken_from_the_old_folder_are_refused(stage, data, capsys):
    for path in ("originaux/a/deces_quenoulle.png", "notes/b/Lettre de Berthilde.md"):
        (data / path).parent.mkdir(parents=True)
        (data / path).touch()
    (data / "notes/README.md").touch()
    (data / "notes/roadmap").mkdir()
    (data / "notes/roadmap/reprise_quenoulle.md").touch()
    stage("notes.md", "Voir README.md et reprise_quenoulle.md\n")
    assert main([]) == 0
    for text in ("deces_quenoulle.png", "« lettre de berthilde.md »"):
        stage("notes.md", f"Voir {text}\n")
        assert main([]) == 1
        assert "nom de document" in capsys.readouterr().err


def test_a_long_log_does_not_make_a_commit_wait(stage, data):
    with closing(open_tree(data)) as tree, batch(tree, "import", "x") as number:
        tree.executemany(
            "INSERT INTO change (batch, record, record_id, after) VALUES (?, ?, ?, ?)",
            (
                (number, "name" if n % 20 == 0 else "event", n, '{"surname": "Orzel"}')
                for n in range(100_000)
            ),
        )
    stage("notes.md", "rien")
    began = process_time()
    assert main([]) == 0
    assert process_time() - began < 2


# Without a tree, or with a broken one


@pytest.mark.parametrize("empty", [True, False])
def test_without_names_it_says_so_and_accepts(stage, data, capsys, empty):
    (data / "arbre.sqlite").unlink()
    if empty:
        open_tree(data).close()
    before = sorted(data.iterdir())
    stage("notes.md", "Vaudoré")
    assert main([]) == 0
    assert "non vérifiés" in capsys.readouterr().err
    assert sorted(data.iterdir()) == before


def test_a_tree_it_cannot_read_accepts_nothing(stage, data, capsys):
    (data / "arbre.sqlite").write_text("broken")
    stage("notes.md", "rien")
    assert main([]) == 1
    assert "impossible" in capsys.readouterr().err


def test_it_changes_nothing_in_the_data(stage, data):
    data.chmod(0o755)
    before = (data / "arbre.sqlite").read_bytes()
    stage("notes.md", "Vaudoré")
    main([])
    assert [file.name for file in data.iterdir()] == ["arbre.sqlite"]
    assert (data / "arbre.sqlite").read_bytes() == before
    assert data.stat().st_mode & 0o777 == 0o755


# The past, and the messages


def test_the_history_is_read_whole_messages_included(stage, capsys):
    stage("a.md", "Vaudoré\nVallombre")
    git("commit", "-m", "un début")
    assert main(["--history"]) == 1
    capsys.readouterr()
    stage("photo.jpg", "x")
    git("commit", "-m", "une photo")
    git("rm", "a.md", "photo.jpg")
    git("commit", "-m", "Retire Valbrume")
    git("checkout", "--orphan", "other")
    stage("b.md", "Isfjelden")
    git("commit", "-m", "x")
    git("checkout", "main")
    assert main([]) == 0
    assert main(["--history"]) == 1
    said = capsys.readouterr().err
    assert "a.md, ligne 1 : nom de famille « V*** »" in said
    assert "a.md, ligne 2 : nom de famille « V*** »" in said
    assert "b.md, ligne 1 : nom de famille « I*** »" in said
    assert "photo.jpg : image" in said
    assert ", ligne 1 : lieu « V*** »" in said
    assert "message du commit" in said


def test_a_clean_history_says_so(stage, capsys):
    stage("a.md", "rien")
    git("commit", "-m", "un début")
    assert main(["--history"]) == 0
    assert "Rien trouvé" in capsys.readouterr().err


@pytest.fixture
def push(stage, wrapped, tmp_path):
    """Push to a repository beside, with the hooks in place."""
    assert main(["--install"]) == 0
    git("init", "--bare", str(tmp_path / "remote"))
    git("remote", "add", "origin", str(tmp_path / "remote"))
    stage("a.md", "rien")
    git("commit", "-m", "un début")
    return lambda *what: git("push", "origin", *what)


def test_a_push_is_checked_with_its_past_and_its_messages(stage, push):
    assert push("main").returncode == 0
    # As if the other hooks were not there.
    stage("b.md", "Vaudoré")
    git("commit", "--no-verify", "-m", "x")
    git("rm", "b.md")
    git("commit", "--no-verify", "-m", "Retire Valbrume")
    refused = push("main")
    assert refused.returncode == 1
    assert "b.md, ligne 1 : nom de famille" in refused.stderr
    assert "message du commit" in refused.stderr
    # Another branch has nothing to do with it, and one can always be removed.
    assert push("main~2:refs/heads/other").returncode == 0
    assert push("--delete", "other").returncode == 0


def test_a_push_only_reads_what_is_new(stage, push):
    stage("b.md", "Vaudoré")
    git("commit", "--no-verify", "-m", "x")
    git("push", "--no-verify", "origin", "main")
    stage("c.md", "rien")
    git("commit", "-m", "x")
    # Even when nothing here remembers what the other side has.
    git("update-ref", "-d", "refs/remotes/origin/main")
    assert push("main").returncode == 0
    git("update-ref", "-d", "refs/remotes/origin/main")
    refused = push("main:refs/heads/new")
    assert refused.returncode == 1 and "b.md" in refused.stderr


def test_what_the_other_side_has_can_be_unknown_here(stage, push, monkeypatch, capsys):
    head = git("rev-parse", "HEAD").stdout.strip()
    line = f"refs/heads/main {head} refs/heads/main {'1' * 40}\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(line))
    assert main(["--push", "origin"]) == 0
    assert capsys.readouterr().err == ""


def test_the_name_of_a_branch_and_the_text_of_a_tag_are_checked(push, capsys):
    refused = push("main:refs/heads/vaudore")
    assert refused.returncode == 1 and "nom de la branche" in refused.stderr
    git("tag", "-a", "v1", "-m", "Pour les Vaudoré")
    refused = push("v1")
    assert refused.returncode == 1 and "étiquette" in refused.stderr
    capsys.readouterr()
    assert main(["--history"]) == 1
    assert "étiquette" in capsys.readouterr().err


def test_a_message_is_checked(tmp_path, capsys):
    file = tmp_path / "message"
    file.write_text("fix: une page\n\nVue chez les Vaudoré\n")
    assert main(["--message", str(file)]) == 1
    assert "message du commit, ligne 3 : nom de famille" in capsys.readouterr().err
    file.write_text("fix: une page\n")
    assert main(["--message", str(file)]) == 0


# The hooks, for real


@pytest.fixture
def wrapped(stage):
    """The script, where the hooks look for it in this repository."""
    stage("scripts/check_private.sh", f'#!/usr/bin/env bash\nexec "{SCRIPT}" "$@"\n')
    Path("scripts/check_private.sh").chmod(0o755)


def test_once_installed_it_stops_a_commit(stage, wrapped):
    for _ in range(2):  # twice changes nothing
        assert subprocess.run([SCRIPT, "--install"]).returncode == 0  # noqa: S603
    stage("notes.md", "Vaudoré")
    refused = git("commit", "-m", "x")
    assert refused.returncode == 1 and "notes.md, ligne 1" in refused.stderr
    stage("notes.md", "rien")
    refused = git("commit", "-m", "Chez les Vaudoré")
    assert refused.returncode == 1 and "message du commit" in refused.stderr
    assert git("commit", "-m", "x").returncode == 0


def test_a_branch_without_the_script_can_still_commit(stage, wrapped):
    subprocess.run([SCRIPT, "--install"])  # noqa: S603
    Path("scripts/check_private.sh").unlink()
    stage("notes.md", "rien")
    assert git("commit", "-m", "x").returncode == 0


def test_the_hook_of_somebody_else_is_left_and_can_be_chained(stage, wrapped, capsys):
    hook = Path(".git/hooks/commit-msg")
    hook.parent.mkdir(exist_ok=True)
    theirs = "#!/bin/sh\ntouch theirs\nexit 0\n"
    hook.write_text(theirs)
    hook.chmod(0o755)
    assert main(["--install"]) == 1
    assert hook.read_text() == theirs
    assert "check_private.sh" in Path(".git/hooks/pre-commit").read_text()

    # The line it gives, put where it says.
    line = capsys.readouterr().err.splitlines()[-1].strip()
    hook.write_text(theirs.replace("\n", f"\n{line}\n", 1))
    stage("notes.md", "rien")
    assert git("commit", "-m", "Vaudoré").returncode == 1
    assert git("commit", "-m", "x").returncode == 0
    assert Path("theirs").exists()
    assert main(["--install"]) == 0


def test_it_reads_a_tree_that_somebody_is_writing(stage, data):
    with closing(sqlite3.connect(data / "arbre.sqlite")) as other:
        other.execute("BEGIN IMMEDIATE")
        stage("notes.md", "Vaudoré")
        assert main([]) == 1
