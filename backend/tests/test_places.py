import pytest

from geneacine.places import locate


@pytest.mark.parametrize(
    ("label", "region", "country"),
    [
        ("Valbrume, Haute-Vienne, Limousin, France", "Limousin", "France"),
        ("Valbrume, 87000, , limousin, FRANCE", "Limousin", "France"),
        # A département is not a region, and the region is not deduced from it.
        ("Valbrume, Haute-Vienne, France", None, "France"),
        ("Eldrevåg, Vestland, Norway", "Vestland", "Norvège"),
        ("Eldrevåg, 5700, Norvège", None, "Norvège"),
        ("Eldrevåg, Norvège", None, "Norvège"),
        # The farm of a village that has its own label.
        ("Ferme du haut, Eldrevåg, Norvège", None, "Norvège"),
        # States of the time: the country is the one of today.
        ("Pietrabruna, Campanie, Royaume d'Italie", "Campanie", "Italie"),
        ("Aïn Zerga, Oranais, Algérie Française, France", "Oranais", "Algérie"),
        ("Aïn Zerga, Algérie française, France", None, "Algérie"),
        ("Horní Ves, Bohême, Tchécoslovaquie", "Bohême", "République tchèque"),
        ("Horná Ves, Slovaquie, Tchécoslovaquie", None, "Slovaquie"),
        ("Tchécoslovaquie", None, None),
        ("Portugal", None, "Portugal"),
        ("Valbrume, Haute-Vienne", None, None),
        ("Valbrume", None, None),
        ("", None, None),
    ],
)
def test_only_what_the_label_says(label, region, country):
    assert locate(label, towns={"Eldrevåg"}) == (region, country)
