"""The portraits, and the photos sent from the browser."""

import asyncio
import gzip
import json
import tracemalloc
from contextlib import closing
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from build_family import FAMILY, MEDIA
from fastapi import HTTPException
from PIL import Image
from starlette.requests import ClientDisconnect

from geneacine import gedcom, portraits, tree
from geneacine.cli import main
from geneacine.documents import ADDED
from geneacine.gallery import read_documents
from geneacine.importing import check_gedcom, import_gramps
from geneacine.tree import batch, open_tree

# Two persons of the group picture, and where: left, top, right, bottom.
GROUP, ADA, BOB = "O0001", "I0008", "I0009"
LEFT, RIGHT = (20, 22, 36, 46), (46, 26, 61, 49)


@pytest.fixture
def demo(client, data):
    import_gramps(data, FAMILY)
    return client


@pytest.fixture
def colours(tmp_path, monkeypatch):
    """A telephone held upright: red and green above, blue and white below."""
    folder = tmp_path / "documents"
    folder.mkdir()
    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
    (folder / "phone.jpg").write_bytes(phone())
    return folder


def phone():
    upright = Image.new("RGB", (600, 800), "white")
    upright.paste("red", (0, 0, 300, 400))
    upright.paste("lime", (300, 0, 600, 400))
    upright.paste("blue", (0, 400, 300, 800))
    taken = Image.Exif()
    taken[0x0112] = 6
    taken.get_ifd(0x8825).update({1: "N", 2: (45.0, 42.0, 36.0)})
    made = BytesIO()
    upright.transpose(Image.Transpose.ROTATE_90).save(made, "JPEG", exif=taken)
    return made.getvalue()


def choose(client, person, document, frame):
    corners = dict(zip(("x1", "y1", "x2", "y2"), frame, strict=True))
    asked = {"person": person, "document": document}
    return client.put("/api/portrait", params=asked | corners)


def send(client, person, content):
    return client.post("/api/photo", params={"person": person}, content=content)


def face(client, person):
    answer = client.get("/api/portrait/image", params={"person": person})
    assert answer.status_code == 200, answer.text
    assert answer.headers["Content-Type"] == "image/jpeg"
    return Image.open(BytesIO(answer.content))


def colour(image, x=0.5, y=0.5):
    pixel = image.convert("RGB").getpixel((x * image.width, y * image.height))
    names = {(1, 0, 0): "red", (0, 1, 0): "lime", (0, 0, 1): "blue"}
    return names.get(tuple(round(part / 255) for part in pixel), "white")


def links(data):
    with closing(open_tree(data)) as tree:
        return [
            tuple(row)
            for row in tree.execute(
                "SELECT person, media, x1, y1, x2, y2, portrait FROM media_link"
                " WHERE person IS NOT NULL ORDER BY id"
            )
        ]


def paths(data):
    with closing(open_tree(data)) as tree:
        return [row[0] for row in tree.execute("SELECT path FROM media")]


def known(client, person):
    return client.get("/api/person", params={"id": person}).json()


def everything(folder):
    return {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}


# Whom a picture shows


def test_one_picture_gives_a_portrait_to_several_people(demo, data):
    originals = everything(MEDIA)
    assert "portrait" not in known(demo, ADA)
    for person, frame in ((ADA, LEFT), (BOB, RIGHT)):
        assert choose(demo, person, GROUP, frame).status_code == 200
    assert face(demo, ADA).size == (256, 256)
    assert face(demo, ADA).tobytes() != face(demo, BOB).tobytes()
    # Wherever somebody is named: the fan, the search, the documents, the panel.
    number = known(demo, ADA)["portrait"]
    for address in ("ancestry", "search", "documents"):
        people = demo.get(f"/api/{address}").json()["people"]
        assert [one["portrait"] for one in people if one["id"] == ADA] == [number]
        assert not any("portrait" in one for one in people if one["id"] == "I0004")
    first = known(demo, ADA)["frames"][0]
    corners = [first[name] for name in ("x1", "y1", "x2", "y2")]
    assert (first["media"], first["portrait"], corners) == (GROUP, 1, [*LEFT])
    assert everything(MEDIA) == originals
    assert check_gedcom(data) == ({}, True)


