"""Keeps the real family out of the repository. Run by scripts/check_private.sh.

It refuses the genealogy files, databases, pictures and PDFs, whatever it cannot read
as text outside of PLACES, and any text that holds a name of the real tree:
- a surname, each part of a composed one, a place, the file name of a document;
- of a place, neither its country nor its French region or département;
- of a long one with hyphens, its first word too when it is not a common one;
- as whole words, whatever the case and the accents, and also as a URL or a web page
  writes them, without their apostrophes, or with "St" for "Saint".

A name with no word of 4 letters or more that is out of common_words.txt would
raise alarms everywhere. Such a surname is only looked for beside a given name, and
such a place beside the next part of its label. The names in ALLOWED are not looked
for: that file is with the data, since it would tell them.

Whoever left the tree still counts: what its log says that it held, the trees that
going back to a copy put aside, and the full names in what the searches noted. So do
the files that were taken from the folder of the old searches, cited or not.

The tree of the default folder always counts, even when GENEACINE_DATA is a trial.

What it prints can end up in a log: never a name, only its first letter.
"""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import zlib
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from .places import COUNTRIES, FORMER_STATES, FRENCH_REGIONS, OTHER_NAMES
from .spelling import decode, fold, readings

# As documents.py and taking_over.py call them: this runs before each commit, light.
ORIGINALS, NOTES = "originaux", "notes"
DEFAULT_DATA = "~/.local/share/geneacine"
ALLOWED = "noms_permis.txt"
SHORTEST = 4
COMMON = Path(__file__).with_name("common_words.txt")
# Full of names of packages, and written by their tools.
LOCK_FILES = {"package-lock.json", "uv.lock"}
UNPACKED = 64 * 1024 * 1024
GEDCOM = "0 HEAD"
BINARY = "fichier binaire, ou texte qui n'est pas en UTF-8"

DEPARTEMENTS = """
Ain|Aisne|Allier|Alpes-de-Haute-Provence|Alpes-Maritimes|Ardèche|Ardennes|Ariège|Aube
Aude|Aveyron|Bas-Rhin|Basses-Alpes|Basses-Pyrénées|Bouches-du-Rhône|Calvados|Cantal
Charente|Charente-Inférieure|Charente-Maritime|Cher|Corrèze|Corse-du-Sud|Côte-d'Or
Côtes-d'Armor|Côtes-du-Nord|Creuse|Deux-Sèvres|Dordogne|Doubs|Drôme|Essonne|Eure
Eure-et-Loir|Finistère|Gard|Gers|Gironde|Haut-Rhin|Haute-Corse|Haute-Garonne
Haute-Loire|Haute-Marne|Haute-Saône|Haute-Savoie|Haute-Vienne|Hautes-Alpes
Hautes-Pyrénées|Hauts-de-Seine|Hérault|Ille-et-Vilaine|Indre|Indre-et-Loire|Isère|Jura
Landes|Loir-et-Cher|Loire|Loire-Atlantique|Loire-Inférieure|Loiret|Lot|Lot-et-Garonne
Lozère|Maine-et-Loire|Manche|Marne|Mayenne|Meurthe|Meurthe-et-Moselle|Meuse|Morbihan
Moselle|Nièvre|Nord|Oise|Orne|Pas-de-Calais|Puy-de-Dôme|Pyrénées-Atlantiques
Pyrénées-Orientales|Rhône|Saône-et-Loire|Sarthe|Savoie|Seine|Seine-et-Marne
Seine-et-Oise|Seine-Inférieure|Seine-Maritime|Seine-Saint-Denis|Somme|Tarn
Tarn-et-Garonne|Territoire de Belfort|Val-d'Oise|Val-de-Marne|Var|Vaucluse|Vendée
Vienne|Vosges|Yonne|Yvelines
"""

