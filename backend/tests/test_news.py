"""The sheet of what is new: what it tells, where the user stopped, and cancelling."""

import json
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from time import process_time

import pytest
from add_proofs import add_portraits, add_proofs
from add_research import (
    CELESTIN,
    DONATIEN,
    FERGUS,
    MELANIE,
    RAGNHILD,
    TOME,
    Search,
    add_research,
)
from build_family import FAMILY

from geneacine import news
from geneacine.application import open_application
from geneacine.importing import check_gedcom, import_gramps
from geneacine.news import add_searched, add_waiting, search_name
from geneacine.records import differences, read_records
from geneacine.tree import batch, new_id, open_to_read, open_tree
from geneacine.undo import Who, event_of, name_of, parent_of, refusal, refusals

NIGHT = "recherche 20270103T0210"


@pytest.fixture
def imported(client, data):
    import_gramps(data, FAMILY)
    return client


@pytest.fixture
def demo(imported, data):
    add_proofs(data)
    add_portraits(data)
    add_research(data)
    return imported


def read(client, path="", **query):
    answer = client.get(f"/api/news{path}", params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def see(client, news):
    client.put("/api/news/seen", params={"mark": news["mark"]}).raise_for_status()


def line_of(news, person, what="person"):
    return next(
        one
        for one in news["lines"]
        if one["what"] == what and one["person"] and one["person"]["given"] == person
    )


def cancel(client, what, status=204):
    told = read(client, "/undo", what=what)
    query = {"what": what, "digest": told["digest"]}
    answer = client.post("/api/news/undo", params=query)
    if answer.status_code == 409 and (dead := answer.json().get("dead")):
        # Named first: see test_still_masked.py.
        query["confirmed"] = [one["id"] for one in dead]
        answer = client.post("/api/news/undo", params=query)
    assert answer.status_code == status, answer.text
    return told


def records(data):
    with closing(open_to_read(data)) as tree:
        return read_records(tree)


def write(data, act, who=NIGHT):
    with closing(open_tree(data)) as tree, batch(tree, who, "test"):
        return act(tree)


# What it tells


def test_without_a_tree_there_is_nothing_new(client, data):
    news = read(client)
    assert not news["new"] and news["lines"] == []
    assert read(client, "/sheets") == {"sheets": []}
    client.put("/api/news/seen", params={"mark": news["mark"]}).raise_for_status()
    assert not (data / "arbre.sqlite").exists()


def test_the_first_import_is_not_news_and_the_next_ones_take_one_line(imported, data):
    news = read(imported)
    assert not news["new"] and news["since"] and news["counts"] == {}
    # The same file again changes nothing.
    import_gramps(data, FAMILY)
    assert not read(imported)["new"]
    write(data, lambda tree: tree.execute("UPDATE event SET handle = NULL"), "import")
    news = read(imported)
    assert news["new"] and len(news["imports"]) == 1
    assert news["lines"] == [] and news["people"] == []


def test_what_the_user_did_is_not_news(demo, data):
    see(demo, read(demo))
    frame = "x1=10&y1=10&x2=50&y2=50"
    asked = f"/api/portrait?person={DONATIEN}&document=O0001&{frame}"
    demo.put(asked).raise_for_status()
    assert not read(demo)["new"]


def test_the_facts_of_two_searches(demo):
    news = read(demo)
    assert news["new"]
    assert news["counts"] == {
        "ancestor": 3,
        "correction": 1,
        "proof": 1,
        "fact": 1,
        "relative": 1,
        "document": 1,
        "lead": 1,
        "record": 7,
        "searched": 3,
        "unanswered": 1,
    }
    # The most important first, and the closest to the centre.
    assert [one["person"]["given"] for one in news["lines"][:3]] == [
        "Firmin",
        "Eulalie",
        "Anselme",
    ]
    father = line_of(news, "Firmin")
    assert father["tie"]["as"] == "father" and father["proof"] == "prouve"
    assert father["tie"]["people"][0]["id"] == DONATIEN
    assert father["document"]["id"] == "O0009"
    assert father["source"] == "Mariages de Sainte-Orline, 1838, acte n° 7"
    better = next(one for one in news["lines"] if one["kind"] == "correction")
    assert better["person"]["id"] == MELANIE
    assert better["changes"] == [
        {"what": "date", "before": "1854 (estimé)", "after": "3 mai 1853"},
        {"what": "proof", "before": "sans_source", "after": "prouve"},
    ]
    proved = next(one for one in news["lines"] if one["kind"] == "proof")
    assert proved["person"]["id"] == RAGNHILD and proved["proof"] == "prouve"
    (lead,) = (one for one in news["lines"] if one["kind"] == "lead")
    assert lead["proof"] == "candidat" and lead["person"]["given"] == "Martim"
    # A lead does not shine in the fan, nor is it an ancestor.
    assert lead["person"]["id"] not in news["people"]
    assert father["person"]["id"] in news["people"] and FERGUS in news["people"]
    (task,) = news["waiting"]
    assert task["kind"] == "acte" and task["person"]["id"] == CELESTIN
    assert {one["answered"] for one in news["searched"]} == {0, 1}
    assert len(news["sessions"]) == 2


def test_what_a_search_adds_then_takes_away_is_nothing(imported, data):
    def act(tree):
        search = Search(tree)
        key = search.person("M", "Firmin", "Tisserel")
        tree.execute("DELETE FROM name WHERE person = ?", (key,))
        tree.execute("DELETE FROM person WHERE id = ?", (key,))
        tree.execute("UPDATE event SET proof = 'prouve' WHERE id = 'E0001'")

    was = records(data)["event"]["E0001"]["proof"]
    write(data, act)
    query = "UPDATE event SET proof = ? WHERE id = 'E0001'"
    write(data, lambda tree: tree.execute(query, (was,)))
    news = read(imported)
    assert was != "prouve" and news["lines"] == [] and not news["new"]


def test_the_batches_of_one_search_make_one_fact(imported, data):
    key = write(data, lambda tree: Search(tree).person("M", "Firmin", "Tisserel"))

    def born(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 1")
        search.event("Birth", "1812", "prouve", act, person=key)
        search.link(DONATIEN, act, father=key)

    write(data, born)
    news = read(imported)
    (line,) = news["lines"]
    assert line["kind"] == "ancestor" and line["proof"] == "prouve"
    (session,) = news["sessions"]
    assert session["counts"] == {"ancestor": 1}


def test_a_worse_proof_is_a_correction_and_what_goes_too(imported, data):
    def act(tree):
        tree.execute("UPDATE event SET proof = 'prouve' WHERE id IN ('E0001','E0005')")

    write(data, act, "utilisateur")

    def worse(tree):
        tree.execute("UPDATE event SET proof = 'recit' WHERE id = 'E0001'")
        tree.execute("DELETE FROM participant WHERE event = 'E0005'")
        tree.execute("DELETE FROM citation_link WHERE event = 'E0005'")
        tree.execute("DELETE FROM event WHERE id = 'E0005'")

    write(data, worse)
    lines = read(imported)["lines"]
    assert {(one["kind"], one["state"]) for one in lines} == {
        ("correction", "changed"),
        ("correction", "removed"),
    }
    assert all(one["person"] for one in lines)


def test_texts_are_data_and_stay_short(imported, data):
    trap = "<img src=x onerror=alert(1)>" + "x" * 5000

    def act(tree):
        search = Search(tree)
        source = search.add("source", "S", title=trap)
        act = search.cite(source, trap)
        key = search.person("M", trap, trap)
        search.event("Birth", "1812", "prouve", act, person=key)
        search.link(DONATIEN, act, father=key)

    write(data, act)
    with closing(open_application(data)) as base:
        add_searched(base, NIGHT, trap, trap, "nobody")
        add_waiting(base, NIGHT, "question", trap, None, "javascript:alert(1)")
    answer = imported.get("/api/news")
    assert len(answer.content) < 12_000
    news = answer.json()
    assert news["lines"][0]["person"]["given"].startswith("<img src=x")
    assert news["searched"][0]["person"] is None


# Where the user stopped


def test_what_comes_between_the_sheet_and_vu_is_not_lost(demo, data):
    shown = read(demo)
    late = write(data, lambda tree: Search(tree).person("F", "Una", "Fennarty"))
    with closing(open_application(data)) as base:
        add_searched(base, NIGHT, "Registres de Valbrume", "Décès")
    see(demo, shown)
    news = read(demo)
    assert [one["person"]["id"] for one in news["lines"]] == [late]
    assert news["counts"] == {"relative": 1, "searched": 1}
    # The other device still has the old sheet open.
    see(demo, news)
    see(demo, shown)
    assert not read(demo)["new"]


def test_a_seen_sheet_can_be_opened_again(demo):
    before = read(demo)
    see(demo, before)
    now = read(demo)
    assert not now["new"] and now["people"] == [] and now["sheets"] == 1
    # What waits is still there, seen or not.
    assert len(now["waiting"]) == 1
    (sheet,) = read(demo, "/sheets")["sheets"]
    assert sheet["counts"] == before["counts"] and sheet["since"] == before["since"]
    again = read(demo, sheet=sheet["id"])
    assert again["lines"] == before["lines"] and again["mark"] is None
    assert demo.get("/api/news", params={"sheet": 99}).status_code == 404


def test_vu_without_anything_new_adds_no_sheet(demo, data):
    see(demo, read(demo))
    see(demo, read(demo))
    assert len(read(demo, "/sheets")["sheets"]) == 1
    for mark in ("", "1", "1-2-3", "a-b-c-", "1-2--3-", "9" * 30 + "-1-1-"):
        assert demo.put("/api/news/seen", params={"mark": mark}).status_code == 422
    # Further than what exists is only the end.
    write(data, lambda tree: Search(tree).person("F", "Una", "Fennarty"))
    first, *_, at = read(demo)["mark"].split("-", 3)
    mark = f"{first}-999-999-{at}"
    demo.put("/api/news/seen", params={"mark": mark}).raise_for_status()
    write(data, lambda tree: Search(tree).person("F", "Aoife", "Fennarty"))
    assert read(demo)["counts"] == {"relative": 1}


def test_an_older_copy_of_the_tree_does_not_hide_what_comes(demo, data, tmp_path):
    # Dates of its own: today would come after the ones below one day.
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-25T00:00:00'")
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes((data / "arbre.sqlite").read_bytes())
    for name in ("Una", "Aoife", "Brigid"):
        write(data, lambda tree, name=name: Search(tree).person("F", name, "Fennarty"))
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-26T00:00:00' WHERE id > 5")
    see(demo, read(demo))
    (data / "arbre.sqlite").write_bytes(copy.read_bytes())
    assert not read(demo)["new"]
    write(data, lambda tree: Search(tree).person("F", "Maeve", "Fennarty"))
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-27T00:00:00' WHERE id > 5")
    assert [one["person"]["given"] for one in read(demo)["lines"]] == ["Maeve"]
    # That sheet spoke of what is no longer there.
    assert read(demo, "/sheets")["sheets"] == []


def test_vu_does_not_speak_of_another_copy_of_the_tree(demo, data, tmp_path):
    """The page stayed open while an older copy took the place of the tree."""
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes((data / "arbre.sqlite").read_bytes())
    write(data, lambda tree: Search(tree).person("F", "Una", "Fennarty"))
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-26T00:00:00' WHERE id > 5")
    shown = read(demo)
    (data / "arbre.sqlite").write_bytes(copy.read_bytes())
    write(data, lambda tree: Search(tree).person("F", "Maeve", "Fennarty"))
    answer = demo.put("/api/news/seen", params={"mark": shown["mark"]})
    assert answer.status_code == 409 and "remplacé" in answer.json()["detail"]
    news = read(demo)
    assert news["sheets"] == 0 and line_of(news, "Maeve")


def test_without_application_sqlite_everything_since_the_import_is_new(demo, data):
    see(demo, read(demo))
    with closing(open_application(data)) as base:
        base.execute("DELETE FROM sheet")
        base.execute("DELETE FROM searched")
        base.execute("DELETE FROM waiting")
    assert read(demo)["counts"]["ancestor"] == 3


def test_what_waits_goes_when_it_is_done_and_comes_back(demo):
    (task,) = read(demo)["waiting"]
    demo.put("/api/news/waiting", params={"id": task["id"]}).raise_for_status()
    assert read(demo)["waiting"] == []
    asked = {"id": task["id"], "done": "false"}
    demo.put("/api/news/waiting", params=asked).raise_for_status()
    assert len(read(demo)["waiting"]) == 1


# Who may, and what reading writes


def test_everything_is_closed_and_a_get_writes_nothing(demo, data):
    routes = [
        ("GET", ""),
        ("GET", "/sheets"),
        ("GET", "/undo?what=s4"),
        ("POST", "/undo?what=s4&digest=x"),
        ("PUT", "/seen?mark=1-1-1-"),
        ("PUT", "/waiting?id=1"),
    ]
    files = [data / "arbre.sqlite", data / "application.sqlite", data / "arbre.ged"]
    before = [file.read_bytes() for file in files]
    for method, path in routes:
        if method == "GET":
            assert demo.request(method, f"/api/news{path}").status_code == 200
        away = {"Origin": "https://evil.example"}
        if method != "GET":
            answer = demo.request(method, f"/api/news{path}", headers=away)
            assert answer.status_code == 403
    cookies = dict(demo.cookies)
    demo.cookies.clear()
    for method, path in routes:
        assert demo.request(method, f"/api/news{path}").status_code == 401
    assert [file.read_bytes() for file in files] == before
    demo.cookies.update(cookies)


# Cancelling


def test_a_line_is_cancelled_with_what_rests_on_it_then_put_back(demo, data):
    before = records(data)
    line = line_of(read(demo), "Firmin")
    told = read(demo, "/undo", what=line["id"])
    # The grandfather was found through him.
    assert [(one["what"], one["person"]["given"]) for one in told["also"]] == [
        ("person", "Anselme")
    ]
    # That he is the father of Firmin is already said.
    anselme = line_of(read(demo), "Anselme")["id"]
    assert read(demo, "/undo", what=anselme)["also"] == []
    assert told["stops"] == [] and told["lines"][0]["id"] == line["id"]
    assert not differences(before, records(data))
    cancel(demo, line["id"])
    after = records(data)
    gone = {"person": 2, "family": 1, "event": 3, "citation": 1, "source": 1}
    assert {
        table: len(before[table]) - len(after[table])
        for table in before
        if len(before[table]) != len(after[table])
    } == gone
    # The mother stays, with her child, and nothing is said of the father.
    news = read(demo)
    mother = line_of(news, "Eulalie")
    assert mother["cancelled"] is None and mother["tie"]["people"][0]["id"] == DONATIEN
    assert news["counts"]["ancestor"] == 1 and news["counts"]["record"] == 6
    line = line_of(news, "Firmin")
    assert line["cancelled"]["id"].startswith("r")
    assert line_of(news, "Anselme")["cancelled"] == line["cancelled"]
    assert line["person"]["id"] not in news["people"]
    assert check_gedcom(data) == ({}, True)
    # Cancelled twice is cancelled once.
    assert read(demo, "/undo", what=line["id"])["nothing"]

    told = cancel(demo, line["cancelled"]["id"])
    assert told["what"] == "cancelled" and len(told["lines"]) >= 2
    assert not differences(before, records(data))
    assert line_of(read(demo), "Firmin")["cancelled"] is None


def test_a_whole_search_goes_and_comes_back(demo, data):
    before = records(data)
    second, first = read(demo)["sessions"]
    told = cancel(demo, first["id"])
    assert told["counts"] == {"ancestor": 2, "correction": 1, "proof": 1}
    news = read(demo)
    assert news["sessions"][1]["over"] and news["sessions"][1]["counts"] == {}
    back = news["sessions"][1]["cancelled"]
    cancel(demo, second["id"])
    # Nothing is left of the two of them.
    with closing(open_tree(data)) as tree:
        left = tree.execute(
            "SELECT count(*) FROM person WHERE handle IS NULL"
        ).fetchone()[0]
        born = tree.execute(
            "SELECT count(*) FROM event WHERE handle IS NULL AND id <> 'E9000'"
        ).fetchone()[0]
    assert (left, born) == (0, 0)
    assert read(demo)["people"] == []
    # What the second one wrote rests on what the first did.
    again = next(one for one in read(demo)["sessions"] if one["id"] == second["id"])
    cancel(demo, back)
    cancel(demo, again["cancelled"])
    assert not differences(before, records(data))


def test_a_line_then_the_whole_search(demo, data):
    """What was cancelled first is no change that would stop the rest."""
    before = records(data)
    news = read(demo)
    cancel(demo, line_of(news, "Firmin")["id"])
    session = news["sessions"][1]["id"]
    told = cancel(demo, session)
    assert told["counts"] == {"ancestor": 1, "correction": 1, "proof": 1}
    assert line_of(read(demo), "Eulalie")["cancelled"]
    # Back in the other order.
    first = line_of(read(demo), "Firmin")["cancelled"]["id"]
    assert read(demo, "/undo", what=first)["stops"]
    cancel(demo, read(demo)["sessions"][1]["cancelled"])
    cancel(demo, first)
    assert not differences(before, records(data))


def test_put_back_needs_what_it_rested_on(demo, data):
    news = read(demo)
    grandfather = line_of(news, "Anselme")
    cancel(demo, grandfather["id"])
    cancel(demo, line_of(news, "Firmin")["id"])
    by = line_of(read(demo), "Anselme")["cancelled"]["id"]
    told = read(demo, "/undo", what=by)
    assert {one["why"] for one in told["stops"]} == {"missing"}
    before = records(data)
    cancel(demo, by, 409)
    assert not differences(before, records(data))


def test_what_changed_since_is_said_and_not_overwritten(demo, data):
    news = read(demo)
    line = next(one for one in news["lines"] if one["kind"] == "correction")

    def act(tree):
        tree.execute(
            "UPDATE event SET description = 'relu' WHERE id IN (SELECT event FROM"
            " participant WHERE person = ?)",
            (MELANIE,),
        )

    write(data, act, "utilisateur")
    session = news["sessions"][1]["id"]
    before = records(data)
    for what in (line["id"], session):
        told = cancel(demo, what, 409)
        (stop,) = told["stops"]
        assert stop["why"] == "changed" and stop["by"] == "you"
        assert stop["person"]["id"] == MELANIE and stop["type"] == "Birth"
    assert not differences(before, records(data))


def test_what_moved_after_the_preview_is_shown_again(demo, data):
    line = line_of(read(demo), "Firmin")
    told = read(demo, "/undo", what=line["id"])
    frame = "x1=10&y1=10&x2=50&y2=50"
    key = line["person"]["id"]
    demo.put(f"/api/portrait?person={key}&document=O0001&{frame}").raise_for_status()
    query = {"what": line["id"], "digest": told["digest"]}
    assert demo.post("/api/news/undo", params=query).status_code == 409
    told = cancel(demo, line["id"])
    mine = [one for one in told["also"] if one["yours"]]
    assert [one["what"] for one in mine] == ["portrait"]
    cancel(demo, line_of(read(demo), "Firmin")["cancelled"]["id"])
    assert demo.get("/api/person", params={"id": key}).json()["portrait"]


def test_a_photo_does_not_keep_somebody(demo, data):
    """Its link goes with them and comes back; the photo stays in the documents."""
    line = line_of(read(demo), "Firmin")
    key = line["person"]["id"]
    content = (FAMILY.parent / "media/portraits/chapeau.jpg").read_bytes()
    demo.post("/api/photo", params={"person": key}, content=content).raise_for_status()
    before = records(data)
    told = cancel(demo, line["id"])
    assert "photo" in [one["what"] for one in told["also"] if one["yours"]]
    assert len(records(data)["media"]) == len(before["media"])
    cancel(demo, line_of(read(demo), "Firmin")["cancelled"]["id"])
    assert not differences(before, records(data))


def test_what_others_use_stays(demo, data):
    """A place and a source of a search, that something else speaks of since."""

    def found(tree):
        search = Search(tree)
        place = search.add("place", "P", label="Le Hameau")
        source = search.add("source", "S", title="Cadastre")
        act = search.cite(source, "page 1")
        search.event("Residence", "1840", "prouve", act, place=place, person=DONATIEN)
        return place, source

    place, source = write(data, found)

    def more(tree):
        search = Search(tree)
        act = search.cite(source, "page 2")
        search.event("Residence", "1841", "prouve", act, place=place, person=FERGUS)

    write(data, more, "recherche 20270104T0210")
    lines = [one for one in read(demo)["lines"] if one.get("place") == "Le Hameau"]
    first = next(one for one in lines if one["person"]["id"] == DONATIEN)
    told = cancel(demo, first["id"])
    assert told["also"] == []
    now = records(data)
    assert place in now["place"] and source in now["source"]
    other = next(one for one in lines if one["person"]["id"] == FERGUS)
    cancel(demo, other["id"])
    now = records(data)
    assert place not in now["place"] and source not in now["source"]


def test_a_link_between_two_known_people(imported, data):
    """The father was in the tree without his son: he stays there."""
    father = "I0289"

    def found(tree):
        search = Search(tree)
        search.link(DONATIEN, search.cite("S0005", "vue 9"), father=father)

    before = records(data)
    write(data, found)
    (line,) = read(imported)["lines"]
    assert line["kind"] == "ancestor" and line["what"] == "child"
    assert line["tie"]["people"][0]["id"] == father
    cancel(imported, line["id"])
    assert not differences(before, records(data))


def test_a_parent_added_to_a_family_that_was_there(imported, data):
    """The mother was known: only the father comes, and goes."""

    def found(tree):
        search = Search(tree)
        (home,) = tree.execute(
            "SELECT family FROM child WHERE person = ?", (CELESTIN,)
        ).fetchone()
        father = search.person("M", "Donatien", "Aubépinel")
        tree.execute("UPDATE family SET father = ? WHERE id = ?", (father, home))
        tree.execute(
            "UPDATE child SET father_proof = 'probable' WHERE person = ?", (CELESTIN,)
        )

    before = records(data)
    write(data, found)
    news = read(imported)
    (line,) = news["lines"]
    assert line["tie"]["as"] == "father" and line["kind"] == "ancestor"
    cancel(imported, line["id"])
    assert not differences(before, records(data))
    assert read(imported)["counts"] == {}


def test_the_person_at_the_centre_is_not_taken_away(client, data):
    def found(tree):
        key = Search(tree).person("M", "Firmin", "Tisserel")
        tree.execute("INSERT INTO tree (id, root) VALUES (1, ?)", (key,))

    write(data, found)
    write(data, lambda tree: Search(tree).person("F", "Una", "Fennarty"))
    told = cancel(client, line_of(read(client), "Firmin")["id"], 409)
    assert "centre" in {one["why"] for one in told["stops"]}


def test_an_unknown_line_is_refused(demo):
    for what, status in (("a999999", 404), ("s1", 404), ("r1", 404), ("x", 422)):
        query = {"what": what}
        assert demo.get("/api/news/undo", params=query).status_code == status
        query["digest"] = "x"
        assert demo.post("/api/news/undo", params=query).status_code == status


def test_a_number_that_was_cancelled_is_not_given_again(demo, data):
    line = line_of(read(demo), "Martim")
    cancel(demo, line["id"])
    with closing(open_tree(data)) as tree:
        assert new_id(tree, "person", "I") > line["person"]["id"]


def test_an_import_does_not_undo_what_was_cancelled(demo, data):
    line = next(one for one in read(demo)["lines"] if one["kind"] == "correction")
    cancel(demo, line["id"])
    before = records(data)
    import_gramps(data, FAMILY)
    assert not differences(before, records(data))


# What the next search must not write again

ACT = ("Mariages de Sainte-Orline", "1838, acte n° 7")


def test_a_cancelled_link_needs_a_new_proof(demo, data):
    link = parent_of(Who(DONATIEN), "father", Who(None, "Firmin Tisserel"))
    with closing(open_tree(data)) as tree:
        assert refusal(tree, link, [ACT]) is None
    cancel(demo, line_of(read(demo), "Firmin")["id"])
    with closing(open_tree(data)) as tree:
        # The same record, however it is written, or no record at all.
        same = ("mariages de Sainte Orline", "1838,  Acte n°7")
        for proofs in ([ACT], [same], []):
            found = refusal(tree, link, proofs)
            assert found and found.proofs == {ACT} and found.at
        assert refusal(tree, link, [ACT, ("Baptêmes", "1812")]) is None
        # Another father, the mother who stays, or the father of somebody else.
        for other in (
            parent_of(Who(DONATIEN), "father", Who(None, "Anselme Tisserel")),
            parent_of(Who(DONATIEN), "mother", Who(None, "Eulalie Brisevent")),
            parent_of(Who(FERGUS), "father", Who(None, "Firmin Tisserel")),
        ):
            assert refusal(tree, other, [ACT]) is None
        # So is the link that went with him.
        assert len(refusals(tree)) > 1
    cancel(demo, line_of(read(demo), "Firmin")["cancelled"]["id"])
    with closing(open_tree(data)) as tree:
        assert refusal(tree, link, [ACT]) is None and refusals(tree) == []


def test_a_cancelled_date_and_a_cancelled_proof_too(demo, data):
    news = read(demo)
    cancel(demo, news["sessions"][1]["id"])
    act = ("Naissances de Valbrume", "1853, acte n° 31")
    place = "Sainte-Orline, Corrèze, Limousin, France"
    day = {"kind": "exact", "start": "1853-05-03"}
    birth = event_of(Who(MELANIE), "Birth", day, place)
    old = event_of(Who(MELANIE), "Birth", {"kind": "exact", "start": "1854"}, place)
    page = ("Registre paroissial de Eldrevåg", "Baptêmes 1867, page 14")
    mother = parent_of(Who(RAGNHILD), "mother", Who("I0040"))
    father = parent_of(Who(RAGNHILD), "father", Who("I0040"))
    with closing(open_tree(data)) as tree:
        assert refusal(tree, birth, [act])
        assert refusal(tree, old, [act]) is None
        assert refusal(tree, birth, [("Table décennale", "1853")]) is None
        assert refusal(tree, mother, [page])
        assert refusal(tree, father, [page]) is None


def test_a_cancelled_name_and_somebody_with_the_same_name(imported, data):
    def found(tree):
        search = Search(tree)
        name = search.add(
            "name", person=TOME, given="Tomé", surname="Vinhedal", position=1
        )
        act = search.cite("S0008", "vue 5")
        search.add("citation_link", citation=act, name=name)

    write(data, found)
    (line,) = read(imported)["lines"]
    assert line["what"] == "name" and line["label"] == "Tomé Vinhedal"
    cancel(imported, line["id"])
    act = ("Registres de Vila Pedralmar", "vue 5")
    with closing(open_tree(data)) as tree:
        assert refusal(tree, name_of(Who(TOME), "tomé vinhedal"), [act])
        # I0041 is still in the tree: another number is another person.
        other = Who("I0002", "Tomé Serrabranca")
        assert refusal(tree, name_of(other, "Tomé Vinhedal"), [act]) is None


# How long it takes


def test_a_log_of_a_hundred_thousand_changes_stays_fast(imported, data):
    write(
        data,
        lambda tree: tree.executemany(
            "INSERT INTO place (id, label) VALUES (?, ?)",
            ((f"X{n}", f"Lieu {n}") for n in range(100_000)),
        ),
        "import",
    )
    add_research(data)
    began = process_time()
    news = read(imported)
    assert process_time() - began < 1
    assert news["counts"]["ancestor"] == 3 and len(news["imports"]) == 1
    line = line_of(news, "Firmin")
    began = process_time()
    read(imported, "/undo", what=line["id"])
    assert process_time() - began < 1


def test_a_search_that_wrote_too_much_is_still_read(imported, data):
    def found(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 1")
        for n in range(4000):
            search.add("event", id=f"X{n}", type="Residence", proof="prouve")
            search.add("participant", event=f"X{n}", person=DONATIEN)
            search.add("citation_link", citation=act, event=f"X{n}")
            search.add("person", id=f"X{n}")
            search.add("name", person=f"X{n}", given=f"Firmin {n}")

    write(data, found)
    began = process_time()
    news = read(imported)
    assert process_time() - began < 5
    # The figures are whole, the lines are for reading.
    assert news["counts"]["fact"] == news["counts"]["relative"] == 4000
    assert max(Counter(one["kind"] for one in news["lines"]).values()) == 60
    told = read(imported, "/undo", what=news["sessions"][0]["id"])
    assert len(json.dumps(told)) < 200_000 and told["stops"] == []


def test_the_last_of_two_searches_on_somebody_goes_first(imported, data):
    """Only the first one has a line: the other one wrote in it."""

    def first(tree):
        search = Search(tree)
        firmin = search.person("M", "Firmin", "Tisserel")
        search.link(DONATIEN, search.cite("S0005", "vue 1"), father=firmin)
        return firmin

    def second(tree):
        tree.execute("UPDATE person SET sex = 'X' WHERE id = ?", (firmin,))
        tree.execute("UPDATE name SET call = 'Min' WHERE person = ?", (firmin,))

    before = records(data)
    firmin = write(data, first)
    between = records(data)
    write(data, second, search_name(datetime(2027, 1, 9, 2, 10, tzinfo=UTC)))
    last, old = (one["id"] for one in read(imported)["sessions"])
    told = cancel(imported, old, 409)
    assert told["later"] == last
    assert {one["by"] for one in told["stops"]} == {"search"}
    assert cancel(imported, last)["later"] is None
    assert differences(between, records(data)) == {}
    news = read(imported)
    assert [(one["id"], one["over"]) for one in news["sessions"]] == [
        (last, True),
        (old, False),
    ]
    assert cancel(imported, old)["stops"] == []
    assert differences(before, records(data)) == {}


def test_a_child_that_moved_is_not_said_to_be_moved_by_the_import(imported, data):
    """Fergus marries, then his son leaves the family of one parent for theirs."""

    def first(tree):
        search = Search(tree)
        marie = search.person("F", "Marie", "Brisevent")
        search.add("family", id="F0900", father="I0036", mother=marie)

    def second(tree):
        tree.execute("UPDATE child SET family = 'F0900' WHERE person = 'I0019'")
        tree.execute("DELETE FROM family WHERE id = 'F0018'")

    write(data, first)
    write(data, second, search_name(datetime(2027, 1, 9, 2, 10, tzinfo=UTC)))
    last, old = (one["id"] for one in read(imported)["sessions"])
    told = read(imported, "/undo", what=old)
    assert [(one["what"], one["by"]) for one in told["stops"]] == [("child", "search")]
    assert told["later"] == last


def test_the_name_of_a_search():
    at = datetime(2027, 1, 3, 2, 10, tzinfo=UTC)
    assert search_name(at) == "recherche 20270103T021000"


def test_cancelling_a_parent_also_takes_both_grandparents_found_after(imported, data):
    def first(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 1")
        firmin = search.person("M", "Firmin", "Tisserel")
        search.link(DONATIEN, act, father=firmin)
        return firmin

    def second(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 2")
        anselme = search.person("M", "Anselme", "Tisserel")
        jeanne = search.person("F", "Jeanne", "Bellerive")
        couple = search.link(firmin, act, anselme, jeanne)
        search.event("Marriage", "1810", "prouve", act, family=couple)

    before = records(data)
    firmin = write(data, first, "recherche 20270103T0210")
    write(data, second, "recherche 20270104T0210")
    line = line_of(read(imported), "Firmin")
    told = cancel(imported, line["id"])
    assert {one["person"]["given"] for one in told["also"]} == {"Anselme", "Jeanne"}
    assert not differences(before, records(data))
    cancel(imported, line_of(read(imported), "Firmin")["cancelled"]["id"])
    assert len(records(data)["person"]) == len(before["person"]) + 3


def test_a_parent_added_with_an_act_to_an_existing_family(imported, data):
    def found(tree):
        search = Search(tree)
        home, link = tree.execute(
            "SELECT family, id FROM child WHERE person = ?", (CELESTIN,)
        ).fetchone()
        father = search.person("M", "Donatien", "Aubépinel")
        act = search.cite("S0005", "vue 12")
        tree.execute("UPDATE family SET father = ? WHERE id = ?", (father, home))
        tree.execute("UPDATE child SET father_proof = 'prouve' WHERE id = ?", (link,))
        search.add("citation_link", citation=act, child=link)

    before = records(data)
    write(data, found)
    news = read(imported)
    assert news["counts"] == {"ancestor": 1, "record": 1}
    cancel(imported, news["lines"][0]["id"])
    assert not differences(before, records(data))
    assert read(imported)["counts"] == {}


def test_cancelling_one_spouse_mentions_their_marriage_and_name_stop(demo, data):
    eulalie = line_of(read(demo), "Eulalie")
    told = read(demo, "/undo", what=eulalie["id"])
    assert [(one["what"], one["type"]) for one in told["also"]] == [
        ("event", "Marriage")
    ]

    def add_name(tree):
        return Search(tree).add(
            "name", person=TOME, given="Tomé", surname="Vinhedal", position=1
        )

    name_id = write(data, add_name)
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE name SET nick = 'Tito' WHERE id = ?", (name_id,)
        ),
        "utilisateur",
    )
    line = next(one for one in read(demo)["lines"] if one["what"] == "name")
    stopped = cancel(demo, line["id"], 409)
    assert stopped["stops"][0]["type"] == ""


def test_vu_after_a_user_edit_adds_no_empty_sheet(demo):
    see(demo, read(demo))
    frame = "x1=10&y1=10&x2=50&y2=50"
    asked = f"/api/portrait?person={DONATIEN}&document=O0001&{frame}"
    demo.put(asked).raise_for_status()
    see(demo, read(demo))
    assert len(read(demo, "/sheets")["sheets"]) == 1


def test_unanswered_sites_are_not_hidden_by_many_empty_searches(imported, data):
    with closing(open_application(data)) as base:
        add_searched(base, NIGHT, "Archives du Nord", "Acte", answered=False)
        for n in range(70):
            add_searched(base, NIGHT, f"Registre {n}", "Acte")
    news = read(imported)
    assert news["counts"] == {"searched": 70, "unanswered": 1}
    assert news["searched"][0]["answered"] == 0


def test_a_stepparent_is_not_counted_as_an_ancestor(imported, data):
    def found(tree):
        search = Search(tree)
        step = search.person("M", "Honoré", "Valmont")
        family = search.add("family", "F", father=step, type="Married")
        search.add(
            "child",
            family=family,
            person=DONATIEN,
            father_relation="Stepchild",
            father_proof="prouve",
        )

    write(data, found)
    news = read(imported)
    assert news["counts"] == {"relative": 1}
    assert line_of(news, "Honoré")["kind"] == "relative"


def test_cancelling_a_line_after_an_older_tree_was_restored(demo, data, tmp_path):
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-25T00:00:00'")
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes((data / "arbre.sqlite").read_bytes())
    write(data, lambda tree: Search(tree).person("F", "Una", "Fennarty"))
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-26T00:00:00' WHERE id > 5")
    see(demo, read(demo))
    (data / "arbre.sqlite").write_bytes(copy.read_bytes())

    def later(tree):
        tree.execute(
            "UPDATE event SET description = 'précisé' WHERE type = 'Birth' AND id IN"
            " (SELECT event FROM participant WHERE person = ?)",
            (MELANIE,),
        )

    write(data, later)
    with closing(open_tree(data)) as tree:
        tree.execute("UPDATE batch SET made_at = '2026-12-27T00:00:00' WHERE id > 5")
    news = read(demo)
    (line,) = news["lines"]
    cancel(demo, line["id"])
    assert not read(demo)["counts"]


def test_a_stepchild_of_somebody_known_is_not_an_ancestor_either(imported, data):
    def found(tree):
        search = Search(tree)
        family = search.add("family", "F", father="I0289", type="Married")
        said = {"father_relation": "Stepchild", "father_proof": "prouve"}
        search.add("child", family=family, person=DONATIEN, **said)

    write(data, found)
    assert read(imported)["counts"] == {"relative": 1}


# What waits, and who else writes


def test_a_talkative_search_hides_nothing_that_waits(imported, data):
    with closing(open_application(data)) as base:
        for kind in ("paiement", "fusion", "acte"):
            add_waiting(base, NIGHT, kind, f"Un seul : {kind}")
        for n in range(200):
            add_waiting(base, NIGHT, "question", f"Question {n}")
    news = read(imported)
    kinds = [one["kind"] for one in news["waiting"]]
    assert kinds == ["acte", "fusion", "paiement"] + ["question"] * 60
    assert news["unsaid"] == 140


def test_what_stopped_the_browser_is_told_on_each_screen(imported, data):
    page = "https://archives.demo.invalid/registre?vue=3"
    with closing(open_application(data)) as base:
        # As it was before the browser.
        base.execute("ALTER TABLE waiting DROP COLUMN why")
    with closing(open_application(data)) as base:
        add_waiting(base, NIGHT, "acte", "Un acte", CELESTIN)
        add_waiting(base, NIGHT, "acte", "4 E 7", CELESTIN, page, "refus")
    of_person = imported.get("/api/gaps/person", params={"id": CELESTIN}).json()
    for waiting in (read(imported)["waiting"], of_person["waiting"]):
        assert [one["why"] for one in waiting] == ["refus", ""]
        assert waiting[0]["address"] == page


def test_reading_the_tree_locks_nobody_out(demo, data, monkeypatch):
    """The sheet of a long search takes seconds: signing out must not wait."""
    wrote = []

    def slow(*args, **words):
        with closing(open_application(data)) as base:
            base.execute("PRAGMA busy_timeout = 0")
            base.execute("DELETE FROM browser")
        wrote.append(args)
        return finds(*args, **words)

    shown = read(demo)
    line = line_of(shown, "Firmin")["id"]
    finds = news.Finds
    monkeypatch.setattr(news, "Finds", slow)
    for ask in (
        lambda: news.news(),
        lambda: news.preview(line),
        lambda: news.see(shown["mark"]),
    ):
        wrote.clear()
        ask()
        assert wrote


def test_vu_on_two_devices_at_once_makes_one_sheet(demo, monkeypatch):
    shown = read(demo)
    tell, turns = news._tell, []

    def meanwhile(tree, noted):
        turns.append(1)
        if len(turns) == 1:
            news.see(shown["mark"])
        return tell(tree, noted)

    with monkeypatch.context() as patch:
        patch.setattr(news, "_tell", meanwhile)
        see(demo, shown)
    assert len(read(demo, "/sheets")["sheets"]) == 1 and not read(demo)["new"]


def test_a_number_out_of_reach_is_refused(imported, data):
    with closing(open_application(data)) as base:
        add_waiting(base, NIGHT, "question", "Lequel ?")
    ways = (
        (imported.put, "/api/news/waiting", "id"),
        (imported.get, "/api/news", "sheet"),
    )
    for ask, path, name in ways:
        for number in ("9" * 30, "0", "-1", "x"):
            assert ask(path, params={name: number}).status_code == 422
        assert ask(path, params={name: 12}).status_code == 404
    assert imported.put("/api/news/waiting", params={"id": 1}).status_code == 204
    for what in ("a" + "9" * 30, "a", "x1", "a-1"):
        answer = imported.get("/api/news/undo", params={"what": what})
        assert answer.status_code == 422
