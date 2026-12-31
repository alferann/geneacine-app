"""What a search reads: enough to work, and nothing of what is confidential."""

import json
import shutil
from contextlib import closing

import pytest
from test_living import Family
from test_news import write

from geneacine import reading
from geneacine.application import open_application
from geneacine.cli import main
from geneacine.living import presume
from geneacine.news import add_searched, add_waiting
from geneacine.person import read_person
from geneacine.tree import open_to_read

GRANDFATHER = "I0007"  # dead in 1958, and his son is alive
DAY = "1987-03-07"


@pytest.fixture(autouse=True)
def tree(ready, data, monkeypatch):
    shutil.copytree(ready, data)
    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
    return data


@pytest.fixture
def concealed(data):
    """All those who may be alive are confidential: nothing of them is told, as when the
    searches were not allowed to be about the living."""
    with closing(open_to_read(data)) as base:
        living = sorted(key for key, one in presume(base).items() if one.living)
    conceal(data, *living)
    return living


def conceal(data, *people):
    query = "UPDATE person SET private = 1 WHERE id IN (SELECT value FROM json_each(?))"
    write(data, lambda tree: tree.execute(query, (json.dumps(people),)))


@pytest.fixture
def ask(capsys):
    def run(*words, code=0):
        assert main([*words]) == code
        return json.loads(capsys.readouterr().out)

    return run


def test_somebody_is_found_with_a_fault_or_without_accents(ask):
    def found(*words):
        return [one["numero"] for one in ask("chercher", *words)["personnes"]]

    assert found("tiserel", "Donatien") == ["I0032"]
    assert found("quatrevignes", "MELANIE", "1854")[0] == "I0035"
    assert found("oystein", "vaudore") == ["I0056"]
    # The usual name is another one.
    assert ask("chercher", "Halvardsen")["trouvees"] == 1
    assert found("personne") == [] and found("?") == []
    assert ask("lire", "I9999", code=1)["erreur"] == "personne n'a ce numéro"


def test_somebody_is_read_with_what_proves_it_and_what_is_missing(ask):
    said = ask("lire", "I0032")
    assert said["personne"]["nom"] == "Donatien Tisserel"
    birth = said["faits"][0]
    assert birth["type"] == "naissance" and birth["date"] == "19 mars 1841"
    assert birth["preuve"] == "sans_source" and birth["lieu"].startswith("Pontvermeil")
    (act,) = said["actes"]
    assert act["page"] == "Naissances 1841, vue 43" and act["pour"] == [birth["numero"]]
    assert said["manque"][:2] == ["pere", "mere"]
    assert f"source de {birth['numero']}" in said["manque"]
    (union,) = said["famille"]["unions"]
    assert union["conjoint"]["nom"] == "Clémence Vaudoré"
    # Another man of the same name, that nothing proves.
    said = ask("lire", "I0014")
    assert [one["numero"] for one in said["pistes"]["personnes"]] == ["I0288"]
    assert ask("lire", GRANDFATHER)["pistes"]["faits"][0]["numero"] == "E9000"


def test_the_living_are_read_as_the_others(ask, data):
    """By the choice of the user, that the export and the documents do not follow."""
    with closing(open_to_read(data)) as base:
        living = {key for key, one in presume(base).items() if one.living}
        assert reading.Mask(base).people == living
        assert reading.mask_for_searches(base).people == set()
    for key in living:
        said = ask("lire", key)
        assert said["personne"]["presume_vivant"] and "nom" in said["personne"], key
        # Nobody who may be alive has a death to look for.
        assert "faits" in said and "deces" not in said["manque"], key
        masked = [one for one in said["notes"] if one["texte"] == reading.MASKED]
        assert len(masked) == (key == "I0001"), key  # a confidential note
        assert json.dumps(said, ensure_ascii=False).count("masqu") == len(masked), key
    son = ask("lire", "I0003")
    assert ask("chercher", son["personne"]["nom"])["personnes"][0] == son["personne"]
    dead = ask("lire", GRANDFATHER)
    assert "presume_vivant" not in dead["personne"]
    assert son["personne"].items() <= dead["famille"]["unions"][0]["enfants"][0].items()


def test_a_recent_year_is_only_told_when_nothing_is_confidential(ask, data):
    """It can be the one of somebody confidential that the note does not name."""

    def act(tree):
        tree.execute("INSERT INTO note (id, text) VALUES ('N9', 'Parti en 1987')")
        query = "INSERT INTO note_link (note, person) VALUES ('N9', ?)"
        tree.execute(query, (GRANDFATHER,))
        tree.execute("INSERT INTO event (id, type) VALUES ('E900', 'Divorce')")

    def read():
        notes = ask("lire", GRANDFATHER)["notes"]
        return next(one["texte"] for one in notes if one["numero"] == "N9")

    write(data, act)
    assert read() == "Parti en 1987"
    query = "UPDATE event SET private = 1 WHERE id = 'E900'"
    write(data, lambda tree: tree.execute(query))
    assert read() == reading.MASKED
    # What is gone stays as masked as it was.
    write(data, lambda tree: tree.execute("DELETE FROM event WHERE id = 'E900'"))
    assert read() == reading.MASKED


