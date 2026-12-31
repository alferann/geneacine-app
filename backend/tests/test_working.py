"""From the question to the tree: what is confirmed, what is not, how it stops."""

import json
import os
import signal
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread

import pytest
from test_agents import is_alive, told
from test_news import records, write
from test_research import (
    DONATIEN,
    ZEPHYR,
    add,
    put,
    reveal,
    see,
    son,
    state,
)

from geneacine import research, working
from geneacine.application import open_application
from geneacine.cli import main
from geneacine.desk import Desk
from geneacine.proposal import submit
from geneacine.tree import open_to_read, open_tree
from geneacine.working import night_of, work

COMMAND = Path(__file__).with_name("work_with_site.py")
RECORD = "https://demo.invalid/registre.png"
INDEX = "https://demo.invalid/releve.html"
READING = """Firmin Tisserel, meunier, et Eulalie Brise-
vent, qui reconnaissent pour leur fils Donatien, né d’eux ; mariés le 19 juin 1838"""
COPY = {"lisible": True, "texte": READING, "doutes": []}
FATHER, MOTHER, WEDDING, BIRTH = (
    "filiations[0]",
    "filiations[1]",
    "faits[0]",
    "faits[1]",
)
PASSAGES = {
    FATHER: "Firmin Tisserel, meunier",
    # As it is in the reading, cut at the end of its line: the real one copies it so.
    MOTHER: "et Eulalie Brise-\nvent",
    WEDDING: "mariés le 19 juin 1838",
    BIRTH: "Firmin Tisserel",
}
TWO = datetime(2026, 12, 15, 1, 0, tzinfo=UTC)  # in the morning, in Paris


def lot(**more):
    """Two parents, their wedding, and the birth of the father."""
    new = {"actes": ["mariage"]}
    link = {"enfant": "donatien", "preuve": "prouve", "actes": ["mariage"]}
    return {
        "pourquoi": "Les parents de Donatien Tisserel",
        "personnes": {
            "donatien": {"numero": DONATIEN, "nom_attendu": "Donatien Tisserel"},
            "firmin": new
            | {"prenoms": "Firmin", "nom": "Tisserel", "sexe": "M"}
            | {"pas_le_meme_que": ["I0063", "I0122"]},
            "eulalie": new | {"prenoms": "Eulalie", "nom": "Brisevent", "sexe": "F"},
        },
        "lieux": {"orline": {"nom": "Sainte-Orline, Corrèze, Limousin, France"}},
        "actes": {
            "mariage": {
                "source": {"titre": "Mariages de Sainte-Orline"},
                "page": "1838, acte n° 7",
                "extrait": "Firmin Tisserel et Eulalie Brisevent, leur fils Donatien",
                "piece": 1,
                # Another act shows the same image in the invented family.
                "pas_le_meme_que": ["C0230"],
            }
        },
        "filiations": [
            link | {"parent": "firmin", "comme": "pere"},
            link | {"parent": "eulalie", "comme": "mere"},
        ],
        "faits": [
            new
            | {"couple": ["firmin", "eulalie"], "type": "mariage"}
            | {"date": "1838-06-19", "lieu": "orline", "preuve": "prouve"},
            new
            | {"personne": "firmin", "type": "naissance", "date": "vers 1812"}
            | {"preuve": "probable"},
        ],
    } | more


def opinions(**changed):
    """What Codex says of each, by its place in the lot."""
    said = {key: {"passage": words} for key, words in PASSAGES.items()} | changed
    default = {"avis": "confirme", "pieces": [1], "raison": "", "passage": ""}
    return {"avis": [default | one | {"numero": key} for key, one in said.items()]}


@pytest.fixture
def night(queue, site, monkeypatch):
    """At two in the morning, and the searches run."""
    put(queue, "pace", running=True, start=1, end=6, most=2)

    def at(moment):
        monkeypatch.setattr(working, "clock", lambda: moment)

    at(TWO)
    return at


@pytest.fixture
def models(plan):
    """What each will do, from what goes well."""

    def write(said=None, judge=None, copy=COPY, claude=(), codex=(), **propose):
        calls = [["piece", {"adresse": RECORD}], ["piece", {"adresse": INDEX}]]
        calls.append(["proposer", {"lot": said or lot()} | propose])
        plan(
            **({"calls": calls} | dict(claude)),
            copy={"answer": copy} | dict(codex),
            judge={"answer": judge or opinions()} | dict(codex),
        )

    write()
    return write


@pytest.fixture
def line(night, queue):
    return add(queue, "Les parents de Donatien Tisserel", DONATIEN)


def calls(home):
    """How many times Claude and Codex were asked something."""
    file = home / "codex.log"
    codex = len(file.read_text().splitlines()) if file.exists() else 0
    return (home / "claude.log").exists(), codex


def row(base, line):
    return base.execute("SELECT * FROM research WHERE id = ?", (line,)).fetchone()


def parents(data, child=DONATIEN):
    """The first name of each, and how sure it is."""
    with closing(open_to_read(data)) as tree:
        return {
            name["given"]: name["proof"]
            for role in ("father", "mother")
            for name in tree.execute(
                f"SELECT given, {role}_proof AS proof FROM child"  # noqa: S608
                " JOIN family ON family.id = family"
                f" JOIN name ON name.person = {role} WHERE child.person = ?",
                (child,),
            )
        }


def count(data, table, where="1"):
    with closing(open_to_read(data)) as tree:
        query = f"SELECT count(*) FROM {table} WHERE {where}"  # noqa: S608
        return tree.execute(query).fetchone()[0]


# What goes in the tree


def test_a_question_goes_to_the_tree_alone(models, data, home, base, line, queue):
    assert work(data) == f"Recherche {line} : terminée."
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}
    said = row(base, line)
    assert said["report"] == "Confirmé par la relecture : 2 filiations, 2 faits."
    assert said["session"].startswith("recherche ") and said["failures"] == 0
    assert calls(home) == (True, 2)
    batch = queue.get("/api/news").json()
    assert batch["counts"], batch
    # What it looked at and did not use is not kept.
    (piece,) = base.execute("SELECT * FROM piece").fetchall()
    assert piece["address"] == RECORD
    (file,) = (data / "pieces").iterdir()
    assert file.name in piece["path"]
    # Nothing is left to do, and nobody is called for it.
    assert work(data) == working.NOTHING
    assert calls(home) == (True, 2)


