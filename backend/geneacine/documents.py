"""The documents: the originals, read where they are and never changed, and those that
nobody else has: the photos sent from the browser, and what a search took on a site."""

import os
import re
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path, PurePath

from .ancestry import short
from .tree import data_folder

# In the data folder: the images drawn from the documents.
CACHE = "images"
# There too: the photos that were sent. Their path in the tree starts from that folder,
# where arbre.ged is, so that another program finds them beside it.
ADDED = "photos_ajoutees"
NAME = re.compile(rf"{ADDED}/[0-9a-f]{{64}}\.jpg")
# And there, as the sites gave them: see pieces.py. A page of text is kept there too,
# but it is no document of the tree, that only holds what can be drawn.
PIECES = "pieces"
PIECE = re.compile(rf"{PIECES}/([0-9a-f]{{64}})\.(?:jpg|png|gif|tif|webp|pdf)")
# The copy of the folder of the old searches, that GENEACINE_MEDIA can then name.
ORIGINALS = "originaux"


def media_folder() -> Path | None:
    """Where they are, None when GENEACINE_MEDIA does not say it.

    Neither when it holds the cache: what is there is deleted when it is full.
    """
    said = os.environ.get("GENEACINE_MEDIA")
    folder = Path(said).expanduser() if said else None
    cache = data_folder() / CACHE
    if folder and cache.resolve().is_relative_to(folder.resolve()):
        return None
    return folder


def locate(folder: Path, path: str) -> Path | None:
    """The file of a document, or None when it is outside the documents folder.

    The path comes from an imported file: "../" and links are followed first.
    """
    folder = folder.resolve()
    if "\0" in path:
        return None
    file = (folder / path.replace("\\", "/")).resolve()
    return file if file.is_relative_to(folder) else None


def is_added(path: str) -> bool:
    """Whether it is a photo sent from the browser: the server gave it its name."""
    return NAME.fullmatch(path) is not None


def is_here(path: str) -> bool:
    """Whether its file is beside the tree, and not with the originals."""
    return is_added(path) or PIECE.fullmatch(path) is not None


def folder_of(path: str) -> Path | None:
    return data_folder() if is_here(path) else media_folder()


def find(path: str) -> Path | None:
    """The same, None also when it is missing."""
    folder = folder_of(path)
    return folder and find_in(folder, path)


def find_in(folder: Path, path: str) -> Path | None:
    try:
        file = locate(folder, path)
        return file if file and file.is_file() else None
    except OSError:  # a name too long, a loop of links
        return None


def describe(media: Mapping) -> dict:
    """What it takes to show it anywhere: its path stays here."""
    return next(describe_all([media]))


def describe_all(found: Iterable[Mapping]) -> Iterator[dict]:
    """The same of many: where the originals are is only looked for once."""
    data, originals = data_folder(), media_folder()
    for media in found:
        folder = data if is_here(media["path"]) else originals
        yield {
            "id": media["id"],
            "title": document_title(media),
            "missing": not (folder and find_in(folder, media["path"])),
        }


def document_title(media: Mapping) -> str:
    """Without a title, the name of the file, never the folders above it."""
    return short(media["title"] or file_name(media["path"])) or "Document sans titre"


def file_name(path: str) -> str:
    return PurePath(path.replace("\\", "/")).name


def folders_of(path: str) -> tuple[str, ...]:
    """Those of the user that hold it, inside the documents folder and not above."""
    file = PurePath(os.path.normpath(path.replace("\\", "/")))
    if file.is_absolute():
        folder = media_folder()
        above = folder and next(
            filter(file.is_relative_to, (folder, folder.resolve())), None
        )
        if not above:
            return ()
        file = file.relative_to(above)
    folders = file.parts[:-1]
    # Out of the folder, or the whole path of a file on Windows.
    outside = folders and (folders[0] == ".." or folders[0].endswith(":"))
    return () if outside else folders
