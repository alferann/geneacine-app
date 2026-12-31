import json
import re
from contextlib import closing
from copy import deepcopy
from time import process_time

import pytest
from build_family import FAMILY
from test_stories import read as as_text

from geneacine import chronology
from geneacine.chronology import LISTS, read_chronology
from geneacine.importing import import_gramps
from geneacine.tree import open_tree

VALBRUME = "Valbrume, Haute-Vienne, Limousin, France"
ORLINE = "Sainte-Orline, Corrèze, Limousin, France"


@pytest.fixture
def tree(family):
    """`family`, with events that are somewhere and have a source."""

    def at(key, kind="Birth", date="1850", label=None, cited=None, **more):
        """Gives the identifier of the event. `cited` is the title of its source."""
        known = "SELECT 1 FROM person WHERE id = ?"
        if key and not family.tree.execute(known, (key,)).fetchone():
            family.person(key)
        family.event(kind, date, **({"person": key} if key else {}) | more)
        event = f"E{family.count}"
        if label:
            family.tree.execute(
                "INSERT OR IGNORE INTO place (id, label) VALUES (?1, ?1)", (label,)
            )
            family.tree.execute(
                "UPDATE event SET place = ? WHERE id = ?", (label, event)
            )
        if cited:
            family._add("source", id=cited, title=cited)
            family._add("citation", id=cited, source=cited, page="vue 4")
            family._add("citation_link", citation=cited, event=event)
        return event

    family.at = at
    return family


def link(tree, child, father=None, mother=None, proof="prouve", **more):
    proofs = {"father_proof": proof, "mother_proof": proof}
    return tree.couple(father, mother, child, **proofs | more)


def read(tree, centre="Ada"):
    """The answer, with the identifiers in the place of the indexes."""
    found = read_chronology(tree.tree, centre)
    people = [one["id"] for one in found["people"]]
    events = [one["id"] for one in found["events"]]
    for name in ("facts", "undated"):
        found[name] = [[events[at] for at in fact] for fact in found[name]]
    for one in found["events"]:
        one["people"] = {people[who["person"]]: who["role"] for who in one["people"]}
    for one in found["people"]:
        one["parents"] = [people[at] for at in one["parents"]]
        if one["doubt"] is not None:
            weak = found["doubts"][one["doubt"]]
            ends = [who["person"] for who in weak["pieces"] if type(who) is dict]
            one["doubt"] = weak["proof"], *(people[at] for at in ends)
    found["people"] = {one["id"]: one for one in found["people"]}
    found["stories"] = {
        tuple(people[at] for at in one["people"]): one for one in found["stories"]
    }
    for one in found["stories"].values():
        one["said"] = [as_text(said["pieces"]) for said in one["sentences"]]
        one["events"] = [events[said["event"]] for said in one["sentences"]]
    return found


def name(tree, **names):
    for key, given in names.items():
        tree._add("name", person=key, given=given, surname="Tisserel")


# The events


def test_a_wedding_on_three_pages_is_there_once(tree):
    for key in ("Ada", "Bob", "Cleo"):
        tree.at(key)
    link(tree, "Cleo", "Ada", "Bob")
    family = tree.couple("Ada", "Bob")
    wedding = tree.at(None, "Marriage", "1870", role="Family", family=family)
    # Noted again for each of the two, and for a witness.
    for key, role in (("Ada", "Primary"), ("Bob", "Primary"), ("Cleo", "Witness")):
        tree._add("participant", event=wedding, person=key, role=role)
    found = read(tree)
    assert [fact for fact in found["facts"] if wedding in fact] == [[wedding]]
    (event,) = (one for one in found["events"] if one["id"] == wedding)
    assert event["people"] == {"Ada": "Primary", "Bob": "Primary", "Cleo": "Witness"}


