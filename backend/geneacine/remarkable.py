"""What is remarkable among the ancestors: rare in their family, and proved, or said to
be probable. Worked out from the tree, without any AI: attributing.py has the others.

A finder gives what passes a bar of its own, and among how many; fun_facts.py then
leaves out what is common in this very family. Neither an estimated date nor a link
without a source gives anything, nor do dates that cannot be: see impossible.py.

What the tree says of a life is grave, worth telling or in every life: `Family.weigh`
is the only place that says which, by what a model sorted (sorting.py), or else by its
words.

Whatever is grave is there like the rest, in the very words of the tree: nothing is
softened, nor left out. A sentence says no more than its events do.
"""

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import date as Day
from itertools import pairwise
from math import asin, cos, radians, sin, sqrt
from typing import NamedTuple

from .ancestry import BIRTHS, DEATHS, FEMININE, PROOFS
from .atlas import read_spots
from .chronology import Happened, Tie, reach_from
from .dates import MONTHS
from .impossible import find_impossible
from .living import COUPLE
from .ordinary import (
    COMMON,
    GRAVE,
    STANDS_OUT,
    VAGUE,
    is_common,
    is_common_trade,
    is_grave,
    is_striking,
)
from .ordinary import DEATHS as COMMON_DEATHS
from .ordinary import KINDS as ORDINARY
from .origins import Lines
from .person import SIDES
from .places import plain
from .stories import MOST_LETTERS, count_years, in_words, say_place

# What is doubtful is not remarkable: a story, or nothing at all, is not enough.
HOLDS = ("prouve", "connu", "probable")
# The bars, in years, in children and in kilometres. The youngest, then the oldest.
OLD = 90
APART = 20
PARENTS = {"mother": (15, 47), "father": (16, 65)}
CHILDREN = 12
FAR = 500
# How many people whose trade is known make one of them rare.
TRADES = 10
# How many days from one to the other are still together.
TOGETHER = 7
# How many names a sentence can have.
NAMES = 6
# The end of a couple is not in every life.
PARTED = ("Divorce", "Divorce Filing", "Annulment")
# What is in any life says nothing remarkable; nor do some others without a word more.
ROUTINE = {
    *BIRTHS,
    *DEATHS,
    *(one for one in COUPLE if one not in PARTED),
    *("Adult Christening", "Adopted", "Bar Mitzvah", "Bas Mitzvah", "Bat Mitzvah"),
    *("Blessing", "Census", "Confirmation", "Degree", "Education", "First Communion"),
    *("Graduation", "Number of Marriages", "Occupation", "Probate", "Religion"),
    *("Residence", "Retirement", "Will"),
}
WORDLESS = {
    *("Cause Of Death", "Elected", "Medical Information", "Military Service"),
    *("Nobility Title", "Property", "Unknown"),
}
# What somebody can have known at twenty: the day, the country, and how to say it.
HISTORY = (
    ("1572-08-24", "France", "au massacre de la Saint-Barthélemy"),
    ("1715-09-01", "France", "à la mort de Louis XIV"),
    ("1755-11-01", "Portugal", "au tremblement de terre de Lisbonne"),
    ("1789-07-14", "France", "à la prise de la Bastille"),
    ("1793-01-21", "France", "à l’exécution de Louis XVI"),
    ("1804-12-02", "France", "au sacre de Napoléon"),
    ("1805-10-21", "Royaume-Uni", "à la bataille de Trafalgar"),
    ("1808-05-02", "Espagne", "au soulèvement de Madrid contre Napoléon"),
    ("1814-05-17", "Norvège", "à la signature de la Constitution norvégienne"),
    ("1815-06-18", "France", "à la bataille de Waterloo"),
    ("1830-10-04", "Belgique", "à l’indépendance de la Belgique"),
    ("1848-04-27", "France", "à l’abolition de l’esclavage par la France"),
    ("1848-09-12", "Suisse", "à la naissance de l’État fédéral suisse"),
    ("1861-03-17", "Italie", "à la proclamation du royaume d’Italie"),
    ("1870-09-04", "France", "à la proclamation de la IIIe République"),
    ("1871-01-18", "Allemagne", "à la proclamation de l’Empire allemand"),
    ("1908-12-28", "Italie", "au tremblement de terre de Messine"),
    ("1910-10-05", "Portugal", "à la proclamation de la République portugaise"),
    ("1914-08-03", "France", "à l’entrée en guerre de 1914"),
    ("1916-04-24", "Irlande", "à l’insurrection de Pâques, à Dublin"),
    ("1918-11-11", "France", "à l’armistice de 1918"),
    ("1918-11-11", "Pologne", "à l’indépendance retrouvée de la Pologne"),
    ("1939-09-01", "Pologne", "à l’invasion de la Pologne"),
    ("1944-08-25", "France", "à la libération de Paris"),
    ("1989-11-09", "Allemagne", "à la chute du mur de Berlin"),
)
YOUTH = range(15, 31)
TWENTY = 20
# By how many generations each of a couple is from the ancestor that both have.
COUSINS = {
    (1, 1): "un frère et une sœur",
    (1, 2): "un oncle ou une tante, et l’enfant de son frère ou de sa sœur",
    (2, 2): "des cousins germains",
    (3, 3): "des cousins issus de germains",
}
MULTIPLE = {2: "Des jumeaux", 3: "Des triplés", 4: "Des quadruplés"}
SISTERS = {2: "Des jumelles", 3: "Des triplées", 4: "Des quadruplées"}