EXTENSIONS = {
    "arbre généalogique": "gramps gpkg ged gedcom",
    "base de données": "sqlite sqlite3 db",
    "image": "jpg jpeg png gif webp tif tiff bmp heic heif avif jp2",
    "PDF": "pdf",
}
IMAGES = set(EXTENSIONS["image"].split())
# The only files here that are not plain text: the invented family, the pictures of the
# sheets, and the icons to install the application. The fonts of the interface come
# from its packages. The sheets left git on 2026-12-30: their pictures are only in the
# commits before, which --history reads.
PLACES = {
    "demo/": {"gramps", "pdf"} | IMAGES,
    "roadmap/": IMAGES,
    "frontend/public/icone-192.png": {"png"},
    "frontend/public/icone-512.png": {"png"},
}
STARTS = {
    b"\xff\xd8\xff": "image",
    b"\x89PNG": "image",
    b"GIF8": "image",
    b"II*\0": "image",
    b"MM\0*": "image",
    b"%PDF-": "PDF",
    b"SQLite format 3\0": "base de données",
    # Also a text document or a spreadsheet: its text cannot be read here.
    b"PK\x03\x04": "archive compressée",
}

# A photo or a scan pasted in a page. An icon is shorter.
PASTED = re.compile(
    rb"data:(image/(?!svg)|application/pdf)[^,\s]{0,100};base64,[A-Za-z0-9+/=\s]{4000}"
)

# The same line for a hook of ours and to add to somebody else's. An older branch
# does not have the script.
CALL = (
    'check="$(git rev-parse --show-toplevel)/scripts/check_private.sh";'
    ' [ ! -x "$check" ] || "$check"{arguments} || exit 1'
)
HOOKS = {
    "pre-commit": "",
    "pre-push": ' --push "$1"',
    "commit-msg": ' --message "$1"',
}

Words = tuple[str, ...]


