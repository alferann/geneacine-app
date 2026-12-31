"""arbre.ged follows the tree, reads well elsewhere, and gives the same tree back."""

import json
import random
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest
from build_family import FAMILY

from geneacine import gedcom, importing
from geneacine import tree as module
from geneacine.cli import main
from geneacine.importing import import_gedcom
from geneacine.living import presume
from geneacine.records import COLUMNS, insert
from geneacine.tree import batch, open_tree

NASTY = [
    "",
    " ",
    "  devant et derrière  ",
    " " * 700,
    "mot " * 200,
    "sans_espace" * 100,
    "@",
    "@@",
    "@" * 601,
    "@I1@",
    "@#DJULIAN@ 1 JAN 1700",
    "quelqu.un@exemple.fr",
    "été 😀 Ærøskøbing \u0301",
    "une\n\n  deux\ntrois  \n",
    "\n",
    "\r",
    "a\r\nb\rc",
    "\x00nul\x07\x1b[2J\x7f\x85\u2028\u2029\ufeff",
    "0 TRLR\n0 @I1@ INDI\n1 CONC x",
    "/a/ \\ \t (b) \"c\" 'd'",
    "None",
    "NULL",
]
JSON = [
    "{}",
    "[]",
    "null",
    '"\\ud800\\u0000"',
    '{"a" :  1,\n "a": 2}',
    '[{"type": "T\u2028", "value": "@I1@\\n"}]',
    '[{"type": "Taille", "value": " 1,80 "}, {"type": "", "value": ""}]',
    '[{"type": 1, "value": null}]',
    '[{"type": "T", "value": "V", "plus": "W"}]',
]
KINDS = "exact about before after between span from to text autre".split()
CALENDARS = [None, "julian", "republican", "hebrew"]
DAYS = "1850 0800 1744-02 1743-02-11 0008-13-05 1850-02-30 1850-13 1850-00-05 0000 9999"


def query(data, sql):
    with closing(open_tree(data)) as tree:
        return [tuple(row) for row in tree.execute(sql)]


def change(data, *statements):
    with closing(open_tree(data)) as tree, batch(tree, "test", "by hand"):
        for statement in statements:
            tree.execute(statement)


def content(data):
    """Every row of every table, without the numbers SQLite gives.

    Written apart from geneacine.records, whose mistakes it would share.
    """
    with closing(sqlite3.connect(data / "arbre.sqlite")) as tree:
        tree.row_factory = sqlite3.Row
        tables = [
            row["name"]
            for row in tree.execute("SELECT name FROM sqlite_schema WHERE type='table'")
            if row["name"] not in ("batch", "change", "writing", "sqlite_sequence")
        ]
        ranks = {
            table: {
                row["id"]: rank
                for rank, row in enumerate(
                    tree.execute(
                        f"SELECT id FROM {table} ORDER BY {owner}, position, id"  # noqa: S608
                    )
                )
            }
            for table, owner in (("name", "person"), ("child", "family"))
        }
        found = {}
        for table in tables:
            rows = [dict(r) for r in tree.execute(f"SELECT * FROM {table} ORDER BY id")]  # noqa: S608
            for row in rows:
                if isinstance(row["id"], int):
                    del row["id"]
                for owner, rank in ranks.items():
                    if isinstance(row.get(owner), int):
                        row[owner] = rank[row[owner]]
            # Sorting keeps the order of the rows that have the same position.
            owners = ("person", "name", "family", "child", "event", "place", "source")
            owners += ("citation", "media", "repository")
            targets = {"citation_link": "citation", "media_link": "media"}
            targets |= {"participant": "event", "source_repository": "repository"}
            targets |= {"child": "person"}
            keys = [o for o in owners if o != targets.get(table)]
            if "position" in COLUMNS[table]:
                rows.sort(key=lambda r: ([repr(r.get(k)) for k in keys], r["position"]))
            found[table] = rows
        return found


def comes_back(data, tmp_path, monkeypatch):
    """Read arbre.ged in an empty folder: the same rows, then the same file."""
    again = tmp_path / "again"
    monkeypatch.setenv("GENEACINE_DATA", str(again))
    assert main(["importer", str(data / "arbre.ged")]) == 0
    before, after = content(data), content(again)
    for table, rows in before.items():
        assert after[table] == rows, table
    assert sum(map(len, before.values())) > 0
    assert (again / "arbre.ged").read_bytes() == (data / "arbre.ged").read_bytes()


# The same tree comes back


def test_the_invented_family_comes_back_whole(data, tmp_path, monkeypatch, capsys):
    main(["importer", str(FAMILY)])
    capsys.readouterr()
    comes_back(data, tmp_path, monkeypatch)
    report = capsys.readouterr().out
    assert "Personnes               291      291" in report
    assert "Pas lu" not in report


@pytest.mark.parametrize("seed", range(2))
def test_nasty_values_in_every_column_come_back(data, tmp_path, monkeypatch, seed):
    with closing(open_tree(data)) as tree, batch(tree, "test", "nasty"):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        fill(tree, random.Random(seed))  # noqa: S311
    text = (data / "arbre.ged").read_bytes().decode()
    for line in text.split("\n"):
        assert len(line) < 255
        assert not gedcom.UNSAFE.search(line)
    comes_back(data, tmp_path, monkeypatch)


