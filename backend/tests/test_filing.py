"""What the user corrects of a document, and the photos that they delete."""

import errno
import gzip
import os
import shutil
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest
from build_family import FAMILY, MEDIA
from test_editing import done, no_copy, preview, refused, take_back  # noqa: F401
from test_news import records, write
from test_portraits import choose, everything, face, phone, send

from geneacine import bin as bins
from geneacine import portraits
from geneacine.app import create_app
from geneacine.documents import ADDED
from geneacine.importing import import_gramps
from geneacine.proposal import as_json, read_date
from geneacine.records import differences
from geneacine.tree import go_back, list_copies, open_tree
from geneacine.working import work

ADA, BOB = "I0008", "I0009"
LEFT = (20, 22, 36, 46)
# The wedding picture is dated by its event, the booklet by nothing but its name.
WEDDING, GROUP = "La noce sort", "O0001"


@pytest.fixture
def demo(client, data, ready):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    # Nothing is read by itself meanwhile.
    client.put("/api/reading/all", params={"running": False}).raise_for_status()
    return client


@pytest.fixture
def photo(demo):
    """Sent for one, and the portrait of two."""
    key = send(demo, ADA, phone()).json()["id"]
    for person in (ADA, BOB):
        done(choose(demo, person, key, LEFT))
    return key


def form(client, key):
    return done(client.get("/api/edit/document", params={"id": key}))


def ask(client, method, key, path="", **said):
    asked = {"id": key, "version": form(client, key)["version"]} | said
    return client.request(method, f"/api/edit/document{path}", params=asked)


def say_date(client, key, date, **said):
    asked = {"version": form(client, key)["version"], "date": date} | said
    return client.put("/api/edit/document", params={"id": key}, json=asked)


def say_kind(client, key, **said):
    return client.put("/api/edit/document/kind", params={"id": key} | said)


def shown(client, key):
    """In the gallery and in the viewer, that say the same."""
    said = client.get("/api/document", params={"id": key}).json()
    every = client.get("/api/documents").json()["documents"]
    (one,) = [one for one in every if one["id"] == key]
    names = ("kind", "date", "dated", "from", "to")
    assert [one[name] for name in names] == [said[name] for name in names]
    return {name: one[name] for name in names}


def files(data, folder):
    return [one.name for one in (data / folder).glob("*")]


def named(client, start):
    every = client.get("/api/documents").json()["documents"]
    return next(one["id"] for one in every if one["title"].startswith(start))


# What it is


def test_the_type_is_the_one_that_the_user_said(demo, data):
    before = records(data)
    assert shown(demo, GROUP)["kind"] == "photo"
    assert say_kind(demo, GROUP, kind="lieu").status_code == 204
    assert shown(demo, GROUP)["kind"] == "lieu"
    said = form(demo, GROUP)
    assert (said["kind"], said["automatic"]) == ("lieu", "photo")
    import_gramps(data, FAMILY)
    assert shown(demo, GROUP)["kind"] == "lieu"
    # Taken back to the one before, then to what is worked out.
    assert say_kind(demo, GROUP, kind="acte", before="lieu").status_code == 204
    assert say_kind(demo, GROUP, kind="lieu", before="acte").status_code == 204
    assert say_kind(demo, GROUP, before="lieu").status_code == 204
    assert (shown(demo, GROUP)["kind"], form(demo, GROUP)["kind"]) == ("photo", None)
    assert differences(before, records(data)) == {}


def test_a_type_said_on_another_device_is_not_overwritten(demo):
    say_kind(demo, GROUP, kind="lieu")
    said = refused(say_kind(demo, GROUP, kind="acte"), 409)
    assert (said["now"]["kind"], said["yours"]) == ("lieu", {"kind": "acte"})
    # Sent twice, it is no conflict.
    assert say_kind(demo, GROUP, kind="lieu").status_code == 204
    assert say_kind(demo, GROUP, kind="film").status_code == 422
    assert say_kind(demo, "O9999", kind="acte").status_code == 404


# Its date


def test_only_the_date_of_the_document_changes(demo, data):
    key = named(demo, WEDDING)
    assert shown(demo, key)["dated"] == "event"
    before = records(data)
    undo = done(say_date(demo, key, "vers 1961"))["undo"]
    assert shown(demo, key) == {
        "kind": "photo",
        "date": "vers 1961",
        "dated": "document",
        "from": "1951-01-01",
        "to": "1971-12-31",
    }
    assert [*differences(before, records(data))] == ["media"]
    # The user is told what they changed.
    (one,) = demo.get("/api/news").json()["yours"][0]["lines"]
    assert one["changes"] == [{"what": "date", "before": "", "after": "vers 1961"}]
    import_gramps(data, FAMILY)
    assert shown(demo, key)["date"] == "vers 1961"
    assert take_back(demo, undo).status_code == 204
    assert differences(before, records(data)) == {}


