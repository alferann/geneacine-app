"""What could be remarkable, and that nothing says yet: questions for the searches.

Who had the age, the sex and the country to take part in a great event; and whose other
descendants could have somebody known among them. Having lived then is not having taken
part: no bubble says it before a record does. Nothing is looked for on its own: the
user adds a question to the queue (research.py), or does not.
"""

import re
import sqlite3
from collections import Counter
from contextlib import closing
from typing import NamedTuple

from .application import open_application
from .places import plain
from .reading import mask_for_searches
from .remarkable import HOLDS, Family, Piece, say_where
from .tree import data_folder


class Service(NamedTuple):
    title: str
    first: str
    last: str
    born: range
    countries: tuple[str, ...]
    question: str


SERVICES = (
    Service(
        "A-t-il servi sous l’Empire ?",
        "1804-05-18",
        "1815-12-31",
        # From the first conscripts, of the year VII, to the last ones, called early.
        range(1773, 1796),
        ("France", "Belgique", "Luxembourg"),
        "A-t-il servi sous l’Empire, entre 1804 et 1815 ? Où chercher : registres"
        " matricules de l’armée, médaille de Sainte-Hélène, Légion d’honneur.",
    ),
    Service(
        "A-t-il fait la guerre de 1914-1918 ?",
        "1914-08-03",
        "1918-11-11",
        range(1867, 1901),
        ("France",),
        "A-t-il fait la guerre de 1914-1918 ? Où chercher : registres matricules,"
        " base des morts pour la France.",
    ),
)
# The tree already says something of it.
SERVED = re.compile(
    r"\b(milita|soldat|armee|guerre|campagnes? d|conscri|regiment|bataill|matricul"
    r"|grenadier|fusilier|mort pour la france)"
)
TWENTY = 20
KNOWN_TITLE = "Quelqu’un de connu parmi ses autres descendants ?"
KNOWN_QUESTION = (
    "Une personne connue descend-elle aussi de cette personne, ou de ses parents ?"
    " Jamais d’après un nom seul : il faut un chemin d’actes ou une généalogie publiée,"
    " maillon par maillon."
)
# The farthest ancestors have the most descendants. Beyond these, one would not choose.
MOST_KNOWN = 5
# Later, the other descendants are cousins that the user knows.
LATEST = "1900"


class Question(NamedTuple):
    person: str
    title: str
    why: list[Piece]
    question: str


def wonder(tree: sqlite3.Connection, family: Family) -> tuple[list[Question], int]:
    """The questions, and how many times somebody known was looked for."""
    asked = _read_asked()
    # A date or a place that is confidential would be guessed from the question.
    located = {
        one: birth
        for one in sorted(family.fan, key=family.is_apart)
        if (birth := family.guess_birth(one)) and birth["spot"]
    }
    searched = asked[KNOWN_QUESTION, None]
    if not located:
        return [], searched
    # A shared event can be masked even if its own private flag is clear.
    mask = mask_for_searches(tree)
    there = {
        one: birth
        for one, birth in located.items()
        if one not in mask.people
        and birth["spot"] not in mask.private["place"]
        and birth["id"] not in mask.masked_events
        and mask.is_told_of(one, birth["id"])
    }
    found = [
        question
        for service in SERVICES
        for one, birth in there.items()
        if (question := _ask_service(family, one, birth, service, mask.masked_events))
    ]
    return found + _ask_known(family, there, asked), searched


def _read_asked() -> Counter:
    """How many times each question was, by person; for nobody, those that ended."""
    found, data = Counter(), data_folder()
    # Opening it would create it.
    if not (data / "application.sqlite").exists():
        return found
    with closing(open_application(data)) as base:
        for question, person, state in base.execute(
            "SELECT question, person, state FROM research"
        ):
            found[question, person] += 1
            found[question, None] += state == "finie"
    return found


def _ask_service(
    family: Family, person: str, birth: dict, service: Service, hidden: set[str]
) -> Question | None:
    first, last = (int(birth[name][:4]) for name in ("date_min", "date_max"))
    if (
        family.sex[person] != "M"
        or first not in service.born
        or last not in service.born
        or family.dead_by(person, max(service.first, f"{first + TWENTY}"))
    ):
        return None
    own = [one for one in family.own(person) if one["id"] not in hidden]
    before = [
        one
        for one in own
        if one["spot"] and (one["date_min"] or "9999") <= service.last
    ]
    # Born there, and still there as far as the tree knows.
    latest = max(before, key=lambda one: one["date_min"], default=birth)
    if any(
        family.spots[one["spot"]]["country"] not in service.countries
        for one in (birth, latest)
    ):
        return None
    for one in own:
        first_day, last_day = one["date_min"] or "", one["date_max"] or "9999"
        meanwhile = first_day <= service.last and last_day >= service.first
        if meanwhile and SERVED.search(plain(f"{one['type']} {one['description']}")):
            return None
    aged = ", il pouvait en avoir l’âge"
    if birth["type"] == "Birth" and first == last:
        start, end = int(service.first[:4]), int(service.last[:4])
        aged = f", il aurait eu de {start - first} à {end - first} ans"
        aged += f" entre {start} et {end}"
    why = [*_tell_birth(family, person, birth), aged]
    why.append(". Rien ne dit qu’il y ait pris part.")
    return Question(person, service.title, why, service.question)


def _tell_birth(family: Family, person: str, birth: dict) -> list[Piece]:
    born = "baptisé" if birth["type"] != "Birth" else "né"
    said = [f"{born}{family.agree(person)} {birth['when']}"]
    said += say_where(birth, family.spots)
    return said if birth["proof"] in HOLDS else [*said, " (date à prouver)"]


def _ask_known(
    family: Family, there: dict[str, dict], asked: Counter
) -> list[Question]:
    """About those where what is sure stops, from the farthest. A couple has the same
    descendants: once."""
    found, partners, left = [], set(), MOST_KNOWN
    for person, birth in reversed(there.items()):
        already = asked[KNOWN_QUESTION, person]
        if (
            family.is_apart(person)
            or family.above.get(person)
            or birth["date_max"] >= LATEST
            or person in partners
            or not (already or left)
        ):
            continue
        left -= not already
        partners |= {one for both in family.couples if person in both for one in both}
        why = [*_tell_birth(family, person, birth), ". D’autres familles que la vôtre"]
        why.append(" peuvent en descendre.")
        found.append(Question(person, KNOWN_TITLE, why, KNOWN_QUESTION))
    return found