class Named(NamedTuple):
    """Somebody in a sentence, until they have their number in the answer."""

    key: str


type Piece = str | dict | Named


class Fact(NamedTuple):
    # Whose cell it is tied to.
    person: str
    title: list[Piece]
    said: list[Piece]
    events: list[str]
    links: Iterable[Tie] = ()
    # The more, the rarer.
    size: float = 1
    # Another person or an event, when they can have several facts of this kind.
    other: str = ""
    # Those who are lit with them.
    people: Iterable[str] = ()
    # Where a model read it, when it is not of the tree: see attributing.py.
    read: dict | None = None
    # All the way to somebody known, out of the tree too: see kinship.py.
    path: dict | None = None
    # Of what was lived: it goes before the others.
    grave: bool = False
    # Other events that say the very same: a mark on one of them is on this fact.
    same: Iterable[str] = ()
    # Not so when only a mark of the user keeps it here.
    rare: bool = True


# How many it is one of, then those that pass the bar.
type Found = tuple[int, list[Fact]]


class Span(NamedTuple):
    """When somebody was born or died, by the event that says it. Nobody knows how long
    before a baptism."""

    first: str | None
    last: str
    event: dict

    @property
    def key(self) -> str:
        return self.event["id"]

    @property
    def when(self) -> str:
        return self.event["when"]

    @property
    def day(self) -> str | None:
        """The very day. The first of January most often stands for a year."""
        known = self.first == self.last and self.last[4:] != "-01-01"
        return self.last if known else None


