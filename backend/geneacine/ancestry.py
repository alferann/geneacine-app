"""Every ancestor of somebody in one answer: all that the fan chart needs."""

import json
import logging
import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from . import dates
from .tree import data_folder, open_to_read

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# The best first. A stepfather or a foster mother is not an ancestor.
RELATIONS = {"Birth": 0, "Unknown": 0, "Adopted": 1}
PROOFS = ("prouve", "connu", "probable", "recit", "sans_source")
# What dates a birth or a death, the best first, and how to say it of one person.
BIRTHS = {"Birth": "né", "Baptism": "baptisé", "Christening": "baptisé"}
DEATHS = {"Death": "décédé", "Burial": "inhumé", "Cremation": "incinéré"}
FEMININE = {"F": "e", "M": ""}
CHOICES = 50
# No real name is as long. One that is, repeated wherever somebody appears, would make
# an answer larger than the memory.
LONGEST = 500
# The same in SQL, one letter longer for short() to see that it was cut. For a text
# that a join repeats: a long one would be read again for each row.
CUT = f"substr({{}}, 1, {LONGEST + 1})"


@router.get("/ancestry")
def ancestry(centre: str | None = None) -> JSONResponse:
    """The ancestors of this person, or of the one at the centre of the tree."""
    empty = {"you": None, "people": [], "choices": []}
    return answer(lambda tree: read_ancestry(tree, centre), empty)


def answer(
    read: Callable[[sqlite3.Connection], dict | None], empty: dict | None = None
) -> JSONResponse:
    """What `read` finds, as the answer of a route."""
    # A family tree has no place in the cache of a browser.
    return JSONResponse(ask_tree(read, empty), headers={"Cache-Control": "no-store"})


def ask_tree(
    read: Callable[[sqlite3.Connection], dict | None],
    empty: dict | None = None,
    unknown: str = "Cette personne n’est pas dans l’arbre.",
) -> dict:
    """What `read` finds in the tree, `empty` when there is no tree yet.

    None means that what is asked for is `unknown`.
    """
    data = data_folder()
    try:
        if (data / "arbre.sqlite").exists():
            with closing(open_to_read(data)) as tree:
                # All the queries must see the same tree.
                tree.execute("BEGIN")
                content = read(tree)
        else:
            content = empty
    except (RuntimeError, sqlite3.Error) as error:
        log.error("The tree cannot be read: %r", error)
        raise HTTPException(503, "L’arbre ne peut pas être lu.") from None
    if content is None:
        raise HTTPException(404, unknown)
    return content


def read_ancestry(
    tree: sqlite3.Connection, centre: str | None = None, *, named: bool = True
) -> dict | None:
    """The centre comes first in `people`; a parent is given by its place there.

    `possible` tells which of the unknown parents have a candidate, and never who.
    `you` is the centre of the whole tree. When it has none and nobody is asked for,
    `choices` proposes the people without children. None for an unknown person. Without
    their names, which take most of the time, people only have their identifier.
    """
    you = tree.execute("SELECT (SELECT root FROM tree)").fetchone()[0]
    if named:
        known = read_people(tree)
    else:
        known = {key: {"id": key} for (key,) in tree.execute("SELECT id FROM person")}
    parents = read_parents(tree)
    answer = {"you": you, "people": [], "choices": []}
    first = centre or you
    if first is None:
        answer["choices"] = _choices(known, parents)
        return answer
    if first not in known:
        return None

    possible = _possible(tree, parents)
    places = {first: 0}
    keys = [first]
    for key in keys:
        for link in parents.get(key, {}).values():
            if link["person"] not in places:
                places[link["person"]] = len(keys)
                keys.append(link["person"])
    for key in keys:
        links = {
            role: {**link, "person": places[link["person"]]}
            for role, link in parents.get(key, {}).items()
        }
        said = {"possible": possible[key]} if key in possible else {}
        answer["people"].append(known[key] | links | said)
    return answer


def read_people(tree: sqlite3.Connection) -> dict[str, dict]:
    """Everybody, as the interface names them: their usual name and their years.

    `portrait`, when they have one, is another number each time that it changes, and
    `photo` is the document that it is cut from.
    """
    known = {row["id"]: dict(row) for row in tree.execute("SELECT id, sex FROM person")}
    names, years = _names(tree), _years(tree, known)
    faces = {
        person: {"portrait": link, "photo": media}
        for person, link, media in tree.execute(
            "SELECT person, id, media FROM media_link WHERE portrait = 1"
        )
    }
    return {
        key: known[key] | names.get(key, {}) | years[key] | faces.get(key, {})
        for key in known
    }


def short(text: str) -> str:
    return text if len(text) <= LONGEST else text[:LONGEST] + "…"


