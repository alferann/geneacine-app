"""The short stories of the chronology, in sentences of the application, never of an AI.

One sentence is one event, and says which. It is a list of pieces: a text is a sentence
of ours, and what comes from the tree is an object, to be shown as it is.
"""

import re
from typing import NamedTuple

from .ancestry import FEMININE
from .dates import tell
from .places import parts, plain

type Piece = str | dict

# A name or a remark is repeated in each sentence: no real one is as long.
MOST_LETTERS = 120
UNKNOWN = "?"
# What a sentence takes beside its texts, about.
SENTENCE = 200

# What somebody does or undergoes. {e} agrees with them.
DOES = {
    "Birth": "naît",
    "Baptism": "est baptisé{e}",
    "Christening": "est baptisé{e}",
    "Adopted": "est adopté{e}",
    "First Communion": "fait sa première communion",
    "Confirmation": "est confirmé{e}",
    "Ordination": "est ordonné{e}",
    "Residence": "habite",
    "Census": "est recensé{e}",
    "Military Service": "sert dans l’armée",
    "Emigration": "émigre",
    "Immigration": "immigre",
    "Naturalization": "est naturalisé{e}",
    "Retirement": "prend sa retraite",
    "Will": "fait son testament",
    "Death": "meurt",
    "Burial": "est inhumé{e}",
    "Cremation": "est incinéré{e}",
}
# Alone, with somebody, and both together.
UNITES = {
    "Marriage": ("se marie", "épouse", "se marient"),
    "Engagement": ("se fiance", "se fiance avec", "se fiancent"),
    "Marriage Banns": (
        "publie ses bans de mariage",
        "publie ses bans de mariage avec",
        "publient leurs bans de mariage",
    ),
    "Marriage License": (
        "obtient une autorisation de mariage",
        "obtient une autorisation de mariage avec",
        "obtiennent une autorisation de mariage",
    ),
    "Marriage Contract": (
        "signe un contrat de mariage",
        "signe un contrat de mariage avec",
        "signent un contrat de mariage",
    ),
    # "D’avec" is right before any name, "de" is not.
    "Divorce": ("divorce", "divorce d’avec", "divorcent"),
}
UNITES["Marriage Settlement"] = UNITES["Marriage Contract"]
TOGETHER = {"Residence": "habitent", "Census": "sont recensé{e}"}
CHILDREN = {"M": "fils", "F": "fille"}
# What a link that does not hold is worth, in the label of a doubt.
DOUBTS = {
    "probable": "probable",
    "recit": "connu par un récit",
    "sans_source": "sans source",
}
# The same of a fact. Without a source, its sign says so.
FACTS = {"probable": "probable", "recit": "selon un récit"}
# It starts the name of a spot, and "à" does not go before it.
COMMON = (
    "abbaye allee asile avenue basilique boulevard camp canton caserne cathedrale"
    " chapelle chateau chemin cimetiere clinique college commune couvent departement"
    " domaine ecole eglise faubourg ferme gare hameau hopital hospice ile impasse"
    " lieu lycee mairie maison manoir maternite monastere moulin orphelinat palais"
    " paroisse place port presbytere prieure prison province quai quartier region"
    " residence route rue sanatorium synagogue temple usine village ville"
    " bourg cite mas villa"
    " a au aux chez dans en entre inconnu inconnue pres sans sous sur vers"
).split() + ["lieu dit"]
# The longest of them, and more: to fold a whole name can take a thousand times longer.
MOST_COMMON = 20
UNITS = (
    "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze"
    " quinze seize dix-sept dix-huit dix-neuf"
).split()
TENS = "- - vingt trente quarante cinquante soixante - quatre-vingt -".split()


class Who(NamedTuple):
    """Somebody, with their number in the answer."""

    number: int
    given: str
    full: str
    sex: str

    @classmethod
    def read(cls, number: int, person: dict) -> "Who":
        names = [person.get(name, "") for name in ("given", "surname")]
        # Many trees write "?" for a name that nobody knows, maybe only one of the two.
        known = any(name not in ("", UNKNOWN) for name in names)
        full = " ".join(filter(None, names)) if known else ""
        first = person.get("call") or next(iter(names[0].split()), "")
        given = first if first != UNKNOWN else ""
        return cls(number, _brief(given or full), _brief(full), person["sex"])

    def named(self, name: str, unknown: str) -> dict:
        return {"person": self.number, "text": name or unknown}


class Place(NamedTuple):
    """How the sentences say one, found once for all of them."""

    number: int
    # Alone, as between brackets; and in a sentence: before it, and its name there.
    name: str
    before: str | None
    there: str

    @classmethod
    def read(cls, number: int, label: str, wide: bool) -> "Place":
        """`wide` for a whole region."""
        before, there, after = say_place(label, wide)
        name = _brief(next(iter(parts(label)), label))
        return cls(number, name, None if after else before, _brief(there))


