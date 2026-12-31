"""The invented family must keep the cases that the real one has."""

import gzip
import xml.etree.ElementTree as ET
from collections import Counter

import pytest
from build_family import FAMILY, MEDIA, build

NS = "{http://gramps-project.org/xml/1.7.2/}"


@pytest.fixture(scope="module")
def export():
    return ET.fromstring(gzip.decompress(FAMILY.read_bytes()))  # noqa: S314


@pytest.fixture(scope="module")
def ancestors(export):
    """The number of places each ancestor takes, one generation after the other."""
    parents = {}
    for family in export.iter(f"{NS}family"):
        couple = [family.find(NS + role) for role in ("father", "mother")]
        for child in family.iter(f"{NS}childref"):
            parents.setdefault(child.get("hlink"), []).extend(
                parent.get("hlink") for parent in couple if parent is not None
            )
    generations = [Counter([export.find(f"{NS}people").get("home")])]
    while generations[-1]:
        above = Counter()
        for person, places in generations[-1].items():
            for parent in parents.get(person, []):
                above[parent] += places
        generations.append(above)
    return generations[:-1]


def values(export, attribute):
    return {e.get(attribute) for e in export.iter() if e.get(attribute)}


def test_the_file_is_the_one_the_script_writes():
    assert gzip.decompress(FAMILY.read_bytes()) == build()


def test_twelve_generations_and_a_marriage_between_cousins(ancestors):
    assert len(ancestors) >= 12
    assert max(ancestors[4].values()) == 1
    assert max(ancestors[5].values()) == 2


def test_every_link_leads_somewhere(export):
    assert values(export, "hlink") <= values(export, "handle")


def test_dates_of_every_kind(export):
    assert {"Julian", "French Republican"} <= values(export, "cformat")
    assert values(export, "quality") == {"estimated", "calculated"}
    assert {"about", "before", "after"} <= {
        date.get("type") for date in export.iter(f"{NS}dateval")
    }
    for kind in ("daterange", "datespan", "datestr"):
        assert export.find(f".//{NS}{kind}") is not None


def test_names_parents_and_proofs_of_every_kind(export):
    people = list(export.iter(f"{NS}person"))
    assert any(len(person.findall(f"{NS}name")) > 1 for person in people)
    assert any(person.find(f"{NS}name") is None for person in people)
    known = {
        tuple(family.find(NS + role) is not None for role in ("father", "mother"))
        for family in export.iter(f"{NS}family")
    }
    assert known == {(True, True), (True, False), (False, True), (False, False)}
    assert {c.text for c in export.iter(f"{NS}confidence")} == set("01234")
    assert export.find(f".//{NS}childref/{NS}citationref") is not None


def test_places_in_four_countries_some_without_coordinates(export):
    places = list(export.iter(f"{NS}placeobj"))
    countries = {p.findtext(f"{NS}ptitle").split(", ")[-1] for p in places}
    assert countries == {"France", "Irlande", "Norvège", "Portugal"}
    assert {p.find(f"{NS}coord") is None for p in places} == {True, False}
    assert export.find(f".//{NS}placeref") is None


def test_documents_and_notes_on_every_kind_of_record(export):
    for kind in ("person", "family", "event", "source", "citation"):
        assert export.find(f".//{NS}{kind}/{NS}objref") is not None, kind
        assert export.find(f".//{NS}{kind}/{NS}noteref") is not None, kind
    paths = {file.get("src") for file in export.iter(f"{NS}file")}
    drawn = {str(f.relative_to(MEDIA)) for f in MEDIA.rglob("*") if f.is_file()}
    assert paths - drawn == {"actes/acte_perdu.jpg"}
    assert drawn <= paths
