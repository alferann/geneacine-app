"""What a document is called and what it says: written with its reading, corrected by
the user, shown in the gallery, in the index and in the search, and nowhere else."""

# ruff: noqa: F811
import json
import sqlite3

import pytest
from add_research import DONATIEN, REGISTER, add_reading
from fastapi import HTTPException
from PIL import Image
from test_deciphering import answer, ask, asked, name_of, see, understand
from test_going_back import records
from test_news import write
from test_next_page import QUARTER, clock, document, folder, run  # noqa: F401
from test_research import ZEPHYR, add, conceal, put, reveal

from geneacine import deciphering, gedcom
from geneacine.importing import _read_cited
from geneacine.working import work

TITLE, SUMMARY = "Mariage au bourg, 1812", "Deux tisserands se marient."
NONE = {"title": None, "summary": None}


@pytest.fixture
def read(data, plan, clock, document):
    """A document, once each of its pages is read, with this title and this summary."""

    def make(key, *said, **owner):
        file = document(key, pages=len(said), title=f"Acte {key}", **owner)
        for title, summary in said:
            plan(read={"answer": answer(titre=title, resume=summary)})
            assert work(data).endswith("terminée.")
            clock()
        return file

    return make


def shown(client, key):
    """What it is called in the gallery and in the viewer, then in the search."""
    names = ("title", "original", "by")
    said = client.get("/api/document", params={"id": key}).json()
    every = client.get("/api/documents").json()["documents"]
    (one,) = [one for one in every if one["id"] == key]
    assert [one[name] for name in names] == [said[name] for name in names]
    every = client.get("/api/search").json()["documents"]
    (found,) = [one for one in every if one["id"] == key]
    assert [found["label"], *found["others"]] == [
        said["title"],
        *([said["original"]] if said["by"] else []),
    ]
    return tuple(said[name] for name in names)


def caption(client, key):
    return see(client, key)["caption"]


def correct(client, key, before=NONE, status=204, **said):
    body = NONE | said | {"before": before}
    where = {"params": {"id": key}, "json": body}
    said = client.put("/api/edit/document/caption", **where)
    assert said.status_code == status, said.text
    return said.json() if said.content else None


def test_it_is_written_by_the_same_request(queue, data, home, read):
    before = records(data)
    read("O1", (TITLE, SUMMARY))
    assert len(asked(home)) == 1
    assert shown(queue, "O1") == (TITLE, "Acte O1", "model")
    said = caption(queue, "O1")
    assert (said["title"], said["summary"], said["page"]) == (TITLE, SUMMARY, 1)
    assert said["reading"] == see(queue, "O1")["readings"][0]["id"]
    # The document came in the tree meanwhile, and nothing else.
    after = records(data)
    after["media"].pop("O1")
    assert after == before


def test_several_pages_have_one_title_and_one_summary(queue, read):
    # A cover says what it is, and there is nothing to sum up.
    read("O1", ("Livret de famille", ""), (TITLE, SUMMARY), ("Naissances", "Un fils."))
    assert shown(queue, "O1")[0] == TITLE
    assert (caption(queue, "O1")["summary"], caption(queue, "O1")["page"]) == (
        SUMMARY,
        2,
    )
    # Each page keeps its own.
    summaries = {one["page"]: one["summary"] for one in see(queue, "O1")["readings"]}
    assert summaries == {1: "", 2: SUMMARY, 3: "Un fils."}


def test_a_cover_alone_has_a_title(queue, read):
    read("O1", ("Livret de famille", ""), ("", ""))
    assert shown(queue, "O1") == ("Livret de famille", "Acte O1", "model")
    assert caption(queue, "O1")["page"] == 1


def test_a_part_that_the_user_has_read_does_not_name_the_document(
    queue, data, plan, document
):
    document("O1", title="Acte O1")
    run(queue, False)
    plan(read={"answer": answer(titre=TITLE, resume=SUMMARY)})
    ask(queue, [0, 50, 100, 100], document="O1")
    work(data)
    (one,) = see(queue, "O1")["readings"]
    assert (one["title"], one["summary"]) == (TITLE, SUMMARY)
    assert shown(queue, "O1") == ("Acte O1", "Acte O1", None)


@pytest.mark.parametrize("state", ["rien_ecrit", "illisible"])
def test_of_nothing_read_nothing_is_said(state):
    said = understand(answer(etat=state, titre=TITLE, resume=SUMMARY))
    assert (said["title"], said["summary"], said["acts"]) == ("", "", [])


