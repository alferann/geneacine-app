import json
from collections import defaultdict
from contextlib import closing
from time import process_time

import pytest
from build_family import FAMILY

from geneacine import migrations
from geneacine.importing import import_gramps
from geneacine.migrations import NOTHING, read_migrations
from geneacine.places import locate
from geneacine.tree import open_tree

VALBRUME = "Valbrume, Haute-Vienne, Limousin, France"
ORLINE = "Sainte-Orline, Corrèze, Limousin, France"
MUNSTER = "Ballymorrin, County Clare, Munster, Irlande"
POINTS = {VALBRUME: (45.71, 1.38), ORLINE: (45.38, 1.92), MUNSTER: (52.86, -9.11)}


@pytest.fixture
def tree(family):
    """`family`, with events that happen somewhere."""

    def at(key, label, date="1850", kind="Birth", point=None, **more):
        """A label that is not above is not on the map."""
        known = "SELECT 1 FROM person WHERE id = ?"
        if not family.tree.execute(known, (key,)).fetchone():
            family.person(key)
        family.event(kind, date, person=key, **more)
        if label is not None:
            region, country = locate(label, set())
            latitude, longitude = point or POINTS.get(label, (None, None))
            place = f"P{family.count}"
            family._add(
                "place",
                id=place,
                label=label,
                region=region,
                country=country,
                latitude=latitude,
                longitude=longitude,
            )
            family.tree.execute(
                "UPDATE event SET place = ? WHERE id = ?", (place, f"E{family.count}")
            )

    family.at = at
    return family


def link(tree, child, father=None, mother=None, proof="prouve", **more):
    proofs = {"father_proof": proof, "mother_proof": proof}
    tree.couple(father, mother, child, **proofs | more)


def read(tree, centre="Ada"):
    """The answer, with the names in the place of the numbers."""
    found = read_migrations(tree.tree, centre)
    people = [one["id"] for one in found["people"]]
    for one in found["trips"]:
        one["person"] = people[one["person"]]
        one["parent"] = people[one["parent"]] if "parent" in one else None
        for end in ("start", "end"):
            event = found["events"][one[end]]
            place = found["places"][event["place"]]["label"].split(",")[0]
            one[end] = event | {"place": place}
    for one in found["cuts"]:
        one["person"], one["last"] = people[one["person"]], people[one["last"]]
        if one["place"] is not None:
            one["place"] = found["places"][one["place"]]["label"]
    for one in found["branches"]:
        one["person"] = people[one["person"]]
        if one["furthest"]:
            one["furthest"] = people[one["furthest"]["person"]]
    return found


def moves(tree, centre="Ada"):
    return [
        (one["parent"], one["person"], one["start"]["place"], one["end"]["place"])
        for one in read(tree, centre)["trips"]
    ]


def test_from_the_birth_of_a_parent_to_that_of_the_child(tree):
    tree.at("Bob", MUNSTER, "1698-03-02", proof="prouve")
    tree.at("Cleo", ORLINE, "1699")
    tree.at("Ada", ORLINE, ("about", "1722"), proof="recit")
    link(tree, "Ada", "Bob", "Cleo", proof="probable")
    (trip,) = read(tree)["trips"]
    assert (trip["parent"], trip["person"]) == ("Bob", "Ada")
    # What it is worth: the link, and each of the two births.
    assert trip["proof"] == "probable"
    assert (trip["start"]["proof"], trip["end"]["proof"]) == ("prouve", "recit")
    assert (trip["start"]["place"], trip["start"]["date"]) == (
        "Ballymorrin",
        "2 mars 1698",
    )
    assert (trip["end"]["place"], trip["end"]["date"]) == (
        "Sainte-Orline",
        "vers 1722",
    )
    # Computed before any century is chosen: it is in both.
    assert (trip["from"], trip["to"]) == ("1698-03-02", "1732-12-31")


