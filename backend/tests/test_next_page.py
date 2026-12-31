"""Every page of every document is read without being asked: which one comes next, what
stays out of it, and how the user stops it."""

import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import timedelta

import pytest
from add_research import DONATIEN, REGISTER, add_reading
from PIL import Image
from test_deciphering import READS, answer, asked, link, see
from test_news import write
from test_research import ZEPHYR, add, conceal, put, reveal
from test_working import TWO, during

from geneacine import deciphering, working
from geneacine.application import open_application
from geneacine.captions import PAGE
from geneacine.deciphering import NOT_SHOWN, TIED
from geneacine.working import work

QUARTER = timedelta(minutes=15)
QUOTA = "You've hit your usage limit."


@pytest.fixture
def clock(monkeypatch):
    """A clock that only goes forward when it is told to."""
    now = [TWO]
    monkeypatch.setattr(working, "clock", lambda: now[0])
    monkeypatch.setattr(deciphering, "now", lambda: now[0].isoformat())

    def wait(time=QUARTER):
        now[0] += time

    return wait


@pytest.fixture
def folder(queue, data, tmp_path, monkeypatch, plan, clock):
    """Without the documents of the invented family: only those of the test."""
    folder = tmp_path / "documents"
    folder.mkdir()
    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))

    def empty(tree):
        for table in ("media_link", "citation_link", "note_link"):
            tree.execute(f"DELETE FROM {table} WHERE media IS NOT NULL")  # noqa: S608
        tree.execute("DELETE FROM media")

    write(data, empty)
    # The events of the invented family would take the first turns: see test_sorting.py.
    monkeypatch.setattr(working.sorting, "choose", lambda *given: [])
    plan(read={"answer": answer()})
    run(queue, True)
    return folder


@pytest.fixture
def document(folder, data):
    """One more, of as many pages."""

    def make(key, pages=1, title="Acte", colour="white", **owner):
        name = f"{key}.pdf" if pages > 1 else f"{key}.png"
        # Of another size each: a copy counts with the one it is a copy of.
        size = 200 + sum(map(ord, key)), 300
        images = [Image.new("RGB", size, colour) for _ in range(pages)]
        more = {"save_all": True, "append_images": images[1:]} if pages > 1 else {}
        images[0].save(folder / name, **more)

        def attach(tree):
            query = "INSERT INTO media (id, path, title) VALUES (?, ?, ?)"
            tree.execute(query, (key, name, title))
            if owner:
                link(tree, "media", key, **owner)

        write(data, attach)
        return folder / name

    return make


def run(client, running):
    where = {"params": {"running": running}}
    client.put("/api/reading/all", **where).raise_for_status()


def progress(client):
    said = client.get("/api/reading/all")
    assert said.status_code == 200, said.text
    return said.json()


def apart(client):
    found = progress(client)["apart"]
    return {kind: [one["id"] for one in some] for kind, some in found.items()}


def pages(base, *states):
    """What was read, or tried, in this order."""
    return [
        (row["media"], row["page"])
        for row in base.execute("SELECT * FROM reading ORDER BY id")
        if not states or row["state"] in states
    ]


# Which one comes next


def test_every_page_is_read_without_being_asked(queue, data, base, clock, document):
    document("O1", pages=3)
    document("O2")
    assert progress(queue) | {"minutes": 0} == {
        "running": True,
        "resting": None,
        "minutes": 0,
        "read": 0,
        "waiting": 2,
        "apart": {},
    }
    for _ in range(4):
        assert work(data).endswith("terminée.")
        clock()
    # The first page of each before the second one of any.
    assert pages(base, "lue") == [("O1", 1), ("O2", 1), ("O1", 2), ("O1", 3)]
    assert work(data) == working.STOPPED
    found = progress(queue)
    assert (found["read"], found["waiting"], found["apart"]) == (2, 0, {})
    # One that is added tomorrow comes by itself.
    document("O3")
    assert progress(queue)["waiting"] == 1
    assert work(data).endswith("terminée.") and pages(base)[-1] == ("O3", 1)
    (one,) = see(queue, "O3")["readings"]
    assert (
        one["automatic"]
        and one["model"] == "codex"
        and one["part"] == [0, 0, *[100] * 2]
    )


