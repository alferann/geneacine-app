"""Each rule on a small invented tree. Today is 25 December 2026 in all of them."""

import json
import random
from collections import Counter
from contextlib import closing
from datetime import date as Day
from time import process_time

import pytest
from build_family import FAMILY

from geneacine.dates import bounds
from geneacine.importing import import_gramps
from geneacine.living import presume
from geneacine.tree import batch, open_tree

TODAY = Day(2026, 12, 25)


class Family:
    """A tree written in a few words; `verdicts` reads it."""

    def __init__(self, tree):
        self.tree = tree
        self.count = 0

    def _add(self, table, **columns):
        names, marks = ", ".join(columns), ", ".join("?" * len(columns))
        self.tree.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})",  # noqa: S608
            tuple(columns.values()),
        )

    def person(self, key, **events):
        """person("Ada", Birth="1850"): an event for each word."""
        self._add("person", id=key)
        for kind, date in events.items():
            self.event(kind, date, person=key)

    def event(self, kind, date=None, role="Primary", proof="sans_source", **owner):
        """A date is a year, a day, or a (kind, start, stop) of dates.py."""
        self.count += 1
        key, first, last = f"E{self.count}", None, None
        if date:
            words = ("exact", date) if isinstance(date, str) else date
            date = dict(zip(("kind", "start", "stop"), words, strict=False))
            first, last = bounds(date)
            date = json.dumps(date)
        columns = {"date": date, "date_min": first, "date_max": last}
        self._add("event", id=key, type=kind, proof=proof, **columns)
        self._add("participant", event=key, role=role, **owner)

    def couple(self, father=None, mother=None, *children, **link):
        self.count += 1
        key = f"F{self.count}"
        self._add("family", id=key, father=father, mother=mother)
        for child in children:
            self._add("child", family=key, person=child, **link)
        return key

    def verdicts(self):
        return presume(self.tree, TODAY)

    def rule(self, key):
        verdict = self.verdicts()[key]
        return verdict.living, verdict.rule, verdict.born_by

    def is_dead_despite_a_conflict(self, key):
        verdict = self.verdicts()[key]
        assert verdict.conflict is ("contredisent" in verdict.why)
        return verdict.conflict and not verdict.living


@pytest.fixture
def family(tmp_path):
    with closing(open_tree(tmp_path / "data")) as tree, batch(tree, "test", "living"):
        yield Family(tree)


# Their own events


@pytest.mark.parametrize("kind", ["Death", "Burial", "Cremation"])
def test_a_death_even_without_a_date_is_enough(family, kind):
    family.person("Ada", Birth="1990", **{kind: None})
    assert family.rule("Ada") == (False, "death", None)


@pytest.mark.parametrize(
    "how",
    [
        {"role": "Witness"},  # they were at somebody else's funeral
        {"proof": "candidat"},  # the death of a namesake
    ],
)
def test_the_death_of_somebody_else_proves_nothing(family, how):
    family.person("Ada", Birth="1990")
    family.event("Death", "2010", person="Ada", **how)
    assert family.rule("Ada") == (True, "birth", "1990-12-31")


def test_a_death_on_a_couple_kills_neither(family):
    family.person("Ada", Birth="1950")
    family.person("Bo", Birth="1950")
    family.event("Death", "2010", role="Family", family=family.couple("Bo", "Ada"))
    assert family.verdicts()["Ada"].living and family.verdicts()["Bo"].living


def test_dead_only_when_more_than_110_years_old(family):
    family.person("Older", Birth="1916-12-24")
    family.person("Exactly", Birth="1916-12-25")
    assert family.rule("Older") == (False, "birth", "1916-12-24")
    assert family.rule("Exactly") == (True, "birth", "1916-12-25")


