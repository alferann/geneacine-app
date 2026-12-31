"""The documents to compare with another one, and why.

It is worked out here, from what the tree already ties together: the same event, the
same couple, the same person, or another page of the same register. It proves nothing,
and says so when a tie is only a lead. A name that looks like another one is no tie. No
AI is asked, and nothing leaves.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Mapping

from fastapi import APIRouter

from .ancestry import ask_tree, read_people, short
from .captions import entitle, load_captions
from .clippings import cut_from, load_clippings
from .documents import describe_all
from .gallery import UNKNOWN, read_by_hand, read_kinds
from .subjects import Record, of_documents, people_of_records, single_records

router = APIRouter(prefix="/api")

# The strongest first: only that one is said.
TIES = ("event", "family", "person", "source")
# How many documents are offered, and how many events or people a reason names.
MOST, NAMED = 24, 3


@router.get("/document/alike")
def alike(id: str) -> dict:
    """What to compare with this document or this detail, and the details of it."""
    clippings = load_clippings()
    media = clippings[id]["media"] if id in clippings else id
    by_hand = read_by_hand()

    def read(tree: sqlite3.Connection) -> dict | None:
        if not tree.execute("SELECT 1 FROM media WHERE id = ?", (media,)).fetchone():
            return None
        found = read_alike(tree, media, by_hand)
        wanted = [media, *found]
        captions = load_captions(tree, wanted)
        rows = tree.execute(
            "SELECT id, title, path FROM media"
            " WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(wanted),),
        ).fetchall()
        documents = {one["id"]: entitle(one, captions) for one in describe_all(rows)}
        cut = defaultdict(list)
        for key, one in clippings.items():
            if key != id and one["media"] in documents:
                cut[one["media"]].append(cut_from(documents[one["media"]], key, one))
        # A signature is first compared with another one, of its document to begin with.
        same = {"tie": "document", "lead": False, "what": "", "register": False}
        near = cut.pop(media, []) if id in clippings else []
        details = [detail | {"why": same | {"people": []}} for detail in near] + [
            detail | {"why": why}
            for key, why in found.items()
            if id in clippings
            for detail in cut[key]
        ]
        return {
            "alike": (
                details + [documents[key] | {"why": why} for key, why in found.items()]
            )[:MOST],
            "details": cut.get(media, []),
        }

    return ask_tree(read, None, UNKNOWN)


def read_alike(
    tree: sqlite3.Connection, media: str, by_hand: Mapping[str, str] | None = None
) -> dict[str, dict]:
    """The documents tied to this one, the closest first, each with its reason."""
    known = people_of_records(tree)
    single = single_records(tree, *known)
    sure, leads = (of_documents(tree, said, single) for said in _ties(tree, known))
    # What a citation of the document itself says is only where it comes from.
    for key, source in tree.execute(
        "SELECT media, source FROM citation_link JOIN citation"
        " ON citation.id = citation WHERE media IS NOT NULL"
    ):
        sure[key].add(("source", source))
    kinds = read_kinds(tree) | (by_hand or {})
    mine, maybe = sure[media], sure[media] | leads[media]
    reasons = {}
    for key, kind in kinds.items():
        # A photo says nothing beside a record, nor a record beside a photo.
        if key == media or (kind == "photo") != (kinds.get(media) == "photo"):
            continue
        sure_tie = mine & sure[key]
        for lead, shared in (
            (False, {one for one in sure_tie if one[0] != "source"}),
            (
                True,
                {one for one in maybe & (sure[key] | leads[key]) if one[0] != "source"},
            ),
            (False, sure_tie),
        ):
            if shared:
                tie = min((tie for tie, _ in shared), key=TIES.index)
                reasons[key] = tie, lead, sorted(one for of, one in shared if of == tie)
                break

    def far(key: str) -> tuple:
        """A lead comes after all that is sure, but before what only shares a source."""
        tie, lead, same = reasons[key]
        return tie == "source", lead, TIES.index(tie), -len(same), key

    say = _Words(tree, known, single)
    return {key: say.why(*reasons[key]) for key in sorted(reasons, key=far)[:MOST]}


def _ties(
    tree: sqlite3.Connection, known: tuple[Mapping[Record, set[str]], ...]
) -> list[dict[Record, set[Record]]]:
    """What each record of the tree is about, and what it may be about."""
    sure, leads = found = [
        defaultdict(
            set,
            {
                record: {("person", one) for one in people}
                for record, people in said.items()
            },
        )
        for said in known
    ]
    for (key,) in tree.execute("SELECT id FROM family"):
        sure["family", key].add(("family", key))
    # An act that says whose child somebody is speaks of the couple.
    for key, family in tree.execute("SELECT id, family FROM child"):
        said = sure if ("child", key) in known[0] else leads
        said["child", key].add(("family", family))
    for key, kept in tree.execute("SELECT id, proof <> 'candidat' FROM event"):
        (sure if kept else leads)["event", key].add(("event", key))
    for key, family in tree.execute(
        "SELECT event, family FROM participant WHERE family IS NOT NULL"
    ):
        said = sure if ("event", key) in sure[("event", key)] else leads
        said["event", key].add(("family", family))
    for key, source in tree.execute("SELECT id, source FROM citation"):
        sure["citation", key].add(("source", source))
    for (key,) in tree.execute("SELECT id FROM source"):
        sure["source", key].add(("source", key))
    return found


class _Words:
    """What a reason names, for the page to say it."""

    def __init__(self, tree: sqlite3.Connection, known: tuple, single: set[str]):
        self.tree, self.known, self.single = tree, known, single
        self.people = read_people(tree)

    def why(self, tie: str, lead: bool, same: list[str]) -> dict:
        people, what = same, ""
        if tie in ("event", "family"):
            both = (said.get((tie, same[0]), ()) for said in self.known)
            people = [person for some in both for person in sorted(some)]
        if tie == "event":
            what = self._one("SELECT type FROM event WHERE id = ?", same[0])
        if tie == "source":
            what = self._one("SELECT title FROM source WHERE id = ?", same[0])
            people = ()
        return {
            "tie": tie,
            "lead": lead,
            "what": what,
            # A register, whose pages differ: nothing says that it is the same one.
            "register": tie == "source" and same[0] not in self.single,
            "people": [self.people[one] for one in [*dict.fromkeys(people)][:NAMED]],
        }

    def _one(self, query: str, key: str) -> str:
        return short(self.tree.execute(query, (key,)).fetchone()[0])
