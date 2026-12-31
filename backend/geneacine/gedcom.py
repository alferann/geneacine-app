"""The tree as a GEDCOM 5.5.1 file, and back, without losing anything.

A column goes to the standard tag when there is one. What the standard cannot say,
or would not give back exactly, goes to a tag of ours, that other programs skip:

  _GEN_<COLUMN>  the column of that name in schema.sql, written when it is not the
                 default: _GEN_PROOF, _GEN_FATHER_PROOF, _GEN_HANDLE, _GEN_EXTRA...
                 Beside a standard tag, it is the exact value and it wins: _GEN_DATE
                 is the JSON of a date that DATE only approaches. On a picture,
                 _GEN_X1 to _GEN_Y2 and _GEN_PORTRAIT frame the owner.
  _GEN_BOUNDS    date_min and date_max, when they do not follow from the date
  _GEN_POSITION  the position of a row, when it is not its rank in the file
  _GEN_ID        the identifier of an event or of a citation, which GEDCOM does not
                 number, and of a record whose identifier cannot be a pointer
  _GEN_EXACT     under any line: its text as JSON, when it holds control characters
  _GEN_EVENT     under a person or a family: the event written elsewhere in which they
                 take part too
  _GEN_PLACE     a record for each place, since PLAC only repeats a name; under PLAC,
                 a pointer to it. Its _GEN_NAME are its other names
  _GEN_TREE      in the header: _GEN_ROOT is the person at the centre
  _GEN_UNUSED    a record for the events and citations attached to nothing

A citation used several times is repeated in full; the first one counts.
The file holds the whole tree, the living and what is private too: it is a copy to keep
with the database, never the one to share.

Read from the file of another program: people, names, families, children, the events
and attributes listed below, places with their coordinates, sources, repositories,
citations, notes and documents, inline or not. The rest is counted, never dropped in
silence. Such a file must be in UTF-8. In it, any RESN but "none" makes the record
private, and a death without "Y", date or place is only a candidate: an empty line may
just come from a blank form.
"""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date as Date
from itertools import count
from pathlib import Path

from . import dates, places
from .dates import bounds
from .gramps import KINDS, MAX_SIZE, NUMBER, BadFile, contents, degrees
from .living import DEATHS
from .records import COLUMNS, OWNED

MAX_LINES = 1_000_000  # each one takes memory; 1,400 people take about 50,000
TOO_LARGE = "l'arbre est trop grand pour tenir dans un fichier GEDCOM"
LONGEST = 200  # characters of text on a line: 255 with the level, pointer and tag

RECORDS = {
    "person": "INDI",
    "family": "FAM",
    "source": "SOUR",
    "repository": "REPO",
    "media": "OBJE",
    "note": "NOTE",
    "place": "_GEN_PLACE",
}
# Column: its standard tag, "" for the value of the line itself, None when a method
# takes care of it. The others are _GEN_<COLUMN>, except pointers to another record.
TAGS = {
    "person": {"sex": "SEX", "private": "RESN", "attributes": None},
    "name": {
        "type": "TYPE",
        "given": "GIVN",
        "prefix": "SPFX",
        "surname": "SURN",
        "suffix": "NSFX",
        "title": "NPFX",
        "nick": "NICK",
    },
    "family": {"private": "RESN", "father": "HUSB", "mother": "WIFE"},
    "place_name": {"value": ""},
    "event": {"private": "RESN", "type": None, "description": None},
    "repository": {"name": "NAME"},
    "source": {
        "title": "TITL",
        "author": "AUTH",
        "publication": "PUBL",
        "abbreviation": "ABBR",
    },
    "source_repository": {"call_number": "CALN", "medium": "CALN.MEDI"},
    "citation": {"page": "PAGE", "confidence": "QUAY"},
    "media": {"path": "FILE", "mime": "FILE.FORM", "title": "FILE.TITL"},
    "note": {"text": ""},
    "tree": {"root": "_GEN_ROOT"},
}
BY_HAND = {"id", "position", "date", "date_min", "date_max"}
DATES = {"event": "DATE", "citation": "DATA.DATE"}
# The rows a record owns: their tag, and what they point at.
LINKS = {
    "name": ("NAME", None),
    "place_name": ("_GEN_NAME", None),
    "child": ("CHIL", "person"),
    "source_repository": ("REPO", "repository"),
    "citation_link": ("SOUR", "citation"),
    "note_link": ("NOTE", "note"),
    "media_link": ("OBJE", "media"),
}
# What the standard calls a value of ours. When two share a word, it means the first.
CODES = {
    "sex": {"F": "F", "M": "M", "U": "U", "X": "U"},
    "private": {1: "confidential"},
    "confidence": {0: "0", 1: "1", 3: "2", 4: "3"},
    "type": {"Birth Name": "birth", "Married Name": "married", "Also Known As": "aka"},
    "mime": {
        "image/jpeg": "jpg",
        "image/png": "png",
        "image/tiff": "tif",
        "image/gif": "gif",
        "image/bmp": "bmp",
        "application/pdf": "pdf",
    },
    "medium": {
        medium: medium.lower()
        for medium in "Audio Book Card Electronic Fiche Film Magazine Manuscript Map"
        " Newspaper Photo Tombstone Video".split()
    },
}
MEANINGS = {
    column: {said: value for value, said in reversed(codes.items())}
    for column, codes in CODES.items()
}
FREE = {"type", "mime", "medium"}  # any other word is allowed too
NAME_PIECES = ("given", "prefix", "surname", "suffix", "title", "nick")
MAIN_ROLES = {"Primary", "Family"}
PEDIGREES = {"Birth": "birth", "Adopted": "adopted", "Foster": "foster"}

