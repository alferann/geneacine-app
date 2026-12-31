"""What a model reads on the documents: what may leave, and what comes back.

Every page of every document is read without being asked: next_page.py says which one
comes next. The user can also have a part read again, the one on the screen. `check`
says what never leaves: what is marked confidential, and what it ties to. It is asked
again by asking.py just before the image leaves, since the tree can have changed in
between. Nothing here calls a model: `geneacine travailler` does.

A line of `reading` waits (`attend`), is being read (`en_cours`), is read (`lue`), or
was set aside (`de_cote`), and `why` says why. Read, `found` says what came of it. What
is read proves nothing: it is neither in the tree nor given to a search.
"""

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException
from pydantic import Field

from . import noting
from .ancestry import ask_tree
from .application import open_application
from .captions import NOTHING, PAGE, read_captions
from .documents import file_name, find
from .gallery import MOST_PAGES, UNKNOWN, read_kinds
from .images import Unreadable, open_original, read_digest
from .news import Number, now
from .reading import WINDOW, mask_for_searches
from .subjects import KINDS, Record, people_of_records, single_records
from .tree import data_folder

router = APIRouter(prefix="/api/reading")

# How many the user can have waiting at once, all documents together.
WAITING = 20
# In percent. A smaller part would only show a stain.
SMALLEST = 1
# What the model can answer: more than any page has.
MOST_LINES, MOST_DOUBTS, LONGEST = 500, 50, 1000
# What it writes in its own words is cut there.
MOST_TITLE, MOST_SUMMARY, MOST_LANDMARK = 160, 1000, 40
# Of what is noted, by the names that the model gives.
MOST_OF_FACT = {
    "qui": noting.MOST_TITLE,
    "fait": noting.MOST_TITLE,
    "passage": LONGEST,
    "contexte": noting.MOST_CONTEXT,
}
MOST_OF_LEFT = {"quoi": noting.MOST_TITLE, "raison": noting.MOST_WHY}
# What it can say of an image, and what it is called here.
FOUND = {
    "lue": "lue",
    "rien_ecrit": "vide",
    "illisible": "illisible",
    "incomplete": "incomplete",
}
# Who reads: the second one while the first one rests.
READERS = ("codex", "claude")
# The same part, asked for from two screens: each side less than 1 % away.
SAME = (
    "media = :media AND page = :page AND max(abs(x1 - :x1), abs(y1 - :y1),"
    " abs(x2 - :x2), abs(y2 - :y2)) < 1"
    # A close crop can never replace a page or cancel its removal.
    f" AND ({PAGE}) = (max(:x1, :y1, 100 - :x2, 100 - :y2) < 1)"
)
WHOLE = [0.0, 0.0, 100.0, 100.0]
CHUNK = 1 << 16
# The keys of a list, in a query.
THESE = "(SELECT value FROM json_each(?))"
# Between two texts looked at together: more words than a name can have inside it.
APART = "\n" + " 0" * 2 * WINDOW + "\n"

TIED = "Ce document est lié à une personne confidentielle : aucune IA ne le lit."
NAMED = (
    "Le titre, le résumé, une lecture, un détail découpé, la source ou une note"
    " nomme peut-être une personne confidentielle : aucune IA ne le lit."
)
HELD = (
    "Ce que vous avez supprimé ou corrigé ici nommait une personne confidentielle :"
    " aucune IA ne lit ce document."
)
PRIVATE = "Ce document, ou ce qu’il montre, est confidentiel : aucune IA ne le lit."
PHOTO = (
    "C’est une photo : il n’y a rien à lire. Si c’est un acte, changez son type dans"
    " « Modifier », et il sera lu."
)
MISSING = "Le fichier de ce document est introuvable."
CHANGED = "Le fichier a changé depuis votre demande : regardez-le, puis redemandez."
NOT_SHOWN = "Ce document ne peut pas être affiché."
TOO_SMALL = "Cette partie est trop petite."
FULL = f"{WAITING} lectures attendent déjà : laissez-les passer, ou retirez-en une."
NOT_THERE = "Cette lecture n’existe plus."


# What may leave


def check(tree: sqlite3.Connection, media: str) -> str:
    """The path of a document that may leave. Refused by an HTTPException."""
    with closing(open_application(data_folder())) as base:
        return Leaving(tree, base).check(media)


