"""What a model says of the events of the tree: grave, worth telling, or in every life.
No list of words can tell them all: see ordinary.py, that serves until then.

What leaves is the sort of an event and its description, by batches, numbered in no
order: never who, when nor where. Only of the ancestors of the fan as it opens, whose
events make its bubbles. The living may be told to the searches and to who reads the
documents, and to nobody else: here `Mask` hides them, as it does what is confidential.

A text is asked once: the verdict is kept with it in application.sqlite, never in the
tree, and is good for whoever has the same. Corrected, it is another text.

The answer is a number and one of three words. A trapped text can do no more than have
its batch sorted wrong; where that would silence grave words, they are asked alone.
Nothing here calls a model: `geneacine travailler` does, in the place of a page and no
more often. See working.py and asking.py.
"""

import random
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from .ancestry import read_ancestry
from .application import open_application
from .deciphering import is_running
from .gedcom import EVENTS
from .ordinary import COMMON, VERDICTS, is_grave
from .reading import FACTS, MASKED, Mask
from .remarkable import (
    HOLDS,
    ROUTINE,
    WORDLESS,
    Family,
    is_meaningful,
    weigh_words,
)
from .tree import open_to_read

# Of one batch: how many texts, and how many letters in all.
MOST, LETTERS = 100, 20_000
# How many times a text is asked in vain. Each time its batch is so many times smaller:
# the one that cannot be sorted does not take the others with it.
TRIES, SMALLER = 3, 5
# After a failure the pages have their turn.
LATER = timedelta(hours=1)
# Without a word more, they say nothing that a model would have to sort.
STANDARD = {
    *(ROUTINE | WORDLESS),
    *(kind for kinds in EVENTS.values() for kind in kinds),
    *FACTS.values(),
}

# The sort of an event, and its description: as the fan shows them, cut when too long.
type Text = tuple[str, str]


class Sorted(NamedTuple):
    """What is kept of each text."""

    verdicts: dict[Text, str]
    # How many times in a row it was asked in vain.
    failures: dict[Text, int]
    # Whether what is not sorted will be.
    running: bool = True
    # Those to ask again, alone.
    doubted: Collection[Text] = frozenset()

    def is_left(self, text: Text) -> bool:
        return text not in self.verdicts and not self.is_given_up(text)

    def is_given_up(self, text: Text) -> bool:
        return self.failures.get(text, 0) >= TRIES


def read_sorted(base: sqlite3.Connection) -> Sorted:
    doubted = set()
    found = Sorted({}, {}, is_running(base), doubted)
    for kind, said, verdict, failures, alone in base.execute(
        "SELECT kind, said, verdict, failures, doubted FROM sorted"
    ):
        if alone:
            doubted.add((kind, said))
        if verdict:
            found.verdicts[kind, said] = verdict
        else:
            found.failures[kind, said] = failures
    return found


# What may leave


def _find_bearing(
    family: Family, people: Collection[str], wanted: Callable[[Text], bool]
) -> dict[Text, list[str]]:
    """What there is to sort, and the events that say it."""
    bearing = defaultdict(list)
    for key, event in family.events.items():
        kind, said = text = event["type"], event["description"]
        if (
            event["proof"] in HOLDS
            and (is_meaningful(said) or (is_meaningful(kind) and kind not in STANDARD))
            and not family.happened.about.get(key, {}).keys().isdisjoint(people)
            and wanted(text)
        ):
            bearing[text].append(key)
    return bearing


def find_texts(
    tree: sqlite3.Connection,
    family: Family,
    people: Collection[str],
    wanted: Callable[[Text], bool],
) -> list[Text]:
    """Those of these people that may leave, among those that are `wanted`."""
    bearing = _find_bearing(family, people, wanted)
    if not bearing:
        return []
    mask = Mask(tree)

    def there(key: str) -> set[str]:
        return mask.subjects(*family.happened.there[key])

    # What can speak of somebody hidden, by their name or by a recent year that is not
    # of those it is about. Nothing leaves either of whoever is in a confidential
    # family: it could say how.
    found, dated = [], {}
    for text, keys in bearing.items():
        told = [
            key
            for key in keys
            if key not in mask.masked_events
            and family.events[key]["spot"] not in mask.private["place"]
        ]
        # Whole: a name must not be cut before it is recognised.
        query = "SELECT type || ' ' || description FROM event WHERE id = ?"
        whole = {key: tree.execute(query, (key,)).fetchone()[0] for key in told}
        # One of them alone can say of whom it speaks.
        if told and not any(mask.names_masked(whole[key], *there(key)) for key in told):
            found.append(text)
            dated[text] = [
                (whole[key], there(key))
                for key in told
                if mask.text(whole[key], len(whole[key]), years=()) == MASKED
            ]
    years = mask.years_by(
        {one for told in dated.values() for _, who in told for one in who}
    )

    def explains(whole: str, people: set[str]) -> bool:
        theirs = set().union(*(years[one] for one in people))
        return mask.text(whole, len(whole), years=theirs) != MASKED

    return [text for text in found if all(explains(*one) for one in dated[text])]


def _find_first(data: Path, wanted: Callable[[Text], bool]) -> list[Text]:
    """Those of the fan as it opens, on one state of the tree."""
    with closing(open_to_read(data)) as tree:
        tree.execute("BEGIN")
        family = Family(tree, read_ancestry(tree, named=False)["people"])
        return find_texts(tree, family, family.fan.keys(), wanted)