@pytest.mark.parametrize(
    ("parent", "child", "expected"),
    [
        (("before", "1700"), "1720", (None, "1720-12-31")),
        ("1690", ("after", "1700"), ("1690-01-01", None)),
        (None, "1720", (None, "1720-12-31")),
        # A mistake somewhere: all that the two dates allow.
        ("1811", "1799", ("1799-01-01", "1811-12-31")),
        ("1811", ("before", "1800"), (None, "1811-12-31")),
        (("after", "1810"), "1799", ("1799-01-01", None)),
        (("after", "1810"), ("before", "1800"), (None, None)),
    ],
)
def test_when_it_can_have_been(tree, parent, child, expected):
    tree.at("Bob", MUNSTER, parent)
    tree.at("Ada", ORLINE, child)
    link(tree, "Ada", "Bob")
    (trip,) = read(tree)["trips"]
    assert (trip["from"], trip["to"]) == expected


def test_the_same_place_is_no_move(tree):
    """Neither twice the same point, nor twice the same name, nor a village in what is
    only known as its region or its country."""
    limousin = "Limousin, France"
    for key, label, point in (
        ("Bob", VALBRUME, None),
        ("Cleo", VALBRUME, (45.72, 1.39)),
        ("Dan", "Le Bourg, Limousin, France", POINTS[VALBRUME]),
        ("Eve", limousin, (45.8, 1.6)),
        ("Fay", "France", (46.5, 2.5)),
    ):
        tree.at(key, label, point=point)
        tree.at(f"Child of {key}", VALBRUME)
        link(tree, f"Child of {key}", key)
    assert moves(tree, "Bob") == []
    tree.at("Gus", MUNSTER)
    link(tree, "Gus", "Eve")
    assert moves(tree, "Bob") == [("Eve", "Gus", "Limousin", "Ballymorrin")]
    (place,) = (
        one
        for one in read_migrations(tree.tree, "Bob")["places"]
        if one["label"] == limousin
    )
    assert place["approximate"]


def test_neither_a_witness_nor_a_lead_makes_a_move(tree):
    tree.at("Ada", VALBRUME, "1850")
    # At the wedding, the home and the birth of others, elsewhere.
    for kind, date in (("Marriage", "1880"), ("Residence", "1882"), ("Birth", "1849")):
        tree.at("Ada", ORLINE, date, kind=kind, role="Witness", proof="prouve")
    tree.at("Ada", MUNSTER, "1881", kind="Residence", proof="candidat")
    tree.at("Bob", MUNSTER, "1820")
    link(tree, "Ada", "Bob", proof="candidat")
    tree.at("Cleo", MUNSTER, "1822", proof="candidat")
    link(tree, "Ada", mother="Cleo")
    found = read(tree)
    assert found["trips"] == []
    assert [(one["person"], one["why"]) for one in found["cuts"]] == [("Cleo", "lead")]


def test_inside_a_life(tree):
    """From one event that has a date and a place to the next, up to the death."""
    tree.at("Ada", VALBRUME, "1850", proof="prouve")
    tree.at("Ada", ORLINE, "1851", proof="recit")  # another version of the birth
    # Weddings, burials and what comes after a death say nothing of where they lived.
    family = tree.couple("Ada")
    tree.event("Marriage", "1872", role="Family", family=family)
    tree.tree.execute("UPDATE event SET place = 'P2' WHERE id = ?", (f"E{tree.count}",))
    tree.at("Ada", MUNSTER, "1870", kind="Residence")
    tree.at("Ada", ORLINE, None, kind="Census")
    tree.at("Ada", VALBRUME, "1890", kind="Death")
    tree.at("Ada", ORLINE, "1890", kind="Burial")
    tree.at("Ada", ORLINE, "1895", kind="Probate")
    found = read(tree)
    assert moves(tree) == [
        (None, "Ada", "Valbrume", "Ballymorrin"),
        (None, "Ada", "Ballymorrin", "Valbrume"),
    ]
    assert "proof" not in found["trips"][0]
    assert [one["start"]["type"] for one in found["trips"]] == ["Birth", "Residence"]


