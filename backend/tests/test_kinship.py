"""Somebody known: found by a path and never by a name, kept out of the tree, and told
only as long as the tree still leads there."""

# ruff: noqa: F811
import json
from contextlib import closing

import pytest
from test_fun_facts import Line, see
from test_going_back import records
from test_news import write
from test_research import add, state
from test_stories import read as as_text
from test_working import COPY, RECORD, night, row  # noqa: F401

from geneacine import kinship
from geneacine.proposal import Bad
from geneacine.research import withdraw_hidden
from geneacine.tree import open_tree
from geneacine.working import work

ANCESTOR = "I0017"  # Barnabé Valombre, at the end of what is sure
ROSALBA, ADELE = "Rosalba Montferrand", "Adèle Valombre"
PAINTER = "Peintre, 1921 – 1999"
PAGE = "https://demo.invalid/peintres.html"
TO_KNOWN = "Rosalba Montferrand, peintre, 1921 – 1999, fille d’Adèle Valombre"
TO_TREE = "Adèle Valombre, fille de Barnabé Valombre, né à Valbrume vers 1873"


def lead(piece=1, proof="probable", **more):
    """From the tree to a painter, by a daughter that the tree does not have."""
    link = {"preuve": proof, "actes": ["notice"]}
    named = {"sexe": "F", "actes": ["notice"]}
    return {
        "connu": {"personne": "rosalba", "pour": PAINTER},
        "personnes": {
            "barnabe": {"numero": ANCESTOR, "nom_attendu": "Barnabé Valombre"},
            "adele": named | {"prenoms": "Adèle", "nom": "Valombre"},
            "rosalba": named | {"prenoms": "Rosalba", "nom": "Montferrand"},
        },
        "actes": {
            "notice": {
                "source": {"titre": "Dictionnaire des peintres du Limousin"},
                "page": "Montferrand",
                "extrait": f"{TO_KNOWN}. {TO_TREE}",
                "piece": piece,
            }
        },
        "filiations": [
            link | {"enfant": "rosalba", "parent": "adele", "comme": "mere"},
            link | {"enfant": "adele", "parent": "barnabe", "comme": "pere"},
        ],
    } | more


def judged(**changed):
    said = {
        "filiations[0]": {"passage": TO_KNOWN},
        "filiations[1]": {"passage": TO_TREE},
        "faits[0]": {"passage": TO_KNOWN},
    }
    default = {"avis": "confirme", "pieces": [1], "raison": "", "publie": False}
    return {
        "avis": [
            default | one | changed.get(key, {}) | {"numero": key}
            for key, one in said.items()
        ]
    }


@pytest.fixture
def search(night, queue, site, data, plan):
    """What a search of the user hands in, read again; gives the line."""
    text = f"<h1>Dictionnaire</h1><p>{TO_KNOWN}.</p><p>{TO_TREE}.</p>"
    (site / "peintres.html").write_text(text)

    def run(said=None, opinions=None, address=PAGE, copy=COPY):
        line = add(queue, "Une personne connue ?", ANCESTOR)
        calls = [["piece", {"adresse": address}]]
        calls.append(["proposer", {"parente": said or lead()}])
        judge = {"answer": opinions or judged()}
        plan(calls=calls, judge=judge, copy={"answer": copy})
        work(data)
        return line

    return run


def kin(client):
    """The fact, with the names in the place of the pieces and of the numbers."""
    said = see(client)
    people = [one["id"] for one in said["people"]]
    found = [one for one in said["facts"] if one["path"]]
    for one in found:
        one["title"] = as_text(one["title"])
        one["said"] = [as_text(part) for part in one["said"]]
        one["person"] = people[one["person"]]
        one["people"] = [people[at] for at in one["people"]]
        one["way"] = [
            step["name"] if step["person"] is None else people[step["person"]]
            for step in one["path"]["steps"]
        ]
    return found, said["kin"]


# From the search to the bubble


def test_a_path_in_a_published_genealogy_is_a_lead_out_of_the_tree(
    queue, data, home, base, search
):
    before = records(data)
    assert kin(queue) == ([], {"searched": 0, "lost": 0})
    line = search()
    assert "Parenté gardée comme piste, hors de l’arbre" in row(base, line)["report"]
    (one,), told = kin(queue)
    assert told["lost"] == 0
    assert one["title"] == f"Parenté au 6e degré avec {ROSALBA}"
    assert one["way"] == ["I0000", "I0001", "I0003", "I0008", ANCESTOR, ADELE, ROSALBA]
    assert [step["as"] for step in one["path"]["steps"]] == [
        None,
        *["parent"] * 4,
        *["enfant"] * 2,
    ]
    # The whole path is lit, and it is tied to the last one of the fan.
    assert (one["person"], one["people"]) == (ANCESTOR, one["way"][:4])
    assert one["said"][0].endswith(
        "ont un ancêtre en commun, Barnabé Valombre : 4 générations d’un côté, 2 de"
        " l’autre."
    )
    assert "D’après une généalogie publiée." in one["said"][1]
    assert one["path"]["published"] and one["proof"] == "probable"
    assert one["path"]["known"]["for"] == PAINTER
    source = one["path"]["steps"][-1]["source"]
    assert source["address"] == PAGE and source["passage"] == TO_KNOWN
    # What they lived opens, and it is among the five bubbles.
    kinds = [fact["id"].split("~")[0] for fact in see(queue)["facts"]]
    assert kinds[0] == "vecu" and "parente" in kinds[:3]
    # Nothing of it is in the tree, that did not change.
    assert records(data) == before
    # The reader was not given what the searcher wrote to convince.
    asked = json.loads((home / "codex.log").read_text().splitlines()[-1])["asked"]
    assert "personne connue" in asked and "« publie »" in asked
    assert "preuve" not in json.loads(asked[asked.index("{\n") :])["a_juger"][0]


