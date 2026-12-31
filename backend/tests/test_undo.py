"""Cancelling gives back the tree as it was, whatever a search did to it."""

import os
import random
import shutil
import sys
import tracemalloc
from contextlib import closing

import pytest
from add_proofs import add_proofs
from add_research import DONATIEN, FERGUS, MELANIE, SAINTE_ORLINE, TOME, Search
from build_family import FAMILY
from test_news import cancel, read, records, see, write

from geneacine.application import open_application
from geneacine.finds import research_batches
from geneacine.importing import check_gedcom, import_gramps
from geneacine.news import Asked, read_news
from geneacine.reading import mask_for_searches
from geneacine.records import differences
from geneacine.tree import open_to_read
from geneacine.undo import refusals

FIRST, SECOND = "recherche 20270103T0210", "recherche 20270104T0210"


@pytest.fixture(scope="module")
def ready(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ready")
    import_gramps(folder, FAMILY)
    add_proofs(folder)
    return folder


@pytest.fixture(autouse=True)
def no_copy(monkeypatch):
    """The GEDCOM written after each batch is tried elsewhere, and takes longest."""
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: None)


@pytest.fixture
def tree_of(client, data, ready):
    shutil.copytree(ready, data, dirs_exist_ok=True)
    return client


def one(tree, query, *values):
    return tree.execute(query, values).fetchone()


def birth_of(tree, person):
    return one(
        tree,
        "SELECT event.id FROM participant JOIN event ON event.id = event"
        " WHERE person = ? AND type = 'Birth'",
        person,
    )[0]


def home_of(tree, person):
    """The family where this person is a child, and the link."""
    return one(tree, "SELECT family, id FROM child WHERE person = ?", person)


def another_parent(role, *, proved=True, known=None, both=False):
    def act(search):
        tree = search.tree
        family, link = home_of(tree, MELANIE)
        new = known or search.person(
            "M" if role == "father" else "F", "Oscar", "Lormerai"
        )
        tree.execute(
            f"UPDATE family SET {role} = ? WHERE id = ?",  # noqa: S608
            (new, family),
        )
        if both:
            wife = search.person("F", "Hortense", "Lormerai")
            tree.execute("UPDATE family SET mother = ? WHERE id = ?", (wife, family))
        if proved:
            also = ", mother_proof = 'prouve'" if both else ""
            tree.execute(
                f"UPDATE child SET {role}_proof = 'prouve',"  # noqa: S608
                f" {role}_relation = 'Adopted'{also} WHERE id = ?",
                (link,),
            )
        search.add("citation_link", citation=search.cite("S0005", "vue 90"), child=link)

    return act


def another_person(known=None):
    """The birth was the one of somebody else."""

    def act(search):
        new = known or search.person("F", "Hortense", "Lormerai")
        search.tree.execute(
            "UPDATE participant SET person = ? WHERE event = ?",
            (new, birth_of(search.tree, MELANIE)),
        )

    return act


def another_place(search):
    place = search.add("place", "P", label="Le Hameau")
    search.add("place_name", place=place, value="Hameau")
    event = birth_of(search.tree, MELANIE)
    search.tree.execute("UPDATE event SET place = ? WHERE id = ?", (place, event))
    search.add("citation_link", citation=search.cite("S0005", "vue 91"), event=event)


def another_date(search):
    search.tree.execute(
        "UPDATE event SET date = ?, date_min = '1853-05-03', date_max = '1853-05-03',"
        " proof = 'prouve', description = 'à la maison' WHERE id = ?",
        ('{"kind": "exact", "start": "1853-05-03"}', birth_of(search.tree, MELANIE)),
    )


def better_proof(search):
    _, link = home_of(search.tree, MELANIE)
    search.tree.execute(
        "UPDATE child SET mother_proof = 'prouve' WHERE id = ?", (link,)
    )
    search.add("citation_link", citation=search.cite("S0005", "vue 92"), child=link)


def added_then_changed(search):
    act = search.cite("S0005", "vue 93")
    event = search.event("Residence", "1840", "probable", act, person=DONATIEN)
    search.tree.execute("UPDATE event SET proof = 'prouve' WHERE id = ?", (event,))
    person = search.person("M", "Oscar", "Tisserel")
    search.link(DONATIEN, act, father=person, proof="probable")
    search.tree.execute("UPDATE name SET given = 'Osmond' WHERE person = ?", (person,))
    search.tree.execute(
        "UPDATE child SET father_proof = 'prouve' WHERE person = ?", (DONATIEN,)
    )


