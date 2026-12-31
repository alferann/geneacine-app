"""What a search finds enters whole or not at all, and only when it is proved."""

import copy
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import process_time

import pytest
from build_family import MEDIA
from test_news import read, records, write

from geneacine import dates, proposal, reading
from geneacine import tree as trees
from geneacine.application import open_application
from geneacine.cli import main
from geneacine.importing import check_gedcom
from geneacine.living import presume
from geneacine.proposal import EXAMPLE, submit
from geneacine.reading import Mask, words
from geneacine.records import differences
from geneacine.tree import open_to_read

NIGHT = "2026-12-20T02:10"
WHO = "recherche 20261220T021000"
MISSING = object()
HIDES = "UPDATE person SET private = 1 WHERE id = '{}'"


@pytest.fixture
def tree(ready, data):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return data


@pytest.fixture
def ask(tree, tmp_path, capsys):
    """Run the command on this lot: its exit code and its answer."""

    def run(said, *more):
        file = tmp_path / "lot.json"
        file.write_text(said if isinstance(said, str) else json.dumps(said))
        code = main(["lot", str(file), *more])
        return code, json.loads(capsys.readouterr().out)

    return run


@pytest.fixture
def quick(monkeypatch):
    """The GEDCOM written after each batch takes longest, and is tried elsewhere."""
    monkeypatch.setattr(trees, "_write_gedcom", lambda tree: True)


@pytest.fixture
def written(ask, quick):
    def run(said):
        code, answer = ask(said, "--ecrire")
        assert code == 0 and answer["ecrit"], answer
        return answer

    return run


@pytest.fixture
def refused(ask, quick, tree):
    """The reasons, by place. Nothing at all is written."""

    def run(said):
        before = sha256((tree / "arbre.sqlite").read_bytes()).digest()
        code, answer = ask(said, "--ecrire")
        assert code == 1, answer
        assert sha256((tree / "arbre.sqlite").read_bytes()).digest() == before
        assert not noted(tree, "searched") and not noted(tree, "waiting")
        return {one["ou"]: one["pourquoi"] for one in answer["refuse"]}

    return run


def conceal(data, *people):
    """Said by the user before the lot."""
    write(
        data,
        lambda tree: [*map(tree.execute, map(HIDES.format, people))],
        "import",
    )


def noted(data, table):
    with closing(open_application(data)) as base:
        return base.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608


def example(**changes):
    """The one of the help, with something else at some places: "faits.1.date"."""
    said = copy.deepcopy(EXAMPLE)
    for path, value in changes.items():
        *way, last = [int(p) if p.isdigit() else p for p in path.split("__")]
        at = said
        for step in way:
            at = at[step]
        if value is MISSING:
            del at[last]
        else:
            at[last] = value
    return said


def small(**sections):
    """A lot about Donatien Tisserel, born in 1841, with one act."""
    act = {"source": {"titre": "Registres du moulin"}, "page": "vue 1"}
    act |= {"cote": "4 E 1", "extrait": "Osmond Tisserel, père de Donatien"}
    people = {"d": {"numero": "I0032", "nom_attendu": "Donatien Tisserel"}}
    people |= sections.pop("personnes", {})
    acts = {"a": act} | sections.pop("actes", {})
    said = {"session": NIGHT, "pourquoi": "essai", "personnes": people, "actes": acts}
    return said | sections


def new(given="Osmond", surname="Tisserel", sex="M", **more):
    return {"prenoms": given, "nom": surname, "sexe": sex, "actes": ["a"]} | more


def fact(who, kind, date=None, proof="prouve", **more):
    said = {"personne": who, "type": kind, "preuve": proof, "actes": ["a"]}
    return said | ({"date": date} if date else {}) | more


def wedding(date, *couple):
    said = fact(None, "mariage", date, couple=[*couple])
    del said["personne"]
    return said


def link(child, parent, role="pere", proof="prouve", **more):
    said = {"enfant": child, "parent": parent, "comme": role, "preuve": proof}
    return said | {"actes": ["a"]} | more


def cancel(client):
    """The last session, as the user does it."""
    session = read(client)["sessions"][0]["id"]
    digest = read(client, "/undo", what=session)["digest"]
    query = {"what": session, "digest": digest}
    client.post("/api/news/undo", params=query).raise_for_status()


def see(client):
    """Or what comes next about the same people would be told with it."""
    mark = {"mark": read(client)["mark"]}
    client.put("/api/news/seen", params=mark).raise_for_status()


def homes(data, **parents):
    """The families of these parents: their children, and their events."""
    with closing(open_to_read(data)) as base:
        where = " OR ".join(f"{role} = :{role}" for role in parents)
        return [
            tuple(row)
            for row in base.execute(
                "SELECT father, mother, (SELECT group_concat(person) FROM child"  # noqa: S608
                " WHERE family = family.id), (SELECT group_concat(type) FROM event"
                " JOIN participant ON event.id = event WHERE family = family.id)"
                f" FROM family WHERE {where}",
                parents,
            )
        ]


# What it writes


def test_the_example_of_the_help_is_simulated_then_written(ask, tree, client, data):
    before = records(data)
    code, told = ask(EXAMPLE)
    assert code == 0 and not told["ecrit"] and told["ecritures"]
    assert records(data) == before and not noted(data, "searched")
    copies = len([*(data / "copies").iterdir()])
    code, answer = ask(EXAMPLE, "--ecrire")
    # What it does is what it said.
    assert code == 0 and answer == told | {"ecrit": True}
    assert len([*(data / "copies").iterdir()]) == copies + 1
    assert check_gedcom(data) == ({}, True)
    assert not [*data.glob("*journal*")] and not [*data.glob("*-mj*")]

    news = read(client)
    assert news["counts"]["ancestor"] == 2 and news["counts"]["correction"] == 1
    father = next(o for o in news["lines"] if o["person"]["given"] == "Firmin")
    assert father["proof"] == "prouve" and father["document"]["id"] == "O0009"
    assert [one["person"]["id"] for one in news["waiting"]] == ["I0032"]
    # The image of the act is on the page of each of them.
    for who in ("I0032", "I0291", "I0292"):
        said = client.get("/api/person", params={"id": who}).json()
        assert "O0009" in {one["id"] for one in said["documents"]}, who


def test_the_same_lot_again_writes_nothing(ask, tree, data):
    ask(EXAMPLE, "--ecrire")
    before, notes = records(data), noted(data, "searched") + noted(data, "waiting")
    for more in ((), ("--ecrire",)):
        code, answer = ask(EXAMPLE, *more)
        assert code == 0 and answer["deja_ecrit"] and not answer["ecrit"]
    assert records(data) == before
    assert noted(data, "searched") + noted(data, "waiting") == notes


def test_cancelling_a_lot_gives_the_tree_back_and_it_is_not_proposed_again(
    client, ask, written, refused, data
):
    before = records(data)
    written(EXAMPLE)
    cancel(client)
    assert differences(before, records(data)) == {}
    # The very same file is not written again either, and says why.
    code, answer = ask(EXAMPLE)
    assert code == 0 and answer["deja_ecrit"]["annule_par_l_utilisateur_le"]
    with closing(open_application(data)) as base:
        base.execute("DELETE FROM searched")
        base.execute("DELETE FROM waiting")
    wrong = refused(example(pourquoi="encore"))
    for at in ("filiations[0]", "filiations[1]", "faits[0]", "faits[1]", "faits[3]"):
        assert "annulé" in wrong[at], wrong
    # Another act is a new proof.
    said = example(actes__mariage__page="1838, acte n° 8", pourquoi="encore")
    said["actes"]["naissance"]["page"] = "Naissances 1853, acte n° 32"
    written(said)


def test_only_notes_leave_the_tree_alone(written, tree, data):
    conceal(data, "I0001")
    copies = [*(data / "copies").iterdir()]
    said = {"session": NIGHT, "pourquoi": "rien trouvé"}
    said["personnes"] = {"x": {"numero": "I0001", "nom_attendu": "masqué"}}
    looked = {"ou": "Un site", "quoi": "Un décès", "a_repondu": False}
    said["recherches"] = [looked | {"personne": "x"}]
    said["attentes"] = [{"genre": "fusion", "quoi": "I0001 et I0002 ?"}]
    before = (data / "arbre.sqlite").read_bytes()
    written(said)
    assert written(said)["recherches"] == []
    assert (data / "arbre.sqlite").read_bytes() == before
    assert [*(data / "copies").iterdir()] == copies
    (row,) = noted(data, "searched")
    assert row[2:7] == (WHO, "I0001", "Un site", "Un décès", 0)
    assert len(noted(data, "waiting")) == 1


def test_a_request_made_again_by_another_start_is_noted_again(written, data):
    """The last answer of a site is the one that counts: see gaps.py."""

    def ask(why, answered):
        looked = {"ou": "Un site", "quoi": "Un décès", "a_repondu": answered}
        said = {"session": NIGHT, "pourquoi": why, "recherches": [looked]}
        return written(said)["recherches"]

    with closing(open_application(data)) as base:
        base.execute(
            "INSERT INTO research (made_at, place, question, session, started_at)"
            " VALUES ('', 1, 'x', ?, '2026')",
            (WHO,),
        )
        assert ask("1", True) and not ask("1 bis", True)
        # What it says next is never the same as before that.
        assert ask("2", False) and ask("3", True) and not ask("3 bis", True)
        base.execute("UPDATE searched SET made_at = '2026-01-01'")
        base.execute("UPDATE research SET started_at = '2026-01-02'")
        assert ask("4", True)
    assert [row[6] for row in noted(data, "searched")] == [1, 0, 1, 1]


def test_a_parent_fills_the_empty_place_and_an_act_is_cited_again(written, data):
    # Of Ragnhild, only the mother is known.
    act = {
        "source": {"titre": "Baptêmes"},
        "page": "1",
        "adresse": "https://a.invalid/",
    }
    act["extrait"] = "Ragnhild, fille de Osmond Storvinter"
    said = small(
        personnes={
            "r": {"numero": "I0024", "nom_attendu": "ragnhild STORVINTER"},
            "d": new(surname="Storvinter"),
        },
        actes={"a": act},
        filiations=[link("r", "d")],
    )
    father = written(said)["numeros"]["personnes"]["d"]
    (row,) = [
        (family, child)
        for family in records(data)["family"].values()
        for child in family["child"]
        if child["person"] == "I0024"
    ]
    assert row[0]["father"] == father and row[0]["mother"] == "I0040"
    assert row[1]["father_proof"] == "prouve"
    act["numero"] = "C0235"
    known = {"numero": father, "nom_attendu": "Osmond Storvinter"}
    job = fact("d", "metier", "1866", description="Pêcheur")
    said = small(personnes={"d": known}, actes={"a": act}, faits=[job])
    written(said)
    assert "C0236" not in records(data)["citation"]


def test_a_known_parent_is_better_proved_while_the_other_comes(written, data):
    act = {"source": {"titre": "Registres de Sainte-Orline"}, "page": "n° 14"}
    act |= {"cote": "4 E 1", "extrait": "Théodore Aubépinel et Bertille Vaudoré"}
    people = {
        "c": {"numero": "I0048", "nom_attendu": "Célestin Aubépinel"},
        "b": {"numero": "I0062", "nom_attendu": "Bertille Vaudoré"},
        "t": new("Théodore", "Aubépinel"),
    }
    born = fact("t", "naissance", "vers 1777", "probable")
    mother = link("c", "b", "mere", remplace={"preuve": "probable"})
    links = [link("c", "t"), mother]
    written(
        small(personnes=people, actes={"a": act}, filiations=links, faits=[born])
        | {"personnes": people}
    )
    with closing(open_to_read(data)) as tree:
        query = "SELECT father_proof, mother_proof FROM child WHERE person = 'I0048'"
        assert [*map(tuple, tree.execute(query))] == [("prouve", "prouve")]


def test_a_lead_is_apart_and_can_be_proved_later(written, refused, data):
    said = small(
        personnes={"o": new("Osmond")},
        filiations=[link("d", "o", proof="candidat")],
        faits=[fact("o", "naissance", "1810")],
    )
    key = written(said)["numeros"]["personnes"]["o"]
    family = next(f for f in records(data)["family"].values() if f["father"] == key)
    assert family["child"][0]["father_proof"] == "candidat"
    assert family["mother"] is None
    known = {"o": {"numero": key, "nom_attendu": "Osmond Tisserel"}}
    act = small()["actes"]["a"] | {"numero": "C0235"}
    said = small(personnes=known, actes={"a": act}, filiations=[link("d", "o")])
    assert "candidat" in refused(said)["filiations[0].remplace.preuve"]
    said["filiations"][0]["remplace"] = {"preuve": "candidat"}
    written(said)
    family = next(f for f in records(data)["family"].values() if f["father"] == key)
    assert family["child"][0]["father_proof"] == "prouve"


LORCAN = {"numero": "I0019", "nom_attendu": "Lorcan Dunmorrin"}
FERGUS = {"numero": "I0036", "nom_attendu": "Fergus Dunmorrin"}


