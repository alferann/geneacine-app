"""Add to the invented family what two searches found, for the sheet of what is new, a
queue of others, and the page of a register as a model would have read it.

Nobody searched nor read anything: the records do not exist, no more than the family.

    uv run --project backend python demo/add_research.py FOLDER
"""

import json
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import register
from build_family import MEDIA, PICTURES

from geneacine import deciphering, noting
from geneacine.application import open_application
from geneacine.dates import bounds
from geneacine.news import add_searched, add_waiting, search_name
from geneacine.research import add, ask_user
from geneacine.tree import batch, new_id, open_to_read, open_tree

# As build_family.py numbers them.
DONATIEN, MELANIE, FERGUS, TOME = "I0032", "I0035", "I0036", "I0041"
RAGNHILD, CELESTIN, CENSUS_OF = "I0024", "I0048", "I0009"
SAINTE_ORLINE, VALBRUME, BALLYMORRIN = "P0001", "P0005", "P0006"
REGISTER, CONTRACT, CENSUS = "O0003", "O0009", "O0011"


class Search:
    """One batch of a search, as the command of the searches will write it."""

    def __init__(self, tree):
        self.tree = tree

    def add(self, table, letter=None, **said):
        if letter:
            said = {"id": new_id(self.tree, table, letter)} | said
        names, marks = ", ".join(said), ", ".join("?" * len(said))
        # The tables and the columns are the ones written below.
        row = self.tree.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})",  # noqa: S608
            tuple(said.values()),
        )
        return said["id"] if letter else row.lastrowid

    def person(self, sex, given, surname):
        key = self.add("person", "I", sex=sex)
        self.add("name", person=key, given=given, surname=surname)
        return key

    def event(self, kind, start, proof, cited, about="exact", place=None, **owner):
        date = {"kind": about, "start": start}
        first, last = bounds(date)
        said = {"date": json.dumps(date), "date_min": first, "date_max": last}
        key = self.add("event", "E", type=kind, proof=proof, place=place, **said)
        role = "Family" if "family" in owner else "Primary"
        self.add("participant", event=key, role=role, **owner)
        self.add("citation_link", citation=cited, event=key)
        return key

    def cite(self, source, page, image=None):
        key = self.add("citation", "C", source=source, page=page, confidence=3)
        if image:
            self.add("media_link", media=image, citation=key)
        return key

    def link(self, child, cited, father=None, mother=None, proof="prouve"):
        family = self.add("family", "F", father=father, mother=mother, type="Married")
        proofs = {
            f"{role}_proof": proof
            for role, parent in (("father", father), ("mother", mother))
            if parent
        }
        link = self.add("child", family=family, person=child, **proofs)
        self.add("citation_link", citation=cited, child=link)
        return family


def first_search(tree):
    """The parents of somebody, a better date, and a link that is now proved."""
    search = Search(tree)
    weddings = search.add("source", "S", title="Mariages de Sainte-Orline")
    act = search.cite(weddings, "1838, acte n° 7", CONTRACT)
    firmin = search.person("M", "Firmin", "Tisserel")
    eulalie = search.person("F", "Eulalie", "Brisevent")
    search.event("Birth", "1812", "probable", act, "about", person=firmin)
    search.event("Birth", "1815-02-11", "prouve", act, person=eulalie)
    couple = search.link(DONATIEN, act, firmin, eulalie)
    search.event(
        "Marriage", "1838-06-19", "prouve", act, place=SAINTE_ORLINE, family=couple
    )

    births = search.add("source", "S", title="Naissances de Valbrume")
    act = search.cite(births, "1853, acte n° 31", REGISTER)
    (birth,) = tree.execute(
        "SELECT event FROM participant JOIN event ON event.id = event"
        " WHERE person = ? AND type = 'Birth'",
        (MELANIE,),
    ).fetchone()
    day = {"kind": "exact", "start": "1853-05-03"}
    tree.execute(
        "UPDATE event SET date = ?, date_min = ?, date_max = ?, proof = 'prouve'"
        " WHERE id = ?",
        (json.dumps(day), *bounds(day), birth),
    )
    search.add("citation_link", citation=act, event=birth)

    parish = search.add("source", "S", title="Registre paroissial de Eldrevåg")
    act = search.cite(parish, "Baptêmes 1867, page 14")
    (link,) = tree.execute(
        "SELECT id FROM child WHERE person = ?", (RAGNHILD,)
    ).fetchone()
    tree.execute("UPDATE child SET mother_proof = 'prouve' WHERE id = ?", (link,))
    search.add("citation_link", citation=act, child=link)


def second_search(tree):
    """It goes on from what the first one found, then looks elsewhere."""
    search = Search(tree)
    (firmin,) = tree.execute(
        "SELECT father FROM child JOIN family ON family.id = family"
        " WHERE child.person = ?",
        (DONATIEN,),
    ).fetchone()
    lists = search.add("source", "S", title="Listes de tirage au sort, Corrèze")
    act = search.cite(lists, "Classe 1832, n° 118", REGISTER)
    anselme = search.person("M", "Anselme", "Tisserel")
    search.event("Birth", "1781", "probable", act, "about", person=anselme)
    search.link(firmin, act, father=anselme, proof="probable")

    census = search.add("source", "S", title="Recensement d’Irlande, 1901")
    act = search.cite(census, "Ballymorrin, maison 12", CENSUS)
    search.event(
        "Census", "1901-03-31", "prouve", act, place=BALLYMORRIN, person=FERGUS
    )

    act = search.cite("S0005", "Naissances 1812, vue 40", REGISTER)
    sister = search.person("F", "Zélie", "Aubépinel")
    search.event("Birth", "1812-09-02", "prouve", act, place=VALBRUME, person=sister)
    (home,) = tree.execute(
        "SELECT family FROM child WHERE person = ?", (CELESTIN,)
    ).fetchone()
    link = search.add("child", family=home, person=sister, mother_proof="prouve")
    search.add("citation_link", citation=act, child=link)

    search.add("media_link", media=CENSUS, person=CENSUS_OF, position=9)

    # Of the right name and the right age: nothing else links him to Tomé.
    act = search.cite("S0008", "Baptêmes 1826, vue 3")
    namesake = search.person("M", "Martim", "Serrabranca")
    search.event("Birth", "1826", "candidat", act, "about", person=namesake)
    search.link(TOME, act, father=namesake, proof="candidat")


