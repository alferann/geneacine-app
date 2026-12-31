"""Somebody known whom a search tied to the family, by a path that goes out of the tree.

A known person is never found by their name: it takes a path, link by link, and each one
is read again like those of the tree (asking.py, deciding.py). Nothing of it goes in the
tree: it is a lead, kept in application.sqlite with the last person of the tree that it
starts from. The part that is in the tree is not taken from the search: it is found in
the tree each time, on links that hold. Without them, nothing is told any more.
"""

import json
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import closing
from typing import NamedTuple

from .application import open_application
from .chronology import Tie
from .news import now
from .proposal import Bad, line
from .remarkable import Fact, Family, Found, Named, Piece
from .research import called
from .tree import data_folder

KIN = "parente"
# How many links out of the tree: beyond, nobody would check them all.
LONGEST_PATH = 20
# What they are known for, with their years.
LONGEST_KNOWN = 120
FIELDS = {"connu", "personnes", "actes", "filiations"}
# Of what the reader is asked, beside the links.
KNOWN = "personne connue"
WHY = "Une parenté avec une personne connue"
NO_PATH = (
    "« filiations » : un seul chemin, sans trou ni détour, d’une seule personne de"
    " l’arbre (« numero ») à la personne connue ; il remonte, puis il descend"
)


class Step(NamedTuple):
    """From somebody to the next one, away from the tree."""

    link: int  # its place in « filiations »
    name: str  # of the next one, as the search calls them
    up: bool  # to a parent


# What a search hands in


def read_lead(said: dict) -> dict:
    """The name of who is known, and a lot with the path and what they are known for.
    Its form is checked as that of any lot, once `without_known()`."""
    if not isinstance(said, dict) or said.keys() != FIELDS:
        raise Bad(f"« parente » : {', '.join(sorted(FIELDS))}, et rien d’autre")
    known, people = said["connu"], said["personnes"]
    if not isinstance(known, dict) or known.keys() != {"personne", "pour"}:
        raise Bad("« connu » : « personne » et « pour »")
    name, why = line()(known["personne"]), line(LONGEST_KNOWN)(known["pour"])
    if not isinstance(people, dict) or not isinstance(people.get(name), dict):
        raise Bad(f"« {name} » n’est pas dans « personnes »")
    fact = {"personne": name, "type": KNOWN, "description": why, "preuve": "prouve"}
    # What says who they are is what says that they are there.
    fact["actes"] = people[name].get("actes")
    lot = {part: said[part] for part in ("personnes", "actes", "filiations")}
    return {"connu": name, "lot": lot | {"pourquoi": WHY, "faits": [fact]}}


def without_known(lot: dict) -> dict:
    """What a lot of the tree can say."""
    return {name: value for name, value in lot.items() if name != "faits"}


def find_path(lot: dict, known: str) -> tuple[str, list[Step]]:
    """The number of who it starts from in the tree, and each step from there."""
    people = {called(name): one for name, one in lot["personnes"].items()}
    left = [
        (at, called(one["enfant"]), called(one["parent"]))
        for at, one in enumerate(lot["filiations"])
    ]
    if len(left) > LONGEST_PATH:
        raise Bad(f"{LONGEST_PATH} filiations au plus jusqu’à la personne connue")
    if any(one["preuve"] not in ("prouve", "probable") for one in lot["filiations"]):
        raise Bad("chaque filiation du chemin est « prouve » ou « probable »")
    here, steps = known, []
    while left:
        beside = [one for one in left if here in one[1:]]
        if len(beside) != 1:
            raise Bad(NO_PATH)
        left.remove(beside[0])
        at, child, parent = beside[0]
        steps.append(Step(at, here, here == parent))
        here = child if here == parent else parent
    steps.reverse()
    ways = [one.up for one in steps]
    if (
        not steps
        or {here, *(one.name for one in steps)} != people.keys()
        or [name for name, one in people.items() if "numero" in one] != [here]
        or ways != sorted(ways, reverse=True)
    ):
        raise Bad(NO_PATH)
    return people[here]["numero"], steps


def keep_lead(base: sqlite3.Connection, research: int, said: dict) -> None:
    """In place of the one of its last start, unless the user removed the search."""
    base.execute(
        "INSERT OR REPLACE INTO kinship (research, made_at, said)"
        " SELECT id, ?, ? FROM research WHERE id = ? AND state = 'a_relire'",
        (now(), json.dumps(said, ensure_ascii=False), research),
    )