def test_a_child_joins_the_only_family_of_the_couple(written, refused, client, data):
    # Of Lorcan, only the father is known. He marries: she will be the mother.
    def noted_by_hand(tree):
        tree.execute("INSERT INTO note (id, text) VALUES ('N900', 'Garder ceci')")
        tree.execute(
            "INSERT INTO note_link (note, child)"
            " SELECT 'N900', id FROM child WHERE person = 'I0019'"
        )

    write(data, noted_by_hand)
    wedding = {"type": "mariage", "date": "1883", "preuve": "prouve", "actes": ["a"]}
    wedding["couple"] = ["f", "m"]
    people = {"f": FERGUS, "m": new("Marie", "Brisevent", "F")}
    answer = written(small(personnes=people, faits=[wedding]))
    key = answer["numeros"]["personnes"]["m"]
    people["m"] = {"numero": key, "nom_attendu": "Marie Brisevent"}
    people["k"] = LORCAN
    see(client)
    before = records(data)
    act = small()["actes"]["a"] | {"page": "2", "extrait": "de Marie Brisevent"}
    said = small(
        personnes=people, actes={"a": act}, filiations=[link("k", "m", "mere")]
    )
    said["session"] = "2026-12-21T02:10"
    written(said)
    assert homes(data, father="I0036") == [("I0036", key, "I0019", "Marriage")]
    with closing(open_to_read(data)) as base:
        (kept,) = base.execute(
            "SELECT child.person FROM child JOIN note_link ON child = child.id"
            " WHERE note = 'N900'"
        ).fetchone()
    assert kept == "I0019"
    act["page"] = "3"
    again = small(
        personnes=people, actes={"a": act}, faits=[wedding | {"date": "1884"}]
    )
    assert "existe déjà" in refused(again)["faits[0]"]
    cancel(client)
    assert differences(before, records(data)) == {}


def test_a_child_given_to_one_parent_then_to_the_other_joins_both(written, data):
    extract = "Paul, fils de Donatien Tisserel et de Clémence Vaudoré"
    people = {
        "p": new("Paul"),
        "c": {"numero": "I0033", "nom_attendu": "Clémence Vaudoré"},
    }
    act = small()["actes"]["a"] | {"extrait": extract}
    said = small(personnes=people, actes={"a": act}, filiations=[link("p", "d")])
    said["faits"] = [fact("p", "naissance", "1876")]
    key = written(said)["numeros"]["personnes"]["p"]
    people["p"] = {"numero": key, "nom_attendu": "Paul Tisserel"}
    act["page"] = "vue 2"
    said = small(
        personnes=people, actes={"a": act}, filiations=[link("p", "c", "mere")]
    )
    written(said)
    assert homes(data, father="I0032") == [
        ("I0032", "I0033", f"I0016,{key}", "Marriage")
    ]


@pytest.mark.parametrize("child", ["I0032", "I0024"])
def test_leads_that_are_proved_end_in_one_family(written, client, data, child):
    """Of the first one, no parent was known; of the other, the mother was."""
    known = {"I0032": "Donatien Tisserel", "I0024": "Ragnhild Storvinter"}[child]
    mother = "I0040" if child == "I0024" else None
    people = {"d": {"numero": child, "nom_attendu": known}, "o": new("Osmond")}
    links = [link("d", "o", proof="candidat")]
    born = [fact("o", "naissance", "1810")]
    if not mother:
        people["m"] = new("Marie", "Brisevent", "F")
        links.append(link("d", "m", "mere", "candidat"))
        born.append(fact("m", "naissance", "1815"))
    said = small(personnes=people, filiations=links, faits=born)
    keys = written(said)["numeros"]["personnes"]
    see(client)
    before = records(data)
    act = small()["actes"]["a"] | {"page": "vue 2"}
    act["extrait"] = "Osmond Tisserel et Marie Brisevent"
    for one, name in (("o", "Osmond Tisserel"), ("m", "Marie Brisevent")):
        if one in people:
            people[one] = {"numero": keys[one], "nom_attendu": name}
    for one in links:
        one |= {"preuve": "prouve", "remplace": {"preuve": "candidat"}}
    said = small(personnes=people, actes={"a": act}, filiations=links)
    said["session"] = "2026-12-21T02:10"
    written(said)
    both = {"father": keys["o"], "mother": mother or keys["m"]}
    assert homes(data, **both) == [(*both.values(), child, None)]
    cancel(client)
    assert differences(before, records(data)) == {}


def test_what_the_user_wrote_becomes_a_question(written, data):
    def by_hand(tree):
        tree.execute("UPDATE event SET description = 'au moulin' WHERE id = 'E0061'")

    write(data, by_hand, "utilisateur")
    before = records(data)
    said = fact("d", "naissance", None, "probable", fait="E0061")
    said["description"] = "à la ferme"
    said["remplace"] = {"description": "au moulin"}
    answer = written(small(faits=[said]))
    # Not even the act, that proves something else, and that has no number then.
    assert answer["numeros"]["actes"] == {}
    assert answer["ecritures"] == [] and records(data) == before
    (task,) = noted(data, "waiting")
    assert task[3:5] == ("question", "I0032")
    assert "à la ferme" in task[5] and "au moulin" in task[5]


def test_a_link_that_the_user_knows_stays_theirs(written, data):
    def by_hand(tree):
        tree.execute("UPDATE child SET father_proof = 'connu' WHERE person = 'I0016'")

    write(data, by_hand, "utilisateur")
    act = small()["actes"]["a"] | {"extrait": "Mélanie, fille de Donatien Tisserel"}
    known = {"m": {"numero": "I0016", "nom_attendu": "Mélanie Tisserel"}}
    said = link("m", "d", remplace={"preuve": "connu"})
    answer = written(small(personnes=known, actes={"a": act}, filiations=[said]))
    assert answer["ecritures"] == []
    ((_, _, _, kind, person, *_),) = noted(data, "waiting")
    assert (kind, person) == ("question", "I0016")


def test_brothers_get_their_father_together(written, refused, data):
    # Only their mother is known.
    def by_hand(tree):
        tree.execute("INSERT INTO person (id, sex) VALUES ('I0800', 'F')")
        tree.execute(
            "INSERT INTO name (person, given, surname)"
            " VALUES ('I0800', 'Oda', 'Storvinter')"
        )
        tree.execute(
            "INSERT INTO child (family, person) SELECT family, 'I0800' FROM child"
            " WHERE person = 'I0024'"
        )

    write(data, by_hand)
    act = small()["actes"]["a"] | {"extrait": "enfants de Osmond Storvinter"}
    people = {
        "r": {"numero": "I0024", "nom_attendu": "Ragnhild Storvinter"},
        "o": {"numero": "I0800", "nom_attendu": "Oda Storvinter"},
        "p": new(surname="Storvinter"),
    }
    said = small(personnes=people, actes={"a": act}, filiations=[link("r", "p")])
    why = refused(said)["filiations[0]"]
    assert "I0800" in why and "« attentes »" in why
    said["filiations"].append(link("o", "p", proof="probable"))
    father = written(said)["numeros"]["personnes"]["p"]
    (family,) = (f for f in records(data)["family"].values() if f["father"] == father)
    proofs = {one["person"]: one["father_proof"] for one in family["child"]}
    assert proofs == {"I0024": "prouve", "I0800": "probable"}


def test_somebody_confidential_with_the_same_name_is_only_said_to_the_user(
    written, data, capsys
):
    conceal(data, "I0288")
    person = new("Duarte", "Pedralmar")
    said = small(personnes={"p": person}, faits=[fact("p", "naissance", "1810")])
    answer = written(said)
    assert "I0288" not in json.dumps(answer) and answer["attentes"] == []
    (task,) = noted(data, "waiting")
    assert task[3:5] == ("fusion", "I0288")
    for args in (["journal"], ["journal", "I0288"]):
        assert main(args) == 0
        assert json.loads(capsys.readouterr().out)["attentes"] == []


def test_a_lot_writes_about_the_living_and_their_parents(ask, written, data):
    """Even when nothing says when the parents were born."""
    lines = [*person("I0900"), *event("E900", "Birth", 1985, person="I0900")]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    people = {
        "z": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
        "o": new("Osmond", "Secretier"),
        "e": new("Eulalie", "Brisevent", sex="F"),
    }
    said = small(
        personnes=people,
        filiations=[link("z", "o"), link("z", "e", "mere", "candidat")],
        faits=[fact("z", "metier", "2010", description="Meunière")],
        notes=[{"personne": "z", "texte": "Née au moulin"}],
    )
    del said["personnes"]["d"]
    said["actes"]["a"]["extrait"] = "fille de Osmond Secretier"
    code, told = ask(said)
    assert code == 0 and told["ecritures"]
    numbers = written(said)["numeros"]["personnes"]
    assert not noted(data, "waiting")
    with closing(open_to_read(data)) as tree:
        found = reading.read(tree, "I0900")
    (father,) = found["famille"]["parents"]
    assert father == {
        "numero": numbers["o"],
        "nom": "Osmond Secretier",
        "annees": "",
        "presume_vivant": True,
        "comme": "pere",
        "preuve": "prouve",
    }
    assert [one["personne"] for one in said["notes"]] == ["z"]
    assert found["notes"][0]["texte"] == "Née au moulin"
    assert found["manque"] == ["mere", "source de E900"]


# What it refuses


def test_every_reason_at_once_each_with_its_place(refused):
    lot = example(
        suppressions=["I0032"],
        personnes__donatien__nom_attendu="Anselme Vaudoré",
        faits__0__date="1838-02-30",
        faits__1__actes=MISSING,
        faits__2__couleur="bleu",
        faits__3__preuve="sans_source",
        filiations__1__preuve="connu",
        lieux__hameau__latitude=True,
        attentes__0__genre="suppression",
        actes__mariage__image__fichier="../media.png",
    )
    lot["faits"].append(fact("firmin", "metier", "2999"))
    lot["faits"].append(fact("z", "metier"))
    lot["notes"] += [{"personne": "eulalie", "texte": "a" * 10_001}]
    lot["notes"] += [
        {"personne": "eulalie", "texte": text} for text in ("a\u202eb", "\u3164")
    ]
    lot["personnes"]["eulalie"]["nom"] = "\u2800"
    lot["recherches"] *= 101
    wrong = refused(lot)
    for at, why in (
        ("suppressions", "champ inconnu"),
        ("personnes.donatien.nom_attendu", "c’est Donatien Tisserel"),
        ("faits[0].date", "n’existe pas"),
        ("faits[1].actes", "sans source"),
        ("faits[2].couleur", "champ inconnu"),
        ("faits[3].preuve", "sans source"),
        ("faits[4].date", "futur"),
        ("faits[5]", "« z » n’est pas dans"),
        ("filiations[1].preuve", "réservé"),
        ("lieux.hameau.latitude", "un nombre est attendu"),
        ("attentes[0].genre", "un de ces mots"),
        ("notes[1].texte", "10000 au plus"),
        ("notes[2].texte", "invisibles"),
        ("notes[3].texte", "invisibles"),
        ("personnes.eulalie.nom", "invisibles"),
        ("recherches", "100 au plus"),
        ("actes.mariage.image.fichier", "hors du dossier"),
    ):
        assert why in wrong[at], (at, wrong)


