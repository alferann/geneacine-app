"""Going up from somebody: who is finished, who comes next, and the queue."""

import json
import signal
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date as Day
from datetime import timedelta
from time import process_time

import pytest
from PIL import Image
from test_agents import told
from test_news import NIGHT, write
from test_research import DONATIEN, MELANIE, QUESTION, ZEPHYR, forget, reveal
from test_research import add as ask
from test_research import put as put_research
from test_research import see as see_queue
from test_working import TWO, calls, start

from geneacine import climbing, research, working
from geneacine.application import open_application
from geneacine.kinds import KINDS, name_kind, read_lives, read_proved, settle
from geneacine.news import add_searched
from geneacine.proposal import submit
from geneacine.reading import MASKED, read_journal
from geneacine.tree import batch, open_to_read, open_tree
from geneacine.working import work

TODAY = Day(2026, 12, 29)
ROOT = "I0001"
SITE = "https://demo.invalid"


def see(client):
    answer = client.get("/api/climb")
    assert answer.status_code == 200, answer.text
    return answer.json()


def climb(client, person, status=204, **more):
    answer = client.post("/api/climb", json={"person": person} | more)
    assert answer.status_code == status, answer.text
    return answer.json()["detail"] if status != 204 else None


def put(client, status=204, path="", **query):
    answer = client.put(f"/api/climb{path}", params=query)
    assert answer.status_code == status, answer.text


def states(client):
    return {one["person"]["id"]: one["state"] for one in see(client)["people"]}


def lines(base):
    """Whom each search of the climb was about, the first one first."""
    query = "SELECT person FROM research WHERE of_climb ORDER BY id"
    return [row[0] for row in base.execute(query)]


def research_about(base, person, session):
    """A search of the user that ended."""
    query = (
        "INSERT INTO research (made_at, place, question, person, state, session)"
        " VALUES ('2027', 1, 'Qui ?', ?, 'finie', ?)"
    )
    return base.execute(query, (person, session)).lastrowid


def look_for(base, *people, but=(), answered=True, session=NIGHT):
    """As if a search had looked for each kind of act, and found none."""
    for person in people:
        for kind in KINDS.keys() - {*but}:
            how = {"kind": kind, "answered": answered}
            add_searched(base, session, "Mairie", KINDS[kind].said, person, **how)


# What is expected of whom


@pytest.mark.parametrize(
    ("sex", "events", "missing"),
    [
        # Nothing known: only what is for the dead is not to be looked for.
        ("U", {}, "armee deces notaire cimetiere"),
        ("M", {}, "deces notaire cimetiere"),
        ("M", {"Birth": "1850"}, ""),
        ("F", {"Birth": "1850"}, "armee"),
        # Too old for the census, the tombs and the army, or too young.
        ("M", {"Birth": "1601"}, "recensement armee presse cimetiere"),
        # Even with no birth, nobody born from 1680 could serve before 1698.
        ("M", {"Burial": "1697"}, "recensement armee presse cimetiere"),
        ("M", {"Death": "1698"}, "recensement presse cimetiere"),
        ("M", {"Birth": "1960"}, "deces recensement armee notaire cimetiere"),
        ("M", {"Birth": "2020"}, "mariage deces recensement armee notaire cimetiere"),
        # Dead as a child.
        ("M", {"Birth": "1850", "Death": "1853"}, "mariage armee notaire"),
        ("M", {"Birth": "1850", "Death": "1868"}, ""),
    ],
)
def test_the_kinds_that_make_sense_for_somebody(family, sex, events, missing):
    family.person("Ada", **events)
    family.tree.execute("UPDATE person SET sex = ?", (sex,))
    kinds = settle(read_lives(family.tree, TODAY)["Ada"], (), ())
    assert KINDS.keys() - kinds.keys() == {*missing.split()}
    assert {*kinds.values()} == {"a_chercher"}


def test_only_a_proved_fact_of_their_own_is_an_act_that_was_found(family):
    for key in ("Ada", "Bo", "Cy"):
        family.person(key)
    family.event("Baptism", "1850", person="Ada", proof="prouve")
    family.event("Census", "1851", person="Ada", proof="probable")
    family.event("Burial", "1900", person="Ada", role="Witness", proof="prouve")
    both = family.couple("Bo", "Ada", "Cy")
    family.event("Marriage", "1870", role="Family", family=both, proof="prouve")
    assert read_proved(family.tree) == {
        "Ada": {"naissance", "mariage"},
        "Bo": {"mariage"},
    }


@pytest.mark.parametrize(
    ("sought", "kind"),
    [
        ("Décès de 1880 à 1890", "deces"),
        ("Acte de naissance, vers 1812", "naissance"),
        ("Son contrat de mariage", "notaire"),
        ("L’avis de décès", "presse"),
        ("Mariage de ses parents", None),
        ("Où il a vécu", None),
        ("", None),
    ],
)
def test_a_request_made_before_the_kinds_is_known_by_its_first_word(sought, kind):
    assert name_kind(None, sought) == kind
    assert name_kind("arbres", sought) == "arbres"


def test_a_site_that_did_not_answer_is_to_do_again(queue, base):
    climb(queue, DONATIEN)

    def kinds():
        return see(queue)["people"][0]["kinds"]

    assert kinds()["deces"] == "a_chercher"
    add_searched(base, NIGHT, "Relevés", "Décès", DONATIEN)
    assert kinds()["deces"] == "rien"
    add_searched(base, NIGHT, "Mairie", "Décès", DONATIEN, answered=False)
    assert kinds()["deces"] == "a_refaire"
    # The same request, later.
    add_searched(base, NIGHT, "Mairie", "Décès", DONATIEN)
    assert kinds()["deces"] == "rien"
    add_searched(base, NIGHT, "X", "Son acte", DONATIEN, kind="deces", found=True)
    add_searched(base, NIGHT, "Y", "Décès", DONATIEN, answered=False)
    assert kinds()["deces"] == "trouvee"
    # What was found is no search in vain, on any screen.
    said = queue.get("/api/gaps/person", params={"id": DONATIEN}).json()
    assert said["counts"]["searched"] == 2 and len(said["tries"]) == 3
    assert queue.get("/api/news").json()["counts"]["searched"] == 2


