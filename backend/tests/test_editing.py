"""What the user corrects by hand: only that changes, and it can all be taken back."""

import json
import re
import shutil
from contextlib import closing
from datetime import timedelta
from time import process_time

import pytest
from test_living import Family
from test_news import records, write

from geneacine import editing, portraits
from geneacine.importing import check_gedcom
from geneacine.records import differences
from geneacine.tree import open_to_read
from geneacine.undo import Who, event_of, refusal

# As build_family.py numbers them. The miller was only a witness at the second wedding,
# and his birth is proved.
MILLER, WEAVER, MOTHER, NOTED = "I0007", "I0009", "I0002", "I0099"
BIRTH, CENSUS, WEDDING, SECOND = "E0008", "E0707", "E0606", "E0607"
CROSSING, VALBRUME, SAINTE_ORLINE = "E0705", "P0005", "P0001"
VALUES = ("type", "date", "place", "place_id", "description")


@pytest.fixture(autouse=True)
def no_copy(request, monkeypatch):
    """The GEDCOM written after each batch is tried once, and takes longest."""
    if "with_gedcom" not in request.fixturenames:
        monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)


@pytest.fixture
def with_gedcom():
    pass


@pytest.fixture
def demo(client, data, ready):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return client


def read_form(client, person):
    answer = client.get("/api/edit", params={"person": person})
    assert answer.status_code == 200, answer.text
    return answer.json()


def event_of_form(client, event, person=MILLER):
    return next(
        one for one in read_form(client, person)["events"] if one["id"] == event
    )


def change(client, event, person=MILLER, preview=False, **said):
    now = event_of_form(client, event, person)
    asked = {name: now[name] for name in (*VALUES, "version")} | said
    where = {"id": event, "preview": preview}
    return client.put("/api/edit/event", params=where, json=asked)


def rename(client, person, **said):
    form = read_form(client, person)
    names = ("version", "given", "call", "prefix", "surname", "sex")
    asked = {name: form[name] for name in names} | said
    return client.put("/api/edit/person", params={"id": person}, json=asked)


def add(client, person=MILLER, preview=False, **said):
    asked = {"person": person, "type": "Residence", "date": "", "place": ""}
    asked |= {"description": ""} | said
    return client.post("/api/edit/event", params={"preview": preview}, json=asked)


def remove(client, event, person=MILLER, **said):
    asked = {"id": event, "person": person}
    asked["version"] = event_of_form(client, event, person)["version"]
    return client.delete("/api/edit/event", params=asked | said)


def done(answer):
    assert answer.status_code in (200, 201), answer.text
    return answer.json()


def refused(answer, status, *said):
    assert answer.status_code == status, answer.text
    detail = answer.json()["detail"]
    assert all(one in detail for one in said), detail
    return answer.json()


def preview(client, what):
    answer = client.get("/api/news/undo", params={"what": what})
    assert answer.status_code == 200, answer.text
    return answer.json()


def take_back(client, what, **said):
    asked = {"what": what, "digest": preview(client, what)["digest"]} | said
    return client.post("/api/news/undo", params=asked)


def row(data, table, key):
    return records(data)[table][key]


def batches(data):
    with closing(open_to_read(data)) as tree:
        return tree.execute("SELECT count(*) FROM batch").fetchone()[0]


# A date, as one says it


