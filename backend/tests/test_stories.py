from time import process_time

import pytest

from geneacine.dates import bounds
from geneacine.stories import (
    Event,
    Place,
    Story,
    Who,
    in_words,
    read_when,
    say_place,
    tell_doubt,
)

ANSELME = Who(0, "Anselme", "Anselme Tisserel", "M")
ROSE = Who(1, "Rose", "Rose Brisevent", "F")
SOMEBODY = Who(2, "Camille", "Camille Tisserel", "U")
NOBODY = Who(3, "", "", "F")
VALBRUME = (0, "Valbrume, Haute-Vienne, France", False)
ORLINE = (1, "Sainte-Orline, Corrèze, France", False)


def happens(kind, date="1853", place=None, said="", number=0, proof="prouve"):
    """A date is a year, a day, or a whole date as it was recorded."""
    date = {"kind": "exact", "start": date} if isinstance(date, str) else date
    when, sure = read_when(date)
    place = place and Place.read(*place)
    return Event(number, kind, *bounds(date), sure, when, place, said, proof)


def read(pieces):
    """As the page shows it."""
    return "".join(
        one if isinstance(one, str) else one.get("text") or one.get("said") or "<type>"
        for one in pieces
    )


def tell(*events, heroes=(ANSELME,), **more):
    story = Story(*heroes)
    for event in events:
        story.add(event, [], **more)
    return [read(one["pieces"]) for one in story.sentences]


def test_what_comes_from_the_tree_is_never_a_text_of_ours():
    story = Story(ANSELME)
    story.add(happens("Birth", place=VALBRUME, number=7), [])
    story.add(happens("Marriage", "1881", VALBRUME, number=9), [], ROSE)
    assert story.sentences == [
        {
            "event": 7,
            "pieces": [
                "En 1853, ",
                {"person": 0, "text": "Anselme"},
                " naît à ",
                {"place": 0, "text": "Valbrume"},
                ".",
            ],
        },
        {
            "event": 9,
            "pieces": [
                "Vingt-huit ans plus tard, il y épouse ",
                {"person": 1, "text": "Rose Brisevent"},
                ".",
            ],
        },
    ]


@pytest.mark.parametrize(
    ("hero", "birth", "baptism", "again"),
    [
        (ANSELME, "Anselme naît", "il est baptisé", "il est inhumé"),
        (ROSE, "Rose naît", "elle est baptisée", "elle est inhumée"),
        (SOMEBODY, "Camille naît", "Camille est baptisé(e)", "Camille est inhumé(e)"),
        (NOBODY, "cette personne naît", "elle est baptisée", "elle est inhumée"),
    ],
)
def test_the_words_agree_with_them(hero, birth, baptism, again):
    assert tell(
        happens("Birth", "1853-03-02"),
        happens("Baptism", "1853-03-05"),
        happens("Burial", {"kind": "about", "start": "1920"}),
        heroes=[hero],
    ) == [
        f"Le 2 mars 1853, {birth}.",
        f"Le 5 mars 1853, {baptism}.",
        f"Vers 1920, {again}.",
    ]


@pytest.mark.parametrize("sex", ["M", "F", "U"])
def test_a_person_without_a_name_is_feminine_in_french(sex):
    said = tell(happens("Baptism"), heroes=[Who(0, "", "", sex)])
    assert said == ["En 1853, cette personne est baptisée."]


@pytest.mark.parametrize(
    ("heroes", "names", "again", "agreed"),
    [
        ((ANSELME, ROSE), "Anselme et Rose", "ils", "s"),
        ((ROSE, NOBODY), "Rose et cette personne", "elles", "es"),
        ((SOMEBODY, ROSE), "Camille et Rose", "Camille et Rose", "(e)s"),
    ],
)
def test_a_couple(heroes, names, again, agreed):
    said = tell(
        happens("Marriage", "1881-05-03", VALBRUME),
        happens("Census", "1886-05-03", VALBRUME),
        happens("Divorce", "1890"),
        heroes=heroes,
    )
    assert said == [
        f"Le 3 mai 1881, {names} se marient à Valbrume.",
        f"Cinq ans plus tard, {again} y sont recensé{agreed}.",
        f"En 1890, {again} divorcent.",
    ]


@pytest.mark.parametrize(
    ("child", "proof", "said"),
    [
        (SOMEBODY, "prouve", "leur enfant Camille naît"),
        (ANSELME, "connu", "leur fils Anselme naît"),
        (ROSE, "probable", "leur fille Rose (lien probable) naît"),
        (NOBODY, "sans_source", "leur fille (lien sans source) naît"),
        (ANSELME, "recit", "leur fils Anselme (lien connu par un récit) naît"),
    ],
)
def test_a_child_and_what_the_link_is_worth(child, proof, said):
    story = Story(ANSELME, ROSE)
    story.add(happens("Birth", "1882"), [], child=(child, proof))
    assert read(story.sentences[0]["pieces"]) == f"En 1882, {said}."


