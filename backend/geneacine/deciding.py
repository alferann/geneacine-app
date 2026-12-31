"""What stays of a proposal once it was read again, and what the user is told of it.

Two models that agree are no proof: a link only goes in as it was proposed when the
reader confirms it, with words that are really in what it had copied, and that name the
parent. The same control as for the extract of a record says whether they do. If not, it
is a lead. A fact that is not confirmed is left out, and with it all that only served
to say it.

What is confirmed only keeps the records where the reader found it, with an extract that
is really in them. What only a web page says is `probable` at best: it is not a record.
"""

import copy
import re
import sqlite3

from . import kinds
from .ancestry import LONGEST, short
from .asking import TEXT
from .kinship import find_path
from .proposal import MOST, NAMED, NAMES_OF, SHAPES, SIDES, names_one, split_name
from .reading import HYPHENATED, LONGEST_TEXT, Mask, mask_for_searches, words
from .spelling import INVISIBLE

# The fields of a lot that name something else of it, and where that is.
CITES = dict.fromkeys(("personne", "couple", "enfant", "parent"), "personnes")
CITES |= {"lieu": "lieux", "acte": "actes", "actes": "actes"}
ROLES = {"pere": "père proposé", "mere": "mère proposée"}
# As the user reads them, when it is not how a lot writes them.
KINDS = {
    "bapteme": "baptême",
    "contrat_mariage": "contrat de mariage",
    "deces": "décès",
    "emigration": "émigration",
    "metier": "métier",
    "residence": "résidence",
    "service_militaire": "service militaire",
}
WHY = {
    "contredit": "la relecture y lit autre chose",
    "insuffisant": "la pièce relue ne suffit pas",
    "sans_piece": "le relecteur n’a aucune pièce à lire",
    "masque": "une personne confidentielle y est nommée",
}
# Of act, those that the tree has facts for.
ACTS = {word for word, kind in kinds.KINDS.items() if kind.facts}
# What a quotation leaves out.
CUT = re.compile(r"\[?(?:…|\.{3})\]?")
NOTHING_NEW = "Aucune filiation ni aucun fait nouveau."
LABELS = ("point, noté probable", "points, notés probables")
LEFT = (
    "acte cité, laissé de côté : non confirmé",
    "actes cités, laissés de côté : non confirmés",
)
# The labels that a web page does not lower: `recit` and `candidat` say less.
SURE = {"prouve": 2, "connu": 2, "probable": 1}
# How sure a record can be, from 0 to 4, when only the searcher read it.
UNREAD = 1
# Of what was not confirmed, in one report.
SHOWN = 20


