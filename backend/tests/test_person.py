"""The panel of somebody, on small invented trees and on the whole invented family."""

import json
from time import process_time

import pytest
from add_proofs import MILLER, NAMESAKE, WEAVER, add_proofs
from build_family import FAMILY
from test_living import TODAY

from geneacine.importing import import_gramps
from geneacine.person import PATHS, SHOWN, read_person


def panel(family, key="Ada"):
    return read_person(family.tree, key, TODAY)


def said(events, *names):
    return [tuple(event[name] for name in names) for event in events]


def titles(found):
    return [one["title"] for one in found["documents"]]


def ids(people):
    return [one["id"] for one in people]


# The answer of the server


def test_the_panel_of_the_miller(client, data):
    import_gramps(data, FAMILY)
    add_proofs(data)
    add_proofs(data)
    answer = client.get("/api/person", params={"id": MILLER})
    assert answer.headers["cache-control"] == "no-store"
    found = answer.json()
    birth, other, wedding, _, census, death = found["events"]
    assert (birth["proof"], birth["date"]) == ("prouve", "14 février 1901")
    assert other["other"] and (other["type"], other["date"]) == ("Birth", "1898")
    assert wedding["people"][0]["surname"] == "Tisserel"
    assert titles(census) == [
        "Livret de famille",
        "Page de registre paroissial",
        "Recensement, page double",
    ]
    assert census["place"].startswith("Valbrume, ")
    assert death["proof"] == "recit"
    assert said(found["leads"]["events"], "type") == [("Military Service",)]
    assert found["documents"] == [
        {"id": "O0001", "title": "La famille devant la maison", "missing": False}
    ]
    assert found["presumed"] is None
    # A record that was judged unreliable says so.
    assert {
        one["page"]: one["doubtful"]
        for source in found["sources"]
        for one in source["citations"]
    } == {"1936, page 12, ménage 31": False, "Naissances 1901, vue 81": True}
    assert len(found["notes"]) == 2
    # The one on the whole register is under it.
    census_source, register = found["sources"]
    assert census_source["notes"] == []
    (note,) = register["notes"]
    assert note["preformatted"] and "la grande roue" in note["text"]
    assert [one["partner"]["given"] for one in found["family"]["unions"]] == [
        "Apolline",
        "?",
    ]

    weaver = client.get("/api/person", params={"id": WEAVER}).json()
    assert said(weaver["leads"]["people"], "id", "as") == [(NAMESAKE, "father")]
    assert "Pedra-Mar" in weaver["leads"]["people"][0]["surname"]
    assert ids(weaver["family"]["parents"]) != [NAMESAKE]


# In parts, which run side by side.
@pytest.mark.parametrize("part", range(4))
def test_everybody_has_a_panel(client, data, part):
    import_gramps(data, FAMILY)
    add_proofs(data)
    everybody = client.get("/api/search").json()["people"]
    assert len(everybody) == 291
    for one in everybody[part::4]:
        assert client.get("/api/person", params={"id": one["id"]}).status_code == 200


def test_somebody_unknown_and_no_tree(client, data):
    for _ in range(2):
        answer = client.get("/api/person", params={"id": "I1' OR 1=1"})
        assert answer.status_code == 404
        assert answer.json() == {"detail": "Cette personne n’est pas dans l’arbre."}
        import_gramps(data, FAMILY)


# Their life


def test_events_go_as_they_were_lived(family):
    family.person("Ada")
    for kind, date in (
        ("Burial", "1829"),
        ("Death", "1829-11-03"),
        ("Occupation", None),
        ("Will", "1831-02-01"),
        ("Residence", ("span", "1801", "1828")),
        ("Census", ("about", "1812")),
        ("Baptism", "1790"),
        ("Birth", "1790-08-30"),
    ):
        family.event(kind, date, person="Ada")
    assert said(panel(family)["events"], "type") == [
        ("Birth",),
        ("Baptism",),
        ("Residence",),
        ("Census",),
        ("Death",),
        ("Burial",),
        ("Will",),
    ]
    assert said(panel(family)["undated"], "type") == [("Occupation",)]


