"""Which cultural area a birth belongs to: a place and a time, never a surname.

It covers Europe and the Mediterranean in the same way, whatever the tree holds. By
default the area is the region of today. HISTORY only says what changed and what is
mixed, each time with its source. Elsewhere in the world, the area is the country.

Regions are given by their ISO 3166-2 codes. Their names are fetched beside, by
scripts/region_names.sh, which says why; only the former regions of France are here.
"""

import json
import logging
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

from .places import parts, plain

log = logging.getLogger(__name__)
# To be raised with each change of what follows.
VERSION = 2
NAMES = Path(__file__).with_name("region_names.json")

# The large areas, each beside its neighbours: the interface gives them colours in this
# order. The one that is only the name of a country has the births whose region is not
# known, when that country is in several.
GROUPS = """
Îles Britanniques|Scandinavie|Finlande et pays baltes|Belgique, Pays-Bas et Luxembourg
France du Nord|France de l'Ouest|France|France du Centre|France de l'Est
France du Sud-Est|France du Sud-Ouest|Espagne du Nord|Portugal|Espagne|Espagne du Sud
Espagne de l'Est|Maghreb|Italie du Sud|Italie|Italie du Centre|Italie du Nord|Suisse
Allemagne du Sud|Allemagne|Allemagne du Nord|Autriche|République tchèque et Slovaquie
Pologne|Russie, Biélorussie et Ukraine|Caucase|Roumanie et Moldavie|Hongrie
Balkans de l'Ouest|Bulgarie|Grèce et Chypre|Turquie|Proche-Orient|Égypte et Libye
Outre-mer français|Ailleurs dans le monde
""".strip()
GROUPS = [name for name in re.split(r"[|\n]", GROUPS)]
ELSEWHERE = "Ailleurs dans le monde"

# Each country with its code. One after a star is small, or only divided in towns: it is
# its own region.
COUNTRIES = {
    "Îles Britanniques": "Irlande ie|Royaume-Uni gb",
    "Scandinavie": "Danemark dk|Islande* is|Norvège no|Suède se",
    "Finlande et pays baltes": "Estonie* ee|Finlande fi|Lettonie* lv|Lituanie lt",
    "Belgique, Pays-Bas et Luxembourg": "Belgique be|Luxembourg* lu|Pays-Bas nl",
    "France": "France fr",
    "France du Sud-Est": "Monaco* mc",
    "Portugal": "Portugal pt",
    "Espagne": "Espagne es",
    "Espagne de l'Est": "Andorre* ad",
    "Maghreb": "Algérie dz|Maroc ma|Tunisie tn",
    "Italie": "Italie it",
    "Italie du Sud": "Malte* mt",
    "Italie du Centre": "Saint-Marin* sm|Vatican* va",
    "Suisse": "Liechtenstein* li|Suisse ch",
    "Allemagne": "Allemagne de",
    "Autriche": "Autriche at",
    "République tchèque et Slovaquie": "République tchèque cz|Slovaquie sk",
    "Pologne": "Pologne pl",
    "Russie, Biélorussie et Ukraine": "Biélorussie by|Russie ru|Ukraine ua",
    "Caucase": "Arménie* am|Azerbaïdjan* az",
    "Roumanie et Moldavie": "Moldavie* md|Roumanie ro",
    "Hongrie": "Hongrie hu",
    "Balkans de l'Ouest": """
Albanie* al|Bosnie-Herzégovine* ba|Croatie hr|Kosovo* xk|Macédoine du Nord* mk
Monténégro* me|Serbie rs|Slovénie* si
""",
    "Bulgarie": "Bulgarie bg",
    "Grèce et Chypre": "Chypre* cy|Grèce gr",
    "Turquie": "Turquie tr",
    "Proche-Orient": "Israël il|Jordanie jo|Liban lb|Palestine ps|Syrie sy",
    "Égypte et Libye": "Égypte eg|Libye ly",
}
# The nations that places.py takes for countries.
NATIONS = {
    "Angleterre": "gbeng",
    "Écosse": "gbsct",
    "Irlande du Nord": "gbnir",
    "Pays de Galles": "gbwls",
}

