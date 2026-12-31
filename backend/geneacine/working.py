"""One question at a time: Claude searches, Codex reads again, and what it confirms goes
in the tree.

`geneacine travailler` takes one line of the queue as far as it can go, then ends. It is
to be run every few minutes, never inside the web server: see agents.py. Each step is
kept before the next one starts. Stopped anywhere, even killed, the next command goes on
from there: no answer that a model gave is asked for again, and no lot is written twice.

    a_faire > en_cours (Claude) > a_relire (Codex, then the tree) > finie, or attend

The documents are read by the same command, at any hour and even when the searches are
stopped: one part of a page, then it ends too. What the user asked for comes before all
the rest. The other pages come by themselves, one every quarter of an hour: see
next_page.py. A batch of events of the tree to sort takes the place of one, before them:
see sorting.py. The searches have the time in between.

    attend > en_cours (Codex, or Claude while it rests) > lue
"""

import fcntl
import json
import logging
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from fastapi import HTTPException

from . import asking, climbing, cutting, deciphering, next_page, pieces, sorting
from .agents import LONGEST, End, Ended
from .ancestry import short
from .application import open_application
from .bin import tidy
from .deciding import NOTHING_NEW, decide, decide_kinship
from .desk import as_lot
from .gallery import UNPROTECTED, read_turned
from .images import Unprotected, Unreadable
from .kinship import keep_lead, without_known
from .news import OPEN, search_name
from .proposal import Busy, submit
from .reading import mask_for_searches, whom
from .research import (
    CONFIDENTIAL,
    PARIS,
    TURN,
    add,
    ask_user,
    leaving,
    lots_of,
    may_be_read,
    read_pace,
    set_aside,
)
from .tree import closed_file, open_to_read

log = logging.getLogger(__name__)

# Failures in a row before a line is set aside. As many sudden stops in one night, and
# it waits for the next one: what stops it could be itself.
TRIES = 3
# Proposals that nobody read again: beyond, Claude would search for nothing.
UNREAD = 3
# How many the user is told, when the tree refuses a lot.
REASONS = 3
# When a model does not say when to call it again.
REST = timedelta(hours=1)
NAMES = {"claude": "Claude", "codex": "Codex"}
WRONG = {
    End.LATE: f"n’a pas fini en {LONGEST // 60} minutes",
    End.UNREADABLE: "n’a pas donné de réponse utilisable",
    End.FAILED: "s’est arrêté sur une erreur",
}
REFUSED = "Rien n’est écrit : l’arbre a refusé ce que la relecture a laissé."
CANCELLED = "Vous aviez déjà annulé cet ajout : rien n’a été remis."
NOT_ASKED = (
    "La recherche voulait vous poser une question, mais elle parle d’une personne ou"
    " d’une famille confidentielle : elle n’a pas été gardée."
)
ENOUGH = (
    f"Après {climbing.MOST} réponses, la remontée continue sans vous demander encore :"
    " « {} »"
)
# What the command says: never a name, its answer can end in a log.
BUSY = "Une recherche est déjà en cours."
STOPPED = "Les recherches sont à l’arrêt."
NOTHING = "Rien à faire pour le moment."
SAID = {
    "a_faire": "reprendra plus tard",
    "a_relire": "attend la suite de sa relecture",
    "attend": "attend votre réponse",
    "finie": "terminée",
    "de_cote": "mise de côté",
}
SAID_OF_A_READING = {"lue": "terminée", "de_cote": "mise de côté", None: "retirée"}


def clock() -> datetime:
    return datetime.now(UTC)