def test_only_a_birth_and_a_death_keep_their_place_without_a_date(family):
    family.person("Ada", Death=None, Occupation=None, Birth=None, Marriage="1825")
    family.event("Baptism", person="Ada")
    # The baptism of somebody else is nothing that happens once to her.
    family.event("Baptism", role="Godparent", person="Ada")
    found = panel(family)
    kinds = [("Birth",), ("Baptism",), ("Marriage",), ("Death",)]
    assert said(found["events"], "type") == kinds
    assert said(found["undated"], "type", "role") == [
        ("Occupation", "Primary"),
        ("Baptism", "Godparent"),
    ]


@pytest.mark.parametrize(
    "lived",
    [
        # Died after 1850: at any time, so after all that she did.
        [("Residence", "1855"), ("Death", ("after", "1850"))],
        [("Burial", "1850"), ("Probate", "1851")],
        [("Death", "1850"), ("Probate", "1850-01-20")],
        [("Residence", "1849"), ("Death", ("between", "1840", "1850"))],
        [("Death", ("before", "1850")), ("Will", "1851")],
    ],
)
def test_a_death_comes_after_the_life_and_before_what_follows(family, lived):
    family.person("Ada")
    for kind, date in reversed(lived):
        family.event(kind, date, person="Ada")
    assert said(panel(family)["events"], "type") == [(kind,) for kind, _ in lived]


@pytest.mark.parametrize(
    ("place", "other"),
    [
        ("Ain, France", False),
        ("valbrume,  France", False),
        ("Pontvermeil, Ain, France", True),
        ("Savoie, France", True),
    ],
)
def test_a_place_that_holds_the_other_is_no_contradiction(family, place, other):
    family.person("Ada")
    for key, label in (("P1", "Valbrume, Ain, France"), ("P2", place)):
        family._add("place", id=key, label=label)
        family.event("Birth", "1850", person="Ada")
        family.tree.execute(
            "UPDATE event SET place = ? WHERE id = ?", (key, f"E{family.count}")
        )
    assert ["other" in event for event in panel(family)["events"]] == [False, other]


def test_who_was_at_an_event_is_said_once(family):
    tribe(family, "Ada", "Bob", "Cleo")
    couple = family.couple("Bob", "Ada")
    family.event("Marriage", "1850", role="Family", family=couple)
    event = f"E{family.count}"
    for person, role in (
        ("Ada", "Witness"),
        ("Ada", "Bride"),
        ("Bob", "Primary"),
        ("Bob", "Informant"),
        ("Cleo", "Witness"),
        ("Cleo", "Witness"),
    ):
        family._add("participant", event=event, person=person, role=role)
    (wedding,) = panel(family)["events"]
    assert wedding["role"] == "Bride"
    assert said(wedding["people"], "id", "role") == [
        ("Bob", "Family"),
        ("Bob", "Informant"),
        ("Cleo", "Witness"),
    ]


def test_two_births_that_disagree_both_stay_the_best_proved_first(family):
    family.person("Ada")
    family.event("Birth", "1800", proof="recit", person="Ada")
    family.event("Marriage", "1805", person="Ada")
    family.event("Birth", "1812", proof="prouve", person="Ada")
    family.event("Birth", ("about", "1810"), proof="sans_source", person="Ada")
    events = panel(family)["events"]
    assert said(events, "date", "proof") == [
        ("1812", "prouve"),
        ("1800", "recit"),
        ("vers 1810", "sans_source"),
        ("1805", "sans_source"),
    ]
    # About 1810 can be 1812: that is no contradiction.
    assert ["other" in event for event in events] == [False, True, False, False]


def test_two_deaths_that_disagree_both_stay(family):
    family.person("Ada")
    family.event("Death", "1870", proof="recit", person="Ada")
    family.event("Death", "1860", proof="prouve", person="Ada")
    events = panel(family)["events"]
    assert said(events, "date", "proof") == [("1860", "prouve"), ("1870", "recit")]
    assert ["other" in event for event in events] == [False, True]


def test_a_wedding_is_in_the_life_of_both(family):
    for key in ("Ada", "Bob"):
        family.person(key)
    couple = family.couple("Bob", "Ada")
    family.event("Marriage", "1850", role="Family", family=couple)
    for key, partner in (("Ada", "Bob"), ("Bob", "Ada")):
        (wedding,) = panel(family, key)["events"]
        assert (wedding["type"], ids(wedding["people"])) == ("Marriage", [partner])


