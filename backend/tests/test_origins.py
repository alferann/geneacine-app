import json
import shutil
from collections import defaultdict
from contextlib import closing
from time import process_time

import pytest

from geneacine import origins
from geneacine.origins import read_origins, read_person_origins
from geneacine.places import locate
from geneacine.tree import open_to_read, open_tree

LIMOUSIN = "Valbrume, Haute-Vienne, Limousin, France"
BRETAGNE = "Valmer, Morbihan, Bretagne, France"
MUNSTER = "Ballymorrin, County Clare, Munster, Irlande"
NORDLAND = "Isfjelden, Nordland, Norvège"


@pytest.fixture
def tree(family):
    """`family`, with people who are born somewhere."""

    def born(key, label=None, date="1850", proof="prouve", kind="Birth"):
        if not family.tree.execute(
            "SELECT 1 FROM person WHERE id = ?", (key,)
        ).fetchone():
            family.person(key)
        family.event(kind, date, person=key, proof=proof)
        if label is not None:
            place = f"P{family.count}"
            region, country = locate(label, set())
            family._add("place", id=place, label=label, region=region, country=country)
            family.tree.execute(
                "UPDATE event SET place = ? WHERE id = ?", (place, f"E{family.count}")
            )

    family.born = born
    return family


def link(tree, child, father=None, mother=None, proof="prouve", **more):
    proofs = {"father_proof": proof, "mother_proof": proof}
    tree.couple(father, mother, child, **proofs | more)


def shares(tree, key="Ada"):
    found = read_person_origins(tree.tree, key)
    told = {one["name"]: (one["share"], one["solid"]) for one in found["shares"]}
    whole = found["unknown"]["share"] + sum(share for share, _ in told.values())
    assert whole == pytest.approx(1)
    return told, found["unknown"]["share"]


def why(tree, key="Ada"):
    """What is said of each line that stops in the unknown."""
    found = read_person_origins(tree.tree, key)
    return {
        found["people"][one["person"]]["id"]: (one["why"], one["dead"])
        for one in found["unknown"]["ends"]
    }


def test_a_parent_weighs_a_half_whatever_is_known_behind(tree):
    tree.born("Ada", LIMOUSIN)
    tree.born("Bob", LIMOUSIN)
    tree.born("Cleo", MUNSTER)
    link(tree, "Ada", "Bob", "Cleo")
    # Seven ancestors on one side, none on the other.
    for key, label in (("Dan", BRETAGNE), ("Eve", NORDLAND)):
        tree.born(key, label)
    link(tree, "Bob", "Dan", "Eve")
    for key in ("Fay", "Gus", "Hal", "Ida"):
        tree.born(key, BRETAGNE)
    link(tree, "Dan", "Gus", "Fay")
    link(tree, "Eve", "Hal", "Ida")
    told, unknown = shares(tree)
    # Nobody comes from the Limousin, where the last two were born.
    assert told == {"Bretagne": (0.5, 0.5), "Munster": (0.5, 0.5)}
    assert unknown == 0


def test_a_child_born_far_away_keeps_the_origin_of_the_parents(tree):
    tree.born("Ada", LIMOUSIN, "1920-05-01")
    for key in ("Bob", "Cleo"):
        tree.born(key, NORDLAND)
    link(tree, "Ada", "Bob", "Cleo")
    found = read_person_origins(tree.tree, "Ada")
    assert [one["name"] for one in found["shares"]] == ["Nordland"]
    assert found["moved"]
    assert found["born"]["name"] == "Limousin"
    assert (found["born"]["place"], found["born"]["date"]) == (LIMOUSIN, "1er mai 1920")
    assert not read_person_origins(tree.tree, "Bob")["moved"]


def test_a_move_is_only_told_when_it_is_sure(tree):
    tree.born("Ada", "Valbrume, France")
    tree.born("Bob", LIMOUSIN)
    link(tree, "Ada", "Bob")
    assert not read_person_origins(tree.tree, "Ada")["moved"]


@pytest.mark.parametrize(
    ("proof", "label", "expected"),
    [
        ("prouve", None, ("place", True)),
        ("prouve", "Valbrume", ("unlocated", True)),
        ("candidat", LIMOUSIN, ("lead", True)),
        (None, None, ("nothing", True)),
    ],
)
def test_a_line_that_stops_without_a_place_of_birth_says_why(
    tree, proof, label, expected
):
    """A death says where they died, not where they come from."""
    tree.person("Ada")
    tree.born("Bob", MUNSTER, kind="Death")
    if proof:
        tree.born("Bob", label, proof=proof)
    tree.born("Cleo", MUNSTER)
    link(tree, "Ada", "Bob", "Cleo")
    assert shares(tree) == ({"Munster": (0.5, 0.5)}, 0.5)
    assert why(tree) == {"Bob": expected}
    # A lead is never told as if it were known.
    (end,) = read_person_origins(tree.tree, "Ada")["unknown"]["ends"]
    assert (end["place"], end["birth"]) == (
        ("", None) if proof in ("candidat", None) else (label or "", proof)
    )


