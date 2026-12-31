"""A page too dense to be read at once: the parts it is read in, and the single text
that they make together.

The parts lie a little over each other, so that a line cut by the edge of one is whole
in the next: it is then there twice, and only the larger of the two stays.
"""

from collections.abc import Sequence
from difflib import SequenceMatcher

from . import noting
from .deciphering import WHOLE, upright, with_dropped

# Each as it is seen, in shares of the page: left, top, right and bottom.
BANDS = {
    "le haut de la page": (0, 0, 1, 0.38),
    "le milieu de la page": (0, 0.31, 1, 0.69),
    "le bas de la page": (0, 0.62, 1, 1),
}
# Two pages side by side, one after the other.
QUARTERS = {
    "le haut de la page de gauche": (0, 0, 0.53, 0.54),
    "le bas de la page de gauche": (0, 0.46, 0.53, 1),
    "le haut de la page de droite": (0.47, 0, 1, 0.54),
    "le bas de la page de droite": (0.47, 0.46, 1, 1),
}
# Of the smaller of two places, how much the other covers when both are of one line. And
# of the shorter of two texts, how much is in the other.
COVERED, ALIKE = 0.5, 0.6


def cut(two_pages: bool, turn: int) -> list[dict]:
    """The parts of a page, in the order in which they are read. `below` is said of one
    that goes on from the one before."""
    parts = QUARTERS if two_pages else BANDS
    return [
        {
            "name": name,
            "part": upright(seen, WHOLE, turn),
            "below": seen[1] > 0,
        }
        for name, seen in parts.items()
    ]


def merge(parts: Sequence[dict], answers: Sequence[dict], whole: dict) -> dict:
    """One answer from that of each part. `whole` is the first one, of the page seen at
    once: it says what the page is, better than any part of it."""
    acts: list[dict] = []
    for part, said in zip(parts, answers, strict=True):
        before = [line for act in acts for line in act["lines"]]
        last = acts[-1] if acts and part["below"] else None
        for at, act in enumerate(said["acts"]):
            fresh = []
            # The answer stays as it was given: with_dropped compares with it.
            for line in map(dict, act["lines"]):
                twin = next((one for one in before if _is_same(one, line)), None)
                if twin is None:
                    fresh.append(line)
                    continue
                # Each only once: two lines that follow each other can look the same.
                before = [one for one in before if one is not twin]
                landmark = twin["landmark"] or line["landmark"]
                if _size(line["place"]) > _size(twin["place"]):
                    twin.update(line)
                twin["landmark"] = landmark
            # Cut by the edge, it is one act.
            if last and at == 0 and len(fresh) < len(act["lines"]):
                last["lines"] += fresh
            elif fresh:
                acts.append(act | {"lines": fresh})
    # Empty bands cannot turn a page with legible lines into a blank page.
    if not acts and whole["acts"]:
        return with_dropped(whole, answers)
    lacks = [
        f"{part['name']} ({said['missing']})" if said["missing"] else part["name"]
        for part, said in zip(parts, answers, strict=True)
        if said["found"] in ("illisible", "incomplete")
    ]
    found = "incomplete" if lacks else "lue" if acts else "vide"
    merged = {
        "language": next((one["language"] for one in answers if one["language"]), ""),
        "title": whole["title"]
        or next((one["title"] for one in answers if one["title"]), ""),
        "summary": whole["summary"]
        or " ".join(one["summary"] for one in answers if one["summary"]),
        "acts": acts,
        "found": found,
        "missing": ", ".join(lacks),
        # What was seen from further away comes last.
    } | noting.merge(acts, [*answers, whole])
    return with_dropped(merged, [*answers, whole])


def _is_same(one: dict, other: dict) -> bool:
    if not (one["place"] and other["place"]):
        return one["text"] == other["text"]
    small = min(_size(one["place"]), _size(other["place"]))
    left, top, right, bottom = (
        choose(pair)
        for choose, pair in zip(
            (max, max, min, min),
            zip(one["place"], other["place"], strict=True),
            strict=True,
        )
    )
    if left >= right or top >= bottom:
        return False
    if _size((left, top, right, bottom)) < COVERED * small:
        return False
    alike = SequenceMatcher(None, one["text"], other["text"], autojunk=False)
    same = sum(block.size for block in alike.get_matching_blocks())
    return same >= ALIKE * min(len(one["text"]), len(other["text"]))


def _size(place: Sequence[float] | None) -> float:
    if not place:
        return 0
    left, top, right, bottom = place
    return (right - left) * (bottom - top)