def test_another_portrait_and_none_leave_the_picture_as_it_was(demo, data):
    before = links(data)
    listed = demo.get("/api/documents").json()["documents"]
    numbers = [
        choose(demo, ADA, document, LEFT).json()["portrait"]
        for document in (GROUP, "O0010", "O0010")
    ]
    # Another number each time: the browser asks for the image again.
    assert len({*numbers}) == 3
    assert [row[1] for row in links(data) if row[-1]] == ["O0010"]
    asked = {"person": ADA}
    assert demo.delete("/api/portrait", params=asked).status_code == 204
    assert links(data) == before
    assert demo.get("/api/documents").json()["documents"] == listed
    assert "portrait" not in known(demo, ADA)
    answer = demo.get("/api/portrait/image", params=asked)
    assert (answer.status_code, answer.json()["detail"]) == (
        404,
        "Cette personne n’a pas de portrait.",
    )
    # Taking away what is not there is not a mistake.
    assert demo.delete("/api/portrait", params=asked).status_code == 204


def test_the_frame_is_the_one_seen_upright_then_turned(client, data, colours):
    with closing(open_tree(data)) as tree, batch(tree, "test", "a picture"):
        tree.execute("INSERT INTO person (id) VALUES ('Ada')")
        tree.execute("INSERT INTO media (id, path) VALUES ('O1', 'phone.jpg')")
    corner = (50, 0, 100, 37.5)
    assert choose(client, "Ada", "O1", corner).status_code == 200
    assert colour(face(client, "Ada")) == "lime"
    # Half red and half green: turned as the user turned the document.
    choose(client, "Ada", "O1", (25, 0, 75, 37.5))
    straight = face(client, "Ada")
    assert (colour(straight, 0.2), colour(straight, 0.8)) == ("red", "lime")
    client.put("/api/document/turn?id=O1&degrees=90")
    turned = face(client, "Ada")
    assert (colour(turned, 0.5, 0.2), colour(turned, 0.5, 0.8)) == ("red", "lime")


def test_a_portrait_that_another_program_did_not_frame(client, data, colours):
    with closing(open_tree(data)) as tree, batch(tree, "test", "a portrait"):
        tree.execute("INSERT INTO person (id) VALUES ('Ada')")
        tree.execute("INSERT INTO media (id, path) VALUES ('O1', 'phone.jpg')")
        tree.execute(
            "INSERT INTO media_link (media, person, portrait) VALUES ('O1', 'Ada', 1)"
        )
    seen = face(client, "Ada")
    assert seen.width == seen.height
    assert (colour(seen, 0.2, 0.2), colour(seen, 0.8, 0.2)) == ("red", "lime")
    assert known(client, "Ada")["frames"] == []


def test_what_cannot_be_framed(demo, data):
    before = links(data)
    assert choose(demo, "I9999", GROUP, LEFT).status_code == 404
    assert choose(demo, ADA, "O9999", LEFT).status_code == 404
    for frame in ((20, 20, 20.1, 40), (30, 20, 20, 40), (-1, 0, 50, 50)):
        assert choose(demo, ADA, GROUP, frame).status_code == 422
    for wrong in ("nan", "inf"):
        assert choose(demo, ADA, GROUP, (0, 0, wrong, 50)).status_code == 422
    assert links(data) == before
    # The file is no longer there: the initials come back, nothing breaks.
    assert choose(demo, ADA, "O0005", LEFT).status_code == 200
    answer = demo.get("/api/portrait/image", params={"person": ADA})
    assert answer.status_code == 404