@pytest.mark.parametrize(
    ("birth", "living"),
    [
        ("1915", False),
        ("1916", True),  # maybe on 31 December
        (("about", "1905"), False),
        (("about", "1910"), True),  # ten years of doubt
        (("before", "1916"), False),
        (("after", "1850"), True),
        (("between", "1880", "1930"), True),
        (("between", "1880", "1915"), False),
        (("text", ""), True),
        (None, True),
    ],
)
def test_the_latest_birth_that_a_vague_date_allows_decides(family, birth, living):
    family.person("Ada", Birth=birth)
    assert family.verdicts()["Ada"].living is living


def test_without_a_birth_their_first_event_decides(family):
    family.person("Ada", Occupation="1930", Baptism="1900")
    assert family.rule("Ada") == (False, "event", "1900-12-31")
    family.person("Bo", Birth=("after", "1890"), Residence="1950")
    assert family.rule("Bo") == (True, "event", "1950-12-31")


def test_a_wedding_belongs_to_both(family):
    family.person("Ada")
    family.person("Bo")
    family.event("Marriage", "1880", role="Family", family=family.couple("Bo", "Ada"))
    assert family.rule("Ada") == family.rule("Bo") == (False, "event", "1880-12-31")


def test_a_birth_goes_before_an_older_event(family):
    family.person("Ada", Birth="1950", Residence="1890")
    assert family.verdicts()["Ada"].living


def test_the_youngest_of_two_births_decides(family):
    family.person("Ada", Birth="1880")
    family.event("Birth", "1930", person="Ada")
    assert family.rule("Ada") == (True, "birth", "1930-12-31")


def test_a_candidate_record_makes_nobody_older(family):
    family.person("Ada")
    family.event("Birth", "1850", person="Ada", proof="candidat")
    assert family.rule("Ada") == (True, "unknown", None)


# Their relatives


def test_nothing_known_is_living(family):
    family.person("Ada")
    family.person("Bo")
    family.couple("Bo", "Ada")
    assert family.rule("Ada") == (True, "unknown", None)


@pytest.mark.parametrize(
    ("parent", "born_by", "living"),
    [("1856", "1916-12-31", True), ("1855", "1915-12-31", False)],
)
def test_a_child_is_born_up_to_60_years_after_a_parent(family, parent, born_by, living):
    family.person("Parent", Birth=parent)
    family.person("Child")
    family.couple(None, "Parent", "Child")
    assert family.rule("Child") == (living, "relative", born_by)


@pytest.mark.parametrize(
    ("child", "born_by", "living"),
    [
        ("1923", "1911-12-31", False),
        ("1928-12-24", "1916-12-24", False),
        ("1928-12-25", "1916-12-25", True),
        # Taking 60 years off would call the parents of 1970 dead.
        ("1970", "1958-12-31", True),
    ],
)
@pytest.mark.parametrize("role", ["father", "mother"])
def test_a_parent_is_born_12_years_before_a_child(family, child, born_by, living, role):
    family.person("Parent")
    family.person("Child", Birth=child)
    family.couple(
        *(("Parent", None) if role == "father" else (None, "Parent")), "Child"
    )
    assert family.rule("Parent") == (living, "relative", born_by)


@pytest.mark.parametrize(
    ("child", "living"), [("1940-12-24", False), ("1940-12-25", True)]
)
def test_a_grandparent_is_born_24_years_before(family, child, living):
    for key in ("Grandmother", "Mother"):
        family.person(key)
    family.person("Child", Birth=child)
    family.couple(None, "Grandmother", "Mother")
    family.couple(None, "Mother", "Child")
    assert family.verdicts()["Grandmother"].living is living
    assert family.verdicts()["Mother"].living


@pytest.mark.parametrize(
    "link",
    [
        {"mother_relation": "Adopted"},
        {"mother_relation": "Stepchild"},
        {"mother_relation": "Foster"},
        {"mother_relation": "Unknown"},
        {"mother_proof": "candidat"},
    ],
)
def test_only_a_child_by_birth_makes_a_parent_older(family, link):
    family.person("Mother")
    family.person("Child", Birth="1923")
    family.couple(None, "Mother", "Child", **link)
    assert family.rule("Mother") == (True, "unknown", None)