def test_one_page_every_quarter_of_an_hour(queue, data, base, home, clock, document):
    for key in ("O1", "O2", "O3"):
        document(key)
    work(data)
    clock(QUARTER - timedelta(seconds=1))
    assert work(data) == working.STOPPED and len(asked(home)) == 1
    clock(timedelta(seconds=1))
    assert work(data).endswith("terminée.") and len(asked(home)) == 2


def test_what_the_user_asks_for_goes_first_and_does_not_wait(
    queue, data, base, clock, document
):
    for key in ("O1", "O2"):
        document(key, pages=2)
    work(data)
    said = {"document": "O2", "part": [0, 0, 50, 50], "page": 2}
    queue.post("/api/reading", json=said).raise_for_status()
    # At once, and even when the others are stopped.
    run(queue, False)
    assert work(data).endswith("terminée.") and pages(base)[-1] == ("O2", 2)
    run(queue, True)
    # A part is not the page: it is still to be read.
    for _ in range(3):
        clock()
        work(data)
    assert pages(base)[2:] == [("O2", 1), ("O1", 2), ("O2", 2)]


def test_the_searches_and_the_readings_take_turns(queue, data, base, clock, document):
    for key in ("O1", "O2", "O3"):
        document(key)
    put(queue, "pace", running=True, start=1, end=6, most=5)
    for name in ("Un", "Deux", "Trois"):
        add(queue, f"{name} : les parents de Donatien Tisserel", DONATIEN)
    done = []
    for _ in range(6):
        done.append(work(data).split()[0])
        # As the timer: every five minutes.
        clock(timedelta(minutes=5))
    assert done[0] == "Lecture" and done[3] == "Lecture", done
    assert done[1] == done[2] == "Recherche", done


def test_a_slow_reading_does_not_take_the_place_of_a_search(
    queue, data, clock, document, monkeypatch
):
    document("O1")
    document("O2")
    put(queue, "pace", running=True, start=1, end=6, most=5)
    add(queue, "Les parents de Donatien Tisserel", DONATIEN)
    real = working.asking.decipher
    monkeypatch.setattr(
        working.asking, "decipher", lambda *given: (clock(2 * QUARTER), real(*given))[1]
    )
    assert work(data).startswith("Lecture")
    assert work(data).startswith("Recherche")


def test_a_file_that_changes_is_read_again(queue, data, base, clock, document):
    file = document("O1")
    work(data)
    clock()
    assert work(data) == working.STOPPED
    Image.new("RGB", (640, 480), "white").save(file)
    assert progress(queue)["waiting"] == 1
    assert work(data).endswith("terminée.")
    # In the place of the other one.
    assert pages(base) == [("O1", 1)] and see(queue, "O1")["readings"][0]["same_file"]


def test_replacing_a_file_can_preserve_its_size_and_date(queue, data, clock, document):
    file = document("O1")
    original = file.read_bytes()
    file.write_bytes(original + b"1")
    work(data)
    clock()
    before = file.stat()
    # A PNG accepts trailing bytes. Change one without changing the length.
    file.write_bytes(original + b"2")
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert progress(queue)["waiting"] == 1


def test_a_refused_request_does_not_prevent_later_automatic_reading(
    queue, data, home, document
):
    document("O1")
    where = {"id": "O1", "kind": "photo"}
    said = {"document": "O1", "part": [0, 0, 100, 100]}
    queue.post("/api/reading", json=said).raise_for_status()
    queue.put("/api/edit/document/kind", params=where).raise_for_status()
    assert work(data).endswith("mise de côté.")
    assert not asked(home)
    before = {"id": "O1", "before": "photo"}
    queue.put("/api/edit/document/kind", params=before).raise_for_status()
    assert work(data).endswith("terminée.")
    assert progress(queue)["read"] == 1


