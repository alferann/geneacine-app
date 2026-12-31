"""Somebody whom the user keeps for themselves, from their panel: at once, nothing of
them leaves any more, and the mark only goes when the user says so again."""

import json
from contextlib import closing
from datetime import UTC, datetime

import pytest
from add_research import DONATIEN, FERGUS, MELANIE
from build_family import FAMILY
from test_news import NIGHT, records, write
from test_research import ZEPHYR, add, put, reveal, see, start

from geneacine import asking, pieces, research, working
from geneacine.agents import End, Ended
from geneacine.cli import main
from geneacine.desk import Desk
from geneacine.importing import import_gramps
from geneacine.news import add_searched, add_waiting
from geneacine.proposal import Bad
from geneacine.reading import MASKED, Mask, mask_for_searches
from geneacine.research import telling
from geneacine.tree import open_to_read
from geneacine.working import Work

ALIVE = "I0002"


def mark(client, person, private=True, status=200, **more):
    answer = client.put(
        "/api/edit/private", params={"id": person}, json={"private": private} | more
    )
    assert answer.status_code == status, answer.text
    return answer.json()["undo"] if status == 200 else answer.json()


def is_marked(client, person):
    answer = client.get("/api/person", params={"id": person})
    assert answer.status_code == 200, answer.text
    return answer.json()["private"]


def state_of(base, line):
    query = "SELECT state FROM research WHERE id = ?"
    return base.execute(query, (line,)).fetchone()[0]


def cancel(client, what, status=204, **more):
    plan = client.get("/api/news/undo", params={"what": what}).json()
    assert not plan["stops"], plan
    asked = {"what": what, "digest": plan["digest"]} | more
    answer = client.post("/api/news/undo", params=asked)
    assert answer.status_code == status, answer.text
    return answer.json() if status != 204 else None


def back(client):
    """What puts back the last thing that the user cancelled."""
    return client.get("/api/news").json()["yours"][0]["cancelled"]["id"]


@pytest.fixture
def ask(capsys):
    def run(*words, code=0):
        assert main([*words]) == code
        return json.loads(capsys.readouterr().out)

    return run


# The mark


def test_somebody_is_marked_and_the_mark_is_lifted(queue, data):
    before = records(data)
    assert is_marked(queue, DONATIEN) is False
    mark(queue, DONATIEN)
    assert is_marked(queue, DONATIEN) is True
    marked = records(data)
    marked["person"][DONATIEN]["private"] -= 1
    # Nothing else of them is touched.
    assert marked == before
    (mine, *_) = queue.get("/api/news").json()["yours"]
    (line,) = mine["lines"]
    assert line["person"]["id"] == DONATIEN
    assert line["changes"] == [{"what": "private", "before": "", "after": "yes"}]
    mark(queue, DONATIEN, private=False, lifted=[DONATIEN])
    assert is_marked(queue, DONATIEN) is False and records(data) == before


def test_what_is_already_so_is_said(queue, data):
    before = records(data)
    assert "déjà" in mark(queue, ZEPHYR, status=409)["detail"]
    assert "pas" in mark(queue, DONATIEN, private=False, status=409)["detail"]
    mark(queue, "I9999", status=404)
    assert records(data) == before


@pytest.mark.parametrize("said", [{}, {"private": None}, {"private": 7}, {"lifted": 1}])
def test_a_malformed_mark_writes_nothing(queue, data, said):
    before = records(data)
    answer = queue.put("/api/edit/private", params={"id": DONATIEN}, json=said)
    assert answer.status_code == 422
    assert records(data) == before


def test_only_the_user_marks_and_from_our_own_page(queue, data):
    before = records(data)
    asked = {"params": {"id": ZEPHYR}, "json": {"private": False, "lifted": [ZEPHYR]}}
    away = {"Origin": "https://ailleurs.example"}
    assert queue.put("/api/edit/private", headers=away, **asked).status_code == 403
    queue.cookies.clear()
    assert queue.put("/api/edit/private", **asked).status_code == 401
    assert records(data) == before


# What lifts it says so first


def test_lifting_the_mark_is_confirmed(queue, data):
    before = records(data)
    told = mark(queue, ZEPHYR, private=False, status=409)["lifted"]
    # What can leave again is not the same for somebody who may be alive.
    assert [one["id"] for one in told] == [ZEPHYR]
    mark(queue, ZEPHYR, private=False, status=409, lifted=[DONATIEN])
    assert records(data) == before
    mark(queue, DONATIEN)
    (told,) = mark(queue, DONATIEN, private=False, status=409)["lifted"]
    assert told["given"] == "Donatien"