@pytest.mark.parametrize(
    "who",
    [
        {"grandmother": "1905"},  # she would have had her at 6
        {"partner": "1975"},
        {"other": "1975"},  # another child
        {"events": {"Residence": "2025"}},  # and 1923 was 2023
        {"child_events": {"Residence": "2040"}},  # the date of the child is wrong
    ],
)
def test_12_years_kill_nobody_when_the_dates_disagree(family, who):
    family.person("Mother", **who.get("events", {}))
    family.person("Child", Birth="1923", **who.get("child_events", {}))
    family.person("Grandmother", Birth=who.get("grandmother"))
    family.person("Partner", Birth=who.get("partner"))
    family.person("Other", Birth=who.get("other"))
    family.couple(None, "Grandmother", "Mother")
    family.couple("Partner", "Mother", "Child", "Other")
    assert family.verdicts()["Mother"].living


def test_a_partner_is_born_up_to_60_years_after(family):
    family.person("Ada", Birth="1856")
    family.person("Bo")
    family.person("Cy", Birth="1855")
    family.person("Di")
    family.couple("Bo", "Ada")
    family.couple("Cy", "Di")
    assert family.rule("Bo") == (True, "relative", "1916-12-31")
    assert family.rule("Di") == (False, "relative", "1915-12-31")


def test_a_father_can_be_older_than_a_mother(family):
    family.person("Father", Birth="1850")
    family.person("Mother", Birth="1850")
    for key in ("His", "Hers"):
        family.person(key)
    family.couple("Father", None, "His")
    family.couple(None, "Mother", "Hers")
    assert family.rule("His") == (True, "relative", "1930-12-31")
    assert family.rule("Hers") == (False, "relative", "1910-12-31")


def test_every_step_adds_its_60_years(family):
    family.person("I0", Birth="1760")
    for n in range(1, 4):
        family.person(f"I{n}")
        family.couple(None, f"I{n - 1}", f"I{n}")
    assert family.rule("I2") == (False, "relative", "1880-12-31")
    assert family.rule("I3") == (True, "relative", "1940-12-31")
    assert family.verdicts()["I3"].through == ("I2", "I1", "I0")


def test_four_links_at_most(family):
    family.person("I0", Birth="1500")
    for n in range(1, 6):
        family.person(f"I{n}")
        family.couple(None, f"I{n - 1}", f"I{n}")
    assert family.rule("I4") == (False, "relative", "1740-12-31")
    assert family.rule("I5") == (True, "unknown", None)


def test_the_closest_relative_decides_not_the_oldest(family):
    family.person("Grandmother", Birth="1800")
    family.person("Mother", Birth="1859")
    family.person("Child")
    family.couple(None, "Grandmother", "Mother")
    family.couple(None, "Mother", "Child")
    assert family.rule("Child") == (True, "relative", "1919-12-31")


def test_the_12_years_of_a_parent_do_not_reach_the_others(family):
    # Born in 1849, he had X at 18 and Y at 69.
    for key in ("Father", "Y", "Uncle", "Wife", "Grandmother"):
        family.person(key)
    family.person("X", Birth="1867")
    family.couple(None, "Grandmother", "Father", "Uncle")
    family.couple("Father", None, "X", "Y")
    family.couple("Father", "Wife")
    assert family.rule("Father") == (False, "relative", "1855-12-31")
    assert family.rule("Grandmother") == (False, "relative", "1843-12-31")
    assert family.rule("Y") == (True, "relative", "1947-12-31")
    assert family.rule("Uncle") == (True, "relative", "1927-12-31")
    assert family.rule("Wife") == (True, "relative", "1927-12-31")


# Who is related to whom