def test_going_back_gives_the_date_of_the_import(demo, data):
    def date(tree):
        tree.execute(
            "UPDATE media SET date = ?, date_min = '1893-01-01',"
            " date_max = '1893-12-31' WHERE id = 'O0001'",
            (as_json(read_date("1893")),),
        )

    write(data, date, who="import")
    before = records(data)
    for said in ("1900", "1910", ""):
        done(say_date(demo, GROUP, said))
    now = form(demo, GROUP)
    assert (now["date"], now["first_date"], now["corrected"]) == ("", "1893", True)
    done(say_date(demo, GROUP, None))
    assert not form(demo, GROUP)["corrected"]
    assert differences(before, records(data)) == {}


def test_a_date_is_refused_when_it_is_not_understood_or_late(demo, data):
    refused(say_date(demo, GROUP, "un jour"), 422, "pas comprise")
    old = form(demo, GROUP)["version"]
    done(say_date(demo, GROUP, "1960"))
    said = refused(say_date(demo, GROUP, "1970", version=old), 409)
    assert (said["now"]["date"], said["yours"]) == ("1960", {"date": "1970"})
    assert say_date_of_nothing(demo).status_code == 404


def say_date_of_nothing(client):
    asked = {"version": "x", "date": "1900"}
    return client.put("/api/edit/document", params={"id": "O9999"}, json=asked)


# Off one panel


def test_a_document_leaves_one_panel_and_stays_in_the_tree(demo, data, photo):
    before = records(data)
    (ada, bob) = form(demo, photo)["people"]
    assert (ada["id"], ada["own"], ada["portrait"], ada["stays"]) == (ADA, 1, 1, False)
    undo = done(ask(demo, "DELETE", photo, "/person", person=ADA))["undo"]
    assert [one["id"] for one in form(demo, photo)["people"]] == [BOB]
    # The portrait goes too: it would keep the photo on the panel.
    known = demo.get("/api/person", params={"id": ADA}).json()
    assert "portrait" not in known
    assert photo not in [one["id"] for one in known["documents"]]
    assert files(data, ADDED) and not files(data, bins.BIN)
    (one,) = demo.get("/api/news").json()["yours"][0]["lines"]
    assert (one["state"], one["person"]["id"]) == ("unlinked", ADA)
    refused(ask(demo, "DELETE", photo, "/person", person=ADA), 404)
    # A portrait alone that is taken away is not a document off a panel.
    assert demo.delete("/api/portrait", params={"person": BOB}).status_code == 204
    (one,) = demo.get("/api/news").json()["yours"][0]["lines"]
    assert one["state"] != "unlinked"
    assert take_back(demo, demo.get("/api/news").json()["yours"][0]["id"]).is_success
    assert take_back(demo, undo).status_code == 204
    assert differences(before, records(data)) == {}
    # An original too: only its link goes, and an import does not bring it back.
    original = everything(MEDIA)
    person = next(one for one in form(demo, GROUP)["people"] if one["own"])["id"]
    done(ask(demo, "DELETE", GROUP, "/person", person=person))
    import_gramps(data, FAMILY)
    assert not any(
        one["own"] for one in form(demo, GROUP)["people"] if one["id"] == person
    )
    assert everything(MEDIA) == original


# Deleted


def test_a_deleted_photo_comes_back_exactly(demo, data, photo):
    say_kind(demo, photo, kind="lieu")
    demo.put("/api/document/turn", params={"id": photo, "degrees": 90})
    before, (name,) = records(data), files(data, ADDED)
    content = (data / ADDED / name).read_bytes()
    seen = face(demo, BOB).tobytes()
    told = form(demo, photo)
    assert told["sent"]
    assert [(one["id"], one["portrait"]) for one in told["people"]] == [
        (ADA, True),
        (BOB, True),
    ]
    undo = done(ask(demo, "DELETE", photo))["undo"]
    assert demo.get("/api/document", params={"id": photo}).status_code == 404
    for person in (ADA, BOB):
        gone = demo.get("/api/portrait/image", params={"person": person})
        assert gone.status_code == 404
    assert (files(data, ADDED), files(data, bins.BIN)) == ([], [name])
    assert (data / bins.BIN).stat().st_mode & 0o777 == 0o700
    (one,) = demo.get("/api/news").json()["yours"][0]["lines"]
    assert (one["state"], one["what"]) == ("removed", "media")

    assert not preview(demo, undo)["stops"]
    assert take_back(demo, undo).status_code == 204
    assert differences(before, records(data)) == {}
    assert (files(data, ADDED), files(data, bins.BIN)) == ([name], [])
    assert (data / ADDED / name).read_bytes() == content
    assert face(demo, BOB).tobytes() == seen
    said = demo.get("/api/document", params={"id": photo}).json()
    assert (said["kind"], said["turn"]) == ("lieu", 90)


