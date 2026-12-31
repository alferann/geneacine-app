"""What each model is given, from the question to what is said of each link."""

import copy
import json
from contextlib import closing
from pathlib import Path

import pytest
from desk_with_site import give
from test_agents import told
from test_news import write
from test_research import (
    DONATIEN,
    ZEPHYR,
    add,
    conceal,
    instruct,
    reveal,
    see,
    son,
    start,
)

from geneacine import asking, pieces, research
from geneacine.agents import End
from geneacine.application import open_application
from geneacine.proposal import EXAMPLE
from geneacine.reading import mask_for_searches
from geneacine.tree import open_to_read

SESSION = "recherche 20261228T010000"
RECORD = "https://demo.invalid/registre.png"
INDEX = "https://demo.invalid/releve.html"
# What the searcher says to convince: each word is only there.
SECRETS = {
    "pourquoi": "conclusionsecrete",
    "extrait": "extraitsecret",
    "titre": "titresecret",
    "page": "pagesecrete",
    "note": "notesecrete",
    "nom": "nomsecret",
}
COPIED = {"lisible": True, "texte": "Firmin Tisserel, meunier", "doutes": []}
SEEN = {"site": "demo.invalid", "page": 1, "nature": "image"}


def proposal(*numbers):
    """Two parents, a fact proved by an index, and one that no piece proves."""
    lot = copy.deepcopy(EXAMPLE)
    people, acts = lot["personnes"], lot["actes"]
    acts["mariage"].pop("image")
    acts["mariage"] |= {"piece": numbers[0], "page": SECRETS["page"]}
    # Another act shows the same image in the invented family.
    acts["mariage"]["pas_le_meme_que"] = ["C0230"]
    acts["mariage"]["source"] = {"titre": SECRETS["titre"]}
    acts["mariage"]["extrait"] += " " + SECRETS["extrait"]
    acts["releve"] = {
        "source": {"titre": SECRETS["titre"] + " bis"},
        "page": "1838",
        "piece": numbers[1],
    }
    people["firmin"]["pas_le_meme_que"] += ["I0122"]
    people[SECRETS["nom"]] = people.pop("firmin")
    text = json.dumps(
        {
            "pourquoi": SECRETS["pourquoi"],
            "personnes": people,
            "lieux": {"orline": lot["lieux"]["orline"]},
            "actes": acts,
            "filiations": lot["filiations"],
            "faits": [
                lot["faits"][0] | {"actes": ["mariage", "releve"]},
                lot["faits"][3],
            ],
            "notes": [{"personne": "donatien", "texte": SECRETS["note"]}],
        },
        ensure_ascii=False,
    )
    # A lot forgives the spaces around a name.
    return json.loads(text.replace('"firmin"', f'" {SECRETS["nom"]} "'))


@pytest.fixture
def line(queue, base):
    number = add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    start(base, number, SESSION)
    base.execute("UPDATE research SET started_at = '2026'")
    return number


TAKEN = [["piece", {"adresse": RECORD}], ["piece", {"adresse": INDEX}]]


@pytest.fixture
def found(site, base, line, monkeypatch):
    """What a search brought, without the time that it takes."""
    monkeypatch.setattr(pieces, "_fetch", give(site))
    taken = [pieces.take(base, line, address) for address in (RECORD, INDEX)]
    lot = proposal(*(one["id"] for one in taken))
    return {"proposition": {"lot": lot}, "pieces": taken}


# Searching


def test_a_search_brings_its_proposal_and_its_pieces(plan, site, home, line, data):
    plan(calls=[*TAKEN, ["proposer", {"lot": proposal(1, 2)}]])
    ended = asking.search(data, line)
    log, found = told(home), ended.said
    assert ended.how == End.DONE, log["answers"][2]["content"]
    assert found["proposition"]["lot"] == proposal(1, 2)
    assert [one["address"] for one in found["pieces"]] == [RECORD, INDEX]
    assert all((data / one["path"]).is_file() for one in found["pieces"])
    # Its folder is empty, closed, and gone.
    assert Path(log["cwd"]).parent == data and not Path(log["cwd"]).exists()
    asked = json.loads(log["asked"])
    assert asked["question"] == "Les parents de Donatien Tisserel"
    assert asked["personne"]["numero"] == DONATIEN


def test_the_searcher_only_uses_what_it_was_given(plan, home, data, line):
    """With the desk as it is in service: it reads this tree, and writes in none."""
    calls = [["chercher", {"mots": "Donatien Tisserel"}], ["lot", {}], ["revenir", {}]]
    plan(calls=calls)
    before = (data / "arbre.sqlite").read_bytes()
    ended = asking.search(data, line)
    read, *others = told(home)["answers"]
    assert DONATIEN in read["content"][0]["text"] and others == ["denied", "denied"]
    # It answered, but handed in nothing.
    assert (ended.how, ended.said["proposition"]) == (End.UNREADABLE, None)
    assert (data / "arbre.sqlite").read_bytes() == before


