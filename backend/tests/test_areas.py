import json
from datetime import date as Day
from pathlib import Path

import pytest

from geneacine import areas
from geneacine.areas import COUNTRIES, FORMER, GROUPS, HISTORY, REGIONS, find_area
from geneacine.places import COUNTRIES as KNOWN
from geneacine.places import locate

FETCHED = Path(areas.__file__).with_name("region_names.json")


def find(label, first=None, last=None):
    region, country = locate(label, set())
    return find_area(label, region, country, first, last)


@pytest.mark.parametrize(
    ("label", "name", "region", "group"),
    [
        ("Valbrume, Haute-Vienne, Limousin, France", "Limousin", None, "du Centre"),
        # A label often stops at the département, or says the region of today.
        ("Valbrume, Haute-Vienne, France", "Limousin", None, "du Centre"),
        ("Valbrume, Bas-Rhin, Grand Est, France", "Alsace", None, "de l'Est"),
        ("Valbrume, Grand Est, France", "Grand Est", None, "de l'Est"),
        ("Valbrume, Côtes-du-Nord, France", "Bretagne", None, "de l'Ouest"),
        ("Bretagne, France", "Bretagne", None, "de l'Ouest"),
        # A town that has the name of a département, elsewhere.
        ("Vienne, Isère, France", "Rhône-Alpes", None, "du Sud-Est"),
        ("Le Haut, Vienne, Isère, France", "Rhône-Alpes", None, "du Sud-Est"),
        ("Valbrume, Haute-Savoie, France", "Savoie", "Rhône-Alpes", "du Sud-Est"),
    ],
)
def test_the_region_of_a_french_label(label, name, region, group):
    found = find(label)
    assert (found.name, found.region) == (name, region or name)
    assert GROUPS[found.group] == f"France {group}"
    assert not found.vague


@pytest.mark.parametrize("label", ["France", "Valbrume, France", "Vienne, France"])
def test_a_country_of_several_regions_is_vague(label):
    found = find(label)
    assert (found.name, found.region, found.vague) == ("France", None, True)
    assert GROUPS[found.group] == "France"


@pytest.mark.parametrize(
    ("label", "name", "country"),
    [
        ("Ballymorrin, County Clare, Irlande", "Munster", "Irlande"),
        ("Isfjelden, Nordland, Norvège", "Nordland", "Norvège"),
        ("Caerfen, Pays de Galles", "Pays de Galles", "Royaume-Uni"),
        ("Caerfen, Wales, United Kingdom", "Pays de Galles", "Royaume-Uni"),
        # Not in the names: as the label says.
        ("Vila Pedralmar, Alentejo, Portugal", "Alentejo", "Portugal"),
        # A small country is its own region, and the rest of the world has no table.
        ("Dorvange, Redange, Luxembourg", "Luxembourg", "Luxembourg"),
        ("Pinecreek, Ontario, Canada", "Canada", "Canada"),
    ],
)
def test_the_same_everywhere(label, name, country):
    found = find(label)
    assert (found.name, found.country, found.vague) == (name, country, False)


def test_the_rest_of_the_world_is_apart():
    assert GROUPS[find("Pinecreek, Ontario, Canada").group] == GROUPS[-1]


@pytest.mark.parametrize(
    ("first", "last", "name", "cultures"),
    [
        ("1850-01-01", "1850-12-31", "Prusse-Orientale", "allemande mazurienne"),
        (None, "1700-01-01", "Prusse-Orientale", "allemande mazurienne"),
        ("1945-08-01", "1945-08-01", "Prusse-Orientale", "allemande mazurienne"),
        ("1945-08-02", "1945-08-02", "Varmie-Mazurie", "polonaise"),
        # The time does not decide: the region of today, and all that it may be.
        (
            "1940-01-01",
            "1950-12-31",
            "Varmie-Mazurie",
            "allemande mazurienne polonaise",
        ),
        (None, None, "Varmie-Mazurie", "allemande mazurienne polonaise"),
    ],
)
def test_an_area_has_the_name_and_the_cultures_of_its_time(first, last, name, cultures):
    found = find("Dorvenau, Varmie-Mazurie, Pologne", first, last)
    assert (found.name, found.region) == (name, "Varmie-Mazurie")
    assert found.cultures == tuple(cultures.split())
    assert found.sources


def test_a_mixed_place_tells_its_cultures():
    label = "Dorfalm, Bolzano, Trentin-Haut-Adige, Italie"
    assert find(label, "1930-01-01", "1930-12-31").cultures == (
        "tyrolienne",
        "italienne",
        "ladine",
    )
    before = find(label, "1880-01-01", "1880-12-31")
    assert (before.name, before.cultures) == ("Haut-Adige", ("tyrolienne",))


