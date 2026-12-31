import gzip
import json
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest
from build_family import FAMILY

from geneacine import gedcom, gramps, importing
from geneacine.application import open_application
from geneacine.cli import main
from geneacine.documents import locate
from geneacine.reading import words
from geneacine.records import COLUMNS
from geneacine.tree import batch, list_copies, open_tree

DOCTYPE = '<!DOCTYPE database PUBLIC "-//Gramps//DTD Gramps XML 1.7.1//EN" "x.dtd">'


@pytest.fixture
def write(tmp_path):
    """An export made of these sections; the version is not the one of the demo."""

    def write(sections="", start=DOCTYPE):
        file = tmp_path / "petit.gramps"
        file.write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n{start}\n'
            '<database xmlns="http://gramps-project.org/xml/1.7.1/">'
            f"{sections}</database>"
        )
        return file

    return write


def query(data, sql, *values):
    with closing(open_tree(data)) as tree:
        return [tuple(row) for row in tree.execute(sql, values)]


def change(data, *statements):
    with closing(open_tree(data)) as tree, batch(tree, "test", "by hand"):
        for statement in statements:
            tree.execute(statement)


def dump(data):
    with closing(open_tree(data)) as tree:
        return list(tree.iterdump())


def people(*names):
    return "".join(
        f'<person handle="_{name}" id="I{number}"><gender>F</gender>'
        f"<name><first>{name}</first></name></person>"
        for number, name in enumerate(names)
    )


# What the user gets


def test_the_invented_family_comes_in_whole(data, capsys):
    assert main(["importer", str(FAMILY)]) == 0
    report = capsys.readouterr().out
    for line in (
        "Personnes               291      291",
        "Familles                188      188",
        "Événements              712      712",
        "Lieux                     9        9",
        "Sources                  10       10",
        "Citations               235      235",
        "Notes                     4        4",
        "Documents                12       12",
        "Personne au centre : I0000\n",
        "adresses : 1",
        "Documents introuvables : 1 (O0005)",
        "Personnes mortes avant d'être nées : 1 (I0287)",
        "Événements dont la date n'est qu'un texte : 1",
    ):
        assert line in report
    assert query(data, "SELECT who, why FROM batch") == [
        ("import", "Import de famille.gramps")
    ]
    # Every date that is one allows at least one bound.
    assert query(
        data,
        "SELECT count(*) FROM event WHERE date IS NOT NULL"
        " AND coalesce(date_min, date_max) IS NULL",
    ) == [(1,)]


def test_no_command_gives_a_name_without_a_terminal(data, capsys, monkeypatch):
    """An agent can run them, and a log keep what they say."""
    main(["importer", str(FAMILY)])
    change(
        data,
        "INSERT INTO person (id) VALUES ('I9000')",
        "INSERT INTO name (person, given, surname) VALUES ('I9000', 'Osmond', 'Brise')",
        "UPDATE name SET given = given || ' Ancelin'",
    )
    # All of them are then different in the GEDCOM.
    monkeypatch.setattr(gedcom._Writer, "_attributes", lambda *_: None)
    change(data, "UPDATE person SET attributes = '[1]'")
    for command in (["importer", str(FAMILY)], ["verifier"], ["revenir"]):
        main(command)
    main(["revenir", list_copies(data)[0][1].name])
    said = capsys.readouterr()
    said = {*words(said.out + said.err)}
    assert {"i0000", "attributes", "terminal"} <= said
    names = query(data, "SELECT given, call, nick, surname FROM name")
    names = {word for name in names for word in words(*name) if len(word) > 2}
    assert len(names) > 50 and said & names == set()


def test_what_is_no_identifier_is_not_repeated(write, capsys):
    file = write(
        people("Ada")
        .replace('"I0"', '"Osmond&#x9;Brisevent"')
        .join(("<people>", "</people>"))
    )
    assert main(["importer", str(file)]) == 0
    report = capsys.readouterr().out
    assert "(illisible -> I0000)" in report and "Osmond" not in report