def test_the_order_of_time_and_what_has_no_date(tree):
    baptism = tree.at("Ada", "Baptism", "1850-01-04")
    vague = tree.at("Ada", "Census", ("about", "1880"))
    before = tree.at("Ada", "Residence", ("before", "1870"))
    birth = tree.at("Ada", "Birth", "1850")
    after = tree.at("Ada", "Will", ("after", "1890"))
    span = tree.at("Ada", "Residence", ("span", "1860", "1899"))
    job = tree.at("Ada", "Occupation", None)
    words = tree.at("Ada", "Census", None)
    tree.tree.execute(
        "UPDATE event SET date = ? WHERE id = ?",
        (json.dumps({"kind": "text", "text": "sous le Directoire"}), words),
    )
    found = read(tree)
    assert found["facts"] == [
        [one] for one in (birth, baptism, span, before, vague, after)
    ]
    assert found["undated"] == [[job], [words]]
    said = {one["id"]: (one["date"], one["day"]) for one in found["events"]}
    assert said[vague] == ("vers 1880", "1880-07-01")
    assert said[before] == ("avant 1870", "1869-12-31")
    assert said[after] == ("après 1890", "1891-01-01")
    assert said[words] == ("sous le Directoire", None)


def test_versions_that_disagree_are_together_the_best_proved_first(tree):
    tree.at("Ada", "Census", "1860")
    name(tree, Ada="Ada")
    story = tree.at("Ada", date="1840", label=ORLINE, proof="recit")
    record = tree.at("Ada", date="1850", label=VALBRUME, proof="prouve")
    same = tree.at("Ada", date=("about", "1851"), proof="probable")
    nowhen = tree.at("Ada", date=None, proof="prouve")
    tree.at("Ada", "Death", "1900")
    found = read(tree)
    assert found["facts"][0] == [record, same, story, nowhen]
    assert [one["id"] for one in found["events"] if one.get("other")] == [story]
    assert found["stories"]["Ada",]["said"][:2] == [
        "En 1850, Ada naît à Valbrume.",
        "Selon une autre version, c’est en 1840, à Sainte-Orline (selon un récit).",
    ]


def test_a_year_does_not_hide_two_incompatible_days(tree):
    year = tree.at("Ada", date="1850", proof="prouve")
    first = tree.at("Ada", date="1850-03-01", cited="Registre")
    second = tree.at("Ada", date="1850-03-04", cited="Livret")
    tree.at("Ada", date="1850-03")
    census = tree.at("Ada", "Census", "1870")
    death = tree.at("Ada", "Death", "1900")
    found = read(tree)
    assert [one["id"] for one in found["events"] if one.get("other")] == [first, second]
    story = found["stories"]["Ada",]
    assert story["events"] == [year, first, second, census, death]
    assert story["said"][1:3] == [
        "Selon une autre version, c’est le 1er mars 1850.",
        "Selon une autre version, c’est le 4 mars 1850.",
    ]
    assert story["said"][3].startswith("En 1870,")


def test_two_weddings_of_a_couple(tree):
    """Before the mayor then in a church is one, years apart are two versions, and with
    somebody else it is another."""
    for key in ("Ada", "Bob", "Cleo"):
        tree.at(key)
    couple, other = tree.couple("Bob", "Ada"), tree.couple("Cleo", "Ada")

    def wed(family, date):
        return tree.at(None, "Marriage", date, role="Family", family=family)

    mayor, church = wed(couple, "1870-05-03"), wed(couple, "1870-05-05")
    again, late = wed(other, "1880"), wed(couple, "1875")
    found = read(tree)
    assert found["facts"][3:] == [[mayor, church, late], [again]]
    assert [one["id"] for one in found["events"] if one.get("other")] == [late]


def test_a_couple_wed_again_after_a_divorce(tree):
    """The divorce between the two says that both are true."""
    for key in ("Ada", "Bob"):
        tree.person(key)
    couple = tree.couple("Ada", "Bob")
    for kind, date in (("Marriage", "1870"), ("Divorce", "1875"), ("Marriage", "1880")):
        tree.at(None, kind, date, role="Family", family=couple)
    found = read(tree)
    assert len(found["facts"]) == 3
    assert not any(one.get("other") for one in found["events"])
    for story in found["stories"].values():
        assert not any("autre version" in said for said in story["said"])


def test_twins_who_share_an_event_do_not_write_it_twice(tree):
    shared = tree.at("Ada", date="1850")
    tree.at("Bob", "Death", "1900")
    tree._add("participant", event=shared, person="Bob", role="Primary")
    own = tree.at("Bob", date="1860")
    tree.couple(None, None, "Ada", "Bob")
    facts = read(tree)["facts"]
    assert facts[0] == [shared, own] and len(facts) == 2