def test_a_witness_and_a_wedding_say_nothing_of_the_origin(tree):
    tree.person("Ada")
    tree.event("Birth", "1850", role="Witness", person="Ada")
    tree.born("Ada", LIMOUSIN, kind="Marriage")
    assert shares(tree) == ({}, 1)
    assert why(tree) == {"Ada": ("nothing", False)}


def test_a_baptism_is_worth_a_birth_and_the_best_proved_wins(tree):
    tree.born("Ada", NORDLAND, proof="recit")
    tree.born("Ada", MUNSTER, kind="Baptism")
    assert shares(tree) == ({"Munster": (1, 1)}, 0)
    # An act that contradicts another one: the origin is not sure any more.
    tree.born("Ada", LIMOUSIN)
    assert shares(tree) == ({"Limousin": (1, 0)}, 0)


def test_the_half_of_an_unknown_parent(tree):
    tree.born("Ada", BRETAGNE)
    tree.born("Cleo", "Côtes-du-Nord, France")
    link(tree, "Ada", mother="Cleo")
    # The mother did not move: the father is likely from there, and it is only that.
    assert shares(tree) == ({"Bretagne": (1, 0.5)}, 0)
    (share,) = read_person_origins(tree.tree, "Ada")["shares"]
    assert [(one["role"], one["share"]) for one in share["ends"]] == [
        ("father", 0.5),
        (None, 0.5),
    ]
    # She did: nobody knows.
    tree.born("Bea", LIMOUSIN)
    link(tree, "Bea", mother="Cleo")
    assert shares(tree, "Bea") == ({"Bretagne": (0.5, 0.5)}, 0.5)
    assert why(tree, "Bea") == {"Bea": ("parent", False)}


def test_two_births_in_a_country_without_a_region_prove_no_stay(tree):
    for key in ("Ada", "Cleo"):
        tree.born(key, "Valbrume, France")
    link(tree, "Ada", mother="Cleo")
    assert shares(tree) == ({"France": (0.5, 0.5)}, 0.5)


def test_an_ancestor_by_two_paths_counts_twice(tree):
    for key in ("Ada", "Bob", "Cleo"):
        tree.person(key)
    for key, label in (("Dan", MUNSTER), ("Eve", BRETAGNE), ("Fay", NORDLAND)):
        tree.born(key, label)
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan", "Eve")
    link(tree, "Cleo", "Dan", "Fay")
    told, _ = shares(tree)
    assert told == {
        "Munster": (0.5, 0.5),
        "Bretagne": (0.25, 0.25),
        "Nordland": (0.25, 0.25),
    }
    found = read_person_origins(tree.tree, "Ada")
    (end,) = found["shares"][0]["ends"]
    assert (end["paths"], end["share"]) == (2, 0.5)


def test_the_path_to_an_ancestor_can_be_followed(tree):
    for key in ("Ada", "Bob"):
        tree.person(key)
    tree.born("Dan", MUNSTER, "1850-03-02")
    link(tree, "Ada", "Bob", proof="connu")
    link(tree, "Bob", "Dan", proof="recit")
    found = read_person_origins(tree.tree, "Ada")
    people = found["people"]
    (end,) = found["shares"][0]["ends"]
    assert (end["place"], end["date"], end["birth"]) == (
        MUNSTER,
        "2 mars 1850",
        "prouve",
    )
    path, at = [], end["person"]
    while at is not None:
        path.append((people[at]["id"], people[at].get("proof")))
        at = people[at].get("child")
    assert path == [("Dan", "recit"), ("Bob", "connu"), ("Ada", None)]


@pytest.mark.parametrize(
    ("near", "far", "birth", "solid"),
    [
        ("prouve", "prouve", "prouve", 1),
        ("connu", "prouve", "prouve", 1),
        ("probable", "prouve", "prouve", 0),
        ("prouve", "sans_source", "prouve", 0),
        ("prouve", "prouve", "probable", 0),
    ],
)
def test_a_share_is_solid_when_all_that_it_rests_on_is(tree, near, far, birth, solid):
    for key in ("Ada", "Bob", "Cleo"):
        tree.person(key)
    tree.born("Dan", MUNSTER, proof=birth)
    link(tree, "Ada", "Bob", "Cleo", proof=near)
    for key in ("Bob", "Cleo"):
        link(tree, key, "Dan", "Dan", proof=far)
    assert shares(tree) == ({"Munster": (1, solid)}, 0)