def decide(
    tree: sqlite3.Connection,
    said: dict,
    opinions: dict[str, dict],
    copied: dict[int, dict],
    about: str | None = None,
) -> tuple[dict, str]:
    """The lot to write, empty when nothing is left of it, and the report.

    `opinions` and `copied` are what asking.judge() and asking.transcribe() said, and
    the search was `about` somebody of the tree, unless its lot says otherwise. Of
    somebody new, something has to be confirmed: they do not go in otherwise, even as
    leads."""
    mask = mask_for_searches(tree)
    lot, before = copy.deepcopy(said), _cited(said)
    people, acts = lot.get("personnes") or {}, lot.get("actes") or {}
    links, facts, confirmed, wanted, doubtful, told = [], [], [0, 0], {}, set(), []
    # What the reader found in each record, and the records that nothing was found in.
    found, unread = {}, set()

    def judge(
        key: str, one: dict, parent: str | None = None
    ) -> tuple[str | None, dict]:
        """Why it is not confirmed, or what of it is."""
        readings, texts = _read_again(acts, one, copied)
        names = parent and _names_of(tree, lot, parent)
        why, kept, passage = _doubt(opinions[key], texts, names)
        if why:
            return why, one
        if all(readings[name].get("nature") == TEXT for name in kept):
            said = one["preuve"]
            one = one | {"preuve": "probable" if said == "prouve" else said}
            if _is_better(tree, one, people):
                return "seule une page le dit, pas l’acte lui-même", one
            if said == "prouve":
                pages.append(key)
        for name in kept:
            found.setdefault(name, []).append(passage)
        return None, one | {"actes": kept}

    pages: list[str] = []

    def tell(key: str, who: list[str], what: str, how: str, why: str) -> None:
        """Nobody confidential is named, neither by us nor by the reader."""
        known = [people[name]["numero"] for name in who if "numero" in people[name]]
        names = [_name(mask, people[name]) for name in who]
        about = what.format(*names)
        if mask.names_masked(about, *known):
            about = "Une filiation" if key.startswith("filiations") else "Un fait"
        reason = " ".join(opinions[key]["raison"].split())
        if reason and not mask.names_masked(reason, *known):
            why += f" (« {short(reason)} »)"
        told.append(f"{about[0].upper()}{about[1:]} : {how}, {why}.")
        doubtful.update(who)

    judged, sure, unsure = {}, set(), set()
    for section in ("filiations", "faits"):
        for at, one in enumerate(lot.get(section) or ()):
            key, who = f"{section}[{at}]", _those_of(one)
            # What was already proposed as a lead needs nobody to confirm it.
            if section == "filiations" and one["preuve"] == "candidat":
                judged[key] = None, one
            else:
                judged[key] = judge(key, one, who[0] if "parent" in one else None)
            (unsure if judged[key][0] else sure).update(who)
    nobody = {name for name in unsure - sure if "numero" not in people[name]}

    for at, one in enumerate(lot.get("filiations") or ()):
        key, who = f"filiations[{at}]", _those_of(one)
        what = f"{{1}}, {ROLES[one['comme']]} {{0}}"
        why, kept = judged[key]
        if why and opinions[key]["avis"] == "sans_piece":
            wanted = dict.fromkeys(map(_called, one["actes"]), who[1]) | wanted
        if why is None and one["preuve"] != "candidat":
            confirmed[0] += 1
            unread |= {*map(_called, one["actes"])} - {*kept["actes"]}
            wanted |= dict.fromkeys(unread - wanted.keys(), who[1])
            one = kept
        elif not nobody.isdisjoint(who):
            tell(key, who, what, "pas gardé, même comme piste", why)
            continue
        elif why and ("remplace" in one or _is_linked(tree, *(people[n] for n in who))):
            tell(key, who, what, "rien ne change dans l’arbre", why)
            continue
        elif why:
            one = one | {"preuve": "candidat"}
            tell(key, who, what, "gardé comme piste", why)
        links.append(one)
    for at, one in enumerate(lot.get("faits") or ()):
        key, who = f"faits[{at}]", _those_of(one)
        why, kept = judged[key]
        if why:
            if opinions[key]["avis"] == "sans_piece":
                wanted = dict.fromkeys(map(_called, one["actes"]), who[0]) | wanted
            kind = KINDS.get(one["type"], one["type"]).replace("{", "").replace("}", "")
            tell(
                key, who, f"{kind} ({' et '.join(['{}'] * len(who))})", "pas écrit", why
            )
        else:
            confirmed[1] += 1
            unread |= {*map(_called, one["actes"])} - {*kept["actes"]}
            wanted |= dict.fromkeys(unread - wanted.keys(), who[0])
            facts.append(kept)
    lot |= {"filiations": links, "faits": facts}
    for one in people.values():
        if "actes" in one and (
            kept := [n for n in one["actes"] if _called(n) in found]
        ):
            one["actes"] = kept
    for name, act in acts.items():
        if "numero" in act:
            # Others of the tree already rely on it.
            act.pop("cote", None)
        if name not in found:
            # Nobody else read it: it can still say how a name is written.
            if "numero" not in act:
                act["confiance"] = min(act.get("confiance") or UNREAD, UNREAD)
            else:
                for field in ("extrait", "adresse", "piece"):
                    act.pop(field, None)
            continue
        extract = act.get("extrait") or ""
        if not _is_in(extract, copied[act["piece"]]["texte"]):
            extract = ""
        more = [one for one in dict.fromkeys(found[name]) if not _is_in(one, extract)]
        text = " ; ".join(filter(None, [extract, *more]))
        act["extrait"] = text if len(text) <= LONGEST_TEXT else more[0][:LONGEST_TEXT]
    for section in ("noms", "notes"):
        rows = lot.get(section) or ()
        lot[section] = [one for one in rows if _about(one) not in nobody]
    # It explains two dates, and one of them may have gone.
    rows = lot.get("contradictions") or ()
    lot["contradictions"] = [one for one in rows if _about(one) not in doubtful]
    for one in (*(lot.get("recherches") or ()), *(lot.get("attentes") or ())):
        if _about(one) in nobody:
            # It would be read as about the one of the search.
            for field in ("personne", "sorte", "trouve"):
                one.pop(field, None)
    # Of the acts that a fact of the tree can prove, one that is not confirmed was not
    # found: its site can be looked at again. The others are only told by the search.
    whose = {name: one.get("numero", name) for name, one in people.items()}
    proved = [one for one in links if one["preuve"] != "candidat"] + facts
    seen = {whose[name] for one in proved for name in _those_of(one)}
    for one in lot.get("recherches") or ():
        name = _about(one)
        if (whose[name] if name else about) not in seen and (
            one.get("sorte") in ACTS and one.get("trouve")
        ):
            one["trouve"] = False
    _leave_out(lot, before)
    _ask_for_records(lot, said, wanted)
    if not any(lot.get(name) for name in SHAPES if name != "personnes") and all(
        "numero" in one for one in people.values()
    ):
        lot = {}
    if pages:
        told.insert(
            0, f"Lu sur une page, pas sur un acte : {_count(len(pages), *LABELS)}."
        )
    if left := unread - found.keys():
        told.append(f"{_count(len(left), *LEFT)} par la relecture.")
    return lot, _report(said, confirmed, links, told)


