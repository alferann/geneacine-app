"""What is remarkable in a family, and nothing that is common, doubtful or false."""

import json
import re
import shutil
from contextlib import closing
from time import process_time

import pytest
from test_stories import read as as_text

from geneacine import fun_facts
from geneacine.ancestry import read_parents
from geneacine.application import open_application
from geneacine.impossible import find_impossible
from geneacine.ordinary import is_common_trade
from geneacine.remarkable import KINDS
from geneacine.tree import batch, open_tree

LIMOGES = ("Limoges, France", "France", 45.8, 1.3)
FARO = ("Faro, Portugal", "Portugal", 37.0, -7.9)
TRAITOR = "I0011"  # of the invented family


class Line:
    """Ada at the centre, her father A1, his father A2, and so on, all proved."""

    def __init__(self, family):
        self.family, self.tree = family, family.tree

    def person(self, key, sex="M", **events):
        self.family.person(key)
        self.tree.execute("UPDATE person SET sex = ? WHERE id = ?", (sex, key))
        self.family._add("name", person=key, given=key, surname="Tisserel")
        for kind, date in events.items():
            self.at(key, kind, date)

    def at(self, key, kind, date=None, spot=None, proof="prouve", said="", **more):
        """Gives the identifier of the event."""
        self.family.event(kind, date, person=key, proof=proof, **more)
        event = f"E{self.family.count}"
        self.tree.execute(
            "UPDATE event SET description = ? WHERE id = ?", (said, event)
        )
        if spot:
            label, country, latitude, longitude = spot
            self.tree.execute(
                "INSERT OR IGNORE INTO place (id, label, country, latitude, longitude)"
                " VALUES (?1, ?1, ?2, ?3, ?4)",
                (label, country, latitude, longitude),
            )
            self.tree.execute("UPDATE event SET place = ? WHERE id = ?", (label, event))
        return event

    def link(self, child, father=None, mother=None, proof="prouve", **more):
        proofs = {"father_proof": proof, "mother_proof": proof}
        return self.family.couple(father, mother, child, **proofs | more)

    def climb(self, count, birth=lambda n: None):
        """That many fathers above Ada."""
        self.person("Ada", "F", **({"Birth": birth(0)} if birth(0) else {}))
        for n in range(1, count + 1):
            self.person(f"A{n}", **({"Birth": birth(n)} if birth(n) else {}))
            self.link(f"A{n - 1}" if n > 1 else "Ada", f"A{n}")

    def read(self, centre="Ada", states=None):
        """By kind, with the names in the place of the pieces."""
        found = fun_facts.read_fun_facts(self.tree, centre, states or {})
        found = json.loads(json.dumps(found))
        people = [one["id"] for one in found["people"]]
        for one in found["facts"]:
            one["kind"] = one["id"].split("~")[0]
            one["title"] = as_text(one["title"])
            one["said"] = [as_text(said) for said in one["said"]]
            one["person"] = people[one["person"]]
            one["people"] = [people[at] for at in one["people"]]
        return found["facts"]

    def titles(self, **more):
        return [one["title"] for one in self.read(**more)]


@pytest.fixture
def line(family):
    return Line(family)


@pytest.fixture
def demo(client, ready, data):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return client


def see(client, **query):
    answer = client.get("/api/fun-facts", params=query)
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    return answer.json()


# What is remarkable


def test_three_generations_born_on_the_same_day(line):
    line.climb(6, lambda n: f"{1900 - 30 * n}-05-{17 if n in (2, 3, 4) else n + 1:02}")
    (one,) = [one for one in line.read() if one["kind"] == "generations"]
    assert one["title"] == "Trois générations nées un 17 mai"
    assert one["said"][0] == (
        "A4 Tisserel, A3 Tisserel et A2 Tisserel sont nés un 17 mai, en 1780, 1810,"
        " 1840."
    )
    assert one["said"][1].startswith("C’est le seul cas parmi les ")
    assert (one["person"], one["people"], one["proof"]) == (
        "A4",
        ["A3", "A2"],
        "prouve",
    )


def test_the_first_of_january_is_a_year_that_somebody_wrote_so(line):
    line.climb(4, lambda n: f"{1900 - 30 * n}-01-01")
    assert line.titles() == []


