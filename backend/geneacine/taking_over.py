"""What the folder of the old searches holds, taken beside the tree, so that it can be
put away.

That folder is only read, its links are not followed, and nothing in it is decoded. A
copy is never written over: when the original changed since, the new one goes beside
it. The command can thus be stopped, run again, or run twice at once.

The notes speak of the living too: they are for the user, and no search is given them.
"""

import errno
import os
import shutil
import sqlite3
import tomllib
from collections import Counter
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import dataclass, field
from hashlib import file_digest
from pathlib import Path

from fastapi import HTTPException

from .ancestry import short
from .application import SCHEMA, TAKEN_OVER, open_application
from .check_private import IMAGES
from .documents import CACHE, ORIGINALS, find_in, is_here, media_folder
from .images import Unreadable, open_original
from .portraits import SPARE
from .reading import HYPHENATED, Mask
from .research import add, set_aside
from .spelling import fold
from .tree import open_to_read, scratch, write_file

NOTES = "notes"
# Those that the tree does not cite: maybe records that were forgotten.
UNCITED = "originaux_non_cites.txt"
KINDS = {
    **dict.fromkeys(IMAGES | {"pdf"}, ORIGINALS),
    **dict.fromkeys(("md", "markdown", "txt"), NOTES),
}
ROADMAP = "roadmap.toml"
NOWHERE = "Cités par l'arbre, et dans aucun des deux dossiers"
LARGEST_ROADMAP = 5 * 2**20
OPEN = {"active": "en cours", "planned": "prévue", "idea": "une idée"}
CLOSED = {"done", "retired"}
# What stops everything: the next file would not go any better.
HOPELESS = {errno.ENOSPC, errno.EDQUOT, errno.EROFS}


class BadFolder(ValueError):
    """Nothing can be taken from there."""


@dataclass
class Old:
    source: Path
    # In which folder each one goes, and its path, that stays the same.
    files: list[tuple[str, str]] = field(default_factory=list)
    left: Counter[str] = field(default_factory=Counter)
    links: int = 0
    unread: set[str] = field(default_factory=set)


def take_over(
    data: Path, source: Path, write: bool, say: Callable[[str], None]
) -> bool:
    """Say what would be taken, or take it. False when it is still needed after that."""
    data, source = data.resolve(), source.expanduser().resolve()
    _check_folders(data, source)
    media, cited = _citations(data)
    old = _look(source, cited)
    todo, size = _compare(data, old, cited, say)
    questions = _read_questions(old, say)
    room = shutil.disk_usage(data).free - size >= SPARE
    if questions:
        with closing(open_to_read(data)) as tree:
            tree.execute("BEGIN")
            _ask(data, tree, questions, write and room, say)
    if not room:
        say(f"Pas assez de place : il faut {_mb(size)}, et 1 Go de plus libre.")
    if not write:
        _tell("Pas lisibles", old.unread, say)
        _tell(NOWHERE, _find_lost(data, old, {*media.values()}), say)
        say("Rien n'a été fait. Pour le faire vraiment, ajouter --ecrire.")
        return True
    if not room:
        raise BadFolder("pas assez de place, rien n'a été fait")
    with closing(open_application(data)) as base:
        if todo:
            say("Copie en cours...")
            say(f"Copiés : {_copy_all(data, base, old, todo)} sur {len(todo)}")
        return _check(data, base, old, say)


def _copy_all(
    data: Path, base: sqlite3.Connection, old: Old, todo: list[tuple[str, str]]
) -> int:
    done = 0
    for kind, path in todo:
        try:
            spot, digest = _copy(data, old.source / path, data / kind / path)
            if kind == ORIGINALS:
                _remember(data, base, spot, digest)
            done += 1
        except (OSError, Unreadable) as error:
            if getattr(error, "errno", None) in HOPELESS:
                raise
            old.unread.add(path)
    return done


def _check_folders(data: Path, source: Path) -> None:
    if not (data / "arbre.sqlite").exists():
        raise BadFolder(f"il n'y a pas d'arbre dans {data}")
    if not source.is_dir():
        raise BadFolder("cet ancien dossier n'existe pas")
    if source.is_relative_to(data) or data.is_relative_to(source):
        raise BadFolder("ce dossier et celui de l'arbre sont l'un dans l'autre")
    for name in (ORIGINALS, NOTES):
        if (data / name).is_symlink():
            raise BadFolder(f"{name} est un lien : rien n'y est écrit")
    # What is in the cache is deleted when it is full.
    if (data / CACHE).resolve().is_relative_to(data / ORIGINALS):
        raise BadFolder(f"{CACHE} est un lien vers {ORIGINALS}")
    # The first copy is the one that the tree cites: it comes from where it is read now,
    # not from a file called the same elsewhere.
    now = media_folder()
    now = now and now.resolve()
    first = not (data / ORIGINALS).exists()
    if first and now and now != source and now.is_relative_to(source):
        raise BadFolder(
            f"les documents de l'arbre sont lus dans {now}, donner d'abord ce"
            " dossier-là, puis celui-ci"
        )