EVENTS = {
    "person": {
        "Adopted": "ADOP",
        "Adult Christening": "CHRA",
        "Baptism": "BAPM",
        "Bar Mitzvah": "BARM",
        "Bas Mitzvah": "BASM",
        "Birth": "BIRT",
        "Blessing": "BLES",
        "Burial": "BURI",
        "Census": "CENS",
        "Christening": "CHR",
        "Confirmation": "CONF",
        "Cremation": "CREM",
        "Death": "DEAT",
        "Education": "EDUC",
        "Emigration": "EMIG",
        "First Communion": "FCOM",
        "Graduation": "GRAD",
        "Immigration": "IMMI",
        "Naturalization": "NATU",
        "Nobility Title": "TITL",
        "Number of Marriages": "NMR",
        "Occupation": "OCCU",
        "Ordination": "ORDN",
        "Probate": "PROB",
        "Property": "PROP",
        "Religion": "RELI",
        "Residence": "RESI",
        "Retirement": "RETI",
        "Will": "WILL",
    },
    "family": {
        "Annulment": "ANUL",
        "Census": "CENS",
        "Divorce": "DIV",
        "Divorce Filing": "DIVF",
        "Engagement": "ENGA",
        "Marriage": "MARR",
        "Marriage Banns": "MARB",
        "Marriage Contract": "MARC",
        "Marriage License": "MARL",
        "Marriage Settlement": "MARS",
        "Residence": "RESI",
    },
    None: {},
}
EVENT_TYPES = {
    owner: {tag: kind for kind, tag in tags.items()} for owner, tags in EVENTS.items()
}
# Their description is the value of the line; the others have it in a note.
VALUED = {"EVEN", "EDUC", "NMR", "OCCU", "PROP", "RELI", "TITL"}

_MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
_REPUBLICAN = "VEND BRUM FRIM NIVO PLUV VENT GERM FLOR PRAI MESS THER FRUC COMP"
CALENDARS = {
    "gregorian": ("", _MONTHS),
    "julian": ("@#DJULIAN@ ", _MONTHS),
    "republican": ("@#DFRENCH R@ ", _REPUBLICAN.split()),
}
FORMS = {
    "exact": "{}",
    "about": "ABT {}",
    "before": "BEF {}",
    "after": "AFT {}",
    "from": "FROM {}",
    "to": "TO {}",
    "between": "BET {} AND {}",
    "span": "FROM {} TO {}",
    "estimated": "EST {}",
    "calculated": "CAL {}",
}
DAY = re.compile(
    r"(?:@#D(?P<calendar>[A-Z ]+)@ )?(?:(?:(?P<day>\d{1,2}) )?(?P<month>[A-Z]{3,4}) )?"
    r"(?P<year>\d{1,4})(?:/(?P<dual>\d\d))?",
    re.ASCII,
)
DATE_FORMS = [
    (kind, re.compile(re.escape(form).replace(r"\{\}", "(.+)")))
    # The longest first: "FROM 1850 TO 1860" also looks like "FROM {}".
    for kind, form in sorted(FORMS.items(), key=lambda form: -len(form[1]))
]

NEW_LINE = re.compile(r"\r\n?|\n")
LINE = re.compile(r"\s*(\d{1,2}) +(?:@([^@]+)@ +)?(\w+)(?: (.*))?", re.DOTALL)
POINTER = re.compile(r"@([^@#\s][^@]*)@")
XREF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,19}")
# Another program could take these for the end of a line, or stop there.
UNSAFE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")