def test_so_is_cancelling_what_marked_them(queue, data):
    undo = mark(queue, DONATIEN)
    (told,) = cancel(queue, undo, 409)["lifted"]
    # Who is dead is another question.
    cancel(queue, undo, 409, confirmed=[DONATIEN])
    assert told["id"] == DONATIEN and is_marked(queue, DONATIEN)
    cancel(queue, undo, lifted=[DONATIEN])
    assert not is_marked(queue, DONATIEN)
    # Marked again without a question, then lifted only with one.
    again = back(queue)
    cancel(queue, again)
    assert is_marked(queue, DONATIEN)
    undo = mark(queue, DONATIEN, private=False, lifted=[DONATIEN])
    cancel(queue, undo)
    assert is_marked(queue, DONATIEN)
    assert cancel(queue, back(queue), 409)["lifted"]
    assert is_marked(queue, DONATIEN)


def test_a_file_read_again_lifts_no_mark_put_here(queue, data):
    """Neither of somebody of the file, nor of somebody added here."""
    form = queue.get("/api/edit", params={"person": DONATIEN}).json()
    who = {"given": "Zénobie", "surname": "Aubépine"}
    asked = {"person": DONATIEN, "version": form["links"], "who": who}
    added = queue.post("/api/edit/child", json=asked)
    assert added.status_code == 200, added.text
    added = added.json()
    mark(queue, DONATIEN)
    mark(queue, added["person"])
    # Who was added here does not go under their mark: it is cancelled first.
    plan = queue.get("/api/news/undo", params={"what": added["undo"]}).json()
    assert plan["stops"]
    before = records(data)
    assert import_gramps(data, FAMILY).still_closed == [DONATIEN]
    assert records(data) == before
    assert is_marked(queue, DONATIEN) and is_marked(queue, added["person"])


# What leaves


def test_nothing_of_them_leaves_any_more(queue, data, base, ask):
    add_searched(base, NIGHT, "Mairie", "Donatien Tisserel, 1853", DONATIEN)
    add_waiting(base, NIGHT, "question", "Où est Donatien Tisserel ?", MELANIE)
    said = "Commencer par la mairie où Donatien Tisserel est né"
    put(queue, "instructions", 204, {"text": said})
    assert "Donatien Tisserel" in json.dumps(ask("journal"))
    known = queue.get("/api/person", params={"id": DONATIEN}).json()
    child = known["family"]["unions"][0]["children"][0]["id"]
    assert "Donatien Tisserel" in json.dumps(ask("lire", child))
    assert ask("chercher", "Donatien", "Tisserel")["personnes"]

    mark(queue, DONATIEN)
    found = ask("chercher", "Donatien", "Tisserel")["personnes"]
    assert DONATIEN not in {one["numero"] for one in found}
    assert ask("lire", DONATIEN).keys() == {
        "personne",
        "lien_avec_le_centre",
        "famille",
    }
    told = [ask("journal"), ask("lire", child), ask("lire", DONATIEN)]
    told = json.dumps(told, ensure_ascii=False)
    assert "Donatien Tisserel" not in told and MASKED in told
    # Neither by their number, nor by their name on somebody else's search.
    for asked in ({"person": DONATIEN}, {"question": "Où est né Donatien Tisserel ?"}):
        assert add(queue, **asked, status=422) == research.CONFIDENTIAL
    # The user reads it now, and not once the next search has started.
    assert see(queue)["instructions"] == {"said": said, "told": False}
    with closing(open_to_read(data)) as tree:
        assert telling(tree, base) == ""


def test_somebody_who_may_be_alive_is_hidden_from_the_searches_too(queue, data, ask):
    """Hidden from all the rest already, and only the mark hides them there."""
    write(data, reveal)
    assert "masque" not in ask("lire", ZEPHYR)["personne"]
    mark(queue, ZEPHYR)
    assert ask("lire", ZEPHYR)["personne"] == {"numero": ZEPHYR, "masque": True}
    mark(queue, ZEPHYR, private=False, lifted=[ZEPHYR])
    with closing(open_to_read(data)) as tree:
        assert ZEPHYR in Mask(tree).people
        assert ZEPHYR not in mask_for_searches(tree).people