def test_only_the_user_changes_a_portrait(demo, data):
    before = links(data)
    asks = (
        ("PUT", f"/api/portrait?person={ADA}&document={GROUP}&x1=0&y1=0&x2=9&y2=9"),
        ("DELETE", f"/api/portrait?person={ADA}"),
        ("POST", f"/api/photo?person={ADA}"),
    )
    for method, address in asks:
        elsewhere = {"Origin": "https://evil.invalid"}
        assert demo.request(method, address, headers=elsewhere).status_code == 403
    demo.delete("/api/session")
    for method, address in (*asks, ("GET", f"/api/portrait/image?person={ADA}")):
        assert demo.request(method, address, content=phone()).status_code == 401
    assert links(data) == before and not (data / "photos_ajoutees").exists()


def test_looking_at_a_portrait_writes_only_in_the_cache(demo, data):
    choose(demo, ADA, GROUP, LEFT)

    def content():
        return {k: v for k, v in everything(data).items() if k.parent.name != "images"}

    before = content()
    face(demo, ADA)
    known(demo, ADA)
    assert content() == before


# The photos that are sent


def test_a_photo_from_a_telephone_is_upright_and_among_the_documents(demo, data):
    assert b"Exif" in phone()
    answer = send(demo, ADA, phone())
    assert answer.status_code == 200, answer.text
    sent = answer.json()
    assert (sent["id"], sent["missing"]) == ("O0012", False)
    assert sent["title"].startswith("Photo ajoutée pour ")
    (file,) = (data / "photos_ajoutees").iterdir()
    assert (file.stat().st_mode & 0o777, file.parent.stat().st_mode & 0o777) == (
        0o600,
        0o700,
    )
    kept = Image.open(file)
    assert (kept.size, colour(kept, 0.2, 0.2)) == ((600, 800), "red")
    assert not kept.getexif() and b"Exif" not in file.read_bytes()
    # Neither the photo as it came nor a second copy stays anywhere.
    assert not [*data.glob("temporaire-*")]
    assert not (data / "images").exists() or not [*(data / "images").iterdir()]

    listed = demo.get("/api/documents").json()["documents"]
    (one,) = (one for one in listed if one["id"] == "O0012")
    assert (one["kind"], one["people"], one["missing"]) == ("photo", [ADA], False)
    shown = demo.get("/api/document/image?id=O0012&size=screen")
    assert Image.open(BytesIO(shown.content)).size == (600, 800)
    assert "O0012" in [d["id"] for d in known(demo, ADA)["documents"]]

    # It stays theirs when the portrait made of it goes.
    choose(demo, ADA, "O0012", (50, 0, 100, 37.5))
    assert colour(face(demo, ADA)) == "lime"
    demo.delete("/api/portrait", params={"person": ADA})
    assert "O0012" in [d["id"] for d in known(demo, ADA)["documents"]]


def test_the_same_photo_is_one_document_for_all(demo, data):
    first = send(demo, ADA, phone()).json()
    assert send(demo, ADA, phone()).json() == first
    assert send(demo, BOB, phone()).json() == first
    assert len([*(data / "photos_ajoutees").iterdir()]) == 1
    theirs = [row[0] for row in links(data) if row[1] == first["id"]]
    assert theirs == [ADA, BOB]


def test_what_is_not_a_photo_is_refused(demo, data, monkeypatch):
    before = everything(data)
    pdf = (MEDIA / "actes" / "livret.pdf").read_bytes()
    page = b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"
    for content in (b"", b"GIF89a", page, pdf, phone()[:200]):
        answer = send(demo, ADA, content)
        assert (answer.status_code, answer.json()["detail"]) == (
            422,
            portraits.NOT_READ,
        )
    monkeypatch.setattr(portraits, "LARGEST_PHOTO", 1000)
    answer = send(demo, ADA, phone())
    assert (answer.status_code, "dépasse" in answer.text) == (413, True)
    assert send(demo, "I9999", phone()).status_code == 404
    assert everything(data) == before