# What a lot says of it


def test_a_lot_says_which_kind_and_an_old_one_still_passes(queue, data, base):
    who = {"numero": DONATIEN, "nom_attendu": "Donatien Tisserel"}
    look = {"ou": "Mairie", "quoi": "Lui", "personne": "x", "a_repondu": True}

    def hand_in(*searches):
        lot = {"session": "2027-01-03T02:10", "pourquoi": "x"}
        lot |= {"personnes": {"x": who}, "recherches": [*searches]}
        return submit(data, lot, write=True)

    two = look | {"sorte": "deces"}, look | {"sorte": "armee", "trouve": True}
    assert hand_in(look, *two)["ecrit"]
    query = "SELECT kind, found FROM searched ORDER BY id"
    rows = [tuple(row) for row in base.execute(query)]
    assert rows == [(None, 0), ("deces", 0), ("armee", 1)]
    # Handed in again, it is noted once.
    assert hand_in(look, *two)["recherches"] == []
    assert "sorte" in hand_in(look | {"sorte": "photo"})["refuse"][0]["ou"]
    silent = look | {"sorte": "deces", "trouve": True, "a_repondu": False}
    assert "n’a rien donné" in hand_in(silent)["refuse"][0]["pourquoi"]
    with closing(open_to_read(data)) as tree:
        left = climbing.kinds_left(tree, DONATIEN)
    assert "deces" not in left and "armee" not in left and "presse" in left


@pytest.mark.parametrize("own", [False, True])
def test_a_note_only_counts_when_its_search_was_about_that_person(grown, base, own):
    """One lot could otherwise end the whole climb. The figures of the gaps still
    have it."""
    climb(grown, "R")
    research_about(base, "M" if own else "R", session="recherche 1")
    for person in ("R", "M"):
        look_for(base, person, session="recherche 1")
    assert states(grown) == (
        {"R": "a_chercher"}
        if own
        else {"R": "finie", "F": "a_chercher", "M": "a_chercher"}
    )
    look_for(base, "R")
    assert (states(grown)["M"] == "finie") == own
    said = grown.get("/api/gaps/person", params={"id": "M"}).json()
    assert said["counts"]["searched"] == len(KINDS)


def test_the_note_of_another_search_does_not_hide_their_own(grown, base):
    climb(grown, "R")
    look_for(base, "R")
    research_about(base, "M", session="recherche 1")
    look_for(base, "R", session="recherche 1", answered=False)
    assert states(grown)["R"] == "finie"
    assert set(see(grown)["people"][0]["kinds"].values()) == {"rien"}


# What a search is told of it


def left_to(data, person):
    with closing(open_to_read(data)) as tree:
        return {*climbing.kinds_left(tree, person)}


def proved(key, kind, year, private=0, **who):
    said = f"'{key}', '{kind}', '{year}-01-01', '{year}-12-31', {private}, 'prouve'"
    lines = [
        "INSERT INTO event (id, type, date_min, date_max, private, proof)"  # noqa: S608
        f" VALUES ({said})"
    ]
    for one, column in who.items():
        role = "Family" if column == "family" else "Primary"
        lines.append(
            f"INSERT INTO participant (event, {column}, role)"  # noqa: S608
            f" VALUES ('{key}', '{one}', '{role}')"
        )
    return lines


# Each time, what `lire` hides about FF, a man, and the kinds whose lack would tell it.
HIDDEN = {
    "a wedding": (
        [
            *proved("E1", "Marriage", 1850, HF="family"),
            "UPDATE family SET private = 1 WHERE id = 'HF'",
        ],
        {"mariage"},
    ),
    "a death": (proved("E1", "Burial", 1701, 1, FF="person"), {"deces", "cimetiere"}),
    "a birth": (
        proved("E1", "Birth", 1601, 1, FF="person"),
        {"naissance", "armee", "recensement", "presse", "cimetiere"},
    ),
    "a parent": (
        [
            *proved("E1", "Death", 1590, FFF="person"),
            "UPDATE family SET private = 1 WHERE id = 'HFF'",
        ],
        {"armee", "recensement", "presse", "cimetiere"},
    ),
    "what ties two of them": (
        [
            *proved("E1", "Census", 1850, FF="person", FFF="person"),
            "UPDATE family SET private = 1 WHERE id = 'HFF'",
        ],
        {"recensement"},
    ),
}


@pytest.mark.parametrize("what", HIDDEN)
def test_the_kinds_left_say_nothing_of_what_is_confidential(grown, data, what):
    """A kind that is missing would tell it. The user still sees all of it."""
    hidden, kinds = HIDDEN[what]
    write(
        data,
        lambda tree: [
            tree.execute(one)
            for one in ("UPDATE person SET sex = 'M' WHERE id = 'FF'", *hidden)
        ],
        "import",
    )
    climb(grown, "FF")
    told = see(grown)["people"][0]["kinds"]
    assert any(told.get(kind) != "a_chercher" for kind in kinds)
    assert kinds <= left_to(data, "FF")