def test_a_place_off_the_map_cuts_a_life_too(tree):
    tree.at("Ada", VALBRUME, "1850")
    tree.at("Ada", "Ailleurs, France", "1870", kind="Residence")
    tree.at("Ada", MUNSTER, "1890", kind="Death")
    assert moves(tree) == []


@pytest.mark.parametrize("kind", ["Burial", "Cremation"])
def test_a_funeral_limits_a_life_without_being_a_stop(tree, kind):
    tree.at("Ada", VALBRUME, "1850")
    tree.at("Ada", ORLINE, "1870", kind="Residence")
    tree.at("Ada", MUNSTER, None, kind="Death")
    tree.at("Ada", MUNSTER, "1890", kind=kind)
    tree.at("Ada", VALBRUME, "1895", kind="Census")
    assert moves(tree) == [(None, "Ada", "Valbrume", "Sainte-Orline")]


def test_probate_is_after_a_death_even_when_nothing_dates_it(tree):
    tree.at("Ada", VALBRUME, "1850")
    tree.at("Ada", MUNSTER, None, kind="Death")
    tree.at("Ada", ORLINE, "1890", kind="Probate")
    assert moves(tree) == []


def test_a_less_certain_death_cannot_supply_a_missing_date_and_place(tree):
    tree.at("Ada", VALBRUME, "1850")
    tree.at("Ada", None, None, kind="Death", proof="prouve")
    tree.at("Ada", ORLINE, "1890", kind="Death", proof="recit")
    assert moves(tree) == []


def test_a_generation_without_a_place_cuts_the_line(tree):
    """Never from a grandparent to a grandchild."""
    tree.at("Ada", VALBRUME, "1920")
    tree.at("Bob", VALBRUME, "1890")
    tree.person("Cleo", Birth="1892")
    tree.at("Dan", "Pontvermeil, Creuse, Limousin, France", "1860")
    tree.person("Eve")
    tree.at("Fay", MUNSTER, "1830")
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan", "Eve")
    link(tree, "Dan", "Fay")
    found = read(tree)
    assert found["trips"] == []
    assert [
        (one["last"], one["person"], one["why"], one["place"], one["branches"])
        for one in found["cuts"]
    ] == [
        ("Ada", "Cleo", "place", None, [2, 3]),
        ("Bob", "Dan", "unmapped", "Pontvermeil, Creuse, Limousin, France", [0]),
        ("Bob", "Eve", "nothing", None, [1]),
        # The other side of the hole.
        ("Fay", "Dan", "unmapped", "Pontvermeil, Creuse, Limousin, France", [0]),
    ]
    assert [one["before"] for one in found["cuts"]] == [False, False, False, True]
    first, second = found["branches"]
    # Ada, Bob, Dan and Fay: one generation of the four has no place that can be used.
    assert (first["at"], first["person"], first["furthest"]) == (0, "Dan", "Fay")
    assert (first["generations"], first["empty"]) == (4, 1)
    assert (first["people"], first["unplaced"]) == (4, 1)
    assert (second["at"], second["person"], second["empty"]) == (1, "Eve", 1)


def test_the_branch_of_a_move(tree):
    """The brothers of an ancestor and who descends from them are of the same one."""
    for key in ("Bob", "Uncle", "Cousin", "Ada"):
        tree.at(key, VALBRUME)
    for key in ("Dan", "Eve"):
        tree.at(key, MUNSTER)
    tree.at("Aunt", ORLINE)
    link(tree, "Ada", "Bob")
    link(tree, "Bob", "Dan", "Eve")
    link(tree, "Uncle", "Dan")
    link(tree, "Cousin", "Uncle", "Aunt")
    found = {
        (one["parent"], one["person"]): one["branches"] for one in read(tree)["trips"]
    }
    assert found == {
        ("Dan", "Bob"): [0],
        ("Eve", "Bob"): [1],
        ("Dan", "Uncle"): [0],
        ("Aunt", "Cousin"): [],
    }