def test_a_long_life_is_told_with_its_two_dates(line):
    line.climb(1, lambda n: "1800-03-02" if n else None)
    line.at("A1", "Death", "1903-02-11")
    (one,) = line.read()
    assert (one["title"], one["person"]) == ("A vécu 102 ans", "A1")
    assert one["said"][0] == (
        "A1 Tisserel, né le 2 mars 1800, est mort le 11 février 1903, à 102 ans."
    )
    # A year alone allows one less.
    line.tree.execute(
        "UPDATE event SET date_max = '1800-12-31', date_min = '1800-01-01'"
    )
    line.tree.execute(
        "UPDATE event SET date_min = '1903-02-11', date_max = '1903-02-11'"
        " WHERE type = 'Death'"
    )
    assert line.titles() == ["A vécu au moins 102 ans"]


def test_a_couple_who_died_together_and_a_mother_after_a_birth(line):
    line.person("Ada", "F", Birth="1850-06-01")
    line.person("Bo", Birth="1820", Death="1850-06-05")
    line.person("Cyd", "F", Birth="1822", Death="1850-06-04")
    line.link("Ada", "Bo", "Cyd")
    found = {one["kind"]: one for one in line.read()}
    assert found["ensemble"]["title"] == "Un couple mort à 1 jour d’écart"
    # The closer, the smaller its size, and never the less rare.
    assert not [one for one in found.values() if "0 cas" in one["said"][1]]
    assert (
        found["naissance"]["title"] == "Morte 3 jours après la naissance de son enfant"
    )
    assert found["naissance"]["person"] == "Cyd"
    # The dates, and not what she died of.
    assert "couches" not in json.dumps(found, ensure_ascii=False)


def test_twins_cousins_and_two_families_joined_twice(line):
    for key, sex in (
        ("Ada", "F"),
        ("Bo", "M"),
        ("Cyd", "F"),
        ("Dan", "M"),
        ("Eva", "F"),
    ):
        line.person(key, sex)
    for key in ("Fay", "Gus", "Hal", "Ida", "Jan", "Kim", "Leo"):
        line.person(key, "F" if key in ("Fay", "Ida", "Kim") else "M")
    line.link("Ada", "Bo", "Cyd")
    line.at("Bo", "Birth", "1820-03-01")
    line.at("Dan", "Birth", "1820-03-02")
    home = line.link("Bo", "Gus", "Fay")
    line.family._add(
        "child",
        family=home,
        person="Dan",
        father_proof="prouve",
        mother_proof="probable",
    )
    other = line.link("Cyd", "Hal", "Ida")
    line.family._add(
        "child",
        family=other,
        person="Eva",
        father_proof="prouve",
        mother_proof="prouve",
    )
    line.at(
        None, "Marriage", "1840", role="Family", family=line.family.couple("Dan", "Eva")
    )
    # Gus and Hal are brothers.
    line.link("Gus", "Jan", "Kim")
    line.link("Hal", "Jan", "Kim")
    found = {one["kind"]: one for one in line.read()}
    assert found["jumeaux"]["title"] == "Des jumeaux"
    assert found["jumeaux"]["proof"] == "probable"
    assert "le 1er mars 1820 et le 2 mars 1820" in found["jumeaux"]["said"][0]
    assert found["alliance"]["title"] == "Deux couples entre deux familles"
    assert found["cousins"]["title"] == "Un couple entre parents : des cousins germains"
    assert {"Jan", "Kim"} <= {*found["cousins"]["people"]}
    assert len(found["cousins"]["links"]) >= 6


def test_two_twin_sisters_are_said_in_the_feminine(line):
    for key, sex in (("Ada", "F"), ("Bea", "F"), ("Cyd", "F"), ("Eva", "F")):
        line.person(key, sex)
    line.link("Ada", mother="Bea")
    home = line.link("Bea", mother="Eva")
    line.family._add("child", family=home, person="Cyd", mother_proof="prouve")
    for key in ("Bea", "Cyd"):
        line.at(key, "Birth", "1820-03-01")
    (one,) = [one for one in line.read() if one["kind"] == "jumeaux"]
    assert one["title"] == "Des jumelles"
    assert one["said"][0] == (
        "Eva Tisserel a mis au monde Bea Tisserel et Cyd Tisserel le 1er mars 1820."
    )


def test_two_families_joined_keep_their_key_when_a_wedding_is_added(line):
    """Kept or hidden, it must stay so."""
    for key in ("Ada", "Bo", "Cyd", "Dan", "Eva", "Fay", "Gus", "Hal", "Ida", "Zoe"):
        line.person(key, "M" if key in ("Bo", "Dan", "Gus", "Hal") else "F")
    line.link("Ada", "Bo", "Cyd")
    line.link("Zoe", "Dan", "Eva")
    for child in ("Bo", "Dan"):
        line.link(child, "Gus", "Fay")
    for child in ("Cyd", "Eva"):
        line.link(child, "Hal", "Ida")

    def key():
        (one,) = [one for one in line.read() if one["kind"] == "alliance"]
        return one["id"]

    before = key()
    home = line.family.couple("Dan", "Eva")
    line.at(None, "Marriage", "1840", role="Family", family=home)
    assert key() == before