class Family:
    """The ancestors of the fan and those around them, with only what holds."""

    def __init__(
        self,
        tree: sqlite3.Connection,
        ancestors: list[dict],
        verdicts: Mapping[tuple[str, str], str] | None = None,
        marked: Collection[tuple[str, str]] = (),
    ):
        # The person and the event of what the user kept or hid: whoever sorts them, it
        # stays.
        self.marked = marked
        # What a model said of a sort and a description: see sorting.py.
        self.verdicts = verdicts or {}
        self.spots = {one["id"]: one for one in read_spots(tree)}
        self.happened = Happened(tree, self.spots)
        self.events = self.happened.events
        self.sex = dict(tree.execute("SELECT id, sex FROM person"))
        keys = [one["id"] for one in ancestors]
        self.centre = keys[0] if keys else None
        # Without the one at the centre, whom nothing may hide.
        self.fan = dict.fromkeys(keys[1:])
        near = defaultdict(list)
        for child, one in zip(keys, ancestors, strict=True):
            for link in (one[role] for role in SIDES if role in one):
                parent = keys[link["person"]]
                tie = Tie(PROOFS.index(link["proof"]), child, parent)
                near[child].append((parent, tie))
        # What makes the place of each in the family uncertain, None when nothing does.
        self.ties = reach_from(keys[0], near) if keys else {}

        parents = Lines(tree).parents
        _, self.wrong = find_impossible(tree, parents)
        # By birth: who is the child of whom.
        self.above: dict[str, dict[str, Tie]] = defaultdict(dict)
        self.below: dict[str, dict[str, Tie]] = defaultdict(dict)
        for child, links in parents.items():
            for role, link in links.items():
                if link["proof"] in HOLDS and "adopted" not in link:
                    tie = Tie(PROOFS.index(link["proof"]), child, link["person"])
                    self.above[child][role] = self.below[link["person"]][child] = tie
        self._own: dict[str, dict[str, list[dict]]] = defaultdict(dict)
        for key, those in self.happened.own.items():
            event = self.events[key]
            for person in those:
                self._own[person].setdefault(event["type"], []).append(event)
        self.births = self._read_spans([*BIRTHS])
        self.deaths = self._read_spans(["Death"])
        self.couples = self._read_couples()

    def weigh(self, event: dict) -> str:
        """GRAVE, STANDS_OUT or COMMON: what a model said of these very words, and else
        what they say by themselves."""
        said = event["type"], event["description"]
        return self.verdicts.get(said) or weigh_words(*said)

    def is_lived(self, event: dict) -> bool:
        """Whether it says something that is not in every life. A trade that is not
        grave has to be rare as well: see find_trades()."""
        said = self.weigh(event)
        told = said == GRAVE or (said == STANDS_OUT and event["type"] != "Occupation")
        return told and event["proof"] in HOLDS

    def is_apart(self, person: str) -> bool:
        """Whether only a doubtful link ties them to the family."""
        tie = self.ties[person]
        return tie is not None and PROOFS[tie.rank] not in HOLDS

    def own(self, person: str) -> list[dict]:
        """What they lived themselves and that holds."""
        lived = self._own.get(person, {}).values()
        return [one for those in lived for one in those if one["proof"] in HOLDS]

    def dead_by(self, person: str, day: str) -> bool:
        """Even an unsourced death casts doubt on a later sign of life."""
        return any(
            (end["date_max"] or "9999") <= day
            for kind in DEATHS
            for end in self._own.get(person, {}).get(kind, ())
        )

    def guess_birth(self, person: str) -> dict | None:
        """The best there is, even without a source: enough for a question, and never
        for a fact."""
        if person in self.births:
            return self.births[person].event
        return next(
            (
                one
                for kind in BIRTHS
                for one in self._own.get(person, {}).get(kind, ())
                if person not in self.wrong and one["date_min"] and one["date_max"]
            ),
            None,
        )

    def _read_spans(self, kinds: list[str]) -> dict[str, Span]:
        """From exact dates only, and none when two versions cannot both be true."""
        found = {}
        for person in self._own.keys() - self.wrong:
            for kind in kinds:
                versions = self._own[person].get(kind, ())
                sure = [
                    one for one in versions if one["sure"] and one["proof"] in HOLDS
                ]
                if not sure:
                    continue
                best = min(sure, key=lambda one: PROOFS.index(one["proof"]))
                first, last = best["date_min"], best["date_max"]
                if all(
                    (one["date_min"] or "") <= last
                    and (one["date_max"] or "9999") >= first
                    for one in versions
                ):
                    late = kind in BIRTHS and kind != "Birth"
                    found[person] = Span(None if late else first, last, best)
                break
        return found

    def _read_couples(self) -> dict[tuple[str, str], tuple[list[str], list[Tie]]]:
        """Each once, with what says that they were one: their wedding, or a child."""
        found = {}
        for key, couples in self.happened.couples.items():
            event = self.events[key]
            if event["type"] in COUPLE and event["proof"] in HOLDS:
                for both in couples.values():
                    found.setdefault(tuple(sorted(both)), ([key], []))
        for links in self.above.values():
            both = tuple(sorted({link.other for link in links.values()}))
            if len(both) == 2:
                found.setdefault(both, ([], [*links.values()]))
        return found

    def drawn_couples(self) -> Iterator[tuple[str, str, list[str], list[Tie]]]:
        """Those of whom one at least is in the fan, who comes first."""
        for (one, other), supports in self.couples.items():
            if one in self.fan:
                yield one, other, *supports
            elif other in self.fan:
                yield other, one, *supports

    def agree(self, person: str) -> str:
        return FEMININE.get(self.sex[person], "(e)")

    def are_women(self, people: Iterable[str]) -> bool:
        return all(self.sex[one] == "F" for one in people)


# How to say it


def _say(text: str, *pieces: str | dict | list[Piece]) -> list[Piece]:
    """The sentence with a piece in the place of each @: somebody by their key, what the
    tree says, or a list of them. What the tree says is never in the text itself."""
    first, *rest = text.split("@")
    said: list[Piece] = [first]
    for piece, after in zip(pieces, rest, strict=True):
        named = Named(piece) if isinstance(piece, str) else piece
        said += [*(named if type(named) is list else [named]), after]
    return said


