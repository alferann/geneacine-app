"""What the user corrects by hand: a father, a mother, a couple, a child.

A parent is a link of this child, not of the whole family: a child who gets another
father goes to the family of the new couple, and leaves the one they were in to their
brothers and sisters. The parent that was not touched keeps their label, and the
records and the notes attached to the link stay with it.

Each writing route says first what it would do, with `preview`: it does it, tells what
changes elsewhere, and keeps nothing.
"""

import sqlite3
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from .ancestry import RELATIONS, read_people
from .checking import full_name, refuse_impossible, save
from .person import SIDES
from .proposal import drop_if_empty, is_lead, join_links
from .records import OWNED, insert
from .saving import (
    CHANGED,
    NO_PERSON,
    Refused,
    holds,
    read_marked,
    update,
    version_of,
)
from .tree import new_id
from .typed import NAME, NAMELESS, one_line

router = APIRouter(prefix="/api/edit")

CALLED = {"father": "père", "mother": "mère"}
WRONG_SEX = {"father": "F", "mother": "M"}
NUMBERS = dict(enumerate("deux trois quatre cinq six sept huit neuf dix".split(), 2))

NO_LINK = "Ce lien n’est plus dans l’arbre, ou plus sur cette fiche."
NO_COUPLE = "Ce couple n’est plus dans l’arbre, ou plus sur cette fiche."
SAME_COUPLE = "Ces deux personnes forment déjà un couple dans l’arbre."
ALONE = "Une personne ne peut pas former un couple avec elle-même."
HELD = (
    "Ce couple a encore un enfant ou un événement : retirez d’abord ce lien ou cet"
    " événement."
)
LEAD = "Une piste ne se remplace pas : retirez-la, ou ajoutez l’autre parent."
BOTH = "La même personne ne peut pas être à la fois le père et la mère."
FREED = (
    "Un acte est attaché à ce lien, et l’une de ces personnes est confidentielle : sans"
    " lui, une IA pourra lire cet acte. S’il la nomme, laissez ce lien."
)
UNPROVED = "« Prouvé » demande un acte déjà attaché à ce lien."


class Somebody(BaseModel):
    """Of the tree by their number, or somebody new by their name."""

    id: str | None = None
    given: str = ""
    call: str = ""
    prefix: str = ""
    surname: str = ""
    sex: Literal["F", "M", "X", "U"] = "U"


class LinkSaid(BaseModel):
    # Whose form it is, and the `links` that it showed.
    person: str
    version: str
    who: Somebody
    confirmed: list[str] = []


class ParentSaid(LinkSaid):
    role: Literal["father", "mother"]
    # The one that is replaced. With the same parent, only its label changes.
    link: int | None = None
    # "connu" is what the user knows; "prouve", what a record of this link says.
    proof: Literal["connu", "prouve", "sans_source"] = "sans_source"


class ChildSaid(LinkSaid):
    # Their couple. Without it, nobody knows the other parent.
    family: str | None = None
    # The parents that the user knows to be so, by their numbers.
    known: list[str] = []


# What the form shows


def read_links(tree: sqlite3.Connection, person: str) -> dict:
    """Every parent and every couple, leads too: each link has its label."""
    people = read_people(tree)
    above = _links(tree, "person", person)
    homes = tree.execute(
        "SELECT *, EXISTS (SELECT 1 FROM participant WHERE family = family.id) AS lived"
        " FROM family WHERE ? IN (father, mother) ORDER BY id",
        (person,),
    ).fetchall()
    below = {home["id"]: _links(tree, "family", home["id"]) for home in homes}
    every = [*above, *(link for links in below.values() for link in links)]
    cited = {link["id"]: _cited(tree, link["id"]) for link in every}

    def shown(link: sqlite3.Row, role: str, who: str) -> dict:
        said = {name: link[f"{role}_{name}"] for name in ("proof", "relation")}
        about = {"link": link["id"], "role": role, "person": people[who]}
        return about | said | {"cited": cited[link["id"]] > 0}

    couples = []
    for home in homes:
        role = "father" if home["father"] == person else "mother"
        links = below[home["id"]]
        couples.append(
            {
                "id": home["id"],
                "partner": people.get(home[_other(role)]),
                "children": [shown(link, role, link["person"]) for link in links],
                "removable": not (links or home["lived"]),
            }
        )
    return {
        "links": version_of([*every, *homes, [*cited.values()]]),
        "parents": [
            shown(link, role, link[role])
            for role in SIDES
            for link in above
            if link[role]
        ],
        "couples": couples,
    }


