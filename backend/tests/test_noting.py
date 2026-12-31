"""What a model notes on a page: only what the text says, and nothing is lost unsaid."""

import pytest
from test_cutting import BANDS, line, merge, said
from test_deciphering import answer, understand

from geneacine import deciphering, noting

FACT = {
    "qui": "Donatien Tisserel",
    "homonyme": False,
    "fait": "Condamné à trois ans de prison pour vol",
    "passage": "condamné à trois ans de prison pour vol",
    "contexte": "Le jugement est du 3 mai 1866.",
    "annee": 1866,
    "sorte": "justice",
    "comme": "sans_objet",
}
LINES = (
    "Le trois mai 1866, Donatien Tisserel,",
    "journalier, a été Condamné à trois ans",
    "de prison, pour vol ; engagé volontaire",
    "au bataillon d’Afrique.",
)


def read(*facts, left=(), lines=LINES, **more):
    """The answer of a model about these lines."""
    told = [FACT | one for one in facts]
    lines = [{"texte": text, "doutes": []} for text in lines]
    return answer(*lines, faits=told, ecartes=[*left], **more)


def test_a_fact_is_tied_to_the_lines_that_say_it():
    volunteer = {
        "fait": "Engagé volontaire",
        "passage": "engagé volontaire au bataillon d'Afrique",
        "sorte": "guerre",
        "comme": "volontaire",
    }
    found = understand(read(volunteer, {}))
    # In the order of the page, whatever the lines, the capitals and the commas.
    assert [(one["title"], one["line"], one["last"]) for one in found["facts"]] == [
        (FACT["fait"], 1, 2),
        ("Engagé volontaire", 2, 3),
    ]
    assert [one["status"] for one in found["facts"]] == ["sans_objet", "volontaire"]
    assert found["left"] == []


@pytest.mark.parametrize(
    "said",
    [
        {"passage": "condamné à dix ans de prison pour vol"},
        {"passage": "a été"},
        {"passage": ""},
        # Not the middle of a word.
        {"passage": "damné à trois ans"},
        {"passage": "Le trois mai 1866 condamné"},
        {"fait": " "},
    ],
)
def test_a_fact_whose_words_are_not_in_the_text_is_refused_and_counted(said):
    found = understand(read(said, {}))
    assert [one["title"] for one in found["facts"]] == [FACT["fait"]]
    (refused,) = found["left"]
    assert refused["refused"] and refused["why"] == noting.NOT_THERE
    assert refused["what"] == (
        said.get("fait", FACT["fait"]).strip() or FACT["passage"]
    )


def test_what_the_model_leaves_out_is_kept_with_its_reason():
    left = {"quoi": "Un parti", "raison": "Le nom est\n mal lu."}
    found = understand(read(left=[left]))
    assert (found["facts"], found["left"]) == (
        [],
        [{"what": "Un parti", "why": "Le nom est mal lu.", "refused": False}],
    )


@pytest.mark.parametrize(
    "said",
    [
        answer(faits=None),
        answer(faits={}),
        answer(faits=["x"]),
        answer(ecartes=["x"]),
        answer(ecartes=[{"quoi": 3, "raison": ""}]),
        read(*[{}] * (noting.MOST_NOTED + 1)),
        *(
            read(one)
            for one in (
                {"sorte": "ragot"},
                {"comme": "nazi"},
                {"comme": ["membre"]},
                {"annee": "1866"},
                {"annee": True},
                {"homonyme": None},
                {"qui": 3},
                {"contexte": ["x"]},
            )
        ),
        {key: one for key, one in answer().items() if key != "faits"},
    ],
)
def test_another_shape_is_refused(said):
    assert understand(said) is None


def test_what_is_too_long_is_cut_and_what_does_not_show_is_removed():
    found = understand(
        read({"fait": "vol " * 500, "contexte": "x\u202e" * 5000, "annee": 12})
    )
    (one,) = found["facts"]
    assert len(one["title"]) <= noting.MOST_TITLE
    assert len(one["context"]) <= noting.MOST_CONTEXT and "\u202e" not in one["context"]
    assert one["year"] == 0


def test_a_text_made_to_be_slow_is_not():
    lines = ["a " * 500] * 400
    found = understand(read(*[{"passage": "a " * 499 + "abcd"}] * 50, lines=lines))
    assert len(found["left"]) == 50


# A page read in parts


def fact(title, words, kind="justice"):
    return {"title": title, "words": words, "kind": kind}