class Node:
    """A line and those below it. A path like "FILE.FORM" goes down through them."""

    __slots__ = ("children", "link", "made", "read", "tag", "value", "xref")

    def __init__(self, tag="", value="", link=None, xref=None):
        self.tag, self.value, self.link, self.xref = tag, value, link, xref
        # Most lines have none below them, and there can be a million of them.
        self.children: list[Node] | tuple = ()
        self.read = False
        # How many lines a file being written has: they are counted as they are made.
        self.made: Counter[str] | None = None

    def add(self, path: str, value="", link=None, xref=None) -> "Node":
        *way, tag = path.split(".")
        parent = self
        for step in way:
            parent = parent.child(step) or parent.add(step)
        if not tag:
            parent.value = value
            return parent
        line = Node(tag, value, link, xref)
        line.made = self.made
        if self.made is not None:
            self.made["lines"] += 1
            if self.made["lines"] > MAX_LINES:
                raise BadFile(TOO_LARGE)
        if not parent.children:
            parent.children = []
        parent.children.append(line)
        return line

    def child(self, tag: str) -> "Node | None":
        return next((child for child in self.children if child.tag == tag), None)

    def take(self, path: str) -> "Node | None":
        """The first line at this path that nobody has read yet."""
        *way, tag = path.split(".")
        parent = self
        for step in way:
            parent = parent.child(step)
            if parent is None:
                return None
            parent.read = True
        return next(parent.take_all(tag), None) if tag else parent

    def take_all(self, *tags: str) -> "Iterator[Node]":
        for child in self.children:
            if child.tag in tags and not child.read:
                child.read = True
                yield child

    def walk(self) -> "Iterator[Node]":
        for child in self.children:
            yield child
            yield from child.walk()

    def unread(self) -> Iterator[str]:
        for child in self.children:
            if child.read:
                yield from child.unread()
            else:
                yield child.tag


# Writing


class _File:
    """What is written can be read again. The label of a place or the text of a citation
    is repeated wherever it is used: a trapped tree would fill the memory."""

    def __init__(self):
        self.text = bytearray()
        self.lines = 0

    def append(self, line: str) -> None:
        self.text += line.encode()
        self.text += b"\n"
        self.lines += 1
        if len(self.text) > MAX_SIZE or self.lines > MAX_LINES:
            raise BadFile(TOO_LARGE)

    def check_room(self, value: str) -> None:
        """Before it is cut in lines, which takes many times its size."""
        if (
            len(self.text) + len(value) > MAX_SIZE
            or self.lines + value.count("\n") >= MAX_LINES
        ):
            raise BadFile(TOO_LARGE)


def write(records: dict[str, dict]) -> bytearray:
    """The whole file, in UTF-8. The same tree always gives the same one."""
    lines = _File()
    for node in _Writer(records).nodes():
        _write_node(node, 0, lines)
    return lines.text


def _write_node(node: Node, level: int, lines: _File) -> None:
    head = f"{level} @{node.xref}@ {node.tag}" if node.xref else f"{level} {node.tag}"
    if node.link is not None:
        lines.append(f"{head} @{node.link}@")
    else:
        lines.check_room(node.value)
        text = UNSAFE.sub("", node.value)
        if node.tag != "DATE" or text.startswith("("):
            # In a date, "@#DJULIAN@" is part of the syntax.
            text = text.replace("@", "@@")
        for paragraph in text.split("\n"):
            for piece in _pieces(paragraph):
                lines.append(f"{head} {piece}" if piece else head)
                head = f"{level + 1} CONC"
            head = f"{level + 1} CONT"
        if UNSAFE.search(node.value):
            _write_node(Node("_GEN_EXACT", json.dumps(node.value)), level + 1, lines)
    for child in node.children:
        _write_node(child, level + 1, lines)


def _pieces(text: str) -> Iterator[str]:
    """Never cut beside a space, which many programs drop there, nor inside "@@"."""
    start = 0
    while len(text) - start > LONGEST:
        cut = end = start + LONGEST
        while cut > start and (
            text[cut - 1].isspace() or text[cut].isspace() or text[cut - 1] == "@"
        ):
            cut -= 1
        cut = cut if cut > start else end
        yield text[start:cut]
        start = cut
    yield text[start:]