def test_the_birth_somebody_attended_is_not_theirs(family):
    for key in ("Ada", "Bob"):
        family.person(key)
    family.event("Birth", "1850", person="Bob")
    family._add("participant", event="E1", person="Ada", role="Witness")
    family.event("Birth", "1801", person="Ada")
    events = panel(family)["events"]
    assert said(events, "date", "role") == [("1801", "Primary"), ("1850", "Witness")]
    assert "other" not in events[1]
    assert said(events[1]["people"], "id", "role") == [("Bob", "Primary")]


def test_what_is_only_a_candidate_stays_out(family):
    for key in ("Ada", "Bob", "Cleo", "Dan"):
        family.person(key)
    family.event("Birth", "1812", proof="candidat", person="Ada")
    family.couple("Bob", "Cleo", "Ada", father_proof="candidat")
    family.couple("Ada", None, "Dan", father_proof="candidat")
    found = panel(family)
    assert found["events"] == [] and found["years"] == ""
    assert said(found["leads"]["events"], "date") == [("1812",)]
    assert ids(found["family"]["parents"]) == ["Cleo"]
    assert found["family"]["unions"] == []
    assert said(found["leads"]["people"], "id", "as") == [
        ("Bob", "father"),
        ("Dan", "child"),
    ]


def test_documents_and_notes_come_with_what_they_are_about(family):
    family.person("Ada", Birth="1850")
    family.event("Census", "1861", proof="candidat", person="Ada")
    family._add("source", id="S1", title="Registres")
    family._add("citation", id="C1", source="S1", confidence=1)
    for key, path, title in (
        ("O1", "C:\\secret\\acte.jpg", ""),
        ("O2", "/a/b.png", "Un acte"),
        ("O3", "", ""),
    ):
        family._add("media", id=key, path=path, title=title)
    family._add("citation_link", citation="C1", event="E1")
    family._add("citation_link", citation="C1", event="E2")
    family._add("media_link", media="O1", citation="C1")
    family._add("media_link", media="O2", person="Ada")
    family._add("media_link", media="O3", person="Ada")
    # Shown twice, counted once.
    family._add("media_link", media="O1", event="E1")
    family._add("note", id="N1", text="<b>Lu</b>", private=1)
    family._add("note_link", note="N1", event="E2")
    family._add("note_link", note="N1", person="Ada")
    found = panel(family)
    # Never the folders of a document.
    assert titles(found["events"][0]) == ["acte.jpg"]
    assert titles(found) == ["Un acte", "Document sans titre"]
    (source,) = found["sources"]
    about = [{"what": "Birth"}, {"what": "Census", "lead": True}]
    assert source["citations"][0]["about"] == about
    (note,) = found["notes"]
    assert (note["text"], note["private"]) == ("<b>Lu</b>", 1)
    assert note["about"] == [{"what": "person"}, {"what": "Census", "lead": True}]
    assert "secret" not in json.dumps(found)


def test_the_notes_of_a_whole_source_are_under_it(family):
    family.person("Ada", Birth="1850")
    for key in ("S1", "S2", "S3"):
        family._add("source", id=key, title=key)
    for key, source in (("C1", "S1"), ("C2", "S1"), ("C3", "S2")):
        family._add("citation", id=key, source=source)
        family._add("citation_link", citation=key, event="E1")
    for key, private, owners in (
        ("N1", 1, [{"source": "S1"}, {"source": "S1"}, {"source": "S2"}]),
        ("N2", 0, [{"source": "S1"}, {"person": "Ada"}]),
        ("N3", 0, [{"citation": "C1"}]),
        # Nothing of S3 is about her.
        ("N4", 0, [{"source": "S3"}]),
    ):
        family._add("note", id=key, type="Research", text=key, private=private)
        for owner in owners:
            family._add("note_link", note=key, **owner)
    found = panel(family)
    first, second = found["sources"]
    assert said(first["notes"], "text", "private") == [("N1", 1), ("N2", 0)]
    assert second["notes"] == [
        {"type": "Research", "text": "N1", "preformatted": 0, "private": 1}
    ]
    # Among the notes about her, only what is about her.
    assert said(found["notes"], "text", "about") == [
        ("N2", [{"what": "person"}]),
        ("N3", [{"what": "citation"}]),
    ]