# Those of the countries that are in several large areas.
REGIONS = {
    "France du Nord": "frhdf fridf Nord-Pas-de-Calais Picardie",
    "France de l'Ouest": "frbre frnor frpdl Poitou-Charentes",
    "France du Centre": "frcvl Auvergne Limousin",
    "France de l'Est": """
frges frbfc Alsace Bourgogne Champagne-Ardenne Franche-Comté Lorraine
""",
    "France du Sud-Est": "frara frpac fr20r Rhône-Alpes",
    "France du Sud-Ouest": "frnaq frocc Aquitaine Languedoc-Roussillon Midi-Pyrénées",
    "Outre-mer français": "fr971 fr972 fr973 fr974 fr976",
    "Espagne du Nord": "esas escb esga esnc espv esri",
    "Espagne de l'Est": "esct esib esmc esvc",
    "Espagne du Sud": "esan esce escn esml",
    "Italie du Nord": "it21 it23 it25 it32 it34 it36 it42 it45",
    "Italie du Centre": "it52 it55 it57 it62",
    "Italie du Sud": "it65 it67 it72 it75 it77 it78 it82 it88",
    "Allemagne du Nord": "debb debe dehb dehh demv deni desh desn dest",
    "Allemagne du Sud": "debw deby dehe denw derp desl deth",
}

# Until 2015, and most of the labels still say them: the regions of France whose
# départements are now in a wider one.
FORMER = {
    "Alsace": "fr67 fr68",
    "Aquitaine": "fr24 fr33 fr40 fr47 fr64",
    "Auvergne": "fr03 fr15 fr43 fr63",
    "Bourgogne": "fr21 fr58 fr71 fr89",
    "Champagne-Ardenne": "fr08 fr10 fr51 fr52",
    "Franche-Comté": "fr25 fr39 fr70 fr90",
    "Languedoc-Roussillon": "fr11 fr30 fr34 fr48 fr66",
    "Limousin": "fr19 fr23 fr87",
    "Lorraine": "fr54 fr55 fr57 fr88",
    "Midi-Pyrénées": "fr09 fr12 fr31 fr32 fr46 fr65 fr81 fr82",
    "Nord-Pas-de-Calais": "fr59 fr62",
    "Picardie": "fr02 fr60 fr80",
    "Poitou-Charentes": "fr16 fr17 fr79 fr86",
    "Rhône-Alpes": "fr01 fr07 fr26 fr38 fr42 fr69 fr69m fr73 fr74",
}
OTHER_NAMES = {
    "Basse-Normandie": "frnor",
    "Haute-Normandie": "frnor",
    "Centre": "frcvl",
    "Seine": "fridf",
    "Seine-et-Oise": "fridf",
    "Basses-Alpes": "fr04",
    "Basses-Pyrénées": "fr64",
    "Charente-Inférieure": "fr17",
    "Côtes-du-Nord": "fr22",
    "Loire-Inférieure": "fr44",
    "Meurthe": "fr54",
    "Seine-Inférieure": "fr76",
}

# Alone before its country, it is as much a town of another region as a département.
ELSEWHERE_TOO = {"vienne"}


class Era(NamedTuple):
    """Up to the day before `until`. When there are several cultures, a birth there does
    not say which. `name` is the one of the area, when it was not the region."""

    until: str | None
    cultures: str
    name: str | None = None


# A treaty is told by those who signed it, and its day.
CHARTER = (
    "Charte européenne des langues régionales ou minoritaires, 5 novembre 1992,"
    " et déclaration de l’État"
)
LANGUAGES = "B. Cerquiglini, Les langues de la France, rapport au ministre, avril 1999"
ITALIAN_LAW = "Loi italienne n° 482 du 15 décembre 1999 sur les minorités linguistiques"
PARIS_1946 = "Accord entre l’Italie et l’Autriche, 5 septembre 1946"
WITH_GERMANY = "Traité de paix avec l’Allemagne, 28 juin 1919"
WITH_AUSTRIA = "Traité de paix avec l’Autriche, 10 septembre 1919"
WITH_HUNGARY = "Traité de paix avec la Hongrie, 4 juin 1920"
WITH_ITALY = "Traité de paix avec l’Italie, 10 février 1947"
WITH_TURKEY = "Traité de paix avec la Turquie, 24 juillet 1923, articles 37 à 45"
ISLANDS = "Traité de paix avec la Turquie, 24 juillet 1923, article 14"
GRECO_BULGARIAN = "Convention gréco-bulgare d’émigration, 27 novembre 1919"
EXCHANGE = "Convention gréco-turque sur l’échange des populations, 30 janvier 1923"
THREE_POWERS = "Accords de la conférence des Trois Puissances, 2 août 1945"
EVACUATION = (
    "Accords entre le Comité polonais de libération nationale et les républiques"
    " soviétiques d’Ukraine et de Biélorussie, 9 septembre 1944"
)
WITH_SOVIETS = (
    "Traité de paix entre la Pologne, la Russie soviétique et l’Ukraine soviétique,"
    " 18 mars 1921"
)
BULGARIAN = "Traité bulgaro-roumain, 7 septembre 1940"
DANISH_1645 = "Traité de paix entre le Danemark et la Suède, 13 août 1645"
DANISH_1658 = "Traité de paix entre le Danemark et la Suède, 26 février 1658"
SAVOY = "Traité entre la France et le royaume de Sardaigne, 24 mars 1860"
AUSTRIAN = "Traité d’État autrichien, 15 mai 1955, article 7"
SWISS = "Constitution fédérale suisse, article 70, et constitution du canton"
AFTER_WAR = "1945-08-02"

