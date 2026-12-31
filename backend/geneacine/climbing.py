"""Going up from somebody: all that can be found about them, then about each of their
parents, one generation after the other.

Only the starting person is kept, and those that the user left aside. The rest is worked
out each time from the tree and from what the searches noted, so that a parent who comes
in is followed, and one who leaves is not. A parent who is only a lead never is.

Somebody is finished once each kind of act that concerns them was found, sought in vain,
or on a site that did not answer; or after MOST searches of a climb. Their parents only
come then. Nothing here calls a model: working.py asks for the next line of the queue.
"""

import sqlite3
from collections import Counter
from contextlib import closing
from typing import Annotated, NamedTuple

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse

from .ancestry import answer, ask_tree, read_ancestry, read_people, short
from .application import open_application
from .gaps import Noted, place_ancestors
from .kinds import AGAIN, KINDS, TO_SEEK, read_lives, read_proved, settle
from .news import now
from .person import SIDES
from .reading import mask_for_searches
from .research import CONFIDENTIAL, GONE, NO_TREE, OUTSIDE, add, drop, read_pace
from .tree import data_folder, open_to_read

router = APIRouter(prefix="/api/climb")

# Searches about one person. Somebody without a trace would stop all the others.
MOST = 3
# The figures are always whole, the lines are for reading.
LINES = 200
# Where somebody is. Beyond the first two, their parents have their turn.
FINISHED, PASSED = "finie", "passee"
SEARCHED, NEXT, WAITS, HIDDEN = "en_cours", "a_chercher", "attend", "confidentielle"
# The same, by the state of a search about them: the first one that is there decides.
STATES = {"en_cours": SEARCHED, "a_relire": SEARCHED, "a_faire": NEXT, "attend": WAITS}
# Why nobody comes next, besides `en_cours`, `attend`, `confidentielle` and `finie`.
STOPPED, LOST = "arretee", "introuvable"

NO_CLIMB = "Aucune remontée n’est commencée."
NOT_IN_IT = "Cette personne n’est pas dans la remontée."
ANOTHER = "Une remontée est déjà là, depuis {} : celle-ci la remplacerait."


class Step(NamedTuple):
    key: str
    generation: int
    state: str
    kinds: dict[str, str]
    search: sqlite3.Row | None  # the one that is to come, in progress, or waits


class Climb:
    """What application.sqlite has of it, read at once, then what the tree says."""

    def __init__(self):
        with closing(open_application(data_folder())) as base:
            self.row = _read(base)
            self.passed = {key for (key,) in base.execute("SELECT person FROM passed")}
            self.pace = read_pace(base)
        self.noted = Noted() if self.row else None

    def work_out(self, tree: sqlite3.Connection) -> None:
        """`steps` has all the known ancestors, the closest first; `met` is the place of
        those whose turn has come, now or before; `next` is the first one to search."""
        self.steps, self.met, self.next = [], [], None
        self.why = LOST
        found = read_ancestry(tree, self.row["person"], named=False)
        if found is None:
            return
        people, traces = found["people"], self.noted.by_person(tree)
        lives, proved = read_lives(tree), read_proved(tree)
        generations, _ = place_ancestors(people)
        hidden = {key for (key,) in tree.execute("SELECT id FROM person WHERE private")}
        for at, one in enumerate(people):
            key, theirs = one["id"], traces.get(one["id"], {})
            own, searches = theirs.get("own", ()), theirs.get("searches", ())
            kinds = settle(lives[key], proved.get(key, ()), own)
            state, search = _find_state(kinds, searches)
            if key in hidden:
                state, search = HIDDEN, None
            if key in self.passed:
                state, search = PASSED, None
            self.steps.append(Step(key, generations[at], state, kinds, search))
        met, left = {0}, [0]
        while left:
            at = left.pop()
            if self.steps[at].state in (FINISHED, PASSED):
                one = people[at]
                above = {one[role]["person"] for role in SIDES if role in one}
                left += above - met
                met |= above
        self.met = sorted(met)
        self.why = self._find_why(Counter(self.steps[at].state for at in met))

    def _find_why(self, states: Counter) -> str | None:
        if not self.row["running"]:
            return STOPPED
        if states[SEARCHED]:
            return SEARCHED
        if states[NEXT]:
            first = next(at for at in self.met if self.steps[at].state == NEXT)
            self.next = self.steps[first].key
            return None
        return next((one for one in (WAITS, HIDDEN) if states[one]), FINISHED)