@pytest.mark.parametrize(
    ("first", "then", "said"),
    [
        ("1853", "1854", "Un an plus tard"),
        ("1853", "1853", "La même année"),
        ("1853-03-02", "1853", "La même année"),
        ("1853", "1853-03-02", "Le 2 mars 1853"),
        ("1853-03-02", "1853-03-02", "Le même jour"),
        # The birthday counts, and an unknown month may change the number.
        ("1853-12-20", "1881-12-19", "Vingt-sept ans plus tard"),
        ("1853-12-20", "1881-12-20", "Vingt-huit ans plus tard"),
        ("1853-03", "1881-05", "Vingt-huit ans plus tard"),
        ("1853-03", "1881-03", "En mars 1881"),
        ("1853-12-20", "1881", "En 1881"),
        ("1853-12-20", "1854-01-05", "Le 5 janvier 1854"),
        # Back in time, or too long for a life.
        ("1853", "1840", "En 1840"),
        ("1753", "1853", "En 1853"),
        # What is not sure is never counted from, nor to.
        ({"kind": "about", "start": "1853"}, "1881", "En 1881"),
        ("1853", {"kind": "about", "start": "1881"}, "Vers 1881"),
        ("1853", {"kind": "before", "start": "1881"}, "Avant 1881"),
        ("1853", {"kind": "after", "start": "1881-02-03"}, "Après le 3 février 1881"),
        (
            "1853",
            {"kind": "between", "start": "1881", "stop": "1885"},
            "Entre 1881 et 1885",
        ),
        ("1853", {"kind": "span", "start": "1881", "stop": "1885"}, "De 1881 à 1885"),
        (
            "1853",
            {"kind": "exact", "start": "1881", "quality": "estimated"},
            "En 1881 (estimé)",
        ),
        (
            {"kind": "exact", "start": "1853", "quality": "calculated"},
            "1881",
            "En 1881",
        ),
        (
            {"kind": "exact", "start": "1753", "newyear": "Mar25"},
            "1781",
            "En 1781",
        ),
        # A republican year is in two of ours.
        (
            {"kind": "exact", "start": "2", "calendar": "republican"},
            "1821",
            "En 1821",
        ),
    ],
)
def test_years_are_only_counted_between_sure_dates(first, then, said):
    _, second = tell(happens("Birth", first), happens("Death", then))
    assert second == f"{said}, il meurt."


def test_one_date_out_of_two_is_written():
    years = ("1850", "1860", "1870", "1880")
    said = tell(*(happens("Census", year) for year in years))
    assert [one.split(",")[0] for one in said] == [
        "En 1850",
        "Dix ans plus tard",
        "En 1870",
        "Dix ans plus tard",
    ]


def test_versions_that_disagree_are_told_together():
    story = Story(ANSELME)
    other = happens("Birth", {"kind": "about", "start": "1855"}, ORLINE, number=2)
    story.add(happens("Birth", "1853", VALBRUME, number=1), [other])
    story.add(happens("Baptism", "1854", ORLINE, number=3), [])
    assert [(one["event"], read(one["pieces"])) for one in story.sentences] == [
        (1, "En 1853, Anselme naît à Valbrume."),
        (2, "Selon une autre version, c’est vers 1855, à Sainte-Orline."),
        # Nobody knows which one to count from, nor where "y" would be.
        (3, "En 1854, il est baptisé à Sainte-Orline."),
    ]


def test_there_is_only_said_right_after_the_place():
    region = (2, "Limousin, France", True)
    assert tell(
        happens("Birth", "1850", VALBRUME),
        happens("Marriage", "1870", VALBRUME),
        happens("Will", "1880"),
        happens("Residence", "1885", VALBRUME),
        happens("Residence", "1890", region),
        happens("Death", "1900", region),
    ) == [
        "En 1850, Anselme naît à Valbrume.",
        "Vingt ans plus tard, il s’y marie.",
        "En 1880, il fait son testament.",
        "Cinq ans plus tard, il habite à Valbrume.",
        "En 1890, il habite (Limousin).",
        "Dix ans plus tard, il meurt (Limousin).",
    ]