def one_record_for_all(search):
    """A birth, a marriage and two parents, one of them already there."""
    source = search.add("source", "S", title="Cadastre")
    act = search.cite(source, "folio 3", "O0003")
    father = search.person("M", "Oscar", "Tisserel")
    mother = one(
        search.tree,
        "SELECT id FROM person WHERE sex = 'F' AND id NOT IN (SELECT person FROM child)"
        " ORDER BY id DESC",
    )[0]
    family = search.link(DONATIEN, act, father, mother)
    search.event("Marriage", "1838", "prouve", act, place=SAINTE_ORLINE, family=family)
    search.event("Residence", "1840", "prouve", act, person=FERGUS)


def another_family(search):
    """The child goes from a family to a new one."""
    act = search.cite("S0005", "vue 94")
    father = search.person("M", "Oscar", "Lormerai")
    family = search.add("family", "F", father=father, type="Married")
    _, link = home_of(search.tree, MELANIE)
    search.tree.execute(
        "UPDATE child SET family = ?, father_proof = 'prouve',"
        " mother_proof = 'sans_source' WHERE id = ?",
        (family, link),
    )
    search.add("citation_link", citation=act, child=link)


def brother(search):
    """In the family of somebody who was there, whose other parent is found too."""
    act = search.cite("S0005", "vue 95")
    family, _ = home_of(search.tree, MELANIE)
    person = search.person("M", "Oscar", "Serrabranca")
    link = search.add("child", family=family, person=person, mother_proof="prouve")
    search.add("citation_link", citation=act, child=link)


def taken_away(search):
    event = birth_of(search.tree, FERGUS)
    for table in ("citation_link", "note_link", "media_link", "participant"):
        search.tree.execute(
            f"DELETE FROM {table} WHERE event = ?",  # noqa: S608
            (event,),
        )
    search.tree.execute("DELETE FROM event WHERE id = ?", (event,))


def names(search):
    (name,) = one(search.tree, "SELECT id FROM name WHERE person = ?", TOME)
    search.tree.execute("UPDATE name SET given = 'Tomás' WHERE id = ?", (name,))
    key = search.add("name", person=TOME, given="Tomaz", surname="Vinhedal", position=4)
    search.add("citation_link", citation=search.cite("S0005", "vue 96"), name=key)


ACTS = {
    "father": another_parent("father"),
    "mother": another_parent("mother"),
    "father, no proof": another_parent("father", proved=False),
    "both parents": another_parent("father", both=True),
    "father already there": another_parent("father", known=TOME),
    "somebody else": another_person(),
    "somebody else, already there": another_person(known=TOME),
    "place": another_place,
    "date": another_date,
    "proof": better_proof,
    "added then changed": added_then_changed,
    "one record for all": one_record_for_all,
    "another family": another_family,
    "brother": brother,
    "taken away": taken_away,
    "names": names,
}


def sheets(client):
    """The current one, then those that were seen."""
    seen = read(client, "/sheets")["sheets"]
    return [read(client), *(read(client, sheet=one["id"]) for one in seen)]


def lines_of(client):
    return [line for sheet in sheets(client) for line in sheet["lines"]]


def cancel_all(client, before_each=None, order=None):
    """One line after the other, as far as the sheets let the user do it."""
    stopped, turns = set(), 0
    while True:
        lines = [one["id"] for one in lines_of(client) if not one["cancelled"]]
        left = [one for one in lines if one not in stopped]
        if not left:
            return lines
        turns += 1
        assert turns < 60
        what = order.choice(left) if order else left[0]
        told = read(client, "/undo", what=what)
        assert told["nothing"] is False
        if told["stops"]:
            stopped.add(what)
            continue
        query = {"what": what, "digest": told["digest"]}
        client.post("/api/news/undo", params=query).raise_for_status()
        stopped.clear()
        if before_each:
            before_each()


def put_all_back(client):
    """The last cancelled first."""
    for _ in range(30):
        lines = [one["cancelled"] for one in lines_of(client)]
        done = [int(one["id"][1:]) for one in lines if one]
        if not done:
            return
        cancel(client, f"r{max(done)}")
    raise AssertionError(done)