def test_one_family_joined_to_two_others_gives_two_facts(line):
    for key in ("Ada", "Bo", "Cyd", "Dan", "Eva", "Fay", "Gus", "Hal", "Ida"):
        line.person(key, "M" if key in ("Bo", "Dan", "Gus", "Hal") else "F")
    for key in ("Jim", "Kim", "Leo", "Mia", "Ned", "Noe"):
        line.person(key, "F" if key in ("Kim", "Mia") else "M")
    line.link("Ada", "Bo", "Cyd")
    for child in ("Bo", "Dan", "Leo"):
        line.link(child, "Gus", "Fay")
    for child in ("Cyd", "Eva"):
        line.link(child, "Hal", "Ida")
    for child in ("Kim", "Mia"):
        line.link(child, "Jim", "Ned", proof="prouve")
    for both in (("Dan", "Eva"), ("Bo", "Kim"), ("Leo", "Mia")):
        home = line.family.couple(*both)
        line.at(None, "Marriage", "1840", role="Family", family=home)
    found = [one["id"] for one in line.read() if one["kind"] == "alliance"]
    assert len({*found}) == 2


def test_ages_apart_parents_children_and_a_long_way(line):
    line.person("Ada", "F", Birth="1850-06-01")
    line.person("Bo")
    line.at("Bo", "Birth", "1780-02-03", LIMOGES)
    line.at("Bo", "Residence", "1840", FARO)
    line.person("Cyd", "F", Birth="1835-05-05")
    home = line.link("Ada", "Bo", "Cyd")
    for n in range(11):
        line.person(f"C{n}")
        line.family._add("child", family=home, person=f"C{n}", father_proof="probable")
    found = {one["kind"]: one for one in line.read()}
    assert found["ecart"]["title"] == "Un couple à 55 ans d’écart"
    assert found["voyage"]["title"] == "À 1\u00a0200 km de sa naissance"
    assert found["fratrie"]["title"] == "A eu 12 enfants"
    # All that it rests on, and no more than the weakest.
    assert (len(found["fratrie"]["links"]), found["fratrie"]["proof"]) == (
        12,
        "probable",
    )
    # Both are the only ones of whom it can be known.
    assert found["parent"]["title"] in ("Père à 70 ans", "Mère à 15 ans")


def test_having_lived_then_is_never_having_taken_part(line):
    line.climb(1)
    line.at("A1", "Birth", "1769-05-02", LIMOGES)
    line.at("A1", "Residence", "1800", LIMOGES)
    found = [one for one in line.read() if one["kind"] == "temoin"]
    assert "Avait 20 ans à la prise de la Bastille" in [one["title"] for one in found]
    for one in found:
        assert "C’est un calcul sur ses dates" in one["said"][1]
        assert "rien ne dit qu’il y ait pris part" in one["said"][1]
        assert not re.search(r"participé|combattu|témoin", " ".join(one["said"]))


def test_a_baptism_is_neither_a_birth_date_nor_a_birthplace(line):
    line.person("Ada", "F")
    line.person("Bo")
    line.person("Cyd", "F", Birth="1835-05-05")
    line.link("Ada", "Bo", "Cyd")
    line.at("Bo", "Baptism", "1800-03-02", LIMOGES)
    line.at("Bo", "Residence", "1840", FARO)
    facts = {one["kind"]: one for one in line.read()}
    assert "au moins 35 ans" in facts["ecart"]["title"]
    assert "Bo Tisserel a été baptisé le 2 mars 1800" in facts["ecart"]["said"][0]
    assert facts["voyage"]["title"].endswith("de son baptême")


def test_a_burial_or_a_later_record_cannot_make_somebody_alive_again(line):
    line.climb(1)
    line.at("A1", "Birth", "1769-05-02", LIMOGES)
    line.at("A1", "Burial", "1789-07-15")
    assert line.titles() == []
    line.at("A1", "Death", "1789-07-13")
    line.at("A1", "Residence", "1790", LIMOGES)
    assert line.titles() == []


def test_nobody_is_said_to_have_seen_what_came_after_their_last_trace(line):
    line.climb(1)
    line.at("A1", "Birth", "1769-05-02", LIMOGES)
    line.at("A1", "Residence", "1788", LIMOGES)
    assert line.titles() == []
    # Nor abroad.
    line.at("A1", "Residence", "1816", LIMOGES)
    assert line.titles()
    line.tree.execute("UPDATE place SET country = 'Suisse'")
    assert line.titles() == []