def test_the_parents_of_somebody_alive_go_the_whole_way(
    models, data, home, base, line, queue
):
    """Simulated, read again, written: nothing says when any of them was born."""
    write(data, reveal)
    base.execute("DELETE FROM research")
    line = add(queue, person=ZEPHYR)
    said = lot(faits=[], lieux={})
    said["personnes"]["donatien"] = {
        "numero": ZEPHYR,
        "nom_attendu": "Zéphyr Aubépine",
    }
    both = [one for one in opinions()["avis"] if one["numero"] in (FATHER, MOTHER)]
    models(said, judge={"avis": both})
    assert work(data) == f"Recherche {line} : terminée.", row(base, line)["report"]
    assert parents(data, ZEPHYR) == {"Firmin": "prouve", "Eulalie": "prouve"}
    assert calls(home) == (True, 2)
    *_, asked = map(json.loads, (home / "codex.log").read_text().splitlines())
    assert "Zéphyr Aubépine" in asked["asked"]


@pytest.mark.parametrize(
    ("opinion", "why"),
    [
        ({"avis": "contredit"}, "y lit autre chose"),
        ({"avis": "insuffisant", "raison": "Le nom\nest coupé."}, "« Le nom est coupé"),
        ({"passage": ""}, "ne sont pas dans la pièce"),
        # It says yes, with words that it did not copy.
        ({"passage": "Eulalie Brisevent, mère de Donatien"}, "pas dans la pièce"),
        # They are there, and are about somebody else.
        ({"passage": "leur fils Donatien, né d’eux"}, "ne nomment pas ce parent"),
        # Half of a name is that of many, even with the other half elsewhere.
        ({"passage": "Eulalie … Tisserel"}, "ne nomment pas ce parent"),
    ],
)
def test_a_link_that_is_not_confirmed_is_only_a_lead(
    models, data, base, line, opinion, why
):
    words = {"passage": PASSAGES[MOTHER]}
    models(judge=opinions(**{MOTHER: words | opinion}))
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "candidat"}
    report = row(base, line)["report"]
    assert "Confirmé par la relecture : 1 filiation, 2 faits." in report
    assert "mère proposée Eulalie Brisevent : gardé comme piste" in report
    assert why in report


@pytest.mark.parametrize(
    ("copy", "passage"),
    [
        (COPY | {"lisible": False}, PASSAGES[MOTHER]),
        # A name and a statement from different entries on the same page.
        (
            COPY
            | {"texte": "Eulalie Brisevent\n\nFirmin Tisserel, leur fils Donatien"},
            "Eulalie Brisevent … leur fils Donatien",
        ),
        (
            COPY | {"texte": "Eulalie Brisevent\n\nleur fils Donatien"},
            "Eulalie Brisevent leur fils Donatien",
        ),
    ],
)
def test_a_confirmation_needs_one_readable_passage(ready, copy, passage):
    judged = opinions(**{MOTHER: {"passage": passage}})
    answers = {one["numero"]: one for one in judged["avis"]}
    with closing(open_to_read(ready)) as tree:
        kept, _ = working.decide(tree, lot(), answers, {1: copy})
    # Nothing else is confirmed of her: she does not go in, even as a lead.
    assert "eulalie" not in kept.get("personnes", {})
    if not copy["lisible"]:
        assert kept == {}


@pytest.mark.parametrize("confirmed", [True, False])
def test_an_act_that_the_reader_does_not_confirm_was_not_found(
    models, data, base, line, confirmed
):
    look = {"ou": "Mairie", "quoi": "Lui", "a_repondu": True, "trouve": True}
    looked = [
        # Nobody is named: it is about the one of the search.
        look | {"sorte": "naissance"},
        look | {"sorte": "mariage", "personne": "donatien"},
        # The tree has no fact to prove a tomb.
        look | {"sorte": "cimetiere"},
        # This one is confirmed in both cases.
        look | {"sorte": "mariage", "personne": "firmin"},
    ]
    no = {"avis": "insuffisant"}
    models(
        lot(recherches=looked),
        judge=None if confirmed else opinions(**{FATHER: no, MOTHER: no}),
    )
    assert work(data).endswith("terminée.")
    query = "SELECT kind, person = ?, found FROM searched ORDER BY id"
    rows = [tuple(one) for one in base.execute(query, (DONATIEN,))]
    assert [found for _, _, found in rows] == [confirmed, confirmed, 1, 1], rows
    report = row(base, line)["report"]
    assert confirmed or "ne suffit pas" in report


def test_what_was_sought_about_who_does_not_go_in_is_of_nobody_else(ready):
    look = {"ou": "Mairie", "quoi": "Lui", "a_repondu": True, "trouve": True}
    said = lot(recherches=[look | {"sorte": "cimetiere", "personne": "firmin"}])
    no = {"avis": "insuffisant"}
    judged = opinions(**{one: no for one in (FATHER, MOTHER, WEDDING, BIRTH)})
    answers = {one["numero"]: one for one in judged["avis"]}
    with closing(open_to_read(ready)) as tree:
        kept, _ = working.decide(tree, said, answers, {1: COPY}, DONATIEN)
    assert kept["recherches"] == [{"ou": "Mairie", "quoi": "Lui", "a_repondu": True}]


def test_a_page_of_the_web_is_no_record(models, data, base, line):
    """Whoever wrote it, and whatever two models say of it."""
    said = lot()
    said["actes"]["mariage"]["piece"] = 2
    words = {"passage": "Firmin Tisserel et Eulalie Brisevent", "pieces": [2]}
    judged = opinions(**{one: words for one in (FATHER, MOTHER, WEDDING, BIRTH)})
    models(said, judged)
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "probable", "Eulalie": "probable"}
    with closing(open_to_read(data)) as tree:
        query = "SELECT DISTINCT proof FROM event JOIN change ON record_id = event.id"
        assert [*tree.execute(query).fetchone()] == ["probable"]
    assert "Lu sur une page, pas sur un acte : 3 points" in row(base, line)["report"]


