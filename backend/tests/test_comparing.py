"""What a document is compared with: only what the tree ties to it, and why."""

from contextlib import closing

import pytest
from add_proofs import add_proofs
from build_family import FAMILY

from geneacine import comparing
from geneacine.comparing import MOST, read_alike
from geneacine.importing import import_gramps
from geneacine.tree import open_to_read


@pytest.fixture
def tied(family):
    """A record of each, attached to what is given; then why the others are like "A"."""

    class Tied:
        tree, person, couple = family.tree, family.person, family.couple
        event = family.event

        def document(self, key, title="Acte", **owner):
            family._add("media", id=key, path=f"{key}.png", title=title)
            for name, to in owner.items():
                family._add("media_link", media=key, **{name: to})

        def source(self, key, *citations, title="Registre", **owner):
            family._add("source", id=key, title=title)
            for page in citations:
                family._add("citation", id=f"{key} {page}", source=key, page=page)

        def alike(self, key="A", **said):
            return {
                other: (why["tie"], why["lead"])
                for other, why in read_alike(family.tree, key, **said).items()
            }

    return Tied()


def people(why):
    return [one["id"] for one in why["people"]]


def test_the_strongest_tie_is_the_one_that_is_said(tied):
    for one in ("Ada", "Bob", "Cleo"):
        tied.person(one)
    couple = tied.couple("Bob", "Ada", "Cleo")
    tied.event("Marriage", family=couple)
    tied.event("Birth", person="Ada")
    (wedding, birth) = (row[0] for row in tied.tree.execute("SELECT id FROM event"))
    tied.document("A", event=wedding)
    tied.document("D", person="Ada")
    tied.document("C", family=couple)
    tied.document("B", event=wedding)
    tied.document("E", event=birth)
    tied.document("F", person="Cleo")
    assert list(tied.alike().items()) == [
        ("B", ("event", False)),
        ("C", ("family", False)),
        ("D", ("person", False)),
        ("E", ("person", False)),
    ]
    found = read_alike(tied.tree, "A")
    assert found["B"]["what"] == "Marriage"
    assert people(found["B"]) == people(found["C"]) == ["Ada", "Bob"]
    assert people(found["D"]) == ["Ada"]
    # What names the parents of somebody speaks of the couple.
    child = tied.tree.execute("SELECT id FROM child").fetchone()[0]
    tied.source("S", "1")
    tied.tree.execute(
        "INSERT INTO citation_link (citation, child) VALUES (?, ?)", ("S 1", child)
    )
    tied.document("G", citation="S 1")
    assert tied.alike()["G"] == ("family", False)
    assert tied.alike("G")["F"] == ("person", False)


def test_the_same_name_is_no_tie(tied):
    for one in ("Ada", "Other"):
        tied.person(one)
        tied.tree.execute(
            "INSERT INTO name (person, given, surname) VALUES (?, 'Ada', 'Valombre')",
            (one,),
        )
    tied.document("A", title="Naissance d’Ada Valombre", person="Ada")
    tied.document("B", title="Naissance d’Ada Valombre", person="Other")
    assert tied.alike() == {}


def test_a_lead_is_said_to_be_one(tied):
    tied.person("Ada")
    tied.event("Birth", person="Ada", proof="candidat")
    tied.event("Death", person="Ada")
    (maybe, death) = (row[0] for row in tied.tree.execute("SELECT id FROM event"))
    tied.document("A", person="Ada")
    tied.document("B", event=maybe)
    tied.document("C", event=death)
    tied.document("D", event=maybe)
    assert list(tied.alike().items()) == [
        ("C", ("person", False)),
        ("B", ("person", True)),
        ("D", ("person", True)),
    ]
    assert tied.alike("B")["D"] == ("event", True)


def test_a_lead_beats_only_sharing_a_register(tied):
    tied.person("Ada")
    tied.source("S", "1", "2", title="Baptêmes de Valbrume")
    tied.event("Birth", person="Ada", proof="candidat")
    (maybe,) = (row[0] for row in tied.tree.execute("SELECT id FROM event"))
    tied.tree.execute(
        "INSERT INTO citation_link (citation, person) VALUES ('S 1', 'Ada')"
    )
    tied.tree.execute(
        "INSERT INTO citation_link (citation, event) VALUES ('S 2', ?)", (maybe,)
    )
    tied.document("A", citation="S 1")
    tied.document("B", citation="S 2")
    assert tied.alike()["B"] == ("person", True)
    assert people(read_alike(tied.tree, "A")["B"]) == ["Ada"]