def test_removing_a_page_between_selection_and_start_is_final(
    queue, data, home, base, document
):
    document("O1")
    number, model = working._next_reading(data, base)
    queue.delete("/api/reading", params={"id": number}).raise_for_status()
    assert working._decipher(data, base, number, model) is None
    work(data)
    assert not asked(home)
    assert pages(base, "de_cote") == [("O1", 1)]


# What stays out of it


def test_only_what_the_user_keeps_a_photo_or_a_broken_file_is_left(
    queue, data, base, home, clock, document, folder
):
    # He is only presumed alive: his documents are read, those of who is marked are not.
    document("O1", person=ZEPHYR)
    document("O2", title="Une photo")
    (folder / "O3.png").write_bytes(b"not an image")
    (folder / "O4.pdf").write_bytes(b"%PDF-1.7 not a document")
    rows = [("O3", "O3.png"), ("O4", "O4.pdf"), ("O5", "O5.png")]
    query = "INSERT INTO media (id, path, title) VALUES (?, ?, 'Acte')"
    write(data, lambda tree: tree.executemany(query, rows))
    document("O6")
    kept = {"photo": ["O2"], "private": ["O1"], "closed": ["O5"]}
    assert apart(queue) == kept and progress(queue)["waiting"] == 3
    for _ in range(4):
        work(data)
        clock()
    assert pages(base, "lue") == [("O6", 1)] and len(asked(home)) == 1
    found = progress(queue)
    assert apart(queue) == kept | {"closed": ["O3", "O4", "O5"]}
    assert (found["read"], found["waiting"]) == (1, 0)
    assert found["apart"]["private"][0]["why"] == TIED
    assert found["apart"]["closed"][0]["why"] == NOT_SHOWN
    # Nothing is kept of a refusal: it is over as soon as its reason is.
    write(data, reveal)
    where = {"id": "O2", "kind": "acte"}
    queue.put("/api/edit/document/kind", params=where).raise_for_status()
    assert progress(queue)["waiting"] == 2
    for _ in range(2):
        assert work(data).endswith("terminée.")
        clock()
    assert progress(queue)["read"] == 3 and "private" not in apart(queue)


def test_what_is_marked_just_before_it_leaves_stays(
    queue, data, base, home, clock, document, monkeypatch
):
    document("O1", person=ZEPHYR)
    write(data, reveal)
    real = working.asking.Images.draw

    async def late(*given):
        made = await real(*given)
        mark = "UPDATE person SET private = 1 WHERE id = ?"
        write(data, lambda tree: tree.execute(mark, (ZEPHYR,)))
        return made

    monkeypatch.setattr(working.asking.Images, "draw", late)
    work(data)
    assert asked(home) == [] and pages(base) == []
    assert apart(queue) == {"private": ["O1"]}


@pytest.mark.parametrize("asked_for", [False, True])
def test_a_mark_stops_the_one_that_is_read(
    queue, data, base, clock, document, plan, asked_for
):
    """Whoever it is: somebody can be on the image and nothing in the tree says it."""
    document("O1")
    if asked_for:
        run(queue, False)
        said = {"document": "O1", "part": [0, 0, 100, 100]}
        queue.post("/api/reading", json=said).raise_for_status()
    plan(read={"sleeps": 60, "answer": answer()})
    write(data, reveal)
    began = time.monotonic()

    def mark():
        said = {"params": {"id": ZEPHYR}, "json": {"private": True}}
        queue.put("/api/edit/private", **said).raise_for_status()

    marking = during(data, READS, mark)
    assert work(data).endswith("reprendra plus tard.")
    marking.join()
    assert time.monotonic() - began < 40
    (row,) = base.execute("SELECT * FROM reading").fetchall()
    # Nobody is to blame, and it is looked at again before it leaves.
    assert (row["state"], row["failures"]) == ("attend", 0)