def test_only_what_was_read_again_goes_with_a_link(models, data, base, line):
    said = lot()
    said["actes"]["mariage"]["extrait"] = (
        "Firmin Tisserel et Eulalie Brisevent, mariés à Paris le 1er janvier 1900"
    )
    said["actes"]["invente"] = {
        "source": {"titre": "Registre jamais vu"},
        "page": "1",
        "cote": "9 Z 99",
        "extrait": "Firmin Tisserel, père de Donatien",
    }
    for one in said["filiations"]:
        one["actes"] = ["mariage", "invente"]
    models(said)
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}
    with closing(open_to_read(data)) as tree:
        written = str([tuple(one) for one in tree.execute("SELECT * FROM citation")])
        titles = [one[0] for one in tree.execute("SELECT title FROM source")]
    assert "janvier 1900" not in written and "9 Z 99" not in written
    # The words of the reader take its place.
    assert "Eulalie Brisevent" in written and "Registre jamais vu" not in titles
    assert "1 acte cité, laissé de côté" in row(base, line)["report"]
    (task,) = base.execute("SELECT * FROM waiting WHERE kind = 'acte'").fetchall()
    assert "Registre jamais vu" in task["said"]


def test_a_better_label_is_not_lowered_by_a_page(data, line):
    said = lot()
    page = {"lisible": True, "nature": "page", "texte": f"Fergus Dunmorrin. {READING}"}
    answers = opinions(**{FATHER: {"passage": "Fergus Dunmorrin"}})
    judged = {one["numero"]: one for one in answers["avis"]}
    said["filiations"][1] |= {"preuve": "candidat"}
    said["personnes"]["firmin"] = {"numero": "I0036", "nom_attendu": "Fergus Dunmorrin"}
    write(data, lambda tree: join(tree, "I0036"))
    with closing(open_to_read(data)) as tree:
        kept, report = working.decide(tree, said, judged, {1: page})
    assert [one["parent"] for one in kept["filiations"]] == ["eulalie"]
    assert "rien ne change dans l’arbre, seule une page le dit" in report


def test_a_better_fact_is_not_lowered_by_a_page(ready):
    """Even when the search itself proposes the lower label."""
    page = {"lisible": True, "nature": "page", "texte": "Donatien né en 1849"}
    with closing(open_to_read(ready)) as tree:
        query = "SELECT id FROM event WHERE proof = 'prouve' LIMIT 1"
        (known,) = tree.execute(query).fetchone()
        said = lot(filiations=[])
        said["faits"] = [
            {"personne": "donatien", "type": "naissance", "date": "1849"}
            | {"preuve": "probable", "actes": ["mariage"], "fait": known}
            | {"remplace": {"preuve": "prouve", "date": "1841"}}
        ]
        answer = {"avis": "confirme", "pieces": [1], "raison": ""}
        judged = {"faits[0]": answer | {"passage": "né en 1849"}}
        kept, report = working.decide(tree, said, judged, {1: page})
        assert not kept["faits"] and "seule une page le dit" in report
        # The record itself can correct it.
        kept, _ = working.decide(tree, said, judged, {1: page | {"nature": "image"}})
        assert kept["faits"][0]["fait"] == known


def test_the_reader_says_which_piece_proves_it(ready):
    """The same name in a record and in a page: only one tells who his father is."""
    said, page = lot(), COPY | {"nature": "page"}
    said["actes"]["index"] = {
        "source": {"titre": "Un arbre en ligne"},
        "page": "1",
        "piece": 2,
    }
    said["filiations"][0]["actes"] = ["mariage", "index"]
    copied = {1: COPY | {"nature": "image"}, 2: page}
    for number, label in ((1, "prouve"), (2, "probable")):
        judged = opinions(
            **{FATHER: {"passage": "Firmin Tisserel", "pieces": [number]}}
        )
        answers = {one["numero"]: one for one in judged["avis"]}
        with closing(open_to_read(ready)) as tree:
            kept, _ = working.decide(tree, said, answers, copied)
        assert kept["filiations"][0]["preuve"] == label
        assert len(kept["filiations"][0]["actes"]) == 1


def test_an_act_of_the_tree_gets_nothing_that_was_not_read_again(ready):
    said = lot()
    said["actes"]["ancien"] = {
        "source": {"titre": "Naissances"},
        "page": "vue 43",
        "numero": "C0026",
        "cote": "9 Z 99",
        "extrait": "Inventé",
        "adresse": "https://demo.invalid/x",
    }
    said["filiations"][0]["actes"] = ["mariage", "ancien"]
    said["notes"] = [{"acte": "ancien", "texte": "Une note"}]
    answers = {one["numero"]: one for one in opinions()["avis"]}
    with closing(open_to_read(ready)) as tree:
        kept, _ = working.decide(tree, said, answers, {1: COPY})
        assert kept["actes"]["ancien"].keys() == {"source", "page", "numero"}
        # Nor what the reader was not asked, when it did read it.
        said["actes"]["ancien"]["piece"] = 1
        kept, _ = working.decide(tree, said, answers, {1: COPY})
    assert "cote" not in kept["actes"]["ancien"]
    assert kept["actes"]["ancien"]["extrait"] == "Firmin Tisserel, meunier"


def test_the_words_of_the_reader_enter_without_what_hides(models, data, line):
    hidden = READING.replace("Firmin Tisserel", "Firmin Tisse\u00adrel")
    hidden = hidden.replace("Brise-\n", "Brise\u00ad\n")
    words = {"passage": "Firmin Tisse\u00adrel, meunier"}
    cut = {"passage": "et Eulalie Brise\u00ad\nvent"}
    judged = opinions(**{FATHER: words, MOTHER: cut})
    models(judge=judged, copy=COPY | {"texte": hidden})
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}


def join(tree, father):
    tree.execute("INSERT INTO family (id, father) VALUES ('F9100', ?)", (father,))
    tree.execute(
        "INSERT INTO child (family, person, father_proof)"
        " VALUES ('F9100', ?, 'prouve')",
        (DONATIEN,),
    )


def test_somebody_else_who_became_confidential_sets_the_line_aside(
    models, data, home, base, line, night
):
    said = lot()
    said["personnes"]["melanie"] = {
        "numero": "I0035",
        "nom_attendu": "Mélanie Quatrevignes",
    }
    said["faits"].append(
        {"personne": "melanie", "type": "metier", "description": "Lingère"}
        | {"preuve": "probable", "actes": ["mariage"]}
    )
    models(said, codex={"complains": "You've hit your usage limit."})
    assert work(data).endswith("attend la suite de sa relecture.")

    def hide(tree):
        tree.execute("UPDATE person SET private = 1 WHERE id = 'I0035'")

    before = calls(home)
    write(data, hide)
    night(TWO + timedelta(hours=2))
    models(said)
    assert work(data).endswith("mise de côté.")
    assert row(base, line)["report"] == research.CONFIDENTIAL
    # Not even the image to copy.
    assert calls(home) == before