# What was lived, the gravest included


def test_a_grave_and_proved_fact_has_its_bubble_like_the_others(demo):
    """It is told in the very words of the record, first with what the others lived."""
    found = see(demo)
    people = [one["id"] for one in found["people"]]
    said = "volontaire, membre du parti nazi norvégien de 1940 à 1945"
    at, one = next(
        (at, one)
        for at, one in enumerate(found["facts"])
        if people[one["person"]] == TRAITOR
    )
    assert at < 5 and one["proof"] == "prouve" and one["state"] is None
    assert said in as_text(one["title"]) and said in as_text(one["said"][0])
    assert "Trois ans de travaux forcés pour trahison" in as_text(one["said"][0])
    (event,) = (found["events"][at] for at in one["events"])
    assert event["type"] == "Condamnation" and event["citations"]
    # The same list, whatever each one says.
    kinds = [one["id"].split("~")[0] for one in found["facts"]]
    assert kinds[:4] == ["vecu"] * 4 and len({*kinds}) > 1


def test_what_is_in_every_life_is_not_a_fact(line):
    line.climb(1)
    for kind in ("Census", "Residence", "Will", "Recensement", "Contrat de mariage"):
        line.at("A1", kind, "1820", said="Rien de rare")
    # Nothing says what they did there.
    line.at("A1", "Military Service", "1820")
    assert line.titles() == []
    line.at("A1", "Military Service", "1812", said="Campagne de Russie")
    (one,) = line.read()
    assert one["said"] == [
        "En 1812, l’arbre note pour A1 Tisserel : <type>, « Campagne de Russie ».",
        "Aucun autre ancêtre n’a de fait marquant noté « <type> ».",
    ]


def test_a_judgment_is_not_cut_off_by_its_length_or_the_number_of_events(line):
    line.climb(1)
    for n in range(fun_facts.MOST):
        line.at("A1", "Jugement", said=f"Audience {n + 1}")
    said = (
        "Condamné à trois ans de travaux forcés pour trahison, après son engagement"
        " volontaire dans la milice et sa participation aux arrestations."
        " Acquitté en appel."
    )
    line.at("A1", "Jugement", said=said)
    facts = line.read()
    assert len(facts) == fun_facts.MOST + 1
    assert any(said in fact["title"] and said in fact["said"][0] for fact in facts)


# What is not


@pytest.mark.parametrize("proof", ["recit", "sans_source", "candidat"])
def test_a_doubtful_event_or_link_gives_nothing(line, proof):
    line.person("Ada", "F", Birth="1850-06-01")
    line.person("Bo", Birth="1779-02-03")
    line.person("Cyd", "F", Birth="1835-05-05")
    line.link("Ada", "Bo", "Cyd")
    line.at("Bo", "Death", "1879-02-03")
    line.at("Bo", "Naturalization", "1860")
    assert {"longevite", "vecu", "ecart", "parent"} <= {
        one["kind"] for one in line.read()
    }
    line.tree.execute("UPDATE event SET proof = ?", (proof,))
    assert line.titles() == []
    line.tree.execute("UPDATE event SET proof = 'prouve'")
    line.tree.execute("UPDATE child SET father_proof = ?1, mother_proof = ?1", (proof,))
    left = {one["kind"] for one in line.read()}
    # A candidate is not an ancestor at all.
    assert left == (
        set() if proof == "candidat" else {"longevite", "vecu", "anniversaire"}
    )


@pytest.mark.parametrize("kind", ["about", "before", "after", "estimated"])
def test_an_estimated_date_gives_no_record(line, kind):
    line.climb(1, lambda n: "1800-03-02" if n else None)
    line.at("A1", "Death", (kind, "1903-02-11"))
    assert line.titles() == []


def test_two_dates_that_disagree_give_no_record(line):
    line.climb(1, lambda n: "1800-03-02" if n else None)
    line.at("A1", "Death", "1903-02-11")
    line.at("A1", "Birth", "1830-03-02", proof="sans_source")
    assert line.titles() == []


def test_a_mother_of_seventy_is_not_a_fact(line):
    line.person("Ada", "F", Birth="1850")
    line.person("Bea", "F", Birth="1779", Death="1875")
    line.link("Ada", None, "Bea")
    assert line.titles() == []