def test_too_large_a_photo_is_not_even_received_to_its_end(tmp_path, monkeypatch):
    monkeypatch.setattr(portraits, "LARGEST_PHOTO", 1000)
    read = []

    class Endless:
        async def stream(self):
            while True:
                read.append(1)
                yield b"x" * 400

    with pytest.raises(HTTPException) as refused:
        asyncio.run(portraits._receive(Endless(), tmp_path / "photo"))
    assert (refused.value.status_code, len(read)) == (413, 3)


def test_a_photo_that_stops_on_the_way_leaves_nothing(demo, data, monkeypatch):
    before = everything(data)

    async def gone(self):
        yield phone()[:100]
        raise ClientDisconnect

    with monkeypatch.context() as patch:
        patch.setattr("starlette.requests.Request.stream", gone)
        assert send(demo, ADA, b"").status_code == 408
    assert everything(data) == before and not [*data.glob("temporaire-*")]
    # And it does not hold the place of the next one.
    for _ in range(portraits.AT_ONCE + 1):
        assert send(demo, ADA, phone()).status_code == 200


def test_the_photos_never_fill_the_disk(demo, data, monkeypatch):
    send(demo, ADA, phone())
    before = links(data)
    another = BytesIO()
    Image.effect_noise((300, 300), 90).save(another, "PNG")
    for name, value in (("LARGEST_FOLDER", 5000), ("SPARE", 2**60)):
        with monkeypatch.context() as patch:
            patch.setattr(portraits, name, value)
            answer = send(demo, ADA, another.getvalue())
            assert (answer.status_code, answer.json()["detail"]) == (
                507,
                portraits.NO_ROOM,
            )
    demo.app.state.receiving = portraits.AT_ONCE
    assert send(demo, ADA, another.getvalue()).status_code == 503
    assert links(data) == before
    assert len([*(data / "photos_ajoutees").iterdir()]) == 1


def test_a_tree_that_cannot_be_written_says_so(demo, data, monkeypatch):
    before = links(data)

    def fail(*_):
        raise OSError("disk")

    with monkeypatch.context() as patch:
        patch.setattr("geneacine.tree.copy_base", fail)
        assert choose(demo, ADA, GROUP, LEFT).status_code == 503
        assert send(demo, ADA, phone()).json()["detail"] == portraits.NOT_KEPT
    assert links(data) == before and not (data / "photos_ajoutees").exists()
    # Sent again, it works; a later failure for someone else keeps the file.
    assert send(demo, ADA, phone()).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(portraits, "_link", fail)
        assert send(demo, BOB, phone()).status_code == 503
    assert len([*(data / "photos_ajoutees").iterdir()]) == 1


# What comes after


def test_the_copy_of_the_tree_has_them_and_a_lost_photo_is_said(demo, data, capsys):
    sent = send(demo, ADA, phone()).json()["id"]
    choose(demo, ADA, sent, LEFT)
    assert main(["verifier"]) == 0
    # Beside arbre.ged, where another program finds it.
    path = next((data / "photos_ajoutees").iterdir()).relative_to(data)
    assert f"1 FILE {path}\n" in (data / "arbre.ged").read_text()
    (data / path).unlink()
    capsys.readouterr()
    assert main(["verifier"]) == 1
    assert f"dont le fichier manque : 1 ({sent})" in capsys.readouterr().out