class _Writer:
    def __init__(self, records: dict[str, dict]):
        self.records = records
        self.made: Counter[str] = Counter()
        self.unused = {
            table: dict.fromkeys(records[table]) for table in ("event", "citation")
        }
        self.xrefs: dict[str, dict[str, str]] = {}
        taken = {"SUBM"}
        numbers = (f"X{number}" for number in count(1))
        for table in RECORDS:
            self.xrefs[table] = {}
            for key in records[table]:
                fits = XREF.fullmatch(key) and key not in taken
                xref = key if fits else next(x for x in numbers if x not in taken)
                taken.add(xref)
                self.xrefs[table][key] = xref
        # Where each event is written in full: with the person or family it is about.
        self.main: dict[str, dict] = {}
        for table in ("person", "family"):
            for record in records[table].values():
                for row in record["participant"]:
                    first = self.main.setdefault(row["event"], row)
                    if row["role"] in MAIN_ROLES and first["role"] not in MAIN_ROLES:
                        self.main[row["event"]] = row
        # What a family says, a person says too: other programs expect both.
        self.families: defaultdict[str, list[tuple]] = defaultdict(list)
        for key, family in records["family"].items():
            xref = self.xrefs["family"][key]
            for child in family["child"]:
                relations = {child["father_relation"], child["mother_relation"]}
                same = relations.pop() if len(relations) == 1 else None
                self.families[child["person"]].append(("FAMC", xref, same))
            for parent in dict.fromkeys((family["father"], family["mother"])):
                self.families[parent].append(("FAMS", xref, None))

    def nodes(self) -> Iterator[Node]:
        """The records, one by one: each can be forgotten once it is written."""
        head = self._node("HEAD")
        head.add("SOUR", "GENEACINE").add("NAME", "geneacine")
        head.add("SUBM", link="SUBM")
        head.add("GEDC").add("VERS", "5.5.1")
        head.add("GEDC.FORM", "LINEAGE-LINKED")
        head.add("CHAR", "UTF-8")
        for row in self.records["tree"].values():
            self._fill(head.add("_GEN_TREE"), "tree", row)
        yield head
        author = self._node("SUBM", "SUBM")
        author.add("NAME", "geneacine")
        yield author
        for table, tag in RECORDS.items():
            for key, record in self.records[table].items():
                xref = self.xrefs[table][key]
                node = self._node(tag, xref)
                if xref != key:
                    node.add("_GEN_ID", key)
                self._fill(node, table, record)
                if table == "person":
                    for role, family, relation in self.families[key]:
                        link = node.add(role, link=family)
                        if relation in PEDIGREES and relation != "Birth":
                            link.add("PEDI", PEDIGREES[relation])
                yield node
        left = self._node("_GEN_UNUSED")
        for key in list(self.unused["event"]):
            self._event(left, key, None)
        for key in list(self.unused["citation"]):
            self._citation(left.add("SOUR"), key)
        if left.children:
            yield left
        yield self._node("TRLR")

    def _node(self, tag: str, xref: str | None = None) -> Node:
        node = Node(tag, xref=xref)
        node.made = self.made
        return node

    def _fill(self, node: Node, table: str, row: dict, rank: int | None = None):
        """Everything a row says, and the rows it owns, below its line."""
        if rank is not None and row["position"] != rank:
            node.add("_GEN_POSITION", str(row["position"]))
        for name, (_, default, target) in COLUMNS[table].items():
            tag = _tag(table, name, target)
            value = row[name]
            if tag is None or value == default:
                continue
            if target:
                node.add(tag, link=self.xrefs[target][value])
                continue
            if tag.startswith("_GEN_"):
                node.add(tag, str(value))
                continue
            said, implied = _word(name, value), default
            if said is not None:
                node.add(tag, said)
                implied = _meaning(name, said)
            if value != implied:
                node.add(f"_GEN_{name.upper()}", str(value))
        if table == "person":
            self._attributes(node, row["attributes"])
        if "date" in COLUMNS[table]:
            self._date(node, table, row)
        for owned in OWNED.get(table, ()):
            # At least a line for each, and two for a citation.
            least = 2 if owned == "citation_link" else 1
            for position, item in enumerate(row[owned]):
                left = len(row[owned]) - position
                if self.made["lines"] + least * left > MAX_LINES:
                    raise BadFile(TOO_LARGE)
                if owned == "participant":
                    line = self._participant(node, table, item)
                else:
                    tag, target = LINKS[owned]
                    line = node.add(tag)
                    if owned == "name":
                        line.value = _whole_name(item)
                    elif target == "citation":
                        self._citation(line, item["citation"])
                    elif target:
                        line.link = self.xrefs[target][item[target]]
                self._fill(line, owned, item, position)

    def _participant(self, node: Node, table: str, item: dict) -> Node:
        if self.main[item["event"]] is item:
            return self._event(node, item["event"], table)
        return node.add("_GEN_EVENT", item["event"])

    def _event(self, parent: Node, key: str, owner: str | None) -> Node:
        self.unused["event"].pop(key)
        event = self.records["event"][key]
        tag = EVENTS[owner].get(event["type"], "EVEN")
        node = parent.add(tag)
        node.add("_GEN_ID", key)
        if tag == "EVEN":
            node.add("TYPE", event["type"])
        if tag in VALUED:
            node.value = event["description"]
        elif event["description"]:
            node.add("NOTE", event["description"])
        if event["place"] is not None:
            place = self.records["place"][event["place"]]
            line = node.add("PLAC", place["label"])
            line.add("_GEN_PLACE", link=self.xrefs["place"][event["place"]])
            if place["latitude"] is not None:
                for name, letters in (("latitude", "NS"), ("longitude", "EW")):
                    letter = letters[place[name] < 0]
                    degree = f"{letter}{abs(place[name]):.6f}"
                    line.add(f"MAP.{name[:4].upper()}", degree)
        self._fill(node, "event", event)
        if tag not in VALUED and not (node.child("DATE") or node.child("PLAC")):
            # It happened, even if nothing else is known.
            node.value = "Y"
        return node

    def _citation(self, node: Node, key: str) -> None:
        self.unused["citation"].pop(key, None)
        citation = self.records["citation"][key]
        node.link = self.xrefs["source"][citation["source"]]
        node.add("_GEN_ID", key)
        self._fill(node, "citation", citation)

    def _attributes(self, node: Node, attributes: str) -> None:
        try:
            facts = [(fact["type"], fact["value"]) for fact in json.loads(attributes)]
            exact = _facts(facts) == attributes
            exact = exact and all(isinstance(v, str) for fact in facts for v in fact)
        except (KeyError, TypeError, ValueError):
            exact = False
        if not exact:
            node.add("_GEN_ATTRIBUTES", attributes)
            return
        for kind, value in facts:
            node.add("FACT", value).add("TYPE", kind)

    def _date(self, node: Node, table: str, row: dict) -> None:
        date = row["date"]
        implied = None
        if date is not None and table in DATES:
            said = _say_date(date)
            node.add(DATES[table], said)
            implied = _read_date(said)
        if date != implied:
            node.add("_GEN_DATE", date)
        if "date_min" in row:
            days = (row["date_min"], row["date_max"])
            if days != _days(date):
                node.add("_GEN_BOUNDS", _json(days))