def test_without_a_piece_a_confidential_person_does_not_stop_the_queue(
    models, data, base, line
):
    said = lot()
    del said["actes"]["mariage"]["piece"]
    models(said, codex={"complains": "You've hit your usage limit."})
    base.execute(
        "UPDATE research SET state = 'a_relire', session = ?, proposal = ?"
        " WHERE id = ?",
        (
            "recherche 20261215T010000",
            json.dumps({"lot": said, "a_demander": None, "a_chercher": []}),
            line,
        ),
    )
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE person SET private = 1 WHERE id = ?", (DONATIEN,)
        ),
    )
    base.execute("UPDATE research SET person = NULL WHERE id = ?", (line,))
    assert work(data).endswith("mise de côté.")
    assert row(base, line)["report"] == research.CONFIDENTIAL


@pytest.mark.parametrize("proof", ["probable", "recit"])
def test_no_other_label_goes_around_the_reader(models, data, line, proof):
    said = lot()
    said["filiations"][1]["preuve"] = proof
    models(said, opinions(**{MOTHER: {"avis": "insuffisant"}}))
    work(data)
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "candidat"}


def test_a_lead_stays_one_whatever_the_reader_says(models, data, base, line):
    said = lot()
    said["filiations"][1]["preuve"] = "candidat"
    models(said)
    work(data)
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "candidat"}
    assert "Gardé comme piste : 1 filiation." in row(base, line)["report"]


@pytest.mark.parametrize("says", ["insuffisant", "confirme"])
def test_a_lead_of_the_tree_is_only_proved_when_confirmed(
    models, data, base, line, says
):
    first = lot(session="2026-12-20T02:10")
    del first["actes"]["mariage"]["piece"]
    for link in first["filiations"]:
        link["preuve"] = "candidat"
    done = submit(data, first, write=True)
    assert done["ecrit"], done
    numbers = done["numeros"]["personnes"]
    again = lot(faits=[], lieux={})
    for name, whole in (
        ("firmin", "Firmin Tisserel"),
        ("eulalie", "Eulalie Brisevent"),
    ):
        again["personnes"][name] = {"numero": numbers[name], "nom_attendu": whole}
    again["actes"]["mariage"]["page"] = "1838, acte n° 8"
    for link in again["filiations"]:
        link["remplace"] = {"preuve": "candidat"}
    said = {key: {"passage": PASSAGES[key]} for key in (FATHER, MOTHER)}
    said[MOTHER]["avis"] = says
    judged = opinions()
    judged["avis"] = [one for one in opinions(**said)["avis"] if one["numero"] in said]
    models(again, judged)
    links = count(data, "child")
    assert work(data).endswith("terminée."), row(base, line)["report"]
    proof = "prouve" if says == "confirme" else "candidat"
    assert parents(data) == {"Firmin": "prouve", "Eulalie": proof}
    assert count(data, "child") <= links
    if says != "confirme":
        assert "rien ne change dans l’arbre" in row(base, line)["report"]


def test_a_fact_that_is_not_confirmed_takes_away_what_only_served_it(
    models, data, base, line
):
    said = lot()
    said["actes"]["releve"] = {
        "source": {"titre": "Relevé de Sainte-Orline"},
        "page": "1838",
        "piece": 2,
        "concerne": ["donatien"],
    }
    said["faits"][0]["actes"] = ["releve"]
    said["faits"][1]["date"] = "1812"
    before = count(data, "place"), count(data, "source")
    models(said, opinions(**{WEDDING: {"avis": "contredit"}}))
    assert work(data).endswith("terminée."), row(base, line)["report"]
    assert count(data, "event", "type = 'Marriage' AND date_min LIKE '1838%'") == 0
    assert (count(data, "place"), count(data, "source")) == (before[0], before[1] + 1)
    report = row(base, line)["report"]
    assert "Mariage (Firmin Tisserel et Eulalie Brisevent) : pas écrit" in report


def test_somebody_of_whom_nothing_is_confirmed_does_not_stop_the_others(
    models, data, base, line
):
    unsure = {"avis": "insuffisant"}
    models(judge=opinions(**{MOTHER: unsure, WEDDING: unsure}))
    assert work(data).endswith("terminée."), row(base, line)["report"]
    assert parents(data) == {"Firmin": "prouve"}
    assert count(data, "name", "surname = 'Brisevent' AND given = 'Eulalie'") == 0
    assert "Eulalie Brisevent : pas gardé, même" in row(base, line)["report"]


def test_nothing_is_written_when_nothing_is_confirmed(models, data, base, line):
    before = records(data)
    models(judge=opinions(**{key: {"avis": "contredit"} for key in PASSAGES}))
    assert work(data).endswith("terminée.")
    assert records(data) == before and row(base, line)["lot"] == "{}"
    assert "Confirmé" not in row(base, line)["report"]
    assert base.execute("SELECT count(*) FROM piece").fetchone()[0] == 0
    assert [*(data / "pieces").iterdir()] == []


def test_a_record_that_nobody_can_read_again_is_asked_for(
    models, data, home, base, line
):
    said = lot()
    act = said["actes"]["mariage"]
    del act["piece"]
    act["adresse"] = "https://demo.invalid/compte/1838/7"
    said["faits"][1]["preuve"] = "prouve"
    models(said)
    work(data)
    # Nobody could confirm anything, and nobody was asked to.
    assert parents(data) == {} and calls(home) == (True, 0)
    (task,) = base.execute("SELECT * FROM waiting").fetchall()
    assert task["kind"] == "acte" and task["address"] == act["adresse"]
    assert "Mariages de Sainte-Orline, 1838, acte n° 7" in task["said"]
    assert task["person"] == DONATIEN


def test_what_was_not_found_is_told(models, data, home, base, line):
    look = {"ou": "Registres de Pontvermeil", "quoi": "Son décès", "a_repondu": True}
    silent = look | {"ou": "Un autre site", "a_repondu": False}
    models({"pourquoi": "Rien", "recherches": [look, silent]})
    before = count(data, "batch")
    assert work(data).endswith("terminée.")
    assert row(base, line)["report"] == (
        "Aucune filiation ni aucun fait nouveau. Cherché sans résultat : 1 endroit."
        " 1 site n’a pas répondu, ce n’est pas « rien trouvé »."
    )
    assert base.execute("SELECT count(*) FROM searched").fetchone()[0] == 2
    assert count(data, "batch") == before and calls(home) == (True, 0)