def noted(facts, *lines, left=()):
    answer = said(("Jugement", *lines)) if lines else said(found="vide")
    placed, _ = noting.place(answer["acts"], facts)
    return answer | {"facts": placed, "left": [*left]}


def test_the_parts_of_a_page_give_each_fact_once_and_lose_none():
    theft, flight = "condamné pour vol", "déclaré déserteur"
    mute = {"what": "Un surnom", "why": "Mal lu.", "refused": False}
    whole = noted(
        [fact("Condamné pour vol", theft), fact("Mort au bagne", "mort au bagne")],
        line("condamné pour vol", 35, 38),
        line("mort au bagne", 90, 93),
        left=[mute],
    )
    top = noted([fact("Condamné pour vol", theft)], line(theft, 35, 38), left=[mute])
    middle = noted(
        [fact("Condamné pour vol", theft), fact("Déserteur", flight, "guerre")],
        line(theft, 35, 38),
        line(flight, 50, 53),
    )
    bottom = noted([], line("mort au bogne", 90, 93))
    found = merge(BANDS, [top, middle, bottom], whole)
    assert [(one["title"], one["line"]) for one in found["facts"]] == [
        ("Condamné pour vol", 0),
        ("Déserteur", 1),
    ]
    # From closer, the word is another one: it is said, and not lost.
    lost = {"what": "Mort au bagne", "why": noting.LOST, "refused": True}
    assert found["left"] == [mute, lost]


def test_two_facts_of_one_line_are_two():
    one = line("condamné pour vol et pour désertion", 10, 13)
    both = [
        fact("Condamné pour vol", "condamné pour vol"),
        fact("Condamné pour désertion", "pour désertion"),
    ]
    found = merge(BANDS, [noted(both, one), noted([]), noted([])])
    assert len(found["facts"]) == 2


def test_similar_facts_across_bands_keep_the_person_and_the_full_charge():
    words = "condamné à trois ans de prison pour vol"
    first = fact("Condamné à trois ans de prison", words) | {"who": FACT["qui"]}
    second = first | {"who": "Firmin Tisserel"}
    full = first | {"title": FACT["fait"]}
    same = line(words, 35, 38)
    found = merge(BANDS, [noted([first], same), noted([second, full], same), noted([])])
    assert [one["who"] for one in found["facts"]] == [
        first["who"],
        second["who"],
        first["who"],
    ]


def test_a_refused_fact_still_counts_for_confidentiality_after_merging():
    refused = understand(read({"passage": "des mots absents"}))
    found = merge(BANDS, [refused, noted([]), noted([])])
    assert found["withheld"][0]["who"] == FACT["qui"]


def test_a_page_begun_before_facts_were_noted_has_none():
    old = said(("Acte", line("condamné pour vol", 10, 13)))
    assert "facts" not in merge(BANDS, [old, old, old], old)


def test_a_word_cut_at_the_end_of_a_line_is_found_whole_or_as_it_is_written():
    lines = "Barnabé Valombre, condamné à cinq ans de tra-", "vaux forcés pour vol"
    for cut in ("travaux", "tra- vaux"):
        words = f"condamné à cinq ans de {cut} forcés pour vol"
        found = understand(read({"passage": words}, lines=lines))
        assert [(one["line"], one["last"]) for one in found["facts"]] == [(0, 1)], cut
        assert found["left"] == []


def test_too_many_facts_never_lose_the_page():
    """A war memorial names more soldiers than anybody would read."""
    left = [{"quoi": f"Soldat {n}", "raison": "Il y en a trop"} for n in range(150)]
    found = understand(read(*[{}] * 60, left=left))
    assert found["acts"] and len(found["facts"]) == noting.MOST_FACTS
    # What is not shown is counted, and still holds the document back.
    assert len(found["left"]) == noting.MOST_LEFT + 1
    assert found["left"][-1] == noting.count_unsaid(60)
    kept = [one["what"] for one in found["withheld"] if "what" in one]
    assert kept[0] == "Soldat 100" and len(kept) == 60


def test_twenty_years_are_not_two_and_not_guilty_is_not_guilty():
    for one, other in (
        ("Condamné à 20 ans de prison", "Condamné à 2 ans de prison"),
        ("N’est pas condamné pour vol", "Condamné pour vol"),
        ("Membre de la SS", "Membre de la Milice"),
        ("Un an de prison", "Deux ans de prison"),
        ("Soldat au 2e zouaves", "Soldat au 3e zouaves"),
    ):
        assert not noting.is_told(noting.stems(one), noting.stems(other))