def cells(state):
    """Each value of each row, those that a record owns too."""
    found, left = {}, [(t, row) for t, rows in state.items() for row in rows.values()]
    while left:
        table, row = left.pop()
        for name, value in row.items():
            if isinstance(value, list):
                left += [(name, one) for one in value]
            else:
                found[table, row.get("id"), name] = value
    return found


def nothing_lost(states, now):
    """Each thing that was there says what it said at some time, and nothing else."""
    states, now = [cells(one) for one in states], cells(now)
    for cell in states[0]:
        assert now.get(cell) in [one.get(cell) for one in states], cell


@pytest.mark.parametrize("name", ACTS)
def test_the_tree_is_again_as_it_was(tree_of, data, name):
    before = records(data)
    write(data, lambda tree: ACTS[name](Search(tree)), FIRST)
    after = records(data)
    assert differences(before, after)
    (session,) = read(tree_of)["sessions"]
    cancel(tree_of, session["id"])
    assert not differences(before, records(data))
    if name == "one record for all":
        assert check_gedcom(data) == ({}, True)
    cancel(tree_of, read(tree_of)["sessions"][0]["cancelled"])
    assert not differences(after, records(data))
    # The same, one line at a time.
    looked = lambda: nothing_lost([before, after], records(data))  # noqa: E731
    assert cancel_all(tree_of, looked) == []
    assert not differences(before, records(data))
    put_all_back(tree_of)
    assert not differences(after, records(data))


def said_by_the_user(tree, order):
    """What the application lets them write, or will: over what a search wrote too."""
    kind = order.choice(("child", "event", "name", "person"))
    column, value = {
        "child": (order.choice(("father_proof", "mother_proof")), "connu"),
        "event": ("description", "dit par ma tante"),
        "name": ("nick", "Tito"),
        "person": ("sex", "X"),
    }[kind]
    found = tree.execute(
        "SELECT record_id FROM change JOIN batch ON batch.id = batch"
        " WHERE record = ? AND who LIKE 'recherche%'",
        (kind,),
    ).fetchall()
    if found:
        key = order.choice(found)[0]
        query = f"UPDATE {kind} SET {column} = ? WHERE id = ?"  # noqa: S608
        if tree.execute(query, (value, key)).rowcount:
            return kind, key, column
    return None


# More of them: UNDO_SEEDS=100-200
FROM, _, TO = os.environ.get("UNDO_SEEDS", "0-6").partition("-")


@pytest.mark.parametrize("seed", range(int(FROM), int(TO)))
def test_several_changes_in_any_order(tree_of, data, seed):
    """Two searches, the user who reads and writes in between, then all is cancelled."""
    order = random.Random(seed)  # noqa: S311
    states, theirs = [records(data)], []
    for step in order.sample([*ACTS], 4) + ["user"] * (seed % 3) + ["vu"] * (seed % 2):
        steps = [step, order.choice(("", "vu", "user"))] if seed % 2 else [step]
        for one in steps:
            if one == "vu":
                see(tree_of, read(tree_of))
            elif one == "user":
                wrote = write(data, lambda t: said_by_the_user(t, order), "utilisateur")
                theirs += [(wrote, len(states))] if wrote else []
            elif one:
                who = order.choice((FIRST, SECOND))
                try:
                    write(data, lambda tree, one=one: ACTS[one](Search(tree)), who)
                except (TypeError, ValueError):
                    # What it changes is already gone, or its parents turn in a loop.
                    continue
            states.append(records(data))
    said = [cells(one) for one in states]

    def looked():
        nothing_lost(states, records(data))
        now = cells(records(data))
        for cell, at in theirs:
            assert now.get(cell) in [one.get(cell) for one in said[at:]], cell

    left = cancel_all(tree_of, looked, order)
    if not theirs:
        assert left == []
        assert not differences(states[0], records(data))
    put_all_back(tree_of)
    assert not differences(states[-1], records(data))


# What the reviews found


def ancestor_line(client):
    lines = [one for one in read(client)["lines"] if one["what"] == "person"]
    return next(one for one in lines if not one["cancelled"])


def test_the_parent_who_was_replaced_is_said_and_comes_back(tree_of, data):
    write(data, lambda tree: ACTS["father"](Search(tree)), FIRST)
    # It is not a mere addition: all of the other branch left the fan.
    news = read(tree_of)
    assert news["counts"] == {"correction": 1, "record": 1}
    assert [one["id"] for one in news["lines"][0]["replaces"]] == ["I0052"]
    told = cancel(tree_of, news["lines"][0]["id"])
    (back,) = told["returns"]
    assert back["what"] == "father" and back["person"]["id"] == "I0052"
    assert [one["id"] for one in back["people"]] == [MELANIE]


