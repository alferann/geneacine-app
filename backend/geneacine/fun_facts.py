"""The remarkable facts of the ancestors, as the fan shows them: the most remarkable
first, with what each is worth and what says so.

They are worked out each time, from the tree by remarkable.py and from what a model read
on the records by attributing.py, and nothing leaves from here: sorting.py says which
events a model sorted before, and how many wait for it. The tree does not change either:
which ones the user keeps or hides is in application.sqlite.
"""

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from contextlib import closing
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from .ancestry import PROOFS, answer, ask_tree, read_ancestry, read_people
from .application import open_application
from .attributing import CURIOSITY, LIVED, attribute, document_of
from .chronology import Evidence, alone
from .kinship import KIN, find_kin, proofs_of, read_leads, tell_known
from .migrations import Numbers
from .remarkable import HISTORY, NAMES, Fact, Family, Found, Named, Piece
from .remarkable import KINDS as OF_TREE
from .sorting import Sorted, Text, find_common, find_left, find_who, read_kept
from .stories import Who, tell_doubt
from .tree import data_folder
from .wondering import wonder

router = APIRouter(prefix="/api/fun-facts")

# Common in this family, above one in so many.
RARE = 10
# Limit the calculated curiosities. Never cut what people lived, what a record
# says, a reviewed path or a fact the user kept or hid.
MOST = 60
LISTS = (
    *("facts", "aside", "questions", "events", "doubts", "people"),
    *("citations", "sources", "documents"),
)
# Every kind, and among what it is one of so many. The records do not say that.
KINDS = {kind: among for kind, (_, among) in OF_TREE.items()}
KINDS |= {LIVED: None, CURIOSITY: None, KIN: None}
# About one event each.
OF_EVENTS = ("vecu", "metier")
GONE = "Ce fait n’est plus dans l’arbre."


@router.get("")
def fun_facts(centre: str | None = None) -> JSONResponse:
    """Those of the ancestors of this person, or of the one at the centre."""
    states, known = _read_states(), read_kept(data_folder())
    with alone():
        return answer(
            lambda tree: read_fun_facts(tree, centre, states, known),
            {name: [] for name in LISTS} | {"kin": None, "sorting": None},
        )


@router.put("", status_code=204)
def keep(id: str, state: Literal["gardee", "cachee"]) -> None:
    """It stays so, whatever the tree says of this fact later."""
    kind, person, other = _split(id)

    def check(tree: sqlite3.Connection) -> dict | None:
        def has(table: str, key: str) -> bool:
            query = f"SELECT 1 FROM {table} WHERE id = ?"  # noqa: S608
            return tree.execute(query, (key,)).fetchone() is not None

        if kind in (LIVED, CURIOSITY):
            media = document_of(other)
            known = media is not None and has("media", media)
        elif kind == KIN:
            known = other in read_leads()
        else:
            known = other in ("", *(day for day, *_ in HISTORY))
            known = known or has("person", other) or has("event", other)
        return {} if known and has("person", person) else None

    ask_tree(check, unknown=GONE)
    with closing(open_application(data_folder())) as base:
        base.execute(
            "INSERT OR REPLACE INTO fun_fact (kind, person, other, state)"
            " VALUES (?, ?, ?, ?)",
            (kind, person, other, state),
        )


@router.delete("", status_code=204)
def forget(id: str) -> None:
    """Neither kept nor hidden any more."""
    with closing(open_application(data_folder())) as base:
        base.execute(
            "DELETE FROM fun_fact WHERE (kind, person, other) = (?, ?, ?)", _split(id)
        )


def _split(key: str) -> tuple[str, str, str]:
    kind, *rest = key.split("~")
    if kind not in KINDS or len(rest) != 2:
        raise HTTPException(404, GONE)
    return kind, *rest


def _key(kind: str, fact: Fact, states: Mapping[str, str]) -> str:
    """The one that the user marked, when it has several: a trade that turns out to be
    grave is among what was lived, and an event can be there twice."""
    if kind in OF_EVENTS:
        for one in (fact.other, *fact.same):
            for name in OF_EVENTS:
                if (key := f"{name}~{fact.person}~{one}") in states:
                    return key
    return f"{kind}~{fact.person}~{fact.other}"


def _read_states() -> dict[str, str]:
    data = data_folder()
    # Opening it would create it.
    if not (data / "application.sqlite").exists():
        return {}
    with closing(open_application(data)) as base:
        rows = base.execute("SELECT kind, person, other, state FROM fun_fact")
        return {"~".join(key): state for *key, state in rows}