@pytest.mark.parametrize(
    ("said", "understood", "first", "last"),
    [
        ("vers 1850", "vers 1850", "1840-01-01", "1860-12-31"),
        ("v. 1850", "vers 1850", "1840-01-01", "1860-12-31"),
        ("Environ 1850", "vers 1850", "1840-01-01", "1860-12-31"),
        ("12 mars 1893", "12 mars 1893", "1893-03-12", "1893-03-12"),
        ("le 1er mars 1893", "1er mars 1893", "1893-03-01", "1893-03-01"),
        ("en mars 1893", "mars 1893", "1893-03-01", "1893-03-31"),
        ("12 févr. 1893", "12 février 1893", "1893-02-12", "1893-02-12"),
        ("v. sept 1893", "vers septembre 1893", "1883-01-01", "1903-12-31"),
        ("12 mars 1893.", "12 mars 1893", "1893-03-12", "1893-03-12"),
        ("1893 ?", "vers 1893", "1883-01-01", "1903-12-31"),
        ("en 1893 ?", "vers 1893", "1883-01-01", "1903-12-31"),
        ("le 12 mars 1893 ?", "vers le 12 mars 1893", "1883-01-01", "1903-12-31"),
        ("1850-1855 ?", "entre 1850 et 1855", "1850-01-01", "1855-12-31"),
        ("1 er mars 1893", "1er mars 1893", "1893-03-01", "1893-03-01"),
        ("avant 1893 ?", "avant 1893", None, "1892-12-31"),
        ("1850-1855", "entre 1850 et 1855", "1850-01-01", "1855-12-31"),
        # The day comes first, here.
        ("03/04/1893", "3 avril 1893", "1893-04-03", "1893-04-03"),
        ("avant 1900", "avant 1900", None, "1899-12-31"),
        ("après le 3 mai 1900", "après le 3 mai 1900", "1900-05-04", None),
        (
            "entre 1850 et 1855",
            "entre 1850 et 1855",
            "1850-01-01",
            "1855-12-31",
        ),
        (
            "3 brumaire an IX",
            "3 brumaire an IX (25 octobre 1800)",
            "1800-10-25",
            "1800-10-25",
        ),
        ("3 Brumaire an 9", "3 brumaire an IX (25 octobre 1800)", *["1800-10-25"] * 2),
    ],
)
def test_a_date_is_said_back_as_it_is_understood(client, said, understood, first, last):
    answer = client.post("/api/edit/date", json={"said": said})
    assert done(answer) == {"said": understood, "days": [first, last]}


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("", "pas comprise"),
        ("à la Saint-Jean", "pas comprise"),
        ("juıl 1893", "pas comprise"),
        # Of nobody knows which century.
        ("12/03/93", "pas comprise"),
        ("30 février 1850", "Cette date n’existe pas."),
        ("31/13/1850", "Cette date n’existe pas."),
        ("6 jour complémentaire an 2", "Cette date n’existe pas."),
        ("12 mars 2093", "dans le futur"),
        ("an 99", "pas comprise"),
        ("1850\u202e", "invisibles"),
    ],
)
def test_a_date_that_is_not_understood_says_so(client, said, why):
    refused(client.post("/api/edit/date", json={"said": said}), 422, why)


# The true values


def test_a_form_has_the_whole_values_and_not_those_of_the_panel(demo, data):
    long = "Le Mas, " * 90 + "France"
    query = "UPDATE place SET label = ? WHERE id = ?"
    write(data, lambda tree: tree.execute(query, (long, VALBRUME)))
    birth = event_of_form(demo, BIRTH)
    assert birth["place"] == long and birth["place_id"] == VALBRUME
    assert (birth["type"], birth["date"]) == ("Birth", "14 février 1901")
    assert birth["cited"] and birth["proof"] == "prouve"
    form = read_form(demo, MILLER)
    assert (form["given"], form["surname"], form["sex"]) == ("Barnabé", "Valombre", "M")
    assert "I0008" in [one["partner"]["id"] for one in form["couples"]]
    assert "Birth" in form["types"]["person"] and "Marriage" in form["types"]["couple"]
    # What was not touched, however long, is not read again.
    done(change(demo, BIRTH, description="au moulin"))
    assert row(data, "event", BIRTH)["place"] == VALBRUME


def test_somebody_who_is_not_there(demo):
    asked = {"person": "I9999"}
    assert demo.get("/api/edit", params=asked).status_code == 404
    assert add(demo, "I9999").status_code == 404
    said = {"version": "", "given": "", "call": "", "prefix": "", "surname": "A"}
    answer = demo.put(
        "/api/edit/person", params={"id": "I9999"}, json=said | {"sex": "F"}
    )
    assert answer.status_code == 404


# Saving