def _called(name: str) -> str:
    """As a lot reads the name that it gave to something."""
    return " ".join(name.split())


def _about(one: dict) -> str | None:
    return _called(one["personne"]) if "personne" in one else None


def _those_of(one: dict) -> list[str]:
    """Of a filiation, the parent first. Of a fact, somebody or a couple."""
    if "parent" in one:
        return [_called(one["parent"]), _called(one["enfant"])]
    return [*map(_called, [one["personne"]] if "personne" in one else one["couple"])]


def decide_kinship(
    tree: sqlite3.Connection,
    said: dict,
    opinions: dict[str, dict],
    copied: dict[int, dict],
    addresses: dict[str, str],
) -> tuple[dict | None, str]:
    """The path to somebody known, as kinship.py keeps it, and the report. One link that
    is not confirmed, and nothing is left of it: half of a path leads nowhere.

    What is told by a genealogy that somebody published is `probable` at best. The
    searcher, the reader and what the piece is can each say that it is one."""
    lot, name = said["lot"], said["connu"]
    people, acts, mask = lot["personnes"], lot["actes"], mask_for_searches(tree)
    start, path = find_path(lot, name)
    (known,) = lot["faits"]
    published = []

    def judge(key: str, one: dict, named: str) -> tuple[str | None, dict]:
        readings, texts = _read_again(acts, one, copied)
        names = _names_of(tree, lot, named)
        why, kept, passage = _doubt(opinions[key], texts, names)
        if why:
            return why, {}
        copy = opinions[key]["publie"] or all(
            readings[act].get("nature") == TEXT for act in kept
        )
        if copy and key.startswith("filiations"):
            published.append(key)
        act = acts[kept[0]]
        source = {"title": act["source"]["titre"], "page": act["page"]}
        source |= {"address": addresses[kept[0]], "passage": passage[:LONGEST]}
        sure = one["preuve"] == "prouve" and not copy
        return None, {"proof": "prouve" if sure else "probable", "source": source}

    whole = f"{_name(mask, people[name])}, {known['description']}"
    if mask.names_masked(whole, start):
        whole = "une personne connue"
    why, who = judge("faits[0]", known, name)
    if why:
        return None, f"Parenté non gardée avec {whole} : pour cette personne, {why}."
    steps = []
    for one in path:
        link = lot["filiations"][one.link]
        why, worth = judge(f"filiations[{one.link}]", link, _called(link["parent"]))
        if why:
            at = f"maillon {len(steps) + 1} sur {len(path)} après l’arbre"
            return None, f"Parenté non gardée avec {whole} : {at}, {why}."
        step = {"name": _name(mask, people[one.name]), "up": one.up}
        steps.append(step | {"role": SIDES[link["comme"]]} | worth)
    who |= {"name": steps[-1]["name"], "for": known["description"]}
    found = {"from": start, "steps": steps, "known": who, "published": bool(published)}
    return found, f"Parenté gardée comme piste, hors de l’arbre : {whole}."