def test_names_places_pictures_and_notes_keep_their_details(data):
    main(["importer", str(FAMILY)])
    assert query(
        data,
        "SELECT type, prefix, surname, call, nick FROM name WHERE type <> 'Birth Name'"
        " OR prefix <> '' OR call <> '' OR nick <> '' ORDER BY id",
    ) == [
        ("Birth Name", "", "Vaudoré", "Lili", ""),
        ("Married Name", "", "Valombre", "", ""),
        ("Birth Name", "", "Serrabranca e Vinhedal", "", "A Moleira"),
        ("Birth Name", "de", "Valombre", "", ""),
        ("Also Known As", "", "Vallombre", "", ""),
    ]
    assert query(
        data,
        "SELECT region, country, round(latitude, 3), longitude FROM place"
        " WHERE label LIKE 'Isfjelden%'",
    ) == [("Nordland", "Norvège", 67.275, 14.4)]
    assert query(
        data, "SELECT x1, y1, x2, y2 FROM media_link WHERE x1 IS NOT NULL ORDER BY x1"
    ) == [(20, 22, 36, 46), (46, 26, 61, 49), (71, 44, 83, 63)]
    text, preformatted = query(
        data, "SELECT text, preformatted FROM note WHERE type = 'Transcript'"
    )[0]
    assert "« Le moulin tournait jour & nuit ; on disait <la grande roue>" in text
    assert "\n  - la grange" in text and preformatted == 1


def test_what_has_no_place_is_kept_as_it_was(write, data, capsys):
    file = write(
        """
        <header><created date="2025-01-01" version="6"/><mediapath>zz1</mediapath>
        </header>
        <tags><tag handle="_t" name="zz2"/></tags>
        <events><event handle="_e" id="E1"><type>Death</type>
          <dateval val="????-05-12" quality="zz3"/><cause>zz4</cause></event></events>
        <people><person handle="_p" id="I1"><gender>zz5</gender>
          <name sort="zz6"><first>Une</first><group>zz7</group></name>
          <eventref hlink="_e" role="Primary"><attribute type="Âge" value="zz8"/>
          </eventref><eventref hlink="_zz9"/>
          <lds_ord type="zz10"><temple val="zz11"/></lds_ord>
          <attribute type="Taille" value="zz12"><noteref hlink="_n"/></attribute>
        </person></people>
        <places><placeobj handle="_l" id="P1" type="Farm"><pname value="zz13"/>
          <coord lat="zz14" long="1"/><placeref hlink="_zz15"/></placeobj></places>
        <notes><note handle="_n" id="N1" type="General"><text>gras</text>
          <style name="bold"><range start="0" end="zz16"/></style></note></notes>
        <inconnu><chose valeur="zz17">zz18</chose></inconnu>"""
    )
    assert main(["importer", str(file)]) == 0
    report = capsys.readouterr().out
    everything = "\n".join(dump(data))
    lost = [f"zz{n}" for n in range(1, 19) if f"zz{n}" not in everything]
    assert lost == []
    for line in (
        "causes d'un événement : 1",
        "inconnu : 1",
        "Dates illisibles, gardées comme un texte : 1 (E1)",
        "Coordonnées illisibles : 1 (P1)",
        "Liens vers une fiche absente, gardés à part : 1 (I1)",
        "Lieux sans pays reconnu dans leur nom : 1 (P1)",
        "Personne au centre : aucune",
    ):
        assert line in report


def test_impossible_dates_come_in_and_are_reported(write, data, capsys):
    file = write(
        '<events><event handle="_a" id="E1"><type>Birth</type>'
        '<dateval val="1850-02-30"/></event><event handle="_b" id="E2">'
        '<type>Will</type><dateval val="2999"/></event></events>'
    )
    assert main(["importer", str(file)]) == 0
    report = capsys.readouterr().out
    assert "Dates impossibles, gardées telles quelles : 1 (E1)" in report
    assert "Événements dans le futur : 1 (E2)" in report
    date, *days = query(
        data, "SELECT date, date_min, date_max FROM event WHERE id = 'E1'"
    )[0]
    assert json.loads(date) == {"kind": "exact", "start": "1850-02-30"}
    assert days == [None, None]