def test_a_name_and_a_sex_and_nothing_else(demo, data):
    before = row(data, "person", MOTHER)
    done(rename(demo, MOTHER, given=" Clémence  Aurore ", sex="X"))
    after = row(data, "person", MOTHER)
    # The other names, the sources and the rest of the usual name.
    assert after["name"][0]["given"] == "Clémence Aurore" and after["sex"] == "X"
    before["name"][0]["given"], before["sex"] = "Clémence Aurore", "X"
    assert after == before and len(after["name"]) == 2


def test_a_name_for_who_had_none(demo, data):
    refused(rename(demo, "I0286"), 422, "Rien n’a changé")
    done(rename(demo, "I0286", surname="Lormerai"))
    assert [one["surname"] for one in row(data, "person", "I0286")["name"]] == [
        "Lormerai"
    ]
    refused(rename(demo, "I0286", surname=""), 422, "Un prénom ou un nom")
    refused(rename(demo, "I0286", given="a" * 101), 422, "Prénoms : 101 caractères")


def test_an_event_keeps_what_the_form_does_not_show(demo, data):
    def attach(tree):
        tree.execute(
            "INSERT INTO note_link (note, event) VALUES ('N0002', ?)", (BIRTH,)
        )
        tree.execute(
            "INSERT INTO participant (event, person, role) VALUES (?, ?, 'Witness')",
            (BIRTH, WEAVER),
        )

    write(data, attach)
    before = row(data, "event", BIRTH)
    there = [row(data, "person", one)["participant"] for one in (MILLER, WEAVER)]
    done(change(demo, BIRTH, date="vers mars 1902"))
    after = row(data, "event", BIRTH)
    assert json.loads(after["date"]) == {"kind": "about", "start": "1902-03"}
    assert (after["date_min"], after["date_max"]) == ("1892-01-01", "1912-12-31")
    changed = {name for name in after if after[name] != before[name]}
    assert changed == {"date", "date_min", "date_max", "proof"}
    assert len(after["citation_link"]) == len(after["note_link"]) == 1
    assert there == [
        row(data, "person", one)["participant"] for one in (MILLER, WEAVER)
    ]


def test_a_date_that_was_not_touched_stays_as_it_was_recorded(demo, data):
    old = {"kind": "exact", "start": "1745-02-11", "newyear": "Mar25"}
    text = {"kind": "text", "text": "vers 1850"}

    def record(tree):
        for key, date in ((CENSUS, old), (CROSSING, text)):
            query = "UPDATE event SET date = ? WHERE id = ?"
            tree.execute(query, (json.dumps(date), key))

    write(data, record)
    done(change(demo, CENSUS, description="six au moulin"))
    assert json.loads(row(data, "event", CENSUS)["date"]) == old
    # A text that an import could not read.
    done(change(demo, CROSSING, WEAVER, description="par bateau"))
    assert row(data, "event", CROSSING)["date_max"] == "1860-12-31"


def test_what_a_record_proved_is_asked_again(demo, data):
    done(change(demo, BIRTH, date="1902"))
    assert row(data, "event", BIRTH)["proof"] == "sans_source"
    # "The record does say so."
    done(change(demo, BIRTH, date="1903", proof="prouve"))
    assert row(data, "event", BIRTH)["proof"] == "prouve"
    # Any other label stays, and nothing is proved without a record.
    done(change(demo, CENSUS, date="1937"))
    assert row(data, "event", CENSUS)["proof"] == "probable"
    refused(change(demo, SECOND, proof="prouve"), 422, "acte déjà attaché")
    # The one of the user is only for a parent.
    assert change(demo, CENSUS, proof="connu").status_code == 422


def test_a_place_of_the_tree_is_used_again(demo, data):
    known = records(data)["place"]
    said = "sainte-orline, correze, limousin, FRANCE"
    done(change(demo, CENSUS, place=said))
    assert row(data, "event", CENSUS)["place"] == SAINTE_ORLINE
    assert records(data)["place"] == known
    done(change(demo, CENSUS, place="Le Hameau, Limousin, France"))
    new = row(data, "place", row(data, "event", CENSUS)["place"])
    assert (new["label"], new["region"]) == ("Le Hameau, Limousin, France", "Limousin")
    assert new["latitude"] is None and new["country"] == "France"
    done(change(demo, CENSUS, place=""))
    assert row(data, "event", CENSUS)["place"] is None


