"""Fathers, mothers, couples and children, corrected by hand: each link on its own."""

import shutil
from contextlib import closing

import pytest
from test_editing import batches, done, preview, read_form, refused, row, take_back
from test_editing import remove as remove_event
from test_living import Family
from test_news import records, write

from geneacine.importing import check_gedcom
from geneacine.records import differences
from geneacine.tree import open_to_read
from geneacine.undo import Who, parent_of, refusal

NAMES = "Paul Marie Anne Luc Jean Hugo Rose Zoé"
BORN = {"Paul": "1890", "Marie": "1895", "Anne": "1921", "Luc": "1923", "Jean": "1925"}
BORN |= {"Hugo": "1889", "Rose": "1897"}
WOMEN = {"Marie", "Anne", "Rose"}


def draw(tree):
    """Paul and Marie, married, and their three children. The link of Luc has a record
    and a note, and each parent has a label. Hugo and Rose are apart."""
    family = Family(tree)
    for one in NAMES.split():
        family.person(one, **({"Birth": BORN[one]} if one in BORN else {}))
        sex = "U" if one == "Zoé" else "F" if one in WOMEN else "M"
        tree.execute("UPDATE person SET sex = ? WHERE id = ?", (sex, one))
        tree.execute("INSERT INTO name (person, given) VALUES (?, ?)", (one, one))
    home = family.couple("Paul", "Marie", "Anne", "Luc", "Jean")
    tree.execute("PRAGMA defer_foreign_keys = ON")
    tree.execute("UPDATE family SET id = 'F0' WHERE id = ?", (home,))
    tree.execute("UPDATE child SET family = 'F0'")
    tree.execute("UPDATE child SET position = id")
    family.event("Marriage", "1920", role="Family", family="F0")
    tree.execute(
        "UPDATE child SET father_proof = 'prouve', mother_proof = 'probable'"
        " WHERE person = 'Luc'"
    )
    cite(tree, "Luc", "Naissances", "acte 12")
    tree.execute("INSERT INTO note (id, text) VALUES ('N0', 'Lu deux fois.')")
    tree.execute("INSERT INTO note_link (note, child) VALUES ('N0', ?)", link(tree))


def link(tree, child="Luc"):
    query = "SELECT id FROM child WHERE person = ? ORDER BY id DESC"
    return tuple(tree.execute(query, (child,)).fetchone())


def cite(tree, child, title, page):
    (count,) = tree.execute("SELECT count(*) FROM source").fetchone()
    source, citation = f"S{count}", f"C{count}"
    tree.execute("INSERT INTO source (id, title) VALUES (?, ?)", (source, title))
    query = "INSERT INTO citation (id, source, page) VALUES (?, ?, ?)"
    tree.execute(query, (citation, source, page))
    query = "INSERT INTO citation_link (citation, child) VALUES (?, ?)"
    tree.execute(query, (citation, *link(tree, child)))


@pytest.fixture(autouse=True)
def no_copy(request, monkeypatch):
    """The GEDCOM written after each batch is tried once, and takes longest."""
    if "with_gedcom" not in request.fixturenames:
        monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)


@pytest.fixture
def with_gedcom():
    pass


@pytest.fixture
def trio(client, data):
    write(data, draw)
    return client


@pytest.fixture
def demo(client, data, ready):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return client


def somebody(who):
    """Of the tree by their number, or new when it is a dict."""
    return who if isinstance(who, dict) else {"id": who}


def send(client, what, person, who, *, preview=False, **said):
    asked = {"person": person, "version": read_form(client, person)["links"]}
    asked |= {"who": somebody(who)} | said
    return client.post(f"/api/edit/{what}", params={"preview": preview}, json=asked)


def parent(client, child, role, who, **said):
    return send(client, "parent", child, who, role=role, **said)


def replace(client, child, role, who, **said):
    return parent(client, child, role, who, link=above(client, child, role)[0], **said)


def remove(client, child, role, person=None, **said):
    person = person or child
    asked = {"link": above(client, child, role)[0], "role": role, "person": person}
    asked["version"] = read_form(client, person)["links"]
    return client.delete("/api/edit/parent", params=asked | said)


