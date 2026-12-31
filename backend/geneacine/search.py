"""What the search looks in: the interface asks for it once, then finds by itself."""

import re
import sqlite3
from collections import defaultdict
from collections.abc import Mapping

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from .ancestry import answer, read_people, short
from .captions import entitle, load_captions
from .clippings import cut_from, load_clippings
from .documents import describe
from .subjects import of_documents, people_of_records, single_records

router = APIRouter(prefix="/api")


@router.get("/search")
def search() -> JSONResponse:
    clippings = load_clippings()
    empty = {"people": [], "places": [], "documents": []}
    return answer(lambda tree: read_index(tree, load_captions(tree), clippings), empty)


def read_index(
    tree: sqlite3.Connection,
    captions: Mapping[str, dict] | None = None,
    clippings: Mapping[str, dict] | None = None,
) -> dict:
    """Everybody with all of their names; places and documents with their people."""
    people = read_people(tree)
    for person in people.values():
        person["others"] = []
    for person, given, call, *parts in tree.execute(
        "SELECT person, given, call, prefix, surname, nick FROM name"
        " ORDER BY position, id"
    ):
        # Often one of the given names, but not always.
        given_words = set(re.findall(r"\w+", given.casefold()))
        call_words = re.findall(r"\w+", call.casefold())
        used = "" if set(call_words) <= given_words else call
        name = short(" ".join(filter(None, (given, *parts, used))))
        if name:
            people[person]["others"].append(name)

    sure, leads = people_of_records(tree)
    at = defaultdict(set)
    for event, place in tree.execute("SELECT id, place FROM event WHERE place <> ''"):
        at[place] |= sure.get(("event", event), set())
    names = defaultdict(list)
    for place, value in tree.execute("SELECT place, value FROM place_name"):
        names[place].append(value)
    shown = of_documents(tree, sure, single_records(tree, sure, leads))
    documents = {
        row["id"]: entitle(describe(row), captions or {})
        | {"people": sorted(shown[row["id"]])}
        for row in tree.execute("SELECT id, title, path FROM media ORDER BY title")
    }
    cut = [
        cut_from(documents[one["media"]], key, one)
        for key, one in (clippings or {}).items()
        if one["media"] in documents
    ]
    return {
        "people": list(people.values()),
        "places": [
            {"id": key, "label": label, "others": names[key], "people": sorted(at[key])}
            for key, label in tree.execute("SELECT id, label FROM place ORDER BY label")
        ],
        "documents": [
            {
                "id": said["id"],
                "label": said["title"],
                "missing": said["missing"],
                # Found by that of the tree too.
                "others": [said["original"]] if said["by"] else [],
                "people": said["people"],
            }
            for said in (*documents.values(), *cut)
        ],
    }