def test_the_news_name_each_person_once_for_a_deleted_photo(demo, photo):
    # Ada has it twice: sent for her, and her portrait is framed in it.
    done(ask(demo, "DELETE", photo))
    (one,) = demo.get("/api/news").json()["yours"][0]["lines"]
    assert [who["id"] for who in (one["person"], *one["others"])] == [ADA, BOB]


def test_an_original_is_never_deleted(demo, data):
    before, original = records(data), everything(MEDIA)
    assert not form(demo, GROUP)["sent"]
    refused(ask(demo, "DELETE", GROUP), 422, "vos fichiers")
    # Nor what an import says to be beside the tree.
    path = f"{ADDED}/{'0' * 64}.jpg"
    write(
        data,
        lambda tree: tree.execute(
            "INSERT INTO media (id, handle, path) VALUES ('O9000', '_x', ?)", (path,)
        ),
    )
    refused(ask(demo, "DELETE", "O9000"), 422, "vos fichiers")
    assert everything(MEDIA) == original
    assert [*differences(before, records(data))] == ["media"]


def test_what_was_shown_must_still_be_true(demo, photo):
    old = form(demo, photo)["version"]
    done(choose(demo, "I0007", photo, LEFT))
    said = refused(ask(demo, "DELETE", photo, version=old), 409)
    assert "I0007" in [one["id"] for one in said["now"]["people"]]
    assert form(demo, photo)


def test_deleting_a_photo_requires_the_names_that_are_shown_now(demo, data, photo):
    old = form(demo, photo)["version"]
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE name SET given = 'Lise' WHERE person = ?", (ADA,)
        ),
    )
    said = refused(ask(demo, "DELETE", photo, version=old), 409)
    assert any(one["given"] == "Lise" for one in said["now"]["people"])
    assert files(data, ADDED) and not files(data, bins.BIN)


def test_taking_back_the_sending_goes_through_the_bin(demo, data):
    send(demo, ADA, phone())
    (name,) = files(data, ADDED)
    undo = demo.get("/api/news").json()["yours"][0]["id"]
    assert take_back(demo, undo).status_code == 204
    assert (files(data, ADDED), files(data, bins.BIN)) == ([], [name])
    # Sent again, it is there once.
    assert send(demo, ADA, phone()).status_code == 200
    assert (files(data, ADDED), files(data, bins.BIN)) == ([name], [])


def test_a_file_that_another_document_has_does_not_move(demo, data, photo):
    (name,) = files(data, ADDED)
    write(
        data,
        lambda tree: tree.execute(
            "INSERT INTO media (id, handle, path) VALUES ('O9000', '_x', ?)",
            (f"{ADDED}/{name}",),
        ),
    )
    done(ask(demo, "DELETE", photo))
    assert (files(data, ADDED), files(data, bins.BIN)) == ([name], [])


def test_a_photo_whose_file_is_missing_can_go_and_come_back(demo, data, photo):
    (name,) = files(data, ADDED)
    (data / ADDED / name).unlink()
    before = records(data)
    undo = done(ask(demo, "DELETE", photo))["undo"]
    assert take_back(demo, undo).status_code == 204
    assert differences(before, records(data)) == {}


def test_stopped_between_the_tree_and_the_file_it_goes_on(
    demo, data, photo, tmp_path, monkeypatch
):
    with monkeypatch.context() as patch:
        patch.setattr(portraits, "tidy", lambda data: None)
        undo = done(ask(demo, "DELETE", photo))["undo"]
    (name,) = files(data, ADDED)
    create_app(tmp_path / "none")
    assert (files(data, ADDED), files(data, bins.BIN)) == ([], [name])
    with monkeypatch.context() as patch:
        patch.setattr(portraits, "tidy", lambda data: None)
        assert take_back(demo, undo).status_code == 204
    assert files(data, bins.BIN) == [name]
    work(data)
    assert (files(data, ADDED), files(data, bins.BIN)) == ([name], [])


def test_a_file_that_cannot_move_is_kept(demo, data, photo, monkeypatch):
    (name,) = files(data, ADDED)

    def full(*_, **__):
        raise OSError(errno.ENOSPC, "full")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", full)
        # The tree is written apart: only the file waits.
        patch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
        done(ask(demo, "DELETE", photo))
    assert files(data, ADDED) == [name]
    bins.tidy(data)
    assert files(data, bins.BIN) == [name]


def test_a_deletion_that_fails_changes_nothing(demo, data, photo, monkeypatch):
    before, kept = records(data), files(data, ADDED)

    def fail(*_):
        raise OSError("disk")

    monkeypatch.setattr("geneacine.tree.refuse_loops", fail)
    assert ask(demo, "DELETE", photo).status_code == 503
    assert differences(before, records(data)) == {}
    assert (files(data, ADDED), files(data, bins.BIN)) == (kept, [])