class Found(NamedTuple):
    where: str
    line: int | None
    kind: str
    name: Words = ()  # never printed whole


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_private.sh",
        description="Refuse ce qui vient du vrai arbre dans ce qui va être enregistré.",
    )
    what = parser.add_mutually_exclusive_group()
    what.add_argument(
        "--history", action="store_true", help="tout l'historique, messages compris"
    )
    what.add_argument(
        "--push",
        metavar="DÉPÔT",
        help="la même chose sur ce qui va y être envoyé, que git donne en entrée",
    )
    what.add_argument("--message", type=Path, help="le fichier d'un message de commit")
    what.add_argument(
        "--install", action="store_true", help="lancer ce contrôle à chaque commit"
    )
    options = parser.parse_args(arguments)
    try:
        if options.install:
            return _install()
        names = _names_to_check()
        if options.message:
            text = decode(options.message.read_bytes())
            found = _in_text(names, "message du commit", text)
        elif options.history:
            tags = _git("for-each-ref", "--format=%(objectname)", "refs/tags")
            found = _once_each(_in_history(names, tags.decode().split(), "--all"))
        elif options.push:
            found = _once_each(_in_push(names, options.push, sys.stdin.read()))
        else:
            found = _in_files(names, _git("diff", "--cached", *RAW))
        status = _report(list(found))
        if options.history and not status:
            _say("Rien trouvé dans l'historique.")
        return status
    except (OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        # Neither the message of the error, which can hold a path, nor a free pass.
        _say(f"Contrôle des données privées impossible ({type(error).__name__}).")
        _say("Rien n'est accepté sans lui.")
        return 1


def _say(line: str) -> None:
    # A path can hold characters that give orders to a terminal.
    print("".join(c if c.isprintable() else "?" for c in line), file=sys.stderr)


def _report(found: list[Found]) -> int:
    if not found:
        return 0
    _say(f"Refusé, données privées : {len(found)}")
    for where, line, kind, name in found:
        line = f", ligne {line}" if line else ""
        name = f" « {name[0][0].upper()}*** »" if name else ""
        _say(f"  {where}{line} : {kind}{name}")
    _say(f"Fausse alerte sur un nom ? L'écrire, un par ligne, dans {ALLOWED},")
    _say("dans le dossier des données (GENEACINE_DATA), jamais dans ce dépôt.")
    return 1


# The names of the real tree


class Names:
    """What to look for, by first word."""

    def __init__(self, allowed: set[Words] = frozenset()):
        self.allowed = allowed
        self.common = {
            word
            for line in COMMON.read_text().splitlines()
            if not line.startswith("#")
            for word in _words(line)
        }
        self.by_first: defaultdict[str, dict[Words, str]] = defaultdict(dict)
        self.givens: set[Words] = set()

    def add(self, words: Words, kind: str) -> None:
        if words and words not in self.allowed:
            self.by_first[words[0]].setdefault(words, kind)

    def telling(self, words: Words) -> bool:
        return any(len(w) >= SHORTEST and w not in self.common for w in words)

    def add_person(self, given: str, call: str, prefix: str, surname: str) -> None:
        family, article = _words(surname), prefix.rstrip()
        # "d'" and "Orvain" also make "Dorvain".
        joined = article + surname if article.endswith(tuple(APOSTROPHES)) else surname
        families = {family, _words(joined.translate(NO_APOSTROPHES))}
        for name in families | {(word,) for words in families for word in words}:
            if self.telling(name):
                self.add(name, "nom de famille")
        given = _words(given)
        self.givens |= {(word,) for word in given if len(word) > 2}
        firsts = {given, _words(call)}
        firsts |= {(w,) for w in given if len(w) > 2 and w not in self.common}
        for first in filter(None, firsts):
            for last in families | {_words(prefix) + family}:
                # "A. Page" would be found in any English text.
                if last and sum(len(word) > 2 for word in first + last) > 1:
                    self.add(first + last, "nom complet")
                    self.add(last + first, "nom complet")

    def add_told(self, text: str) -> None:
        """Those of a sentence, where only a capital says what is a name: a surname
        alone is only sure beside a first name that the tree knows."""
        for run in _capitals(text):
            # "Mariage de Zofia Orzelska"
            while run and (run[0] in PARTICLES or not self.telling(_words(run[0]))):
                if _words(run[0]) in self.givens:
                    break
                run.pop(0)
            known = [i for i, word in enumerate(run) if _words(word) in self.givens]
            given = " ".join(run[i] for i in known)
            if known and run[known[-1] + 1 :]:
                self.add_person(given, "", "", " ".join(run[known[-1] + 1 :]))
            elif known and known[0] and run[known[0] - 1].isupper():
                self.add_person(given, "", "", run[known[0] - 1])
            elif len(run) > 1 and not PUBLIC_WORDS.issuperset(_words(" ".join(run))):
                self.add(_words(" ".join(run)), "nom cité par une recherche")

    def add_place(self, label: str) -> None:
        for first in LONG_NAME.findall(label):
            first = _words(first)
            if self.telling(first) and not PUBLIC_WORDS.issuperset(first):
                self.add(first, "lieu")
        for spelling in {label, label.translate(NO_APOSTROPHES)}:
            self._add_place(spelling)

    def _add_place(self, label: str) -> None:
        parts = [_words(part) for part in re.split(r"[,;:/()\[\]\d]+|\s[-–]\s", label)]
        parts = [part for part in parts if part]
        for i, part in enumerate(parts):
            if part in PUBLIC_PLACES:
                continue
            if self.telling(part):
                self.add(part, "lieu")
            elif i + 1 < len(parts):
                self.add(part + parts[i + 1], "lieu")

    def add_document(self, path: str) -> None:
        name = _words(re.split(r"[/\\]", path)[-1])
        if self.telling(name):
            self.add(name, "nom de document")

    def find(self, text: str) -> Iterator[tuple[int, int, str, Words]]:
        """Where each name starts and ends in a folded text, its kind and itself."""
        words = list(WORD.finditer(text))
        plain = [SAINTS.get(word.group(), word.group()) for word in words]
        for i, word in enumerate(plain):
            for name, kind in self.by_first.get(word, {}).items():
                if tuple(plain[i : i + len(name)]) == name:
                    end = words[i + len(name) - 1].end()
                    yield words[i].start(), end, kind, name


# Letters apart from digits, so that "dupont1887.jpg" holds "dupont".
WORD = re.compile(r"[^\W\d_]+|\d+")
APOSTROPHES = "'’‘ʼ`´"
NO_APOSTROPHES = str.maketrans("", "", APOSTROPHES)
PARTICLES = {*"de du des la le von van der da do dos das di af av y e".split()}
SAINTS = {"st": "saint", "ste": "sainte"}
# "Valbrume-sur-Orvain" is often called "Valbrume".
LONG_NAME = re.compile(r"([^\W\d_]+)(?:[-\u2010\u2011][^\s,;()\u2010\u2011-]+){2,}")


def _capitals(text: str) -> Iterator[list[str]]:
    """The words with a capital that follow each other, "de" and the like included."""
    for part in re.split(r"[^\w\s'’-]+|\d+", text):
        run = []
        for word in (*part.split(), ""):
            if word[:1].islower() and word[1:2] in {*APOSTROPHES}:
                word = word[2:]  # "d'Orvain"
            if word[:1].isupper() or run and word in PARTICLES:
                run.append(word)
                continue
            while run and run[-1] in PARTICLES:
                run.pop()
            if len(run) > 1:
                yield run
            run = []


def _words(text: str) -> Words:
    return tuple(SAINTS.get(word, word) for word in WORD.findall(fold(text)))


PUBLIC_PLACES = {
    _words(name)
    for names in (COUNTRIES, FRENCH_REGIONS, DEPARTEMENTS)
    for name in re.split(r"[|\n]", names)
} | {_words(name) for name in (*OTHER_NAMES, *sum(FORMER_STATES, ()))}
PUBLIC_WORDS = {word for name in PUBLIC_PLACES for word in name}


def _names_to_check() -> Names:
    # A trial with another folder must not let the real names go by.
    folders = {
        Path(folder).expanduser().resolve()
        for folder in (DEFAULT_DATA, os.environ.get("GENEACINE_DATA") or DEFAULT_DATA)
    }
    files = [folder / "arbre.sqlite" for folder in sorted(folders)]
    files = [file for file in files if file.is_file()]
    if not files:
        _say("Noms du vrai arbre non vérifiés : pas de base dans le dossier des")
        _say("données, ni dans GENEACINE_DATA.")
        return Names()
    lists = [file.with_name(ALLOWED) for file in files]
    lines = [
        line
        for allowed in lists
        if allowed.is_file()
        for line in allowed.read_text().splitlines()
    ]
    names = Names({_words(line) for line in lines if not line.startswith("#")})
    for file in files:
        _read_names(file, names)
        for copy in _left(file):
            _read_names(copy, names)
    for file in files:
        # Once all the first names are known.
        _read_told(file.with_name("application.sqlite"), names)
        _read_taken(file.parent, names)
    if not names.by_first:
        _say("Noms du vrai arbre non vérifiés : la base n'en contient aucun.")
    return names


def _open(file: Path) -> sqlite3.Connection:
    # Not open_tree: this only reads, and must not create nor change anything.
    return sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)