def test_only_the_doubtful_path_is_fragile(tree):
    for key in ("Ada", "Bob", "Cleo"):
        tree.person(key)
    tree.born("Dan", MUNSTER)
    link(tree, "Ada", "Bob", "Cleo", mother_proof="recit")
    for key in ("Bob", "Cleo"):
        link(tree, key, "Dan", "Dan")
    assert shares(tree) == ({"Munster": (1, 0.5)}, 0)
    # The path that is shown is the one that holds.
    found = read_person_origins(tree.tree, "Ada")
    assert [one["id"] for one in found["people"]] == ["Ada", "Bob", "Dan"]


def test_a_candidate_is_not_an_ancestor(tree):
    tree.born("Ada", LIMOUSIN)
    tree.born("Bob", MUNSTER)
    link(tree, "Ada", "Bob", proof="candidat")
    assert shares(tree) == ({"Limousin": (1, 1)}, 0)


def test_an_adoption_is_followed_when_no_parent_by_birth_is_known(tree):
    tree.person("Ada")
    tree.born("Bob", MUNSTER)
    tree.born("Cleo", MUNSTER)
    adopted = {"father_relation": "Adopted", "mother_relation": "Adopted"}
    link(tree, "Ada", "Bob", "Cleo", **adopted)
    assert shares(tree) == ({"Munster": (1, 1)}, 0)
    found = read_person_origins(tree.tree, "Ada")
    assert found["adopted"] and found["people"][1]["adopted"]
    for key in ("Dan", "Eve"):
        tree.born(key, BRETAGNE)
    link(tree, "Ada", "Dan", "Eve")
    assert shares(tree) == ({"Bretagne": (1, 1)}, 0)
    assert not read_person_origins(tree.tree, "Ada")["adopted"]


def test_a_mixed_place_shows_what_it_may_be_and_shares_nothing(tree):
    label = "Dorfalm, Bolzano, Trentin-Haut-Adige, Italie"
    tree.born("Ada", label, "1930")
    (share,) = read_person_origins(tree.tree, "Ada")["shares"]
    assert (share["name"], share["share"]) == ("Haut-Adige", 1)
    assert share["possible"] == ["tyrolienne", "italienne", "ladine"]
    assert share["ends"][0]["sources"]
    # The time decides.
    tree.born("Bea", label, "1880")
    (share,) = read_person_origins(tree.tree, "Bea")["shares"]
    assert share["possible"] == []
    assert share["ends"][0]["cultures"] == ("tyrolienne",)


def test_what_dominates_for_the_fan(tree):
    for key in ("Ada", "Bob"):
        tree.person(key)
    for key, label in (("Cleo", MUNSTER), ("Dan", MUNSTER), ("Eve", BRETAGNE)):
        tree.born(key, label)
    tree.person("Fay")
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan", "Eve")
    link(tree, "Cleo", mother="Fay", proof="recit")
    found = read_origins(tree.tree, "Ada")
    told = {
        one["id"]: (
            one["area"] is not None and found["areas"][one["area"]]["name"],
            one["share"],
            one["unknown"],
        )
        for one in found["people"]
    }
    # A half is not more than a half; and nobody knows anything of Fay.
    assert told == {
        "Ada": (False, 0, 0.5),
        "Bob": (False, 0, 0),
        "Cleo": (False, 0, 1),
        "Dan": ("Munster", 1, 0),
        "Eve": ("Bretagne", 1, 0),
        "Fay": (False, 0, 1),
    }


def test_where_each_was_born_is_said_beside_what_they_inherit(tree):
    tree.born("Ada", LIMOUSIN)
    tree.born("Bob", MUNSTER)
    tree.born("Cleo", BRETAGNE, proof="candidat")
    tree.born("Dan", MUNSTER)
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan")
    found = read_origins(tree.tree, "Ada")
    names = [one["name"] for one in found["areas"]]
    # Each area once, whatever it says. A lead is not a birth.
    assert sorted(names) == ["Limousin", "Munster"]
    born = {one["id"]: one["born"] for one in found["people"]}
    assert {key: at is not None and names[at] for key, at in born.items()} == {
        "Ada": "Limousin",
        "Bob": "Munster",
        "Cleo": False,
        "Dan": "Munster",
    }


