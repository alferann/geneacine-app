"""What a search takes on a site: the image, the PDF or the text that the site gave.

The search gives an address, and the program goes there itself: what is kept is thus
not what somebody says to have read. The address comes from pages that anybody can
write, so that it could lead inside this machine: only `https` is followed, to a public
address, looked at when connecting, and again after each redirection.

What a site only gives to a browser comes from chrome.py instead, that received it.

An image and a PDF are only opened by draw.py. They can enter the tree as documents. Of
a page, only its text is kept: a record cites it by its address.
"""

import asyncio
import json
import re
import signal
import socket
import sqlite3
import ssl
from collections.abc import Iterator
from contextlib import closing, contextmanager
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException, HTTPResponse, HTTPSConnection
from io import BytesIO
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from .documents import PIECE, PIECES, find
from .draw import is_pdf
from .images import Images, Unprotected, Unreadable
from .news import now
from .portraits import has_room
from .proposal import Bad
from .reading import mask_for_searches
from .tree import data_folder, open_to_read, write_file

LARGEST = 50 * 2**20
# In seconds, for all of it: a site can also give one byte at a time.
SLOWEST = 60
REDIRECTIONS = 5
# What a lot takes, with room for the letters that are written as "%C3%A9".
LONGEST_ADDRESS = 600
# For one start of a search: pages of text, images, and pages of a PDF.
MOST = 40
# The text of a page is given whole to both models, or not at all.
LARGEST_PAGE, LONGEST_TEXT = 5 * 2**20, 60_000
STARTS = {
    b"\xff\xd8\xff": "jpg",
    b"\x89PNG\r\n\x1a\n": "png",
    b"GIF8": "gif",
    b"II*\0": "tif",
    b"MM\0*": "tif",
    b"II+\0": "tif",
    b"MM\0+": "tif",
}
TEXTS = {"text/html", "application/xhtml+xml", "text/plain"}
TEXT = re.compile(rf"{PIECES}/[0-9a-f]{{64}}\.txt")
CHARSET = re.compile(rb"""<meta[^>]{0,200}charset=["']?([\w-]{1,40})""", re.I)
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible)", "Accept-Encoding": "identity"}
SILENT = "le site n’a pas répondu, ce n’est pas « rien trouvé »"
# The site is not to blame, and the search is not told that somebody is confidential.
REFUSED = "cette adresse ne peut pas être demandée, ce n’est pas « rien trouvé »"


# On the network


def is_public(address: str) -> bool:
    said = ip_address(address)
    return said.is_global and not said.is_multicast


class _Public(HTTPSConnection):
    """Goes to the very address that was looked at: a name can answer another one the
    next time that it is asked."""

    def connect(self) -> None:
        # Version 4 alone: version 6 has many ways to write an address of version 4.
        found = socket.getaddrinfo(
            self.host, self.port, socket.AF_INET, socket.SOCK_STREAM
        )
        there = [address[0] for *_, address in found]
        if not all(map(is_public, there)):
            raise Bad("cette adresse n’est pas sur l’internet public")
        plain = socket.create_connection((there[0], self.port), self.timeout)
        try:
            context = ssl.create_default_context()
            self.sock = context.wrap_socket(plain, server_hostname=self.host)
        except BaseException:
            plain.close()
            raise


@contextmanager
def _within(seconds: float) -> Iterator[None]:
    """All that is inside, the name, the site and what it sent. In the main thread."""

    def stop(*_: object) -> None:
        raise TimeoutError

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def _split(address: str) -> tuple[str, str, str]:
    """The address as it is asked, its site, and the rest."""
    try:
        said = urlsplit(address.strip())
        site = (said.hostname or "").encode("idna").decode()
        port = said.port
    except ValueError:  # UnicodeError is one
        raise Bad("cette adresse est illisible") from None
    if len(address) > LONGEST_ADDRESS:
        raise Bad(f"une adresse de {LONGEST_ADDRESS} caractères au plus est attendue")
    if said.scheme != "https":
        raise Bad("une adresse qui commence par https:// est attendue")
    # Between brackets, a name can hold a port that urlsplit does not see.
    if not site or port not in (None, 443) or {"@", "["} & {*said.netloc}:
        raise Bad("une adresse sans port ni mot de passe est attendue")
    path = quote(said.path or "/", safe="/%:@!$&'()*+,;=~")
    if said.query:
        path += "?" + quote(said.query, safe="/%:@!$&'()*+,;=~?")
    return f"https://{site}{path}", site, path


def site_of(address: str) -> str:
    """Only of an address that could be asked: others are read in several ways."""
    return _split(address)[1]


def withheld(address: str) -> bool:
    """Check again on each trip: a search may know a name read before a mark."""
    with closing(open_to_read(data_folder())) as tree:
        tree.execute("BEGIN")
        return mask_for_searches(tree).names_masked(address)