class Event(NamedTuple):
    """What a sentence needs of one."""

    number: int
    type: str
    # The days it can have been, and whether nothing in its date is vague.
    first: str | None
    last: str | None
    sure: bool
    when: str
    place: Place | None
    description: str
    # What it is worth by itself.
    proof: str = "prouve"


def read_when(date: dict) -> tuple[str, bool]:
    """How a sentence says a date, and whether it can be counted from."""
    vague = date.get("quality") or (date.get("newyear") and not date.get("dualdated"))
    return _brief(tell(date)), date["kind"] == "exact" and not vague


class Story:
    """About somebody, or about a couple."""

    def __init__(self, *heroes: Who):
        self.heroes = heroes
        self.sentences: list[dict] = []
        # What they take, about: the texts of the tree come again in each of them.
        self.weight = 0
        # The last date that was written, when the next one can be counted from it.
        self._since: Event | None = None
        # The place of the last sentence, for "y".
        self._here: int | None = None

    def add(
        self,
        event: Event,
        others: list[Event],
        partner: Who | None = None,
        child: tuple[Who, str] | None = None,
    ) -> None:
        """What happened, then the `others` that say it differently. `child` is a child
        of the couple, whose birth it is, with the label of the link."""
        sure = event.sure and not others
        later = _say_later(self._since, event) if self._since and sure else None
        said = self._tell_child(event, *child) if child else self._tell(event, partner)
        self._write(event, later or event.when, ", ", *said)
        # One date out of two at least is written in full.
        self._since = event if sure and not later else None
        for other in others:
            _, where = self._place(other, there=False)
            found = ("selon une autre version, c’est ", other.when)
            self._write(other, *found, *([",", *where] if where else ()))
            # "Y" would not say in which of the two places.
            self._here = None

    def _write(self, event: Event, *pieces: Piece) -> None:
        joined: list[Piece] = []
        worth = FACTS.get(event.proof)
        for piece in (*pieces, f" ({worth})." if worth else "."):
            if isinstance(piece, str) and joined and isinstance(joined[-1], str):
                joined[-1] += piece
            elif piece:
                joined.append(piece)
        first = joined[0]
        joined[0] = first[0].upper() + first[1:]
        self.weight += SENTENCE + sum(
            len(one if isinstance(one, str) else next(reversed(one.values())))
            for one in joined
        )
        self.sentences.append({"event": event.number, "pieces": joined})

    def _tell(self, event: Event, partner: Who | None) -> list[Piece]:
        kind, both = event.type, len(self.heroes) > 1
        after: list[Piece] = []
        if kind == "Occupation" and event.description and not both:
            verb = "a pour métier"
            after = [" « ", {"said": _brief(event.description)}, " »"]
        elif kind == "Residence" and not event.place:
            verb = None
        elif kind in UNITES:
            alone, united, together = UNITES[kind]
            verb = together if both else united if partner else alone
            if partner and not both:
                after = [" ", partner.named(partner.full, "une personne inconnue")]
        else:
            verb = (TOGETHER if both else DOES).get(kind)
        if verb is None:
            return self._note(event)
        # Where an emigrant left from, or went to: the records do not tell which.
        there, where = self._place(
            event, there=kind != "Occupation", unsure=kind == "Emigration"
        )
        if there:
            verb = _there(verb)
        verb = verb.replace("{e}", self._agree())
        return [*self._subject(), f" {verb}", *after, *where]

    def _tell_child(self, event: Event, child: Who, proof: str) -> list[Piece]:
        kin = CHILDREN.get(child.sex, "enfant")
        if child.given:
            who = [f"leur {kin} ", child.named(child.given, "")]
        else:
            who = ["leur ", child.named("", kin)]
        doubt = f" (lien {DOUBTS[proof]})" if proof in DOUBTS else ""
        there, where = self._place(event)
        verb = _there(DOES[event.type]) if there else DOES[event.type]
        verb = verb.replace("{e}", FEMININE.get(child.sex, "(e)"))
        return [*who, f"{doubt} {verb}", *where]

    def _note(self, event: Event) -> list[Piece]:
        """What has no sentence of its own: its type, that the interface translates, and
        the words of the tree."""
        subject = self._subject()
        pronouns = {"il": "lui", "ils": "eux"}
        whom = [pronouns.get(one, one) if type(one) is str else one for one in subject]
        _, where = self._place(event, there=False)
        said = event.description
        words = [", « ", {"said": _brief(said)}, " »"] if said else []
        noted = {"type": _brief(event.type)}
        return ["l’arbre note pour ", *whom, " : ", noted, *where, *words]

    def _pronoun(self) -> str | None:
        """Once they are named, when there is a right one."""
        if not self.sentences:
            return None
        sexes = {one.sex for one in self.heroes}
        return "il" if "M" in sexes else "elle" if sexes == {"F"} else None

    def _subject(self) -> list[Piece]:
        """Their names, then a pronoun."""
        if pronoun := self._pronoun():
            return [pronoun + ("s" if len(self.heroes) > 1 else "")]
        names = [one.named(one.given, "cette personne") for one in self.heroes]
        return names if len(names) == 1 else [names[0], " et ", names[1]]

    def _agree(self) -> str:
        # "Cette personne" is feminine, whoever it is.
        named = self._pronoun() is None
        sexes = {"F" if named and not one.given else one.sex for one in self.heroes}
        if len(self.heroes) == 1:
            return FEMININE.get(*sexes, "(e)")
        return "s" if "M" in sexes else "es" if sexes == {"F"} else "(e)s"

    def _place(
        self, event: Event, *, there: bool = True, unsure: bool = False
    ) -> tuple[bool, list[Piece]]:
        """Whether "y" says it, and what to write when it does not."""
        here, self._here = self._here, None
        if event.place is None:
            return False, []
        number, name, before, short = event.place
        if unsure or before is None:
            return False, [" (", {"place": number, "text": name}, ")"]
        self._here = number
        if there and here == number:
            return True, []
        return False, [before, {"place": number, "text": short}]


