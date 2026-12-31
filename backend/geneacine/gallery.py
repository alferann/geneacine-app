"""The documents of the tree: all of them, or one with what is known of it.

A document is asked for by its identifier, never by a path, and only leaves as an image
that the server drew.
"""

import asyncio
import json
import logging
import re
import sqlite3
from collections import defaultdict
from collections.abc import Coroutine, Mapping
from contextlib import closing
from itertools import islice
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from . import dates
from .ancestry import CUT, answer, ask_tree, read_people, short
from .application import open_application
from .captions import entitle, load_captions
from .clippings import CORNERS, cut_from, load_clipping, load_clippings
from .documents import (
    describe,
    file_name,
    find,
    folders_of,
    is_here,
    media_folder,
)
from .finds import USER
from .images import Images, Unprotected, Unreadable, read_digest
from .subjects import LINKS, of_documents, people_of_records, single_records
from .tree import data_folder

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

UNKNOWN = "Ce document n’est pas dans l’arbre."
UNPROTECTED = (
    "Ce serveur ne sait pas se protéger d’un fichier piégé : il ne montre aucun"
    " document. Son journal dit ce qui lui manque."
)
# The answer to a browser that has left.
NOBODY = HTTPException(503)
MOST_PAGES = 500
# People, places or notes of one document. A whole register can speak of a village.
SHOWN = 1_000
# What the user wrote in the title says better than anything what the document is.
RECORDS = {
    *("acte", "actes", "registre", "registres", "livret", "recensement", "contrat"),
    *("testament", "certificat", "extrait", "jugement", "matricule", "bulletin"),
    *("livrets", "recensements", "contrats", "testaments", "certificats", "extraits"),
    *("jugements", "matricules", "bulletins"),
}
PICTURES = {"photo", "photos", "photographie", "photographies", "portrait", "portraits"}


# The citations that each document shows. Those that were given for itself date it too,
# but the image of a garden does not show what else its letter proves.
CITED = """
WITH cited AS (
    SELECT media, citation FROM media_link WHERE citation IS NOT NULL
    UNION SELECT media, citation.id FROM media_link
        JOIN citation ON citation.source = media_link.source
        WHERE media_link.source IN (SELECT value FROM json_each(:records))
)
"""


@router.get("/documents")
def documents() -> Response:
    empty = {"folder": True, "people": [], "places": [], "documents": []}
    by_hand, clippings = read_by_hand(), load_clippings()
    return answer(
        lambda tree: read_documents(tree, by_hand, load_captions(tree), clippings),
        empty,
    )


@router.get("/document")
async def document(request: Request, id: str) -> dict:
    found = await run_in_threadpool(_find, id)
    path = found.pop("path")
    if not (found["missing"] or "cut" in found):
        images: Images = request.app.state.images
        try:
            pages = await _while_there(request, _count(images, path))
        except Unreadable:
            pages = 0
        except OSError as error:
            _log(error)
            # The rest of what is known is still worth showing.
            pages = None
        except Unprotected:
            pages = None
        found |= {"pages": pages and min(pages, MOST_PAGES), "all_pages": pages}
    return found


def _find(key: str) -> dict:
    clipping = load_clipping(key)
    media, turned = clipping["media"] if clipping else key, read_turned()
    found = ask_tree(
        lambda tree: read_document(
            tree, media, turned, read_by_hand(), load_captions(tree, media)
        ),
        None,
        UNKNOWN,
    )
    if not clipping:
        return found
    found = cut_from(found, key, clipping)
    found["cut"]["outdated"] = _changed(found["path"], clipping["digest"])
    return found | {"turn": turned.get(key, 0), "pages": 1, "all_pages": 1}


def _changed(path: str, digest: str) -> bool:
    """Whether its file is another one than then. Not there, nobody can tell."""
    try:
        return read_digest(file_of(path)) != digest
    except (OSError, Unreadable):
        return False


async def _count(images: Images, path: str) -> int:
    return await images.count_pages(await run_in_threadpool(file_of, path))


@router.get("/document/image")
async def image(
    request: Request,
    id: str,
    size: Literal["small", "screen", "full"] = "small",
    page: int = Query(1, ge=1, le=MOST_PAGES),
    turn: int | None = Query(None, ge=0, le=270, multiple_of=90),
) -> Response:
    """Always a JPEG. As the user turned it, unless `turn` says otherwise."""
    return await send(request, _draw(request.app.state.images, id, size, page, turn))