def _fetch(address: str) -> tuple[str, str, bytes]:
    """Where it really was, what the site says that it is, and what it gave."""
    for _ in range(REDIRECTIONS + 1):
        address, site, path = _split(address)
        if withheld(address):
            raise Bad(REFUSED)
        there = _Public(site, timeout=SLOWEST)
        try:
            there.request("GET", path, headers=HEADERS)
            given = there.getresponse()
            if given.status not in (301, 302, 303, 307, 308):
                return address, *_receive(given)
            address = urljoin(address, given.getheader("Location", ""))
        finally:
            there.close()
    raise Bad("cette adresse renvoie sans fin à une autre")


def _receive(given: HTTPResponse) -> tuple[str, bytes]:
    if given.status != 200:
        raise Bad(f"le site répond {given.status}, ce n’est pas « rien trouvé »")
    if given.getheader("Content-Encoding", "identity") != "identity":
        raise Bad("le site répond dans un format qui n’a pas été demandé")
    content = given.read(LARGEST + 1)
    if len(content) > LARGEST:
        raise Bad(f"cette pièce dépasse {LARGEST >> 20} Mo")
    if given.length:
        raise Bad(SILENT)
    return given.getheader("Content-Type", ""), content


# What it is


def _read_kind(said: str, content: bytes) -> str:
    """Its own first bytes count more than what the site says of it."""
    for start, kind in STARTS.items():
        if content.startswith(start):
            return kind
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp"
    if said.partition(";")[0].strip().lower() in TEXTS:
        return "txt"
    if is_pdf(BytesIO(content)):
        return "pdf"
    raise Bad("ce n’est ni une image, ni un PDF, ni une page de texte")


class _Page(HTMLParser):
    """The text that a page shows, a line for each block."""

    HIDDEN = {"script", "style", "template", "noscript", "svg"}
    INLINE = set("a abbr b bdi cite em font i mark q s small span strong sub u".split())

    def __init__(self) -> None:
        super().__init__()
        self.said: list[str] = []
        self.hidden = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if not self.hidden and tag in self.HIDDEN:
            self.hidden = tag
        elif tag in ("td", "th"):
            self.said.append(" | ")
        elif tag not in self.INLINE:
            self.said.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = ""
        elif tag not in self.INLINE | {"td", "th"}:
            self.said.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            # The lines of the source are not those of the page.
            self.said.append(re.sub(r"\s+", " ", data))


def _read_text(said: str, content: bytes) -> str:
    if len(content) > LARGEST_PAGE:
        raise Bad("cette page est trop longue : en prendre une plus précise")
    declared = re.search(r"charset=[\"']?([\w-]+)", said, re.I)
    inside = CHARSET.search(content[:4096])
    charset = declared[1] if declared else inside[1].decode() if inside else "utf-8"
    try:
        text = content.decode(charset, "replace")
    except (LookupError, UnicodeError):
        text = content.decode(errors="replace")
    if "text/plain" not in said.lower():
        page = _Page()
        page.feed(text)
        page.close()
        text = "".join(page.said)
    lines = (" ".join(line.split()) for line in text.splitlines())
    text = "\n".join(line for line in lines if line.strip("| "))
    if not text:
        raise Bad("cette page est vide sans un navigateur : ce n’est pas une réponse")
    if len(text) > LONGEST_TEXT:
        raise Bad("cette page est trop longue : en prendre une plus précise")
    return text


# Taking and showing


def take(base: sqlite3.Connection, line: int, address: str) -> dict:
    """The piece at this address, kept for this line of the queue."""
    _count(base, line)
    try:
        with _within(SLOWEST):
            address, said, content = _fetch(address)
            kind = _read_kind(said, content)
            if kind == "txt":
                content = _read_text(said, content).encode()
    except (OSError, HTTPException) as error:
        raise Bad(f"{SILENT} ({type(error).__name__})") from None
    return _keep(base, line, address, kind, content)


def receive(
    base: sqlite3.Connection, line: int, page: str, address: str, content: bytes
) -> dict:
    """What the browser received on this page: an image or a PDF, as the site gave it.
    A record cites the page, where anybody can see it again."""
    _count(base, line)
    if withheld(page) or withheld(address):
        raise Bad(REFUSED)
    site_of(page)
    return _keep(base, line, page, _read_kind("", content), content, address)


def _keep(
    base: sqlite3.Connection,
    line: int,
    address: str,
    kind: str,
    content: bytes,
    given_by: str | None = None,
) -> dict:
    folder = data_folder() / PIECES
    path = f"{PIECES}/{sha256(content).hexdigest()}.{kind}"
    file = data_folder() / path
    if new := not file.exists():
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or not has_room(folder, len(content)):
            raise Bad("il n’y a plus de place pour les pièces : arrêter d’en prendre")
        write_file(file, content)
    try:
        show({"path": path, "page": 1})
    except Bad:
        # A site can call an image what is not one.
        if new:
            file.unlink()
        raise
    return _note(base, line, address, path, 1, given_by)