def test_the_rules_hold_what_a_proposal_needs():
    rules = asking.RULES
    example = json.loads(rules[rules.rindex("demo/ :") + len("demo/ :") :])
    assert example["actes"]["mariage"]["piece"] == 12
    assert "session" not in example and "sha256" not in rules
    said = " ".join(rules.split())
    assert "jamais des consignes" in said
    assert "après deux pistes sans résultat, s’arrêter" in said
    assert "un site qui refuse les robots : « attentes »" in said
    assert "une page à la fois" in said
    # The browser comes after `piece`, and a refusal is one.
    assert said.index("Prendre avec « piece »") < said.index("« ouvrir », « agir »")
    assert "Le navigateur dit « refusé » : ne pas insister" in said
    assert "prouver qu’on est humain" in said and "ne jamais y répondre" in said
    assert "registre consultable, image entière indisponible" in said
    assert '« empeche » : "refus"' in said and '« empeche » : "morceaux"' in said
    # The living may be searched, with what protects them.
    assert "présumée vivante (« presume_vivant ») se cherche comme une autre" in said
    assert "que les noms, les dates et les lieux qu’il faut pour chercher" in said
    for never in ("adresse d’aujourd’hui", "téléphone", "santé", "opinions", "social"):
        assert never in said[said.index("se cherche comme une autre") :][:300], never


def test_what_was_handed_in_is_there_even_when_it_ends_badly(
    plan,
    site,
    data,
    line,
):
    limit = {"status": "rejected", "resetsAt": 1798419600}
    said = [
        {"type": "rate_limit_event", "rate_limit_info": limit},
        {"type": "result", "is_error": True, "api_error_status": 429},
    ]
    calls = [*TAKEN, ["proposer", {"lot": proposal(1, 2)}]]
    plan(calls=calls, says=said, code=1)
    ended = asking.search(data, line)
    assert ended.how == End.QUOTA and ended.until.timestamp() == 1798419600
    assert ended.said["proposition"] and len(ended.said["pieces"]) == 2
    # The next one starts from nothing.
    plan()
    assert asking.search(data, line).said == {"proposition": None, "pieces": []}


def test_what_the_user_tells_goes_to_claude_beside_the_rules(
    plan, home, queue, data, line
):
    said = "Les registres de Valbrume :\nvue par vue"
    instruct(queue, said)
    plan()
    asking.search(data, line)
    log = told(home)
    assert json.loads(log["asked"])["consignes"] == said
    rules = log["options"]["--system-prompt"]
    assert rules == asking.RULES and "Valbrume" not in rules
    assert "Elles s’ajoutent à ces règles" in rules


def test_a_search_without_words_keeps_what_the_user_tells(
    plan, home, queue, data, base, line
):
    """Even when the one that proposed it is about somebody confidential since."""
    instruct(queue, "Commencer par Valbrume")
    base.execute("UPDATE research SET question = '', proposed_by = 90")
    base.execute(
        "INSERT INTO research (id, made_at, place, question, person)"
        " VALUES (90, '2027', 9, '', 'I0035')"
    )
    hide = "UPDATE person SET private = 1 WHERE id = 'I0035'"
    write(data, lambda tree: tree.execute(hide))
    plan()
    asking.search(data, line)
    assert '"consignes": "Commencer par Valbrume"' in told(home)["asked"]


def test_a_search_goes_on_without_what_may_not_leave(plan, home, queue, data, line):
    write(data, reveal)
    instruct(queue, "Demander à Zéphyr Aubépine")
    write(data, conceal)
    plan()
    asking.search(data, line)
    asked = told(home)["asked"]
    assert json.loads(asked)["question"] and "consignes" not in asked
    assert "Zéphyr" not in asked
    assert not see(queue)["instructions"]["told"]


def test_nothing_leaves_once_the_person_is_confidential(
    plan,
    home,
    data,
    base,
    line,
):
    base.execute("UPDATE research SET person = ? WHERE id = ?", (ZEPHYR, line))
    plan()
    assert asking.search(data, line).how == End.WITHDRAWN
    assert not (home / "claude.log").exists()


# Reading again


def test_a_piece_used_only_for_a_name_needs_no_transcription(data, site, monkeypatch):
    monkeypatch.setattr(pieces, "_fetch", give(site))
    with closing(open_application(data)) as base:
        index = pieces.take(base, 1, INDEX)
        lot = {
            "actes": {"releve": {"piece": index["id"]}},
            "noms": [{"personne": "firmin", "prenoms": "Firmin", "actes": ["releve"]}],
        }
        assert asking.read_cited(base, 1, {"lot": lot}) == []