def test_each_source_keeps_its_own_order_of_notes(family):
    family.person("Ada", Birth="1850")
    for key in ("N1", "N2"):
        family._add("note", id=key, text=key)
    for source, order in (("S1", ("N2", "N1")), ("S2", ("N1", "N2"))):
        family._add("source", id=source)
        family._add("citation", id=source, source=source)
        family._add("citation_link", citation=source, event="E1")
        for pos, key in enumerate(order):
            family._add("note_link", source=source, note=key, position=pos)
    one, two = panel(family)["sources"]
    assert [note["text"] for note in one["notes"]] == ["N2", "N1"]
    assert [note["text"] for note in two["notes"]] == ["N1", "N2"]


def test_what_is_about_a_possible_parent_is_a_lead(family):
    tribe(family, "Ada", "Bob", "Cleo")
    family.couple("Bob", None, "Ada", father_proof="candidat")
    family.couple("Bob", "Cleo", "Ada", father_proof="candidat")
    first, second = (
        row[0] for row in family.tree.execute("SELECT id FROM child ORDER BY id")
    )
    family._add("source", id="S1")
    for key, link in (("C1", first), ("C2", second)):
        family._add("citation", id=key, source="S1", page=key)
        family._add("citation_link", citation=key, child=link)
        family._add("media", id=key, path=f"{key}.jpg")
        family._add("media_link", media=key, citation=key)
        family._add("note", id=key, text=key)
        family._add("note_link", note=key, child=link)
    found = panel(family)
    # Bob is only a lead, but nothing says that of Cleo.
    guess, sure = [{"what": "child", "lead": True}], [{"what": "child"}]
    citations = found["sources"][0]["citations"]
    assert said(citations, "page", "about") == [("C1", guess), ("C2", sure)]
    assert [titles(one) for one in citations] == [["C1.jpg"], ["C2.jpg"]]
    assert said(found["notes"], "text", "about") == [("C1", guess), ("C2", sure)]
    assert titles(found) == ["C2.jpg"]
    assert said(found["leads"]["people"], "id", "as") == [("Bob", "father")]


def test_a_trapped_tree_does_not_make_a_huge_answer(family):
    long = "x" * 100_000
    tribe(family, "Ada", "Bob")
    family._add("name", person="Bob", given=long, call=long, surname=long)
    family._add("place", id="P1", label=long)
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    for n in range(400):
        family.event(long, "1850", person="Ada")
        family._add("participant", event=f"E{n + 1}", person="Bob")
        family._add("citation_link", citation="C1", event=f"E{n + 1}")
        family._add("media", id=f"O{n}", path="", title=long)
        family._add("media_link", media=f"O{n}", citation="C1")
    family.tree.execute("UPDATE event SET place = 'P1'")
    found = panel(family)
    assert len(found["events"]) == 400
    assert len(json.dumps(found)) < 20_000_000


def test_long_notes_under_many_sources_do_not_make_a_huge_answer(family):
    family.person("Ada", Birth="1850")
    for n in range(300):
        family._add("source", id=f"S{n}")
        family._add("citation", id=f"C{n}", source=f"S{n}")
        family._add("citation_link", citation=f"C{n}", event="E1")
    for key, text in (("N1", "x" * 100_000), ("N2", ""), ("N3", "court")):
        family._add("note", id=key, text=text)
        for n in range(300):
            family._add("note_link", note=key, source=f"S{n}")
    # Even an empty note can carry a long imported type repeated under every source.
    family.tree.execute("UPDATE note SET type = ? WHERE id = 'N2'", ("x" * 100_000,))
    for n in range(SHOWN):
        family._add("note", id=f"P{n}", text="")
        family._add("note_link", note=f"P{n}", source="S0")
    found = panel(family)
    assert sum(len(one["notes"]) for one in found["sources"]) <= SHOWN
    assert len(json.dumps(found)) < 3_000_000


