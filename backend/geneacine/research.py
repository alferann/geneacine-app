"""The queue of what to look for: what comes in, what the user answers, what may leave.

The user adds a line, or a search proposes one. Nothing here calls a model. Whoever
does gives it `leaving`, to the one who searches `telling` too and the kinds of act
that are left (climbing.py), and nothing else of application.sqlite: what is
confidential is looked for when a text comes in, and again each time that it leaves,
because the tree can have changed in between.

A line is `a_faire`, `en_cours`, `a_relire` (there is a proposal, nobody read it again),
`attend` (the search asked the user something), `finie`, or `de_cote`: removed, or
stopped, and `report` says why. These last two only start again when the user says so.
"""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse

from . import dates
from .ancestry import answer, ask_tree, read_people, short
from .application import attach_application, open_application
from .finds import RESEARCH
from .news import NO_TASK, OPEN, Number, add_waiting, let_go, now
from .reading import MASKED, UNTOLD, Mask, mask_for_searches, whom
from .tree import data_folder

router = APIRouter(prefix="/api/research")

LONGEST = 1000
# Of what the user tells all the searches: about two pages.
LONGEST_TOLD = 4000
# What one search can propose to look for next.
PROPOSED = 2
# Of the reports of the earlier starts of one search, together.
LONGEST_BEFORE = 4000
LATER = timedelta(days=1)
PARIS = ZoneInfo("Europe/Paris")
# Of those that are finished, the last ones. Those set aside wait for the user: all.
# Those about nobody too: only the list of what is missing leads to them.
LINES = 60
ENDED = "('finie', 'de_cote')"
SUBJECT = "question, person, coalesce(other, proposed_by) IS NOT NULL AS tied"
# The questions of the user, then those of the climb, which do not start while it is
# stopped. What the searches proposed waits for it while it runs.
RANK = (
    "iif(of_climb, 1, 2 * (proposed_by IS NOT NULL"
    " AND EXISTS (SELECT 1 FROM climb WHERE running)))"
)
TURN = f"{RANK}, place, id"
# What the user reads: the last report, then those of the earlier starts.
REPORTS = "trim(report || char(10) || before, char(10))"
# Stopped until the user says otherwise: the searches use the same quotas as they do.
PACE = {"running": False, "start": 1, "end": 6, "most": 2}

NO_TREE = "Il n’y a pas encore d’arbre où chercher."
EMPTY = "Écrivez ce qu’il faut chercher."
NO_ANSWER = "Écrivez votre réponse."
TOO_LONG = "C’est trop long : {} caractères au plus."
GONE = "Cette personne n’est plus dans l’arbre."
# The same words whoever it is, and whatever says it.
CONFIDENTIAL = (
    "Cette recherche parle d’une personne ou d’une famille confidentielle :"
    " elle ne peut pas partir."
)
# For taking_over.py: the living of the old folder still stay there.
LIVING = (
    "Cette recherche nomme une personne présumée vivante ou confidentielle :"
    " elle ne peut pas partir."
)
CONFIDENTIAL_TOLD = (
    "Ces consignes nomment une personne confidentielle : elles ne sont pas"
    " enregistrées. Celles d’avant, s’il y en a, restent."
)
ALREADY = "Cette recherche est déjà dans la liste."
NOT_THERE = "Cette recherche n’est plus dans la file."
NOT_ENDED = "Cette recherche n’est pas terminée."
REMOVED = "Retirée par vous."
OUTSIDE = "Cette personne ne fait plus partie de la remontée."
SAME_HOUR = "Choisissez deux heures différentes."


# What comes in