def work(data: Path) -> str:
    """Take one line as far as it can go, and say where it is."""
    with _alone(data) as alone:
        if not alone:
            return BUSY
        tidy(data)
        with closing(open_application(data)) as base:
            base.row_factory = sqlite3.Row
            _tidy(data, base)
            if asked := _next_reading(data, base):
                if isinstance(asked[0], list):
                    many = f"{len(asked[0])} texte{'s' * (len(asked[0]) > 1)}"
                    return f"Tri de {many} : {_sort(data, base, *asked)}."
                state = _decipher(data, base, *asked)
                said = SAID_OF_A_READING.get(state, SAID["a_faire"])
                return f"Lecture {asked[0]} : {said}."
            if not read_pace(base)["running"]:
                return STOPPED
            line = _choose(base, _climb(base))
            if line is None:
                return NOTHING
            state = Work(data, base, line).go_on()
            _tidy(data, base)
    return f"Recherche {line} : {SAID[state]}."


@contextmanager
def _alone(data: Path) -> Iterator[bool]:
    """Whether no other command works. Linux lets the lock go with whoever held it."""
    with closed_file(data, "recherches.lock").open() as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def _tidy(data: Path, base: sqlite3.Connection) -> None:
    """Nobody else works: what still seems to was stopped suddenly."""
    base.execute("UPDATE call SET how = 'cut' WHERE how IS NULL")
    # What was handed in had been checked: it is not looked for again.
    base.execute(
        "UPDATE research SET state = iif(proposal IS NULL, 'a_faire', 'a_relire')"
        " WHERE state = 'en_cours'"
    )
    # It could be what stopped it: not for ever.
    for (number,) in base.execute(
        "SELECT id FROM reading WHERE state = 'en_cours'"
    ).fetchall():
        _fail_reading(base, number, "la lecture s’est arrêtée d’un coup")
    pieces.drop_unused(data, base)


# When


def is_time(pace: dict, now: datetime) -> bool:
    """As isTime() in words.ts: the hours can go over midnight."""
    hour, start, end = now.astimezone(PARIS).hour, pace["start"], pace["end"]
    return start <= hour < end if start < end else hour >= start or hour < end


def night_of(pace: dict, now: datetime) -> datetime:
    """When the night started. When the hour of the start comes twice, the first one."""
    here = now.astimezone(PARIS)
    start = here.replace(hour=pace["start"], minute=0, second=0, microsecond=0, fold=0)
    if start > here:
        start -= timedelta(days=1)
    return start.astimezone(UTC)