BORN = fact("o", "naissance", "1812")
FATHER = {
    "personnes": {"o": new()},
    "filiations": [link("d", "o")],
}
MOTHER = {
    "personnes": {"o": new("Osmonde", sex="F")},
    "actes": {"a": small()["actes"]["a"] | {"extrait": "Osmonde Tisserel"}},
    "filiations": [link("d", "o", "mere")],
}
# E0061 is the birth of Donatien, on 19 March 1841; E0062 his death, around 1916.
REFUSED = {
    "a proved parent without an extract": (
        FATHER | {"actes": {"a": {"source": {"titre": "x"}, "page": "1", "cote": "2"}}},
        "« extrait »",
    ),
    "an extract that names somebody else": (
        FATHER
        | {"actes": {"a": small()["actes"]["a"] | {"extrait": "Oscar Tisserel"}}},
        "« extrait »",
    ),
    "a proved parent without where to find the act": (
        FATHER
        | {
            "actes": {
                "a": {"source": {"titre": "x"}, "page": "1"}
                | {"extrait": "Osmond Tisserel"}
            }
        },
        "« cote »",
    ),
    "a date that the act is not said to give": (
        dict(faits=[fact("d", "deces", fait="E0062", description="À l’hospice")]),
        "redire « date » (1916 (estimé)), « lieu » (Pontvermeil",
    ),
    "the wedding of one person": (
        dict(faits=[fact("d", "mariage", "1872")]),
        "est un fait du couple : employer « couple »",
    ),
    "two old births do not excuse an impossible age gap": (
        {
            "personnes": {"o": new(), "m": new("Osmonde", "Valombre", "F")},
            "faits": [
                fact("o", "naissance", "1800"),
                fact("m", "naissance", "1870"),
                wedding("1890", "o", "m"),
            ],
        },
        "dates contradictoires",
    ),
    "the death of a couple": (
        {
            "personnes": {"c": {"numero": "I0033", "nom_attendu": "Clémence Vaudoré"}},
            "faits": [
                {"couple": ["d", "c"], "type": "deces"}
                | {"preuve": "prouve", "actes": ["a"]}
            ],
        },
        "est un fait d’une personne : employer « personne »",
    ),
    "a lead in place of a fact": (
        dict(faits=[fact("d", "naissance", "1841", "candidat", fait="E0061")]),
        "une piste",
    ),
    "a death before the birth": (
        FATHER | {"faits": [BORN, fact("o", "deces", "1811")]},
        "naissance après décès",
    ),
    "a job after the death": (
        FATHER
        | {"faits": [BORN, fact("o", "deces", "1850"), fact("o", "metier", "1851")]},
        "après son décès",
    ),
    "a parent too young": (
        FATHER | {"faits": [fact("o", "naissance", "1831")]},
        "moins de 12 ans",
    ),
    "a mother too old": (
        MOTHER | {"faits": [fact("o", "naissance", "1780")]},
        "plus de 60 ans",
    ),
    "a mother who was dead": (
        MOTHER | {"faits": [BORN, fact("o", "deces", "1840-12-31")]},
        "mort avant",
    ),
    "a loop": (
        {
            "personnes": {"m": {"numero": "I0016", "nom_attendu": "Mélanie Tisserel"}},
            "filiations": [link("d", "m", "mere", "probable")],
        },
        "son propre ancêtre",
    ),
    "somebody else under this number": (
        {"personnes": {"d": {"numero": "I0032", "nom_attendu": "Donatien Vaudoré"}}},
        "n’est pas cette personne",
    ),
    "somebody who is not there": (
        {"personnes": {"d": {"numero": "I9999", "nom_attendu": "Donatien"}}},
        "n’est pas dans l’arbre",
    ),
    "somebody who may be there already": (
        {
            "personnes": {"o": new("Donatien", "Tiserel")},
            "faits": [fact("o", "naissance", "vers 1840")],
        },
        "ressemble à I0032",
    ),
    "somebody without a first name who may be there already": (
        {
            "personnes": {"o": {"nom": "Tisserel", "sexe": "M", "actes": ["a"]}},
            "faits": [fact("o", "naissance", "1841")],
        },
        "ressemble à I0032",
    ),
    "the same person twice": (
        {
            "personnes": {"o": new(), "p": new()},
            "faits": [fact(who, "naissance", "1810") for who in "op"],
        },
        "ressemble à « o », de ce lot",
    ),
    "how sure an old act is": (
        {
            "actes": {
                "a": {
                    "source": {"titre": "Registres de Pontvermeil"},
                    "page": "Naissances 1841, vue 43",
                    "numero": "C0026",
                    "confiance": 4,
                }
            },
            "faits": [fact("d", "residence", "1880")],
        },
        "a déjà une autre confiance",
    ),
    "a vague place without where it is": (
        {
            "lieux": {"l": {"nom": "Le Hameau", "approximatif": True}},
            "faits": [fact("d", "residence", "1880", lieu="l")],
        },
        "ne va qu’avec « latitude »",
    ),
    "a source of this title somewhere else": (
        {
            "actes": {
                "a": {
                    "source": {
                        "titre": "Registres de Pontvermeil",
                        "publication": "Archives du Tarn",
                    },
                    "page": "x",
                }
            },
            "faits": [fact("d", "residence", "1880")],
        },
        "n’a pas de publication dans l’arbre : omettre ce champ, ou, si ce n’est pas",
    ),
    "a fact that is there already": (
        dict(faits=[fact("d", "naissance", "1841")]),
        "existe déjà : E0061",
    ),
    "a silent replacement": (
        dict(faits=[fact("d", "naissance", "1842", fait="E0061")]),
        "remplacerait « 19 mars 1841 »",
    ),
    "another value than the one that is replaced": (
        dict(
            faits=[
                fact("d", "naissance", "1842", fait="E0061", remplace={"date": "1840"})
            ]
        ),
        "remplacerait « 19 mars 1841 »",
    ),
    "a fact of somebody else": (
        dict(faits=[fact("d", "naissance", fait="E0069")]),
        "n’est pas un fait",
    ),
    "another father": (
        {
            "personnes": {
                "o": new(),
                "m": {"numero": "I0016", "nom_attendu": "Mélanie Tisserel"},
            },
            "filiations": [link("m", "o")],
        },
        "ne remplace pas un parent",
    ),
    "an act that nothing uses": (
        {"actes": {"b": small()["actes"]["a"] | {"page": "2"}}},
        "ne sert à rien",
    ),
    "a place without its longitude": (
        {
            "lieux": {"l": {"nom": "Le Hameau", "latitude": 1}},
            "faits": [fact("d", "metier", "1870", lieu="l")],
        },
        "vont ensemble",
    ),
    "a place that may be there already": (
        {
            "lieux": {"l": {"nom": "Valbrume, France"}},
            "faits": [fact("d", "metier", "1870", lieu="l")],
        },
        "ressemble à P0005",
    ),
}


@pytest.mark.parametrize("what", REFUSED)
def test_it_refuses(refused, what):
    sections, why = REFUSED[what]
    wrong = refused(small(**copy.deepcopy(sections)))
    assert why in " ".join(wrong.values()), wrong


# The parent as the tree names them, and what the act says.
SAME_NAME = [
    # To a letter, one first name of several, whatever the case and the accents
    ("Jean Tisserel", "JEAN TISEREL"),
    ("Hélène Tisserel", "helene tisserel"),
    ("Jean Baptiste Tisserel", "Baptiste Tisserel"),
    # Translated
    ("Jean Tisserel", "filius Joannis Tisserel"),
    ("Jean Tisserel", "syn Jan Tisserel"),
    ("Pierre Tisserel", "Petrus Tisserel"),
    ("Michel Tisserel", "filius Michaelis Tisserel"),
    ("Simon Tisserel", "syn Szymona Tisserel"),
    ("Jean Tisserel", "figlio di Giovanni Tisserel"),
    ("Jean Tisserel", "Sohn des Johann Tisserel"),
    ("Jean Tisserel", "hijo de Juan Tisserel"),
    ("Jean Baptiste Tisserel", "Joannes Baptista Tisserel"),
    ("Jean-Baptiste Tisserel", "Battista Tisserel"),
    ("Joseph Tisserel", "fill de Josep Tisserel"),
    ("Jean Baptiste Tisserel", "filius Joannis-Baptistae Tisserel"),
    ("Jean Tisserel", "Père : Johann Tisserel"),
    ("Pierre Orzelski", "père : Piotr Orzelski"),
    ("Jean Tisserel", "filius\nJoannis Tisserel"),
    ("Jeanne Tisserel", "fille d’Ioanna Tisserel"),
    ("Giovanni Tisserel", "fils de Jean Tisserel"),
    ("Łukasz Tisserel", "filius Lucae Tisserel"),
    ("Marguerite Tisserel", "z Małgorzaty Tisserel"),
    ("Pierre Tisserel", "in ecclesia Sancti Pauli, filius Petri Tisserel"),
    ("Joseph Tisserel", "syn Jo\u0301zefa i Anny, ojciec Jo\u0301zef Tisserel"),
    # Another ending
    ("Zofia Orzelska", "Zofia Orzelski"),
    ("Pierre Orzelski", "syn Piotra Orzelskiego"),
    ("Sophie Orzelska", "syn Osmonda i Zofii z Orzelskich"),
    ("Pierre Orzelski", "syn Piotra Orzelskiego, powiatu krakowskiego"),
    ("Jean Tisserel", "hijo de Juan de Tisserel"),
    ("Jean Tisserel", "baptizatus 12 Jan. 1812, filius Joannis Tisserel"),
    ("Sophie Orzelski", "córka Zofii Orzelskiej"),
    ("Sophie Orzelicka", "Zofii Orzelickiej"),
    ("Sophie Orzeldzka", "Zofii Orzeldzkiej"),
]
SOMEBODY_ELSE = [
    # Another first name
    ("Jean Tisserel", "Jacobus Tisserel"),
    ("Jean Tisserel", "Joanna Tisserel"),
    ("Jeanne Tisserel", "Joannes Tisserel"),
    ("Mathieu Tisserel", "Mathias Tisserel"),
    ("Louise Tisserel", "Ludovicus Tisserel"),
    # Of a man in one language, of a woman in another
    ("Jean Tisserel", "Jana Tisserel"),
    ("Jean Tisserel", "ex Johanne Tisserel"),
    ("Joseph Tisserel", "Józefa Tisserel"),
    ("François Tisserel", "Franciszka Tisserel"),
    ("Françoise Tisserel", "Franciszka Tisserel"),
    ("Andrzej Tisserel", "Andrea Tisserel"),
    # A letter on top of a translation
    ("Jean Tisserel", "Giovanna Tisserel"),
    ("Jean Tisserel", "Joanis Tisserel"),
    ("Jeean Tisserel", "Joannis Tisserel"),
    ("Paul Tisserel", "Paola Tisserel"),
    ("Jean Tisserel", "filius Joannis Tiserel"),
    ("Pierre Orzelski", "Piotra Orzalski"),
    # A word that is no first name there
    ("Pierre Tisserel", "père de Donatien Tisserel"),
    ("Paul Tisserel", "Osmond Tisserel, demeurant à Pau"),
    ("Pierre Tisserel", "in ecclesia Sancti Petri, filius Osmondi Tisserel"),
    ("Pierre Petri", "Sohn des Johann Petri"),
    ("Osmond Osmonde", "fils de Donatien Osmonde"),
    # Another surname, though it looks like it
    ("Jean Tisserel", "Joannes Tisserand"),
    ("Jean Tisserel", "Joannes Tiserelle"),
    ("Pierre Orzelski", "Piotra Orzeleckiego"),
    ("Pierre Orzelski", "Piotra Orzelickiego"),
    ("Pierre Orzelski", "Piotra Orzel"),
    # A letter on top of an ending
    ("Pierre Orzelski", "Piotra Orzeskiego"),
    ("Pierre Orzelski", "Piotra Orzelckiego"),
    ("Pierre Orzelski", "Piotra Orzalskiego"),
    # The surname is not right after: a church, a month, a district, a currency, or
    # somebody else who has it
    ("Pierre Petri", "Jakob Petri, Sohn des Johann Petri"),
    ("Jacques Jacobi", "Anna Jacobi, Tochter des Heinrich Jacobi"),
    ("Jean Tisserel", "geboren den 12. Jan. 1812, Sohn des Osmond Tisserel"),
    ("Jean Tisserel", "getauft auf Johannis 1712 Osmond Tisserel"),
    ("Pierre Tisserel", "in ecclesia SS. Petri et Pauli filius Osmondi Tisserel"),
    ("Pierre Tisserel", "in ecclesia SS. Petri et Pauli, filius Osmondi Tisserel"),
    ("Paul Tisserel", "nella chiesa di San Pietro e Paolo Osmond Tisserel"),
    ("Jean Baptiste Tisserel", "San Giovanni Battista Tisserel"),
    ("Marie Tisserel", "w kościele Najświętszej Maryi Panny, córka Anny Tisserel"),
    ("Étienne Tisserel", "fils d'Osmond Tisserel et de Donatienne Estève"),
    ("Jean Krakowski", "Jan Tisserel, powiatu krakowskiego"),
    ("Osmond Warszawski", "Osmond Tisserel, guberni warszawskiej"),
    ("Osmond Pański", "Roku Pańskiego 1812, Osmond Tisserel"),
    ("Marc Tisserel", "Osmond Tisserel, 100 marek"),
    ("Pierre Tisserel", "filius Petri et Annae Tisserel"),
    ("Pierre Orzelski", "syn Piotra i Zofii z Orzelskich"),
    ("Jean Tisserel", "Taufpate Johann\nTisserel Osmond, Vater"),
    ("Jean Tisserel", "Parochus Joannes. Tisserel Osmond pater"),
    ("Jean Tisserel", "Pfarrer Johann | Tisserel Osmond"),
    ("Jean Tisserel", "Pfarrer Johann / Tisserel Osmond"),
    ("Jean Tisserel", "Pfarrer Johann – Tisserel Osmond"),
    ("Jean Tisserel", "den 12ten Jan. Tisserel Osmond"),
    ("Jean Tisserel", "den 12. Jan Tisserel Osmond"),
    ("Jean Tisserel", "filius 'Joannes' Tisserel Osmond"),
    ("Jean Tisserel", "filius Joannis Tisserel-Brisevent"),
    ("Jean Tisserel-Brisevent", "filius Joannis Tisserel"),
    ("Pierre Tisserel", "in ecclesia S. Petri Tisserel Osmond"),
    ("Jean Tisserel", "Taufpate Johann […] Tisserel Osmond, Vater"),
    ("Jean Tisserel", "[Taufpate Johann] Tisserel Osmond, Vater"),
    ("Jean Tisserel", "Kirche Sankt-Johann Tisserel Osmond"),
    ("Henri Tisserel", "Sohn des Johann-Heinrich Tisserel"),
    ("Baptiste Tisserel", "figlio di Giovanni-Battista Tisserel"),
    ("Laurent Tisserel", "mariage Lorenzo-Tisserel"),
    ("Étienne Tisserel", "mariage Estève-Tisserel"),
    ("Jacques Tisserel", "hijo de Osmond Jaume Tisserel"),
    ("Henri Tisserel", "Sohn des Johann Heinrich Tisserel"),
    ("Henri Tisserel", "Sohn des Gottfried Heinrich Tisserel"),
    ("Henri Tisserel", "Sohn des Gottfried-Heinrich Tisserel"),
    ("Henri Tisserel", "Sohn des Gottfried\nHeinrich Tisserel"),
    ("Henri Tisserel", "Sohn des Johann-\r\nHeinrich Tisserel"),
    ("Henri Tisserel", "Sohn des Johann, Heinrich Tisserel"),
    ("Jean Tisserel", "in ecclesia Sancti\nJoannis Tisserel Osmond"),
    ("Jean Tisserel", "Sohn des Johann Tisserel=Brisevent"),
    ("Michel Tisserel", "fill de Pere Miquel Tisserel"),
    ("Antoine Tisserel", "fill de Pere Antoni Tisserel"),
    ("Henri Tisserel", "Sohn des G. Heinrich Tisserel"),
    ("Sophie Orzelska", "córka Donatienne Zofii Orzelskiej"),
    # Of a man, or a woman
    ("Christine Orzelska", "syn Krystyna Orzelskiego"),
    ("Justine Orzelska", "syn Justyna Orzelskiego"),
    ("Pauline Orzelska", "syn Paulina Orzelskiego"),
    # Too short a stem
    ("Pierre Olska", "Piotra Olskiego"),
    # The surname is not translated
    ("Osmond Jean", "Osmond Giovanni"),
]