@pytest.mark.parametrize(
    "link",
    [
        {"father_proof": "candidat"},
        {"father_relation": "Tuteur"},
        {"father_relation": "Adopted"},
        {"father_relation": "Unknown"},
    ],
)
def test_who_may_not_be_the_father_says_nothing_of_the_mother(family, link):
    family.person("Bob", Birth="1850")
    family.person("Cleo")
    family.person("Ada", Birth="1975")
    couple = family.couple("Bob", "Cleo", "Ada", mother_proof="prouve", **link)
    assert family.verdicts()["Cleo"].living
    assert family.rule("Bob") == (False, "birth", "1850-12-31")
    # Unless something else says that they were a couple: Ada is then the mistake.
    family.event("Marriage", role="Family", proof="candidat", family=couple)
    assert family.verdicts()["Cleo"].rule == "relative"
    family.event("Marriage", role="Family", family=couple)
    assert family.verdicts()["Cleo"].rule == "conflict"


def test_two_fathers_say_nothing(family):
    family.person("Dan")
    family.person("Bob", Birth="1840")
    family.person("Cleo")
    family.person("Ada")
    family.couple("Dan", None, "Ada", father_proof="prouve")
    family.couple("Bob", "Cleo", "Ada", father_proof="recit")
    for key in ("Ada", "Cleo", "Dan"):
        assert family.rule(key) == (True, "unknown", None)


def test_neither_of_two_fathers_is_dated_by_the_child(family):
    for key in ("Dan", "Bob", "Cleo"):
        family.person(key)
    family.person("Ada", Birth="1900")
    family.couple("Dan", None, "Ada", father_proof="prouve")
    family.couple("Bob", None, "Ada", father_proof="recit")
    # The same mother in two families is one mother.
    family.couple(None, "Cleo", "Ada")
    family.couple(None, "Cleo", "Ada")
    assert family.verdicts()["Dan"].living and family.verdicts()["Bob"].living
    assert not family.verdicts()["Cleo"].living


def test_a_wife_known_by_her_children_is_not_kept_living_by_her_husband(family):
    family.person("Husband", Birth="1860")
    family.person("Wife")
    family.person("Child", Birth="1890")
    family.couple("Husband", "Wife", "Child")
    assert family.rule("Wife") == (False, "relative", "1878-12-31")


@pytest.mark.parametrize(
    "link",
    [{"mother_relation": "Adopted"}, {"mother_proof": "candidat"}],
)
def test_adoption_and_candidates_say_nothing_of_age(family, link):
    family.person("Mother", Birth="1800")
    family.person("Child")
    family.couple(None, "Mother", "Child", **link)
    assert family.rule("Child") == (True, "unknown", None)


def test_a_child_adopted_by_one_parent_is_dated_by_the_other(family):
    family.person("Father", Birth="1800")
    family.person("Mother", Birth="1900")
    family.person("Child")
    family.couple("Father", None, "Child", father_relation="Adopted")
    family.couple(None, "Mother", "Child", father_relation="Adopted")
    assert family.rule("Child") == (True, "relative", "1960-12-31")


# Dates that cannot all be true


def test_an_old_birth_is_enough_but_says_nothing_of_the_relatives(family):
    family.person("Ada", Birth="1850", Graduation="1975")
    family.person("Child")
    family.couple(None, "Ada", "Child")
    assert family.rule("Ada") == (False, "birth", "1850-12-31")
    assert family.is_dead_despite_a_conflict("Ada")
    assert family.rule("Child") == (True, "unknown", None)


@pytest.mark.parametrize("kind", ["exact", "about", "estimated", "calculated"])
def test_a_year_of_two_digits_is_of_no_known_century(family, kind):
    """ "12 MAR 93", in the file of another program, can be 1993."""
    family.person("Ada", Birth=(kind, "0099"), Residence="2020")
    family.person("Bea", Birth=(kind, "0099"))
    family.person("Cyr", Residence=(kind, "0099"))
    assert all(verdict.living for verdict in family.verdicts().values())