def test_somebody_confidential_who_is_gone_stays_hidden(ask, data):
    def act(tree):
        tree.execute("INSERT INTO person (id, private) VALUES ('I0900', 1)")
        tree.execute(
            "INSERT INTO name (person, given, surname)"
            " VALUES ('I0900', 'Osmonde', 'Brisevent')"
        )
        tree.execute("INSERT INTO note (id, text) VALUES ('N9', 'Osmonde Brisevent')")
        query = "INSERT INTO note_link (note, person) VALUES ('N9', ?)"
        tree.execute(query, (GRANDFATHER,))

    def leave(tree):
        tree.execute("DELETE FROM name WHERE person = 'I0900'")
        tree.execute("DELETE FROM person WHERE id = 'I0900'")

    for change in (act, leave):
        write(data, change)
        assert "Osmonde" not in json.dumps(ask("lire", GRANDFATHER))


def test_nothing_of_what_is_confidential_comes_out(ask, data, tmp_path, concealed):
    living = concealed
    assert len(living) > 10
    hidden = "I0100"  # born in 1757, but the user marked him

    def act(tree):
        """Each of them gets a name, a day and a place that nobody else has."""
        tree.execute("UPDATE person SET private = 1 WHERE id = ?", (hidden,))
        for at, key in enumerate([*living, hidden]):
            tree.execute(
                "DELETE FROM citation_link WHERE name IN"
                " (SELECT id FROM name WHERE person = ?)",
                (key,),
            )
            tree.execute("DELETE FROM name WHERE person = ?", (key,))
            tree.execute(
                "INSERT INTO name (person, given, surname, nick) VALUES (?, ?, ?, ?)",
                (key, f"Prenomcache{at} Marie", f"Nomcache{at}", f"Surnomcache{at}"),
            )
        tree.execute("INSERT INTO place (id, label) VALUES ('P1', 'Lieucache')")
        shared = (
            "SELECT event FROM participant LEFT JOIN family"
            " ON family.id = family WHERE person IN (SELECT value FROM json_each(?1))"
            " OR father IN (SELECT value FROM json_each(?1))"
            " OR mother IN (SELECT value FROM json_each(?1))"
        )
        tree.execute(
            "UPDATE event SET place = 'P1', description = 'Descriptioncache',"  # noqa: S608
            " date = json_object('kind', 'exact', 'start', ?2), date_min = ?2,"
            f" date_max = ?2 WHERE id IN ({shared})",
            (json.dumps(living), DAY),
        )
        # The son of the grandfather, then somebody who is not of his family.
        son, other = living.index("I0003"), living.index("I0002")
        full = f"NOMCACHE{other}, Prénomcache{other}"
        for at, text in enumerate(
            (
                f"Chez {full} l'été",
                f"Son petit prenomcache{son} jouait là",
                "Un fils, né le 7 mars 1987",
                "Privecache",
            )
        ):
            tree.execute(
                "INSERT INTO note (id, text, private) VALUES (?, ?, ?)",
                (f"N9{at}", text, int(text == "Privecache")),
            )
            tree.execute(
                "INSERT INTO note_link (note, person) VALUES (?, ?)",
                (f"N9{at}", GRANDFATHER),
            )
        tree.execute(
            "INSERT INTO source (id, title, publication) VALUES ('S9', ?1, ?1)",
            (f"Acte de {full}",),
        )
        tree.execute(
            "INSERT INTO source (id, title, private) VALUES ('S8', 'Titrecache', 1)"
        )
        tree.execute(
            "INSERT INTO media (id, path, title) VALUES ('O9', 'x', ?)", (full,)
        )
        details = json.dumps([{"type": "Extrait", "value": full}])
        for key, source in (("C9", "S9"), ("C8", "S8")):
            tree.execute(
                "INSERT INTO citation (id, source, page, attributes)"
                " VALUES (?, ?, ?, ?)",
                (key, source, full, details),
            )
            tree.execute(
                "INSERT INTO citation_link (citation, person) VALUES (?, ?)",
                (key, GRANDFATHER),
            )
        tree.execute("INSERT INTO media_link (media, citation) VALUES ('O9', 'C9')")
        tree.execute(
            "INSERT INTO citation (id, source, page) VALUES ('C7', 'S0005', 'Cache')"
        )
        tree.execute("INSERT INTO note (id, text) VALUES ('N7', 'Cache')")
        for who in (GRANDFATHER, "I0003"):
            for kind, key in (("citation", "C7"), ("note", "N7")):
                tree.execute(
                    f"INSERT INTO {kind}_link ({kind}, person) VALUES (?, ?)",  # noqa: S608
                    (key, who),
                )
        # His death, that the user marked.
        tree.execute("UPDATE event SET private = 1, place = 'P1' WHERE id = 'E0009'")
        tree.execute(
            "UPDATE event SET description = ? WHERE id = 'E0008'", (f"Avec {full}",)
        )
        return full

    full = write(data, act)

    def wrong(tree):
        """The widow is confidential: the user cancelled their divorce."""
        (couple,) = tree.execute(
            "SELECT id FROM family WHERE father = 'I0005' AND mother = 'I0006'"
        ).fetchone()
        tree.execute(
            "INSERT INTO event (id, type, date, place) VALUES ('E9', 'Divorce',"
            " json_object('kind', 'exact', 'start', ?), 'P1')",
            (DAY,),
        )
        tree.execute(
            "INSERT INTO participant (event, family, role) VALUES ('E9', ?, 'Family')",
            (couple,),
        )

    write(data, wrong)

    def cancel(tree):
        tree.execute("DELETE FROM participant WHERE event = 'E9'")
        tree.execute("DELETE FROM event WHERE id = 'E9'")

    write(data, cancel, "annulation")
    with closing(open_application(data)) as base:
        for who in (GRANDFATHER, "I0003"):
            add_searched(base, "recherche 1", "Mairie", f"Acte de {full}", who)
        add_searched(base, "recherche 1", "Lieucache", "Naissance", "I0003")
        add_waiting(base, "recherche 1", "question", "Descriptioncache", "I0003")

    with closing(open_to_read(data)) as base:
        # Everybody of the same families, and of the same events.
        near = {
            one
            for row in base.execute(
                "SELECT father, mother, person FROM family"
                " LEFT JOIN child ON family = family.id"
            )
            if {*row} & {*living, hidden}
            for one in row
            if one
        }
    answers = {key: ask("lire", key) for key in sorted({*near, *living, GRANDFATHER})}
    answers["journal"] = ask("journal")
    for word in ("prenomcache1", "nomcache2", "surnomcache3", "1987", full):
        answers[word] = ask("chercher", word)
        assert answers[word]["personnes"] == [], word
    # Neither does a lot that is tried on them.
    people = {
        "a": {"numero": "I0003", "nom_attendu": "Firmin"},
        "b": {"numero": "I0005", "nom_attendu": "Sigurd Vaudoré"},
        "c": {"numero": "I0006", "nom_attendu": "masqué"},
    }
    fact = {"preuve": "prouve", "actes": ["x"], "date": "1950"}
    facts = [fact | {"couple": ["b", "c"], "type": "mariage"}]
    facts += [fact | {"personne": "b", "type": "mariage", "fait": "E0604"}]
    acts = {"x": {"source": {"titre": "x"}, "page": "1"}}
    lot = {"session": DAY, "pourquoi": "essai", "personnes": people}
    file = tmp_path / "lot.json"
    file.write_text(json.dumps(lot | {"actes": acts, "faits": facts}))
    answers["lot"] = ask("lot", str(file), code=1)

    for where, answer in answers.items():
        text = json.dumps(answer, ensure_ascii=False).casefold()
        for word in ("cache", "7 mars", "1987", DAY):
            assert word not in text, (where, word, text)
    # What was masked was there to be read, and the rest still is.
    told = answers[GRANDFATHER]
    assert told["personne"]["nom"] == "Barnabé Valombre"
    masked = [one for one in told["notes"] if one["texte"].startswith("[masqué")]
    assert len(masked) >= 4
    assert any(
        "puits" in one["texte"] or "meunier" in one["texte"] for one in told["notes"]
    )
    assert answers["I0003"].keys() == {"personne", "lien_avec_le_centre", "famille"}
    assert len(answers["journal"]["recherches"]) == 3
    assert not answers["journal"]["annulations"]