def test_an_adoption_and_two_acts_that_disagree(tree):
    tree.at("Bob", MUNSTER, "1820", proof="prouve")
    tree.at("Bob", VALBRUME, "1821", proof="prouve")
    tree.at("Ada", ORLINE, "1850")
    link(tree, "Ada", "Bob", father_relation="Adopted")
    (trip,) = read(tree)["trips"]
    assert trip["adopted"]
    assert trip["start"]["contested"]
    assert "contested" not in trip["end"]


def test_a_shared_ancestor_reaches_each_branch_through_its_own_child(tree):
    tree.at("Ada", VALBRUME, "1920")
    tree.at("Bob", VALBRUME, "1890")
    tree.at("Cleo", VALBRUME, "1892")
    tree.at("Dan", VALBRUME, "1860")
    tree.at("Eve", VALBRUME, "1862")
    tree.at("Fay", MUNSTER, "1830")
    tree.at("Fay", ORLINE, "1850", kind="Residence")
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan")
    link(tree, "Cleo", mother="Eve")
    link(tree, "Dan", mother="Fay")
    link(tree, "Eve", mother="Fay")
    found = {one["person"]: one["branches"] for one in read(tree)["trips"]}
    # Fay's own move belongs to both branches, each child's to just one.
    assert found == {"Dan": [0], "Eve": [3], "Fay": [0, 3]}


def test_the_invented_family(client, data):
    import_gramps(data, FAMILY)
    before = (data / "arbre.sqlite").read_bytes()
    found = client.get("/api/migrations").json()
    lives = [one for one in found["trips"] if "parent" not in one]
    assert (len(found["trips"]), len(lives)) == (68, 2)
    for one in found["trips"]:
        start, end = (found["events"][one[name]] for name in ("start", "end"))
        places = [found["places"][event["place"]] for event in (start, end)]
        assert places[0]["id"] != places[1]["id"]
        assert None not in [place["latitude"] for place in places]
        assert "parent" not in one or {start["type"], end["type"]} <= {
            "Birth",
            "Baptism",
        }
    assert [one["at"] for one in found["branches"]] == [0, 1, 2, 3]
    assert all(one["empty"] < one["generations"] for one in found["branches"])
    # Reading writes nothing.
    assert (data / "arbre.sqlite").read_bytes() == before


def test_each_trip_of_the_invented_family_is_in_its_records(ready):
    """Read again in the tables, without the code that finds the trips."""
    with closing(open_tree(ready)) as tree:
        found = read_migrations(tree)
        births = defaultdict(set)
        for person, event in tree.execute(
            "SELECT person, event.id FROM participant JOIN event ON event.id = event"
            " JOIN place ON place.id = place WHERE role = 'Primary'"
            " AND event.type IN ('Birth', 'Baptism') AND proof <> 'candidat'"
            " AND latitude IS NOT NULL"
        ):
            births[person].add(event)
        links = {}
        for father, mother, child, *proofs in tree.execute(
            "SELECT father, mother, person, father_proof, mother_proof"
            " FROM child JOIN family ON family.id = family"
        ):
            pairs = zip((father, mother), proofs, strict=True)
            links |= {(one, child): proof for one, proof in pairs if one}
        labels = dict(tree.execute("SELECT id, label FROM place"))
        records = {
            row["id"]: (labels.get(row["place"]), row["proof"])
            for row in tree.execute("SELECT id, place, proof FROM event")
        }
    people = [one["id"] for one in found["people"]]
    for one in found["events"]:
        told = found["places"][one["place"]]["label"], one["proof"]
        assert told == records[one["id"]]
    drawn = set()
    for trip in found["trips"]:
        if "parent" in trip:
            pair = people[trip["parent"]], people[trip["person"]]
            drawn.add(pair)
            assert trip["proof"] == links[pair] != "candidat"
            for name, person in zip(("start", "end"), pair, strict=True):
                assert found["events"][trip[name]]["id"] in births[person]
    # None is forgotten: the others were born where their parent was.
    for (parent, child), proof in links.items():
        if proof != "candidat" and births[parent] and births[child]:
            where = [
                {records[key][0] for key in births[one]} for one in (parent, child)
            ]
            assert ((parent, child) in drawn) != bool(where[0] & where[1])


