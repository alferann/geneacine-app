"""What the user corrects by hand: a name, a sex, an event; and whom they keep for
themselves.

A form starts from the true values, not from what the panel shortens or translates. It
gives them back with their `version`: when the record changed in between, nothing is
written, and both versions are told. Only what the user changed is read and written:
all the rest, seen or not, stays as it is. See saving.py for what each save goes
through.
"""

import json
import re
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import dates, places
from .ancestry import LONGEST, answer
from .checking import save
from .gedcom import EVENTS
from .linking import read_links
from .living import COUPLE
from .person import THEIRS
from .proposal import DATE_FORMAT, Bad, as_json, read_date
from .reading import FACTS, LONGEST_TEXT, words
from .records import OWNED, insert
from .saving import (
    CHANGED,
    NO_PERSON,
    Refused,
    changing,
    holds,
    read_marked,
    undo_of,
    update,
    version_of,
)
from .tree import new_id
from .typed import NAME, NAMELESS, one_line, read_said, say

router = APIRouter(prefix="/api/edit")

# What an event can be, as the user picks it: for one person, or for a couple.
KINDS = {
    "person": {*EVENTS["person"], *FACTS.values(), "Unknown"} - {*COUPLE},
    "couple": {*EVENTS["family"], *COUPLE, "Unknown"},
}
# How a date can start, beside what the searches write.
SHORT = {"v.": "vers ", "env.": "vers ", "environ": "vers ", "ca": "vers ", "en": ""}
SHORT |= {"av.": "avant ", "apr.": "après "}

# How a month is shortened: "12 févr. 1893".
MONTHS = {"janv": "janvier", "févr": "février", "fév": "février", "fevr": "février"}
MONTHS |= {"avr": "avril", "juil": "juillet", "sept": "septembre", "oct": "octobre"}
MONTHS |= {"nov": "novembre", "déc": "décembre", "dec": "décembre"}

# What a date without any other word starts with.
UNSURE = re.compile(
    r"\d|le |an |l['’]an |mars|mai|juin|ao[uû]t|" + "|".join(MONTHS), re.I
)

MARKED = "Cette fiche est déjà confidentielle."
NOT_MARKED = "Cette fiche n’est pas confidentielle."
NO_EVENT = "Cet événement n’est plus dans l’arbre, ou plus sur cette fiche."
ALREADY = "Cet événement est déjà sur la fiche."
UNPROVED = "« Prouvé » demande un acte déjà attaché à cet événement."
OTHER_KIND = (
    "Ce type ne convient pas : un mariage est celui d’un couple, une naissance celle"
    " d’une personne."
)
NOT_THEIRS = "Ce couple n’est pas celui de cette personne."
NOT_A_DATE = (
    "Cette date n’est pas comprise. Écrivez par exemple « 12 mars 1893 »,"
    " « mars 1893 », « vers 1850 », « avant 1900 », « après 1900 »,"
    " « entre 1850 et 1855 » ou « 3 brumaire an IX »."
)


class PersonSaid(BaseModel):
    version: str
    given: str
    call: str
    prefix: str
    surname: str
    sex: Literal["F", "M", "X", "U"]
    confirmed: list[str] = []


class MarkSaid(BaseModel):
    private: bool
    # Whoever the user knows will not be confidential any more.
    lifted: list[str] = []


class EventSaid(BaseModel):
    type: str
    date: str
    place: str
    # Which one it is, when several places have this name.
    place_id: str | None = None
    description: str


class EventChanged(EventSaid):
    version: str
    # "prouve" says that the record does say so. Without it, what was proved is not any
    # more once something of it changed, and any other label stays.
    proof: Literal["prouve", "sans_source"] | None = None
    confirmed: list[str] = []


class EventAdded(EventSaid):
    person: str
    # Their couple, for a marriage and the like.
    family: str | None = None
    confirmed: list[str] = []


# The true values


@router.get("")
def form(person: str) -> JSONResponse:
    """All that can be corrected on somebody."""
    return answer(lambda tree: read_form(tree, person))


def read_form(tree: sqlite3.Connection, person: str) -> dict | None:
    said = _read_person(tree, person)
    if said is None:
        return None
    events = tree.execute(
        "SELECT DISTINCT event FROM participant WHERE person = ?1 OR family IN"
        " (SELECT id FROM family WHERE ?1 IN (father, mother)) ORDER BY event",
        (person,),
    ).fetchall()
    kept = _read_kept(tree)
    return (
        said
        | read_links(tree, person)
        | {
            "events": [
                _read_event(tree, key) | _read_leaving(tree, key, person, kept)
                for (key,) in events
            ],
            "types": {whose: sorted(kinds) for whose, kinds in KINDS.items()},
        }
    )