# Whether it is confirmed


def _read_again(
    acts: dict[str, dict], one: dict, copied: dict[int, dict]
) -> tuple[dict[str, dict], dict[str, tuple[int, str]]]:
    """What was copied of the pieces of its records, and the text of those that can be
    read."""
    readings = {
        name: copied[acts[name]["piece"]]
        for name in map(_called, one["actes"])
        if acts[name].get("piece") in copied
    }
    texts = {
        name: (acts[name]["piece"], said["texte"])
        for name, said in readings.items()
        if said["lisible"]
    }
    return readings, texts


def _doubt(
    opinion: dict, readings: dict[str, tuple[int, str]], names: list | None
) -> tuple[str | None, list[str], str]:
    """Why, or in which records, and the words that say it."""
    if opinion["avis"] != "confirme":
        return WHY[opinion["avis"]], [], ""
    if not readings:
        return "la relecture ne donne aucune pièce lisible", [], ""
    passage = opinion["passage"]
    parts = [part for part in CUT.split(passage) if words(part)]
    # In one part: a first name here and a surname there are not somebody.
    if (
        parts
        and names is not None
        and not any(names_one(one, names) for part in parts for one in _join(part))
    ):
        return "les mots que la relecture cite ne nomment pas ce parent", [], ""
    # The whole quotation must occur in order, without joining separate records.
    kept = [
        name
        for name, (piece, reading) in readings.items()
        if piece in opinion["pieces"] and _is_in(passage, reading)
    ]
    if not parts or not kept:
        return "les mots que la relecture cite ne sont pas dans la pièce", [], ""
    ways = [_called(way) for way in _join(passage)]
    named = [way for way in ways if names is None or names_one(way, names)]
    return None, kept, (named or ways)[0]


def _join(text: str) -> tuple[str, str]:
    """As it is, and with the words that are cut at the end of a line made whole: either
    can be right, a first name can have a hyphen there. Nothing in it that hides."""

    def clean(said: str) -> str:
        said = INVISIBLE.sub("", said)
        return "".join(one for one in said if one.isprintable() or one.isspace())

    return clean(text), clean(HYPHENATED.sub("", text))


def _is_in(part: str, reading: str) -> bool:
    """Word for word, whatever the capitals."""

    def ways(text: str) -> set[str]:
        return {f" {' '.join(words(one))} " for one in _join(text)}

    # COPY asks for a blank line between records on the same page.
    quoted = ways(part)
    return any(
        one in other
        for record in re.split(r"\n\s*\n", reading)
        for other in ways(record)
        for one in quoted
    )


def _names_of(tree: sqlite3.Connection, lot: dict, person: str) -> list[tuple]:
    """Those of the tree, and those that the lot gives."""
    said = lot["personnes"][person]
    found = [split_name(*row) for row in tree.execute(NAMES_OF, (said.get("numero"),))]
    more = [one for one in lot.get("noms") or () if _about(one) == person]
    for one in (said, *more):
        name = [one.get(part) or "" for part in ("prenoms", "particule", "nom")]
        if any(name):
            found.append(split_name(name[0], "", *name[1:]))
    return found


def _is_better(tree: sqlite3.Connection, one: dict, people: dict) -> bool:
    """Whether the tree already has it with a better label, that it would lower."""
    if "parent" in one:
        child, parent = (
            people[_called(one[role])].get("numero") for role in ("enfant", "parent")
        )
        rows = tree.execute(
            "SELECT iif(father = ?2, father_proof, mother_proof) FROM child"
            " JOIN family ON family.id = family WHERE person = ?1"
            " AND ?2 IN (father, mother)",
            (child, parent),
        )
    else:
        rows = tree.execute("SELECT proof FROM event WHERE id = ?", (one.get("fait"),))
    return any(SURE.get(row[0], 0) > SURE.get(one["preuve"], 0) for row in rows)