def _list(keys: Iterable[str]) -> list[Piece]:
    """ "Ada, Bo et Cyd"."""
    those = [*keys]
    if len(those) > NAMES:
        return _say(f"{'@, ' * NAMES}et {len(those) - NAMES} autres", *those[:NAMES])
    return _say(
        " et ".join(filter(None, (", ".join("@" * (len(those) - 1)), "@"))), *those
    )


def _aged(start: Span, end: Span) -> tuple[int, str]:
    """The fewest years between the two, and how to say it. Not up to a baptism."""
    least = count_years(start.last, end.first)
    sure = start.first and count_years(start.first, end.last) == least
    return least, f"{'' if sure else 'au moins '}{least} ans"


def _apart(one: str, other: str) -> int:
    first, last = (Day.fromisoformat(day).toordinal() for day in (one, other))
    return last - first


def _birthday(day: str) -> str:
    _, month, number = day.split("-")
    first = "er" * (number == "01")
    return f"{int(number)}{first} {MONTHS['gregorian'][int(month) - 1]}"


def say_where(event: dict, spots: dict[str, dict]) -> list[Piece]:
    if not event["spot"]:
        return []
    before, name, after = say_place(event["place"], spots[event["spot"]]["wide"])
    return [before, {"said": name}, after]


# What they lived


def is_meaningful(text: str) -> bool:
    """Not a missing value, imported as a word or a punctuation mark."""
    return any(c.isalpha() for c in text) and plain(text).strip() not in {
        "inconnu",
        "inconnue",
        "non renseigne",
        "non renseignee",
        "unknown",
    }


def weigh_words(kind: str, said: str) -> str:
    if kind == "Occupation":
        told = is_meaningful(said) and not is_common_trade(said)
    elif kind in ROUTINE or is_common(kind, ORDINARY):
        told = is_striking(said)
    elif kind == "Cause Of Death" and is_common(said, COMMON_DEATHS):
        told = False
    else:
        wordless = kind in WORDLESS or is_common(kind, VAGUE)
        told = (not wordless and is_meaningful(kind)) or is_meaningful(said)
    if not told:
        return COMMON
    return GRAVE if is_grave(f"{kind} : {said}") else STANDS_OUT


def find_lived(family: Family) -> Found:
    """In the words of the tree, the rarest first. None is ever too common to be told:
    what a whole line went through would be left out."""
    drawn = {}
    for key, event in family.events.items():
        those = [one for one in family.happened.about[key] if one in family.fan]
        if family.is_lived(event) or (
            event["type"] != "Occupation"
            and event["proof"] in HOLDS
            and any((one, key) in family.marked for one in those)
        ):
            drawn[key] = those
    # Entered twice, it was lived once.
    same = defaultdict(list)
    for key, those in drawn.items():
        if those:
            event = family.events[key]
            told = [event[name] for name in ("type", "description", "when", "spot")]
            if event["type"] == "Occupation":
                # As censuses do: one trade, whenever it was noted.
                told = ["Occupation", _name_trade(event)]
            same[*those, *told].append(key)
    kinds = Counter(family.events[key]["type"] for key, *_ in same.values())
    facts = []
    for keys in same.values():
        # A second version, less sure, does not weaken the first.
        ranks = {one: PROOFS.index(family.events[one]["proof"]) for one in keys}
        best = [one for one in keys if ranks[one] == min(ranks.values())]
        key, those = best[0], drawn[best[0]]
        event = family.events[key]
        named, when = {"type": event["type"]}, event["when"]
        # Happened already bounds the description and marks any cut. Its last
        # words can be the ones that say how somebody served, or was acquitted.
        quoted = {"said": event["description"]}
        where = say_where(event, family.spots)
        said = [when and f"{when}, ", "l’arbre note pour ", *_list(those), " : ", named]
        if event["description"]:
            title = [named, " : ", quoted]
            said += [*where, ", « ", quoted, " »."]
        else:
            title = [named, when and f", {when}"]
            said += [*where, "."]
        size = 1 / kinds[event["type"]]
        more = {"grave": family.weigh(event) == GRAVE, "same": keys}
        facts.append(
            Fact(those[0], title, said, best, (), size, key, those[1:], **more)
        )
    return 0, facts


