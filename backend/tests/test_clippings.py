"""A detail cut out of a document: an image of its own, that goes nowhere its document
does not go."""

# ruff: noqa: F811
import json
from contextlib import closing
from hashlib import sha256
from io import BytesIO

import pytest
from add_research import DONATIEN
from PIL import Image
from test_deciphering import (  # noqa: F401
    ACT,
    WHOLE,
    act,
    answer,
    ask,
    asked,
    link,
    name_of,
    see,
)
from test_going_back import records
from test_news import write
from test_next_page import apart, run
from test_research import ZEPHYR, add, conceal, put

from geneacine import deciphering, gedcom
from geneacine.application import open_application
from geneacine.importing import _read_cited
from geneacine.working import work

# The right half of the red corner and the left one of the green one.
PART = [25, 0, 75, 50]


def cut(client, part=PART, document=ACT, status=201, **more):
    asked = {"document": document, "part": part} | more
    said = client.post("/api/edit/document/clipping", json=asked)
    assert said.status_code == status, said.text
    return said.json()["id" if status == 201 else "detail"]


def show(client, key, **how):
    return client.get("/api/document/image", params={"id": key} | how)


def describe(client, key, status=200):
    said = client.get("/api/document", params={"id": key})
    assert said.status_code == status, said.text
    return said.json()


def listed(client):
    every = client.get("/api/documents").json()["documents"]
    return {one["id"]: one for one in every if "cut" in one}


def throw_away(client, key):
    return client.delete("/api/edit/document/clipping", params={"id": key})


def test_it_is_an_image_of_its_own(queue, data, act):
    before, original = records(data), act.read_bytes()
    key = cut(queue, title="  La signature\n")
    said = show(queue, key, size="screen")
    assert said.headers["Content-Type"] == "image/jpeg"
    image = Image.open(BytesIO(said.content))
    assert image.size == (500, 400)
    assert image.getpixel((100, 200))[0] > 200 and image.getpixel((400, 200))[1] > 200

    # It says what it is and where it comes from, everywhere it is shown.
    comes = {"id": ACT, "title": "Acte titresecret", "page": 1, "part": PART}
    found = describe(queue, key)
    assert (found["title"], found["kind"], found["by"]) == (
        "La signature",
        "detail",
        None,
    )
    assert found["cut"] == comes | {"outdated": False}
    assert (found["pages"], found["missing"], found["turn"]) == (1, False, 0)
    assert "path" not in found
    in_gallery = listed(queue)[key]
    assert (in_gallery["title"], in_gallery["cut"]) == ("La signature", comes)
    # Found with the same people as its document.
    assert in_gallery["people"] == [DONATIEN]
    index = queue.get("/api/search").json()["documents"]
    assert [one["label"] for one in index if one["id"] == key] == ["La signature"]
    alike = queue.get("/api/document/alike", params={"id": ACT}).json()
    assert [one["id"] for one in alike["details"]] == [key]

    # Neither the original nor the tree knows of it.
    assert act.read_bytes() == original
    assert records(data) == before


def test_without_a_name_it_has_that_of_its_document(queue, act):
    assert describe(queue, cut(queue))["title"] == "Détail : Acte titresecret"


def test_it_does_not_pass_the_title_of_a_model_for_its_own(queue, data, act, plan):
    plan(read={"answer": answer(titre="Mariage au bourg")})
    ask(queue)
    work(data)
    assert describe(queue, ACT)["by"] == "model"
    assert describe(queue, cut(queue))["title"] == "Détail : Acte titresecret"


def test_it_is_compared_with_the_details_of_the_same_people(queue, data, act):
    def another(tree):
        tree.execute(
            "INSERT INTO media (id, path, title) VALUES ('O9001', ?, 'Acte')",
            (act.name,),
        )
        link(tree, "media", "O9001", person=DONATIEN)

    write(data, another)
    here, there = cut(queue), cut(queue, document="O9001", title="Sa signature")
    said = queue.get("/api/document/alike", params={"id": here}).json()
    assert [one["id"] for one in said["alike"]][:1] == [there]
    assert "O9001" in [one["id"] for one in said["alike"]]
    assert said["alike"][0]["why"]["tie"] == "person"
    assert said["details"] == []


def test_it_is_compared_with_the_other_details_of_its_document(queue, act):
    """Two signatures of one page: a telephone has no other way to put them together."""
    one, other = cut(queue), cut(queue, [0, 50, 50, 100], title="Signature du maire")
    said = queue.get("/api/document/alike", params={"id": one}).json()
    assert other in [found["id"] for found in said["alike"]]


def test_a_detail_of_another_page_and_of_a_turned_document(queue, data, act):
    pages = [Image.new("RGB", (200, 400), one) for one in ("white", "blue")]
    pages[0].save(act.with_suffix(".pdf"), save_all=True, append_images=pages[1:])
    name = act.with_suffix(".pdf").name
    write(data, lambda tree: tree.execute("UPDATE media SET path = ?", (name,)))
    queue.put("/api/document/turn", params={"id": ACT, "degrees": 90})
    key = cut(queue, [0, 0, 100, 25], page=2)
    # As the user saw it when they cut it out, then as they turn it.
    image = Image.open(BytesIO(show(queue, key, size="screen").content))
    assert image.height == 2 * image.width and image.getpixel((9, 9))[2] > 200
    assert describe(queue, key)["cut"]["page"] == 2
    turned = queue.put("/api/document/turn", params={"id": key, "degrees": 180})
    assert turned.status_code == 204
    assert (describe(queue, key)["turn"], describe(queue, ACT)["turn"]) == (180, 90)


