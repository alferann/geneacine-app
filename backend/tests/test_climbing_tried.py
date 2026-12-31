"""Going up, when the tree or the user changes something on the way."""

import pytest
import test_climbing
from test_climbing import (
    ROOT,
    climb,
    key_of,
    lines,
    look_for,
    next_of,
    nothing,
    put,
    see,
    states,
)
from test_news import write
from test_research import add as ask
from test_research import put as put_research
from test_research import see as see_queue

from geneacine import research, working
from geneacine.climbing import MOST
from geneacine.working import work

grown, night, models, alone = (
    test_climbing.grown,
    test_climbing.night,
    test_climbing.models,
    test_climbing.alone,
)


@pytest.fixture
def meanwhile(monkeypatch):
    """What the user does while a search is in progress."""
    real = working.asking.search

    def do(act):
        def search(data, line, stop):
            act()
            return real(data, line, stop)

        monkeypatch.setattr(working.asking, "search", search)

    yield do


def give_father(data, father):
    query = "UPDATE family SET father = ? WHERE id = 'HR'"
    write(data, lambda tree: tree.execute(query, (father,)))


def reply(client, text):
    task = see_queue(client)["asked"]["id"]
    put_research(client, "reply", 200, {"text": text}, id=task)


def test_a_parent_who_is_replaced_is_left_and_not_searched_twice_when_back(
    grown, data, base, night, models
):
    climb(grown, "R")
    look_for(base, "R", "M", "MF", "MM")
    models(a_demander="Qui ?")
    assert work(data).endswith("attend votre réponse.")
    give_father(data, "FFF")
    assert "F" not in states(grown) and next_of(grown) == "FFF"
    models()
    work(data)
    # Nobody needs the answer about the one who left.
    assert see_queue(grown)["asked"] is None and see_queue(grown)["queue"] == []
    give_father(data, "F")
    assert states(grown)["F"] == "finie" and next_of(grown) == "FF"
    work(data)
    assert lines(base) == ["F", "FFF", "FF"] and next_of(grown) == "finie"


def test_parents_that_the_user_cancels_are_not_followed_nor_sought_again(
    alone, client, data, night, models
):
    climb(client, ROOT)
    models((ROOT, "Ivo Orzel"), ("Aldo", "Orzel"), ("Berthe", "Lindqvam"))
    work(data)
    assert next_of(client) == key_of(data, "Aldo")
    (session,) = client.get("/api/news").json()["sessions"]
    asked = {"what": session["id"]}
    asked["digest"] = client.get("/api/news/undo", params=asked).json()["digest"]
    client.post("/api/news/undo", params=asked).raise_for_status()
    assert states(client) == {ROOT: "finie"} and see(client)["why"] == "finie"
    assert work(data) == working.NOTHING


def test_stopped_and_started_again_during_a_search(
    grown, data, base, night, models, meanwhile
):
    climb(grown, "R")

    def act():
        put(grown, running=False)
        assert see(grown)["why"] == "arretee" and states(grown) == {"R": "en_cours"}
        put(grown, running=True)
        assert see(grown)["why"] == "en_cours"
        put(grown, running=False)

    meanwhile(act)
    assert work(data).endswith("terminée.") and states(grown)["R"] == "finie"
    assert work(data) == working.NOTHING
    meanwhile(lambda: None)
    put(grown, running=True)
    work(data)
    assert lines(base) == ["R", "F"]


def test_replaced_during_a_search_the_new_one_goes_on(
    grown, data, base, night, models, meanwhile
):
    climb(grown, "R")
    meanwhile(lambda: climb(grown, "M", replace=True))
    models(a_demander="Qui ?")
    work(data)
    assert states(grown) == {"M": "a_chercher"}
    meanwhile(lambda: None)
    models()
    work(data)
    assert lines(base) == ["R", "M"] and see_queue(grown)["asked"] is None
    reports = [one["report"] for one in see_queue(grown)["ended"]]
    assert any(one.startswith(research.OUTSIDE) for one in reports)


def test_passed_during_a_search_it_stops_and_comes_back(
    grown, data, base, night, models, meanwhile
):
    climb(grown, "R")
    look_for(base, "R")
    meanwhile(lambda: put(grown, path="/pass", id="F"))
    assert work(data).endswith("mise de côté.")
    assert states(grown)["F"] == "passee" and states(grown)["FF"] == "a_chercher"
    meanwhile(lambda: None)
    grown.delete("/api/climb/pass", params={"id": "F"}).raise_for_status()
    # Not finished by what the user stopped.
    assert states(grown) == {"R": "finie", "F": "a_chercher", "M": "a_chercher"}
    work(data)
    assert states(grown)["F"] == "finie"


def test_a_question_put_off_can_still_be_answered(grown, data, base, night, models):
    climb(grown, "R")
    look_for(base, "R")
    models(a_demander="Qui ?")
    work(data)
    task = see_queue(grown)["asked"]["id"]
    put_research(grown, "later", id=task)
    assert see_queue(grown)["asked"] is None
    him = next(one for one in see(grown)["people"] if one["person"]["id"] == "F")
    assert him["state"] == "attend" and him["asked"]["id"] == task
    models()
    work(data)
    assert lines(base) == ["F", "M"]
    put_research(grown, "reply", 200, {"text": "Aldo"}, id=task)
    assert next_of(grown) == "F"
    work(data)
    assert states(grown)["F"] == "finie" and lines(base) == ["F", "M"]


def test_a_question_of_the_user_that_waits_holds_only_its_branch(
    grown, data, base, night, models
):
    climb(grown, "R")
    look_for(base, "R")
    mine = ask(grown, "Quel était le métier de Prénom F ?", "F")
    little = [{"ou": "Blog", "quoi": "Son métier", "a_repondu": True}]
    models(a_demander="Quel village ?", says=nothing(recherches=little))
    assert work(data) == f"Recherche {mine} : attend votre réponse."
    assert states(grown)["F"] == "attend" and next_of(grown) == "M"
    put(grown, path="/pass", id="F")
    # The question of the user is theirs: it stays.
    assert see_queue(grown)["asked"] and "FF" in states(grown)


# What is wrong today


def test_i_do_not_know_does_not_go_on_for_ever(grown, data, base, night, models):
    """« Trois recherches au plus par personne »: a search that asks again and again
    is one line, and is never counted."""
    climb(grown, "R")
    models(a_demander="Qui étaient ses parents ?")
    for _ in range(MOST):
        assert work(data).endswith("attend votre réponse.")
        reply(grown, None)
    work(data)
    assert states(grown)["R"] == "finie"


def test_stopped_the_climb_does_not_keep_the_user_from_searching(
    grown, data, base, night, models
):
    """« Chercher » on the record of somebody whom the climb had begun to search."""
    climb(grown, "R")
    models(a_demander="Qui ?")
    work(data)
    reply(grown, "Aldo")
    put(grown, running=False)
    models()
    assert work(data) == working.NOTHING
    ask(grown, person="R")
    assert work(data).endswith("terminée.")


def test_somebody_searched_long_ago_can_be_searched_again(
    grown, data, base, night, models
):
    """« Chercher » says that it is in the list: it has to be there."""
    climb(grown, "R")
    work(data)
    for _ in range(research.LINES):
        test_climbing.search(base, "F", ended_at="2027")
    said = grown.post("/api/research", json={"person": "R"})
    shown = see_queue(grown)
    about = {one["person"]["id"] for one in shown["queue"] + shown["ended"]}
    assert said.status_code == 201 or "R" in about
