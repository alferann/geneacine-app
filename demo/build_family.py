"""Write famille.gramps, an invented family in the format of a Gramps export.

Nobody here ever lived, and the villages do not exist. Run it after a change:
    python3 demo/build_family.py
"""

import gzip
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path
from zlib import crc32

DEMO = Path(__file__).resolve().parent
FAMILY = DEMO / "famille.gramps"
MEDIA = DEMO / "media"
CHANGED = "1735689600"

# People are numbered as in any ancestor chart: the parents of n are 2n and 2n + 1.
# Each grandparent comes from a country, and is known down to a generation.
LINES = {4: ("FR", 14), 5: ("IE", 9), 6: ("NO", 12), 7: ("PT", 6)}
# 8 and 9 are first cousins: the fathers of both, 16 and 18, are brothers.
COUSINS = {36: 32, 37: 33}
# Fathers or mothers nobody knows, although the other parent is.
UNKNOWN = {30, 41}
BORN = {
    **{1: 1992, 2: 1961, 3: 1964, 4: 1932, 5: 1936, 6: 1930, 7: 1938},
    **{8: 1901, 9: 1904, 16: 1870, 17: 1874, 18: 1873, 19: 1878, 32: 1840, 33: 1843},
}

GIVEN = {
    "FR": (
        "Anselme Barnabé Célestin Donatien Eustache Firmin Hilaire Léonard",
        "Apolline Bertille Clémence Eulalie Hortense Léocadie Mélanie Zélie",
    ),
    "IE": (
        "Cormac Declan Fergus Killian Lorcan Phelim",
        "Aoife Brigid Deirdre Maeve Nuala Una",
    ),
    "NO": (
        "Asbjørn Eirik Halvard Sigurd Torbjørn Øystein",
        "Astrid Gudrun Ingeborg Ragnhild Solveig Åse",
    ),
    "PT": (
        "Baltasar Duarte Gonçalo Martim Tomé",
        "Benedita Constança Leonor Violante",
    ),
}
SURNAMES = {
    "FR": "Aubépinel Brisevent Chantebise Lormerai Quatrevignes Tisserel Vaudoré",
    "IE": "Dunmorrin Fennarty Glasheven Kilsharrow O'Farrowen",
    "NO": "Eldrevik Isfjelden Kvitnesdal Storvinter",
    "PT": "Alvorinhal Pedralmar Serrabranca Vinhedal",
}
# label, latitude and longitude when known; no place has a parent place.
PLACES = {
    "FR": [
        ("Valbrume, Haute-Vienne, Limousin, France", "45.71", "1.38"),
        ("Sainte-Orline, Corrèze, Limousin, France", "45.38", "1.92"),
        ("Pontvermeil, Creuse, Limousin, France", None, None),
    ],
    "IE": [
        ("Ballymorrin, County Clare, Munster, Irlande", "52.86", "-9.11"),
        ("Kilfarrowen, County Clare, Munster, Irlande", None, None),
    ],
    "NO": [
        ("Eldrevåg, Vestland, Norvège", "61.12", "5.41"),
        ("Isfjelden, Nordland, Norvège", "N67°16'30\"", "E14°24'0\""),
    ],
    "PT": [
        ("Vila Pedralmar, Alentejo, Portugal", "37.92", "-8.61"),
        ("Monte Alvorinhal, Alentejo, Portugal", None, None),
    ],
}
JOBS = ["Laboureur", "Meunier", "Tisserand", "Sabotier", "Maréchal-ferrant"]

