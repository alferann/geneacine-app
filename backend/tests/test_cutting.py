"""A page read in parts that lie over each other is one text, without a line twice."""

import pytest

from geneacine.cutting import cut
from geneacine.cutting import merge as merge_parts


def line(text, top, bottom, left=5, right=95, **more):
    place = [left, top, right, bottom]
    said = {"text": text, "translation": text, "landmark": "", "place": place}
    return said | {"doubts": []} | more


def said(*acts, found="lue", missing="", title="", summary=""):
    acts = [{"title": title, "lines": [*lines]} for title, *lines in acts]
    told = {"language": "français", "title": title, "summary": summary}
    return told | {"acts": acts, "found": found, "missing": missing}


BANDS, QUARTERS = cut(False, 0), cut(True, 0)
NOTHING = said(found="vide")


def merge(parts, answers, whole=NOTHING):
    return merge_parts(parts, answers, whole)


def texts(found):
    return [[one["text"] for one in act["lines"]] for act in found["acts"]]


@pytest.mark.parametrize("two_pages", [False, True])
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_the_parts_hold_all_of_the_page(two_pages, turn):
    parts = [one["part"] for one in cut(two_pages, turn)]
    assert len(parts) <= 4
    for x in range(1, 100, 3):
        for y in range(1, 100, 3):
            assert any(a < x < c and b < y < d for a, b, c, d in parts), (x, y)
    # What is read first is at the top for who reads it turned.
    left, top, *_ = parts[0]
    corner = {0: (0, 0), 90: (0, 100), 180: (100, 100), 270: (100, 0)}[turn]
    first = parts[0]
    assert (first[0 if corner[0] == 0 else 2], first[1 if corner[1] == 0 else 3]) == (
        corner
    ), (left, top)


def test_an_act_cut_by_the_edge_is_one_and_its_line_the_whole_one():
    half = line("Hilaire Valom", 36, 37.5)
    top = said(("Mariage", line("L’an mil sept cent", 10, 13), half))
    middle = said(
        ("Suite", line("Hilaire Valombre", 36, 39), line("tisserand", 40, 43)),
        ("Baptême", line("Le même jour", 50, 53)),
    )
    bottom = said(("Baptême", line("Le même jour", 50.4, 53.2), line("fut", 70, 73)))
    found = merge(BANDS, [top, middle, bottom])
    assert texts(found) == [
        ["L’an mil sept cent", "Hilaire Valombre", "tisserand"],
        ["Le même jour", "fut"],
    ]
    assert [act["title"] for act in found["acts"]] == ["Mariage", "Baptême"]
    assert (found["found"], found["missing"]) == ("lue", "")


def test_the_title_is_that_of_the_page_seen_at_once():
    parts = [
        said(("Acte", line("Un", 10, 13)), title="Haut", summary="Un acte."),
        said(("Acte", line("Deux", 50, 53)), summary="Un autre."),
        NOTHING,
    ]
    whole = said(found="incomplete", title="Deux actes", summary="Tout.")
    found = merge(BANDS, parts, whole)
    assert (found["title"], found["summary"]) == ("Deux actes", "Tout.")
    # It gave none: what each part says is better than nothing.
    found = merge(BANDS, parts)
    assert (found["title"], found["summary"]) == ("Haut", "Un acte. Un autre.")


def test_a_landmark_stays_on_the_larger_of_two_lines():
    half = line("Hilaire Valom", 36, 37.5, landmark="le défunt")
    whole = line("Hilaire Valombre", 36, 39)
    for one, other in ((half, whole), (whole, half)):
        found = merge(BANDS, [said(("", {**one})), said(("", {**other})), NOTHING])
        ((kept,),) = (act["lines"] for act in found["acts"])
        assert (kept["text"], kept["landmark"]) == ("Hilaire Valombre", "le défunt")


def test_lines_that_only_look_alike_both_stay():
    one, other = line("ditto", 32, 34), line("ditto", 34.5, 36.5)
    found = merge(BANDS, [said(("Liste", one, other)), said(("", one, other)), NOTHING])
    assert texts(found) == [["ditto", "ditto"]]
    # In the same place, and nothing in common: the model lost its way, not the words.
    away = said(("", line("Zélie Quatrevignes", 32, 34)))
    found = merge(BANDS, [said(("", line("mil huit cent", 32, 34))), away, NOTHING])
    assert sum(texts(found), []) == ["mil huit cent", "Zélie Quatrevignes"]
    # Without a place, only the very same words are.
    lost = [line(text, 0, 0, place=None) for text in ("un", "un", "deux")]
    found = merge(BANDS, [said(("", lost[0])), said(("", *lost[1:])), NOTHING])
    assert texts(found) == [["un", "deux"]]


def test_the_page_beside_begins_an_act_of_its_own():
    end = line("devant nous notaire", 20, 23, 5, 50)
    # The end of the lines of the page before is seen too.
    seen = line("notaire", 20, 23, 47, 50)
    found = merge(
        QUARTERS,
        [
            said(("Contrat", end)),
            NOTHING,
            said(("Quittance", seen, line("Reçu", 10, 13, 55, 95))),
            NOTHING,
        ],
    )
    assert texts(found) == [["devant nous notaire"], ["Reçu"]]


def test_what_is_not_there_is_said():
    ok = said(("", line("L’an", 10, 13)))
    dense = said(("", line("mil", 40, 43)), found="incomplete", missing="la marge")
    found = merge(BANDS, [ok, dense, said(found="illisible")])
    assert found["found"] == "incomplete"
    assert found["missing"] == "le milieu de la page (la marge), le bas de la page"
    assert merge(BANDS, [NOTHING] * 3)["found"] == "vide"


def test_empty_bands_do_not_erase_the_partial_reading():
    whole = said(("Acte", line("L’an", 10, 13)), found="incomplete", missing="le bas")
    for band in (NOTHING, said(found="illisible")):
        assert merge(BANDS, [band] * 3, whole) == whole