class Leaving:
    """The same of many documents, on one state of the tree. The living are read, by the
    choice of the user; what they marked confidential is not, and a doubt about that
    refuses: nobody looks at what is written on an image before it leaves."""

    def __init__(self, tree: sqlite3.Connection, base: sqlite3.Connection):
        self.tree, self.base, self.mask = tree, base, mask_for_searches(tree)
        self.known = people_of_records(tree)
        self.single = single_records(tree, *self.known)
        # Not as the gallery reads it: without what the user said, nothing leaves.
        by_hand = dict(base.execute("SELECT media, kind FROM kind"))
        self.kinds = read_kinds(tree) | by_hand
        self.paths = dict(tree.execute("SELECT id, path FROM media ORDER BY id"))
        self.files = {key: find(path) for key, path in self.paths.items()}
        self._as_large = defaultdict(list)
        for key, file in self.files.items():
            if file and (size := _size_of(file)) is not None:
                self._as_large[size].append(key)

    def check(self, media: str) -> str:
        if media not in self.paths:
            raise HTTPException(404, UNKNOWN)
        tree, mask = self.tree, self.mask
        documents = self._same_file(media)
        shown, around = _read_records(tree, documents, self.single)
        records = shown | around
        # A marriage is of a couple, whose children count too.
        couples = _ask(
            tree, "SELECT family FROM participant WHERE event IN", records, "event"
        )
        records |= {("family", one) for one in couples - {None}}
        # A family booklet names the children, and what says who the parents of somebody
        # are names them.
        people = _ask(
            tree, "SELECT person FROM child WHERE family IN", records, "family"
        )
        of_children = _ask(
            tree, "SELECT family FROM child WHERE id IN", records, "child"
        )
        records |= {("family", one) for one in of_children}
        kept_in = "SELECT repository FROM source_repository WHERE source IN"
        records |= {
            ("repository", one) for one in _ask(tree, kept_in, records, "source")
        }
        for said in self.known:
            people |= {one for record in records for one in said.get(record, ())}
        if people & mask.people:
            raise HTTPException(422, TIED)
        if any(key in mask.private.get(kind, ()) for kind, key in records):
            raise HTTPException(422, PRIVATE)
        said = _read_said(tree, records, shown)
        if any(map(mask.names_masked, said)) or (
            mask.people
            and any(
                mask.names_masked(text)
                for key in documents
                for text in _written(self.base, key)
                if text
            )
        ):
            raise HTTPException(422, NAMED)
        if mask.people and any(
            self.base.execute("SELECT 1 FROM held WHERE media = ?", (key,)).fetchone()
            for key in documents
        ):
            raise HTTPException(422, HELD)
        if self.kinds[media] == "photo":
            raise HTTPException(422, PHOTO)
        return self.paths[media]

    def _same_file(self, media: str) -> set[str]:
        """Two entries in an import can name the same original, or two copies of the
        same scan, with different links."""
        file = self.files[media]
        size = file and _size_of(file)
        if size is None:
            raise HTTPException(404, MISSING)
        found = {media}
        try:
            for key in self._as_large[size]:
                other = self.files[key]
                if other == file or _is_copy(file, other):
                    found.add(key)
        except OSError:
            raise HTTPException(404, MISSING) from None
        except Unreadable:
            # As large as the other one: neither can be drawn.
            raise HTTPException(422, NOT_SHOWN) from None
        return found


def _written(base: sqlite3.Connection, media: str) -> Iterator[str]:
    """Names anywhere on the document count, even on a different page, a crop
    or a band of a reading still in progress. Never send these words."""
    for row in base.execute(
        "SELECT title, summary FROM caption WHERE media = ?1"
        " UNION ALL SELECT title, NULL FROM clipping WHERE media = ?1",
        (media,),
    ):
        yield from filter(None, row)
    for said, parts, missing in base.execute(
        "SELECT said, parts, missing FROM reading WHERE media = ? AND NOT removed",
        (media,),
    ):
        answers = [json.loads(said)] if said else []
        if parts:
            cut = json.loads(parts)
            answers += cut["whole"], *cut["read"]
        # All at once: one by one, a register takes seconds.
        words = {missing: None}
        words |= {word: None for one in answers for word in _words(one)}
        # Not with a tag left open, that could take what follows it.
        yield from (word for word in words if "<" in word)
        yield APART.join(word for word in words if word and "<" not in word)