def remove_couple(client, person, family, **said):
    asked = {"id": family, "person": person}
    asked["version"] = read_form(client, person)["links"]
    return client.delete("/api/edit/couple", params=asked | said)


def above(client, child, role):
    """The link, the parent and the label, for this role: a lead comes last."""
    found = [one for one in read_form(client, child)["parents"] if one["role"] == role]
    one = min(found, key=lambda one: one["proof"] == "candidat")
    return one["link"], one["person"]["id"], one["proof"]


def parents(client, child):
    found = read_form(client, child)["parents"]
    return {one["role"]: (one["person"]["id"], one["proof"]) for one in found}


def told(answer):
    found = done(answer)
    assert found.keys() == {"told", "doubts", "dead"}
    return found


# The true links


def test_the_form_shows_every_link(trio):
    form = read_form(trio, "Luc")
    father, mother = form["parents"]
    assert (father["person"]["given"], father["role"]) == ("Paul", "father")
    assert (father["proof"], mother["proof"]) == ("prouve", "probable")
    assert father["cited"] and father["relation"] == "Birth"
    (couple,) = read_form(trio, "Marie")["couples"]
    assert couple["id"] == "F0" and couple["partner"]["id"] == "Paul"
    assert [one["person"]["id"] for one in couple["children"]] == [
        "Anne",
        "Luc",
        "Jean",
    ]
    # From her side: the label of the mother.
    assert couple["children"][1]["proof"] == "probable"
    assert not couple["removable"]


def test_a_lead_and_an_adoption_are_said_as_such(demo):
    weaver = read_form(demo, "I0014")["parents"]
    assert ("I0288", "candidat") in [(p["person"]["id"], p["proof"]) for p in weaver]
    adopted = read_form(demo, "I0281")["parents"]
    assert [one["relation"] for one in adopted] == ["Adopted", "Adopted"]


# A parent


def test_replacing_a_father_leaves_the_others_as_they_were(trio, data):
    before = records(data)
    answer = done(replace(trio, "Luc", "father", "Hugo"))
    assert answer["person"] == "Hugo"
    after = records(data)
    # The brother, the sister, the couple and their wedding.
    old = dict(before["family"]["F0"])
    old["child"] = [one for one in old["child"] if one["person"] != "Luc"]
    assert after["family"]["F0"] == old
    assert parents(trio, "Anne") == parents(trio, "Jean")
    assert parents(trio, "Anne")["father"] == ("Paul", "sans_source")
    # The mother keeps her label, and the link its record and its note.
    assert parents(trio, "Luc") == {
        "father": ("Hugo", "sans_source"),
        "mother": ("Marie", "probable"),
    }
    (new,) = after["family"].keys() - before["family"].keys()
    (child,) = after["family"][new]["child"]
    assert len(child["citation_link"]) == len(child["note_link"]) == 1
    # A brother joins the family of the same couple, not another one.
    done(replace(trio, "Jean", "father", "Hugo", proof="connu"))
    assert parents(trio, "Jean")["father"] == ("Hugo", "connu")
    now = row(data, "family", new)["child"]
    assert [one["person"] for one in now] == ["Luc", "Jean"]


def test_a_new_father_with_only_a_name(trio, data):
    undo = done(parent(trio, "Paul", "father", {"surname": " Le  Goff ", "sex": "M"}))
    new = row(data, "person", undo["person"])
    assert new["sex"] == "M" and new["name"][0]["surname"] == "Le Goff"
    assert parents(trio, "Paul") == {"father": (undo["person"], "sans_source")}
    # The mother comes beside him, in the same family.
    known = records(data)["family"].keys()
    mother = {"given": "Odile", "sex": "F"}
    mother = done(parent(trio, "Paul", "mother", mother, proof="connu"))["person"]
    assert parents(trio, "Paul") == {
        "father": (undo["person"], "sans_source"),
        "mother": (mother, "connu"),
    }
    assert records(data)["family"].keys() == known


def test_i_know_it_is_only_said_of_one_parent(trio):
    done(replace(trio, "Luc", "mother", "Marie", proof="connu"))
    assert parents(trio, "Luc") == {
        "father": ("Paul", "prouve"),
        "mother": ("Marie", "connu"),
    }