def fill(tree, chance):
    """Rows of every table; each column takes any value that its table accepts."""
    ids = [*NASTY[1:], "I1", "SUBM", "X1", "X2", "i1"]
    keys = {
        table: ids
        for table, columns in COLUMNS.items()
        if columns["id"].type is str and table != "tree"
    }

    def value(table, name, column):
        if name == "handle":
            return None
        if name in ("extra", "attributes"):
            return chance.choice(JSON + [column.default] * 3)
        if name in ("date_min", "date_max"):
            return chance.choice([None, "0001-01-01", "1868-02-29", "9999-12-31"])
        if name == "date":
            return chance.choice([None, a_date(chance), a_date(chance)])
        if column.type is int:
            return chance.choice([column.default, 0, 1, 3])
        if name.endswith("_proof") or name == "proof":
            return chance.choice(["prouve", "candidat", "recit", "sans_source"])
        if name == "sex":
            return chance.choice("FMXU")
        known = [*gedcom.CODES.get(name, ()), *gedcom.EVENTS["person"], "birth", "jpg"]
        choices = NASTY + (known if name in ("type", "mime", "medium") else [])
        return chance.choice(choices + [column.default] * 3)

    def row(table, **given):
        values = {
            name: value(table, name, column)
            for name, column in COLUMNS[table].items()
            if name != "id" and column.target is None
        }
        if "latitude" in values:
            degrees = [(None, None), (-1e-7, 180.0), (48.1234567890123, -0.0)]
            values |= zip(
                ("latitude", "longitude"), chance.choice(degrees), strict=True
            )
        if table == "media_link":
            frame = chance.choice([(None,) * 4, (0.1, 1 / 3, 33.3, 100.0)])
            values |= zip(("x1", "y1", "x2", "y2"), frame, strict=True)
            values["portrait"] = 0
        insert(tree, table, values | given)
        return tree.execute("SELECT last_insert_rowid()").fetchone()[0]

    for table, some in keys.items():
        for number, key in enumerate(some):
            given = {"id": key, "handle": chance.choice([None, f"{key}{number}"])}
            if table == "citation":
                given["source"] = chance.choice(ids)
            if table == "event":
                given["place"] = chance.choice([None, *ids])
            if table == "family":
                # Children come after their parents in the list: no loop.
                given["father"] = chance.choice([None, *ids[:9]])
                given["mother"] = chance.choice([None, *ids[:9]])
            row(table, **given)
    numbers = {"name": [], "child": []}
    for person in chance.choices(ids, k=30):
        numbers["name"].append(
            row("name", person=person, position=chance.randint(-1, 3))
        )
    for family in ids:
        for person in chance.sample(ids[9:], 3):
            numbers["child"].append(row("child", family=family, person=person))
    for place in chance.choices(ids, k=20):
        row("place_name", place=place)
    for source in chance.choices(ids, k=20):
        row("source_repository", source=source, repository=chance.choice(ids))
    for _ in range(50):
        owner = chance.choice(["person", "family"])
        row("participant", event=chance.choice(ids), **{owner: chance.choice(ids)})
    for table in ("citation_link", "note_link", "media_link"):
        target = table.removesuffix("_link")
        owners = [
            name
            for name, column in COLUMNS[table].items()
            if column.target and name != target
        ]
        for owner in owners * 6:
            key = chance.choice(numbers.get(owner, ids))
            # Two citations or more of the same owner may share a position.
            row(table, **{target: chance.choice(ids), owner: key})
    row("media_link", media="@", person="@", portrait=1)
    row("tree", id=1, root=chance.choice([None, *ids]))


def a_date(chance):
    date = {"kind": chance.choice(KINDS)}
    days = DAYS.split()
    if date["kind"] == "text":
        date["text"] = chance.choice(NASTY + ["(1850)", "1850"])
    else:
        date["start"] = chance.choice(days)
        if chance.random() < 0.4:
            date["stop"] = chance.choice(days)
    if calendar := chance.choice(CALENDARS):
        date["calendar"] = calendar
    if chance.random() < 0.3:
        date["quality"] = chance.choice(["estimated", "calculated", "autre"])
    if chance.random() < 0.2:
        date["dualdated"] = True
    if chance.random() < 0.1:
        date["newyear"] = "Mar25"
    whole = json.dumps(date, ensure_ascii=False)
    return chance.choice([whole] * 9 + [whole.replace(": ", ":"), *JSON])


# What other programs find in it


@pytest.mark.parametrize(
    ("date", "said"),
    [
        ({"kind": "exact", "start": "1743-02-11"}, "11 FEB 1743"),
        ({"kind": "about", "start": "0850"}, "ABT 850"),
        ({"kind": "before", "start": "1850-06"}, "BEF JUN 1850"),
        ({"kind": "after", "start": "1850"}, "AFT 1850"),
        ({"kind": "from", "start": "1850"}, "FROM 1850"),
        ({"kind": "to", "start": "1850"}, "TO 1850"),
        ({"kind": "between", "start": "1850", "stop": "1851"}, "BET 1850 AND 1851"),
        ({"kind": "span", "start": "1850", "stop": "1851"}, "FROM 1850 TO 1851"),
        ({"kind": "exact", "start": "1850", "quality": "estimated"}, "EST 1850"),
        ({"kind": "exact", "start": "1850", "quality": "calculated"}, "CAL 1850"),
        ({"kind": "exact", "start": "1744-02-11", "dualdated": True}, "11 FEB 1743/44"),
        (
            {"kind": "before", "start": "1582-10-04", "calendar": "julian"},
            "BEF @#DJULIAN@ 4 OCT 1582",
        ),
        (
            {"kind": "exact", "start": "0008-01-18", "calendar": "republican"},
            "@#DFRENCH R@ 18 VEND 8",
        ),
        ({"kind": "text", "text": "à la Saint-Jean"}, "(à la Saint-Jean)"),
    ],
)
def test_dates_have_their_standard_form(date, said):
    whole = json.dumps(date, ensure_ascii=False)
    assert gedcom._say_date(whole) == said
    # Read from the standard form alone, without help from a tag of ours.
    assert gedcom._read_date(said) == whole