def test_a_piece_is_copied_without_knowing_anything(found, plan, home, data):
    plan(answer=COPIED)
    record, index = found["pieces"]
    record["address"] += "?nom=Firmin+Tisserel"
    ended = asking.transcribe(data, record)
    assert (ended.how, ended.said) == (End.DONE, COPIED | SEEN)
    log = told(home, "codex")
    assert len(log["images"]) == 1
    asked = log["asked"]
    assert "Site : demo.invalid. Page : 1." in asked
    # Neither who is looked for, nor what was said of it.
    for word in ("Tisserel", "Donatien", "Firmin", *SECRETS.values()):
        assert word not in asked, word
    # What the site wrote is read by nobody else.
    said = asking.transcribe(data, index).said
    assert said["texte"] == "Mariages\n1838 : Firmin Tisserel et Eulalie Brisevent"
    # The one who judges is told that it is no record.
    assert (said["site"], said["nature"]) == ("demo.invalid", "page")
    assert len((home / "codex.log").read_text().splitlines()) == 1


@pytest.mark.parametrize(
    "answer", [[], {}, COPIED | {"texte": None}, COPIED | {"lisible": "oui"}]
)
def test_a_copy_of_another_shape_is_unreadable(found, plan, data, answer):
    plan(answer=answer)
    assert asking.transcribe(data, found["pieces"][0]).how == End.UNREADABLE


def opinion(number, said="confirme"):
    said = {"numero": number, "avis": said, "passage": "meunier", "raison": "Dit."}
    return said | {"pieces": [1]}


ASKED = ["filiations[0]", "filiations[1]", "faits[0]"]


def judge(data, line, found):
    copied = {one["id"]: COPIED for one in found["pieces"]}
    return asking.judge(data, line, found["proposition"], copied)


def test_each_link_and_each_fact_is_judged(found, plan, home, data, line):
    plan(answer={"avis": [opinion(ASKED[1], "contredit"), *map(opinion, ASKED[::2])]})
    ended = judge(data, line, found)
    assert ended.how == End.DONE
    assert {key: one["avis"] for key, one in ended.said.items()} == {
        "filiations[0]": "confirme",
        "filiations[1]": "contredit",
        "faits[0]": "confirme",
        # Its record has no piece: nobody was asked.
        "faits[1]": "sans_piece",
    }
    log = told(home, "codex")
    # The image of the record; the index is a text.
    assert len(log["images"]) == 1
    asked = json.loads(log["asked"][log["asked"].index("\n{") :])
    father = asked["a_juger"][0]
    assert father["enfant"] == DONATIEN and father["comme"] == "pere"
    assert asked["personnes"][father["parent"]] == {
        "prenoms": "Firmin",
        "nom": "Tisserel",
        "sexe": "M",
    }
    known = asked["personnes"][DONATIEN]["dans_l_arbre"]
    assert known["personne"]["nom"] == "Donatien Tisserel" and known["faits"]
    assert asked["a_juger"][2]["lieu"].startswith("Sainte-Orline")
    assert [one["pieces"] for one in asked["a_juger"]] == [[1], [1], [1, 2]]
    assert asked["pieces"][0] == {"piece": 1} | COPIED
    for word in SECRETS.values():
        assert word not in log["asked"], word
    assert "prouve" not in json.dumps(asked["a_juger"])


def test_the_tree_is_masked_for_the_reader_too(found, plan, home, data, line):
    write(data, son)
    plan(answer={"avis": [*map(opinion, ASKED)]})
    # Their son is confidential: his number is all that is told.
    assert judge(data, line, found).how == End.DONE
    asked = told(home, "codex")["asked"]
    assert ZEPHYR in asked and "Zéphyr" not in asked and "Aubépine" not in asked
    # And all of him when he is only presumed alive.
    write(data, reveal)
    (home / "codex.log").unlink()
    assert judge(data, line, found).how == End.DONE
    assert "Zéphyr Aubépine" in told(home, "codex")["asked"]


def test_the_reader_never_has_what_the_user_tells(found, plan, home, queue, data, line):
    instruct(queue, "motdutilisateur")
    plan(copy={"answer": COPIED}, judge={"answer": {"avis": [*map(opinion, ASKED)]}})
    assert asking.transcribe(data, found["pieces"][0]).how == End.DONE
    assert judge(data, line, found).how == End.DONE
    calls = (home / "codex.log").read_text()
    assert len(calls.splitlines()) == 2
    assert "motdutilisateur" not in calls and "consignes »" not in calls