def test_a_file_that_changed_is_told(queue, act):
    key = cut(queue)
    Image.new("RGB", (100, 100), "blue").save(act)
    assert describe(queue, key)["cut"]["outdated"]
    act.unlink()
    assert describe(queue, key)["missing"]
    assert show(queue, key).status_code == 404
    assert cut(queue, status=422).startswith("Le fichier")


def test_what_cannot_be_cut_out(queue, act):
    cut(queue, [10, 10, 10.2, 50], status=422)
    cut(queue, [50, 10, 20, 50], status=422)
    cut(queue, [0, 0, 101, 50], status=422)
    cut(queue, page=0, status=422)
    cut(queue, title="x" * 201, status=422)
    cut(queue, document="O0", status=404)
    # A detail of a detail: from its document.
    cut(queue, document=cut(queue), status=404)
    for key in ("detail:99", "detail:", "detail:1x", "detail:" + "9" * 30):
        describe(queue, key, status=404)
        assert show(queue, key).status_code == 404
        assert throw_away(queue, key).status_code == 404


def test_another_page_neither_cuts_nor_deletes(queue, act):
    key = cut(queue)
    evil = {"Origin": "https://evil.example"}
    where = "/api/edit/document/clipping"
    said = queue.post(where, json={"document": ACT, "part": PART}, headers=evil)
    assert said.status_code == 403
    said = queue.delete(where, params={"id": key}, headers=evil)
    assert said.status_code == 403
    assert [*listed(queue)] == [key]
    queue.cookies.clear()
    assert show(queue, key).status_code == 401
    assert queue.post(where, json={"document": ACT, "part": PART}).status_code == 401


def test_it_is_deleted_alone_and_for_good(queue, data, act):
    first, second = cut(queue), cut(queue)
    queue.put("/api/document/turn", params={"id": first, "degrees": 90})
    before, original = records(data), act.read_bytes()
    assert throw_away(queue, first).status_code == 204
    assert [*listed(queue)] == [second]
    describe(queue, first, status=404)
    assert records(data) == before and act.read_bytes() == original
    with closing(open_application(data)) as base:
        assert base.execute("SELECT * FROM turned").fetchall() == []
    # Its number is never that of another one.
    throw_away(queue, second)
    assert cut(queue) not in (first, second)


def test_it_follows_its_document(queue, data, act):
    key = cut(queue)
    rows = write(
        data,
        lambda tree: (
            tree.execute("DELETE FROM media_link WHERE media = ?", (ACT,)),
            tree.execute("DELETE FROM media WHERE id = ?", (ACT,)),
        ),
    )
    assert rows
    assert listed(queue) == {}
    describe(queue, key, status=404)
    assert show(queue, key).status_code == 404
    assert queue.get("/api/search").status_code == 200
    # And its document keeps its number: a detail would else show another one.
    assert ACT in _read_cited(data)["media"]


def test_it_is_never_read_as_a_new_document(queue, data, home, act):
    key = cut(queue, title="Signature du marié")
    ask(queue, document=key, status=404)
    run(queue, True)
    work(data)
    sent = asked(home)
    assert not any(key in json.dumps(one) or "marié" in json.dumps(one) for one in sent)
    assert key not in json.dumps(queue.get("/api/reading/all").json())


def test_marked_after_the_cut_it_stays_here(queue, data, home, act, plan):
    key = cut(queue, title="Nabuchodonosor")
    run(queue, True)

    def tie(tree):
        conceal(tree)
        link(tree, "media", ACT, person=ZEPHYR)

    write(data, tie)
    ask(queue, WHOLE, status=422)
    ask(queue, document=key, status=404)
    assert ACT in apart(queue)["private"]
    # No export, whether for the user or for others, and no search is given it.
    assert "Nabuchodonosor" not in bytes(gedcom.write(records(data))).decode()
    assert "Nabuchodonosor" not in (data / "arbre.ged").read_text()
    run(queue, False)
    put(queue, "pace", running=True, start=1, end=6, most=1)
    add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    calls = [["chercher", {"mots": "Nabuchodonosor"}], ["lire", {"numero": ACT}]]
    plan(calls=[*calls, ["lire", {"numero": key}]])
    assert work(data).startswith("Recherche")
    given = json.loads((home / "claude.log").read_text())
    assert "Nabuchodonosor" not in json.dumps(given["answers"])
    # The user still sees it.
    assert show(queue, key).status_code == 200


def test_its_name_can_close_its_document(queue, data, act):
    name = write(data, lambda tree: name_of(tree, ZEPHYR))
    assert see(queue)["kept"] is None
    key = cut(queue, title=f"Signature de {name}")
    assert see(queue)["kept"] == deciphering.NAMED
    # Its name was all that said who is on the document.
    throw_away(queue, key)
    assert see(queue)["kept"] == deciphering.HELD


@pytest.mark.parametrize("size", ["small", "screen", "full"])
def test_the_original_is_drawn_by_the_closed_process_only(
    queue, data, act, monkeypatch, size
):
    key, digest = cut(queue), sha256(act.read_bytes()).hexdigest()

    def refuse(*_, **__):
        raise AssertionError("opened in the server")

    monkeypatch.setattr(Image, "open", refuse)
    before = (data / "application.sqlite").read_bytes()
    assert show(queue, key, size=size).content.startswith(b"\xff\xd8")
    # A GET writes nothing but the cache.
    assert (data / "application.sqlite").read_bytes() == before
    assert sha256(act.read_bytes()).hexdigest() == digest