def test_after_thirty_days_it_is_gone_and_looking_does_nothing(
    demo, data, photo, monkeypatch
):
    undo = done(ask(demo, "DELETE", photo))["undo"]
    (file,) = (data / bins.BIN).iterdir()
    (data / bins.BIN / "autre.txt").write_text("not ours")
    late = file.stat().st_mtime - timedelta(days=29).total_seconds()
    os.utime(file, (late, late))
    bins.tidy(data)
    assert file.exists()
    late -= timedelta(days=2).total_seconds()
    os.utime(file, (late, late))
    with closing(open_tree(data)) as tree:
        tree.execute(
            "UPDATE batch SET made_at = '2026-01-01T00:00:00+00:00' WHERE id = ?",
            (undo[1:],),
        )
    for path in ("/api/documents", "/api/news", f"/api/news/undo?what={undo}"):
        assert demo.get(path).status_code == 200
    assert file.exists() and not preview(demo, undo)["stops"]
    work(data)
    assert files(data, bins.BIN) == ["autre.txt"]
    before = records(data)
    assert [one["why"] for one in preview(demo, undo)["stops"]] == ["over"]
    assert take_back(demo, undo).status_code == 409
    assert differences(before, records(data)) == {}


def test_a_copy_of_the_tree_finds_its_photos_again(demo, data, photo, monkeypatch):
    monkeypatch.setattr(portraits, "BACKUP_EVERY", timedelta())
    done(ask(demo, "DELETE", photo))
    (name,) = files(data, bins.BIN)
    with closing(open_tree(data)) as tree:
        go_back(tree, list_copies(data)[0][1].name, lambda: None)
    bins.tidy(data)
    assert (files(data, ADDED), files(data, bins.BIN)) == ([name], [])
    # An older one never had it: it is not said to be deleted, and stays.
    with closing(open_tree(data)) as tree:
        go_back(tree, list_copies(data)[-2][1].name, lambda: None)
    bins.tidy(data)
    assert files(data, ADDED) == [name]


def test_the_bin_is_not_a_link(demo, data, photo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (data / bins.BIN).symlink_to(outside)
    done(ask(demo, "DELETE", photo))
    assert files(data, ADDED) and not [*outside.iterdir()]


def test_what_was_drawn_from_it_goes_with_it(demo, data, photo):
    drawn, other = data / "images" / ("a" * 64), data / "images" / "autre"
    drawn.parent.mkdir(exist_ok=True)
    drawn.write_bytes(b"the photo")
    other.write_bytes(b"of somebody else")
    done(ask(demo, "DELETE", photo))
    (file,) = (data / bins.BIN).iterdir()
    bins.tidy(data)
    assert file.exists() and drawn.exists()
    late = file.stat().st_mtime - timedelta(days=31).total_seconds()
    os.utime(file, (late, late))
    bins.tidy(data)
    assert not file.exists() and not drawn.exists() and other.exists()


def test_a_copy_without_the_deletion_does_not_empty_the_bin(demo, data, monkeypatch):
    monkeypatch.setattr(portraits, "BACKUP_EVERY", timedelta())
    key = send(demo, ADA, phone()).json()["id"]
    before = list_copies(data)[0][1].name
    done(ask(demo, "DELETE", key))
    (file,) = (data / bins.BIN).iterdir()
    content = file.read_bytes()
    late = file.stat().st_mtime - timedelta(days=31).total_seconds()
    os.utime(file, (late, late))
    with closing(open_tree(data)) as tree:
        go_back(tree, before, lambda: None)
    bins.tidy(data)
    assert file.read_bytes() == content


def test_a_photo_link_cannot_touch_an_original(demo, data, photo, tmp_path):
    (file,) = (data / ADDED).iterdir()
    original = tmp_path / "outside.jpg"
    file.replace(original)
    os.utime(original, (1, 1))
    file.symlink_to(original)
    done(ask(demo, "DELETE", photo))
    assert original.stat().st_mtime == 1
    assert file.is_symlink() and not files(data, bins.BIN)


def test_a_corrected_document_does_not_stop_the_rest_of_an_import(demo, data, tmp_path):
    done(say_date(demo, GROUP, "1960"))
    text = gzip.decompress(FAMILY.read_bytes()).decode()
    start = text.index(f'id="{ADA}"')
    first = text.index("<first>", start) + len("<first>")
    newer = tmp_path / "newer.gramps"
    newer.write_text(text[:first] + "Ozanne" + text[text.index("</first>", start) :])
    import_gramps(data, newer)
    known = demo.get("/api/person", params={"id": ADA}).json()
    assert known["given"] == "Ozanne"
    assert form(demo, GROUP)["date"] == "1960"