def test_the_notes_of_a_whole_source_are_not_told(ask, data):
    """The panel of the user shows them; a search is told as much as before."""
    with closing(open_to_read(data)) as base:
        ((given, surname),) = base.execute(
            "SELECT given, surname FROM name WHERE person = 'I0003'"
        )
        assert presume(base)["I0003"].living
    who = (GRANDFATHER, "I0003", "I0032")
    before = [ask("lire", key) for key in who]

    def act(tree):
        for key, text in (("N98", f"Vu chez {given} {surname}"), ("N99", "Registre")):
            tree.execute("INSERT INTO note (id, text) VALUES (?, ?)", (key, text))
            tree.execute(
                "INSERT INTO note_link (note, source) SELECT ?, id FROM source", (key,)
            )

    write(data, act)
    with closing(open_to_read(data)) as base:
        shown = read_person(base, GRANDFATHER)["sources"][0]["notes"]
    assert {f"Vu chez {given} {surname}", "Registre"} <= {one["text"] for one in shown}
    assert [ask("lire", key) for key in who] == before


def test_what_was_cancelled_is_said_with_its_proof(ask, data):
    def found(tree):
        for query in (
            "INSERT INTO person (id, sex) VALUES ('I0900', 'M'), ('I0901', 'M')",
            "INSERT INTO name (person, given, surname) VALUES"
            " ('I0900', 'Osmond', 'Tisserel'), ('I0901', 'Oscar', 'Valombre')",
            "INSERT INTO family (id, father) VALUES ('F900', 'I0900'),"
            " ('F901', 'I0901')",
            "INSERT INTO child (id, family, person, father_proof) VALUES"
            " (900, 'F900', 'I0032', 'prouve'), (901, 'F901', 'I0284', 'prouve')",
            "INSERT INTO source (id, title) VALUES ('S900', 'Mariages')",
            "INSERT INTO citation (id, source, page) VALUES ('C900', 'S900', 'vue 3')",
            "INSERT INTO citation_link (id, citation, child) VALUES (900, 'C900', 900)",
        ):
            tree.execute(query)

    def cancel(tree):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        for table, which in (
            ("citation_link", "id = 900"),
            ("child", "id IN (900, 901)"),
            ("family", "id IN ('F900', 'F901')"),
            ("name", "person IN ('I0900', 'I0901')"),
            ("person", "id IN ('I0900', 'I0901')"),
            ("citation", "id = 'C900'"),
            ("source", "id = 'S900'"),
        ):
            tree.execute(f"DELETE FROM {table} WHERE {which}")  # noqa: S608

    write(data, found)
    write(data, cancel, "annulation")
    fathers = [one for one in ask("journal")["annulations"] if one["quoi"] != "nom"]
    assert {one["valeur"] for one in fathers} == {"Osmond Tisserel", "Oscar Valombre"}
    conceal(data, "I0284")
    said = ask("journal")["annulations"]
    (father,) = (one for one in said if one["quoi"] == "filiation")
    assert father["personne"]["numero"] == "I0032" and father["detail"] == "pere"
    assert father["valeur"] == "Osmond Tisserel"
    assert father["preuves"] == ["Mariages, vue 3"]
    # The child of the other one is confidential.
    assert "I0284" not in json.dumps(said)
    assert ask("journal", "I0032")["annulations"] == [father]
    assert ask("journal", "I0033")["annulations"] == []