def _links(tree: sqlite3.Connection, column: str, key: str) -> list[sqlite3.Row]:
    """The rows of a child, or of a family, each with its two parents."""
    return tree.execute(
        "SELECT child.*, father, mother FROM child JOIN family ON family.id = family"  # noqa: S608
        f" WHERE child.{column} = ? ORDER BY child.position, child.id",
        (key,),
    ).fetchall()


def _cited(tree: sqlite3.Connection, link: int) -> int:
    query = "SELECT count(*) FROM citation_link WHERE child = ?"
    return tree.execute(query, (link,)).fetchone()[0]


def _other(role: str) -> str:
    return "mother" if role == "father" else "father"


def _sure(link: sqlite3.Row, role: str) -> bool:
    return bool(link[role]) and link[f"{role}_proof"] != "candidat"


def _born(link: sqlite3.Row, role: str) -> bool:
    """By birth, or as good as: neither adopted nor brought up."""
    return RELATIONS.get(link[f"{role}_relation"], 1) == 0


# What the user writes


@router.post("/parent")
def set_parent(response: Response, said: ParentSaid, preview: bool = False) -> dict:
    """Give them a father or a mother, replace one, or change what the link says."""

    def put(tree: sqlite3.Connection) -> dict:
        old = None
        if said.link is not None:
            old = _find_link(tree, said.link, said.role)
            if old is None or old["person"] != said.person:
                raise HTTPException(404, NO_LINK)
        parent = _find(tree, said.who)
        one = read_people(tree)[parent]
        same = old is not None and old[said.role] == parent
        if one["sex"] == WRONG_SEX[said.role] and not same:
            why = f"« {CALLED[said.role]} » ne va pas avec le sexe de {full_name(one)}."
            raise HTTPException(422, why)
        new = {said.role: (parent, said.proof)}
        return {"person": parent, "told": _give(tree, said.person, new, old)}

    why = f"Parent de {said.person}"
    return _save(why, response, said, said.person, preview, put)


@router.post("/child")
def add_child(response: Response, said: ChildSaid, preview: bool = False) -> dict:
    """The other parent of the couple becomes theirs too."""

    def put(tree: sqlite3.Connection) -> dict:
        child = _find(tree, said.who)
        if said.family is None:
            sex = read_people(tree)[said.person]["sex"]
            home = {"father": None, "mother": None}
            home["mother" if sex == "F" else "father"] = said.person
        else:
            home = _family(tree, said.family)
            if home is None or said.person not in (home["father"], home["mother"]):
                raise HTTPException(404, NO_COUPLE)
        links = _links(tree, "person", child)
        new = {
            role: (home[role], "connu" if home[role] in said.known else "sans_source")
            for role in SIDES
            if home[role]
            # The one who is their parent already keeps the label of the link.
            if home[role] == said.person
            or not any(_sure(one, role) and one[role] == home[role] for one in links)
        }
        return {
            "person": child,
            "told": _give(tree, child, new, family=said.family),
        }

    why = f"Enfant de {said.person}"
    return _save(why, response, said, said.person, preview, put)


@router.delete("/parent")
def remove_parent(
    response: Response,
    link: int,
    role: Literal["father", "mother"],
    person: str,
    version: str,
    confirmed: Annotated[list[str], Query()] = [],  # noqa: B006
    preview: bool = False,
) -> dict:
    """From the form of the child, or from the one of this parent."""

    def put(tree: sqlite3.Connection) -> dict:
        old = _find_link(tree, link, role)
        if old is None or person not in (old["person"], old[role]):
            raise HTTPException(404, NO_LINK)
        return {"told": _take_off(tree, old, role)}

    said = {"version": version, "confirmed": confirmed}
    return _save(f"Lien retiré à {person}", response, said, person, preview, put)