@pytest.mark.parametrize(
    ("event", "confidence", "cited", "expected"),
    [
        ("Birth", 2, "event", "probable"),
        ("Baptism", 4, "event", "probable"),
        ("Birth", 1, "event", "sans_source"),
        ("Death", 4, "event", "sans_source"),
        ("Death", 3, "link", "probable"),
        ("Birth", 0, "link", "sans_source"),
        ("Birth", 4, "nothing", "sans_source"),
    ],
)
def test_a_parent_is_probable_at_most(write, data, event, confidence, cited, expected):
    ref = '<citationref hlink="_c"/>'
    on_event, on_link = (ref if cited == what else "" for what in ("event", "link"))
    file = write(
        f"""
        <events><event handle="_e" id="E1"><type>{event}</type>{on_event}</event>
        </events>
        <people><person handle="_m" id="I1"><gender>F</gender></person>
          <person handle="_p" id="I2"><gender>M</gender><eventref hlink="_e"/></person>
        </people>
        <families><family handle="_f" id="F1"><mother hlink="_m"/>
          <childref hlink="_p">{on_link}</childref></family></families>
        <citations><citation handle="_c" id="C1"><confidence>{confidence}</confidence>
          <sourceref hlink="_s"/></citation></citations>
        <sources><source handle="_s" id="S1"/></sources>"""
    )
    assert main(["importer", str(file)]) == 0
    # The father is unknown: there is no link to give a proof to.
    assert query(data, "SELECT mother_proof, father_proof FROM child") == [
        (expected, "sans_source")
    ]


def test_a_private_detail_makes_the_whole_record_private(write, data, capsys):
    file = write(
        '<people><person handle="_a" id="I1"><gender>F</gender>'
        '<name priv="1"><first>Secret</first></name></person>'
        '<person handle="_b" id="I2"><gender>F</gender></person></people>'
    )
    assert main(["importer", str(file)]) == 0
    assert query(data, "SELECT id, private FROM person") == [("I1", 1), ("I2", 0)]
    assert "confidentielles car un détail l'est : 1 (I1)" in capsys.readouterr().out


# Importing again


def test_somebody_changed_here_can_still_become_confidential(write, data, capsys):
    """Nothing else could say it, and a search would go on being told of them."""
    everybody = people("Ada", "Bea", "Cléo")
    main(["importer", str(write(f"<people>{everybody}</people>"))])
    change(
        data,
        "UPDATE name SET given = 'Béatrice' WHERE person = 'I1'",
        "UPDATE person SET private = 1 WHERE id = 'I2'",
    )
    closed = everybody.replace('id="I1"', 'id="I1" priv="1"')
    assert closed != everybody
    for _ in range(2):
        capsys.readouterr()
        assert main(["importer", str(write(f"<people>{closed}</people>"))]) == 0
        told = capsys.readouterr().out
        # Never the other way round: Cléo was marked here.
        assert query(data, "SELECT id, private FROM person ORDER BY id") == [
            ("I0", 0),
            ("I1", 1),
            ("I2", 1),
        ]
        names = query(data, "SELECT given FROM name WHERE person = 'I1'")
        assert names == [("Béatrice",)]
        assert "laissées telles quelles : 2 (I1, I2)" in told
    said = "Confidentielles d'après le fichier, et maintenant ici : 1 (I1)"
    assert said not in told
    change(data, "UPDATE person SET private = 0 WHERE id = 'I1'")
    main(["importer", str(write(f"<people>{closed}</people>"))])
    assert said in capsys.readouterr().out


def test_a_file_never_lifts_the_mark_of_somebody(write, data, capsys):
    """Even that of another file: it is lifted on their panel, by who knows why."""
    everybody = people("Ada", "Bea")
    closed = everybody.replace('id="I0"', 'id="I0" priv="1"')
    main(["importer", str(write(f"<people>{closed}</people>"))])
    renamed = everybody.replace("<first>Ada", "<first>Adèle")
    for _ in range(2):
        capsys.readouterr()
        assert main(["importer", str(write(f"<people>{renamed}</people>"))]) == 0
        assert query(data, "SELECT id, private FROM person ORDER BY id") == [
            ("I0", 1),
            ("I1", 0),
        ]
        said = "Confidentielles ici, et pas dans le fichier, gardées ainsi : 1 (I0)"
        assert said in capsys.readouterr().out
    # All the rest of the file is read.
    names = query(data, "SELECT given FROM name WHERE person = 'I0'")
    assert names == [("Adèle",)]