def _read_kept(tree: sqlite3.Connection) -> set[tuple[str, str]]:
    """Those who are confidential, and the couples of whom one is, or one of their
    children: what is attached to a couple is about them all."""
    marked = read_marked(tree)
    return {("person", one) for one in marked} | {
        ("family", family)
        for family, *people in tree.execute(
            "SELECT id, father, mother FROM family"
            " UNION ALL SELECT family, person, NULL FROM child"
        )
        if not marked.isdisjoint(people)
    }


def _read_leaving(
    tree: sqlite3.Connection, event: str, person: str, kept: set[tuple[str, str]]
) -> dict[str, bool]:
    """Whether the event stays for others once it is taken off this person, and whether
    a record then loses what it said of somebody confidential."""
    mine, stays = _split(tree, event, person)
    mine = {*mine}
    keeps = any(
        ("person", one) in kept or ("family", family) in kept
        for key, one, family in tree.execute(
            "SELECT id, person, family FROM participant WHERE event = ?", (event,)
        )
        if key in mine or not stays
    )
    return {"stays": stays, "holds": keeps and holds(tree, "event", event)}


def _read_person(tree: sqlite3.Connection, key: str) -> dict | None:
    """Their sex and their usual name, the first one."""
    row = tree.execute("SELECT sex FROM person WHERE id = ?", (key,)).fetchone()
    if row is None:
        return None
    name = _usual_name(tree, key)
    said = {part: name[part] if name else "" for part in NAME} | {"sex": row["sex"]}
    return {"id": key, "version": version_of([row, name or ()])} | said


def _usual_name(tree: sqlite3.Connection, person: str) -> sqlite3.Row | None:
    return tree.execute(
        "SELECT * FROM name WHERE person = ? ORDER BY position, id LIMIT 1", (person,)
    ).fetchone()


def _read_event(tree: sqlite3.Connection, key: str) -> dict | None:
    row = tree.execute("SELECT * FROM event WHERE id = ?", (key,)).fetchone()
    if row is None:
        return None
    # Who was there, and the records that say so, are part of what is changed.
    beside = [
        tree.execute(f"SELECT * FROM {table} WHERE event = ? ORDER BY id", (key,))  # noqa: S608
        for table in ("participant", "citation_link")
    ]
    there, cited = (rows.fetchall() for rows in beside)
    place = tree.execute(
        "SELECT label FROM place WHERE id = ?", (row["place"],)
    ).fetchone()
    return {
        "id": key,
        "version": version_of([row, *there, *cited]),
        "type": row["type"],
        "date": dates.say(json.loads(row["date"])) if row["date"] else "",
        "place": place["label"] if place else "",
        "place_id": row["place"],
        "description": row["description"],
        "proof": row["proof"],
        "cited": bool(cited),
        "couple": any(one["family"] for one in there),
    }


def _split(tree: sqlite3.Connection, event: str, person: str) -> tuple[list[int], bool]:
    """Their rows in this event, those of their couple too, and whether it stays for
    somebody else once they are out of it. Its witnesses alone do not hold it."""
    rows = tree.execute(
        "SELECT participant.id, role, person, family, father, mother FROM participant"
        " LEFT JOIN family ON family.id = family WHERE event = ?",
        (event,),
    ).fetchall()
    whom, couples = {person}, set()
    for row in rows:
        if person in (row["father"], row["mother"]):
            whom |= {row["father"], row["mother"]} - {None}
            couples.add(row["family"])
    mine = [row for row in rows if row["person"] in whom or row["family"] in couples]
    lived = any(row["role"] in THEIRS for row in mine)
    others = [row for row in rows if row not in mine]
    stays = any(row["role"] in THEIRS or not lived for row in others)
    return [row["id"] for row in mine], stays


# What the user writes


@router.post("/date")
def understand(said: Annotated[str, Body(embed=True)]) -> dict:
    """A date as it is understood, to show before it is saved. Writes nothing: it is a
    POST because an address is kept in logs."""
    date = parse(said)
    return {"said": dates.say(date), "days": dates.bounds(date)}