def add(
    tree: sqlite3.Connection,
    base: sqlite3.Connection,
    question: str,
    person: str | None = None,
    proposed_by: int | None = None,
    mask: Mask | None = None,
    *,
    other: str | None = None,
    of_climb: bool = False,
) -> int:
    """At the end of the queue. Refused by an HTTPException: a search that proposes it
    must not be told why, it would learn what is confidential. The `mask` of the tree
    is long to make: whoever adds many gives theirs. The climb can look again for the
    same: it counts how many times."""
    question = _read_text(question)
    if not question and person is None:
        raise HTTPException(422, EMPTY)
    others = _those(other)
    if proposed_by:
        others |= whom(base, proposed_by)[proposed_by]
    mask = mask or mask_for_searches(tree)
    _check(mask, question, person, others, tied=bool(proposed_by or other))
    found = base.execute(
        "INSERT INTO research"  # noqa: S608
        " (made_at, place, question, person, proposed_by, other, of_climb)"
        " SELECT ?1, (SELECT coalesce(max(place), 0) + 1 FROM research), ?2, ?3, ?4,"
        " ?5, ?7 WHERE NOT EXISTS"
        " (SELECT 1 FROM research WHERE question = ?2 AND person IS ?3"
        f" AND NOT (?7 AND state IN {ENDED}))"
        " AND (SELECT count(*) FROM research WHERE proposed_by = ?4) < ?6",
        (now(), question, person, proposed_by, other, PROPOSED, of_climb),
    )
    if not found.rowcount:
        # The one that is there is about the same link.
        base.execute(
            "UPDATE research SET other = ? WHERE question = ? AND person IS ?"
            " AND other IS NULL",
            (other, question, person),
        )
        raise HTTPException(409, ALREADY)
    return found.lastrowid


def _read_text(said: str) -> str:
    return _limit(_join(said), LONGEST)


def _join(said: str) -> str:
    # Half of a character is no text for SQLite.
    return " ".join(said.encode(errors="replace").decode().split())


def _limit(said: str, most: int) -> str:
    if len(said) > most:
        raise HTTPException(422, TOO_LONG.format(most))
    return said


def _check(
    mask: Mask, question: str, person: str | None, others: set[str], tied: bool
) -> None:
    """`others` are those that the question can speak of without a name. It is `tied`
    when it can say who the parents of somebody are, and the user did not write it."""
    if not question:
        others, tied = set(), False
    people = _those(person, *others)
    if any(key not in mask.known for key in people):
        raise HTTPException(404, GONE)
    if mask.names_masked(question, *mask.subjects(*people, tied=tied)):
        raise HTTPException(422, CONFIDENTIAL if mask.tells_living else LIVING)


def _those(*people: str | None) -> set[str]:
    return {*people} - {None}


def ask_user(base: sqlite3.Connection, line: int, said: str) -> None:
    """The search of this line cannot go on without an answer. The others can. Nothing
    is asked for a line that was removed."""
    base.execute("BEGIN IMMEDIATE")
    session, person = base.execute(
        "SELECT session, person FROM research WHERE id = ?", (line,)
    ).fetchone()
    task = add_waiting(base, session, "question", said, person)
    done = base.execute(
        "UPDATE research SET state = 'attend', asks = ? WHERE id = ?"  # noqa: S608
        f" AND state NOT IN {ENDED}",
        (task, line),
    )
    base.execute("COMMIT" if done.rowcount else "ROLLBACK")


# What leaves


def leaving(
    tree: sqlite3.Connection, base: sqlite3.Connection, line: int
) -> dict | None:
    """All that a distant AI is given of a line, and the only way to it.

    None when it cannot leave any more: it is then set aside, and says why.
    """
    base.row_factory = sqlite3.Row
    said = base.execute(
        f"SELECT {SUBJECT}, session, strict FROM research WHERE id = ?",  # noqa: S608
        (line,),
    ).fetchone()
    mask, person = mask_for_searches(tree), said["person"]
    people = whom(base, line)[line]
    try:
        for one in (mask, Mask(tree)) if said["strict"] else (mask,):
            _check(one, said["question"], person, people, tied=bool(said["tied"]))
    except HTTPException as refused:
        set_aside(base, line, refused.detail)
        return None
    replies = []
    for task in base.execute(
        "SELECT * FROM waiting WHERE session = ? AND kind = 'question'"  # noqa: S608
        f" AND NOT ({OPEN}) ORDER BY id",
        (said["session"],),
    ):
        about = mask.subjects(*people, task["person"])
        hidden = mask.names_masked(task["said"], *about)
        asked = {"question": MASKED if hidden else task["said"]}
        replies.append(asked | mask.reply(task, *about))
    return {
        "question": said["question"],
        "personne": person and mask.who(person),
        "reponses": replies,
    }


def telling(
    tree: sqlite3.Connection,
    base: sqlite3.Connection,
    *people: str | None,
    mask: Mask | None = None,
) -> str:
    """What the user tells all the searches, for one about these people; or nothing.

    Once it names somebody confidential, no search has it any more, and the user is
    told: the tree can go back to before that person.
    """
    said = read_instructions(base)
    if not said["told"] or not said["said"]:
        return ""
    mask = mask or mask_for_searches(tree)
    if not mask.names_masked(said["said"], *_those(*people)):
        return said["said"]
    # Not what the user can have written meanwhile.
    query = "UPDATE instructions SET told = 0 WHERE said = ?"
    base.execute(query, (said["said"],))
    return ""