def find_witnesses(family: Family) -> Found:
    """Who was about twenty at a great event of the country where they were born, when
    no other ancestor was of the same age. It is not to have taken part in it."""
    facts = []
    for day, country, name in HISTORY:
        ages = defaultdict(list)
        for person in family.births.keys() & family.fan.keys():
            birth = family.births[person]
            spot = family.spots.get(birth.event["spot"])
            if birth.first and spot and spot["country"] == country:
                age = count_years(birth.last, day)
                if age in YOUTH and age == count_years(birth.first, day):
                    ages[age].append(person)
        alive = [
            (abs(age - TWENTY), age, *those, *later)
            for age, those in ages.items()
            if len(those) == 1 and (later := _find_later(family, those[0], day))
        ]
        if not alive:
            continue
        far, age, person, event, links = min(alive, key=lambda one: one[:2])
        birth, on = family.births[person], f"{_birthday(day)} {int(day[:4])}"
        said = f"@ est né{family.agree(person)} {birth.when} et avait {age} ans {name}"
        facts.append(
            Fact(
                person,
                [f"Avait {age} ans {name}"],
                _say(f"{said}, le {on}.", person),
                [birth.key, event],
                links,
                -far,
                day,
            )
        )
    return 0, facts


def _find_later(family: Family, person: str, day: str) -> tuple[str, list[Tie]] | None:
    """Something that says that they were still alive, and through which link."""
    if family.dead_by(person, day):
        return None
    for event in family.own(person):
        if (
            event["type"] not in ("Probate", "Burial", "Cremation")
            and (event["date_min"] or "") > day
        ):
            return event["id"], []
    # A father can be dead already.
    for child, link in (
        family.below[person].items() if family.sex[person] == "F" else ()
    ):
        birth = family.births.get(child)
        if birth and (birth.first or "") > day:
            return birth.key, [link]
    return None


# The same days


def find_birthdays(family: Family) -> Found:
    """Generations in a row who were born on the same day of the year."""
    days = {one: span.day for one, span in family.births.items() if span.day}
    measured, same = 0, {}
    for child in days.keys() & family.above.keys():
        for link in family.above[child].values():
            if link.other in family.fan and link.other in days:
                measured += 1
                if days[child][4:] == days[link.other][4:]:
                    same.setdefault(child, link)
    facts = []
    for first in same.keys() - {link.other for link in same.values()}:
        chain, links = [first], []
        while (link := same.get(chain[0])) and link.other not in chain:
            links.append(link)
            chain.insert(0, link.other)
        birthday, many = _birthday(days[first]), in_words(len(chain))
        years = ", ".join(str(int(days[one][:4])) for one in chain)
        born = "nées" if family.are_women(chain) else "nés"
        facts.append(
            Fact(
                chain[0],
                [f"{many.capitalize()} générations nées un {birthday}"],
                _say(f"@ sont {born} un {birthday}, en {years}.", _list(chain)),
                [family.births[one].key for one in chain],
                links,
                len(chain),
                people=chain[1:],
            )
        )
    # Of two chains that go up to the same person, the longest.
    longest = {one.person: one for one in sorted(facts, key=lambda one: one.size)}
    return measured, [*longest.values()]


def find_anniversaries(family: Family) -> Found:
    """Those who died on their birthday."""
    measured, facts = 0, []
    for person in family.fan:
        birth, death = family.births.get(person), family.deaths.get(person)
        if not (birth and death and birth.day and death.day):
            continue
        measured += 1
        age, e = count_years(birth.day, death.day), family.agree(person)
        if birth.day[4:] == death.day[4:] and age:
            title = [f"Mort{e} le jour de ses {age} ans"]
            said = _say(f"@ est né{e} {birth.when} et mort{e} {death.when}.", person)
            facts.append(Fact(person, title, said, [birth.key, death.key]))
    return measured, facts


def find_ends(family: Family) -> Found:
    """Couples who died together, or nearly."""
    measured, facts = 0, []
    for one, other, events, links in family.drawn_couples():
        end, second = family.deaths.get(one), family.deaths.get(other)
        if not (end and second and end.day and second.day):
            continue
        measured += 1
        days = abs(_apart(end.day, second.day))
        if days <= TOGETHER:
            far = f"à {days} jour{'s' * (days > 1)} d’écart" if days else "le même jour"
            text = f"@ est mort{family.agree(one)} {end.when} et @ {second.when}."
            facts.append(
                Fact(
                    one,
                    [f"Un couple mort {far}"],
                    _say(text, one, other),
                    [end.key, second.key, *events],
                    links,
                    -days,
                    other,
                    [other],
                )
            )
    return measured, facts