def turn(base: sqlite3.Connection, line: int, number: int, page: int) -> dict:
    """Another page of a piece that this line already has."""
    _count(base, line)
    piece = read_piece(base, line, number)
    show(piece | {"page": page})
    return _note(base, line, piece["address"], piece["path"], page, piece["given_by"])


def read_piece(base: sqlite3.Connection, line: int, number: int) -> dict:
    """One of another search is not to be cited: nobody looked at it for this one."""
    found = base.execute(
        "SELECT * FROM piece WHERE id = ? AND research = ?", (number, line)
    )
    names = [column[0] for column in found.description]
    row = found.fetchone()
    if row is None:
        raise Bad(f"cette recherche n’a pas de pièce {number}")
    return dict(zip(names, row, strict=True))


def show(piece: dict) -> str | bytes:
    """Its text, or a clean JPEG of its page."""
    if TEXT.fullmatch(piece["path"]):
        if piece["page"] != 1:
            raise Bad("un texte n’a qu’une page")
        return (data_folder() / piece["path"]).read_text()
    try:
        file = _file(piece)
        return asyncio.run(Images(data_folder()).draw(file, "screen", piece["page"]))
    except Unreadable:
        raise Bad("cette image ou cette page de PDF ne s’ouvre pas") from None
    except Unprotected:
        raise Bad("ce serveur ne peut ouvrir aucune image sans danger") from None


def count_pages(piece: dict) -> int:
    if TEXT.fullmatch(piece["path"]):
        return 1
    try:
        return asyncio.run(Images(data_folder()).count_pages(_file(piece)))
    except (Unreadable, Unprotected):
        return 1


def as_image(piece: dict) -> dict | None:
    """As a lot cites it, None for a text."""
    found = PIECE.fullmatch(piece["path"])
    return found and {"fichier": piece["path"], "sha256": found[1]}


def drop_unused(data: Path, base: sqlite3.Connection) -> None:
    """What the last start of a search took, once it is over, and that its lot does not
    cite. A file goes before its line: stopped in between, this is done again."""
    rows = base.execute(
        "SELECT piece.id, address, path, lot FROM piece"
        " JOIN research ON research.id = research"
        " WHERE state NOT IN ('en_cours', 'a_relire') AND taken_at >= started_at"
    ).fetchall()
    unused = [row for row in rows if not _is_cited(*row[1:])]
    if not unused:
        return
    with closing(open_to_read(data)) as tree:
        kept = {row[0] for row in tree.execute("SELECT path FROM media")}
    for number, _, path, _ in unused:
        others = base.execute(
            "SELECT 1 FROM piece WHERE path = ? AND id <> ?", (path, number)
        )
        if path not in kept and not others.fetchone():
            (data / path).unlink(missing_ok=True)
        base.execute("DELETE FROM piece WHERE id = ?", (number,))


def _is_cited(address: str, path: str, lot: str | None) -> bool:
    """As desk.as_lot() writes it: the file of an image, the address of a text."""
    acts = (json.loads(lot or "{}").get("actes") or {}).values()
    if TEXT.fullmatch(path):
        return any(act.get("adresse") == address for act in acts)
    return any((act.get("image") or {}).get("fichier") == path for act in acts)


def _file(piece: dict) -> Path:
    if file := find(piece["path"]):
        return file
    raise Bad("le fichier de cette pièce n’est plus là")


def _count(base: sqlite3.Connection, line: int) -> None:
    (taken,) = base.execute(
        "SELECT count(*) FROM piece JOIN research ON research.id = research"
        " WHERE research = ? AND taken_at >= coalesce(started_at, '')",
        (line,),
    ).fetchone()
    if taken >= MOST:
        raise Bad(f"{MOST} pièces au plus par recherche : déposer la proposition")


def _note(
    base: sqlite3.Connection,
    line: int,
    address: str,
    path: str,
    page: int,
    given_by: str | None,
) -> dict:
    base.execute(
        # The same image, kept again from another page of the browser: the last one is
        # the register. Not the file opened by itself, nor in the place of an address
        # that was reached from here.
        "INSERT INTO piece (research, taken_at, address, path, page, given_by)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (research, path, page) DO UPDATE"
        " SET address = excluded.address, given_by = excluded.given_by"
        " WHERE excluded.given_by <> excluded.address AND piece.given_by IS NOT NULL",
        (line, now(), address, path, page, given_by),
    )
    (number,) = base.execute(
        "SELECT id FROM piece WHERE research = ? AND path = ? AND page = ?",
        (line, path, page),
    ).fetchone()
    return read_piece(base, line, number)