def test_proved_needs_a_record_that_is_already_there(trio):
    refused(replace(trio, "Jean", "father", "Paul", proof="prouve"), 422, "acte")
    refused(replace(trio, "Jean", "father", "Hugo", proof="prouve"), 422, "acte")
    refused(parent(trio, "Paul", "father", "Zoé", proof="prouve"), 422, "acte")
    assert replace(trio, "Luc", "father", "Hugo", proof="candidat").status_code == 422
    # "The record does say so."
    done(replace(trio, "Luc", "father", "Hugo", proof="prouve"))
    assert parents(trio, "Luc")["father"] == ("Hugo", "prouve")


def test_taking_a_parent_off_keeps_the_other_one(trio, data):
    done(remove(trio, "Luc", "father"))
    assert parents(trio, "Luc") == {"mother": ("Marie", "probable")}
    (child,) = row(data, "family", read_family(trio, "Marie", "Luc"))["child"]
    assert len(child["citation_link"]) == len(child["note_link"]) == 1
    # From the form of the mother: nothing is left of the link, but its record stays.
    done(remove(trio, "Luc", "mother", person="Marie"))
    assert parents(trio, "Luc") == {}
    now = records(data)
    assert now["family"].keys() == {"F0"} and now["citation"].keys() == {"C0"}
    asked = {"link": above(trio, "Jean", "father")[0], "role": "father"}
    asked |= {"person": "Rose", "version": read_form(trio, "Rose")["links"]}
    refused(trio.delete("/api/edit/parent", params=asked), 404, "plus dans l’arbre")


def read_family(client, person, child):
    return next(
        one["id"]
        for one in read_form(client, person)["couples"]
        if child in [link["person"]["id"] for link in one["children"]]
    )


def test_a_couple_that_nothing_holds_any_more_goes(trio, data):
    done(add_child(trio, "Hugo", "Zoé"))
    done(parent(trio, "Zoé", "mother", "Rose"))
    said = told(replace(trio, "Zoé", "father", "Paul", preview=True))["told"]
    assert said == ["Hugo et Rose ne sont plus indiqués comme un couple."]
    done(replace(trio, "Zoé", "father", "Paul"))
    assert not read_form(trio, "Hugo")["couples"]
    # One that is said to be married stays.
    query = "UPDATE family SET type = 'Married' WHERE father = 'Paul' AND id <> 'F0'"
    write(data, lambda tree: tree.execute(query))
    done(replace(trio, "Zoé", "father", "Hugo"))
    assert len(read_form(trio, "Paul")["couples"]) == 2


def test_an_adoption_is_not_lost(trio, data):
    query = "UPDATE child SET father_relation = 'Adopted', mother_relation = 'Adopted'"
    write(data, lambda tree: tree.execute(f"{query} WHERE person = 'Luc'"))
    # A father by birth beside those who adopted him.
    done(parent(trio, "Luc", "father", "Hugo"))
    done(parent(trio, "Luc", "mother", "Rose"))
    links = read_form(trio, "Luc")["parents"]
    said = {(one["person"]["id"], one["relation"]) for one in links}
    assert said == {
        *(("Paul", "Adopted"), ("Marie", "Adopted")),
        *(("Hugo", "Birth"), ("Rose", "Birth")),
    }
    assert read_form(trio, "Hugo")["couples"][0]["partner"]["id"] == "Rose"
    # The one who replaces an adoptive mother is one too.
    write(data, lambda tree: tree.execute(f"{query} WHERE person = 'Anne'"))
    done(replace(trio, "Anne", "mother", "Rose"))
    assert [one["relation"] for one in read_form(trio, "Anne")["parents"]] == [
        "Adopted",
        "Adopted",
    ]


def test_a_confidential_family_stays_so(trio, data):
    query = "UPDATE family SET private = 1 WHERE id = 'F0'"
    write(data, lambda tree: tree.execute(query))
    done(send(trio, "couple", "Hugo", "Marie"))
    done(replace(trio, "Luc", "father", "Hugo"))
    assert row(data, "family", read_family(trio, "Hugo", "Luc"))["private"]
    done(remove(trio, "Luc", "father"))
    assert row(data, "family", read_family(trio, "Marie", "Luc"))["private"]