def test_what_is_too_long_is_cut_and_the_reading_kept():
    line = {"repere": "la\u202e <b>date</b> " + "x" * 5000}
    said = understand(answer(line, titre="t" * 5000, resume="r " * 5000))
    most = deciphering.MOST_TITLE, deciphering.MOST_SUMMARY, deciphering.MOST_LANDMARK
    landmark = said["acts"][0]["lines"][0]["landmark"]
    assert landmark.startswith("la <b>date</b> x")
    for text, limit in zip((said["title"], said["summary"], landmark), most, strict=1):
        assert len(text) <= limit and text.endswith("…")


@pytest.mark.parametrize(
    "said",
    [answer(titre=None), answer(resume=["x"]), answer({"repere": 3})],
)
def test_another_shape_is_refused(said):
    assert understand(said) is None


def test_a_reading_made_before_has_neither(queue, data, base, document, read):
    document("O1", title="Acte O1")
    run(queue, False)
    ask(queue, document="O1")
    work(data)
    lines = [{"text": "L’an", "translation": "", "place": None, "doubts": []}]
    old = {"language": "français", "acts": [{"title": "Acte", "lines": lines}]}
    base.execute("UPDATE reading SET said = ?", (json.dumps(old),))
    assert shown(queue, "O1") == ("Acte O1", "Acte O1", None)
    said = caption(queue, "O1")
    assert (said["title"], said["reading"]) == ("", None)
    assert see(queue, "O1")["readings"][0]["acts"] == old["acts"]


# What the user writes


def test_what_the_user_writes_is_never_replaced(queue, data, plan, read):
    read("O1", (TITLE, SUMMARY))
    correct(queue, "O1", title=" Le mariage\nde mes aïeux ")
    mine = "Le mariage de mes aïeux"
    assert shown(queue, "O1") == (mine, "Acte O1", "user")
    # Read again, only the summary follows.
    plan(read={"answer": answer(titre="Autre", resume="Autre chose.")})
    ask(queue, document="O1")
    work(data)
    said = caption(queue, "O1")
    assert shown(queue, "O1")[0] == mine and said["own"]["summary"] is None
    assert (said["title"], said["summary"]) == ("Autre", "Autre chose.")
    # Without its reading either.
    for one in see(queue, "O1")["readings"]:
        queue.delete("/api/reading", params={"id": one["id"]}).raise_for_status()
    assert shown(queue, "O1") == (mine, "Acte O1", "user")


def test_it_can_be_emptied_and_taken_back(queue, read):
    read("O1", (TITLE, SUMMARY))
    correct(queue, "O1", title="", summary="")
    assert shown(queue, "O1") == ("Acte O1", "Acte O1", None)
    own = caption(queue, "O1")["own"]
    assert (own["title"], own["summary"]) == ("", "")
    correct(queue, "O1", before={"title": "", "summary": ""})
    assert shown(queue, "O1") == (TITLE, "Acte O1", "model")


def test_from_two_screens_none_is_lost(queue, read):
    read("O1", (TITLE, SUMMARY))
    correct(queue, "O1", title="Un")
    said = correct(queue, "O1", title="Deux", status=409)
    assert said["now"]["caption"]["own"]["title"] == "Un"
    assert "path" not in said["now"]
    # The same thing said twice is not a conflict.
    correct(queue, "O1", title="Un")
    correct(queue, "O1", before={"title": "Un", "summary": None}, title="Deux")
    assert shown(queue, "O1")[0] == "Deux"


def test_what_cannot_be_written(queue, read):
    read("O1", (TITLE, SUMMARY))
    correct(queue, "O1", title="x" * 201, status=422)
    correct(queue, "O1", summary="x" * 2001, status=422)
    correct(queue, "O9999", title="x", status=404)
    assert shown(queue, "O1")[0] == TITLE


def test_a_document_that_nobody_read_can_have_one(queue, data, document):
    file = document("O1", title="Acte O1")
    file.unlink()
    correct(queue, "O1", title="Mon titre")
    assert shown(queue, "O1") == ("Mon titre", "Acte O1", "user")
    assert not caption(queue, "O1")["outdated"]
    # An import never gives its number to another document.
    assert "O1" in _read_cited(data)["media"]


def test_it_says_that_the_file_changed_since(queue, read):
    file = read("O1", (TITLE, SUMMARY))
    correct(queue, "O1", title="Mon titre")
    assert not caption(queue, "O1")["outdated"]
    Image.new("RGB", (640, 480), "white").save(file)
    assert caption(queue, "O1")["outdated"] and shown(queue, "O1")[0] == "Mon titre"
    correct(queue, "O1", before={"title": "Mon titre", "summary": None}, title="Encore")
    assert not caption(queue, "O1")["outdated"]