def test_the_source_is_the_one_of_that_event(tree):
    for key in ("Ada", "Bob", "Cleo"):
        tree.at(key)
    weddings = [
        tree.at(
            None,
            "Marriage",
            date,
            cited=title,
            role="Family",
            family=tree.couple(husband, "Ada"),
        )
        for husband, date, title in (
            ("Bob", "1870", "Registre"),
            ("Cleo", "1880", "Livret"),
        )
    ]
    for media, owner in (
        ("acte", {"citation": "Registre"}),
        ("couverture", {"source": "Registre"}),
        ("photo", {"event": weddings[1]}),
    ):
        tree._add("media", id=media, path=f"{media}.png", title=media)
        tree._add("media_link", media=media, **owner)
    found = read(tree)
    story = found["stories"]["Ada",]
    assert story["events"][1:] == weddings

    def shown(one):
        return [found["documents"][at]["title"] for at in one["documents"]]

    said = []
    for sentence in story["sentences"]:
        event = found["events"][sentence["event"]]
        for at in event["citations"]:
            one = found["citations"][at]
            source = found["sources"][one["source"]]
            said.append((source["title"], one["page"], shown(one), shown(source)))
        said.append(shown(event))
    assert said == [
        [],  # no source for her birth, and it can be told
        ("Registre", "vue 4", ["acte"], ["couverture"]),
        [],
        ("Livret", "vue 4", [], []),  # a source without any picture
        ["photo"],
    ]
    assert not found["citations"][0]["doubtful"]


# Who is of the family


def test_a_lead_is_never_told(tree):
    tree.at("Ada")
    lead = tree.at("Ada", "Census", "1870", proof="candidat")
    namesake = tree.at("Bob", date="1820", proof="prouve")
    wife = tree.at("Cleo", date="1822", proof="prouve")
    # He may have been her father: he is not the husband of her mother.
    tree.couple(
        "Bob", "Cleo", "Ada", father_proof="candidat", mother_proof="sans_source"
    )
    stranger = tree.at("Dan", "Marriage", "1871")
    tree._add("participant", event=stranger, person="Ada", role="Witness")
    found = read(tree)
    assert [*found["people"]] == ["Ada", "Cleo"]
    assert found["apart"] == 2
    told = {event for fact in found["facts"] for event in fact}
    assert wife in told and not told & {lead, namesake, stranger}


def test_a_couple_is_of_the_family_when_something_says_so(tree):
    """A wedding, the type of their union, or that they are written together."""
    for key in ("Ada", "Bob", "Cleo", "Dan", "Eve", "Fay"):
        tree.at(key)
    tree.couple("Ada", "Bob")
    married = tree.couple("Bob", "Cleo", "Eve", father_proof="candidat")
    tree.tree.execute("UPDATE family SET type = 'Married' WHERE id = ?", (married,))
    # Noted for each, and for no couple.
    wedding = tree.at("Cleo", "Marriage", "1870", proof="probable")
    tree._add("participant", event=wedding, person="Dan", role="Primary")
    found = read(tree)["people"]
    assert [*found] == ["Ada", "Bob", "Cleo", "Dan", "Eve"]
    assert found["Bob"]["doubt"] == ("sans_source", "Ada", "Bob")


def test_a_doubtful_link_is_said_doubtful(tree):
    for key in ("Ada", "Bob", "Cleo", "Dan", "Eve"):
        tree.at(key)
    link(tree, "Ada", "Bob", proof="connu")
    link(tree, "Bob", "Cleo", proof="probable")
    link(tree, "Cleo", "Dan", proof="prouve")
    # A better way than the first, through her mother.
    link(tree, "Ada", mother="Eve", proof="recit")
    link(tree, "Eve", "Dan", proof="prouve")
    tree.at("Dan", "Census", "1870")
    tree.at("Dan", "Death", "1890")
    name(tree, Ada="Ada", Bob="Bob", Cleo="Cleo", Dan="Dan")
    tree.tree.execute("UPDATE person SET sex = 'M' WHERE id = 'Dan'")
    found = read(tree)
    doubts = {key: one["doubt"] for key, one in found["people"].items()}
    weak = ("probable", "Bob", "Cleo")
    # Eve too: from Ada, up to Dan, then down to her.
    assert doubts == {"Ada": None, "Bob": None, "Cleo": weak, "Dan": weak, "Eve": weak}
    (weak,) = found["doubts"]
    assert found["stories"]["Dan",]["doubt"] == 0
    assert as_text(weak["pieces"]) == (
        "Le lien avec la famille tient à un maillon seulement probable, entre"
        " Bob Tisserel et Cleo Tisserel."
    )
    assert found["people"]["Ada"]["parents"] == ["Bob", "Eve"]