def test_orphans_stay_brothers(demo, data):
    # Nobody knows their parents: the family only says that they are of the same ones.
    done(parent(demo, "I0284", "father", "I0288"))
    panel = demo.get("/api/person", params={"id": "I0284"}).json()["family"]
    assert "I0285" in [one["id"] for one in panel["siblings"]]
    assert [one["id"] for one in panel["parents"]] == ["I0288"]


def test_a_lead_becomes_the_link_itself(trio, data):
    def lead(tree):
        tree.execute("INSERT INTO family (id, father) VALUES ('F9', 'Hugo')")
        tree.execute(
            "INSERT INTO child (family, person, father_proof)"
            " VALUES ('F9', 'Zoé', 'candidat')"
        )
        cite(tree, "Zoé", "Recensements", "page 3")
        tree.execute("INSERT INTO family (id, mother) VALUES ('F8', 'Rose')")
        tree.execute("INSERT INTO child (family, person) VALUES ('F8', 'Zoé')")

    write(data, lead)
    refused(replace(trio, "Zoé", "father", "Paul"), 422, "piste")
    before = records(data)
    undo = done(parent(trio, "Zoé", "father", "Hugo", proof="prouve"))["undo"]
    assert parents(trio, "Zoé") == {
        "father": ("Hugo", "prouve"),
        "mother": ("Rose", "sans_source"),
    }
    (child,) = row(data, "family", "F8")["child"]
    assert len(child["citation_link"]) == 1 and "F9" not in records(data)["family"]
    assert take_back(trio, undo).status_code == 204
    assert records(data) == before


def test_a_lead_in_the_very_family_of_the_couple(trio, data):
    def lead(tree):
        tree.execute(
            "INSERT INTO family (id, father, mother) VALUES ('F9', ?, ?)", both
        )
        tree.execute(
            "INSERT INTO child (family, person, father_proof, mother_proof)"
            " VALUES ('F9', 'Luc', 'candidat', 'candidat')"
        )

    both = ("Hugo", "Marie")
    write(data, lead)
    before = records(data)
    undo = done(replace(trio, "Luc", "father", "Hugo"))["undo"]
    after = records(data)
    assert [one["father_proof"] for one in after["family"]["F9"]["child"]] == [
        "sans_source"
    ]
    # Back, and there again: only one row at a time for this child in this family.
    assert take_back(trio, undo).status_code == 204
    assert records(data) == before
    (mine,) = trio.get("/api/news").json()["yours"]
    assert take_back(trio, mine["cancelled"]["id"]).status_code == 204
    assert records(data) == after


# What cannot be


def test_what_is_impossible_is_refused(trio, data):
    before, count = records(data), batches(data)
    refused(parent(trio, "Luc", "father", "Hugo"), 409, "Luc a déjà un père, Paul")
    refused(replace(trio, "Luc", "father", "Marie"), 422, "sexe de Marie")
    refused(parent(trio, "Paul", "father", "Paul"), 422, "propre ancêtre", "Paul")
    refused(parent(trio, "Paul", "father", "Luc"), 422, "propre ancêtre", "Luc")
    refused(parent(trio, "Rose", "mother", "Anne"), 422, "Anne naîtrait après Rose")
    refused(parent(trio, "Paul", "father", "I9999"), 404, "pas dans l’arbre")
    refused(parent(trio, "Paul", "father", {"sex": "M"}), 422, "prénom ou un nom")
    refused(parent(trio, "Paul", "father", {"given": "a" * 101}), 422, "Prénoms")
    assert parent(trio, "Paul", "uncle", "Hugo").status_code == 422
    assert records(data) == before and batches(data) == count


def test_nobody_is_both_parents(trio, data):
    done(parent(trio, "Paul", "father", "Zoé", confirmed=["Zoé"]))
    refused(parent(trio, "Paul", "mother", "Zoé"), 422, "à la fois le père et la mère")
    refused(parent(trio, "Paul", "father", "Zoé"), 409, "déjà parmi les parents")