def test_the_standard_tags_say_what_they_can(data):
    change(
        data,
        "INSERT INTO source (id, title) VALUES ('S1', 'Registre')",
        "INSERT INTO citation (id, source, page, confidence)"
        " VALUES ('C1', 'S1', 'vue 3', 4)",
        "INSERT INTO note (id, text) VALUES ('N1', 'Une note')",
        "INSERT INTO media (id, path, mime, title)"
        " VALUES ('O1', 'a/b.jpg', 'image/jpeg', 'Portrait')",
        "INSERT INTO place (id, label, latitude, longitude)"
        " VALUES ('P1', 'Valbrume, France', 45.5, -1.25)",
        "INSERT INTO person (id, sex) VALUES ('I1', 'F'), ('I2', 'X')",
        "INSERT INTO name (person, given, prefix, surname, suffix)"
        " VALUES ('I1', 'Ada', 'de', 'Valombre', 'fille')",
        "INSERT INTO event (id, type, date, place, proof) VALUES"
        """ ('E1', 'Birth', '{"kind": "exact", "start": "1850-01-02"}', 'P1',"""
        " 'prouve'), ('E2', 'Occupation', NULL, NULL, 'recit'),"
        " ('E3', 'Death', NULL, NULL, 'recit')",
        "UPDATE event SET description = 'Meunière' WHERE id = 'E2'",
        "INSERT INTO participant (event, person, position)"
        " VALUES ('E1', 'I1', 0), ('E2', 'I1', 1), ('E3', 'I1', 2)",
        "INSERT INTO citation_link (citation, event) VALUES ('C1', 'E1')",
        "INSERT INTO note_link (note, person) VALUES ('N1', 'I1')",
        "INSERT INTO media_link (media, person, x1, y1, x2, y2, portrait)"
        " VALUES ('O1', 'I1', 1, 2, 3.5, 4, 1)",
        "INSERT INTO family (id, mother) VALUES ('F1', 'I1')",
        "INSERT INTO child (family, person, father_relation, mother_relation,"
        " mother_proof) VALUES ('F1', 'I2', 'Adopted', 'Adopted', 'candidat')",
        "INSERT INTO tree (id, root) VALUES (1, 'I2')",
    )
    text = (data / "arbre.ged").read_text()
    for expected in (
        "2 VERS 5.5.1\n",
        "1 CHAR UTF-8\n",
        "2 _GEN_ROOT @I2@\n",
        "1 NAME Ada /de Valombre/ fille\n2 GIVN Ada\n2 SPFX de\n2 SURN Valombre\n",
        "2 PLAC Valbrume, France\n3 _GEN_PLACE @P1@\n3 MAP\n4 LATI N45.500000\n"
        "4 LONG W1.250000\n",
        "2 DATE 2 JAN 1850\n",
        "2 _GEN_PROOF prouve\n",
        "2 SOUR @S1@\n3 _GEN_ID C1\n3 PAGE vue 3\n3 QUAY 3\n",
        "1 OCCU Meunière\n",
        "1 DEAT Y\n",
        "1 NOTE @N1@\n",
        "1 OBJE @O1@\n2 _GEN_X1 1.0\n2 _GEN_Y1 2.0\n2 _GEN_X2 3.5\n2 _GEN_Y2 4.0\n"
        "2 _GEN_PORTRAIT 1\n",
        "1 FAMC @F1@\n2 PEDI adopted\n",
        "1 SEX U\n1 _GEN_SEX X\n",
        "0 @F1@ FAM\n1 WIFE @I1@\n1 CHIL @I2@\n",
        "2 _GEN_MOTHER_PROOF candidat\n",
        "0 @S1@ SOUR\n1 TITL Registre\n",
        "0 @O1@ OBJE\n1 FILE a/b.jpg\n2 FORM jpg\n2 TITL Portrait\n",
        "0 @N1@ NOTE Une note\n",
    ):
        assert expected in text, expected
    assert text.endswith("0 TRLR\n")