def _written(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def may_call(base: sqlite3.Connection, line: int, model: str) -> bool:
    """Whether this model can be called now for this line."""
    pace, now = read_pace(base), clock()
    if not pace["running"] or not is_time(pace, now):
        return False
    since = _written(night_of(pace, now))

    def count(query: str, *values: object) -> int:
        return base.execute(f"SELECT count({query}", values).fetchone()[0]

    if _rests(base, model):
        return False
    cut = "*) FROM call WHERE research = ? AND how = 'cut' AND made_at >= ?"
    if count(cut, line, since) >= TRIES:
        return False
    if model == "codex":
        # It was already due: the limit of a night is for the searches.
        return True
    others = "DISTINCT research) FROM call WHERE model = 'claude' AND made_at >= ?"
    others += " AND how <> 'withdrawn' AND research <> ?"
    return (
        count("*) FROM research WHERE state = 'a_relire'") < UNREAD
        and count(others, since, line) < pace["most"]
    )


def _rests(base: sqlite3.Connection, model: str) -> bool:
    query = "SELECT 1 FROM resting WHERE model = ? AND until > ?"
    return base.execute(query, (model, _written(clock()))).fetchone() is not None


def _let_rest(base: sqlite3.Connection, model: str, ended: Ended) -> None:
    """When it can be called again, if it cannot now."""
    if ended.how in (End.QUOTA, End.ABSENT):
        now = clock()
        until = ended.until if ended.until and ended.until > now else now + REST
        base.execute(
            "INSERT OR REPLACE INTO resting (model, until, why) VALUES (?, ?, ?)",
            (model, _written(until), ended.how),
        )


def _climb(base: sqlite3.Connection) -> int | None:
    """Give the climb its line, when it could start now and no question of the user can:
    finding out who comes next reads the whole tree."""
    if not climbing.is_ready(base):
        return None
    # A retry may still use the place it took earlier this night, even if a new
    # line could not. User questions keep priority over both.
    create = may_call(base, 0, "claude")
    retry = False
    for line, of_climb in base.execute(
        "SELECT id, of_climb FROM research"
        " WHERE state = 'a_faire' AND (proposed_by IS NULL OR of_climb)"
    ):
        if may_call(base, line, "claude"):
            if not of_climb:
                return None
            retry = True
    if create or retry:
        return climbing.go_on(base, create=create)
    return None


def _choose(base: sqlite3.Connection, climb_line: int | None) -> int | None:
    """What only has to be written, then what is to be read again, then the first. Once
    the climb is stopped, what it began to search stays there."""
    for line, state, decided in base.execute(
        "SELECT id, state, lot IS NOT NULL FROM research"  # noqa: S608
        " WHERE state = 'a_relire' OR state = 'a_faire' AND"
        " (NOT of_climb OR (id = ? AND EXISTS (SELECT 1 FROM climb WHERE running)))"
        f" ORDER BY state = 'a_faire', lot IS NULL, {TURN}",
        (climb_line,),
    ).fetchall():
        if state == "a_faire":
            if may_call(base, line, "claude"):
                return line
        elif decided or may_call(base, line, "codex"):
            return line
    return None


# What is read on the documents


def _next_reading(data: Path, base: sqlite3.Connection) -> tuple | None:
    """Its number and who reads it. Those that failed come after the others. Or a batch
    of texts of the tree, in the place of a page that nobody asked for."""
    model = next((one for one in deciphering.READERS if not _rests(base, one)), None)
    if model is None:
        return None
    row = base.execute(
        "SELECT id FROM reading WHERE state = 'attend' AND NOT automatic"
        " ORDER BY failures, id LIMIT 1"
    ).fetchone()
    if row:
        return row[0], model
    if next_page.is_due(base, clock()):
        found = sorting.choose(data, base, clock()) or next_page.choose(data, base)
        return (found, model) if found else None
    return None


def _sort(
    data: Path, base: sqlite3.Connection, texts: list[sorting.Text], model: str
) -> str:
    """Have them sorted, and say what came of it."""
    marked = _marked(data)

    def stop() -> bool:
        return not deciphering.is_running(base) or bool(_marked(data) - marked)

    next_page.note(base, clock())
    sorting.begin(base, texts, clock())
    try:
        ended = asking.sort(data, texts, model, stop)
    except sqlite3.OperationalError:
        raise
    except Exception as error:
        # It counts as one more failure.
        log.warning("Tri : erreur interne (%s)", type(error).__name__)
        ended = Ended(End.FAILED)
    _let_rest(base, model, ended)
    if ended.how == End.DONE:
        sorting.keep(base, ended.said)
    elif ended.how in WRONG:
        log.warning("Tri : %s %s", NAMES[model], WRONG[ended.how])
    else:
        sorting.put_back(base, texts)
    # From its end, as for a page.
    next_page.note(base, clock())
    return "terminé" if ended.how == End.DONE else SAID["a_faire"]


def _decipher(
    data: Path, base: sqlite3.Connection, number: int, model: str
) -> str | None:
    """Have it read, and say where it is: None when it is not in the queue any more."""

    def read() -> sqlite3.Row | None:
        query = "SELECT * FROM reading WHERE id = ? AND NOT removed"
        return base.execute(query, (number,)).fetchone()

    def stop() -> bool:
        # Somebody marked meanwhile can be on it: it is looked at again.
        row = read()
        return (
            row is None
            or (row["automatic"] and not deciphering.is_running(base))
            or bool(_marked(data) - marked)
        )

    marked = _marked(data)
    if not base.execute(
        "UPDATE reading SET state = 'en_cours', model = ?"
        " WHERE id = ? AND state = 'attend' AND NOT removed",
        (model, number),
    ).rowcount:
        return None
    if (asked := read()) is None:
        return None
    if asked["automatic"]:
        next_page.note(base, clock())
    cut = json.loads(asked["parts"] or "null")
    part = [asked[side] for side in ("x1", "y1", "x2", "y2")]
    # The last time stopped once everything was read: only the end is left to do.
    ready = cut and len(cut["read"]) == len(cut["parts"])
    if cut and not ready:
        part = cut["parts"][len(cut["read"])]["part"]
    try:
        if ready:
            _put_together(base, number, cut)
            row = read()
            return row and row["state"]
        ended = asking.decipher(data, asked, part, model, stop)
        _let_rest(base, model, ended)
        if ended.how == End.DONE:
            _keep_reading(base, asked, cut, ended.said)
        elif ended.how in WRONG:
            _fail_reading(base, number, f"{NAMES[model]} {WRONG[ended.how]}")
        else:
            _put_reading(base, number, "attend", asked["why"])
    except sqlite3.OperationalError:
        raise
    except (HTTPException, Unprotected) as refused:
        why = getattr(refused, "detail", UNPROTECTED)
        # When the tree cannot be read, what was read of the page must not go with it.
        passing = why in next_page.BLOCKED or getattr(refused, "status_code", 0) == 503
        if asked["automatic"] and cut and passing:
            _put_reading(base, number, "attend", asked["why"])
        elif asked["automatic"]:
            # The screen says why, as long as it is true: it comes back by itself.
            query = "DELETE FROM reading WHERE id = ? AND state = 'en_cours'"
            base.execute(query, (number,))
        else:
            _put_reading(base, number, "de_cote", why)
    except Unreadable:
        _put_reading(base, number, "de_cote", deciphering.NOT_SHOWN)
    except Exception as error:
        _fail_reading(base, number, f"erreur interne ({type(error).__name__})")
    if asked["automatic"]:
        # From its end: a slow one must not take the place of a search.
        next_page.note(base, clock())
    row = read()
    return row and row["state"]


def _keep_reading(
    base: sqlite3.Connection, asked: sqlite3.Row, cut: dict | None, said: dict
) -> None:
    """A page that is too dense is read again in parts, each kept before the next."""
    if cut:
        cut["read"].append(said)
        if len(cut["read"]) == len(cut["parts"]):
            # Before keep(), which looks at all that the merging leaves out.
            query = "UPDATE reading SET parts = ? WHERE id = ? AND state = 'en_cours'"
            base.execute(query, (json.dumps(cut, ensure_ascii=False), asked["id"]))
            _put_together(base, asked["id"], cut)
            return
    elif said["found"] == "incomplete" and _is_page(base, asked["id"]):
        turn = read_turned().get(asked["media"], 0)
        parts = cutting.cut(said["two_pages"], turn)
        cut = {"whole": said, "parts": parts, "read": []}
    if cut is None:
        deciphering.keep(base, asked["id"], said)
        return
    base.execute(
        "UPDATE reading SET state = 'attend', failures = 0, why = '', parts = ?"
        " WHERE id = ? AND state = 'en_cours'",
        (json.dumps(cut, ensure_ascii=False), asked["id"]),
    )


def _put_together(base: sqlite3.Connection, number: int, cut: dict) -> None:
    said = cutting.merge(cut["parts"], cut["read"], cut["whole"])
    deciphering.keep(base, number, said)


def _is_page(base: sqlite3.Connection, number: int) -> bool:
    query = f"SELECT 1 FROM reading WHERE id = ? AND {deciphering.PAGE}"  # noqa: S608
    return base.execute(query, (number,)).fetchone() is not None


def _fail_reading(base: sqlite3.Connection, number: int, why: str) -> None:
    log.warning("Lecture %d : %s", number, why)
    query = "SELECT failures, parts FROM reading WHERE id = ? AND state = 'en_cours'"
    if (row := base.execute(query, (number,)).fetchone()) is None:
        return
    failures, parts = row
    base.execute("UPDATE reading SET failures = failures + 1 WHERE id = ?", (number,))
    if failures + 1 < TRIES:
        _put_reading(base, number, "attend", f"{why[0].upper()}{why[1:]}.")
    elif parts:
        # What was read of the page at once is better than nothing.
        cut = json.loads(parts)
        deciphering.keep(
            base, number, deciphering.with_dropped(cut["whole"], cut["read"])
        )
    else:
        why = f"{TRIES} échecs de suite : {why}."
        _put_reading(base, number, "de_cote", why)


def _put_reading(
    base: sqlite3.Connection, number: int, state: str, why: str = ""
) -> None:
    """Unless the user removed it meanwhile."""
    query = "UPDATE reading SET state = ?, why = ? WHERE id = ? AND state = 'en_cours'"
    base.execute(query, (state, why, number))


def _marked(data: Path) -> set[str]:
    with closing(open_to_read(data)) as tree:
        return {row[0] for row in tree.execute("SELECT id FROM person WHERE private")}


# What


class Work:
    """One line, from where it was left. Each step says whether the next can start.

    The user can remove the line at any time: nothing is noted on it but in the state
    that it was thought to be in.
    """

    def __init__(self, data: Path, base: sqlite3.Connection, line: int):
        self.data, self.base, self.line = data, base, line

    def read(self) -> sqlite3.Row:
        query = "SELECT * FROM research WHERE id = ?"
        return self.base.execute(query, (self.line,)).fetchone()

    def go_on(self) -> str:
        going = True
        while going:
            row = self.read()
            try:
                if row["state"] == "a_faire":
                    going = self.search()
                elif row["state"] != "a_relire":
                    going = False
                elif row["lot"] is None:
                    going = self.review(row)
                else:
                    going = self.write(row)
            except (Busy, sqlite3.OperationalError):
                # Or the disk is full: the line is not to blame.
                raise
            except Exception as error:
                self.fail(f"erreur interne ({type(error).__name__})")
                going = False
        return self.read()["state"]

    def note(self, state: str, /, **said: object) -> bool:
        """Whether it was still in this state."""
        # The names of the columns are the ones written in this file.
        names = ", ".join(f"{name} = ?" for name in said)
        done = self.base.execute(
            f"UPDATE research SET {names} WHERE id = ? AND state = ?",  # noqa: S608
            (*said.values(), self.line, state),
        )
        return bool(done.rowcount)

    def fail(self, why: str) -> None:
        # The user only reads the last one.
        log.warning("Recherche %d : %s", self.line, why)
        # An error handling the end of the call must not discard a checked deposit.
        if self.handed_in():
            return
        self.base.execute(
            "UPDATE research SET failures = failures + 1,"
            " state = iif(state = 'en_cours', 'a_faire', state) WHERE id = ?",
            (self.line,),
        )
        if self.read()["failures"] >= TRIES:
            set_aside(self.base, self.line, f"{TRIES} échecs de suite : {why}.")

    def may_leave(self, proposal: dict) -> bool:
        """Somebody of it can have become confidential: it is then set aside."""
        with closing(open_to_read(self.data)) as tree:
            tree.execute("BEGIN")
            if leaving(tree, self.base, self.line) is None:
                return False
            mask = mask_for_searches(tree)
            if all(may_be_read(mask, lot) for lot in lots_of(proposal)):
                return True
        set_aside(self.base, self.line, CONFIDENTIAL)
        return False

    # The models

    def call(self, model: str, state: str, ask: Callable[..., Ended]) -> Ended:
        """Call it, note how it ended, and when it can be called again."""
        marked = _marked(self.data)

        def stop() -> bool:
            # Somebody marked meanwhile can be in what was already read of the tree,
            # even when the proposal does not name them: it is asked again without them.
            return (
                not read_pace(self.base)["running"]
                or self.read()["state"] != state
                or bool(_marked(self.data) - marked)
            )

        number = self.base.execute(
            "INSERT INTO call (research, model, made_at) VALUES (?, ?, ?)",
            (self.line, model, _written(clock())),
        ).lastrowid
        ended = ask(stop=stop)
        self.base.execute("UPDATE call SET how = ? WHERE id = ?", (ended.how, number))
        _let_rest(self.base, model, ended)
        return ended

    def search(self) -> bool:
        if not may_call(self.base, self.line, "claude"):
            return False
        at = clock()
        # Each has its own, to be cancelled alone.
        while self.base.execute(
            "SELECT 1 FROM research WHERE session = ? AND id <> ?",
            (search_name(at), self.line),
        ).fetchone():
            at += timedelta(seconds=1)
        started = self.note(
            "a_faire",
            session=self.read()["session"] or search_name(at),
            started_at=_written(clock()),
            proposal=None,
            review=None,
            lot=None,
            state="en_cours",
        )
        if not started:
            return False
        ask = partial(asking.search, self.data, self.line)
        ended = self.call("claude", "en_cours", ask)
        # Even when it was stopped before its end.
        if self.handed_in():
            return True
        if ended.how in WRONG:
            self.fail(f"{NAMES['claude']} {WRONG[ended.how]}")
        else:
            self.note("en_cours", state="a_faire")
        return False

    def handed_in(self) -> bool:
        row = self.read()
        return (
            row["state"] == "en_cours"
            and row["proposal"] is not None
            and self.note("en_cours", state="a_relire", failures=0)
        )

    def read_again(self, proposal: dict, ask: Callable[..., Ended]) -> object:
        """What Codex says, None when it does not now."""
        if not may_call(self.base, self.line, "codex") or not self.may_leave(proposal):
            return None
        ended = self.call("codex", "a_relire", ask)
        if ended.how == End.STOPPED:
            # By a mark, maybe: it is said at once when it is about them.
            self.may_leave(proposal)
        return self.said_by(ended)

    def said_by(self, ended: Ended) -> object:
        if ended.how == End.DONE:
            return ended.said
        if ended.how == End.WITHDRAWN:
            # Somebody of the proposal can have become confidential.
            set_aside(self.base, self.line, CONFIDENTIAL)
        elif ended.how in WRONG:
            self.fail(f"{NAMES['codex']} {WRONG[ended.how]}")
        return None

    def review(self, row: sqlite3.Row) -> bool:
        """Copy each piece, then judge what they prove, then decide."""
        proposal = json.loads(row["proposal"])
        read_again = partial(self.read_again, proposal)
        review = json.loads(row["review"] or '{"lectures": {}}')

        def keep(**more: object) -> bool:
            review.update(more)
            text = json.dumps(review, ensure_ascii=False)
            return self.note("a_relire", review=text, failures=0)

        for piece in asking.read_cited(self.base, self.line, proposal):
            number = str(piece["id"])
            if number in review["lectures"]:
                continue
            said = read_again(partial(asking.transcribe, self.data, piece))
            if said is None or not keep(lectures=review["lectures"] | {number: said}):
                return False
        copied = {int(number): said for number, said in review["lectures"].items()}
        if "avis" not in review:
            ask = partial(asking.judge, self.data, self.line, proposal, copied)
            # Without a piece, nobody is asked.
            said = read_again(ask) if copied else self.said_by(ask())
            if said is None or not keep(avis=said):
                return False
        kin = proposal.get("parente")
        if kin and "avis_parente" not in review:
            ask = partial(asking.judge, self.data, self.line, kin, copied, known=True)
            said = read_again(ask) if copied else self.said_by(ask())
            if said is None or not keep(avis_parente=said):
                return False
        lot, report = self.decide(proposal["lot"], review["avis"], copied)
        if kin:
            kept, told = self.decide_kinship(kin, review["avis_parente"], copied)
            report = f"{report} {told}"
            if not keep(parente=kept):
                return False
        # After that of what it had found before the user answered it.
        before = row["report"].replace(NOTHING_NEW, "").strip()
        report = f"{before} {report}".strip()
        text = json.dumps(lot, ensure_ascii=False)
        return self.note("a_relire", lot=text, report=report)

    # The tree

    def decide(self, said: dict, opinions: dict, copied: dict) -> tuple[dict, str]:
        """The very lot to write."""
        with closing(open_to_read(self.data)) as tree:
            tree.execute("BEGIN")
            lot, report = decide(tree, said, opinions, copied, self.read()["person"])
        return lot and as_lot(self.base, self.line, lot), report

    def decide_kinship(
        self, said: dict, opinions: dict, copied: dict
    ) -> tuple[dict | None, str]:
        acts = as_lot(self.base, self.line, without_known(said["lot"]))["actes"]
        addresses = {
            " ".join(name.split()): act.get("adresse", "") for name, act in acts.items()
        }
        with closing(open_to_read(self.data)) as tree:
            tree.execute("BEGIN")
            return decide_kinship(tree, said, opinions, copied, addresses)

    def write(self, row: sqlite3.Row) -> bool:
        lot, report = json.loads(row["lot"]), row["report"]
        proposal = json.loads(row["proposal"])
        if not self.may_leave(proposal):
            return False

        def allowed(tree: sqlite3.Connection) -> bool:
            """Asked in the batch itself: the user cannot remove it in between."""
            query = "SELECT state FROM research WHERE id = ?"
            (state,) = tree.execute(query, (self.line,)).fetchone()
            return state == "a_relire" and leaving(tree, tree, self.line) is not None

        if lot:
            found = submit(self.data, lot, write=True, allowed=allowed)
            if "refuse" in found:
                self.set_aside(found["refuse"])
                return False
            if not found["ecrit"] and "deja_ecrit" not in found:
                return False
            if "annule_par_l_utilisateur_le" in found.get("deja_ecrit", ()):
                report = f"{report} {CANCELLED}"
        self.finish(proposal, report)
        return False

    def asked_enough(self) -> bool:
        """Or somebody of whom the user knows nothing would never be finished."""
        query = "SELECT count(*) FROM waiting WHERE session = ? AND kind = 'question'"
        row = self.read()
        (answers,) = self.base.execute(
            f"{query} AND NOT ({OPEN})", (row["session"],)
        ).fetchone()
        return bool(row["of_climb"]) and answers >= climbing.MOST

    def set_aside(self, refused: list[dict]) -> None:
        with closing(open_to_read(self.data)) as tree:
            mask = mask_for_searches(tree)
        whys = dict.fromkeys(one["pourquoi"] for one in refused[:REASONS])
        shown = [f"« {why} »" for why in whys if not mask.names_masked(why)]
        set_aside(self.base, self.line, " ".join([REFUSED, *shown]))

    def finish(self, proposal: dict, report: str) -> None:
        """What it proposes comes in as what the user writes does. When it is refused,
        no search is ever told. The climb knows what comes next by itself."""
        asked = proposal["a_demander"]
        nexts = () if self.read()["of_climb"] else proposal["a_chercher"]
        if kin := json.loads(self.read()["review"] or "{}").get("parente"):
            keep_lead(self.base, self.line, kin)
        with closing(open_to_read(self.data)) as tree:
            tree.execute("BEGIN")
            for one in nexts:
                try:
                    add(tree, self.base, one["question"], one["personne"], self.line)
                except HTTPException:
                    continue
            people = whom(self.base, self.line)[self.line]
            if asked and mask_for_searches(tree).names_masked(asked, *people):
                asked, report = None, f"{report} {NOT_ASKED}"
        if asked and self.asked_enough():
            asked, report = None, f"{report} {ENOUGH.format(short(asked))}"
        if asked:
            self.note("a_relire", report=report)
            ask_user(self.base, self.line, asked)
        else:
            at = _written(clock())
            self.note("a_relire", state="finie", report=report, ended_at=at)