@pytest.mark.parametrize(
    ("parent", "extract", "proved"),
    [(*pair, True) for pair in SAME_NAME] + [(*pair, False) for pair in SOMEBODY_ELSE],
)
def test_an_extract_proves_the_parent_that_it_names(
    ask, quick, parent, extract, proved
):
    given, surname = parent.rsplit(" ", 1)
    act = small()["actes"]["a"] | {"extrait": extract}
    said = small(
        personnes={"o": new(given, surname, "U")},
        actes={"a": act},
        filiations=[link("d", "o")],
    )
    code, answer = ask(said)
    wrong = {one["ou"]: one["pourquoi"] for one in answer.get("refuse", [])}
    assert (code, [*wrong]) == ((0, []) if proved else (1, ["filiations[0]"])), wrong
    assert proved or "« extrait »" in wrong["filiations[0]"]


def test_a_translation_does_not_mix_two_full_names(ask, quick):
    act = small()["actes"]["a"] | {"extrait": "filius Petri Tisserel"}
    variant = {"personne": "o", "prenoms": "Pierre", "actes": ["a"]}
    said = small(
        personnes={"o": new("Jean", "Tisserel")},
        actes={"a": act},
        noms=[variant | {"nom": "Brisevent"}],
        filiations=[link("d", "o")],
    )
    code, answer = ask(said)
    assert code == 1 and "« extrait »" in answer["refuse"][0]["pourquoi"]
    # A given name on its own still goes with the person's surname.
    code, answer = ask(said | {"noms": [variant]})
    assert code == 0, answer


def test_each_translated_first_name_is_that_of_a_single_person():
    file = Path(proposal.__file__).with_name("given_names.txt")
    lines = [
        line for line in file.read_text().splitlines() if line[:1] not in ("", "#")
    ]
    forms = [form for line in lines for form in {*words(line)}]
    assert sorted(forms) == sorted({*forms}) == sorted(proposal.TRANSLATED)
    # "père", "Pau", what is a man here and a woman there, and what is of both.
    never = (
        "pere pau come jana jozefa franciszka marii andrea simone joan isabel claude"
    )
    assert not {*forms} & {*never.split()}


def test_a_translated_name_is_not_said_to_look_like_another(written):
    """What proves a parent is not what makes two people look the same."""
    alike = [new("Pierre", "Orzelski"), new("Piotr", "Orzelskiego")]
    alike.append(new("Pietro", "Orzelski"))
    born = [fact(who, "naissance", "1810") for who in "opq"]
    written(small(personnes=dict(zip("opq", alike, strict=True)), faits=born))


def test_another_source_can_have_the_same_title(written, data):
    source = {"titre": "Registres de Pontvermeil", "publication": "Archives du Tarn"}
    source["pas_le_meme_que"] = ["S0000"]
    old = records(data)["source"]["S0000"]
    act = {"source": source, "page": "x"}
    said = small(actes={"a": act}, faits=[fact("d", "residence", "1880")])
    (new,) = (one for one in written(said)["ecritures"] if one["table"] == "source")
    assert new["apres"]["publication"] == "Archives du Tarn"
    assert records(data)["source"]["S0000"] == old


def test_a_fact_of_the_tree_stays_what_the_file_says(written, refused, data):
    """A couple who separated, and who were counted together, as an import can say."""
    lines = event("E910", "Séparation de corps", 1880, person="I0032")
    lines += event("E911", "Census", 1881, person="I0032")
    lines += ["UPDATE participant SET person = NULL, family = 'F0016', role = 'Family'"]
    lines[-1] += " WHERE event IN ('E910', 'E911')"
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    people = {"c": {"numero": "I0033", "nom_attendu": "Clémence Vaudoré"}}
    # Neither is there a second time.
    twice = small(personnes=people, faits=[fact("d", "recensement", "1881")])
    assert "existe déjà : E911" in refused(twice)["faits[0]"]
    couple = {"couple": ["d", "c"], "preuve": "prouve", "actes": ["a"]}
    split = couple | {"type": "Séparation de corps", "date": "1880", "fait": "E910"}
    count = fact("d", "recensement", "1881", fait="E911")
    wrong = refused(small(personnes=people, faits=[split | {"fait": "E911"}]))
    assert "n’est pas un fait de ce type" in wrong["faits[0].fait"]
    wrong = refused(small(faits=[fact("d", "Séparation de corps", "1880")]))
    assert "un de ces mots est attendu" in wrong["faits[0].type"]
    written(small(personnes=people, faits=[split, count]))
    events = records(data)["event"]
    assert events["E910"]["proof"] == events["E911"]["proof"] == "prouve"


def test_what_a_family_says_of_itself_stays(written, data):
    """Lorcan leaves the family of his father alone, that the notary had described."""
    said = "UPDATE family SET type = 'Unmarried' WHERE id = 'F0018'"
    write(data, lambda tree: tree.execute(said), "import")
    people = {"f": FERGUS, "k": LORCAN, "m": new("Marie", "Brisevent", "F")}
    act = small()["actes"]["a"] | {"extrait": "Marie Brisevent"}
    faits = [wedding("1883", "f", "m")]
    key = written(small(personnes=people, actes={"a": act}, faits=faits))
    key = key["numeros"]["personnes"]["m"]
    people["m"] = {"numero": key, "nom_attendu": "Marie Brisevent"}
    act["page"] = "2"
    links = [link("k", "m", "mere")]
    written(small(personnes=people, actes={"a": act}, filiations=links))
    families = records(data)["family"]
    assert families["F0018"]["type"] == "Unmarried" and not families["F0018"]["child"]


def test_two_leads_to_the_same_mother_become_one(written, data):
    lines = person("I0801", "Marie", "Brisevent")
    lines += event("E801", "Birth", 1862, person="I0801")
    lines += [
        "INSERT INTO family (id, mother) VALUES ('F0799', 'I0801')",
        "INSERT INTO family (id, father, mother) VALUES ('F0800', 'I0036', 'I0801')",
        "INSERT INTO child (family, person, mother_proof)"
        " VALUES ('F0799', 'I0019', 'candidat')",
        "INSERT INTO child (family, person, father_proof, mother_proof)"
        " VALUES ('F0800', 'I0019', 'candidat', 'candidat')",
        "UPDATE child SET father_proof = 'connu' WHERE family = 'F0018'",
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"numero": "I0801", "nom_attendu": "Marie Brisevent"}
    act = small()["actes"]["a"] | {"extrait": "Marie Brisevent"}
    said = link("k", "m", "mere", remplace={"preuve": "candidat"})
    people = {"k": LORCAN, "m": known}
    written(small(personnes=people, actes={"a": act}, filiations=[said]))
    with closing(open_to_read(data)) as base:
        links = base.execute(
            "SELECT family, father_proof, mother_proof FROM child WHERE person = ?",
            ("I0019",),
        ).fetchall()
    # What was known of the father is as it was.
    assert [tuple(row) for row in links] == [("F0800", "connu", "prouve")]


def test_what_was_already_impossible_does_not_stop_another_fact(written):
    # He died before he was born, says the file.
    known = {"e": {"numero": "I0287", "nom_attendu": "Eustache Brisevent"}}
    written(small(personnes=known, faits=[fact("e", "metier", description="Meunier")]))


def test_a_lot_is_refused_when_a_spouse_would_have_conflicting_dates(refused, data):
    lines = [
        *person("I0900"),
        *event("E900", "Birth", 1775, person="I0900"),
        *person("I0901", "Aubin", "Loindici"),
        *event("E901", "Death", 1900, person="I0901"),
        "INSERT INTO family (id, father, mother) VALUES ('F900', 'I0901', 'I0900')",
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"o": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}}
    wrong = refused(small(personnes=known, faits=[fact("o", "naissance", "1850")]))
    assert "I0900 aurait des dates contradictoires" in wrong["lot"]


COMPARED = {"personne": "d", "pourquoi": "L’acte est lu ; la naissance, sans source"}
EARLY = fact("d", "metier", "1830", description="Meunier")


def test_a_date_of_the_tree_can_be_the_wrong_one(written, refused, data):
    """Its birth has no source: the search corrects it."""
    (why,) = refused(small(faits=[EARLY])).values()
    assert "naissance après E" in why and "Comparer les sources" in why
    birth = fact("d", "naissance", "1811", "probable", fait="E0061")
    birth |= {"remplace": {"date": "19 mars 1841", "preuve": "sans_source"}}
    written(small(faits=[birth, EARLY]))
    assert not noted(data, "waiting")


PAGE = {"adresse": "https://archives.demo.invalid/registre?vue=3"}


def test_what_stopped_the_browser_is_kept_with_the_page(written, data):
    seen = {"genre": "acte", "quoi": "4 E 7, vue 3"} | PAGE
    asked = [seen | {"empeche": why} for why in ("refus", "morceaux")]
    asked[1]["quoi"] = "4 E 7, vue 4"
    said = {"session": NIGHT, "pourquoi": "essai"}
    said["attentes"] = [*asked, seen | {"quoi": "4 E 7, vue 5"}]
    answer = written(said)
    assert [one["empeche"] for one in answer["attentes"]] == ["refus", "morceaux", ""]
    with closing(open_application(data)) as base:
        base.row_factory = sqlite3.Row
        kept = base.execute("SELECT * FROM waiting ORDER BY id").fetchall()
    assert [one["why"] for one in kept] == ["refus", "morceaux", ""]
    assert {one["address"] for one in kept} == {PAGE["adresse"]}


@pytest.mark.parametrize(
    "said",
    [{"genre": "acte"}, {"genre": "question"} | PAGE],
    ids=["no address", "not a record"],
)
def test_what_stopped_the_browser_needs_the_page_to_open(refused, said):
    said = said | {"quoi": "4 E 7", "empeche": "refus"}
    wrong = refused(small(attentes=[said]))
    assert "l’adresse exacte de la page" in wrong["attentes[0]"]


def test_when_nothing_says_which_date_is_right_the_user_is_asked(written, data):
    answer = written(small(faits=[EARLY], contradictions=[COMPARED]))
    ((_, _, _, kind, about, text, *_),) = noted(data, "waiting")
    assert (kind, about) == ("question", "I0032")
    assert "naissance après E" in text and COMPARED["pourquoi"] in text
    assert answer["attentes"][0]["quoi"] == text
    # What is known to be wrong stops nothing afterwards.
    later = small(faits=[fact("d", "residence", "1870")])
    later["actes"]["a"]["page"] = "vue 2"
    written(later)


def test_only_what_is_seen_in_doubt_can_be_said_so(refused):
    calm = small(faits=[fact("d", "metier", "1870")], contradictions=[COMPARED])
    assert "aucune contradiction" in refused(calm)["contradictions[0]"]
    noting = small(contradictions=[COMPARED]) | {"actes": {}}
    assert "aucune contradiction" in refused(noting)["contradictions[0]"]
    # Between two dates that the lot brings, the search has to choose.
    both = FATHER | {"faits": [BORN, fact("o", "deces", "1811")]}
    said = small(**both, contradictions=[COMPARED | {"personne": "o"}])
    (why,) = refused(said).values()
    assert "naissance après décès" in why and "Comparer" not in why