# Reading


def read(path: Path) -> tuple[dict[str, dict], Counter[str], dict[str, list[str]]]:
    """The records of a file, how many lines of each tag were not understood, and the
    records to look at, by problem."""
    try:
        text = contents(path).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadFile("le fichier n'est pas en UTF-8") from None
    try:
        reader = _Reader(_parse(text))
        return reader.records, reader.unread, reader.problems
    except BadFile:
        raise
    except (OverflowError, RecursionError, TypeError, ValueError):
        raise BadFile("le fichier est abîmé, une valeur est illisible") from None


def _parse(text: str) -> Node:
    if text.count("\n") + text.count("\r") > MAX_LINES:
        raise BadFile(f"le fichier dépasse {MAX_LINES} lignes")
    top = Node(value=[])
    parents = [top]
    for number, line in enumerate(NEW_LINE.split(text), 1):
        if not line.strip():
            continue
        found = LINE.fullmatch(line)
        level = int(found[1]) if found else len(parents)
        if level >= len(parents):
            raise BadFile(f"la ligne {number} est illisible")
        del parents[level + 1 :]
        _, xref, tag, value = found.groups()
        if tag in ("CONC", "CONT"):
            # In pieces until the end: adding to a long text again and again is slow.
            parents[level].value += ["\n" * (tag == "CONT"), value or ""]
        else:
            parents.append(parents[level].add(tag, [value or ""], xref=xref))
    tags = [node.tag for node in top.children]
    if not tags or tags[0] != "HEAD":
        raise BadFile("ce n'est pas un fichier GEDCOM")
    if tags[-1] != "TRLR":
        raise BadFile("le fichier est incomplet")
    _finish(top)
    return top


def _finish(node: Node) -> None:
    node.value = "".join(node.value)
    pointer = POINTER.fullmatch(node.value)
    if pointer:
        node.link, node.value = pointer[1], ""
    node.value = node.value.replace("@@", "@")
    for child in node.children:
        _finish(child)
    exact = node.take("_GEN_EXACT")
    if exact:
        node.value = str(json.loads(exact.value))