# Where, the sources, then the times in their order. What is said of a region holds for
# all that is in it, unless it has its own line.
HISTORY: list[tuple[str, tuple[str, ...], *tuple[Era, ...]]] = [
    # British Isles
    (
        "gbnir",
        ("Accord du Vendredi saint, 10 avril 1998",),
        Era(None, "irlandaise|britannique"),
    ),
    # Scandinavia, Finland, Baltic states
    (
        "dk83",
        (
            WITH_GERMANY,
            "Déclarations entre l’Allemagne et le Danemark sur les minorités,"
            " 29 mars 1955",
            CHARTER,
        ),
        Era(None, "danoise|allemande"),
    ),
    ("no54", (CHARTER,), Era(None, "norvégienne|same|kvène")),
    ("sebd", (CHARTER,), Era(None, "suédoise|same|finnoise")),
    (
        "sek sem",
        (DANISH_1658,),
        Era("1658-02-26", "danoise"),
        Era(None, "suédoise"),
    ),
    (
        "sen",
        (DANISH_1645, DANISH_1658),
        Era("1658-02-26", "danoise"),
        Era(None, "suédoise"),
    ),
    (
        "sei",
        (DANISH_1645,),
        Era("1645-08-13", "danoise"),
        Era(None, "suédoise"),
    ),
    (
        "sez",
        (DANISH_1645,),
        Era("1645-08-13", "norvégienne"),
        Era(None, "suédoise"),
    ),
    ("fi10", (CHARTER,), Era(None, "finnoise|same")),
    ("fi12 fi18", (CHARTER,), Era(None, "finnoise|suédophone")),
    (
        "ee",
        (
            "Protocole entre l’Allemagne et l’Estonie sur la réinstallation,"
            " 15 octobre 1939",
            "Recensement estonien de 1934",
        ),
        Era("1939-10-15", "estonienne|allemande|russe"),
        Era(None, "estonienne|russe"),
    ),
    (
        "lv",
        (
            "Traité entre l’Allemagne et la Lettonie sur la réinstallation,"
            " 30 octobre 1939",
            "Recensement letton du 12 février 1935",
        ),
        Era("1939-10-30", "lettone|allemande|russe"),
        Era(None, "lettone|russe"),
    ),
    (
        "ltkl",
        (
            WITH_GERMANY,
            "Traité entre l’Allemagne et la Lituanie, 22 mars 1939",
            "Prise de Memel par l’Armée rouge, 28 janvier 1945",
        ),
        Era("1945-01-28", "allemande|lituanienne"),
        Era(None, "lituanienne"),
    ),
    (
        "ltvl",
        ("Traité entre la Pologne et la Lituanie, 26 avril 1994, articles 13 à 17",),
        Era(None, "lituanienne|polonaise"),
    ),
    # Belgium
    (
        "bebru",
        ("Lois linguistiques belges de 1962 et 1963",),
        Era(None, "flamande|francophone"),
    ),
    ("bewlg", (WITH_GERMANY,), Era(None, "wallonne|germanophone")),
    # France
    (
        "fr59",
        ("Traité de paix entre la France et l’Espagne, 2 mai 1668", LANGUAGES),
        Era(None, "flamande|picarde"),
    ),
    ("fr57", (LANGUAGES,), Era(None, "lorraine romane|lorraine francique")),
    (
        "fr44",
        ("Décret n° 2727 du 30 juin 1941",),
        Era("1941-06-30", "bretonne", "Bretagne"),
        Era(None, "bretonne|ligérienne"),
    ),
    (
        "fr73 fr74",
        (SAVOY,),
        Era(None, "savoyarde", "Savoie"),
    ),
    ("fr06", (SAVOY,), Era(None, "niçoise|provençale")),
    ("fr64", (LANGUAGES,), Era(None, "basque|béarnaise")),
    (
        "fr66",
        ("Traité de paix entre la France et l’Espagne, 7 novembre 1659", LANGUAGES),
        Era(None, "catalane", "Roussillon"),
    ),
    # Spain
    (
        "esvc",
        ("Loi valencienne 4/1983 du 23 novembre 1983 sur l’usage du valencien",),
        Era(None, "valencienne|castillane"),
    ),
    (
        "esnc",
        ("Loi forale 18/1986 du 15 décembre 1986 sur le basque",),
        Era(None, "basque|castillane"),
    ),
    # Italy
    (
        "it32",
        (WITH_AUSTRIA, PARIS_1946, ITALIAN_LAW),
        Era(None, "tyrolienne|italienne|ladine"),
    ),
    (
        "itbz",
        (WITH_AUSTRIA, PARIS_1946, ITALIAN_LAW),
        Era("1919-09-10", "tyrolienne", "Haut-Adige"),
        Era(None, "tyrolienne|italienne|ladine", "Haut-Adige"),
    ),
    ("ittn", (ITALIAN_LAW,), Era(None, "italienne|ladine")),
    ("it36", (ITALIAN_LAW,), Era(None, "frioulane|italienne|slovène")),
    ("it23", (ITALIAN_LAW,), Era(None, "francoprovençale|italienne")),
    # Switzerland, Germany, Austria
    ("chbe", (SWISS,), Era(None, "alémanique|romande")),
    ("chfr chvs", (SWISS,), Era(None, "romande|alémanique")),
    ("chgr", (SWISS,), Era(None, "alémanique|romanche|italophone")),
    (
        "desh",
        (
            "Traité de paix entre le Danemark, l’Autriche et la Prusse,"
            " 30 octobre 1864",
            CHARTER,
        ),
        Era(None, "allemande|danoise|frisonne"),
    ),
    (
        "at1",
        (WITH_HUNGARY, AUSTRIAN, CHARTER),
        Era(None, "autrichienne|croate|hongroise"),
    ),
    ("at2", (AUSTRIAN,), Era(None, "autrichienne|slovène")),
    # Czech Republic, Slovakia
    (
        "cz10 cz31 cz32 cz41 cz42 cz51 cz52 cz53 cz64 cz71",
        (WITH_AUSTRIA, THREE_POWERS),
        Era(AFTER_WAR, "tchèque|allemande"),
        Era(None, "tchèque"),
    ),
    (
        "cz80",
        (
            WITH_AUSTRIA,
            "Décision de la Conférence des ambassadeurs entre la Pologne et la"
            " Tchécoslovaquie, 28 juillet 1920",
            THREE_POWERS,
            CHARTER,
        ),
        Era(AFTER_WAR, "tchèque|allemande|polonaise"),
        Era(None, "tchèque|polonaise"),
    ),
    (
        "skbc skbl skki skni skta",
        (WITH_HUNGARY, CHARTER),
        Era(None, "slovaque|hongroise"),
    ),
    ("skpv", (CHARTER,), Era(None, "slovaque|ruthène")),
    # Poland
    ("pl02", (THREE_POWERS,), Era(AFTER_WAR, "allemande"), Era(None, "polonaise")),
    (
        "pl08",
        (THREE_POWERS,),
        Era(AFTER_WAR, "allemande", "Brandebourg oriental"),
        Era(None, "polonaise"),
    ),
    (
        "pl32",
        (THREE_POWERS,),
        Era(AFTER_WAR, "allemande", "Poméranie allemande"),
        Era(None, "polonaise"),
    ),
    (
        "pl28",
        (WITH_GERMANY, THREE_POWERS),
        Era(AFTER_WAR, "allemande|mazurienne", "Prusse-Orientale"),
        Era(None, "polonaise"),
    ),
    (
        "pl16 pl24",
        (WITH_GERMANY, THREE_POWERS, CHARTER),
        Era(None, "polonaise|allemande"),
    ),
    (
        "pl22",
        (WITH_GERMANY, THREE_POWERS, CHARTER),
        Era(AFTER_WAR, "polonaise|cachoube|allemande"),
        Era(None, "polonaise|cachoube"),
    ),
    (
        "pl04 pl30",
        (WITH_GERMANY, THREE_POWERS),
        Era(AFTER_WAR, "polonaise|allemande"),
        Era(None, "polonaise"),
    ),
    (
        "pl18",
        (
            EVACUATION,
            "Déportation des Ukrainiens et Lemkos de Pologne, 28 avril 1947",
        ),
        Era("1948-01-01", "polonaise|ukrainienne|ruthène"),
        Era(None, "polonaise"),
    ),
    # Russia, Belarus, Ukraine
    (
        "rukgd",
        (THREE_POWERS,),
        Era(AFTER_WAR, "allemande", "Prusse-Orientale"),
        Era(None, "russe"),
    ),
    (
        "rukr",
        (
            "Loi de la république de Carélie sur les langues carélienne, vepse et"
            " finnoise, 2004",
        ),
        Era(None, "russe|carélienne|finnoise"),
    ),
    ("bybr byhr", (WITH_SOVIETS, EVACUATION), Era(None, "biélorusse|polonaise")),
    (
        "ua07 ua26 ua46 ua56 ua61",
        (WITH_SOVIETS, EVACUATION),
        Era("1947-01-01", "ukrainienne|polonaise"),
        Era(None, "ukrainienne"),
    ),
    (
        "ua21",
        (
            "Traité des minorités avec la Tchécoslovaquie, 10 septembre 1919,"
            " articles 10 à 13",
            CHARTER,
        ),
        Era(None, "ukrainienne|ruthène|hongroise"),
    ),
    ("ua77", (WITH_AUSTRIA, CHARTER), Era(None, "ukrainienne|roumaine")),
    (
        "ua40 ua43",
        (
            "Déportation des Tatars de Crimée, 18 mai 1944",
            "Déclaration du Soviet suprême de l’URSS sur les peuples déportés,"
            " 14 novembre 1989",
        ),
        Era("1944-05-18", "tatare|russe|ukrainienne"),
        Era("1989-11-14", "russe|ukrainienne"),
        Era(None, "tatare|russe|ukrainienne"),
    ),
    # Romania, Hungary's neighbours, the Balkans
    (
        "roab robn robv rohd roms rosb roar rocs rotm",
        (WITH_HUNGARY, CHARTER),
        Era(None, "roumaine|hongroise|allemande"),
    ),
    (
        "robh rocj rocv rohr romm rosj rosm",
        (WITH_HUNGARY, CHARTER),
        Era(None, "roumaine|hongroise"),
    ),
    ("rosv", (WITH_AUSTRIA, CHARTER), Era(None, "roumaine|ukrainienne|allemande")),
    (
        "roct rotl",
        (BULGARIAN, CHARTER),
        Era("1940-09-07", "roumaine|turque|bulgare"),
        Era(None, "roumaine|turque"),
    ),
    (
        "bg08 bg19",
        (BULGARIAN,),
        Era("1940-09-07", "bulgare|roumaine|turque"),
        Era(None, "bulgare|turque"),
    ),
    (
        "bg09 bg17 bg25 bg27",
        ("Traité de paix avec la Bulgarie, 27 novembre 1919, articles 49 à 57",),
        Era(None, "bulgare|turque"),
    ),
    ("hr18", (WITH_ITALY, CHARTER), Era(None, "croate|italienne")),
    (
        "hr08 hr13",
        (
            "Traité entre l’Italie et le royaume des Serbes, Croates et Slovènes,"
            " 12 novembre 1920",
            "Traité entre l’Italie et le royaume des Serbes, Croates et Slovènes,"
            " 27 janvier 1924",
            WITH_ITALY,
        ),
        Era("1947-02-10", "croate|italienne"),
        Era(None, "croate"),
    ),
    (
        "rsvo",
        (
            WITH_HUNGARY,
            "Décision yougoslave sur les biens allemands, 21 novembre 1944",
            CHARTER,
        ),
        Era("1944-11-21", "serbe|hongroise|allemande"),
        Era(None, "serbe|hongroise"),
    ),
    (
        "ba",
        ("Accord de paix en Bosnie-Herzégovine, 14 décembre 1995, annexe 4",),
        Era(None, "bosniaque|serbe|croate"),
    ),
    (
        "xk",
        ("Constitution du Kosovo, 2008, article 5",),
        Era(None, "albanaise|serbe"),
    ),
    (
        "mk",
        ("Accord-cadre macédonien, 13 août 2001",),
        Era(None, "macédonienne|albanaise"),
    ),
    # Greece, Cyprus, Turkey
    (
        "gra",
        (GRECO_BULGARIAN, EXCHANGE, WITH_TURKEY),
        Era("1923-01-30", "grecque|bulgare|turque"),
        Era(None, "grecque|turque"),
    ),
    (
        "grb grc",
        (GRECO_BULGARIAN, EXCHANGE),
        Era("1923-01-30", "grecque|bulgare|turque"),
        Era(None, "grecque"),
    ),
    ("grm", (EXCHANGE,), Era("1923-01-30", "grecque|turque"), Era(None, "grecque")),
    ("cy", ("Constitution de Chypre, 1960",), Era(None, "grecque|turque")),
    (
        "tr09 tr10 tr16 tr22 tr28 tr35 tr39 tr45 tr48 tr52 tr55 tr59 tr61",
        (EXCHANGE,),
        Era("1923-01-30", "turque|grecque"),
        Era(None, "turque"),
    ),
    ("tr17", (EXCHANGE, ISLANDS), Era(None, "turque|grecque")),
    (
        "tr34",
        (EXCHANGE, WITH_TURKEY),
        Era(None, "turque|grecque|arménienne"),
    ),
    (
        "tr13 tr21 tr23 tr25 tr49 tr58 tr65",
        ("Loi ottomane de déportation, 27 mai 1915",),
        Era("1915-05-27", "arménienne|turque|kurde"),
        Era(None, "turque|kurde"),
    ),
    (
        "tr31",
        ("Accord franco-turc du 23 juin 1939",),
        Era(None, "turque|arabe"),
    ),
    # South and east of the Mediterranean
    (
        "dz",
        (
            "Conquête française, 5 juillet 1830",
            "Accords franco-algériens, 18 mars 1962",
        ),
        Era("1830-07-05", "algérienne"),
        Era("1962-07-05", "algérienne|européenne d’Algérie"),
        Era(None, "algérienne"),
    ),
    (
        "ma",
        ("Traité du protectorat français, 30 mars 1912", "Indépendance, 2 mars 1956"),
        Era("1912-03-30", "marocaine"),
        Era("1956-03-02", "marocaine|européenne du Maroc"),
        Era(None, "marocaine"),
    ),
    (
        "tn",
        ("Traité du protectorat français, 12 mai 1881", "Indépendance, 20 mars 1956"),
        Era("1881-05-12", "tunisienne"),
        Era("1956-03-20", "tunisienne|européenne de Tunisie"),
        Era(None, "tunisienne"),
    ),
    (
        "ly",
        (
            "Traité entre l’Italie et l’Empire ottoman, 18 octobre 1912",
            "Expulsion des Italiens, 1970",
        ),
        Era("1912-10-18", "libyenne"),
        Era("1971-01-01", "libyenne|italienne"),
        Era(None, "libyenne"),
    ),
    (
        "il",
        ("Résolution 181 des Nations unies, 29 novembre 1947",),
        Era(None, "juive|arabe"),
    ),
]