# What is there


def _citations(data: Path) -> tuple[dict[str, str], set[str]]:
    with closing(open_to_read(data)) as tree:
        media = {
            key: path
            for key, path in tree.execute("SELECT id, path FROM media ORDER BY id")
            if not is_here(path)
        }
    return media, {os.path.normpath(path.replace("\\", "/")) for path in media.values()}


def _direct(folder: Path, path: str) -> Path | None:
    """Look up a citation as the viewer would, but stop before following any link."""
    file = folder / path.replace("\\", "/")
    if "\0" in path or not file.is_relative_to(folder):
        return None
    here = folder
    for part in file.relative_to(folder).parts:
        if part == "..":
            if here == folder:
                return None
            here = here.parent
        else:
            here /= part
            if here.is_symlink():
                raise OSError(errno.ELOOP, "a link in a document path")
    return find_in(folder, path)


def _look(source: Path, cited: set[str]) -> Old:
    old = Old(source)

    def relative(path: str) -> str:
        return os.path.relpath(path, source)

    def give_up(error: OSError) -> None:
        old.unread.add(relative(error.filename))

    for folder, folders, names in os.walk(source, onerror=give_up):
        hidden = {name for name in folders if name.startswith(".")}
        old.left["dossiers cachés"] += len(hidden)
        old.links += sum(os.path.islink(f"{folder}/{name}") for name in folders)
        folders[:] = sorted({*folders} - hidden)
        for name in sorted(names):
            file = Path(folder, name)
            path, end = relative(str(file)), file.suffix.lower()
            kind = None if name.startswith(".") else KINDS.get(end[1:])
            if file.is_symlink():
                old.links += 1
            elif file.is_file() and (path in cited or kind):
                old.files.append((ORIGINALS if path in cited else kind, path))
            elif path != ROADMAP:
                old.left[end or "sans extension"] += 1
    # The tree can cite what is in a hidden folder.
    for path in sorted(cited - {path for _, path in old.files}):
        try:
            if not os.path.isabs(path) and _direct(source, path) == source / path:
                old.files.append((ORIGINALS, path))
        except OSError:
            old.unread.add(path)
    old.left = +old.left
    return old


def _compare(
    data: Path, old: Old, cited: set[str], say: Callable[[str], None]
) -> tuple[list[tuple[str, str]], int]:
    """What has to be copied, and its size."""
    todo, size, changed = [], 0, []
    say(f"Ancien dossier : {old.source}")
    for kind, title in ((ORIGINALS, "Documents"), (NOTES, "Notes")):
        paths = [path for one, path in old.files if one == kind]
        new, weight = [], 0
        for path in paths:
            place, file = data / kind / path, old.source / path
            try:
                spot, there = _find_spot(place, file)
                if spot != place:
                    changed.append(path)
                if not there:
                    # Said now, and not only once the rest is copied.
                    os.close(open_original(file, float("inf")))
                    weight += file.stat().st_size
                    new.append((kind, path))
            except (OSError, Unreadable):
                old.unread.add(path)
        about = f", dont {len(cited & {*paths})} que l'arbre cite"
        say(
            f"{title} : {len(paths)}{about if kind == ORIGINALS else ''}."
            f" À copier : {len(new)} ({_mb(weight)})"
        )
        todo += new
        size += weight
    _tell("Différents de leur copie, qui reste, l'original à côté", changed, say)
    if old.links:
        say(f"Liens, pas suivis : {old.links}")
    if old.left:
        kinds = ", ".join(f"{end} : {count}" for end, count in old.left.most_common())
        say(f"Laissés là-bas : {old.left.total()} ({kinds})")
    return todo, size


# The copies


def _find_spot(place: Path, file: Path) -> tuple[Path, str | None]:
    """Where the copy of this file is, with its digest, or else where it can go."""
    if place.resolve() != place:
        raise OSError(errno.ELOOP, "a link leads out of the copy")
    if not os.path.lexists(place):
        return place, None
    said = _sum(file)
    beside = place.with_name(f"{place.stem[:50]}-{said[:12]}{place.suffix}")
    for spot in (place, beside):
        if not os.path.lexists(spot):
            return spot, None
        if _sum(spot) == said:
            return spot, said
    raise OSError(errno.EEXIST, "something else has this name")