def tell_doubt(proof: str, one: Who, other: Who | None) -> list[Piece]:
    """That somebody is of the family only through this link. Without a second end, it
    is the one with brothers and sisters whose parents nobody knows."""
    worth = f"seulement {DOUBTS[proof]}" if proof == "probable" else DOUBTS[proof]
    unknown = "une personne inconnue"
    # The son has often the name of his father.
    alike = other and one.full == other.full
    return [
        f"Le lien avec la famille tient à un maillon {worth}, entre ",
        one.named(one.full, unknown),
        " et son parent, " if alike else " et ",
        other.named(other.full, unknown) if other else "ses frères et sœurs",
        ".",
    ]


def say_place(label: str, wide: bool) -> tuple[str, str, str]:
    """What is before its name, its name, and what is after: "à", "au", "aux", or
    brackets when the right word is not sure, as for a region."""
    name = next(iter(parts(label)), label)
    first, _, rest = name.partition(" ")
    article = {"le": " au ", "les": " aux "}.get(first.casefold())
    # "La Souterraine" is a village, "La Clinique" is not.
    bare = rest if first.casefold() == "la" else re.sub("^[Ll]['’]", "", name)
    word = bare.partition(" ")[0]
    common = len(word) <= MOST_COMMON and plain(word) in COMMON
    odd = any(c.isdigit() for c in name) or common
    if wide or odd or not (article or name[0].isupper()):
        return " (", name, ")"
    return (article, rest, "") if article and rest else (" à ", name, "")


def in_words(number: int) -> str:
    """From 0 to 99."""
    if number < len(UNITS):
        return UNITS[number]
    ten, rest = divmod(number, 10)
    if ten in (7, 9):  # they count from the ten before
        ten, rest = ten - 1, rest + 10
    if not rest:
        return TENS[ten] + ("s" if ten == 8 else "")
    joint = " et " if rest in (1, 11) and ten != 8 else "-"
    return TENS[ten] + joint + UNITS[rest]


def _say_later(one: Event, other: Event) -> str | None:
    """How long after, only when nothing can make it wrong. None when the date must be
    written."""
    if _whole_year(other) and one.first[:4] == one.last[:4] == other.first[:4]:
        return "la même année"
    if one.last == other.first:
        same_day = one.first == one.last and other.first == other.last
        return "le même jour" if same_day else None
    if one.last > other.first:
        return None
    if _whole_year(one) and _whole_year(other):
        # The year is all that is known of both, and it is what is counted.
        years = int(other.first[:4]) - int(one.first[:4])
    else:
        years = count_years(one.last, other.first)
        if years != count_years(one.first, other.last):
            return None
    if not 0 < years < 100:
        return None
    return f"{in_words(years)} an{'s' if years > 1 else ''} plus tard"


def _whole_year(event: Event) -> bool:
    first, last = event.first, event.last
    return first[:4] == last[:4] and (first[4:], last[4:]) == ("-01-01", "-12-31")


def count_years(first: str, last: str) -> int:
    return int(last[:4]) - int(first[:4]) - (last[4:] < first[4:])


def _there(verb: str) -> str:
    """With "y": "s’y marie", "y naît"."""
    return f"s’y {verb[3:]}" if verb.startswith("se ") else f"y {verb}"


def _brief(text: str) -> str:
    return text if len(text) <= MOST_LETTERS else text[:MOST_LETTERS] + "…"