class Area(NamedTuple):
    """`name` is said, and two areas of the same country and name are the same."""

    name: str
    country: str
    region: str | None
    # The place of its large area in GROUPS.
    group: int
    # Only the country is known, and it has several regions.
    vague: bool
    cultures: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()


class Unit(NamedTuple):
    name: str
    inside: str | None


# "Voïvodie de Basse-Silésie" is only "Basse-Silésie"; "Pays de Galles" stays whole.
KINDS = """
apskritis|comitat|communauté|comté|district|gouvernorat|județ|kraï|oblast|préfecture
province|raion|région|république|subdivision|ville métropolitaine|voblast|voïvodie
canton|wilaya
""".strip().replace("\n", "|")
TITLE = re.compile(
    rf"(?:{KINDS})(?: autonome| forale)? (?:de la |de l’|des |de |du |d’)", re.I
)


def _shown(name: str) -> str:
    name = TITLE.sub("", re.sub(r" \(.*\)$", "", name), count=1)
    return name[:1].upper() + name[1:]


class Regions:
    """The regions, and all the names that a label can give them."""

    def __init__(self, names: dict[str, list]):
        self.named = bool(names)
        self.units: dict[str, Unit] = {}
        self.codes: dict[tuple[str, str], list[str]] = {}
        for code, (inside, *said) in names.items():
            self._add(code, _shown(said[0]), inside, _shown(said[0]), *said)
        for name, codes in FORMER.items():
            there = [code for code in codes.split() if code in self.units]
            # Beside its départements, not under the first one.
            wider = self.units[there[0]].inside if there else None
            self._add(name, name, wider, name)
            for code in there:
                self.units[code] = self.units[code]._replace(inside=name)
        for name, code in OTHER_NAMES.items():
            if code in self.units:
                self._name(code, name)

    def _add(self, code: str, name: str, inside: str | None, *said: str) -> None:
        self.units[code] = Unit(name, inside)
        for one in said:
            self._name(code, one)

    def _name(self, code: str, name: str) -> None:
        country = "fr" if code in FORMER else code[:2]
        codes = self.codes.setdefault((country, plain(name)), [])
        if code not in codes:
            codes.append(code)

    def above(self, code: str | None) -> list[str]:
        """It, then what it is in, up to the widest."""
        found = []
        while code:
            found.append(code)
            code = self.units[code].inside if code in self.units else None
        return found

    def is_region(self, code: str) -> bool:
        return code in FORMER or self.units[code].inside is None

    def find(self, country: str, label: str) -> str | None:
        """The most precise one that a label names, from the widest."""
        found = None
        names = [plain(name) for name in parts(label)]
        for at in range(len(names) - 1, -1, -1):
            if not at and names[at] in ELSEWHERE_TOO and found is None:
                break
            codes = self.codes.get((country, names[at]), ())
            for code in sorted(codes, key=lambda code: (len(self.above(code)), code)):
                # A town often has the name of its province.
                if found is None or found in self.above(code)[1:]:
                    found = code
        return found


