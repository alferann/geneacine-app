"""What could be, asked and never told: who could have served, and where to start."""

import pytest
from test_fun_facts import FARO, LIMOGES, Line, see
from test_news import write
from test_research import add
from test_stories import read as as_text

from geneacine.ancestry import read_ancestry
from geneacine.remarkable import Family
from geneacine.wondering import KNOWN_QUESTION, KNOWN_TITLE, SERVICES, wonder

EMPIRE, WAR = (one.title for one in SERVICES)


@pytest.fixture
def line(family):
    return Line(family)


def born(line, date, spot=LIMOGES, sex="M", **more):
    """The father of Ada."""
    line.person("Ada", "F")
    line.person("A1", sex)
    parent = {"father" if sex == "M" else "mother": "A1"}
    line.link("Ada", **parent)
    return line.at("A1", "Birth", date, spot, **more)


def wonders(line):
    people = read_ancestry(line.tree, "Ada", named=False)["people"]
    return wonder(line.tree, Family(line.tree, people))[0]


def asked(line, title=None):
    return [one.title for one in wonders(line) if title in (None, one.title)]


def people(line, title):
    return [one.person for one in wonders(line) if one.title == title]


@pytest.mark.parametrize(
    ("date", "title"),
    [
        ("1772-12-31", None),
        ("1773-01-01", EMPIRE),
        ("1795-12-31", EMPIRE),
        ("1796-01-01", None),
        ("1866-05-02", None),
        ("1867-05-02", WAR),
        ("1900-05-02", WAR),
        ("1901-05-02", None),
    ],
)
def test_the_age_says_who_could_have_served(line, date, title):
    born(line, date)
    services = [one for one in asked(line) if one in (EMPIRE, WAR)]
    assert services == ([title] if title else [])


def test_neither_a_woman_nor_somebody_from_elsewhere(line):
    born(line, "1785-03-04", sex="F")
    assert asked(line, EMPIRE) == []
    line.tree.execute("UPDATE person SET sex = 'M' WHERE id = 'A1'")
    assert asked(line, EMPIRE) == [EMPIRE]
    # He had left.
    line.at("A1", "Residence", "1803-01-05", FARO)
    assert asked(line, EMPIRE) == []


def test_nor_who_was_born_abroad_or_died_before(line):
    birth = born(line, "1785-03-04", FARO)
    assert asked(line, EMPIRE) == []
    line.tree.execute(
        "INSERT INTO place (id, label, country) VALUES ('P', 'Limoges', 'France')"
    )
    line.tree.execute("UPDATE event SET place = 'P' WHERE id = ?", (birth,))
    assert asked(line, EMPIRE) == [EMPIRE]
    line.at("A1", "Death", "1804-02-01")
    assert asked(line, EMPIRE) == []


def test_what_the_tree_already_says_is_not_asked(line):
    born(line, "1785-03-04")
    event = line.at("A1", "Military Service", "1812-06-01", said="Conscrit")
    assert asked(line, EMPIRE) == []
    # A story is to be proved.
    line.tree.execute("UPDATE event SET proof = 'recit' WHERE id = ?", (event,))
    assert asked(line, EMPIRE) == [EMPIRE]


def test_a_burial_before_the_empire_rules_out_service(line):
    born(line, "1785-03-04")
    line.at("A1", "Burial", "1803-01-10")
    assert asked(line, EMPIRE) == []


def test_a_baptism_does_not_say_when_he_turned_twenty(line):
    born(line, "1785-03-04")
    line.tree.execute("UPDATE event SET type = 'Baptism'")
    service = next(one for one in wonders(line) if one.title == EMPIRE)
    assert "20 ans" not in as_text(service.why)


def test_a_birth_shared_with_somebody_confidential_gives_no_question(line):
    event = born(line, "1785-03-04")
    line.person("Bo")
    line.tree.execute("UPDATE person SET private = 1 WHERE id = 'Bo'")
    line.tree.execute(
        "INSERT INTO participant (event, person, role) VALUES (?, 'Bo', 'Witness')",
        (event,),
    )
    assert asked(line) == []


@pytest.mark.parametrize(
    "mark",
    [
        "UPDATE person SET private = 1 WHERE id = 'A1'",
        "UPDATE event SET private = 1 WHERE type = 'Birth'",
        "UPDATE place SET private = 1",
    ],
)
def test_nothing_confidential_is_in_a_question(line, mark):
    born(line, "1785-03-04")
    assert len(asked(line)) == 2
    line.tree.execute(mark)
    assert asked(line) == []


def test_somebody_known_is_looked_for_where_the_sure_links_stop(line):
    line.climb(2)
    line.at("A1", "Birth", "1750-03-04", LIMOGES)
    line.at("A2", "Birth", "1720-03-04", LIMOGES)
    assert people(line, KNOWN_TITLE) == ["A2"]
    line.tree.execute("UPDATE child SET father_proof = 'recit' WHERE person = 'A1'")
    # Then it stops lower, and not at who may not be of the family.
    assert people(line, KNOWN_TITLE) == ["A1"]


def test_a_question_is_offered_and_nothing_is_added_on_its_own(queue, base, data):
    before = base.execute("SELECT count(*) FROM research").fetchone()[0]
    said = see(queue)
    assert {EMPIRE, WAR} <= {one["title"] for one in said["questions"]}
    assert base.execute("SELECT count(*) FROM research").fetchone()[0] == before
    # No bubble says it.
    assert not any("Empire" in as_text(one["title"]) for one in said["facts"])
    for one in said["questions"]:
        why = as_text(one["why"])
        assert why.startswith(("Né", "Baptisé")) and why.endswith(".")
        # As the queue takes it, with one touch.
        assert add(queue, one["question"], said["people"][one["person"]]["id"])
    # Once: the same again is refused, and it stays in the list with what became of it.
    (one, *_) = said["questions"]
    add(queue, one["question"], said["people"][one["person"]]["id"], status=409)
    again = see(queue)["questions"]
    assert {one["question"] for one in again} == {
        one["question"] for one in said["questions"]
    }


def test_nobody_known_was_found_is_told_with_how_many_times(queue, base):
    assert see(queue)["kin"] == {"searched": 0, "lost": 0}
    line = add(queue, KNOWN_QUESTION, "I0017")
    assert see(queue)["kin"]["searched"] == 0
    base.execute("UPDATE research SET state = 'finie' WHERE id = ?", (line,))
    assert see(queue)["kin"] == {"searched": 1, "lost": 0}


def test_somebody_marked_since_is_not_asked_about(queue, data):
    def mark(tree):
        tree.execute("UPDATE person SET private = 1 WHERE id = 'I0017'")

    write(data, mark)
    said = see(queue)
    people = [said["people"][one["person"]]["id"] for one in said["questions"]]
    assert "I0017" not in people
