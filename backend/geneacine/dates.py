"""The Gregorian days that a recorded date allows. Its form is in schema.sql."""

from datetime import date as Day

# Years added on each side of a date that does not claim to be exact.
MARGINS = {"about": 10, "estimated": 10, "calculated": 1}


def bounds(date: dict) -> tuple[str | None, str | None]:
    """The first and the last day it can fall on, None on an open side.

    Raises ValueError for a date that cannot be, like 30 February.
    """
    kind, calendar = date["kind"], date.get("calendar", "gregorian")
    if kind == "text" or calendar not in CALENDARS:
        return None, None
    first, last = _days(date.get("start"), calendar)
    if kind in ("between", "span"):
        _, last = _days(date.get("stop"), calendar)
        if first is not None and last is not None and first > last:
            raise ValueError("it ends before it starts")
    elif kind == "before":
        first, last = None, first - 1
    elif kind == "after":
        first, last = last + 1, None
    elif kind == "from":
        last = None
    elif kind == "to":
        first = None
    margin = max(MARGINS.get(kind, 0), MARGINS.get(date.get("quality"), 0))
    if date.get("newyear") and not date.get("dualdated"):
        # Which of the two years was meant depended on the place.
        margin = max(margin, 1)
    return _write(first, -margin), _write(last, margin)


# What comes before the year, for the user.
VAGUE = {"about": "v. ", "before": "av. ", "to": "av. ", "after": "apr. "}
VAGUE["from"] = VAGUE["after"]


def year(date: dict) -> str | None:
    """The year for the user, as vague as it was recorded: "v. 1763", "1760/1765"."""
    kind, calendar = date["kind"], date.get("calendar", "gregorian")
    if kind == "text" or calendar not in CALENDARS:
        return None
    ends = [end for end in (date.get("start"), date.get("stop")) if end]
    if calendar == "republican":
        # A year of that calendar falls in two of ours.
        try:
            ends = [_write(day, 0) for end in ends for day in _days(end, calendar)]
        except ValueError:
            return None
    if not ends:
        return None
    first, last = (str(int(end.split("-")[0])) for end in (ends[0], ends[-1]))
    vague = VAGUE.get(kind) or (VAGUE["about"] if date.get("quality") else "")
    return vague + (first if first == last else f"{first}/{last}")


MONTHS = {
    "gregorian": (
        "janvier février mars avril mai juin juillet août septembre octobre novembre"
        " décembre"
    ).split(),
    "republican": (
        "vendémiaire brumaire frimaire nivôse pluviôse ventôse germinal floréal"
        " prairial messidor thermidor fructidor"
    ).split()
    + ["jour complémentaire"],
}
MONTHS["julian"] = MONTHS["gregorian"]
ROMAN = "- I II III IV V VI VII VIII IX X XI XII XIII XIV".split()
# How to say one end, without then with a day.
SAID = {
    "about": ("vers ", "vers le "),
    "before": ("avant ", "avant le "),
    "after": ("après ", "après le "),
    "from": ("depuis ", "depuis le "),
    "to": ("jusqu’en ", "jusqu’au "),
}
QUALITIES = {"estimated": "estimé", "calculated": "calculé"}
OTHER_CALENDARS = {
    "julian": "julien",
    "hebrew": "hébraïque",
    "islamic": "musulman",
    "persian": "persan",
    "swedish": "suédois",
}


def say(date: dict) -> str:
    """The whole date for the user, as it was recorded: "vers le 3 mars 1763"."""
    kind = date["kind"]
    if kind == "text":
        return date.get("text", "")
    start, stop = date.get("start"), date.get("stop")
    if not start and not stop:
        return ""
    if kind in ("between", "span"):
        if start and stop:
            first, last = (_say_end(end, date) for end in (start, stop))
            le = ["le " if len(end) > 7 else "" for end in (start, stop)]
            said = f"entre {le[0]}{first} et {le[1]}{last}"
            if kind == "span":
                first, last = (end.removeprefix("l’") for end in (first, last))
                said = f"{first} – {last}"
        else:
            kind = "from" if start else "to"
    if kind not in ("between", "span"):
        end = start or stop or ""
        before = SAID.get(kind, ("", ""))[len(end) > 7]
        said = (before + _say_end(end, date)).removeprefix("l’")
    return said + _remarks(date)


