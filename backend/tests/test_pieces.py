"""What a search takes on a site: from where, how much, and what is kept of it."""

import shutil
import sqlite3
import ssl
import time
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from build_family import MEDIA
from test_proposal import NIGHT as STARTED
from test_research import DONATIEN, add, start

from geneacine import pieces
from geneacine.cli import main
from geneacine.desk import as_lot
from geneacine.proposal import Bad, submit
from geneacine.tree import open_to_read

SESSION = "recherche 20261228T010000"
PUBLIC = "93.184.216.34"
RECORD = MEDIA / "actes" / "registre.png"
PAGE = """<html><head><meta charset="iso-8859-1"><style>p {}</style></head><body>
<h1>Relevé</h1><script>var x = "caché"</script>
<p>Né le <b>3 mai</b>
1853</p><table><tr><td>Tisserel</td><td>Firmin</td></tr></table></body></html>"""


class Site(BaseHTTPRequestHandler):
    """Each path is what the site does."""

    def do_GET(self):
        self.server.asked.append(self.path)
        path = self.path.partition("?")[0]
        given = {
            "/acte.png": ("image/png", RECORD.read_bytes()),
            # Not an image that the invented family already has.
            "/autre.png": ("image/png", RECORD.read_bytes() + b"\0"),
            "/livret.pdf": (
                "application/octet-stream",
                (MEDIA / "actes" / "livret.pdf").read_bytes(),
            ),
            "/page": ("text/html", PAGE.encode("latin-1")),
            "/vide": ("text/html", b"<script>load()</script>"),
            "/faux.png": ("image/png", b"\x89PNG\r\n\x1a\nnothing else"),
            "/programme": ("application/x-sh", b"#!/bin/sh\n"),
            "/long": ("text/plain", b"mot " * pieces.LONGEST_TEXT),
            "/lourd": ("image/png", bytes(3000)),
        }
        if path == "/ailleurs":
            self.send_response(302)
            self.send_header("Location", self.path.partition("?")[2])
            self.end_headers()
        elif path in ("/lent", "/coupe"):
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            for _ in range(30 if path == "/lent" else 1):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.1)
        elif path in given:
            self.send_response(200)
            self.send_header("Content-Type", given[path][0])
            self.end_headers()
            self.wfile.write(given[path][1])
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *_):
        pass