def test_an_old_page_never_names_a_replacement_file(queue, data, plan, read):
    file = read("O1", ("Couverture", ""), (TITLE, SUMMARY))
    assert shown(queue, "O1")[0] == TITLE
    Image.new("RGB", (640, 480), "white").save(file)

    def check_replacement():
        assert shown(queue, "O1") == ("Acte O1", "Acte O1", None)
        assert caption(queue, "O1")["reading"] is None
        form = queue.get("/api/edit/document", params={"id": "O1"}).json()
        assert form["caption"]["summary"] == ""

    check_replacement()
    # The replacement has just one page. The old second page is
    # still in the history after that new first page has been read.
    plan(read={"answer": answer(etat="rien_ecrit")})
    assert work(data).endswith("terminée.")
    check_replacement()


# Where it never goes


def test_a_document_whose_words_name_somebody_confidential_stays(
    queue, data, home, clock, plan, read, document
):
    write(data, reveal)
    name = name_of_zephyr(data)
    # The first page names him, and the second one is still to be read.
    document("O1", pages=2)
    plan(read={"answer": answer(titre="Acte", resume=f"{name} est témoin.")})
    work(data)
    clock()
    write(data, conceal)
    before = len(asked(home))
    work(data)
    assert len(asked(home)) == before
    assert see(queue, "O1")["kept"] == deciphering.NAMED
    ask(queue, document="O1", status=422)
    # What the user writes says it too.
    document("O2")
    assert see(queue, "O2")["kept"] is None
    correct(queue, "O2", title=f"Naissance de {name}")
    assert see(queue, "O2")["kept"] == deciphering.NAMED
    work(data)
    assert len(asked(home)) == before


def name_of_zephyr(data):
    return write(data, lambda tree: name_of(tree, ZEPHYR))


def test_a_name_on_another_page_protects_the_whole_pdf(queue, data, home, read):
    write(data, reveal)
    name = name_of_zephyr(data)
    read("O1", (TITLE, SUMMARY), ("Témoins", name), ("", ""))
    assert caption(queue, "O1")["page"] == 1
    ask(queue, [0, 0, 50, 50], document="O1", page=3)
    write(data, conceal)
    assert work(data).endswith("mise de côté.")
    assert len(asked(home)) == 3
    assert ask(queue, document="O1", status=422) == deciphering.NAMED


def test_deleting_what_names_somebody_does_not_let_the_document_leave(
    queue, data, home, read
):
    write(data, reveal)
    read("O1", (TITLE, name_of_zephyr(data)), ("", ""))
    write(data, conceal)
    assert see(queue, "O1")["kept"] == deciphering.NAMED
    number = caption(queue, "O1")["reading"]
    queue.delete("/api/reading", params={"id": number}).raise_for_status()
    assert see(queue, "O1")["kept"] == deciphering.HELD
    assert ask(queue, document="O1", page=2, status=422) == deciphering.HELD
    work(data)
    assert len(asked(home)) == 2
    # Nobody is confidential any more.
    write(data, reveal)
    assert see(queue, "O1")["kept"] is None


def test_correcting_what_names_somebody_does_not_either(queue, data, read):
    read("O1", (TITLE, SUMMARY))
    own = NONE | {"title": name_of_zephyr(data)}
    correct(queue, "O1", **own)
    assert see(queue, "O1")["kept"] == deciphering.NAMED
    correct(queue, "O1", own, title="Acte")
    assert see(queue, "O1")["kept"] == deciphering.HELD


def test_deleting_an_ordinary_reading_holds_nothing(queue, base, read):
    read("O1", (TITLE, SUMMARY))
    number = caption(queue, "O1")["reading"]
    queue.delete("/api/reading", params={"id": number}).raise_for_status()
    assert see(queue, "O1")["kept"] is None
    assert not base.execute("SELECT 1 FROM held").fetchone()


@pytest.mark.parametrize("sure", ["given", "surname", "none"])
def test_the_other_reading_of_a_doubt_counts_in_its_line(
    queue, data, plan, document, sure
):
    document("O1")
    write(data, reveal)
    given, surname = name_of_zephyr(data).split(maxsplit=1)
    said = {"given": given, "surname": surname}
    misread = {"given": "Barnabé", "surname": "Corvisier"}
    text = " ".join(said[one] if one == sure else misread[one] for one in said)
    doubts = [{"lu": misread[one], "autre": said[one]} for one in said if one != sure]
    line = {"texte": f"est né {text} hier", "traduction": "", "doutes": doubts}
    plan(read={"answer": answer(line)})
    ask(queue, document="O1")
    work(data)
    write(data, conceal)
    assert see(queue, "O1")["kept"] == deciphering.NAMED