def test_several_shared_events_name_only_the_people_of_the_shown_event(tied):
    for one in ("Ada", "Bob"):
        tied.person(one)
    tied.event("Birth", person="Ada")
    tied.event("Death", person="Bob")
    (birth, death) = (row[0] for row in tied.tree.execute("SELECT id FROM event"))
    for key in ("A", "B"):
        tied.document(key)
        for event in (birth, death):
            tied.tree.execute(
                "INSERT INTO media_link (media, event) VALUES (?, ?)", (key, event)
            )
    why = read_alike(tied.tree, "A")["B"]
    assert why["what"] == "Birth" and people(why) == ["Ada"]


def test_another_page_of_the_same_register_comes_last(tied):
    for one in ("Ada", "Bob"):
        tied.person(one)
    tied.source("S", "1", "2", "3", title="Baptêmes de Valbrume")
    for page, person in (("1", "Ada"), ("2", "Bob")):
        tied.tree.execute(
            "INSERT INTO citation_link (citation, person) VALUES (?, ?)",
            (f"S {page}", person),
        )
    tied.document("A", citation="S 1")
    tied.document("B", citation="S 2")
    tied.document("C", person="Ada")
    # Where the document itself comes from counts too.
    tied.document("D")
    tied.tree.execute("INSERT INTO citation_link (citation, media) VALUES ('S 3', 'D')")
    assert list(tied.alike().items()) == [
        ("C", ("person", False)),
        ("B", ("source", False)),
        ("D", ("source", False)),
    ]
    why = read_alike(tied.tree, "A")["B"]
    assert (why["what"], why["register"], why["people"]) == (
        "Baptêmes de Valbrume",
        True,
        [],
    )


def test_a_photo_is_compared_with_photos(tied):
    tied.person("Ada")
    for key, title in (("A", "Acte"), ("B", "Photo"), ("C", "Portrait"), ("D", "")):
        tied.document(key, title=title, person="Ada")
    assert list(tied.alike()) == ["D"]
    assert list(tied.alike("B")) == ["C"]
    # As the user says it is.
    assert list(tied.alike("B", by_hand={"B": "acte"})) == ["A", "D"]


def test_a_crowd_of_documents_stays_short(tied):
    tied.person("Ada")
    for number in range(MOST + 5):
        tied.document(f"O{number}", person="Ada")
    assert len(tied.alike("O0")) == MOST


def test_the_invented_family(client, data):
    import_gramps(data, FAMILY)
    add_proofs(data)
    files = {one: one.read_bytes() for one in data.glob("*.sqlite")}
    said = client.get("/api/document/alike", params={"id": "O0004"})
    assert said.status_code == 200, said.text
    found = {one["id"]: one for one in said.json()["alike"]}
    assert found["O0003"]["why"]["tie"] == "event"
    lost = found["O0005"]
    assert lost["title"] == "Acte dont l'image manque" and lost["missing"]
    assert lost["why"]["tie"] == "family" and lost["why"]["people"][0]["surname"]
    # Nothing was written, in the tree nor beside it.
    assert files == {one: one.read_bytes() for one in data.glob("*.sqlite")}
    with closing(open_to_read(data)) as tree:
        for (key,) in tree.execute("SELECT id FROM media").fetchall():
            assert key not in read_alike(tree, key)
    unknown = client.get("/api/document/alike", params={"id": "O9999"})
    assert unknown.status_code == 404


def test_alike_only_loads_captions_for_the_documents_it_shows(
    client, data, monkeypatch
):
    import_gramps(data, FAMILY)
    add_proofs(data)
    asked = []
    real = comparing.load_captions

    def spy(tree, media=None):
        asked.append(media)
        return real(tree, media)

    monkeypatch.setattr(comparing, "load_captions", spy)
    said = client.get("/api/document/alike", params={"id": "O0004"})
    assert said.status_code == 200, said.text
    (wanted,) = asked
    assert wanted is not None and "O0004" in wanted and len(wanted) <= MOST + 1