def test_an_import_keeps_them_and_goes_on_with_the_rest(demo, data, tmp_path, capsys):
    sent = send(demo, ADA, phone()).json()["id"]
    choose(demo, ADA, sent, LEFT)
    choose(demo, BOB, GROUP, RIGHT)
    before = links(data)
    # The same file: nothing moves, and nobody is said to have been changed here.
    report = import_gramps(data, FAMILY)
    assert (report.updated, report.changed_here) == (0, [])
    assert links(data) == before

    # Ada has another name there, and another picture that gets the number of ours.
    text = gzip.decompress(FAMILY.read_bytes()).decode()
    start = text.index(f'id="{ADA}"')
    first = text.index("<first>", start) + len("<first>")
    text = text[:first] + "Ozanne" + text[text.index("</first>", start) :]
    picture = '<object handle="_new" id="O0012"><file src="x.jpg"/></object>'
    text = text.replace("</objects>", picture + "</objects>")
    end = text.index("</person>", start)
    objref = '<objref hlink="_new"/>'
    place = text.rfind("<objref", start, end)
    if place < 0:
        place = text.index("</name>", text.rfind("<name", start, end)) + len("</name>")
    newer = tmp_path / "newer.gramps"
    newer.write_text(text[:place] + objref + text[place:])
    capsys.readouterr()
    assert main(["importer", str(newer)]) == 0
    said = capsys.readouterr().out
    assert f"Portraits choisis ici, gardés : 2 ({ADA}, {BOB})" in said
    assert f"Photos ajoutées ici, gardées : 1 ({sent})" in said
    assert "Changées ici depuis" not in said
    assert known(demo, ADA)["given"] == "Ozanne"
    assert {*before} < {*links(data)}
    assert (ADA, "O0013", None, None, None, None, 0) in links(data)
    assert colour(face(demo, ADA)) == "red"
    assert check_gedcom(data) == ({}, True)


def test_a_restored_tree_finds_its_photos_beside_it(demo, data, tmp_path, monkeypatch):
    sent = send(demo, ADA, phone()).json()["id"]
    choose(demo, ADA, sent, (50, 0, 100, 37.5))
    restored = tmp_path / "restored"
    restored.mkdir()
    (data / "photos_ajoutees").rename(restored / "photos_ajoutees")
    (data / "arbre.ged").rename(tmp_path / "saved.ged")
    monkeypatch.setenv("GENEACINE_DATA", str(restored))
    assert main(["importer", str(tmp_path / "saved.ged")]) == 0
    assert main(["verifier"]) == 0
    with closing(open_tree(restored)) as tree:
        portrait = tree.execute("SELECT media FROM media_link WHERE portrait = 1")
        assert portrait.fetchone()[0] == sent


def test_photos_are_seen_without_a_folder_of_originals(demo, data, monkeypatch):
    send(demo, ADA, phone())
    monkeypatch.delenv("GENEACINE_MEDIA")
    found = demo.get("/api/documents").json()
    assert found["folder"] is False
    assert [one["id"] for one in found["documents"] if not one["missing"]] == ["O0012"]


def crowd(tree, label, events):
    """A place that many events share."""
    tree.execute("INSERT INTO place (id, label) VALUES ('P1', ?)", (label,))
    date = json.dumps({"kind": "text", "text": "x"})
    for n in range(events):
        tree.execute(
            "INSERT INTO event (id, type, place, date) VALUES (?, 'Census', 'P1', ?)",
            (f"E{n}", date),
        )
        tree.execute(
            "INSERT INTO participant (event, person) VALUES (?, 'I1')", (f"E{n}",)
        )


def cited(tree, times):
    """A citation that somebody has again and again."""
    tree.execute("INSERT INTO source (id) VALUES ('S1')")
    tree.execute("INSERT INTO citation (id, source) VALUES ('C1', 'S1')")
    tree.executemany(
        "INSERT INTO citation_link (citation, person) VALUES ('C1', ?)",
        (("I1",) for _ in range(times)),
    )


@pytest.mark.parametrize(
    ("trap", "lines", "limit"),
    [
        (lambda tree: crowd(tree, "word " * 40_000, 2000), 10**6, 3 * 10**8),
        # Few letters, many bytes.
        (lambda tree: crowd(tree, "\N{DEER}" * 30_000, 2000), 10**6, 3 * 10**8),
        # A tenth of what a file can hold, to be quick.
        (lambda tree: cited(tree, 49_500), 10**5, 3 * 10**7),
    ],
    ids=["words", "emoji", "citation"],
)
def test_a_portrait_in_a_trapped_tree_does_not_fill_the_memory(
    client, data, trap, lines, limit, monkeypatch
):
    """arbre.ged repeats what is shared wherever it is used, each time."""
    with monkeypatch.context() as patch, closing(open_tree(data)) as db:
        patch.setattr(tree, "_write_gedcom", lambda _: False)
        with batch(db, "test", "a trap"):
            db.execute("INSERT INTO person (id) VALUES ('I1')")
            db.execute("INSERT INTO media (id, path) VALUES ('O1', 'x')")
            trap(db)
    monkeypatch.setattr(gedcom, "MAX_LINES", lines)
    tracemalloc.start()
    answer = choose(client, "I1", "O1", LEFT)
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert most < limit, most
    # The tree has it all the same, and the user knows that the file does not follow.
    assert (answer.status_code, answer.headers.get("X-Copy")) == (200, "late")
    assert known(client, "I1")["portrait"]
    assert not (data / "arbre.ged").exists()