def test_what_was_cancelled_does_not_say_what_became_confidential(ask, data):
    def found(tree):
        family = Family(tree)
        family.event("Residence", "1853", person="I0032")
        for query in (
            "INSERT INTO place (id, label) VALUES ('P900', 'Sainte-Orline')",
            "UPDATE event SET place = 'P900' WHERE id = (SELECT event FROM participant"
            " ORDER BY id DESC LIMIT 1)",
            "INSERT INTO source (id, title) VALUES ('S900', 'Registre')",
            "INSERT INTO citation (id, source, page) VALUES ('C900', 'S900', 'vue 3')",
            "INSERT INTO citation_link (citation, event) SELECT 'C900', max(event)"
            " FROM participant WHERE event = (SELECT event FROM participant"
            " ORDER BY id DESC LIMIT 1)",
        ):
            tree.execute(query)

    def cancel(tree):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        event = tree.execute("SELECT id FROM event WHERE place = 'P900'").fetchone()
        tree.execute("DELETE FROM citation_link WHERE event = ?", event)
        tree.execute("DELETE FROM participant WHERE event = ?", event)
        tree.execute("DELETE FROM event WHERE id = ?", event)

    write(data, found)
    write(data, cancel, "annulation")
    (said,) = ask("journal")["annulations"]
    assert "Sainte-Orline" in said["valeur"] and said["preuves"] == ["Registre, vue 3"]
    for table in ("place", "source"):
        query = f"UPDATE {table} SET private = 1 WHERE id LIKE '_900'"  # noqa: S608
        write(data, lambda tree, query=query: tree.execute(query))
    (hidden,) = ask("journal")["annulations"]
    assert hidden["valeur"] == reading.MASKED and hidden["preuves"] == [reading.MASKED]


def test_a_confidential_family_does_not_say_who_the_parents_are(ask, data):
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE family SET private = 1 WHERE father = 'I0032'"
        ),
    )
    for key in ("I0032", "I0033", "I0016"):
        said = ask("lire", key)
        assert said["famille"] == {"confidentiel": True}, key
        assert said["lien_avec_le_centre"] is None
        around = {who["numero"] for one in said["faits"] for who in one.get("avec", ())}
        assert not around & {"I0032", "I0033", "I0016"}, key


def test_an_event_does_not_say_who_the_parents_are_either(ask, data):
    """Those who are there, their roles, and a number read on two records tie them."""
    child, father, mother, other = "I0016", "I0032", "I0033", "I0007"

    def share(tree):
        (birth,) = tree.execute(
            "SELECT event.id FROM event JOIN participant ON event = event.id"
            " WHERE person = ? AND type = 'Birth'",
            (child,),
        ).fetchone()
        for key, role in ((father, "Father"), (mother, "Mother"), (other, "Témoin")):
            tree.execute(
                "INSERT INTO participant (event, person, role) VALUES (?, ?, ?)",
                (birth, key, role),
            )

    def with_them(key):
        facts = ask("lire", key)["faits"]
        numbers = {one["numero"] for one in facts}
        return numbers, {who["numero"] for one in facts for who in one.get("avec", ())}

    write(data, share)
    # And their own wedding, in another family.
    around = with_them(child)[1]
    assert around > {father, mother, other}
    assert with_them(father)[0] & with_them(mother)[0] & with_them(child)[0]
    write(
        data,
        lambda tree: tree.execute(
            "UPDATE family SET private = 1 WHERE father = 'I0032'"
        ),
    )
    assert with_them(child)[1] == around - {father, mother}
    # The birth stays with the one who was born.
    assert "naissance" in {one["type"] for one in ask("lire", child)["faits"]}
    assert not {child, father, mother} & with_them(other)[1]
    read = [with_them(key)[0] for key in (child, father, mother)]
    assert not (read[0] & read[1] or read[0] & read[2] or read[1] & read[2])
    assert all(read)


