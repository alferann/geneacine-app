"""The routes of the documents, on the invented family and on small trees."""

import asyncio
import errno
import logging
import os
import tracemalloc
from contextlib import closing
from io import BytesIO

import pytest
from add_proofs import MILLER, NAMESAKE, WEAVER, add_proofs
from build_family import FAMILY, PICTURES
from PIL import Image

from geneacine import person
from geneacine.application import open_application
from geneacine.dates import bounds
from geneacine.gallery import read_document, read_documents
from geneacine.images import Images
from geneacine.importing import check_gedcom, import_gramps
from geneacine.subjects import LINKS, single_records
from geneacine.tree import batch, open_tree

LOST = "O0005"


@pytest.fixture
def demo(client, data):
    import_gramps(data, FAMILY)
    return client


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Documents of our own, beside something that must not get out."""
    found = tmp_path / "documents"
    found.mkdir()
    Image.new("RGB", (30, 20), "red").save(tmp_path / "secret.png")
    Image.new("RGB", (30, 20), "red").save(found / "seen.png")
    monkeypatch.setenv("GENEACINE_MEDIA", str(found))
    return found


def shown(client, key, **how):
    return client.get("/api/document/image", params={"id": key} | how)


def one(family, key="O1"):
    (found,) = (
        one for one in read_documents(family.tree)["documents"] if one["id"] == key
    )
    return found


# The answers of the server


def test_every_document_of_the_family_is_shown_a_pdf_too(demo):
    found = demo.get("/api/documents").json()
    assert [one["id"] for one in found["documents"]] == [*PICTURES]
    for one in found["documents"]:
        answer = shown(demo, one["id"])
        if one["missing"]:
            assert (one["id"], answer.status_code) == (LOST, 404)
        else:
            assert answer.headers["Content-Type"] == "image/jpeg"
            assert max(Image.open(BytesIO(answer.content)).size) == 512
            assert b"Exif" not in answer.content
        # Neither a shared cache nor the browser keeps it once signed out.
        assert answer.headers["Cache-Control"] == "no-store"
        assert answer.headers["X-Content-Type-Options"] == "nosniff"


def test_what_the_gallery_says_of_them(demo):
    found = demo.get("/api/documents").json()
    said = {one["title"]: one for one in found["documents"]}
    assert {title: one["kind"] for title, one in said.items()} == {
        "Portrait à la broche": "photo",
        "La famille devant la maison": "photo",
        "Carte postale de Valbrume": "lieu",
        "Page de registre paroissial": "acte",
        "Livret de famille": "acte",
        "Acte dont l'image manque": "acte",
        # Its title says nothing: its folder does.
        "La noce sort de l'église": "photo",
        "Télégramme : bien arrivés": "autre",
        "Photo du moulin, prise du pont": "photo",
        PICTURES["O0009"][2]: "acte",
        "Portrait au chapeau": "photo",
        "Recensement, page double": "acte",
    }
    group = said["La famille devant la maison"]
    assert (group["date"], group["dated"]) == ("vers 1938", "document")
    assert (group["from"], group["to"]) == ("1928-01-01", "1948-12-31")
    assert MILLER in group["people"] and group["leads"] == []
    # Nobody wrote the date of the booklet: only that of what it was cited for.
    assert said["Livret de famille"]["dated"] == "citation"
    assert said["La noce sort de l'église"]["dated"] == "event"
    # Only those and the places that a document speaks of can be chosen.
    people = {one["id"] for one in found["people"]}
    lists = ("people", "leads", "around")
    assert people == {
        key for one in said.values() for name in lists for key in one[name]
    }
    (place,) = said["Carte postale de Valbrume"]["places"]
    labels = {one["id"]: one["label"] for one in found["places"]}
    assert labels[place].startswith("Valbrume")


def test_all_that_is_known_of_a_document(demo):
    booklet = demo.get("/api/document?id=O0004").json()
    assert (booklet["pages"], booklet["all_pages"]) == (2, 2)
    assert "path" not in booklet
    (source,) = booklet["sources"]
    assert source["page"] == "Livret, page 2"
    assert source["kept"] == ["Archives de Valbrume, 3 E 12"]
    about = {one["id"]: one["about"] for one in booklet["people"]}
    assert about[MILLER] == [{"what": "Census"}]
    postcard = demo.get("/api/document?id=O0002").json()
    assert postcard["people"] == [] and postcard["notes"][0]["type"] == "Transcript"
    assert postcard["places"][0]["label"].startswith("Valbrume")
    register = demo.get("/api/document?id=O0003").json()
    # The whole register speaks of a village, this page only of a few.
    direct = [one["id"] for one in register["people"] if not one["source"]]
    assert MILLER in direct and len(direct) < 5 < len(register["people"])
    # The same ones in the gallery, and so in its filters.
    (listed,) = (
        one
        for one in demo.get("/api/documents").json()["documents"]
        if one["id"] == "O0003"
    )
    assert listed["people"] == sorted(direct) and len(listed["around"]) > 5
    lost = demo.get(f"/api/document?id={LOST}").json()
    assert lost["missing"] and lost["pages"] == 0


def test_without_a_tree_nor_a_folder(client, data, monkeypatch):
    empty = {"folder": True, "people": [], "places": [], "documents": []}
    assert client.get("/api/documents").json() == empty
    assert client.get("/api/document?id=O0001").status_code == 404
    import_gramps(data, FAMILY)
    monkeypatch.delenv("GENEACINE_MEDIA")
    found = client.get("/api/documents").json()
    assert not found["folder"] and all(one["missing"] for one in found["documents"])


def test_an_unknown_document(demo):
    unknown = {"detail": "Ce document n’est pas dans l’arbre."}
    for address in ("document?id=I0001", "document/image?id=..%2Ffamille.gramps"):
        answer = demo.get(f"/api/{address}")
        assert (answer.status_code, answer.json()) == (404, unknown)
    assert demo.put("/api/document/turn?id=O9&degrees=90").status_code == 404
    for wrong in ({"size": "original"}, {"page": 0}, {"turn": 45}, {"page": 501}):
        assert shown(demo, "O0001", **wrong).status_code == 422


@pytest.mark.parametrize(
    "path",
    ["../secret.png", "a/../../secret.png", "link.png", "inside/secret.png", "/{}",
     "", ".", "seen.png\0", "x" * 5000, "loop"],
)  # fmt: skip
def test_no_path_leads_out_of_the_folder(client, family, folder, path, caplog):
    outside = folder.parent
    (folder / "link.png").symlink_to(outside / "secret.png")
    (folder / "inside").symlink_to(outside)
    (folder / "loop").symlink_to(folder / "loop")
    path = path.format(outside / "secret.png")
    family._add("media", id="O1", path=path)
    family._add("media", id="O2", path="seen.png", title="Quelqu'un")
    family.tree.execute("COMMIT")
    family.tree.execute("BEGIN")
    caplog.set_level(logging.DEBUG)
    assert shown(client, "O2").status_code == 200
    answer = shown(client, "O1")
    assert answer.status_code == 404
    said = {one["id"]: one["missing"] for one in listed(client)}
    assert said == {"O1": True, "O2": False}
    assert client.get("/api/document?id=O1").json()["missing"]
    written = answer.text + caplog.text
    assert "secret" not in written and "Quelqu" not in written


def listed(client):
    return client.get("/api/documents").json()["documents"]


def test_a_document_that_cannot_be_read_says_nothing_of_it(
    client, family, folder, caplog, monkeypatch
):
    (folder / "page.html").write_text("<script>alert('Barnabé')</script>")
    family._add("media", id="O1", path="page.html", mime="image/jpeg")
    family._add("media", id="O2", path="seen.png")
    family.tree.execute("COMMIT")
    family.tree.execute("BEGIN")
    answer = shown(client, "O1")
    assert answer.status_code == 422 and "alert" not in answer.text
    assert client.get("/api/document?id=O1").json()["pages"] == 1

    def denied(file, *_):
        raise PermissionError(13, "Permission denied", str(file))

    monkeypatch.setattr("geneacine.images.open_original", denied)
    answer = shown(client, "O2")
    assert answer.status_code == 503
    assert "seen" not in answer.text + caplog.text and "error 13" in caplog.text


def test_a_get_writes_only_in_the_cache_of_images(demo, data):
    demo.put("/api/document/turn?id=O0001&degrees=90")

    def content():
        return {
            str(file.relative_to(data)): file.read_bytes()
            for file in data.rglob("*")
            if file.is_file() and file.parent != data / "images"
        }

    before = content()
    listed(demo)
    for key in PICTURES:
        demo.get(f"/api/document?id={key}")
        shown(demo, key, size="screen")
    assert content() == before
    assert len([*(data / "images").iterdir()]) > 5


# How the user turned it


def test_a_document_stays_as_it_was_turned(demo, data):
    straight = Image.open(BytesIO(shown(demo, "O0001").content))
    assert demo.put("/api/document/turn?id=O0001&degrees=90").status_code == 204
    turned = Image.open(BytesIO(shown(demo, "O0001").content))
    assert turned.size == straight.size[::-1]
    assert demo.get("/api/document?id=O0001").json()["turn"] == 90
    # Another import and the round trip change nothing, and the tree did not move.
    report = import_gramps(data, FAMILY)
    assert report.updated == 0 and report.changed_here == []
    assert check_gedcom(data) == ({}, True)
    with closing(open_tree(data)) as tree:
        assert tree.execute("SELECT count(*) FROM batch").fetchone()[0] == 2
    assert demo.get("/api/document?id=O0001").json()["turn"] == 90
    # Unless the page wants it as it was.
    whole = Image.open(BytesIO(shown(demo, "O0001", turn=0).content))
    assert whole.size == straight.size
    demo.put("/api/document/turn?id=O0001&degrees=0")
    with closing(open_application(data)) as base:
        assert base.execute("SELECT * FROM turned").fetchall() == []


def test_another_page_cannot_turn_it(demo):
    answer = demo.put(
        "/api/document/turn?id=O0001&degrees=90",
        headers={"Origin": "https://evil.example"},
    )
    assert answer.status_code == 403
    assert demo.get("/api/document?id=O0001").json()["turn"] == 0
    assert demo.put("/api/document/turn?id=O0001&degrees=45").status_code == 422


# What a document is, whom it is about and when it is from


def test_a_lead_never_makes_somebody_concerned(family):
    for key in ("Ada", "Bob", "Cleo"):
        family.person(key)
    family._add("place", id="P1", label="Valbrume")
    family.event("Census", "1850", proof="candidat", person="Ada")
    family.event("Census", "1851", person="Bob")
    family.tree.execute("UPDATE event SET place = 'P1' WHERE proof = 'candidat'")
    family._add("media", id="O1", path="a.jpg")
    for event in ("E1", "E2"):
        family._add("media_link", media="O1", event=event)
    found = one(family)
    assert (found["people"], found["leads"]) == (["Bob"], ["Ada"])
    # Neither the place nor the date of the lead.
    assert (found["places"], found["date"]) == ([], "1851")
    said = read_document(family.tree, "O1", {})
    assert [(one["id"], one["lead"], one["about"]) for one in said["people"]] == [
        ("Ada", True, [{"what": "Census", "lead": True}]),
        ("Bob", False, [{"what": "Census"}]),
    ]
    assert said["places"] == []


def test_the_leads_of_the_invented_family(demo, data):
    add_proofs(data)
    with closing(open_tree(data)) as tree, batch(tree, "test", "a document"):
        (link,) = tree.execute(
            "SELECT id FROM child WHERE person = ? AND family = 'F9000'", (WEAVER,)
        ).fetchone()
        tree.execute(
            "INSERT INTO citation (id, source) SELECT 'C9', min(id) FROM source"
        )
        tree.execute(
            "INSERT INTO citation_link (citation, child) VALUES ('C9', ?)", (link,)
        )
        tree.execute("INSERT INTO media (id, path) VALUES ('O9', 'photos/famille.jpg')")
        tree.execute("INSERT INTO media_link (media, citation) VALUES ('O9', 'C9')")
        tree.execute("INSERT INTO media_link (media, event) VALUES ('O9', 'E9000')")
    said = {one["id"]: one for one in listed(demo)}["O9"]
    assert said["people"] == [] and said["leads"] == sorted([WEAVER, MILLER])
    assert NAMESAKE not in said["leads"]


def link(family, key, title="", **owner):
    family._add("media", id=key, path="x", title=title)
    if owner:
        family._add("media_link", media=key, **owner)


def test_the_type_is_only_said_when_something_tells_it(family):
    family.person("Ada", Birth="1850")
    family._add("place", id="P1", label="Valbrume")
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    face = {"x1": 1, "y1": 1, "x2": 9, "y2": 9}
    link(family, "cited", citation="C1")
    link(family, "source", source="S1")
    link(family, "framed", person="Ada", **face)
    link(family, "portrait", person="Ada", portrait=1)
    link(family, "place", place="P1")
    link(family, "said", "Acte de naissance d'Ada", person="Ada")
    link(family, "album", "Photo de l'album", citation="C1")
    link(family, "both", "Photo d'un acte", person="Ada")
    link(family, "person", "Ada, facteur au bourg", person="Ada")
    link(family, "event", event="E1")
    link(family, "nothing")
    # A postcard of the place where she was born says who she is no better.
    link(family, "mixed", place="P1")
    family._add("media_link", media="mixed", person="Ada")
    found = read_documents(family.tree)["documents"]
    assert {one["id"]: one["kind"] for one in found} == {
        **dict.fromkeys(("cited", "source", "said"), "acte"),
        **dict.fromkeys(("framed", "portrait", "album"), "photo"),
        "place": "lieu",
        **dict.fromkeys(("both", "person", "event", "nothing", "mixed"), "autre"),
    }


def test_the_date_says_what_it_is_the_date_of(family):
    family.person("Ada", Birth="1850", Death="1901")
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    link(family, "life", event="E1")
    family._add("media_link", media="life", event="E2")
    link(family, "quoted", citation="C1")
    family._add("citation_link", citation="C1", event="E2")
    link(family, "whole", source="S1")
    said = {
        one["id"]: (one["date"], one["dated"], one["from"], one["to"])
        for one in read_documents(family.tree)["documents"]
    }
    assert said == {
        "life": ("1850 – 1901", "event", "1850-01-01", "1901-12-31"),
        "quoted": ("1901", "event", "1901-01-01", "1901-12-31"),
        # A single record: the image shows what it proves.
        "whole": ("1901", "event", "1901-01-01", "1901-12-31"),
    }


def test_a_register_never_pretends_to_be_one_record(family):
    """One source for each record, as most trees have them, or a whole register."""
    years = ("1850", "1851", "1980")
    pages_of = {"one": ("Acte n° 4", "acte n°4"), "two": ("p. 1", "p. 2")}
    for source, pages in pages_of.items():
        family._add("source", id=source)
        for at, page in enumerate(pages):
            family.person(f"{source}{at}", Birth=years[at])
            family._add("citation", id=f"{source}{at}", source=source, page=page)
            (event,) = family.tree.execute("SELECT max(rowid) FROM event").fetchone()
            family._add("citation_link", citation=f"{source}{at}", event=f"E{event}")
        link(family, source.upper(), source=source)
    said = one(family, "ONE")
    assert (said["date"], said["dated"]) == ("1850 – 1851", "event")
    assert (said["people"], said["around"]) == (["one0", "one1"], [])
    assert not any(one["source"] for one in about(family, "ONE").values())
    said = one(family, "TWO")
    assert (said["date"], said["dated"]) == ("", None)
    assert (said["people"], said["around"]) == ([], ["two0", "two1"])
    assert all(one["source"] for one in about(family, "TWO").values())
    # The same page, but nobody lives that long.
    family.person("late", Birth=years[2])
    family._add("citation", id="late", source="one", page="ACTE N° 4")
    family._add("citation_link", citation="late", event="E5")
    assert one(family, "ONE")["date"] == "" and one(family, "ONE")["people"] == []


@pytest.mark.parametrize("what", ["person", "name", "family", "child", "event"])
def test_the_tree_of_a_cousin_is_not_a_record(family, monkeypatch, what):
    """Whatever it is cited on, without any page."""
    monkeypatch.setattr("geneacine.subjects.MOST_NAMED", 3)
    family._add("source", id="S1")
    link(family, "O1", source="S1")
    for at in range(4):
        father, child = f"father{at}", f"child{at}"
        family.person(father)
        family.person(child, Birth="1850")
        event = f"E{family.count}"
        family._add("name", id=at + 1, person=child, position=0)
        couple = family.couple(father, None, child)
        (row,) = family.tree.execute("SELECT max(id) FROM child").fetchone()
        cited = dict(person=child, name=at + 1, family=couple, child=row, event=event)
        family._add("citation", id=f"C{at}", source="S1")
        family._add("citation_link", citation=f"C{at}", **{what: cited[what]})
        if at == 0:
            assert one(family)["people"]
    assert (one(family)["people"], one(family)["date"]) == ([], "")


def test_a_crowd_cited_many_times_is_not_copied(family):
    """A trapped file of a few megabytes would fill the memory of the server."""
    crowd = {f"P{at}" for at in range(2_000)}
    family._add("event", id="E1", type="Census")
    for at in range(2_000):
        family._add("source", id=f"S{at}")
        family._add("citation", id=f"C{at}", source=f"S{at}")
        family._add("citation_link", citation=f"C{at}", event="E1")
    tracemalloc.start()
    assert single_records(family.tree, {("event", "E1"): crowd}) == set()
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert most < 10_000_000


def test_a_page_that_unfolds_stays_out_of_memory(family):
    """One letter of the first becomes eighteen."""
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1", page="\ufdfa" * 1_000_000)
    tracemalloc.start()
    single = single_records(family.tree)
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert single == {"S1"} and most < 10_000_000
    # Two long pages that begin the same are still two pages.
    family._add("citation", id="C2", source="S1", page="\ufdfa" * 1_000_001)
    assert single_records(family.tree) == set()


@pytest.mark.parametrize(
    ("first", "second", "single"),
    [
        ({"page": "vue 12"}, {}, False),
        ({"page": "p. 1, 2"}, {"page": "p. 12"}, False),
        ({"page": "Acte nº 4"}, {"page": "acte n° 4."}, True),
        ({"date": "1720"}, {"date": "1890"}, False),
        ({"date": "1850"}, {"date": "1890"}, True),
        ({"event": ("before", "1690")}, {"event": ("after", "1900")}, False),
        ({"event": ("before", "1890")}, {"event": ("after", "1900")}, True),
        # The birth and the death of a very old person, in one death record.
        ({"event": ("about", "1805")}, {"event": ("exact", "1896")}, True),
    ],
)
def test_citations_that_cannot_be_of_one_record(family, first, second, single):
    family._add("source", id="S1")
    link(family, "O1", source="S1")
    for key, said in {"C1": first, "C2": second}.items():
        family.person(key)
        days = (
            bounds({"kind": "exact", "start": said["date"]}) if "date" in said else ()
        )
        family._add(
            "citation",
            id=key,
            source="S1",
            page=said.get("page", ""),
            **dict(zip(("date_min", "date_max"), days, strict=False)),
        )
        family._add("citation_link", citation=key, person=key)
        if "event" in said:
            family.event("Census", said["event"], person=key)
            family._add("citation_link", citation=key, event=f"E{family.count}")
    assert one(family)["people"] == (["C1", "C2"] if single else [])


def about(family, key):
    said = read_document(family.tree, key, {})["people"]
    return {one["id"]: one for one in said}


def test_a_citation_of_the_document_itself_dates_it(family):
    family.person("Ada", Birth="1850")
    family._add("source", id="S1")
    family.tree.execute(
        "INSERT INTO citation (id, source, date, date_min, date_max)"
        " SELECT 'C1', 'S1', date, date_min, date_max FROM event"
    )
    link(family, "O1")
    family._add("citation_link", citation="C1", media="O1")
    assert (one(family)["date"], one(family)["dated"]) == ("1850", "citation")


def test_the_source_of_a_photo_does_not_lend_it_its_events(family):
    """The photo of a garden, that a letter tells of. The letter proves a birth too."""
    family.person("Bob", Birth="1820")
    family._add("source", id="S1")
    family._add("citation", id="C1", source="S1")
    family._add("citation_link", citation="C1", event="E1")
    link(family, "O1", title="Le jardin")
    family._add("citation_link", citation="C1", media="O1")
    assert (one(family)["date"], one(family)["dated"]) == ("", None)


def test_the_folders_tell_the_type_and_stay_here(family, client):
    family.person("Ada", Birth="1850")
    paths = {
        "acts": "Famille/Actes_naissance/a.jpg",
        "booklets": "livrets\\b.jpg",
        "photos": "actes/photos/c.jpg",
        "none": "divers/d.jpg",
        "named": "divers/acte-7.jpg",
    }
    for key, path in paths.items():
        family._add("media", id=key, path=path)
        family._add("media_link", media=key, person="Ada")
    # What the user wrote in the title is better.
    family._add("media", id="titled", path="actes/e.jpg", title="Portrait d'Ada")
    found = read_documents(family.tree)["documents"]
    assert {one["id"]: one["kind"] for one in found} == {
        **dict.fromkeys(("acts", "booklets", "named"), "acte"),
        **dict.fromkeys(("photos", "titled"), "photo"),
        "none": "autre",
    }
    family.tree.execute("COMMIT")
    family.tree.execute("BEGIN")
    answers = [client.get(f"/api/document{one}").text for one in ("s", "?id=acts")]
    assert not any("Actes_naissance" in one or "divers/" in one for one in answers)


def test_only_the_folders_inside_that_of_the_documents_tell_the_type(family, folder):
    """Some trees hold whole paths."""
    outside = folder.parent / "photos"
    paths = {
        "inside": folder / "actes" / "a.jpg",
        "above": outside / "b.jpg",
        "climbing": "../photos/c.jpg",
        "windows": "C:\\photos\\d.jpg",
        "back": folder / "photos" / ".." / "e.jpg",
    }
    for key, path in paths.items():
        family._add("media", id=key, path=str(path))
    found = read_documents(family.tree)["documents"]
    assert {one["id"]: one["kind"] for one in found} == {
        **dict.fromkeys(paths, "autre"),
        "inside": "acte",
    }


def test_a_document_attached_twice_says_each_thing_once(family):
    family.person("Ada", Birth="1850")
    link(family, "O1", event="E1")
    for owner in ({"event": "E1"}, {"person": "Ada"}, {"person": "Ada"}):
        family._add("media_link", media="O1", **owner)
    (ada,) = read_document(family.tree, "O1", {})["people"]
    assert ada["about"] == [{"what": "Birth"}, {"what": "person"}]


def test_a_trapped_tree_gives_a_short_answer(family, monkeypatch):
    monkeypatch.setattr("geneacine.gallery.SHOWN", 50)
    link(family, "O1")
    for n in range(100):
        family.person(f"I{n}", Birth="1850")
        family._add("media_link", media="O1", person=f"I{n}")
    assert len(read_document(family.tree, "O1", {})["people"]) == 50
    assert LINKS and person.SHOWN


def test_the_images_are_closed_without_a_password(demo):
    demo.delete("/api/session")
    for address in ("documents", "document?id=O0001", "document/image?id=O0001"):
        assert demo.get(f"/api/{address}").status_code == 401
    assert demo.put("/api/document/turn?id=O0001&degrees=90").status_code == 401


def test_the_original_is_only_read(demo, monkeypatch):
    opened = []
    real = os.open

    def noted(file, flags, *mode, **how):
        opened.append((str(file), flags))
        return real(file, flags, *mode, **how)

    monkeypatch.setattr("geneacine.images.os.open", noted)
    shown(demo, "O0001")
    said = {flags for file, flags in opened if file.endswith("famille.jpg")}
    assert said and all(flags & os.O_ACCMODE == os.O_RDONLY for flags in said)


def test_a_folder_that_holds_the_cache_is_not_read(demo, data, monkeypatch):
    for folder in (data / "images", data, data.parent):
        monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
        assert not demo.get("/api/documents").json()["folder"]
    monkeypatch.setenv("GENEACINE_MEDIA", str(data / "envois"))
    assert demo.get("/api/documents").json()["folder"]


def test_a_file_that_cannot_be_read_hides_nothing_else(demo, monkeypatch, caplog):
    def refuse(self, file):
        raise PermissionError(errno.EACCES, "refused", str(file))

    monkeypatch.setattr(Images, "count_pages", refuse)
    said = demo.get("/api/document?id=O0004").json()
    assert said["pages"] is said["all_pages"] is None
    assert said["people"] and said["sources"]
    assert "livret" not in caplog.text


@pytest.mark.parametrize("already", [False, True])
def test_an_image_nobody_waits_for_is_not_drawn(demo, monkeypatch, already):
    """The browser leaves: the server does too."""
    seen = []

    async def endless(self, *_):
        seen.append("began")
        try:
            await asyncio.sleep(60)
        finally:
            seen.append("stopped")

    monkeypatch.setattr(Images, "draw", endless)
    cookie = "; ".join(f"{name}={value}" for name, value in demo.cookies.items())
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/api/document/image",
        "query_string": b"id=O0001",
        "root_path": "",
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 443),
        "headers": [(b"host", b"127.0.0.1"), (b"cookie", cookie.encode())],
    }

    async def ask():
        async def receive():
            while not (seen or already):
                await asyncio.sleep(0.01)
            return {"type": "http.disconnect"}

        async def send(_):
            pass

        async with asyncio.timeout(10):
            await demo.app(scope, receive, send)

    asyncio.run(ask())
    assert seen == ([] if already else ["began", "stopped"])


def test_windows_paths_are_found_and_still_confined(client, family, folder):
    (folder / "sub").mkdir()
    Image.new("RGB", (30, 20), "red").save(folder / "sub" / "ok.png")
    family._add("media", id="O1", path="sub\\ok.png")
    family._add("media", id="O2", path="..\\secret.png")
    family.tree.execute("COMMIT")
    family.tree.execute("BEGIN")
    assert shown(client, "O1").status_code == 200
    assert shown(client, "O2").status_code == 404


def test_direct_links_are_not_mixed_with_other_pages_of_the_source(family):
    family.person("Ada", Birth="1850", Census="1870")
    family.person("Bob", Death="1890")
    family.event("Military Service", "1875", proof="candidat", person="Bob")
    family._add("source", id="S1", title="Registre")
    family._add("citation", id="C1", source="S1", page="p. 1")
    family._add("citation", id="C2", source="S1", page="p. 2")
    family._add("citation_link", citation="C1", event="E2")
    family._add("citation_link", citation="C2", event="E1")
    family._add("citation_link", citation="C2", event="E3")
    link(family, "O1", citation="C1")
    family._add("media_link", media="O1", event="E4")
    family._add("media_link", media="O1", source="S1")
    said = read_document(family.tree, "O1", {})
    by_id = {one["id"]: one for one in said["people"]}
    assert not by_id["Ada"]["source"] and not by_id["Ada"]["lead"]
    assert by_id["Ada"]["about"] == [{"what": "Census"}]
    assert not by_id["Bob"]["source"] and by_id["Bob"]["lead"]
    assert by_id["Bob"]["about"] == [{"what": "Military Service", "lead": True}]
    assert [one["page"] for one in said["sources"]] == ["p. 1"]


def test_mixed_and_open_ended_dates_stay_consistent(family):
    family.person("Ada", Birth="1850")
    text = '{"kind": "text", "text": "Noël"}'
    family._add("event", id="E9", type="Burial", date=text)
    family.event("Death", ("before", "1850"), person="Ada")
    family.event("Census", ("after", "1860"), person="Ada")
    link(family, "mixed", title="acte_naissance", event="E1")
    family._add("media_link", media="mixed", event="E9")
    link(family, "until", event="E1")
    family._add("media_link", media="until", event="E2")
    link(family, "since", event="E1")
    family._add("media_link", media="since", event="E3")
    said = {one["id"]: one for one in read_documents(family.tree)["documents"]}
    assert said["mixed"]["kind"] == "acte"
    # The year of the one that has no end is not forgotten.
    family.event("Census", ("after", "1850"), person="Ada")
    family.event("Census", "1840", person="Ada")
    link(family, "open", event="E4")
    family._add("media_link", media="open", event="E5")
    (last,) = (
        one for one in read_documents(family.tree)["documents"] if one["id"] == "open"
    )
    assert (last["date"], last["from"], last["to"]) == (
        "depuis 1840",
        "1840-01-01",
        None,
    )
    dates = {k: (v["date"], v["from"], v["to"]) for k, v in said.items()}
    assert dates == {
        "mixed": ("1850", "1850-01-01", "1850-12-31"),
        "until": ("jusqu’en 1850", None, "1850-12-31"),
        "since": ("depuis 1850", "1850-01-01", None),
    }
