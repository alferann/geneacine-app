"""Reading a Gramps export: a file somebody else wrote, so nothing in it is trusted.

What a reader understands is taken out of the element; what is left in it goes to
`extra` as it was, so that nothing is lost in silence.
"""

import gzip
import json
import re
import xml.etree.ElementTree as ET
import zlib
from collections import Counter, defaultdict
from itertools import count
from pathlib import Path
from xml.parsers import expat

from . import places
from .dates import bounds

# Unpacked. A real export of thousands of people takes about ten times less.
MAX_SIZE = 64 * 1024 * 1024
# Each one takes far more memory than its text. 8,000 people take about 200,000.
MAX_ELEMENTS = 1_000_000
# In one record: taking them out one by one takes the square of their number.
MAX_CHILDREN = 10_000
NAMESPACE = re.compile(r"http://gramps-project\.org/xml/1\.7\.\d+/")
# &name; except the five that XML itself defines.
ENTITY = re.compile(rb"&(?!#|(?:amp|lt|gt|quot|apos);)[^\s;&<]{1,99};")

# table: section, element, first letter of the identifiers
KINDS = {
    "person": ("people", "person", "I"),
    "family": ("families", "family", "F"),
    "event": ("events", "event", "E"),
    "place": ("places", "placeobj", "P"),
    "source": ("sources", "source", "S"),
    "citation": ("citations", "citation", "C"),
    "note": ("notes", "note", "N"),
    "media": ("objects", "object", "O"),
    "repository": ("repositories", "repository", "R"),
}
BIRTHS = {"Birth", "Baptism", "Christening"}