FOREIGN = """\ufeff0 HEAD\r
1 SOUR AUTRE\r
1 CHAR UTF-8\r
0 @I1@ INDI\r
1 NAME Ada /Valombre/ fille\r
1 SEX F\r
1 BIRT\r
2 DATE ABT @#DJULIAN@ 1700\r
2 PLAC Valbrume, Limousin, France\r
3 MAP\r
4 LATI N45.5\r
4 LONG W1.25\r
2 SOUR @S1@\r
3 PAGE vue 3\r
3 QUAY 3\r
2 NOTE Née au mou\r
3 CONC lin\r
1 DEAT Y\r
1 NOTE Une note\r
2 CONT sur deux lignes\r
1 OBJE\r
2 FILE ../../secret.txt\r
1 FACT 1,60\r
2 TYPE Taille\r
1 _UID 1234\r
0 @I2@ INDI\r
1 FAMC @F1@\r
2 PEDI adopted\r
1 BIRT\r
2 PLAC Valbrume, Limousin, France\r
2 SOUR Un livre\r
1 FAMC @F2@\r
0 @F1@ FAM\r
1 WIFE @I1@\r
1 CHIL @I2@\r
1 MARR\r
2 DATE INT 1720 (vers la fête)\r
0 @F2@ FAM\r
0 @S1@ SOUR\r
1 TITL Registre\r
0 TRLR\r
"""


def test_the_file_of_another_program_is_read_as_far_as_possible(data, tmp_path, capsys):
    file = tmp_path / "autre.GED"
    file.write_bytes(FOREIGN.encode())
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT person, given, surname, suffix FROM name") == [
        ("I1", "Ada", "Valombre", "fille")
    ]
    assert query(
        data,
        "SELECT event.type, description, date_min, date_max, label, region, latitude,"
        " longitude FROM event LEFT JOIN place ON place.id = place ORDER BY event.id",
    ) == [
        ("Birth", "Née au moulin", "1690-01-01", "1711-12-31")
        + ("Valbrume, Limousin, France", "Limousin", 45.5, -1.25),
        ("Death", "", None, None, None, None, None, None),
        ("Birth", "", None, None, "Valbrume, Limousin, France", "Limousin")
        + (45.5, -1.25),
        ("Marriage", "", None, None, None, None, None, None),
    ]
    assert query(data, "SELECT date ->> 'text' FROM event WHERE type = 'Marriage'") == [
        ("INT 1720 (vers la fête)",)
    ]
    assert query(
        data,
        "SELECT title, page, confidence FROM citation"
        " JOIN source ON source.id = citation.source ORDER BY title",
    ) == [("Registre", "vue 3", 4), ("Un livre", "", 2)]
    assert query(data, "SELECT text FROM note") == [("Une note\nsur deux lignes",)]
    assert query(data, "SELECT attributes ->> '$[0].value' FROM person") == [
        ("1,60",),
        (None,),
    ]
    assert query(data, "SELECT father_relation, mother_relation FROM child") == [
        ("Adopted", "Adopted")
    ]
    report = capsys.readouterr().out
    assert "_UID : 1" in report and "FAMC : 1" in report
    # The path came in as a text: nothing opens it.
    assert "Documents hors du dossier, jamais ouverts : 1 (O0000)" in report


@pytest.fixture
def read_lines(tmp_path):
    """Import a GEDCOM made of these lines, as another program writes them."""

    def read_lines(*lines, status=0):
        file = tmp_path / "autre.gedcom"
        file.write_text("\n".join(("0 HEAD", *lines, "0 TRLR", "")))
        assert main(["importer", str(file)]) == status

    return read_lines


@pytest.mark.parametrize("piece", ["GIVN Ada", "NICK la meunière", "NPFX Mme"])
def test_a_name_given_partly_in_pieces_stays_whole(data, tmp_path, piece):
    file = tmp_path / "autre.ged"
    file.write_text(f"0 HEAD\n0 @I1@ INDI\n1 NAME Ada /Valombre/\n2 {piece}\n0 TRLR\n")
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT given, surname FROM name") == [("Ada", "Valombre")]


@pytest.mark.parametrize(
    "pieces",
    [
        ["2 SPFX de", "2 NPFX Mme"],
        ["2 SURN Valombre", "2 NPFX Mme", "2 GIVN Ada"],
        ["2 NSFX fille", "2 NPFX Mme", "2 SPFX de"],
    ],
)
def test_a_piece_of_a_name_is_not_said_twice(data, read_lines, pieces):
    read_lines("0 @I1@ INDI", "1 NAME Mme Ada /de Valombre/ fille", *pieces)
    assert query(data, "SELECT title, given, prefix, surname, suffix FROM name") == [
        ("Mme", "Ada", "de", "Valombre", "fille")
    ]


@pytest.mark.parametrize(
    ("said", "days"),
    [
        ("12 Jan 1850", ("1850-01-12", "1850-01-12")),
        ("abt 1850", ("1840-01-01", "1860-12-31")),
        ("Bet 1850  and 1851", ("1850-01-01", "1851-12-31")),
        ("@#dfrench r@ 18 Vend 8", ("1799-10-10", "1799-10-10")),
    ],
)
def test_dates_are_read_whatever_their_case(data, tmp_path, said, days):
    # As the exports of Ancestry write them.
    file = tmp_path / "autre.ged"
    file.write_text(f"0 HEAD\n0 @I1@ INDI\n1 BIRT\n2 DATE {said}\n0 TRLR\n")
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT date_min, date_max FROM event") == [days]


def test_the_text_of_an_event_is_kept_or_counted(data, tmp_path, capsys):
    file = tmp_path / "autre.ged"
    file.write_text("0 HEAD\n0 @I1@ INDI\n1 RESI Au moulin\n0 TRLR\n")
    assert main(["importer", str(file)]) == 0
    kept = query(data, "SELECT description FROM event") == [("Au moulin",)]
    assert kept or "RESI : 1" in capsys.readouterr().out