# How it stops, and goes on


def test_the_user_stops_it_and_starts_it_again(
    queue, data, base, clock, document, plan
):
    document("O1")
    plan(read={"sleeps": 60, "answer": answer()})
    pause = during(data, READS, lambda: run(queue, False))
    assert work(data).endswith("reprendra plus tard.")
    pause.join()
    assert not progress(queue)["running"] and progress(queue)["waiting"] == 1
    clock()
    assert work(data) == working.STOPPED
    plan(read={"answer": answer()})
    run(queue, True)
    # The same one goes on.
    assert work(data).endswith("terminée.") and pages(base) == [("O1", 1)]


def only_models(home, **said):
    for name, read in said.items():
        (home / f"{name}.json").write_text(json.dumps({"read": read}))


def test_one_goes_on_when_the_other_has_no_quota_left_and_nothing_is_read_twice(
    queue, data, base, home, clock, document
):
    for key in ("O1", "O2"):
        document(key)
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}
    refused = {"type": "result", "is_error": True, "api_error_status": 429}
    only_models(home, codex={"complains": QUOTA}, claude={"answer": answer()})
    for _ in range(2):
        work(data)
        clock()
    assert pages(base, "lue") == [("O1", 1)]
    only_models(home, claude={"says": [limit, refused], "code": 1})
    work(data)
    found = progress(queue)
    assert found["resting"]["why"] == "quota" and found["waiting"] == 1
    clock()
    calls = len(asked(home))
    assert work(data) == working.STOPPED and len(asked(home)) == calls
    # Both are back.
    clock(timedelta(hours=2))
    only_models(home, codex={"answer": answer()})
    assert work(data).endswith("terminée.")
    assert pages(base) == [("O1", 1), ("O2", 1)] and progress(queue)["read"] == 2
    models = [row["model"] for row in base.execute("SELECT model FROM reading")]
    assert models == ["claude", "codex"]


def test_what_fails_goes_after_the_others_then_is_set_aside(
    queue, data, base, clock, document, plan
):
    document("O1")
    document("O2")
    plan(read={"answer": answer(actes=[])})
    work(data)
    clock()
    plan(read={"answer": answer()})
    work(data)
    assert pages(base, "lue") == [("O2", 1)]
    plan(read={"answer": answer(actes=[])})
    for _ in range(2):
        clock()
        work(data)
    (one,) = progress(queue)["apart"]["failed"]
    assert one["id"] == "O1" and one["why"].startswith("3 échecs de suite : Codex")
    clock()
    assert work(data) == working.STOPPED


def test_what_the_user_removes_does_not_come_back_by_itself(
    queue, data, base, home, clock, document
):
    document("O1", pages=2)
    work(data)
    (one,) = see(queue, "O1")["readings"]
    queue.delete("/api/reading", params={"id": one["id"]}).raise_for_status()
    said = see(queue, "O1")
    assert (said["readings"], said["removed"]) == ([], [1])
    assert queue.delete("/api/reading", params={"id": one["id"]}).status_code == 404
    clock()
    work(data)
    clock()
    assert work(data) == working.STOPPED and len(asked(home)) == 2
    assert pages(base, "lue") == [("O1", 2)] and progress(queue)["read"] == 1
    # Unless it is asked for.
    said = {"document": "O1", "part": [0, 0, 100, 100]}
    queue.post("/api/reading", json=said).raise_for_status()
    assert work(data).endswith("terminée.")
    assert len(see(queue, "O1")["readings"]) == 2 and see(queue, "O1")["removed"] == []