def test_an_explained_contradiction_excuses_no_other(refused):
    """Two dates of the lot, on somebody of the tree or on others."""
    whys = {
        "après son décès": [fact("d", "deces", "1900", fait="E0062", remplace=DEATH)]
        + [fact("d", "residence", "1910")],
        "dates contradictoires": [
            fact("o", "naissance", "1800"),
            fact("m", "naissance", "1870"),
            wedding("1890", "o", "m"),
        ],
    }
    people = {"o": new(), "m": new("Osmonde", "Valombre", "F")}
    for why, facts in whys.items():
        said = small(faits=[EARLY, *facts], contradictions=[COMPARED])
        said["personnes"] |= people if "o" in str(facts[0]["personne"]) else {}
        found = refused(said)
        assert why in str(found) and "naissance après" not in str(found), found


DEATH = {"date": "1916 (estimé)"}


def test_a_place_does_not_make_a_date_that_of_the_lot(written, data):
    where = fact(
        "d", "naissance", proof="probable", fait="E0061", description="Au bord"
    )
    where["remplace"] = {"preuve": "sans_source"}
    written(small(faits=[where, EARLY], contradictions=[COMPARED]))
    assert len(noted(data, "waiting")) == 1


def test_a_recorded_death_does_not_hide_what_the_lot_contradicts(refused, data):
    lines = [*person("I0900"), *event("E900", "Birth", 1840, person="I0900")]
    lines += [*person("I0901", "Aubin", "Loindici")]
    lines += event("E901", "Death", 1790, person="I0901")
    lines += [
        "INSERT INTO family (id, father, mother) VALUES ('F900', 'I0901', 'I0900')"
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    people = {
        "o": {"numero": "I0901", "nom_attendu": "Aubin Loindici"},
        "w": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
    }
    facts = [fact("o", "naissance", "1700"), fact("w", "metier", "1900")]
    said = small(personnes=people, faits=facts)
    del said["personnes"]["d"]
    said["contradictions"] = [COMPARED | {"personne": "w"}]
    found = str(refused(said))
    assert "dates contradictoires" in found and "Comparer" not in found


def test_a_question_says_how_many_and_whom_it_reaches(written, refused, data):
    lines = [*person("I0900"), *event("E900", "Birth", 1700, person="I0900")]
    lines += [*person("I0901", "Aubin", "Loindici")]
    lines += ["INSERT INTO family (id, mother) VALUES ('F900', 'I0900')"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0901')"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"w": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}}
    jobs = [fact("w", "metier", str(year)) for year in range(1840, 1848)]
    said = small(personnes=known, faits=jobs)
    del said["personnes"]["d"]
    once = COMPARED | {"personne": "w", "pourquoi": "Mot. " * 50}
    twice = refused(said | {"contradictions": [once, once]})
    assert "une seule fois" in twice["contradictions[1]"]
    written(said | {"contradictions": [once]})
    ((_, _, _, _, _, text, *_),) = noted(data, "waiting")
    # Undated, the son is presumed living from now on.
    assert "et 6 autres. Touche aussi I0901" in text and len(text) <= 500


def test_both_people_of_a_contradiction_can_be_named(written, data):
    said = small(**MOTHER | {"faits": [fact("o", "naissance", "1780")]})
    said["contradictions"] = [COMPARED, COMPARED | {"personne": "o"}]
    written(said)
    assert len(noted(data, "waiting")) == 2


def test_a_contradiction_that_reaches_a_spouse_can_be_said(written, refused, data):
    lines = [
        *person("I0900"),
        *event("E900", "Birth", 1775, person="I0900"),
        *person("I0901", "Aubin", "Loindici"),
        *event("E901", "Death", 1900, person="I0901"),
        "INSERT INTO family (id, father, mother) VALUES ('F900', 'I0901', 'I0900')",
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"o": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}}
    known["w"] = {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}
    said = small(personnes=known, faits=[fact("o", "naissance", "1850")])
    said["contradictions"] = [COMPARED | {"personne": "w"}]
    written(said)
    ((_, _, _, kind, about, text, *_),) = noted(data, "waiting")
    assert (kind, about) == ("question", "I0900") and "contradictoires" in text


def test_the_same_act_is_not_poured_twice(written, refused, data):
    written(small(faits=[fact("d", "metier", "1870", description="Meunier")]))
    again = small(faits=[fact("d", "residence", "1871")])
    assert "déjà versé : C0235" in refused(again)["actes.a"]

    def picture(name):
        found = sha256((MEDIA / name).read_bytes()).hexdigest()
        return {"fichier": name, "sha256": found}

    # Nor under another page, when it is the same image.
    again["actes"]["a"] |= {"page": "vue 2", "image": picture("actes/contrat.png")}
    written(again)
    again["faits"] = [fact("d", "residence", "1872")]
    again["actes"]["a"]["page"] = "vue 3"
    assert "déjà versé : C0236" in refused(again)["actes.a"]
    again["actes"]["a"]["pas_le_meme_que"] = ["C0236"]
    written(again)
    # This one is shared with somebody confidential: only the user is told.
    conceal(data, "I0007")
    again["faits"] = [fact("d", "residence", "1873")]
    again["actes"]["a"] |= {"page": "vue 4", "image": picture("actes/registre.png")}
    assert written(again)["attentes"] == []
    assert "fusion" in [row[3] for row in noted(data, "waiting")]


def test_an_image_is_there_whole_and_in_the_folder(refused, tmp_path, monkeypatch):
    folder = tmp_path / "media"
    folder.mkdir()
    (tmp_path / "secret.png").write_bytes(b"secret")
    (folder / "link.png").symlink_to(tmp_path / "secret.png")
    (folder / "acte.png").write_bytes(b"not even an image")
    (folder / "acte.txt").write_bytes(b"text")
    # Opening it would wait for ever.
    os.mkfifo(folder / "tube.png")
    (folder / "folder.png").mkdir()
    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
    names = {
        "absent.png": "n’existe pas",
        "link.png": "hors du dossier",
        "../secret.png": "hors du dossier",
        str(tmp_path / "secret.png"): "hors du dossier",
        "acte.txt": "un de ces fichiers",
        "acte.png": "n’a pas cette somme",
        "tube.png": "ne peut pas être lu",
        "folder.png": "ne peut pas être lu",
    }
    said = small()
    for at, name in enumerate(names):
        act = said["actes"]["a"] | {"page": f"image {at}", "concerne": ["d"]}
        said["actes"][name] = act | {"image": {"fichier": name, "sha256": "0" * 64}}
    del said["actes"]["a"]
    wrong = refused(said)
    for name, why in names.items():
        found = [text for at, text in wrong.items() if at.startswith(f"actes.{name}.")]
        assert len(found) == 1 and why in found[0], (name, wrong)
    monkeypatch.setattr(proposal, "LARGEST_DOCUMENT", 5)
    assert "trop lourdes" in " ".join(refused(said).values())
    monkeypatch.delenv("GENEACINE_MEDIA")
    assert "GENEACINE_MEDIA" in " ".join(refused(said).values())


def test_a_file_that_is_not_a_lot(ask, tmp_path, capsys):
    for text, why in (
        ("root:x:0", "JSON"),
        ("[]", "objet"),
        ("[" * 100_000, "JSON"),
        ('{"session": NaN}', "nombre"),
        ('{"notes": [], "notes": []}', "deux fois"),
        (" " * (2**20 + 1), "dépasse"),
    ):
        code, answer = ask(text)
        assert code == 1 and why in answer["erreur"] and "root" not in str(answer)
    assert main(["lot", str(tmp_path / "absent.json")]) == 1
    assert "illisible" in capsys.readouterr().out


# Stopped in the middle


KILLED = """
import os, signal, sys
from pathlib import Path
from geneacine import proposal, tree
from geneacine.cli import main

def die(*_, **__):
    os.kill(os.getpid(), signal.SIGKILL)

# What is tried first is a copy, that nobody would miss.
def real(base):
    (_, _, file), *_ = base.execute("PRAGMA database_list")
    return Path(file) == Path(os.environ["GENEACINE_DATA"]).resolve() / "arbre.sqlite"

at, file = sys.argv[1:]
if at == "facts":
    note = proposal.Lot._note
    proposal.Lot._note = lambda lot, *a: die() if real(lot.tree) else note(lot, *a)
elif at == "commit":
    # All is written and copied, nothing is kept yet.
    rename = Path.rename
    Path.rename = lambda *said: (rename(*said), die())
elif at == "gedcom":
    tree._write_gedcom = die
# Nothing stays in memory: the file itself is half written.
opened = proposal.open_tree
def open_small(data):
    base = opened(data)
    base.execute("PRAGMA cache_size = 1")
    return base
proposal.open_tree = open_small
main(["lot", file, "--ecrire"])
"""


@pytest.mark.parametrize("at", ["facts", "commit", "gedcom"])
def test_killed_it_leaves_all_or_nothing(ask, tree, data, tmp_path, at):
    file, before = tmp_path / "killed.json", records(data)
    file.write_text(json.dumps(EXAMPLE))
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", KILLED, at, str(file)], env=os.environ, timeout=60
    )
    assert done.returncode == -signal.SIGKILL
    kept = at == "gedcom"
    assert (records(data) != before) == kept
    assert bool(noted(data, "searched")) == bool(noted(data, "waiting")) == kept
    with closing(open_to_read(data)) as base:
        assert base.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not base.execute("SELECT 1 FROM writing").fetchall()
    code, answer = ask(EXAMPLE, "--ecrire")
    assert code == 0 and ("deja_ecrit" in answer) == kept
    assert len(noted(data, "searched")) == 1


@pytest.mark.parametrize(
    ("start", "name"), [("BEGIN", "arbre"), ("BEGIN IMMEDIATE", "application")]
)
def test_somebody_who_reads_or_writes_for_long_is_waited_for(
    ask, tree, data, monkeypatch, start, name
):
    monkeypatch.setattr(proposal, "TRY", 0.05)
    monkeypatch.setattr(proposal, "PATIENCE", 0)
    before, copies = records(data), set(data.glob("copies/*"))
    open_application(data).close()
    with closing(sqlite3.connect(data / f"{name}.sqlite", autocommit=True)) as other:
        other.execute(start)
        other.execute("SELECT * FROM sqlite_master").fetchall()
        # Trying it holds nobody back, and waits for nobody.
        assert ask(EXAMPLE)[0] == 0
        code, answer = ask(EXAMPLE, "--ecrire")
        assert code == 1 and "rien n’est écrit" in answer["erreur"]
        assert "relancé tel quel" in answer["erreur"]
        # Between two tries nothing is held, and nothing of the first one is left.
        assert records(data) == before
        assert not noted(data, "searched") and set(data.glob("copies/*")) == copies
        monkeypatch.setattr(proposal, "PATIENCE", 60)
        monkeypatch.setattr(proposal.time, "sleep", lambda _: other.execute("COMMIT"))
        code, answer = ask(EXAMPLE, "--ecrire")
    assert code == 0 and answer["ecrit"] and records(data) != before


def test_the_folder_of_the_documents_is_only_read(written):
    def seen():
        return {
            file: (file.stat().st_mtime_ns, file.stat().st_size)
            for file in Path(MEDIA).rglob("*")
        }

    before = seen()
    written(EXAMPLE)
    assert seen() == before


