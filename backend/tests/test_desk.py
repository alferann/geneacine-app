"""All that a search can do here, as Claude asks for it."""

import json
import os
import subprocess
import sys
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pytest
from build_family import MEDIA
from desk_with_site import give
from test_news import records
from test_research import DONATIEN, ZEPHYR, add, start

from geneacine import pieces
from geneacine.agents import desk_of
from geneacine.browser import KEY
from geneacine.desk import TOOLS, Desk, as_lot, call, serve
from geneacine.proposal import Bad
from geneacine.tree import open_to_read

SESSION = "recherche 20261228T010000"
FOUND = {
    "pourquoi": "Où est passé Donatien Tisserel",
    "personnes": {"donatien": {"numero": DONATIEN, "nom_attendu": "Donatien Tisserel"}},
    "recherches": [
        {
            "ou": "Registres de Pontvermeil",
            "quoi": "Son décès",
            "personne": "donatien",
            "a_repondu": True,
        }
    ],
}


@pytest.fixture
def line(queue, base):
    number = add(queue, person=DONATIEN)
    start(base, number, SESSION)
    base.execute("UPDATE research SET started_at = '2026'")
    return number


@pytest.fixture
def ask(data, line, monkeypatch):
    """Call a tool: what it answers, and its image when there is one."""
    monkeypatch.setattr(pieces, "_fetch", give(MEDIA / "actes"))

    def run(name, **given):
        found = call(Desk(data, line), name, given)
        text, *images = found["content"]
        said = json.loads(text["text"])
        assert found["isError"] == ("erreur" in said or "refuse" in said)
        return said | ({"image": images[0]["mimeType"]} if images else {})

    return run


def deposited(base, line):
    query = "SELECT proposal FROM research WHERE id = ?"
    (said,) = base.execute(query, (line,)).fetchone()
    return said and json.loads(said)


def test_it_speaks_the_protocol(data, line):
    asked = [
        {"id": 1, "method": "server/discover"},
        {"id": 2, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"method": "notifications/initialized"},
        {"id": 3, "method": "tools/list"},
        {"id": 4, "method": "tools/call", "params": {"name": "ecrire"}},
        {"id": 5, "method": "ping"},
    ]
    to = BytesIO()
    lines = BytesIO(b"".join(json.dumps(one).encode() + b"\n" for one in asked))
    serve(Desk(data, line), lines, to)
    said = {one["id"]: one for one in map(json.loads, to.getvalue().splitlines())}
    assert said.keys() == {1, 2, 3, 4, 5}
    assert "error" in said[1] and "error" in said[4] and said[5]["result"] == {}
    assert said[2]["result"]["protocolVersion"] == "2025-11-25"
    tools = {tool["name"] for tool in said[3]["result"]["tools"]}
    assert tools == {"chercher", "lire", "lieux", "journal", "piece", "proposer"}
    # With a browser on this machine, three more.
    (data / KEY).touch()
    serve(
        Desk(data, line), BytesIO(b'{"id": 1, "method": "tools/list"}'), to := BytesIO()
    )
    more = {tool["name"] for tool in json.loads(to.getvalue())["result"]["tools"]}
    assert more - tools == {"ouvrir", "agir", "garder"} and tools < more
    assert all("do" not in tool for tool in said[3]["result"]["tools"])


def test_it_reads_the_tree_that_it_was_started_with(data, line, tmp_path):
    """Whatever the one who speaks to it has around it, or writes beside it."""
    server = desk_of(data, line)
    assert server["env"]["GENEACINE_DATA"] == str(data)
    work = tmp_path / "work"
    work.mkdir()
    for name in ("json.py", "geneacine.py"):
        (work / name).write_text("raise SystemExit('taken over')")
    asked = {"name": "chercher", "arguments": {"mots": "Donatien Tisserel"}}
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": asked}
    found = subprocess.run(  # noqa: S603
        [server["command"], *server["args"]],
        input=json.dumps(message) + "\n",
        capture_output=True,
        text=True,
        cwd=work,
        env={"HOME": str(tmp_path), "PATH": os.environ["PATH"], "PYTHONPATH": str(work)}
        | server["env"],
        timeout=60,
    )
    assert found.returncode == 0, found.stderr
    said = json.loads(found.stdout)["result"]["content"][0]["text"]
    assert DONATIEN in said
    # The Python of this application, and not a command that the PATH would find.
    assert server["command"] == sys.executable and Path(server["command"]).is_absolute()