def test_the_twenty_places_are_for_what_the_user_asks(
    queue, data, document, monkeypatch, plan
):
    monkeypatch.setattr(deciphering, "WAITING", 1)
    document("O1")
    plan(read={"complains": QUOTA})
    work(data)
    said = {"document": "O1", "part": [0, 0, 50, 50]}
    queue.post("/api/reading", json=said).raise_for_status()
    # The one that waits by itself is then theirs: it goes first, and takes no place.
    whole = said | {"part": [0, 0, 100, 100]}
    queue.post("/api/reading", json=whole).raise_for_status()
    assert [one["automatic"] for one in see(queue, "O1")["readings"]] == [False] * 2


def test_a_day_of_real_use(queue, data, base, home, clock, document, folder):
    """Nothing is asked twice, nothing is lost, and the rest waits for its reason."""
    good, tired = {"answer": answer()}, {"complains": QUOTA}
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}
    refused = {"type": "result", "is_error": True, "api_error_status": 429}
    document("O1", pages=2)
    file = document("O2")
    document("O3")
    document("O4", title="Une photo")
    document("O5", person=ZEPHYR)
    (folder / "O6.png").write_bytes(b"not an image")
    row = "INSERT INTO media (id, path, title) VALUES ('O6', 'O6.png', 'Acte')"
    write(data, lambda tree: tree.execute(row))

    def turns(many):
        for _ in range(many):
            work(data)
            clock()

    only_models(home, codex=good, claude=good)
    turns(1)
    # Codex has no quota left, then neither has Claude.
    only_models(home, codex=tired, claude=good)
    turns(2)
    assert pages(base, "lue") == [("O1", 1), ("O2", 1)]
    only_models(home, codex=tired, claude={"says": [limit, refused], "code": 1})
    turns(1)
    assert progress(queue)["resting"]["why"] == "quota"
    # Paused: only what the user asks for is read, once the quotas are back.
    run(queue, False)
    clock(timedelta(hours=3))
    only_models(home, codex=good, claude=good)
    turns(2)
    assert len(pages(base, "lue")) == 2
    said = {"document": "O3", "part": [0, 0, 100, 100]}
    queue.post("/api/reading", json=said).raise_for_status()
    # Meanwhile one is added, and the file of another is replaced.
    document("O7")
    Image.new("RGB", (777, 333), "red").save(file)
    turns(2)
    assert pages(base, "lue") == [("O1", 1), ("O2", 1), ("O3", 1)]
    calls = len(asked(home))
    run(queue, True)
    turns(6)
    # The new file, the new document and the second page: each of them once.
    assert len(asked(home)) == calls + 3
    assert sorted(pages(base, "lue")) == [
        ("O1", 1),
        ("O1", 2),
        ("O2", 1),
        ("O3", 1),
        ("O7", 1),
    ]
    assert all(one["same_file"] for one in see(queue, "O2")["readings"])
    kept = {"photo": ["O4"], "private": ["O5"], "closed": ["O6"]}
    assert apart(queue) == kept
    # The reading that is removed stays so.
    (one,) = see(queue, "O7")["readings"]
    queue.delete("/api/reading", params={"id": one["id"]}).raise_for_status()
    turns(2)
    found = progress(queue)
    assert (found["read"], found["waiting"]) == (3, 0)
    assert apart(queue) == kept | {"removed": ["O7"]}
    assert len(asked(home)) == calls + 3


def test_marked_between_two_pages_the_next_one_waits_for_the_mark_to_go(
    queue, data, base, home, clock, document
):
    write(data, reveal)
    document("O1", pages=2, person=ZEPHYR)
    work(data)
    clock()
    write(data, conceal)
    work(data)
    clock()
    assert len(asked(home)) == 1 and apart(queue) == {"private": ["O1"]}
    # What was read is still there for the user.
    assert len(see(queue, "O1")["readings"]) == 1
    write(data, reveal)
    work(data)
    assert pages(base, "lue") == [("O1", 1), ("O1", 2)] and len(asked(home)) == 2


