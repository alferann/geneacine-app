"""The places of the tree and what happened there: all that the map needs at once.

The interface filters it by itself, so that a slider for the years answers at once.
"""

import json
import sqlite3
from collections import defaultdict

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import dates
from .ancestry import CUT, answer, read_people, short
from .person import THEIRS
from .places import is_wide

router = APIRouter(prefix="/api")

# A vague date goes to its middle: "about 1850" allows twenty years.
MIDDLE = (
    "coalesce(julianday(date_min) + julianday(date_max),"
    " 2 * julianday(coalesce(date_min, date_max)), 9e9)"
)
# As Gramps writes them: a point can only be somewhere in them.
WIDE = {"Country", "State", "County", "Province", "Region", "Department", "District"}


@router.get("/places")
def places() -> JSONResponse:
    return answer(read_places, {"people": [], "places": [], "events": []})


def read_places(tree: sqlite3.Connection) -> dict:
    """Every place, even without coordinates, and the events that say where they were.

    An event gives its place and its people by their index: whatever is shared is only
    written once.
    """
    names = defaultdict(list)
    for place, value, language, date in tree.execute(
        "SELECT place, value, language, date FROM place_name ORDER BY position, id"
    ):
        names[place].append(
            {"name": short(value), "language": short(language), "date": say_date(date)}
        )
    found = [one | {"names": names[one["id"]]} for one in read_spots(tree)]
    at = {one["id"]: index for index, one in enumerate(found)}
    there = _people(tree)
    known = read_people(tree)
    index: dict[str, int] = {}
    for all_people in there.values():
        for one in all_people:
            index.setdefault(one, len(index))
    return {
        "people": [known[key] for key in index],
        "places": found,
        "events": [
            {
                "id": key,
                "place": at[place],
                "type": short(kind),
                "date": say_date(date),
                "from": first,
                "to": last,
                "description": short(description),
                "proof": proof,
                "people": [
                    {"person": index[one], "role": role}
                    for one, role in there[key].items()
                ],
            }
            for key, place, kind, date, first, last, description, proof in tree.execute(
                "SELECT id, place, type, date, date_min, date_max, description, proof"  # noqa: S608
                f" FROM event WHERE place IS NOT NULL ORDER BY {MIDDLE}, id"
            )
        ],
    }


def read_spots(tree: sqlite3.Connection) -> list[dict]:
    """Every place, without its other names."""
    return [
        {
            "id": row["id"],
            "label": short(row["label"]),
            "region": row["region"] and short(row["region"]),
            "country": row["country"] and short(row["country"]),
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "wide": (wide := _is_wide(row)),
            "approximate": bool(row["approximate"]) or wide,
        }
        for row in tree.execute(
            "SELECT id, label, region, country, latitude, longitude, type, approximate"
            " FROM place ORDER BY label, id"
        )
    ]


def _is_wide(place: sqlite3.Row) -> bool:
    # Its label can mislead: a village also has the name of a region.
    if place["type"] != "Unknown":
        return place["type"] in WIDE
    return is_wide(place["label"], place["region"], place["country"])


def _people(tree: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Who was at each event that has a place, once each, and what they did there."""
    found: dict[str, dict[str, str]] = defaultdict(dict)
    for event, role, *people in tree.execute(
        f"SELECT event, {CUT.format('role')}, person, father, mother"  # noqa: S608
        " FROM participant JOIN event ON event.id = event"
        " LEFT JOIN family ON family.id = family WHERE place IS NOT NULL"
        " ORDER BY participant.position, participant.id"
    ):
        for one in filter(None, people):
            # A wedding stays theirs when they are also noted as a witness.
            if one not in found[event] or role in THEIRS:
                found[event][one] = short(role)
    return found


def say_date(date: str | None) -> str:
    return short(dates.say(json.loads(date))) if date else ""