def test_an_event_before_birth_also_blocks_dating_relatives(family):
    family.person("Ada", Birth="1850", Residence=("before", "1850"))
    family.person("Child")
    family.couple(None, "Ada", "Child")
    assert family.rule("Ada") == (False, "birth", "1850-12-31")
    assert family.is_dead_despite_a_conflict("Ada")
    assert family.rule("Child") == (True, "unknown", None)


@pytest.mark.parametrize(
    ("birth", "living"),
    [
        ("1916-12-24", False),
        ("1916-12-25", True),  # 110 years old today
        (("about", "1905"), False),
        (("about", "1910"), True),
        (("between", "1850", "1930"), True),
        (("after", "1850"), True),
        (("text", ""), True),
    ],
)
def test_only_a_birth_surely_old_goes_before_a_conflict(family, birth, living):
    family.person("Ada", Birth=birth, Baptism="1850", Residence="2045")
    verdict = family.verdicts()["Ada"]
    assert (verdict.living, verdict.conflict) == (living, not living)
    assert verdict.rule == ("conflict" if living else "birth")


def test_an_old_event_is_not_enough_when_dates_disagree(family):
    family.person("Ada", Baptism="1850", Graduation="1975")
    assert family.rule("Ada") == (True, "conflict", None)


@pytest.mark.parametrize("other", ["1993", ("after", "1980")])
def test_two_births_that_disagree_leave_somebody_living(family, other):
    family.person("Ada", Birth="1893", Graduation="2015")
    assert family.is_dead_despite_a_conflict("Ada")
    family.event("Birth", other, person="Ada")
    assert family.verdicts()["Ada"].living


def test_the_birth_of_a_namesake_does_not_count_in_a_conflict(family):
    family.person("Ada", Graduation="1975")
    family.event("Birth", "1850", person="Ada", proof="candidat")
    assert family.verdicts()["Ada"].living
    family.person("Bo", Birth="1850")
    family.event("Birth", "1975", person="Bo", proof="candidat")
    assert family.is_dead_despite_a_conflict("Bo")


def test_a_recorded_death_goes_before_a_conflict(family):
    family.person("Ada", Birth="1850", Graduation="1975", Death=None)
    verdict = family.verdicts()["Ada"]
    assert (verdict.living, verdict.rule, verdict.conflict) == (False, "death", False)


def test_a_child_born_too_late_raises_a_doubt(family):
    family.person("Ada", Birth="1850")
    family.person("Child", Birth="1978")
    family.couple(None, "Ada", "Child")
    assert family.is_dead_despite_a_conflict("Ada")
    assert family.rule("Child") == (True, "conflict", None)


def test_relatives_that_disagree_raise_a_doubt(family):
    family.person("Parent", Birth="1800")
    family.person("Ada")
    family.person("Child", Birth="1945")
    family.couple(None, "Parent", "Ada")
    family.couple(None, "Ada", "Child")
    assert family.rule("Ada") == (True, "conflict", None)


@pytest.mark.parametrize(
    ("role", "child", "doubt"),
    [
        ("mother", "1860", False),
        ("mother", "1861", True),  # over 60, even born on 31 December
        ("father", "1865", False),
        ("father", "1880", False),
        ("father", "1881", True),
    ],
)
def test_a_parent_too_old_for_a_child_is_a_doubt(family, role, child, doubt):
    family.person("Parent", Birth="1800")
    family.person("Child", Birth=child)
    family.couple(
        *(("Parent", None) if role == "father" else (None, "Parent")), "Child"
    )
    dates = {"Parent": "1800-12-31", "Child": f"{child}-12-31"}
    for key, born_by in dates.items():
        assert family.rule(key) == (False, "birth", born_by)
        assert family.is_dead_despite_a_conflict(key) is doubt


