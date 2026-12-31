import json

import pytest
from build_family import FAMILY

from geneacine.atlas import read_places
from geneacine.importing import import_gramps


def test_without_a_tree_there_is_no_place(client, data):
    empty = {"people": [], "places": [], "events": []}
    assert client.get("/api/places").json() == empty
    assert not (data / "arbre.sqlite").exists()


def test_every_place_of_the_invented_family(client, data):
    import_gramps(data, FAMILY)
    before = (data / "arbre.sqlite").read_bytes()
    found = client.get("/api/places").json()
    places = {one["label"].split(",")[0]: one for one in found["places"]}
    valbrume = places["Valbrume"]
    assert (valbrume["latitude"], valbrume["longitude"]) == (45.71, 1.38)
    assert (valbrume["region"], valbrume["country"]) == ("Limousin", "France")
    assert not valbrume["approximate"]
    # Not on the map, but there.
    assert places["Pontvermeil"]["latitude"] is None
    # Every event that has a place, and only those.
    index = found["places"].index(valbrume)
    there = [one for one in found["events"] if one["place"] == index]
    assert any(one["type"] == "Census" and one["date"] == "1936" for one in there)
    assert {link["person"] for one in found["events"] for link in one["people"]} == {
        *range(len(found["people"]))
    }
    # Reading writes nothing.
    assert (data / "arbre.sqlite").read_bytes() == before


def test_who_was_there_and_as_what(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family._add("place", id="P1", label="Valbrume", type="Village")
    couple = family.couple("Bob", "Ada")
    family.event("Marriage", ("about", "1850"), family=couple)
    for key, role in (("Cleo", "Witness"), ("Ada", "Witness")):
        family._add("participant", event="E2", person=key, role=role)
    family.event("Birth", "1830", person="Ada")
    family.tree.execute("UPDATE event SET place = 'P1' WHERE id = 'E2'")
    found = read_places(family.tree)
    (wedding,) = found["events"]
    assert (wedding["date"], wedding["place"]) == ("vers 1850", 0)
    assert wedding["from"] < "1850" < wedding["to"]
    # Once each, and a bride stays one when she also signed.
    assert {
        found["people"][one["person"]]["id"]: one["role"] for one in wedding["people"]
    } == {"Ada": "Primary", "Bob": "Primary", "Cleo": "Witness"}


def test_a_lead_says_that_it_is_one(family):
    family.person("Ada")
    family._add("place", id="P1", label="Valbrume")
    family.event("Death", None, proof="candidat", person="Ada")
    family.tree.execute("UPDATE event SET place = 'P1'")
    (event,) = read_places(family.tree)["events"]
    assert event["proof"] == "candidat"
    assert (event["date"], event["from"], event["to"]) == ("", None, None)


def test_a_place_that_is_not_a_point_is_approximate(family):
    for key, kind, approximate in (
        ("P1", "Village", 0),
        ("P2", "Village", 1),
        ("P3", "Department", 0),
    ):
        family._add("place", id=key, label=key, type=kind, approximate=approximate)
    found = read_places(family.tree)["places"]
    said = [(one["approximate"], one["wide"]) for one in found]
    assert said == [(False, False), (True, False), (True, True)]


@pytest.mark.parametrize(
    ("label", "region", "country", "wide"),
    [
        ("Limousin, France", "Limousin", "France", True),
        ("France", None, "France", True),
        ("Norge", None, "Norvège", True),
        ("Québec, Québec, Canada", "Québec", "Canada", False),
        ("Valbrume, Limousin, France", "Limousin", "France", False),
        ("Valbrume", None, None, False),
        ("", None, None, False),
    ],
)
def test_a_region_or_a_country_without_its_type(family, label, region, country, wide):
    family._add("place", id="P1", label=label, region=region, country=country)
    (place,) = read_places(family.tree)["places"]
    assert (place["wide"], place["approximate"]) == (wide, wide)
    # A village that has the name of a region: its type says better.
    family.tree.execute("UPDATE place SET type = 'Village'")
    assert not read_places(family.tree)["places"][0]["wide"]


def test_the_names_of_the_time(family):
    family._add("place", id="P1", label="Valbrume, France")
    date = '{"kind": "span", "start": "1793", "stop": "1804"}'
    family._add("place_name", place="P1", value="Valbrume")
    family._add(
        "place_name",
        place="P1",
        position=1,
        value="Val-Libre",
        language="fr",
        date=date,
    )
    (place,) = read_places(family.tree)["places"]
    assert place["names"] == [
        {"name": "Valbrume", "language": "", "date": ""},
        {"name": "Val-Libre", "language": "fr", "date": "1793 – 1804"},
    ]


def test_events_come_in_the_order_they_happened(family):
    family.person("Ada")
    family._add("place", id="P1", label="Valbrume")
    for kind, date in (
        ("Census", None),
        ("Burial", ("about", "1851")),
        ("Birth", "1849"),
        ("Death", "1850"),
        ("Will", ("before", "1840")),
    ):
        family.event(kind, date, person="Ada")
    family.tree.execute("UPDATE event SET place = 'P1'")
    found = [one["type"] for one in read_places(family.tree)["events"]]
    assert found == ["Will", "Birth", "Death", "Burial", "Census"]


def test_long_country_is_cut(family):
    family._add("place", id="P1", label="Valbrume", country="c" * 600)
    (place,) = read_places(family.tree)["places"]
    assert len(place["country"]) == 501


def test_a_very_long_text_is_cut_everywhere(family):
    long = "é" * 5000
    family.person("Ada")
    family._add("place", id="P1", label=long, region=long, country=long)
    family._add("place_name", place="P1", value=long, language=long)
    family.event(long, "1850", person="Ada")
    family.tree.execute("UPDATE event SET place = 'P1', description = ?", (long,))
    family.tree.execute("UPDATE participant SET role = ?", (long,))
    assert len(json.dumps(read_places(family.tree), ensure_ascii=False)) < 8 * 600