def test_two_places_of_the_same_name_are_not_mixed_up(demo, data):
    def twin(tree):
        label = "SELECT 'P9999', label FROM place WHERE id = ?"
        tree.execute(f"INSERT INTO place (id, label) {label}", (VALBRUME,))
        tree.execute("UPDATE event SET place = 'P9999' WHERE id = ?", (CENSUS,))

    write(data, twin)
    done(change(demo, CENSUS, description="six au moulin"))
    assert row(data, "event", CENSUS)["place"] == "P9999"
    done(change(demo, CENSUS, place_id=VALBRUME))
    assert row(data, "event", CENSUS)["place"] == VALBRUME


def test_an_event_is_added_once(demo, data):
    said = {"type": "Occupation", "date": "vers 1930", "description": "Meunier"}
    event = done(add(demo, **said))["event"]
    new = row(data, "event", event)
    assert (new["proof"], new["date_min"]) == ("sans_source", "1920-01-01")
    mine = row(data, "person", MILLER)["participant"][-1]
    assert (mine["event"], mine["role"]) == (event, "Primary")
    refused(add(demo, **said), 409, "déjà sur la fiche")


def test_a_marriage_is_the_one_of_a_couple(demo, data):
    said = {"type": "Marriage Contract", "date": "1930"}
    refused(add(demo, **said), 422, "couple")
    refused(add(demo, type="Birth", family="F0003"), 422, "personne")
    refused(add(demo, WEAVER, **said, family="F0003"), 422, "pas celui")
    event = done(add(demo, **said, family="F0003"))["event"]
    assert [one["event"] for one in row(data, "family", "F0003")["participant"]] == [
        WEDDING,
        event,
    ]
    refused(change(demo, WEDDING, type="Birth"), 422, "couple")
    refused(change(demo, BIRTH, type="Marriage"), 422, "couple")
    refused(change(demo, BIRTH, type="Naissance"), 422, "type")
    done(change(demo, BIRTH, type="Baptism"))
    done(change(demo, WEDDING, type="Residence"))


def test_removing_an_event_leaves_it_to_those_who_lived_it(demo, data):
    before = records(data)
    # He was only a witness there.
    assert event_of_form(demo, SECOND)["stays"]
    done(remove(demo, SECOND))
    after = records(data)
    assert differences(before, after) == {"person": ["I0007 (participant)"]}
    # A birth goes, but not the record that proved it.
    assert not event_of_form(demo, BIRTH)["stays"]
    done(remove(demo, BIRTH))
    now = records(data)
    assert BIRTH not in now["event"] and now["citation"] == after["citation"]
    # That of the couple, for both.
    done(remove(demo, WEDDING))
    assert WEDDING not in records(data)["event"]
    asked = {"id": WEDDING, "person": MILLER, "version": ""}
    assert demo.delete("/api/edit/event", params=asked).status_code == 404


def test_an_event_that_several_people_lived(demo, data):
    query = "INSERT INTO participant (event, person) VALUES (?, ?)"
    write(data, lambda tree: tree.execute(query, (CENSUS, WEAVER)))
    done(remove(demo, CENSUS))
    assert CENSUS in records(data)["event"]
    assert not event_of_form(demo, CENSUS, WEAVER)["stays"]


# Nobody passes for dead without a word


@pytest.fixture
def parent(client, data):
    """Nobody knows when Ada was born, but her son is of 1980."""

    def draw(tree):
        family = Family(tree)
        family.person("Ada")
        family.person("Bob", Birth="1980")
        family.couple(None, "Ada", "Bob")

    write(data, draw)
    return client


def test_a_couple_with_many_children_and_events_opens_fast(client, data):
    """The children are not read again for each event."""

    def draw(tree):
        family = Family(tree)
        for key in ("Ada", *(f"C{at}" for at in range(3000))):
            family.person(key)
        home = family.couple(None, "Ada", *(f"C{at}" for at in range(3000)))
        for _ in range(3000):
            family.event("Marriage", "1850", role="Family", family=home)

    write(data, draw)
    with closing(open_to_read(data)) as tree:
        started = process_time()
        form = editing.read_form(tree, "Ada")
        assert process_time() - started < 3
    assert len(form["events"]) == 3000


