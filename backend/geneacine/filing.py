"""What the user corrects of a document: what it is called and says, what it is, its
date, and whom it is about; and the details that they cut out of it.

What it is stays in application.sqlite, since the tree has no place for it, and so do
its title and its summary, beside the title of the tree: see captions.py; and the
details, that are deleted for good: see clippings.py. The rest is in the tree, saved and
taken back as in editing.py. Without a correction, what it is and its date are worked
out: see gallery.py. A photo that was sent from the browser can be deleted; an original
cannot, and its file is never touched.
"""

import json
import logging
import sqlite3
from contextlib import closing
from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Response
from pydantic import BaseModel

from . import dates
from .ancestry import ask_tree
from .application import open_application
from .captions import (
    LONGEST_SUMMARY,
    LONGEST_TITLE,
    NOTHING,
    WORDS,
    load_captions,
    read_captions,
)
from .clippings import CORNERS, PREFIX, number_of
from .deciphering import TOO_SMALL, Percent, digest_now, hold
from .editing import read_dates
from .gallery import (
    MOST_PAGES,
    UNKNOWN,
    read_by_hand,
    read_document,
    read_first_date,
    read_kinds,
)
from .importing import is_sent
from .news import now
from .portraits import SMALLEST
from .records import OWNED
from .saving import (
    CHANGED,
    Refused,
    changing,
    read_marked,
    undo_of,
    update,
    version_of,
)
from .tree import data_folder
from .typed import one_line

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/edit/document")

Kind = Literal["acte", "photo", "lieu", "autre"]

NOT_SENT = (
    "Seule une photo envoyée depuis l’application peut être supprimée. Ce document"
    " vient de vos fichiers : il ne bouge pas."
)
NOT_THERE = "Ce document n’est pas attaché à cette personne."
NOT_KEPT = "Cette correction n’a pas pu être gardée. Rien n’a changé."
NOT_CUT = "Ce détail n’a pas pu être gardé. Rien n’a changé."
NO_FILE = "Le fichier de ce document ne peut pas être lu : rien n’a été découpé."
NO_DETAIL = "Ce détail n’existe plus."


class DateSaid(BaseModel):
    version: str
    # None goes back to the one that it had.
    date: str | None


class Words(BaseModel):
    """None is for what the models wrote, and nothing for none at all."""

    title: str | None
    summary: str | None


class CaptionSaid(Words):
    # What the user had written until then.
    before: Words


@router.get("")
def form(id: str) -> dict:
    """All that can be corrected of a document, and who has it on their panel."""
    return ask_tree(lambda tree: read_form(tree, id), None, UNKNOWN)


def read_form(tree: sqlite3.Connection, key: str) -> dict | None:
    row = tree.execute("SELECT * FROM media WHERE id = ?", (key,)).fetchone()
    if row is None:
        return None
    links = {
        table: tree.execute(
            f"SELECT * FROM {table} WHERE media = ? ORDER BY id",  # noqa: S608
            (key,),
        ).fetchall()
        for table in ("media_link", *OWNED["media"])
    }
    own = {link["person"] for link in links["media_link"]}
    portraits = {link["person"] for link in links["media_link"] if link["portrait"]}
    first, by_hand = read_first_date(tree, key), read_by_hand()
    shown = read_document(tree, key, {}, by_hand)
    marked = read_marked(tree)
    form = {
        "id": key,
        "kind": by_hand.get(key),
        "automatic": read_kinds(tree)[key],
        "date": _say(row["date"]),
        "first_date": _say(first[0]),
        "corrected": (row["date"], row["date_min"], row["date_max"]) != first,
        "sent": is_sent(row),
        "people": [
            {name: said for name, said in one.items() if name not in ("about", "lead")}
            | {
                # Attached to them, and not only to what they lived.
                "own": one["id"] in own,
                "stays": any(why["what"] != "person" for why in one["about"]),
                "portrait": one["id"] in portraits,
                "private": one["id"] in marked,
            }
            for one in shown["people"]
        ],
        "places": shown["places"],
    }
    # The warning depends on the people shown, even when no media link changed:
    # another participant in an event, a corrected name or a new mark.
    rows = [row, *(one for some in links.values() for one in some)]
    # What a model reads meanwhile stops no correction.
    caption = load_captions(tree, key).get(key, NOTHING)
    return form | {"version": version_of([*rows, [form]]), "caption": caption}


def _say(date: str | None) -> str:
    return dates.say(json.loads(date)) if date else ""


@router.put("")
def change_date(response: Response, id: str, said: DateSaid) -> dict[str, str]:
    """Its own date: those of its source and of its event do not change."""
    with changing(f"Date du document {id}", response) as tree:
        now = _compare(tree, id, said.version, date=said.date)
        if said.date is None:
            names = ("date", "date_min", "date_max")
            new = dict(zip(names, read_first_date(tree, id), strict=True))
        else:
            new = read_dates(tree, "media", id, said.date, now["date"])
        update(tree, "media", id, new)
        return {"undo": undo_of(tree)}


@router.put("/kind", status_code=204)
def change_kind(id: str, kind: Kind | None = None, before: Kind | None = None) -> None:
    """`before` is what the user had said until then; None is for what is worked out."""
    now = ask_tree(lambda tree: read_form(tree, id), None, UNKNOWN)
    try:
        with closing(open_application(data_folder())) as base:
            base.execute("BEGIN IMMEDIATE")
            row = base.execute(
                "SELECT kind FROM kind WHERE media = ?", (id,)
            ).fetchone()
            there = row and row[0]
            if there not in (before, kind):
                raise Refused(CHANGED, now=now | {"kind": there}, yours={"kind": kind})
            base.execute("DELETE FROM kind WHERE media = ?", (id,))
            if kind:
                base.execute("INSERT INTO kind VALUES (?, ?)", (id, kind))
            base.execute("COMMIT")
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be written: %r", error)
        raise HTTPException(503, NOT_KEPT) from None