def called(name: str) -> str:
    """As a lot reads the name that it gave to something."""
    return " ".join(name.split())


def written_about(lot: dict) -> set[str]:
    """Those of the tree that it writes about. Somebody confidential can only be named
    by a search, a task or two dates to compare, that no reader is given."""
    people = lot.get("personnes") or {}
    sections = ("filiations", "faits", "noms", "notes")
    said = [one for section in sections for one in lot.get(section) or ()]
    names = [name for one in said for name in named_by(one)]
    for act in (lot.get("actes") or {}).values():
        names += act.get("concerne") or ()
    return {people[called(name)].get("numero") for name in names} - {None}


def lots_of(proposal: dict) -> list[dict]:
    """What it would write, and the path to somebody known, that is only kept."""
    kin = proposal.get("parente")
    return [proposal["lot"], *([kin["lot"]] if kin else [])]


def named_by(claim: dict) -> list[str]:
    one = [claim.get(role) for role in ("enfant", "parent", "personne")]
    return [*filter(None, one), *(claim.get("couple") or ())]


def may_be_read(mask: Mask, lot: dict) -> bool:
    """Whether its pieces can go to the reader: nobody of it became confidential since
    the search."""
    couples = (one.get("couple") for one in lot.get("faits") or ())
    tied = bool(lot.get("filiations")) or any(couples)
    about = mask.subjects(*written_about(lot), tied=tied)
    if mask.names_masked("", *about):
        return False
    # A name proposed as new has no number to check. The extract can also name
    # somebody outside the proposal, before the reader gets the image.
    for one in (lot.get("personnes") or {}).values():
        if one.get("numero"):
            continue
        name = " ".join(one.get(part, "") for part in ("prenoms", "particule", "nom"))
        if mask.names_masked(name, *about):
            return False
    return not any(
        act.get("piece") and mask.names_masked(act.get("extrait", ""), *about)
        for act in (lot.get("actes") or {}).values()
    )


def withdraw_hidden(tree: sqlite3.Connection) -> None:
    """In the batch that marks somebody: set aside what is about them or names them, and
    withhold the instructions that do. The search in progress may already have read of
    them: it stops, and starts again unless it had handed in what it found."""
    attach_application(tree, data_folder())
    mask, people = mask_for_searches(tree), whom(tree)
    for line, question, person, tied in tree.execute(
        f"SELECT id, {SUBJECT} FROM research WHERE state NOT IN {ENDED}"  # noqa: S608
    ).fetchall():
        try:
            _check(mask, question, person, people[line], tied=bool(tied))
        except HTTPException as refused:
            drop(tree, line, refused.detail)
    tree.execute(
        "UPDATE research SET state = iif(proposal IS NULL, 'a_faire', 'a_relire')"
        " WHERE state = 'en_cours'"
    )
    for line, said in tree.execute(
        "SELECT id, proposal FROM research WHERE state = 'a_relire'"
    ).fetchall():
        if not all(may_be_read(mask, lot) for lot in lots_of(json.loads(said))):
            set_aside(tree, line, CONFIDENTIAL)
    telling(tree, tree, mask=mask)


def set_aside(base: sqlite3.Connection, line: int, why: str) -> int:
    """Set aside, unless it already ended. What it had said so far stays under it."""
    at = now()
    said = base.execute("SELECT report, before FROM research WHERE id = ?", (line,))
    before = _keep(*(said.fetchone() or ("", "")), at)
    return base.execute(
        "UPDATE research SET state = 'de_cote', report = ?, before = ?, ended_at = ?"  # noqa: S608
        f" WHERE id = ? AND state NOT IN {ENDED}",
        (why, before, at, line),
    ).rowcount


# What the user sees


