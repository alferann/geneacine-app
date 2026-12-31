"""All that the tree says of somebody, for their panel."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterator
from datetime import date as Day
from functools import cache
from itertools import chain, islice

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import dates, living
from .ancestry import (
    CUT,
    DEATHS,
    PROOFS,
    RELATIONS,
    answer,
    best_parents,
    read_people,
    short,
)
from .documents import describe
from .records import COLUMNS

router = APIRouter(prefix="/api")

# What happens once in a life: two of them are two versions of the same fact.
ONCE = ("Birth", "Baptism", "Christening", *DEATHS)
THEIRS = ("Primary", "Family", "Bride", "Groom")
SIDES = ("father", "mother")
PATHS = 20
# Documents, or people, times events: no life has as many, but a trapped file could.
SHOWN = 10_000
# Characters: the same long note can be under each of many sources.
LONGEST_NOTES = 1_000_000


@router.get("/person")
def person(id: str) -> JSONResponse:
    return answer(lambda tree: read_person(tree, id))


def read_person(
    tree: sqlite3.Connection,
    key: str,
    today: Day | None = None,
    *,
    masked: Collection[str] = (),
) -> dict | None:
    """None when nobody has this identifier.

    What is only a candidate is in `leads`, never with the rest. The events that are
    `masked` are the last undated ones: the order of the others says nothing of them.
    """
    people = read_people(tree)
    if key not in people:
        return None
    you = tree.execute("SELECT (SELECT root FROM tree)").fetchone()[0]
    ties = Ties(tree)
    events = _read_events(tree, key, people)
    owners = owners_of(tree, key, events)
    documents, sources, notes = _read_evidence(tree, owners, events, ties.guessed)
    known = [e for e in events if e["proof"] != "candidat"]
    life, undated = _in_order([e for e in known if e["id"] not in masked])
    undated += [_shown(e) for e in known if e["id"] in masked]
    (private,) = tree.execute(
        "SELECT private FROM person WHERE id = ?", (key,)
    ).fetchone()
    names = tree.execute(
        "SELECT type, trim(given || ' ' || trim(prefix || ' ' || surname)) AS name,"
        " nick FROM name WHERE person = ? ORDER BY position, id",
        (key,),
    ).fetchall()
    return people[key] | {
        # Without somebody at the centre of the tree, nobody is related to "you".
        "rooted": you is not None,
        "names": [
            {"type": short(name["type"]), "name": short(name["name"])}
            for name in names[1:]
            if name["name"]
        ],
        "private": bool(private),
        "nick": short(next((name["nick"] for name in names if name["nick"]), "")),
        "presumed": _presume(tree, key, people, today),
        "kin": _kin(ties, you, key),
        "paths": _paths(ties.parents, you, key, people),
        "events": life,
        "undated": undated,
        "documents": documents,
        "frames": _read_frames(tree, key),
        "family": _read_family(tree, key, people, ties),
        "sources": sources,
        "notes": notes,
        "leads": {
            "events": [_shown(e) for e in events if e["proof"] == "candidat"],
            "people": _read_leads(key, people, ties),
        },
    }


def _read_frames(tree: sqlite3.Connection, key: str) -> list[dict]:
    """Where they are in the pictures, in percent. Their portrait is the first."""
    return [
        dict(row)
        for row in tree.execute(
            # Each picture once: the frame of the portrait, or else any other.
            "SELECT media, max(portrait) AS portrait, x1, y1, x2, y2 FROM media_link"
            " WHERE person = ? AND x1 IS NOT NULL"
            " GROUP BY media ORDER BY portrait DESC, media LIMIT ?",
            (key, SHOWN),
        )
    ]


# Their life


def _theirs(event: dict) -> bool:
    """Not only attended, as a witness or a priest."""
    return event["role"] in THEIRS


def _once(event: dict) -> bool:
    return event["type"] in ONCE and _theirs(event)


def _read_events(tree: sqlite3.Connection, key: str, people: dict) -> list[dict]:
    """Those of their own, of their couples, and those they only attended."""
    links = tree.execute(
        "SELECT event, role FROM participant WHERE person = :key OR family IN"
        " (SELECT id FROM family WHERE :key IN (father, mother))"
        " ORDER BY person IS NULL, position, id",
        {"key": key},
    ).fetchall()
    roles: dict[str, str] = {}
    # A wedding stays theirs when they are also noted as a witness.
    for link in sorted(links, key=lambda link: not _theirs(link)):
        roles.setdefault(link["event"], link["role"])
    read = _rows(
        tree,
        "SELECT event.id, event.type, date, date_min, date_max,"  # noqa: S608
        f" {CUT.format('label')} AS place, description, proof FROM event"
        " LEFT JOIN place ON place.id = event.place"
        " WHERE event.id IN (SELECT value FROM json_each(?))",
        roles,
    )
    events = {
        event["id"]: event
        | {
            "type": short(event["type"]),
            "place": short(event["place"] or ""),
            "role": roles[event["id"]],
            "people": [],
            "documents": [],
        }
        for event in read
    }
    # In the order that the links give.
    found = {event: events[event] for event in roles}
    seen = set()
    for row in tree.execute(
        "SELECT event, role, person, father, mother FROM participant"
        " LEFT JOIN family ON family.id = participant.family"
        " WHERE event IN (SELECT value FROM json_each(?)) ORDER BY participant.id",
        (json.dumps(list(found)),),
    ):
        for other in filter(None, (row["person"], row["father"], row["mother"])):
            # Many trees give a wedding to the couple and again to each of the two.
            one = row["event"], other, _theirs(row) or row["role"]
            if other != key and one not in seen and len(seen) < SHOWN:
                seen.add(one)
                role = {"role": short(row["role"])}
                found[row["event"]]["people"].append(people[other] | role)
    return list(found.values())


def _in_order(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """As they were lived, then those that nothing dates.

    The versions of one fact stay together, the best proved first.
    """
    facts = defaultdict(list)
    for event in events:
        facts[event["type"], "" if _once(event) else event["id"]].append(event)
    for versions in facts.values():
        versions.sort(key=lambda event: PROOFS.index(event["proof"]))
    ends = [facts[kind, ""][0]["date_max"] for kind in DEATHS if (kind, "") in facts]
    # The last day they can have died on.
    gone = next(filter(None, ends), "9999")

    def when(versions: list[dict]) -> tuple[int, str]:
        """Birth, life, death, then what came after, each in the order of the days."""
        best = versions[0]
        kind, first, last = best["type"], best["date_min"], best["date_max"]
        if _once(best) and kind == "Birth":
            return 0, ""
        if _once(best) and kind in DEATHS:
            return 2, str([*DEATHS].index(kind))
        # What has a date but no day is late; a baptism, early.
        day = first or last or ("" if _once(best) else "9999")
        if first and last and json.loads(best["date"])["kind"] != "span":
            # A vague date goes to its middle: "about 1850" allows twenty years.
            days = [Day.fromisoformat(end).toordinal() for end in (first, last)]
            day = Day.fromordinal(sum(days) // 2).isoformat()
        after = (first or "") > gone or (kind == "Probate" and _theirs(best))
        return 3 if after else 1, day

    life, undated = [], []
    for versions in sorted(facts.values(), key=when):
        for event in versions:
            shown = _shown(event)
            if clash(versions[0], event):
                shown["other"] = True
            (life if shown["date"] or _once(event) else undated).append(shown)
    return life, undated


def clash(best: dict, event: dict) -> bool:
    """Whether they cannot both be true: other days, or another place."""
    apart = any(
        one["date_max"] and other["date_min"] and one["date_max"] < other["date_min"]
        for one, other in ((best, event), (event, best))
    )
    # "Ain, France" may well be "Valbrume, Ain, France", less precisely.
    one, other = (
        {part.strip().casefold() for part in place.split(",")} - {""}
        for place in (best["place"], event["place"])
    )
    return apart or not (one <= other or other <= one)


def _shown(event: dict) -> dict:
    kept = ("id", "type", "place", "description", "proof", "role", "people")
    date = dates.say(json.loads(event["date"])) if event["date"] else ""
    return {name: event[name] for name in (*kept, "documents")} | {"date": date}


def _presume(
    tree: sqlite3.Connection, key: str, people: dict, today: Day | None
) -> dict | None:
    """Whether they may be alive, and why. Null when their death is recorded."""
    verdict = living.presume(tree, today)[key]
    if verdict.rule == "death":
        return None
    event = tree.execute(
        "SELECT type FROM event WHERE id = ?", (verdict.event,)
    ).fetchone()
    return {
        "living": verdict.living,
        "rule": verdict.rule,
        "born_by": verdict.born_by and dates.say(_exact(verdict.born_by)),
        "event": event and event["type"],
        "through": [people[one] for one in verdict.through],
        "conflict": verdict.conflict,
    }


def _exact(day: str) -> dict:
    return {"kind": "exact", "start": day}


# Their relatives


class Ties:
    """Who is the child of whom. A candidate is only in `leads`.

    Without the `private` ones, what the confidential couples say is left out.
    """

    def __init__(self, tree: sqlite3.Connection, *, private: bool = True):
        self.leads: list[dict] = []
        # The links of each child, and those of each parent.
        self.above, self.below = defaultdict(list), defaultdict(list)
        # The parents that each child has, but not by birth.
        self.not_born = defaultdict(set)
        kept = set()
        for row in tree.execute(
            "SELECT child.id, person AS child, family, 'father' AS role,"
            " father AS parent, father_relation AS relation, father_proof AS proof,"
            " child.position FROM child JOIN family ON family.id = child.family"
            " WHERE father IS NOT NULL AND (:private OR NOT family.private)"
            " UNION ALL"
            " SELECT child.id, person, family, 'mother', mother, mother_relation,"
            " mother_proof, child.position"
            " FROM child JOIN family ON family.id = child.family"
            " WHERE mother IS NOT NULL AND (:private OR NOT family.private)"
            " ORDER BY family, position, role",
            {"private": private},
        ):
            link = dict(row)
            if link["proof"] == "candidat":
                self.leads.append(link)
            else:
                kept.add(link["id"])
                self.above[link["child"]].append(link)
                self.below[link["parent"]].append(link)
                if RELATIONS.get(link["relation"], 1):
                    self.not_born[link["child"]].add(link["parent"])
        # The ancestry, then the best of those who adopted each child.
        links = [
            (one["child"], one["role"], one["parent"], one["relation"], one["proof"])
            for group in self.above.values()
            for one in group
        ]
        self.parents = best_parents(links)
        self.adopters = best_parents(links, {"Adopted": RELATIONS["Adopted"]})
        # The rows of `child` that give nobody but candidates.
        self.guessed = {link["id"] for link in self.leads} - kept
        # A family without parents only says that its children are brothers and sisters:
        # it stands for the parents that nobody knows.
        for child, family, position in tree.execute(
            "SELECT person, family, child.position FROM child"
            " JOIN family ON family.id = child.family"
            " WHERE father IS NULL AND mother IS NULL"
            " AND 'candidat' NOT IN (father_proof, mother_proof)"
            " AND (:private OR NOT family.private)"
            " ORDER BY family, child.position",
            {"private": private},
        ):
            unknown = ("family", family)  # never the identifier of a person
            self.parents.setdefault(child, {})[unknown] = {"person": unknown}
            self.below[unknown].append(
                {"child": child, "family": family, "position": position}
            )

    def born_to(self, key: str) -> dict[str, str]:
        links = self.parents.get(key, {}).items()
        return {role: one["person"] for role, one in links if "adopted" not in one}

    def homes(self, key: str) -> set[str]:
        """Their parents by birth, even unknown, and those who adopted them."""
        adopters = self.adopters.get(key, {}).values()
        return {*self.born_to(key).values()} | {one["person"] for one in adopters}


def _read_leads(key: str, people: dict, ties: Ties) -> list[dict]:
    """Each only once, even when several families propose them."""
    found = {}
    for link in ties.leads:
        if link["child"] == key:
            found[link["parent"], link["role"]] = None
        if link["parent"] == key:
            found[link["child"], "child"] = None
    return [people[other] | {"as": role} for other, role in found]


def _read_family(
    tree: sqlite3.Connection, key: str, people: dict, ties: Ties
) -> dict[str, list]:
    def shown(link: dict, who: str) -> dict:
        said = {name: link[name] for name in ("relation", "proof", "role")}
        return people[link[who]] | said

    def rank(link: dict) -> tuple:
        relation = RELATIONS.get(link["relation"], len(RELATIONS))
        return link["role"], relation, PROOFS.index(link["proof"]), link["parent"]

    parents: dict[tuple, dict] = {}
    for link in sorted(ties.above[key], key=rank):
        # The same father, in one family for each of his wives.
        parents.setdefault((link["role"], link["parent"]), shown(link, "parent"))

    children = defaultdict(dict)
    for link in ties.below[key]:
        children[link["family"]].setdefault(link["child"], shown(link, "child"))
    unions = [
        {
            "type": family["type"],
            "partner": people.get(family["partner"]),
            "children": [*children[family["id"]].values()],
        }
        for family in tree.execute(
            "SELECT family.id, family.type,"
            " CASE :key WHEN father THEN mother ELSE father END AS partner"
            " FROM family WHERE :key IN (father, mother)"
            " ORDER BY (SELECT min(date_min) FROM participant JOIN event"
            " ON event.id = participant.event WHERE family = family.id"
            " AND proof <> 'candidat') NULLS LAST, family.id",
            {"key": key},
        )
    ]
    return {
        "parents": [*parents.values()],
        "siblings": _read_siblings(key, people, ties),
        "unions": [one for one in unions if one["partner"] or one["children"]],
    }


def _read_siblings(key: str, people: dict, ties: Ties) -> list[dict]:
    """Those of the same families, then the other children of the same parents."""
    families = {link["family"] for link in ties.above[key]}
    links = [link for parent in ties.homes(key) for link in ties.below[parent]]
    links.sort(
        key=lambda one: (one["family"] not in families, one["family"], one["position"])
    )
    found: dict[str, dict | None] = {}
    for link in links:
        if link["child"] not in found:
            found[link["child"]] = _sibling(ties, key, link["child"])
    return [people[one] | how for one, how in found.items() if how and one != key]


def _sibling(ties: Ties, one: str, other: str) -> dict | None:
    """How they are brother and sister. None when they share no parent.

    Only the parents that the ancestry keeps count, not the other versions, nor a
    guardian or a foster family.
    """
    ours, theirs = ties.born_to(one), ties.born_to(other)
    if {*ours.values()} & {*theirs.values()}:
        return {
            "half": _apart(ties, one, theirs) or _apart(ties, other, ours),
            "adopted": False,
        }
    if ties.homes(one) & ties.homes(other):
        return {"half": False, "adopted": True}
    return None


def _apart(ties: Ties, key: str, others: dict[str, str]) -> bool:
    """Whether one of these parents is known not to be theirs by birth."""
    born = ties.born_to(key)
    return any(
        parent not in born.values() and (role in born or parent in ties.not_born[key])
        for role, parent in others.items()
    )


def _above(key: str, *maps: dict[str, dict]) -> dict[str, dict]:
    """Each ancestor, and the person: how far, and through which parent."""
    found = {key: {"far": 0, "side": None, "adopted": False}}
    keys = [key]
    for one in keys:
        for role, link in chain(*(parents.get(one, {}).items() for parents in maps)):
            if link["person"] not in found:
                keys.append(link["person"])
                found[link["person"]] = {
                    "far": found[one]["far"] + 1,
                    "side": found[one]["side"] or (role if role in SIDES else None),
                    "adopted": found[one]["adopted"] or "adopted" in link,
                }
    return found


def told_kin(tree: sqlite3.Connection, key: str) -> dict | None:
    """How they are related to you, for a search: not through a confidential couple."""
    you = tree.execute("SELECT (SELECT root FROM tree)").fetchone()[0]
    return _kin(Ties(tree, private=False), you, key)


def _kin(ties: Ties, you: str | None, key: str) -> dict | None:
    """From you up to the closest common ancestor, then down to them.

    Through those who adopted somebody only when nothing else links you.
    """
    if you is None:
        return None
    for maps in ((ties.parents,), (ties.parents, ties.adopters)):
        mine, theirs = _above(you, *maps), _above(key, *maps)
        common = [
            (mine[one]["far"] + theirs[one]["far"], mine[one]["far"], one)
            for one in mine.keys() & theirs.keys()
        ]
        if common:
            break
    else:
        return None
    _, up, one = min(common)
    down = theirs[one]["far"]
    kin = {
        "up": up,
        "down": down,
        "side": mine[one]["side"],
        "adopted": mine[one]["adopted"] or theirs[one]["adopted"],
        "half": False,
    }
    return kin | (_sibling(ties, you, key) or {}) if up == down == 1 else kin


def _paths(parents: dict, you: str | None, key: str, people: dict) -> dict:
    """Every way down from them to you, the first of them written in full."""
    children = defaultdict(list)
    # Through your own ancestors only: whatever the step, it leads to you.
    for child in _above(you, parents) if you else ():
        for link in parents.get(child, {}).values():
            children[link["person"]].append(child)

    @cache
    def count(one: str) -> int:
        return 1 if one == you else sum(map(count, children[one]))

    def ways(one: str) -> Iterator[list[str]]:
        if one == you:
            yield [one]
        for child in children[one] if one != you else ():
            for rest in ways(child):
                yield [one, *rest]

    shown = [[people[one] for one in way] for way in islice(ways(key), PATHS)]
    return {"count": count(key), "shown": sorted(shown, key=len)}


# What says so


def owners_of(
    tree: sqlite3.Connection, key: str, events: list[dict]
) -> dict[str, list]:
    """The records that say something of them, by table."""

    def keys(query: str) -> list:
        return [row[0] for row in tree.execute(query, {"key": key})]

    return {
        "person": [key],
        "name": keys("SELECT id FROM name WHERE person = :key"),
        "child": keys("SELECT id FROM child WHERE person = :key"),
        "family": keys("SELECT id FROM family WHERE :key IN (father, mother)"),
        "event": [event["id"] for event in events],
    }


def linked_to(tree: sqlite3.Connection, kind: str, owners: dict[str, list]) -> dict:
    """The citations, notes or documents of these records, each with its owners."""
    found: dict[str, list[tuple]] = {}
    for owner, keys in owners.items():
        if owner in COLUMNS[f"{kind}_link"]:
            # The names of the columns come from the code.
            for row in tree.execute(
                f"SELECT {kind}, {owner} FROM {kind}_link WHERE {owner} IN"  # noqa: S608
                " (SELECT value FROM json_each(?)) ORDER BY position, id",
                (json.dumps(keys),),
            ):
                found.setdefault(row[0], []).append((owner, row[1]))
    return found


def _rows(tree: sqlite3.Connection, query: str, keys: dict | list) -> list[dict]:
    return [dict(row) for row in tree.execute(query, (json.dumps(list(keys)),))]


def _read_evidence(
    tree: sqlite3.Connection,
    owners: dict[str, list],
    events: list[dict],
    guessed: set[int],
) -> tuple[list, list, list]:
    """Their own documents, their sources and their notes. Events get theirs.

    `guessed` are the links to parents that are only candidates.
    """
    cited = linked_to(tree, "citation", owners)
    citations = _rows(
        tree,
        "SELECT id, source, page, confidence, date, attributes FROM citation"
        " WHERE id IN (SELECT value FROM json_each(?))",
        cited,
    )
    of_source = [one["source"] for one in citations]
    media = linked_to(
        tree, "media", owners | {"citation": [*cited], "source": of_source}
    )
    found = {
        row["id"]: describe(row)
        for row in _rows(
            tree,
            "SELECT id, title, path FROM media"
            " WHERE id IN (SELECT value FROM json_each(?))",
            media,
        )
    }
    shown = defaultdict(dict)  # by owner, each document once
    pairs = (
        (owner, key)
        for key, places in media.items()
        for place in places
        # What a citation shows, it shows for all that it is about.
        for owner in (place, *(cited[place[1]] if place[0] == "citation" else ()))
    )
    for owner, key in islice(pairs, SHOWN):
        shown[owner][key] = found[key]

    types = {event["id"]: event["type"] for event in events}
    leads = {("child", key) for key in guessed}
    for event in events:
        event["documents"] = [*shown[("event", event["id"])].values()]
        if event["proof"] == "candidat":
            leads.add(("event", event["id"]))
    own = {}
    for owner in ("person", "name", "child", "family"):
        for key in owners[owner]:
            if (owner, key) not in leads:
                own |= shown[(owner, key)]

    def about(places: list[tuple]) -> list[dict]:
        said = {}  # each once, in this order
        for place in places:
            owner, key = place
            said[types[key] if owner == "event" else owner, place in leads] = None
        return [
            {"what": what} | ({"lead": True} if lead else {}) for what, lead in said
        ]

    sources = {
        row["id"]: row
        | {
            "attributes": json.loads(row["attributes"]),
            "documents": [*shown[("source", row["id"])].values()],
            "repositories": [],
            "notes": [],
            "citations": [],
        }
        for row in _rows(
            tree,
            "SELECT id, title, author, publication, attributes FROM source"
            " WHERE id IN (SELECT value FROM json_each(?)) ORDER BY title, id",
            of_source,
        )
    }
    for row in _rows(
        tree,
        f"SELECT source, {CUT.format('name')} AS name, call_number"  # noqa: S608
        " FROM source_repository"
        " JOIN repository ON repository.id = repository"
        " WHERE source IN (SELECT value FROM json_each(?)) ORDER BY position",
        of_source,
    ):
        row["name"] = short(row["name"])
        sources[row.pop("source")]["repositories"].append(row)
    by_id = {one["id"]: one for one in citations}
    for key in cited:
        one = by_id[key]
        sources[one["source"]]["citations"].append(
            {
                "page": one["page"],
                "date": dates.say(json.loads(one["date"])) if one["date"] else "",
                "attributes": json.loads(one["attributes"]),
                "doubtful": one["confidence"] < 2,
                "about": about(cited[key]),
                "documents": [*shown[("citation", key)].values()],
            }
        )

    noted = linked_to(tree, "note", owners | {"citation": [*cited]})
    # Each source has its own order. Limit the links before fetching the texts,
    # and read each note just once even when many sources share it.
    on_sources = tree.execute(
        "SELECT source, note FROM note_link"
        " WHERE source IN (SELECT value FROM json_each(?))"
        " GROUP BY source, note ORDER BY min(position), min(id) LIMIT ?",
        (json.dumps(list(sources)), SHOWN),
    ).fetchall()
    by_note = {
        row.pop("id"): row
        for row in _rows(
            tree,
            "SELECT id, type, text, preformatted, private FROM note"
            " WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
            [*noted, *(key for _, key in on_sources)],
        )
    }
    notes = [
        note | {"about": about(noted[key])}
        for key, note in by_note.items()
        if key in noted
    ]
    left = LONGEST_NOTES
    for source, key in on_sources:
        note = by_note[key]
        if len(note["text"]) <= left:
            left -= len(note["text"])
            note["type"] = short(note["type"])
            sources[source]["notes"].append(note)
    return [*own.values()], [*sources.values()], notes