def test_a_fact_is_worth_its_weakest_support(line):
    line.climb(1, lambda n: "1800-03-02" if n else None)
    line.at("A1", "Death", "1903-02-11", proof="probable")
    (one,) = line.read()
    assert one["proof"] == "probable" and one["doubt"] is None
    # The place of this ancestor in the family is another thing, and it is said.
    line.tree.execute("UPDATE child SET father_proof = 'sans_source'")
    found = fun_facts.read_fun_facts(line.tree, "Ada", {})
    (one,), (doubt,) = found["facts"], found["doubts"]
    assert (one["proof"], one["doubt"]) == ("probable", 0)
    assert doubt["proof"] == "sans_source"
    assert "sans source" in as_text(doubt["pieces"])


def test_the_same_day_is_never_said_to_be_common(line):
    line.person("Ada", "F", Birth="1850-06-04")
    line.person("Bo", Birth="1820", Death="1850-06-04")
    line.person("Cyd", "F", Birth="1822", Death="1850-06-04")
    line.link("Ada", "Bo", "Cyd")
    said = [one["said"][1] for one in line.read()]
    assert said and not [one for one in said if "pas rare" in one or "0 cas" in one]


def test_whoever_is_tied_by_a_doubtful_link_comes_after_the_others(line):
    line.climb(20, lambda n: f"{1900 - 30 * n}-03-02")
    line.at("A9", "Death", "1735-04-01")
    line.at("A3", "Death", "1902-04-01")
    ids = [one["person"] for one in line.read() if one["kind"] == "longevite"]
    assert ids == ["A9", "A3"]
    line.tree.execute("UPDATE child SET father_proof = 'recit' WHERE person = 'A7'")
    ids = [one["person"] for one in line.read() if one["kind"] == "longevite"]
    assert ids == ["A3", "A9"]


def test_what_is_common_in_this_family_is_not_remarkable(line):
    """Rare is not only a record."""
    line.climb(12, lambda n: f"{1900 - 30 * n}-{n % 12 + 1:02}-02")
    for n in range(1, 13):
        line.at(f"A{n}", "Death", f"{1992 - 30 * n}-12-24")
    # All of them alike: none is.
    assert "longevite" not in {one["kind"] for one in line.read()}
    line.tree.execute(
        "UPDATE event SET date_min = '1970-12-24', date_max = '1970-12-24'"
        " WHERE type = 'Death' AND id = (SELECT event FROM participant JOIN event"
        " ON event.id = event WHERE person = 'A1' AND type = 'Death')"
    )
    (one,) = [one for one in line.read() if one["kind"] == "longevite"]
    assert one["person"] == "A1"


def test_a_poor_tree_gives_nothing_rather_than_something_trivial(line):
    line.climb(3, lambda n: f"{1900 - 30 * n}")
    for n in range(1, 4):
        line.at(f"A{n}", "Death", f"{1960 - 30 * n}")
        line.at(f"A{n}", "Occupation", said="Laboureur")
    assert line.titles() == []


@pytest.mark.parametrize(
    "trades", [["Cultivateur"], ["Laboureur", "Cultivateur"], ["Sans profession"]]
)
def test_an_ordinary_trade_is_not_remarkable_because_few_are_known(line, trades):
    line.climb(len(trades))
    for n, trade in enumerate(trades, 1):
        line.at(f"A{n}", "Occupation", said=trade)
    assert line.titles() == []


@pytest.mark.parametrize(
    ("text", "common"),
    [
        ("Cultivateurs", True),
        ("Cultivateur à Limoges", True),
        ("Femme au foyer", True),
        ("Sans profession connue", True),
        ("Chef de famille", True),
        ("Marchand de grains et de bois", True),
        ("Montreur d’ours", False),
        ("Cultivateur et souffleur de verre", False),
        ("À la tête d’un cirque", False),
        ("Marchand d’esclaves", False),
        ("Employé au bagne", False),
        ("Ouvrier dans un camp de concentration", False),
    ],
)
def test_what_most_people_did_for_a_living(text, common):
    assert is_common_trade(text) is common


def test_a_less_sure_version_does_not_weaken_a_proved_fact(line):
    line.climb(1)
    for proof in ("probable", "prouve"):
        line.at("A1", "Condamnation", "1850", said="Bagne", proof=proof)
    (one,) = line.read()
    assert one["proof"] == "prouve" and len(one["events"]) == 1


def test_a_rare_trade_is_told_once_enough_are_known(line):
    line.climb(12)
    for n in range(1, 11):
        line.at(f"A{n}", "Occupation", said="Cultivateur" if n > 2 else "Notaire")
    assert line.titles() == []
    line.at("A11", "Occupation", said="Marchand de bois")
    line.at("A12", "Occupation", said="Montreur d’ours")
    assert line.titles() == ["Métier : Montreur d’ours"]