def may_leave(data: Path, texts: Iterable[Text]) -> bool:
    """Asked again just before: the tree can have changed since they were chosen."""
    asked = {*texts}
    return asked == {*_find_first(data, asked.__contains__)}


# What comes next


def choose(data: Path, base: sqlite3.Connection, at: datetime) -> list[Text]:
    """The next batch, those that never failed first; none for a while after a
    failure."""
    query = "SELECT max(tried_at) FROM sorted WHERE verdict IS NULL"
    (last,) = base.execute(query).fetchone()
    if last and at - LATER < datetime.fromisoformat(last) <= at:
        return []
    known = read_sorted(base)
    left = _find_first(data, known.is_left)
    # The order of the tree says who is near whom.
    random.shuffle(left)
    if left and all(text in known.doubted for text in left):
        return [min(left, key=lambda text: known.failures.get(text, 0))]
    left = [text for text in left if text not in known.doubted]
    failures = {text: known.failures.get(text, 0) for text in left}
    fewest = min(failures.values(), default=0)
    first = [text for text in left if failures[text] == fewest]
    batch, letters = [], 0
    for text in first[: MOST // SMALLER**fewest]:
        letters += sum(map(len, text))
        if batch and letters > LETTERS:
            break
        batch.append(text)
    return batch


def begin(base: sqlite3.Connection, texts: Iterable[Text], at: datetime) -> None:
    """As a failure, until it ends otherwise: a sudden stop is one too."""
    base.executemany(
        "INSERT INTO sorted (kind, said, failures, tried_at) VALUES (?, ?, 1, ?)"
        " ON CONFLICT (kind, said) DO UPDATE"
        " SET failures = failures + 1, tried_at = excluded.tried_at",
        [(*text, at.isoformat(timespec="seconds")) for text in texts],
    )


def put_back(base: sqlite3.Connection, texts: Iterable[Text]) -> None:
    """Nobody is to blame: a pause, a quota, a mark."""
    base.executemany(
        "UPDATE sorted SET failures = failures - 1, tried_at = NULL"
        " WHERE kind = ? AND said = ?",
        texts,
    )


def understand(answer: object, texts: Collection[Text]) -> dict[Text, str] | None:
    """Each text with its verdict. None when one is missing, or there twice, or when
    there is anything else: nothing of such an answer is kept."""
    if not (isinstance(answer, dict) and answer.keys() == {"avis"}):
        return None
    given = answer["avis"]
    if not isinstance(given, list) or not all(
        isinstance(one, dict)
        and one.keys() == {"numero", "avis"}
        and type(one["numero"]) is int
        and one["avis"] in VERDICTS
        for one in given
    ):
        return None
    if sorted(one["numero"] for one in given) != [*range(1, len(texts) + 1)]:
        return None
    verdicts = {one["numero"]: one["avis"] for one in given}
    return {text: verdicts[number] for number, text in enumerate(texts, 1)}


def keep(base: sqlite3.Connection, verdicts: Mapping[Text, str]) -> None:
    # Another text of the batch can have asked for it.
    doubted = [
        text
        for text, verdict in verdicts.items()
        if verdict == COMMON and len(verdicts) > 1 and is_grave(" : ".join(text))
    ]
    base.executemany(
        "UPDATE sorted SET doubted = 1, failures = 0, tried_at = NULL"
        " WHERE kind = ? AND said = ?",
        doubted,
    )
    base.executemany(
        "UPDATE sorted SET verdict = ?, failures = 0 WHERE kind = ? AND said = ?",
        [(verdict, *text) for text, verdict in verdicts.items() if text not in doubted],
    )


# What the user sees


def read_kept(data: Path) -> Sorted:
    """Without creating anything: this is only looked at."""
    if not (data / "application.sqlite").exists():
        return Sorted({}, {})
    with closing(open_application(data)) as base:
        return read_sorted(base)


class Left(NamedTuple):
    """What a model has not sorted of this fan."""

    waiting: int
    failed: int
    # Those that it never will and that our words leave without a bubble: they can be
    # wrong, and a silence shows.
    silent: Collection[Text]


def find_left(tree: sqlite3.Connection, family: Family, known: Sorted) -> Left:
    def is_unsorted(text: Text) -> bool:
        return text not in known.verdicts

    people = family.fan.keys()
    first = read_ancestry(tree, named=False)["people"]
    if first and first[0]["id"] != family.centre:
        # Around somebody else: only those that the first fan has too ever leave.
        people &= {one["id"] for one in first[1:]}
    left = find_texts(tree, family, people, is_unsorted)
    waiting = {text for text in left if not known.is_given_up(text)}
    silent = {
        text
        for text in _find_bearing(family, family.fan.keys(), is_unsorted)
        if text not in waiting and weigh_words(*text) == COMMON
    }
    return Left(len(waiting), len(left) - len(waiting), silent)


def find_common(family: Family) -> set[Text]:
    """What a model said to be in every life."""
    return {text for text, said in family.verdicts.items() if said == COMMON}


def find_who(family: Family, texts: Collection[Text]) -> dict[Text, dict[str, None]]:
    """Of whom the tree says it, in this fan."""
    found = defaultdict(dict)
    for key, event in family.events.items():
        text = event["type"], event["description"]
        if event["proof"] in HOLDS and text in texts:
            for one in family.happened.about.get(key, ()):
                # What they marked has its line among the facts.
                if one in family.fan and (one, key) not in family.marked:
                    found[text][one] = None
    return found