def test_brothers_and_sisters_whose_parents_nobody_knows(tree):
    tree.at("Ada")
    tree.at("Bob")
    tree.at("Cleo")
    link(tree, "Ada", proof="prouve")
    family = f"F{tree.count}"
    tree._add("child", family=family, person="Bob")
    tree._add("child", family=family, person="Cleo", father_proof="candidat")
    found = read(tree)["people"]
    assert [*found] == ["Ada", "Bob"]
    assert found["Bob"]["doubt"] == ("sans_source", "Bob")


def test_the_branches(tree):
    for key in ("Ada", "Bob", "Cleo", "Dan", "Uncle", "Wife"):
        tree.at(key)
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan")
    link(tree, "Uncle", "Dan")
    tree.couple("Uncle", "Wife")
    found = read(tree)
    assert {key: one["branches"] for key, one in found["people"].items()} == {
        "Ada": [0, 1, 2, 3],
        "Bob": [0, 1],
        "Cleo": [2, 3],
        "Dan": [0],
        "Uncle": [0],
        "Wife": [],
    }
    assert [one["at"] for one in found["branches"]] == [0]


def test_the_largest_group_counts_people_only(tree):
    for key in ("Ada", "Bob", "Cleo", "Dan", "Eve"):
        tree.at(key)
    # Two sibling records for the same two people are not a group of four.
    for _ in range(2):
        tree.couple(None, None, "Ada", "Bob")
    link(tree, "Cleo", "Dan", "Eve")
    found = read(tree, None)
    assert set(found["people"]) == {"Cleo", "Dan", "Eve"}
    assert found["apart"] == 2


def test_a_tree_without_a_centre_has_its_largest_group(tree):
    tree.at("Alone")
    tree.at("Ada")
    tree.at("Bob")
    link(tree, "Ada", "Bob")
    found = read(tree, None)
    assert [*found["people"]] == ["Ada", "Bob"]
    assert (found["centre"], found["apart"], found["branches"]) == (None, 1, [])
    # Asked for, somebody alone has their own.
    assert [*read(tree, "Alone")["people"]] == ["Alone"]
    assert read_chronology(tree.tree, "I9999") is None


# The stories


def test_the_story_of_somebody_and_of_a_couple(tree):
    for key, date in (("Ada", "1853"), ("Bob", "1850"), ("Cleo", "1883"), ("Dan", 0)):
        tree.at(key, date=date or None, label=VALBRUME)
    tree.at("Dan", "Baptism", "1885-03-02", label=ORLINE)
    tree.at("Eve", date="1887")
    name(tree, Ada="Ada", Bob="Bob", Cleo="Cleo", Dan="Dan", Eve="Eve")
    for sex, keys in (("F", "'Ada', 'Cleo', 'Eve'"), ("M", "'Bob', 'Dan'")):
        tree.tree.execute(f"UPDATE person SET sex = '{sex}' WHERE id IN ({keys})")  # noqa: S608
    family = link(tree, "Cleo", "Bob", "Ada")
    link(tree, "Dan", "Bob", "Ada", mother_proof="probable")
    # An adopted child was not born to them.
    link(tree, "Eve", "Bob", "Ada", father_relation="Adopted")
    tree.at(None, "Marriage", "1881", VALBRUME, role="Family", family=family)
    tree.at("Ada", "Residence", "1890-02-01", label=ORLINE)
    tree.at("Ada", "Probate", "1899")
    tree.at("Ada", "Burial", ("before", "1901"), label=ORLINE)
    tree.at("Ada", "Death", ("about", "1900"), label=ORLINE)
    found = read(tree)["stories"]
    # Bob has only two facts, and the children one.
    assert [*found] == [("Ada",), ("Bob", "Ada")]
    assert found["Ada",]["said"] == [
        "En 1853, Ada naît à Valbrume.",
        "Vingt-huit ans plus tard, elle y épouse Bob Tisserel.",
        "Le 1er février 1890, elle habite à Sainte-Orline.",
        "Vers 1900, elle y meurt.",
        "Avant 1901, elle y est inhumée.",
        "En 1899, l’arbre note pour elle : <type>.",
    ]
    assert found["Ada",]["doubt"] is None
    assert found["Bob", "Ada"]["said"] == [
        "En 1881, Bob et Ada se marient à Valbrume.",
        "Deux ans plus tard, leur fille Cleo y naît.",
        "Le 2 mars 1885, leur fils Dan (lien probable) est baptisé à Sainte-Orline.",
    ]


