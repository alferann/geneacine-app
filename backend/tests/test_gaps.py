"""What is missing about each ancestor, and what was already tried."""

import json
import random
import shutil
from collections import defaultdict
from contextlib import closing
from time import process_time

import pytest
from add_research import CELESTIN, DONATIEN, TOME, add_queue, add_research
from test_news import NIGHT, write
from test_research import ZEPHYR, add, forget, put, son, start, stop_to_ask

from geneacine import gaps
from geneacine.ancestry import BIRTHS, DEATHS
from geneacine.news import add_searched, add_waiting
from geneacine.person import ONCE
from geneacine.reading import UNTOLD
from geneacine.tree import open_to_read, open_tree

WEAVER = "I0014"  # her father is only a lead
ENDS = ("birth", "death")
PROVED = {"prouve", "connu", "probable"}


@pytest.fixture
def demo(client, ready, data):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return client


def see(client, path="", **query):
    answer = client.get(f"/api/gaps{path}", params=query)
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    return answer.json()


def of(client, key):
    return see(client, "/person", id=key)


def read(family, centre="Ada"):
    """The lines of a tree that is still being written."""
    found = gaps.read_gaps(family.tree, gaps.Noted(), centre)
    return {one["id"]: one for one in json.loads(json.dumps(found))["people"]}


def missing(family, key="Ada"):
    """The gaps of somebody but their parents, whom most of these trees leave out."""
    found = gaps.read_person_gaps(family.tree, gaps.Noted(), key)["gaps"]
    left = {kind: [one for one in what if one in ENDS] for kind, what in found.items()}
    return {kind: what for kind, what in left.items() if what}


# What is missing


def expected(panel):
    """The same gaps, from all that the panel of somebody says of them."""
    found = defaultdict(list)
    for role in ("father", "mother"):
        links = [
            one["proof"]
            for one in panel["family"]["parents"]
            if one["role"] == role and one["relation"] in ("Birth", "Unknown")
        ]
        if not links:
            lead = any(one["as"] == role for one in panel["leads"]["people"])
            found["lead" if lead else "absent"].append(role)
        elif not PROVED & {*links}:
            found["unproved"].append(role)
    events = [
        one
        for one in panel["events"] + panel["undated"]
        if one["role"] in ("Primary", "Family")
    ]
    for end, kinds in zip(ENDS, (BIRTHS, DEATHS), strict=True):
        if end == "death" and panel["presumed"] and panel["presumed"]["living"]:
            continue
        those = [one for one in events if one["type"] in kinds]
        if not those:
            found["absent"].append(end)
            continue
        for name, kind in (("date", "undated"), ("place", "unplaced")):
            if not any(one[name] for one in those):
                found[kind].append(end)
    # Two births are two versions of one: when one of them is proved, he was born.
    proved = {one["type"] for one in events if one["proof"] in PROVED} & {*ONCE}
    return dict(found), sorted(
        one["id"]
        for one in events
        if one["proof"] not in PROVED and one["type"] not in proved
    )


def test_each_gap_of_the_invented_family_is_true_and_none_is_forgotten(demo):
    found = see(demo)
    lines = {one["id"]: one for one in found["people"]}
    everybody = demo.get("/api/ancestry").json()["people"]
    assert found["centre"] == everybody[0]["id"]
    assert found["ancestors"] == len(everybody) - 1 > 200
    kinds = set()
    for one in everybody:
        panel = demo.get("/api/person", params={"id": one["id"]}).json()
        wanted, facts = expected(panel)
        detail = of(demo, one["id"])
        assert detail["gaps"] == wanted, one
        assert sorted(fact["id"] for fact in detail["facts"]) == facts
        assert detail["counts"].get("facts", 0) == len(facts)
        if not wanted and not facts:
            assert one["id"] not in lines
            continue
        line = lines.pop(one["id"])
        assert line["gaps"] == wanted and line["counts"] == detail["counts"]
        assert line["living"] == detail["living"] and not line["noted"]
        kinds |= wanted.keys()
    assert not lines
    assert kinds == {"absent", "lead", "unproved"}