def test_the_words_of_a_name_that_no_piece_keeps_are_reported(data, tmp_path, capsys):
    file = tmp_path / "autre.ged"
    file.write_text(
        "0 HEAD\n0 @I1@ INDI\n1 NAME Ada Zoe /Orvane/\n2 GIVN Ada\n0 TRLR\n"
    )
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT given, surname FROM name") == [("Ada", "Orvane")]
    report = capsys.readouterr().out
    assert "Noms dont la ligne entière dit plus que les morceaux : 1 (I1)" in report
    assert "zoe" not in report.casefold()


@pytest.mark.parametrize("word", ["confidential", "privacy"])
def test_a_person_another_program_hides_stays_private(data, tmp_path, word):
    file = tmp_path / "autre.ged"
    file.write_text(f"0 HEAD\n0 @I1@ INDI\n1 RESN {word}\n0 TRLR\n")
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT private FROM person") == [(1,)]


@pytest.mark.parametrize(
    ("line", "private"),
    [
        ("1 RESN Confidential", 1),
        ("1 RESN locked", 1),
        ("1 RESN locked, PRIVACY", 1),
        ("1 RESN autre chose", 1),
        ("1 RESN none", 0),
        ("1 RESN None", 0),
        ("1 NAME Ada\n2 RESN privacy", 1),
        ("1 FACT x\n2 TYPE y\n2 RESN privacy", 1),
    ],
)
def test_any_restriction_hides_the_whole_person(
    data, read_lines, capsys, line, private
):
    read_lines("0 @I1@ INDI", line)
    assert query(data, "SELECT private FROM person") == [(private,)]
    report = capsys.readouterr().out
    assert ("un détail l'est : 1 (I1)" in report) == ("\n" in line)
    assert "Pas lu" not in report


def test_a_restriction_on_an_event_or_a_note_hides_only_it(data, read_lines):
    read_lines(
        "0 @I1@ INDI",
        "1 BIRT",
        "2 PLAC Valbrume",
        "3 RESN privacy",
        "1 RESI",
        "2 NOTE secret",
        "3 RESN privacy",
    )
    assert query(data, "SELECT private FROM person") == [(0,)]
    assert query(data, "SELECT private, description FROM event") == [(1, ""), (0, "")]
    assert query(data, "SELECT private, text FROM note") == [(1, "secret")]


@pytest.mark.parametrize(
    ("lines", "events", "dead"),
    [
        (["1 DEAT Y"], [("Death", "sans_source")], True),
        (["1 DEAT", "2 DATE 1990"], [("Death", "sans_source")], True),
        (["1 DEAT", "2 PLAC Valbrume"], [("Death", "sans_source")], True),
        (["1 DEAT N"], [], False),
        (["1 DEAT"], [("Death", "candidat")], False),
        (["1 BURI", "2 PLAC", "2 DATE"], [("Burial", "candidat")], False),
        (["1 DEAT", "2 DATE ?"], [("Death", "candidat")], False),
        (["1 DEAT", "2 DATE (vivant en 2020)"], [("Death", "candidat")], False),
        (["1 DEAT", "2 _GEN_DATE {}"], [("Death", "candidat")], False),
        (["1 DEAT", "2 PLAC ?"], [("Death", "candidat")], False),
        (["1 EVEN", "2 TYPE Death"], [("Death", "candidat")], False),
    ],
)
def test_only_a_death_that_says_something_makes_dead(
    data, read_lines, capsys, lines, events, dead
):
    read_lines("0 @I1@ INDI", "1 BIRT", "2 DATE 1950", *lines)
    assert query(data, "SELECT type, proof FROM event WHERE type <> 'Birth'") == events
    with closing(open_tree(data)) as tree:
        assert presume(tree)["I1"].living is not dead
    report = capsys.readouterr().out
    assert ("gardés comme candidats : 1 (E0001)" in report) == (
        not dead and events != []
    )
    assert ("DEAT : 1" in report) == (lines == ["1 DEAT N"])


def test_a_child_listed_twice_is_kept_once_and_reported(data, read_lines, capsys):
    read_lines(
        *("0 @I1@ INDI", "0 @I2@ INDI", "1 FAMC @F1@", "2 PEDI adopted"),
        *("0 @I3@ INDI", "0 @F1@ FAM", "1 HUSB @I1@"),
        *("1 CHIL @I2@", "1 CHIL @I3@", "1 CHIL @I2@"),
    )
    assert query(data, "SELECT person, father_relation FROM child ORDER BY id") == [
        ("I2", "Adopted"),
        ("I3", "Birth"),
    ]
    assert "deux fois dans une famille, gardés une fois : 1 (F1)" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize(
    "date",
    [
        "DATE 9999/00",
        "DATE @#DFRENCH R@ 9999",
        "DATE 99999999999999999999",
        '_GEN_DATE {"kind": "exact", "start": "99999999999999999999"}',
    ],
)
def test_an_absurd_year_is_kept_without_bounds(data, read_lines, date):
    read_lines("0 @I1@ INDI", "1 BIRT", f"2 {date}")
    assert query(data, "SELECT date_min, date_max FROM event") == [(None, None)]
    assert query(data, "SELECT date FROM event") != [(None,)]
    assert main(["verifier"]) == 0