def test_who_would_pass_for_dead_is_named_first(parent, data):
    before, count = records(data), batches(data)
    # The wrong century, for him and for his mother.
    told = refused(change(parent, "E1", "Bob", date="1880"), 409, "vivantes")
    assert [one["id"] for one in told["dead"]] == ["Ada", "Bob"]
    # One of the two is not enough.
    told = change(parent, "E1", "Bob", date="1880", confirmed=["Bob"])
    assert [one["id"] for one in refused(told, 409)["dead"]] == ["Ada", "Bob"]
    assert records(data) == before and batches(data) == count
    both = ["Ada", "Bob"]
    undo = done(change(parent, "E1", "Bob", date="1880", confirmed=both))["undo"]
    # Alive again, without a question; and dead again, only with one.
    assert take_back(parent, undo).status_code == 204
    assert records(data) == before
    (mine,) = parent.get("/api/news").json()["yours"]
    back = mine["cancelled"]["id"]
    assert len(refused(take_back(parent, back), 409)["dead"]) == 2
    assert records(data) == before
    assert take_back(parent, back, confirmed=both).status_code == 204
    assert row(data, "event", "E1")["date_max"] == "1880-12-31"


def test_a_death_that_is_added_or_a_birth_that_goes(parent):
    asked = {"person": "Bob", "type": "Death", "date": "2020"}
    (told,) = refused(add(parent, **asked), 409)["dead"]
    assert (told["id"], told["rule"]) == ("Bob", "death")
    done(add(parent, **asked, confirmed=["Bob"]))
    # The one who has no date at all is presumed alive.
    done(remove(parent, "E1", "Bob"))


# Two at once


def test_nothing_is_written_over_what_changed_in_between(demo, data):
    old = event_of_form(demo, BIRTH)
    asked = {name: old[name] for name in (*VALUES, "version")} | {"date": "1905"}
    query = "UPDATE event SET description = 'au moulin' WHERE id = ?"
    write(data, lambda tree: tree.execute(query, (BIRTH,)))
    before = records(data)
    answer = demo.put("/api/edit/event", params={"id": BIRTH}, json=asked)
    told = refused(answer, 409, "comparez")
    assert told["now"]["description"] == "au moulin"
    assert told["yours"]["date"] == "1905" and told["yours"]["description"] == ""
    gone = {"id": BIRTH, "person": MILLER, "version": old["version"]}
    told = refused(demo.delete("/api/edit/event", params=gone), 409)
    assert told["now"]["version"] != old["version"]
    assert records(data) == before
    # From the new version, it goes through.
    asked["version"] = told["now"]["version"]
    done(demo.put("/api/edit/event", params={"id": BIRTH}, json=asked))


def test_a_date_that_cannot_be_is_told_and_not_refused(parent, data):
    """Two dates can be wrong: one of them is corrected first."""
    before = records(data)
    said = done(add(parent, "Ada", type="Birth", date="1995", preview=True))
    assert said["told"] == [] and "Bob" in said["doubts"][0]
    (birth,) = (one["id"] for one in read_form(parent, "Bob")["events"])
    assert done(change(parent, birth, "Bob", date="1981", preview=True)) == {
        "told": [],
        "doubts": [],
        "dead": [],
    }
    assert records(data) == before
    added = done(add(parent, "Ada", type="Birth", date="1950"))["event"]
    assert done(change(parent, added, "Ada", date="1995", preview=True))["doubts"]
    done(change(parent, added, "Ada", date="1995"))


def test_a_date_that_cannot_be_is_told_in_words(demo):
    """A search reads the numbers of the events, nobody else does."""
    (death,) = (
        one["id"] for one in read_form(demo, MILLER)["events"] if one["type"] == "Death"
    )
    said = done(change(demo, death, date="1890", preview=True))["doubts"]
    assert said and not [one for one in said if re.search(r"\b[EIF]\d+", one)]