def test_the_age_of_an_adoptive_mother_is_no_doubt(family):
    family.person("Mother", Birth="1800")
    family.person("Child", Birth="1875")
    family.couple(None, "Mother", "Child", mother_relation="Adopted")
    assert family.rule("Mother") == (False, "birth", "1800-12-31")


def test_a_child_born_before_a_parent_is_a_doubt(family):
    family.person("Mother", Birth="1950")
    family.person("Child", Birth="1875")  # 1975, badly copied
    family.couple(None, "Mother", "Child")
    assert family.is_dead_despite_a_conflict("Child")
    assert family.rule("Mother") == (True, "conflict", None)


def test_a_parent_under_12_is_a_doubt_even_when_both_have_births(family):
    family.person("Mother", Birth="1900")
    family.person("Child", Birth="1905")
    family.couple(None, "Mother", "Child")
    assert family.is_dead_despite_a_conflict("Child")


def test_two_versions_of_a_parent_kill_nobody(family):
    family.person("Child", Birth="1923")
    family.person("Bob")
    family.person("Dan")
    family.couple("Bob", None, "Child", father_proof="prouve")
    family.couple("Dan", None, "Child", father_proof="recit")
    assert family.rule("Bob") == (True, "unknown", None)
    assert family.rule("Dan") == (True, "unknown", None)
    # Neither makes an undated child dead through the unproved other version.
    family.person("Eve")
    family.person("Old", Birth="1800")
    family.person("Unknown")
    family.couple("Unknown", None, "Eve", father_proof="prouve")
    family.couple("Old", None, "Eve", father_proof="sans_source")
    assert family.rule("Eve") == (True, "unknown", None)


def test_a_leap_day_moves_to_a_real_day(family):
    family.person("Mother")
    family.person("Child", Birth="1912-02-29")
    family.couple(None, "Mother", "Child")
    assert family.rule("Mother") == (False, "relative", "1900-03-01")


@pytest.mark.parametrize(("wife", "doubt"), [("1861", False), ("1862", True)])
def test_partners_born_too_far_apart_are_a_doubt(family, wife, doubt):
    family.person("Husband", Birth="1801")
    family.person("Wife", Birth=wife)
    family.couple("Husband", "Wife")
    assert family.is_dead_despite_a_conflict("Husband") is doubt


# Ada was born in 1993: her birth is badly copied, and something else says so.


def test_the_husband_of_a_mistyped_birth_saves_her_mother(family):
    family.person("Mother")
    family.person("Ada", Birth="1923")
    family.person("Husband", Birth="1991")
    family.couple(None, "Mother", "Ada")
    family.couple("Husband", "Ada")
    assert family.rule("Mother") == (True, "unknown", None)
    assert family.rule("Ada") == (True, "conflict", None)


def test_an_aunt_saves_the_mother_of_a_mistyped_birth(family):
    for key in ("Grandmother", "Mother"):
        family.person(key)
    family.person("Ada", Birth="1923")
    family.person("Aunt", Birth="1965")
    family.couple(None, "Grandmother", "Mother", "Aunt")
    family.couple(None, "Mother", "Ada")
    for key in ("Grandmother", "Mother", "Ada", "Aunt"):
        assert family.rule(key) == (True, "conflict", None)


@pytest.mark.parametrize("relative", ["husband", "brother"])
def test_a_relative_saves_the_mother_of_a_mistyped_birth(family, relative):
    family.person("Ada", Birth="1890")
    family.person("Mother")
    family.person("Relative", Birth="1985")
    if relative == "husband":
        family.couple("Relative", "Ada")
    else:
        family.couple(None, "Mother", "Ada", "Relative")
    assert family.is_dead_despite_a_conflict("Ada")
    assert family.verdicts()["Mother"].living