def test_the_user_is_told_when_the_copy_does_not_follow(demo, data, monkeypatch):
    assert "X-Copy" not in choose(demo, ADA, GROUP, LEFT).headers
    before = (data / "arbre.ged").read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(gedcom, "MAX_LINES", 1000)
        for answer in (
            send(demo, ADA, phone()),
            choose(demo, BOB, GROUP, RIGHT),
            demo.delete("/api/portrait", params={"person": ADA}),
        ):
            assert answer.is_success and answer.headers["X-Copy"] == "late"
    assert (data / "arbre.ged").read_bytes() == before
    # Written again as soon as it can be, with all that it missed.
    assert "X-Copy" not in choose(demo, ADA, GROUP, LEFT).headers
    assert check_gedcom(data) == ({}, True)


def test_what_goes_wrong_once_it_is_kept_does_not_undo_it(demo, data, monkeypatch):
    """The copies that are too old cannot be deleted: the photo is in the tree."""
    monkeypatch.setattr(tree, "BACKUPS_KEPT", 1)
    monkeypatch.setattr(portraits, "BACKUP_EVERY", timedelta())
    unlink = Path.unlink

    def stuck(self, *args, **options):
        if self.parent.name == "copies":
            raise PermissionError(self)
        return unlink(self, *args, **options)

    monkeypatch.setattr(Path, "unlink", stuck)
    answer = send(demo, ADA, phone())
    assert answer.status_code == 200, answer.text
    assert choose(demo, ADA, answer.json()["id"], LEFT).status_code == 200
    assert colour(face(demo, ADA)) == "red"


def test_a_photo_that_the_tree_has_is_never_deleted(demo, data, monkeypatch):
    def late(*_, **__):
        raise OSError("after the commit")

    monkeypatch.setattr(tree, "_write_gedcom", late)
    assert send(demo, ADA, phone()).status_code == 503
    (file,) = (data / "photos_ajoutees").iterdir()
    assert f"{ADDED}/{file.name}" in paths(data)