async def send(request: Request, drawn: Coroutine[None, None, bytes]) -> Response:
    """The image that is being drawn, or why there is none."""
    try:
        return Response(await _while_there(request, drawn), media_type="image/jpeg")
    except Unprotected:
        raise HTTPException(503, UNPROTECTED) from None
    except Unreadable:
        raise HTTPException(422, "Ce document ne peut pas être affiché.") from None
    except OSError as error:
        raise _unavailable(error) from None


async def _draw(
    images: Images, key: str, size: str, page: int, turn: int | None
) -> bytes:
    def find_file() -> tuple[Path, int, int, list[float]]:
        path, clipping = _path_of(key)
        degrees = read_turned().get(key, 0) if turn is None else turn
        if clipping is None:
            return file_of(path), page, degrees, []
        frame = [clipping[corner] for corner in CORNERS]
        return file_of(path), clipping["page"], degrees, frame

    file, *how = await run_in_threadpool(find_file)
    return await images.draw(file, size, *how)


def _path_of(key: str) -> tuple[str, dict | None]:
    """That of a document, or of the one that this clipping comes from."""
    clipping = load_clipping(key)
    found = ask_tree(
        lambda tree: tree.execute(
            "SELECT path FROM media WHERE id = ?",
            (clipping["media"] if clipping else key,),
        ).fetchone(),
        None,
        UNKNOWN,
    )
    return found["path"], clipping


@router.put("/document/turn", status_code=204)
def turn(id: str, degrees: int = Query(ge=0, le=270, multiple_of=90)) -> None:
    _path_of(id)
    try:
        with closing(open_application(data_folder())) as base:
            if degrees:
                base.execute(
                    "INSERT OR REPLACE INTO turned VALUES (?, ?)", (id, degrees)
                )
            else:
                base.execute("DELETE FROM turned WHERE media = ?", (id,))
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be written: %r", error)
        raise HTTPException(503, "La rotation n’a pas pu être gardée.") from None


def file_of(path: str) -> Path:
    file = find(path)
    if file is None:
        raise FileNotFoundError
    return file


async def _while_there[T](request: Request, work: Coroutine[None, None, T]) -> T:
    """Do it for as long as the browser waits for it: many are scrolled past."""
    if await request.is_disconnected():
        work.close()
        raise NOBODY

    async def leave() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            pass

    doing, leaving = asyncio.ensure_future(work), asyncio.ensure_future(leave())
    try:
        await asyncio.wait([doing, leaving], return_when=asyncio.FIRST_COMPLETED)
        if not doing.done():
            raise NOBODY
        return await doing
    finally:
        doing.cancel()
        leaving.cancel()
        await asyncio.wait([doing, leaving])


def _unavailable(error: OSError) -> HTTPException:
    if isinstance(error, FileNotFoundError):
        return HTTPException(404, "Le fichier de ce document est introuvable.")
    _log(error)
    return HTTPException(503, "Ce document ne peut pas être lu pour l’instant.")


def _log(error: OSError) -> None:
    # Its number only: the message of the system holds the path.
    log.error("A document cannot be read nor drawn: error %s", error.errno)


def read_turned() -> dict[str, int]:
    return _read_said("SELECT media, degrees FROM turned")


def read_by_hand() -> dict[str, str]:
    """What the user said that some documents are."""
    return _read_said("SELECT media, kind FROM kind")


def _read_said(query: str) -> dict:
    """Without it, the documents are still there to be seen."""
    try:
        with closing(open_application(data_folder())) as base:
            return dict(base.execute(query))
    except (OSError, sqlite3.Error) as error:
        log.error("application.sqlite cannot be read: %r", error)
        return {}