def test_the_same_file_twice_changes_nothing(data, capsys):
    main(["importer", str(FAMILY)])
    before = query(data, "SELECT count(*), max(id) FROM change")
    assert main(["importer", str(FAMILY)]) == 0
    assert "ajoutées : 0, mises à jour : 0, inchangées : 1462" in (
        capsys.readouterr().out
    )
    assert query(data, "SELECT count(*), max(id) FROM change") == before


def test_a_newer_file_updates_only_what_nobody_changed_here(write, data, capsys):
    main(["importer", str(write(f"<people>{people('Ada', 'Bea', 'Cléo')}</people>"))])
    change(
        data,
        "UPDATE name SET given = 'Béatrice' WHERE person = 'I1'",
        "INSERT INTO person (id) VALUES ('I3')",
        "INSERT INTO name (person, given) VALUES ('I3', 'Dora')",
    )
    # Everybody has another name, Cléo is gone, and Eve takes the number of Dora.
    newer = people("Ada", "Bea").replace("</first>", " Marie</first>")
    newer += people("Eve").replace('"I0"', '"I3"')
    capsys.readouterr()
    assert main(["importer", str(write(f"<people>{newer}</people>"))]) == 0
    assert query(data, "SELECT person, given FROM name ORDER BY person") == [
        ("I0", "Ada Marie"),
        ("I0000", "Eve"),
        ("I1", "Béatrice"),
        ("I2", "Cléo"),
        ("I3", "Dora"),
    ]
    report = capsys.readouterr().out
    assert "ajoutées : 1, mises à jour : 1, inchangées : 0" in report
    assert "Changées ici depuis, laissées telles quelles : 1 (I1)" in report
    assert "Absentes du fichier, gardées : 1 (I2)" in report
    assert "Numéro déjà pris ou illisible, changé : 1 (I3 -> I0000)" in report


def test_the_number_of_somebody_who_is_gone_is_not_given_again(write, data, capsys):
    main(["importer", str(write(f"<people>{people('Ada')}</people>"))])
    change(data, "INSERT INTO person (id) VALUES ('I1')")
    change(data, "DELETE FROM person WHERE id = 'I1'")
    # And of a tree from before a return: only the searches remember it.
    with closing(open_application(data)) as base:
        base.execute(
            "INSERT INTO waiting (made_at, session, kind, person, said)"
            " VALUES ('', '', 'question', 'I2', 'Quand ?')"
        )
    file = str(write(f"<people>{people('Ada', 'Bea', 'Cléo')}</people>"))
    capsys.readouterr()
    assert main(["importer", file]) == 0
    assert query(data, "SELECT person, given FROM name ORDER BY person") == [
        ("I0", "Ada"),
        ("I0000", "Bea"),
        ("I0001", "Cléo"),
    ]
    # They keep it: the same file changes nothing.
    before = query(data, "SELECT count(*), max(id) FROM change")
    assert main(["importer", file]) == 0
    assert query(data, "SELECT count(*), max(id) FROM change") == before


def test_what_was_deleted_here_and_is_confidential_is_said(write, data, capsys):
    """Put back, it would not be confidential."""
    main(["importer", str(write(f"<people>{people('Ada', 'Bea')}</people>"))])
    change(
        data,
        "DELETE FROM name WHERE person = 'I1'",
        "DELETE FROM person WHERE id = 'I1'",
    )
    closed = people("Ada", "Bea").replace("<first>Bea", '<first priv="1">Bea')
    closed = closed.replace('id="I1"', 'id="I1" priv="1"')
    capsys.readouterr()
    assert main(["importer", str(write(f"<people>{closed}</people>"))]) == 0
    told = capsys.readouterr().out
    assert "Supprimées ici, pas remises : 1 (I1)" in told
    assert "importez-le encore) : 1 (I1)" in told