def parse(said: str) -> dict:
    said = said.strip().rstrip(" .,")
    # A date that is not sure: two years are vague already.
    unsure, said = said.endswith("?"), said.rstrip(" ?")
    said = re.sub(r"^(\d{4})(?:[-–/]| - )(\d{4})$", r"entre \1 et \2", said)
    if (
        unsure
        and (bare := re.sub(r"^en ", "", said, flags=re.I))
        and UNSURE.match(bare)
    ):
        said = f"vers {bare}"
    said = re.sub(r"\b1 er\b", "1er", said)
    said = re.sub(rf"\b({'|'.join(MONTHS)})\b\.?", _whole_month, said, flags=re.I)
    # The day comes first, as everybody writes it here.
    said = re.sub(
        r"\b(\d\d?)[/.-](\d\d?)[/.-](\d{4})\b",
        lambda one: f"{one[3]}-{int(one[2]):02}-{int(one[1]):02}",
        said,
    )
    # "an 9", as well as "an IX".
    said = re.sub(
        r"\ban (\d|1[0-4])\b", lambda one: f"an {dates.ROMAN[int(one[1])]}", said
    )
    first, _, rest = said.strip().partition(" ")
    try:
        return read_date(SHORT.get(first.casefold(), f"{first} ") + rest)
    except Bad as error:
        unread = DATE_FORMAT in str(error) or not said.strip()
        raise HTTPException(422, NOT_A_DATE if unread else say(error)) from None


def _whole_month(found: re.Match) -> str:
    # Without its dot, a letter can be the same for one and not for the other.
    return MONTHS.get(found[1].casefold(), found[0])


@router.put("/person")
def change_person(response: Response, id: str, said: PersonSaid) -> dict[str, str]:
    with changing(f"Fiche de {id}", response, said.confirmed) as tree:
        now = _read_person(tree, id)
        _compare(now, said, NO_PERSON)
        new = {
            part: one_line(what, getattr(said, part), most)
            for part, (what, most) in NAME.items()
            if getattr(said, part) != now[part]
        }
        if new and not any((now | new)[part] for part in NAME):
            raise HTTPException(422, NAMELESS)
        update(tree, "person", id, {"sex": said.sex})
        name = _usual_name(tree, id)
        if name:
            update(tree, "name", name["id"], new)
        elif new:
            insert(tree, "name", new | {"person": id})
        return {"undo": undo_of(tree)}