HIDE = "UPDATE family SET private = 1 WHERE father = 'I0032'"


def numbers(said):
    """Every number of a page, but those of the people and of the registers."""
    acts = said["actes"]
    all_ = [
        *said["faits"],
        *acts,
        *said["notes"],
        *(i for a in acts for i in a.get("images", ())),
    ]
    return {one["numero"] for one in all_}


@pytest.mark.parametrize("masked", [False, True])
def test_nor_does_what_is_read_on_two_of_their_pages(ask, data, masked):
    """An act that proves something of each of them, its image, a note."""
    pages = "I0016", "I0032", "I0033"

    def cite(tree):
        for query in (
            "INSERT INTO source (id, title) VALUES ('S900', 'Naissances 1870')",
            "INSERT INTO media (id, path) VALUES ('O900', 'acte.jpg')",
            "INSERT INTO note (id, text) VALUES ('N900', 'Lu deux fois')",
            "INSERT INTO note (id, text) VALUES ('N901', 'Au dos')",
        ):
            tree.execute(query)
        for at, key in enumerate(pages):
            # The same page of a register, twice.
            citation = "C901" if at else "C900"
            tree.execute(
                "INSERT OR IGNORE INTO citation (id, source, page, private)"
                " VALUES (?, 'S900', 'acte 12', ?)",
                (citation, masked),
            )
            query = "INSERT INTO citation_link (citation, person) VALUES (?, ?)"
            tree.execute(query, (citation, key))
            query = "INSERT INTO note_link (note, person) VALUES ('N900', ?)"
            tree.execute(query, (key,))
        for table, one in (("media", "O900"), ("note", "N901")):
            tree.execute(
                f"INSERT INTO {table}_link ({table}, citation)"  # noqa: S608
                " VALUES (?, 'C900'), (?, 'C901')",
                (one, one),
            )

    write(data, cite)
    child, father, mother = (numbers(ask("lire", key)) for key in pages)
    assert child & father & mother >= {"N900"}
    assert "C900" in child and "C901" in father & mother
    write(data, lambda tree: tree.execute(HIDE))
    said = [ask("lire", key) for key in pages]
    child, father, mother = map(numbers, said)
    assert not (child & father or child & mother or father & mother)
    assert "acte 12" not in json.dumps(said)
    # What only one of them has is still there.
    assert child and father and mother


def test_nor_what_was_cancelled_of_both(ask, data):
    def found(tree):
        family = Family(tree)
        family.count = 900
        (key,) = tree.execute("SELECT id FROM family WHERE father = 'I0032'").fetchone()
        family.event("Marriage Contract", "1869-02-03", family=key)

    def cancel(tree):
        tree.execute("PRAGMA defer_foreign_keys = ON")
        tree.execute("DELETE FROM participant WHERE event = 'E901'")
        tree.execute("DELETE FROM event WHERE id = 'E901'")

    write(data, found)
    write(data, cancel, "annulation")
    said = ask("journal")["annulations"]
    assert {one["personne"]["numero"] for one in said} == {"I0032", "I0033"}
    write(data, lambda tree: tree.execute(HIDE))
    assert not ask("journal")["annulations"]


def test_a_role_and_a_relation_are_read_like_any_text(ask, data, concealed):
    """Gramps lets anybody write what they want there."""

    def name(tree):
        said = "Comme Camille Valombre"
        tree.execute(
            "INSERT INTO participant (event, person, role) SELECT event, ?, ?"
            " FROM participant WHERE person = 'I0033' LIMIT 1",
            (key, said),
        )
        tree.execute(
            "UPDATE child SET father_relation = ?, mother_relation = ?"
            " WHERE person = ?",
            (said, said, key),
        )

    key = "I0016"
    write(data, name)
    for one in (key, "I0033"):
        assert "Camille" not in json.dumps(ask("lire", one), ensure_ascii=False)
    said = ask("lire", key)
    assert {one["par"] for one in said["famille"]["parents"]} == {reading.MASKED}
    assert {one["role"] for one in said["faits"] if "role" in one} == {reading.MASKED}


def test_nobody_is_related_through_a_confidential_couple(ask, data):
    """From above it, the number of generations would say who the parents are."""
    assert ask("lire", "I0023")["lien_avec_le_centre"]["generations_montees"] == 4
    write(
        data,
        lambda tree: tree.execute("UPDATE family SET private = 1 WHERE id = 'F0005'"),
    )
    for key in ("I0005", "I0011", "I0023"):
        assert ask("lire", key)["lien_avec_le_centre"] is None, key
    assert ask("lire", "I0007")["lien_avec_le_centre"]
    # The user still sees it.
    with closing(open_to_read(data)) as tree:
        assert read_person(tree, "I0023")["kin"]["up"] == 4