def test_a_new_record_or_another_name_is_another_version(demo, data):
    birth, form = event_of_form(demo, BIRTH), read_form(demo, MILLER)

    def act(tree):
        tree.execute("DELETE FROM citation_link WHERE event = ?", (BIRTH,))
        tree.execute("UPDATE name SET nick = 'Nabé' WHERE person = ?", (MILLER,))

    write(data, act)
    refused(change(demo, BIRTH, date="1905", version=birth["version"]), 409)
    told = refused(rename(demo, MILLER, given="B", version=form["version"]), 409)
    assert told["yours"]["given"] == "B" and told["now"]["given"] == "Barnabé"


# Taking it back


EDITS = {
    "name": lambda client: rename(client, MOTHER, given="Aurore", sex="U"),
    "first name": lambda client: rename(client, "I0286", surname="Lormerai"),
    "event": lambda client: change(client, BIRTH, date="1905", place="Le Hameau"),
    "added": lambda client: add(client, date="1920", place="Le Hameau, France"),
    "witness": lambda client: remove(client, SECOND),
    "removed": lambda client: remove(client, BIRTH),
    "with a note and a photo": lambda client: remove(client, "E0703", NOTED),
}


def what_it_says(line):
    return line["what"], line["state"], str(line.get("changes"))


@pytest.mark.parametrize("edit", EDITS.values(), ids=EDITS)
def test_each_change_is_taken_back_exactly_and_put_back(demo, data, edit):
    before = records(data)
    undo, after = done(edit(demo))["undo"], records(data)
    assert after != before
    told = preview(demo, undo)
    assert told["what"] == "yours" and not told["stops"] and told["lines"]
    assert take_back(demo, undo).status_code == 204
    assert records(data) == before
    # Twice is once.
    assert preview(demo, undo)["nothing"]
    (mine,) = demo.get("/api/news").json()["yours"]
    assert mine["id"] == undo
    # What comes back reads as what was done, not as what took it off.
    again = preview(demo, mine["cancelled"]["id"])["lines"]
    assert sorted(map(what_it_says, again)) == sorted(map(what_it_says, told["lines"]))
    assert take_back(demo, mine["cancelled"]["id"]).status_code == 204
    assert records(data) == after
    (mine,) = demo.get("/api/news").json()["yours"]
    assert mine["cancelled"] is None


def test_what_came_since_is_not_lost_by_taking_it_back(demo, data):
    first = done(add(demo, date="1920"))
    second = done(change(demo, first["event"], date="1921"))
    told = preview(demo, first["undo"])
    assert told["stops"][0]["by"] == "you" and told["stops"][0]["why"] == "changed"
    assert take_back(demo, first["undo"]).status_code == 409
    assert take_back(demo, second["undo"]).status_code == 204
    # A search found the record that says it.
    query = (
        "INSERT INTO citation_link (citation, event) SELECT min(id), ? FROM citation"
    )
    write(data, lambda tree: tree.execute(query, (first["event"],)))
    before = records(data)
    assert preview(demo, first["undo"])["stops"][0]["by"] == "search"
    assert take_back(demo, first["undo"]).status_code == 409
    assert records(data) == before


def test_what_news_keeps_of_it(demo, data):
    demo.put("/api/news/seen", params={"mark": demo.get("/api/news").json()["mark"]})
    undo = done(change(demo, BIRTH, date="1905"))["undo"]
    news = demo.get("/api/news").json()
    assert not news["new"] and not news["lines"] and not news["people"]
    (mine,) = news["yours"]
    assert mine["id"] == undo and mine["at"] and mine["cancelled"] is None
    (line,) = mine["lines"]
    assert line["person"]["id"] == MILLER and line["type"] == "Birth"
    assert {"what": "date", "before": "14 février 1901", "after": "1905"} in line[
        "changes"
    ]
    # Only what the user did is taken back so.
    write(data, lambda tree: tree.execute("UPDATE event SET handle = NULL"))
    answer = demo.get("/api/news/undo", params={"what": f"u{batches(data)}"})
    assert answer.status_code == 404


def test_the_news_say_what_of_a_name_was_corrected(demo):
    done(rename(demo, MILLER, call="Nabé"))
    (mine, *_) = demo.get("/api/news").json()["yours"]
    (line,) = mine["lines"]
    assert line["changes"] == [{"what": "call", "before": "", "after": "Nabé"}]