@pytest.mark.parametrize(
    ("said", "named"),
    [
        ("Barnabé Valombre, tisserand", True),
        ("Nom : VALOMBRE\nPrénoms : Barnabé", True),
        ("Nom : VALOMBRE Prénoms : Barnabé Surnoms : néant", True),
        ("Nom de famille Valombre ; Prénom Barnabé", True),
        ("Barnabé Valom-\nbre", True),
        ("Nom : Valombre\nPrénoms : Firmin, fils de Barnabé", False),
        # One more first name can be somebody else.
        ("Nom : Valombre\nPrénoms : Barnabé Louis", False),
        # Two forms on a page: nobody knows which lines go together.
        ("Nom : Valombre Prénoms : Firmin\nNom : Tisserel Prénoms : Barnabé", False),
        ("Barnabé Tisserel et Firmin Valombre", False),
        ("Barnabé Valombreuse", False),
    ],
)
def test_a_name_is_together_or_on_the_two_lines_of_a_form(said, named):
    act = noting.Act([{"text": text} for text in said.split("\n")])
    assert act.names("Barnabé Valombre") is named


def test_a_fact_told_by_two_bands_is_told_once_and_loses_no_word():
    words = "condamné pour vol"
    first = fact("Condamné pour vol", words) | {"context": "Avec Firmin."}
    second = first | {"context": "Avec Zéphyr."}
    same = line(words, 35, 38)
    found = merge(BANDS, [noted([first], same), noted([second], same), noted([])])
    assert [one["context"] for one in found["facts"]] == ["Avec Firmin."]
    assert {"cut": "Avec Zéphyr."} in found["withheld"]


def test_two_words_cut_two_ways_are_one_passage():
    lines = "Condamné à Saint-", "Pierre aux tra-", "vaux forcés"
    words = "condamné à Saint-Pierre aux travaux forcés"
    (one,) = understand(read({"passage": words}, lines=lines))["facts"]
    assert (one["line"], one["last"]) == (0, 2)


def test_a_year_in_a_title_does_not_make_it_another_fact():
    title = {"title": "Condamné pour vol en 1866", "year": 1866}
    assert noting.is_told(noting.stems_of(title), noting.stems("Condamné pour vol"))


SEEN = "Zéphyr Valombre"


@pytest.mark.parametrize(
    "said",
    [
        {"titre": f"Acte de {SEEN}", "etat": "illisible", "actes": []},
        {"resume": f"Il s’agit de {SEEN}.", "etat": "rien_ecrit"},
        {"ecartes": [{"quoi": f"Une condamnation de {SEEN}", "raison": ""}]},
        {"manque": f"Le nom de {SEEN}", "etat": "lue"},
        {"langue": SEEN},
        {"etat": "rien_ecrit", "actes": answer({"texte": SEEN})["actes"]},
        {
            "actes": answer({"repere": f"Signature, tout en bas, à droite, de {SEEN}"})[
                "actes"
            ]
        },
    ],
)
def test_whoever_is_only_named_in_what_is_dropped_is_still_known(said):
    """Alone, then as a band that gives no line, or beside another title."""
    band = understand(answer() | said)
    whole = understand(answer(titre="Acte", resume="Un acte."))
    empty = understand(answer(etat="rien_ecrit", actes=[]))
    for found in (
        band,
        merge(BANDS, [band, empty, empty], whole),
        merge(BANDS, [whole, band, empty], whole),
        deciphering.with_dropped(whole, [band]),
    ):
        assert SEEN in "\n".join(deciphering._words(found))


def test_a_whole_text_is_dropped_even_when_it_is_a_part_of_another():
    """Alone, a name can be somebody else than inside a longer one."""
    whole = understand(answer(titre="Acte de Barnabé Valombreuse"))
    found = deciphering.with_dropped(whole, [whole | {"title": "Barnabé Valombre"}])
    assert found["withheld"][-1] == {"cut": "Barnabé Valombre"}


def test_the_line_that_a_wider_band_replaces_is_kept_too():
    narrow, wide = line("Zéphyr Valom", 36, 37), line("Zoé Valombre", 36, 39)
    found = merge(BANDS, [noted([], narrow), noted([], wide), noted([])])
    assert [one["text"] for one in found["acts"][0]["lines"]] == ["Zoé Valombre"]
    assert "Zéphyr Valom" in "\n".join(deciphering._words(found))