def test_a_crowd_at_every_event_does_not_fill_the_memory(family):
    tribe(family, "Ada", *(f"I{n}" for n in range(120)))
    for n in range(120):
        family.event("Census", "1850", person="Ada")
        for other in range(120):
            family._add("participant", event=f"E{n + 1}", person=f"I{other}")
    events = panel(family)["events"]
    assert len(events) == 120 and len(events[0]["people"]) == 120
    assert sum(len(event["people"]) for event in events) <= SHOWN


def test_many_stepfathers_and_brothers_are_read_at_once(family):
    tribe(family, "Ada", "Cleo", *(f"I{n}" for n in range(6000)))
    for n in range(3000):
        family.couple(f"I{n}", None, "Ada", father_relation="Stepchild")
    family.couple(None, "Cleo", "Ada", *(f"I{n}" for n in range(3000, 6000)))
    start = process_time()
    assert len(panel(family)["family"]["siblings"]) == 3000
    assert process_time() - start < 0.7


def test_other_names(family):
    family.person("Ada")
    for position, (kind, surname, nick) in enumerate(
        (
            ("Birth Name", "?", ""),
            ("Married Name", "Aubin (ou Aubain)", ""),
            ("Also Known As", "", "Dada"),
        )
    ):
        family._add(
            "name",
            person="Ada",
            position=position,
            given="Ada" if position < 2 else "",
            type=kind,
            nick=nick,
        )
        family.tree.execute(
            "UPDATE name SET surname = ? WHERE position = ?", (surname, position)
        )
    found = panel(family)
    assert found["surname"] == "?"
    assert found["nick"] == "Dada"
    assert said(found["names"], "type", "name") == [
        ("Married Name", "Ada Aubin (ou Aubain)")
    ]


def test_why_somebody_is_presumed_alive(family):
    family.person("Ada")
    family.person("Bob", Birth="1990-03-01")
    family.couple("Ada", None, "Bob")
    why = panel(family)["presumed"]
    assert said([why], "living", "rule", "born_by", "event") == [
        (True, "relative", "1er mars 1978", "Birth")
    ]
    assert ids(why["through"]) == ["Bob"]
    family.person("Cleo")
    assert panel(family, "Cleo")["presumed"]["rule"] == "unknown"
    family.person("Dan", Birth="1700")
    dan = panel(family, "Dan")
    assert dan["presumed"] == {
        "living": False,
        "rule": "birth",
        "born_by": "31 décembre 1700",
        "event": "Birth",
        "through": [],
        "conflict": False,
    }
    # It is only presumed: no date of a death is given.
    assert dan["years"] == "né(e) en 1700"
    assert said(dan["events"], "type") == [("Birth",)]
    # Another date contradicts it: both are said.
    family.event("Census", "1990", person="Dan")
    assert panel(family, "Dan")["presumed"] == dan["presumed"] | {"conflict": True}
    family.event("Burial", person="Dan")
    assert panel(family, "Dan")["presumed"] is None


# Their relatives


def tribe(family, *people):
    for key in people:
        family.person(key)


def test_brothers_and_sisters_whole_half_and_adopted(family):
    tribe(family, "Ada", "Bob", "Cleo", "Dan", "Eve", "Fay", "Gus", "Hal")
    family.couple("Bob", "Cleo", "Ada", "Dan")
    family.couple("Bob", "Eve", "Fay")
    family.couple("Bob", None, "Gus")
    family.couple("Bob", "Cleo", "Hal", father_proof="candidat")
    siblings = panel(family)["family"]["siblings"]
    # Hal is still the child of the same mother. Nobody says who is that of Gus.
    assert said(siblings, "id", "half", "adopted") == [
        ("Dan", False, False),
        ("Fay", True, False),
        ("Gus", False, False),
        ("Hal", False, False),
    ]


def test_a_possible_child_is_not_a_brother(family):
    tribe(family, "Ada", "Bob", "Dan", "Eve", "Fay", "Gus")
    family.couple("Bob", None, "Ada", father_proof="candidat")
    family.couple("Bob", None, "Dan")
    for key in ("Ada", "Dan"):
        assert panel(family, key)["family"]["siblings"] == []
    # Their parents are unknown, and they are still brother and sister.
    nobody = family.couple(None, None, "Eve", "Fay")
    family._add("child", family=nobody, person="Gus", father_proof="candidat")
    assert ids(panel(family, "Eve")["family"]["siblings"]) == ["Fay"]
    family._add("tree", id=1, root="Eve")
    assert panel(family, "Fay")["kin"] == {
        "up": 1,
        "down": 1,
        "side": None,
        "adopted": False,
        "half": False,
    }
    assert panel(family, "Gus")["kin"] is None