def with_dropped(said: dict, others: Iterable[dict]) -> dict:
    """With all that the others say and that it does not, never shown: somebody
    confidential can be named only there."""
    known = {*_words(said)}
    more = {word: None for one in others for word in _words(one)}
    cut = [{"cut": word} for word in more if word and word not in known]
    if not cut:
        return said
    return said | {"withheld": [*said.get("withheld", ()), *cut]}


def _words(answer: dict) -> Iterator[str]:
    for key in ("title", "summary", "missing", "language"):
        yield answer.get(key, "")
    # Not there in one that was read before facts were noted.
    for key in ("facts", "left", "withheld"):
        for one in answer.get(key, ()):
            yield from (said for said in one.values() if isinstance(said, str))
    for act in answer["acts"]:
        yield act["title"]
        # A given name and a surname can straddle two lines.
        for field in ("text", "translation", "landmark"):
            yield "\n".join(line.get(field, "") for line in act["lines"])
        texts = ["", *(line["text"] for line in act["lines"]), ""]
        for at, line in enumerate(act["lines"]):
            for one in line["doubts"]:
                yield from one.values()
            for said in _doubted(line):
                yield f"{texts[at]}\n{said}\n{texts[at + 2]}"


def _doubted(line: dict) -> Iterator[str]:
    """Its text with each doubt read otherwise, one at a time, all at once, and beside
    what was read: a surname only counts next to a first name, whichever of the two is
    not sure."""
    text = line["text"]
    doubts = [(one["read"], one["other"]) for one in line["doubts"] if one["other"]]
    replaced = beside = text
    for read, other in doubts:
        # Whole words: the middle of a name is not to be cut.
        whole = re.compile(rf"(?<!\w){re.escape(read)}(?!\w)")
        if not read or not whole.search(text):
            beside += f" {other}"
            continue
        yield whole.sub(lambda _, said=other: said, text)
        replaced = whole.sub(lambda _, said=other: said, replaced)
        beside = whole.sub(lambda _, said=f"{read} {other}": said, beside)
    if doubts:
        yield replaced
        yield beside


def hold(base: sqlite3.Connection, media: str) -> None:
    """To call before anything written of a document goes away: when it names somebody
    confidential, the document is still not to leave without it."""

    def look(tree: sqlite3.Connection) -> dict:
        mask = mask_for_searches(tree)
        said = _written(base, media) if mask.people else ()
        return {"named": any(mask.names_masked(text) for text in said if text)}

    if ask_tree(look, {"named": False})["named"]:
        base.execute("INSERT OR IGNORE INTO held (media) VALUES (?)", (media,))


def _size_of(file: Path) -> int | None:
    try:
        return file.stat().st_size
    except OSError:
        return None


def _is_copy(file: Path, other: Path) -> bool:
    """It stops where they differ: scans of one format often have the same size."""
    if file.stat().st_size != other.stat().st_size:
        return False
    with (
        open(open_original(file), "rb") as one,
        open(open_original(other), "rb") as two,
    ):
        while (read := one.read(CHUNK)) == two.read(CHUNK):
            if not read:
                return True
    return False


def _read_said(
    tree: sqlite3.Connection, records: set[Record], shown: set[Record]
) -> set[str]:
    """What the user wrote beside a document, that can name anybody. Not the folders
    above it: the name of the user can be there."""
    paths = _ask(tree, "SELECT path FROM media WHERE id IN", shown, "media")
    said = {file_name(one) for one in paths}
    for query, among, kind in (
        ("SELECT title FROM media WHERE id IN", shown, "media"),
        ("SELECT page FROM citation WHERE id IN", shown, "citation"),
        ("SELECT description FROM event WHERE id IN", shown, "event"),
        ("SELECT title FROM source WHERE id IN", records, "source"),
        ("SELECT text FROM note WHERE id IN", records, "note"),
    ):
        said |= _ask(tree, query, among, kind)
    return said


