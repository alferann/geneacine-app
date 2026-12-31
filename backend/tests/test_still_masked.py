"""What the user takes off or corrects stays as masked for a search as it was before."""

import json
from contextlib import closing

import pytest
from test_editing import (
    add,
    change,
    done,
    preview,
    read_form,
    refused,
    remove,
    rename,
    take_back,
)
from test_editing import no_copy as no_copy
from test_linking import remove as remove_parent
from test_linking import remove_couple
from test_living import Family
from test_news import write

from geneacine.cli import main
from geneacine.reading import MASKED
from geneacine.tree import open_to_read
from geneacine.undo import refusals

NAMES = {"Paul": "Aubin", "Luc": "Aubin", "Marie": "Valombre", "Zoé": "Tisserel"}
ADDRESS = "3 rue du Four"


@pytest.fixture
def four(client, data):
    """Paul, his wife Marie and their son Luc are dead. Zoé, of 1980, is not."""

    def draw(tree):
        family = Family(tree)
        for given, surname in NAMES.items():
            family.person(given, Birth="1980" if given == "Zoé" else "1850")
            query = "INSERT INTO name (person, given, surname) VALUES (?, ?, ?)"
            tree.execute(query, (given, given, surname))
        family.couple("Paul", None, "Luc")
        family.event("Residence", "1949", person="Paul", proof="prouve")
        tree.execute("INSERT INTO place (id, label) VALUES ('P1', ?)", (ADDRESS,))
        tree.execute("UPDATE event SET place = 'P1' WHERE type = 'Residence'")

    write(data, draw, "import")
    return client


@pytest.fixture
def ask(capsys):
    def run(*words):
        assert main([*words]) == 0
        return capsys.readouterr().out

    return run


def conceal(tree):
    tree.execute("UPDATE person SET private = 1 WHERE id = 'Zoé'")


def lived_there(client, person="Paul"):
    events = read_form(client, person)["events"]
    return next(one["id"] for one in events if one["type"] == "Residence")


def test_what_was_not_masked_is_told_as_cancelled(four, ask):
    done(remove(four, lived_there(four), "Paul"))
    (said,) = json.loads(ask("journal"))["annulations"]
    assert said["personne"]["numero"] == "Paul" and ADDRESS in said["valeur"]


@pytest.mark.parametrize("why", ["private", "person", "couple"])
def test_an_event_that_was_masked(four, data, ask, why):
    event = lived_there(four)

    def mask(tree):
        if why == "private":
            tree.execute("UPDATE event SET private = 1 WHERE id = ?", (event,))
            return
        owner = "person" if why == "person" else "family"
        key = "Zoé"
        conceal(tree)
        if why == "couple":
            key = "F9"
            tree.execute(
                "INSERT INTO family (id, father, mother, private)"
                " VALUES ('F9', 'Paul', 'Marie', 1)"
            )
        query = f"INSERT INTO participant (event, {owner}) VALUES (?, ?)"  # noqa: S608
        tree.execute(query, (event, key))

    write(data, mask)
    assert ADDRESS not in ask("lire", "Paul")
    done(remove(four, event, "Paul"))
    assert json.loads(ask("journal"))["annulations"] == []
    assert ADDRESS not in ask("journal") + ask("lire", "Paul")


def test_a_confidential_filiation(four, data, ask):
    write(data, lambda tree: tree.execute("UPDATE family SET private = 1"))
    (home,) = (one["id"] for one in read_form(four, "Paul")["couples"])
    done(remove_parent(four, "Luc", "father"))
    done(remove_couple(four, "Paul", home))
    assert read_form(four, "Paul")["couples"] == []
    assert json.loads(ask("journal"))["annulations"] == []
    for one in ("Paul", "Luc"):
        assert json.loads(ask("lire", one))["famille"] == {"confidentiel": True}


def note(data, text, person="Paul"):
    def write_it(tree):
        conceal(tree)
        tree.execute("INSERT INTO note (id, text) VALUES ('N1', ?)", (text,))
        query = "INSERT INTO note_link (note, person) VALUES ('N1', ?)"
        tree.execute(query, (person,))

    write(data, write_it)


def test_the_name_that_somebody_confidential_had_before(four, data, ask):
    note(data, f"Chez Zoé Tisserel, {ADDRESS} bis")
    assert "Tisserel" not in ask("lire", "Paul")
    done(rename(four, "Zoé", given="Zélie", surname="Brisevent"))
    said = ask("lire", "Paul")
    assert "Tisserel" not in said and MASKED in said