def test_the_length_of_the_journal_does_not_count_what_is_masked(ask, data, concealed):
    with closing(open_application(data)) as base, base:
        for number in range(3):
            add_waiting(base, "recherche 1", "question", f"Acte {number}", "I0032")
        for _ in range(reading.LINES):
            add_waiting(base, "recherche 1", "question", "Descriptioncache", "I0003")
    assert len(ask("journal")["attentes"]) == 3


def test_the_order_does_not_date_what_is_masked(data, concealed):
    """A wedding with somebody confidential, listed after 1930, would be of later."""

    def act(tree):
        family = Family(tree)
        family.event("Occupation", "1950", person="I0005")
        for key, born, dead in (
            ("father", "1900", "1970"),
            ("first", "1930", "1940"),
            ("hidden", "1933", None),
            ("third", "1936", "1940"),
        ):
            family.person(key, Birth=born, **({"Death": dead} if dead else {}))
        tree.execute("UPDATE person SET private = 1 WHERE id = 'hidden'")
        couple = family.couple("father")
        for position, key in enumerate(("first", "hidden", "third")):
            family._add("child", family=couple, person=key, position=position)
        # Another version of their baptism, the best proved, is confidential.
        for proof, private in (("prouve", 1), ("probable", 0)):
            key = f"B{private}"
            tree.execute(
                "INSERT INTO event (id, type, proof, private, date, date_min, date_max)"
                " VALUES (?, 'Baptism', ?, ?, ?, '1931-01-01', '1931-12-31')",
                (key, proof, private, json.dumps({"kind": "exact", "start": "1931"})),
            )
            tree.execute(
                "INSERT INTO participant (event, role, person)"
                " VALUES (?, 'Primary', 'I0005')",
                (key,),
            )

    write(data, act)
    with closing(open_to_read(data)) as tree:
        people = [key for (key,) in tree.execute("SELECT id FROM person")]
        mask = reading.mask_for_searches(tree)
        before = {key: reading.read(tree, key) for key in people}
    assert len(mask.masked_events) > 10 and "B1" in mask.masked_events
    assert "hidden" in mask.people and not mask.people & {"father", "first", "third"}

    for turn, years in enumerate((("1936", "1999"), ("1999", "1936"))):

        def move(tree, turn=turn, years=years):
            for number, key in enumerate(sorted(mask.masked_events)):
                year = years[number % 2]
                tree.execute(
                    "UPDATE event SET date = ?, date_min = ?, date_max = ?"
                    " WHERE id = ? AND date_min IS NOT NULL",
                    (
                        json.dumps({"kind": "exact", "start": year}),
                        f"{year}-01-01",
                        f"{year}-12-31",
                        key,
                    ),
                )
            for key in mask.people:
                tree.execute(
                    "UPDATE child SET position = ? WHERE person = ?",
                    (-1 if turn else 99, key),
                )

        write(data, move)
        with closing(open_to_read(data)) as tree:
            assert reading.mask_for_searches(tree).people == mask.people
            for key in people:
                assert reading.read(tree, key) == before[key], key


def test_indirect_confidential_links_and_short_names_are_masked(ask, data, concealed):
    def act(tree):
        tree.execute("UPDATE family SET private = 1 WHERE father = ?", (GRANDFATHER,))
        tree.execute("UPDATE name SET given = 'ZephCache' WHERE person = 'I0003'")
        tree.execute(
            "UPDATE name SET given = 'Ana ZoeCache', surname = 'Li'"
            " WHERE person = 'I0002'"
        )
        tree.execute(
            "INSERT INTO source (id, title, private) VALUES ('S95', 'Prive', 1)"
        )
        tree.execute(
            "INSERT INTO citation (id, source, page) VALUES ('C95', 'S95', 'p1')"
        )
        tree.execute(
            "INSERT INTO citation_link (citation, person) VALUES ('C95', ?)",
            (GRANDFATHER,),
        )
        tree.execute(
            "INSERT INTO note (id, text) VALUES ('N95', 'NoteSourcePriveeCache')"
        )
        tree.execute("INSERT INTO note_link (note, citation) VALUES ('N95', 'C95')")
        tree.execute("UPDATE event SET private = 1 WHERE id = 'E0009'")
        tree.execute(
            "INSERT INTO citation (id, source, page) VALUES ('C96', 'S0005', 'p2')"
        )
        tree.execute(
            "INSERT INTO citation_link (citation, event) VALUES ('C96', 'E0009')"
        )
        tree.execute("INSERT INTO note (id, text) VALUES ('N96', 'NoteFaitPriveCache')")
        tree.execute("INSERT INTO note_link (note, citation) VALUES ('N96', 'C96')")
        for nid, text in (
            ("N97", "Son fils ZephCache joue ici"),
            ("N98", "Chez ZoeCache Li"),
        ):
            tree.execute("INSERT INTO note (id, text) VALUES (?, ?)", (nid, text))
            tree.execute(
                "INSERT INTO note_link (note, person) VALUES (?, ?)",
                (nid, GRANDFATHER),
            )
        # The citation on the link with a confidential parent is masked.
        tree.execute("INSERT INTO person (id, sex) VALUES ('I0950', 'M')")
        tree.execute(
            "INSERT INTO name (person, given, surname)"
            " VALUES ('I0950', 'Enfant', 'Valombre')"
        )
        tree.execute(
            "INSERT INTO event (id, type, date, date_min, date_max)"
            " VALUES ('E950', 'Death', json_object('kind', 'exact', 'start', '1960'),"
            " '1960-01-01', '1960-12-31')"
        )
        tree.execute(
            "INSERT INTO participant (event, person, role)"
            " VALUES ('E950', 'I0950', 'Primary')"
        )
        tree.execute("INSERT INTO family (id, father) VALUES ('F950', 'I0003')")
        tree.execute(
            "INSERT INTO child (id, family, person) VALUES (950, 'F950', 'I0950')"
        )
        tree.execute(
            "INSERT INTO citation (id, source, page)"
            " VALUES ('C97', 'S0005', 'FiliationVivantCache')"
        )
        tree.execute("INSERT INTO citation_link (citation, child) VALUES ('C97', 950)")

    write(data, act)
    for key in (GRANDFATHER, "I0950"):
        text = json.dumps(ask("lire", key), ensure_ascii=False).casefold()
        assert "cache" not in text, (key, text)


