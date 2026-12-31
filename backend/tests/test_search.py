from add_proofs import MILLER, NAMESAKE
from build_family import FAMILY

from geneacine.importing import import_gramps
from geneacine.search import read_index


def test_without_a_tree_there_is_nothing_to_find(client, data):
    empty = {"people": [], "places": [], "documents": []}
    assert client.get("/api/search").json() == empty
    assert not (data / "arbre.sqlite").exists()


def test_everything_the_invented_family_can_be_found_by(client, data):
    import_gramps(data, FAMILY)
    found = client.get("/api/search").json()
    people = {one["id"]: one for one in found["people"]}
    assert "Pedra-Mar" in people[NAMESAKE]["surname"]
    # The married name is searched too, and the usual one is shown.
    assert people["I0002"]["surname"] == "Vaudoré"
    assert "Clémence Valombre" in people["I0002"]["others"]
    # So is the name used every day.
    assert people["I0002"]["others"][0].endswith("Vaudoré Lili")
    valbrume = next(p for p in found["places"] if p["label"].startswith("Valbrume"))
    assert MILLER in valbrume["people"] and valbrume["others"] == ["Valbrume"]
    documents = {one["label"]: one["people"] for one in found["documents"]}
    assert MILLER in documents["Livret de famille"]
    assert documents["Carte postale de Valbrume"] == []


def test_whom_a_document_is_about(family):
    for key in ("Ada", "Bob", "Cleo", "Dan"):
        family.person(key)
    couple = family.couple("Ada", "Bob", "Cleo")
    family.event("Marriage", "1850", family=couple)
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    family._add("media", id="O1", path="a/b.jpg")
    family._add("citation_link", citation="C1", event="E2")
    family._add("media_link", media="O1", citation="C1")
    family._add("media_link", media="O1", person="Dan")
    (document,) = read_index(family.tree)["documents"]
    assert document == {
        "id": "O1",
        "label": "b.jpg",
        "missing": True,
        "others": [],
        "people": ["Ada", "Bob", "Dan"],
    }


def test_a_document_of_a_source_is_about_those_who_cite_it(family):
    family.person("Ada", Birth="1850")
    family.person("Bob")
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    family._add("citation_link", citation="C1", event="E1")
    family._add("media", id="O1", path="a.jpg")
    family._add("media_link", media="O1", source="S1")
    assert read_index(family.tree)["documents"][0]["people"] == ["Ada"]


def test_a_lead_does_not_bring_somebody_to_a_place_nor_to_a_document(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family._add("place", id="P1", label="Valbrume")
    family.event("Birth", "1850", proof="candidat", person="Ada")
    family.event("Death", "1850", person="Bob")
    family.tree.execute("UPDATE event SET place = 'P1'")
    family.couple("Bob", None, "Ada", father_proof="candidat")
    family.couple("Bob", None, "Cleo")
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    family._add("media", id="O1", path="a.jpg")
    family._add("media_link", media="O1", citation="C1")
    family._add("citation_link", citation="C1", event="E1")
    for (link,) in family.tree.execute("SELECT id FROM child").fetchall():
        family._add("citation_link", citation="C1", child=link)
    found = read_index(family.tree)
    assert found["places"][0]["people"] == ["Bob"]
    assert found["documents"][0]["people"] == ["Cleo"]


def test_a_call_name_inside_a_longer_given_name_is_kept(family):
    family.person("Ada")
    family._add(
        "name", person="Ada", given="Élisabeth", call="lisa", surname="Valombre"
    )
    (found,) = read_index(family.tree)["people"]
    assert found["others"] == ["Élisabeth Valombre lisa"]


def test_a_trapped_tree_does_not_fill_the_memory(family, monkeypatch):
    monkeypatch.setattr("geneacine.subjects.LINKS", 1000)
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    for n in range(100):
        family.person(f"I{n}")
        family._add("media", id=f"O{n}", path="")
        family._add("citation_link", citation="C1", person=f"I{n}")
        family._add("media_link", media=f"O{n}", citation="C1")
    documents = read_index(family.tree)["documents"]
    assert sum(len(one["people"]) for one in documents) <= 1000