def test_the_birth_goes_back_to_whom_it_was(tree_of, data):
    write(data, lambda tree: ACTS["somebody else"](Search(tree)), FIRST)
    (line,) = read(tree_of)["lines"]
    assert line["kind"] == "correction"
    assert [one["id"] for one in line["replaces"]] == [MELANIE]
    told = cancel(tree_of, line["id"])
    (back,) = told["returns"]
    assert back["what"] == "event" and back["type"] == "Birth"
    assert back["person"]["id"] == MELANIE and told["also"] == []


def test_what_became_confidential_since_can_be_cancelled_and_stays_so(tree_of, data):
    start = records(data)
    write(data, lambda tree: another_date(Search(tree)), FIRST)
    (key,) = [
        key for key, one in records(data)["event"].items() if one != start["event"][key]
    ]
    mark = "UPDATE event SET private = 1 WHERE id = ?"
    write(data, lambda tree: tree.execute(mark, (key,)), "import")
    (session,) = read(tree_of)["sessions"]
    assert not cancel(tree_of, session["id"])["stops"]
    assert records(data)["event"][key] == start["event"][key] | {"private": 1}


def test_somebody_marked_since_goes_with_the_search_and_stays_hidden(tree_of, data):
    before = records(data)["person"].keys()
    write(data, lambda tree: another_parent("father")(Search(tree)), FIRST)
    (key,) = records(data)["person"].keys() - before
    asked = {"params": {"id": key}, "json": {"private": True}}
    tree_of.put("/api/edit/private", **asked).raise_for_status()
    (session,) = read(tree_of)["sessions"]
    assert not cancel(tree_of, session["id"])["stops"]
    assert key not in records(data)["person"]
    with closing(open_to_read(data)) as tree:
        assert key in mask_for_searches(tree).people
    (session,) = read(tree_of)["sessions"]
    cancel(tree_of, session["cancelled"])
    assert records(data)["person"][key]["private"] == 1


def test_the_other_parent_keeps_the_record(tree_of, data):
    write(data, lambda tree: ACTS["one record for all"](Search(tree)), FIRST)
    cancel(tree_of, ancestor_line(tree_of)["id"])
    with closing(open_to_read(data)) as tree:
        family, link = home_of(tree, DONATIEN)
        assert one(tree, "SELECT father FROM family WHERE id = ?", family)[0] is None
        proof = one(tree, "SELECT mother_proof FROM child WHERE id = ?", link)
        assert proof[0] == "prouve"
        cited = "SELECT count(*) FROM citation_link WHERE child = ?"
        assert one(tree, cited, link)[0] == 1
    # And that is now a line, that can be cancelled too.
    line = next(one for one in read(tree_of)["lines"] if one["what"] == "child")
    assert not line["cancelled"] and line["tie"]["as"] == "child"