def read_parents(
    tree: sqlite3.Connection, relations: dict[str, int] = RELATIONS
) -> dict[str, dict[str, dict]]:
    """One father and one mother at most for each child.

    A candidate is only a lead, never an ancestor. Those who adopted a child count
    when no parent by birth is known, or when `relations` asks only for them.
    """
    return best_parents(_links(tree), relations)


def _links(tree: sqlite3.Connection) -> Iterable[tuple]:
    return tree.execute(
        "SELECT person, 'father', father, father_relation, father_proof FROM child"
        " JOIN family ON family.id = child.family WHERE father IS NOT NULL"
        " UNION ALL"
        " SELECT person, 'mother', mother, mother_relation, mother_proof FROM child"
        " JOIN family ON family.id = child.family WHERE mother IS NOT NULL"
    )


def _possible(
    tree: sqlite3.Connection, parents: dict[str, dict[str, dict]]
) -> dict[str, dict[str, bool]]:
    """The empty places that a candidate would take, were the link proved."""
    found: dict[str, dict[str, bool]] = {}
    for child, role, _, relation, proof in _links(tree):
        if proof != "candidat" or relation not in RELATIONS:
            continue
        known = parents.get(child, {})
        # Those who adopted a child give way to a parent by birth.
        born = any("adopted" not in link for link in known.values())
        if role not in known and not (born and RELATIONS[relation]):
            found.setdefault(child, {})[role] = True
    return found


def best_parents(
    rows: Iterable[tuple], relations: dict[str, int] = RELATIONS
) -> dict[str, dict[str, dict]]:
    found: dict[str, dict[str, tuple]] = {}
    for child, role, parent, relation, proof in rows:
        if relation in relations and proof in PROOFS:
            rank = relations[relation], PROOFS.index(proof), parent
            links = found.setdefault(child, {})
            links[role] = min(rank, links.get(role, rank))
    return {
        child: {
            role: {"person": parent, "proof": PROOFS[proof]}
            | ({"adopted": True} if adopted else {})
            for role, (adopted, proof, parent) in links.items()
            if adopted == min(links.values())[0]
        }
        for child, links in found.items()
    }


def _names(tree: sqlite3.Connection) -> dict[str, dict]:
    # The usual one, which is the first, comes last and replaces the others.
    return {
        person: {
            "given": short(given),
            "call": short(call),
            "surname": short(" ".join(filter(None, (prefix, surname)))),
        }
        for person, given, call, prefix, surname in tree.execute(
            "SELECT person, given, call, prefix, surname FROM name"
            " ORDER BY position DESC, id DESC"
        )
    }


def _years(tree: sqlite3.Connection, people: dict[str, dict]) -> dict[str, dict]:
    """When each lived, for the user: "v. 1763 – 1829", or "née en 1818"."""
    ranks = {kind: rank for rank, kind in enumerate([*BIRTHS, *DEATHS])}
    # Each event once, however many people share it.
    told: dict[str, tuple[tuple[int, int], str, str]] = {}
    for event, kind, proof, date in tree.execute(
        "SELECT id, type, proof, date FROM event"
        " WHERE proof <> 'candidat' AND date IS NOT NULL"
    ):
        if kind in ranks and (year := dates.year(json.loads(date))):
            told[event] = (ranks[kind], PROOFS.index(proof)), kind, year
    best: dict[tuple[str, bool], tuple[tuple[int, int], str, str]] = {}
    for person, event in tree.execute(
        "SELECT person, event FROM participant"
        " WHERE person IS NOT NULL AND role = 'Primary' ORDER BY position, event"
    ):
        if found := told.get(event):
            key = person, found[1] in BIRTHS
            if key not in best or found[0] < best[key][0]:
                best[key] = found
    return {
        key: {"years": _lived(best.get((key, True)), best.get((key, False)), one)}
        for key, one in people.items()
    }


def _lived(birth: tuple | None, death: tuple | None, person: dict) -> str:
    if birth and death:
        return f"{birth[2]} – {death[2]}"
    if not birth and not death:
        return ""
    _, kind, year = birth or death
    said = (BIRTHS | DEATHS)[kind] + FEMININE.get(person["sex"], "(e)")
    # "né en 1850", but "né v. 1850".
    return f"{said} {'en ' if year[0].isdigit() else ''}{year}"


def _choices(people: dict, parents: dict) -> list[dict]:
    have_children = {
        link["person"] for links in parents.values() for link in links.values()
    }
    # Those with known parents first: they have something to show.
    childless = sorted(
        people.keys() - have_children, key=lambda k: (k not in parents, k)
    )
    return [people[k] for k in childless[:CHOICES]]
