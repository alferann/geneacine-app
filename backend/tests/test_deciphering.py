"""What is read on a document: what may leave, what comes back, and when."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from add_research import DONATIEN, MELANIE, REGISTER, add_reading
from PIL import Image
from test_going_back import records
from test_news import write
from test_research import ZEPHYR, add, put, reveal
from test_working import TWO, during

from geneacine import asking, deciphering, working
from geneacine.agents import End, Ended
from geneacine.application import open_application
from geneacine.importing import _read_cited
from geneacine.living import presume
from geneacine.tree import open_to_read
from geneacine.working import work

ACT, SECRET = "O9000", "titresecret"
WHOLE = [0, 0, 100, 100]
COLOURS = "red", "lime", "blue"
LINE = {"texte": "L’an mil huit cent", "traduction": "L’an 1800", "repere": ""}
LINE |= {"haut": 100, "bas": 200, "gauche": 0, "droite": 500}
LINE |= {"doutes": [{"lu": "huit", "autre": "sept"}]}


def answer(*lines, **more):
    acts = [{"titre": "Mariage", "lignes": [LINE | one for one in lines or ({},)]}]
    said = {"langue": "français", "etat": "lue", "manque": "", "deux_pages": False}
    said |= {"titre": "", "resume": "", "faits": [], "ecartes": []}
    return said | {"actes": acts} | more


@pytest.fixture
def act(queue, data, tmp_path, monkeypatch, plan):
    """A record of somebody dead, that may leave: red, lime, blue and white corners."""
    folder = tmp_path / "documents"
    folder.mkdir()
    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
    image = Image.new("RGB", (1000, 800), "white")
    image.paste("red", (0, 0, 500, 400))
    image.paste("lime", (500, 0, 1000, 400))
    image.paste("blue", (0, 400, 500, 800))
    image.save(folder / f"{SECRET}.png")

    def attach(tree):
        tree.execute(
            "INSERT INTO media (id, path, title) VALUES (?, ?, ?)",
            (ACT, f"{SECRET}.png", f"Acte {SECRET}"),
        )
        link(tree, "media", ACT, person=DONATIEN)

    write(data, attach)
    monkeypatch.setattr(working, "clock", lambda: TWO)
    plan(read={"answer": answer()})
    return folder / f"{SECRET}.png"


def link(tree, kind, key, **owner):
    ((name, to),) = owner.items()
    query = f"INSERT INTO {kind}_link ({kind}, {name}) VALUES (?, ?)"  # noqa: S608
    return tree.execute(query, (key, to)).lastrowid


def ask(client, part=WHOLE, status=201, document=ACT, **more):
    asked = {"document": document, "part": part} | more
    said = client.post("/api/reading", json=asked)
    assert said.status_code == status, said.text
    return said.json()["id" if status == 201 else "detail"]


def see(client, document=ACT):
    said = client.get("/api/reading", params={"document": document})
    assert said.status_code == 200, said.text
    return said.json()


def only(client):
    (one,) = see(client)["readings"]
    return one


def asked(home):
    """What Codex was given, each time."""
    file = home / "codex.log"
    return list(map(json.loads, file.read_text().splitlines())) if file.exists() else []


# What the user asks


def test_what_is_on_the_screen_is_read(queue, data, home, act):
    number = ask(queue, [10, 20, 60, 70], page=1)
    waits = only(queue)
    assert (waits["state"], waits["part"]) == ("attend", [10, 20, 60, 70])
    assert waits["acts"] == [] and waits["read"] is None and waits["same_file"]
    before = records(data)
    assert work(data) == f"Lecture {number} : terminée."
    found = see(queue)
    assert found["resting"] is None
    (one,) = found["readings"]
    assert one["state"] == "lue" and one["read"] and one["language"] == "français"
    assert one["acts"] == [
        {
            "title": "Mariage",
            "lines": [
                {
                    "text": "L’an mil huit cent",
                    "translation": "L’an 1800",
                    "landmark": "",
                    # In the upright page, and not in what was sent.
                    "place": [10, 25, 35, 30],
                    "doubts": [{"read": "huit", "other": "sept"}],
                }
            ],
        }
    ]
    # Nothing of it is in the tree.
    assert records(data) == before
    assert work(data) == working.STOPPED


def test_only_the_part_and_the_instruction_leave(queue, data, home, act):
    ask(queue, [10, 20, 60, 70])
    work(data)
    (given,) = asked(home)
    assert given["asked"] == asking.ACTS
    (image,) = given["options"]["--image"]
    assert Path(image).name == "acte.jpg"
    assert not any(one in json.dumps(given) for one in (SECRET, ACT, DONATIEN))


def test_asked_twice_it_is_read_once(queue, data, home, act):
    one = ask(queue, [10, 20, 60, 70])
    assert ask(queue, [10.4, 19.5, 60, 70.9]) == one
    others = {ask(queue, [12, 20, 60, 70]), ask(queue, [10, 20, 60, 70], page=2)}
    assert len(others | {one}) == 3
    for _ in range(3):
        work(data)
    # There is no second page.
    states = [(one["page"], one["state"]) for one in see(queue)["readings"]]
    assert states == [(2, "de_cote"), (1, "lue"), (1, "lue")]
    assert see(queue)["readings"][0]["why"] == deciphering.NOT_SHOWN
    assert len(asked(home)) == 2


def test_asked_from_two_screens_at_once_it_is_read_once(
    queue, data, home, act, monkeypatch
):
    def slow(folder):
        base = open_application(folder)
        # Long enough for the others to look at the same time.
        base.set_trace_callback(lambda _: time.sleep(0.01))
        return base

    monkeypatch.setattr(deciphering, "open_application", slow)
    with ThreadPoolExecutor(8) as screens:
        numbers = {*screens.map(lambda _: ask(queue), range(16))}
    assert len(numbers) == len(see(queue)["readings"]) == 1
    work(data)
    assert work(data) == working.STOPPED and len(asked(home)) == 1


def test_the_page_that_is_shown_leaves_and_no_other(queue, data, act, monkeypatch):
    red, lime, blue = (Image.new("RGB", (400, 600), one) for one in COLOURS)
    red.save(act.with_suffix(".pdf"), save_all=True, append_images=[lime, blue])
    query = "UPDATE media SET path = ? WHERE id = ?"
    write(data, lambda tree: tree.execute(query, (f"{SECRET}.pdf", ACT)))
    seen = []

    def codex(_, images, *more):
        seen.extend(Image.open(BytesIO(one.read_bytes())) for one in images)
        return Ended(End.DONE, answer())

    monkeypatch.setattr(asking, "ask_codex", codex)
    for page in (3, 2):
        ask(queue, [0, 50, 100, 100], page=page)
        work(data)
    corners = [one.getpixel((10, 10)) for one in seen]
    assert [max(range(3), key=one.__getitem__) for one in corners] == [2, 1]
    assert [one["page"] for one in see(queue)["readings"]] == [2, 3]


def test_a_new_reading_takes_the_place_of_the_old_one_once_it_is_there(
    queue, data, act, plan
):
    old = ask(queue)
    work(data)
    elsewhere = ask(queue, [0, 0, 50, 50])
    work(data)
    new = ask(queue)
    assert new != old
    assert [one["id"] for one in see(queue)["readings"]] == [new, elsewhere, old]
    plan(read={"answer": answer({"texte": "Autre chose"})})
    work(data)
    assert [one["id"] for one in see(queue)["readings"]] == [new, elsewhere]


def test_a_nearby_crop_cannot_take_the_place_of_the_whole_page(queue, data, act):
    whole = ask(queue, [0.8, 0, 100, 100])
    crop = ask(queue, [1.2, 0, 100, 100])
    assert crop != whole
    for _ in range(2):
        work(data)
    assert [one["id"] for one in see(queue)["readings"]] == [crop, whole]


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ({"part": [10, 10, 10.5, 90]}, deciphering.TOO_SMALL),
        ({"part": [60, 10, 40, 90]}, deciphering.TOO_SMALL),
        ({"document": "O9999"}, "Ce document n’est pas dans l’arbre."),
        ({"part": [0, 0, 100, 101]}, None),
        ({"part": [0, 0, 100]}, None),
        ({"page": 0}, None),
    ],
)
def test_what_cannot_be_asked(queue, base, act, said, why):
    given = {"document": ACT, "part": WHOLE} | said
    kind = {"Content-Type": "application/json"}
    refused = queue.post("/api/reading", content=json.dumps(given), headers=kind)
    assert refused.status_code in (404, 422), refused.text
    assert why is None or refused.json()["detail"] == why
    assert not base.execute("SELECT 1 FROM reading").fetchone()


def test_no_more_than_a_few_wait(queue, act, monkeypatch):
    monkeypatch.setattr(deciphering, "WAITING", 2)
    first = ask(queue)
    ask(queue, [0, 0, 50, 50])
    assert ask(queue, [50, 50, 100, 100], 409) == deciphering.FULL
    # It is already there.
    assert ask(queue) == first


def test_a_request_is_removed(queue, data, home, act):
    number = ask(queue)
    queue.delete("/api/reading", params={"id": number}).raise_for_status()
    assert see(queue)["readings"] == []
    assert work(data) == working.STOPPED and asked(home) == []
    assert queue.delete("/api/reading", params={"id": number}).status_code == 404


def test_an_unknown_document_has_no_reading(queue):
    said = queue.get("/api/reading", params={"document": "O9999"})
    assert said.status_code == 404


# What may leave


def cite(tree, source="S9000", page="1", **said):
    tree.execute("INSERT OR IGNORE INTO source (id, title) VALUES (?, 'x')", (source,))
    (many,) = tree.execute("SELECT count(*) FROM citation").fetchone()
    key = f"C9{many}"
    said = {"id": key, "source": source, "page": page} | said
    names, marks = ", ".join(said), ", ".join("?" * len(said))
    query = f"INSERT INTO citation ({names}) VALUES ({marks})"  # noqa: S608
    tree.execute(query, tuple(said.values()))
    return key


def happen(tree, person=None, proof="prouve", **said):
    said = {"id": "E9900", "type": "Residence", "proof": proof} | said
    names, marks = ", ".join(said), ", ".join("?" * len(said))
    query = f"INSERT INTO event ({names}) VALUES ({marks})"  # noqa: S608
    tree.execute(query, tuple(said.values()))
    if person:
        query = "INSERT INTO participant (event, person, role) VALUES (?, ?, 'Witness')"
        tree.execute(query, (said["id"], person))
    return said["id"]


def bond(tree, child, father, proof="prouve"):
    tree.execute("INSERT INTO family (id, father) VALUES ('F9900', ?)", (father,))
    return tree.execute(
        "INSERT INTO child (family, person, father_proof) VALUES ('F9900', ?, ?)",
        (child, proof),
    ).lastrowid


def directly(tree):
    link(tree, "media", ACT, person=ZEPHYR)


def as_a_witness(tree):
    link(tree, "media", ACT, event=happen(tree, ZEPHYR))


def by_a_lead(tree):
    link(tree, "media", ACT, event=happen(tree, ZEPHYR, "candidat"))


def by_its_citation(tree):
    link(tree, "media", ACT, citation=(cited := cite(tree)))
    link(tree, "citation", cited, person=ZEPHYR)


def by_a_name(tree):
    link(tree, "media", ACT, citation=(cited := cite(tree)))
    query = "SELECT id FROM name WHERE person = ?"
    (name,) = tree.execute(query, (ZEPHYR,)).fetchone()
    link(tree, "citation", cited, name=name)


def as_what_proves_the_document(tree):
    link(tree, "citation", (cited := cite(tree)), media=ACT)
    link(tree, "citation", cited, person=ZEPHYR)


def by_its_source(tree):
    link(tree, "citation", cite(tree), person=ZEPHYR)
    link(tree, "media", ACT, source="S9000")


def by_another_page_of_its_source(tree):
    link(tree, "media", ACT, citation=cite(tree, page="1698"))
    link(tree, "citation", cite(tree, page="1950"), person=ZEPHYR)


def by_another_entry_for_the_same_file(tree):
    tree.execute(
        "INSERT INTO media (id, path) VALUES ('O9001', ?)", (f"./{SECRET}.png",)
    )
    link(tree, "media", "O9001", citation=(cited := cite(tree)))
    link(tree, "citation", cited, person=ZEPHYR)


def by_the_family(tree):
    bond(tree, ZEPHYR, DONATIEN)
    link(tree, "media", ACT, family="F9900")


def by_the_marriage_of_the_parents(tree):
    bond(tree, ZEPHYR, DONATIEN)
    happen(tree, type="Marriage")
    query = "INSERT INTO participant (event, family) VALUES ('E9900', 'F9900')"
    tree.execute(query)
    link(tree, "media", ACT, event="E9900")


def by_a_citation_of_that_marriage(tree):
    by_the_marriage_of_the_parents(tree)
    tree.execute("DELETE FROM media_link WHERE event IS NOT NULL")
    link(tree, "media", ACT, citation=(cited := cite(tree)))
    link(tree, "citation", cited, event="E9900")


def note(tree, text="x"):
    tree.execute("INSERT INTO note (id, text) VALUES ('N9000', ?)", (text,))
    link(tree, "note", "N9000", media=ACT)


def by_a_note(tree):
    note(tree)
    link(tree, "note", "N9000", person=ZEPHYR)


def by_a_note_of_the_parents(tree):
    note(tree)
    bond(tree, ZEPHYR, DONATIEN)
    link(tree, "note", "N9000", family="F9900")


def by_a_note_of_their_marriage(tree):
    note(tree)
    by_the_marriage_of_the_parents(tree)
    tree.execute("DELETE FROM media_link WHERE event IS NOT NULL")
    link(tree, "note", "N9000", event="E9900")


def by_a_note_of_a_link(tree):
    note(tree)
    link(tree, "note", "N9000", child=bond(tree, MELANIE, ZEPHYR))


def by_a_note_of_a_citation(tree):
    note(tree)
    link(tree, "note", "N9000", citation=(cited := cite(tree)))
    link(tree, "citation", cited, person=ZEPHYR)


def by_a_note_of_a_source(tree):
    note(tree)
    link(tree, "citation", cite(tree), person=ZEPHYR)
    link(tree, "note", "N9000", source="S9000")


def by_a_copy_of_the_same_file(tree):
    folder = Path(os.environ["GENEACINE_MEDIA"])
    shutil.copy(folder / f"{SECRET}.png", folder / "copie.png")
    tree.execute("INSERT INTO media (id, path) VALUES ('O9001', 'copie.png')")
    link(tree, "media", "O9001", person=ZEPHYR)


def by_a_link_that_names_the_father(tree):
    link(tree, "media", ACT, citation=(cited := cite(tree)))
    link(tree, "citation", cited, child=bond(tree, MELANIE, ZEPHYR, "candidat"))


def after_a_crowd(tree):
    """The panel of the document shows a thousand people, and stops."""
    cited = cite(tree)
    link(tree, "media", ACT, source="S9000")
    for one in range(1100):
        key = f"I8{one:04}"
        tree.execute("INSERT INTO person (id) VALUES (?)", (key,))
        query = "INSERT INTO event (id, type) VALUES (?, 'Death')"
        tree.execute(query, (f"E8{one:04}",))
        query = "INSERT INTO participant (event, person) VALUES (?, ?)"
        tree.execute(query, (f"E8{one:04}", key))
        link(tree, "citation", cited, person=key)
    link(tree, "citation", cite(tree), person=ZEPHYR)


def confidential_person(tree):
    tree.execute("UPDATE person SET private = 1 WHERE id = ?", (DONATIEN,))


TIES = [
    *(directly, as_a_witness, by_a_lead, by_its_citation, by_a_name, by_its_source),
    *(as_what_proves_the_document, by_another_page_of_its_source, by_the_family),
    *(by_a_link_that_names_the_father, after_a_crowd, confidential_person),
    *(by_another_entry_for_the_same_file, by_a_copy_of_the_same_file, by_a_note),
    *(by_the_marriage_of_the_parents, by_a_citation_of_that_marriage),
    *(by_a_note_of_the_parents, by_a_note_of_their_marriage, by_a_note_of_a_link),
    *(by_a_note_of_a_citation, by_a_note_of_a_source),
]


def test_who_is_marked_from_their_panel_keeps_their_documents(queue, data, home, act):
    ask(queue, [0, 0, 50, 50])
    asked_for = {"params": {"id": DONATIEN}, "json": {"private": True}}
    queue.put("/api/edit/private", **asked_for).raise_for_status()
    assert ask(queue, status=422) == deciphering.TIED
    assert work(data).endswith("mise de côté.")
    assert only(queue)["why"] == deciphering.TIED and asked(home) == []


@pytest.mark.parametrize("tie", TIES)
def test_what_is_tied_to_who_is_confidential_never_leaves(queue, data, home, act, tie):
    # Refused when it is asked for, and just before it leaves.
    ask(queue, [0, 0, 50, 50])
    write(data, tie)
    assert ask(queue, status=422) == deciphering.TIED
    assert work(data).endswith("mise de côté.")
    assert only(queue)["why"] == deciphering.TIED and asked(home) == []


def name_of(tree, person):
    query = "SELECT given, surname FROM name WHERE person = ?"
    return " ".join(tree.execute(query, (person,)).fetchone())


def by_its_title(tree, name):
    query = "UPDATE media SET title = ? WHERE id = ?"
    tree.execute(query, (f"Acte de {name}", ACT))


def by_the_text_of_a_note(tree, name):
    note(tree, f"En marge, {name}")


def by_a_note_on_its_page(tree, name):
    link(tree, "media", ACT, citation=(cited := cite(tree)))
    query = "INSERT INTO note (id, text) VALUES ('N9000', ?)"
    tree.execute(query, (f"En marge, {name}",))
    link(tree, "note", "N9000", citation=cited)


def by_the_words_of_its_event(tree, name):
    link(tree, "media", ACT, event=happen(tree, description=f"Avec {name}"))


def by_a_note_on_its_event(tree, name):
    link(tree, "media", ACT, event=happen(tree))
    tree.execute("INSERT INTO note (id, text) VALUES ('N9000', ?)", (name,))
    link(tree, "note", "N9000", event="E9900")


def by_a_note_on_its_source(tree, name):
    link(tree, "media", ACT, citation=cite(tree))
    tree.execute("INSERT INTO note (id, text) VALUES ('N9000', ?)", (name,))
    link(tree, "note", "N9000", source="S9000")


def by_the_title_of_its_source(tree, name):
    link(tree, "media", ACT, citation=cite(tree))
    tree.execute("UPDATE source SET title = ? WHERE id = 'S9000'", (f"À {name}",))


@pytest.mark.parametrize(
    "naming",
    [
        *(by_its_title, by_the_text_of_a_note, by_a_note_on_its_page),
        *(by_the_title_of_its_source, by_the_words_of_its_event),
        *(by_a_note_on_its_event, by_a_note_on_its_source),
    ],
)
def test_what_names_somebody_confidential_never_leaves(queue, data, home, act, naming):
    ask(queue)
    write(data, lambda tree: naming(tree, name_of(tree, ZEPHYR)))
    assert ask(queue, status=422) == deciphering.NAMED
    work(data)
    assert only(queue)["why"] == deciphering.NAMED and asked(home) == []


def test_another_file_as_large_is_another_document(queue, data, act):
    def add_it(tree):
        tree.execute("INSERT INTO media (id, path) VALUES ('O9001', 'autre.png')")
        link(tree, "media", "O9001", person=ZEPHYR)

    content = act.read_bytes()
    (act.parent / "autre.png").write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
    write(data, add_it)
    ask(queue)


def test_what_names_somebody_dead_can_leave(queue, data, act):
    write(data, lambda tree: by_its_title(tree, name_of(tree, DONATIEN)))
    ask(queue)


def hide(tree, table, key):
    tree.execute(f"UPDATE {table} SET private = 1 WHERE id = ?", (key,))  # noqa: S608


@pytest.mark.parametrize(
    "what", ["media", "source", "citation", "event", "family", "note", "repository"]
)
def test_what_is_confidential_never_leaves(queue, data, home, act, what):
    def mark(tree):
        link(tree, "media", ACT, citation=(cited := cite(tree)))
        link(tree, "citation", cited, event=happen(tree))
        link(tree, "citation", cited, child=bond(tree, DONATIEN, None))
        note(tree)
        tree.execute("INSERT INTO repository (id, name) VALUES ('R9000', 'x')")
        query = "INSERT INTO source_repository (source, repository) VALUES (?, ?)"
        tree.execute(query, ("S9000", "R9000"))
        keys = {"media": ACT, "source": "S9000", "citation": cited}
        keys |= {"event": "E9900", "family": "F9900"}
        hide(tree, what, (keys | {"note": "N9000", "repository": "R9000"})[what])

    ask(queue)
    write(data, mark)
    assert ask(queue, status=422) == deciphering.PRIVATE
    work(data)
    assert only(queue)["why"] == deciphering.PRIVATE and asked(home) == []


@pytest.mark.parametrize("tie", [directly, by_the_family, by_its_citation])
def test_a_document_of_somebody_alive_is_read(queue, data, home, act, tie):
    """By the choice of the user: only what they marked themselves stays here."""

    def attach(tree):
        reveal(tree)
        tie(tree)
        by_its_title(tree, name_of(tree, ZEPHYR))

    write(data, attach)
    with closing(open_to_read(data)) as tree:
        assert presume(tree)[ZEPHYR].living
    ask(queue)
    assert work(data).endswith("terminée.") and len(asked(home)) == 1


def test_a_recent_document_is_read(queue, data, home, act):
    correct(queue, str(TWO.year - 1))
    ask(queue)
    assert work(data).endswith("terminée.") and len(asked(home)) == 1


def test_a_photo_does_not_leave_until_the_user_says_that_it_is_a_record(
    queue, data, act
):
    write(data, lambda tree: tree.execute("UPDATE media SET title = 'Une photo'"))
    assert ask(queue, status=422) == deciphering.PHOTO
    assert see(queue)["kept"] == deciphering.PHOTO
    correct(queue, kind="acte")
    assert see(queue)["kept"] is None
    ask(queue)


def correct(client, date=None, kind=None):
    where = {"id": ACT}
    if kind:
        said = client.put("/api/edit/document/kind", params=where | {"kind": kind})
        return said.raise_for_status()
    version = client.get("/api/edit/document", params=where).json()["version"]
    said = {"version": version, "date": date}
    client.put("/api/edit/document", params=where, json=said).raise_for_status()


def test_a_document_said_to_be_a_photo_does_not_leave(queue, data, home, act):
    ask(queue)
    correct(queue, kind="photo")
    work(data)
    assert only(queue)["why"] == deciphering.PHOTO and asked(home) == []


def test_the_last_look_is_once_the_image_is_drawn(queue, data, home, act, monkeypatch):
    real = asking.Images.draw

    async def late(*given):
        made = await real(*given)
        write(data, directly)
        return made

    ask(queue)
    monkeypatch.setattr(asking.Images, "draw", late)
    work(data)
    assert only(queue)["why"] == deciphering.TIED and asked(home) == []


def test_only_the_image_that_was_asked_for_leaves(queue, data, home, act):
    ask(queue)
    Image.new("RGB", (100, 80)).save(act)
    work(data)
    said = only(queue)
    assert (said["state"], said["why"]) == ("de_cote", deciphering.CHANGED)
    assert asked(home) == []
    # Asked for again, that of the image that went leaves the list.
    ask(queue)
    assert only(queue)["state"] == "attend"
    act.unlink()
    assert ask(queue, [0, 0, 50, 50], 404) == deciphering.MISSING
    work(data)
    assert only(queue)["why"] == deciphering.MISSING


# What comes back


@pytest.mark.parametrize(
    ("turn", "size", "corner", "place"),
    [
        # The part is the lime corner, then what is under it. Its left half, a tenth
        # of the way down, for who reads it turned.
        (0, (500, 600), "lime", [50, 7.5, 75, 15]),
        (90, (600, 500), "white", [55, 37.5, 60, 75]),
        (180, (500, 600), "white", [75, 60, 100, 67.5]),
        (270, (600, 500), "lime", [90, 0, 95, 37.5]),
    ],
)
def test_the_places_come_back_to_the_upright_image(
    queue, data, act, monkeypatch, turn, size, corner, place
):
    seen = []

    def codex(_, images, *more):
        seen.append(images[0].read_bytes())
        return Ended(End.DONE, answer())

    monkeypatch.setattr(asking, "ask_codex", codex)
    where = {"id": ACT, "degrees": turn}
    queue.put("/api/document/turn", params=where).raise_for_status()
    ask(queue, [50, 0, 100, 75])
    work(data)
    image = Image.open(BytesIO(seen[0]))
    assert image.format == "JPEG" and image.size == size and not image.getexif()
    red, green, blue = image.getpixel((10, 10))
    assert (green > 200, red > 200, blue > 200) == (True, *[corner == "white"] * 2)
    (line,) = only(queue)["acts"][0]["lines"]
    assert line["place"] == place


def test_a_file_that_changed_keeps_its_reading_without_the_places(queue, data, act):
    ask(queue)
    work(data)
    assert only(queue)["same_file"]
    Image.new("RGB", (100, 80)).save(act)
    said = only(queue)
    assert said["acts"] and not said["same_file"]
    act.unlink()
    assert only(queue)["acts"] and not only(queue)["same_file"]


def understand(said):
    return deciphering.understand(said, WHOLE, 0)


@pytest.mark.parametrize(
    "said",
    [
        *(None, [], "x", {}, 3),
        answer(langue=None),
        answer(etat="perdue"),
        answer(etat=None),
        answer(manque=None),
        answer(deux_pages="non"),
        # It says that all was read, and gives nothing.
        answer(actes=[]),
        answer({"texte": " "}, {"texte": ""}),
        answer(actes={}),
        answer(actes=[{"titre": "Acte", "lignes": ""}]),
        answer({"doutes": {}}),
        answer({"haut": True}),
        answer(actes={"titre": "x"}),
        answer({"texte": 3}),
        answer({"texte": "x" * (deciphering.LONGEST + 1)}),
        answer({"haut": "10"}),
        answer({"haut": None}),
        answer({"doutes": ["huit"]}),
        answer({"doutes": [{"lu": "huit"}]}),
        answer({"doutes": LINE["doutes"] * (deciphering.MOST_DOUBTS + 1)}),
        answer(*[{}] * (deciphering.MOST_LINES + 1)),
    ],
)
def test_an_answer_of_another_shape_is_refused(said):
    assert understand(said) is None


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ({"gauche": -500, "droite": 10**400}, [0, 10, 100, 20]),
        ({"gauche": 600}, None),
        ({"haut": 200}, None),
        ({"haut": 1200, "bas": 1300}, None),
        ({"haut": float("nan"), "bas": float("nan")}, None),
    ],
)
def test_a_place_is_in_the_image_or_nowhere(said, place):
    (line,) = understand(answer(said))["acts"][0]["lines"]
    assert line["place"] == place


def test_what_is_read_is_only_text():
    said = answer(
        {
            "texte": " <b>L’an</b>\n mil\u00a0huit\u202e \ud800cent\0 ",
            "doutes": [{"lu": "absent", "autre": ""}],
        }
    )
    (line,) = understand(said)["acts"][0]["lines"]
    assert line["text"] == "<b>L’an</b> mil huit cent"
    # The word is not in the line: the screen has nothing to underline, and says it.
    assert line["doubts"] == [{"read": "absent", "other": ""}]


@pytest.mark.parametrize(
    ("said", "found", "missing"),
    [
        ({"etat": "lue", "manque": "rien"}, "lue", ""),
        ({"etat": "rien_ecrit"}, "vide", ""),
        ({"etat": "illisible"}, "illisible", ""),
        ({"etat": "incomplete", "manque": "la marge"}, "incomplete", "la marge"),
        # Nothing at all is not a part.
        ({"etat": "incomplete", "actes": []}, "illisible", ""),
    ],
)
def test_what_came_of_it_has_a_name(queue, data, act, plan, said, found, missing):
    plan(read={"answer": answer(**said)})
    ask(queue, [10, 20, 60, 70])
    assert work(data).endswith("terminée.")
    one = only(queue)
    assert (one["found"], one["missing"]) == (found, missing)
    assert bool(one["acts"]) == (found in ("lue", "incomplete"))


# When


def test_a_reading_goes_before_the_searches_and_one_at_a_time(queue, data, act, base):
    put(queue, "pace", running=True, start=1, end=6, most=1)
    line = add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    ask(queue)
    ask(queue, [0, 0, 50, 50])
    assert work(data).startswith("Lecture") and work(data).startswith("Lecture")
    # They were not counted among the questions of the night.
    assert not base.execute("SELECT 1 FROM call").fetchone()
    assert work(data).startswith(f"Recherche {line} ")


def test_a_search_is_never_given_what_was_read(queue, data, act, home, plan):
    word = "Zorobabel"
    plan(read={"answer": answer({"texte": word, "traduction": word}, titre=word)})
    ask(queue)
    assert work(data).endswith("terminée.") and word in json.dumps(see(queue))
    put(queue, "pace", running=True, start=1, end=6, most=1)
    add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    calls = [["chercher", {"mots": word}]]
    calls += [["lire", {"numero": one}] for one in (DONATIEN, ACT)]
    plan(calls=calls)
    assert work(data).startswith("Recherche")
    given = (home / "claude.log").read_text()
    answers = json.loads(given)["answers"]
    assert len(answers) == len(calls) and "denied" not in answers
    assert word not in given


def test_claude_reads_while_codex_rests(queue, data, act, home, plan):
    plan(read={"complains": "You've hit your usage limit."})
    ask(queue, [10, 20, 60, 70])
    assert work(data).endswith("reprendra plus tard.")
    said = see(queue)
    assert (said["resting"], only(queue)["failures"]) == (None, 0)
    plan(read={"answer": answer()})
    assert work(data).endswith("terminée.") and len(asked(home)) == 1
    one = only(queue)
    assert (one["model"], one["found"]) == ("claude", "lue")
    assert one["acts"][0]["lines"][0]["place"] == [10, 25, 35, 30]
    # Nothing that says where it is from either.
    given = json.loads((home / "claude.log").read_text())
    assert given["options"]["--system-prompt"] == asking.ACTS
    assert not any(name in json.dumps(given) for name in (SECRET, ACT, DONATIEN))


def test_it_waits_while_both_rest_and_the_searches_stay_as_they_are(
    queue, data, act, home, base, plan, monkeypatch
):
    monkeypatch.setattr(deciphering, "now", lambda: TWO.isoformat())
    ask(queue)
    for model, hours in (("codex", 3), ("claude", 2)):
        until = (TWO + timedelta(hours=hours)).isoformat()
        base.execute("INSERT INTO resting VALUES (?, ?, 'quota')", (model, until))
    assert work(data) == working.STOPPED and asked(home) == []
    # The first of them to come back.
    until = (TWO + timedelta(hours=2)).isoformat()
    assert see(queue)["resting"] == {"until": until, "why": "quota"}
    monkeypatch.setattr(working, "clock", lambda: TWO + timedelta(hours=2, minutes=1))
    assert work(data).endswith("terminée.")
    assert only(queue)["model"] == "claude"


def test_three_failures_set_it_aside_and_the_others_go_first(queue, data, act, plan):
    plan(read={"answer": {"etat": "lue"}})
    failing, other = ask(queue), ask(queue, [0, 0, 50, 50])
    assert work(data) == f"Lecture {failing} : reprendra plus tard."
    said = see(queue)["readings"][1]
    assert said["why"] == "Codex n’a pas donné de réponse utilisable."
    assert (said["state"], said["failures"]) == ("attend", 1)
    plan(read={"answer": answer()})
    assert work(data) == f"Lecture {other} : terminée."
    plan(read={"complains": "stream disconnected"})
    work(data)
    assert work(data) == f"Lecture {failing} : mise de côté."
    said = see(queue)["readings"][1]
    assert said["why"] == "3 échecs de suite : Codex s’est arrêté sur une erreur."
    # It only starts again when the user asks.
    assert work(data) == working.STOPPED
    plan(read={"answer": answer()})
    assert ask(queue) != failing
    assert work(data).endswith("terminée.")
    assert {one["state"] for one in see(queue)["readings"]} == {"lue"}


READS = "SELECT 1 FROM reading WHERE state = 'en_cours'"


def test_removed_while_it_is_read_it_stops(queue, data, act, plan):
    plan(read={"sleeps": 60, "answer": answer()})
    number, began = ask(queue), time.monotonic()
    where = {"id": number}
    remove = during(data, READS, lambda: queue.delete("/api/reading", params=where))
    assert work(data) == f"Lecture {number} : retirée."
    remove.join()
    assert time.monotonic() - began < 40 and see(queue)["readings"] == []


def test_killed_in_the_middle_it_starts_again_but_not_for_ever(queue, data, act, plan):
    plan(read={"sleeps": 60, "answer": answer()})
    ask(queue)
    command = [sys.executable, "-m", "geneacine.cli", "travailler"]
    code = "import sys; from geneacine.cli import main; sys.exit(main(['travailler']))"
    command = [sys.executable, "-c", code]
    for failures in (1, 2, 3):
        with subprocess.Popen(command) as process:  # noqa: S603
            during(data, READS, lambda: process.send_signal(signal.SIGKILL)).join()
        assert only(queue)["state"] == "en_cours"
        with closing(open_application(data)) as base:
            working._tidy(data, base)
        assert only(queue)["failures"] == failures
        assert only(queue)["state"] == ("attend" if failures < 3 else "de_cote")
    why = "3 échecs de suite : la lecture s’est arrêtée d’un coup."
    assert only(queue)["why"] == why


# What stays true


def test_its_number_is_never_given_to_another_document(queue, data, act):
    ask(queue)
    write(data, lambda tree: link(tree, "media", REGISTER, person=DONATIEN))
    assert ACT in _read_cited(data)["media"]


def test_the_page_of_the_invented_family_is_read(queue, data, monkeypatch):
    for _ in range(2):
        add_reading(data)
    (one,) = see(queue, REGISTER)["readings"]
    assert one["same_file"] and one["state"] == "lue" and len(one["acts"]) == 2
    with closing(open_to_read(data)) as tree:
        names = {
            f"{given} {surname}"
            for given, surname in tree.execute("SELECT given, surname FROM name")
        }
    lines = [line for act in one["acts"] for line in act["lines"]]
    said = " ".join(line["text"] for line in lines)
    for name in ("Hilaire Valombre", "Zélie Quatrevignes", "Eulalie Lormerai"):
        assert name in names and name in said
    for line in lines:
        assert all(doubt["read"] in line["text"] for doubt in line["doubts"])
        left, top, right, bottom = line["place"]
        assert 0 <= left < right <= 100 and 0 <= top < bottom <= 100