def read_documents(
    tree: sqlite3.Connection,
    by_hand: Mapping[str, str] | None = None,
    captions: Mapping[str, dict] | None = None,
    clippings: Mapping[str, dict] | None = None,
) -> dict:
    """What the gallery shows, sorts and filters by itself."""
    people = read_people(tree)
    known = people_of_records(tree)
    records = single_records(tree, *known)
    sources = {row[0] for row in tree.execute("SELECT id FROM source")}
    sure, leads = (of_documents(tree, said, records) for said in known)
    around, _ = (of_documents(tree, said, sources) for said in known)
    places = {}
    at = defaultdict(set)
    for key, label in tree.execute("SELECT id, label FROM place ORDER BY label, id"):
        places[key] = {"id": key, "label": short(label)}
        at["place", key] = {key}
    for event, place in tree.execute(
        "SELECT id, place FROM event WHERE place <> '' AND proof <> 'candidat'"
    ):
        at["event", event] = {place}
    located = of_documents(tree, at, records)
    kinds, days = read_kinds(tree) | (by_hand or {}), _days(tree, records)
    found = [
        entitle(describe(row), captions or {})
        | days[row["id"]]
        | {
            "kind": kinds[row["id"]],
            "people": sorted(sure[row["id"]]),
            # Never with the others: nothing says yet that it is about them.
            "leads": sorted(leads[row["id"]] - sure[row["id"]]),
            # Nor these: only another page of the same register names them.
            "around": sorted(around[row["id"]] - sure[row["id"]] - leads[row["id"]]),
            "places": sorted(located[row["id"]]),
        }
        for row in tree.execute("SELECT id, title, path FROM media ORDER BY id")
    ]
    documents = {one["id"]: one for one in found}
    found += [
        cut_from(documents[one["media"]], key, one)
        for key, one in (clippings or {}).items()
        if one["media"] in documents
    ]
    paths = [row[0] for row in tree.execute("SELECT path FROM media")]
    lists = ("people", "leads", "around")
    named = {one for row in found for name in lists for one in row[name]}
    placed = {one for row in found for one in row["places"]}
    return {
        # Nobody misses it when all of them are beside the tree.
        "folder": media_folder() is not None or all(map(is_here, paths)),
        "people": [one for key, one in people.items() if key in named],
        "places": [one for key, one in places.items() if key in placed],
        "documents": found,
    }


def read_kinds(tree: sqlite3.Connection) -> dict[str, str]:
    """What each document is, only when its title or its links tell it. What the user
    said of it is apart: see read_by_hand()."""
    found = {}
    for key, title, path, portrait, framed, cited, placed in tree.execute(
        # The link of a portrait counts last: choosing a face in it changes nothing
        # of what the others say.
        "SELECT media.id, title, path, max(portrait), max(person IS NOT NULL AND"
        " x1 IS NOT NULL AND NOT portrait),"
        " max(citation IS NOT NULL OR source IS NOT NULL),"
        " max(place IS NOT NULL) AND min(place IS NOT NULL OR portrait) FROM media"
        " LEFT JOIN media_link ON media = media.id GROUP BY media.id"
    ):
        # The title, or else how the user sorted their files, the closest folder first.
        texts = title or file_name(path), *reversed(folders_of(path))
        said = filter(None, map(_kind_of, texts))
        if kind := next(said, None):
            found[key] = kind
        elif cited:
            found[key] = "acte"
        elif framed:
            found[key] = "photo"
        elif placed:
            found[key] = "lieu"
        else:
            # A person, a couple or an event has photographs as well as records.
            found[key] = "photo" if portrait else "autre"
    return found


def read_first_date(tree: sqlite3.Connection, key: str) -> tuple:
    """The date of a document before the user corrected it, and its two bounds."""
    row = tree.execute(
        "SELECT after ->> 'date', after ->> 'date_min', after ->> 'date_max'"
        " FROM change JOIN batch ON batch.id = batch WHERE record = 'media'"
        " AND record_id = ? AND who <> ? AND after IS NOT NULL"
        " AND (before IS NULL OR before ->> 'date' IS NOT after ->> 'date')"
        " ORDER BY change.id DESC LIMIT 1",
        (key, USER),
    ).fetchone()
    # A photo that the user sent has none.
    return tuple(row) if row else (None, None, None)


def _kind_of(text: str) -> str | None:
    words = {*re.findall(r"[^\W_]+", text.casefold())}
    record, picture = bool(words & RECORDS), bool(words & PICTURES)
    return None if record == picture else "acte" if record else "photo"