def test_two_dated_facts_are_not_a_story(tree):
    tree.at("Ada")
    tree.at("Ada", date="1851")
    tree.at("Ada", "Census", None)
    assert read(tree)["stories"] == {}
    tree.at("Ada", "Death", "1900")
    tree.at("Ada", "Residence", "1880")
    assert len(read(tree)["stories"]) == 1


def test_a_death_noted_for_a_couple_kills_neither_in_a_story(tree):
    for key in ("Ada", "Bob"):
        tree.at(key)
        tree.at(key, "Census", "1870")
        tree.at(key, "Census", "1880")
    tree.at(None, "Death", "1890", role="Family", family=tree.couple("Bob", "Ada"))
    for story in read(tree)["stories"].values():
        assert not any("meur" in said for said in story["said"])


# On the invented family


def test_each_sentence_of_the_invented_family_opens_its_own_source(ready):
    """Read again in the tables, without the code that finds them."""
    with closing(open_tree(ready)) as tree:
        found = read_chronology(tree)
        cited, days = {}, {}
        for event, source, page in tree.execute(
            "SELECT event, source, page FROM citation_link JOIN citation"
            " ON citation.id = citation WHERE event IS NOT NULL"
        ):
            cited.setdefault(event, set()).add((source, page))
        there = {}
        for event, *people in tree.execute(
            "SELECT event, person, father, mother FROM participant"
            " LEFT JOIN family ON family.id = family"
        ):
            there.setdefault(event, set()).update(filter(None, people))
        leads = {
            key
            for (key,) in tree.execute("SELECT id FROM event WHERE proof = 'candidat'")
        }
        days = dict(tree.execute("SELECT id, date_min FROM event"))
    people = [one["id"] for one in found["people"]]
    written = [event for fact in found["facts"] + found["undated"] for event in fact]
    assert sorted(written) == [*range(len(found["events"]))]
    for event in found["events"]:
        said = {
            (found["sources"][one["source"]]["id"], one["page"])
            for one in (found["citations"][at] for at in event["citations"])
        }
        assert said == cited.get(event["id"], set())
        assert event["from"] == days[event["id"]]
        assert event["id"] not in leads
        assert {people[one["person"]] for one in event["people"]} <= there[event["id"]]
    assert len(found["stories"]) > 100
    for story in found["stories"]:
        assert len(story["sentences"]) >= 3
        for sentence in story["sentences"]:
            event = there[found["events"][sentence["event"]]["id"]]
            for piece in sentence["pieces"]:
                if "person" in piece and len(story["people"]) == 1:
                    assert people[piece["person"]] in event


def test_no_fact_is_missing_and_each_sentence_says_its_own(ready):
    """What the invented family lived, found again without the code of the page."""
    with closing(open_tree(ready)) as tree:
        found = read_chronology(tree)
        family = {one["id"] for one in found["people"]}
        theirs = {
            event
            for event, *people in tree.execute(
                "SELECT event, person, father, mother FROM participant"
                " JOIN event ON event.id = event LEFT JOIN family ON family.id = family"
                " WHERE proof <> 'candidat'"
                " AND role IN ('Primary', 'Family', 'Bride', 'Groom')"
            )
            if family & {*people}
        }
    events = found["events"]
    assert len(events) == len(theirs)
    assert {one["id"] for one in events} == theirs
    for story in found["stories"]:
        here = None
        for sentence in story["sentences"]:
            event, said = events[sentence["event"]], as_text(sentence["pieces"])
            # The words of a record have years of their own.
            years = {*re.findall(r"\b\d{4}\b", re.sub(r"« .+? »", "", said))}
            assert years <= {*re.findall(r"\d{4}", event["date"])}, said
            assert years or "plus tard" in said or "La même année" in said, said
            places = [one["place"] for one in sentence["pieces"] if "place" in one]
            if re.search(r" y |s’y ", said):
                places.append(here)
            assert places == [event["place"]] * (event["place"] is not None), said
            here = event["place"]