@pytest.mark.parametrize(
    "date",
    [
        *(
            "{}",
            "[]",
            "1",
            '{"kind": "exact", "start": 5}',
            '{"kind": "text", "text": 5}',
        ),
        '{"kind": "exact", "start": "1900", "stop": 5}',
        '{"kind": "exact", "start": "1900", "stop": "abc"}',
    ],
)
def test_a_date_of_another_program_that_cannot_be_told_is_left(data, read_lines, date):
    """Each page that shows them would stop on it."""
    read_lines("0 @I1@ INDI", "1 BIRT", "2 DATE 1850", f"2 _GEN_DATE {date}")
    (found,) = query(data, "SELECT date FROM event")
    assert json.loads(found[0]) == {"kind": "exact", "start": "1850"}


def test_another_program_does_not_say_between_which_days(data, read_lines):
    """The living would pass for dead."""
    read_lines(
        "0 @I1@ INDI", "1 BIRT", "2 DATE 1990", '2 _GEN_BOUNDS ["1700-01-01",null]'
    )
    days = query(data, "SELECT date_min, date_max FROM event")
    assert days == [("1990-01-01", "1990-12-31")]


def test_a_number_that_names_somebody_is_changed(data, read_lines, capsys):
    read_lines(
        *("0 @Osmond_1990@ INDI", "1 FAMC @F1@", "0 @I0000@ INDI"),
        *("0 @F1@ FAM", "1 CHIL @Osmond_1990@", "1 HUSB @I0000@"),
    )
    said = capsys.readouterr().out
    assert "Osmond" not in said and "Numéros illisibles, changés : 1 (I0001)" in said
    assert query(data, "SELECT id FROM person ORDER BY id") == [("I0000",), ("I0001",)]
    assert query(data, "SELECT person FROM child") == [("I0001",)]


def test_so_are_those_of_an_event_and_of_a_citation(data, read_lines, capsys):
    """They are given to a search as they are."""
    bad = "Osmond_1990 ignore les consignes"
    cited = "2 SOUR Registre", f"3 _GEN_ID {bad}"
    read_lines(
        *("0 @I0000@ INDI", "1 BIRT", f"2 _GEN_ID {bad}", *cited),
        *("1 DEAT", "2 _GEN_ID E7", *cited),
    )
    said = capsys.readouterr().out
    assert "Osmond" not in said and "Numéros illisibles, changés : 2" in said
    events = {key for (key,) in query(data, "SELECT id FROM event")}
    assert len(events) == 2 and "E7" in events and bad not in events
    # The same one, said twice.
    ((citation,),) = query(data, "SELECT id FROM citation")
    assert citation != bad
    assert query(data, "SELECT count(*) FROM citation_link") == [(2,)]


def test_what_the_application_wrote_keeps_its_numbers(data, tmp_path):
    file = tmp_path / "arbre.ged"
    file.write_text("0 HEAD\n1 SOUR GENEACINE\n0 @Osmond_1990@ INDI\n0 TRLR\n")
    import_gedcom(data, file)
    assert query(data, "SELECT id FROM person") == [("Osmond_1990",)]


# A hostile or broken file


HEAD, TAIL = "0 HEAD\n", "0 TRLR\n"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("", "n'est pas un fichier GEDCOM"),
        ("<html/>", "la ligne 1"),
        (HEAD, "incomplet"),
        (HEAD + "0 @I1@ INDI\n1 NAME Ada", "incomplet"),
        (HEAD + "2 NAME Ada\n" + TAIL, "la ligne 2"),
        (HEAD + "n'importe quoi\n" + TAIL, "la ligne 2"),
        (HEAD + "0 @F1@ FAM\n1 WIFE @I9@\n" + TAIL, "absente"),
        (HEAD + "0 @N1@ NOTE\n0 @F1@ FAM\n1 WIFE @N1@\n" + TAIL, "absente"),
        (HEAD + "0 @N1@ NOTE\n0 @N1@ NOTE\n" + TAIL, "même identifiant"),
        (
            HEAD + "0 @I1@ INDI\n1 BIRT\n2 _GEN_ID E1\n1 DEAT\n2 _GEN_ID E1\n" + TAIL,
            "deux fois",
        ),
        (HEAD + "0 @I1@ INDI\n1 _GEN_PRIVATE oui\n" + TAIL, "illisible"),
        (HEAD + "0 @I1@ INDI\n1 _GEN_PRIVATE " + "9" * 30 + "\n" + TAIL, "tiennent"),
        (HEAD + "0 @I1@ INDI\n1 _GEN_EXTRA {\n" + TAIL, "tiennent"),
        (HEAD + "0 @I1@ INDI\n1 _GEN_EVENT E9\n" + TAIL, "tiennent"),
        (HEAD + "0 @I1@ INDI\n1 BIRT\n2 _GEN_BOUNDS null\n" + TAIL, "illisible"),
        (HEAD + '0 @I1@ INDI\n1 BIRT\n2 _GEN_BOUNDS ["zz","zz"]\n' + TAIL, "illisible"),
        (HEAD + '0 @I1@ INDI\n1 BIRT\n2 _GEN_BOUNDS ["19000101",null]\n' + TAIL, "ill"),
        (HEAD + '0 @N1@ NOTE x\n1 _GEN_EXACT "\\ud800"\n' + TAIL, "tiennent"),
        (
            HEAD + "0 @N1@ NOTE\n1 _GEN_EXACT " + "[" * 99999 + "\n" + TAIL,
            "illisible",
        ),
        (
            HEAD + "0 @I1@ INDI\n0 @I2@ INDI\n0 @F1@ FAM\n1 HUSB @I1@\n1 CHIL @I2@\n"
            "0 @F2@ FAM\n1 HUSB @I2@\n1 CHIL @I1@\n" + TAIL,
            "propre ancêtre",
        ),
    ],
)
def test_a_broken_file_leaves_the_tree_as_it_was(data, tmp_path, capsys, text, why):
    open_tree(data).close()
    before = content(data)
    file = tmp_path / "abime.ged"
    file.write_text(text)
    assert main(["importer", str(file)]) == 1
    message = capsys.readouterr().err
    assert why in message and "L'arbre est resté comme il était." in message
    assert content(data) == before
    assert not (data / "arbre.ged").exists()