def test_the_kinds_left_go_with_who_is_said_to_be_alive(grown, data):
    """By a confidential child: `lire` says that they are presumed alive."""
    lines = proved("E1", "Birth", 1990, 1, R="person")
    write(data, lambda tree: [*map(tree.execute, lines)], "import")
    assert "deces" not in left_to(data, "F")


def test_the_kinds_left_have_those_to_do_again(grown, data, base):
    look_for(base, "R", but=["deces", "presse"])
    look_for(base, "R", but=KINDS.keys() - {"presse"}, answered=False)
    # He may be alive: his death is not to be looked for.
    assert left_to(data, "R") == {"presse"}


def test_what_became_of_somebody_masked_is_not_told(grown, data, base):
    add_searched(base, NIGHT, "Mairie", "Lui", "F", kind="deces", found=True)

    def told():
        with closing(open_to_read(data)) as tree:
            return read_journal(tree, base, "F")["recherches"][0]

    assert told()["sorte"] == "deces" and told()["trouve"]
    hide = "UPDATE person SET private = 1 WHERE id = 'F'"
    write(data, lambda tree: tree.execute(hide))
    assert told().keys() & {"sorte", "trouve", "a_repondu"} == {"a_repondu"}


def test_nor_of_a_search_that_would_say_about_whom_it_was(grown, data, base):
    """Its line names nobody, or names them on somebody else's."""
    add_searched(base, NIGHT, "Mairie", "Décès de Flavien", "R", kind="deces", found=1)

    def told():
        with closing(open_to_read(data)) as tree:
            return read_journal(tree, base, "R")["recherches"][0]

    assert told()["sorte"] == "deces" and told()["trouve"]
    names = "UPDATE name SET given = 'Flavien', surname = '' WHERE person = 'F'"
    hide = "UPDATE person SET private = 1 WHERE id = 'F'"
    write(data, lambda tree: [*map(tree.execute, (names, hide))])
    assert told()["quoi"] == MASKED
    assert told().keys() & {"sorte", "trouve", "a_repondu"} == {"a_repondu"}


# Who comes next


@pytest.fixture
def grown(queue, data):
    """Somebody, their parents, three of their grandparents, and one of the next."""

    def grow(tree):
        people = {"R": None, "F": "R", "M": "R", "FF": "F", "MF": "M", "MM": "M"}
        for key in (*people, "FFF"):
            tree.execute("INSERT INTO person (id, sex) VALUES (?, 'U')", (key,))
            tree.execute(
                "INSERT INTO name (person, given, surname) VALUES (?, ?, 'Orzel')",
                (key, f"Prénom{key}"),
            )
        for child, father, mother in (
            ("R", "F", "M"),
            ("F", "FF", None),
            ("M", "MF", "MM"),
            ("FF", "FFF", None),
        ):
            tree.execute(
                "INSERT INTO family (id, father, mother) VALUES (?, ?, ?)",
                (f"H{child}", father, mother),
            )
            tree.execute(
                "INSERT INTO child (family, person, father_proof, mother_proof)"
                " VALUES (?, ?, 'prouve', 'prouve')",
                (f"H{child}", child),
            )

    write(data, grow)
    return queue


def next_of(client):
    said = see(client)
    return said["next"]["id"] if said["next"] else said["why"]


def test_the_closest_generation_first_and_each_once_finished(grown, base):
    climb(grown, "R")
    assert next_of(grown) == "R" and [*states(grown)] == ["R"]
    look_for(base, "R", but=["presse"])
    assert next_of(grown) == "R"
    look_for(base, "R")
    # What was sought about somebody whose turn has not come counts already.
    look_for(base, "F", "FF")
    said = see(grown)
    assert said["next"]["id"] == "M" and said["why"] is None
    # The generation of the grandparent is further, though his way is open.
    assert {one["person"]["id"]: one["generation"] for one in said["people"]} == (
        {"R": 1, "F": 2, "M": 2, "FF": 3, "FFF": 4}
    )
    assert (said["met"], said["ancestors"]) == (5, 6)
    assert (said["finished"], said["left"]) == (3, 4)
    look_for(base, "M", "MF", "MM")
    assert next_of(grown) == "FFF"
    look_for(base, "FFF")
    assert next_of(grown) == "finie" and see(grown)["left"] == 0


def test_after_three_searches_somebody_is_finished(grown, base):
    climb(grown, "R")
    for _ in range(2):
        search(base, "R")
    # Not one that never began, one of the user, nor one that the user removed.
    search(base, "R", session=None)
    search(base, "R", of_climb=0)
    search(base, "R", state="de_cote", report=research.REMOVED)
    assert next_of(grown) == "R"
    # One that failed does not come back for ever.
    search(base, "R", state="de_cote", report="3 échecs de suite")
    assert states(grown)["R"] == "finie" and next_of(grown) == "F"
    assert "a_chercher" in see(grown)["people"][0]["kinds"].values()


def search(base, person, **said):
    """A line of the queue as it is once its search ended, or not."""
    (number,) = base.execute("SELECT count(*) FROM research").fetchone()
    said = {"state": "finie", "of_climb": 1, "session": f"recherche {number}"} | said
    said |= {"made_at": "2027", "question": "", "person": person, "place": number + 1}
    names, marks = ", ".join(said), ", ".join("?" * len(said))
    return base.execute(
        f"INSERT INTO research ({names}) VALUES ({marks})",  # noqa: S608
        tuple(said.values()),
    ).lastrowid