def test_a_search_does_not_write_again_what_the_user_removed(demo, data):
    who, birth = Who(MILLER, "Barnabé Valombre"), row(data, "event", BIRTH)
    label = event_of_form(demo, BIRTH)["place"]
    fact = event_of(who, "Birth", json.loads(birth["date"]), label)

    def said_no(proofs=()):
        with closing(open_to_read(data)) as tree:
            return refusal(tree, fact, proofs)

    assert said_no() is None
    undo = done(remove(demo, BIRTH))["undo"]
    assert said_no() and said_no([("Un autre registre", "vue 3")]) is None
    take_back(demo, undo).raise_for_status()
    assert said_no() is None
    # What they added and took back says no to nobody.
    added = done(add(demo, date="1920"))["undo"]
    take_back(demo, added).raise_for_status()
    fact = event_of(who, "Residence", {"kind": "exact", "start": "1920"})
    assert said_no() is None


def test_one_copy_of_the_tree_for_many_saves(demo, data, monkeypatch):
    def copies():
        return len([*(data / "copies").glob("arbre-*")])

    before = copies()
    undo = done(change(demo, BIRTH, date="1905"))["undo"]
    done(change(demo, CENSUS, date="1937"))
    take_back(demo, undo).raise_for_status()
    done(rename(demo, MOTHER, given="Aurore"))
    assert copies() == before + 1
    monkeypatch.setattr(portraits, "BACKUP_EVERY", timedelta())
    done(rename(demo, MOTHER, given="Clémence"))
    assert copies() == before + 2


def test_the_gedcom_follows(demo, data, with_gedcom):
    done(
        change(demo, BIRTH, date="3 brumaire an IX", place="Le Hameau", proof="prouve")
    )
    assert check_gedcom(data) == ({}, True)


# Who asks


def test_only_the_user_from_our_own_page(demo, data):
    before = records(data)
    birth = event_of_form(demo, BIRTH)
    asked = {name: birth[name] for name in (*VALUES, "version")} | {"date": "1905"}
    removed = {"id": BIRTH, "person": MILLER, "version": birth["version"]}
    requests = [
        ("PUT", "/api/edit/person", {"id": MILLER}, {}),
        ("PUT", "/api/edit/event", {"id": BIRTH}, asked),
        ("POST", "/api/edit/event", {}, {"person": MILLER}),
        ("DELETE", "/api/edit/event", removed, None),
        ("POST", "/api/edit/date", {}, {"said": "1850"}),
    ]
    for method, path, query, body in requests:
        for origin in ("https://ailleurs.example", "null", ""):
            answer = demo.request(
                method, path, params=query, json=body, headers={"Origin": origin}
            )
            assert answer.status_code == 403, (method, path)
    demo.cookies.clear()
    for method, path, query, body in [*requests, ("GET", "/api/edit", {}, None)]:
        answer = demo.request(method, path, params=query, json=body)
        assert answer.status_code == 401, (method, path)
    assert records(data) == before


@pytest.mark.parametrize(
    "said",
    [
        {"date": None},
        {"date": 1850},
        {"date": "hier"},
        {"type": ""},
        {"place": "a" * 501},
        {"place": "\ud800"},
        {"description": "un\x00deux"},
        {"description": "a" * 10_001},
        {"proof": "candidat"},
        {"confirmed": "I0001"},
    ],
)
def test_what_is_malformed_writes_nothing(demo, data, said):
    before, count = records(data), batches(data)
    now = event_of_form(demo, BIRTH)
    asked = {name: now[name] for name in (*VALUES, "version")} | said
    answer = demo.put(
        "/api/edit/event",
        params={"id": BIRTH},
        content=json.dumps(asked),
        headers={"Content-Type": "application/json"},
    )
    assert answer.status_code == 422, answer.text
    assert records(data) == before and batches(data) == count


def test_a_save_that_changes_nothing_is_not_kept(demo, data):
    count = batches(data)
    refused(change(demo, BIRTH), 422, "Rien n’a changé")
    refused(rename(demo, MILLER, given="Barnabé "), 422, "Rien n’a changé")
    assert batches(data) == count