@router.post("/couple")
def add_couple(response: Response, said: LinkSaid, preview: bool = False) -> dict:
    def put(tree: sqlite3.Connection) -> dict:
        partner = _find(tree, said.who)
        if partner == said.person:
            raise HTTPException(422, ALONE)
        if tree.execute(
            "SELECT 1 FROM family WHERE ?1 IN (father, mother) AND ?2 IN"
            " (father, mother)",
            (said.person, partner),
        ).fetchone():
            raise HTTPException(409, SAME_COUPLE)
        people = read_people(tree)
        both = sorted(
            (said.person, partner),
            key=lambda one: {"M": 0, "F": 2}.get(people[one]["sex"], 1),
        )
        family = {"id": new_id(tree, "family", "F")}
        insert(tree, "family", family | dict(zip(SIDES, both, strict=True)))
        told = []
        if tree.execute(
            "SELECT 1 FROM child JOIN family ON family.id = family"
            " WHERE father IN (?1, ?2) OR mother IN (?1, ?2)",
            both,
        ).fetchone():
            told = ["Les enfants déjà dans l’arbre gardent leurs parents."]
        return {"person": partner, "told": told}

    why = f"Couple de {said.person}"
    return _save(why, response, said, said.person, preview, put)


@router.delete("/couple")
def remove_couple(
    response: Response,
    id: str,
    person: str,
    version: str,
    confirmed: Annotated[list[str], Query()] = [],  # noqa: B006
    preview: bool = False,
) -> dict:
    """Only once nothing holds it: neither a child nor an event goes with it."""

    def put(tree: sqlite3.Connection) -> dict:
        couple = next(
            (one for one in read_links(tree, person)["couples"] if one["id"] == id),
            None,
        )
        if couple is None:
            raise HTTPException(404, NO_COUPLE)
        if not couple["removable"]:
            raise HTTPException(409, HELD)
        both = {person, (couple["partner"] or {}).get("id")}
        told = _tell_freed(tree, "family", id, both)
        _delete(tree, "family", id)
        return {"told": told}

    said = {"version": version, "confirmed": confirmed}
    return _save(f"Couple retiré à {person}", response, said, person, preview, put)


def _save(
    why: str,
    response: Response,
    said: LinkSaid | dict,
    person: str,
    preview: bool,
    put: Callable[[sqlite3.Connection], dict],
) -> dict:
    """`put` changes the links that the form showed."""
    yours = said if isinstance(said, dict) else said.model_dump()
    version, confirmed = yours.pop("version"), yours.pop("confirmed")

    def put_all(tree: sqlite3.Connection) -> dict:
        if person not in read_people(tree):
            raise HTTPException(404, NO_PERSON)
        now = read_links(tree, person)
        if version != now["links"]:
            raise Refused(CHANGED, now=now, yours=yours)
        return put(tree)

    return save(why, response, confirmed, preview, put_all, refuse_impossible)


# The links themselves


def _find(tree: sqlite3.Connection, who: Somebody) -> str:
    """The one of the tree, or a new one."""
    if who.id is not None:
        if not tree.execute("SELECT 1 FROM person WHERE id = ?", (who.id,)).fetchone():
            raise HTTPException(404, NO_PERSON)
        return who.id
    name = {
        part: one_line(what, getattr(who, part), most)
        for part, (what, most) in NAME.items()
    }
    if not any(name.values()):
        raise HTTPException(422, NAMELESS)
    key = new_id(tree, "person", "I")
    insert(tree, "person", {"id": key, "sex": who.sex, "name": [name]})
    return key


def _find_link(tree: sqlite3.Connection, link: int, role: str) -> sqlite3.Row | None:
    found = _links(tree, "id", link)
    return found[0] if found and found[0][role] else None


