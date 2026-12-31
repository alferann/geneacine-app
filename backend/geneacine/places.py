"""The region and the country that the label of a place says, never guessed."""

import re
import unicodedata

COUNTRIES = """
Afghanistan|Afrique du Sud|Albanie|Algérie|Allemagne|Andorre|Angleterre|Angola
Arabie saoudite|Argentine|Arménie|Australie|Autriche|Azerbaïdjan|Bahamas|Bahreïn
Bangladesh|Barbade|Belgique|Belize|Bénin|Bhoutan|Biélorussie|Birmanie|Bolivie
Bosnie-Herzégovine|Botswana|Brésil|Bulgarie|Burkina Faso|Burundi|Cambodge|Cameroun
Canada|Cap-Vert|Centrafrique|Chili|Chine|Chypre|Colombie|Comores|Congo|Corée du Nord
Corée du Sud|Costa Rica|Côte d'Ivoire|Croatie|Cuba|Danemark|Djibouti|Dominique|Écosse
Égypte|Émirats arabes unis|Équateur|Érythrée|Espagne|Estonie|États-Unis|Éthiopie|Fidji
Finlande|France|Gabon|Gambie|Ghana|Grèce|Grenade|Guatemala|Guinée|Guinée-Bissau
Guinée équatoriale|Guyana|Haïti|Honduras|Hongrie|Inde|Indonésie|Irak|Iran|Irlande
Irlande du Nord|Islande|Israël|Italie|Jamaïque|Japon|Jordanie|Kazakhstan|Kenya
Kirghizistan|Kosovo|Koweït|Laos|Lesotho|Lettonie|Liban|Liberia|Libye|Liechtenstein
Lituanie|Luxembourg|Macédoine du Nord|Madagascar|Malaisie|Malawi|Maldives|Mali|Malte
Maroc|Maurice|Mauritanie|Mexique|Moldavie|Monaco|Mongolie|Monténégro|Mozambique
Namibie|Népal|Nicaragua|Niger|Nigeria|Norvège|Nouvelle-Zélande|Oman|Ouganda
Ouzbékistan|Pakistan|Palestine|Panama|Papouasie-Nouvelle-Guinée|Paraguay|Pays-Bas
Pays de Galles|Pérou|Philippines|Pologne|Portugal|Qatar|République dominicaine
République démocratique du Congo|République tchèque|Roumanie|Royaume-Uni|Russie|Rwanda
Saint-Marin|Salvador|Sénégal|Serbie|Seychelles|Sierra Leone|Singapour|Slovaquie
Slovénie|Somalie|Soudan|Soudan du Sud|Sri Lanka|Suède|Suisse|Suriname|Syrie
Tadjikistan|Taïwan|Tanzanie|Tchad|Thaïlande|Togo|Trinité-et-Tobago|Tunisie
Turkménistan|Turquie|Ukraine|Uruguay|Vatican|Venezuela|Viêt Nam|Yémen|Zambie|Zimbabwe
"""  # Géorgie is left out: it is also an American state.
OTHER_NAMES = {
    "Algeria": "Algérie",
    "Austria": "Autriche",
    "Belgium": "Belgique",
    "België": "Belgique",
    "Danmark": "Danemark",
    "Denmark": "Danemark",
    "Deutschland": "Allemagne",
    "England": "Angleterre",
    "España": "Espagne",
    "États-Unis d'Amérique": "États-Unis",
    "Germany": "Allemagne",
    "Ireland": "Irlande",
    "Italia": "Italie",
    "Italy": "Italie",
    "Morocco": "Maroc",
    "Nederland": "Pays-Bas",
    "Netherlands": "Pays-Bas",
    "Norge": "Norvège",
    "Northern Ireland": "Irlande du Nord",
    "Norway": "Norvège",
    "Österreich": "Autriche",
    "Poland": "Pologne",
    "Polska": "Pologne",
    "Regno d'Italia": "Italie",
    "Royaume d'Italie": "Italie",
    "Schweiz": "Suisse",
    "Scotland": "Écosse",
    "Spain": "Espagne",
    "Sverige": "Suède",
    "Sweden": "Suède",
    "Switzerland": "Suisse",
    "Tchéquie": "République tchèque",
    "Tunisia": "Tunisie",
    "United Kingdom": "Royaume-Uni",
    "United States": "États-Unis",
    "USA": "États-Unis",
    "Vietnam": "Viêt Nam",
    "Wales": "Pays de Galles",
}
# What a record of the time adds after the name of a country of today, or of a region
# that lies whole in one: it hides where the place is now.
FORMER_STATES = {
    ("Algérie française", "France"): "Algérie",
    ("Bohême", "Tchécoslovaquie"): "République tchèque",
    ("Moravie", "Tchécoslovaquie"): "République tchèque",
    ("Protectorat français du Maroc", "France"): "Maroc",
    ("Protectorat français de Tunisie", "France"): "Tunisie",
    ("Slovaquie", "Tchécoslovaquie"): "Slovaquie",
}
# In France a label often stops at the département, which is not a region.
FRENCH_REGIONS = """
Alsace|Aquitaine|Auvergne|Auvergne-Rhône-Alpes|Basse-Normandie|Bourgogne
Bourgogne-Franche-Comté|Bretagne|Centre|Centre-Val de Loire|Champagne-Ardenne|Corse
Franche-Comté|Grand Est|Guadeloupe|Guyane|Haute-Normandie|Hauts-de-France|Île-de-France
La Réunion|Languedoc-Roussillon|Limousin|Lorraine|Martinique|Mayotte|Midi-Pyrénées
Nord-Pas-de-Calais|Normandie|Nouvelle-Aquitaine|Occitanie|Pays de la Loire|Picardie
Poitou-Charentes|Provence-Alpes-Côte d'Azur|Rhône-Alpes
"""