def _sum(file: Path) -> str:
    # Whatever its size: it is not opened to be shown.
    with open(open_original(file, float("inf")), "rb") as reading:
        return file_digest(reading, "sha256").hexdigest()


def _remember(data: Path, base: sqlite3.Connection, spot: Path, digest: str) -> None:
    path = os.fsencode(spot.relative_to(data / ORIGINALS))
    base.execute("INSERT OR IGNORE INTO original VALUES (?, ?)", (path, digest))


def _is_whole(data: Path, base: sqlite3.Connection, spot: Path) -> bool:
    """Whether this copy is still what was taken, wherever its original is now."""
    path = os.fsencode(spot.relative_to(data / ORIGINALS))
    query = "SELECT 1 FROM original WHERE path = ? AND digest = ?"
    return base.execute(query, (path, _sum(spot))).fetchone() is not None


def _copy(data: Path, file: Path, place: Path) -> tuple[Path, str]:
    """Whole or not at all, for its owner only, and never over another one. Where it
    is, and its digest."""
    with scratch(data) as folder:
        new = folder / "copie"
        new.touch(0o600)
        with (
            open(open_original(file, float("inf")), "rb") as reading,
            new.open("wb") as writing,
        ):
            before = os.fstat(reading.fileno())
            shutil.copyfileobj(reading, writing)
            writing.flush()
            os.fsync(writing.fileno())
            after = os.fstat(reading.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError(errno.EAGAIN, "somebody is writing in it")
        os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
        for parent in reversed(place.relative_to(data).parents):
            (data / parent).mkdir(mode=0o700, exist_ok=True)
        while True:
            spot, there = _find_spot(place, new)
            if there:
                return spot, there
            try:
                # Refused when another command just put one there.
                os.link(new, spot)
                return spot, _sum(spot)
            except FileExistsError:
                continue


def _list_uncited(data: Path, cited: set[str], say: Callable[[str], None]) -> None:
    kept = data / ORIGINALS
    there = {
        str(file.relative_to(kept))
        for file in kept.rglob("*")
        if file.is_file(follow_symlinks=False)
    }
    found = sorted(there - cited)
    lines = ("".join(c if c.isprintable() else "?" for c in one) for one in found)
    write_file(data / UNCITED, "".join(f"{one}\n" for one in lines).encode())
    say(f"Documents que l'arbre ne cite pas : {len(found)}, listés dans {UNCITED}")


# The questions


def _read_questions(old: Old, say: Callable[[str], None]) -> list[tuple[str, str]]:
    """Those still open, and what they were there."""
    try:
        with open(
            open_original(old.source / ROADMAP, LARGEST_ROADMAP), "rb"
        ) as reading:
            features = tomllib.load(reading).get("feature", [])
        if not isinstance(features, list):
            raise ValueError
    except FileNotFoundError:
        say(f"Questions : aucune, ce dossier n'a pas de {ROADMAP}")
        return []
    except (OSError, ValueError, RecursionError, Unreadable):
        say(f"Questions : aucune, {ROADMAP} est illisible")
        old.unread.add(ROADMAP)
        return []
    found, unknown = [], 0
    for one in features:
        if isinstance(one, dict) and str(one.get("status")) in OPEN:
            # Keep both halves of a name together for the mask, even on a later start.
            parts = (
                " ".join(HYPHENATED.sub("-", text).split())
                for text in (one.get("title"), one.get("goal"))
                if isinstance(text, str)
            )
            found.append((" : ".join(filter(None, parts)), OPEN[one["status"]]))
        elif not isinstance(one, dict) or str(one.get("status")) not in CLOSED:
            unknown += 1
    if unknown:
        say(f"Questions laissées là-bas, sans état connu, à relire : {unknown}")
    return found


def _known(base: sqlite3.Connection) -> set[str]:
    rows = base.execute("SELECT question FROM research WHERE question <> ''")
    return {fold(row[0]) for row in rows}


def _preview(data: Path, base: sqlite3.Connection) -> set[str]:
    """Try the same inserts in memory. Even opening the real application for writing
    would create or upgrade it. Only read the questions that are already there."""
    base.executescript(SCHEMA)
    file = data / "application.sqlite"
    if file.exists():
        with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as real:
            if real.execute("PRAGMA table_info(research)").fetchone():
                return _known(real)
    return set()


def _ask(
    data: Path,
    tree: sqlite3.Connection,
    questions: list[tuple[str, str]],
    write: bool,
    say: Callable[[str], None],
) -> None:
    """Set them aside: only the user makes one start."""
    added, refused, mask = 0, [], Mask(tree)
    target = open_application(data) if write else sqlite3.connect(":memory:")
    with closing(target) as base:
        if write:
            base.execute("BEGIN IMMEDIATE")
            known = _known(base)
        else:
            known = _preview(data, base)
        for question, state in questions:
            if fold(question) in known:
                continue
            try:
                line = add(tree, base, question, mask=mask)
            except HTTPException as error:
                refused.append(f"« {short(question)} » : {error.detail}")
                continue
            base.execute("UPDATE research SET strict = 1 WHERE id = ?", (line,))
            set_aside(base, line, f"{TAKEN_OVER}, où elle était {state}.")
            known.add(fold(question))
            added += 1
        if write:
            base.execute("COMMIT")
    there = len(questions) - added - len(refused)
    say(
        f"Questions ouvertes : {len(questions)}. {'Mises' if write else 'À mettre'} de"
        f" côté dans « Recherches » : {added}, déjà dans la liste : {there}"
    )
    if added:
        say(
            "  Les relire avant « Reprendre » : un vivant désigné par son seul prénom"
            " n'est pas reconnu."
        )
    _tell("Questions refusées, elles restent là-bas", refused, say)


# What still depends on it


def _find_lost(data: Path, old: Old, paths: set[str]) -> set[str]:
    """Those cited that are in neither folder."""
    lost = set()
    for path in paths:
        # A link: it is said elsewhere.
        with suppress(OSError):
            if not any(_direct(one, path) for one in (old.source, data / ORIGINALS)):
                lost.add(path)
    return lost


def _check(
    data: Path, base: sqlite3.Connection, old: Old, say: Callable[[str], None]
) -> bool:
    """Everything is read again, as the application would with the copy."""
    kept = data / ORIGINALS
    needed, altered, unsure = {*old.unread}, set(), set()
    # Where each original was found by digest, including newer versions held beside
    # the first. No need to hash the cited documents a second time.
    verified = {}
    for kind, path in old.files:
        try:
            original = old.source / path
            spot, there = _find_spot(data / kind / path, original)
            if not there:
                needed.add(path)
            elif kind == ORIGINALS:
                verified[original] = spot
                _remember(data, base, spot, there)
        except (OSError, Unreadable):
            needed.add(path)
    # Copying and hashing can take a long time. Check what the tree cites now.
    media, cited = _citations(data)
    _list_uncited(data, cited, say)
    numbers = {path: key for key, path in media.items()}
    unreadable, lost = set(), _find_lost(data, old, {*numbers})
    for path in {*numbers} - lost:
        try:
            before, after = _direct(old.source, path), _direct(kept, path)
            if after is None:
                needed.add(path)
                continue
            # A copy can be too large for the viewer, or no longer readable even
            # when the old folder has already been put away.
            os.close(open_original(after))
            if before and before not in verified:
                needed.add(path)
            elif verified.get(before) != after and not _is_whole(data, base, after):
                (altered if before else unsure).add(str(after))
        except (OSError, Unreadable):
            unreadable.add(path)
    needed -= unreadable
    for title, paths in (
        ("Pas repris, l'ancien dossier sert encore", needed),
        (NOWHERE, lost),
        ("Documents cités inaccessibles, trop grands ou liés", unreadable),
        ("Copies qui ne valent plus l'original, à retirer avant de relancer", altered),
        ("Copies abîmées ou jamais comparées, et l'original n'est plus là", unsure),
    ):
        names = {f"{one} ({numbers[one]})" if one in numbers else one for one in paths}
        _tell(title, names, say)
    if needed or lost or unreadable or altered or unsure:
        say(
            "Ne pas archiver l'ancien dossier pour le moment. Ce qui est copié est dans"
            f" {data} ; une fois le reste réglé, relancer la même commande."
        )
        return False
    say(
        f"Chaque document que l'arbre cite s'ouvre depuis la copie : {len(media)}."
        " Les empreintes ont été comparées."
    )
    now = media_folder()
    if now and now.resolve() == kept:
        # The service can have been started with the ones before.
        say(
            "Les réglages nomment déjà la copie : si l'application a été relancée"
            " depuis, l'ancien dossier peut être archivé."
        )
    else:
        say(
            "L'ancien dossier peut être archivé une fois cette ligne changée dans les"
            " réglages du serveur, ~/.config/geneacine/env, et l'application relancée :"
        )
        say(f'GENEACINE_MEDIA="{kept}"')
    return True


def _tell(title: str, names: list[str] | set[str], say: Callable[[str], None]) -> None:
    if names:
        say(f"{title} : {len(names)}")
        for name in sorted(names):
            say(f"  {name}")


def _mb(size: int) -> str:
    return f"{size / 1e6:.1f} Mo".replace(".", ",")
