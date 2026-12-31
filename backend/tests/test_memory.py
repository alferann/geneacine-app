"""A few megabytes of a trapped file must not fill the memory of the server."""

import json
import tracemalloc

import pytest

from geneacine import gaps, reading
from geneacine.ancestry import read_ancestry
from geneacine.application import open_application
from geneacine.atlas import read_places
from geneacine.chronology import read_chronology
from geneacine.gallery import read_document, read_documents
from geneacine.news import Asked, read_news
from geneacine.person import read_person
from geneacine.search import read_index

LONG, MANY = 200_000, 400
# The records that others can share, and what each needs.
SHARED = {
    "place": {"label": "x"},
    "event": {"type": "Census", "place": "hub"},
    "repository": {"name": "x"},
    "source": {},
    "citation": {"source": "hub"},
    "media": {"path": "x"},
    "note": {"text": "x"},
}
LINKS = {
    "participant": ("event", "person"),
    "citation_link": ("citation", "person", "event", "place", "media"),
    "note_link": ("note", "person", "event", "source", "citation", "media"),
    "media_link": ("media", "person", "event", "place", "source", "citation"),
    "source_repository": ("source", "repository"),
}


@pytest.fixture(params=["text", "between"])
def crowded(family, request, monkeypatch):
    """One record of each kind, all of its texts long, that many others refer to."""
    tree = family.tree
    # Written after each batch, it repeats the texts wherever they are shared.
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: None)
    for at in ["hub", *range(MANY)]:
        family._add("person", id=f"{at}")
        family._add("name", person=f"{at}", given="Ada")
        for table, needed in SHARED.items():
            family._add(table, id=f"{at}", **needed)
    for table, (one, *others) in LINKS.items():
        for other in others:
            for at in range(MANY):
                family._add(table, **{one: "hub", other: f"{at}"})
                family._add(table, **{one: f"{at}", other: "hub"})
            # The same link, again and again.
            if table != "source_repository":
                for _ in range(MANY):
                    family._add(table, **{one: "hub", other: "hub"})
    long = "word " * (LONG // 5)
    date = {"kind": request.param, "text": long, "start": "1850", "stop": "1851"}
    for table in SHARED:
        for column, kind, *_ in tree.execute(
            "SELECT name, type FROM pragma_table_info(?)"
            " WHERE NOT pk AND name NOT IN ('handle', 'extra', 'proof')"
            " AND name NOT LIKE 'date\\__%' ESCAPE '\\'"
            ' AND name NOT IN (SELECT "from" FROM pragma_foreign_key_list(?))',
            (table, table),
        ).fetchall():
            if kind == "TEXT":
                value = {"date": json.dumps(date), "attributes": "[]"}.get(column, long)
                tree.execute(
                    f"UPDATE {table} SET {column} = ? WHERE id = 'hub'",  # noqa: S608
                    (value,),
                )
    tree.execute("INSERT INTO tree (id, root) VALUES (1, 'hub')")
    return tree


def test_a_long_text_that_many_records_share_is_read_once(crowded, data):
    # As if a search had written all of this.
    crowded.execute("UPDATE batch SET who = 'recherche 1'")
    # Otherwise they would all be presumed alive, and nothing told of them.
    day = json.dumps({"kind": "exact", "start": "1851", "stop": "1851", "text": ""})
    crowded.execute(
        "INSERT INTO event (id, type, date) VALUES ('end', 'Death', ?)", (day,)
    )
    crowded.execute(
        "INSERT INTO participant (event, person) SELECT 'end', id FROM person"
    )
    base = open_application(data)
    news = read_news(crowded, base)
    assert news["counts"]["relative"] == MANY + 1
    for read in (
        lambda tree: read_news(tree, base),
        lambda tree: Asked(tree, [], news["sessions"][0]["id"]).told(),
        read_documents,
        read_index,
        read_places,
        read_ancestry,
        read_chronology,
        lambda tree: read_document(tree, "hub", {}),
        lambda tree: read_document(tree, "1", {}),
        lambda tree: read_person(tree, "hub"),
        lambda tree: read_person(tree, "1"),
        lambda tree: gaps.read_gaps(tree, gaps.Noted()),
        lambda tree: gaps.read_person_gaps(tree, gaps.Noted(), "hub"),
        lambda tree: reading.read(tree, "hub"),
        lambda tree: reading.read(tree, "1"),
        lambda tree: reading.find(tree, "Ada"),
        lambda tree: reading.read_journal(tree, base, None),
    ):
        tracemalloc.start()
        size = len(json.dumps(read(crowded)))
        _, most = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        # Read once for each record that shares it, it would be 80 MB.
        assert most < 60_000_000 and size < 15_000_000, (read, most, size)
    base.close()