class _Reader:
    def __init__(self, top: Node):
        self.records: dict[str, dict] = {table: {} for table in (*KINDS, "tree")}
        self.problems: defaultdict[str, list[str]] = defaultdict(list)
        self.places: dict[str, str] = {}
        self.pedigrees: dict[tuple, str | None] = {}
        self.targets: dict[str, tuple[str, str]] = {}
        self.taken = {node.xref for node in top.children}
        self.taken |= {node.value for node in top.walk() if node.tag == "_GEN_ID"}
        self.numbers = {table: count() for table in KINDS}
        tables = {tag: table for table, tag in RECORDS.items()}
        found: dict[str, dict[str, Node]] = {table: {} for table in RECORDS}
        # What the application wrote keeps its numbers: its other files cite them.
        head = top.child("HEAD")
        program = head and head.child("SOUR")
        self.ours = bool(program and program.value == "GENEACINE")
        self.renamed: dict[tuple[str, str], str] = {}
        for node in top.children:
            table = tables.get(node.tag)
            if table and node.xref:
                node.read = True
                key = self._number(table, self._key(node) or node.xref)
                if node.xref in self.targets or key in found[table]:
                    raise BadFile("deux fiches ont le même identifiant")
                self.targets[node.xref] = table, key
                found[table][key] = node
        for node in top.take_all("HEAD"):
            for line in node.take_all("_GEN_TREE"):
                self.records["tree"][1] = self._read(line, "tree")
        for table, nodes in found.items():
            for key, node in nodes.items():
                self.records[table][key] = {"id": key} | self._read(node, table)
        for node in top.take_all("_GEN_UNUSED"):
            for line in node.take_all("EVEN"):
                self._event(line, None)
            for line in node.take_all("SOUR"):
                self._citation(line)
        # Who wrote the file says nothing of the tree.
        frame = ("HEAD", "SUBM", "TRLR")
        top.children = [node for node in top.children if node.tag not in frame]
        self.unread = Counter(top.unread())
        if self.pedigrees:
            # Children that no family names as its own.
            self.unread["FAMC"] = len(self.pedigrees)

    def _read(self, node: Node, table: str, rank: int | None = None) -> dict:
        """The row that a line and those below it describe, with the rows it owns."""
        row: dict = {}
        if rank is not None:
            position = node.take("_GEN_POSITION")
            row["position"] = int(position.value) if position else rank
        for name, (kind, default, target) in COLUMNS[table].items():
            tag = _tag(table, name, target)
            if tag is None:
                continue
            row[name] = default
            said = node.take(tag)
            if said and target:
                row[name] = self._target(said, target)
            elif said and tag.startswith("_GEN_"):
                row[name] = kind(said.value)
            elif said:
                value = _meaning(name, said.value)
                said.read = value is not None
                row[name] = default if value is None else value
                exact = node.take(f"_GEN_{name.upper()}")
                row[name] = kind(exact.value) if exact else row[name]
            elif not target and (exact := node.take(f"_GEN_{name.upper()}")):
                row[name] = kind(exact.value)
        if table == "person":
            row["attributes"] = self._attributes(node)
        elif table == "name":
            _complete_name(row, node.value)
        if "date" in COLUMNS[table]:
            row |= self._date(node, table)
        if "private" in COLUMNS[table] and self._restricted(node):
            row["private"] = row["private"] or 1
            if node.xref and node.child("RESN") is None:
                self.problems["private"].append(self.targets[node.xref][1])
        for owned in OWNED.get(table, ()):
            if owned == "participant":
                lines = self._happened(node, "_GEN_EVENT", "EVEN", *EVENT_TYPES[table])
                row[owned] = [
                    {"event": self._event(line, table)}
                    | self._read(line, owned, position)
                    for position, line in enumerate(lines)
                ]
                continue
            tag, target = LINKS[owned]
            row[owned] = []
            for position, line in enumerate(node.take_all(tag)):
                item = self._read(line, owned, position)
                if owned == "name" and _words(line.value) - _words(_said(item)):
                    self.problems["name_differs"].append(self.targets[node.xref][1])
                if target:
                    item[target] = self._owned_target(line, target)
                row[owned].append(item)
        if table == "person":
            person = self.targets[node.xref][1]
            for line in node.take_all("FAMC"):
                pedigree = line.take("PEDI")
                self.pedigrees[line.link, person] = pedigree and pedigree.value
            for _ in node.take_all("FAMS"):
                pass
        if table == "family":
            children = {child["person"]: child for child in reversed(row["child"])}
            if len(children) < len(row["child"]):
                self.problems["twice"].append(self.targets[node.xref][1])
                row["child"] = [c for c in row["child"] if children[c["person"]] is c]
            self._relations(node.xref, row["child"])
        return row

    def _restricted(self, node: Node) -> bool:
        """Whether this record or a detail of it, like a name, is not for everybody."""
        found = False
        for child in node.children:
            if child.tag == "RESN":
                child.read = True
                words = re.split(r"[\s,]+", child.value.strip().lower())
                found |= set(words) != {"none"}
            elif not self._is_record(node, child):
                found |= self._restricted(child)
        return found

    def _is_record(self, node: Node, child: Node) -> bool:
        """Whether a line becomes a record of its own, that has its own RESN."""
        if child.tag in ("NOTE", "OBJE"):
            return child.link is None
        table = self.targets.get(node.xref, ("",))[0]
        return child.tag in ("SOUR", "EVEN", *EVENT_TYPES.get(table, ()))

    def _happened(self, node: Node, *tags: str) -> Iterator[Node]:
        """The events of a record. "DEAT N" says that there was none: it is counted."""
        for line in node.children:
            valued = line.tag in VALUED or line.tag == "_GEN_EVENT"
            if line.tag in tags and (valued or line.value.strip().upper() != "N"):
                line.read = True
                yield line

    def _relations(self, family: str, children: list[dict]) -> None:
        """Another program only says with the child how it entered the family."""
        names = {said: relation for relation, said in PEDIGREES.items()}
        for child in children:
            relation = names.get(self.pedigrees.pop((family, child["person"]), None))
            if child["father_relation"] == child["mother_relation"] == "Birth":
                child["father_relation"] = relation or "Birth"
                child["mother_relation"] = relation or "Birth"

    def _key(self, node: Node) -> str | None:
        key = node.take("_GEN_ID")
        return key.value if key else None

    def _number(self, table: str, said: str) -> str:
        """Any text in the file of another program: a name, even an order."""
        if self.ours or NUMBER.fullmatch(said):
            return said
        if (table, said) not in self.renamed:
            self.renamed[table, said] = key = self._new(table)
            self.problems["renumbered"].append(key)
        return self.renamed[table, said]

    def _new(self, table: str) -> str:
        """An identifier for what another program does not number."""
        letter = KINDS[table][2]
        keys = (f"{letter}{number:04}" for number in self.numbers[table])
        return next(key for key in keys if key not in self.taken)

    def _target(self, node: Node, table: str) -> str:
        kind, key = self.targets.get(node.link, (None, ""))
        if kind != table:
            raise BadFile("une fiche renvoie à une autre qui est absente")
        return key

    def _owned_target(self, node: Node, table: str) -> str:
        if table == "citation":
            return self._citation(node)
        if node.link is not None or table not in ("note", "media"):
            return self._target(node, table)
        key = self._new(table)
        self.records[table][key] = {"id": key} | self._read(node, table)
        return key

    def _citation(self, node: Node) -> str:
        said = self._key(node)
        key = said and self._number("citation", said)
        if key in self.records["citation"]:
            node.children = []
            return key
        if node.link is not None:
            source = self._target(node, "source")
        else:
            source = self._new("source")
            self.records["source"][source] = {"id": source, "title": node.value}
        key = key or self._new("citation")
        self.records["citation"][key] = {"id": key, "source": source}
        self.records["citation"][key] |= self._read(node, "citation")
        return key

    def _event(self, node: Node, owner: str | None) -> str:
        if node.tag == "_GEN_EVENT":
            return self._number("event", node.value)
        said = self._key(node)
        ours = said and self._number("event", said)
        if ours in self.records["event"]:
            raise BadFile("un événement est décrit deux fois")
        key = ours or self._new("event")
        event = self.records["event"][key] = {"id": key}
        if node.tag == "EVEN":
            kind = node.take("TYPE")
            event["type"] = kind.value if kind else "Unknown"
        else:
            event["type"] = EVENT_TYPES[owner][node.tag]
        event["description"] = node.value
        if node.tag not in VALUED and node.value.strip().upper() in ("", "Y"):
            event["description"] = ""
            for note in node.children:
                if note.tag != "NOTE" or note.link is not None:
                    continue
                # A private one stays apart, not to hide the whole event.
                if note.child("RESN") is None:
                    note.read = True
                    event["description"] = note.value
                    break
        place = node.take("PLAC")
        event["place"] = self._place(place) if place else None
        event |= self._read(node, "event")
        if not ours and event["type"] in DEATHS:
            # "DATE ?", "DATE (living in 2020)" and "PLAC ?" say no more than a blank.
            dated = event["date"] and json.loads(event["date"]).get("kind") != "text"
            place = self.records["place"].get(event["place"], {})
            placed = re.search(r"\w", place.get("label", ""))
            if not (node.value.strip().upper() == "Y" or dated or placed):
                event["proof"] = "candidat"
                self.problems["empty_death"].append(key)
        return key

    def _place(self, node: Node) -> str | None:
        known = node.take("_GEN_PLACE")
        if known:
            node.children = []  # for other programs: the record says it better
            return self._target(known, "place")
        label = node.value
        if not label.strip():
            return None
        if label not in self.places:
            key = self.places[label] = self._new("place")
            region, country = places.locate(label, set())
            place = {"id": key, "label": label, "region": region, "country": country}
            said = [node.take(f"MAP.{tag}") for tag in ("LATI", "LONG")]
            if all(said):
                latitude = degrees(said[0].value, "NS", 90)
                longitude = degrees(said[1].value, "EW", 180)
                if None not in (latitude, longitude):
                    place |= {"latitude": latitude, "longitude": longitude}
            self.records["place"][key] = place
        return self.places[label]

    def _attributes(self, node: Node) -> str:
        facts = []
        for fact in node.take_all("FACT"):
            kind = fact.take("TYPE")
            facts.append((kind.value if kind else "", fact.value))
        exact = node.take("_GEN_ATTRIBUTES")
        return exact.value if exact else _facts(facts)

    def _date(self, node: Node, table: str) -> dict:
        said = node.take(DATES[table]) if table in DATES else None
        exact = node.take("_GEN_DATE")
        date = _read_date(said.value) if said and said.value.strip() else None
        # Ours comes back whatever it is. From another program, one that cannot be told
        # would stop each page that has to.
        if exact and (self.ours or _is_told(exact.value)):
            date = exact.value
        if "date_min" not in COLUMNS[table]:
            return {"date": date}
        given = node.take("_GEN_BOUNDS")
        first, last = json.loads(given.value) if given else _days(date)
        for day in filter(None, (first, last)):
            if Date.fromisoformat(day).isoformat() != day:
                raise ValueError("not YYYY-MM-DD")
        if given and not self.ours:
            # They could make the living pass for dead.
            first, last = _days(date)
        return {"date": date, "date_min": first, "date_max": last}