def _is_linked(tree: sqlite3.Connection, parent: dict, child: dict) -> bool:
    return bool(
        tree.execute(
            "SELECT 1 FROM child JOIN family ON family.id = family"
            " WHERE person = ? AND ? IN (father, mother)",
            (child.get("numero"), parent.get("numero")),
        ).fetchone()
    )


# What goes with it


def _cited(lot: dict) -> dict[str, set[str]]:
    """What is named by something else, by section. What a record says itself of whom it
    is about (`concerne`) does not count."""
    found = {section: set() for section in NAMED}
    for section in SHAPES:
        rows = lot.get(section) or ()
        for one in rows.values() if isinstance(rows, dict) else rows:
            for field in CITES.keys() & one.keys():
                names = one[field] if isinstance(one[field], list) else [one[field]]
                found[CITES[field]] |= {*map(_called, names)}
    return found


def _leave_out(lot: dict, before: dict[str, set[str]]) -> None:
    """What nothing names any more, and then what only that named. Somebody of the tree
    can stay: it only says who they are."""

    def lost(section: str, name: str, now: dict[str, set[str]]) -> bool:
        one = lot[section][name]
        if name in now[section] or section == "personnes" and "numero" in one:
            return False
        return name in before[section] or one.get("concerne") == []

    while gone := [
        (section, name)
        for now in [_cited(lot)]
        for section in NAMED
        for name in lot.get(section) or ()
        if lost(section, name, now)
    ]:
        for section, name in gone:
            del lot[section][name]
        for act in (lot.get("actes") or {}).values():
            if "concerne" in act:
                there = lot.get("personnes") or {}
                act["concerne"] = [n for n in act["concerne"] if _called(n) in there]
    for act in (lot.get("actes") or {}).values():
        if act.get("concerne") == []:
            del act["concerne"]


def _ask_for_records(lot: dict, said: dict, wanted: dict[str, str]) -> None:
    """What nobody could read again, the user may be able to download."""
    asked = [*(lot.get("attentes") or ())]
    there = {one.get("adresse") for one in asked} - {None}
    for name, person in wanted.items():
        act = said["actes"][name]
        known = "piece" in act or "numero" in act or act.get("adresse") in there
        if known or len(asked) >= MOST:
            continue
        text = _called(f"{act['source']['titre']}, {act['page']}")
        one = {"genre": "acte", "quoi": f"À télécharger : {text}"[:LONGEST]}
        if person in (lot.get("personnes") or {}):
            one["personne"] = person
        if "adresse" in act:
            one["adresse"] = act["adresse"]
        asked.append(one)
    lot["attentes"] = asked


# What the user reads


def _name(mask: Mask, person: dict) -> str:
    if key := person.get("numero"):
        return mask.who(key).get("nom") or "une personne sans nom"
    parts = (person.get(part) for part in ("prenoms", "particule", "nom"))
    return _called(" ".join(filter(None, parts)))


def _count(number: int, one: str, several: str) -> str:
    return f"{number} {one if number < 2 else several}"


def _report(said: dict, confirmed: list[int], links: list[dict], told: list) -> str:
    found = []
    if any(confirmed):
        parts = [
            _count(number, one, several)
            for number, one, several in zip(
                confirmed, ("filiation", "fait"), ("filiations", "faits"), strict=True
            )
            if number
        ]
        found.append(f"Confirmé par la relecture : {', '.join(parts)}.")
    elif not said.get("filiations") and not said.get("faits"):
        found.append(NOTHING_NEW)
    if leads := sum(one["preuve"] == "candidat" for one in links):
        found.append(f"Gardé comme piste : {_count(leads, 'filiation', 'filiations')}.")
    found += told[:SHOWN]
    if len(told) > SHOWN:
        found.append(f"Et {len(told) - SHOWN} autres points non confirmés.")
    searches = said.get("recherches") or ()
    answered = [one["a_repondu"] for one in searches if not one.get("trouve")]
    if empty := sum(answered):
        found.append(f"Cherché sans résultat : {_count(empty, 'endroit', 'endroits')}.")
    if silent := len(answered) - sum(answered):
        sites = _count(silent, "site n’a", "sites n’ont")
        found.append(f"{sites} pas répondu, ce n’est pas « rien trouvé ».")
    return " ".join(found)