def test_links_that_are_impossible_without_any_date_raise_a_doubt(family):
    # The husband of his grandmother's grandmother's grandmother.
    for n in range(7):
        family.person(f"I{n}")
    for n in range(1, 7):
        family.couple(None, f"I{n - 1}", f"I{n}")
    family.couple("I6", "I0")
    family.event("Residence", "1900", person="I3")
    assert {verdict.rule for verdict in family.verdicts().values()} == {"conflict"}


def test_a_tree_that_would_hold_the_server_kills_by_births_only(family, monkeypatch):
    monkeypatch.setattr("geneacine.living.WORK", 50)
    family.person("Alone", Birth="1500")
    family.person("Baptized", Baptism="1500")
    for n in range(20):
        family.person(f"I{n}", **({"Birth": "1500"} if n % 2 else {}))
    for n in range(1, 20):
        family.couple(None, f"I{n - 1}", f"I{n}")
    dead = {key for key, one in family.verdicts().items() if not one.living}
    assert dead == {"Alone", *(f"I{n}" for n in range(1, 20, 2))}


TRUE = {
    "Grandfather": 1931,
    "Grandmother": 1935,
    "Mother": 1962,
    "Uncle": 1970,
    "Father": 1958,
    "Ada": 1993,
    "Brother": 1996,
    "Husband": 1990,
    "Son": 2021,
}


@pytest.mark.parametrize("wrong", TRUE)
@pytest.mark.parametrize("years", [70, 100, 200])
def test_one_wrong_date_in_a_family_kills_nobody_else(family, wrong, years):
    for key, year in TRUE.items():
        family.person(key, Birth=str(year - years * (key == wrong)))
    for key in ("Uncle's wife", "Uncle's son", "Father's mother", "Son's father"):
        family.person(key)
    family.couple("Grandfather", "Grandmother", "Mother", "Uncle")
    family.couple("Uncle", "Uncle's wife", "Uncle's son")
    family.couple(None, "Father's mother", "Father")
    family.couple("Father", "Mother", "Ada", "Brother")
    family.couple("Husband", "Ada", "Son")
    dead = {key for key, one in family.verdicts().items() if not one.living}
    assert dead == ({wrong} if TRUE[wrong] - years < 1916 else set())
    assert all(family.is_dead_despite_a_conflict(key) for key in dead)


def test_nobody_who_lives_is_ever_called_dead(family):
    """Invented families whose true dates are known here, and few of them recorded."""
    chance = random.Random(12)  # noqa: S311
    born, alive = {}, set()

    def happen(chances):
        return chance.random() < chances

    def birth(first, last):
        key = f"I{len(born)}"
        born[key] = day = chance.randint(first, last)
        end = day + chance.randint(0, 109 * 365)
        if end > TODAY.toordinal():
            alive.add(key)
        family.person(key)
        if happen(0.2):
            family.event("Birth", vague(day), person=key)
        if happen(0.15):
            family.event("Residence", vague(chance.randint(day, end)), person=key)
        if key not in alive and happen(0.2):
            family.event("Death", person=key)
        return key

    def vague(day):
        day = min(day, TODAY.toordinal())
        date = Day.fromordinal(day)
        first, last = (
            Day.fromordinal(day - chance.randint(0, 3000)),
            Day.fromordinal(day + chance.randint(0, 3000)),
        )
        return chance.choice(
            [
                date.isoformat(),
                f"{date.year}",
                ("between", first.isoformat(), last.isoformat()),
                ("before", last.isoformat()),
                ("after", first.isoformat()),
            ]
        )

    def grow(one, generation):
        """The families of somebody, and those of their children."""
        for _ in range(chance.choice([0, 1, 1, 2])):
            other = birth(born[one] - 59 * 365, born[one] + 59 * 365)
            first = max(born[one], born[other]) + 13 * 365
            father, mother = (one, other) if happen(0.5) else (other, one)
            last = min(born[father] + 79 * 365, born[mother] + 59 * 365)
            last = min(last, TODAY.toordinal())
            children = [
                birth(first, last) for _ in range(chance.randint(0, 4)) if first < last
            ]
            couple = family.couple(
                *(father if happen(0.8) else None, mother if happen(0.8) else None),
                *children,
            )
            for child in children:
                if happen(0.1):
                    # A namesake of the father, then a story about another one.
                    family.couple(
                        *(chance.choice(list(born)), None, child),
                        father_proof="candidat",
                    )
                if happen(0.05) and _has_father(family, couple):
                    stranger = birth(*2 * [Day(1800, 1, 1).toordinal()])
                    family.couple(stranger, mother, child, father_proof="recit")
                if generation < 5:
                    grow(child, generation + 1)

    for _ in range(80):
        grow(birth(Day(1750, 1, 1).toordinal(), Day(1960, 1, 1).toordinal()), 1)
    verdicts = family.verdicts()
    assert [key for key in alive if not verdicts[key].living] == []
    # And it is not by calling everybody living.
    rules = Counter(verdict.rule for verdict in verdicts.values())
    presumed = sum(not one.living and one.rule != "death" for one in verdicts.values())
    assert len(alive) > 300 and presumed > 300 and rules["relative"] > 300
    # True dates never contradict each other.
    assert rules["conflict"] == 0