def _read_records(
    tree: sqlite3.Connection, documents: set[str], single: set[str]
) -> tuple[set[Record], set[Record]]:
    """What it was attached to and what its citations speak of; then all that any other
    page of the same sources speaks of, and what shares a note with it. No limit here:
    one left out could be alive.

    `single` are the sources that are one record: all that they prove is on the image.
    """
    own = _targets(tree, "SELECT * FROM media_link WHERE media IN", documents)
    own |= {("media", key) for key in documents}
    own |= {
        ("citation", one)
        for one in _ask(
            tree,
            "SELECT citation FROM citation_link WHERE media IN",
            own,
            "media",
        )
    }

    def pages(sources: set[Record]) -> set[Record]:
        query = "SELECT id FROM citation WHERE source IN"
        return {("citation", one) for one in _ask(tree, query, sources, "source")}

    def said_by(citations: set[Record]) -> set[Record]:
        query = "SELECT * FROM citation_link WHERE citation IN"
        found = _targets(tree, query, {key for _, key in citations})
        # Another image of the same page says nothing of this one.
        return citations | {one for one in found if one[0] != "media"}

    attached = {one for one in own if one[0] == "source"}
    cited = {one for one in own if one[0] == "citation"}
    cited |= pages({one for one in attached if one[1] in single})

    def sources_of(records: set[Record]) -> set[Record]:
        query = "SELECT source FROM citation WHERE id IN"
        found = {("source", one) for one in _ask(tree, query, records, "citation")}
        return found | {one for one in records if one[0] == "source"}

    shown = own | said_by(cited)
    sources = sources_of(own | cited)
    # Those of a person or of a couple speak of all of a life.
    notes = {
        ("note", one)
        for kind in ("media", "citation", "source", "event")
        for one in _ask(
            tree,
            f"SELECT note FROM note_link WHERE {kind} IN",  # noqa: S608
            shown | sources,
            kind,
        )
    }
    query = "SELECT * FROM note_link WHERE note IN"
    beside = notes | _targets(tree, query, {key for _, key in notes})
    sources |= sources_of(beside)
    return shown, beside | sources | said_by(pages(sources))


def _targets(tree: sqlite3.Connection, query: str, keys: set) -> set[Record]:
    """What the links that this finds point at."""
    return {
        (kind, row[kind])
        for row in tree.execute(f"{query} {THESE}", (json.dumps([*keys]),))
        for kind in KINDS & {*row.keys()}
        if row[kind] is not None
    }


def _ask(tree: sqlite3.Connection, query: str, records: set[Record], kind: str) -> set:
    """What this finds about the records of this kind."""
    return {row[0] for row in tree.execute(f"{query} {THESE}", (_of(kind, records),))}


def _of(kind: str, records: set[Record]) -> str:
    return json.dumps([key for one, key in records if one == kind])


# What is asked


Percent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


@router.post("", status_code=201)
def ask(
    document: Annotated[str, Body()],
    part: Annotated[list[Percent], Body(min_length=4, max_length=4)],
    page: Annotated[int, Body(ge=1, le=MOST_PAGES)] = 1,
) -> dict[str, int]:
    """Have a part of a document read: left, top, right and bottom, in percent of the
    upright image, before the user turned it. Asked for twice, it is read once."""
    # Those are more precise than a pixel.
    part = [round(at, 3) for at in part]
    if min(part[2] - part[0], part[3] - part[1]) < SMALLEST:
        raise HTTPException(422, TOO_SMALL)
    path = ask_tree(lambda tree: {"path": check(tree, document)}, None, UNKNOWN)["path"]
    digest = _read_now(path)
    with closing(open_application(data_folder())) as base:
        return {"id": put(base, document, digest, page, part)}