def _read_names(file: Path, names: Names) -> None:
    def ever(table: str, *columns: str) -> Iterator[tuple]:
        """What the tree says, and what its log says that it said."""
        queries = [f"SELECT {', '.join(columns)} FROM {table}"]  # noqa: S608
        for side in ("before", "after"):
            said = ", ".join(f"json_extract({side}, '$.{one}')" for one in columns)
            queries.append(
                f"SELECT {said} FROM change"  # noqa: S608
                f" WHERE record = '{table}' AND {side} IS NOT NULL"
            )
        for row in tree.execute(" UNION ".join(queries)):
            yield tuple(one or "" for one in row)

    with closing(_open(file)) as tree:
        for row in ever("name", "given", "call", "prefix", "surname"):
            names.add_person(*row)
        for (label,) in (*ever("place", "label"), *ever("place_name", "value")):
            names.add_place(label)
        for (path,) in ever("media", "path"):
            names.add_document(path)


def _left(file: Path) -> Iterator[Path]:
    """The copies that say what the log of the tree does not: it went back since."""
    query = "SELECT id, made_at, who FROM batch ORDER BY id DESC"
    with closing(_open(file)) as tree:
        known = {*tree.execute(query)}
    for copy in sorted(file.parent.glob("copies/arbre-*.sqlite"), reverse=True):
        try:
            with closing(_open(copy)) as tree:
                # The whole log of the others is the beginning of one already read.
                if tree.execute(query).fetchone() in known | {None}:
                    continue
                known |= {*tree.execute(query)}
        except sqlite3.DatabaseError:
            _say("Une copie de l'arbre est abîmée : ses noms ne sont pas vérifiés.")
            continue
        yield copy


