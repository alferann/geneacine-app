"""The page of the register that one can read: two records of the invented family.

draw_media.py draws them, and add_research.py says what a model would have read there.
They agree with the tree: Hilaire is the great-grandfather of Anselme.
"""

SIZE = (1000, 1400)
HEADING = "Valbrume, 1753 et 1754"
# Where a line starts and ends, in pixels.
MARGIN, WHOLE, SHORT, SIGNED = (40, 215), (280, 920), (280, 680), (690, 920)
HEIGHT = 44
# Under its title, each line: its row, where it is, what is written, the same in the
# French of today, then what is not sure with the other reading.
ACTS = {
    "Sépulture d’Hilaire Valombre": [
        (0, MARGIN, "Sepulture", "Sépulture"),
        (1, MARGIN, "H. Valombre", "H. Valombre"),
        (
            *(0, WHOLE, "L’an mil sept cent cinquante trois et le quinze"),
            "L’an 1753 et le 15",
        ),
        (
            *(1, WHOLE, "avril a esté inhumé au cimetiere de ce lieu"),
            "avril a été inhumé au cimetière de ce village",
        ),
        (
            *(2, WHOLE, "Hilaire Valombre, meusnier, aagé d’environ"),
            "Hilaire Valombre, meunier, âgé d’environ",
        ),
        (
            *(3, WHOLE, "quatre vingt trois ans, veuf de Zélie Quatrevignes,"),
            "83 ans, veuf de Zélie Quatrevignes,",
            ("Zélie", "Julie"),
        ),
        (
            *(4, WHOLE, "decedé le jour d’hier muny des sacremens."),
            "décédé hier, muni des sacrements.",
            ("hier", "huy"),
        ),
        (
            *(5, WHOLE, "Presens Anselme Valombre, tisserand, son fils,"),
            "Présents : Anselme Valombre, tisserand, son fils,",
        ),
        (
            *(6, WHOLE, "et Barnabé Valombre, son petit fils, qui n’ont"),
            "et Barnabé Valombre, son petit-fils, qui n’ont",
        ),
        (7, SHORT, "sceu signer de ce enquis.", "su signer, à notre demande."),
        (
            *(8, SIGNED, "Brisevent, curé", "Brisevent, curé"),
            ("Brisevent", "Boisevent"),
        ),
    ],
    "Baptême d’Anselme Valombre": [
        (11, MARGIN, "Baptesme", "Baptême"),
        (12, MARGIN, "A. Valombre", "A. Valombre"),
        (
            *(11, WHOLE, "Le huitiesme may mil sept cent cinquante quatre"),
            "Le 8 mai 1754",
        ),
        (
            *(12, WHOLE, "a esté baptisé Anselme, né le jour d’hier, fils"),
            "a été baptisé Anselme, né hier, fils",
        ),
        (
            *(13, WHOLE, "legitime de Barnabé Valombre et d’Apolline"),
            "légitime de Barnabé Valombre et d’Apolline",
        ),
        (
            *(14, WHOLE, "Aubépinel, mariés, habitans de cette parroisse."),
            "Aubépinel, mariés, habitants de cette paroisse.",
            ("Aubépinel", "Aubépinet"),
        ),
        (
            *(15, WHOLE, "Le parrain a esté Anselme Valombre, ayeul, et la"),
            "Le parrain a été Anselme Valombre, grand-père, et la",
        ),
        (
            *(16, WHOLE, "marraine Eulalie Lormerai, ayeule de l’enfant,"),
            "marraine Eulalie Lormerai, grand-mère de l’enfant,",
            ("Lormerai", "Lormeroi"),
            ("ayeule", "tante"),
        ),
        (
            *(17, WHOLE, "lesquels n’ont sceu signer de ce enquis."),
            "qui n’ont su signer, à notre demande.",
        ),
        (18, SIGNED, "Brisevent, curé", "Brisevent, curé"),
    ],
}

# What a model would say of the whole page, and on which line it would send the reader
# to each thing, by the first words of that line.
TITLE = "Une sépulture et un baptême chez les Valombre, Valbrume, 1753 et 1754"
SUMMARY = (
    "Hilaire Valombre, meunier d’environ 83 ans, est inhumé le 15 avril 1753 à"
    " Valbrume, en présence de son fils Anselme et de son petit-fils Barnabé. Un an"
    " plus tard, le 8 mai 1754, on baptise Anselme, fils de Barnabé Valombre et"
    " d’Apolline Aubépinel ; son parrain est son grand-père. Personne, dans la famille,"
    " ne sait signer."
)
# What it would note, that the tree cannot tie to anybody, and what it would leave out.
FACTS = [
    {
        "who": "Hilaire Valombre",
        "namesake": False,
        "title": "Meunier mort à environ 83 ans",
        "words": "meusnier, aagé d’environ quatre vingt trois ans",
        "context": "Le curé l’inhume le 15 avril 1753. Il n’écrit pas son âge exact.",
        "year": 1753,
        "kind": "autre",
        "status": "sans_objet",
    }
]
LEFT = [
    {
        "what": "Un baptême le lendemain de la naissance",
        "why": "C’est l’usage à cette époque.",
        "refused": False,
    }
]
LANDMARKS = {
    "L’an mil sept cent": "la date",
    "Hilaire Valombre": "le défunt",
    "quatre vingt trois": "sa femme",
    "Presens Anselme": "les témoins",
    "Le huitiesme may": "la date",
    "a esté baptisé": "l’enfant",
    "legitime de Barnabé": "les parents",
    "Le parrain": "le parrain",
    "marraine Eulalie": "la marraine",
    "Brisevent": "la signature",
}


def landmark_of(text: str) -> str:
    return next((name for at, name in LANDMARKS.items() if text.startswith(at)), "")


def box_of(row: int, where: tuple[int, int]) -> tuple[int, int, int, int]:
    """Left, top, right and bottom, in pixels."""
    top = 190 + row * 52
    return where[0], top, where[1], top + HEIGHT