def test_the_fan_and_the_panel_say_the_same_of_the_invented_family(client, data, ready):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    before = (data / "arbre.sqlite").read_bytes()
    fan = client.get("/api/origins")
    assert fan.headers["cache-control"] == "no-store"
    found = fan.json()
    assert len(found["people"]) > 200
    for one in found["people"][:40]:
        said = client.get("/api/origins/person", params={"id": one["id"]}).json()
        whole = sum(share["share"] for share in said["shares"])
        assert whole + said["unknown"]["share"] == pytest.approx(1)
        assert said["unknown"]["share"] == pytest.approx(one["unknown"])
        for share in (*said["shares"], said["unknown"]):
            assert share["share"] == pytest.approx(
                sum(end["share"] for end in share["ends"])
            )
        best = max(said["shares"], key=lambda share: share["share"], default=None)
        if one["area"] is None:
            assert best is None or best["share"] <= 0.5
        else:
            assert best["name"] == found["areas"][one["area"]]["name"]
            assert (best["share"], best["solid"]) == pytest.approx(
                (one["share"], one["solid"])
            )
    # The French father of the father, then three grandparents who came from abroad.
    first = found["people"][0]["id"]
    said = client.get("/api/origins/person", params={"id": first}).json()
    quarters = {one["name"]: one["share"] for one in said["shares"]}
    assert quarters["Limousin"] == quarters["Munster"] == quarters["Alentejo"] == 0.25
    # Reading writes nothing.
    assert (data / "arbre.sqlite").read_bytes() == before


def test_the_shares_are_those_counted_by_hand_one_path_at_a_time(ready):
    """Each line followed on its own, from the raw tree, without the code."""
    rows = "SELECT child.person, {0} FROM child JOIN family ON family.id = child.family"
    with closing(open_to_read(ready)) as tree:
        parents: dict = {}
        for role in ("father", "mother"):
            where = f" WHERE {role} IS NOT NULL AND {role}_proof <> 'candidat'"
            adopted = f" AND {role}_relation = 'Birth'"
            for child, one in tree.execute(rows.format(role) + where + adopted):
                assert role not in parents.setdefault(child, {})
                parents[child][role] = one
        # The births after the baptisms: they replace them.
        born = dict(
            tree.execute(
                "SELECT person, label FROM participant JOIN event ON event.id = event"
                " JOIN place ON place.id = place WHERE event.type IN"
                " ('Birth', 'Baptism') AND role = 'Primary' AND proof <> 'candidat'"
                " ORDER BY event.type = 'Birth'"
            )
        )
        regions = ("Limousin", "Munster", "Vestland", "Nordland", "Alentejo")

        def region(key):
            return next((one for one in regions if one in born.get(key, "")), None)

        def lines(key, share):
            known = parents.get(key, {})
            if not known:
                yield region(key), share
            for parent in known.values():
                yield from lines(parent, share / 2)
            if len(known) == 1:
                (other,) = known.values()
                stayed = region(key) == region(other)
                yield region(key) if stayed else None, share / 2

        for generations in range(3):
            keys = ["I0000"]
            for _ in range(generations):
                keys = [one for key in keys for one in parents[key].values()]
            for key in keys:
                counted = defaultdict(float)
                for area, share in lines(key, 1.0):
                    counted[area] += share
                unknown = counted.pop(None, 0)
                found = read_person_origins(tree, key)
                told = {one["name"]: one["share"] for one in found["shares"]}
                assert told == pytest.approx(dict(counted))
                assert found["unknown"]["share"] == pytest.approx(unknown)


def test_who_is_at_the_centre_changes_nothing(tree):
    """The same people, seen from their child or on their own."""
    for key, label in (("Dan", MUNSTER), ("Eve", MUNSTER), ("Fay", BRETAGNE)):
        tree.born(key, label)
    for key in ("Ada", "Bob", "Cleo"):
        tree.person(key)
    link(tree, "Ada", "Bob", "Cleo")
    link(tree, "Bob", "Dan", "Eve")
    link(tree, "Cleo", "Dan", "Fay", proof="recit")

    def seen(centre):
        found = read_origins(tree.tree, centre)
        names = [one["name"] for one in found["areas"]]
        return {
            one["id"]: (
                None if one["area"] is None else names[one["area"]],
                one["share"],
                one["solid"],
                one["unknown"],
            )
            for one in found["people"]
        }

    whole = seen("Ada")
    assert whole["Ada"] == ("Munster", 0.75, 0.5, 0)
    assert whole["Bob"] == ("Munster", 1, 1, 0)
    assert whole["Cleo"] == (None, 0, 0, 0)
    for centre in ("Bob", "Cleo", "Dan"):
        assert seen(centre).items() <= whole.items()