DATES = ("dateval", "daterange", "datespan", "datestr")
DATE = re.compile(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?")
DATE_ATTRIBUTES = set("val start stop type quality cformat dualdated newyear".split())
_NUMBER = r"(\d+(?:[.,]\d+)?)"
DEGREES = re.compile(
    rf"([NSEW]?)\s*(-?){_NUMBER}°?\s*(?:{_NUMBER}['′]\s*)?(?:{_NUMBER}[\"″]\s*)?([NSEW]?)"
)

# The number of a record is given to the searches as it is, even for somebody who is
# masked: one like "Osmond_1990" would name them.
NUMBER = re.compile(r"[A-Za-z]{0,2}[ -]?[0-9]{1,20}")


class BadFile(ValueError):
    """The file cannot be imported; the message is for the user."""


def contents(path: Path) -> bytes:
    """What a file holds, compressed or not, up to MAX_SIZE."""
    try:
        with path.open("rb") as file:
            packed = file.read(2) == b"\x1f\x8b"
        with gzip.open(path) if packed else path.open("rb") as file:
            content = file.read(MAX_SIZE + 1)
    except (EOFError, gzip.BadGzipFile, zlib.error):
        raise BadFile("le fichier est abîmé ou incomplet") from None
    except FileNotFoundError:
        raise BadFile("le fichier n'existe pas") from None
    except OSError as error:
        raise BadFile(f"le fichier ne se lit pas ({error.strerror})") from None
    if len(content) > MAX_SIZE:
        raise BadFile(f"le fichier dépasse {MAX_SIZE >> 20} Mo une fois décompressé")
    return content


def parse(path: Path) -> ET.Element:
    """The XML of an export."""
    content = contents(path)
    try:
        root = _elements(content)
    except BadFile:
        raise
    except (expat.ExpatError, LookupError, ValueError) as error:
        raise BadFile(f"le fichier est abîmé ou n'est pas du XML ({error})") from None
    if root.tag != "database" or not NAMESPACE.fullmatch(root.get("xmlns", "")):
        raise BadFile("ce n'est pas un export Gramps en version 1.7")
    return root


def _elements(content: bytes) -> ET.Element:
    # ElementTree alone would expand the entities a file declares. expat fetches
    # nothing, neither the DTD nor another file, unless asked to.
    def refuse(*_):
        raise BadFile("le fichier déclare ou utilise des entités XML")

    if ENTITY.search(content):
        # expat would drop it without a word, since the DTD could have declared it.
        refuse()
    builder = ET.TreeBuilder()
    numbers = count(1)

    def start(tag, attributes):
        if next(numbers) > MAX_ELEMENTS:
            raise BadFile(f"le fichier dépasse {MAX_ELEMENTS} éléments")
        builder.start(tag, attributes)

    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.EntityDeclHandler = refuse
    parser.Parse(content, True)
    return builder.close()


def elements(root: ET.Element, kind: str) -> list[ET.Element]:
    section, tag, _ = KINDS[kind]
    found = root.findall(f"{section}/{tag}")
    if any(len(part) > MAX_CHILDREN for record in found for part in record.iter()):
        raise BadFile(f"une fiche contient plus de {MAX_CHILDREN} éléments")
    return found


class Reader:
    """Turns the export into rows of the tree.

    A record is a dict of its columns; the rows it owns are lists, by table.
    `ids` gives, for each kind, the identifier of each handle to import. Reading
    empties `root`.
    """

    def __init__(self, root: ET.Element, ids: dict[str, dict[str, str]]):
        self.root = root
        self.ids = ids
        # What the report says: elements kept in `extra`, and records to look at.
        self.kept: Counter[str] = Counter()
        self.problems: defaultdict[str, list[str]] = defaultdict(list)
        self.current = self.handle = ""
        self.trusted: set[str] = set()
        self.births: set[str] = set()
        self.born_with_proof: set[str] = set()
        labels = (parts(p) for p in elements(root, "place"))
        self.towns = {names[0] for names in labels if len(names) > 2}
        self.sources = {source.get("handle") for source in elements(root, "source")}

    def records(self) -> dict[str, dict]:
        """Every record of the file, by table then by identifier."""
        readers = {
            # In this order: a proof depends on citations, then events, then people.
            "citation": self._citation,
            "event": self._event,
            "person": self._person,
            "family": self._family,
            "place": self._place,
            "source": self._source,
            "note": self._note,
            "media": self._media,
            "repository": self._repository,
        }
        # Read before families lose their children.
        self.children = {
            (family.get("handle"), ref.get("hlink"))
            for family in elements(self.root, "family")
            for ref in family.findall("childref")
        }
        self.parents = {
            (family.get("handle"), ref.get("hlink"))
            for family in elements(self.root, "family")
            for ref in family
            if ref.tag in ("father", "mother")
        }
        found: dict[str, dict] = {}
        for kind, read in readers.items():
            found[kind] = {}
            for element in elements(self.root, kind):
                key = self.ids[kind].get(element.get("handle"))
                if key is not None:
                    found[kind][key] = self._record(element, key, read)
            section = self.root.find(KINDS[kind][0])
            if section is not None:
                section[:] = [e for e in section if e.tag != KINDS[kind][1]]
        found["tree"] = {1: self._tree()}
        return found

    def _record(self, element, key, read) -> dict:
        # A detail marked private has no column to say so: the whole record is.
        private = any(e.get("priv") == "1" for e in element.iter())
        if private and element.get("priv") != "1":
            self.problems["private"].append(key)
        for name in ("id", "change", "priv"):
            element.attrib.pop(name, None)
        self.current, self.handle = key, element.attrib.pop("handle")
        record = {"id": key, "handle": self.handle}
        record |= {"private": int(private)} | read(element)
        return record | {"extra": self._extra(element)}

    def _tree(self) -> dict:
        people = self.root.find("people")
        home = None if people is None else people.attrib.pop("home", None)
        self.root.attrib.pop("xmlns")
        for header in self.root.findall("header"):
            # When and by which version the file was written says nothing of the tree.
            _keep(header, lambda e: e.tag != "created")
        _keep(self.root, lambda e: len(e) or e.attrib or (e.text or "").strip())
        return {"root": self.ids["person"].get(home), "extra": self._extra(self.root)}

    def _extra(self, element) -> str | None:
        """What no reader took, as JSON."""
        left = _as_json(element)
        del left["tag"]
        self.kept.update(child.tag for child in element)
        self.kept.update(list(element.attrib))
        return _json(left) if left else None

    # The records

    def _person(self, person) -> dict:
        names = sorted(person.findall("name"), key=lambda name: name.get("alt") == "1")
        _keep(person, lambda e: e.tag != "name")
        record = {
            "sex": _text(person, "gender", ("F", "M", "X", "U")) or "U",
            "attributes": self._attributes(person),
            "name": [self._name(name) for name in names],
            "participant": self._links(person, "eventref", "event", EVENT),
            **self._shared(person, "citation", "note", "media"),
        }
        if any(
            row["event"] in self.births and row["role"] == "Primary"
            for row in record["participant"]
        ):
            self.born_with_proof.add(self.current)
        # The families say it already, except the order when there are several.
        for tag, known in (("childof", self.children), ("parentin", self.parents)):
            families = person.findall(tag)
            if len(families) == 1 and (families[0].get("hlink"), self.handle) in known:
                person.remove(families[0])
        return record

    def _name(self, name) -> dict:
        name.attrib.pop("alt", None)
        surnames = name.findall("surname")
        written = [
            part.strip()
            for i, surname in enumerate(surnames)
            for part in (
                surname.get("prefix", "") if i else "",
                surname.text or "",
                surname.get("connector", ""),
            )
        ]
        prefix = surnames[0].get("prefix", "") if surnames else ""
        if len(surnames) == 1 and set(surnames[0].attrib) <= {"prefix"}:
            name.remove(surnames[0])
        return {
            "type": name.attrib.pop("type", "Birth Name"),
            "given": _text(name, "first"),
            "call": _text(name, "call"),
            "prefix": prefix,
            "surname": " ".join(filter(None, written)),
            "suffix": _text(name, "suffix"),
            "title": _text(name, "title"),
            "nick": _text(name, "nick"),
            "date": self._date(name)["date"],
            **self._shared(name, "citation", "note"),
            "extra": self._extra(name),
        }

    def _family(self, family) -> dict:
        relation = family.find("rel")
        kind = "Unknown"
        if relation is not None:
            kind = relation.attrib.pop("type", kind)
            _drop_if_empty(family, relation)
        father, mother = (self._one(family, r, "person") for r in ("father", "mother"))
        children, seen = [], set()
        for child in self._links(family, "childref", "person", CHILD):
            if child["person"] in seen:
                self.problems["twice"].append(self.current)
                continue
            seen.add(child["person"])
            probable = child["person"] in self.born_with_proof or any(
                link["citation"] in self.trusted for link in child["citation_link"]
            )
            for role, parent in (("father", father), ("mother", mother)):
                child[f"{role}_proof"] = _proof(probable and parent is not None)
            children.append(child)
        return {
            "type": kind,
            "father": father,
            "mother": mother,
            "attributes": self._attributes(family),
            "child": children,
            "participant": self._links(family, "eventref", "event", EVENT),
            **self._shared(family, "citation", "note", "media"),
        }

    def _event(self, event) -> dict:
        record = {
            "type": _text(event, "type") or "Unknown",
            **self._date(event),
            "place": self._one(event, "place", "place"),
            "description": _text(event, "description"),
            "attributes": self._attributes(event),
            **self._shared(event, "citation", "note", "media"),
        }
        cited = any(r["citation"] in self.trusted for r in record["citation_link"])
        if cited and record["type"] in BIRTHS:
            self.births.add(self.current)
        return record | {"proof": _proof(cited)}

    def _place(self, place) -> dict:
        title = _text(place, "ptitle")
        names = []
        for name in place.findall("pname"):
            row = {
                "value": name.attrib.pop("value", ""),
                "language": name.attrib.pop("lang", ""),
                "date": self._date(name)["date"],
            }
            names.append(row)
            _drop_if_empty(place, name)
        label = title or next((n["value"] for n in names if n["value"]), self.current)
        region, country = places.locate(label, self.towns)
        if country is None:
            self.problems["no_country"].append(self.current)
        return {
            "type": place.attrib.pop("type", "Unknown"),
            "label": label,
            "region": region,
            "country": country,
            **self._coordinates(place),
            "place_name": names,
            **self._shared(place, "citation", "note", "media"),
        }

    def _coordinates(self, place) -> dict:
        coordinates = place.find("coord")
        latitude = longitude = None
        if coordinates is not None:
            latitude = degrees(coordinates.get("lat", ""), "NS", 90)
            longitude = degrees(coordinates.get("long", ""), "EW", 180)
            if latitude is None or longitude is None:
                self.problems["coordinates"].append(self.current)
                latitude = longitude = None
            else:
                place.remove(coordinates)
        return {"latitude": latitude, "longitude": longitude}

    def _source(self, source) -> dict:
        return {
            "title": _text(source, "stitle"),
            "author": _text(source, "sauthor"),
            "publication": _text(source, "spubinfo"),
            "abbreviation": _text(source, "sabbrev"),
            "attributes": self._attributes(source, "srcattribute"),
            "source_repository": self._links(
                source, "reporef", "repository", REPOSITORY
            ),
            **self._shared(source, "note", "media"),
        }

    def _citation(self, citation) -> dict:
        cited = {ref.get("hlink") for ref in citation.findall("sourceref")}
        source = self._one(citation, "sourceref", "source")
        # One that was deleted here is in the file, and has no identifier.
        if source is None and not cited & self.sources:
            raise BadFile(f"la citation {self.current} renvoie à une source absente")
        confidence = int(_text(citation, "confidence", tuple("01234")) or 2)
        if confidence >= 2:
            self.trusted.add(self.current)
        return {
            "source": source,
            "page": _text(citation, "page"),
            "confidence": confidence,
            **self._date(citation),
            "attributes": self._attributes(citation, "srcattribute"),
            **self._shared(citation, "note", "media"),
        }

    def _media(self, media) -> dict:
        file = media.find("file")
        said = {} if file is None else file.attrib
        record = {
            "path": said.pop("src", ""),
            "mime": said.pop("mime", ""),
            "checksum": said.pop("checksum", ""),
            "title": said.pop("description", ""),
            **self._date(media),
            "attributes": self._attributes(media),
            **self._shared(media, "citation", "note"),
        }
        if file is not None:
            _drop_if_empty(media, file)
        return record

    def _note(self, note) -> dict:
        return {
            "type": note.attrib.pop("type", "General"),
            "text": _text(note, "text"),
            "preformatted": int(note.attrib.pop("format", "0") == "1"),
        }

    def _repository(self, repository) -> dict:
        return {
            "type": _text(repository, "type") or "Unknown",
            "name": _text(repository, "rname"),
            **self._shared(repository, "note"),
        }

    # What records have in common

    def _shared(self, record, *kinds) -> dict:
        tags = {"citation": "citationref", "note": "noteref", "media": "objref"}
        return {f"{k}_link": self._links(record, tags[k], k) for k in kinds}

    def _links(self, record, tag, kind, columns=None) -> list[dict]:
        """The rows for the links of one kind; what they cannot say stays behind."""
        rows, left = [], []
        for ref in record:
            if ref.tag != tag:
                left.append(ref)
                continue
            target = self.ids[kind].get(ref.get("hlink"))
            if target is None:
                self.problems["dangling"].append(self.current)
                left.append(ref)
                continue
            row = {kind: target}
            for attribute, (column, default) in (columns or {}).items():
                row[column] = ref.get(attribute, default)
            if kind == "media":
                row |= self._region(ref)
            if tag == "childref":
                row |= self._shared(ref, "citation", "note")
            rows.append(row)
            if len(ref) or set(ref.attrib) - {"hlink", *(columns or {})}:
                left.append(ref)
        record[:] = left
        return rows

    def _one(self, record, tag, kind) -> str | None:
        rows = self._links(record, tag, kind)
        return rows[0][kind] if rows else None

    def _region(self, ref) -> dict:
        """The part of the picture, when it is one."""
        corners = dict.fromkeys(("x1", "y1", "x2", "y2"))
        region = ref.find("region")
        if region is None:
            return corners
        said = [region.get(f"corner{c}", "") for c in ("1_x", "1_y", "2_x", "2_y")]
        if all(re.fullmatch(r"\d{1,3}(\.\d+)?", value) for value in said):
            x1, y1, x2, y2 = map(float, said)
            if x1 < x2 <= 100 and y1 < y2 <= 100:
                ref.remove(region)
                return dict(zip(corners, (x1, y1, x2, y2), strict=True))
        self.problems["region"].append(self.current)
        return corners

    def _attributes(self, record, tag="attribute") -> str:
        found = record.findall(tag)
        _keep(
            record,
            lambda e: e.tag != tag or len(e) or set(e.attrib) - {"type", "value"},
        )
        return _json(
            [{"type": a.get("type", ""), "value": a.get("value", "")} for a in found]
        )

    def _date(self, record) -> dict:
        """The date as recorded, and the days it allows."""
        columns = dict.fromkeys(("date", "date_min", "date_max"))
        element = next((e for e in record if e.tag in DATES), None)
        if element is None:
            return columns
        date = _read_date(element)
        if date is None:
            # Kept twice: to be read by a person, and exactly as it was.
            self.problems["unreadable_date"].append(self.current)
            words = (element.get(name) for name in ("val", "start", "stop"))
            date = {"kind": "text", "text": " - ".join(filter(None, words))}
        else:
            record.remove(element)
        try:
            columns["date_min"], columns["date_max"] = bounds(date)
        except ValueError:
            self.problems["impossible_date"].append(self.current)
        return columns | {"date": _json(date)}


# attribute of the link: column, and what Gramps means when it is absent
EVENT = {"role": ("role", "Primary")}
CHILD = {"frel": ("father_relation", "Birth"), "mrel": ("mother_relation", "Birth")}
REPOSITORY = {"callno": ("call_number", ""), "medium": ("medium", "")}


def parts(place: ET.Element) -> list[str]:
    return places.parts(place.findtext("ptitle") or "")


def _read_date(element) -> dict | None:
    """The date in the form of schema.sql, None when it does not fit."""
    if element.tag == "datestr":
        return {"kind": "text", "text": element.get("val", "")}
    kinds = {"daterange": "between", "datespan": "span"}
    kind = kinds.get(element.tag) or element.get("type", "exact")
    date = {"kind": kind}
    if element.tag == "dateval":
        said = {"start": element.get("val", "")}
        fits = kind in ("exact", "about", "before", "after", "from", "to")
        fits = fits and bool(said["start"])
    else:
        said = {side: element.get(side, "") for side in ("start", "stop")}
        fits = any(said.values())
    fits = fits and all(DATE.fullmatch(value) for value in said.values() if value)
    if not fits or set(element.attrib) - DATE_ATTRIBUTES:
        return None
    date |= {side: value for side, value in said.items() if value}
    calendar = element.get("cformat", "Gregorian")
    if calendar != "Gregorian":
        names = {"French Republican": "republican"}
        date["calendar"] = names.get(calendar, calendar.lower())
    if element.get("quality"):
        date["quality"] = element.get("quality")
    if element.get("dualdated") == "1":
        date["dualdated"] = True
    if element.get("newyear"):
        date["newyear"] = element.get("newyear")
    return date


def _proof(cited: bool) -> str:
    # Never `prouve`: nobody has read what the record says of this link.
    return "probable" if cited else "sans_source"


def degrees(text: str, letters: str, most: int) -> float | None:
    # A longer text is no coordinate, and would keep the expression busy for hours.
    found = DEGREES.fullmatch(text) if len(text) < 40 else None
    if found is None:
        return None
    before, minus, *numbers, after = found.groups()
    if (before + after) not in ("", *letters) or (minus and before + after):
        return None
    degrees, minutes, seconds = (
        float((number or "0").replace(",", ".")) for number in numbers
    )
    value = degrees + minutes / 60 + seconds / 3600
    if minutes >= 60 or seconds >= 60 or value > most:
        return None
    return -value if minus or (before + after) == letters[1] else value


def _text(record, tag, allowed=None) -> str:
    """Take the text of a child out of the record, when it is what is expected."""
    found = record.find(tag)
    if found is None or found.attrib or len(found):
        return ""
    if allowed and found.text not in allowed:
        return ""
    record.remove(found)
    return found.text or ""


def _keep(record, wanted) -> None:
    record[:] = [child for child in record if wanted(child)]


def _drop_if_empty(record, child) -> None:
    if not child.attrib and not len(child):
        record.remove(child)


def _as_json(element) -> dict:
    found = {"tag": element.tag}
    if element.attrib:
        found["attributes"] = dict(element.attrib)
    if (element.text or "").strip():
        found["text"] = element.text
    if len(element):
        found["children"] = [_as_json(child) for child in element]
    return found


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)