def put(
    base: sqlite3.Connection,
    media: str,
    digest: str,
    page: int,
    part: Sequence[float] = WHOLE,
    automatic: bool = False,
) -> int:
    """In the queue, once. What the user asks for is never behind the others."""
    asked = {"media": media, "digest": digest, "page": page, "at": now()}
    asked |= dict(zip(("x1", "y1", "x2", "y2"), part, strict=True))
    asked["automatic"] = automatic
    base.execute("BEGIN IMMEDIATE")
    there = base.execute(
        f"SELECT id FROM reading WHERE {SAME} AND digest = :digest"  # noqa: S608
        " AND state IN ('attend', 'en_cours')",
        asked,
    ).fetchone()
    if there:
        query = "UPDATE reading SET automatic = 0 WHERE id = ? AND NOT ?"
        base.execute(query, (*there, automatic))
        base.execute("COMMIT")
        return there[0]
    # The one that was set aside, or that waits for a file that changed.
    base.execute(
        f"DELETE FROM reading WHERE {SAME} AND state IN ('attend', 'de_cote')",  # noqa: S608
        asked,
    )
    waiting = "SELECT count(*) FROM reading WHERE state IN ('attend', 'en_cours')"
    (many,) = base.execute(f"{waiting} AND NOT automatic").fetchone()
    if many >= WAITING and not automatic:
        base.execute("ROLLBACK")
        raise HTTPException(409, FULL)
    number = base.execute(
        "INSERT INTO reading (made_at, media, digest, page, x1, y1, x2, y2, automatic)"
        " VALUES (:at, :media, :digest, :page, :x1, :y1, :x2, :y2, :automatic)",
        asked,
    ).lastrowid
    base.execute("COMMIT")
    return number


def digest_now(path: str) -> str | None:
    """None when its file is not there, or cannot be opened."""
    try:
        return _read_now(path)
    except HTTPException:
        return None


def _read_now(path: str) -> str:
    file = find(path)
    try:
        if file is None:
            raise FileNotFoundError
        return read_digest(file)
    except Unreadable:
        raise HTTPException(422, NOT_SHOWN) from None
    except OSError:
        raise HTTPException(404, MISSING) from None


@router.get("")
def readings(document: str) -> dict:
    """Those of a document, the last one first; until when nobody can read, whether the
    pages are read by themselves, why this document never is, and its title and its
    summary."""

    def look(tree: sqlite3.Connection) -> dict | None:
        row = tree.execute("SELECT path FROM media WHERE id = ?", (document,))
        if (media := row.fetchone()) is None:
            return None
        try:
            check(tree, document)
        except HTTPException as refused:
            return {"path": media["path"], "kept": refused.detail}
        return {"path": media["path"], "kept": None}

    known = ask_tree(look, None, UNKNOWN)
    with closing(open_application(data_folder())) as base:
        base.row_factory = sqlite3.Row
        rows = base.execute(
            "SELECT * FROM reading WHERE media = ? ORDER BY id DESC", (document,)
        ).fetchall()
        found = {"resting": read_rest(base), "running": is_running(base)}
        digest = digest_now(known["path"]) if rows else None
        caption = read_captions(base, lambda _: digest, document).get(document, NOTHING)
    own = caption["own"]
    if not rows and own["digest"]:
        digest = digest_now(known["path"])
    names = ("id", "page", "state", "failures", "why", "model", "found", "missing")
    return found | {
        "kept": known["kept"],
        # `outdated`: what the user wrote is of a file that has changed since.
        "caption": caption
        | {"outdated": bool(own["digest"] and digest) and own["digest"] != digest},
        # Those that the user removed, and that nobody reads again by themselves.
        "removed": sorted(
            {one["page"] for one in rows if one["removed"] and one["digest"] == digest}
        ),
        "readings": [
            {name: row[name] for name in names}
            | {
                "part": [row[name] for name in ("x1", "y1", "x2", "y2")],
                "automatic": bool(row["automatic"]),
                "asked": row["made_at"],
                "read": row["read_at"],
                # Otherwise the places are those of another image.
                "same_file": row["digest"] == digest,
            }
            | {
                key: value
                for key, value in json.loads(
                    row["said"] or '{"language": "", "acts": []}'
                ).items()
                if key != "withheld"
            }
            for row in rows
            if not row["removed"]
        ],
    }


def is_running(base: sqlite3.Connection) -> bool:
    """Whether the pages are read without being asked."""
    row = base.execute("SELECT running FROM steady").fetchone()
    return row is None or bool(row[0])


def read_rest(base: sqlite3.Connection) -> dict | None:
    """Until when none of the two models can read, and why."""
    rows = base.execute(
        "SELECT until, why FROM resting WHERE until > ? ORDER BY until", (now(),)
    ).fetchall()
    return (
        {"until": rows[0][0], "why": rows[0][1]} if len(rows) == len(READERS) else None
    )