def test_a_lot_never_leaks_or_mutates_masked_fields_or_private_records(
    refused, written, data
):
    def act(tree):
        tree.execute("UPDATE person SET private = 1 WHERE id = 'I0003'")
        tree.execute("UPDATE name SET given = 'ZephCache' WHERE person = 'I0003'")
        for eid, desc in (("E9100", "Avec ZephCache"), ("E9101", "Né en 1987")):
            tree.execute(
                "INSERT INTO event (id, type, description) VALUES (?, 'Occupation', ?)",
                (eid, desc),
            )
            tree.execute(
                "INSERT INTO participant (event, person, role)"
                " VALUES (?, 'I0007', 'Primary')",
                (eid,),
            )
        tree.execute(
            "INSERT INTO source (id, title, private)"
            " VALUES ('S910', 'SourceSecreteCache', 1)"
        )
        tree.execute(
            "INSERT INTO place (id, label, private)"
            " VALUES ('P910', 'LieuSecretCache, France', 1)"
        )
        tree.execute(
            "INSERT INTO event (id, type, description, private)"
            " VALUES ('E9102', 'Occupation', 'MetierSecretCache', 1)"
        )
        tree.execute(
            "INSERT INTO participant (event, person, role)"
            " VALUES ('E9102', 'I0032', 'Primary')"
        )
        tree.execute(
            "INSERT INTO source (id, title) VALUES ('S911', 'Registres du moulin')"
        )
        tree.execute(
            "INSERT INTO citation (id, source, page) VALUES ('C910', 'S911', 'vue 1')"
        )
        tree.execute(
            "INSERT INTO citation_link (citation, person) VALUES ('C910', 'I0003')"
        )

    write(data, act)
    known = {"g": {"numero": "I0007", "nom_attendu": "Barnabé Valombre"}}
    for eid in ("E9100", "E9101"):
        wrong = refused(
            small(
                personnes=known,
                faits=[fact("g", "metier", fait=eid, description="Meunier")],
            )
        )
        text = json.dumps(wrong, ensure_ascii=False)
        assert "masqué" in wrong["faits[0].remplace.description"]
        assert "ZephCache" not in text and "1987" not in text
    # Reusing a citation of somebody confidential is refused; new ones ignore it.
    act_c910 = small()["actes"]["a"] | {"numero": "C910"}
    assert "actes.a.numero" in refused(
        small(actes={"a": act_c910}, faits=[fact("d", "metier", description="Meunier")])
    )
    said = small(
        lieux={"l": {"nom": "LieuSecretCache, France"}},
        actes={
            "a": {
                "source": {"titre": "SourceSecreteCache"},
                "page": "vue 1",
            },
            "b": small()["actes"]["a"],
        },
        faits=[
            fact("d", "metier", description="MetierSecretCache", lieu="l"),
            fact("d", "residence", description="Au bourg", actes=["b"]),
        ],
    )
    answer = written(said)
    assert answer["numeros"]["lieux"]["l"] != "P910"
    assert answer["numeros"]["actes"]["b"] != "C910"


def test_extract_dates_and_filiation_edges(refused):
    # A surname-only variant must not allow omitting the parent's given name.
    bad_extract = small(
        personnes={"o": new("Osmond", "Tisserel")},
        actes={"a": small()["actes"]["a"] | {"extrait": "Donatien Tisserelle"}},
        noms=[{"personne": "o", "nom": "Tisserelle", "actes": ["a"]}],
        filiations=[link("d", "o")],
    )
    assert "« extrait »" in refused(bad_extract)["filiations[0]"]
    # Extract and cote must be on the same act.
    split = small(
        personnes={"o": new("Osmond", "Tisserel")},
        actes={
            "a": {
                "source": {"titre": "x"},
                "page": "1",
                "extrait": "Osmond Tisserel",
            },
            "b": {"source": {"titre": "x"}, "page": "2", "cote": "3 E 1"},
        },
        filiations=[link("d", "o", actes=["a", "b"])],
    )
    assert "même acte" in refused(split)["filiations[0]"]
    # Vague or open future dates are refused.
    for day in ("vers 2035", "avant 2999", "entre 1900 et 2999"):
        wrong = refused(small(faits=[fact("d", "metier", day)]))
        assert "futur" in wrong["faits[0].date"], (day, wrong)
    # Same person as both parents, same person twice in couple, unused remplace.
    same_parent = small(
        personnes={"u": new("Camille", "Tisserel", sex="U")},
        actes={"a": small()["actes"]["a"] | {"extrait": "Camille Tisserel"}},
        filiations=[
            link("d", "u", "pere", "probable"),
            link("d", "u", "mere", "probable"),
        ],
    )
    assert "père et mère" in " ".join(refused(same_parent).values())
    same_couple = small(
        personnes={"d2": {"numero": "I0032", "nom_attendu": "Donatien Tisserel"}},
        faits=[
            {
                "couple": ["d", "d2"],
                "type": "mariage",
                "preuve": "probable",
                "actes": ["a"],
            }
        ],
    )
    assert "différentes" in refused(same_couple)["faits[0].couple"]
    unused_replace = small(
        personnes={"o": new("Osmond", "Tisserel")},
        filiations=[link("d", "o", remplace={"preuve": "probable"})],
    )
    assert "existe déjà" in refused(unused_replace)["filiations[0].remplace"]


# What it does not let guess


def person(key, given="Zephyrine", surname="Secretier"):
    name = f"'{key}', '{given}', '{surname}'"
    return [
        f"INSERT INTO person (id, sex) VALUES ('{key}', 'F')",  # noqa: S608
        f"INSERT INTO name (person, given, surname) VALUES ({name})",  # noqa: S608
    ]


def event(key, kind, year, *, person, private=0, proof="sans_source"):
    said = f"""'{{"kind": "exact", "start": "{year}"}}'"""
    return [
        "INSERT INTO event (id, type, date, date_min, date_max, private, proof) VALUES"  # noqa: S608
        f" ('{key}', '{kind}', {said}, '{year}-01-01', '{year}-12-31', {private},"
        f" '{proof}')",
        f"INSERT INTO participant (event, person) VALUES ('{key}', '{person}')",  # noqa: S608
    ]


def act_of(who, **said):
    """An act of somebody confidential, which the lot will find too."""
    there = {"title": "Registres du moulin", "page": "vue 1", "attributes": "[]"} | said
    return [
        HIDES.format("I0001"),
        f"INSERT INTO source (id, title) VALUES ('S900', '{there['title']}')",  # noqa: S608
        "INSERT INTO citation (id, source, page, attributes) VALUES"  # noqa: S608
        f" ('C900', 'S900', '{there['page']}', '{there['attributes']}')",
        f"INSERT INTO citation_link (citation, person) VALUES ('C900', '{who}')",  # noqa: S608
    ]


FOUND = {"faits": [fact("d", "residence", "1870")]}
THERE = {"lieux": {"l": {"nom": "Villa des Lilas, Creuse, France"}}}
THERE["faits"] = [fact("d", "residence", "1870", lieu="l")]
BIRTH = "UPDATE event SET private = 1, date = json_object('kind', 'exact', 'start',"
BIRTH += " '{0}'), date_min = '{0}-01-01', date_max = '{0}-12-31' WHERE id = 'E0061'"
PLACE = "INSERT INTO place (id, label) VALUES ('P900', '{}, Creuse, France')"
LIVES = "UPDATE event SET place = 'P900' WHERE id IN (SELECT event FROM participant"
LIVES += " WHERE person = 'I0001')"
LIVES = [HIDES.format("I0001"), LIVES]
WITHOUT_DATE = [*person("I0900"), *person("I0901", "Nul")]
WITHOUT_DATE += ["INSERT INTO family (id, mother) VALUES ('F900', 'I0900')"]
WITHOUT_DATE += ["INSERT INTO child (family, person) VALUES ('F900', 'I0901')"]
WITHOUT_DATE += [HIDES.format("I0901")]
# On the page of his father, his first name is enough to say who he is.
HIS_SON = [HIDES.format("I0003")]
HIS_SON += ["UPDATE name SET given = 'Zephyrin' WHERE person = 'I0003'"]
# What is hidden, when it goes against the lot, then when it does not.
HIDDEN = {
    "only a private birth says the spouses are too far apart": (
        [*person("I0900"), *event("E900", "Birth", 1775, person="I0900", private=1)],
        [*person("I0900"), *event("E900", "Birth", 1800, person="I0900", private=1)],
        {
            "personnes": {
                "m": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}
            },
            "faits": [wedding("1860", "d", "m")],
        },
        "question",
    ),
    "a confidential couple says the spouses are too far apart": (
        [
            *person("I0900"),
            *event("E900", "Birth", 1775, person="I0900"),
            *person("I0901", "Aubin", "Loindici"),
            *event("E901", "Death", 1900, person="I0901"),
            "INSERT INTO family (id, father, mother, private)"
            " VALUES ('F900', 'I0901', 'I0900', 1)",
        ],
        [
            *person("I0900"),
            *event("E900", "Birth", 1800, person="I0900"),
            *person("I0901", "Aubin", "Loindici"),
            *event("E901", "Death", 1900, person="I0901"),
            "INSERT INTO family (id, father, mother, private)"
            " VALUES ('F900', 'I0901', 'I0900', 1)",
        ],
        {
            "personnes": {"o": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}},
            "faits": [fact("o", "naissance", "1850")],
        },
        "question",
    ),
    "a birth that the father could not see": (
        [BIRTH.format(1841)],
        [BIRTH.format(1861)],
        FATHER | {"faits": [fact("o", "naissance", "1831")]},
        "question",
    ),
    # Only a hidden child says when she lived: her father can be too young for that.
    "the birth of a confidential child": (
        [*WITHOUT_DATE, *event("E901", "Birth", 1920, person="I0901")],
        [*WITHOUT_DATE, *event("E901", "Birth", 1925, person="I0901")],
        {
            "personnes": {
                "o": new("Aubin", "Loindici"),
                "m": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
            },
            "filiations": [link("m", "o", proof="probable")],
            "faits": [fact("o", "naissance", "1899")],
        },
        "question",
    ),
    "the page of an act": (
        [*HIS_SON, *act_of("I0007", page="Pour Zephyrin")],
        [*HIS_SON, *act_of("I0007", page="Pour un autre")],
        {
            "actes": {
                "a": {
                    "source": {"titre": "Registres du moulin"},
                    "page": "Pour Zephyrin",
                }
            },
            "faits": [fact("d", "residence", "1870")],
        },
        "fusion",
    ),
    "a place where somebody lives": (
        [PLACE.format("Villa des Lilas"), *LIVES],
        [PLACE.format("Autre part"), *LIVES],
        THERE,
        "fusion",
    ),
    "a source of somebody confidential": (
        act_of("I0001"),
        act_of("I0001", title="Un autre"),
        FOUND,
        "fusion",
    ),
    "somebody confidential with this name": (
        [*person("I0900", "Osmond", "Tisserel"), HIDES.format("I0900")],
        [*person("I0900"), HIDES.format("I0900")],
        {"personnes": {"o": new()}, "faits": [fact("o", "naissance", "1810")]},
        "fusion",
    ),
}


@pytest.mark.parametrize("what", HIDDEN)
def test_the_answer_does_not_say_what_is_hidden(ready, ask, quick, data, what):
    *hidden, sections, kind = HIDDEN[what]
    said, answers, tasks = small(**copy.deepcopy(sections)), [], []
    for statements in hidden:
        shutil.rmtree(data)
        shutil.copytree(ready, data)
        write(data, lambda tree, all_=statements: [*map(tree.execute, all_)], "import")
        answers.append([ask(said), ask(said, "--ecrire")])
        tasks.append([row[3] for row in noted(data, "waiting")])
    assert answers[0] == answers[1] and answers[0][1][1]["ecrit"]
    # The user is told: one of the two is to be looked at.
    assert [{*tasks[0]}, tasks[1]] == [{kind}, []]


@pytest.mark.parametrize("born", [1850, 1985])
def test_a_refusal_says_neither_confidential_nor_alive(refused, data, born):
    lines = [*person("I0900"), *event("E900", "Birth", born, person="I0900")]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    conceal(data, "I0900")
    said = small(faits=[fact("z", "metier", "1870")])
    for name in ("Zephyrine Secretier", "présumé vivant", "masqué"):
        said["personnes"]["z"] = {"numero": "I0900", "nom_attendu": name}
        wrong = refused(said)
        if name == "masqué":
            why = "I0900 est masqué : un lot n’écrit rien sur cette personne."
            assert wrong["faits[0]"].startswith(why)
        else:
            assert wrong["personnes.z.nom_attendu"] == "écrire « masqué » pour I0900"
        for word in ("confident", "vivant", "Zephyrine", str(born)):
            assert word not in str(wrong), (name, wrong)