def _has_father(family, couple):
    query = "SELECT father FROM family WHERE id = ?"
    return family.tree.execute(query, (couple,)).fetchone()[0] is not None


def test_a_mistyped_residence_beside_a_young_partner_is_living(family):
    family.person("Husband", Residence="1875")
    family.person("Wife", Birth="1940")
    family.couple("Husband", "Wife")
    assert family.verdicts()["Husband"].living


def test_a_date_far_in_the_future_is_living(family):
    family.person("Ada", Birth="9990")
    family.person("Child")
    family.couple(None, "Ada", "Child")
    assert family.verdicts()["Child"].living


# Saying why, and the whole demo


def test_it_says_why(family):
    family.person("I1", Birth="1840")
    family.person("I2")
    family.person("I3", Death=None)
    family.person("I4")
    family.couple(None, "I1", "I2")
    verdicts = family.verdicts()
    assert verdicts["I2"].why == (
        "Présumé décédé : naissance au plus tard le 1900-12-31 (I1 > E1),"
        " il y a plus de 110 ans."
    )
    assert verdicts["I3"].why == "Décès ou inhumation enregistré (E2)."
    assert "aucune date" in verdicts["I4"].why


def test_the_invented_family(tmp_path):
    import_gramps(tmp_path, FAMILY)
    with closing(open_tree(tmp_path)) as tree:
        verdicts = presume(tree, TODAY)
    assert len(verdicts) == 291
    assert {key: v.rule for key, v in verdicts.items() if v.living} == {
        # Number 1, the parents, and three of the grandparents
        **dict.fromkeys(("I0000", "I0001", "I0002", "I0003", "I0004"), "birth"),
        "I0006": "birth",
        "I0280": "birth",  # the brother
        "I0281": "event",  # the adopted sister, by her adoption
        "I0282": "event",  # the first wife, by her divorce
        "I0283": "relative",  # the half-brother, by his father
        # Two orphans, somebody known by nothing, and the namesake
        **dict.fromkeys(("I0284", "I0285", "I0286", "I0288"), "unknown"),
        # The second wife of the miller and their son
        **dict.fromkeys(("I0289", "I0290"), "relative"),
    }


def test_a_large_tree_takes_well_under_a_second(family):
    for n in range(3000):
        family.person(f"I{n}", **({"Birth": "1700"} if n % 7 == 0 else {}))
    for n in range(1, 1000):
        family.couple(f"I{2 * n}", f"I{2 * n + 1}", f"I{n}")
    start = process_time()
    assert len(family.verdicts()) == 3000
    assert process_time() - start < 1