def find_childbirths(family: Family) -> Found:
    """Mothers who died within some days of a birth. Nothing says of what."""
    measured, facts = 0, []
    for mother in family.fan:
        death = family.deaths.get(mother)
        if family.sex[mother] != "F" or not (death and death.day):
            continue
        for child, link in family.below[mother].items():
            birth = family.births.get(child)
            if not (birth and birth.day):
                continue
            measured += 1
            days = _apart(birth.day, death.day)
            if 0 <= days <= TOGETHER:
                after = f"{days} jour{'s' * (days > 1)} après" if days else "le jour de"
                text = f"@ est né{family.agree(child)} {birth.when}"
                facts.append(
                    Fact(
                        mother,
                        [f"Morte {after} la naissance de son enfant"],
                        _say(
                            f"{text}, et sa mère, @, est morte {death.when}.",
                            child,
                            mother,
                        ),
                        [birth.key, death.key],
                        [link],
                        -days,
                        child,
                        [child],
                    )
                )
    return measured, facts


def find_twins(family: Family) -> Found:
    """Born of the same mother on the same day, or during the same night."""
    measured, facts = 0, []
    for mother in family.fan:
        links = family.below[mother] if family.sex[mother] == "F" else {}
        births = ((family.births.get(child), child) for child in links)
        born = sorted(
            (birth.day, child) for birth, child in births if birth and birth.day
        )
        measured += bool(born)
        groups = [born[:1]]
        for before, after in pairwise(born):
            if _apart(before[0], after[0]) > 1:
                groups.append([])
            groups[-1].append(after)
        for twins in ([one for _, one in group] for group in groups if len(group) > 1):
            # The bubble goes to the one who is in the fan.
            drawn = next((one for one in twins if one in family.fan), mother)
            others = sorted({mother, *twins} - {drawn})
            dates = dict.fromkeys(family.births[one].when for one in twins)
            when = " et ".join(dates)
            names = SISTERS if family.are_women(twins) else MULTIPLE
            many = names.get(len(twins), f"Une naissance de {len(twins)} enfants")
            facts.append(
                Fact(
                    drawn,
                    [many],
                    _say(f"@ a mis au monde @ {when}.", mother, _list(twins)),
                    [family.births[one].key for one in twins],
                    [links[one] for one in twins],
                    len(twins),
                    others[0],
                    others,
                )
            )
    return measured, facts


# Ages


def find_long_lives(family: Family) -> Found:
    measured, facts = 0, []
    for person in family.fan:
        birth, death = family.births.get(person), family.deaths.get(person)
        if not (birth and death):
            continue
        measured += 1
        age, aged = _aged(birth, death)
        if age >= OLD:
            e = family.agree(person)
            born = f"{'né' if birth.first else 'baptisé'}{e} {birth.when}"
            said = _say(f"@, {born}, est mort{e} {death.when}, à {aged}.", person)
            keys = [birth.key, death.key]
            facts.append(Fact(person, [f"A vécu {aged}"], said, keys, size=age))
    return measured, facts


def find_gaps_in_couples(family: Family) -> Found:
    measured, facts = 0, []
    for one, other, events, links in family.drawn_couples():
        birth, second = family.births.get(one), family.births.get(other)
        if not (birth and second):
            continue
        older, younger = sorted((birth, second), key=lambda span: span.last)
        if not younger.first:
            continue
        measured += 1
        years, said = _aged(older, younger)
        if years >= APART:
            first = "est né" if birth.first else "a été baptisé"
            next_one = "est né" if second.first else "a été baptisé"
            text = f"@ {first}{family.agree(one)} {birth.when}"
            text += f" et @ {next_one}{family.agree(other)} {second.when}."
            facts.append(
                Fact(
                    one,
                    [f"Un couple à {said} d’écart"],
                    _say(text, one, other),
                    [birth.key, second.key, *events],
                    links,
                    years,
                    other,
                    [other],
                )
            )
    return measured, facts


def find_parents(family: Family) -> Found:
    """Whoever had a child very early, or very late."""
    measured, facts = 0, []
    for child, links in family.above.items():
        birth = family.births.get(child)
        for role, link in links.items() if birth and birth.first else ():
            parent, start = link.other, family.births.get(link.other)
            if parent not in family.fan or not start:
                continue
            measured += 1
            age, said = _aged(start, birth)
            early, late = PARENTS[role]
            # "At least fourteen" is not early.
            if age >= late or (age <= early and said[0].isdigit()):
                text = f"@ avait {said} à la naissance de @, {birth.when}."
                facts.append(
                    Fact(
                        parent,
                        [f"{'Père' if role == 'father' else 'Mère'} à {said}"],
                        _say(text, parent, child),
                        [start.key, birth.key],
                        [link],
                        abs(age - (early + late) / 2),
                        child,
                        [child],
                    )
                )
    return measured, facts