@pytest.mark.parametrize(
    "text",
    [
        "Clémence Vaudoré",
        "Copie remise par Clémence Aubépine",
        "q?p=cl%C3%A9mence&n=vaudor%C3%A9",
        "?q=Cl%25C3%25A9mence+VAUDOR%25C3%2589",
        "?q=Cl%u00e9mence%20Vaudor%u00e9",
        r"Cl\u00e9mence Vaudor\u00e9",
        "Cl&eacute;mence Vaudor&#xE9;",
        # Stuck to something else
        "Vaudoré1987Clémence.jpg",
        "https://demo.invalid/q?givenName=Cl%C3%A9mence&a.exact=on&b=1&c=2&surname=vaudore",
        "PhotoClémenceVaudoré2.jpg",
        "photo_clemencevaudore.jpg",
        "VAUDORéClémence",
        "Clémence RocHalva",
        # Cut
        "Clém\u00adence Vau\u200bdoré",
        "Clémence Vau\u3164doré",
        "Clémence Vaudo-\n  ré",
        "Clémence Vaudo\u00ad\nré",
        "C l é m e n c e  V a u d o r é",
        "Clémence Vau.do.ré",
        "Clémence Vau<wbr>doré",
        # Every name with every other one, whatever the row
        "Lili Vaudoré",
        "Clémence Halvardsen",
        "Halvardsen, Lili",
        "Clémence Marie Dorvain",
        "Lili d’Orvain",
        "Aubépine, Clémence",
        "Mme Lili Aubépine",
        "Marie-Rose Vaudoré",
        "MarieRose Vaudoré",
    ],
)
def test_a_name_is_masked_however_it_is_written(ask, data, text):
    def act(tree):
        """I0900 is hidden: a name of birth, a usual one, and that of a partner."""
        tree.execute(
            "INSERT INTO person (id, private) VALUES ('I0900', 1), ('I0901', 0)"
        )
        tree.executemany(
            "INSERT INTO name (person, given, call, prefix, surname)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                ("I0900", "Clémence Marie-Rose", "", "", "Vaudoré"),
                ("I0900", "", "Lili", "d'", "Orvain"),
                ("I0900", "Clémence", "", "", "Halvardsen"),
                ("I0900", "Clémence", "", "", "Roc’Halva"),
                ("I0901", "Aubin", "", "", "Aubépine"),
            ],
        )
        tree.execute(
            "INSERT INTO family (id, father, mother) VALUES ('F900', 'I0901', 'I0900')"
        )
        tree.execute("INSERT INTO note (id, text) VALUES ('N900', ?)", (text,))
        tree.execute(
            "INSERT INTO note_link (note, person) VALUES ('N900', ?)", ("I0100",)
        )

    write(data, act)
    notes = {one["numero"]: one["texte"] for one in ask("lire", "I0100")["notes"]}
    assert notes["N900"] == reading.MASKED


def test_the_first_name_of_a_relative_is_enough_in_a_file_name(ask, data, concealed):
    def act(tree):
        tree.execute("UPDATE name SET given = 'Zéphyr' WHERE person = 'I0003'")
        for at, text in enumerate(("PhotoZéphyr2.jpg", "?p=z%C3%A9phyr", "Z.é.phyr")):
            tree.execute("INSERT INTO note (id, text) VALUES (?, ?)", (f"N9{at}", text))
            tree.execute(
                "INSERT INTO note_link (note, person) VALUES (?, ?)",
                (f"N9{at}", GRANDFATHER),
            )

    write(data, act)
    notes = {one["numero"]: one["texte"] for one in ask("lire", GRANDFATHER)["notes"]}
    assert {notes[f"N9{at}"] for at in range(3)} == {reading.MASKED}