@router.get("")
def research() -> JSONResponse:
    with closing(open_application(data_folder())) as base:
        base.row_factory = sqlite3.Row
        # A single moment.
        base.execute("BEGIN")
        found = {
            "pace": read_pace(base),
            "instructions": read_instructions(base),
            "resting": _rows(base, "SELECT * FROM resting WHERE until > ?", now()),
            "asked": _next_question(base),
            # Whose ancestors are searched one after the other: see climbing.py.
            "climb": _read_climb(base),
            "queue": _read_lines(base, f"NOT IN {ENDED} ORDER BY {TURN}"),
            "ended": _read_lines(
                base,
                "= 'de_cote' OR state = 'finie' AND person IS NULL OR id IN ("  # noqa: S608
                "SELECT id FROM research WHERE state = 'finie'"
                f" ORDER BY ended_at DESC, id DESC LIMIT {LINES})"
                " ORDER BY ended_at DESC, id DESC",
            ),
        }
    # The base is free while the tree is read.
    return answer(lambda tree: _with_tree(found, tree), {**found, "written": 0})


def read_pace(base: sqlite3.Connection) -> dict:
    row = base.execute(
        "SELECT running, start_hour, end_hour, most FROM pace"
    ).fetchone()
    if row is None:
        return PACE
    said = dict(zip(PACE, row, strict=True))
    return said | {"running": bool(said["running"])}


def _read_climb(base: sqlite3.Connection) -> dict | None:
    row = base.execute("SELECT person, running FROM climb").fetchone()
    return row and {"id": row[0], "running": bool(row[1])}


def read_instructions(base: sqlite3.Connection) -> dict:
    """`told` is false when the searches do not have it."""
    row = base.execute("SELECT said, told FROM instructions").fetchone()
    said, told = row or ("", True)
    return {"said": said, "told": bool(told)}


def _next_question(base: sqlite3.Connection) -> dict | None:
    """The only one to ask now: first those that a search waits for, then the oldest."""
    found = _rows(
        base,
        "SELECT id, made_at AS at, said, person FROM waiting"  # noqa: S608
        f" WHERE kind = 'question' AND {OPEN} AND coalesce(not_before, '') <= ?"
        " ORDER BY id NOT IN (SELECT asks FROM research WHERE state = 'attend'), id"
        " LIMIT 1",
        now(),
    )
    return found[0] | {"said": short(found[0]["said"])} if found else None


def _read_lines(base: sqlite3.Connection, which: str) -> list[dict]:
    # `which` comes from the code.
    return _rows(
        base,
        "SELECT id, made_at AS at, question, person, proposed_by IS NOT NULL AS"  # noqa: S608
        " proposed, of_climb, state, started_at AS started, failures,"
        f" {REPORTS} AS report,"
        " ended_at AS ended,"
        " (SELECT max(made_at) FROM call WHERE call.research = research.id"
        " AND model = 'codex' AND how IS NULL) AS reading, lot IS NOT NULL AS writing,"
        " (SELECT not_before FROM waiting WHERE waiting.id = asks AND state = 'attend')"
        " AS later"
        f" FROM research WHERE state {which}",
    )


def _rows(base: sqlite3.Connection, query: str, *values: str) -> list[dict]:
    return [dict(row) for row in base.execute(query, values)]


def _with_tree(found: dict, tree: sqlite3.Connection) -> dict:
    people = read_people(tree)
    # The page that shows the tree reads it again once this is another number.
    query = "SELECT coalesce(max(id), 0) FROM batch WHERE who LIKE ? || ' %'"
    (found["written"],) = tree.execute(query, (RESEARCH,)).fetchone()
    asked = [found["asked"]] if found["asked"] else []
    for one in (*asked, *found["queue"], *found["ended"]):
        one["person"] = people.get(one["person"])
    return found


# What the user does


@router.post("", status_code=201)
def ask(
    question: Annotated[str, Body()] = "",
    person: Annotated[str | None, Body()] = None,
    other: Annotated[str | None, Body()] = None,
) -> dict[str, int]:
    """In the body: an address is kept in logs. All that is missing about somebody can
    be looked for again: their search is then the one that is there."""

    def write(tree: sqlite3.Connection) -> dict[str, int]:
        try:
            return {"id": add(tree, base, question, person, other=other)}
        except HTTPException as refused:
            line = refused.detail == ALREADY and not _read_text(question)
            if not line or (line := _take_up(base, person)) is None:
                raise
            return {"id": line}

    with closing(open_application(data_folder())) as base:
        return ask_tree(write, unknown=NO_TREE)