def test_a_question_stops_only_its_branch(grown, base):
    climb(grown, "R")
    look_for(base, "R", "F", "M")
    line = search(base, "F")
    base.execute("UPDATE research SET state = 'en_cours' WHERE id = ?", (line,))
    assert next_of(grown) == "en_cours"
    research.ask_user(base, line, "Qui étaient ses parents ?")
    said = see(grown)
    him = next(one for one in said["people"] if one["person"]["id"] == "F")
    assert him["state"] == "attend" and him["search"] == line
    assert him["asked"]["said"] == "Qui étaient ses parents ?"
    # Neither his father nor the next: the other branch goes on.
    assert {*states(grown)} == {"R", "F", "M", "MF", "MM"}
    assert said["next"]["id"] == "MF"
    look_for(base, "MF", "MM")
    assert next_of(grown) == "attend"
    put_research(grown, "reply", 200, {"text": "Non"}, id=him["asked"]["id"])
    assert next_of(grown) == "F"
    put_ended(base, line)
    assert next_of(grown) == "FF"


def put_ended(base, line):
    base.execute("UPDATE research SET state = 'finie' WHERE id = ?", (line,))


def test_somebody_left_aside_lets_their_parents_come(grown, base):
    climb(grown, "R")
    look_for(base, "R")
    line = search(base, "F")
    base.execute("UPDATE research SET state = 'en_cours' WHERE id = ?", (line,))
    research.ask_user(base, line, "Qui ?")
    put(grown, path="/pass", id="F")
    assert states(grown) == {
        "R": "finie",
        "F": "passee",
        "M": "a_chercher",
        "FF": "a_chercher",
    }
    # Nobody waits for the answer any more.
    assert see_queue(grown)["asked"] is None
    assert see_queue(grown)["ended"][0]["report"] == research.REMOVED
    answer = grown.delete("/api/climb/pass", params={"id": "F"})
    assert answer.status_code == 204
    assert states(grown)["F"] == "a_chercher" and "FF" not in states(grown)
    put(grown, 404, "/pass", id=DONATIEN)
    put(grown, 404, "/pass", id="nobody")


def test_the_card_keeps_the_blocked_branch_and_next_person(grown, base, monkeypatch):
    climb(grown, "R")
    look_for(base, "R", "M")
    research.ask_user(base, search(base, "F", state="en_cours"), "Qui ?")
    put(grown, path="/pass", id="MF")
    monkeypatch.setattr(climbing, "LINES", 2)
    said = see(grown)
    assert said["met"] == 5 and said["next"]["id"] == "MM"
    waiting, coming = said["people"]
    assert waiting["person"]["id"] == "F" and waiting["asked"]["said"] == "Qui ?"
    assert coming["person"]["id"] == "MM"


def test_somebody_confidential_is_never_searched(grown, data, base):
    def hide(tree, key="F"):
        tree.execute("UPDATE person SET private = 1 WHERE id = ?", (key,))

    climb(grown, "R")
    write(data, hide)
    look_for(base, "R", "M", "MF", "MM")
    assert states(grown)["F"] == "confidentielle" and "FF" not in states(grown)
    assert next_of(grown) == "confidentielle"
    put(grown, path="/pass", id="F")
    assert next_of(grown) == "FF"
    assert climb(grown, "F", 422, replace=True) == research.CONFIDENTIAL


@pytest.mark.parametrize("key", ["R", "F"])
def test_the_climb_stops_at_who_is_marked_from_their_panel(grown, data, base, key):
    """The one that it starts from, or an ancestor whose turn has come."""

    def mark(private, **more):
        asked = {"params": {"id": key}, "json": {"private": private} | more}
        grown.put("/api/edit/private", **asked).raise_for_status()

    climb(grown, "R")
    if key != "R":
        look_for(base, "R", "M", "MF", "MM")
    with closing(open_application(data)) as own:
        assert climbing.go_on(own, create=True)
    mark(True)
    (ended,) = see_queue(grown)["ended"]
    assert ended["person"]["id"] == key and ended["report"] == research.CONFIDENTIAL
    assert states(grown)[key] == next_of(grown) == "confidentielle"
    with closing(open_application(data)) as own:
        assert climbing.go_on(own, create=True) is None
    # Their parents have their turn once the user says so, and nobody else does.
    put(grown, path="/pass", id=key)
    assert next_of(grown) == {"R": "F", "F": "FF"}[key]
    grown.delete("/api/climb/pass", params={"id": key}).raise_for_status()
    mark(False, lifted=[key])
    assert next_of(grown) == key


def test_a_lead_is_never_followed_nor_a_common_ancestor_twice(grown, data, base):
    def tie(tree):
        # The parents of R are cousins, and the father of MF is only a lead.
        tree.execute("INSERT INTO family (id, father) VALUES ('HX', 'FFF')")
        tree.execute(
            "INSERT INTO child (family, person, father_proof) VALUES"
            " ('HX', 'MM', 'prouve'), ('HX', 'MF', 'candidat')"
        )

    climb(grown, "R")
    look_for(base, "R", "F", "M", "MF")
    write(data, tie)
    # Two ways to him, of which one is open, and then the other.
    assert "FFF" not in states(grown)
    look_for(base, "MM")
    said = see(grown)["people"]
    assert [one["person"]["id"] for one in said].count("FFF") == 1
    assert next_of(grown) == "FF"


def test_the_starting_person_can_leave_the_tree(grown, data, base):
    write(data, reveal)
    climb(grown, ZEPHYR)
    write(data, forget)
    said = see(grown)
    assert said["why"] == "introuvable" and said["people"] == []
    assert said["climb"]["person"] is None and said["climb"]["running"]
    # Another one needs nobody's leave.
    climb(grown, "R")
    assert next_of(grown) == "R"


# One climb