@router.delete("", status_code=204)
def remove(id: Number) -> None:
    """Whether it was read or not. When it is being read, that stops."""
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN IMMEDIATE")
        query = "SELECT media FROM reading WHERE id = ?"
        if row := base.execute(query, (id,)).fetchone():
            hold(base, row[0])
        kept = base.execute(
            "UPDATE reading SET state = 'de_cote', removed = 1, said = NULL,"  # noqa: S608
            f" parts = NULL WHERE id = ? AND NOT removed AND {PAGE}",
            (id,),
        ).rowcount
        query = "DELETE FROM reading WHERE id = ? AND NOT removed"
        if not (kept or base.execute(query, (id,)).rowcount):
            raise HTTPException(404, NOT_THERE)
        base.execute("COMMIT")


# What the model answers


def keep(base: sqlite3.Connection, number: int, said: dict) -> None:
    """In the place of the one of the same part. Not when the user removed it."""
    names = ("language", "title", "summary", "acts", "facts", "left", "withheld")
    # A page begun before facts were noted has none.
    text = {name: said[name] for name in names if name in said}
    # Nothing could be read of it, whatever is missing.
    nothing = said["found"] == "incomplete" and not said["acts"]
    # The bands and the older reading of this part go away.
    query = "SELECT media FROM reading WHERE id = ?"
    if row := base.execute(query, (number,)).fetchone():
        hold(base, row[0])
    base.execute("BEGIN IMMEDIATE")
    base.execute(
        "UPDATE reading SET state = 'lue', failures = 0, why = '', read_at = ?,"
        " said = ?, found = ?, missing = ?, parts = NULL"
        " WHERE id = ? AND state = 'en_cours'",
        (
            now(),
            json.dumps(text, ensure_ascii=False),
            "illisible" if nothing else said["found"],
            said["missing"],
            number,
        ),
    )
    row = base.execute(
        "SELECT * FROM reading WHERE id = ? AND state = 'lue'", (number,)
    ).fetchone()
    if row:
        base.execute(
            f"DELETE FROM reading WHERE {SAME} AND state = 'lue' AND id <> :id",  # noqa: S608
            dict(row),
        )
    base.execute("COMMIT")


def understand(said: object, part: Sequence[float], turn: int) -> dict | None:
    """The answer about this part, sent turned. It can say anything, as an act that was
    made to trap it does: None when it is not what was asked for, or when it says that
    all was read and gives nothing."""
    try:
        state = FOUND[said["etat"]]
        acts = [
            {
                "title": _read_text(act["titre"]),
                "lines": [
                    {
                        "text": _read_text(line["texte"]),
                        "translation": _read_text(line["traduction"]),
                        "landmark": _write_text(line["repere"], MOST_LANDMARK),
                        "place": _read_place(line, part, turn),
                        "doubts": [
                            {
                                "read": _read_text(one["lu"]),
                                "other": _read_text(one["autre"]),
                            }
                            for one in _items(line["doutes"], MOST_DOUBTS)
                        ],
                    }
                    for line in _items(act["lignes"], MOST_LINES)
                ],
            }
            for act in _items(said["actes"], MOST_LINES)
        ]
        language, missing = _read_text(said["langue"]), _read_text(said["manque"])
        title = _write_text(said["titre"], MOST_TITLE)
        summary = _write_text(said["resume"], MOST_SUMMARY)
        two_pages = said["deux_pages"]
        noted = _items(said["faits"], noting.MOST_NOTED)
        aside = _items(said["ecartes"], noting.MOST_NOTED)
        facts = [_read_fact(one) for one in noted]
        left = [
            {
                "what": _write_text(one["quoi"], noting.MOST_TITLE),
                "why": _write_text(one["raison"], noting.MOST_WHY),
                "refused": False,
            }
            for one in aside
        ]
        cut = [
            *_cut(said, titre=MOST_TITLE, resume=MOST_SUMMARY),
            *(text for one in noted for text in _cut(one, **MOST_OF_FACT)),
            *(text for one in aside for text in _cut(one, **MOST_OF_LEFT)),
            *(
                text
                for act in said["actes"]
                for line in act["lignes"]
                for text in _cut(line, repere=MOST_LANDMARK)
            ),
        ]
    except (KeyError, TypeError, ValueError):
        return None
    if not isinstance(two_pages, bool):
        return None
    if sum(len(act["lines"]) for act in acts) > MOST_LINES:
        return None
    every = {"title": title, "summary": summary, "missing": missing, "acts": acts}
    # A line of nothing is not one that was read.
    if state in ("vide", "illisible"):
        acts = []
    acts = [act for act in acts if any(line["text"] for line in act["lines"])]
    if state == "lue" and not acts:
        return None
    facts, lost = noting.place(acts, facts)
    left += [noting.refuse(one, noting.NOT_THERE) for one in lost]
    # A page can name hundreds of soldiers: too many facts never lose its text.
    facts, extra = facts[: noting.MOST_FACTS], facts[noting.MOST_FACTS :]
    left += [noting.refuse(one, noting.TOO_MANY) for one in extra]
    left, unsaid = left[: noting.MOST_LEFT], left[noting.MOST_LEFT :]
    if unsaid:
        left.append(noting.count_unsaid(len(unsaid)))
    found = {
        "language": language,
        # Of nothing that was read, there is nothing to say.
        "title": title if acts else "",
        "summary": summary if acts else "",
        "acts": acts,
        "facts": facts,
        # What is refused, cut short or not shown can name somebody confidential: it
        # is kept for _words only, never as part of the reading on screen.
        "withheld": [
            *(lost + extra + unsaid),
            *({"cut": text} for text in cut),
        ],
        "left": left,
        "found": state,
        "missing": missing if state == "incomplete" else "",
        "two_pages": two_pages,
    }
    return with_dropped(found, [every])