def test_the_name_of_a_partner_who_was_taken_off(four, data, ask):
    query = "INSERT INTO family (id, father, mother) VALUES ('F9', 'Luc', 'Zoé')"
    write(data, lambda tree: tree.execute(query))
    note(data, "Vu Zoé Aubin au bal")
    assert "au bal" not in ask("lire", "Paul")
    done(remove_couple(four, "Zoé", "F9"))
    assert "au bal" not in ask("lire", "Paul")


@pytest.mark.parametrize("tie", ["partner", "child"])
def test_the_first_name_alone_of_who_was_taken_off(four, data, ask, tie):
    def join(tree):
        mother = "Zoé" if tie == "partner" else "Marie"
        query = "INSERT INTO family (id, father, mother) VALUES ('F9', 'Luc', ?)"
        tree.execute(query, (mother,))
        if tie == "child":
            tree.execute("INSERT INTO child (family, person) VALUES ('F9', 'Zoé')")

    write(data, join)
    note(data, "Zoé habite au bourg", "Luc")
    assert "bourg" not in ask("lire", "Luc")
    if tie == "partner":
        done(remove_couple(four, "Zoé", "F9"))
    else:
        done(remove_parent(four, "Zoé", "father"))
        done(remove_parent(four, "Zoé", "mother"))
    assert "bourg" not in ask("lire", "Luc")


def test_no_to_a_wedding_whose_couple_is_gone(four, data):
    query = "INSERT INTO family (id, father, mother) VALUES ('F9', 'Paul', 'Marie')"
    write(data, lambda tree: tree.execute(query))
    wedding = {"type": "Marriage", "date": "1875", "place": "Le Hameau"}
    event = done(add(four, "Paul", family="F9", **wedding))["event"]
    done(remove(four, event, "Paul"))

    def refused_to():
        with closing(open_to_read(data)) as tree:
            return [one.fact.person.id for one in refusals(tree)]

    before = refused_to()
    assert before
    done(remove_couple(four, "Paul", "F9"))
    assert refused_to() == before


def test_cancelling_a_search_names_who_would_pass_for_dead(four, data):
    def correct(tree):
        tree.execute(
            "UPDATE event SET date_min = '1970-01-01', date_max = '1970-12-31',"
            """ date = '{"kind": "exact", "start": "1970"}'"""
            " WHERE type = 'Birth' AND id IN"
            " (SELECT event FROM participant WHERE person = 'Marie')"
        )

    write(data, correct, "recherche")
    news = four.get("/api/news").json()
    (line,) = (one for one in news["lines"] if one["person"]["id"] == "Marie")
    assert preview(four, line["id"])["stops"] == []
    (dead,) = refused(take_back(four, line["id"]), 409, "vivantes")["dead"]
    assert dead["id"] == "Marie"
    assert take_back(four, line["id"], confirmed=["Marie"]).status_code == 204


def test_the_form_says_that_a_record_could_leave(four, data):
    birth = read_form(four, "Zoé")["events"][0]
    assert not birth["holds"]

    def cite(tree):
        for query in (
            "INSERT INTO family (id, father, mother) VALUES ('F8', 'Paul', 'Marie')",
            "INSERT INTO child (family, person) VALUES ('F8', 'Zoé')",
            "INSERT INTO event (id, type) VALUES ('E99', 'Marriage')",
            "INSERT INTO participant (event, family) VALUES ('E99', 'F8')",
        ):
            tree.execute(query)
        tree.execute("INSERT INTO source (id, title) VALUES ('S1', 'x')")
        tree.execute("INSERT INTO citation (id, source) VALUES ('C1', 'S1')")
        for owner, key in (
            ("event", birth["id"]),
            ("event", lived_there(four)),
            ("event", "E99"),
            ("family", "F9"),
        ):
            query = f"INSERT INTO citation_link (citation, {owner}) VALUES ('C1', ?)"  # noqa: S608
            if owner == "family":
                tree.execute("INSERT INTO family (id, mother) VALUES ('F9', 'Zoé')")
            tree.execute(query, (key,))

    write(data, cite)
    # She may be alive, and her records are read all the same: only a mark keeps them.
    assert not any(one["holds"] for one in read_form(four, "Zoé")["events"])
    write(data, conceal)
    assert read_form(four, "Zoé")["events"][0]["holds"]
    # Nobody confidential lived them, but the wedding is the one of the parents of Zoé.
    assert {
        one["type"] for one in read_form(four, "Paul")["events"] if one["holds"]
    } == {"Marriage"}
    said = done(remove_couple(four, "Zoé", "F9", preview=True))
    assert "confidentielle" in said["told"][0]


def test_what_was_added_by_hand_is_not_a_secret(four, ask):
    event = done(add(four, "Paul", type="Residence", date="1930", place="Le Hameau"))
    done(change(four, event["event"], "Paul", date="1931"))
    assert "Le Hameau" in ask("lire", "Paul")