def test_a_parent_with_a_lead_is_not_said_to_be_unknown(demo):
    assert of(demo, WEAVER)["gaps"] == {"lead": ["father"], "unproved": ["mother"]}


def test_dates_that_cannot_be_are_to_check(family):
    """They are no remarkable fact: see test_fun_facts.py."""
    family.person("Ada", Birth="1850")
    family.person("Bea", Birth="1779")
    family.couple(None, "Bea", "Ada", mother_proof="prouve")
    said = ["une mère d’au moins 70 ans à la naissance"]
    assert read(family)["Ada"]["gaps"]["odd"] == said
    assert "odd" not in read(family)["Bea"]["gaps"]
    detail = gaps.read_person_gaps(family.tree, gaps.Noted(), "Ada")
    assert detail["gaps"]["odd"] == said


@pytest.mark.parametrize(
    ("events", "said"),
    [
        # Nothing says that they are dead.
        ([], {"absent": ["birth"]}),
        # A baptism is worth a birth, and a burial a death.
        ([("Baptism", "1650", "P"), ("Burial", "1702", "P")], {}),
        (
            [("Birth", "1650", None), ("Death", None, "P")],
            {"unplaced": ["birth"], "undated": ["death"]},
        ),
        # Each version of a birth can say what the other does not.
        ([("Birth", "1650", None), ("Baptism", None, "P"), ("Death", "1", "P")], {}),
        # The place of a census is not that of a birth.
        ([("Census", "1650", "P")], {"absent": ["birth", "death"]}),
    ],
)
def test_what_is_known_of_a_birth_and_of_a_death(family, events, said):
    family._add("place", id="P", label="Valbrume")
    family.person("Ada")
    for kind, date, place in events:
        family.event(kind, date, person="Ada")
        family.tree.execute(
            "UPDATE event SET place = ? WHERE id = ?", (place, f"E{family.count}")
        )
    assert missing(family) == said


def test_a_date_that_is_only_words_is_still_a_date(family):
    family.person("Ada", Birth="1650", Death="1702")
    text = json.dumps({"kind": "text", "text": "à la Saint-Jean"})
    query = "UPDATE event SET date = ?, date_min = NULL, date_max = NULL"
    family.tree.execute(query, (text,))
    assert missing(family) == {"unplaced": ["birth", "death"]}


def test_what_a_namesake_did_is_only_a_lead(family):
    family.person("Ada", Census="1700")
    for kind in ("Birth", "Death"):
        family.event(kind, "1650", proof="candidat", person="Ada")
    found = gaps.read_person_gaps(family.tree, gaps.Noted(), "Ada")
    assert missing(family) == {"lead": ["birth", "death"]}
    assert [one["type"] for one in found["facts"]] == ["Census"]


def test_whoever_may_be_alive_has_no_death_to_look_for(family):
    family.person("Ada", Birth="1990")
    family.person("Bob", Birth="1690")
    family.couple("Bob", None, "Ada")
    # Even when a namesake died.
    family.event("Death", "2010", proof="candidat", person="Ada")
    lines = read(family)
    assert lines["Ada"]["living"] and not lines["Bob"]["living"]
    assert missing(family) == {"unplaced": ["birth"]}
    assert lines["Bob"]["gaps"]["absent"] == ["father", "mother", "death"]