def test_what_the_tree_refuses_waits_for_the_user(
    models, data, base, line, monkeypatch
):
    real = working.decide

    def spoil(*given):
        found, report = real(*given)
        found["filiations"][0]["parent"] = "personne"
        return found, report

    monkeypatch.setattr(working, "decide", spoil)
    before = records(data)
    assert work(data).endswith("mise de côté.")
    assert records(data) == before
    assert row(base, line)["report"].startswith(working.REFUSED)


def test_the_report_names_nobody_confidential(models, data, base, line):
    write(data, son)
    models(
        judge=opinions(
            **{
                FATHER: {"avis": "contredit", "raison": "C’est Zéphyr Aubépine."},
                MOTHER: {"avis": "contredit", "raison": "Le petit Zéphyr."},
            }
        )
    )
    work(data)
    report = row(base, line)["report"]
    assert "gardé comme piste" in report and "Zéphyr" not in report


# When a model does not answer


def test_a_reader_at_rest_lets_three_searches_go(models, data, home, base, queue, line):
    limit = {"complains": "You’ve hit your usage limit. Try again later.", "code": 1}
    models(codex=limit)
    before = records(data)
    others = [add(queue, one) for one in ("Une", "Deux", "Trois")]
    put(queue, "pace", running=True, start=1, end=6, most=10)
    assert work(data).endswith("attend la suite de sa relecture.")
    (rest,) = base.execute("SELECT * FROM resting").fetchall()
    assert rest["model"] == "codex" and rest["why"] == "quota"
    assert rest["until"] == (TWO + working.REST).isoformat()
    for piece in (3, 5, 7):
        said = lot()
        said["actes"]["mariage"]["piece"] = piece
        models(said, codex=limit)
        work(data)
    states = [state(base, one) for one in (line, *others)]
    assert states == ["a_relire"] * 3 + ["a_faire"]
    assert records(data) == before and calls(home)[1] == 1
    assert row(base, line)["failures"] == 0


def test_what_was_read_is_not_paid_again(models, data, home, base, line, night):
    """The copy was made; the opinion only comes after the rest."""
    models()
    plan = json.loads((home / "codex.json").read_text())
    good = plan["judge"]
    plan["judge"] = {"complains": "Error: Not logged in", "code": 1}
    (home / "codex.json").write_text(json.dumps(plan))
    work(data)
    assert state(base, line) == "a_relire" and parents(data) == {}
    assert base.execute("SELECT why FROM resting").fetchone()[0] == "absent"
    assert work(data) == working.NOTHING
    plan["judge"] = good
    (home / "codex.json").write_text(json.dumps(plan))
    (home / "claude.log").unlink()
    night(TWO + timedelta(hours=2))
    assert work(data).endswith("terminée.")
    # The copy, the opinion that failed, and the one that came.
    assert calls(home) == (False, 3)


def test_the_quota_of_claude_is_no_failure(models, data, base, line, night):
    until = TWO + timedelta(hours=2)
    limit = {"status": "rejected", "resetsAt": until.timestamp()}
    said = [
        {"type": "rate_limit_event", "rate_limit_info": limit},
        {"type": "result", "is_error": True, "api_error_status": 429},
    ]
    models(claude={"calls": [], "says": said, "code": 1})
    assert work(data).endswith("reprendra plus tard.")
    assert row(base, line)["failures"] == 0
    assert base.execute("SELECT until FROM resting").fetchone()[0] == until.isoformat()
    models()
    assert work(data) == working.NOTHING
    # It goes on in the same night, and stays the same search.
    night(until)
    session = row(base, line)["session"]
    assert work(data).endswith("terminée.")
    assert row(base, line)["session"] == session


def test_what_was_handed_in_before_the_quota_is_kept(models, data, home, base, line):
    limit = {"type": "result", "is_error": True, "api_error_status": 429}
    models(claude={"says": [limit], "code": 1})
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}
    assert base.execute("SELECT model FROM resting").fetchone()[0] == "claude"


def test_an_error_after_deposit_does_not_restart_the_search(data, monkeypatch):
    question = "Quel était son métier ?"

    def deposit(folder, line, stop):
        assert Desk(folder, line).propose(a_demander=question)["deposee"]
        raise ValueError("unreadable final message")

    monkeypatch.setattr(working, "clock", lambda: TWO)
    monkeypatch.setattr(working.asking, "search", deposit)
    research.set_pace(True, 1, 6, 2)
    with closing(open_application(data)) as base:
        with closing(open_tree(data)) as tree:
            line = research.add(tree, base, "Les parents de Donatien Tisserel")
        assert work(data).endswith("attend la suite de sa relecture.")
        assert work(data).endswith("attend votre réponse.")
        assert state(base, line) == "attend"
        assert base.execute("SELECT said FROM waiting").fetchall() == [(question,)]
        assert base.execute("SELECT model FROM call").fetchall() == [("claude",)]


def test_three_failures_in_a_row_set_a_line_aside(models, data, base, queue, line):
    other = add(queue, "Autre")
    models(claude={"calls": [], "says": [], "code": 1})
    for failures in (1, 2):
        assert work(data).endswith("reprendra plus tard.")
        assert row(base, line)["failures"] == failures
    assert work(data).endswith("mise de côté.")
    report = row(base, line)["report"]
    assert report == "3 échecs de suite : Claude s’est arrêté sur une erreur."
    models()
    assert work(data).startswith(f"Recherche {other} ")


def test_an_opinion_that_cannot_be_read_is_a_failure(models, data, base, line):
    models(judge={"avis": []})
    before = records(data)
    for _ in range(3):
        work(data)
    assert state(base, line) == "de_cote" and records(data) == before
    assert "Codex n’a pas donné de réponse utilisable" in row(base, line)["report"]


def test_our_own_mistake_does_not_hold_the_queue(models, data, base, line, monkeypatch):
    def fails(*_):
        raise KeyError("Zéphyr Aubépine")

    monkeypatch.setattr(working, "decide", fails)
    for _ in range(3):
        work(data)
    assert state(base, line) == "de_cote"
    assert row(base, line)["report"].endswith("erreur interne (KeyError).")