def test_a_parent_who_was_dead(trio):
    asked = {"person": "Hugo", "type": "Death", "date": "1910"}
    asked |= {"place": "", "description": ""}
    done(trio.post("/api/edit/event", json=asked))
    why = "Hugo serait mort avant la naissance de Luc"
    refused(replace(trio, "Luc", "father", "Hugo"), 422, why)


# What is only surprising, and what changes elsewhere


def test_what_changes_elsewhere_is_told_and_nothing_is_written(trio, data):
    before, count = records(data), batches(data)
    found = told(replace(trio, "Luc", "father", "Hugo", preview=True))
    assert found["told"] == [
        "Les deux frères et sœurs de Luc gardent leur père.",
        "Paul et Marie restent un couple.",
    ]
    assert found["doubts"] == found["dead"] == []
    found = told(remove(trio, "Luc", "father", preview=True))
    assert found["told"][1] == "Luc garde Marie pour mère."
    new = {"given": "Aubin", "sex": "M"}
    found = told(parent(trio, "Paul", "father", new, preview=True))
    assert found == {"told": [], "doubts": [], "dead": []}
    assert records(data) == before and batches(data) == count
    done(replace(trio, "Jean", "father", "Hugo"))
    found = told(replace(trio, "Luc", "father", "Hugo", preview=True))["told"]
    assert found[0] == "Anne garde son père."
    done(replace(trio, "Luc", "father", "Hugo"))
    found = told(replace(trio, "Anne", "father", "Hugo", preview=True))["told"]
    assert "Anne rejoint les deux enfants de Hugo et Marie." in found
    # Only the label changes.
    found = told(replace(trio, "Luc", "mother", "Marie", preview=True))
    assert found["told"] == []


def test_the_brothers_do_not_get_the_father_that_is_added(trio, data):
    def orphans(tree):
        tree.execute("INSERT INTO family (id, mother) VALUES ('F9', 'Marie')")
        rows = [("F9", "Zoé"), ("F9", "Rose")]
        tree.executemany("INSERT INTO child (family, person) VALUES (?, ?)", rows)
        tree.execute("DELETE FROM participant WHERE person = 'Rose'")

    write(data, orphans)
    found = told(parent(trio, "Zoé", "father", "Paul", preview=True))["told"]
    assert found == [
        "Rose n’a pas ce père : ajoutez-le aussi sur sa fiche.",
        "Zoé rejoint les trois enfants de Paul et Marie.",
    ]
    done(parent(trio, "Zoé", "father", "Paul"))
    assert parents(trio, "Rose") == {"mother": ("Marie", "sans_source")}


def test_what_is_surprising_is_told_and_can_be_saved(trio):
    young = {"person": "Zoé", "type": "Birth", "date": "1900"}
    young |= {"place": "", "description": "", "confirmed": ["Zoé"]}
    done(trio.post("/api/edit/event", json=young))
    found = told(parent(trio, "Zoé", "father", "Paul", preview=True))
    assert found["doubts"] == ["Paul aurait moins de 12 ans à la naissance de Zoé."]
    done(parent(trio, "Zoé", "father", "Paul"))


def test_dates_that_contradict_each_other_through_somebody_are_told(trio):
    done(add_child(trio, "Zoé", "Rose", confirmed=["Zoé"]))
    # Seven years between the grandfather and his granddaughter.
    found = told(parent(trio, "Zoé", "father", "Paul", preview=True))
    (doubt,) = found["doubts"]
    assert doubt.startswith("Les dates de ") and "se contredisent" in doubt


# Nobody passes for dead without a word


def test_who_would_pass_for_dead_is_named_first(trio, data):
    before = records(data)
    found = told(parent(trio, "Rose", "mother", "Zoé", preview=True))
    assert [one["id"] for one in found["dead"]] == ["Zoé"]
    answer = refused(parent(trio, "Rose", "mother", "Zoé"), 409, "vivantes")
    assert [one["id"] for one in answer["dead"]] == ["Zoé"]
    assert records(data) == before
    done(parent(trio, "Rose", "mother", "Zoé", confirmed=["Zoé"]))
    # Alive again without a word.
    done(remove(trio, "Rose", "mother"))


# A couple and a child


def add_child(client, person, who, **said):
    return send(client, "child", person, who, **said)