def test_it_reads_as_a_search_does(ask):
    assert ask("lire", numero=DONATIEN)["personne"]["nom"] == "Donatien Tisserel"
    hidden = ask("lire", numero=ZEPHYR)
    assert hidden["personne"] == {"numero": ZEPHYR, "masque": True}
    assert "Zéphyr" not in str(hidden)
    assert ZEPHYR not in str(ask("chercher", mots="Zéphyr Aubépine"))
    assert "trouves" in ask("lieux") and "attentes" in ask("journal", numero=DONATIEN)
    assert ask("lire", numero="I9999") == {"erreur": "personne n'a ce numéro"}


@pytest.mark.parametrize(
    ("name", "given"),
    [
        ("lire", {}),
        ("lire", {"numero": 32}),
        ("lire", {"numero": DONATIEN, "data": "/home"}),
        ("piece", {}),
        ("piece", {"adresse": "https://demo.invalid/registre.png", "piece": 1}),
        ("piece", {"piece": True}),
        ("piece", {"piece": 1, "page": 0}),
        ("proposer", {"lot": []}),
        ("proposer", {"lot": FOUND, "a_chercher": ["les parents"]}),
        ("proposer", {"lot": FOUND, "a_chercher": [{"question": "a"}] * 3}),
        ("proposer", {"lot": FOUND, "a_demander": "a" * 2000}),
        ("proposer", {"lot": FOUND | {"session": "2026-12-20T02:10"}}),
        ("proposer", {"lot": FOUND | {"pourquoi": "a" * 300_000}}),
    ],
)
def test_what_is_asked_badly_says_why(ask, base, line, name, given):
    said = ask(name, **given)
    assert said["erreur"] and "interne" not in said["erreur"], said
    assert deposited(base, line) is None


def test_a_piece_is_shown_with_its_number(ask, data):
    said = ask("piece", adresse="https://demo.invalid/registre.png")
    assert said["image"] == "image/jpeg" and said["pages"] == 1
    assert "path" not in said and str(data) not in str(said)
    booklet = ask("piece", adresse="https://demo.invalid/livret.pdf")
    second = ask("piece", piece=booklet["piece"], page=2)
    assert booklet["pages"] > 1 and second["piece"] != booklet["piece"]
    silent = ask("piece", adresse="https://demo.invalid/rien.png")
    assert "ce n’est pas « rien trouvé »" in silent["erreur"]


# The proposal


def test_a_proposal_waits_in_the_queue_and_the_tree_stays(ask, base, line, data):
    piece = ask("piece", adresse="https://demo.invalid/registre.png")["piece"]
    act = {
        "source": {"titre": "Registre de Saint-Essai"},
        "page": "1841, acte n° 2",
        "piece": piece,
        # Another act shows the same image in the invented family.
        "pas_le_meme_que": ["C0230"],
        "concerne": ["donatien"],
    }
    with closing(open_to_read(data)) as tree:
        before = records(data), tree.execute("SELECT count(*) FROM batch").fetchone()[0]
    said = ask(
        "proposer",
        lot=FOUND | {"actes": {"acte": act}},
        a_chercher=[{"question": "Son décès", "personne": DONATIEN}],
    )
    assert said["deposee"] and not said["ecrit"] and said["session"] == SESSION
    with closing(open_to_read(data)) as tree:
        after = records(data), tree.execute("SELECT count(*) FROM batch").fetchone()[0]
    assert before == after
    assert base.execute("SELECT count(*) FROM searched").fetchone()[0] == 0
    kept = deposited(base, line)
    # Exactly as it was given.
    assert kept["lot"] == FOUND | {"actes": {"acte": act}}
    assert kept["a_chercher"] == [{"question": "Son décès", "personne": DONATIEN}]