def test_another_one_replaces_it_once_it_is_said(grown, base):
    assert see(grown) == {"climb": None}
    put(grown, 404, running=True)
    put(grown, 404, "/pass", id="R")
    climb(grown, "R")
    put(grown, path="/pass", id="M")
    mine, theirs = (
        search(base, "R", state="a_faire"),
        search(base, "M", state="a_faire"),
    )
    # The same again is no other one.
    put(grown, running=False)
    climb(grown, "R")
    assert see(grown)["climb"]["running"] and states(grown)["R"] == "a_chercher"
    assert "PrénomR Orzel" in climb(grown, "M", 409)
    assert see(grown)["climb"]["person"]["id"] == "R"
    climb(grown, "M", replace=True)
    said = see(grown)
    assert said["climb"]["person"]["id"] == "M" and states(grown) == {"M": "a_chercher"}
    # What was to come serves the new one, unless it is about somebody else.
    kept = {one["id"] for one in see_queue(grown)["queue"]}
    assert theirs in kept and mine not in kept
    assert climb(grown, "nobody", 404, replace=True) == research.GONE


def test_without_a_tree_there_is_none(client, data):
    assert climb(client, ROOT, 404) == research.NO_TREE
    assert see(client) == {"climb": None}
    assert not (data / "arbre.sqlite").exists()


def test_everything_is_closed_and_a_get_writes_nothing(grown, data, base):
    climb(grown, "R")
    routes = [
        ("GET", ""),
        ("POST", ""),
        ("PUT", "?running=false"),
        ("PUT", "/pass?id=R"),
        ("DELETE", "/pass?id=R"),
    ]
    files = [data / "arbre.sqlite", data / "application.sqlite"]
    before = [file.read_bytes() for file in files]
    see(grown)
    said = {"person": "M", "replace": True}
    for method, path in routes[1:]:
        away = {"Origin": "https://evil.example"}
        answer = grown.request(method, f"/api/climb{path}", headers=away, json=said)
        assert answer.status_code == 403
    grown.cookies.clear()
    for method, path in routes:
        answer = grown.request(method, f"/api/climb{path}", json=said)
        assert answer.status_code == 401
    assert [file.read_bytes() for file in files] == before


def test_a_base_of_the_version_before_gets_what_the_climb_needs(queue, data, base):
    line = ask(queue, QUESTION, MELANIE)
    add_searched(base, NIGHT, "Mairie", "Décès", MELANIE)
    for table in ("climb", "passed"):
        base.execute(f"DROP TABLE {table}")
    base.execute("ALTER TABLE research DROP COLUMN of_climb")
    for column in ("kind", "found"):
        base.execute(f"ALTER TABLE searched DROP COLUMN {column}")
    for _ in range(2):
        with closing(open_application(data)) as again:
            row = again.execute("SELECT sought, kind, found FROM searched").fetchone()
            assert row == ("Décès", None, 0)
    assert [one["id"] for one in see_queue(queue)["queue"]] == [line]
    climb(queue, MELANIE)
    assert see(queue)["people"][0]["kinds"]["deces"] == "rien"


# In the queue


@pytest.fixture
def night(client, site, plan, monkeypatch):
    """At two in the morning, and as many searches as can be."""
    put_research(client, "pace", running=True, start=1, end=6, most=10)

    def at(moment):
        monkeypatch.setattr(working, "clock", lambda: moment)

    at(TWO)
    return at


def nothing(**more):
    """What a search says when it looked everywhere in vain."""
    looked = [
        {"ou": "Mairie", "quoi": kind.said, "a_repondu": True, "sorte": word}
        for word, kind in KINDS.items()
    ]
    return {"pourquoi": "Tout", "recherches": looked} | more


@pytest.fixture
def models(plan, site):
    """The next search says this. With `names`, it found them: the child, then their
    father and their mother."""
    made = []

    def write(*names, says=None, claude=(), codex=(), **propose):
        lot, steps = says or nothing(), []
        copied, judged = "", []
        if names:
            made.append(names)
            # Each record is another image.
            file = f"acte{len(made)}.png"
            Image.new("L", (900, 700), 40 + 9 * len(made)).save(site / file)
            steps = [["piece", {"adresse": f"{SITE}/{file}"}]]
            lot, copied = find_parents(lot, len(made), *names)
            for at in (0, 1):
                name = f"{names[at + 1][0]} {names[at + 1][1]}"
                judged.append({"numero": f"filiations[{at}]", "passage": name})
        sure = {"avis": "confirme", "pieces": [len(made)], "raison": ""}
        steps.append(["proposer", {"lot": lot} | propose])
        plan(
            **({"calls": steps} | dict(claude)),
            copy={"answer": {"lisible": True, "texte": copied, "doutes": []}}
            | dict(codex),
            judge={"answer": {"avis": [sure | one for one in judged]}} | dict(codex),
        )

    write()
    return write


def find_parents(lot, number, child, father, mother):
    key, whole = child
    text = f"{' '.join(father)} et {' '.join(mother)}, leur enfant {whole}"
    new = {"actes": ["acte"]}
    link = {"enfant": "x", "preuve": "prouve"} | new
    return lot | {
        "personnes": {
            "x": {"numero": key, "nom_attendu": whole},
            "p": new
            | dict(zip(("prenoms", "nom"), father, strict=True))
            | {"sexe": "M"},
            "m": new
            | dict(zip(("prenoms", "nom"), mother, strict=True))
            | {"sexe": "F"},
        },
        "actes": {
            "acte": {
                "source": {"titre": f"Registre {number}"},
                "page": f"acte {number}",
                "extrait": text,
                "piece": number,
            }
        },
        "filiations": [
            link | {"parent": "p", "comme": "pere"},
            link | {"parent": "m", "comme": "mere"},
        ],
    }, text