def test_a_couple_is_said_once(trio, data):
    before = records(data)
    found = told(send(trio, "couple", "Rose", "Paul", preview=True))["told"]
    assert found == ["Les enfants déjà dans l’arbre gardent leurs parents."]
    done(send(trio, "couple", "Rose", "Paul"))
    (couple,) = read_form(trio, "Rose")["couples"]
    new = row(data, "family", couple["id"])
    assert (new["father"], new["mother"]) == ("Paul", "Rose")
    assert records(data)["family"]["F0"] == before["family"]["F0"]
    refused(send(trio, "couple", "Paul", "Rose"), 409, "déjà un couple")
    refused(send(trio, "couple", "Paul", "Paul"), 422, "elle-même")
    # Two women, and the child of both.
    pair = done(send(trio, "couple", "Rose", {"given": "Odile", "sex": "F"}))["undo"]
    second = read_form(trio, "Rose")["couples"][1]["id"]
    child = done(add_child(trio, "Rose", {"given": "Lise"}, family=second))
    assert len(parents(trio, child["person"])) == 2
    take_back(trio, child["undo"]).raise_for_status()
    take_back(trio, pair).raise_for_status()
    # It goes while nothing holds it.
    assert couple["removable"]
    refused(remove_couple(trio, "Hugo", couple["id"]), 404, "plus sur cette fiche")
    refused(remove_couple(trio, "Paul", "F0"), 409, "retirez d’abord")
    done(remove_couple(trio, "Rose", couple["id"]))
    assert records(data) == before


def test_a_child_of_a_couple_and_of_somebody_alone(trio, data):
    new = {"given": "Lise", "sex": "F"}
    found = done(add_child(trio, "Marie", new, family="F0", known=["Marie"]))
    assert parents(trio, found["person"]) == {
        "father": ("Paul", "sans_source"),
        "mother": ("Marie", "connu"),
    }
    assert row(data, "family", "F0")["child"][-1]["person"] == found["person"]
    # Of her alone, then of both: the label that was there stays.
    done(add_child(trio, "Marie", "Zoé", known=["Marie"]))
    assert parents(trio, "Zoé") == {"mother": ("Marie", "connu")}
    done(add_child(trio, "Paul", "Zoé", family="F0"))
    assert parents(trio, "Zoé") == {
        "father": ("Paul", "sans_source"),
        "mother": ("Marie", "connu"),
    }
    assert records(data)["family"].keys() == {"F0"}
    refused(add_child(trio, "Paul", "Zoé", family="F0"), 409, "déjà parmi les parents")
    refused(add_child(trio, "Hugo", "Zoé"), 409, "Zoé a déjà un père, Paul")
    refused(add_child(trio, "Hugo", "Rose", family="F0"), 404, "plus sur cette fiche")


# Two at once


def test_nothing_is_written_over_what_changed_in_between(trio, data):
    old = read_form(trio, "Luc")["links"]
    query = "UPDATE child SET father_proof = 'recit' WHERE person = 'Luc'"
    write(data, lambda tree: tree.execute(query))
    before = records(data)
    answer = replace(trio, "Luc", "father", "Hugo", version=old)
    found = refused(answer, 409, "comparez")
    assert found["now"]["parents"][0]["proof"] == "recit"
    assert found["yours"]["who"]["id"] == "Hugo" and "version" not in found["yours"]
    refused(remove(trio, "Luc", "father", version=old), 409, "comparez")
    assert records(data) == before
    # Sent twice: the second one comes from a form that is already old.
    old = read_form(trio, "Paul")["links"]
    new = {"given": "Lise"}
    done(add_child(trio, "Paul", new, family="F0", version=old))
    refused(add_child(trio, "Paul", new, family="F0", version=old), 409, "comparez")


# Taking it back

ASIDE = {"given": "Aubin", "surname": "Le Goff", "sex": "M"}
EDITS = {
    "replaced": lambda client: replace(client, "Luc", "father", "Hugo"),
    "by somebody new": lambda client: replace(client, "Luc", "father", ASIDE),
    "label": lambda client: replace(client, "Luc", "mother", "Marie", proof="connu"),
    "added": lambda client: parent(client, "Paul", "father", ASIDE),
    "removed": lambda client: remove(client, "Luc", "father"),
    "couple": lambda client: send(client, "couple", "Rose", "Hugo"),
    "couple with somebody new": lambda client: send(client, "couple", "Rose", ASIDE),
    "child": lambda client: add_child(client, "Marie", ASIDE, family="F0"),
}