# What both sides agree on


def _tag(table: str, column: str, target: str | None) -> str | None:
    tags = TAGS.get(table, {})
    if column in BY_HAND:
        return None
    return tags.get(column, None if target else f"_GEN_{column.upper()}")


def _word(column: str, value: str | int) -> str | None:
    """What the standard calls a value of ours, None when it has no word for it."""
    if column not in CODES:
        return value
    return CODES[column].get(value, value if column in FREE else None)


def _meaning(column: str, said: str) -> str | int | None:
    """The value of ours for a word of the standard, None when there is none."""
    if column not in MEANINGS:
        return said
    return MEANINGS[column].get(said, said if column in FREE else None)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _facts(facts: list[tuple[str, str]]) -> str:
    return _json([{"type": kind, "value": value} for kind, value in facts])


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def _said(name: dict) -> str:
    return " ".join(value for value in name.values() if isinstance(value, str))


def _whole_name(name: dict) -> str:
    given, suffix, *surname = (
        " ".join(name[piece].replace("/", " ").split())
        for piece in ("given", "suffix", "prefix", "surname")
    )
    return f"{given} /{' '.join(filter(None, surname))}/ {suffix}".strip()


def _complete_name(name: dict, text: str) -> None:
    """Take from the whole name the pieces that no line of their own gives."""
    if _whole_name(name) == text:
        return
    given, surname, suffix, *_ = [*text.split("/", 2), "", ""]
    for piece, before, said in (
        ("given", "title", given),
        ("surname", "prefix", surname),
        ("suffix", None, suffix.replace("/", " ")),
    ):
        if not name[piece]:
            said = said.strip()
            if before and name[before]:
                said = said.removeprefix(name[before] + " ")
            name[piece] = said
    family = surname.strip()
    if not name["prefix"] and family.endswith(" " + name["surname"]):
        name["prefix"] = family.removesuffix(name["surname"]).strip()