def test_somebody_whose_identifier_looks_like_a_family(family):
    tribe(family, "Eve", "Fay")
    nobody = family.couple(None, None, "Eve", "Fay")
    family.person(f"family {nobody}")
    assert panel(family, f"family {nobody}")["family"]["siblings"] == []


def test_brothers_by_the_parents_that_are_kept_only(family):
    tribe(family, "Ada", "Bob", "Cleo", "Dan", "Eve", "Fay", "Gus")
    family.couple("Dan", "Cleo", "Ada", father_proof="prouve")
    family.couple("Bob", None, "Ada", father_proof="recit")
    family.couple("Bob", "Eve", "Fay")
    family.couple("Bob", "Cleo", "Gus")
    assert ids(panel(family)["family"]["parents"]) == ["Dan", "Bob", "Cleo"]
    assert said(panel(family)["family"]["siblings"], "id", "half") == [("Gus", True)]
    assert said(panel(family, "Fay")["family"]["siblings"], "id", "half") == [
        ("Gus", True)
    ]


def with_you(family):
    """What Zed is for you, in the family and in a word."""
    family._add("tree", id=1, root="You")
    siblings = panel(family, "You")["family"]["siblings"]
    kin = panel(family, "Zed")["kin"]
    # Both screens say the same.
    if siblings:
        assert said(siblings, "half", "adopted") == [(kin["half"], kin["adopted"])]
        assert (kin["up"], kin["down"]) == (1, 1)
    return [(one["id"], one["half"], one["adopted"]) for one in siblings]


def test_the_child_of_a_stepfather_is_a_half_brother(family):
    tribe(family, "You", "Cleo", "Dan", "Zed")
    family.couple("Dan", "Cleo", "You", father_relation="Stepchild")
    family.couple("Dan", "Cleo", "Zed")
    assert with_you(family) == [("Zed", True, False)]


def test_the_son_of_those_who_adopted_you(family):
    tribe(family, "You", "Ada", "Bob", "Dan", "Eve", "Zed")
    family.couple("Bob", "Ada", "You")
    adopted = {"father_relation": "Adopted", "mother_relation": "Adopted"}
    family.couple("Dan", "Eve", "You", **adopted)
    family.couple("Dan", "Eve", "Zed")
    assert with_you(family) == [("Zed", False, True)]
    # The father who adopted you is linked to you, even without a partner.
    kin = panel(family, "Dan")["kin"]
    assert (kin["up"], kin["down"], kin["adopted"]) == (1, 0, True)
    assert panel(family, "Bob")["kin"]["adopted"] is False
    # They are not of the fan: no way of blood goes through them.
    assert panel(family, "Dan")["paths"]["count"] == 0


@pytest.mark.parametrize("relation", ["Foster", "None", "Tuteur"])
def test_the_child_of_a_guardian_is_no_brother(family, relation):
    tribe(family, "You", "Dan", "Eve", "Zed")
    link = {"father_relation": relation, "mother_relation": relation}
    family.couple("Dan", "Eve", "You", **link)
    family.couple("Dan", "Eve", "Zed")
    assert with_you(family) == []
    assert panel(family, "Zed")["family"]["siblings"] == []


def test_a_father_with_a_family_for_each_wife_is_one_father(family):
    tribe(family, "Ada", "Bob", "Cleo")
    family.couple("Bob", None, "Ada")
    family.couple("Bob", "Cleo", "Ada", father_proof="prouve")
    parents = panel(family)["family"]["parents"]
    assert said(parents, "id", "proof") == [
        ("Bob", "prouve"),
        ("Cleo", "sans_source"),
    ]


def test_two_fathers_are_both_shown_the_best_proved_first(family):
    tribe(family, "Ada", "Bob", "Cleo", "Dan")
    family.couple("Bob", None, "Ada", father_proof="recit")
    family.couple("Dan", "Cleo", "Ada", father_proof="prouve")
    parents = panel(family)["family"]["parents"]
    assert said(parents, "id", "proof") == [
        ("Dan", "prouve"),
        ("Bob", "recit"),
        ("Cleo", "sans_source"),
    ]


