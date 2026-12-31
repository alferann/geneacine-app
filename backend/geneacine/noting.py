"""What a model notes as remarkable on a page, while it reads it: each fact with the
words of the page that say it.

A fact whose words are not in the text that was read is refused. What the model left out
and what was refused are both kept with their reason, `left`: a silence shows.
"""

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence

from .subjects import plain

# What a fact can be of. The last two are only curious: the others were lived.
CURIOUS = ("metier", "autre")
KINDS = (
    *("guerre", "engagement", "justice", "esclavage", "exil", "epreuve"),
    *("distinction", *CURIOUS),
)
# To have been a member, to have volunteered and to have been forced are not the same.
STATUSES = ("membre", "volontaire", "appele", "force", "non_dit", "sans_objet")
# Shown of a page; and beyond the last one, the answer makes no sense.
MOST_FACTS, MOST_LEFT, MOST_NOTED = 50, 100, 1000
MOST_TITLE, MOST_CONTEXT, MOST_WHY = 100, 400, 200
# A passage that has no longer word says nothing.
WORD = 4
# What two texts can share without saying the same thing, and how many letters tell a
# word from another: "condamné" and "condamnation" are one.
SMALL = {
    *("a", "an", "au", "d", "de", "du", "en", "et", "il", "l", "la", "le", "s", "sa"),
    *("se", "elle", "ont"),
    *("ans", "apres", "aux", "avec", "dans", "des", "est", "etait", "ete", "fut"),
    *("les", "par", "pour", "que", "qui", "ses", "son", "sont", "sur", "une"),
}
STEM = 5
# On a form.
LABEL = re.compile(r"(?<= )(pr[eé]noms?|noms?(?: de famille)?|surnoms?)(?= )")

NOT_THERE = "Les mots cités ne sont pas dans le texte lu."
TOO_MANY = "Cette page dit trop de faits pour les montrer tous."
LOST = "Relevé en lisant une partie de la page, et plus dans son texte complet."


def refuse(fact: Mapping, why: str) -> dict:
    what = fact["title"] or fact["words"][:MOST_TITLE]
    return {"what": what, "why": why, "refused": True}


def count_unsaid(many: int) -> dict:
    what = f"{many} autre{'s' * (many > 1)} fait{'s' * (many > 1)} de cette page"
    return {"what": what, "why": TOO_MANY, "refused": True}


def place(acts: Sequence[dict], facts: Iterable[dict]) -> tuple[list, list]:
    """The facts with the lines that say them, counted through all the acts, in that
    order; then those that no line says."""
    read, number = [], 0
    for act in acts:
        read.append((Act(act["lines"]), number))
        number += len(act["lines"])
    placed, lost = [], []
    for one in facts:
        lines = _find(read, one["words"], one.get("who", ""))
        if lines and one["title"]:
            placed.append(one | dict(zip(("line", "last"), lines, strict=True)))
        else:
            lost.append(one)
    return sorted(placed, key=lambda one: one["line"]), lost


def _find(acts: list, words: str, who: str) -> tuple[int, int] | None:
    if not any(len(word) >= WORD for word in spaced(words).split()):
        return None
    # A register can repeat the very same sentence in several records.
    first = None
    for act, number in acts:
        if lines := act.find(words):
            match = number + lines[0], number + lines[1]
            if not spaced(who) or act.names(who):
                return match
            first = first or match
    # The words are still there to check even if nobody can be named.
    return first


class Act:
    """The letters of an act, one after the other, and where its words and its lines
    are in them: a word cut at the end of a line is found whole or as it is written."""

    def __init__(self, lines: Sequence[dict]):
        self.letters, self.lines = "", []
        self.starts, self.ends = set(), set()
        for line in lines:
            self.lines.append(len(self.letters))
            for word in spaced(line["text"]).split():
                self.starts.add(len(self.letters))
                self.letters += word
                self.ends.add(len(self.letters))
        self.form = _read_form(lines)

    def find(self, text: str) -> tuple[int, int] | None:
        """The first and the last line of these words, None when they are not there."""
        wanted = spaced(text).replace(" ", "")
        at = self.letters.find(wanted) if wanted else -1
        while at >= 0:
            end = at + len(wanted)
            if at in self.starts and end in self.ends:
                first, last = (
                    bisect_right(self.lines, one) - 1 for one in (at, end - 1)
                )
                return first, last
            at = self.letters.find(wanted, at + 1)
        return None

    def names(self, who: str) -> bool:
        """Together, or on the two lines of a form."""
        return self.find(who) is not None or spaced(who) in self.form


def _read_form(lines: Sequence[dict]) -> set[str]:
    """The name on "Nom : ..." and "Prénoms : ...", whole, in both orders. Nothing when
    there are several: nobody knows which go together."""
    found = {"n": [], "p": []}
    for line in lines:
        # A label, then what follows it up to the next one.
        parts = LABEL.split(f" {spaced(line['text'])}")
        for label, said in zip(parts[1::2], parts[2::2], strict=True):
            if label[0] in found:
                found[label[0]].append(said.strip())
    if any(len(those) != 1 or not those[0] for those in found.values()):
        return set()
    (surname,), (given,) = found.values()
    return {f"{given} {surname} ", f"{surname} {given} "}


def spaced(text: str) -> str:
    said = unicodedata.normalize("NFC", text).casefold()
    return "".join(f"{word} " for word in re.findall(r"\w+", said))


def stems(text: str) -> set[str]:
    """What tells it from another: "SS", "un" an and the "2e" zouaves too."""
    return {
        word[:STEM] for word in re.findall(r"\w+", plain(text)) if word not in SMALL
    }


def stems_of(fact: Mapping) -> set[str]:
    """Without its year, that is compared by itself."""
    return stems(fact["title"]) - {str(fact.get("year"))}


def is_told(title: set[str], other: set[str]) -> bool:
    """A missing word can be what distinguishes forced service from volunteering."""
    return bool(title) and title <= other


def merge(acts: Sequence[dict], answers: Iterable[dict]) -> dict:
    """The facts of a page read in parts, that lie a little over each other, placed in
    its one text. Nothing for one that was read before facts were noted."""
    facts, left, gone = [], [], []
    noted = [one for one in answers if "facts" in one]
    for said in noted:
        placed, lost = place(acts, said["facts"])
        # Two of the same part are two facts.
        facts += [one for one in placed if not any(_is_same(one, had) for had in facts)]
        left += [one for one in said["left"] if one not in left]
        gone += lost
    for one in gone:
        if not any(_same_fact(one, other) for other in facts):
            left.append(refuse(one, LOST))
    facts.sort(key=lambda one: one["line"])
    if not noted:
        return {}
    withheld = [one for said in noted for one in said.get("withheld", ())]
    return {"facts": facts, "left": left, "withheld": withheld + gone}


def _is_same(one: dict, other: dict) -> bool:
    return (
        one["line"] <= other["last"]
        and other["line"] <= one["last"]
        and _same_fact(one, other)
    )


def _same_fact(one: dict, other: dict) -> bool:
    return all(
        one.get(key) == other.get(key) for key in ("kind", "who", "status", "year")
    ) and is_told(stems_of(one), stems_of(other))