def test_landmarks_of_a_page_turned_while_it_is_read_in_parts(
    queue, data, clock, document, plan
):
    """Each stays on its own line of the upright image."""
    document("O1")

    def turn(degrees):
        where = {"params": {"id": "O1", "degrees": degrees}}
        queue.put("/api/document/turn", **where).raise_for_status()

    turn(90)
    plan(read={"answer": answer(etat="incomplete", manque="le bas")})
    work(data)
    turn(0)
    for name in ("la date", "les témoins", "la signature"):
        clock()
        line = {"texte": f"Ici {name}", "repere": name, "gauche": 0, "droite": 1000}
        plan(read={"answer": answer(line | {"haut": 450, "bas": 550})})
        work(data)
    (one,) = see(queue, "O1")["readings"]
    lines = [line for act in one["acts"] for line in act["lines"]]
    assert [(line["text"], line["landmark"]) for line in lines] == [
        (f"Ici {name}", name) for name in ("la date", "les témoins", "la signature")
    ]
    # Turned by a quarter, the top of the page is the left of the upright image.
    assert [line["place"] for line in lines] == [
        [0, 45, 38, 55],
        [31, 45, 69, 55],
        [62, 45, 100, 55],
    ]


# A page that is too dense


def test_a_dense_page_is_read_in_parts_and_is_one_text(
    queue, data, base, home, clock, document, plan
):
    document("O1")
    plan(read={"answer": answer(etat="incomplete", manque="le bas")})
    assert work(data).endswith("reprendra plus tard.")
    assert progress(queue)["waiting"] == 1
    for word, top in (("Un", 100), ("Deux", 500), ("Trois", 800)):
        clock()
        line = {"texte": word, "haut": top, "bas": top + 50}
        plan(read={"answer": answer(line)})
        said = work(data)
    assert said.endswith("terminée.") and len(asked(home)) == 4
    # Each part is another image.
    assert len({one["images"][0] for one in asked(home)}) >= 2
    (one,) = see(queue, "O1")["readings"]
    lines = [line for act in one["acts"] for line in act["lines"]]
    assert [line["text"] for line in lines] == ["Un", "Deux", "Trois"]
    tops = [line["place"][1] for line in lines]
    assert tops == sorted(tops) and tops[-1] > 90
    assert (one["found"], one["missing"], one["part"]) == ("lue", "", [0, 0, 100, 100])


def test_what_was_read_of_a_dense_page_is_kept_when_its_parts_fail(
    queue, data, clock, document, plan
):
    document("O1")
    plan(read={"answer": answer(etat="incomplete", manque="le bas")})
    work(data)
    plan(read={"answer": {}})
    for _ in range(3):
        clock()
        work(data)
    (one,) = see(queue, "O1")["readings"]
    assert (one["state"], one["found"], one["missing"]) == (
        "lue",
        "incomplete",
        "le bas",
    )
    assert apart(queue) == {"partial": ["O1"]}


# What was there before


BEFORE = """
CREATE TABLE reading (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    media TEXT NOT NULL,
    digest TEXT NOT NULL,
    page INTEGER NOT NULL,
    x1 REAL NOT NULL,
    y1 REAL NOT NULL,
    x2 REAL NOT NULL,
    y2 REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'attend' CHECK (
        state IN ('attend', 'en_cours', 'lue', 'de_cote')
    ),
    failures INTEGER NOT NULL DEFAULT 0,
    why TEXT NOT NULL DEFAULT '',
    read_at TEXT,
    said TEXT CHECK (json_valid(said)),
    CHECK ((state = 'lue') = (said IS NOT NULL))
) STRICT;
"""
LINES = [{"text": "L’an", "translation": "", "place": None, "doubts": []}]