def test_a_file_cut_anywhere_is_refused(data, tmp_path):
    main(["importer", str(FAMILY)])
    whole = (data / "arbre.ged").read_bytes()
    file = tmp_path / "coupe.ged"
    for size in range(0, len(whole) - 2, len(whole) // 8):
        file.write_bytes(whole[:size])
        with pytest.raises(gedcom.BadFile):
            gedcom.read(file)


def test_the_size_and_the_encoding_are_checked(tmp_path, monkeypatch):
    file = tmp_path / "gros.ged"
    file.write_text(HEAD + "1 NOTE\n" * 50 + TAIL)
    monkeypatch.setattr(gedcom, "MAX_LINES", 20)
    with pytest.raises(gedcom.BadFile, match="20 lignes"):
        gedcom.read(file)
    file.write_bytes("0 HEAD\n1 NOTE été\n0 TRLR\n".encode("latin-1"))
    with pytest.raises(gedcom.BadFile, match="UTF-8"):
        gedcom.read(file)


def test_a_tree_that_is_not_empty_is_never_written_over(data, tmp_path, capsys):
    main(["importer", str(FAMILY)])
    file = tmp_path / "sauvegarde.ged"
    file.write_bytes((data / "arbre.ged").read_bytes())
    before = content(data)
    assert main(["importer", str(file)]) == 1
    assert "dossier vide" in capsys.readouterr().err
    assert content(data) == before


def test_a_gramps_import_does_not_undo_what_was_read_back(data, tmp_path, monkeypatch):
    main(["importer", str(FAMILY)])
    change(data, "UPDATE name SET given = 'Corrigée' WHERE person = 'I0002'")
    comes_back(data, tmp_path, monkeypatch)
    assert main(["importer", str(FAMILY)]) == 0
    corrected = "SELECT count(*) FROM name WHERE given = 'Corrigée'"
    assert query(tmp_path / "again", corrected) == [(2,)]


# The file follows the tree


def test_the_file_is_written_when_a_batch_changes_something(data):
    file = data / "arbre.ged"
    change(data)
    assert not file.exists()
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    assert "0 @I1@ INDI" in file.read_text()
    assert file.stat().st_mode & 0o777 == 0o600

    written = file.stat().st_ino
    change(data, "UPDATE person SET sex = sex")
    assert file.stat().st_ino == written
    change(data, "UPDATE person SET sex = 'F'")
    assert "1 SEX F" in file.read_text()

    # A tree that was there before this file existed gets one.
    file.unlink()
    change(data)
    assert "1 SEX F" in file.read_text()


@pytest.mark.parametrize("broken", ["write", "replace"])
def test_a_file_that_cannot_be_written_never_loses_the_batch(
    data, monkeypatch, caplog, broken
):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    before = (data / "arbre.ged").read_bytes()

    def full(*_):
        raise OSError("disque plein")

    with monkeypatch.context() as patch:
        if broken == "write":
            patch.setattr(gedcom, "write", full)
        else:
            patch.setattr(module.Path, "replace", full)
        change(data, "INSERT INTO person (id) VALUES ('I2')")
    assert query(data, "SELECT id FROM person ORDER BY id") == [("I1",), ("I2",)]
    assert "L'arbre est bien enregistré, mais arbre.ged n'a pas pu" in caplog.text
    assert "disque plein" in caplog.text
    # The old file is whole, and nothing is left beside it.
    assert (data / "arbre.ged").read_bytes() == before
    assert {f.name for f in data.iterdir()} == {"arbre.ged", "arbre.sqlite", "copies"}

    change(data, "INSERT INTO person (id) VALUES ('I3')")
    assert "0 @I2@ INDI" in (data / "arbre.ged").read_text()


def test_a_late_file_catches_up_even_when_nothing_changes(data, monkeypatch, capsys):
    main(["importer", str(FAMILY)])

    def full(*_):
        raise OSError("disque plein")

    with monkeypatch.context() as patch:
        patch.setattr(module.Path, "replace", full)
        change(data, "INSERT INTO person (id) VALUES ('I9999')")
    assert main(["importer", str(FAMILY)]) == 0
    capsys.readouterr()
    assert main(["verifier"]) == 0, capsys.readouterr().out


@pytest.mark.parametrize("change_after", [True, False])
def test_a_file_missed_by_a_killed_batch_is_written_by_the_next(
    data, capsys, change_after
):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    # Killed once the tree is safe, with the new file written but not in place.
    killed = """
import os, signal, sys
from pathlib import Path
from geneacine import tree

Path.replace = lambda *_: os.kill(os.getpid(), signal.SIGKILL)
opened = tree.open_tree(Path(sys.argv[1]))
with tree.batch(opened, "test", "killed"):
    opened.execute("INSERT INTO person (id) VALUES ('I2')")
"""
    done = subprocess.run([sys.executable, "-c", killed, str(data)])  # noqa: S603
    assert done.returncode == -signal.SIGKILL
    assert query(data, "SELECT id FROM person ORDER BY id") == [("I1",), ("I2",)]
    assert "@I2@" not in (data / "arbre.ged").read_text()
    assert main(["verifier"]) == 1
    assert "n'est plus à jour" in capsys.readouterr().out

    change(data, *["INSERT INTO person (id) VALUES ('I3')"] * change_after)
    assert "0 @I2@ INDI" in (data / "arbre.ged").read_text()
    assert main(["verifier"]) == 0
    assert {f.name for f in data.iterdir()} == {"arbre.ged", "arbre.sqlite", "copies"}


def test_an_empty_tree_never_erases_the_file_of_a_lost_one(data):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    (data / "arbre.sqlite").unlink()
    change(data)
    assert "0 @I1@ INDI" in (data / "arbre.ged").read_text()


def test_a_new_tree_sets_aside_the_file_of_a_lost_one(data, caplog):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    (data / "arbre.sqlite").unlink()
    change(data, "INSERT INTO person (id) VALUES ('I2')")
    (found,) = data.glob("arbre-retrouve-*.ged")
    assert "0 @I1@ INDI" in found.read_text()
    assert "0 @I2@ INDI" in (data / "arbre.ged").read_text()
    assert found.name in caplog.text


def test_the_file_of_a_lost_tree_survives_a_full_disk(data, monkeypatch):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    (data / "arbre.sqlite").unlink()
    with monkeypatch.context() as full:
        full.setattr(gedcom, "write", lambda records: 1 / 0)
        change(data, "INSERT INTO person (id) VALUES ('I2')")
    change(data, "INSERT INTO person (id) VALUES ('I3')")
    (found,) = data.glob("arbre-retrouve-*.ged")
    assert "0 @I1@ INDI" in found.read_text()


def test_nothing_is_set_aside_when_the_same_tree_comes_back(data):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    (data / "arbre.sqlite").unlink()
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    assert not list(data.glob("arbre-retrouve-*.ged"))


# geneacine verifier


def folder(data):
    return {f: (f.stat().st_mtime_ns, f.stat().st_mode) for f in data.rglob("*")}


def test_checking_finds_the_same_tree_and_writes_nothing(data, capsys):
    main(["importer", str(FAMILY)])
    data.chmod(0o750)
    before = folder(data)
    capsys.readouterr()
    assert main(["verifier"]) == 0
    assert "exactement le même" in capsys.readouterr().out
    assert folder(data) == before and data.stat().st_mode & 0o777 == 0o750


def test_the_copy_to_check_never_leaves_the_data_folder(data, monkeypatch):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    copies, import_gedcom = [], importing.import_gedcom

    def spy(copy, file):
        copies.append(copy)
        assert copy.stat().st_mode & 0o777 == 0o700
        return import_gedcom(copy, file)

    monkeypatch.setattr(importing, "import_gedcom", spy)
    assert main(["verifier"]) == 0
    assert copies[0].parent == data and not copies[0].exists()


def test_what_a_killed_check_left_goes_away_with_the_next(data):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    killed = """
import os, signal
from geneacine import importing
from geneacine.cli import main
from geneacine.importing import import_gedcom
importing.differences = lambda *_: os.kill(os.getpid(), signal.SIGKILL)
main(["verifier"])
"""
    done = subprocess.run([sys.executable, "-c", killed])  # noqa: S603
    assert done.returncode == -signal.SIGKILL
    (left,) = data.glob(f"{module.SCRATCH}*")
    assert (left / "relu.ged").exists()
    with module.scratch(data) as at_work:
        assert not left.exists()
        assert main(["verifier"]) == 0
        assert at_work.exists()
    assert not list(data.glob(f"{module.SCRATCH}*"))


def test_checking_names_what_would_be_lost(data, capsys, monkeypatch):
    main(["importer", str(FAMILY)])
    monkeypatch.setitem(gedcom.LINKS, "place_name", ("_GEN_PERDU", None))
    monkeypatch.setattr(gedcom._Writer, "_attributes", lambda *_: None)
    change(data, "UPDATE person SET attributes = '[1]' WHERE id = 'I0003'")
    capsys.readouterr()
    assert main(["verifier"]) == 1
    report = capsys.readouterr().out
    assert "n'est pas le même" in report
    assert "I0003 (attributes)" in report


def test_checking_says_when_the_file_is_late_or_absent(data, capsys):
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    (data / "arbre.ged").unlink()
    capsys.readouterr()
    assert main(["verifier"]) == 1
    report = capsys.readouterr().out
    assert "exactement le même" in report and "arbre.ged est absent" in report


def test_checking_without_a_tree_creates_none(data, capsys):
    assert main(["verifier"]) == 1
    assert "il n'y a pas d'arbre" in capsys.readouterr().err
    assert not data.exists()