@pytest.mark.parametrize("edit", EDITS.values(), ids=EDITS)
def test_each_change_is_taken_back_exactly_and_put_back(trio, data, edit):
    before = records(data)
    undo, after = done(edit(trio))["undo"], records(data)
    assert after != before
    found = preview(trio, undo)
    assert found["what"] == "yours" and not found["stops"] and found["lines"]
    assert take_back(trio, undo).status_code == 204
    assert records(data) == before
    (mine,) = trio.get("/api/news").json()["yours"]
    assert mine["id"] == undo and mine["lines"]
    assert take_back(trio, mine["cancelled"]["id"]).status_code == 204
    assert records(data) == after


def test_the_whole_link_comes_back(trio, data):
    write(data, lambda tree: tree.execute("UPDATE family SET mother = NULL"))
    before = records(data)
    undo = done(remove(trio, "Luc", "father"))["undo"]
    assert differences(before, records(data)) == {"family": ["F0 (child)"]}
    assert take_back(trio, undo).status_code == 204
    assert records(data) == before


def test_what_a_search_added_since_is_not_lost(trio, data):
    undo = done(parent(trio, "Paul", "father", ASIDE))["undo"]
    write(data, lambda tree: cite(tree, "Paul", "Naissances", "acte 3"))
    before = records(data)
    assert preview(trio, undo)["stops"]
    assert take_back(trio, undo).status_code == 409
    assert records(data) == before


@pytest.mark.parametrize("later", ["child", "wedding"])
def test_undoing_a_parent_does_not_change_a_later_family_member(trio, data, later):
    done(add_child(trio, "Hugo", "Zoé"))
    family = read_family(trio, "Hugo", "Zoé")
    before = records(data)
    undo = done(parent(trio, "Zoé", "mother", "Rose"))["undo"]
    if later == "child":
        saved = done(add_child(trio, "Hugo", {"given": "Lise"}, family=family))
    else:
        event = {"person": "Hugo", "family": family, "type": "Marriage"}
        event |= {"date": "", "place": "", "description": ""}
        saved = done(trio.post("/api/edit/event", json=event))
    now = records(data)
    assert preview(trio, undo)["stops"]
    assert take_back(trio, undo).status_code == 409
    assert records(data) == now
    assert take_back(trio, saved["undo"]).status_code == 204
    assert take_back(trio, undo).status_code == 204
    assert records(data) == before


# What a search may not put back


def said_no(data, child, role, who, *proofs):
    with closing(open_to_read(data)) as tree:
        fact = parent_of(Who(child, child), role, Who(who, who))
        return refusal(tree, fact, proofs)


@pytest.mark.parametrize("how", ["removed", "replaced"])
def test_a_search_does_not_put_back_a_parent_that_was_taken_off(trio, data, how):
    act = ("Naissances", "acte 12")
    assert said_no(data, "Luc", "father", "Paul", act) is None
    edit = remove(trio, "Luc", "father") if how == "removed" else None
    undo = done(edit or replace(trio, "Luc", "father", "Hugo"))["undo"]
    assert said_no(data, "Luc", "father", "Paul", act)
    assert said_no(data, "Luc", "father", "Paul", ("Recensements", "page 3")) is None
    # The mother, the brothers and the one who came are not concerned.
    assert said_no(data, "Luc", "mother", "Marie", act) is None
    assert said_no(data, "Jean", "father", "Paul", act) is None
    assert said_no(data, "Luc", "father", "Hugo", act) is None
    # A record that was found for the mother since is new for the father.
    write(data, lambda tree: cite(tree, "Luc", "Recensements", "page 3"))
    assert said_no(data, "Luc", "father", "Paul", ("Recensements", "page 3")) is None
    done(remove(trio, "Luc", "mother"))
    assert said_no(data, "Luc", "father", "Paul", act)
    assert said_no(data, "Luc", "mother", "Marie", ("Recensements", "page 3"))
    news = trio.get("/api/news").json()["yours"]
    take_back(trio, news[0]["id"]).raise_for_status()
    assert said_no(data, "Luc", "mother", "Marie", act) is None
    assert undo


