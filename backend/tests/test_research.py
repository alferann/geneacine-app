"""The queue of searches: what comes in, what the user answers, and what may leave."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from add_research import DONATIEN, MELANIE
from test_news import NIGHT, write

from geneacine import research
from geneacine.application import open_application
from geneacine.living import presume
from geneacine.news import add_waiting, now
from geneacine.proposal import submit
from geneacine.reading import MASKED, UNTOLD, mask_for_searches, read_journal
from geneacine.tree import new_id, open_to_read

ZEPHYR = "I0900"  # is confidential, and the son of Donatien in these tests
QUESTION = "Les parents de Mélanie Quatrevignes"


def bear(tree):
    """A son that nothing dates, so that he may be alive."""
    tree.execute("INSERT INTO person (id) VALUES (?)", (ZEPHYR,))
    tree.execute(
        "INSERT INTO name (person, given, surname) VALUES (?, 'Zéphyr', 'Aubépine')",
        (ZEPHYR,),
    )


def conceal(tree):
    tree.execute("UPDATE person SET private = 1 WHERE id = ?", (ZEPHYR,))


def reveal(tree):
    """He is then only presumed alive."""
    tree.execute("UPDATE person SET private = 0 WHERE id = ?", (ZEPHYR,))


def son(tree):
    tree.execute("INSERT INTO family (id, father) VALUES ('F900', ?)", (DONATIEN,))
    tree.execute("INSERT INTO child (family, person) VALUES ('F900', ?)", (ZEPHYR,))


def see(client):
    answer = client.get("/api/research")
    assert answer.status_code == 200, answer.text
    return answer.json()


def add(client, question="", person=None, status=201):
    asked = {"question": question, "person": person}
    answer = client.post("/api/research", json=asked)
    assert answer.status_code == status, answer.text
    return answer.json().get("id") or answer.json()["detail"]


def put(client, path, status=204, json=None, **query):
    answer = client.put(f"/api/research/{path}", params=query, json=json)
    assert answer.status_code == status, answer.text
    return answer


def start(base, line, session=NIGHT):
    """As the one that works on the queue does."""
    base.execute(
        "UPDATE research SET state = 'en_cours', session = ?, started_at = '2027'"
        " WHERE id = ?",
        (session, line),
    )


def stop_to_ask(base, line, said, session=NIGHT):
    start(base, line, session)
    research.ask_user(base, line, said)
    return base.execute("SELECT asks FROM research WHERE id = ?", (line,)).fetchone()[0]


def state(base, line):
    return base.execute("SELECT state FROM research WHERE id = ?", (line,)).fetchone()[
        0
    ]


def forget(tree):
    """As when the tree goes back to before him."""
    for table in ("participant", "child", "name"):
        tree.execute(f"DELETE FROM {table} WHERE person = ?", (ZEPHYR,))  # noqa: S608
    tree.execute("DELETE FROM person WHERE id = ?", (ZEPHYR,))


def tell(data, base, *people):
    with closing(open_to_read(data)) as tree:
        return research.telling(tree, base, *people)


def leave(data, base, line):
    with closing(open_to_read(data)) as tree:
        return research.leaving(tree, base, line)


# The base


def test_a_base_made_before_gets_the_new_columns_and_keeps_its_lines(data):
    data.mkdir()
    with closing(sqlite3.connect(data / "application.sqlite")) as old:
        old.execute(
            "CREATE TABLE waiting (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " made_at TEXT NOT NULL, session TEXT NOT NULL,"
            " kind TEXT NOT NULL CHECK (kind IN ('acte', 'fusion', 'question')),"
            " person TEXT, said TEXT NOT NULL, address TEXT NOT NULL DEFAULT '',"
            " done_at TEXT) STRICT"
        )
        old.execute(
            "INSERT INTO waiting (made_at, session, kind, said)"
            " VALUES ('2026', 'recherche', 'question', 'Lequel ?')"
        )
        old.commit()
    for _ in range(2):
        with closing(open_application(data)) as base:
            row = base.execute("SELECT said, answer, not_before FROM waiting")
            assert row.fetchall() == [("Lequel ?", None, None)]
            assert not base.in_transaction


def test_a_question_asked_before_the_queue_existed_is_answered(queue, data, base):
    """On a base as the version before made it: seen, answered, and told."""
    task = add_waiting(base, NIGHT, "question", "Une sœur, Honorine ?", DONATIEN)
    for table in ("research", "piece", "call", "resting", "pace"):
        base.execute(f"DROP TABLE {table}")
    for column in ("answer", "not_before", "told"):
        base.execute(f"ALTER TABLE waiting DROP COLUMN {column}")
    said = see(queue)
    assert said["asked"]["id"] == task and said["asked"]["person"]["id"] == DONATIEN
    assert said["queue"] == said["ended"] == [] and not said["pace"]["running"]
    assert put(queue, "reply", 200, {"text": "Oui"}, id=task).json() == {"told": True}
    assert see(queue)["asked"] is None
    with closing(open_to_read(data)) as tree:
        assert "Oui" in str(read_journal(tree, base, DONATIEN))


def test_only_the_finished_ones_are_cut_from_the_list(queue, base, monkeypatch):
    monkeypatch.setattr(research, "LINES", 1)
    lines = [add(queue, f"Question {n}", DONATIEN) for n in range(5)]
    for line in lines[:3]:
        research.set_aside(base, line, "x")
    # The list of what is missing leads to those about nobody, however old.
    alone = add(queue, "Question")
    base.execute(
        "UPDATE research SET state = 'finie', ended_at = id = ?"
        " WHERE state = 'a_faire'",
        (lines[4],),
    )
    ended = {one["id"] for one in see(queue)["ended"]}
    assert ended == {*lines[:3], lines[4], alone}


# What comes in


def test_the_page_knows_when_the_searches_wrote_in_the_tree(queue, data):
    before = see(queue)["written"]
    assert see(queue)["written"] == before
    write(data, reveal, "utilisateur")
    assert see(queue)["written"] == before
    write(data, forget, "recherche 20270103T0210")
    assert see(queue)["written"] > before


def test_a_question_goes_at_the_end_of_the_queue(queue):
    assert see(queue)["queue"] == []
    add(queue, f"  {QUESTION}\n")
    add(queue, person=DONATIEN)
    first, second = see(queue)["queue"]
    assert first["question"] == QUESTION and first["person"] is None
    assert first["state"] == "a_faire" and not first["proposed"]
    # From a sheet, the person is enough.
    assert second["question"] == "" and second["person"]["surname"] == "Tisserel"


def test_what_cannot_be_looked_for_is_refused(queue):
    add(queue, " \n", status=422)
    add(queue, "x" * 1001, status=422)
    assert add(queue, QUESTION, "I9999", status=404) == research.GONE
    add(queue, QUESTION)
    # Two taps, or two devices.
    assert add(queue, QUESTION, status=409) == research.ALREADY
    # The same words about somebody are another question.
    add(queue, QUESTION, MELANIE)
    # Half of a character
    half, kind = b'{"question": "un \\ud800 mot"}', {"Content-Type": "application/json"}
    answer = queue.post("/api/research", content=half, headers=kind)
    assert answer.status_code == 201
    assert len(see(queue)["queue"]) == 3


@pytest.mark.parametrize(
    ("question", "person"),
    [
        ("Le mariage de Zéphyr Aubépine", None),
        ("AUBEPINE Zephyr, né où ?", None),
        ("photo_zephyraubepine.jpg", None),
        (f"Les parents de {ZEPHYR.lower()}", None),
        ("Les parents de %490900", None),
        ("", ZEPHYR),
        (QUESTION, ZEPHYR),
        # About his father, the first name is enough.
        ("Le parrain de Zéphyr", DONATIEN),
    ],
)
def test_somebody_confidential_never_comes_in(queue, data, base, question, person):
    write(data, son)
    # The same words whoever it is: nothing more than what was just written.
    assert add(queue, question, person, status=422) == research.CONFIDENTIAL
    assert see(queue)["queue"] == []
    # By the choice of the user, somebody who is only presumed alive does.
    write(data, reveal)
    with closing(open_to_read(data)) as tree:
        assert presume(tree)[ZEPHYR].living and not presume(tree)[DONATIEN].living
    sent = leave(data, base, add(queue, question, person))
    assert sent["question"] == question
    if person == ZEPHYR:
        assert sent["personne"] == {"numero": ZEPHYR, "nom": "Zéphyr Aubépine"} | {
            "annees": "",
            "presume_vivant": True,
        }


def test_somebody_dead_and_confidential_is_refused_with_the_same_words(queue, data):
    add(queue, QUESTION)
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE person SET private = 1 WHERE id = ?", (MELANIE,)
        ),
    )
    assert add(queue, f"{QUESTION} ?", status=422) == research.CONFIDENTIAL


def test_a_doubt_about_a_nameless_confidential_parent_stays_here(queue, data):
    def adopt(tree):
        tree.execute("DELETE FROM name WHERE person = ?", (ZEPHYR,))
        tree.execute("INSERT INTO family (id, father) VALUES ('F900', ?)", (ZEPHYR,))
        tree.execute(
            "INSERT INTO child (family, person, father_relation)"
            " VALUES ('F900', ?, 'Adopted')",
            (DONATIEN,),
        )

    write(data, adopt)
    asked = {
        "question": "Prouver le lien avec son père adoptif : ce lien est sans source",
        "person": DONATIEN,
        "other": ZEPHYR,
    }
    refused = queue.post("/api/research", json=asked)
    assert (
        refused.status_code == 422 and refused.json()["detail"] == research.CONFIDENTIAL
    )
    assert see(queue)["queue"] == []


def test_a_doubt_does_not_say_a_confidential_family(queue, data):
    asked = {
        "question": "Prouver que son père est Léonard de Valombre",
        "person": "I0007",
        "other": "I0015",
    }
    hide = "UPDATE family SET private = 1 WHERE father = 'I0015'"
    write(data, lambda tree: tree.execute(hide))
    refused = queue.post("/api/research", json=asked)
    assert (
        refused.status_code == 422 and refused.json()["detail"] == research.CONFIDENTIAL
    )


def test_a_family_that_becomes_confidential_hides_what_was_said_of_it(
    queue, data, base
):
    about = {"person": "I0007", "other": "I0015"}
    asked = {"question": "Prouver que son père est Léonard de Valombre"} | about
    line = queue.post("/api/research", json=asked).json()["id"]
    first = stop_to_ask(base, line, "Lequel ?")
    base.execute(
        "INSERT INTO searched (made_at, session, person, place, sought, answered)"
        " VALUES ('2027', ?, 'I0007', 'Mairie', 'Le père de Barnabé', 1)",
        (NIGHT,),
    )
    assert put(queue, "reply", 200, {"text": "Le premier"}, id=first).json()["told"]
    second = stop_to_ask(base, line, "Et son métier ?")

    def journal():
        with closing(open_to_read(data)) as tree:
            return read_journal(tree, base)

    assert journal()["recherches"][0]["quoi"] == "Le père de Barnabé"
    hide = "UPDATE family SET private = 1 WHERE father = 'I0015'"
    write(data, lambda tree: tree.execute(hide))
    assert not put(queue, "reply", 200, {"text": "Meunier"}, id=second).json()["told"]
    said = journal()
    assert said["recherches"][0]["quoi"] == MASKED
    assert {one[k] for one in said["attentes"] for k in ("quoi", "reponse")} == {MASKED}
    assert leave(data, base, line) is None


def test_a_question_already_there_learns_whom_else_it_is_about(queue, data, base):
    asked = {"question": "Son père est-il Léonard ?", "person": "I0007"}
    line = queue.post("/api/research", json=asked).json()["id"]
    again = queue.post("/api/research", json=asked | {"other": "I0015"})
    assert again.status_code == 409
    hide = "UPDATE family SET private = 1 WHERE father = 'I0015'"
    write(data, lambda tree: tree.execute(hide))
    assert leave(data, base, line) is None


@pytest.mark.parametrize("between", [None, "I0007", MELANIE])
def test_what_it_proposes_hides_with_the_family_it_came_from(
    queue, data, base, between
):
    """However many searches are between the two."""
    first = add(queue, "", "I0007")
    asked = "Le mariage de Léonard de Valombre, père de Barnabé"

    def each(act, *lines):
        with closing(open_to_read(data)) as tree:
            return [
                act(tree, base, *(one if type(one) is tuple else (one,)))
                for one in lines
            ]

    second, all_of_him = each(
        research.add, ("Les parents", between, first), ("", "I0015", first)
    )
    (third,) = each(research.add, (asked, None, second))
    assert each(research.leaving, third)[0]["question"] == asked
    note = "INSERT INTO searched (made_at, session, place, sought, answered)"
    note += " VALUES ('2027', ?, 'Mairie', ?, 1)"
    base.execute(note, (NIGHT, asked))
    base.execute("UPDATE research SET session = ? WHERE id = ?", (NIGHT, third))

    hide = "UPDATE family SET private = 1 WHERE father = 'I0015'"
    write(data, lambda tree: tree.execute(hide))
    with closing(open_to_read(data)) as tree:
        assert asked not in str(read_journal(tree, base))
    assert each(research.leaving, second, third) == [None, None]
    # That one says nothing by itself.
    assert each(research.leaving, all_of_him)[0]["personne"]["numero"] == "I0015"


def test_the_answer_of_the_user_hides_with_a_family_too(queue, data, base):
    line = add(queue, "", "I0007")
    task = stop_to_ask(base, line, "Barnabé est-il le fils de Léonard ?")
    assert put(queue, "reply", 200, {"text": "Oui"}, id=task).json()["told"]
    assert leave(data, base, line)["reponses"][0]["reponse"] == "Oui"
    hide = "UPDATE family SET private = 1 WHERE father = 'I0015'"
    write(data, lambda tree: tree.execute(hide))
    (said,) = leave(data, base, line)["reponses"]
    assert said["question"] == said["reponse"] == MASKED


def test_the_instructions_are_checked_with_both_ends(queue, data, base):
    write(data, son)
    instruct(queue, "Zéphyr croit que c'est à Valbrume")
    assert tell(data, base, "I0007")
    assert not tell(data, base, "I0007", DONATIEN)


def test_a_doubt_keeps_both_people_for_privacy_only(queue, data, base):
    # Upgrade a queue with a question from before the fan could ask about a link.
    old = add(queue, QUESTION)
    base.execute("ALTER TABLE research DROP COLUMN other")
    asked = {
        "question": "Prouver que son père est Léonard de Valombre"
        " : ce lien est sans source",
        "person": "I0007",
        "other": "I0015",
    }
    added = queue.post("/api/research", json=asked)
    assert added.status_code == 201
    line = added.json()["id"]
    assert leave(data, base, old)["question"] == QUESTION
    sent = leave(data, base, line)
    assert sent["personne"]["numero"] == asked["person"] and "other" not in sent
    task = stop_to_ask(base, line, "Lequel ?")

    # Neither the question nor the reply names the parent as he is now.
    def change(tree):
        tree.execute("DELETE FROM name WHERE person = ?", (asked["other"],))
        tree.execute("UPDATE person SET private = 1 WHERE id = ?", (asked["other"],))

    write(data, change)
    assert not put(queue, "reply", 200, {"text": "Le premier"}, id=task).json()["told"]
    with closing(open_to_read(data)) as tree:
        assert read_journal(tree, base)["attentes"][0]["quoi"] == MASKED
    assert leave(data, base, line) is None
    assert see(queue)["ended"][0]["report"] == research.CONFIDENTIAL


def test_a_search_proposes_two_questions_at_most(queue, data, base):
    line = add(queue, QUESTION)
    with closing(open_to_read(data)) as tree:

        def propose(question):
            return research.add(tree, base, question, proposed_by=line)

        with pytest.raises(research.HTTPException):
            propose("Zéphyr Aubépine")
        with pytest.raises(research.HTTPException):
            propose(QUESTION)
        propose("Une")
        propose("Deux")
        with pytest.raises(research.HTTPException):
            propose("Trois")
    lines = see(queue)["queue"]
    assert [one["question"] for one in lines] == [QUESTION, "Une", "Deux"]
    assert [one["proposed"] for one in lines] == [False, True, True]


# What leaves


def test_only_the_question_the_person_and_the_replies_leave(queue, data, base):
    line = add(queue, QUESTION, MELANIE)
    assert leave(data, base, line) == {
        "question": QUESTION,
        "personne": {
            "numero": MELANIE,
            "nom": "Mélanie Quatrevignes",
            "annees": leave(data, base, line)["personne"]["annees"],
        },
        "reponses": [],
    }
    for said in ("Son métier ?", "Son village ?", "Sa sœur ?", "Et Zéphyr Aubépine ?"):
        task = stop_to_ask(base, line, said)
        assert state(base, line) == "attend"
        text = {"Son métier ?": "Lingère", "Sa sœur ?": "Demander à Zéphyr Aubépine"}
        if said == "Son village ?":
            queue.put("/api/news/waiting", params={"id": task}).raise_for_status()
        else:
            told = put(queue, "reply", 200, {"text": text.get(said)}, id=task).json()
            assert told == {"told": said != "Sa sœur ?"}
        assert state(base, line) == "a_faire"
    # Not of this search, not answered, or not for a search.
    other = add_waiting(base, "recherche 20270104T021000", "question", "Autre ?")
    put(queue, "reply", 200, {"text": "Oui"}, id=other)
    add_waiting(base, NIGHT, "question", "Sans réponse ?")
    alone = add_waiting(base, NIGHT + UNTOLD, "question", "À part ?")
    assert put(queue, "reply", 200, {"text": "Oui"}, id=alone).json() == {"told": False}
    assert leave(data, base, line)["reponses"] == [
        {"question": "Son métier ?", "regle": True, "reponse": "Lingère"},
        {"question": "Son village ?", "regle": True},
        {"question": "Sa sœur ?", "regle": True, "reponse": MASKED},
        {"question": MASKED, "regle": True, "ne_sait_pas": True},
    ]


def marked(tree):
    tree.execute("UPDATE person SET private = 1 WHERE id = ?", (MELANIE,))


def gone(tree):
    names = "SELECT id FROM name WHERE person = ?1"
    for query in (
        f"DELETE FROM citation_link WHERE person = ?1 OR name IN ({names})",  # noqa: S608
        f"DELETE FROM note_link WHERE person = ?1 OR name IN ({names})",  # noqa: S608
        "DELETE FROM media_link WHERE person = ?1",
        "DELETE FROM participant WHERE person = ?1",
        "DELETE FROM child WHERE person = ?1",
        "UPDATE family SET mother = NULL WHERE mother = ?1",
        "DELETE FROM name WHERE person = ?1",
        "DELETE FROM person WHERE id = ?1",
    ):
        tree.execute(query, (MELANIE,))


@pytest.mark.parametrize(
    ("change", "question", "person", "why"),
    [
        (marked, QUESTION, None, research.CONFIDENTIAL),
        (marked, "", MELANIE, research.CONFIDENTIAL),
        (gone, "", MELANIE, research.GONE),
    ],
)
def test_it_is_looked_at_again_when_it_leaves(
    queue, data, base, change, question, person, why
):
    line = add(queue, question, person)
    assert leave(data, base, line)
    write(data, change)
    assert leave(data, base, line) is None
    said = see(queue)
    (one,) = said["ended"]
    assert said["queue"] == [] and one["state"] == "de_cote" and one["report"] == why


def test_a_reply_is_looked_at_again_when_it_leaves(queue, data, base):
    line = add(queue, "Le moulin de Valbrume")
    task = stop_to_ask(base, line, "Qui le tenait ?")
    said = {"text": "Mélanie Quatrevignes"}
    assert put(queue, "reply", 200, said, id=task).json() == {"told": True}

    def replied():
        with closing(open_to_read(data)) as tree:
            (task,) = read_journal(tree, base)["attentes"]
        (reply,) = leave(data, base, line)["reponses"]
        assert task["regle"] and task["reponse"] == reply["reponse"]
        return reply["reponse"]

    assert replied() == "Mélanie Quatrevignes"
    write(data, marked)
    assert replied() == MASKED


def test_the_first_name_of_a_relative_leaves_by_no_way(queue, data, base):
    write(data, son)
    line = add(queue, person=DONATIEN)
    start(base, line)
    # The search did not say whom it asks about.
    task = add_waiting(base, NIGHT, "question", "Qui le sait ?")
    told = put(queue, "reply", 200, {"text": "Son petit Zéphyr"}, id=task).json()
    assert told == {"told": False}
    assert leave(data, base, line)["reponses"][0]["reponse"] == MASKED
    with closing(open_to_read(data)) as tree:
        assert read_journal(tree, base)["attentes"][0]["reponse"] == MASKED


@pytest.mark.parametrize("question", ["Est-ce Zéphyr ?", "Est-ce %490900 ?"])
def test_an_old_question_is_checked_again_in_the_journal(family, data, question):
    family.person(DONATIEN, Birth="1838")
    tree = family.tree
    with closing(open_application(data)) as base:
        line = research.add(tree, base, "", DONATIEN)
        start(base, line)
        # Only the session says whose relative this is. The family changes later.
        task = add_waiting(base, NIGHT, "question", question)
        query = "UPDATE waiting SET answer = 'Oui', told = 1 WHERE id = ?"
        base.execute(query, (task,))
        bear(tree)
        conceal(tree)
        son(tree)
        (reply,) = research.leaving(tree, base, line)["reponses"]
        assert reply["question"] == MASKED
        (asked,) = read_journal(tree, base)["attentes"]
    assert asked["quoi"] == MASKED and asked["reponse"] == MASKED


@pytest.mark.parametrize(
    "question", [f"Quand est né {ZEPHYR} ?", "Et Zéphyr Aubépine, où vit-il ?"]
)
def test_an_answer_is_as_hidden_as_its_question(queue, data, base, question):
    """The search wrote the question: it knows whom a date is about."""
    write(data, son)
    line = add(queue, person=DONATIEN)
    start(base, line)
    task = add_waiting(base, NIGHT, "question", question, DONATIEN)
    told = put(queue, "reply", 200, {"text": "Le 3 mai 1985 à Limoges"}, id=task)
    assert told.json() == {"told": False}
    (reply,) = leave(data, base, line)["reponses"]
    assert (reply["question"], reply["reponse"]) == (MASKED, MASKED)
    with closing(open_to_read(data)) as tree:
        assert "1985" not in str(read_journal(tree, base))


def test_what_was_said_not_to_leave_never_does(queue, data, base):
    """Even once the searches may be about that person, or the tree went back to before
    them."""
    write(data, son)
    line = add(queue, person=DONATIEN)
    start(base, line)
    task = add_waiting(base, NIGHT, "question", "Qui le sait ?", DONATIEN)
    answer = {"text": "Zéphyr Aubépine, il habite Limoges"}
    assert put(queue, "reply", 200, answer, id=task).json() == {"told": False}

    for change in (reveal, forget):
        write(data, change)
        assert leave(data, base, line)["reponses"][0]["reponse"] == MASKED
        with closing(open_to_read(data)) as tree:
            assert not mask_for_searches(tree).names_masked(answer["text"], DONATIEN)
            assert "Limoges" not in str(read_journal(tree, base))


def test_an_answer_about_somebody_alive_is_told(queue, data, base):
    write(data, lambda tree: (son(tree), reveal(tree)))
    line = add(queue, person=DONATIEN)
    task = stop_to_ask(base, line, "Et Zéphyr Aubépine, où est-il né ?")
    said = {"text": "Zéphyr est né en 1985 à Limoges"}
    assert put(queue, "reply", 200, said, id=task).json() == {"told": True}
    (reply,) = leave(data, base, line)["reponses"]
    assert (
        reply["question"].startswith("Et Zéphyr") and reply["reponse"] == said["text"]
    )


# What the user tells all the searches


def instruct(client, text, status=204):
    return put(client, "instructions", status, {"text": text})


def test_what_the_user_tells_the_searches_is_kept_line_by_line(queue, data, base):
    assert see(queue)["instructions"] == {"said": "", "told": True}
    assert tell(data, base) == ""
    instruct(queue, "\n Les registres  de Valbrume :\r\n\n- vue par vue \n")
    said = "Les registres de Valbrume :\n\n- vue par vue"
    assert see(queue)["instructions"] == {"said": said, "told": True}
    assert tell(data, base) == tell(data, base, DONATIEN) == said
    # Too long, the one before stays; empty, there is none any more.
    why = instruct(queue, "x\n" * 2001, 422).json()["detail"]
    assert why == "C’est trop long : 4000 caractères au plus."
    assert see(queue)["instructions"]["said"] == said
    instruct(queue, "x" * 4000)
    instruct(queue, " \n")
    assert see(queue)["instructions"] == {"said": "", "told": True}


@pytest.mark.parametrize(
    "text",
    [
        "Demander à\nZéphyr\nAubépine",
        "Voir AUBEPINE Zephyr",
        f"Rien sur {ZEPHYR.lower()}",
        "x\n" * 1900 + "Zéphyr Aubépine",
    ],
)
def test_somebody_confidential_is_never_told_to_the_searches(queue, data, base, text):
    instruct(queue, "Le moulin de Valbrume")
    assert instruct(queue, text, 422).json()["detail"] == research.CONFIDENTIAL_TOLD
    assert see(queue)["instructions"] == {"said": "Le moulin de Valbrume", "told": True}
    write(data, reveal)
    instruct(queue, text)
    assert tell(data, base).split() == text.split()


def test_nor_somebody_who_became_confidential(queue, data):
    instruct(queue, "Le contrat de Mélanie Quatrevignes")
    write(data, marked)
    why = instruct(queue, "Le contrat de Mélanie Quatrevignes", 422).json()["detail"]
    assert why == research.CONFIDENTIAL_TOLD


def test_what_the_user_tells_is_looked_at_again_each_time_that_it_leaves(
    queue, data, base
):
    write(data, reveal)
    said = "Demander à Zéphyr Aubépine"
    instruct(queue, said)
    assert tell(data, base) == said
    write(data, conceal)
    assert tell(data, base) == ""
    assert see(queue)["instructions"] == {"said": said, "told": False}
    # It does not leave later because the searches may be about him, or because the tree
    # went back to before him.
    for change in (reveal, forget):
        write(data, change)
        assert tell(data, base) == ""
        assert see(queue)["instructions"] == {"said": said, "told": False}
    # Only once the user wrote it again.
    instruct(queue, "Le moulin")
    assert tell(data, base) == "Le moulin"
    assert see(queue)["instructions"]["told"]


def test_the_first_name_of_a_relative_is_not_told_either(queue, data, base):
    write(data, son)
    instruct(queue, "Zéphyr a gardé les actes")
    assert tell(data, base, MELANIE)
    assert tell(data, base, DONATIEN) == tell(data, base, MELANIE) == ""


def test_empty_instructions_are_never_withheld(queue, data, base):
    instruct(queue, "")
    assert tell(data, base, ZEPHYR) == ""
    assert see(queue)["instructions"] == {"said": "", "told": True}


# What the user answers


def test_one_question_at_a_time_and_none_stops_the_others(queue, base):
    assert see(queue)["asked"] is None
    old = add_waiting(base, "recherche 20270101T021000", "question", "Ancienne ?")
    add_waiting(base, NIGHT, "acte", "Un acte à télécharger")
    first, second = add(queue, QUESTION), add(queue, person=DONATIEN)
    task = stop_to_ask(base, second, "Lequel ?")
    # The one that a search waits for goes before the oldest.
    asked = see(queue)["asked"]
    assert asked["id"] == task and asked["said"] == "Lequel ?"
    assert asked["person"]["id"] == DONATIEN
    assert see(queue)["queue"][1]["later"] is None
    put(queue, "later", id=task)
    assert see(queue)["asked"]["id"] == old
    assert see(queue)["queue"][1]["later"] > now()
    put(queue, "later", id=old)
    assert see(queue)["asked"] is None
    assert state(base, first) == "a_faire" and state(base, second) == "attend"
    # The next day
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds")
    base.execute("UPDATE waiting SET not_before = ?", (past,))
    assert see(queue)["asked"]["id"] == task
    # Without a text: "Je ne sais pas". The search goes on, at its place.
    assert put(queue, "reply", 200, {}, id=task).json() == {"told": True}
    assert see(queue)["asked"]["id"] == old
    assert [one["state"] for one in see(queue)["queue"]] == ["a_faire", "a_faire"]


def test_an_answer_is_not_a_settled_task(queue, base):
    task = stop_to_ask(base, add(queue, QUESTION), "Lequel ?")
    put(queue, "reply", 422, {"text": " "}, id=task)
    put(queue, "reply", 200, {"text": "Le\n second"}, id=task)
    row = base.execute("SELECT answer, done_at FROM waiting").fetchone()
    assert [*row] == ["Le second", None]
    assert queue.get("/api/news").json()["waiting"] == []
    # An old sheet still shows it, as done.
    mark = queue.get("/api/news").json()["mark"]
    base.execute(
        "INSERT INTO sheet (seen_at, batch, made_at, searched, waiting, counts)"
        " VALUES ('2027', ?, ?, 0, ?, '{}')",
        (mark.split("-")[0], mark.split("-", 3)[3], task),
    )
    (old,) = queue.get("/api/news", params={"sheet": 1}).json()["waiting"]
    assert old["id"] == task and old["done"]
    # Neither answered twice, nor put off, nor settled or opened again.
    put(queue, "reply", 404, {"text": "Non"}, id=task)
    put(queue, "later", 404, id=task)
    for done in (True, False):
        asked = {"id": task, "done": done}
        assert queue.put("/api/news/waiting", params=asked).status_code == 404
    # Only a question has an answer.
    act = add_waiting(base, NIGHT, "acte", "Un acte")
    put(queue, "reply", 404, {"text": "Oui"}, id=act)
    put(queue, "later", 404, id=act)


def test_a_settled_question_lets_its_search_go_on_and_back(queue, base):
    line = add(queue, QUESTION)
    asked = {"id": stop_to_ask(base, line, "Lequel ?")}
    queue.put("/api/news/waiting", params=asked).raise_for_status()
    assert state(base, line) == "a_faire"
    queue.put("/api/news/waiting", params=asked | {"done": False}).raise_for_status()
    assert state(base, line) == "attend"
    # Once it works again, it is not held back.
    queue.put("/api/news/waiting", params=asked).raise_for_status()
    start(base, line)
    queue.put("/api/news/waiting", params=asked | {"done": False}).raise_for_status()
    assert state(base, line) == "en_cours"


# The queue


def test_the_order_is_changed_one_place_at_a_time(queue, base):
    working, a, b, c = (add(queue, one) for one in ("En cours", "A", "B", "C"))
    start(base, working)

    def order():
        return [one["id"] for one in see(queue)["queue"]]

    put(queue, "move", id=c, up=True)
    assert order() == [working, a, c, b]
    put(queue, "move", id=a, up=False)
    assert order() == [working, c, a, b]
    # At the ends, and nobody passes before the one that is being worked on.
    put(queue, "move", id=c, up=True)
    put(queue, "move", id=b, up=False)
    assert order() == [working, c, a, b]
    put(queue, "move", 404, id=working, up=False)


def test_what_is_removed_only_starts_again_when_asked(queue, base):
    line, other = add(queue, QUESTION), add(queue, person=DONATIEN)
    stop_to_ask(base, line, "Lequel ?")
    base.execute("UPDATE research SET failures = 2, proposal = '{}'")
    remove = queue.delete("/api/research", params={"id": line})
    assert remove.status_code == 204
    assert queue.delete("/api/research", params={"id": line}).status_code == 404
    said = see(queue)
    assert [one["id"] for one in said["queue"]] == [other]
    (one,) = said["ended"]
    assert one["report"] == research.REMOVED and one["ended"]
    # Nobody waits for the answer any more.
    assert said["asked"] is None
    put(queue, "again", 409, id=other)
    put(queue, "again", id=line)
    row = base.execute("SELECT * FROM research WHERE id = ?", (line,)).fetchone()
    assert row["state"] == "a_faire" and row["failures"] == 0
    assert row["proposal"] is None and row["asks"] is None and row["report"] == ""
    # The same search, to cancel at once.
    assert row["session"] == NIGHT
    assert [one["id"] for one in see(queue)["queue"]] == [other, line]


def test_nothing_runs_until_the_user_says_so(queue, base):
    pace = {"running": False, "start": 1, "end": 6, "most": 2}
    assert see(queue)["pace"] == pace
    pace = {"running": True, "start": 22, "end": 5, "most": 3}
    put(queue, "pace", **pace)
    assert see(queue)["pace"] == research.read_pace(base) == pace
    for wrong in ({"end": 22}, {"end": 24}, {"start": -1}, {"most": 0}, {"most": 11}):
        put(queue, "pace", 422, **pace | wrong)
    assert see(queue)["pace"] == pace


def test_a_model_that_rests_is_said_until_it_can_be_called(queue, base):
    base.execute(
        "INSERT INTO resting VALUES ('codex', '2999', 'quota'), ('claude', '2020',"
        " 'absent')"
    )
    (one,) = see(queue)["resting"]
    assert one == {"model": "codex", "until": "2999", "why": "quota"}


# Who may, and what reading writes


def test_everything_is_closed_and_a_get_writes_nothing(queue, data, base):
    line = add(queue, QUESTION)
    task = stop_to_ask(base, line, "Lequel ?")
    routes = [
        ("GET", ""),
        ("POST", ""),
        ("DELETE", f"?id={line}"),
        ("PUT", f"/again?id={line}"),
        ("PUT", f"/move?id={line}&up=true"),
        ("PUT", f"/reply?id={task}"),
        ("PUT", f"/later?id={task}"),
        ("PUT", "/pace?running=true&start=1&end=6&most=2"),
        ("PUT", "/instructions"),
    ]
    files = [data / "arbre.sqlite", data / "application.sqlite"]
    before = [file.read_bytes() for file in files]
    see(queue)
    for method, path in routes[1:]:
        away = {"Origin": "https://evil.example"}
        said = {"text": "Le moulin"}
        answer = queue.request(method, f"/api/research{path}", headers=away, json=said)
        assert answer.status_code == 403
    queue.cookies.clear()
    for method, path in routes:
        answer = queue.request(method, f"/api/research{path}", json={})
        assert answer.status_code == 401
    assert [file.read_bytes() for file in files] == before


def test_without_a_tree_the_queue_is_empty_and_takes_nothing(client, data):
    said = see(client)
    assert said["queue"] == [] and not said["pace"]["running"]
    assert add(client, QUESTION, status=404) == research.NO_TREE
    assert instruct(client, "x", 404).json()["detail"] == research.NO_TREE
    assert not (data / "arbre.sqlite").exists()


def test_the_number_of_somebody_in_the_queue_is_never_given_again(queue, data, base):
    """An older tree can have been put back by hand, without that person."""
    with closing(open_to_read(data)) as tree:
        gone = new_id(tree, "person", "I")
    base.execute(
        "INSERT INTO research (made_at, place, question, person)"
        " VALUES ('2027', 1, '', ?)",
        (gone,),
    )
    lot = {"session": "2027-01-03T02:10", "pourquoi": "x"}
    lot["actes"] = {"a": {"source": {"titre": "x"}, "page": "1"}}
    who = {"prenoms": "Zofia", "nom": "Kowalska", "sexe": "F", "actes": ["a"]}
    lot["personnes"] = {"z": who}
    fact = {"personne": "z", "type": "naissance", "date": "1852", "preuve": "prouve"}
    lot["faits"] = [fact | {"actes": ["a"]}]
    number = submit(data, lot, write=True)["numeros"]["personnes"]["z"]
    assert number > gone


# What it reported before


def end(base, line, report, at):
    base.execute(
        "UPDATE research SET state = 'finie', report = ?, ended_at = ? WHERE id = ?",
        (report, at, line),
    )


def test_starting_again_keeps_the_report_under_the_next_one(queue, base):
    # A queue as the version before made it.
    base.execute("ALTER TABLE research DROP COLUMN before")
    line = add(queue, QUESTION)
    # In Paris, it is already the next day.
    end(base, line, "1 filiation.", "2027-06-02T23:30:00+00:00")
    put(queue, "again", id=line)
    (waits,) = see(queue)["queue"]
    first = "Avant, le 3 juin 2027 : 1 filiation."
    assert waits["state"] == "a_faire" and waits["report"] == first
    # What stops it says so above, and hides nothing.
    research.set_aside(base, line, "3 échecs de suite.")
    (ended,) = see(queue)["ended"]
    assert ended["report"] == f"3 échecs de suite.\n{first}"
    base.execute("UPDATE research SET ended_at = '2027-06-05T01:00:00+00:00'")
    put(queue, "again", id=line)
    # That the user removed it is no trace of a search.
    queue.delete("/api/research", params={"id": line}).raise_for_status()
    put(queue, "again", id=line)
    end(base, line, "Rien.", "2027-06-09T01:00:00+00:00")
    (ended,) = see(queue)["ended"]
    assert ended["report"].splitlines() == [
        "Rien.",
        "Avant, le 5 juin 2027 : 3 échecs de suite.",
        first,
    ]
    assert put(queue, "again", id=line) and put(queue, "again", 409, id=line)


def test_what_it_found_before_it_was_removed_is_kept(queue, base):
    """It wrote in the tree, then asked something: it has a report already."""
    line = add(queue, QUESTION)
    stop_to_ask(base, line, "Lequel ?")
    base.execute("UPDATE research SET report = 'Confirmé : 2 filiations.'")
    queue.delete("/api/research", params={"id": line}).raise_for_status()
    (ended,) = see(queue)["ended"]
    now, before = ended["report"].splitlines()
    assert now == research.REMOVED
    assert before.startswith("Avant, le ") and before.endswith("2 filiations.")
    put(queue, "again", id=line)
    (waits,) = see(queue)["queue"]
    assert waits["report"] == before


def test_the_earlier_reports_do_not_grow_for_ever(queue, base):
    line = add(queue, QUESTION)
    for n in range(12):
        end(base, line, f"{n} " + "x" * 1000, "2027-06-02T23:30:00+00:00")
        put(queue, "again", id=line)
    (said,) = see(queue)["queue"]
    assert len(said["report"]) == research.LONGEST_BEFORE + 1
    assert said["report"].startswith("Avant, le 3 juin 2027 : 11 x")