@pytest.fixture
def alone(client, data, monkeypatch):
    """A new tree: somebody with a name, a day and a village, and nobody else."""
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
    with closing(open_tree(data)) as tree, batch(tree, "test", "a root"):
        tree.execute("INSERT INTO person (id, sex) VALUES (?, 'M')", (ROOT,))
        tree.execute(
            "INSERT INTO name (person, given, surname) VALUES (?, 'Ivo', 'Orzel')",
            (ROOT,),
        )
        tree.execute("INSERT INTO place (id, label) VALUES ('P1', 'Valbrume')")
        tree.execute(
            "INSERT INTO event (id, type, place, date, date_min, date_max) VALUES"
            " ('E1', 'Birth', 'P1', ?, '1951-05-03', '1951-05-03')",
            (json.dumps({"kind": "exact", "start": "1951-05-03"}),),
        )
        tree.execute(
            "INSERT INTO participant (event, person) VALUES ('E1', ?)", (ROOT,)
        )
        tree.execute("UPDATE tree SET root = ?", (ROOT,))
    # What a search brings back would be read before the next one.
    client.put("/api/reading/all", params={"running": False}).raise_for_status()
    with closing(open_application(data)) as base:
        base.row_factory = sqlite3.Row
        yield base


def key_of(data, given):
    with closing(open_to_read(data)) as tree:
        query = "SELECT person FROM name WHERE given = ?"
        return tree.execute(query, (given,)).fetchone()[0]


def test_from_a_root_alone_to_the_grandparents(
    alone, client, data, home, night, models
):
    climb(client, ROOT)
    nexts = [{"question": "Et sa sœur ?", "personne": ROOT}]
    models(
        (ROOT, "Ivo Orzel"), ("Aldo", "Orzel"), ("Berthe", "Lindqvam"), a_chercher=nexts
    )
    assert work(data).endswith("terminée."), see_queue(client)
    asked = told(home)["asked"]
    said = json.loads(asked[: asked.rindex("}") + 1])
    assert said["sortes"]["naissance"] == "naissance ou baptême"
    # He may be alive: he is searched as another one, but not his death.
    assert said["personne"]["presume_vivant"] and "deces" not in said["sortes"]
    assert "remontée" in asked
    # What it proposes would take the place of the next generation.
    assert see_queue(client)["queue"] == []
    aldo, berthe = key_of(data, "Aldo"), key_of(data, "Berthe")
    assert next_of(client) == aldo

    models((aldo, "Aldo Orzel"), ("Cyr", "Orzel"), ("Delphe", "Vantrou"))
    assert work(data).endswith("terminée."), see_queue(client)
    # The mother before the grandparents.
    models()
    for _ in range(3):
        assert work(data).endswith("terminée."), see_queue(client)
    assert work(data) == working.NOTHING
    found = [ROOT, aldo, berthe, key_of(data, "Cyr"), key_of(data, "Delphe")]
    assert lines(alone) == found
    said = see(client)
    assert said["why"] == "finie" and said["finished"] == 5 and said["left"] == 0
    assert [one["generation"] for one in said["people"]] == [1, 2, 2, 3, 3]


def test_finding_the_parents_does_not_end_somebody(alone, client, data, night, models):
    climb(client, ROOT)
    some = nothing(recherches=nothing()["recherches"][:2])
    names = (ROOT, "Ivo Orzel"), ("Aldo", "Orzel"), ("Berthe", "Lindqvam")
    models(*names, says=some)
    work(data)
    assert key_of(data, "Aldo") and next_of(client) == ROOT
    # What it was about already ended: the climb asks again all the same.
    models()
    work(data)
    assert lines(alone) == [ROOT, ROOT] and next_of(client) == key_of(data, "Aldo")


def test_parents_who_are_not_confirmed_are_not_followed(
    alone, client, data, home, night, models
):
    climb(client, ROOT)
    models((ROOT, "Ivo Orzel"), ("Aldo", "Orzel"), ("Berthe", "Lindqvam"))
    plan = json.loads((home / "codex.json").read_text())
    plan["judge"]["answer"]["avis"][0]["avis"] = "insuffisant"
    (home / "codex.json").write_text(json.dumps(plan))
    work(data)
    assert [*states(client)] == [ROOT, key_of(data, "Berthe")]


def test_a_recent_root_asks_and_goes_on_with_the_answer(
    alone, client, data, home, night, models
):
    climb(client, ROOT)
    models(a_demander="Comment s’appelaient ses parents ?")
    assert work(data).endswith("attend votre réponse.")
    said = see(client)
    assert said["why"] == "attend" and work(data) == working.NOTHING
    task = said["people"][0]["asked"]["id"]
    put_research(client, "reply", 200, {"text": "Aldo et Berthe"}, id=task)
    models()
    night(TWO + timedelta(hours=1))
    assert work(data).endswith("terminée.")
    assert "Aldo et Berthe" in told(home)["asked"]
    assert lines(alone) == [ROOT] and see(client)["why"] == "finie"


def test_the_questions_of_the_user_come_first_and_the_proposed_ones_last(
    grown, data, base, home, night, models
):
    climb(grown, "R")
    mine = ask(grown, "Où est né Donatien ?", DONATIEN)
    with closing(open_to_read(data)) as tree:
        other = research.add(tree, base, "Et le moulin ?", proposed_by=mine)
    assert work(data) == f"Recherche {mine} : terminée."
    assert "sortes" not in told(home)["asked"]
    # One that was put there meanwhile goes before a search of the climb.
    models(claude={"calls": [], "says": [], "code": 1})
    assert work(data).endswith("reprendra plus tard.")
    (line,) = base.execute("SELECT id FROM research WHERE of_climb").fetchone()
    late = ask(grown, "Où est né Firmin ?")
    assert [one["id"] for one in see_queue(grown)["queue"]] == [late, line, other]
    # Nor can it be moved before them.
    put_research(grown, "move", id=line, up=True)
    put_research(grown, "move", id=other, up=True)
    assert [one["id"] for one in see_queue(grown)["queue"]] == [late, line, other]
    models()
    for one in (late, line):
        assert work(data) == f"Recherche {one} : terminée."
    # Stopped, it lets the others go.
    put(grown, running=False)
    assert work(data) == f"Recherche {other} : terminée."