# Families


def find_large_families(family: Family) -> Found:
    # Both parents had them, most of the time: once is enough.
    all_of_them = {
        frozenset(family.below[person]): person
        for person in reversed(family.fan)
        if family.below[person]
    }
    return len(all_of_them), [
        Fact(
            person,
            [f"A eu {len(children)} enfants"],
            _say(f"L’arbre relie @ à {len(children)} enfants.", person),
            [],
            family.below[person].values(),
            len(children),
            people=children,
        )
        for children, person in all_of_them.items()
        if len(children) >= CHILDREN
    ]


def find_double_unions(family: Family) -> Found:
    """Two families joined by several couples: brothers who married two sisters."""
    unions = defaultdict(list)
    for both, supports in family.couples.items():
        homes = [
            frozenset(link.other for link in family.above.get(one, {}).values())
            for one in both
        ]
        if homes[0] != homes[1] and all(len(home) == 2 for home in homes):
            unions[frozenset(homes)].append((both, *supports))
    measured, facts = 0, []
    for homes, couples in unions.items():
        # Its key is the same whatever the order in which the tree gives them.
        people = sorted({one for both, *_ in couples for one in both})
        drawn = [one for one in people if one in family.fan]
        measured += bool(drawn)
        if not drawn or len(couples) == 1:
            continue
        others = [one for one in people if one != drawn[0]]
        own = {link.other for link in family.above[drawn[0]].values()}
        (home,) = homes - {frozenset(own)}
        said = " ; ".join("@" for _ in couples)
        links = [link for one in people for link in family.above[one].values()]
        facts.append(
            Fact(
                drawn[0],
                [f"{in_words(len(couples)).capitalize()} couples entre deux familles"],
                _say(
                    f"Leurs parents sont les mêmes d’un couple à l’autre : {said}.",
                    *(_list(both) for both, *_ in couples),
                ),
                [key for _, events, _ in couples for key in events],
                [*(link for *_, those in couples for link in those), *links],
                len(couples),
                min(home),
                others,
            )
        )
    return measured, facts


def find_cousins(family: Family) -> Found:
    """Couples who have an ancestor in common, at most three generations above."""
    measured, facts = 0, []
    for one, other, events, links in family.drawn_couples():
        ways, others = _climb(family, one), _climb(family, other)
        if not (ways and others):
            continue
        measured += 1
        far = {
            key: tuple(sorted((len(ways[key]), len(others[key]))))
            for key in ways.keys() & others.keys()
        }
        steps = min(far.values(), key=lambda both: (sum(both), both), default=None)
        if steps not in COUSINS:
            continue
        shared = sorted(key for key in far if far[key] == steps)
        facts.append(
            Fact(
                one,
                [f"Un couple entre parents : {COUSINS[steps]}"],
                _say(
                    "@ et @ descendent tous les deux de @.", one, other, _list(shared)
                ),
                events,
                [*links, *(tie for key in shared for tie in ways[key] + others[key])],
                -sum(steps),
                other,
                [other, *shared],
            )
        )
    return measured, facts


def _climb(family: Family, person: str) -> dict[str, list[Tie]]:
    """Their closest ancestors, each with the links that lead there."""
    ways: dict[str, list[Tie]] = {person: []}
    queue = [person]
    for key in queue:
        if len(ways[key]) < max(COUSINS)[0]:
            for link in family.above.get(key, {}).values():
                if link.other not in ways:
                    ways[link.other] = [*ways[key], link]
                    queue.append(link.other)
    del ways[person]
    return ways


# Places and trades