def _take_up(base: sqlite3.Connection, person: str) -> int | None:
    """The search about all of this person that nothing makes start: the last one that
    ended, or the one that a stopped climb left there. It is then the user's own."""
    base.execute("BEGIN IMMEDIATE")
    about = "FROM research WHERE question = '' AND person = ?"
    left = base.execute(
        f"SELECT id {about} AND state = 'a_faire' AND of_climb"  # noqa: S608
        " AND NOT EXISTS (SELECT 1 FROM climb WHERE running)",
        (person,),
    ).fetchone()
    if left:
        base.execute(
            "UPDATE research SET of_climb = 0,"
            " place = (SELECT max(place) + 1 FROM research) WHERE id = ?",
            left,
        )
    elif not base.execute(
        f"SELECT 1 {about} AND state NOT IN {ENDED}",  # noqa: S608
        (person,),
    ).fetchone():
        left = base.execute(
            f"SELECT id {about} ORDER BY ended_at DESC, id DESC LIMIT 1",  # noqa: S608
            (person,),
        ).fetchone()
        _start_again(base, *left)
    base.execute("COMMIT")
    return left and left[0]


@router.delete("", status_code=204)
def remove(id: Number) -> None:
    """It stays in the list of those that ended, from where it can start again. The
    climb leaves aside the person of a search of its own."""
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN IMMEDIATE")
        if not drop(base, id):
            raise HTTPException(404, NOT_THERE)
        base.execute(
            "INSERT OR IGNORE INTO passed (person)"
            " SELECT person FROM research WHERE id = ? AND of_climb",
            (id,),
        )
        base.execute("COMMIT")


def drop(base: sqlite3.Connection, line: int, why: str = REMOVED) -> int:
    """Withdraw a line and its question, unless it already ended."""
    # Nobody needs the answer any more.
    base.execute(
        "UPDATE waiting SET done_at = ? WHERE answer IS NULL AND id ="
        " (SELECT asks FROM research WHERE id = ? AND state = 'attend')",
        (now(), line),
    )
    return set_aside(base, line, why)


@router.put("/again", status_code=204)
def start_again(id: Number) -> None:
    """From nothing, at the end of the queue. Its session stays: all that was written
    for it is cancelled at once. Its report stays too, under the next one.

    One of the climb is then a question of the user, who no longer leaves that person
    aside."""

    def restart(tree: sqlite3.Connection) -> dict:
        mask = mask_for_searches(tree)
        base.execute("BEGIN IMMEDIATE")
        if not _start_again(base, id, mask):
            raise HTTPException(409, NOT_ENDED)
        base.execute("COMMIT")
        return {}

    with closing(open_application(data_folder())) as base:
        ask_tree(restart, unknown=NO_TREE)


def _start_again(base: sqlite3.Connection, line: int, mask: Mask | None = None) -> bool:
    row = base.execute(
        f"SELECT report, before, ended_at, {SUBJECT} FROM research"  # noqa: S608
        f" WHERE id = ? AND state IN {ENDED}",
        (line,),
    ).fetchone()
    if row is None:
        return False
    *reports, question, person, tied = row
    # Only _take_up already checked the person in add().
    if mask is not None:
        _check(mask, question, person, whom(base, line)[line], tied)
    base.execute(
        "DELETE FROM passed WHERE person ="
        " (SELECT person FROM research WHERE id = ? AND of_climb)",
        (line,),
    )
    base.execute(
        "UPDATE research SET state = 'a_faire', failures = 0, report = '',"
        " before = ?, of_climb = 0,"
        " asks = NULL, proposal = NULL, review = NULL, lot = NULL, ended_at = NULL,"
        # What it took then is not of the next start: see pieces.drop_unused().
        " started_at = NULL,"
        " place = (SELECT max(place) + 1 FROM research) WHERE id = ?",
        (_keep(*reports), line),
    )
    return True


def _keep(report: str, before: str, ended: str | None) -> str:
    """The last report with its day, above the earlier ones: the oldest go away."""
    # That the user removed it says nothing of what was tried.
    if report in ("", REMOVED):
        return before
    day = ""
    if ended:
        at = datetime.fromisoformat(ended).astimezone(PARIS)
        day = f", le {dates.say({'kind': 'exact', 'start': f'{at:%Y-%m-%d}'})}"
    kept = f"Avant{day} : {report}\n{before}".strip()
    return kept if len(kept) <= LONGEST_BEFORE else kept[:LONGEST_BEFORE] + "…"