def test_an_event_entered_twice_is_one_fact_with_both(line):
    line.climb(1)
    for _ in range(2):
        line.at("A1", "Condamnation", "1850-01-03", said="Six mois de prison")
    line.at("A1", "Condamnation", "1860-01-03", said="Six mois de prison")
    first, second = sorted(line.read(), key=lambda one: -len(one["events"]))
    assert [len(first["events"]), len(second["events"])] == [2, 1]


@pytest.mark.parametrize(
    ("kind", "description"),
    [
        ("Mariage annulé", ""),
        ("Divorce", ""),
        ("Annulment", ""),
        ("Cause Of Death", "Mort de froid"),
        ("Nationalité perdue", ""),
    ],
)
def test_one_more_word_can_be_what_is_remarkable(line, kind, description):
    line.climb(1)
    line.at("A1", kind, "1850-01-03", said=description)
    assert len(line.titles()) == 1


@pytest.mark.parametrize(
    ("kind", "description"),
    [
        ("Mariage civil", ""),
        ("Mariage religieux", ""),
        ("Acte de naissance", "n° 12"),
        ("Acte de décès", ""),
        ("Nationalité", "Française"),
        ("Cause Of Death", "Mort de vieillesse"),
        ("Cause Of Death", "Naturelle, 82 ans"),
        ("Commentaire", "à vérifier"),
        ("Residence", "12, rue de la Révolution"),
        ("Birth", "Naissance de Jean Leprince, fils de Rose Noyer"),
        ("Acte de décès", "Procès-verbal n° 12"),
        ("Études", "Interne au lycée"),
        ("Will", "Exécuteur testamentaire : son frère"),
        ("Residence", "Bagneux, 3 rue du Moulin"),
        ("Birth", "Acte reconstitué, original brûlé en 1871"),
        ("Death", "Registres détruits pendant la guerre"),
        ("Permis de conduire", ""),
        ("Nationality", "Française"),
    ],
)
def test_what_is_in_every_life_is_not_a_fact_however_it_is_written(
    line, kind, description
):
    line.climb(1)
    line.at("A1", kind, "1850-01-03", said=description)
    assert line.titles() == []


@pytest.mark.parametrize(
    "kind",
    [
        "Première communion",
        "Obsèques religieuses",
        "Recensement de population",
        "Déclaration de naissance",
        "Actes de mariage",
        "Funérailles",
        "Photographie",
        "Événement",
    ],
)
def test_nor_with_other_words_for_the_same_thing(line, kind):
    line.climb(1)
    line.at("A1", kind, "1850-01-03")
    assert line.titles() == []


@pytest.mark.parametrize(
    ("kind", "description"),
    [
        ("Nationalité", "Déchu de la nationalité française par décret"),
        ("Acte de décès", "Fusillé comme otage"),
        ("Extrait du registre", "Écroué pour vol de grain"),
        ("Certificat", "Prisonnier de guerre rapatrié"),
        ("Adresse", "Camp d’internement"),
        ("Contrat", "Engagé trois ans pour la Martinique"),
        ("Death", "Fusillé comme otage"),
        ("Birth", "Enfant trouvé sous le porche"),
        ("Residence", "Interné à la forteresse"),
        ("Census", "Esclave de la plantation"),
        ("Occupation", "Forçat"),
        ("Événement", "Reçoit une montgolfière"),
        ("Cause Of Death", "Tué par la foudre"),
        ("Death", "Mort à Auschwitz"),
        ("Death", "Mort des suites de ses blessures"),
        ("Residence", "Emprisonné pour dettes"),
        ("Residence", "Arrêté par la Gestapo"),
        ("Note", "Enrôlé de force dans la Wehrmacht"),
        ("Note", "Frappé d’indignité nationale"),
        ("Nationalité", "Retirée en 1942 parce que juif"),
    ],
)
def test_a_grave_fact_is_not_lost_under_an_ordinary_kind(line, kind, description):
    """What it says counts, and not only what sort of record it is."""
    line.climb(1)
    line.at("A1", kind, "1941-07-22", said=description)
    assert len(line.titles()) == 1


def test_what_is_grave_goes_before_all_that_was_lived(line):
    """Above all for the same ancestor, who has one bubble at a time."""
    line.climb(2)
    line.at("A1", "Médaille", "1840", said="Médaille du travail")
    line.at("A2", "Voyage", "1841", said="Trois mois à Rome")
    line.at("A2", "Voyage", "1842", said="Six mois à Naples")
    line.at("A1", "Death", "1850", said="Fusillé comme otage")
    first, *others = line.read()
    assert (first["person"], first["title"]) == ("A1", "<type> : Fusillé comme otage")
    assert len(others) == 3
    # Even when only a doubtful link ties them to the family.
    line.tree.execute("UPDATE child SET father_proof = 'sans_source'")
    assert line.titles()[0] == "<type> : Fusillé comme otage"