def test_only_records_make_it_proved(queue, search):
    text = COPY | {"texte": f"{TO_KNOWN}\n{TO_TREE}"}
    said = lead(proof="prouve")
    said["actes"]["notice"]["pas_le_meme_que"] = ["C0230"]
    search(said, address=RECORD, copy=text)
    ((one,), _) = kin(queue)
    proofs = [step["proof"] for step in one["path"]["steps"]]
    assert proofs[-2:] == ["prouve", "prouve"] and not one["path"]["published"]
    # The tree itself is only probable on the way.
    assert one["proof"] == "probable"


def test_the_image_of_a_book_is_no_record(queue, search):
    text = COPY | {"texte": f"{TO_KNOWN}\n{TO_TREE}"}
    said = lead(proof="prouve")
    said["actes"]["notice"]["pas_le_meme_que"] = ["C0230"]
    opinions = judged(**{"filiations[0]": {"publie": True}})
    search(said, opinions, address=RECORD, copy=text)
    ((one,), _) = kin(queue)
    assert one["path"]["published"]
    assert one["path"]["steps"][-1]["proof"] == "probable"


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"filiations[1]": {"avis": "insuffisant"}}, "maillon 1 sur 2"),
        ({"filiations[0]": {"avis": "contredit"}}, "maillon 2 sur 2"),
        # The right name, and nothing says that it is this one.
        ({"faits[0]": {"avis": "insuffisant"}}, "pour cette personne"),
        ({"filiations[1]": {"passage": "Barnabé Valombre, son père"}}, "maillon 1"),
    ],
)
def test_one_link_that_is_not_confirmed_and_nothing_is_kept(
    queue, base, search, changed, why
):
    line = search(opinions=judged(**changed))
    found = row(base, line)
    assert found["state"] == "finie"
    assert "Parenté non gardée" in found["report"] and why in found["report"]
    assert base.execute("SELECT count(*) FROM kinship").fetchone()[0] == 0
    assert kin(queue)[0] == []


def test_a_link_that_the_tree_loses_takes_the_bubble_away(queue, data, search):
    search()
    ((one,), _) = kin(queue)

    def lose(tree):
        tree.execute("UPDATE child SET mother_proof = 'recit' WHERE person = 'I0003'")

    write(data, lose)
    assert kin(queue) == ([], {"searched": 0, "lost": 1})

    def find(tree):
        tree.execute("UPDATE child SET mother_proof = 'prouve' WHERE person = 'I0003'")

    write(data, find)
    ((again,), told) = kin(queue)
    assert again["id"] == one["id"] and told["lost"] == 0


def test_it_can_be_kept_or_hidden(queue, search):
    search()
    ((one,), _) = kin(queue)
    query = {"id": one["id"], "state": "cachee"}
    assert queue.put("/api/fun-facts", params=query).status_code == 204
    assert kin(queue)[0][0]["state"] == "cachee"
    query["id"] = f"parente~{ANCESTOR}~999"
    assert queue.put("/api/fun-facts", params=query).status_code == 404


def test_somebody_confidential_on_the_path_stops_it(queue, data, base):
    """Marked while it waits to be read again."""
    line = add(queue, "Une personne connue ?", None)
    proposal = {"lot": {}, "a_demander": None, "a_chercher": []}
    proposal["parente"] = kinship.read_lead(lead())
    base.execute(
        "UPDATE research SET state = 'a_relire', session = 's', proposal = ?"
        " WHERE id = ?",
        (json.dumps(proposal), line),
    )

    def mark(tree):
        tree.execute("UPDATE person SET private = 1 WHERE id = ?", (ANCESTOR,))

    write(data, mark)
    with closing(open_tree(data)) as tree:
        withdraw_hidden(tree)
    assert state(base, line) == "de_cote"


# What a search can hand in


def without(said, *names):
    return {name: value for name, value in said.items() if name not in names}