def test_what_was_added_and_taken_back_says_no_to_nobody(trio, data):
    undo = done(parent(trio, "Paul", "father", "Zoé", confirmed=["Zoé"]))["undo"]
    take_back(trio, undo).raise_for_status()
    assert said_no(data, "Paul", "father", "Zoé") is None
    # A father taken off, then put back by hand.
    done(remove(trio, "Jean", "father"))
    done(parent(trio, "Jean", "father", "Paul"))
    assert said_no(data, "Jean", "father", "Paul") is None


# Who asks


def test_only_the_user_from_our_own_page(trio, data):
    before = records(data)
    asked = {"person": "Luc", "version": read_form(trio, "Luc")["links"]}
    father = above(trio, "Luc", "father")[0]
    said = asked | {"who": {"id": "Hugo"}, "role": "father", "link": father}
    requests = [
        ("POST", "/api/edit/parent", {}, said),
        ("POST", "/api/edit/child", {}, asked | {"who": {"id": "Zoé"}}),
        ("POST", "/api/edit/couple", {}, asked | {"who": {"id": "Rose"}}),
        (
            "DELETE",
            "/api/edit/parent",
            asked | {"link": father, "role": "father"},
            None,
        ),
        ("DELETE", "/api/edit/couple", asked | {"id": "F0"}, None),
    ]
    for method, path, query, body in requests:
        for origin in ("https://ailleurs.example", "null", ""):
            answer = trio.request(
                method, path, params=query, json=body, headers={"Origin": origin}
            )
            assert answer.status_code == 403, (method, path)
    trio.cookies.clear()
    for method, path, query, body in requests:
        answer = trio.request(method, path, params=query, json=body)
        assert answer.status_code == 401, (method, path)
    assert records(data) == before


def test_the_panel_and_the_gedcom_follow(demo, data, with_gedcom):
    done(replace(demo, "I0002", "father", {"given": "Aubin", "sex": "M"}))
    done(remove(demo, "I0001", "mother"))
    panel = demo.get("/api/person", params={"id": "I0002"}).json()["family"]
    assert [one["given"] for one in panel["parents"]] == ["Aubin", "Leonor"]
    fan = demo.get("/api/ancestry", params={"centre": "I0002"}).json()["people"]
    assert fan[fan[0]["father"]["person"]]["given"] == "Aubin"
    assert check_gedcom(data) == ({}, True)


def test_the_news_say_who_was_taken_off(trio, data):
    def yours():
        news = trio.get("/api/news").json()["yours"][0]
        return [
            (one["what"], one["state"], one["person"]["id"]) for one in news["lines"]
        ], [who["id"] for one in news["lines"] for who in one.get("gone", ())]

    done(replace(trio, "Luc", "mother", {"given": "Léa", "sex": "F"}))
    lea = above(trio, "Luc", "mother")[1]
    done(remove(trio, "Luc", "mother"))
    # Not that the couple is gone too, nor that Paul took her place.
    assert yours() == ([("child", "changed", "Luc")], [lea])
    ida = {"given": "Ida", "sex": "F"}
    ida = done(parent(trio, "Rose", "mother", ida))["person"]
    done(replace(trio, "Rose", "mother", ida, proof="connu"))
    done(remove(trio, "Rose", "mother"))
    # Told as it was, once her family is gone.
    changed = trio.get("/api/news").json()["yours"][1]["lines"][0]
    assert [who["id"] for who in changed["tie"]["people"]] == [ida]

    def witness(tree):
        tree.execute(
            "INSERT INTO participant (event, person, role)"
            " SELECT event, 'Hugo', 'Witness' FROM participant WHERE family = 'F0'"
        )

    write(data, witness)
    (wedding,) = (
        one["id"]
        for one in read_form(trio, "Hugo")["events"]
        if one["type"] == "Marriage"
    )
    done(remove_event(trio, wedding, "Hugo"))
    assert yours() == ([("event", "unlinked", "Paul")], ["Hugo"])