def _find_state(
    kinds: dict[str, str], searches: list[sqlite3.Row]
) -> tuple[str, sqlite3.Row | None]:
    """The searches of the climb go to their end. The others about the same person only
    count while something is left to seek."""
    done = sum(
        one["of_climb"] and one["started"] and not one["removed"]
        for one in searches
        if one["state"] not in STATES
    )
    settled = TO_SEEK not in kinds.values() or done >= MOST
    active = {
        one["state"]: one
        for one in searches
        if one["state"] in STATES and (one["of_climb"] or not settled)
    }
    for state, said in STATES.items():
        if state in active:
            return said, active[state]
    return (FINISHED if settled else NEXT), None


def _read(base: sqlite3.Connection) -> sqlite3.Row | None:
    base.row_factory = sqlite3.Row
    return base.execute("SELECT person, started_at, running FROM climb").fetchone()


# For the one who works on the queue


def is_ready(base: sqlite3.Connection) -> bool:
    """A proposal already paid for goes to its end before another search starts."""
    return bool(
        base.execute(
            "SELECT 1 FROM climb WHERE running AND NOT EXISTS (SELECT 1 FROM research"
            " WHERE of_climb AND state IN ('en_cours', 'a_relire'))"
        ).fetchone()
    )


def _withdraw_others(base: sqlite3.Connection, people: set[str]) -> None:
    """Withdraw only those outside the ancestry. A parent behind an unfinished
    child keeps their place and any answer for when their turn comes again."""
    for line, about in base.execute(
        "SELECT id, person FROM research"
        " WHERE of_climb AND state IN ('a_faire', 'attend')"
    ).fetchall():
        if about not in people:
            drop(base, line, OUTSIDE)


def go_on(base: sqlite3.Connection, *, create: bool) -> int | None:
    """The one line allowed to start, even for retries and replies: the tree can
    have changed since they entered the queue."""
    climb = Climb()
    if climb.row is None:
        return None
    with closing(open_to_read(data_folder())) as tree:
        tree.execute("BEGIN")
        climb.work_out(tree)
        person = climb.next
        people = {step.key for step in climb.steps}
        # Long to make: nobody waits for it to write.
        mask = mask_for_searches(tree) if person and create else None
        base.execute("BEGIN IMMEDIATE")
        # The user can have changed their mind meanwhile.
        same = base.execute(
            "SELECT 1 FROM climb WHERE running AND person = ?1 AND NOT EXISTS"
            " (SELECT 1 FROM passed WHERE person = ?2)",
            (climb.row["person"], person),
        ).fetchone()
        line = None
        if same:
            _withdraw_others(base, people)
        if same and person:
            there = base.execute(
                "SELECT id, proposed_by, of_climb FROM research"
                " WHERE person = ? AND state = 'a_faire'"
                " ORDER BY of_climb DESC, proposed_by IS NOT NULL, place LIMIT 1",
                (person,),
            ).fetchone()
            if there is None and create:
                line = add(tree, base, "", person, mask=mask, of_climb=True)
            elif there and (create or there["of_climb"]):
                line = there["id"]
                if there["proposed_by"] and not there["of_climb"]:
                    query = "UPDATE research SET of_climb = 1 WHERE id = ?"
                    base.execute(query, (line,))
        base.execute("COMMIT")
        return line


def kinds_left(tree: sqlite3.Connection, person: str) -> dict[str, str]:
    """The kinds of act still to seek about somebody, as a search is told them: only
    by what `lire` shows it, as a kind that is not there would tell the rest. Those of
    a site that did not answer are among them."""
    mask = mask_for_searches(tree)
    hidden = mask.hidden_from(person)
    life = read_lives(tree, hidden=hidden, apart=mask.apart)[person]
    life = life._replace(living=person in mask.alive)
    own = Noted(person).by_person(tree).get(person, {}).get("own", ())
    kinds = settle(life, read_proved(tree, hidden).get(person, ()), own)
    left = (word for word, how in kinds.items() if how in (TO_SEEK, AGAIN))
    return {word: KINDS[word].said for word in left}


# What the user sees


@router.get("")
def read() -> JSONResponse:
    """The climb, who was met so far, and what became of each kind of act."""
    climb = Climb()
    if climb.row is None:
        return answer(lambda _: {"climb": None}, {"climb": None})
    return answer(lambda tree: _tell(tree, climb), {"climb": None})