def test_the_best_proved_version_of_a_fact_speaks_for_it(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family.event("Birth", "1650", person="Ada", proof="recit")
    family.event("Birth", "1651", person="Ada", proof="sans_source")
    family.event("Death", "1702", person="Ada", proof="sans_source")
    family.event("Death", "1703", person="Ada", proof="prouve")
    # Two jobs are two facts, and a wedding is the fact of each of the two.
    family.event("Occupation", person="Ada", proof="probable")
    family.event("Occupation", person="Ada")
    couple = family.couple("Bob", "Ada")
    family.event("Marriage", "1680", role="Family", family=couple)
    wedding = f"E{family.count}"
    # Many trees give it to the couple, and again to each of the two.
    family._add("participant", event=wedding, person="Ada", role="Bride")
    family.event("Baptism", "1690", role="Godparent", person="Ada")

    def facts(key):
        return gaps.read_person_gaps(family.tree, gaps.Noted(), key)["facts"]

    found = facts("Ada")
    assert [(one["type"], one["date"], one["proof"]) for one in found] == [
        ("Birth", "1650", "recit"),
        ("Marriage", "1680", "sans_source"),
        ("Occupation", "", "sans_source"),
    ]
    assert [one["id"] for one in facts("Bob")] == [wedding]
    assert facts("Cleo") == []


def test_each_label_of_a_parent(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family.couple("Bob", "Cleo", "Ada", father_proof="connu", mother_proof="recit")
    assert read(family)["Ada"]["gaps"]["unproved"] == ["mother"]


# Where they are


def climb(people, at=0, generation=1, branch=0):
    """Every place of the fan, one path after the other, as layout.ts gives them."""
    yield people[at]["id"], generation, branch
    for second, role in enumerate(("father", "mother")):
        if role in people[at]:
            next_branch = {1: 2 * second, 2: branch + second}.get(generation, branch)
            above = people[at][role]["person"]
            yield from climb(people, above, generation + 1, next_branch)


def grow(family, sizes, seed):
    """Generations of these sizes, whose parents are taken among the next one: the
    smaller it is, the more ancestors are common. Nobody has any event."""
    chance = random.Random(seed)  # noqa: S311
    rings = [[f"I{g}-{n}" for n in range(size)] for g, size in enumerate(sizes)]
    for key in sum(rings, []):
        family.person(key)
    for at, ring in enumerate(rings[:-1]):
        for child in ring:
            # Sometimes from further away, so that one is there at two generations.
            above = rings[min(at + chance.choice((1, 1, 1, 2)), len(rings) - 1)]
            half = len(above) // 2
            father = chance.choice(above[:half]) if chance.random() < 0.9 else None
            mother = chance.choice(above[half:]) if chance.random() < 0.9 else None
            family.couple(father, mother, child)
    return rings[0][0]


@pytest.mark.parametrize("seed", range(8))
def test_a_common_ancestor_is_in_each_of_their_branches_and_there_once(family, seed):
    centre = grow(family, (1, 2, 4, 6, 6, 4, 4), seed)
    places = defaultdict(set)
    for key, generation, branch in climb(
        gaps.read_ancestry(family.tree, centre)["people"]
    ):
        places[key].add((generation, branch))
    found = gaps.read_gaps(family.tree, gaps.Noted(), centre)
    assert found["ancestors"] == len(places) - 1
    keys = [one["id"] for one in found["people"]]
    assert sorted(keys) == sorted(places)
    first, *others = found["people"]
    # The one at the centre is no ancestor, but their unknown father is told too.
    assert (first["id"], first["generation"], first["branches"]) == (centre, 1, [])
    for one in others:
        assert one["generation"] == min(places[one["id"]])[0]
        assert one["branches"] == sorted({branch for _, branch in places[one["id"]]})
    generations = [one["generation"] for one in found["people"]]
    assert generations == sorted(generations)
    assert any(len(one["branches"]) > 1 for one in others)


def test_the_list_follows_the_centre(demo):
    father = demo.get("/api/ancestry").json()["people"][1]["id"]
    whole, his = see(demo), see(demo, centre=father)
    assert his["centre"] == father and his["people"][0]["branches"] == []
    assert 0 < his["ancestors"] < whole["ancestors"]


def test_a_doubtful_link_is_climbed_and_a_lead_is_not(family):
    for key in ("Ada", "Bob", "Cleo", "Dan", "Eve"):
        family.person(key)
    family.couple("Bob", "Cleo", "Ada", mother_proof="candidat")
    family.couple("Dan", None, "Bob", father_proof="sans_source")
    family.couple("Eve", None, "Cleo")
    assert [*read(family)] == ["Ada", "Bob", "Dan"]


# What was tried


def test_what_two_searches_noted(demo, data, monkeypatch):
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
    add_research(data)
    add_queue(data)
    found = see(demo)
    lines = {one["id"]: one for one in found["people"]}
    for key, said in (
        (CELESTIN, {"searched": 1, "waiting": 1}),
        (TOME, {"searched": 1}),
        (DONATIEN, {"waiting": 1, "searches": 1}),
    ):
        counts = {**lines[key]["counts"]}
        # What it wrote in the tree is tried below.
        counts.pop("written", None)
        assert counts.pop("facts") and counts == said and lines[key]["noted"]
    noted = {
        one["id"]
        for one in found["people"]
        if one["noted"] and one["counts"].keys() - {"facts", "written"}
    }
    assert noted == {CELESTIN, TOME, DONATIEN}

    detail = of(demo, CELESTIN)
    (one,) = detail["tries"]
    assert (one["place"], one["sought"]) == (
        "Registres de Pontvermeil",
        "Décès de 1880 à 1890",
    )
    assert one["answered"] and one["at"]
    (task,) = detail["waiting"]
    assert task["kind"] == "acte" and task["address"].startswith("https://demo.invalid")
    (line,) = of(demo, DONATIEN)["searches"]
    assert line["question"] == "Les frères et sœurs de Donatien"
    assert line["state"] == "attend" and line["started"]

    nobody = found["nobody"]
    assert nobody["counts"] == {"searched": 1, "unanswered": 1, "searches": 3}
    assert {one["place"] for one in nobody["tries"]} == {
        "Tables de Sainte-Orline",
        "Archives de Vestland",
    }


def tried(said):
    return tuple(said["counts"].get(name, 0) for name in ("searched", "unanswered"))


def test_a_site_that_did_not_answer_is_not_a_search_without_a_result(queue, base):
    add_searched(base, NIGHT, "Mairie", "Naissance", DONATIEN, answered=False)
    said = of(queue, DONATIEN)
    assert tried(said) == (0, 1)
    assert said["noted"]
    # The same request, later: only the last one counts, whoever made it.
    add_searched(base, "recherche 20280101T0210", " mairie ", "naissance", DONATIEN)
    said = of(queue, DONATIEN)
    assert tried(said) == (1, 0)
    assert [one["answered"] for one in said["tries"]] == [1]
    # Neither another request on this site, nor the same one for somebody else.
    add_searched(base, NIGHT, "Mairie", "Décès", DONATIEN, answered=False)
    add_searched(base, NIGHT, "Mairie", "Naissance", TOME)
    said = of(queue, DONATIEN)
    assert tried(said) == (1, 1)
    assert of(queue, TOME)["counts"]["searched"] == 1
    # The words are not joined: one more in the place is one less in the request.
    add_searched(base, NIGHT, "Mairie Naissance", "", TOME)
    assert of(queue, TOME)["counts"]["searched"] == 2


def test_whom_a_try_is_about(queue, data, base):
    line = add(queue, person=DONATIEN)
    start(base, line)
    add_searched(base, NIGHT, "A", "sans nom")
    add_searched(base, NIGHT, "B", "un autre", TOME)
    add_waiting(base, NIGHT + UNTOLD, "question", "Qui le sait ?")
    add_searched(base, "recherche", "C", "personne")
    write(data, son)
    add_searched(base, NIGHT, "D", "quelqu'un", ZEPHYR)
    his = of(queue, DONATIEN)
    assert [one["place"] for one in his["tries"]] == ["A"]
    assert [one["said"] for one in his["waiting"]] == ["Qui le sait ?"]
    assert [one["place"] for one in of(queue, TOME)["tries"]] == ["B"]
    assert [one["place"] for one in see(queue)["nobody"]["tries"]] == ["C"]
    # Once somebody left the tree, what was tried for them stays, for nobody.
    write(data, forget)
    assert [one["place"] for one in see(queue)["nobody"]["tries"]] == ["D", "C"]


def test_a_search_on_a_link_is_the_child_s_and_keeps_its_earlier_report(queue, base):
    asked = {"question": "Est-il son père ?", "person": TOME, "other": DONATIEN}
    line = queue.post("/api/research", json=asked).json()["id"]
    start(base, line)
    base.execute(
        "UPDATE research SET state = 'finie', report = 'Rien au registre',"
        " ended_at = '2027-06-03T10:00:00+00:00' WHERE id = ?",
        (line,),
    )
    put(queue, "again", id=line)
    said = of(queue, TOME)
    (one,) = said["searches"]
    assert one["state"] == "a_faire" and said["noted"]
    assert one["report"] == "Avant, le 3 juin 2027 : Rien au registre"
    his = of(queue, DONATIEN)
    assert his["searches"] == [] and not his["noted"]


def test_somebody_that_a_search_wrote_about_is_not_without_a_trace(queue, data):
    """Even when it was about somebody else."""

    def prove(tree):
        tree.execute(
            "UPDATE event SET proof = 'prouve' WHERE id IN (SELECT event"
            " FROM participant WHERE person = ? AND role = 'Primary')",
            (TOME,),
        )

    assert not of(queue, TOME)["noted"]
    write(data, prove, "import")
    assert not of(queue, TOME)["noted"]
    write(data, lambda tree: tree.execute("UPDATE event SET proof = 'recit'"), "import")
    write(data, prove, NIGHT)
    said = of(queue, TOME)
    line = next(one for one in see(queue)["people"] if one["id"] == TOME)
    assert said["noted"] and line["noted"]
    assert said["counts"]["written"] == line["counts"]["written"] == 1
    write(
        data,
        lambda tree: tree.execute("UPDATE event SET proof = 'recit'"),
        "annulation",
    )
    # Somebody looked, all the same.
    said = of(queue, TOME)
    assert said["noted"] and said["counts"]["written"] == 1


def test_a_place_with_an_endless_name_is_not_read_for_each_birth(family):
    """SQLite carried it in every row: more than a gigabyte for this one."""
    family._add("place", id="P", label="x" * 2_000_000)
    for at in range(700):
        family.person(f"{at}", Birth="1650")
    family.tree.execute("UPDATE event SET place = 'P'")
    started = process_time()
    said = gaps.read_person_gaps(family.tree, gaps.Noted(), "1")
    assert process_time() - started < 1.5
    assert "unplaced" not in said["gaps"]


def test_two_who_left_the_tree_are_not_the_same_request(queue, data, base):
    write(data, son)
    for person in (ZEPHYR, None):
        add_searched(base, NIGHT, "Mairie", "Acte de naissance", person)
    write(data, forget)
    assert tried(see(queue)["nobody"]) == (2, 0)


def test_a_search_removed_before_its_turn_is_not_to_come(queue):
    line = add(queue, person=DONATIEN)
    assert queue.delete("/api/research", params={"id": line}).status_code == 204
    said = of(queue, DONATIEN)
    assert not said["noted"]
    assert said["counts"]["searches"] == said["counts"]["shelved"] == 1


def test_no_number_is_nobody(demo):
    assert demo.get("/api/gaps/person", params={"id": ""}).status_code == 404


def test_nothing_noted_is_told_apart_from_a_search_that_is_only_planned(queue, base):
    assert not of(queue, DONATIEN)["noted"]
    line = add(queue, person=DONATIEN)
    said = of(queue, DONATIEN)
    assert said["counts"]["searches"] == 1 and not said["noted"]
    task = stop_to_ask(base, line, "Lequel ?")
    said = of(queue, DONATIEN)
    assert said["noted"] and said["counts"]["waiting"] == 1
    # Once answered, nothing waits any more.
    put(queue, "reply", 200, {"text": "Le meunier"}, id=task)
    said = of(queue, DONATIEN)
    assert "waiting" not in said["counts"] and said["waiting"] == [] and said["noted"]


def test_lists_and_texts_are_cut_and_the_figures_are_whole(queue, base, monkeypatch):
    monkeypatch.setattr(gaps, "LINES", 3)
    trap = "<script>alert(1)</script>"
    for n in range(5):
        add_searched(base, NIGHT, f"{trap}{n}", "x" * 10_000, DONATIEN)
        add_searched(base, "recherche", f"Mairie {n}", "Naissance")
        task = f"{n}" + "x" * 10_000
        add_waiting(base, NIGHT, "acte", task, DONATIEN, "https://a.example/" + task)
        add(queue, f"Question {n}", DONATIEN)
    base.execute("UPDATE research SET report = ?", ("x" * 10_000,))
    said = of(queue, DONATIEN)
    assert said["counts"] == {
        "facts": 4,
        "searched": 5,
        "waiting": 5,
        "searches": 5,
    }
    assert len(said["facts"]) == 3
    # The last ones, and shown as they are.
    assert [one["place"] for one in said["tries"]] == [f"{trap}{n}" for n in (4, 3, 2)]
    assert [one["said"][0] for one in said["waiting"]] == ["4", "3", "2"]
    assert len(said["searches"]) == 3
    assert len(json.dumps(said)) < 15_000
    nobody = see(queue)["nobody"]
    assert len(nobody["tries"]) == 3 and nobody["counts"]["searched"] == 5


# The routes


def test_without_a_tree_or_a_centre_there_is_nothing(client, data):
    empty = see(client)
    assert empty["centre"] is None and empty["people"] == [] and not empty["ancestors"]
    assert empty["nobody"]["tries"] == [] and not empty["nobody"]["noted"]
    assert not (data / "arbre.sqlite").exists()
    open_tree(data).close()
    assert see(client) == empty


@pytest.mark.parametrize(("path", "name"), [("", "centre"), ("/person", "id")])
def test_somebody_unknown(demo, path, name):
    answer = demo.get(f"/api/gaps{path}", params={name: "I9999"})
    assert answer.status_code == 404
    assert answer.json() == {"detail": "Cette personne n’est pas dans l’arbre."}


def test_without_its_base_the_gaps_are_read_and_none_is_made(ready, tmp_path, data):
    data.mkdir()
    shutil.copy(ready / "arbre.sqlite", data)
    with closing(open_to_read(data)) as tree:
        assert len(gaps.read_gaps(tree, gaps.Noted())["people"]) > 200
        assert gaps.read_person_gaps(tree, gaps.Noted(), WEAVER)["gaps"]
    assert [one.name for one in data.iterdir()] == ["arbre.sqlite"]


def test_reading_writes_nothing(queue, data, base):
    add_searched(base, NIGHT, "Mairie", "Naissance", DONATIEN)
    before = [*base.iterdump()], (data / "arbre.sqlite").read_bytes()
    see(queue)
    of(queue, DONATIEN)
    assert ([*base.iterdump()], (data / "arbre.sqlite").read_bytes()) == before


def test_thousands_of_ancestors_take_little_time(family):
    """As many as in the large ancestry of the browser tests, and as uneven."""
    chance = random.Random(7)  # noqa: S311
    people, ring = 0, ["I"]
    family.person("I", Birth="1995")
    for generation in range(2, 21):
        above = []
        for child in ring:
            both = [
                f"{child}{letter}" if generation < 5 or chance.random() < 0.79 else None
                for letter in "fm"
            ]
            for key in filter(None, both):
                born = 1995 - 29 * (generation - 1)
                family.person(key, Birth=f"{born}", Death=f"{born + 60}")
            if any(both) and people < 7000:
                family.couple(*both, child)
                above += filter(None, both)
                people += sum(map(bool, both))
        ring = above
    assert people > 7000
    took = []
    for _ in range(3):
        begun = process_time()
        found = gaps.read_gaps(family.tree, gaps.Noted(), "I")
        took.append(process_time() - begun)
    assert found["ancestors"] == people and len(found["people"]) == people + 1
    # Half a second is what the user is promised; the machine may be busy.
    assert min(took) < 1