def test_nobody_yet_and_an_unknown_person(client, data, tree):
    found = client.get("/api/migrations")
    assert found.json() == {name: [] for name in NOTHING}
    assert found.headers["cache-control"] == "no-store"
    # A tree without anybody at its centre has no branches, but it has moves.
    tree.at("Bob", MUNSTER)
    tree.at("Ada", ORLINE)
    link(tree, "Ada", "Bob")
    assert len(moves(tree, None)) == 1
    assert read_migrations(tree.tree)["branches"] == []
    assert read_migrations(tree.tree, "I9999") is None


def test_it_is_closed_without_signing_in(client):
    client.cookies.clear()
    assert client.get("/api/migrations").status_code == 401


def test_cousins_who_marry_at_each_generation_take_no_time(tree):
    depth = 750
    for at in range(depth):
        for side, label in (("a", MUNSTER), ("b", ORLINE)):
            tree.at(f"{side}{at}", label if at % 3 else None)
    for at in range(depth - 1):
        for side in "ab":
            link(tree, f"{side}{at}", f"a{at + 1}", f"b{at + 1}")
    started = process_time()
    found = read_migrations(tree.tree, "a0")
    assert process_time() - started < 2
    # Each link once, however many ways lead to it.
    assert len(found["trips"]) + len(found["cuts"]) < 4 * depth
    assert len(json.dumps(found)) < 2_000_000


def test_a_hole_at_the_centre_is_told_too(tree):
    """The youngest are often those whose birth is not written."""
    tree.person("Ada")
    tree.at("Bob", MUNSTER, "1890")
    link(tree, "Ada", "Bob")
    (cut,) = read(tree)["cuts"]
    assert (cut["person"], cut["last"], cut["before"]) == ("Ada", "Bob", True)
    assert (cut["why"], cut["generation"], cut["branches"]) == ("nothing", 1, [0, 1])


def test_lives_through_the_same_places_read_each_name_once(tree, monkeypatch):
    read = []
    monkeypatch.setattr(
        migrations, "parts", lambda label: read.append(label) or [label]
    )
    count = 1200
    for key in ("Ada", "Bob", "Cleo"):
        tree.person(key)
    for at in range(count):
        point = (at / 20, 1)
        tree.at("Ada", f"Village {at}, Pays", str(1000 + at // 2), "Residence", point)
    tree.tree.execute(
        "INSERT INTO participant (event, person, role)"
        " SELECT event, other.id, 'Primary' FROM participant, person AS other"
        " WHERE person = 'Ada' AND other.id <> 'Ada'"
    )
    assert len(read_migrations(tree.tree, "Ada")["trips"]) == 3 * (count - 1)
    assert len(read) == count


def test_an_event_noted_many_times_is_read_once_and_cut(tree):
    tree.at("Ada", VALBRUME, "1850")
    tree.at("Ada", ORLINE, "1870", kind="x" * 5000)
    event = tree.tree.execute("SELECT id FROM event WHERE length(type) = 5000")
    (event,) = event.fetchone()
    for _ in range(50):
        tree._add("participant", event=event, person="Ada", role="Primary")
    found = read_migrations(tree.tree, "Ada")
    assert len(found["trips"]) == 1
    assert "x" * 501 not in json.dumps(found)


def test_a_very_long_text_is_cut_and_told_once(tree):
    long = "é" * 5000
    tree.at("Bob", f"{long}, {long}, Norvège", point=(60, 5))
    for at in range(50):
        tree.at(f"Child {at}", ORLINE)
        link(tree, f"Child {at}", "Bob")
    found = read_migrations(tree.tree, "Bob")
    assert len(found["trips"]) == 50
    said = json.dumps(found, ensure_ascii=False)
    assert said.count("é" * 100) < 20
    assert "é" * 501 not in said