def _tell(tree: sqlite3.Connection, climb: Climb) -> dict:
    climb.work_out(tree)
    known = read_people(tree)
    counts = Counter(step.state for step in climb.steps)
    questions = {one["id"]: one for one in climb.noted.rows["waiting"] if one["open"]}
    met = [climb.steps[at] for at in climb.met]

    # Keep the current turn and the controls for unblocking a branch within the
    # limit, even when another branch has gone much further.
    def priority(step: Step) -> int:
        if step.state == SEARCHED or step.key == climb.next:
            return 0
        if step.state in (WAITS, HIDDEN):
            return 1
        if step.state == NEXT:
            return 2
        return 3 if step.state == PASSED else 4

    shown = sorted(met, key=lambda step: (priority(step), -step.generation))
    return {
        "climb": {
            "person": known.get(climb.row["person"]),
            "started": climb.row["started_at"],
            "running": bool(climb.row["running"]),
        },
        "why": climb.why,
        "next": known.get(climb.next),
        "people": [
            {
                "person": known[step.key],
                "generation": step.generation,
                "state": step.state,
                "kinds": step.kinds,
            }
            | _tell_search(step.search, questions)
            for step in sorted(shown[:LINES], key=lambda step: step.generation)
        ],
        "met": len(met),
        "ancestors": max(0, len(climb.steps) - 1),
        "finished": counts[FINISHED],
        "left": len(climb.steps)
        - sum(counts[one] for one in (FINISHED, PASSED, HIDDEN)),
        "pace": climb.pace,
    }


def _tell_search(search: sqlite3.Row | None, questions: dict) -> dict:
    asked = search and search["state"] == "attend" and questions.get(search["asks"])
    return {
        "search": search and search["id"],
        "asked": {"id": asked["id"], "said": short(asked["said"])} if asked else None,
    }


# What the user does


@router.post("", status_code=204)
def start(
    person: Annotated[str, Body()], replace: Annotated[bool, Body()] = False
) -> None:
    """From this person. When another one is there, it is said, and only replaced by a
    second request that says so."""
    with closing(open_application(data_folder())) as base:
        ask_tree(lambda tree: _start(tree, base, person, replace), unknown=NO_TREE)


def _start(
    tree: sqlite3.Connection, base: sqlite3.Connection, person: str, replace: bool
) -> dict:
    found = read_ancestry(tree, person, named=False) if person else None
    if found is None:
        raise HTTPException(404, GONE)
    if tree.execute("SELECT private FROM person WHERE id = ?", (person,)).fetchone()[0]:
        raise HTTPException(422, CONFIDENTIAL)
    known, there = read_people(tree), _read(base)
    other = there and there["person"] != person and known.get(there["person"])
    if other and not replace:
        name = " ".join(filter(None, (other.get("given"), other.get("surname"))))
        raise HTTPException(409, ANOTHER.format(name or "une personne sans nom"))
    base.execute("BEGIN IMMEDIATE")
    if there is None or there["person"] != person:
        # What it had yet to search, or asked, unless it is about the same people. The
        # answer that a model is giving is kept.
        _withdraw_others(base, {one["id"] for one in found["people"]})
        base.execute("DELETE FROM passed")
        base.execute(
            "INSERT OR REPLACE INTO climb (id, person, started_at, running)"
            " VALUES (1, ?, ?, 1)",
            (person, now()),
        )
    base.execute("UPDATE climb SET running = 1")
    base.execute("COMMIT")
    return {}


@router.put("", status_code=204)
def run(running: bool) -> None:
    """Stopped, the search in progress goes to its end, and no other one starts."""
    with closing(open_application(data_folder())) as base:
        if not base.execute("UPDATE climb SET running = ?", (running,)).rowcount:
            raise HTTPException(404, NO_CLIMB)


@router.put("/pass", status_code=204)
def leave_aside(id: str) -> None:
    """Their parents have their turn. The search of the climb about them is removed."""
    with closing(open_application(data_folder())) as base:
        if (there := _read(base)) is None:
            raise HTTPException(404, NO_CLIMB)

        def check(tree: sqlite3.Connection) -> dict:
            found = read_ancestry(tree, there["person"], named=False)
            if found is None or all(one["id"] != id for one in found["people"]):
                raise HTTPException(404, NOT_IN_IT)
            return {}

        ask_tree(check, unknown=NO_TREE)
        base.execute("BEGIN IMMEDIATE")
        base.execute("INSERT OR IGNORE INTO passed (person) VALUES (?)", (id,))
        for (line,) in base.execute(
            "SELECT id FROM research WHERE of_climb AND person = ?", (id,)
        ).fetchall():
            drop(base, line)
        base.execute("COMMIT")


@router.delete("/pass", status_code=204)
def take_back(id: str) -> None:
    with closing(open_application(data_folder())) as base:
        base.execute("DELETE FROM passed WHERE person = ?", (id,))