def test_a_proof_set_here_and_a_deletion_survive_a_new_import(data, capsys):
    main(["importer", str(FAMILY)])
    child, family = query(data, "SELECT id, family FROM child LIMIT 1")[0]
    change(
        data,
        f"UPDATE child SET father_proof = 'prouve' WHERE id = {child}",  # noqa: S608
        "DELETE FROM note_link WHERE note = 'N0001'",
        "DELETE FROM note WHERE id = 'N0001'",
    )
    capsys.readouterr()
    assert main(["importer", str(FAMILY)]) == 0
    assert query(data, "SELECT father_proof FROM child WHERE id = ?", child) == [
        ("prouve",)
    ]
    assert query(data, "SELECT 1 FROM note WHERE id = 'N0001'") == []
    report = capsys.readouterr().out
    assert "Supprimées ici, pas remises : 1 (N0001)" in report
    assert "laissées telles quelles : 2" in report and family in report


def test_a_source_deleted_here_does_not_stop_a_new_import(write, data, capsys):
    def export(*citations):
        return write(
            """<events><event handle="_e" id="E1"><type>Birth</type>
            <citationref hlink="_c1"/></event></events><citations>"""
            + "".join(
                f'<citation handle="_c{n}" id="C{n}"><confidence>2</confidence>'
                '<sourceref hlink="_s"/></citation>'
                for n in citations
            )
            + '</citations><sources><source handle="_s" id="S1"/></sources>'
        )

    main(["importer", str(export(1, 2))])
    change(
        data,
        "INSERT INTO source (id, title) VALUES ('S9', 'Un autre')",
        "UPDATE citation SET source = 'S9' WHERE id = 'C1'",
        "DELETE FROM citation WHERE id = 'C2'",
        "DELETE FROM source WHERE id = 'S1'",
    )
    capsys.readouterr()
    assert main(["importer", str(export(1, 2, 3))]) == 0
    assert query(data, "SELECT id, source FROM citation") == [("C1", "S9")]
    assert query(data, "SELECT citation FROM citation_link") == [("C1",)]
    report = capsys.readouterr().out
    assert "Supprimées ici, pas remises : 3 (S1, C2, C3)" in report
    assert "Changées ici depuis, laissées telles quelles : 1 (C1)" in report

    # A number that names somebody is not repeated.
    file = export(1, 2)
    file.write_text(file.read_text().replace('"C2"', '"Osmond_1990"'))
    main(["importer", str(file)])
    assert "pas remises : 2 (S1, illisible)" in capsys.readouterr().out


def test_every_link_between_records_has_an_index(data):
    """Without one, the time of an import grows as the square of the tree."""
    with closing(open_tree(data)) as tree:
        for table, columns in COLUMNS.items():
            for name in (name for name, column in columns.items() if column.target):
                plan = tree.execute(
                    f"EXPLAIN QUERY PLAN SELECT id FROM {table} WHERE {name} = ?",  # noqa: S608
                    ("x",),
                ).fetchone()["detail"]
                assert plan.startswith("SEARCH"), f"{table}.{name}: {plan}"


def test_a_tree_made_before_the_indexes_gets_them(data):
    names = "SELECT name FROM sqlite_schema WHERE sql LIKE 'CREATE INDEX%'"
    indexes = query(data, names)
    with closing(open_tree(data)) as tree:
        for (name,) in indexes:
            tree.execute(f"DROP INDEX {name}")
    assert indexes and query(data, names) == indexes


# A hostile or broken file


def refused(file, data, capsys, why):
    """The import fails, says why, and the tree already there does not move."""
    change(data, "INSERT OR IGNORE INTO person (id) VALUES ('I9')")
    before = dump(data)
    assert main(["importer", str(file)]) == 1
    message = capsys.readouterr().err
    assert why in message and "L'arbre est resté comme il était." in message
    assert dump(data) == before