@cache
def read_regions(file: Path) -> Regions:
    try:
        names = json.loads(file.read_text())
    except (FileNotFoundError, ValueError):
        log.warning("No names for the regions: run scripts/region_names.sh")
        names = {}
    return Regions(names)


def has_names() -> bool:
    return read_regions(NAMES).named


def _by_name() -> dict[str, tuple[str, int, bool]]:
    found = {}
    for group, countries in COUNTRIES.items():
        for one in re.split(r"[|\n]", countries.strip()):
            name, code = one.rsplit(" ", 1)
            found[name.rstrip("*")] = code, GROUPS.index(group), name.endswith("*")
    return found


_COUNTRIES = _by_name()
_GROUPS = {
    code: GROUPS.index(group)
    for group, codes in REGIONS.items()
    for code in codes.split()
}
_HISTORY = {code: said for codes, *said in HISTORY for code in codes.split()}


def find_area(
    label: str, region: str | None, country: str, first: str | None, last: str | None
) -> Area:
    """The area of a place, for somebody born there between these two days.

    `region` and `country` are those that places.locate() found in the label.
    """
    nation = NATIONS.get(country)
    if nation:
        country = "Royaume-Uni"
    if country not in _COUNTRIES:
        return Area(country, country, None, GROUPS.index(ELSEWHERE), False)
    code, group, whole = _COUNTRIES[country]
    regions = read_regions(NAMES)
    unit = None if whole else regions.find(code, label) or nation
    above = [one for one in regions.above(unit) if one in regions.units]
    # A part of a region counts for it.
    named = next((one for one in above if regions.is_region(one)), None)
    if named:
        region = regions.units[named].name
    elif whole:
        region = None
    default = region or country
    group = next((_GROUPS[one] for one in above if one in _GROUPS), group)
    area = Area(default, country, region, group, not (region or whole))
    said = next((_HISTORY[one] for one in (*above, code) if one in _HISTORY), None)
    if said is None:
        return area
    sources, *eras = said
    known, start = [], ""
    for era in eras:
        if (last or "9999") >= start and (not era.until or (first or "") < era.until):
            known.append(era)
        start = era.until or ""
    names = {era.name or default for era in known}
    cultures = dict.fromkeys(one for era in known for one in era.cultures.split("|"))
    return area._replace(
        # When its time does not decide, only the region of today is sure.
        name=names.pop() if len(names) == 1 else default,
        cultures=tuple(cultures),
        sources=sources,
    )