def tell(date: dict) -> str:
    """The same inside a sentence: "en 1763", "le 3 mars 1763", "de 1763 à 1765"."""
    kind, start, stop = date["kind"], date.get("start"), date.get("stop")
    if kind in (*SAID, "text", "between") or not (start or stop):
        return say(date)
    if kind != "span":
        end = start or stop
        said = ("le " if len(end) > 7 else "en ") + _say_end(end, date)
    elif start and stop:
        first, last = (_say_end(end, date) for end in (start, stop))
        since = "du " if len(start) > 7 else "d’" if first[0] in "ao" else "de "
        said = f"{since}{first} {'au' if len(stop) > 7 else 'à'} {last}"
    else:
        return say(date)
    return said + _remarks(date)


def _remarks(date: dict) -> str:
    calendar = date.get("calendar", "gregorian")
    notes = [QUALITIES.get(date.get("quality"))]
    if calendar == "republican":
        notes.append(_in_ours(date))
    elif calendar != "gregorian":
        notes.append(f"calendrier {OTHER_CALENDARS.get(calendar, calendar)}")
    if date.get("newyear") and not date.get("dualdated"):
        notes.append("l’année ne commençait pas en janvier")
    notes = ", ".join(filter(None, notes))
    return f" ({notes})" if notes else ""


def _say_end(end: str, date: dict) -> str:
    calendar = date.get("calendar", "gregorian")
    year, *rest = (int(part) for part in end.split("-"))
    months = MONTHS.get(calendar, ())
    if rest and not 1 <= rest[0] <= len(months):
        return end  # no such month, or one that this app cannot name
    said = str(year)
    if calendar == "republican" and 1 <= year < len(ROMAN):
        said = f"{'' if rest else 'l’'}an {ROMAN[year]}"
    if date.get("dualdated"):
        said = f"{year - 1}/{year}"
    if rest:
        said = f"{months[rest[0] - 1]} {said}"
    if rest[1:]:
        ordinal = "er" if rest[1] == 1 else "e" if rest[0] == 13 else ""
        said = f"{rest[1]}{ordinal} {said}"
    return said


def _in_ours(date: dict) -> str | None:
    """The same date in our calendar: the day, or else the years."""
    if date["kind"] not in ("between", "span") and len(date.get("start", "")) > 7:
        try:
            day, _ = _days(date["start"], date["calendar"])
        except ValueError:
            return None
        return _say_end(_write(day, 0), {})
    return year(date | {"kind": "between", "quality": None})


def _write(day: int | None, margin: int) -> str | None:
    if day is None:
        return None
    found = Day.fromordinal(day)
    if margin:
        month, last = (1, 1) if margin < 0 else (12, 31)
        found = Day(max(found.year + margin, 1), month, last)
    return found.isoformat()


def _days(text: str | None, calendar: str) -> tuple[int | None, int | None]:
    """The first and last days of a year, of a month, or twice the same day."""
    if not text:
        return None, None
    first_of, months = CALENDARS[calendar]
    year, *rest = (int(part) for part in text.split("-"))
    if year < 1:
        raise ValueError("there is no year 0")
    if not rest:
        return first_of(year, 1), first_of(year + 1, 1) - 1
    month, *day = rest
    if not 1 <= month <= months:
        raise ValueError("no such month")
    first = first_of(year, month)
    after = first_of(year, month + 1) if month < months else first_of(year + 1, 1)
    if not day:
        return first, after - 1
    if not 1 <= day[0] <= after - first:
        raise ValueError("no such day in this month")
    return first + day[0] - 1, first + day[0] - 1


def _gregorian(year: int, month: int) -> int:
    return Day(year, month, 1).toordinal()


def _julian(year: int, month: int) -> int:
    # Counted from March, so that 29 February ends the year.
    year, month = (year, month - 3) if month > 2 else (year - 1, month + 9)
    return 365 * year + year // 4 + (153 * month + 2) // 5 - 307


def _republican(year: int, month: int) -> int:
    # Twelve months of 30 days, then the complementary days as a thirteenth.
    # The years 3, 7 and 11 had one day more.
    start = Day(1792, 9, 22).toordinal()
    return start + 365 * (year - 1) + year // 4 + 30 * (month - 1)


# The day a month starts, counted as Python does, and the months in a year.
CALENDARS = {
    "gregorian": (_gregorian, 12),
    "julian": (_julian, 12),
    "republican": (_republican, 13),
}
