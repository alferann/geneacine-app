import sqlite3
from contextlib import closing

import pytest
from build_family import FAMILY

from geneacine.ancestry import read_ancestry
from geneacine.importing import import_gramps
from geneacine.tree import open_to_read, open_tree


def people(family, centre="Ada"):
    answer = read_ancestry(family.tree, centre)
    return {one["id"]: one for one in answer["people"]}


def test_the_whole_invented_family_in_one_answer(client, data):
    import_gramps(data, FAMILY)
    answer = client.get("/api/ancestry")
    found = answer.json()
    assert answer.headers["cache-control"] == "no-store"
    assert answer.headers["content-encoding"] == "gzip"
    everybody = found["people"]
    assert everybody[0]["id"] == found["you"]
    assert everybody[0]["given"] == "Camille"
    # Each ancestor once, even the grandparents of two cousins who married.
    assert len({one["id"] for one in everybody}) == len(everybody) > 200

    father = everybody[everybody[0]["father"]["person"]]
    again = client.get("/api/ancestry", params={"centre": father["id"]}).json()
    assert again["people"][0]["id"] == father["id"]
    assert again["you"] == found["you"]


def test_the_invented_family_has_a_lead_for_a_parent_nobody_knows(ready):
    with closing(open_to_read(ready)) as tree:
        found = {one["id"]: one for one in read_ancestry(tree)["people"]}
    # The weaver, whose mother is known. The namesake is not one of her ancestors.
    assert found["I0014"]["possible"] == {"father": True}
    assert "father" not in found["I0014"] and "mother" in found["I0014"]
    assert "I0288" not in found


def test_no_tree_yet_and_nothing_is_created(client, data):
    empty = {"you": None, "people": [], "choices": []}
    assert client.get("/api/ancestry").json() == empty
    assert not (data / "arbre.sqlite").exists()
    open_tree(data).close()
    assert client.get("/api/ancestry").json() == empty


def test_errors_are_said_in_french_and_without_detail(client, data):
    open_tree(data).close()
    unknown = client.get("/api/ancestry", params={"centre": "I9999"})
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Cette personne n’est pas dans l’arbre."}
    (data / "arbre.sqlite").write_bytes(b"not a database, " * 100)
    broken = client.get("/api/ancestry")
    assert broken.status_code == 503
    assert broken.json() == {"detail": "L’arbre ne peut pas être lu."}


def test_the_connection_of_the_api_cannot_write(data):
    open_tree(data).close()
    with closing(open_to_read(data)) as tree, pytest.raises(sqlite3.OperationalError):
        tree.execute("INSERT INTO batch (made_at, who, why) VALUES ('a', 'b', 'c')")


def test_without_a_centre_the_user_chooses(family):
    for key in ("Zoé", "Ada", "Bob"):
        family.person(key)
    family.couple("Bob", None, "Zoé")
    answer = read_ancestry(family.tree)
    assert answer["people"] == []
    assert [one["id"] for one in answer["choices"]] == ["Zoé", "Ada"]