# When it may


@pytest.mark.parametrize(
    ("pace", "at"),
    [
        ({"running": False}, TWO),
        ({}, TWO - timedelta(hours=2)),
        ({}, TWO + timedelta(hours=4)),
        ({"start": 22, "end": 1}, TWO),
    ],
)
def test_no_model_is_called_out_of_the_hours_or_when_stopped(
    models, data, home, queue, line, night, pace, at
):
    settings = {"running": True, "start": 1, "end": 6, "most": 2}
    put(queue, "pace", **settings | pace)
    night(at)
    assert work(data) == (
        working.NOTHING if pace.get("running", True) else working.STOPPED
    )
    assert calls(home) == (False, 0)


def test_nothing_new_leaves_once_the_end_is_reached(
    models, data, home, base, line, night, monkeypatch
):
    """The call that had left goes to its end, and the next one waits for a day."""
    real = working.asking.search

    def late(*given, **more):
        ended = real(*given, **more)
        night(TWO + timedelta(hours=4))
        return ended

    monkeypatch.setattr(working.asking, "search", late)
    assert work(data).endswith("attend la suite de sa relecture.")
    assert calls(home) == (True, 0)
    night(TWO + timedelta(days=1))
    assert work(data).endswith("terminée.")


def test_the_limit_of_the_night(models, data, home, base, queue, line, night):
    models(
        {
            "pourquoi": "Rien",
            "recherches": [{"ou": "a", "quoi": "b", "a_repondu": True}],
        }
    )
    put(queue, "pace", running=True, start=1, end=6, most=1)
    other = add(queue, "Autre")
    assert work(data).endswith("terminée.")
    (home / "claude.log").unlink()
    assert work(data) == working.NOTHING and calls(home) == (False, 0)
    # The next one starts at the hour of the start, not at midnight.
    night(TWO + timedelta(hours=22, minutes=30))
    assert work(data) == working.NOTHING
    night(TWO + timedelta(hours=23))
    assert work(data) == f"Recherche {other} : terminée."


def test_a_reading_that_is_due_does_not_count_in_the_night(
    models, data, home, base, queue, line, night
):
    put(queue, "pace", running=True, start=1, end=6, most=1)
    models(codex={"complains": "Error: Not logged in", "code": 1})
    work(data)
    assert state(base, line) == "a_relire"
    models()
    night(TWO + timedelta(hours=1))
    assert work(data).endswith("terminée.")


def test_a_night_goes_from_one_start_to_the_next():
    def said(start, *at):
        return night_of({"start": start}, datetime(*at, tzinfo=UTC)).strftime("%d %H")

    # In winter, Paris is one hour ahead; in summer, two.
    assert said(1, 2027, 1, 12, 1, 0) == "12 00"
    assert said(1, 2027, 1, 11, 23, 59) == "11 00"
    assert said(22, 2027, 7, 12, 1, 0) == "11 20"
    # On the 31st of October, 2 h comes twice: it is the same night.
    assert said(2, 2027, 10, 31, 0, 30) == said(2, 2027, 10, 31, 1, 30) == "31 00"
    assert said(3, 2027, 10, 31, 1, 30) == "30 01"
    # On the 28th of March, there is no 2 h: it starts at 3 h.
    assert said(2, 2027, 3, 28, 1, 0) == "28 01"
    assert said(2, 2027, 3, 28, 0, 59) == "27 01"


# When it is stopped


CALLED = {
    model: f"SELECT 1 FROM call WHERE how IS NULL AND model = '{model}'"  # noqa: S608
    for model in ("claude", "codex")
}
HANDED_IN = "SELECT 1 FROM research WHERE proposal IS NOT NULL"


def during(data, happens, do):
    """Do this once this is true."""

    def wait():
        until = time.monotonic() + 60
        with closing(open_application(data)) as base:
            while not base.execute(happens).fetchone():
                assert time.monotonic() < until
                time.sleep(0.02)
        do()

    thread = Thread(target=wait)
    thread.start()
    return thread


@pytest.mark.parametrize("model", ["claude", "codex"])
@pytest.mark.parametrize("how", ["pause", "remove", "confidential"])
def test_the_user_stops_the_call_that_runs(
    models, data, home, base, queue, line, model, how
):
    asleep = {"sleeps": 60}
    models(
        **(
            {"claude": asleep | {"calls": []}}
            if model == "claude"
            else {"codex": asleep}
        )
    )
    before, began = records(data), time.monotonic()

    def stop():
        if how == "pause":
            put(queue, "pace", running=False, start=1, end=6, most=2)
        elif how == "remove":
            queue.delete("/api/research", params={"id": line}).raise_for_status()
        else:
            asked = {"params": {"id": DONATIEN}, "json": {"private": True}}
            queue.put("/api/edit/private", **asked).raise_for_status()

    thread = during(data, CALLED[model], stop)
    work(data)
    thread.join()
    assert time.monotonic() - began < 40
    said, after = row(base, line), records(data)
    if how == "confidential":
        assert after["person"][DONATIEN].pop("private")
        assert before["person"][DONATIEN].pop("private") == 0
    assert after == before and said["failures"] == 0
    if how != "pause":
        why = research.REMOVED if how == "remove" else research.CONFIDENTIAL
        assert (said["state"], said["report"]) == ("de_cote", why)
        assert base.execute("SELECT count(*) FROM piece").fetchone()[0] == 0
        return
    assert said["state"] == ("a_faire" if model == "claude" else "a_relire")
    assert work(data) == working.STOPPED
    models()
    put(queue, "pace", running=True, start=1, end=6, most=2)
    assert work(data).endswith("terminée.")
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}


@pytest.mark.parametrize("model", ["claude", "codex"])
def test_nothing_is_written_once_the_person_is_confidential(
    models, data, home, base, line, model
):
    asleep = {"sleeps": 1}
    if model == "claude":
        models(claude=asleep)
    else:
        models(codex=asleep)

    def hide(tree):
        tree.execute("UPDATE person SET private = 1 WHERE id = ?", (DONATIEN,))

    happens = HANDED_IN if model == "claude" else CALLED[model]
    thread = during(data, happens, lambda: write(data, hide))
    assert work(data).endswith("mise de côté.")
    thread.join()
    assert parents(data) == {} and row(base, line)["report"] == research.CONFIDENTIAL
    # The copy may have left, when the mark came after; what the tree says did not.
    assert calls(home)[1] <= (0 if model == "claude" else 1)