def _days(tree: sqlite3.Connection, records: set[str]) -> dict[str, dict]:
    """When each is from: its own date, or else those of what it was attached to.

    `records` are the sources that are one record: what they prove dates them.

    `dated` says which one, so that nobody takes the date of a birth for that of a
    booklet written much later.
    """
    found: dict[str, dict] = defaultdict(
        lambda: {"date": "", "dated": None, "from": None, "to": None}
    )
    for dated, query, links in (
        (
            "document",
            "SELECT id, date, date_min, date_max FROM media WHERE date IS NOT NULL",
            "SELECT id, id FROM media",
        ),
        (
            "citation",
            "SELECT id, date, date_min, date_max FROM citation WHERE date IS NOT NULL",
            "SELECT * FROM cited UNION"
            " SELECT media, citation FROM citation_link WHERE media IS NOT NULL",
        ),
        (
            "event",
            "SELECT id, date, date_min, date_max FROM event"
            " WHERE date IS NOT NULL AND proof <> 'candidat'",
            "SELECT media, event FROM media_link WHERE event IS NOT NULL UNION"
            " SELECT cited.media, event FROM cited JOIN citation_link"
            " ON citation_link.citation = cited.citation WHERE event IS NOT NULL",
        ),
    ):
        # Each date once, however many documents share it.
        read = {
            owner: (short(dates.say(json.loads(date))), *bounds)
            for owner, date, *bounds in tree.execute(query)
        }
        said = defaultdict(set)
        for key, owner in tree.execute(
            f"{CITED} {links}", {"records": json.dumps([*records])}
        ):
            if owner in read and key not in found:
                said[key].add(read[owner])
        for key, all_dates in said.items():
            span = _span(all_dates)
            if span["date"] or span["from"] or span["to"]:
                found[key] = {"dated": dated} | span
    return found


def _span(said: set[tuple]) -> dict:
    """One date, or the years that hold them all."""
    bounds = [(low, high) for _, low, high in said if low or high]
    first = [low for low, _ in bounds]
    last = [high for _, high in bounds]
    low = None if not first or None in first else min(first)
    high = None if not last or None in last else max(last)
    ends = {"from": low, "to": high}
    if len(said) == 1:
        return {"date": next(iter(said))[0]} | ends
    start = low[:4].lstrip("0") if low else ""
    stop = high[:4].lstrip("0") if high else ""
    if start and stop:
        text = start if start == stop else f"{start} – {stop}"
    elif start:
        text = f"depuis {start}"
    elif stop:
        text = f"jusqu’en {stop}"
    else:
        text = ""
    return {"date": text} | ends


def read_document(
    tree: sqlite3.Connection,
    key: str,
    turned: Mapping[str, int],
    by_hand: Mapping[str, str] | None = None,
    captions: Mapping[str, dict] | None = None,
) -> dict | None:
    """None when no document has this identifier."""
    row = tree.execute("SELECT id, title, path FROM media WHERE id = ?", (key,))
    media = row.fetchone()
    if media is None:
        return None
    # What it was attached to; then what its citations and its sources speak of.
    links = _rows(
        tree, "SELECT * FROM media_link WHERE media = ? ORDER BY position, id", key
    )
    known = people_of_records(tree)
    records = single_records(tree, *known)
    cited = [link["citation"] for link in links if link["citation"]]
    sources = [link["source"] for link in links if link["source"]]
    if single := records.intersection(sources):
        cited += [
            row["id"]
            for row in _rows(
                tree,
                "SELECT id FROM citation WHERE source IN"
                " (SELECT value FROM json_each(?)) ORDER BY id",
                json.dumps([*single]),
            )
        ]
    quoted = _rows(
        tree,
        "SELECT * FROM citation_link WHERE citation IN"
        " (SELECT value FROM json_each(?)) ORDER BY position, id",
        json.dumps(cited),
    )
    whole = _rows(
        tree,
        "SELECT citation_link.* FROM citation_link"
        " JOIN citation ON citation.id = citation WHERE source IN"
        " (SELECT value FROM json_each(?)) ORDER BY citation, citation_link.id",
        json.dumps([source for source in sources if source not in records]),
    )
    return (
        entitle(describe(media), captions or {})
        | _days(tree, records)[key]
        | {
            "path": media["path"],
            "kind": (by_hand or {}).get(key) or read_kinds(tree)[key],
            "turn": turned.get(key, 0),
            "pages": 0,
            "all_pages": 0,
            "sources": _read_sources(tree, key, cited),
            "notes": _rows(
                tree,
                "SELECT type, text, preformatted, private FROM"
                " (SELECT note, min(position) AS position, min(id) AS first"
                " FROM note_link WHERE media = ? GROUP BY note)"
                " JOIN note ON note.id = note ORDER BY position, first LIMIT ?",
                key,
                SHOWN,
            ),
        }
        | _read_subjects(tree, known, [*links, *quoted], whole)
    )