@router.put("/caption", status_code=204)
def change_caption(id: str, said: CaptionSaid) -> None:
    """Its title and its summary, as the application shows them: not in the tree."""
    new = {
        "title": said.title and one_line("Titre", said.title, LONGEST_TITLE),
        "summary": said.summary and one_line("Résumé", said.summary, LONGEST_SUMMARY),
    }

    def look(tree: sqlite3.Connection) -> dict | None:
        query = "SELECT path FROM media WHERE id = ?"
        row = tree.execute(query, (id,)).fetchone()
        return row and read_form(tree, id) | {"path": row["path"]}

    now = ask_tree(look, None, UNKNOWN)
    digest = digest_now(now.pop("path")) or ""
    try:
        with closing(open_application(data_folder())) as base:
            base.execute("BEGIN IMMEDIATE")
            caption = read_captions(base, lambda _: digest, id).get(id, NOTHING)
            there = {word: caption["own"][word] for word in WORDS}
            if there not in (said.before.model_dump(), new):
                raise Refused(CHANGED, now=now | {"caption": caption}, yours=new)
            hold(base, id)
            base.execute("DELETE FROM caption WHERE media = ?", (id,))
            if any(one is not None for one in new.values()):
                query = "INSERT INTO caption VALUES (?, ?, ?, ?)"
                base.execute(query, (id, *new.values(), digest))
            base.execute("COMMIT")
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be written: %r", error)
        raise HTTPException(503, NOT_KEPT) from None


@router.post("/clipping", status_code=201)
def cut_out(
    document: Annotated[str, Body()],
    part: Annotated[list[Percent], Body(min_length=4, max_length=4)],
    page: Annotated[int, Body(ge=1, le=MOST_PAGES)] = 1,
    title: Annotated[str, Body()] = "",
) -> dict[str, str]:
    """Keep a part of a document as an image of its own: left, top, right and bottom, in
    percent of the upright image, before the user turned it."""
    if min(part[2] - part[0], part[3] - part[1]) < SMALLEST:
        raise HTTPException(422, TOO_SMALL)
    title = one_line("Nom", title, LONGEST_TITLE)
    query = "SELECT path FROM media WHERE id = ?"
    path = ask_tree(
        lambda tree: tree.execute(query, (document,)).fetchone(), None, UNKNOWN
    )["path"]
    if (digest := digest_now(path)) is None:
        raise HTTPException(422, NO_FILE)
    # Those are more precise than a pixel.
    said = now(), document, digest, page, *(round(at, 3) for at in part), title
    names = f"made_at, media, digest, page, {', '.join(CORNERS)}, title"
    try:
        with closing(open_application(data_folder())) as base:
            base.execute("BEGIN IMMEDIATE")
            number = base.execute(
                f"INSERT INTO clipping ({names})"  # noqa: S608
                f" VALUES ({', '.join('?' * len(said))})",
                said,
            ).lastrowid
            # As the user saw it when they cut it out.
            base.execute(
                "INSERT INTO turned SELECT ?, degrees FROM turned WHERE media = ?",
                (f"{PREFIX}{number}", document),
            )
            base.execute("COMMIT")
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be written: %r", error)
        raise HTTPException(503, NOT_CUT) from None
    return {"id": f"{PREFIX}{number}"}


@router.delete("/clipping", status_code=204)
def throw_away(id: str) -> None:
    """Only the detail: its document does not change."""
    try:
        with closing(open_application(data_folder())) as base:
            base.execute("BEGIN IMMEDIATE")
            query = "SELECT media FROM clipping WHERE id = ?"
            if row := base.execute(query, (number_of(id),)).fetchone():
                hold(base, row[0])
            query = "DELETE FROM clipping WHERE id = ?"
            if not base.execute(query, (number_of(id),)).rowcount:
                raise HTTPException(404, NO_DETAIL)
            base.execute("DELETE FROM turned WHERE media = ?", (id,))
            base.execute("COMMIT")
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be written: %r", error)
        raise HTTPException(503, NOT_KEPT) from None


@router.delete("/person")
def take_off(response: Response, id: str, person: str, version: str) -> dict[str, str]:
    """The document stays in the tree. A portrait framed in it goes with the link: it
    would keep it on their panel."""
    with changing(f"Document {id} retiré à {person}", response) as tree:
        _compare(tree, id, version)
        gone = tree.execute(
            "DELETE FROM media_link WHERE media = ? AND person = ?", (id, person)
        )
        if not gone.rowcount:
            raise HTTPException(404, NOT_THERE)
        return {"undo": undo_of(tree)}


@router.delete("")
def delete(response: Response, id: str, version: str) -> dict[str, str]:
    """A photo that was sent, everywhere. Its file goes to the bin: see bin.py."""
    with changing(f"Photo {id} supprimée", response) as tree:
        if not _compare(tree, id, version)["sent"]:
            raise HTTPException(422, NOT_SENT)
        for table in ("media_link", *OWNED["media"]):
            tree.execute(f"DELETE FROM {table} WHERE media = ?", (id,))  # noqa: S608
        tree.execute("DELETE FROM media WHERE id = ?", (id,))
        return {"undo": undo_of(tree)}


def _compare(tree: sqlite3.Connection, key: str, version: str, **yours) -> dict:
    now = read_form(tree, key)
    if now is None:
        raise HTTPException(404, UNKNOWN)
    if version != now["version"]:
        raise Refused(CHANGED, now=now, yours=yours)
    return now