def add_research(data: Path, now: datetime | None = None) -> None:
    """Only once: what the user cancelled since does not come back."""
    now = now or datetime.now(UTC)
    first = (now - timedelta(days=9)).replace(hour=1, minute=40)
    second = (now - timedelta(days=1)).replace(hour=2, minute=10)
    with (
        closing(open_tree(data)) as tree,
        closing(open_application(data)) as base,
    ):
        if tree.execute("SELECT 1 FROM batch WHERE who LIKE 'recherche %'").fetchone():
            return
        # As if the tree was imported three weeks ago.
        _date(tree, "batch", now - timedelta(days=21))
        for at, write in ((first, first_search), (second, second_search)):
            with batch(tree, search_name(at), "démonstration") as number:
                write(tree)
            _date(tree, "batch", at, number)
        base.execute("BEGIN")
        look = search_name(second)
        for place, sought, person in (
            ("Registres de Pontvermeil", "Décès de 1880 à 1890", CELESTIN),
            ("Registres de Vila Pedralmar", "Baptême vers 1852", TOME),
            ("Tables de Sainte-Orline", "Mariage avant 1812", None),
        ):
            add_searched(base, look, place, sought, person)
        add_searched(
            base, look, "Archives de Vestland", "Baptême de 1843", None, answered=False
        )
        add_waiting(
            base,
            look,
            "acte",
            "Acte de décès de 1886, à télécharger avec votre compte",
            CELESTIN,
            "https://demo.invalid/archives/valbrume/deces-1886",
        )
        for table in ("searched", "waiting"):
            _date(base, table, second)
        base.execute("COMMIT")


def add_queue(data: Path, now: datetime | None = None) -> None:
    """One that ended, one that needs an answer, and two that have yet to start: nothing
    that a search would have left halfway."""
    now = now or datetime.now(UTC)
    first, second = now - timedelta(days=9), now - timedelta(days=1)
    with (
        closing(open_to_read(data)) as tree,
        closing(open_application(data)) as base,
    ):
        if base.execute("SELECT 1 FROM research").fetchone():
            return
        ended = add(tree, base, "Le mariage de Firmin et Eulalie")
        siblings = add(tree, base, "Les frères et sœurs de Donatien", DONATIEN)
        add(tree, base, "Naissance de Firmin Tisserel, vers 1812")
        add(tree, base, "Où est mort Barthélemy Brisevent ?", proposed_by=ended)
        for line, at in ((ended, first), (siblings, second)):
            base.execute(
                "UPDATE research SET session = ?, started_at = ? WHERE id = ?",
                (search_name(at), at.isoformat(timespec="seconds"), line),
            )
        base.execute(
            "UPDATE research SET state = 'finie', ended_at = started_at, report = ?"
            " WHERE id = ?",
            ("2 ancêtres ajoutés, 1 piste non confirmée.", ended),
        )
        ask_user(
            base,
            siblings,
            "Le recensement de 1851 donne à Donatien Tisserel une sœur, Honorine."
            " L’avez-vous déjà entendu nommer ?",
        )


def add_reading(data: Path) -> None:
    """Of the page that one can read."""
    width, height = register.SIZE

    def lines(title: str) -> list[dict]:
        return [
            {
                "text": text,
                "translation": translation,
                "landmark": register.landmark_of(text),
                "place": [
                    round(100 * at / whole, 2)
                    for at, whole in zip(
                        register.box_of(row, where), (width, height) * 2, strict=True
                    )
                ],
                "doubts": [{"read": read, "other": other} for read, other in doubts],
            }
            for row, where, text, translation, *doubts in register.ACTS[title]
        ]

    acts = [{"title": title, "lines": lines(title)} for title in register.ACTS]
    digest = deciphering.read_digest(MEDIA / PICTURES[REGISTER][0])
    with closing(open_application(data)) as base:
        base.row_factory = sqlite3.Row
        if base.execute("SELECT 1 FROM reading").fetchone():
            return
        number = base.execute(
            "INSERT INTO reading (made_at, media, digest, page, x1, y1, x2, y2, state,"
            " automatic, model)"
            " VALUES (?, ?, ?, 1, 0, 0, 100, 100, 'en_cours', 1, 'codex')",
            (datetime.now(UTC).isoformat(timespec="seconds"), REGISTER, digest),
        ).lastrowid
        said = {"language": "français", "acts": acts, "found": "lue", "missing": ""}
        said |= {"title": register.TITLE, "summary": register.SUMMARY}
        facts, _ = noting.place(acts, register.FACTS)
        said |= {"facts": facts, "left": register.LEFT}
        deciphering.keep(base, number, said)


def _date(base, table: str, at: datetime, number: int | None = None) -> None:
    base.execute(
        f"UPDATE {table} SET made_at = ? WHERE ? IN (id, 0)",  # noqa: S608
        (at.isoformat(timespec="seconds"), number or 0),
    )


if __name__ == "__main__":
    add_research(Path(sys.argv[1]))
    add_queue(Path(sys.argv[1]))
    add_reading(Path(sys.argv[1]))