def _read_subjects(
    tree: sqlite3.Connection, known: tuple, direct: list[dict], whole: list[dict]
) -> dict:
    """Whom it is about and why, and where. `whole` are the links of its sources."""
    people = read_people(tree)
    sure, leads = known
    events = {
        row[0]: row[1:]
        for row in tree.execute("SELECT id, type, proof, place FROM event")
    }
    links = [(link, False) for link in direct] + [(link, True) for link in whole]
    records = [
        ((kind, link[kind]), by_source)
        for link, by_source in links
        for kind in ("person", "name", "family", "child", "event", "place")
        if link.get(kind) is not None
    ]
    said = (
        (one, record, lead, by_source)
        for record, by_source in records
        for owners, lead in ((sure, False), (leads, True))
        for one in sorted(owners.get(record, ()))
    )
    found: dict[str, dict] = {}
    for one, (kind, key), lead, by_source in islice(said, LINKS):
        if one in found and by_source and not found[one]["source"]:
            continue
        if one in found or len(found) < SHOWN:
            what = short(events[key][0]) if kind == "event" else kind
            # The direct links come first: they say it better than a whole source.
            about = found.setdefault(one, {"about": {}, "source": by_source})
            about["about"][what, lead] = None
    places = {}
    for (kind, key), by_source in records:
        if by_source:
            continue
        if kind == "event":
            _, proof, key = events[key]
            if proof == "candidat":
                continue
        if kind in ("event", "place") and key:
            places[key] = None
    labels = dict(tree.execute("SELECT id, label FROM place"))
    return {
        "people": [
            people[one]
            | {
                "about": [
                    {"what": what} | ({"lead": True} if lead else {})
                    for what, lead in why["about"]
                ],
                # Nothing says yet that it is about them.
                "lead": all(lead for _, lead in why["about"]),
                "source": why["source"],
            }
            for one, why in found.items()
        ],
        "places": [
            {"id": key, "label": short(labels[key])} for key in islice(places, SHOWN)
        ],
    }


def _read_sources(tree: sqlite3.Connection, key: str, cited: list[str]) -> list[dict]:
    """Where it comes from: what it illustrates, and what was cited for it."""
    rows = _rows(
        tree,
        f"SELECT DISTINCT source.id, {CUT.format('title')} AS title,"  # noqa: S608
        f" {CUT.format('author')} AS author, {CUT.format('page')} AS page,"
        " citation.date FROM citation"
        " JOIN source ON source.id = source WHERE citation.id IN"
        " (SELECT value FROM json_each(?1) UNION"
        " SELECT citation FROM citation_link WHERE media = ?2)"
        f" UNION SELECT source.id, {CUT.format('title')}, {CUT.format('author')},"
        " '', NULL FROM media_link"
        " JOIN source ON source.id = source WHERE media = ?2"
        " LIMIT ?3",
        json.dumps(cited),
        key,
        SHOWN,
    )
    # A whole source is already named when a citation from it is shown.
    cited_sources = {row["id"] for row in rows if row["page"] or row["date"]}
    rows = [
        row
        for row in rows
        if row["page"] or row["date"] or row["id"] not in cited_sources
    ]
    kept = defaultdict(list)
    for row in _rows(
        tree,
        f"SELECT source, {CUT.format('name')} AS name,"  # noqa: S608
        f" {CUT.format('call_number')} AS call_number FROM source_repository"
        " JOIN repository ON repository.id = repository"
        " WHERE source IN (SELECT value FROM json_each(?)) ORDER BY position",
        json.dumps([row["id"] for row in rows]),
    ):
        kept[row["source"]].append(
            ", ".join(filter(None, (short(row["name"]), short(row["call_number"]))))
        )
    return [
        {
            "title": short(row["title"]),
            "author": short(row["author"]),
            "page": short(row["page"]),
            "date": short(dates.say(json.loads(row["date"]))) if row["date"] else "",
            "kept": kept[row["id"]],
        }
        for row in rows
    ]


def _rows(tree: sqlite3.Connection, query: str, *values: str | int) -> list[dict]:
    return [dict(row) for row in tree.execute(query, values)]
