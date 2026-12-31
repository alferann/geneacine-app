"""Whom and what each record of the tree speaks of, up to the documents."""

import re
import sqlite3
import unicodedata
from collections import defaultdict
from collections.abc import Container, Iterator, Mapping
from itertools import chain

from .ancestry import LONGEST

KINDS = {"person", "name", "family", "child", "event", "place", "citation", "source"}
# Documents times people: a real tree is far below, a trapped file could be far above.
LINKS = 1_000_000
# How many people, events or places one record can name: a marriage names a dozen
# people. And over how many years: a long life, between two dates said roughly.
MOST_NAMED = 12
LONGEST_LIFE = 120

Record = tuple[str, str | int]


def people_of_records(
    tree: sqlite3.Connection,
) -> tuple[dict[Record, set[str]], dict[Record, set[str]]]:
    """Whom each record is about, and whom it may be about: those are only leads."""
    sure, leads = defaultdict(set), defaultdict(set)
    for (key,) in tree.execute("SELECT id FROM person"):
        sure["person", key] = {key}
    for key, *couple in tree.execute("SELECT id, father, mother FROM family"):
        sure["family", key] = {*couple} - {None}
    for key, person in tree.execute("SELECT id, person FROM name"):
        sure["name", key] = {person}
    for key, person, kept in tree.execute(
        "SELECT child.id, person,"
        " (father IS NOT NULL AND father_proof <> 'candidat')"
        " OR (mother IS NOT NULL AND mother_proof <> 'candidat')"
        " OR (father IS NULL AND mother IS NULL"
        " AND 'candidat' NOT IN (father_proof, mother_proof))"
        " FROM child JOIN family ON family.id = child.family"
    ):
        (sure if kept else leads)["child", key] = {person}
    for event, person, family, kept in tree.execute(
        "SELECT event, person, family, proof <> 'candidat' FROM participant"
        " JOIN event ON event.id = participant.event"
    ):
        people = {person} if person else sure["family", family]
        (sure if kept else leads)["event", event] |= people
    return sure, leads


def single_records(
    tree: sqlite3.Connection, *known: Mapping[Record, set[str]]
) -> set[str]:
    """The sources that are one record, not a register nor somebody else's tree.

    An image attached to one shows what it proves. That of a register shows one of its
    pages, and nothing tells which one. `known` are the people of each record, leads
    too: who is named counts, not how well it is proved.
    """
    pages, years = defaultdict(set), defaultdict(set)
    # Its people, its events and its places.
    named = defaultdict(lambda: (set(), set(), set()))
    source_of = {}
    for key, source, page, *days in tree.execute(
        "SELECT id, source, page, date_min, date_max FROM citation"
    ):
        source_of[key] = source
        # One letter can become eighteen: only a length that a page can have is read.
        words = re.findall(r"[^\W\d_]+|\d+", plain(page[:LONGEST]))
        pages[source].add((*words, page[LONGEST:]))
        years[source, "citation"] |= _years(days)
    dates = {
        key: _years(days)
        for key, *days in tree.execute("SELECT id, date_min, date_max FROM event")
    }
    too_many = set()
    for (_, citation), (kind, key) in _links(tree, "citation_link", "citation"):
        source = source_of[citation]
        if source in too_many:
            continue
        about = [who.get((kind, key), set()) for who in known]
        # Counted before they are copied: a trapped file cites a crowd many times.
        if max(map(len, about), default=0) > MOST_NAMED:
            too_many.add(source)
            named.pop(source, None)
            continue
        people, events, places = named[source]
        people.update(*about)
        if kind == "event":
            events.add(key)
            years[source, "event"] |= dates[key]
        if kind == "place":
            places.add(key)
        if max(len(people), len(events), len(places)) > MOST_NAMED:
            too_many.add(source)
            del named[source]
    too_long = {
        source
        for (source, _), all_years in years.items()
        if all_years and max(all_years) - min(all_years) > LONGEST_LIFE
    }
    return (
        {source for source, all_pages in pages.items() if len(all_pages) == 1}
        - too_many
        - too_long
    )


def plain(text: str) -> str:
    """ "Acte n° 4" and "acte n°4" are the same page."""
    letters = unicodedata.normalize("NFKD", text.replace("º", "°"))
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


def _years(days: list[str | None]) -> set[int]:
    """Those that are known: "before 1690" has only one."""
    return {int(day[:4]) for day in days if day}


def of_documents(
    tree: sqlite3.Connection,
    said: Mapping[Record, set[str]],
    sources: Container[str],
) -> dict[str, set[str]]:
    """What is `said` of the records that each document shows.

    It shows a record, what a citation says of one, or all that one of these `sources`
    is cited for.
    """
    found = defaultdict(set, {record: {*what} for record, what in said.items()})
    pairs = chain(
        _links(tree, "citation_link", "citation"),
        (
            (("source", source), ("citation", key))
            for key, source in tree.execute("SELECT id, source FROM citation")
            if source in sources
        ),
        _links(tree, "media_link", "media"),
    )
    room = LINKS
    for record, owner in pairs:
        room -= len(found[owner])
        if room < 0:
            break
        found[record] |= found[owner]
    return defaultdict(
        set, {key: what for (kind, key), what in found.items() if kind == "media"}
    )


def _links(
    tree: sqlite3.Connection, table: str, column: str
) -> Iterator[tuple[Record, Record]]:
    """Each record of this kind, with each one that it is attached to."""
    for row in tree.execute(f"SELECT * FROM {table}"):  # noqa: S608
        for kind in KINDS & {*row.keys()} - {column}:
            if row[kind] is not None:
                yield (column, row[column]), (kind, row[kind])