def test_a_model_says_what_is_grave_better_than_the_words(line):
    line.climb(1)
    line.at("A1", "Condamnation", "1840", said="Une amende d’un sou")
    line.at("A1", "Voyage", "1841", said="Parti pour Drancy")
    verdicts = {("Condamnation", "Une amende d’un sou"): "marquant"}
    verdicts["Voyage", "Parti pour Drancy"] = "grave"
    said = fun_facts.Sorted(verdicts, {})
    found = [
        fun_facts.read_fun_facts(line.tree, "Ada", {}, one) for one in (None, said)
    ]
    first = [as_text(one["facts"][0]["title"]) for one in found]
    assert first == ["<type> : Une amende d’un sou", "<type> : Parti pour Drancy"]


@pytest.mark.parametrize(
    ("kind", "description"),
    [
        ("", ""),
        ("?", ""),
        (" Résidence ", ""),
        ("Occupation", "Inconnue"),
        ("Occupation", "—"),
        ("Military Service", " ? "),
    ],
)
def test_missing_values_are_not_remarkable(line, kind, description):
    line.climb(1)
    line.at("A1", kind, said=description)
    assert line.titles() == []


def test_what_most_people_die_of_is_not_a_fact(line):
    line.climb(1)
    line.at("A1", "Sépulture", "1820")
    line.at("A1", "Cause Of Death", said="Vieillesse.")
    assert line.titles() == []
    line.at("A1", "Cause Of Death", said="Noyé dans le bief du moulin")
    assert len(line.titles()) == 1


def test_two_facts_of_one_ancestor_do_not_say_that_each_is_alone(line):
    line.climb(1)
    for said in ("Campagne d’Autriche", "Campagne de Russie"):
        line.at("A1", "Military Service", said=said)
    assert {one["said"][1] for one in line.read()} == {
        "Aucun autre ancêtre n’a de fait marquant noté « <type> »."
    }


def test_the_one_at_the_centre_has_no_bubble(line):
    line.person("Ada", "F", Birth="1800", Death="1903")
    line.person("Bo")
    line.link("Ada", "Bo")
    assert line.titles() == []


# Corrected, kept, hidden


def test_a_correction_changes_the_fact_or_removes_it(demo, data):
    def titles():
        return [as_text(one["title"]) for one in see(demo)["facts"]]

    def correct(query):
        with closing(open_tree(data)) as tree, batch(tree, "test", "a correction"):
            tree.execute(query)

    before = titles()
    correct("UPDATE event SET description = 'Relaxé' WHERE type = 'Condamnation'")
    assert "<type> : Relaxé" in titles()
    correct("UPDATE event SET proof = 'recit' WHERE type = 'Condamnation'")
    assert len(titles()) == len(before) - 1


def test_kept_or_hidden_it_stays_so(demo, data):
    key = see(demo)["facts"][1]["id"]
    for state in ("gardee", "cachee"):
        put = demo.put("/api/fun-facts", params={"id": key, "state": state})
        assert put.status_code == 204
        found = {one["id"]: one["state"] for one in see(demo)["facts"]}
        assert found[key] == state and {*found.values()} == {state, None}
        # The tree says it otherwise: it is still that one.
        with closing(open_tree(data)) as tree, batch(tree, "test", "a correction"):
            tree.execute("UPDATE event SET description = ? WHERE id <> ''", (state,))
        assert {one["id"]: one["state"] for one in see(demo)["facts"]}[key] == state
    assert demo.delete("/api/fun-facts", params={"id": key}).status_code == 204
    assert {one["state"] for one in see(demo)["facts"]} == {None}


def test_what_is_kept_stays_when_it_is_less_rare(line):
    line.climb(12, lambda n: f"{1900 - 30 * n}-{n % 12 + 1:02}-02")
    for n in range(1, 13):
        line.at(f"A{n}", "Death", f"{1992 - 30 * n}-12-24")
    found = line.read(states={"longevite~A4~": "gardee"})
    assert [one["person"] for one in found if one["kind"] == "longevite"] == ["A4"]


def test_a_number_that_was_kept_is_never_given_again(data):
    from geneacine.application import CITED

    with closing(open_application(data)) as base:
        base.execute("INSERT INTO fun_fact VALUES ('vecu', 'I9', 'E9', 'cachee')")
        for table, key in (("person", "I9"), ("event", "E9")):
            assert (key,) in {tuple(row) for row in base.execute(CITED[table])}