def read_fun_facts(
    tree: sqlite3.Connection,
    centre: str | None,
    states: dict[str, str],
    by_model: Sorted | None = None,
) -> dict | None:
    """What is shared is given by its index in its list. None for an unknown person."""
    ancestry = read_ancestry(tree, centre, named=False)
    if ancestry is None:
        return None
    by_model = by_model or Sorted({}, {})
    marks = [key.split("~") for key in states]
    marked = {(person, other) for kind, person, other in marks if kind in OF_EVENTS}
    family = Family(tree, ancestry["people"], by_model.verdicts, marked)
    known = read_people(tree)
    people, events, doubts, shown = Numbers(), Numbers(), Numbers(), Numbers()
    found = {kind: find(family) for kind, (find, _) in OF_TREE.items()}
    noted, aside = attribute(tree, family, found, states)
    kin, lost = find_kin(family)
    questions, searched = wonder(tree, family)

    def who(key: str) -> Who:
        return Who.read(people[key], known[key])

    def write(pieces: list[Piece]) -> list[str | dict]:
        """With the names: a text is a sentence of ours, all else is an object."""
        joined: list[str | dict] = []
        for piece in pieces:
            if isinstance(piece, Named):
                one = who(piece.key)
                piece = one.named(one.full, "une personne sans nom")
            if isinstance(piece, str) and joined and isinstance(joined[-1], str):
                joined[-1] += piece
            elif piece:
                joined.append(piece)
        if isinstance(joined[0], str):
            joined[0] = joined[0][0].upper() + joined[0][1:]
        return joined

    facts = []
    for kind, fact, compared in _choose(family, found | noted | {KIN: kin}, states):
        links = [*dict.fromkeys(fact.links)]
        ranks = [PROOFS.index(family.events[key]["proof"]) for key in fact.events]
        ranks += [link.rank for link in links]
        if fact.path:
            ranks += [PROOFS.index(proof) for proof in proofs_of(fact.path)]
        # Its whole path already says what ties them.
        tie = None if fact.path else family.ties[fact.person]
        facts.append(
            {
                "id": _key(kind, fact, states),
                "person": people[fact.person],
                "people": [people[key] for key in fact.people],
                "title": write(fact.title),
                "said": [write(fact.said), write(compared)],
                "events": [events[key] for key in dict.fromkeys(fact.events)],
                "links": [
                    {
                        "child": people[link.one],
                        "parent": people[link.other],
                        "proof": PROOFS[link.rank],
                    }
                    for link in links
                ],
                # Never more than its weakest support. None when only a model says it.
                "proof": PROOFS[max(ranks)] if ranks else None,
                "read": fact.read and _show(fact.read, shown),
                "path": fact.path and _number_path(fact.path, people),
                "doubt": doubts[tie] if tie else None,
                "state": states.get(_key(kind, fact, states)),
            }
        )
    # Those of what was set aside come after those of the facts.
    aside = [one | {"document": shown[one.pop("media")]} for one in aside]
    left = find_left(tree, family, by_model)

    def tell_texts(texts: Collection[Text]) -> list[dict]:
        return [
            {
                "title": write(
                    [{"type": kind}, *([" : ", {"said": said}] if said else [])]
                ),
                "people": [people[one] for one in [*those][:NAMES]],
                "others": max(0, len(those) - NAMES),
            }
            for (kind, said), those in find_who(family, texts).items()
        ]

    evidence = Evidence(tree, events, shown)
    return {
        "facts": facts,
        "questions": [
            {
                "person": people[one.person],
                "title": one.title,
                "why": write(one.why),
                "question": one.question,
            }
            for one in questions
        ],
        # Nobody known may have been found: it is said, with how many times somebody
        # was looked for, and how many paths do not hold from here.
        "kin": {"searched": searched, "lost": lost},
        # What a model has not sorted yet, and what it left without a bubble.
        "sorting": {
            "waiting": left.waiting,
            "failed": left.failed,
            "running": by_model.running,
            "common": tell_texts(find_common(family)),
            "silent": tell_texts(left.silent),
        },
        # All that was noted on the records and has no bubble, each with its reason.
        "aside": aside,
        "events": [
            {name: family.events[key][name] for name in ("type", "date", "proof")}
            | {
                "id": key,
                "place": family.events[key]["place"],
                "people": [
                    people[one] for one in [*family.happened.about[key]][:NAMES]
                ],
                "citations": evidence.cited[key],
                "documents": evidence.shown["event", key],
            }
            for key in events
        ],
        "doubts": [
            {
                "proof": PROOFS[tie.rank],
                "pieces": tell_doubt(PROOFS[tie.rank], who(tie.one), who(tie.other)),
            }
            for tie in doubts
        ],
        # After all those that give people their number.
        "people": [known[key] for key in people],
        "citations": evidence.citations,
        "sources": evidence.sources,
        "documents": evidence.documents,
    }