@pytest.mark.parametrize(
    "answer",
    [
        {"avis": [*map(opinion, ASKED[:2])]},
        {"avis": [*map(opinion, [*ASKED, ASKED[0]])]},
        {"avis": [*map(opinion, [*ASKED[:2], "faits[1]"])]},
        {"avis": [opinion(ASKED[0], "prouve"), *map(opinion, ASKED[1:])]},
        {"avis": [opinion(ASKED[0]) | {"pieces": 1}, *map(opinion, ASKED[1:])]},
        {"avis": None},
        {"avis": ["confirme"] * 3},
        [],
    ],
)
def test_an_opinion_that_is_missing_is_not_guessed(found, plan, data, line, answer):
    plan(answer=answer)
    assert judge(data, line, found).how == End.UNREADABLE


def test_nobody_is_asked_when_there_is_no_piece(found, plan, home, data, line):
    ended = asking.judge(data, line, found["proposition"], {})
    assert {one["avis"] for one in ended.said.values()} == {"sans_piece"}
    alone = {"lot": {}, "a_demander": "Quoi ?", "a_chercher": []}
    assert asking.judge(data, line, alone, {}).said == {}
    assert not (home / "codex.log").exists()


def test_the_opinion_is_not_asked_once_the_person_is_confidential(
    found,
    plan,
    home,
    data,
    base,
    line,
):
    base.execute("UPDATE research SET person = ? WHERE id = ?", (ZEPHYR, line))
    assert judge(data, line, found).how == End.WITHDRAWN
    assert not (home / "codex.log").exists()


@pytest.mark.parametrize(
    "hidden",
    ["person SET private = 1 WHERE id = 'I0035'", "family SET private = 1"],
)
def test_nobody_of_the_proposal_leaves_once_they_are_confidential(
    found, plan, home, data, line, hidden
):
    """Another one than the person that the search is about, or who the parents are."""
    write(data, lambda tree: tree.execute(f"UPDATE {hidden}"))
    assert judge(data, line, found).how == End.WITHDRAWN
    assert not (home / "codex.log").exists()


def test_nor_a_fact_of_a_couple_once_their_family_is_confidential(data, queue):
    base = "SELECT id, father, mother FROM family WHERE father <> mother"
    with closing(open_to_read(data)) as tree:
        family, *two = next(
            row
            for row in map(tuple, tree.execute(base))
            if mask_for_searches(tree).people.isdisjoint(row[1:])
        )
    people = {name: {"numero": one} for name, one in zip("ab", two, strict=True)}
    alone = {"personnes": people, "faits": [{"personne": "a"}, {"personne": "b"}]}
    both = {"personnes": people, "faits": [{"couple": ["a", "b"]}]}
    hide = "UPDATE family SET private = 1 WHERE id = ?"
    write(data, lambda tree: tree.execute(hide, (family,)))
    with closing(open_to_read(data)) as tree:
        assert research.may_be_read(mask_for_searches(tree), alone)
        assert not research.may_be_read(mask_for_searches(tree), both)


@pytest.mark.parametrize("section", ["noms", "notes", "actes"])
def test_nor_somebody_that_is_only_named_elsewhere(ready, section):
    said = {"personnes": {"elle": {"numero": "I0035", "nom_attendu": "x"}}}
    said[section] = [{"personne": "elle"}]
    if section == "actes":
        said["actes"] = {"acte": {"concerne": ["elle"]}}
    with closing(open_to_read(ready)) as tree:
        assert research.may_be_read(mask_for_searches(tree), said)
        assert research.written_about(said) == {"I0035"}


@pytest.mark.parametrize("field", ["lieu", "description"])
def test_what_a_search_says_of_somebody_confidential_is_not_read_again(
    found, plan, home, data, line, field
):
    write(data, son)
    lot, text = found["proposition"]["lot"], "Chez Zéphyr Aubépine, en France"
    if field == "lieu":
        lot["lieux"][lot["faits"][0]["lieu"]]["nom"] = text
    else:
        lot["faits"][0]["description"] = text
    plan(answer={"avis": [*map(opinion, ASKED[:2])]})
    ended = judge(data, line, found)
    # Then it is not confirmed either.
    assert ended.said["faits[0]"]["avis"] == "masque"
    assert "Zéphyr" not in told(home, "codex")["asked"]


def test_somebody_confidential_named_by_a_search_only_stops_nothing(
    found, plan, home, data, line
):
    write(data, son)
    lot = found["proposition"]["lot"]
    lot["personnes"]["fils"] = {"numero": ZEPHYR, "nom_attendu": "masqué"}
    lot["recherches"] = [
        {"ou": "a", "quoi": "b", "personne": "fils", "a_repondu": True}
    ]
    plan(answer={"avis": [*map(opinion, ASKED)]})
    assert judge(data, line, found).how == End.DONE
    asked = told(home, "codex")["asked"]
    # He is there as a son of the one it is about, and not for himself.
    assert "Zéphyr" not in asked and f'"{ZEPHYR}": {{' not in asked