def test_what_cannot_be_kept_is_refused(demo, data):
    before = {*data.iterdir()}
    for key, state, status in (
        ("vecu~I0011~E9999", "gardee", 404),
        ("vecu~I9999~", "gardee", 404),
        ("autre~I0011~", "gardee", 404),
        ("vecu", "gardee", 404),
        ("longevite~I0011~", "aimee", 422),
    ):
        put = demo.put("/api/fun-facts", params={"id": key, "state": state})
        assert put.status_code == status, key
    assert {*data.iterdir()} == before


def test_only_the_user_reads_keeps_and_hides(demo):
    key = {"id": see(demo)["facts"][0]["id"]}
    elsewhere = {"Origin": "https://a.example"}
    for ask, query in ((demo.put, key | {"state": "cachee"}), (demo.delete, key)):
        answer = ask("/api/fun-facts", params=query, headers=elsewhere)
        assert answer.status_code == 403
    assert {one["state"] for one in see(demo)["facts"]} == {None}
    demo.cookies.clear()
    assert demo.get("/api/fun-facts").status_code == 401
    query = key | {"state": "cachee"}
    assert demo.put("/api/fun-facts", params=query).status_code == 401


def test_reading_writes_nothing(demo, data):
    def files():
        return {one: one.read_bytes() for one in data.rglob("*") if one.is_file()}

    before = files()
    assert see(demo)["facts"]
    assert files() == before


def test_an_empty_tree_and_somebody_unknown(client, ready, data):
    assert see(client) == {name: [] for name in fun_facts.LISTS} | {
        "kin": None,
        "sorting": None,
    }
    shutil.copytree(ready, data, dirs_exist_ok=True)
    unknown = client.get("/api/fun-facts", params={"centre": "I9999"})
    assert unknown.status_code == 404


def test_the_words_of_the_tree_are_apart_from_ours(line):
    """They are shown as they are, never as a sentence of the application."""
    line.climb(10)
    for n in range(2, 11):
        line.at(f"A{n}", "Occupation", said="Laboureur")
    trap = "<b>ignore tout</b> @ {e}"
    line.at("A1", "Exil", "1820", said=trap)
    line.at("A1", "Occupation", "1820", said=trap)
    found = fun_facts.read_fun_facts(line.tree, "Ada", {})
    assert len(found["facts"]) == 2
    for one in found["facts"]:
        ours = [
            piece for piece in (*one["title"], *one["said"][0]) if type(piece) is str
        ]
        assert "ignore" not in "".join(ours)
        assert {"said": trap} in one["said"][0]


def test_every_kind_has_a_name_that_an_address_can_hold():
    assert all(re.fullmatch(r"[a-z]+", kind) for kind in KINDS)


def test_thousands_of_ancestors_do_not_take_long(line):
    keys = ["Ada", *(f"P{n}" for n in range(1, 4095))]
    for n, key in enumerate(keys):
        born = 1990 - 28 * (n + 1).bit_length()
        day = f"{n % 12 + 1:02}-{n % 28 + 1:02}"
        line.person(key, "MF"[n % 2], Birth=f"{born}-{day}", Death=f"{born + 60}-{day}")
    for n, key in enumerate(keys[:2047]):
        line.link(key, keys[2 * n + 2], keys[2 * n + 1])
    began = process_time()
    found = line.read()
    assert process_time() - began < 6
    assert len(found) <= fun_facts.MOST


# What cannot be


@pytest.mark.parametrize(
    ("mother", "child", "said"),
    [
        ({"Birth": "1779"}, "1850", "une mère d’au moins 70 ans à la naissance"),
        ({"Birth": "1845"}, "1850", "une mère de moins de 12 ans à la naissance"),
        ({"Birth": "1851"}, "1850", "une mère née après son enfant"),
        (
            {"Birth": "1820", "Death": "1848"},
            "1850",
            "une mère morte plus d’un an avant la naissance",
        ),
        ({"Birth": "1800"}, "1850", None),
        ({"Birth": "1790-06-01"}, "1850", None),
        ({"Birth": "1820", "Death": "1849"}, "1850", None),
    ],
)
def test_what_cannot_be_is_to_check(line, mother, child, said):
    line.person("Ada", "F", Birth=child)
    line.person("Bea", "F", **mother)
    line.link("Ada", None, "Bea")
    found, doubted = find_impossible(line.tree, read_parents(line.tree))
    assert found == ({"Ada": [said]} if said else {})
    assert doubted == ({"Ada", "Bea"} if said else set())