def _read_told(file: Path, names: Names) -> None:
    if not file.is_file():
        return
    with closing(_open(file)) as base:
        there = {
            *base.execute(
                "SELECT made.name, one.name FROM sqlite_schema AS made,"
                " pragma_table_info(made.name) AS one"
            )
        }
        for table, column in (
            ("searched", "place"),
            ("searched", "sought"),
            ("waiting", "said"),
            ("waiting", "answer"),
            ("research", "question"),
            ("research", "report"),
            ("research", "before"),
            ("instructions", "said"),
            ("caption", "title"),
            ("clipping", "title"),
        ):
            # One made by an older version does not have them.
            if (table, column) in there:
                query = f"SELECT DISTINCT {column} FROM {table}"  # noqa: S608
                for (text,) in base.execute(f"{query} WHERE {column} <> ''"):
                    names.add_told(text)
        # Of what was read on a document, only what it and each act are called. The rest
        # is whole sentences, where "Notre Seigneur" would pass for somebody.
        if ("reading", "said") in there:
            for (title,) in base.execute(
                "SELECT DISTINCT json_extract(value, '$.title')"
                " FROM reading, json_each(said, '$.acts') WHERE said IS NOT NULL"
                " UNION SELECT said ->> 'title' FROM reading"
                " WHERE said ->> 'title' <> ''"
                # And of whom a fact was noted.
                " UNION SELECT value ->> 'who' FROM reading, json_each(said, '$.facts')"
                " WHERE value ->> 'who' <> ''"
                " UNION SELECT value ->> 'who' FROM reading,"
                " json_each(said, '$.withheld') WHERE value ->> 'who' <> ''"
            ):
                names.add_told(title)
        # Those on the path to somebody known are never in the tree.
        if ("kinship", "said") in there:
            for (name,) in base.execute(
                "SELECT value ->> 'name' FROM kinship, json_each(said, '$.steps')"
                " UNION SELECT said ->> '$.known.name' FROM kinship"
            ):
                names.add_told(name or "")
        # What a search found is only there as long as the tree does not have it.
        if ("research", "proposal") in there:
            for (text,) in base.execute(
                "SELECT proposal FROM research WHERE proposal IS NOT NULL"
            ):
                _read_found(text, names)


def _read_found(proposal: str, names: Names) -> None:
    """The people and the places of a proposal, where each name has its own field."""
    try:
        said = json.loads(proposal)
        lot, kin = said["lot"], (said.get("parente") or {}).get("lot") or {}
        people = [*(lot.get("personnes") or {}).values(), *(lot.get("noms") or ())]
        people += (kin.get("personnes") or {}).values()
        for one in people:
            given, prefix, surname = (
                one.get(part) or "" for part in ("prenoms", "particule", "nom")
            )
            names.add_person(given, "", prefix, surname)
        for one in (lot.get("lieux") or {}).values():
            names.add_place(one.get("nom") or "")
    except (AttributeError, KeyError, TypeError, ValueError):
        # Without the error: it can quote the text.
        _say("Une recherche est abîmée : ses noms ne sont pas vérifiés.")