def test_only_the_user_is_told_that_somebody_confidential_would_be_dead(written, data):
    """A refusal would say that they are alive: they stay confidential all the same."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E900", "Death", 1935, person="I0901")
    lines += ["INSERT INTO family (id, father) VALUES ('F900', 'I0901')"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0900')"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    conceal(data, "I0900")
    known = {"f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}}
    said = small(personnes=known, faits=[fact("f", "naissance", "1831")])
    assert written(said)["attentes"] == []
    (task,) = noted(data, "waiting")
    assert task[3:5] == ("question", "I0900") and "plus présumé vivant" in task[5]


def test_an_extract_that_is_hidden_proves_nothing(refused, data):
    act = small()["actes"]["a"] | {"numero": "C0026", "page": "Naissances 1841, vue 43"}
    act |= {"source": {"titre": "Registres de Pontvermeil"}}
    del act["extrait"]
    said = small(actes={"a": act}, **{**FATHER, "faits": [BORN]})

    def answer(extract):
        def add(tree):
            text = json.dumps([{"type": "Extrait", "value": extract}])
            tree.execute(
                "UPDATE citation SET attributes = ? WHERE id = 'C0026'", (text,)
            )

        write(data, add, "import")
        return refused(said)

    first = answer("Osmond Tisserel, et Zephyrine")
    assert first == answer("Personne") and "« extrait »" in first["filiations[0]"]


@pytest.mark.parametrize("private", [0, 1])
def test_a_lot_takes_nobody_out_of_the_living(refused, data, private):
    """Their father, born long ago, is what would say that they are dead. That their
    family is confidential hides neither the link from `lire`, nor them afterwards."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E900", "Death", 1935, person="I0901")
    columns = f"(id, father, private) VALUES ('F900', 'I0901', {private})"
    lines += [f"INSERT INTO family {columns}"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0900')"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}}
    said = small(personnes=known, faits=[fact("f", "naissance", "1831")])
    why = refused(said)["lot"]
    assert "que seul l’utilisateur décide" in why and "I0900" not in why
    # Named by the lot, it is said of whom, unless it would say whose child they are.
    at, whom = ("lot", "quelqu’un") if private else ("personnes.x", "I0900")
    said["personnes"]["x"] = {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}
    said["attentes"] = [{"genre": "question", "quoi": "?", "personne": "x"}]
    assert f"{whom} ne serait plus présumé vivant" in refused(said)[at]
    # Nor by an act of their own death.
    dead = small(personnes={"x": said["personnes"]["x"]})
    del dead["personnes"]["d"]
    dead["faits"] = [fact("x", "deces", "2001")]
    assert "I0900 ne serait plus présumé vivant" in refused(dead)["personnes.x"]
    # Nor by comparing the sources.
    said["contradictions"] = [COMPARED | {"personne": "x"}]
    assert f"{whom} ne serait plus présumé vivant" in refused(said)[at]


OLD_PARTNER = [
    *person("I0901", "Aubin", "Loindici"),
    *event("E901", "Birth", 1850, person="I0901"),
    "INSERT INTO family (id, father, mother) VALUES ('F900', 'I0901', 'I0900')",
]
ALIVE = {
    "a birth": [
        *event("E900", "Birth", 1930, person="I0900", private=1),
        *OLD_PARTNER,
    ],
    "an event": [
        *event("E900", "Residence", 1930, person="I0900", private=1),
        *OLD_PARTNER,
    ],
    "a child": [
        *person("I0901", "Aubin", "Loindici"),
        *event("E901", "Birth", 1780, person="I0901"),
        "INSERT INTO family (id, father) VALUES ('F900', 'I0901')",
        "INSERT INTO child (family, person) VALUES ('F900', 'I0900')",
        *person("I0902", "Zoé", "Loindici"),
        *event("E902", "Birth", 1960, person="I0902", private=1),
        "INSERT INTO family (id, mother) VALUES ('F901', 'I0900')",
        "INSERT INTO child (family, person) VALUES ('F901', 'I0902')",
    ],
}


@pytest.mark.parametrize(
    ("why", "said"),
    [
        *((why, ("deces", "1870")) for why in ALIVE),
        ("an event", ("metier", "1870")),
    ],
)
def test_nor_those_that_only_confidential_dates_keep_there(refused, data, why, said):
    """`lire` says that they are presumed alive, and they could then be in what
    is shared."""
    lines = [*person("I0900"), *ALIVE[why]]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    with closing(open_to_read(data)) as base:
        assert presume(base)["I0900"].living
    known = {"x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}}
    wrong = refused(small(personnes=known, faits=[fact("x", *said)]))
    assert "I0900 ne serait peut-être plus présumé vivant" in wrong["personnes.x"]


@pytest.mark.parametrize("born", [1935, 1960])
def test_trying_dates_does_not_find_the_one_that_is_hidden(ask, quick, data, born):
    """The first year refused would be that of a confidential birth, but for sixty."""
    lines = [*person("I0900"), *ALIVE["a child"], *person("I0905", "Ode", "Loindici")]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    days = f"{born}-01-01", f"{born}-12-31"
    hidden = "UPDATE event SET date_min = ?, date_max = ? WHERE id = 'E902'"
    write(data, lambda tree: tree.execute(hidden, days), "import")
    known = {"x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"}}
    known |= {"c": {"numero": "I0905", "nom_attendu": "Ode Loindici"}}
    lots = [[fact("x", "metier", str(year))] for year in range(1860, 1990, 13)]
    answers = [ask(small(personnes=known, faits=one)) for one in lots]
    ties = [{"filiations": [link("c", "x", "mere", "probable")]}]
    answers += [ask(small(personnes=known, **one)) for one in ties]
    for code, answer in answers:
        whys = [one["pourquoi"] for one in answer["refuse"]]
        assert code == 1 and "I0900 ne serait peut-être plus" in str(whys), whys
    # Nor does an undated fact, that says nothing of when they lived.
    code, answer = ask(small(personnes=known, faits=[fact("x", "metier")]))
    assert "ne serait" not in str(answer)


@pytest.mark.parametrize("born", [1800, 1850, 1960])
def test_a_parent_with_a_hidden_birth_is_for_the_user(refused, data, born):
    """Whether their child would still be alive is what the birth says."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E901", "Birth", born, person="I0901", private=1)
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {
        "x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
        "f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"},
    }
    tie = [link("x", "f", "mere", "probable")]
    wrong = refused(small(personnes=known, filiations=tie))
    assert "I0900 ne serait peut-être plus présumé vivant" in wrong["personnes.x"]
    assert str(born) not in str(wrong)


@pytest.mark.parametrize("child", ["I0900", "I0902"])
def test_a_refusal_does_not_say_whose_child_it_is(refused, data, child):
    """`lire` only says of both that their family is confidential."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici"), *person("I0902")]
    lines += event("E901", "Death", 1870, person="I0901")
    other = "I0902" if child == "I0900" else "I0900"
    lines += [
        "INSERT INTO family (id, father, private) VALUES ('F900', 'I0901', 1)",
        f"INSERT INTO child (family, person) VALUES ('F900', '{child}')",  # noqa: S608
        *person("I0903", "Nour", "Loindici"),
        "INSERT INTO family (id, father, private) VALUES ('F901', 'I0903', 1)",
        f"INSERT INTO child (family, person) VALUES ('F901', '{other}')",  # noqa: S608
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {
        "x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
        "f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"},
    }
    said = small(personnes=known, faits=[fact("f", "naissance", "1800")])
    said["attentes"] = [{"genre": "question", "quoi": "?", "personne": "x"}]
    wrong = refused(said)
    assert "quelqu’un ne serait plus présumé vivant" in wrong["lot"]
    assert "personnes.x" not in wrong
    # Nor when they have a refusal of their own.
    said["faits"].append(fact("x", "deces", "2001"))
    wrong = refused(said)
    assert "quelqu’un ne serait plus présumé vivant" in wrong["lot"]
    assert "I0900 ne serait plus présumé vivant" in wrong["personnes.x"]