def test_the_route_reads_and_writes_nothing(client, data):
    empty = client.get("/api/chronology")
    assert empty.json() == {"centre": None, "apart": 0, "untold": 0} | {
        name: [] for name in LISTS
    }
    assert empty.headers["cache-control"] == "no-store"
    import_gramps(data, FAMILY)
    before = (data / "arbre.sqlite").read_bytes()
    found = client.get("/api/chronology").json()
    assert found["people"][found["centre"]]["id"] == "I0000"
    assert client.get("/api/chronology?centre=I9999").status_code == 404
    assert (data / "arbre.sqlite").read_bytes() == before
    client.cookies.clear()
    assert client.get("/api/chronology").status_code == 401


# A crafted import


def crowd(tree, count):
    """A family without parents, that ties `count` people."""
    family = tree.couple()
    for at in range(count):
        tree.person(f"P{at}")
        tree._add("child", family=family, person=f"P{at}")
    return family


def test_one_event_noted_by_a_crowd_and_many_times(tree):
    crowd(tree, 300)
    event = tree.at("P0", "x" * 5000, "1850", label="é" * 5000 + ", Pays")
    tree.tree.execute("UPDATE event SET description = ?", ("w" * 200_000,))
    for at in range(300):
        for _ in range(10):
            tree._add("participant", event=event, person=f"P{at}", role="Primary")
        for date in ("1860", "1870", "1880"):
            tree.at(f"P{at}", "Census", date)
    found = read_chronology(tree.tree, "P0")
    assert len(found["events"]) == 901 and len(found["stories"]) == 300
    said = json.dumps(found, ensure_ascii=False)
    assert "x" * 501 not in said and "w" * 501 not in said
    assert len(said) < 1_500_000


@pytest.mark.parametrize("kind", ["Birth", "Marriage", "Death"])
def test_thousands_of_versions_and_of_unions(tree, kind):
    """Neither the versions of one fact, nor the wives of one man, are multiplied."""
    crowd(tree, 1500)
    for at in range(1, 1500):
        family = tree.couple("P0", f"P{at}")
        tree.at(None, kind, str(1000 + at % 900), role="Family", family=family)
        tree.at("P0", kind, str(1000 + at % 900), label=f"Village {at}, Pays")
    started = process_time()
    found = read_chronology(tree.tree, "P0")
    assert process_time() - started < 3
    assert len(json.dumps(found)) < 4_000_000


def test_the_longest_stories_give_way_when_there_is_too_much(tree, monkeypatch):
    """One event of a couple makes three sentences, and a small file can have a
    thousand couples at each of them."""
    for key in ("Ada", "Bob"):
        tree.person(key)
        for date in ("1850", "1860", "1870"):
            tree.at(key, "Census", date)
    family = tree.couple("Ada", "Bob")
    for year in range(1700, 1760):
        tree.at(None, "Residence", str(year), role="Family", family=family)
    tree.at("Cleo", date="1890")
    tree.at("Cleo", "Census", "1900")
    tree.at("Cleo", "Census", "1910")
    link(tree, "Cleo", "Ada", "Bob")
    whole = read(tree)
    assert whole["untold"] == 0 and len(whole["stories"]) == 4

    monkeypatch.setattr(chronology, "MOST_TOLD", 1000)
    cut = read(tree)
    assert cut["untold"] == 3
    # The one that is short is whole, and no fact is missing.
    assert cut["stories"] == {("Cleo",): whole["stories"]["Cleo",]}
    assert cut["facts"] == whole["facts"]


def test_the_answer_written_in_parts_is_the_same():
    long = [[at, {"said": f"Élie {at}"}] for at in range(1203)]
    found = {"centre": None, "facts": long, "people": [], "one": [1], "untold": 2}
    body = b"".join(chronology._write(deepcopy(found)))
    assert json.loads(body) == found


def test_too_many_at_once_are_told_to_wait(client):
    """Each one that waits keeps a thread that the rest of the application needs."""
    room = 0
    while chronology._waiting.acquire(blocking=False):
        room += 1
    try:
        busy = client.get("/api/chronology")
        assert (busy.status_code, busy.json()["detail"]) == (503, chronology.BUSY)
    finally:
        for _ in range(room):
            chronology._waiting.release()
    assert client.get("/api/chronology").status_code == 200