def test_somebody_else_of_the_same_name_is_still_searched(queue, data, base, ask):
    def namesake(tree):
        tree.execute("INSERT INTO person (id) VALUES ('I0950')")
        tree.execute(
            "INSERT INTO name (person, given, surname)"
            " VALUES ('I0950', 'Donatien', 'Tisserel')"
        )

    write(data, namesake)
    theirs = add(queue, person="I0950")
    mark(queue, DONATIEN)
    assert [one["id"] for one in see(queue)["queue"]] == [theirs]
    assert ask("lire", "I0950")["personne"]["nom"] == "Donatien Tisserel"
    # Nobody can tell which of the two a sentence is about.
    asked = "Où est né Donatien Tisserel ?"
    assert add(queue, asked, "I0950", status=422) == research.CONFIDENTIAL


# What was to be looked for


def test_what_was_to_be_looked_for_stops_and_says_why(queue, data, base):
    whole = add(queue, person=DONATIEN)
    named = add(queue, "Où est mort Donatien Tisserel ?")
    waits = add(queue, "Ses parents", DONATIEN)
    base.execute("UPDATE research SET session = ? WHERE id = ?", (NIGHT, waits))
    research.ask_user(base, waits, "Où vivait-il ?")
    other = add(queue, "Sa naissance", FERGUS)
    assert see(queue)["asked"]
    mark(queue, DONATIEN)
    found = see(queue)
    assert [one["id"] for one in found["queue"]] == [other] and not found["asked"]
    ended = {one["id"]: one for one in found["ended"]}
    assert ended.keys() == {whole, named, waits}
    for one in ended.values():
        assert (one["state"], one["report"]) == ("de_cote", research.CONFIDENTIAL)
    # Only the user starts it again, once the mark is lifted.
    mark(queue, DONATIEN, private=False, lifted=[DONATIEN])
    assert [one["id"] for one in see(queue)["queue"]] == [other]
    queue.put("/api/research/again", params={"id": whole}).raise_for_status()
    assert whole in {one["id"] for one in see(queue)["queue"]}


def test_a_mark_that_comes_back_stops_them_too(queue, data):
    undo = mark(queue, ZEPHYR, private=False, lifted=[ZEPHYR])
    line = add(queue, person=ZEPHYR)
    cancel(queue, undo)
    (ended,) = see(queue)["ended"]
    assert (ended["id"], ended["report"]) == (line, research.CONFIDENTIAL)


def test_restarting_a_question_checks_the_mark_before_queuing_it(queue):
    line = add(queue, "Où est né Donatien Tisserel ?")
    mark(queue, DONATIEN)
    assert put(queue, "again", 422, id=line).json()["detail"] == research.CONFIDENTIAL
    assert not see(queue)["queue"]


def test_a_failure_withholding_instructions_rolls_everything_back(queue, base):
    line = add(queue, person=DONATIEN)
    base.execute("UPDATE research SET session = ? WHERE id = ?", (NIGHT, line))
    research.ask_user(base, line, "Où vivait-il ?")
    put(queue, "instructions", 204, {"text": "Chercher Donatien Tisserel"})
    before = see(queue)
    base.execute(
        "CREATE TRIGGER fail BEFORE UPDATE OF told ON instructions"
        " BEGIN SELECT raise(ABORT, 'unavailable'); END"
    )
    mark(queue, DONATIEN, status=503)
    assert not is_marked(queue, DONATIEN)
    assert see(queue) == before
    base.execute("DROP TRIGGER fail")
    mark(queue, DONATIEN)
    after = see(queue)
    assert is_marked(queue, DONATIEN)
    assert not after["queue"] and not after["asked"]
    assert not after["instructions"]["told"]


@pytest.mark.parametrize("person", [DONATIEN, MELANIE])
def test_a_mark_while_preparing_the_call_stops_it_before_launch(
    queue, data, base, fakes, monkeypatch, person
):
    """About the other one, it starts again: it may have read of who is marked."""
    line = add(queue, person=DONATIEN)
    start(base, line)

    def prepare(*_):
        mark(queue, person)
        return {}

    def launch(*args, **kwargs):
        pytest.fail("the question was handed to the model")

    monkeypatch.setattr(asking, "desk_of", prepare)
    monkeypatch.setattr("geneacine.agents.subprocess.Popen", launch)
    ended = asking.search(data, line, stop=lambda: state_of(base, line) != "en_cours")
    assert ended.how == End.STOPPED
    assert state_of(base, line) == ("a_faire" if person == MELANIE else "de_cote")