@pytest.mark.parametrize("parent", ["I0901", "I0902"])
@pytest.mark.parametrize("married", [False, True])
def test_a_refusal_does_not_say_that_a_couple_married(refused, data, parent, married):
    """`lire` only says that their family is confidential, theirs and their child's."""
    lines = [*person("I0900"), *person("I0901"), *person("I0902")]
    lines += event("E901", "Birth", 1890, person="I0901")
    lines += event("E902", "Birth", 1890, person="I0902")
    lines += ["INSERT INTO family (id, mother, private) VALUES ('F900', 'I0901', 1)"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0902')"]
    if married:
        lines += [
            "INSERT INTO event (id, type) VALUES ('E903', 'Marriage')",
            "INSERT INTO participant (event, family, role) VALUES"
            " ('E903', 'F900', 'Family')",
        ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {
        "x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
        "m": {"numero": parent, "nom_attendu": "Zephyrine Secretier"},
    }
    tie = [link("x", "m", "mere", "probable")]
    wrong = refused(small(personnes=known, filiations=tie))
    assert "I0900 ne serait peut-être plus présumé vivant" in wrong["personnes.x"]


@pytest.mark.parametrize("born", [1700, 1960])
def test_what_a_hidden_date_changes_further_is_not_told(ask, quick, data, born):
    """Somebody new between them: the answer is the same, and only the user is told."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E901", "Birth", born, person="I0901", private=1)
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {
        "x": {"numero": "I0900", "nom_attendu": "Zephyrine Secretier"},
        "f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"},
        "o": new(),
    }
    ties = [link("x", "o", "pere", "probable"), link("o", "f", "mere", "probable")]
    code, answer = ask(small(personnes=known, filiations=ties), "--ecrire")
    assert code == 0 and "vivant" not in str(answer), answer
    tasks = [task[5] for task in noted(data, "waiting")]
    assert any("I0900 n’est plus présumé vivant" in one for one in tasks) == (
        born == 1700
    )


@pytest.mark.parametrize("private", [0, 1])
def test_somebody_alive_with_an_old_father_stops_no_lot(written, data, private):
    """Only their own birth, which is masked, says that they are alive."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E900", "Birth", 1920, person="I0900")
    lines += event("E901", "Birth", 1860, person="I0901")
    columns = f"(id, father, private) VALUES ('F900', 'I0901', {private})"
    lines += [f"INSERT INTO family {columns}"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0900')"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {"f": {"numero": "I0901", "nom_attendu": "Aubin Loindici"}}
    written(small(personnes=known, faits=[fact("f", "residence", "1890")]))


def test_an_old_date_in_a_confidential_family_stops_no_lot(written, data):
    """1893 instead of 1993: known before the lot, that is about somebody else."""
    lines = [*person("I0900"), *person("I0901", "Aubin", "Loindici")]
    lines += event("E900", "Birth", 1893, person="I0900")
    lines += event("E901", "Birth", 1965, person="I0901")
    lines += [
        "INSERT INTO family (id, father, private) VALUES ('F900', 'I0901', 1)",
        "INSERT INTO child (family, person) VALUES ('F900', 'I0900')",
        # An old father, and a grandchild who lives.
        *person("I0902"),
        *event("E902", "Birth", 1830, person="I0902"),
        *person("I0903", "Aubin", "Loindici"),
        *person("I0904"),
        *event("E904", "Birth", 1990, person="I0904"),
        "INSERT INTO family (id, father, private) VALUES ('F901', 'I0902', 1)",
        "INSERT INTO child (family, person) VALUES ('F901', 'I0903')",
        "INSERT INTO family (id, father) VALUES ('F902', 'I0903')",
        "INSERT INTO child (family, person) VALUES ('F902', 'I0904')",
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    written(small(faits=[fact("d", "residence", "1870")]))
    assert not noted(data, "waiting")


HIDE = "UPDATE family SET private = 1 WHERE father = 'I0032'"


def test_a_lot_does_not_say_whom_a_confidential_family_ties(refused, written, data):
    """Nor the number of what two of them share, that `lire` does not show."""
    with closing(open_to_read(data)) as tree:
        ((married,),) = tree.execute(
            "SELECT event FROM participant JOIN event ON event.id = event"
            " JOIN family ON family.id = participant.family"
            " WHERE father = 'I0032' AND event.type = 'Marriage'"
        )
    lines = event("E900", "Census", 1872, person="I0032")
    lines += [
        "INSERT INTO participant (event, person, role) VALUES"
        " ('E900', 'I0033', 'Primary')",
        HIDE,
    ]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    for number in (married, "E900"):
        kind = "recensement" if number == "E900" else "mariage"
        wrong = refused(small(faits=[fact("d", kind, "1872", fait=number)]))
        # As one of somebody else.
        why = f"{number} n’est pas un fait de ce type pour cette personne"
        assert wrong == {"faits[0].fait": why}
    answer = written(small(faits=[fact("d", "recensement", "1872")]))
    assert "E900" not in json.dumps(answer)
    (row,) = noted(data, "waiting")
    assert any("E900" in str(said) for said in row)


def test_nor_that_the_user_cancelled_one_of_its_links(ask, refused, data):
    title = "Registres du moulin"

    def give(tree):
        tree.execute("INSERT INTO source (id, title) VALUES ('S900', ?)", (title,))
        tree.execute(
            "INSERT INTO citation (id, source, page) VALUES ('C900', 'S900', 'vue 1')"
        )
        tree.execute(
            "INSERT INTO citation_link (citation, child)"
            " SELECT 'C900', id FROM child WHERE person = 'I0016'"
        )

    def cancel(tree):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        tree.execute(
            "DELETE FROM citation_link WHERE child IN"
            " (SELECT id FROM child WHERE person = 'I0016')"
        )
        tree.execute("DELETE FROM child WHERE person = 'I0016'")

    with closing(open_to_read(data)) as tree:
        name = Mask(tree).who("I0016")["nom"]
    write(data, give, "import")
    write(data, cancel, "annulation")
    said = small(
        personnes={"e": {"numero": "I0016", "nom_attendu": name}},
        filiations=[link("e", "d", proof="probable")],
    )
    assert "annulé" in refused(said)["filiations[0]"]
    # In another family, that says nothing of the same parent.
    lines = ["INSERT INTO family (id, father, private) VALUES ('F900', NULL, 1)"]
    lines += ["INSERT INTO child (family, person) VALUES ('F900', 'I0016')"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    code, answer = ask(said)
    why = " ".join(one["pourquoi"] for one in answer["refuse"])
    assert code == 1 and "confidentielle" in why and "annulé" not in why


def test_two_hidden_contradictions_are_both_said(written, data):
    lines = [*person("I0910", "Aubin", "Loindici")]
    lines += event("E910", "Birth", 1850, person="I0910", private=1)
    lines += [*person("I0900"), *event("E900", "Birth", 1775, person="I0900")]
    lines += person("I0901", "Aubin", "Loindici")
    lines += event("E901", "Death", 1900, person="I0901")
    family = "(id, father, mother, private) VALUES ('F900', 'I0901', 'I0900', 1)"
    lines += [f"INSERT INTO family {family}"]
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    known = {
        name: {"numero": key, "nom_attendu": "Aubin Loindici"}
        for name, key in (("a", "I0910"), ("b", "I0901"))
    }
    facts = [fact("a", "residence", "1840"), fact("b", "naissance", "1850")]
    written(small(personnes=known, faits=facts))
    said = str([tuple(row) for row in noted(data, "waiting")])
    assert "I0910" in said and "I0900" in said


def test_a_wrong_date_does_not_accuse_the_relatives(refused):
    """Theirs are right: a search told otherwise would correct them."""
    wrong = refused(small(faits=[fact("d", "residence", "1700")]))
    assert len(wrong) == 1 and "contradictoires" not in str(wrong)


def test_all_the_lots_of_a_session_share_a_copy(written, data):
    count = len([*(data / "copies").iterdir()])
    for at, night in enumerate((NIGHT, NIGHT, "2026-12-21T02:10")):
        said = small(faits=[fact("d", "residence", f"187{at}")])
        said["actes"]["a"]["page"] = f"vue {at}"
        written(said | {"session": night})
    assert len([*(data / "copies").iterdir()]) == count + 2


@pytest.mark.parametrize("calendar", ["gregorian", "julian", "republican"])
@pytest.mark.parametrize(
    "kind", ["exact", "about", "before", "after", "from", "to", "between", "span"]
)
def test_a_date_is_read_as_it_is_shown(kind, calendar):
    years = ("0002", "0003") if calendar == "republican" else ("1763", "1764")
    for more in ("", "-02", "-02-12"):
        date = {"kind": kind, "start": years[0] + more}
        if kind in ("between", "span"):
            date["stop"] = years[1] + more
        if calendar != "gregorian":
            date["calendar"] = calendar
        for quality in ({}, {"quality": "estimated"} if kind == "exact" else {}):
            shown = dates.say(date | quality)
            assert proposal.read_date(shown) == date | quality, shown


def test_particles_short_names_nameless_people_and_place_hints(written, refused, data):
    def act(tree):
        for pid, given, prefix, surname in (
            ("I0910", "Jean", "von", "Berg"),
            ("I0911", "Jo", "", "Dupont"),
            ("I0912", "Jean", "", "Li"),
            ("I0913", "", "", ""),
        ):
            tree.execute("INSERT INTO person (id, sex) VALUES (?, 'M')", (pid,))
            if given or surname:
                tree.execute(
                    "INSERT INTO name (person, given, prefix, surname)"
                    " VALUES (?, ?, ?, ?)",
                    (pid, given, prefix, surname),
                )
            eid = f"E{pid[1:]}"
            tree.execute(
                "INSERT INTO event (id, type, date, date_min, date_max)"
                " VALUES (?, 'Death', json_object('kind', 'exact', 'start', '1880'),"
                " '1880-01-01', '1880-12-31')",
                (eid,),
            )
            tree.execute(
                "INSERT INTO participant (event, person, role)"
                " VALUES (?, ?, 'Primary')",
                (eid, pid),
            )

    write(data, act)
    people = {
        "a": {"numero": "I0910", "nom_attendu": "Jean von Berg"},
        "b": {"numero": "I0911", "nom_attendu": "Jo Dupont"},
        "c": {"numero": "I0912", "nom_attendu": "Jean Li"},
        "n": {"numero": "I0913", "nom_attendu": "sans nom"},
    }
    written(
        small(
            personnes=people,
            faits=[fact(k, "metier", description="Meunier") for k in people],
        )
    )
    wrong = refused(
        small(
            lieux={"l": {"nom": "Valbrume, France"}},
            faits=[fact("d", "metier", "1870", lieu="l")],
        )
    )
    assert "P0005 (« Valbrume" in wrong["lieux.l"]


# How long it takes


def test_the_longest_lot_does_not_hold_the_tree_for_long(refused, data):
    """The others give up after five seconds. Trying a lot does what writing does."""
    letters = "bcdlmnrstv"
    names = [f"{a}a{b}e{c}o" for a in letters for b in letters for c in letters]

    def village(tree):
        for n in range(3000):
            for line in (
                *person(f"I{5000 + n}", "Zofia", names[n % 1000].title()),
                *event(f"E{5000 + n}", "Birth", 1600 + n % 250, person=f"I{5000 + n}"),
            ):
                tree.execute(line)

    write(data, village, "import")
    # Two letters at least between them.
    apart = [names[10 * n + (n // 10 + n) % 10].title() + "ville" for n in range(99)]
    people = {f"p{n}": new("Marie", name) for n, name in enumerate(apart)}
    born = [fact(key, "naissance", "1700", preuve="prouve") for key in people]
    began = process_time()
    assert "refuse" not in submit(
        data, small(personnes=people, faits=born), write=False
    )
    assert process_time() - began < 3
    acts = {f"a{n}": small()["actes"]["a"] | {"page": f"{n}"} for n in range(11)}
    for act in acts.values():
        act["concerne"] = [*people]
    wrong = refused(small(personnes=people, actes=acts, faits=born))
    assert "1000 au plus" in wrong["lot"]


# The places without coordinates


def spots(**places):
    """A lot that only says where places are."""
    return {"session": NIGHT, "pourquoi": "où sont les lieux", "lieux": places}


MILL = {"nom": "Pontvermeil, Creuse, Limousin, France"}
MILL |= {"latitude": 46.0212345678, "longitude": 2.05}


def unplaced(capsys):
    assert main(["lieux"]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_place_of_the_tree_is_given_alone_with_where_it_is(
    ask, tree, client, data, capsys
):
    before = records(data)
    see(client)
    asked = unplaced(capsys)["lieux"]
    mill = next(one for one in asked if one["nom"] == MILL["nom"])
    said = spots(moulin=MILL | {"numero": mill["numero"], "approximatif": True})
    code, told = ask(said)
    assert code == 0 and not told["ecrit"] and records(data) == before
    copies = len([*(data / "copies").iterdir()])
    code, answer = ask(said, "--ecrire")
    assert code == 0 and answer == told | {"ecrit": True}
    (one,) = answer["ecritures"]
    assert one["table"] == "place" and one["numero"] == mill["numero"]
    assert one["apres"]["approximate"] == 1
    assert check_gedcom(data) == ({}, True)
    left = unplaced(capsys)
    assert left["lieux"] == [one for one in asked if one != mill]
    assert left["trouves"] == len(asked) - 1
    # Another lot of the session shares its copy.
    other = left["lieux"][0]
    there = {"nom": other["nom"], "latitude": 52.8, "longitude": -9}
    assert ask(spots(l=there), "--ecrire")[0] == 0
    assert len([*(data / "copies").iterdir()]) == copies + 1

    first, second = sorted(read(client)["lines"], key=lambda one: one["id"])
    assert (first["what"], first["label"]) == ("place", MILL["nom"])
    said = {"what": "coordinates", "before": ""}
    vague = "46.021235, 2.05 (endroit approximatif)"
    assert first["changes"] == [said | {"after": vague}]
    assert second["changes"] == [said | {"after": "52.8, -9"}]


def test_coordinates_that_were_cancelled_do_not_come_back(
    client, written, refused, data, capsys
):
    before, asked = records(data), unplaced(capsys)
    written(spots(l=MILL))
    (line,) = read(client)["lines"]
    assert line["cancelled"] is None
    digest = read(client, "/undo", what=line["id"])["digest"]
    query = {"what": line["id"], "digest": digest}
    client.post("/api/news/undo", params=query).raise_for_status()
    assert differences(before, records(data)) == {}
    (line,) = read(client)["lines"]
    assert line["cancelled"]
    again = unplaced(capsys)
    (mill,) = [one for one in again["lieux"] if one["nom"] == MILL["nom"]]
    (no,) = mill.pop("annulees")
    assert again == asked and no["longitude"] == 2.05
    wrong = refused(spots(l=MILL) | {"pourquoi": "encore"})
    assert "a annulé ces coordonnées" in wrong["lieux.l"]
    written(spots(l=MILL | {"latitude": 46.03}))


def test_alone_only_what_places_something_is_of_use(written, refused):
    useless = "ne sert à rien dans ce lot"
    new_one = {"nom": "Le Puy-Vermeil, Creuse, France", "latitude": 46, "longitude": 2}
    known = {"nom": "Valbrume, Haute-Vienne, Limousin, France"}
    there = {"latitude": 45.71, "longitude": 1.38}
    without = {"nom": MILL["nom"]}
    for one in (new_one, known, known | there, without):
        assert refused(spots(l=one)) == {"lieux.l": useless}
    # Two names for a place that is not there yet place nothing either.
    twice = spots(l={"nom": new_one["nom"]}, m=new_one)
    assert refused(twice) == {"lieux.l": useless, "lieux.m": useless}
    assert (
        "autres coordonnées"
        in refused(spots(l=known | there | {"latitude": 45}))["lieux.l"]
    )
    assert (
        "entre -90 et 90"
        in refused(spots(l=MILL | {"latitude": 91}))["lieux.l.latitude"]
    )
    assert "vont ensemble" in refused(spots(l=without | {"latitude": 46}))["lieux.l"]
    written(spots(l=MILL))
    assert "autres coordonnées" in refused(spots(l=MILL | {"latitude": 45}))["lieux.l"]


def test_placing_an_approximate_place_keeps_it_approximate(written, data, capsys):
    mill = next(one for one in unplaced(capsys)["lieux"] if one["nom"] == MILL["nom"])
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE place SET approximate = 1 WHERE id = ?", (mill["numero"],)
        ),
        "import",
    )
    written(spots(l=MILL))
    assert records(data)["place"][mill["numero"]]["approximate"] == 1


THERE_IS = "INSERT INTO event (id, type, place) VALUES ('E900', 'Residence', 'P900')"


@pytest.mark.parametrize(
    "hides",
    [
        [*LIVES],
        ["UPDATE event SET place = 'P900' WHERE id = 'E0061'"]
        + ["UPDATE place SET private = 1 WHERE id = 'P900'"],
        ["UPDATE event SET place = 'P900', private = 1 WHERE id = 'E0061'"],
        # Of nobody: it can be the town around the house of somebody confidential.
        [],
        [THERE_IS],
        # Of children whose parents nobody knows, and one of them is confidential.
        [HIDES.format("I0001"), THERE_IS, "INSERT INTO family (id) VALUES ('F900')"]
        + ["INSERT INTO child (family, person) VALUES ('F900', 'I0001')"]
        + ["INSERT INTO participant (event, family) VALUES ('E900', 'F900')"],
        # Somebody else was there, but it has the name of who is confidential.
        [HIDES.format("I0001")]
        + ["UPDATE event SET place = 'P900' WHERE id = 'E0061'"]
        + ["UPDATE name SET given = 'Lilas', surname = 'Villa' WHERE person = 'I0001'"],
    ],
    ids=[
        "confidential",
        "private place",
        "private event",
        "no event",
        "of nobody",
        "children",
        "name",
    ],
)
def test_a_hidden_place_is_as_if_it_were_not_there(
    ready, ask, quick, data, capsys, hides
):
    """Neither the list nor what is refused is another when it is there."""
    said = {"nom": "Villa des Lilas, Creuse, France", "latitude": 46, "longitude": 2}
    alike = said | {"nom": "Villa des Lilas, Allier, France"}
    answers = []
    for label in ("Villa des Lilas", "Autre part"):
        shutil.rmtree(data)
        shutil.copytree(ready, data)
        all_ = [PLACE.format(label), *hides]
        # In both, but for its name: the same facts are elsewhere than they were.
        if label == "Autre part":
            all_.append("UPDATE place SET private = 1 WHERE id = 'P900'")
        write(data, lambda tree, all_=all_: [*map(tree.execute, all_)], "import")
        listed = unplaced(capsys)
        assert "P900" not in json.dumps(listed) and listed["lieux"]
        numbered = spots(l=said | {"numero": "P900"})
        absent = json.dumps(ask(spots(l=said | {"numero": "P999"})))
        answers.append(
            [
                listed,
                ask(spots(l=said)),
                ask(spots(l=said), "--ecrire"),
                ask(spots(l=alike)),
                ask(numbered),
            ]
        )
        assert json.dumps(answers[-1][-1]) == absent.replace("P999", "P900")
        assert not noted(data, "waiting")
    assert answers[0] == answers[1]
    (why,) = answers[0][1][1]["refuse"]
    assert why == {"ou": "lieux.l", "pourquoi": "ne sert à rien dans ce lot"}