@pytest.mark.parametrize("how", ["remove", "confidential"])
def test_the_last_look_is_in_the_batch_itself(
    models, data, base, queue, line, monkeypatch, how
):
    """Between the last check and the lock, the user can still do anything."""
    real = working.submit

    def slow(folder, said, *, write, **more):
        if write and how == "remove":
            queue.delete("/api/research", params={"id": line}).raise_for_status()
        elif write:
            base.execute("UPDATE research SET person = ?", (ZEPHYR,))
        return real(folder, said, write=write, **more)

    monkeypatch.setattr(working, "submit", slow)
    work(data)
    assert parents(data) == {}
    work(data)
    assert state(base, line) == "de_cote"


# What it asks, and what it proposes


def test_what_comes_from_a_search_is_looked_at_as_the_rest(
    models, data, base, queue, line
):
    write(data, son)
    nexts = [
        {"question": "Le mariage de Zéphyr Aubépine", "personne": None},
        {"question": "Où est né Firmin ?", "personne": None},
    ]
    models(a_demander="Avez-vous connu Zéphyr Aubépine ?", a_chercher=nexts)
    assert work(data).endswith("terminée.")
    said = see(queue)
    assert said["asked"] is None
    assert [one["question"] for one in said["queue"]] == ["Où est né Firmin ?"]
    assert said["queue"][0]["proposed"]
    report = row(base, line)["report"]
    assert report.endswith(working.NOT_ASKED) and "Zéphyr" not in report
    # Neither the next search nor the reader is told.
    with closing(open_to_read(data)) as tree:
        left = research.leaving(tree, base, said["queue"][0]["id"])
        journal = str(working.asking.read(tree, DONATIEN))
    assert "confidentielle" not in str(left) + journal


def test_the_answer_of_the_user_starts_it_again(
    models, data, home, base, queue, line, night
):
    models(a_demander="Quel était son métier ?")
    assert work(data).endswith("attend votre réponse.")
    # What was found is already there.
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}
    asked = see(queue)["asked"]
    assert asked["said"] == "Quel était son métier ?"
    assert work(data) == working.NOTHING
    put(queue, "reply", 200, {"text": "Lingère"}, id=asked["id"])
    base.execute("UPDATE piece SET taken_at = ?", (TWO.isoformat(),))
    night(TWO + timedelta(hours=1))
    models(
        {
            "pourquoi": "Rien",
            "recherches": [{"ou": "a", "quoi": "b", "a_repondu": True}],
        }
    )
    assert work(data).endswith("terminée.")
    assert json.loads(told(home)["asked"])["reponses"][0]["reponse"] == "Lingère"
    # What it did before the answer is still told, and its piece is still there.
    report = row(base, line)["report"]
    assert "2 filiations" in report and "Cherché sans résultat" in report
    assert RECORD in {one["address"] for one in base.execute("SELECT * FROM piece")}


def test_started_again_it_reports_above_what_it_reported_before(
    models, data, home, base, queue, line, night
):
    assert work(data).endswith("terminée.")
    before = row(base, line)["report"]
    assert "2 filiations" in before
    put(queue, "again", id=line)
    night(TWO + timedelta(hours=1))
    empty = {"ou": "a", "quoi": "b", "a_repondu": True}
    models({"pourquoi": "Rien", "recherches": [empty]})
    assert work(data).endswith("terminée.")
    # That is for the user: the next search is not told.
    assert "2 filiations" not in told(home)["asked"]
    (said,) = see(queue)["ended"]
    now, *earlier = said["report"].splitlines()
    assert "Cherché sans résultat : 1 endroit." in now and "2 filiations" not in now
    assert len(earlier) == 1 and earlier[0].startswith("Avant, le ")
    assert earlier[0].endswith(f" : {before}")


def answer_then(queue, base, night):
    """The user does not know, and an hour later the search goes on."""
    put(queue, "reply", 200, {}, id=see(queue)["asked"]["id"])
    base.execute("UPDATE piece SET taken_at = ?", (TWO.isoformat(),))
    night(TWO + timedelta(hours=1))


def test_two_searches_that_found_nothing_say_it_once(
    models, data, base, queue, line, night
):
    empty = {"ou": "a", "quoi": "b", "a_repondu": False}
    models({"pourquoi": "Rien", "recherches": [empty]}, a_demander="Et ?")
    assert work(data).endswith("attend votre réponse.")
    answer_then(queue, base, night)
    models({"pourquoi": "Rien", "recherches": [empty | {"a_repondu": True}]})
    assert work(data).endswith("terminée.")
    report = row(base, line)["report"]
    assert "pas répondu" in report and "Cherché sans résultat" in report
    assert report.count("Aucune filiation ni aucun fait nouveau.") == 1


def test_two_searches_that_each_found_something_are_both_told(
    models, data, base, queue, line, night
):
    def job(what, year, **act):
        act |= {"source": {"titre": f"Registre {year}"}, "page": year, "piece": 1}
        fact = {"personne": "donatien", "type": "metier", "date": year}
        fact |= {"description": what, "preuve": "probable", "actes": ["registre"]}
        return {
            "pourquoi": what,
            "personnes": {"donatien": lot()["personnes"]["donatien"]},
            "actes": {"registre": act},
            "faits": [fact],
        }

    said = {"numero": "faits[0]", "avis": "confirme", "pieces": [1], "raison": ""}
    judge = {"avis": [said | {"passage": "leur fils Donatien"}]}
    facts = count(data, "event")
    first = job("Meunier", "1860", pas_le_meme_que=["C0230"])
    models(first, judge=judge, a_demander="Et ?")
    assert work(data).endswith("attend votre réponse.")
    answer_then(queue, base, night)
    with closing(open_to_read(data)) as tree:
        (act,) = tree.execute("SELECT max(id) FROM citation").fetchone()
    models(job("Charron", "1870", pas_le_meme_que=["C0230", act]), judge=judge)
    assert work(data).endswith("terminée.")
    assert count(data, "event") == facts + 2
    report = row(base, line)["report"]
    assert report.count("1 fait") == 2 or "2 faits" in report, report