@pytest.mark.parametrize(
    ("label", "said"),
    [
        ("Valbrume, France", "à Valbrume"),
        ("Le Bourg-Brumeux, France", "au Bourg-Brumeux"),
        ("les Orlines", "aux Orlines"),
        ("La Brumaie", "à La Brumaie"),
        ("L’Orline", "à L’Orline"),
        ("Château-Brume", "à Château-Brume"),
        ("Le", "à Le"),
        # The right word is not sure: none is better than a wrong one.
        ("Moulin de Valbrume, Valbrume", "(Moulin de Valbrume)"),
        ("12 rue Haute, Valbrume", "(12 rue Haute)"),
        ("Maternité de Valbrume, Valbrume", "(Maternité de Valbrume)"),
        ("Clinique des Brumes, Valbrume", "(Clinique des Brumes)"),
        ("Couvent des Orlines, Valbrume", "(Couvent des Orlines)"),
        ("La Clinique des Brumes, Valbrume", "(La Clinique des Brumes)"),
        ("L'Hôpital de Valbrume", "(L'Hôpital de Valbrume)"),
        ("Au Moulin, Valbrume", "(Au Moulin)"),
        ("La Souterraine, Creuse", "à La Souterraine"),
        ("L’Isle-Jourdain, Vienne", "à L’Isle-Jourdain"),
        ("près du pont", "(près du pont)"),
        ("?", "(?)"),
        (", ,", "(, ,)"),
    ],
)
def test_the_word_before_a_place(label, said):
    assert "".join(say_place(label, False)).strip() == said


def test_the_words_of_the_tree_are_quoted():
    story = Story(ANSELME)
    story.add(happens("Occupation", "1880", VALBRUME, "<b>Meunier</b>"), [])
    story.add(happens("Traversée", "1890", said="Arrivée par bateau"), [])
    story.add(happens("Occupation", "1895"), [])
    story.add(happens("Emigration", "1896", VALBRUME), [])
    assert [read(one["pieces"]) for one in story.sentences] == [
        "En 1880, Anselme a pour métier « <b>Meunier</b> » à Valbrume.",
        "Dix ans plus tard, l’arbre note pour lui : <type>, « Arrivée par bateau ».",
        "En 1895, l’arbre note pour lui : <type>.",
        # Left from there, or gone there: nobody knows.
        "Un an plus tard, il émigre (Valbrume).",
    ]
    assert {"said": "<b>Meunier</b>"} in story.sentences[0]["pieces"]
    assert {"type": "Traversée"} in story.sentences[1]["pieces"]


def test_who_is_named_how():
    def named(**person):
        return Who.read(0, {"sex": "F"} | person)[1:3]

    assert named(given="Marie Rose", call="Rose", surname="Aubin") == (
        "Rose",
        "Marie Rose Aubin",
    )
    assert named(given="Marie Rose", surname="?") == ("Marie", "Marie Rose ?")
    assert named(given="?", surname="Aubin") == ("? Aubin", "? Aubin")
    assert named(given="?", surname="?") == named() == ("", "")
    assert len(named(given="x" * 500)[0]) < 130


def test_a_link_that_does_not_hold():
    assert read(tell_doubt("sans_source", ROSE, ANSELME)) == (
        "Le lien avec la famille tient à un maillon sans source, entre Rose Brisevent"
        " et Anselme Tisserel."
    )
    # Nobody would know who is who.
    assert read(tell_doubt("recit", ROSE, ROSE)).endswith(
        "entre Rose Brisevent et son parent, Rose Brisevent."
    )
    assert read(tell_doubt("probable", NOBODY, None)) == (
        "Le lien avec la famille tient à un maillon seulement probable, entre une"
        " personne inconnue et ses frères et sœurs."
    )


@pytest.mark.parametrize(
    ("number", "said"),
    [
        (1, "un"),
        (16, "seize"),
        (17, "dix-sept"),
        (21, "vingt et un"),
        (28, "vingt-huit"),
        (30, "trente"),
        (61, "soixante et un"),
        (70, "soixante-dix"),
        (71, "soixante et onze"),
        (77, "soixante-dix-sept"),
        (80, "quatre-vingts"),
        (81, "quatre-vingt-un"),
        (90, "quatre-vingt-dix"),
        (91, "quatre-vingt-onze"),
        (99, "quatre-vingt-dix-neuf"),
    ],
)
def test_numbers_in_words(number, said):
    assert in_words(number) == said


def test_a_fact_that_nothing_proves_is_not_told_as_sure():
    facts = [
        happens("Birth", place=VALBRUME, proof="probable"),
        happens("Census", "1870", proof="recit"),
        happens("Death", "1900", proof="sans_source"),
    ]
    assert tell(*facts) == [
        "En 1853, Anselme naît à Valbrume (probable).",
        "Dix-sept ans plus tard, il est recensé (selon un récit).",
        "En 1900, il meurt.",
    ]


def test_a_job_does_not_say_there():
    facts = [
        happens("Residence", place=VALBRUME),
        happens("Occupation", "1860", VALBRUME, "meunier"),
    ]
    assert tell(*facts)[1].endswith("il a pour métier « meunier » à Valbrume.")


def test_a_place_with_an_endless_name_costs_nothing():
    """To fold one of its letters gives eighteen."""
    name = "\ufdfa" * 500
    start = process_time()
    for _ in range(2000):
        say_place(name, False)
    assert process_time() - start < 0.5