def test_a_path_is_checked_before_it_is_kept():
    said = kinship.read_lead(lead())
    start, path = kinship.find_path(said["lot"], said["connu"])
    assert start == ANCESTOR
    assert [(one.name, one.up) for one in path] == [
        ("adele", False),
        ("rosalba", False),
    ]
    for wrong in (
        [],
        without(lead(), "connu"),
        lead(faits=[]),
        lead(connu={"personne": "inconnue", "pour": PAINTER}),
        lead(connu={"personne": "rosalba", "pour": "x" * 500}),
        lead(connu={"personne": "rosalba"}),
    ):
        with pytest.raises(Bad):
            kinship.read_lead(wrong)


def test_a_path_has_no_hole_and_no_detour():
    link = {"preuve": "probable", "actes": ["notice"], "comme": "pere"}

    def wrong(links, more=None):
        said = lead()
        said["personnes"] |= more or {}
        said["filiations"] = [
            link | {"enfant": child, "parent": parent} for child, parent in links
        ]
        read = kinship.read_lead(said)
        with pytest.raises(Bad):
            kinship.find_path(read["lot"], read["connu"])

    other = {"paul": {"prenoms": "Paul", "sexe": "M", "actes": ["notice"]}}
    known = {"paul": {"numero": "I0003", "nom_attendu": "Firmin Valombre"}}
    # Nobody is tied, a hole, somebody beside it, and two of the tree.
    wrong([])
    wrong([("rosalba", "adele")])
    wrong([("rosalba", "adele"), ("adele", "barnabe")], other)
    wrong([("rosalba", "adele"), ("adele", "barnabe"), ("adele", "paul")], known)
    # Those who have a child together are no kin.
    wrong([("adele", "rosalba"), ("adele", "barnabe")])
    said = lead()
    said["filiations"][0]["preuve"] = "candidat"
    read = kinship.read_lead(said)
    with pytest.raises(Bad):
        kinship.find_path(read["lot"], read["connu"])


@pytest.mark.parametrize(
    ("change", "where"),
    [
        (
            lambda said: said["personnes"]["barnabe"].update(nom_attendu="Paul Durand"),
            "parente.personnes.barnabe.nom_attendu",
        ),
        (lambda said: said["filiations"][0].update(actes=["autre"]), "parente."),
        (lambda said: said["personnes"]["adele"].update(age=3), "parente.personnes"),
    ],
)
def test_what_is_wrong_in_it_is_said_to_the_search(
    queue, base, home, search, change, where
):
    said = lead()
    change(said)
    line = search(said)
    assert row(base, line)["proposal"] is None
    answers = json.loads((home / "claude.log").read_text())["answers"]
    (refused, *_) = json.loads(answers[-1]["content"][0]["text"])["refuse"]
    assert refused["ou"].startswith(where)


# From the tree to them


@pytest.fixture
def line(family):
    return Line(family)


def told(line, monkeypatch, start, *ways, role="father"):
    """What is told of somebody known at the end of these ways out of the tree."""
    source = {"title": "", "page": "", "address": "", "passage": ""}
    steps = [
        {"name": f"O{at}", "up": up, "role": role, "proof": "prouve", "source": source}
        for at, up in enumerate(ways)
    ]
    known = {"name": f"O{len(ways) - 1}", "for": "Poète", "proof": "prouve"}
    said = {"from": start, "steps": steps, "known": known, "published": False}
    monkeypatch.setattr(kinship, "read_leads", lambda: {"1": said})
    return [one for one in line.read() if one["path"]]


def test_somebody_known_can_be_an_ancestor_or_a_cousin(line, monkeypatch):
    line.climb(3)
    (one,) = told(line, monkeypatch, "A3", True, True)
    assert (one["title"], one["person"]) == ("Descend de O1", "A3")
    assert one["said"][0].endswith("5 générations plus haut.")
    # The ancestor that they share is not in the tree.
    (one,) = told(line, monkeypatch, "A3", True, False)
    assert one["title"] == "Parenté au 5e degré avec O1"
    assert "en commun, O0 : 4 générations d’un côté, 1 de l’autre" in one["said"][0]
    assert one["proof"] == "prouve"


def test_a_brother_of_the_tree_leads_to_the_ancestor_that_they_share(line, monkeypatch):
    line.climb(3)
    line.person("B")
    line.link("B", "A3")
    (one,) = told(line, monkeypatch, "B", False)
    assert (one["title"], one["person"]) == ("Parenté au 5e degré avec O0", "A3")
    # His other ancestors are not those of Ada.
    assert told(line, monkeypatch, "B", True) == []


def test_what_does_not_lead_to_the_centre_is_not_told(line, monkeypatch):
    line.climb(3)
    line.person("Child")
    line.link("Child", mother="Ada")
    line.person("Alone")
    # Her own descendants, somebody of nobody, and somebody who is gone.
    for start in ("Ada", "Child", "Alone", "I404"):
        assert told(line, monkeypatch, start, False) == []
    # The tree now has a father there: the same, or another one.
    assert told(line, monkeypatch, "A2", True) == []
    (one,) = told(line, monkeypatch, "A2", True, role="mother")
    assert one["title"] == "Descend de O0"