@router.put("/private")
def mark_person(response: Response, id: str, said: MarkSaid) -> dict[str, str]:
    """Nothing of them leaves any more, or all that could before does again."""
    why = f"Fiche de {id} {'gardée' if said.private else 'plus'} confidentielle"
    with changing(why, response, lifted=said.lifted) as tree:
        row = tree.execute("SELECT private FROM person WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise HTTPException(404, NO_PERSON)
        if bool(row["private"]) == said.private:
            raise HTTPException(409, MARKED if said.private else NOT_MARKED)
        update(tree, "person", id, {"private": int(said.private)})
        return {"undo": undo_of(tree)}


@router.put("/event")
def change_event(
    response: Response, id: str, said: EventChanged, preview: bool = False
) -> dict:
    """For everybody who was there. What says so stays attached to it."""

    def put(tree: sqlite3.Connection) -> dict:
        now = _read_event(tree, id)
        _compare(now, said, NO_EVENT)
        new = _read_changes(tree, said, now)
        proof = said.proof or now["proof"]
        if new and now["proof"] == "prouve" and not said.proof:
            proof = "sans_source"
        if proof == "prouve" and not now["cited"] and (new or proof != now["proof"]):
            raise HTTPException(422, UNPROVED)
        update(tree, "event", id, new | {"proof": proof})
        return {}

    return save(f"Événement {id}", response, said.confirmed, preview, put)


@router.post("/event", status_code=201)
def add_event(response: Response, said: EventAdded, preview: bool = False) -> dict:
    def put(tree: sqlite3.Connection) -> dict:
        if _read_person(tree, said.person) is None:
            raise HTTPException(404, NO_PERSON)
        whose, key = "person", said.person
        if said.family is not None:
            whose, key = "family", said.family
            if not tree.execute(
                "SELECT 1 FROM family WHERE id = ? AND ? IN (father, mother)",
                (key, said.person),
            ).fetchone():
                raise HTTPException(422, NOT_THEIRS)
        now = {"id": None, "type": None, "date": "", "place": "", "place_id": None}
        now |= {"description": "", "couple": whose == "family"}
        new = {"date": None, "place": None, "description": ""}
        new |= _read_changes(tree, said, now)
        if tree.execute(
            "SELECT 1 FROM participant JOIN event ON event.id = event"  # noqa: S608
            f" WHERE {whose} = :key AND type = :type AND date IS :date"
            " AND place IS :place AND description = :description",
            new | {"key": key},
        ).fetchone():
            # Sent twice, most often.
            raise HTTPException(409, ALREADY)
        event = new_id(tree, "event", "E")
        insert(tree, "event", new | {"id": event})
        (last,) = tree.execute(
            "SELECT coalesce(max(position), -1) + 1 FROM participant"  # noqa: S608
            f" WHERE {whose} = ?",
            (key,),
        ).fetchone()
        role = "Family" if whose == "family" else "Primary"
        there = {"event": event, "role": role, "position": last, whose: key}
        insert(tree, "participant", there)
        return {"event": event}

    why = f"Événement de {said.person}"
    return save(why, response, said.confirmed, preview, put)


@router.delete("/event")
def remove_event(
    response: Response,
    id: str,
    person: str,
    version: str,
    confirmed: Annotated[list[str], Query()] = [],  # noqa: B006
) -> dict[str, str]:
    """Take it off this person: it only stays when others lived it too. The records and
    the notes that were attached to it stay in the tree, without it."""
    with changing(f"Événement {id} retiré à {person}", response, confirmed) as tree:
        now = _read_event(tree, id)
        mine, stays = _split(tree, id, person)
        if not mine:
            raise HTTPException(404, NO_EVENT)
        if version != now["version"]:
            raise Refused(CHANGED, now=now)
        if stays:
            tree.executemany(
                "DELETE FROM participant WHERE id = ?", [(one,) for one in mine]
            )
        else:
            for table in ("participant", *OWNED["event"]):
                tree.execute(f"DELETE FROM {table} WHERE event = ?", (id,))  # noqa: S608
            tree.execute("DELETE FROM event WHERE id = ?", (id,))
        return {"undo": undo_of(tree)}


def _compare(now: dict | None, said: PersonSaid | EventChanged, gone: str) -> None:
    if now is None:
        raise HTTPException(404, gone)
    if said.version != now["version"]:
        yours = said.model_dump(exclude={"version", "confirmed"})
        raise Refused(CHANGED, now=now, yours=yours)


def _read_changes(tree: sqlite3.Connection, said: EventSaid, now: dict) -> dict:
    """The columns of the event that are not what the form showed, `now`."""
    new = {}
    if said.type != now["type"]:
        kinds = KINDS["couple" if now["couple"] else "person"]
        if said.type not in (KINDS["couple"] if now["type"] in COUPLE else kinds):
            raise HTTPException(422, OTHER_KIND)
        new["type"] = said.type
    new |= read_dates(tree, "event", now["id"], said.date, now["date"])
    if (said.place, said.place_id) != (now["place"], now["place_id"]):
        place = _find_place(tree, one_line("Lieu", said.place, LONGEST), said.place_id)
        if place != now["place_id"]:
            new["place"] = place
    if said.description != now["description"]:
        new["description"] = read_said("Précision", said.description, LONGEST_TEXT)
    return new


def read_dates(
    tree: sqlite3.Connection, table: str, key: str | None, said: str, shown: str
) -> dict:
    """The columns of a date that is not the one that the form showed."""
    row = tree.execute(f"SELECT date FROM {table} WHERE id = ?", (key,)).fetchone()  # noqa: S608
    date = json.loads(row["date"]) if row and row["date"] else None
    if (read := _read_date(said, shown, date)) == date:
        return {}
    first, last = dates.bounds(read) if read else (None, None)
    return {"date": read and as_json(read), "date_min": first, "date_max": last}


def _read_date(said: str, shown: str, date: dict | None) -> dict | None:
    """What was not touched stays as it was recorded: a sentence does not say it all.
    But a text that an import could not read is understood when it can be."""
    same = said.strip() == shown.strip()
    if same and not (date and date["kind"] == "text"):
        return date
    if not said.strip():
        return date if same else None
    try:
        return parse(said)
    except HTTPException:
        if same:
            return date
        raise


def _find_place(tree: sqlite3.Connection, label: str, key: str | None) -> str | None:
    """The one of the tree that has this name, or a new one, without coordinates."""
    if not label:
        return None
    known = tree.execute(
        "SELECT id, label FROM place ORDER BY latitude IS NULL, id"
    ).fetchall()
    same = [
        one["id"]
        for one in known
        if one["label"] == label or words(one["label"]) == words(label) != []
    ]
    if same:
        return key if key in same else same[0]
    towns = [places.parts(one["label"]) for one in known]
    region, country = places.locate(label, {one[0] for one in towns if len(one) > 2})
    place = {"id": new_id(tree, "place", "P"), "label": label}
    insert(tree, "place", place | {"region": region, "country": country})
    return place["id"]