def _cut(said: dict, **most: int) -> Iterator[str]:
    """Whole, the texts whose end is not kept."""
    for name, limit in most.items():
        if len(text := _tidy(said[name])) > limit:
            yield text


def _read_fact(said: dict) -> dict:
    kind, status, year = said["sorte"], said["comme"], said["annee"]
    if (
        kind not in noting.KINDS
        or status not in noting.STATUSES
        or type(year) is not int
        or not isinstance(said["homonyme"], bool)
    ):
        raise ValueError
    return {
        "who": _write_text(said["qui"], noting.MOST_TITLE),
        "namesake": said["homonyme"],
        "title": _write_text(said["fait"], noting.MOST_TITLE),
        "words": _write_text(said["passage"], LONGEST),
        "context": _write_text(said["contexte"], noting.MOST_CONTEXT),
        # Of four figures, or it is not known.
        "year": year if 1000 <= year <= 9999 else 0,
        "kind": kind,
        "status": status,
    }


def _items(said: object, most: int) -> list:
    if not isinstance(said, list) or len(said) > most:
        raise ValueError
    return said


def _read_text(said: object) -> str:
    if not isinstance(said, str) or len(said) > LONGEST:
        raise ValueError
    return _tidy(said)


def _write_text(said: object, most: int) -> str:
    """What it says in its own words: too long, only its end is lost."""
    if not isinstance(said, str):
        raise ValueError
    text = _tidy(said)
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def _tidy(said: str) -> str:
    """Without what does not show, or would turn the rest of the line over."""
    return "".join(c for c in " ".join(said.split()) if c.isprintable())


def _read_place(line: dict, part: Sequence[float], turn: int) -> list[float] | None:
    """Where it is on the upright image, in percent; None when that is nowhere."""
    sides = [line[side] for side in ("gauche", "haut", "droite", "bas")]
    if any(type(side) not in (int, float) for side in sides):
        raise ValueError
    left, top, right, bottom = (min(max(side, 0), 1000) / 1000 for side in sides)
    if not (left < right and top < bottom):
        return None
    return upright((left, top, right, bottom), part, turn)


def upright(seen: Sequence[float], part: Sequence[float], turn: int) -> list[float]:
    """From a share of this part as it was turned to a place of the upright image, in
    percent."""
    left, top, right, bottom = seen
    corners = [(left, top), (right, bottom)]
    for _ in range(turn // 90):
        # A quarter turn back.
        corners = [(y, 1 - x) for x, y in corners]
    x1, y1, x2, y2 = part
    across = sorted(x1 + x * (x2 - x1) for x, _ in corners)
    down = sorted(y1 + y * (y2 - y1) for _, y in corners)
    return [round(at, 2) for at in (across[0], down[0], across[1], down[1])]