def test_the_time_of_a_whole_country():
    label = "Aïn Zerga, Oranais, Algérie française, France"
    found = find(label, "1900-01-01", "1900-12-31")
    assert (found.name, found.country) == ("Oranais", "Algérie")
    assert found.cultures == ("algérienne", "européenne d’Algérie")
    assert find(label, "1970-01-01", "1970-12-31").cultures == ("algérienne",)
    assert find("Dorval, Estonie", "1930-01-01", "1930-12-31").cultures == (
        "estonienne",
        "allemande",
        "russe",
    )
    assert find("Dorval, Estonie", "1960-01-01", "1960-12-31").cultures == (
        "estonienne",
        "russe",
    )


def test_historical_periods_follow_their_treaties(monkeypatch, tmp_path):
    names = tmp_path / "names.json"
    names.write_text(
        json.dumps(
            {
                "tr34": [None, "Marval"],
                "roct": [None, "Nordmar"],
                "ua43": [None, "Sudmar"],
                "gra": [None, "Estmar"],
                "hr15": [None, "Dalmar"],
            }
        )
    )
    monkeypatch.setattr(areas, "NAMES", names)
    assert find("Dorf, Marval, Turquie", "1930-01-01", "1930-12-31").cultures == (
        "turque",
        "grecque",
        "arménienne",
    )
    assert find("Dorf, Nordmar, Roumanie", "1930-01-01", "1930-12-31").cultures == (
        "roumaine",
        "turque",
        "bulgare",
    )
    assert find("Dorf, Nordmar, Roumanie", "1950-01-01", "1950-12-31").cultures == (
        "roumaine",
        "turque",
    )
    assert find("Dorf, Sudmar, Ukraine", "1965-01-01", "1965-12-31").cultures == (
        "russe",
        "ukrainienne",
    )
    assert find("Dorf, Sudmar, Ukraine", "1995-01-01", "1995-12-31").cultures == (
        "tatare",
        "russe",
        "ukrainienne",
    )
    assert find("Dorf, Estmar, Grèce", "1910-01-01", "1910-12-31").cultures == (
        "grecque",
        "bulgare",
        "turque",
    )
    assert find("Dorf, Estmar, Grèce", "1930-01-01", "1930-12-31").cultures == (
        "grecque",
        "turque",
    )
    assert find("Dorf, Dalmar, Croatie", "1930-01-01", "1930-12-31").cultures == ()


@pytest.mark.parametrize("written", [None, '{"itbz": [null, "Dor'])
def test_without_the_names_the_label_is_said_as_it_is(monkeypatch, tmp_path, written):
    monkeypatch.setattr(areas, "NAMES", tmp_path / "none.json")
    if written:
        areas.NAMES.write_text(written)
    assert not areas.has_names()
    assert find("Valbrume, Haute-Vienne, Limousin, France").name == "Limousin"
    found = find("Dorvenau, Varmie-Mazurie, Pologne", "1850-01-01", "1850-12-31")
    assert (found.name, found.cultures) == ("Varmie-Mazurie", ())
    assert find("Caerfen, Pays de Galles").name == "Royaume-Uni"


def test_the_table_holds_together():
    assert len(set(GROUPS)) == len(GROUPS)
    assert {*COUNTRIES, *REGIONS} < {*GROUPS}
    known = {name for line in KNOWN.splitlines() for name in line.split("|")}
    assert {*areas._COUNTRIES} <= known
    codes = [code for where, *_ in HISTORY for code in where.split()]
    assert len(set(codes)) == len(codes)
    for where, sources, *eras in HISTORY:
        assert sources and all(sources), where
        # Dated and in order, up to now.
        untils = [era.until for era in eras]
        assert untils.pop() is None, where
        assert untils == sorted(untils) and all(map(Day.fromisoformat, untils)), where
        assert all(era.cultures for era in eras), where


@pytest.mark.skipif(not FETCHED.exists(), reason="scripts/region_names.sh was not run")
def test_every_code_of_the_table_has_a_name():
    units = areas.read_regions(FETCHED).units
    countries = {code for code, *_ in areas._COUNTRIES.values()}
    codes = {code for where, *_ in HISTORY for code in where.split()}
    codes |= {
        code
        for where in (*REGIONS.values(), *FORMER.values())
        for code in where.split()
    }
    assert codes - countries <= {*units}