@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("before", ["en_cours", "a_relire"])
def test_what_a_search_handed_in_is_set_aside_when_it_names_them(
    queue, base, named, before
):
    line = add(queue, person=MELANIE)
    start(base, line)
    lot = {
        "personnes": {"a": {"numero": DONATIEN if named else MELANIE}},
        "faits": [{"personne": "a", "type": "metier", "actes": []}],
    }
    base.execute(
        "UPDATE research SET state = ?, proposal = ? WHERE id = ?",
        (before, json.dumps({"lot": lot}), line),
    )
    mark(queue, DONATIEN)
    assert state_of(base, line) == ("de_cote" if named else "a_relire")


def test_the_site_never_gets_a_name_read_before_the_mark(
    queue, data, base, monkeypatch
):
    line = add(queue, person=MELANIE)
    start(base, line)
    mark(queue, DONATIEN)
    desk = Desk(data, line)
    with pytest.raises(Bad, match="arrêtée"):
        desk.take("https://demo.invalid/registre.png")
    start(base, line)

    def connect(*args, **kwargs):
        pytest.fail("the site was contacted")

    monkeypatch.setattr(pieces, "_Public", connect)
    with pytest.raises(Bad, match="ne peut pas être demandée"):
        desk.take("https://demo.invalid/?nom=Tisserel&prenom=Donatien")
    mark(queue, MELANIE)
    with pytest.raises(Bad, match="arrêtée"):
        desk.take("https://demo.invalid/registre.png")


@pytest.mark.parametrize("where", ["name", "extract", "text", "doubt", "address"])
def test_what_mentions_them_is_not_sent_for_review(
    queue, data, base, monkeypatch, where
):
    line = add(queue, person=MELANIE)
    start(base, line)
    person = {"prenoms": "Donatien", "nom": "Tisserel"}
    name = "Donatien Tisserel"
    lot = {
        "personnes": {"a": person if where == "name" else {"numero": MELANIE}},
        "actes": {"a": {"piece": 1, "extrait": name if where == "extract" else ""}},
        "faits": [{"personne": "a", "type": "metier", "actes": ["a"]}],
    }
    copied = {"texte": name if where == "text" else "", "doutes": []}
    if where == "doubt":
        copied["doutes"].append(name)
    mark(queue, DONATIEN)

    def show(*_):
        pytest.fail("the image was requested for review")

    url = "https://demo.invalid/registre"
    if where == "address":
        url += "?nom=Donatien+Tisserel"
    monkeypatch.setattr(pieces, "read_piece", lambda *_: {"id": 1, "address": url})
    monkeypatch.setattr(pieces, "show", show)
    ended = asking.judge(data, line, {"lot": lot}, {1: copied})
    assert ended.how == End.WITHDRAWN


@pytest.mark.parametrize("marked", [True, False])
def test_a_mark_during_the_review_stops_it_before_launch(
    queue, data, base, monkeypatch, marked
):
    """The proposal does not name them, but what the tree says of their father does."""
    line = add(queue, person="I0032")
    start(base, line)
    put(queue, "pace", running=True, start=1, end=6, most=2)
    monkeypatch.setattr(working, "clock", lambda: datetime(2026, 11, 12, 2, tzinfo=UTC))
    lot = {
        "personnes": {"a": {"numero": "I0032"}},
        "actes": {"a": {"piece": 1, "extrait": ""}},
        "faits": [{"personne": "a", "type": "metier", "actes": ["a"]}],
    }
    review = {"lectures": {1: {"texte": "Registre", "doutes": []}}}
    base.execute(
        "UPDATE research SET state = 'a_relire', proposal = ?, review = ? WHERE id = ?",
        (json.dumps({"lot": lot}), json.dumps(review), line),
    )
    launched = []

    def show(*_):
        if marked:
            mark(queue, MELANIE)
        return "Registre"

    def launch(_, asked, *args):
        *_, stop = args
        if stop():
            return Ended(End.STOPPED)
        launched.append(asked)
        return Ended(End.STOPPED)

    piece = {"id": 1, "address": "https://demo.invalid/registre"}
    monkeypatch.setattr(pieces, "read_piece", lambda *_: piece)
    monkeypatch.setattr(pieces, "show", show)
    monkeypatch.setattr("geneacine.agents._run", launch)
    work = Work(data, base, line)
    assert not work.review(work.read())
    assert [*map(lambda one: "Mélanie" in one, launched)] == ([] if marked else [True])
    # It is asked again, without them.
    assert state_of(base, line) == "a_relire"