def test_the_readings_and_the_requests_of_before_are_still_there(tmp_path):
    file = tmp_path / "application.sqlite"
    some = {"language": "français", "acts": [{"title": "Acte", "lines": LINES}]}
    rows = [
        ("O1", "lue", "", json.dumps(some)),
        ("O2", "lue", "", json.dumps(some | {"acts": []})),
        ("O3", "attend", "Codex s’est arrêté sur une erreur.", None),
        # Refused by a rule that is lifted: they are looked at again.
        ("O4", "de_cote", "Ce document est lié à une personne présumée vivante", None),
        ("O5", "de_cote", "Ce document a une date de moins de 110 ans, ou", None),
        ("O6", "de_cote", "Avant votre correction, ce document passait", None),
        ("O7", "de_cote", "3 échecs de suite : Codex s’est arrêté.", None),
    ]
    with closing(sqlite3.connect(file, autocommit=True)) as old:
        old.executescript(BEFORE)
        old.executemany(
            "INSERT INTO reading (made_at, digest, page, x1, y1, x2, y2, media, state,"
            " why, said) VALUES ('', '', 1, 0, 0, 100, 100, ?, ?, ?, ?)",
            rows,
        )
    for _ in range(2):
        with closing(open_application(tmp_path)) as base:
            base.row_factory = sqlite3.Row
            found = {
                row["media"]: dict(row) for row in base.execute("SELECT * FROM reading")
            }
            assert deciphering.is_running(base)
    assert [found[f"O{n}"]["found"] for n in (1, 2, 3)] == ["lue", "illisible", None]
    assert json.loads(found["O1"]["said"]) == some and found["O1"]["model"] == "codex"
    states = [found[f"O{n}"]["state"] for n in range(3, 8)]
    assert states == ["attend"] * 4 + ["de_cote"] and found["O4"]["why"] == ""
    assert not any(row["automatic"] or row["removed"] for row in found.values())


def test_the_invented_family_is_read_whole(queue, data, base, clock, plan):
    """All of its documents, those of the living too."""
    plan(read={"answer": answer()})
    add_reading(data)
    write(data, reveal)
    run(queue, True)
    for _ in range(progress(queue)["waiting"] + 2):
        work(data)
        clock()
    found, left = progress(queue), apart(queue)
    assert found["waiting"] == 0 and left["closed"] == ["O0005"]
    assert set(left) == {"closed", "photo"}
    assert found["read"] == 12 - 1 - len(left["photo"])
    # The page that was read before is not read again.
    assert pages(base).count((REGISTER, 1)) == 1
    # Its booklet has two pages.
    assert ("O0004", 2) in pages(base, "lue")


def test_looking_at_it_writes_nothing(queue, data, document):
    document("O1", pages=2)
    before = (data / "application.sqlite").read_bytes()
    progress(queue)
    see(queue, "O1")
    assert (data / "application.sqlite").read_bytes() == before


def test_reading_queries_use_covering_indexes(base):
    plans = [
        " ".join(
            row[3]
            for row in base.execute(
                "EXPLAIN QUERY PLAN SELECT media, digest, page, state, found,"  # noqa: S608
                f" removed, why FROM reading WHERE {PAGE} ORDER BY id"
            )
        ),
        " ".join(
            row[3]
            for row in base.execute(
                "EXPLAIN QUERY PLAN SELECT failures, id, media, digest FROM reading"
                " WHERE automatic AND state = 'attend'"
            )
        ),
    ]
    assert all("COVERING INDEX" in plan for plan in plans), plans


def test_a_replaced_file_does_not_waste_a_turn_on_a_stale_retry(
    queue, data, clock, document, plan
):
    file = document("O1")
    plan(read={"complains": QUOTA})
    work(data)
    clock(timedelta(hours=2))
    Image.new("RGB", (640, 480), "blue").save(file)
    plan(read={"answer": answer()})
    assert work(data).endswith("terminée.")
    (one,) = see(queue, "O1")["readings"]
    assert one["state"] == "lue" and one["same_file"]
    assert progress(queue)["read"] == 1