# What some of them went through: number, type, day, place, and the words of the record.
LIVED = (
    (
        *(12, "Condamnation", "1946-05-14", "Eldrevåg, Vestland, Norvège"),
        "Trois ans de travaux forcés pour trahison : volontaire, membre du parti nazi"
        " norvégien de 1940 à 1945",
    ),
    (
        *(142, "Military Service", "1812", "Pontvermeil, Creuse, Limousin, France"),
        "Conscrit, campagne de Russie, blessé au passage de la Bérézina",
    ),
    (
        *(14, "Naufrage", "1934-03-09", "Vila Pedralmar, Alentejo, Portugal"),
        "Seul rescapé d’une barque de cinq hommes",
    ),
    (
        *(177, "Secours aux pauvres", "1847"),
        *("Kilfarrowen, County Clare, Munster, Irlande", "Pain et soupe, trois mois"),
    ),
)

# Where each face is in the group picture, in percent: left, top, right, bottom.
FACES = {8: (20, 22, 36, 46), 9: (46, 26, 61, 49), 4: (71, 44, 83, 63)}
# identifier: path, type, description. The file O0005 does not exist, on purpose.
PICTURES = {
    "O0000": ("portraits/hortense.jpg", "image/jpeg", "Portrait à la broche"),
    "O0001": ("photos/famille.jpg", "image/jpeg", "La famille devant la maison"),
    "O0002": ("cartes/valbrume.jpg", "image/jpeg", "Carte postale de Valbrume"),
    "O0003": ("actes/registre.png", "image/png", "Page de registre paroissial"),
    "O0004": ("actes/livret.pdf", "application/pdf", "Livret de famille"),
    "O0005": ("actes/acte_perdu.jpg", "image/jpeg", "Acte dont l'image manque"),
    "O0006": ("photos/noce.jpg", "image/jpeg", "La noce sort de l'église"),
    "O0007": ("divers/telegramme.png", "image/png", "Télégramme : bien arrivés"),
    "O0008": ("photos/moulin.jpg", "image/jpeg", "Photo du moulin, prise du pont"),
    "O0009": (
        "actes/contrat.png",
        "image/png",
        "Contrat de mariage passé devant le notaire de Sainte-Orline, avec la liste du"
        " trousseau, des outils du moulin et des deux prés du bord de l'eau",
    ),
    "O0010": ("portraits/chapeau.jpg", "image/jpeg", "Portrait au chapeau"),
    "O0011": ("actes/recensement.jpg", "image/jpeg", "Recensement, page double"),
}

LONG_NOTE = (
    """Souvenir recopié d'un cahier d'écolier.

« Le moulin tournait jour & nuit ; on disait <la grande roue> pour parler de lui. »
  - la grange a brûlé deux fois ;
  - le puits, jamais.

@ La suite est illisible. """
    + "On y devine encore le nom du village, et la date. " * 8
)


# As long as those of somebody who looked for years.
MILLER_NOTE = "\n\n".join(
    [
        "Voir https://demo.invalid/moulins (et non <b>l'ancien site</b>).",
        *(
            f"Registre {n} : rien sur le meunier avant {1895 + n}. La page suivante"
            " manque, et la table décennale ne donne qu'un prénom. Il faudrait revoir"
            " les minutes du notaire, puis la matrice du cadastre."
            for n in range(1, 13)
        ),
    ]
)


def pick(choices, *key):
    """The same choice at every run and with every version of Python."""
    return choices[crc32(repr(key).encode()) % len(choices)]


def generation(n):
    return n.bit_length()


def line(n):
    """The grandparent through whom this ancestor comes."""
    return n >> (generation(n) - 3)


def country(n):
    # The three foreign grandparents came to France, where their children were born.
    return LINES[line(n)][0] if generation(n) >= 3 else "FR"


def known(n):
    g = generation(n)
    if n in UNKNOWN:
        return False
    if g <= 5:
        return True
    if g > LINES[line(n)][1]:
        return False
    # The fathers' fathers always are; elsewhere the trail is lost now and then.
    first_of_line = line(n) << (g - 3)
    return n == first_of_line or crc32(b"%d" % n) % 100 < 58