def test_equal_fathers_keep_the_same_order_as_the_fan(family):
    tribe(family, "Ada", "Bob", "Zed")
    # Zed comes in an earlier family, but Bob is the one read_parents keeps.
    family.couple("Zed", None, "Ada")
    family.couple("Bob", None, "Ada")
    assert ids(panel(family)["family"]["parents"]) == ["Bob", "Zed"]


@pytest.mark.parametrize(
    ("key", "up", "down", "side"),
    [
        ("Ada", 0, 0, None),
        ("Bob", 1, 0, "father"),
        ("Cleo", 1, 0, "mother"),
        ("Dan", 2, 0, "mother"),
        ("Eve", 2, 1, "mother"),
        ("Fay", 2, 2, "mother"),
        ("Gus", 0, 1, None),
    ],
)
def test_how_they_are_related_to_you(family, key, up, down, side):
    tribe(family, "Ada", "Bob", "Cleo", "Dan", "Eve", "Fay", "Gus", "Hal")
    family.couple("Bob", "Cleo", "Ada")
    family.couple("Dan", None, "Cleo", "Eve")
    family.couple(None, "Eve", "Fay")
    family.couple(None, "Ada", "Gus")
    assert panel(family, key)["kin"] is None
    family._add("tree", id=1, root="Ada")
    kin = panel(family, key)["kin"]
    assert (kin["up"], kin["down"], kin["side"]) == (up, down, side)
    assert panel(family, "Hal")["kin"] is None


def test_a_candidate_is_no_relation_of_yours(family):
    tribe(family, "Ada", "Bob", "Cleo", "Dan")
    family.couple("Bob", None, "Ada", father_proof="candidat")
    family.couple("Cleo", None, "Bob")
    family.couple("Bob", None, "Dan")
    family._add("tree", id=1, root="Ada")
    for key in ("Bob", "Cleo", "Dan"):
        found = panel(family, key)
        assert found["kin"] is None
        assert found["paths"] == {"count": 0, "shown": []}
    assert panel(family)["family"]["siblings"] == []


def test_brothers_without_known_parents_are_related(family):
    tribe(family, "You", "Fay", "Gus", "Hal", "Ivy")
    nobody = family.couple(None, None, "You", "Fay")
    family.couple(None, "Fay", "Gus")
    family._add("child", family=nobody, person="Hal", father_proof="candidat")
    family._add("tree", id=1, root="You")
    assert ids(panel(family, "You")["family"]["siblings"]) == ["Fay"]
    for key, down in (("Fay", 1), ("Gus", 2)):
        kin = panel(family, key)["kin"]
        assert (kin["up"], kin["down"], kin["half"]) == (1, down, False)
        assert panel(family, key)["paths"]["count"] == 0
    for key in ("Hal", "Ivy"):
        assert panel(family, key)["kin"] is None


def test_nobody_is_related_to_you_when_the_tree_has_no_centre(family):
    tribe(family, "Paul", "Ada")
    family.couple(None, "Ada", "Paul")
    assert (panel(family)["rooted"], panel(family)["kin"]) == (False, None)
    family._add("tree", id=1, root="Paul")
    assert panel(family)["rooted"] is True


def test_every_way_to_you_is_counted_and_the_first_are_written(family):
    # Both parents of each have the same parents: the ways double each time.
    tribe(family, *(f"{role}{n}" for n in range(8) for role in "FM"))
    tribe(family, "Ada")
    family.couple("F0", "M0", "Ada")
    for n in range(7):
        family.couple(f"F{n + 1}", f"M{n + 1}", f"F{n}", f"M{n}")
    family._add("tree", id=1, root="Ada")
    assert panel(family, "F0")["paths"]["count"] == 1
    twice = panel(family, "F1")["paths"]
    assert twice["count"] == 2
    assert [ids(way) for way in twice["shown"]] == [
        ["F1", "F0", "Ada"],
        ["F1", "M0", "Ada"],
    ]
    many = panel(family, "F7")["paths"]
    assert many["count"] == 128 and len(many["shown"]) == PATHS