def test_the_folder_of_the_photos_is_not_a_link(demo, data, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (data / ADDED).symlink_to(outside)
    before = paths(data)
    answer = send(demo, ADA, phone())
    assert (answer.status_code, answer.json()["detail"]) == (503, portraits.MISPLACED)
    assert not [*outside.iterdir()] and paths(data) == before


def test_a_file_that_names_a_sent_photo_can_be_imported_again(data, tmp_path):
    """An export of a tree that was restored in Gramps, for example."""
    text = gzip.decompress(FAMILY.read_bytes()).decode()
    path = f"{ADDED}/{'0' * 64}.jpg"
    picture = f'<object handle="_new" id="O0099"><file src="{path}"/></object>'
    text = text.replace("</objects>", picture + "</objects>")
    end = text.index("</person>", text.index(f'id="{ADA}"'))
    place = text.rindex("</name>", 0, end) + len("</name>")
    file = tmp_path / "again.gramps"
    file.write_text(text[:place] + '<objref hlink="_new"/>' + text[place:])
    import_gramps(data, file)
    before = links(data)
    assert ADA in [row[0] for row in before if row[1] == "O0099"]
    report = import_gramps(data, file)
    assert (report.updated, links(data)) == (0, before)


def test_a_portrait_does_not_change_what_a_document_is(family):
    family.tree.execute("INSERT INTO person (id) VALUES ('I1')")
    family.tree.execute("INSERT INTO place (id, label) VALUES ('P1', 'x')")
    family.tree.execute("INSERT INTO source (id) VALUES ('S1')")
    for key in ("cited", "placed", "nothing"):
        family.tree.execute("INSERT INTO media (id, path) VALUES (?, 'x')", (key,))
    add = "INSERT INTO media_link (media, {}) VALUES (?, ?)"
    family.tree.execute(add.format("source"), ("cited", "S1"))
    family.tree.execute(add.format("place"), ("placed", "P1"))

    def kinds():
        return {
            one["id"]: one["kind"] for one in read_documents(family.tree)["documents"]
        }

    assert kinds() == {"cited": "acte", "placed": "lieu", "nothing": "autre"}
    for n, key in enumerate(("cited", "placed", "nothing")):
        family.tree.execute("INSERT INTO person (id) VALUES (?)", (f"I{n + 2}",))
        family.tree.execute(
            "INSERT INTO media_link (media, person, x1, y1, x2, y2, portrait)"
            " VALUES (?, ?, 1, 1, 9, 9, 1)",
            (key, f"I{n + 2}"),
        )
    # Only what nothing else says to be something is a photo by that.
    assert kinds() == {"cited": "acte", "placed": "lieu", "nothing": "photo"}


def test_an_oversized_photo_is_refused_before_reading(demo, monkeypatch):
    monkeypatch.setattr(portraits, "LARGEST_PHOTO", 1000)

    async def unread(*_):
        raise AssertionError("should not read")

    monkeypatch.setattr(portraits, "_receive", unread)
    assert send(demo, ADA, phone()).status_code == 413


def test_a_small_frame_on_a_small_picture_draws(client, data, tmp_path, monkeypatch):
    folder = tmp_path / "tiny"
    folder.mkdir()
    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
    Image.new("RGB", (80, 80), "red").save(folder / "tiny.jpg", "JPEG")
    with closing(open_tree(data)) as db, batch(db, "test", "tiny"):
        db.execute("INSERT INTO person (id) VALUES ('Ada')")
        db.execute("INSERT INTO media (id, path) VALUES ('O1', 'tiny.jpg')")
    assert choose(client, "Ada", "O1", (10, 10, 10.6, 10.6)).status_code == 200
    assert colour(face(client, "Ada")) == "red"


def test_a_session_of_portraits_keeps_older_backups(demo, data, monkeypatch):
    monkeypatch.setattr(tree, "BACKUPS_KEPT", 3)
    monkeypatch.setattr(tree, "DAYS_KEPT", 0)
    (first,) = (data / "copies").iterdir()
    for _ in range(5):
        assert choose(demo, ADA, GROUP, LEFT).status_code == 200
    copies = sorted((data / "copies").iterdir())
    assert len(copies) == 2 and first in copies
    # An import still backs up before itself, and a new session does too.
    import_gramps(data, FAMILY)
    assert len([*(data / "copies").iterdir()]) == 3
    assert choose(demo, BOB, GROUP, RIGHT).status_code == 200
    assert len([*(data / "copies").iterdir()]) == 3


def test_a_deleted_sent_photo_still_lets_an_import_update(demo, data, tmp_path):
    sent = send(demo, ADA, phone()).json()["id"]
    with closing(open_tree(data)) as db, batch(db, "utilisateur", "removed"):
        db.execute("DELETE FROM media_link WHERE media = ?", (sent,))
        db.execute("DELETE FROM media WHERE id = ?", (sent,))
    text = gzip.decompress(FAMILY.read_bytes()).decode()
    start = text.index(f'id="{ADA}"')
    first = text.index("<first>", start) + len("<first>")
    newer = tmp_path / "newer.gramps"
    newer.write_text(text[:first] + "Ozanne" + text[text.index("</first>", start) :])
    report = import_gramps(data, newer)
    assert report.changed_here == []
    assert known(demo, ADA)["given"] == "Ozanne"