def test_what_another_search_found_stays(tree_of, data):
    """The first one had only married them, afterwards."""

    def couple(tree):
        search = Search(tree)
        people = search.person("M", "Oscar", "Tisserel"), search.person("F", "Una", "")
        return search.add("family", "F", father=people[0], mother=people[1])

    def wedding(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 97")
        search.event("Marriage", "1810", "prouve", act, family=family)

    write(data, lambda tree: Search(tree).person("F", "Hortense", "Tisserel"), FIRST)
    family = write(data, couple, SECOND)
    before = records(data)
    write(data, wedding, FIRST)
    first = min(read(tree_of)["sessions"], key=lambda one: int(one["id"][1:]))
    told = cancel(tree_of, first["id"])
    assert told["also"] == []
    now = records(data)
    assert len(now["person"]) == len(before["person"]) - 1
    assert family in now["family"]


def test_a_link_that_holds_to_both_parents(tree_of, data):
    """The child came with a new father, in a family that had another one."""
    write(data, lambda tree: ACTS["brother"](Search(tree)), FIRST)
    before = records(data)

    def father(tree):
        search = Search(tree)
        family, _ = home_of(tree, MELANIE)
        new = search.person("M", "Oscar", "Lormerai")
        tree.execute("UPDATE family SET father = ? WHERE id = ?", (new, family))
        mother = search.person("F", "Hortense", "Lormerai")
        tree.execute("UPDATE family SET mother = ? WHERE id = ?", (mother, family))
        child = search.person("F", "Ondine", "Lormerai")
        proofs = {"father_proof": "prouve", "mother_proof": "prouve"}
        search.add("child", family=family, person=child, **proofs)

    write(data, father, SECOND)
    line = next(
        one
        for one in read(tree_of)["lines"]
        if one["person"]["given"] == "Oscar" and one["person"]["surname"] == "Lormerai"
    )
    told = cancel(tree_of, line["id"], 409)
    assert {one["why"] for one in told["stops"]} == {"together"}
    # The way out is said with it.
    assert told["session"] in [one["id"] for one in read(tree_of)["sessions"]]
    told = cancel(tree_of, told["session"])
    assert told["session"] is None
    # Not those who go, though they were in that family too.
    father = next(one for one in told["returns"] if one["what"] == "father")
    names = [one["given"] for one in father["people"]]
    assert "Ondine" not in names and len(names) == 2
    assert not differences(before, records(data))


def test_somebody_taken_off_an_event_is_not_written_again(tree_of, data):
    write(data, lambda tree: ACTS["somebody else, already there"](Search(tree)), FIRST)
    cancel(tree_of, read(tree_of)["lines"][0]["id"])
    with closing(open_to_read(data)) as tree:
        said = [no for no in refusals(tree) if no.fact.person.id == TOME]
    assert [no.fact.detail for no in said] == ["Birth"]


def test_all_that_goes_is_said(tree_of, data):
    """What another search found since about the only one who is cancelled."""

    def later(tree):
        search = Search(tree)
        act = search.cite("S0005", "vue 98")
        search.event("Residence", "1840", "prouve", act, person=person)
        search.add("name", person=person, given="Oscarin", surname="", position=1)

    person = write(
        data, lambda tree: Search(tree).person("M", "Oscar", "Tisserel"), FIRST
    )
    see(tree_of, read(tree_of))
    write(data, later, SECOND)
    sheet = read(tree_of, "/sheets")["sheets"][0]["id"]
    (line,) = read(tree_of, sheet=sheet)["lines"]
    told = read(tree_of, "/undo", what=line["id"])
    assert sorted(one["what"] for one in told["also"]) == ["event", "name"]
    assert {one["person"]["given"] for one in told["also"]} == {"Oscar"}


# The second reading


def replace_father(*names):
    """One after the other in the same place; a name again is the same person."""
    known = {}

    def act(tree):
        search = Search(tree)
        family, _ = home_of(tree, MELANIE)
        name = act.names.pop(0)
        known[name] = known.get(name) or search.person("M", name, "Lormerai")
        tree.execute("UPDATE family SET father = ? WHERE id = ?", (known[name], family))

    act.names = [*names]
    return act


def replace_newborn(*names):
    known = {}

    def act(tree):
        search = Search(tree)
        name = act.names.pop(0)
        known[name] = known.get(name) or search.person("F", name, "Lormerai")
        birth = act.birth = getattr(act, "birth", None) or birth_of(tree, MELANIE)
        tree.execute(
            "UPDATE participant SET person = ? WHERE event = ?", (known[name], birth)
        )

    act.names = [*names]
    return act


@pytest.mark.parametrize("replace", [replace_father, replace_newborn])
@pytest.mark.parametrize("order", [("Alban", "Basile"), ("Basile", "Alban")])
def test_somebody_who_came_left_and_came_again(tree_of, data, replace, order):
    before = records(data)
    act = replace("Alban", "Basile", "Alban")
    for who in (FIRST, SECOND, FIRST):
        write(data, act, who)
    for name in order:
        lines = read(tree_of)["lines"]
        line = next(one for one in lines if one["person"]["given"] == name)
        cancel(tree_of, line["id"])
    assert not differences(before, records(data))


@pytest.mark.parametrize(
    ("table", "said"),
    [("child", "father_proof = 'connu'"), ("name", "nick = 'Tito'")],
)
def test_what_the_user_wrote_on_a_find_is_never_lost(tree_of, data, table, said):
    def found(tree):
        search = Search(tree)
        father = search.person("M", "Oscar", "Tisserel")
        search.link(DONATIEN, search.cite("S0005", "vue 90"), father)
        return father

    father = write(data, found, FIRST)
    person = DONATIEN if table == "child" else father
    query = f"UPDATE {table} SET {said} WHERE person = ?"  # noqa: S608
    write(data, lambda tree: tree.execute(query, (person,)), "utilisateur")
    before = records(data)
    news = read(tree_of)
    for what in (news["lines"][0]["id"], news["sessions"][0]["id"]):
        told = cancel(tree_of, what, 409)
        assert {(one["why"], one["by"]) for one in told["stops"]} == {
            ("changed", "you")
        }
    assert not differences(before, records(data))


def test_what_the_user_wrote_and_a_search_wrote_over_is_not_lost(tree_of, data):
    def father(tree):
        search = Search(tree)
        family, link = home_of(tree, MELANIE)
        person = search.person("M", "Oscar", "Lormerai")
        tree.execute("UPDATE family SET father = ? WHERE id = ?", (person, family))
        tree.execute("UPDATE child SET father_proof = 'prouve' WHERE id = ?", (link,))

    def known(tree):
        _, link = home_of(tree, MELANIE)
        tree.execute("UPDATE child SET father_proof = 'connu' WHERE id = ?", (link,))

    write(data, father, FIRST)
    see(tree_of, read(tree_of))
    write(data, known, "utilisateur")
    write(data, father, SECOND)
    seen = read(tree_of, "/sheets")["sheets"][0]["id"]
    # The first one has no place any more, and the user spoke of him.
    cancel(tree_of, read(tree_of, sheet=seen)["lines"][0]["id"])
    told = cancel(tree_of, read(tree_of)["lines"][0]["id"], 409)
    assert {(one["why"], one["by"]) for one in told["stops"]} == {("changed", "you")}


def test_a_search_in_two_sheets_goes_as_each_one_shows_it(tree_of, data):
    def person(name):
        return lambda tree: Search(tree).person("M", name, "Tisserel")

    write(data, person("Oscar"), FIRST)
    see(tree_of, read(tree_of))
    middle = records(data)
    write(data, person("Osmond"), FIRST)
    (session,) = read(tree_of)["sessions"]
    told = cancel(tree_of, session["id"])
    assert [one["person"]["given"] for one in told["lines"]] == ["Osmond"]
    assert not differences(middle, records(data))
    (seen,) = read(tree_of, "/sheets")["sheets"]
    (session,) = read(tree_of, sheet=seen["id"])["sessions"]
    told = cancel(tree_of, session["id"])
    assert [one["person"]["given"] for one in told["lines"]] == ["Oscar"]


def test_what_another_search_said_of_the_link_is_named(tree_of, data):
    """And the sheet of that other search does not count it any more."""

    def found(tree):
        search = Search(tree)
        father = search.person("M", "Oscar", "Tisserel")
        act = search.cite("S0005", "vue 90")
        search.link(DONATIEN, act, father, proof="probable")

    def proved(tree):
        search = Search(tree)
        _, link = home_of(tree, DONATIEN)
        tree.execute("UPDATE child SET father_proof = 'prouve' WHERE id = ?", (link,))
        search.add("citation_link", citation=search.cite("S0005", "vue 91"), child=link)

    write(data, found, FIRST)
    see(tree_of, read(tree_of))
    write(data, proved, SECOND)
    assert read(tree_of)["counts"] == {"proof": 1, "record": 1}
    seen = read(tree_of, "/sheets")["sheets"][0]["id"]
    told = cancel(tree_of, read(tree_of, sheet=seen)["lines"][0]["id"])
    said = {one["what"]: one for one in told["also"]}
    assert said.keys() == {"record", "child"} and said["child"]["changed"]
    assert said["record"]["label"].endswith("vue 91")
    assert {one["person"]["id"] for one in told["also"]} == {DONATIEN}
    news = read(tree_of)
    assert news["counts"] == {} and news["lines"][0]["cancelled"]


# How much work it takes, and how much memory


def grows(acts):
    """The work of 2N over the work of N: about 2, or 4 when it is quadratic.

    `acts` prepares a tree of N, then gives each thing to do on it.
    """
    small, big = (sum(count_steps(*one) for one in acts(n)) for n in (200, 400))
    return big / small


def count_steps(tree, act):
    """The turns of the loops, the calls, and what SQLite does.

    Not the time: a shared machine is sometimes eight times slower than just before.
    """
    steps = 0

    def step(*_):
        nonlocal steps
        steps += 1

    watch, tool = sys.monitoring, sys.monitoring.PROFILER_ID
    events = watch.events.JUMP | watch.events.PY_START | watch.events.PY_RESUME
    tree.set_progress_handler(step, 20)
    watch.use_tool_id(tool, "steps")
    try:
        for event in (watch.events.JUMP, watch.events.PY_START, watch.events.PY_RESUME):
            watch.register_callback(tool, event, step)
        watch.set_events(tool, events)
        act(tree)
    finally:
        watch.set_events(tool, 0)
        watch.free_tool_id(tool)
        tree.set_progress_handler(None, 0)
    return steps


@pytest.fixture
def filled(data, ready, client):
    """The same tree again, with what `act` writes in it."""

    def fill(act, who=FIRST):
        shutil.copy(ready / "arbre.sqlite", data / "arbre.sqlite")
        write(data, act, who)

    data.mkdir(exist_ok=True)
    return fill


def test_a_whole_village_at_one_event_stays_fast(filled, client, data):
    def village(n):
        def act(tree):
            search = Search(tree)
            search.add("event", id="X", type="Census", proof="prouve")
            # They all have the same father.
            search.add("person", id="Y")
            search.add("family", id="Y", father="Y")
            for i in range(n):
                search.add("person", id=f"X{i}")
                search.add("name", person=f"X{i}", given=f"Firmin {i}")
                search.add("participant", event="X", person=f"X{i}", role="Witness")
                search.add("child", family="Y", person=f"X{i}")

        filled(act)
        session = read(client)["sessions"][0]["id"]

        with closing(open_to_read(data)) as tree:
            yield tree, lambda tree: Asked(tree, [], session).told()
            query = "SELECT id FROM change WHERE record = 'person' AND record_id = 'Y'"
            father = f"a{one(tree, query)[0]}"
            assert len(Asked(tree, [], father).plan.gone) > n
            yield tree, lambda tree: Asked(tree, [], father).told()
        cancel(client, session)
        with (
            closing(open_to_read(data)) as tree,
            closing(open_application(data)) as base,
        ):
            yield tree, lambda tree: read_news(tree, base)
            yield tree, refusals

    assert grows(village) < 2.5


def test_records_that_another_search_uses_stay_fast(filled, client, data):
    def register(n):
        def cite(tree):
            search = Search(tree)
            for i in range(n):
                search.add("citation", id=f"X{i}", source="S0005", page=f"vue {i}")
                search.add("citation_link", citation=f"X{i}", event="E0001")
            # It changed its mind: only the other search uses them.
            tree.execute("DELETE FROM citation_link WHERE citation LIKE 'X%'")

        def use(tree):
            search = Search(tree)
            for i in range(n):
                search.add("citation_link", citation=f"X{i}", event="E0003")

        filled(cite)
        write(data, use, SECOND)
        (session,) = read(client)["sessions"]
        with closing(open_to_read(data)) as tree:
            yield tree, lambda tree: Asked(tree, [], session["id"])

    assert grows(register) < 2.5


def test_many_reasons_to_stop_stay_fast(filled, client, data):
    def houses(n):
        def act(tree):
            search = Search(tree)
            for i in range(n):
                search.add("event", id=f"X{i}", type="Residence", proof="probable")
                search.add("participant", event=f"X{i}", person=TOME)

        filled(act)
        query = "UPDATE event SET proof = 'prouve' WHERE id LIKE 'X%'"
        write(data, lambda tree: tree.execute(query), "utilisateur")
        with closing(open_to_read(data)) as tree:
            asked = Asked(tree, [], f"s{research_batches(tree)[-1][0]}")
            assert len(asked.told()["stops"]) == 60
            yield tree, lambda _: [*asked._stops()]

    assert grows(houses) < 2.5


def test_the_versions_of_a_long_text_are_not_kept(tree_of, data):
    def note(tree):
        return Search(tree).add("note", "N", text="")

    key = write(data, note, FIRST)
    for n in range(12):
        text = f"{n}" * 1_000_000
        write(
            data,
            lambda tree, text=text: tree.execute(
                "UPDATE note SET text = ? WHERE id = ?", (text, key)
            ),
            FIRST,
        )
    with closing(open_to_read(data)) as tree:
        plan = Asked(tree, [], f"s{research_batches(tree)[0][0]}").plan
        tracemalloc.start()
        plan._story(("note", key))
        most = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    # The whole of them would be 30 MB.
    assert most < 15_000_000