def born(n):
    return BORN.get(n) or born(n // 2) - 24 - crc32(b"born%d" % n) % 13


def surname(n):
    if n in (1, 2):
        return "Valombre"
    if n == 18:
        return surname(16)
    return surname(n // 2) if n % 2 == 0 else pick(SURNAMES[country(n)].split(), n)


def place_of(n):
    return pick(PLACES[country(n)], "place", n)[0]


class Export:
    """The records of the file, with the identifiers Gramps would give them."""

    KINDS = {
        "event": ("events", "E"),
        "person": ("people", "I"),
        "family": ("families", "F"),
        "citation": ("citations", "C"),
        "source": ("sources", "S"),
        "placeobj": ("places", "P"),
        "object": ("objects", "O"),
        "repository": ("repositories", "R"),
        "note": ("notes", "N"),
    }

    def __init__(self):
        self.root = ET.Element("database", xmlns="http://gramps-project.org/xml/1.7.2/")
        header = ET.SubElement(self.root, "header")
        ET.SubElement(header, "created", date="2025-01-01", version="6.0.0")
        ET.SubElement(ET.SubElement(header, "researcher"), "resname").text = "Démo"
        ET.SubElement(header, "mediapath").text = "demo/media"
        self.tags = ET.SubElement(self.root, "tags")
        self.sections = {
            kind: ET.SubElement(self.root, section)
            for kind, (section, _) in self.KINDS.items()
        }
        self.registers = {}
        self.places = {}

    def add(self, kind, **attributes):
        section = self.sections[kind]
        gramps_id = f"{self.KINDS[kind][1]}{len(section):04}"
        handle = "_" + hashlib.sha256(gramps_id.encode()).hexdigest()[:26]
        record = ET.SubElement(section, kind, handle=handle, change=CHANGED)
        record.set("id", gramps_id)
        record.attrib.update(attributes)
        return record

    def note(self, text, kind="General", **attributes):
        note = self.add("note", type=kind, **attributes)
        ET.SubElement(note, "text").text = text
        return note

    def place(self, label):
        if label not in self.places:
            name, *_ = label.split(",")
            place = self.add("placeobj", type="Village")
            ET.SubElement(place, "ptitle").text = label
            ET.SubElement(place, "pname", value=name)
            for title, latitude, longitude in sum(PLACES.values(), []):
                if title == label and latitude:
                    ET.SubElement(place, "coord", long=longitude, lat=latitude)
            self.places[label] = place
        return self.places[label]

    def citation(self, label, page, confidence, when=None):
        """Cite the register of a place."""
        if label not in self.registers:
            source = self.add("source")
            title = f"Registres de {label.split(',')[0]}"
            ET.SubElement(source, "stitle").text = title
            ET.SubElement(source, "sauthor").text = "Paroisse puis mairie"
            self.registers[label] = source
        citation = self.add("citation")
        if when is not None:
            citation.append(when)
        ET.SubElement(citation, "page").text = page
        ET.SubElement(citation, "confidence").text = str(confidence)
        link(citation, "sourceref", self.registers[label])
        return citation

    def event(self, kind, when=None, label=None, description="", citation=None):
        event = self.add("event")
        ET.SubElement(event, "type").text = kind
        if when is not None:
            event.append(when)
        if label:
            link(event, "place", self.place(label))
        if description:
            ET.SubElement(event, "description").text = description
        if citation is not None:
            link(event, "citationref", citation)
        return event


def link(record, name, target, **attributes):
    return ET.SubElement(record, name, hlink=target.get("handle"), **attributes)


# The order the format wants inside each record.
DATES = "daterange datespan dateval datestr"
ORDER = {
    "event": f"type {DATES} place description attribute noteref citationref objref",
    "person": "gender name eventref objref address url childof parentin personref"
    " noteref citationref tagref",
    "family": "rel father mother eventref objref childref noteref citationref",
    "citation": f"{DATES} page confidence noteref objref srcattribute sourceref",
    "source": "stitle sauthor noteref objref srcattribute reporef",
    "placeobj": "ptitle pname coord objref",
    "object": f"file noteref {DATES} citationref",
    "repository": "rname type",
    "note": "text",
}


def day(year, *key, calendar=None, **attributes):
    val = f"{year:04}-{pick(range(1, 13), key):02}-{pick(range(1, 29), key, 1):02}"
    if calendar:
        attributes["cformat"] = calendar
    return ET.Element("dateval", val=val, **attributes)


def date_of(n, year, what):
    """A date as precise as the registers of that time and place allow."""
    where = country(n)
    if where == "FR" and 1793 <= year <= 1805:
        # The first three months of a republican year fall in the previous autumn.
        val = f"{year - 1791:04}-{pick(range(1, 4), n):02}-{pick(range(1, 31), n):02}"
        return ET.Element("dateval", val=val, cformat="French Republican")
    julian = (where == "IE" and year < 1752) or (where == "NO" and year < 1700)
    calendar = {"cformat": "Julian"} if julian else {}
    vague = pick(range(12), what, n) if generation(n) >= 5 else 11
    if vague < 3:
        kind = ("about", "before", "after")[vague]
        return ET.Element("dateval", val=f"{year:04}", type=kind, **calendar)
    if vague == 3:
        return ET.Element("dateval", val=f"{year:04}", quality="estimated", **calendar)
    if vague == 4:
        bounds = {"start": f"{year - 3:04}", "stop": f"{year + 2:04}"}
        return ET.Element("daterange", **bounds, **calendar)
    if vague == 5:
        return ET.Element("dateval", val=f"{year:04}-{pick(range(1, 13), n):02}")
    return day(year, what, n, calendar=calendar.get("cformat"))


def add_ancestor(export, n):
    """One person and what is known of their life."""
    where, birth = place_of(n), born(n)
    person = export.add("person")
    ET.SubElement(person, "gender").text = "F" if n % 2 and n > 1 else "M"
    name = ET.SubElement(person, "name", type="Birth Name")
    given = pick(GIVEN[country(n)][n % 2].split(), "given", n)
    ET.SubElement(name, "first").text = "Camille" if n == 1 else given
    ET.SubElement(name, "surname").text = surname(n)

    # Confidence 0 to 4 as Gramps has it; one record in six cites nothing.
    trust = pick([None, 0, 1, 2, 3, 4], "trust", n)
    citation = None
    if trust is not None:
        act = "Baptêmes" if birth < 1793 else "Naissances"
        page = f"{act} {birth}, vue {pick(range(2, 90), n)}"
        citation = export.citation(where, page, trust)
    kind = "Baptism" if birth < 1700 and n % 3 else "Birth"
    birthday = export.event(kind, date_of(n, birth, "birth"), where, "", citation)
    link(person, "eventref", birthday, role="Primary")

    if generation(n) > 3 or n == 6:
        # Some deaths were never found.
        if pick(range(5), "death", n) or n < 32:
            died = birth + 45 + pick(range(40), "died", n)
            death = export.event("Death", date_of(n, died, "death"), where)
            link(person, "eventref", death, role="Primary")
            if died < 1700:
                burial = export.event("Burial", date_of(n, died, "burial"), where)
                link(person, "eventref", burial, role="Primary")
        if n % 2 == 0 and pick(range(3), "job", n) == 0:
            job = export.event("Occupation", description=pick(JOBS, n))
            link(person, "eventref", job, role="Primary")
    return person


def add_family(export, father, mother, children, wedding=None, kind="Married"):
    family = export.add("family")
    ET.SubElement(family, "rel", type=kind)
    for role, parent in (("father", father), ("mother", mother)):
        if parent is not None:
            link(family, role, parent)
            link(parent, "parentin", family)
    if wedding is not None:
        link(family, "eventref", wedding, role="Family")
    for child in children:
        add_child(family, child)
    return family


def add_child(family, child, **relations):
    link(child, "childof", family)
    return link(family, "childref", child, **relations)


def add_person(export, gender, given=None, family_name=None):
    person = export.add("person")
    ET.SubElement(person, "gender").text = gender
    if given:
        name = ET.SubElement(person, "name", type="Birth Name")
        ET.SubElement(name, "first").text = given
        ET.SubElement(name, "surname").text = family_name
    return person


def add_ancestors(export):
    """Everybody from whom number 1 descends, and their families."""
    people, families, queue = {}, {}, [1]
    for n in queue:
        people[n] = add_ancestor(export, n)
        if n * 2 not in COUSINS and generation(n) < 14:
            queue += [p for p in (n * 2, n * 2 + 1) if known(p)]
    for n, person in people.items():
        father, mother = people.get(n * 2), people.get(n * 2 + 1)
        if n * 2 in COUSINS:
            add_child(families[COUSINS[n * 2] // 2], person)
        elif father is not None or mother is not None:
            wedding = None
            if father is not None and mother is not None:
                when = date_of(n * 2, born(n) - 1, "wedding")
                wedding = export.event("Marriage", when, place_of(n * 2 + 1))
            families[n] = add_family(export, father, mother, [person], wedding)
    return people, families


def add_special_cases(export, people, families):
    """What the chart alone does not contain, one case after the other."""
    # A picture per kind of record; the group picture says where each face is.
    pictures = {}
    for number, (path, mime, description) in PICTURES.items():
        pictures[number] = export.add("object")
        file = ET.SubElement(
            pictures[number], "file", src=path, mime=mime, description=description
        )
        if (MEDIA / path).exists():
            content = (MEDIA / path).read_bytes()
            file.set("checksum", hashlib.md5(content).hexdigest())  # noqa: S324
    for n, (x1, y1, x2, y2) in FACES.items():
        corners = {"corner1_x": x1, "corner1_y": y1, "corner2_x": x2, "corner2_y": y2}
        shown = link(people[n], "objref", pictures["O0001"])
        ET.SubElement(shown, "region", {k: str(v) for k, v in corners.items()})
    pictures["O0001"].append(ET.Element("dateval", val="1938", type="about"))
    link(families[4], "objref", pictures["O0001"])
    link(people[17], "objref", pictures["O0000"])
    link(export.places[PLACES["FR"][0][0]], "objref", pictures["O0002"])
    link(export.registers[PLACES["FR"][0][0]], "objref", pictures["O0003"])
    link(families[2], "objref", pictures["O0004"])
    livret = export.citation(
        PLACES["FR"][0][0], "Livret, page 2", 4, day(1960, "livret")
    )
    link(livret, "objref", pictures["O0004"])
    link(livret, "objref", pictures["O0005"])
    ET.SubElement(livret, "srcattribute", type="Cote", value="3 E 12/7")
    # The booklet names both parents: the link itself is cited, not only the birth.
    childref = families[2].find("childref")
    link(childref, "citationref", livret)
    link(families[2], "citationref", livret)
    link(pictures["O0004"], "citationref", livret)

    # An event alone does not say what a document is; these have a date of their own.
    feast = families[2].find("eventref").get("hlink")
    (feast,) = (e for e in export.sections["event"] if e.get("handle") == feast)
    link(feast, "objref", pictures["O0006"])
    link(people[10], "objref", pictures["O0007"])
    link(export.places[PLACES["FR"][0][0]], "objref", pictures["O0008"])
    link(families[8], "objref", pictures["O0009"])
    link(people[16], "objref", pictures["O0010"])
    pictures["O0008"].append(ET.Element("dateval", val="1936-08-02"))
    pictures["O0009"].append(ET.Element("dateval", val="1899-10-14"))
    pictures["O0010"].append(ET.Element("dateval", val="1895", type="before"))

    # A source kept somewhere, under a call number.
    archives = export.add("repository")
    ET.SubElement(archives, "rname").text = "Archives de Valbrume"
    ET.SubElement(archives, "type").text = "Archive"
    register = export.registers[PLACES["FR"][0][0]]
    link(register, "reporef", archives, callno="3 E 12", medium="Book")

    # Notes on a person, a family, an event, a source, a citation and a picture.
    mill = export.note(LONG_NOTE, "Transcript", format="1")
    for record in (people[8], families[8], register, livret, pictures["O0002"]):
        link(record, "noteref", mill)
    private = export.note("À ne montrer à personne.", "Research", priv="1")
    link(people[2], "noteref", private)

    # Several names: married, nickname and call name, two surnames, a prefix.
    call = ET.Element("call")
    call.text = "Lili"
    people[3].find("name").insert(1, call)
    married = ET.SubElement(people[3], "name", alt="1", type="Married Name")
    ET.SubElement(married, "first").text = people[3].findtext("name/first")
    ET.SubElement(married, "surname").text = surname(2)
    link(married, "citationref", livret)
    double = people[7].find("name")
    double.find("surname").set("connector", "e")
    ET.SubElement(double, "surname", prim="0").text = "Vinhedal"
    ET.SubElement(double, "nick").text = "A Moleira"
    farm = people[24].find("name")
    farm.find("surname").set("prim", "0")
    ET.SubElement(farm, "surname", derivation="Patronymic").text = "Halvardsen"
    people[16].find("name/surname").set("prefix", "de")
    spelling = ET.SubElement(people[16], "name", alt="1", type="Also Known As")
    ET.SubElement(spelling, "first").text = people[16].findtext("name/first")
    ET.SubElement(spelling, "surname").text = "Vallombre"

    # Around number 1: a brother, an adopted sister, and a first marriage.
    brother = add_person(export, "M", "Firmin", surname(1))
    link(brother, "eventref", export.event("Birth", day(1995, "brother")))
    add_child(families[1], brother)
    sister = add_person(export, "F", "Zélie", surname(1))
    adoption = export.event("Adopted", day(2001, "sister"))
    link(sister, "eventref", adoption, role="Primary")
    add_child(families[1], sister, mrel="Adopted", frel="Adopted")
    first_wife = add_person(export, "F", "Mélanie", "Lormerai")
    half_brother = add_person(export, "M", "Hilaire", surname(1))
    divorce = export.event("Divorce", day(1988, "divorce"))
    add_family(export, people[2], first_wife, [half_brother], divorce, "Unmarried")

    # Two orphans whose parents are both unknown, and somebody known by nothing.
    orphans = [
        add_person(export, "F", "Clémence", "Aubépinel"),
        add_person(export, "U", "Anselme", "Aubépinel"),
    ]
    add_family(export, None, None, orphans, kind="Unknown")
    add_person(export, "U")

    # A date that cannot be: dead before being born. And one that is only a text.
    mistake = add_person(export, "M", "Eustache", "Brisevent")
    before = export.event("Death", ET.Element("dateval", val="1799-05-02"))
    after = export.event("Birth", ET.Element("dateval", val="1811-02-20"))
    saint = export.event("Burial", ET.Element("datestr", val="à la Saint-Jean"))
    for event in (after, before, saint):
        link(mistake, "eventref", event, role="Primary")

    # Years that began on 25 March, a span, a calculated date, an event of our own.
    irish = people[10]
    lent = {"cformat": "Julian", "dualdated": "1", "newyear": "Mar25"}
    old_style = ET.Element("dateval", val="1745-02-11", **lent)
    ancestor = min((n for n in people if country(n) == "IE"), key=born)
    will = export.event("Will", old_style, PLACES["IE"][0][0])
    ET.SubElement(will, "attribute", type="Témoin", value="Le bedeau")
    link(will, "noteref", export.note("Testament lu à voix haute.", "Event Note"))
    link(will, "objref", pictures["O0003"])
    link(people[ancestor], "eventref", will, role="Primary")
    span = ET.Element("datespan", start="1922-04", stop="1934")
    lived = export.event("Residence", span, PLACES["FR"][1][0])
    link(irish, "eventref", lived, role="Primary")
    age = ET.Element("dateval", val="1921", quality="calculated")
    crossing = export.event("Traversée", age, description="Arrivée par bateau")
    link(irish, "eventref", crossing, role="Primary")

    # What geneacine has no place for: an address, a link, an association, a tag.
    address = ET.SubElement(people[4], "address")
    ET.SubElement(address, "street").text = "1 chemin du Moulin"
    ET.SubElement(people[4], "url", type="Web Home", href="https://demo.invalid/")
    link(people[4], "personref", people[9], rel="Filleul")
    tag = ET.SubElement(export.tags, "tag", name="À revoir", color="#ef5350")
    tag.attrib.update(handle="_tag0", priority="0", change=CHANGED)
    link(mistake, "tagref", tag)

    # A miller about whom much is known, some of it twice and not alike.
    miller = people[8]
    other = export.event("Birth", ET.Element("dateval", val="1898"), PLACES["FR"][2][0])
    link(miller, "eventref", other, role="Primary")
    census = export.add("source")
    ET.SubElement(census, "stitle").text = "Recensements de Valbrume"
    for kind, value in (
        ("Adresse", "https://demo.invalid/recensements?page=12"),
        ("Autre adresse", "javascript:alert('non')"),
    ):
        ET.SubElement(census, "srcattribute", type=kind, value=value)
    page = export.add("citation")
    ET.SubElement(page, "page").text = "1936, page 12, ménage 31"
    ET.SubElement(page, "confidence").text = "3"
    link(page, "sourceref", census)
    link(page, "objref", pictures["O0003"])
    link(page, "objref", pictures["O0011"])
    at_mill = export.event(
        "Census", ET.Element("dateval", val="1936"), PLACES["FR"][0][0]
    )
    ET.SubElement(at_mill, "description").text = "Meunier, avec six personnes au moulin"
    link(at_mill, "citationref", page)
    link(at_mill, "objref", pictures["O0004"])
    link(miller, "eventref", at_mill, role="Primary")
    link(people[4], "eventref", at_mill, role="Resident")
    link(miller, "noteref", export.note(MILLER_NOTE, "Research"))
    # He attended the wedding of the parents of number 5.
    wedding = families[5].find("eventref").get("hlink")
    ET.SubElement(miller, "eventref", hlink=wedding, role="Witness")

    # Names with their other spellings, or not known at all.
    add_person(export, "M", "Duarte", "Pedralmar (ou Pedralmare, Pedra-Mar)")
    nobody = add_person(export, "F", "?", "?")
    son = add_person(export, "M", "Anselme", surname(8))
    add_family(export, miller, nobody, [son], kind="Unknown")

    # What is not in every life, the gravest included: it is told like the rest.
    for n, kind, when, label, said in LIVED:
        source = export.citation(label, f"pièce de {when[:4]}", 4)
        event = export.event(kind, ET.Element("dateval", val=when), label, said, source)
        link(people[n], "eventref", event, role="Primary")


def build():
    export = Export()
    people, families = add_ancestors(export)
    add_special_cases(export, people, families)
    export.sections["person"].set("home", people[1].get("handle"))
    for section in export.sections.values():
        for record in section:
            order = ORDER[record.tag].split()
            record[:] = sorted(record, key=lambda part: order.index(part.tag))
    ET.indent(export.root)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE database PUBLIC "-//Gramps//DTD Gramps XML 1.7.2//EN"\n'
        '"http://gramps-project.org/xml/1.7.2/grampsxml.dtd">\n'
        + ET.tostring(export.root, encoding="unicode")
        + "\n"
    ).encode()


if __name__ == "__main__":
    FAMILY.write_bytes(gzip.compress(build(), mtime=0))