def test_a_candidate_is_a_lead_and_not_an_ancestor(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family.couple("Bob", "Cleo", "Ada", father_proof="candidat", mother_proof="recit")
    found = people(family)
    assert list(found) == ["Ada", "Cleo"]
    assert "father" not in found["Ada"]
    assert found["Ada"]["mother"] == {"person": 1, "proof": "recit"}
    # That there is one is said, not who.
    assert found["Ada"]["possible"] == {"father": True}
    assert "possible" not in found["Cleo"]


def test_a_candidate_beside_a_parent_of_the_same_role_says_nothing(family):
    for key in ("Ada", "Bob", "Dan"):
        family.person(key)
    family.couple("Bob", None, "Ada", father_proof="sans_source")
    family.couple("Dan", None, "Ada", father_proof="candidat")
    assert "possible" not in people(family)["Ada"]


@pytest.mark.parametrize(
    ("mother", "father", "leads"),
    [
        ("Birth", "Stepchild", None),
        ("Birth", "Foster", None),
        # A parent by birth is known: nobody who adopted would be drawn.
        ("Birth", "Adopted", None),
        ("Adopted", "Adopted", {"father": True}),
        ("Adopted", "Birth", {"father": True}),
        (None, "Adopted", {"father": True}),
    ],
)
def test_only_who_could_take_the_place_is_a_lead(family, mother, father, leads):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    if mother:
        family.couple(None, "Cleo", "Ada", mother_relation=mother)
    family.couple("Bob", None, "Ada", father_relation=father, father_proof="candidat")
    assert people(family)["Ada"].get("possible") == leads


def test_two_fathers_recorded_the_best_proof_is_drawn(family):
    for key in ("Ada", "Bob", "Dan"):
        family.person(key)
    family.couple("Bob", None, "Ada", father_proof="sans_source")
    family.couple("Dan", None, "Ada", father_proof="prouve")
    assert list(people(family)) == ["Ada", "Dan"]


def test_adoption_counts_only_when_no_parent_by_birth_is_known(family):
    for key in ("Ada", "Bob", "Cleo", "Dan", "Eve", "Fay"):
        family.person(key)
    adopted = {"father_relation": "Adopted", "mother_relation": "Adopted"}
    family.couple("Bob", "Cleo", "Ada", **adopted, father_proof="prouve")
    assert people(family)["Ada"]["father"] == {
        "person": 1,
        "proof": "prouve",
        "adopted": True,
    }
    family.couple("Dan", None, "Ada")
    assert list(people(family)) == ["Ada", "Dan"]
    family.couple("Eve", "Fay", "Dan", father_relation="Stepchild")
    assert list(people(family)) == ["Ada", "Dan", "Fay"]


@pytest.mark.parametrize(
    ("sex", "events", "said"),
    [
        ("F", {}, ""),
        ("F", {"Birth": "1818-02-03"}, "née en 1818"),
        ("M", {"Birth": ("about", "1818")}, "né v. 1818"),
        ("U", {"Burial": "1870"}, "inhumé(e) en 1870"),
        ("M", {"Baptism": "1650", "Death": "1702"}, "1650 – 1702"),
        # The birth counts more than the baptism, and the job says neither.
        ("F", {"Baptism": "1651", "Birth": "1650", "Census": "1680"}, "née en 1650"),
    ],
)
def test_when_they_lived(family, sex, events, said):
    family.person("Ada", **events)
    family.tree.execute("UPDATE person SET sex = ?", (sex,))
    assert people(family)["Ada"]["years"] == said


def test_a_candidate_date_is_not_shown(family):
    family.person("Ada")
    family.event("Birth", "1818", proof="candidat", person="Ada")
    assert people(family)["Ada"]["years"] == ""


def test_the_first_name_is_the_usual_one(family):
    family.person("Ada")
    for position, surname in enumerate(("Valombre", "Vaudoré")):
        family._add(
            "name", person="Ada", position=position, prefix="de", surname=surname
        )
    assert people(family)["Ada"]["surname"] == "de Valombre"


def test_the_best_proved_of_two_births_is_shown(family):
    family.person("Ada")
    family.event("Birth", "1800", proof="recit", person="Ada")
    family.event("Birth", "1812", proof="prouve", person="Ada")
    assert people(family)["Ada"]["years"] == "né(e) en 1812"


def test_the_first_chosen_of_two_births_as_well_proved_is_shown(family):
    family.person("Ada")
    family.event("Birth", "1812", person="Ada", position=1)
    family.event("Birth", "1700", person="Ada", position=0)
    assert people(family)["Ada"]["years"] == "né(e) en 1700"


def test_a_link_the_user_knows_comes_before_a_probable_one(family):
    for key in ("Ada", "Bea", "Cleo"):
        family.person(key)
    family.couple(None, "Bea", "Ada", mother_proof="probable")
    family.couple(None, "Cleo", "Ada", mother_proof="connu")
    found = people(family)
    assert list(found) == ["Ada", "Cleo"]
    assert found["Ada"]["mother"]["proof"] == "connu"