@pytest.mark.parametrize(
    "doubt",
    [
        lambda given, surname: [{"lu": surname[1:3], "autre": "zz"}],
        lambda given, surname: [
            {"lu": given, "autre": "un deux trois quatre cinq six"}
        ],
        lambda given, surname: [{"lu": given, "autre": "Barnabé"}],
        lambda given, surname: [{"lu": "né", "autre": "mort"}] * 3,
    ],
)
def test_a_doubt_never_hides_what_was_read(queue, data, plan, document, doubt):
    document("O1")
    write(data, reveal)
    name = name_of_zephyr(data)
    line = {"texte": f"est né {name} hier", "traduction": ""}
    line["doutes"] = doubt(*name.split(maxsplit=1))
    plan(read={"answer": answer(line)})
    ask(queue, document="O1")
    work(data)
    write(data, conceal)
    assert see(queue, "O1")["kept"] == deciphering.NAMED


def test_a_band_that_goes_away_leaves_the_document_held(
    queue, data, home, base, clock, plan, document
):
    """The next one failed twice, and the program was killed as it tried again."""
    document("O1", pages=2)
    write(data, reveal)
    plan(read={"answer": answer(etat="incomplete", manque="le bas")})
    work(data)
    clock()
    plan(read={"answer": answer(titre=name_of_zephyr(data))})
    work(data)
    write(data, conceal)
    base.execute("UPDATE reading SET state = 'en_cours', failures = 2")
    clock()
    plan(read={"answer": answer()})
    work(data)
    # The reading that stays says it without showing it.
    assert see(queue, "O1")["kept"] == deciphering.NAMED
    assert len(asked(home)) == 2


def test_a_name_that_only_a_doubt_has_counts(queue, data, plan, document):
    """Against what was asked, it is not in the line."""
    document("O1")
    write(data, reveal)
    doubt = {"lu": name_of_zephyr(data), "autre": ""}
    plan(read={"answer": answer({"traduction": "", "doutes": [doubt]})})
    ask(queue, document="O1")
    work(data)
    write(data, conceal)
    assert see(queue, "O1")["kept"] == deciphering.NAMED


def test_two_texts_that_follow_each_other_make_no_name(queue, data, plan, document):
    document("O1")
    write(data, reveal)
    given, surname = name_of_zephyr(data).split(maxsplit=1)
    plan(read={"answer": answer(titre=f"Acte de {given}", resume=f"{surname} signe")})
    ask(queue, document="O1")
    work(data)
    write(data, conceal)
    assert see(queue, "O1")["kept"] is None


def test_what_the_merging_leaves_out_counts(queue, data, home, clock, plan, document):
    """The person is confidential before anything is read."""
    document("O1", pages=2)
    write(data, reveal)
    name = name_of_zephyr(data)
    write(data, conceal)
    plan(read={"answer": answer(etat="incomplete", manque="le bas", titre="Acte")})
    work(data)
    # Three bands: only the last one, in its own summary, says who it is.
    for said in ("", "", name):
        clock()
        plan(read={"answer": answer(resume=said)})
        work(data)
    assert len(asked(home)) == 4
    assert see(queue, "O1")["kept"] in (deciphering.HELD, deciphering.NAMED)
    clock()
    work(data)
    assert len(asked(home)) == 4


def test_an_open_tag_does_not_take_the_name_that_follows(queue, data, plan, document):
    document("O1")
    write(data, reveal)
    given, surname = name_of_zephyr(data).split(maxsplit=1)
    said = f"{given} <i un deux trois quatre cinq six> <b {surname}"
    line = {"texte": said, "traduction": "la fin >", "repere": "", "doutes": []}
    plan(read={"answer": answer(line)})
    ask(queue, document="O1")
    work(data)
    write(data, conceal)
    assert see(queue, "O1")["kept"] == deciphering.NAMED