def test_what_the_user_cancels_does_not_come_back(
    models, data, home, base, queue, line
):
    work(data)
    whole = "/api/news/undo"
    with closing(open_to_read(data)) as tree:
        (batch,) = tree.execute("SELECT max(id) FROM batch").fetchone()
    what = f"s{batch}"
    asked = {
        "what": what,
        "digest": queue.get(whole, params={"what": what}).json()["digest"],
    }
    queue.post(whole, params=asked).raise_for_status()
    assert parents(data) == {}
    assert work(data) == working.NOTHING
    # Neither when it was stopped before it could note that it was written.
    base.execute("UPDATE research SET state = 'a_relire'")
    assert work(data).endswith("terminée.")
    assert parents(data) == {} and row(base, line)["report"].endswith(working.CANCELLED)


# Killed, and together


def now_runs(queue):
    """For another process, that has the real time: any hour but the one before."""
    hour = datetime.now(working.PARIS).hour
    put(queue, "pace", running=True, start=hour, end=(hour - 1) % 24, most=1)


def start(site, *step):
    return subprocess.Popen(  # noqa: S603
        [sys.executable, "-I", str(COMMAND), str(site), *step],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.parametrize(
    "step", ["proposal", "copy", "opinions", "lot", "end", "question"]
)
@pytest.mark.parametrize("when", ["before", "after"])
def test_killed_anywhere_it_goes_on_and_writes_once(
    models, data, home, base, queue, site, line, when, step
):
    now_runs(queue)
    more = {"a_chercher": [{"question": "Et ensuite ?"}]}
    if step == "question":
        more["a_demander"] = "Quel était son métier ?"
    models(**more)
    batches = count(data, "batch")
    killed = start(site, when, step)
    _, wrong = killed.communicate(timeout=100)
    assert killed.returncode == -signal.SIGKILL, wrong
    if (home / "claude.log").exists():
        (home / "claude.log").unlink()
    again = start(site)
    out, wrong = again.communicate(timeout=100)
    assert again.returncode == 0, wrong
    assert state(base, line) == ("attend" if step == "question" else "finie"), out
    assert parents(data) == {"Firmin": "prouve", "Eulalie": "prouve"}
    assert count(data, "batch") == batches + 1
    # What was handed in is not looked for again. An answer that was not yet noted is
    # the only one that can be asked for twice.
    twice = when == "before" and step in ("copy", "opinions")
    assert calls(home) == (False, 2 + twice)
    assert [one["question"] for one in see(queue)["queue"]].count("Et ensuite ?") == 1
    said = [one["said"] for one in base.execute("SELECT said FROM waiting")]
    assert len(said) == len({*said}), said
    assert said.count("Quel était son métier ?") == (step == "question")
    assert not base.execute("SELECT 1 FROM call WHERE how IS NULL").fetchone()


def wait_for(done):
    until = time.monotonic() + 60
    while not done():
        assert time.monotonic() < until
        time.sleep(0.05)


def test_two_commands_together_are_only_one(
    models, data, home, base, queue, site, line
):
    now_runs(queue)
    models(codex={"sleeps": 2})
    first, second = start(site), start(site)
    said = sorted(one.communicate(timeout=100)[0].strip() for one in (first, second))
    assert said == [f"Recherche {line} : terminée.", working.BUSY]
    assert calls(home) == (True, 2)


def test_while_it_runs_the_screen_says_who_works(models, data, base, queue, site, line):
    now_runs(queue)
    models(codex={"sleeps": 2})
    working_now = start(site)
    seen = []

    def over():
        (one,) = see(queue)["queue"] or [None]
        if one:
            seen.append((one["state"], bool(one["reading"]), one["writing"]))
        return working_now.poll() is not None

    wait_for(over)
    working_now.communicate()
    assert ("en_cours", False, 0) in seen and ("a_relire", True, 0) in seen


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
def test_stopped_by_the_system_it_is_no_failure(
    models, data, home, base, queue, site, line, tmp_path, how
):
    now_runs(queue)
    left = tmp_path / "pid"
    models(claude={"calls": [], "leaves": str(left), "sleeps": 5})
    stopped = start(site)
    wait_for(lambda: left.exists() and left.read_text())
    stopped.send_signal(how)
    stopped.communicate(timeout=60)
    pid = int(left.read_text())
    if how == signal.SIGTERM:
        assert stopped.returncode == 128 + how and not is_alive(pid)
    elif is_alive(pid):
        # systemd does it for the real one.
        os.kill(pid, signal.SIGKILL)
    models()
    out, wrong = start(site).communicate(timeout=100)
    assert out.strip() == f"Recherche {line} : terminée.", wrong
    said = row(base, line)
    assert said["failures"] == 0
    ends = [one["how"] for one in base.execute("SELECT how FROM call ORDER BY id")]
    assert ends == ["cut", "done", "done", "done"]


def test_what_stops_everything_each_time_waits_for_the_next_night(
    models, data, home, base, line, night
):
    base.executemany(
        "INSERT INTO call (research, model, made_at, how) VALUES (?, 'claude', ?, ?)",
        [(line, TWO.isoformat(), how) for how in ("cut", "cut", None)],
    )
    assert work(data) == working.NOTHING and calls(home) == (False, 0)
    night(TWO + timedelta(days=1))
    assert work(data).endswith("terminée.")


# The command


def test_the_command_says_no_name_and_goes_around_nothing(
    models, data, home, queue, line, capsys, monkeypatch
):
    assert main(["travailler"]) == 0
    put(queue, "pace", running=False, start=1, end=6, most=2)
    assert main(["travailler"]) == 0
    monkeypatch.setattr(working, "read_pace", lambda _: 1 / 0)
    assert main(["travailler"]) == 1
    out, wrong = capsys.readouterr()
    assert out.splitlines() == [f"Recherche {line} : terminée.", working.STOPPED]
    assert wrong.strip() == "Arrêt sur une erreur : ZeroDivisionError."
    for more in (["--force"], [str(line)]):
        with pytest.raises(SystemExit):
            main(["travailler", *more])


def test_without_a_tree_it_makes_none(data, capsys):
    assert main(["travailler"]) == 1
    assert not data.exists() and "pas d'arbre" in capsys.readouterr().err


def test_the_web_server_loads_none_of_it():
    code = "import sys, geneacine.app; print(*sys.modules)"
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    for name in ("agents", "asking", "deciding", "desk", "working"):
        assert f"geneacine.{name}" not in done.stdout.split(), name