def test_an_adopter_beside_a_parent_by_birth_counts_for_nothing(tree):
    for key, label in (("Bob", BRETAGNE), ("Cleo", MUNSTER), ("Dan", BRETAGNE)):
        tree.born(key, label)
    tree.born("Ada", LIMOUSIN)
    adopted = {"father_relation": "Adopted", "mother_relation": "Adopted"}
    link(tree, "Ada", "Bob", "Dan", **adopted)
    link(tree, "Ada", mother="Cleo")
    assert shares(tree) == ({"Munster": (0.5, 0.5)}, 0.5)
    assert why(tree) == {"Ada": ("parent", False)}


def test_an_unknown_parent_is_not_guessed_across_a_change_of_time(tree):
    """The same village, that a treaty gave to another country in between."""
    label = "Dorvenau, Varmie-Mazurie, Pologne"
    tree.born("Cleo", label, "1920")
    for key, date in (("Ada", "1960"), ("Bea", "1940")):
        tree.born(key, label, date)
        link(tree, key, mother="Cleo")
    assert shares(tree) == ({"Prusse-Orientale": (0.5, 0.5)}, 0.5)
    assert shares(tree, "Bea") == ({"Prusse-Orientale": (1, 0.5)}, 0)
    # Nobody moved: only the time did.
    assert not read_person_origins(tree.tree, "Ada")["moved"]


def test_nobody_yet(client, data):
    """First use: no tree at all, then one that has nobody at its centre."""
    for _ in range(2):
        found = client.get("/api/origins")
        assert found.status_code == 200
        assert (found.json()["areas"], found.json()["people"]) == ([], [])
        with closing(open_tree(data)):
            pass
    assert client.get("/api/origins/person", params={"id": "Ada"}).status_code == 404


def test_somebody_of_whom_nothing_is_known(tree):
    tree.person("Ada")
    found = read_person_origins(tree.tree, "Ada")
    assert (found["born"], found["moved"], found["shares"]) == (None, False, [])
    assert found["unknown"]["share"] == 1
    assert why(tree) == {"Ada": ("nothing", False)}


def test_no_tree_and_an_unknown_person(client, data, family):
    unknown = client.get("/api/origins/person", params={"id": "I9999"})
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Cette personne n’est pas dans l’arbre."}
    assert client.get("/api/origins", params={"centre": "I9999"}).status_code == 404


def test_cousins_who_marry_at_each_generation_take_no_time(tree):
    """1,500 people, and more paths than anybody could count."""
    depth = 750
    for at in range(depth):
        for side in "ab":
            tree.born(f"{side}{at}", MUNSTER if side == "a" else BRETAGNE)
    for at in range(depth - 1):
        for side in "ab":
            link(tree, f"{side}{at}", f"a{at + 1}", f"b{at + 1}")
    started = process_time()
    found = read_person_origins(tree.tree, "a0")
    fan = read_origins(tree.tree, "a0")
    assert process_time() - started < 2
    assert {one["name"]: one["share"] for one in found["shares"]} == {
        "Munster": 0.5,
        "Bretagne": 0.5,
    }
    assert found["shares"][0]["ends"][0]["paths"] == 1_000_000
    assert len(fan["people"]) == 2 * depth - 1
    assert json.dumps(found)


def test_a_line_with_too_many_areas_keeps_the_heaviest(tree, monkeypatch):
    monkeypatch.setattr(origins, "MOST_AREAS", 2)
    tree.born("Bob", MUNSTER)
    for key, place in (("Eve", BRETAGNE), ("Fay", "Valmer, Nordland, Norvège")):
        tree.born(key, place)
    for key in ("Ada", "Cat", "Dan"):
        tree.person(key)
    link(tree, "Dan", "Eve", "Fay")
    link(tree, "Cat", "Dan", None)
    link(tree, "Ada", "Bob", "Cat")
    kept = dict(origins.Lines(tree.tree).add_up({*"Ada Bob Cat Dan Eve Fay".split()}))
    # Half of Cat is unknown, and stays so.
    assert kept["Ada"][None][0] == 0.25
    assert len(kept["Ada"]) == 3
    assert read_origins(tree.tree, "Ada")["people"][0]["unknown"] == 0.25


def test_a_very_long_text_is_cut(tree):
    long = "é" * 5000
    tree.born("Ada", f"{long}, {long}, Norvège")
    found = json.dumps(read_person_origins(tree.tree, "Ada"), ensure_ascii=False)
    assert len(found) < 12 * 600
