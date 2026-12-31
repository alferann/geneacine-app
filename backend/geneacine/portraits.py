"""The face of each person: a part of a document of the tree, that the user framed.

The tree only keeps the frame, in a link of its own between the person and the document:
taking it away changes neither the picture nor the other links. A photo can also be sent
from the browser. It is drawn again without what it hides, and becomes a document like
the others. An import touches neither of them: see importing.py.
"""

import errno
import logging
import shutil
import sqlite3
from asyncio import timeout
from collections.abc import Iterator
from contextlib import closing, contextmanager, suppress
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import contextmanager_in_threadpool, run_in_threadpool
from starlette.requests import ClientDisconnect

from .ancestry import ask_tree, short
from .bin import tidy
from .documents import ADDED, describe
from .finds import USER
from .gallery import UNKNOWN, UNPROTECTED, file_of, read_turned, send
from .images import Images, Unprotected, Unreadable
from .tree import (
    batch,
    data_folder,
    new_id,
    open_to_read,
    open_tree,
    scratch,
    write_file,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

WHO = USER
LARGEST_PHOTO = 50 * 2**20
# All the photos sent, and what they leave free on the disk.
LARGEST_FOLDER = 2 * 2**30
SPARE = 2**30
# A photo can take minutes on a telephone; no more than two wait for their end at once.
SLOWEST = 600
AT_ONCE = 2
# In percent of the picture. A smaller frame would only show a stain.
SMALLEST = 0.5
# A long session of portraits does not push the older backup copies out.
BACKUP_EVERY = timedelta(minutes=15)

NOT_KEPT = "L’arbre ne peut pas être modifié pour l’instant. Rien n’a changé."
NOT_READ = "Cette photo ne peut pas être lue. Envoyez-la en JPEG ou en PNG."
MISPLACED = (
    "Le dossier des photos n’est pas à sa place sur le serveur. Rien n’a changé."
)
NO_ROOM = "Il n’y a plus de place pour une photo sur le serveur."
keeping = Lock()


@router.get("/portrait/image")
async def image(request: Request, person: str) -> Response:
    """The face alone, as a small square. An address that ends with the number of the
    portrait is another one when it changes: that part is only for the browser."""
    return await send(request, _draw(request.app.state.images, person))


async def _draw(images: Images, person: str) -> bytes:
    def find_face() -> tuple[Path, int, list[float]]:
        media, path, *frame = ask_tree(
            lambda tree: tree.execute(
                "SELECT media, path, x1, y1, x2, y2 FROM media_link"
                " JOIN media ON media.id = media WHERE person = ? AND portrait = 1",
                (person,),
            ).fetchone(),
            None,
            "Cette personne n’a pas de portrait.",
        )
        # Another program can choose a portrait and frame nothing.
        whole = [0, 0, 100, 100]
        turn = read_turned().get(media, 0)
        return file_of(path), turn, whole if None in frame else frame

    file, turn, frame = await run_in_threadpool(find_face)
    return await images.draw(file, "face", 1, turn, frame)


@router.put("/portrait")
def choose(
    response: Response,
    person: str,
    document: str,
    x1: float = Query(ge=0, le=100),
    y1: float = Query(ge=0, le=100),
    x2: float = Query(ge=0, le=100),
    y2: float = Query(ge=0, le=100),
) -> dict[str, int]:
    """Frame somebody in the upright image, before the user turned it."""
    if min(x2 - x1, y2 - y1) < SMALLEST:
        raise HTTPException(422, "Ce cadrage est trop petit.")
    _check_person(person)
    ask_tree(
        lambda tree: tree.execute(
            "SELECT 1 FROM media WHERE id = ?", (document,)
        ).fetchone(),
        None,
        UNKNOWN,
    )
    with writing(f"Portrait de {person}", response) as tree:
        _remove(tree, person)
        # Those are more precise than a pixel.
        frame = [round(at, 3) for at in (x1, y1, x2, y2)]
        columns = "media, person, x1, y1, x2, y2, portrait"
        return {"portrait": _link(tree, columns, document, person, *frame, 1)}


@router.delete("/portrait", status_code=204)
def remove(response: Response, person: str) -> None:
    """The document stays, and so does all that was said of it."""
    has_one = ask_tree(
        lambda tree: tree.execute(
            "SELECT exists(SELECT 1 FROM media_link"
            " WHERE person = ? AND portrait = 1)"
            " FROM person WHERE id = ?",
            (person, person),
        ).fetchone()
    )[0]
    if not has_one:
        return
    with writing(f"Portrait retiré à {person}", response) as tree:
        _remove(tree, person)


@router.post("/photo")
async def add(request: Request, response: Response, person: str) -> dict:
    """The body is the photo. The document that it became, linked to this person."""
    await run_in_threadpool(_check_person, person)
    length = request.headers.get("content-length", "")
    if length.isascii() and length.isdigit() and int(length) > LARGEST_PHOTO:
        most = LARGEST_PHOTO >> 20
        raise HTTPException(413, f"Cette photo dépasse {most} Mo.")
    state = request.app.state
    if state.receiving >= AT_ONCE:
        raise HTTPException(503, "D’autres photos arrivent déjà. Réessayez ensuite.")
    state.receiving += 1
    data = data_folder()
    try:
        await run_in_threadpool(_check_room, data, 0)
        async with contextmanager_in_threadpool(scratch(data)) as folder:
            sent = folder.resolve() / "photo"
            await _receive(request, sent)
            made = await _rewrite(state.images, sent)
        return await run_in_threadpool(_keep, data, made, person, response)
    except OSError as error:
        log.error("A photo cannot be kept: error %s", error.errno)
        full = error.errno in (errno.ENOSPC, errno.EDQUOT)
        said = NO_ROOM if full else "Cette photo n’a pas pu être gardée. Réessayez."
        raise HTTPException(507 if full else 503, said) from None
    finally:
        state.receiving -= 1


async def _receive(request: Request, file: Path) -> None:
    """Write what comes, and give up as soon as it is too large."""
    size = 0
    try:
        async with timeout(SLOWEST):
            with file.open("wb") as writing:
                async for part in request.stream():
                    size += len(part)
                    if size > LARGEST_PHOTO:
                        most = LARGEST_PHOTO >> 20
                        raise HTTPException(413, f"Cette photo dépasse {most} Mo.")
                    await run_in_threadpool(writing.write, part)
    except (TimeoutError, ClientDisconnect):
        raise HTTPException(408, "La photo n’est pas arrivée en entier.") from None


async def _rewrite(images: Images, file: Path) -> bytes:
    """Upright, and without what the telephone wrote in it, like where it was taken.

    Only the closed process of draw.py decodes it, and says by that that it is an image.
    """
    try:
        return await images.rewrite(file)
    except Unreadable:
        raise HTTPException(422, NOT_READ) from None
    except Unprotected:
        raise HTTPException(503, UNPROTECTED) from None


def _keep(data: Path, made: bytes, person: str, response: Response) -> dict:
    """The same photo sent twice is one document."""
    path = f"{ADDED}/{sha256(made).hexdigest()}.jpg"
    file = data / path
    with keeping:
        if file.exists() and (existing := _existing(data, path, person)):
            return describe(existing)
        created = not file.exists()
        if created:
            _check_room(data, len(made))
            file.parent.mkdir(mode=0o700, exist_ok=True)
            write_file(file, made)
        try:
            with writing(f"Photo ajoutée pour {person}", response) as tree:
                media = tree.execute(
                    "SELECT * FROM media WHERE path = ?", (path,)
                ).fetchone()
                if media is None:
                    name = _person_name(tree, person)
                    title = f"Photo ajoutée pour {name}" if name else "Photo ajoutée"
                    media = {
                        "id": new_id(tree, "media", "O"),
                        "path": path,
                        "title": title,
                    }
                    tree.execute(
                        "INSERT INTO media (id, path, mime, title)"
                        " VALUES (:id, :path, 'image/jpeg', :title)",
                        media,
                    )
                # Not the link of the portrait: this one stays when the portrait goes.
                linked = tree.execute(
                    "SELECT 1 FROM media_link"
                    " WHERE person = ? AND media = ? AND portrait = 0",
                    (person, media["id"]),
                ).fetchone()
                if not linked:
                    _link(tree, "media, person", media["id"], person)
        except BaseException:
            if created and not _may_have(data, path):
                file.unlink(missing_ok=True)
                with suppress(OSError):
                    file.parent.rmdir()
            raise
    return describe(media)


def _existing(data: Path, path: str, person: str) -> dict | None:
    """The document, when this photo is already linked to this person."""
    with suppress(OSError, RuntimeError, sqlite3.Error):
        with closing(open_to_read(data)) as tree:
            row = tree.execute(
                "SELECT media.* FROM media"
                " JOIN media_link ON media_link.media = media.id"
                " WHERE media.path = ? AND media_link.person = ?"
                " AND media_link.portrait = 0 LIMIT 1",
                (path, person),
            ).fetchone()
            return dict(row) if row else None
    return None


def _may_have(data: Path, path: str) -> bool:
    """Whether the tree has this photo. In doubt it does: nobody else has the file."""
    try:
        with closing(open_to_read(data)) as tree:
            row = tree.execute("SELECT 1 FROM media WHERE path = ?", (path,)).fetchone()
            return row is not None
    except (OSError, RuntimeError, sqlite3.Error):
        return True


def _person_name(tree: sqlite3.Connection, person: str) -> str:
    row = tree.execute(
        "SELECT given, prefix, surname FROM name"
        " WHERE person = ? ORDER BY position, id LIMIT 1",
        (person,),
    ).fetchone()
    if row is None:
        return ""
    surname = " ".join(filter(None, (row["prefix"], row["surname"])))
    parts = short(row["given"]), short(surname)
    return " ".join(part for part in parts if part and part != "?")


def _check_room(data: Path, more: int) -> None:
    folder = data / ADDED
    # It would take the photos out of the folder that is closed and saved.
    if folder.is_symlink():
        log.error("%s is a link: no photo is written there", ADDED)
        raise HTTPException(503, MISPLACED)
    if not has_room(folder, more):
        raise HTTPException(507, NO_ROOM)


def has_room(folder: Path, more: int) -> bool:
    held = 0
    for file in folder.glob("*"):
        with suppress(FileNotFoundError):
            held += file.stat().st_size
    free = shutil.disk_usage(folder.parent).free
    return held + more <= LARGEST_FOLDER and free - more >= SPARE


def _check_person(person: str) -> None:
    ask_tree(
        lambda tree: tree.execute(
            "SELECT 1 FROM person WHERE id = ?", (person,)
        ).fetchone()
    )


@contextmanager
def writing(
    why: str, response: Response, who: str = WHO
) -> Iterator[sqlite3.Connection]:
    """The page says it when arbre.ged does not follow: the tree has it all the same."""

    def warn() -> None:
        response.headers["X-Copy"] = "late"

    try:
        with (
            closing(open_tree(data_folder())) as tree,
            batch(tree, who, why, backup_every=BACKUP_EVERY, when_late=warn),
        ):
            yield tree
    except (OSError, RuntimeError, sqlite3.Error) as error:
        log.error("The tree cannot be written: %s", type(error).__name__)
        raise HTTPException(503, NOT_KEPT) from None
    finally:
        # The files follow the tree, whatever happened to it.
        tidy(data_folder())


def _remove(tree: sqlite3.Connection, person: str) -> None:
    tree.execute("DELETE FROM media_link WHERE person = ? AND portrait = 1", (person,))


def _link(tree: sqlite3.Connection, columns: str, *values: str | float) -> int:
    """After the other documents of the person, who is the second value."""
    position = tree.execute(
        "SELECT coalesce(max(position), -1) + 1 FROM media_link WHERE person = ?",
        (values[1],),
    ).fetchone()[0]
    marks = ", ".join("?" * (len(values) + 1))
    # The names of the columns come from the code.
    return tree.execute(
        f"INSERT INTO media_link ({columns}, position) VALUES ({marks})",  # noqa: S608
        (*values, position),
    ).lastrowid