def test_the_others_are_still_read(ask, data, concealed):
    """What looks like the name of somebody confidential, in pieces, and is not one."""

    def act(tree):
        tree.execute("UPDATE name SET given = 'Jeanne' WHERE person = 'I0003'")
        tree.execute(
            "UPDATE name SET given = 'Ana', surname = 'Costa' WHERE person = 'I0002'"
        )
        tree.execute("INSERT INTO person (id, private) VALUES ('I0900', 1)")
        tree.execute(
            "INSERT INTO name (person, given, surname)"
            " VALUES ('I0900', 'Catherine', 'Orzelska')"
        )
        for at, text in enumerate(TEXTS):
            tree.execute("INSERT INTO note (id, text) VALUES (?, ?)", (f"N9{at}", text))
            tree.execute(
                "INSERT INTO note_link (note, person) VALUES (?, ?)",
                (f"N9{at}", GRANDFATHER),
            )

    TEXTS = (
        "Jean ne savait pas signer, l’an 1841",
        "Joana Costa, Anatole Costantini",
        "https://demo.invalid/ark:/61561/vta5?vue=12%20bis&acte=n%C2%B07",
        "La costa, à l’an a",
        "https://demo.invalid/ark:/12148/bpt6k2345x",
        "?a=1&url=x&u=2, 100 %u, \\ud800, %ud800",
        "a b c d e f : liste des témoins",
        # Translated, or with another ending: it only counts to prove a parent.
        "Katarzyna Orzelska, Caterina Orzelska",
        "Catherine Orzelskiej",
    )
    write(data, act)
    notes = {one["numero"]: one["texte"] for one in ask("lire", GRANDFATHER)["notes"]}
    assert [notes[f"N9{at}"] for at in range(len(TEXTS))] == [*TEXTS]


def test_cli_errors_on_search_commands_are_json(capsys, monkeypatch):
    for args in (["lot"], ["lot", "x.json", "--inconnu"], ["lire"]):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code == 2
        assert json.loads(capsys.readouterr().out)["erreur"]

    def crash(*_):
        raise ValueError("secret_interne")

    monkeypatch.setattr(reading, "read", crash)
    assert main(["lire", "I0032"]) == 1
    answer = json.loads(capsys.readouterr().out)
    assert "ValueError" in answer["erreur"] and "secret_interne" not in answer["erreur"]


def test_the_places_without_coordinates_say_what_helps_to_find_them(
    ask, data, monkeypatch
):
    names = ["Kilfarrowen, County Clare, Munster, Irlande"]
    names += ["Monte Alvorinhal, Alentejo, Portugal"]
    names += ["Pontvermeil, Creuse, Limousin, France"]
    said = ask("lieux")
    assert [one["nom"] for one in said["lieux"]] == names and said["trouves"] == 3
    mill = said["lieux"][2]
    assert mill == {"numero": mill["numero"], "nom": names[2]} | {
        "region": "Limousin",
        "pays": "France",
        "type": "Village",
    }

    def act(tree):
        tree.execute(
            "UPDATE place SET type = 'Unknown', approximate = 1 WHERE id = ?",
            (mill["numero"],),
        )

    write(data, act)
    del mill["type"]
    assert ask("lieux")["lieux"][2] == mill | {"approximatif": True}
    monkeypatch.setattr(reading, "LINES", 2)
    said = ask("lieux")
    assert [one["nom"] for one in said["lieux"]] == names[:2] and said["trouves"] == 3


def test_a_long_label_does_not_name_somebody_by_its_region(ask, data, concealed):
    before = ask("lieux")["trouves"]

    def act(tree):
        ((given, surname),) = tree.execute(
            "SELECT given, surname FROM name WHERE person = 'I0001'"
        )
        region = f"{given} {surname}"
        tree.execute(
            "UPDATE place SET label = ?, region = ? WHERE id = ?",
            (f"{'a' * 1200}, {region}, Irlande", region, unplaced),
        )

    unplaced = ask("lieux")["lieux"][0]["numero"]
    write(data, act)
    assert ask("lieux")["trouves"] == before - 1


def test_the_journal_says_what_stopped_the_browser(ask, data, concealed):
    page = "https://archives.demo.invalid/registre?vue=3"
    with closing(open_application(data)) as base, base:
        add_waiting(base, "recherche 1", "acte", "4 E 7", "I0032", page, "refus")
        add_waiting(base, "recherche 1", "acte", "4 E 8", "I0032", page)
        add_waiting(base, "recherche 1", "acte", "Voir I0001", "I0032", page, "refus")
    masked, plain, refused = ask("journal")["attentes"]
    assert refused["empeche"] == "refus"
    assert masked["quoi"] == reading.MASKED
    assert "empeche" not in plain and "empeche" not in masked