def test_a_file_too_big_once_unpacked_is_refused(tmp_path, data, capsys, monkeypatch):
    monkeypatch.setattr(gramps, "MAX_SIZE", 10 << 20)
    bomb = tmp_path / "bombe.gramps"
    bomb.write_bytes(gzip.compress(b" " * (11 << 20)))
    assert bomb.stat().st_size < 20_000
    refused(bomb, data, capsys, "dépasse 10 Mo")


def test_a_file_with_too_many_elements_is_refused_before_it_is_built(
    write, data, capsys, monkeypatch
):
    monkeypatch.setattr(gramps, "MAX_ELEMENTS", 100)
    # Broken at its end: refusing for the number shows that nobody waited for it.
    refused(write("<a/>" * 100 + "<b>"), data, capsys, "dépasse 100 éléments")


def test_a_record_with_too_many_children_is_refused(write, data, capsys, monkeypatch):
    monkeypatch.setattr(gramps, "MAX_CHILDREN", 20)
    names = "<pname value='x'/>" * 21
    place = f"<places><placeobj handle='h' id='P1'>{names}</placeobj></places>"
    refused(write(place), data, capsys, "plus de 20 éléments")


@pytest.mark.parametrize(
    "entity",
    [
        '<!ENTITY x "développée">',
        '<!ENTITY x SYSTEM "secret.txt">',
        '<!ENTITY % x SYSTEM "secret.txt"> %x;',
    ],
)
def test_declared_entities_are_refused(write, data, capsys, entity):
    start = f"<!DOCTYPE database [{entity}]>"
    refused(write("<header>&x;</header>", start), data, capsys, "entités")


def test_the_dtd_is_accepted_but_never_read(write, tmp_path, data, capsys):
    dtd = tmp_path / "piege.dtd"
    dtd.write_text('<!ENTITY x "venue de la DTD">')
    start = DOCTYPE.replace("x.dtd", dtd.as_uri())
    assert main(["importer", str(write("<header/>", start))]) == 0
    for use in ("<mediapath>&x;</mediapath>", '<created date="&x;"/>'):
        file = write(f"<header>{use}</header>", start)
        refused(file, data, capsys, "entités")


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (FAMILY.read_bytes()[:5000], "abîmé"),
        (gzip.decompress(FAMILY.read_bytes())[:90000], "abîmé"),
        (b"", "abîmé"),
        (b'<database xmlns="http://gramps-project.org/xml/1.8.0/"/>', "version 1.7"),
        (b"<html/>", "version 1.7"),
    ],
)
def test_a_broken_or_foreign_file_is_refused(tmp_path, data, capsys, content, why):
    file = tmp_path / "abime.gramps"
    file.write_bytes(content)
    refused(file, data, capsys, why)


@pytest.mark.parametrize(
    ("sections", "why"),
    [
        (
            '<people><person handle="_a" id="I1"/>'
            '<person handle="_b" id="I2"/></people>'
            '<families><family handle="_f" id="F1"><father hlink="_a"/>'
            '<childref hlink="_b"/></family><family handle="_g" id="F2">'
            '<father hlink="_b"/><childref hlink="_a"/></family></families>',
            "son propre ancêtre",
        ),
        (
            '<citations><citation handle="_c" id="C1"><sourceref hlink="_s"/>'
            "</citation></citations>",
            "source absente",
        ),
        ('<notes><note handle="_n"/><note handle="_n"/></notes>', "unique"),
        ("<a>" * 5000 + "</a>" * 5000, "imbrique"),
    ],
)
def test_a_file_that_makes_no_sense_is_refused(write, data, capsys, sections, why):
    refused(write(sections), data, capsys, why)


def test_an_import_stopped_midway_leaves_the_tree_as_it_was(
    write, data, monkeypatch, capsys
):
    main(["importer", str(write(f"<people>{people('Ada')}</people>"))])
    before, insert, written = dump(data), importing.insert, []

    def stopped(tree, table, record):
        insert(tree, table, record)
        written.append(table)
        if len(written) == 1000:
            raise KeyboardInterrupt

    monkeypatch.setattr(importing, "insert", stopped)
    capsys.readouterr()
    assert main(["importer", str(FAMILY)]) == 130
    assert "Interrompu. Rien n'entre à moitié" in capsys.readouterr().err
    assert dump(data) == before