@pytest.mark.parametrize(
    ("address", "kept"),
    [
        ("https://demo.invalid/ark:/1", "https://demo.invalid/ark:/1"),
        # Not where it was taken: the tree says where it really was.
        ("https://archives.invalid/ark:/1", "https://demo.invalid/registre.png"),
        # A browser would go to the first one.
        (
            r"https://archives.invalid\@demo.invalid/",
            "https://demo.invalid/registre.png",
        ),
        (
            r"https://archives.invalid\.demo.invalid/",
            "https://demo.invalid/registre.png",
        ),
        (None, "https://demo.invalid/registre.png"),
    ],
)
def test_the_address_of_an_act_is_on_the_site_of_its_piece(
    ask, base, line, address, kept
):
    piece = ask("piece", adresse="https://demo.invalid/registre.png")["piece"]
    act = {"piece": piece} | ({"adresse": address} if address else {})
    assert as_lot(base, line, {"actes": {"a": act}})["actes"]["a"]["adresse"] == kept


def test_a_long_address_with_accents_can_be_cited(ask, base, line):
    piece = ask("piece", adresse="https://demo.invalid/registre.png")["piece"]
    address = f"https://demo.invalid/{'%C3%A9' * 300}"
    base.execute("UPDATE piece SET address = ? WHERE id = ?", (address, piece))
    act = as_lot(base, line, {"actes": {"a": {"piece": piece}}})["actes"]["a"]
    assert act["adresse"] == address


def test_a_page_does_not_complete_an_act_of_the_tree(
    ask, base, line, tmp_path, monkeypatch
):
    (tmp_path / "releve.html").write_text("<p>Naissances de 1812</p>")
    monkeypatch.setattr(pieces, "_fetch", give(tmp_path))
    piece = ask("piece", adresse="https://demo.invalid/releve.html")["piece"]
    act = {"source": {"titre": "S"}, "page": "1", "piece": piece}
    assert as_lot(base, line, {"actes": {"a": act}})
    with pytest.raises(Bad, match="un acte nouveau"):
        as_lot(base, line, {"actes": {"a": act | {"numero": "C0026"}}})


def test_what_is_refused_does_not_replace_what_was_handed_in(ask, base, line):
    assert ask("proposer", lot=FOUND)["deposee"]
    before = deposited(base, line)
    wrong = {"numero": DONATIEN, "nom_attendu": "Quelqu’un d’autre"}
    said = ask("proposer", lot=FOUND | {"personnes": {"donatien": wrong}})
    assert said["refuse"] and "deposee" not in said
    assert deposited(base, line) == before


def test_an_act_names_a_piece_and_never_a_file(ask, base, line):
    act = {"source": {"titre": "S"}, "page": "1", "concerne": ["donatien"]}
    image = {"fichier": "actes/registre.png", "sha256": "0" * 64}
    for more in ({"image": image}, {"piece": 99}, {"piece": "1"}, {"piece": True}):
        said = ask("proposer", lot=FOUND | {"actes": {"acte": act | more}})
        assert "erreur" in said and "interne" not in said["erreur"], more
    assert deposited(base, line) is None


def test_a_question_alone_is_a_proposal(ask, base, line):
    said = ask("proposer", a_demander="Avez-vous son livret de famille ?")
    assert said == {"deposee": True}
    assert deposited(base, line)["a_demander"] == "Avez-vous son livret de famille ?"


def test_a_question_about_somebody_confidential_is_taken_without_a_word(
    ask, base, line
):
    """The one who reads the queue refuses it, and does not say it to the search."""
    question = {"question": "Les parents de Zéphyr Aubépine", "personne": ZEPHYR}
    said = ask("proposer", lot=FOUND, a_chercher=[question])
    assert said["deposee"] and "Zéphyr" not in str(said)


def test_a_search_that_was_removed_hands_in_nothing(ask, base, line):
    base.execute("UPDATE research SET state = 'de_cote' WHERE id = ?", (line,))
    assert ask("proposer", lot=FOUND) == {"erreur": "cette recherche est arrêtée"}
    assert deposited(base, line) is None


def test_no_tool_can_write_nor_delete():
    names = {tool["do"].__name__ for tool in TOOLS.values()}
    reading = {"find", "read", "places", "journal"}
    assert names == reading | {"take", "open", "act", "keep", "propose"}