def find_journeys(family: Family) -> Found:
    """From where somebody was born to the furthest place of their life."""
    measured, facts = 0, []
    for person in family.fan.keys() - family.wrong:
        life = [one for one in family.own(person) if _is_mapped(family, one)]
        births = [one for one in life if one["type"] in BIRTHS]
        after = [one for one in life if one["type"] not in BIRTHS]
        # Two records that disagree on where they were born: from neither.
        if not after or len({one["spot"] for one in births}) != 1:
            continue
        measured += 1
        birth = births[0]
        far, event = max(
            ((_measure(family, birth, one), one) for one in after),
            key=lambda both: both[0],
        )
        if far >= FAR:
            about = f"{round(far, -1 if far < 1000 else -2):,.0f}".replace(
                ",", "\u00a0"
            )
            born, start_of = (
                ("est né", "sa naissance")
                if birth["type"] == "Birth"
                else ("a été baptisé", "son baptême")
            )
            text = f"@ {born}{family.agree(person)}@ ; l’arbre note aussi : @@"
            start, end = (say_where(one, family.spots) for one in (birth, event))
            facts.append(
                Fact(
                    person,
                    [f"À {about} km de {start_of}"],
                    _say(
                        f"{text}, à environ {about} km à vol d’oiseau.",
                        *(person, start, {"type": event["type"]}, end),
                    ),
                    [birth["id"], event["id"]],
                    size=far,
                )
            )
    return measured, facts


def _is_mapped(family: Family, event: dict) -> bool:
    spot = family.spots.get(event["spot"])
    return bool(spot and spot["latitude"] is not None and not spot["wide"])


def _measure(family: Family, one: dict, other: dict) -> float:
    """In kilometres, on a round Earth."""
    (up, across), (down, along) = (
        (radians(spot["latitude"]), radians(spot["longitude"]))
        for spot in (family.spots[event["spot"]] for event in (one, other))
    )
    half = sin((down - up) / 2) ** 2
    half += cos(up) * cos(down) * sin((along - across) / 2) ** 2
    return 2 * 6371 * asin(sqrt(min(1, half)))


def _name_trade(event: dict) -> str:
    return re.sub(r"\W+", " ", plain(event["description"])).strip()


def find_trades(family: Family) -> Found:
    """What only one of them did. It takes enough known trades to say that one is rare,
    and what most people did is not, even when a single one of them did."""
    holders: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for person in family.fan:
        for event in family.own(person):
            if event["type"] == "Occupation" and is_meaningful(event["description"]):
                holders[_name_trade(event)][person].append(event)
    measured = len({one for those in holders.values() for one in those})
    facts = []
    for those in holders.values():
        for person, events in those.items():
            event, keys = events[0], [one["id"] for one in events]
            key, weights = keys[0], {*map(family.weigh, events)}
            rare = STANDS_OUT in weights and len(those) == 1 and measured >= TRADES
            kept = any((person, one) in family.marked for one in keys)
            # A grave one is told among what they lived.
            if GRAVE in weights or not (rare or kept):
                continue
            trade = {"said": event["description"][:MOST_LETTERS]}
            said = [*_say("@ a pour métier « @ »", person, trade)]
            said += [event["when"] and f", {event['when']}", "."]
            more = {"other": key, "same": keys, "rare": rare}
            facts.append(Fact(person, ["Métier : ", trade], said, [key], **more))
    return measured, facts


# What finds each kind, and among what it is one of so many. Where that is None, nothing
# is too common to be told.
KINDS: dict[str, tuple[Callable[[Family], Found], str | None]] = {
    "vecu": (find_lived, None),
    "generations": (
        find_birthdays,
        "liens entre un enfant et un parent dont les deux jours de naissance sont sûrs",
    ),
    "ensemble": (find_ends, "couples dont les deux jours de décès sont sûrs"),
    "naissance": (
        find_childbirths,
        "naissances dont le jour est sûr, comme celui du décès de la mère",
    ),
    "cousins": (find_cousins, "couples dont les parents sont connus"),
    "temoin": (find_witnesses, None),
    "longevite": (find_long_lives, "ancêtres dont l’âge au décès est sûr"),
    "jumeaux": (find_twins, "mères dont un enfant au moins a un jour de naissance sûr"),
    "alliance": (find_double_unions, "paires de familles qu’un couple relie"),
    "voyage": (find_journeys, "ancêtres dont deux lieux de vie sont sur la carte"),
    "parent": (find_parents, "naissances où l’âge d’un parent est sûr"),
    "ecart": (find_gaps_in_couples, "couples dont les deux naissances sont sûres"),
    "fratrie": (find_large_families, "ancêtres ou couples dont un enfant est connu"),
    "anniversaire": (
        find_anniversaries,
        "ancêtres dont les jours de naissance et de décès sont sûrs",
    ),
    "metier": (find_trades, "ancêtres dont le métier est connu"),
}