def _is_told(date: str) -> bool:
    try:
        said = json.loads(date)
        words = ("kind", "start", "stop", "text", "calendar", "quality", "newyear")
        if not all(isinstance(said.get(one, ""), str) for one in words):
            return False
        dates.year(said)
        return bool(dates.say(said))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False


def _days(date: str | None) -> tuple[str | None, str | None]:
    if date is None:
        return None, None
    try:
        return bounds(json.loads(date))
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
        return None, None
    except OverflowError:  # a year of twenty digits
        return None, None


def _say_date(date: str) -> str:
    """A date as the standard writes it, or as a phrase when it has no word for it."""
    said = json.loads(date)
    if isinstance(said, dict) and said.get("kind") == "text":
        return f"({said.get('text', '')})"
    try:
        kind = said["kind"]
        if kind == "exact":
            kind = said.get("quality", kind)
        days = [_say_day(said[s], said) for s in ("start", "stop") if s in said]
        return FORMS[kind].format(*days)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        words = said.values() if isinstance(said, dict) else [date]
        return f"({', '.join(map(str, words))})"


def _say_day(text: str, date: dict) -> str:
    calendar, months = CALENDARS[date.get("calendar", "gregorian")]
    year, *rest = (int(part) for part in text.split("-"))
    if 0 in (year, *rest):
        raise ValueError("neither a year, a month nor a day 0")
    said = str(year)
    if date.get("dualdated") and not calendar:
        said = f"{year - 1}/{year % 100:02}"
    if rest:
        said = f"{months[rest[0] - 1]} {said}"
    return calendar + " ".join([*map(str, rest[1:]), said])


def _read_date(text: str) -> str:
    return _json(_date_of(text) or {"kind": "text", "text": _phrase(text)})


def _phrase(text: str) -> str:
    return text[1:-1] if text.startswith("(") and text.endswith(")") else text


def _date_of(text: str) -> dict | None:
    """The date in the form of schema.sql, None when it is only words."""
    text = " ".join(text.upper().split())
    found = ((kind, form.fullmatch(text)) for kind, form in DATE_FORMS)
    kind, sides = next(((k, f) for k, f in found if f), (None, None))
    days = [DAY.fullmatch(side) for side in sides.groups()] if sides else []
    if not days or None in days or len({day["calendar"] for day in days}) > 1:
        return None
    names = {"GREGORIAN": "gregorian", "JULIAN": "julian", "FRENCH R": "republican"}
    calendar = names.get(days[0]["calendar"] or "GREGORIAN")
    if calendar is None:
        return None
    months = CALENDARS[calendar][1]
    date = {"kind": "exact" if kind in ("estimated", "calculated") else kind}
    for side, day in zip(("start", "stop"), days, strict=False):
        year = int(day["year"]) + bool(day["dual"])
        date[side] = f"{year:04}"
        if day["month"]:
            if day["month"] not in months:
                return None
            date[side] += f"-{months.index(day['month']) + 1:02}"
        if day["day"]:
            date[side] += f"-{int(day['day']):02}"
        if day["dual"] and int(day["dual"]) != year % 100:
            return None
    if calendar != "gregorian":
        date["calendar"] = calendar
    if kind in ("estimated", "calculated"):
        date["quality"] = kind
    if any(day["dual"] for day in days):
        date["dualdated"] = True
    return date