def test_a_search_that_is_there_already_serves_the_climb(
    grown, data, base, home, night, models
):
    climb(grown, "R")
    mine = ask(grown, person="R")
    with closing(open_to_read(data)) as tree:
        its = research.add(tree, base, "Le mariage de F", "F", proposed_by=mine)
    assert work(data) == f"Recherche {mine} : terminée."
    # Of the user, and told the same kinds: the climb had nothing to add.
    assert '"sortes"' in told(home)["asked"] and "remontée" not in told(home)["asked"]
    assert lines(base) == [] and next_of(grown) == "F"
    assert work(data) == f"Recherche {its} : terminée."
    assert lines(base) == ["F"] and next_of(grown) == "M"


def test_a_search_that_the_user_removes_passes_that_person(
    grown, data, base, night, models
):
    climb(grown, "R")
    models(claude={"calls": [], "says": [], "code": 1})
    work(data)
    (one,) = see_queue(grown)["queue"]
    assert one["of_climb"]
    grown.delete("/api/research", params={"id": one["id"]}).raise_for_status()
    assert states(grown) == {"R": "passee", "F": "a_chercher", "M": "a_chercher"}
    # Started again by the user, it is their own question.
    put_research(grown, "again", id=one["id"])
    assert states(grown) == {"R": "a_chercher"}
    put(grown, running=False)
    models()
    assert work(data) == f"Recherche {one['id']} : terminée."


def test_what_fails_three_times_does_not_come_back_for_ever(
    grown, data, base, night, models
):
    climb(grown, "R")
    models(claude={"calls": [], "says": [], "code": 1})
    for _ in range(9):
        assert next_of(grown) == "R"
        work(data)
    assert lines(base) == ["R"] * 3 and next_of(grown) == "F"


def test_search_on_somebody_the_climb_began_is_a_question_of_the_user(
    grown, data, base, night, models
):
    climb(grown, "R")
    mine = ask(grown, "Où est né Firmin ?")
    models(claude={"calls": [], "says": [], "code": 1})
    work(data)
    query = "UPDATE research SET state = 'de_cote' WHERE id = ?"
    base.execute(query, (mine,))
    work(data)
    (line,) = (one["id"] for one in see_queue(grown)["queue"])
    # It comes by itself while the climb goes on.
    assert ask(grown, person="R", status=409) == research.ALREADY
    put(grown, running=False)
    late = ask(grown, "Où est né Donatien ?")
    assert ask(grown, person="R") == line
    queue = see_queue(grown)["queue"]
    assert [(one["id"], one["of_climb"]) for one in queue] == [(late, 0), (line, 0)]
    # It is theirs now, and only once.
    assert ask(grown, person="R", status=409) == research.ALREADY


def test_search_on_somebody_already_searched_is_to_start_again(
    grown, data, base, night, models
):
    climb(grown, "R")
    work(data)
    put(grown, path="/pass", id="R")
    line = see_queue(grown)["ended"][0]
    assert ask(grown, person="R") == line["id"]
    (again,) = see_queue(grown)["queue"]
    assert again["report"].startswith("Avant") and line["report"] in again["report"]
    assert not again["of_climb"] and states(grown)["R"] != "passee"
    # A question in words that ended is still only started again by its button.
    mine = ask(grown, "Où est né Firmin ?")
    base.execute("UPDATE research SET state = 'finie' WHERE id = ?", (mine,))
    assert ask(grown, "Où est né Firmin ?", status=409) == research.ALREADY
    # Nor somebody who became confidential.
    write(
        data,
        lambda tree: tree.execute("UPDATE person SET private = 1 WHERE id = 'R'"),
    )
    base.execute("UPDATE research SET state = 'finie'")
    assert ask(grown, person="R", status=422) == research.CONFIDENTIAL


def test_after_three_answers_it_says_what_it_would_have_asked(
    grown, data, base, night, models
):
    climb(grown, "R")
    models(a_demander="Et sa mère ?")
    for text in ("Aldo", None, "Berthe"):
        assert work(data).endswith("attend votre réponse.")
        task = see_queue(grown)["asked"]["id"]
        put_research(grown, "reply", 200, {"text": text}, id=task)
    assert work(data).endswith("terminée.")
    said = see_queue(grown)
    assert said["asked"] is None and "« Et sa mère ? »" in said["ended"][0]["report"]
    # The user can still go on with it.
    put_research(grown, "again", id=said["ended"][0]["id"])
    assert work(data).endswith("attend votre réponse.")


def test_stopped_it_goes_on_from_where_it_was(grown, data, base, night, models):
    climb(grown, "R")
    work(data)
    models(claude={"calls": [], "says": [], "code": 1})
    work(data)
    put(grown, running=False)
    assert see(grown)["why"] == "arretee" and states(grown)["R"] == "finie"
    assert work(data) == working.NOTHING
    put(grown, running=True)
    models()
    assert work(data).endswith("terminée.")
    assert lines(base) == ["R", "F"] and next_of(grown) == "M"