def read_leads() -> dict[str, dict]:
    """By the number of their search."""
    data = data_folder()
    # Opening it would create it.
    if not (data / "application.sqlite").exists():
        return {}
    with closing(open_application(data)) as base:
        rows = base.execute("SELECT research, said FROM kinship ORDER BY research")
        return {str(number): json.loads(said) for number, said in rows}


# What the fan tells of it


def find_kin(family: Family) -> tuple[Found, int]:
    """Those whose path holds, all the way from the one at the centre; and how many
    others there are."""
    told = [_tell(family, *one) for one in read_leads().items()]
    facts = [one for one in told if one]
    return (0, facts), len(told) - len(facts)


def _tell(family: Family, number: str, said: dict) -> Fact | None:
    start, outside = said["from"], said["steps"]
    # Recentring on the start must not turn its descendants into cousins by
    # climbing to a parent and coming straight back down through the centre.
    if start == family.centre:
        return None
    first = outside[0]
    # The tree has since a parent of its own there: the same, or another one.
    if first["up"] and (
        start not in family.fan or first["role"] in family.above.get(start, {})
    ):
        return None
    down = _climb(family, start, family.fan)
    if down is None:
        return None
    # The last one on the fan: the bubble is theirs.
    person = down[-1].other if down else start
    up = _climb(family, family.centre, {person})
    if up is None:
        return None
    steps = [_step(family.centre, None, 0)]
    steps += [_step(tie.other, "parent", tie.rank) for tie in up]
    steps += [_step(tie.one, "enfant", tie.rank) for tie in reversed(down)]
    steps += [
        {
            "person": None,
            "name": one["name"],
            "as": "parent" if one["up"] else "enfant",
            "proof": one["proof"],
            "source": one["source"],
        }
        for one in outside
    ]
    ups = sum(one["as"] == "parent" for one in steps)
    downs = len(steps) - 1 - ups
    known, centre = {"said": said["known"]["name"]}, Named(family.centre)
    if downs:
        top = steps[ups]
        shared = Named(top["person"]) if top["person"] else {"said": top["name"]}
        title = [f"Parenté au {ups + downs}e degré avec ", known]
        some = f"{ups} génération{'s' * (ups > 1)} d’un côté, {downs} de l’autre"
        told = [centre, " et ", known, " ont un ancêtre en commun, ", shared]
        told.append(f" : {some}.")
    else:
        title = ["Descend de ", known]
        told = [known, " est un ancêtre de ", centre, f", {ups} générations plus haut."]
    path = {"steps": steps, "published": said["published"], "known": said["known"]}
    lit = [family.centre, *(tie.other for tie in up)]
    return Fact(
        person,
        title,
        told,
        [],
        size=1 / (ups + downs),
        other=number,
        people=[one for one in lit if one != person],
        path=path,
    )


def tell_known(path: dict) -> list[Piece]:
    """The second sentence: who they are, and what the path is worth."""
    source = "D’après une généalogie publiée. " * path["published"]
    return [
        *({"said": path["known"]["name"]}, " : « ", {"said": path["known"]["for"]}),
        f" ». {source}Ce qui sort de l’arbre est une piste : rien n’y est ajouté.",
    ]


def proofs_of(path: dict) -> Iterator[str]:
    """Of each link, and of who is at the end."""
    yield from (one["proof"] for one in path["steps"])
    yield path["known"]["proof"]


def _step(person: str, how: str | None, rank: int) -> dict:
    proof = ("prouve", "connu", "probable")[rank]
    return {"person": person, "name": None, "as": how, "proof": proof, "source": None}


def _climb(family: Family, start: str, goals: Collection[str]) -> list[Tie] | None:
    """The shortest way up to one of them, on links that hold. Not through the one at
    the centre: their descendants are no cousins."""
    ways: dict[str, list[Tie]] = {start: []}
    # Those added on the way are gone through too.
    for one in (waiting := [start]):
        if one in goals:
            return ways[one]
        if one == family.centre != start:
            return None
        for tie in family.above.get(one, {}).values():
            if tie.other not in ways:
                ways[tie.other] = [*ways[one], tie]
                waiting.append(tie.other)
    return None