def test_an_import_killed_midway_leaves_the_tree_as_it_was(write, data):
    main(["importer", str(write(f"<people>{people('Ada')}</people>"))])
    before = dump(data)
    # A real process that nothing can clean up after, with part of its rows on disk.
    killed = """
import os, signal, sys
from geneacine import importing
from geneacine.application import open_application
from geneacine.cli import main

insert, written = importing.insert, []

def stopped(tree, table, record):
    tree.execute("PRAGMA cache_size = 1")
    insert(tree, table, record)
    written.append(table)
    if len(written) == 1000:
        os.kill(os.getpid(), signal.SIGKILL)

importing.insert = stopped
main(["importer", sys.argv[1]])
"""
    done = subprocess.run([sys.executable, "-c", killed, str(FAMILY)])  # noqa: S603
    assert done.returncode == -signal.SIGKILL
    assert (data / "arbre.sqlite-journal").stat().st_size > 0
    assert main(["verifier"]) == 0
    assert dump(data) == before
    assert main(["importer", str(FAMILY)]) == 0
    assert main(["verifier"]) == 0


def test_a_document_stays_in_its_folder(write, tmp_path, monkeypatch, data, capsys):
    folder = tmp_path / "documents"
    (folder / "sous").mkdir(parents=True)
    (folder / "acte.png").touch()
    (tmp_path / "secret.txt").touch()
    (folder / "lien.png").symlink_to(tmp_path / "secret.txt")
    inside = folder / "acte.png"
    assert locate(folder, "sous/../acte.png") == locate(folder, str(inside)) == inside

    outside = ["../secret.txt", str(tmp_path / "secret.txt"), "lien.png"]
    assert [locate(folder, path) for path in outside] == [None] * 3
    assert locate(folder, "a\0.png") is None

    monkeypatch.setenv("GENEACINE_MEDIA", str(folder))
    objects = "".join(
        f'<object handle="_{n}" id="O{n}"><file src="{path}" mime="" description=""/>'
        "</object>"
        for n, path in enumerate([*outside, "acte.png", "x" * 5000])
    )
    assert main(["importer", str(write(f"<objects>{objects}</objects>"))]) == 0
    report = capsys.readouterr().out
    assert "hors du dossier, jamais ouverts : 3 (O0, O1, O2)" in report
    assert "introuvables : 1 (O4)" in report


def test_the_report_gives_no_order_to_the_terminal(write, capsys):
    file = write(
        '<notes><note handle="_n" id="N1"/><note handle="_m" id="N1"/></notes>'
    )
    file = file.rename(file.with_name("a\x1b[2J.gramps"))
    assert main(["importer", str(file)]) == 0
    assert "\x1b" not in capsys.readouterr().out


def test_an_identifier_that_is_a_trap_is_changed(write, data, capsys):
    # Shown, the first one reads as another.
    ids = ("I\u202e1000", "I" * 100_000, "I 1", "Osmond_Brisevent_1990")
    people = "".join(f'<person handle="_{n}" id="{key}"/>' for n, key in enumerate(ids))
    assert main(["importer", str(write(f"<people>{people}</people>"))]) == 0
    said = capsys.readouterr().out
    assert len(said) < 5000 and "Osmond" not in said
    with closing(open_tree(data)) as tree:
        found = [row[0] for row in tree.execute("SELECT id FROM person ORDER BY id")]
    # A search is given numbers, even of somebody who may be alive.
    assert found == ["I 1", "I0000", "I0001", "I0002"]


def test_a_missing_file_creates_no_tree(tmp_path, data, capsys):
    assert main(["importer", str(tmp_path / "absent.gramps")]) == 1
    assert "n'existe pas" in capsys.readouterr().err
    assert not data.exists()


def test_a_tree_in_use_is_left_alone(data, capsys, monkeypatch):
    main(["importer", str(FAMILY)])

    def busy(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(importing, "_merge", busy)
    assert main(["importer", str(FAMILY)]) == 1
    assert "database is locked" in capsys.readouterr().err