@router.put("/move", status_code=204)
def move(id: Number, up: bool) -> None:
    """Before or after its neighbour, among those that have yet to start."""
    there, order = ("<", "DESC") if up else (">", "ASC")
    with closing(open_application(data_folder())) as base:
        base.execute("BEGIN IMMEDIATE")
        own = base.execute(
            f"SELECT place, {RANK} FROM research WHERE id = ? AND state = 'a_faire'",  # noqa: S608
            (id,),
        ).fetchone()
        if own is None:
            raise HTTPException(404, NOT_THERE)
        other = base.execute(
            "SELECT id, place FROM research WHERE state = 'a_faire'"  # noqa: S608
            f" AND place {there} ? AND {RANK} = ? ORDER BY place {order} LIMIT 1",
            own,
        ).fetchone()
        if other:
            base.executemany(
                "UPDATE research SET place = ? WHERE id = ?",
                [(other[1], id), (own[0], other[0])],
            )
        base.execute("COMMIT")


@router.put("/reply")
def reply(
    id: Number, text: Annotated[str | None, Body(embed=True)] = None
) -> dict[str, bool]:
    """What the user answers, or that they do not know, without a text.

    `told` is false when the searches will only know that there is an answer.
    """
    said = "" if text is None else _read_text(text)
    if text is not None and not said:
        raise HTTPException(422, NO_ANSWER)
    with closing(open_application(data_folder())) as base:
        return ask_tree(lambda tree: _reply(tree, base, id, said), unknown=NO_TREE)


def _reply(
    tree: sqlite3.Connection, base: sqlite3.Connection, task: int, said: str
) -> dict[str, bool]:
    row = base.execute(
        "SELECT waiting.person, research.id, waiting.session, waiting.said"
        " FROM waiting"
        " LEFT JOIN research USING (session) WHERE waiting.id = ?",
        (task,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, NO_TASK)
    person, line, session, asked = row
    mask = mask_for_searches(tree)
    about = mask.subjects(person, *(whom(base, line)[line] if line else ()))
    told = not session.endswith(UNTOLD) and not (
        said and any(mask.names_masked(one, *about) for one in (asked, said))
    )
    base.execute("BEGIN IMMEDIATE")
    found = base.execute(
        "UPDATE waiting SET answer = ?, told = ?"  # noqa: S608
        f" WHERE id = ? AND kind = 'question' AND {OPEN}",
        (said, told, task),
    )
    if not found.rowcount:
        raise HTTPException(404, NO_TASK)
    let_go(base, task)
    base.execute("COMMIT")
    return {"told": told}


@router.put("/later", status_code=204)
def later(id: Number) -> None:
    """Its search goes on waiting; the next question can be asked."""
    until = (datetime.now(UTC) + LATER).isoformat(timespec="seconds")
    with closing(open_application(data_folder())) as base:
        found = base.execute(
            "UPDATE waiting SET not_before = ?"  # noqa: S608
            f" WHERE id = ? AND kind = 'question' AND {OPEN}",
            (until, id),
        )
        if not found.rowcount:
            raise HTTPException(404, NO_TASK)


Hour = Annotated[int, Query(ge=0, le=23)]


@router.put("/pace", status_code=204)
def set_pace(
    running: bool, start: Hour, end: Hour, most: Annotated[int, Query(ge=1, le=10)]
) -> None:
    if start == end:
        raise HTTPException(422, SAME_HOUR)
    with closing(open_application(data_folder())) as base:
        base.execute(
            "INSERT OR REPLACE INTO pace (id, running, start_hour, end_hour, most)"
            " VALUES (1, ?, ?, ?, ?)",
            (running, start, end, most),
        )


@router.put("/instructions", status_code=204)
def instruct(text: Annotated[str, Body(embed=True)]) -> None:
    """What all the next searches are told; nothing when it is empty. Refused, the one
    before stays."""
    said = _limit("\n".join(map(_join, text.splitlines())).strip(), LONGEST_TOLD)

    def write(tree: sqlite3.Connection) -> dict:
        if mask_for_searches(tree).names_masked(said):
            raise HTTPException(422, CONFIDENTIAL_TOLD)
        query = "INSERT OR REPLACE INTO instructions (id, said) VALUES (1, ?)"
        base.execute(query, (said,))
        return {}

    with closing(open_application(data_folder())) as base:
        ask_tree(write, unknown=NO_TREE)