def _read_taken(data: Path, names: Names) -> None:
    for folder in (ORIGINALS, NOTES):
        for file in (data / folder).rglob("*"):
            # The same method names the same sheets in many projects.
            if file.relative_to(data / folder).parts[0] == "roadmap":
                continue
            # The tree cites none of these: "carte.png" or "README.md" says nothing.
            if len(_words(file.stem)) > 1 and file.is_file():
                names.add_document(file.name)


# What goes in the repository

RAW = "--raw -z --no-abbrev --no-renames --diff-filter=d".split()


def _git(*arguments: str, given: bytes | None = None) -> bytes:
    return subprocess.run(  # noqa: S603
        ["git", *arguments],  # noqa: S607
        input=given,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout


def _in_push(names: Names, remote: str, given: str) -> Iterator[Found]:
    """`given` is what git says to a pre-push hook: a line for each branch or tag."""
    sent, there = [], []
    for line in given.splitlines():
        *_, ours, name, theirs = line.split(" ")
        if set(ours) == {"0"}:
            continue  # removed over there
        sent.append(ours)
        if set(theirs) != {"0"}:
            there.append(theirs)
        yield from _in_text(names, "nom de la branche ou de l'étiquette", name)
    if sent:
        # What the other side has may not be known here.
        yield from _in_history(
            *(names, sent, "--ignore-missing", *sent),
            *("--not", *there, f"--remotes={remote}"),
        )


def _in_history(names: Names, tags: list[str], *commits: str) -> Iterator[Found]:
    """What these commits, given as git does, and these tags hold and say."""
    listed = _git("rev-list", *commits)
    yield from _in_files(
        names, _git("diff-tree", "--stdin", "-r", "-m", "--root", *RAW, given=listed)
    )
    messages = _git("log", *commits, "--format=%H%x00%B%x00").split(b"\0")
    for commit, message in zip(messages[::2], messages[1::2], strict=False):
        where = f"message du commit {commit.decode().strip()[:9]}"
        yield from _in_text(names, where, decode(message))
    for tag in tags:
        # The others only name a commit.
        if _git("cat-file", "-t", tag).strip() == b"tag":
            message = decode(_git("cat-file", "tag", tag))
            yield from _in_text(names, f"étiquette {tag[:9]}", message)


def _once_each(found: Iterator[Found]) -> Iterator[Found]:
    """A name stays in a file from one version to the next: the last one is enough."""
    seen = set()
    for one in found:
        key = one._replace(line=None)
        if key not in seen:
            seen.add(key)
            yield one


def _in_files(names: Names, changes: bytes) -> Iterator[Found]:
    """`changes` is what git gives with RAW: a description, then a path."""
    fields = iter(changes.split(b"\0"))
    files = {}
    for field in fields:
        # The rest is the commit that the next files are from.
        if field.startswith(b":"):
            _, mode, _, blob, _ = field.split()
            # A submodule has no content here.
            path = next(fields).decode(errors="replace")
            if mode != b"160000":
                files[blob, path] = None
    with subprocess.Popen(
        ["git", "cat-file", "--batch"],  # noqa: S607
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as git:
        for blob, path in files:
            git.stdin.write(blob + b"\n")
            git.stdin.flush()
            size = int(git.stdout.readline().split()[2])
            content = git.stdout.read(size + 1)[:-1]
            yield from _in_file(names, path, content)


def _in_file(names: Names, path: str, content: bytes) -> Iterator[Found]:
    where = path
    for folded in map(fold, readings(path)):
        matches = list(names.find(folded))
        if matches:
            where = _mask(folded, matches)
            for _, _, what, name in matches:
                yield Found(where, None, f"nom du fichier, {what}", name)
            break

    packed = content.startswith(b"\x1f\x8b")
    if packed:
        content = _unpack(content)
    by_name, by_content = _kind_of_name(path), _kind_of_content(content)
    text = _text(content)
    if by_name or by_content or packed or text is None:
        if not _in_its_place(path, by_name, by_content, text):
            kind = by_name or by_content or ("archive compressée" if packed else BINARY)
            yield Found(where, None, kind)
            return
    if text is None and b"\0" not in content:
        text = decode(content)  # the title of a PDF
    # Elsewhere in a picture, chance would write short names.
    if text is not None and path.rsplit("/", 1)[-1] not in LOCK_FILES:
        yield from _in_text(names, where, text)


def _in_its_place(path: str, by_name, by_content, text: str | None) -> bool:
    if not any(
        (path == place or place.endswith("/") and path.startswith(place))
        and _extension(path) in kinds
        for place, kinds in PLACES.items()
    ):
        return False
    if by_content is None:
        return text is not None  # read like any other text
    return by_content == by_name and not (text or "").lstrip().startswith(GEDCOM)


def _in_text(names: Names, where: str, text: str) -> Iterator[Found]:
    yield from dict.fromkeys(
        Found(where, folded.count("\n", 0, start) + 1, kind, name)
        for folded in map(fold, readings(text))
        for start, _, kind, name in names.find(folded)
    )


def _mask(path: str, matches: list[tuple[int, int, str, Words]]) -> str:
    hidden = {i for start, end, *_ in matches for i in range(start, end)}
    return "".join(
        letter if i not in hidden else "" if i - 1 in hidden else f"{letter}***"
        for i, letter in enumerate(path)
    )


def _extension(path: str) -> str:
    name, dot, extension = path.rsplit("/", 1)[-1].lower().rpartition(".")
    # arbre.sqlite-wal goes with arbre.sqlite.
    return extension.split("-")[0] if dot else ""


def _kind_of_name(path: str) -> str | None:
    """What it is, when that has no place in the repository."""
    extension = _extension(path)
    return next((k for k, e in EXTENSIONS.items() if extension in e.split()), None)


def _kind_of_content(content: bytes) -> str | None:
    """The same, whatever its name says."""
    for start, kind in STARTS.items():
        if content.startswith(start):
            return kind
    if content[8:12] == b"WEBP" or content[4:8] == b"ftyp":
        return "image"
    if pasted := PASTED.search(content):
        return "image" if pasted[1].startswith(b"image") else "PDF"
    text = decode(content[:2000]).lstrip()
    if text.startswith(GEDCOM) or (
        text.startswith("<") and "http://gramps-project.org/xml/" in text
    ):
        return "arbre généalogique"
    return None


def _unpack(content: bytes) -> bytes:
    unpacker = zlib.decompressobj(wbits=31)
    try:
        found = unpacker.decompress(content, UNPACKED)
    except zlib.error:
        return content
    # Too large to be read whole, or followed by something else that nobody would see:
    # it stays packed, and is refused.
    whole = unpacker.eof and not unpacker.unused_data
    return found if whole else content


def _text(content: bytes) -> str | None:
    """The text of a file, None when it cannot be read for sure."""
    marked = content.startswith((b"\xff\xfe", b"\xfe\xff"))
    try:
        text = content.decode("utf-16" if marked else "utf-8-sig")
    except UnicodeDecodeError:
        return None
    # Something else than text, or UTF-16 without its mark.
    return None if "\0" in text else text


# The hooks


def _install() -> int:
    folder = Path(_git("rev-parse", "--git-path", "hooks").decode().strip())
    folder.mkdir(parents=True, exist_ok=True)
    status = 0
    for name, arguments in HOOKS.items():
        hook, call = folder / name, CALL.format(arguments=arguments)
        if not hook.exists():
            hook.write_text(
                "#!/usr/bin/env bash\n"
                f"# Written by scripts/check_private.sh --install\n{call}\n"
            )
            hook.chmod(0o755)
            _say(f"{name} : installé.")
        elif "check_private.sh" in hook.read_text():
            _say(f"{name} : déjà en place.")
        else:
            _say(f"{name} : un autre programme s'en sert déjà, il n'a pas été touché.")
            if name == "pre-push":
                _say("Attention, la ligne lit l'entrée du hook : s'il la lit aussi,")
                _say("la lui repasser.")
            _say("Pour lancer les deux, ajouter après sa première ligne (#!...) :")
            _say(f"  {call}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