def _number_path(path: dict, people: Numbers) -> dict:
    steps = [
        one | {"person": None if one["person"] is None else people[one["person"]]}
        for one in path["steps"]
    ]
    return path | {"steps": steps}


def _show(read: dict, documents: Numbers) -> dict:
    """Where to check it."""
    names = ("reading", "page", "line", "model", "status", "doubts")
    return {name: read[name] for name in names} | {"document": documents[read["media"]]}


def _choose(
    family: Family, given: dict[str, Found], states: dict[str, str]
) -> Iterator[tuple[str, Fact, list[Piece]]]:
    """The facts, and what each is compared to. What they lived comes first, then the
    first of each kind, then the second. Somebody known is among what they lived, after
    the first of it: behind all of it, no bubble would ever say it. An ancestor whom
    only a doubtful link ties to the family comes after the others; but whatever is
    grave is before all the rest, and first of all for somebody who has one bubble."""
    found, compared = [], {}
    for place, (kind, among) in enumerate(KINDS.items()):
        measured, facts = given.get(kind, (0, []))
        rare = facts if among is None else _find_rare(measured, facts)
        chosen = {_key(kind, one, states): one for one in rare}
        # What the user kept stays, though it may be less rare now.
        chosen |= {
            key: one for one in facts if (key := _key(kind, one, states)) in states
        }
        ordered = sorted(
            chosen.items(),
            key=lambda one: (
                not one[1].grave,
                family.is_apart(one[1].person),
                -one[1].size,
            ),
        )
        found += [
            ((kind not in ("vecu", LIVED, KIN), turn, place), kind, key, fact)
            for turn, (key, fact) in enumerate(ordered)
        ]
        compared[kind] = among and _compare(
            sum(one.rare for one in facts), measured, among
        )
    # Whether the tree or a record says it.
    first = sorted(
        (not fact.grave, place, key)
        for place, kind, key, fact in found
        if kind in ("vecu", LIVED)
    )
    ranks = {key: (False, rank) for rank, (*_, key) in enumerate(first)}
    lived = defaultdict(set)
    for _, kind, _, fact in found:
        if kind == "vecu":
            lived[_type_of(family, fact)].update((fact.person, *fact.people))
    left = MOST
    for _, kind, key, fact in sorted(found, key=lambda one: ranks.get(one[2], one[0])):
        bounded = key not in states and kind not in ("vecu", LIVED, CURIOSITY, KIN)
        left -= bounded
        if bounded and left < 0:
            continue
        said = compared[kind] if fact.rare else "Ce n’est pas rare dans l’arbre."
        if kind == "vecu":
            kind_of = _type_of(family, fact)
            yield kind, fact, _count_others(lived[kind_of], fact, kind_of)
            continue
        elif kind == "temoin":
            they = {"M": "il", "F": "elle"}.get(family.sex[fact.person])
            who = f"qu’{they}" if they else "que cette personne"
            said = f"C’est un calcul sur ses dates : rien ne dit {who} y ait pris part."
        elif fact.read:
            said = {"said": fact.read["context"]}
            if not fact.read["context"]:
                said = "L’IA n’a rien relevé de plus à ce sujet."
        elif fact.path:
            yield kind, fact, tell_known(fact.path)
            continue
        yield kind, fact, [said]


def _type_of(family: Family, fact: Fact) -> str:
    return family.events[fact.other]["type"]


def _count_others(lived: set[str], fact: Fact, kind: str) -> list[Piece]:
    others = len(lived) - len({fact.person, *fact.people})
    if not others:
        return [
            "Aucun autre ancêtre n’a de fait marquant noté « ",
            {"type": kind},
            " ».",
        ]
    ancestors = f"{others} autres ancêtres ont" if others > 1 else "Un autre ancêtre a"
    return [f"{ancestors} un fait marquant noté « ", {"type": kind}, " »."]


def _find_rare(measured: int, facts: list[Fact]) -> list[Fact]:
    """Not what is common in this very family. Those alike are in or out together:
    nothing says which of them would be the rare one."""
    facts = [one for one in facts if one.rare]
    most = max(2, measured // RARE)
    if len(facts) <= most:
        return facts
    bar = sorted((one.size for one in facts), reverse=True)[most]
    return [one for one in facts if one.size > bar]


def _compare(count: int, measured: int, among: str) -> str:
    if measured <= count:
        return "L’arbre ne permet pas encore de le comparer à d’autres."
    case = "C’est le seul cas" if count == 1 else f"C’est l’un des {count} cas"
    return f"{case} parmi les {measured} {among}."