def plain(name: str) -> str:
    # No known place is as long, and one letter can become eighteen.
    name = name[:500].replace("’", "'").replace("-", " ")
    letters = unicodedata.normalize("NFKD", name)
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


def _by_plain_name(names: str) -> dict[str, str]:
    return {plain(name): name for name in re.split(r"[|\n]", names) if name}


_COUNTRIES = _by_plain_name(COUNTRIES) | {
    plain(other): name for other, name in OTHER_NAMES.items()
}
_FRENCH_REGIONS = _by_plain_name(FRENCH_REGIONS)
_FORMER_STATES = {
    (plain(name), plain(state)): country
    for (name, state), country in FORMER_STATES.items()
}


def parts(label: str) -> list[str]:
    return [part.strip() for part in label.split(",") if part.strip()]


def is_wide(label: str, region: str | None, country: str | None) -> bool:
    """Whether the label is the one of its whole region or country, not of a point.

    "Québec, Québec, Canada" is a town: the region comes after it.
    """
    first, *after = [plain(name) for name in parts(label)] or [""]
    if country is None or first in after:
        return False
    wide = {plain(name) for name in (region, country) if name}
    return first in wide or _COUNTRIES.get(first) == country


def locate(label: str, towns: set[str]) -> tuple[str | None, str | None]:
    """The region and the country of a label, from the most specific to the widest.

    `towns` are the names that start a detailed label elsewhere: "Farm, Town,
    Country" must not make a region of the town.
    """
    names = parts(label)
    former = _FORMER_STATES.get(tuple(plain(name) for name in names[-2:]))
    if former:
        # "Town, Region, Algérie française, France" reads as "Town, Region, Algérie";
        # Bohemia is itself the region.
        own_name = plain(former) in plain(names[-2])
        kept = names[:-2] if own_name else names[:-1]
        names = [*kept, former]
    country = _COUNTRIES.get(plain(names[-1])) if names else None
    if country is None:
        return None, None
    if country == "France":
        regions = [_FRENCH_REGIONS.get(plain(name)) for name in reversed(names)]
        return next(filter(None, regions), None), country
    region = names[-2] if len(names) > 2 else None
    if region and (region in towns or re.search(r"\d", region)):
        region = None
    return region, country