def _family(tree: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    return tree.execute("SELECT * FROM family WHERE id = ?", (key,)).fetchone()


def _give(
    tree: sqlite3.Connection,
    child: str,
    new: dict[str, tuple[str, str]],
    old: sqlite3.Row | None = None,
    family: str | None = None,
) -> list[str]:
    """Give them these parents, by role, each with the label of the link.

    `old` is the link whose parent is replaced, `family` the one to go to if it is the
    one of the couple. Gives what changes elsewhere.
    """
    links = _links(tree, "person", child)
    if old and is_lead(old):
        if any(old[role] != parent for role, (parent, _) in new.items()):
            raise HTTPException(422, LEAD)
        # It becomes a link as any other.
        old = None
    for role, (parent, _) in new.items():
        if not (old and old[role] == parent):
            _check_place(tree, child, role, parent, links, old)
    row = old or next((one for one in links if _is_home(tree, one, new)), None)
    couple = {role: row[role] if row else None for role in SIDES}
    couple |= {role: parent for role, (parent, _) in new.items()}
    if couple["father"] == couple["mother"]:
        raise HTTPException(422, BOTH)
    # What was only a lead becomes the link itself, with all that was said of it.
    leads = [
        one
        for one in links
        if is_lead(one) and not (row and one["id"] == row["id"])
        if all(one[role] in (None, couple[role]) for role in SIDES)
    ]
    row = row or (leads.pop(0) if leads else None)
    said = [one for one in (row, *leads) if one]
    columns = {}
    for role, (_, proof) in new.items():
        if proof == "prouve" and not any(
            one[role] and _cited(tree, one["id"]) for one in said
        ):
            raise HTTPException(422, UNPROVED)
        columns[f"{role}_proof"] = proof
        # The one who replaces a parent by adoption is one too.
        if not (row and row[role]):
            columns[f"{role}_relation"] = "Birth"
    home = _home(tree, row, couple, family or (row and row["family"]))
    for one in leads:
        join_links(tree, one["id"], row["id"])
    if row is None:
        position = _last(tree, home)
        here = {"family": home, "person": child, "position": position}
        insert(tree, "child", here | columns)
    else:
        _move(tree, row, home, columns)
    for one in said:
        if one["family"] != home:
            joined = all(one[role] in (None, couple[role]) for role in SIDES)
            drop_if_empty(tree, one["family"], home if joined else None)
    return _tell(tree, child, row, home, [*new])


def _check_place(
    tree: sqlite3.Connection,
    child: str,
    role: str,
    parent: str,
    links: list[sqlite3.Row],
    old: sqlite3.Row | None,
) -> None:
    """One father and one mother by birth, who are not the same person."""
    people = read_people(tree)
    who, whose = full_name(people[parent]), full_name(people[child])
    for one in links:
        if _sure(one, _other(role)) and one[_other(role)] == parent:
            raise HTTPException(422, BOTH)
        if _sure(one, role) and one[role] == parent:
            why = f"{who} est déjà parmi les parents de {whose}."
            raise HTTPException(409, why)
        if not old and _sure(one, role) and _born(one, role):
            there = "un père" if role == "father" else "une mère"
            why = f"{whose} a déjà {there}, {full_name(people[one[role]])}"
            raise HTTPException(409, f"{why} : remplacez ce lien sur sa fiche.")


def _is_home(
    tree: sqlite3.Connection, link: sqlite3.Row, new: dict[str, tuple[str, str]]
) -> bool:
    """Whether the new parents belong beside the one of this link."""
    if is_lead(link):
        return False
    for role in SIDES:
        if role in new and link[role] not in (None, new[role][0]):
            return False
        if role not in new and link[role] and not _born(link, role):
            return False
    # A family without parents only says who are brothers and sisters: they stay so.
    parents = link["father"] or link["mother"]
    return bool(parents) or len(_links(tree, "family", link["family"])) == 1


def _home(
    tree: sqlite3.Connection,
    row: sqlite3.Row | None,
    couple: dict[str, str | None],
    family: str | None,
) -> str:
    """The family of this couple, `family` first: found, completed or created."""
    old = _family(tree, row["family"]) if row else None
    # What was confidential stays so.
    private = old["private"] if old else 0
    found = tree.execute(
        "SELECT id FROM family WHERE father IS :father AND mother IS :mother"
        " AND private >= :private AND (id = :family OR"
        # Two children of the same mother alone may not have the same father.
        " (father IS NOT NULL AND mother IS NOT NULL)) ORDER BY id <> :family, id",
        couple | {"private": private, "family": family},
    ).fetchone()
    if found:
        return found["id"]
    if (
        old
        and all(old[role] in (None, couple[role]) for role in SIDES)
        and len(_links(tree, "family", old["id"])) == 1
        # The one of a wedding may not be the father of this child.
        and not tree.execute(
            "SELECT 1 FROM participant WHERE family = ?", (old["id"],)
        ).fetchone()
    ):
        update(tree, "family", old["id"], couple)
        return old["id"]
    key = new_id(tree, "family", "F")
    insert(tree, "family", couple | {"id": key, "private": private})
    return key


def _last(tree: sqlite3.Connection, family: str) -> int:
    query = "SELECT coalesce(max(position), -1) + 1 FROM child WHERE family = ?"
    return tree.execute(query, (family,)).fetchone()[0]


def _move(
    tree: sqlite3.Connection, link: sqlite3.Row, home: str, columns: dict
) -> None:
    if home != link["family"]:
        columns |= {"family": home, "position": _last(tree, home)}
    update(tree, "child", link["id"], columns)


def _take_off(tree: sqlite3.Connection, link: sqlite3.Row, role: str) -> list[str]:
    """The link with the other parent stays, and all that is attached to it."""
    left, home, freed = link[_other(role)], None, []
    if left:
        home = _home(tree, link, {role: None, _other(role): left}, None)
        nothing = {f"{role}_proof": "sans_source", f"{role}_relation": "Birth"}
        _move(tree, link, home, nothing)
    else:
        freed = _tell_freed(tree, "child", link["id"], {link["person"], link[role]})
        _delete(tree, "child", link["id"])
    drop_if_empty(tree, link["family"])
    told = _tell(tree, link["person"], link, home, [role])
    if left:
        people = read_people(tree)
        child, other = full_name(people[link["person"]]), full_name(people[left])
        told.insert(1, f"{child} garde {other} pour {CALLED[_other(role)]}.")
    return freed + told


def _tell_freed(
    tree: sqlite3.Connection, table: str, key: str | int, people: set[str]
) -> list[str]:
    kept = read_marked(tree) & people
    return [FREED] if kept and holds(tree, table, key) else []


def _delete(tree: sqlite3.Connection, table: str, key: str | int) -> None:
    # The names of the tables come from the code.
    for owned in OWNED[table]:
        tree.execute(f"DELETE FROM {owned} WHERE {table} = ?", (key,))  # noqa: S608
    tree.execute(f"DELETE FROM {table} WHERE id = ?", (key,))  # noqa: S608


# What it changes elsewhere


def _tell(
    tree: sqlite3.Connection,
    child: str,
    link: sqlite3.Row | None,
    home: str | None,
    roles: list[str],
) -> list[str]:
    """In sentences, the most important first. `link` is as it was before."""
    if link and home == link["family"]:
        return []
    people, told = read_people(tree), []
    whose = full_name(people[child])
    if link:
        there = [
            one for one in _links(tree, "family", link["family"]) if not is_lead(one)
        ]
        for role in roles if there else ():
            told.append(_tell_siblings(people, there, whose, role, bool(link[role])))
        if link["father"] and link["mother"]:
            both = " et ".join(full_name(people[link[role]]) for role in SIDES)
            stays = _family(tree, link["family"])
            told.append(
                f"{both} restent un couple."
                if stays
                else f"{both} ne sont plus indiqués comme un couple."
            )
    couple = home and _family(tree, home)
    if couple and couple["father"] and couple["mother"]:
        there = [one["person"] for one in _links(tree, "family", home)]
        others = [full_name(people[one]) for one in there if one != child]
        if len(others) == 1:
            told.append(f"{whose} aura les mêmes parents que {others[0]}.")
        elif others:
            both = " et ".join(full_name(people[couple[role]]) for role in SIDES)
            many = NUMBERS.get(len(others), len(others))
            told.append(f"{whose} rejoint les {many} enfants de {both}.")
    return told


def _tell_siblings(
    people: dict, links: list[sqlite3.Row], whose: str, role: str, had: bool
) -> str:
    """What becomes of those who stay in the family that the child leaves."""
    parent, alone = CALLED[role], len(links) == 1
    if alone:
        who = full_name(people[links[0]["person"]])
    else:
        nouns = {"M": "frères", "F": "sœurs"}
        sexes = {people[one["person"]]["sex"] for one in links}
        noun = nouns.get(sexes.pop()) if len(sexes) == 1 else None
        many = NUMBERS.get(len(links), len(links))
        who = f"Les {many} {noun or 'frères et sœurs'} de {whose}"
    if had:
        if not alone:
            return f"{who} gardent leur {parent}."
        return f"{who} garde {'sa' if role == 'mother' else 'son'} {parent}."
    this, it = ("cette", "la") if role == "mother" else ("ce", "le")
    have, sheet = ("n’a", "sa fiche") if alone else ("n’ont", "leur fiche")
    return f"{who} {have} pas {this} {parent} : ajoutez-{it} aussi sur {sheet}."