@pytest.fixture
def site(certificate, monkeypatch):
    """`https://site.invalid` is here, at an address that is said to be public. Every
    other name is its own address."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate / "cert", certificate / "key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.asked, server.joined = [], []
    server.handle_error = lambda *_: None
    server.names = {"site.invalid": [PUBLIC], "autre.invalid": [PUBLIC]}

    def resolve(name, port, *_):
        found = server.names.get(name, [name])
        return [(0, 0, 0, "", (address, port)) for address in found]

    def join(there, *more):
        server.joined.append(there)
        joined = pieces.socket.socket()
        joined.connect(server.server_address)
        return joined

    monkeypatch.setattr(pieces.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(pieces.socket, "create_connection", join)
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate / "cert"))
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def line(queue, base):
    number = add(queue, person=DONATIEN)
    start(base, number, SESSION)
    base.execute("UPDATE research SET started_at = '2026'")
    return number


def take(base, line, path):
    return pieces.take(base, line, f"https://site.invalid{path}")


def kept(data):
    folder = data / "pieces"
    return sorted(file.name for file in folder.iterdir()) if folder.exists() else []


# From where


@pytest.mark.parametrize(
    "address",
    [
        "http://site.invalid/acte.png",
        "file:///etc/hostname",
        "ftp://site.invalid/acte.png",
        "https://site.invalid:8443/acte.png",
        "https://moi:secret@site.invalid/acte.png",
        "https://",
        "https://[::1/",
        "https://[site.invalid:8443]/acte.png",
        "https://site.invalid/" + "a" * 700,
        "https://127.0.0.1/",
        "https://10.0.0.8/",
        "https://192.168.1.1/",
        "https://169.254.169.254/latest/meta-data",
        "https://100.100.100.100/",
        "https://0.0.0.0/",
        "https://224.0.0.1/",
    ],
)
def test_only_a_public_address_over_https_is_asked(site, base, line, data, address):
    with pytest.raises(Bad):
        pieces.take(base, line, address)
    assert site.joined == [] and site.asked == [] and kept(data) == []


def test_one_private_address_among_others_is_enough_to_refuse(site, base, line):
    site.names["site.invalid"] = [PUBLIC, "127.0.0.1"]
    with pytest.raises(Bad, match="public"):
        take(base, line, "/acte.png")
    assert site.joined == []


def test_the_address_that_was_looked_at_is_the_one_joined(site, base, line):
    """A name that answers something else the next time leads nowhere."""
    answers = iter([[PUBLIC], ["127.0.0.1"]])

    class Moving(dict):
        def get(self, name, default):
            return next(answers)

    site.names = Moving()
    take(base, line, "/acte.png")
    assert site.joined == [(PUBLIC, 443)]


@pytest.mark.parametrize(
    "there",
    [
        "https://127.0.0.1/acte.png",
        "https://169.254.169.254/",
        "http://site.invalid/acte.png",
        "//10.0.0.8/acte.png",
        "file:///etc/hostname",
    ],
)
def test_a_redirection_is_looked_at_like_an_address(site, base, line, data, there):
    with pytest.raises(Bad):
        take(base, line, f"/ailleurs?{there}")
    assert len(site.asked) == 1 and kept(data) == []


def test_a_redirection_is_followed_a_few_times(site, base, line):
    found = take(base, line, "/ailleurs?/acte.png")
    assert found["address"] == "https://site.invalid/acte.png"
    site.asked.clear()
    # An address that leads to itself.
    with pytest.raises(Bad, match="sans fin"):
        take(base, line, "/ailleurs?")
    assert len(site.asked) == pieces.REDIRECTIONS + 1


def test_a_site_that_is_not_who_it_says_is_refused(site, base, line):
    with pytest.raises(Bad, match="SSLCertVerificationError"):
        pieces.take(base, line, "https://autre.invalid/acte.png")
    assert site.asked == []


# How much


def test_what_takes_too_much_is_given_up(site, base, line, data, monkeypatch):
    monkeypatch.setattr(pieces, "SLOWEST", 0.5)
    began = time.monotonic()
    with pytest.raises(Bad, match="rien trouvé"):
        take(base, line, "/lent")
    assert time.monotonic() - began < 2
    monkeypatch.setattr(pieces, "SLOWEST", 60)
    with pytest.raises(Bad, match="trop longue"):
        take(base, line, "/long")
    monkeypatch.setattr(pieces, "LARGEST", 2999)
    with pytest.raises(Bad, match="dépasse"):
        take(base, line, "/lourd")
    monkeypatch.setattr("geneacine.portraits.LARGEST_FOLDER", 10)
    with pytest.raises(Bad, match="place"):
        take(base, line, "/page")
    assert kept(data) == []


def test_a_search_takes_so_many_pieces_each_time(site, base, line, monkeypatch):
    monkeypatch.setattr(pieces, "MOST", 2)
    take(base, line, "/page")
    take(base, line, "/acte.png")
    with pytest.raises(Bad, match="2 pièces au plus"):
        take(base, line, "/livret.pdf")
    base.execute("UPDATE research SET started_at = '2999' WHERE id = ?", (line,))
    take(base, line, "/livret.pdf")


# What is kept


def test_an_image_is_kept_as_the_site_gave_it(site, base, line, data):
    before = {file: file.stat().st_mtime_ns for file in MEDIA.rglob("*")}
    found = take(base, line, "/acte.png")
    file = data / found["path"]
    assert file.read_bytes() == RECORD.read_bytes()
    assert found["path"] == f"pieces/{sha256(RECORD.read_bytes()).hexdigest()}.png"
    assert (file.stat().st_mode & 0o777, file.parent.stat().st_mode & 0o777) == (
        0o600,
        0o700,
    )
    assert found["address"] == "https://site.invalid/acte.png" and found["taken_at"]
    # What is shown was drawn again, in the closed process.
    assert pieces.show(found).startswith(b"\xff\xd8\xff")
    assert take(base, line, "/acte.png")["id"] == found["id"]
    assert before == {file: file.stat().st_mtime_ns for file in MEDIA.rglob("*")}


def test_another_page_of_a_pdf_has_its_own_number(site, base, line, data):
    first = take(base, line, "/livret.pdf")
    assert first["path"].endswith(".pdf") and pieces.count_pages(first) > 1
    asked = len(site.asked)
    second = pieces.turn(base, line, first["id"], 2)
    assert second["id"] != first["id"] and second["path"] == first["path"]
    assert pieces.show(second) != pieces.show(first)
    assert len(site.asked) == asked and len(kept(data)) == 1
    with pytest.raises(Bad, match="ne s’ouvre pas"):
        pieces.turn(base, line, first["id"], 900)


def test_a_page_is_kept_as_its_text(site, base, line, data):
    found = take(base, line, "/page")
    assert found["path"].endswith(".txt")
    text = (data / found["path"]).read_text()
    assert text == "Relevé\nNé le 3 mai 1853\n| Tisserel | Firmin"
    assert pieces.show(found) == text and pieces.as_image(found) is None


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("/rien", "404"),
        ("/coupe", "IncompleteRead|rien trouvé"),
        ("/vide", "navigateur"),
        ("/faux.png", "ne s’ouvre pas"),
        ("/programme", "ni une image"),
    ],
)
def test_what_is_no_piece_is_not_kept(site, base, line, data, path, why):
    with pytest.raises(Bad, match=why):
        take(base, line, path)
    assert kept(data) == []
    assert base.execute("SELECT count(*) FROM piece").fetchone()[0] == 0


def test_what_a_browser_received_goes_through_the_same_controls(
    queue, base, line, data, monkeypatch
):
    page, file = "https://site.invalid/registre?vue=7", "https://site.invalid/f"
    found = pieces.receive(base, line, page, file, RECORD.read_bytes())
    assert (found["address"], found["given_by"]) == (page, file)
    assert (data / found["path"]).read_bytes() == RECORD.read_bytes()
    for given, content, why in (
        (page, b"<html>", "ni une image"),
        (page, b"\x89PNG\r\n\x1a\nnothing else", "ne s’ouvre pas"),
        ("file:///etc/passwd", RECORD.read_bytes() + b"\0", "https"),
        (f"{page}&nom=Zéphyr+Aubépine", RECORD.read_bytes() + b"\0", "demandée"),
    ):
        with pytest.raises(Bad, match=why):
            pieces.receive(base, line, given, file, content)
    monkeypatch.setattr(pieces, "MOST", 1)
    with pytest.raises(Bad, match="1 pièces au plus"):
        pieces.receive(base, line, page, file, RECORD.read_bytes())
    assert len(kept(data)) == 1


def test_a_copy_seen_in_the_browser_does_not_replace_the_archives(site, base, line):
    """An address that was reached here says more than one that a browser told."""
    found = take(base, line, "/acte.png")
    copy, file = "https://copie.invalid/billet", "https://copie.invalid/f"
    same = pieces.receive(base, line, copy, file, RECORD.read_bytes())
    assert (same["id"], same["address"]) == (found["id"], found["address"])
    assert same["given_by"] is None


# In a lot


def lot_with(number):
    act = {
        "source": {"titre": "Registre de Saint-Essai"},
        "page": "1841, acte n° 2",
        "extrait": "Firmin Tisserel, meunier",
        "piece": number,
        "concerne": ["donatien"],
    }
    person = {"numero": DONATIEN, "nom_attendu": "Donatien Tisserel"}
    return {
        "pourquoi": "Un essai",
        "personnes": {"donatien": person},
        "actes": {"acte": act},
    }


def test_a_lot_cites_a_piece(site, queue, base, line, data, capsys):
    piece = take(base, line, "/autre.png")
    lot = as_lot(base, line, lot_with(piece["id"]))
    # The same text each time: written twice, a lot is known by it.
    assert lot == as_lot(base, line, lot_with(piece["id"]))
    found = submit(data, lot, write=True)
    assert found["ecrit"] and found["session"] == SESSION, found
    assert "deja_ecrit" in submit(data, lot, write=True)
    with closing(open_to_read(data)) as tree:
        media = tree.execute(
            "SELECT * FROM media WHERE path = ?", (piece["path"],)
        ).fetchone()
        (said,) = tree.execute(
            "SELECT attributes FROM citation WHERE id = ?",
            (found["numeros"]["actes"]["acte"],),
        ).fetchone()
    assert media["mime"] == "image/png" and piece["address"] in said
    shown = queue.get("/api/document/image", params={"id": media["id"]})
    assert shown.status_code == 200, shown.text
    (data / piece["path"]).unlink()
    main(["verifier"])
    assert f"dont le fichier manque : 1 ({media['id']})" in capsys.readouterr().out


def test_a_text_is_cited_by_its_address(site, base, line, data):
    piece = take(base, line, "/page")
    said = lot_with(piece["id"])
    said["actes"]["acte"]["adresse"] = "https://site.invalid/une-autre"
    act = as_lot(base, line, said)["actes"]["acte"]
    assert act["adresse"] == piece["address"] and "image" not in act
    assert submit(data, as_lot(base, line, said), write=False).get("refuse") is None


def test_a_piece_of_another_search_is_not_cited(site, queue, base, line):
    piece = take(base, line, "/acte.png")
    other = add(queue, "Autre chose")
    start(base, other, "recherche 20271228T010000")
    with pytest.raises(Bad, match="pas de pièce"):
        as_lot(base, other, lot_with(piece["id"]))


def test_a_lot_reaches_no_other_file_of_the_data_folder(ready, data):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    (data / "pieces").mkdir()
    (data / "pieces" / "x.png").write_bytes(RECORD.read_bytes())
    for name in ("pieces/x.png", "pieces/../arbre.png", "arbre.sqlite"):
        lot = lot_with(1) | {"session": STARTED}
        del lot["actes"]["acte"]["piece"]
        lot["actes"]["acte"]["image"] = {"fichier": name, "sha256": "0" * 64}
        assert "refuse" in submit(data, lot, write=False)


def test_an_older_base_gets_the_table(data):
    from geneacine.application import open_application

    open_application(data).close()
    with closing(sqlite3.connect(data / "application.sqlite")) as old:
        old.execute("DROP TABLE piece")
    with closing(open_application(data)) as base:
        assert base.execute("SELECT count(*) FROM piece").fetchone() == (0,)
        base.execute("ALTER TABLE piece DROP COLUMN given_by")
    with closing(open_application(data)) as base:
        assert base.execute("SELECT given_by FROM piece").fetchall() == []