def test_a_page_read_whole_is_kept_after_a_stop(
    queue, data, home, clock, plan, document, monkeypatch
):
    """Everything was read and paid for: it is neither asked again nor lost."""
    document("O1", pages=2)
    plan(read={"answer": answer(etat="incomplete", manque="le bas", titre="Acte")})
    work(data)
    for _ in range(2):
        clock()
        plan(read={"answer": answer()})
        work(data)

    def locked(*_):
        raise sqlite3.OperationalError("database is locked")

    clock()
    with monkeypatch.context() as broken:
        broken.setattr(deciphering, "keep", locked)
        with pytest.raises(sqlite3.OperationalError):
            work(data)
    assert len(asked(home)) == 4
    # What failed comes after the others: the second page, then the end of the first.
    for _ in range(2):
        clock()
        assert work(data).endswith("terminée.")
    assert len(asked(home)) == 5
    states = [one["state"] for one in see(queue, "O1")["readings"]]
    assert states == ["lue", "lue"]


def test_a_tree_that_cannot_be_read_does_not_lose_the_bands(
    queue, data, home, clock, plan, document, monkeypatch
):
    """Only the last one names the confidential person: gone, the page would leave."""
    document("O1")
    write(data, reveal)
    name = name_of_zephyr(data)
    write(data, conceal)
    plan(read={"answer": answer(etat="incomplete", manque="le bas", titre="Acte")})
    work(data)
    for _ in range(2):
        clock()
        plan(read={"answer": answer()})
        work(data)

    def closed(*_):
        raise HTTPException(503, "L’arbre ne peut pas être lu.")

    clock()
    plan(read={"answer": answer(resume=name)})
    with monkeypatch.context() as broken:
        broken.setattr(deciphering, "keep", closed)
        work(data)
    for _ in range(2):
        clock()
        work(data)
    assert len(asked(home)) == 4
    assert see(queue, "O1")["kept"] in (deciphering.HELD, deciphering.NAMED)


def test_a_name_in_a_crop_stops_the_automatic_reading(
    queue, data, home, plan, document
):
    document("O1")
    write(data, reveal)
    given, surname = name_of_zephyr(data).split(maxsplit=1)
    plan(read={"answer": answer({"texte": given}, {"texte": surname})})
    ask(queue, [0, 0, 50, 50], document="O1")
    work(data)
    write(data, conceal)
    work(data)
    assert len(asked(home)) == 1
    assert see(queue, "O1")["kept"] == deciphering.NAMED


def test_a_name_in_a_band_stops_the_next_one_without_losing_the_first(
    queue, data, home, clock, plan, document
):
    document("O1")
    write(data, reveal)
    plan(read={"answer": answer(etat="incomplete", manque="le bas")})
    work(data)
    clock()
    plan(read={"answer": answer(titre=name_of_zephyr(data))})
    work(data)
    write(data, conceal)
    document("O2")
    plan(read={"answer": answer()})
    clock()
    assert work(data).endswith("terminée.")
    assert see(queue, "O2")["readings"][0]["state"] == "lue"
    assert see(queue, "O1")["kept"] == deciphering.NAMED
    clock()
    work(data)
    assert len(asked(home)) == 3
    write(data, reveal)
    for _ in range(2):
        clock()
        work(data)
    assert see(queue, "O1")["readings"][0]["state"] == "lue"
    assert len(asked(home)) == 5


def test_no_search_and_no_export_is_given_it(queue, data, home, plan, read):
    words = ["Zorobabel", "Nabuchodonosor", "Balthazar", "Melchior"]
    read("O1", (words[0], words[1]), person=DONATIEN)
    correct(queue, "O1", title=words[2], summary=words[3])
    assert shown(queue, "O1")[0] == words[2]
    assert not any(one in json.dumps(asked(home)) for one in words)
    run(queue, False)
    put(queue, "pace", running=True, start=1, end=6, most=1)
    add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    calls = [["chercher", {"mots": word}] for word in words]
    calls += [["lire", {"numero": one}] for one in (DONATIEN, "O1")]
    calls += [["journal", {}]]
    plan(calls=calls)
    assert work(data).startswith("Recherche")
    given = (home / "claude.log").read_text()
    assert len(json.loads(given)["answers"]) == len(calls)
    export = bytes(gedcom.write(records(data))).decode()
    assert "Acte O1" in export
    for word in words:
        # What was looked for is only in the question.
        assert word not in json.dumps(json.loads(given)["answers"]), word
        assert word not in export


def test_the_page_of_the_invented_family_has_all_of_it(queue, data):
    add_reading(data)
    assert shown(queue, REGISTER)[2] == "model"
    said = caption(queue, REGISTER)
    (one,) = see(queue, REGISTER)["readings"]
    lines = [[line["landmark"] for line in act["lines"]] for act in one["acts"]]
    assert said["summary"] and all("la date" in act for act in lines)
    assert all("la signature" in act for act in lines)