def test_a_retry_does_not_follow_a_parent_now_only_a_lead(
    grown, data, base, home, night, models
):
    climb(grown, "R")
    look_for(base, "R")
    models(claude={"calls": [], "says": [], "code": 1})
    assert work(data).endswith("reprendra plus tard.")
    assert lines(base) == ["F"]

    def demote(tree):
        tree.execute("UPDATE child SET father_proof = 'candidat' WHERE person = 'R'")

    write(data, demote)
    assert next_of(grown) == "M"
    models()
    assert work(data).endswith("terminée.")
    assert '"numero": "M"' in told(home)["asked"]
    assert see_queue(grown)["queue"] == []


def test_an_answer_waits_for_the_child_to_finish_again(
    grown, data, base, home, night, models
):
    climb(grown, "R")
    put(grown, path="/pass", id="R")
    models(a_demander="Qui ?")
    assert work(data).endswith("attend votre réponse.")
    task = see_queue(grown)["asked"]["id"]
    grown.delete("/api/climb/pass", params={"id": "R"}).raise_for_status()
    put_research(grown, "reply", 200, {"text": "Aldo"}, id=task)
    assert next_of(grown) == "R"
    models()
    assert work(data).endswith("terminée.")
    assert lines(base) == ["F", "R"]
    assert work(data).endswith("terminée.")
    assert "Aldo" in told(home)["asked"] and lines(base) == ["F", "R"]


def test_stopped_its_searches_wait_after_the_others(grown, data, base):
    assert see_queue(grown)["climb"] is None
    climb(grown, "R")
    with closing(open_to_read(data)) as tree:
        its = research.add(tree, base, "", "R", of_climb=True)
        mine = [ask(grown, "Où est né Donatien ?"), ask(grown, "Et Firmin ?")]
        mine.append(research.add(tree, base, "Le moulin", proposed_by=mine[0]))
    put(grown, running=False)
    said = see_queue(grown)
    assert said["climb"] == {"id": "R", "running": False}
    assert [one["id"] for one in said["queue"]] == [*mine, its]
    # What is over a line is where it goes.
    put_research(grown, "move", id=mine[2], up=True)
    moved = [mine[0], mine[2], mine[1], its]
    assert [one["id"] for one in see_queue(grown)["queue"]] == moved


def test_the_quota_and_the_limit_of_the_night_hold(
    grown, data, base, home, night, models
):
    climb(grown, "R")
    put_research(grown, "pace", running=True, start=1, end=6, most=1)
    assert see(grown)["pace"]["most"] == 1
    limit = {"type": "result", "is_error": True, "api_error_status": 429}
    models(claude={"calls": [], "says": [limit], "code": 1})
    assert work(data).endswith("reprendra plus tard.")
    models()
    assert work(data) == working.NOTHING
    night(TWO + timedelta(hours=2))
    assert work(data).endswith("terminée.")
    assert lines(base) == ["R"] and next_of(grown) == "F"
    # One in a night: the next person has no line before the next one.
    assert work(data) == working.NOTHING and lines(base) == ["R"]
    night(TWO + timedelta(days=1))
    assert work(data).endswith("terminée.") and lines(base) == ["R", "F"]


@pytest.mark.parametrize("step", ["proposal", "lot", "end"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_killed_anywhere_nobody_is_searched_twice(
    alone, client, data, home, site, plan, models, when, step
):
    hour = working.clock().astimezone(working.PARIS).hour
    settings = {"running": True, "start": hour, "end": (hour - 1) % 24, "most": 10}
    put_research(client, "pace", **settings)
    climb(client, ROOT)
    models((ROOT, "Ivo Orzel"), ("Aldo", "Orzel"), ("Berthe", "Lindqvam"))
    killed = start(site, when, step)
    _, wrong = killed.communicate(timeout=100)
    assert killed.returncode == -signal.SIGKILL, wrong
    (home / "claude.log").unlink()
    _, wrong = start(site).communicate(timeout=100)
    if when == "after" and step == "end":
        # It was over: that was the search of the next person.
        assert lines(alone) == [ROOT, key_of(data, "Aldo")], wrong
        return
    assert lines(alone) == [ROOT] and calls(home)[0] is False, wrong
    assert next_of(client) == key_of(data, "Aldo")
    query = "SELECT count(*) FROM searched GROUP BY kind, person"
    assert {*Counter(row[0] for row in alone.execute(query))} == {1}


# How much it takes


def test_a_crowd_takes_little_time(family, data, client):
    """Sixteen thousand ancestors, all finished; one act that all of them share, noted
    a hundred times by one, with a type and names without end."""
    keys, ring = ["A"], ["A"]
    family.person("A")
    while len(keys) < 16_000:
        above = []
        for child in ring:
            both = f"{child}f", f"{child}m"
            for key in both:
                family.person(key)
            family.couple(*both, child, father_proof="prouve", mother_proof="prouve")
            above += both
        ring = above
        keys += above
    for kind in ("Census", "x" * 200_000):
        family.event(kind, "1850", person="A", proof="prouve")
        shared = f"E{family.count}"
        for key in keys + ["A"] * 100:
            family._add("participant", event=shared, person=key, role="Primary")
    with closing(open_application(data)) as base:
        base.execute(
            "INSERT INTO climb (id, person, started_at, running) VALUES (1, 'A', '', 1)"
        )
        base.execute("BEGIN")
        for at in range(20_000):
            add_searched(base, "x", f"Mairie {at}", "y" * 900, keys[at % len(keys)])
        look_for(base, *keys)
        base.execute("COMMIT")
    begun = process_time()
    found = climbing._tell(family.tree, climbing.Climb())
    took = process_time() - begun
    assert found["met"] == len(keys) and len(found["people"]) == climbing.LINES
    assert found["why"] == "finie" and found["left"] == 0
    assert took < 6
