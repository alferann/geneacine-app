"""The `geneacine` command. Its user reads French."""

import argparse
import json
import signal
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path

from . import proposal, reading
from .application import open_application
from .bin import tidy
from .documents import find, is_added, is_here, locate, media_folder
from .finds import IMPORTS, is_research
from .gramps import KINDS, BadFile
from .importing import Report, check_gedcom, import_gedcom, import_gramps
from .password import choose_password
from .records import COLUMNS
from .tree import (
    BadCopy,
    LoopError,
    attach_copy,
    data_folder,
    go_back,
    list_copies,
    open_to_read,
    open_tree,
)

SHOWN = 10
NOT_SHOWN = "cette commande montre des noms, la lancer dans un terminal"
SEARCH = {"chercher", "lire", "lieux", "journal", "lot"}
NAMES = {
    "person": "Personnes",
    "family": "Familles",
    "event": "Événements",
    "place": "Lieux",
    "source": "Sources",
    "citation": "Citations",
    "note": "Notes",
    "media": "Documents",
    "repository": "Dépôts d'archives",
}
KEPT = {
    "address": "adresses",
    "attribute": "attributs qui citent une source ou une note",
    "bookmarks": "signets",
    "cause": "causes d'un événement",
    "childof": "ordre des familles d'un enfant",
    "coord": "coordonnées illisibles",
    "display": "façons d'afficher un nom",
    "eventref": "détails du lien avec un événement",
    "familynick": "surnoms de famille",
    "group": "noms de regroupement",
    "header": "en-tête du fichier (auteur, dossier des images)",
    "lds_ord": "ordonnances mormones",
    "location": "adresses anciennes d'un lieu",
    "namemaps": "regroupements de noms",
    "objref": "détails du lien avec un document",
    "parentin": "ordre des familles d'un parent",
    "personref": "liens entre personnes (parrain, témoin...)",
    "placeref": "lieux qui contiennent un lieu",
    "priv": "marques confidentielles sur un nom",
    "sort": "façons de trier un nom",
    "style": "mises en forme d'une note",
    "surname": "noms de famille composés, en détail",
    "tagref": "étiquettes posées sur une fiche",
    "tags": "liste des étiquettes",
    "url": "liens internet",
}
PROBLEMS = {
    "impossible_date": "Dates impossibles, gardées telles quelles",
    "unreadable_date": "Dates illisibles, gardées comme un texte",
    "coordinates": "Coordonnées illisibles",
    "region": "Cadrages illisibles sur une image",
    "dangling": "Liens vers une fiche absente, gardés à part",
    "twice": "Enfants inscrits deux fois dans une famille, gardés une fois",
    "no_country": "Lieux sans pays reconnu dans leur nom",
    "private": "Fiches entièrement confidentielles car un détail l'est",
    "name_differs": "Noms dont la ligne entière dit plus que les morceaux",
    "renumbered": "Numéros illisibles, changés",
    "empty_death": "Décès notés sans rien d'autre, gardés comme candidats",
}
# What the tree itself shows once the file is in.
CHECKS = {
    "Événements sans date": "SELECT id FROM event WHERE date IS NULL",
    "Événements dont la date n'est qu'un texte": (
        "SELECT id FROM event WHERE date ->> 'kind' = 'text'"
    ),
    "Événements dans un calendrier non converti": (
        "SELECT id FROM event WHERE date ->> 'calendar' NOT IN ('julian', 'republican')"
    ),
    "Événements dans le futur": "SELECT id FROM event WHERE date_min > date('now')",
    "Personnes mortes avant d'être nées": """
        SELECT DISTINCT born.person FROM participant born
        JOIN participant died ON died.person = born.person
        JOIN event birth ON birth.id = born.event
        JOIN event death ON death.id = died.event
        WHERE born.role = 'Primary' AND died.role = 'Primary'
        AND birth.type = 'Birth' AND death.type IN ('Death', 'Burial', 'Cremation')
        AND birth.date_min > death.date_max""",
}
# What going back to a copy changes: a key, then what is compared.
LINK = "SELECT person || ' ' || {0}, {0}_proof FROM {{0}}.child JOIN {{0}}.family"
LINK += " ON family.id = child.family WHERE {0} IS NOT NULL"
COMPARED = {
    "Personnes": (
        "SELECT id, sex, (SELECT group_concat(concat_ws(' ', nullif(given, ''),"
        " nullif(prefix, ''), nullif(surname, '')), ' ou ' ORDER BY position, id)"
        " FROM {0}.name WHERE person = person.id), private FROM {0}.person",
    ),
    "Faits": ("SELECT * FROM {0}.event",),
    "Liens enfant-parent": (LINK.format("father"), LINK.format("mother")),
    "Le reste (couples, actes, lieux, documents, notes...)": tuple(
        f"SELECT '{table}' || id, * FROM {{0}}.{table}"  # noqa: S608
        for table in COLUMNS
        if table not in ("person", "name", "event", "child")
    ),
}


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="geneacine", description="L'arbre familial.")
    commands = parser.add_subparsers(required=True, metavar="commande")
    command = commands.add_parser(
        "importer",
        help="ranger un export .gramps dans l'arbre, ou relire un .ged dans un vide",
    )
    command.add_argument("fichier", type=Path, help="le fichier, jamais modifié")
    command.set_defaults(run=lambda chosen, data: _import(chosen.fichier, data))
    command = commands.add_parser(
        "verifier", help="relire l'arbre écrit en GEDCOM et comparer, sans rien changer"
    )
    command.set_defaults(run=lambda _, data: _check(data))
    command = commands.add_parser(
        "revenir",
        help="lister les copies de l'arbre, ou remettre l'une d'elles en place",
        description="Sans copie, les liste. Avec une copie, dit ce qui changerait ;"
        " --ecrire la remet en place, et garde l'arbre actuel comme une copie."
        " Seulement dans un terminal : la réponse montre des noms.",
    )
    command.add_argument("copie", nargs="?", help="son nom, comme la liste le donne")
    command.add_argument("--ecrire", action="store_true", help="sinon, rien ne change")
    command.set_defaults(run=lambda chosen, data: _go_back(data, **vars(chosen)))
    command = commands.add_parser(
        "reprendre",
        help="copier à côté de l'arbre ce que l'ancien dossier de recherche contient",
        description="Dit ce qui serait repris : les documents, les notes et les"
        " questions encore ouvertes. --ecrire le fait, puis dit si l'arbre dépend"
        " encore de ce dossier, qui n'est jamais modifié. Relancée, elle ne reprend que"
        " ce qui est nouveau ou changé. Seulement dans un terminal : la réponse montre"
        " des noms.",
    )
    command.add_argument("dossier", type=Path, help="l'ancien dossier, seulement lu")
    command.add_argument("--ecrire", action="store_true", help="sinon, rien ne change")
    command.set_defaults(run=lambda chosen, data: _take_over(data, **vars(chosen)))
    command = commands.add_parser(
        "mot-de-passe",
        help="choisir ou remplacer le mot de passe, et déconnecter tous les appareils",
    )
    command.set_defaults(run=lambda _, data: choose_password(data))
    command = commands.add_parser(
        "travailler",
        help="lire une page d'un document, trier des événements de l'arbre, ou faire"
        " avancer une recherche",
        description="À lancer toutes les quelques minutes : une seule travaille à la"
        " fois, et ne fait qu'une chose. D'abord une lecture demandée sur un document,"
        " puis la page suivante ou un lot d'événements de l'arbre à trier, un par quart"
        " d'heure, à toute heure ; entre les deux, les recherches, aux heures choisies."
        " Chacune s'arrête et reprend à part, dans « Recherches ».",
    )
    command.set_defaults(run=lambda _, data: _work(data))
    _add_search_commands(commands)
    raw = sys.argv[1:] if arguments is None else arguments
    if raw and raw[0] in SEARCH:
        parser.error = _bad_args
    chosen = parser.parse_args(arguments)
    try:
        return chosen.run(chosen, data_folder())
    except KeyboardInterrupt:
        _print("Interrompu. Rien n'entre à moitié dans l'arbre.", sys.stderr)
        return 128 + signal.SIGINT


def _work(data: Path) -> int:
    # Only here: what calls the models is never loaded with the rest, and it needs what
    # a search is told, that is in this file.
    from .working import work

    if not (data / "arbre.sqlite").exists():
        _print("Il n'y a pas d'arbre où chercher.", sys.stderr)
        return 1
    # What it started is then stopped too, as after a Ctrl-C.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    try:
        _print(work(data))
    except Exception as error:
        # What it says could hold a name.
        _print(f"Arrêt sur une erreur : {type(error).__name__}.", sys.stderr)
        return 1
    return 0


def _add_search_commands(commands) -> None:
    """What an agent uses to search: it answers in JSON, even to say no."""

    def add(name: str, help: str, answer: Callable, **more) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help, **more)
        command.error = _bad_args
        command.set_defaults(run=lambda chosen, data: _answer(answer, chosen, data))
        return command

    command = add(
        "chercher",
        "trouver des personnes par leur nom, à une faute près",
        lambda chosen, data: read_as_search(data, reading.find, " ".join(chosen.mots)),
        epilog="Une personne confidentielle ne sort pas, et rien ne le dit.",
    )
    command.add_argument("mots", nargs="+", help="prénom, nom, année")
    command = add(
        "lire",
        "tout ce que l'arbre dit d'une personne, et ce qui manque",
        lambda chosen, data: read_as_search(data, reading.read, chosen.numero),
        epilog="D'une personne confidentielle : son numéro et sa parenté.",
    )
    command.add_argument("numero", help="son numéro, comme I0032")
    add(
        "lieux",
        "les lieux sans coordonnées, à situer avec un lot",
        lambda _, data: read_as_search(data, reading.read_unplaced),
        epilog=f"{reading.LINES} au plus, « trouves » dit combien il y en a. Un lieu"
        " qui ne sert à personne, ou seulement à ce qui est confidentiel, n’y est pas,"
        " et rien ne le dit. « annulees » : des coordonnées que l’utilisateur"
        " a refusées. Pour en écrire : « lieux » dans « geneacine lot --help ».",
    )
    command = add(
        "journal",
        "les recherches sans résultat, ce qui attend l'utilisateur et ce qu'il a"
        " annulé : à lire avant de chercher",
        lambda chosen, data: read_journal(data, chosen.numero),
    )
    command.add_argument("numero", nargs="?", help="seulement pour cette personne")
    command = add(
        "lot",
        "vérifier ce qu'une recherche a trouvé, puis l'écrire avec --ecrire",
        lambda chosen, data: proposal.submit(
            data, proposal.read_file(chosen.fichier), write=chosen.ecrire
        ),
        description=proposal.HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    command.add_argument("fichier", type=Path, help="le lot, en JSON")
    command.add_argument("--ecrire", action="store_true", help="sinon, rien ne change")


def _bad_args(message: str) -> None:
    _emit({"erreur": message})
    raise SystemExit(2)


def _emit(found: dict) -> None:
    said = json.dumps(found, ensure_ascii=False, indent=1)
    # As in _print, but it stays the same JSON.
    print(
        "".join(
            c if c.isprintable() or c == "\n" else json.dumps(c)[1:-1] for c in said
        )
    )


def _answer(answer: Callable, chosen: argparse.Namespace, data: Path) -> int:
    try:
        found = answer_search(data, lambda: answer(chosen, data))
    except KeyboardInterrupt:
        _emit({"erreur": "interrompu, rien n'entre à moitié dans l'arbre"})
        return 128 + signal.SIGINT
    _emit(found)
    return int("erreur" in found or "refuse" in found)


def answer_search(data: Path, answer: Callable[[], dict]) -> dict:
    """What a search is told, even when it went wrong."""
    try:
        if not (data / "arbre.sqlite").exists():
            raise proposal.Bad(f"il n'y a pas d'arbre dans {data}")
        return answer()
    except proposal.Bad as error:
        return {"erreur": str(error)}
    except OSError as error:
        return {"erreur": f"fichier illisible ({error.strerror or error})"}
    except (RuntimeError, sqlite3.Error) as error:
        return {"erreur": f"l'arbre ne répond pas, rien n'a changé ({error})"}
    except Exception as error:
        return {"erreur": f"erreur interne, rien n'a changé ({type(error).__name__})"}


def read_as_search(data: Path, read: Callable, *asked: str) -> dict:
    with closing(open_to_read(data)) as tree:
        # A single moment of the tree, even if somebody writes meanwhile.
        tree.execute("BEGIN")
        found = read(tree, *asked)
    if found is None:
        raise proposal.Bad("personne n'a ce numéro")
    return found


def read_journal(data: Path, person: str | None) -> dict:
    with closing(open_application(data)) as base:
        return read_as_search(data, reading.read_journal, base, person)


def _check(data: Path) -> int:
    if not (data / "arbre.sqlite").exists():
        _print(f"Rien à vérifier : il n'y a pas d'arbre dans {data}.", sys.stderr)
        return 1
    try:
        different, up_to_date = check_gedcom(data)
    except (BadFile, LoopError, OSError, RuntimeError, sqlite3.Error) as error:
        _print(f"Vérification impossible : {error}.", sys.stderr)
        return 1
    if different:
        _print("L'arbre écrit en GEDCOM puis relu n'est pas le même :")
        for table, records in different.items():
            _print(f"{NAMES.get(table, 'Réglages')} : {len(records)}")
            for record in records:
                _print(f"  {record}")
    else:
        _print("L'arbre écrit en GEDCOM puis relu est exactement le même.")
    if not up_to_date:
        _print("arbre.ged est absent ou n'est plus à jour. Le prochain lot l'écrira.")
    with closing(open_to_read(data)) as tree:
        lost = _lost_files(tree)
    for line in _list("Photos et pièces gardées ici, dont le fichier manque", lost):
        _print(line)
    return int(bool(different) or not up_to_date or bool(lost))


def _lost_files(tree: sqlite3.Connection) -> list[str]:
    """Nobody else has these: arbre.ged only says where they were."""
    return [
        key
        for key, path in tree.execute("SELECT id, path FROM media ORDER BY id")
        if is_here(path) and not find(path)
    ]


def _in_terminal() -> bool:
    """Otherwise it is an agent, or a script: nobody is there to read, and the names
    are not masked."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _take_over(data: Path, dossier: Path, ecrire: bool, **_) -> int:
    from .taking_over import BadFolder, take_over

    try:
        if not _in_terminal():
            raise BadFolder(NOT_SHOWN)
        return int(not take_over(data, dossier, ecrire, _print))
    except KeyboardInterrupt:
        _print("Rien n'est copié à moitié : relancer la même commande pour finir.")
        raise
    except (BadFolder, OSError, RuntimeError, sqlite3.Error) as error:
        _print(f"Reprise arrêtée : {error}.", sys.stderr)
        _print("L'ancien dossier n'a pas changé.", sys.stderr)
        return 1


def _go_back(data: Path, copie: str | None, ecrire: bool, **_) -> int:
    late = []
    try:
        if not _in_terminal():
            raise BadCopy(NOT_SHOWN)
        if not (data / "arbre.sqlite").exists():
            raise BadCopy(f"il n'y a pas d'arbre dans {data}")
        with closing(open_to_read(data)) as tree:
            if copie is None:
                lines = _tell_copies(tree, data)
            else:
                attach_copy(tree, copie)
                lines = _compare(tree)
            for line in lines:
                _print(line)
        if copie is None:
            return 0
        if not ecrire:
            _print("Rien n'a changé. Pour y revenir vraiment, ajouter --ecrire.")
            return 0
        with closing(open_tree(data)) as tree:
            go_back(tree, copie, lambda: late.append(1))
        # The photos that it has may have been deleted since.
        tidy(data)
    except (BadCopy, OSError, RuntimeError, sqlite3.Error) as error:
        if getattr(error, "sqlite_errorcode", 0) & 0xFF == sqlite3.SQLITE_BUSY:
            error = "l'arbre est occupé, réessayer dans un instant"
        elif type(error) is sqlite3.DatabaseError:
            error = "arbre.sqlite est abîmé, voir « Revenir en arrière » dans README.md"
        _print(f"Retour impossible : {error}. L'arbre n'a pas changé.", sys.stderr)
        return 1
    _print("C'est fait. L'arbre d'avant est gardé : « geneacine revenir » le montre.")
    if late:
        _print("arbre.ged n'a pas pu suivre : la prochaine écriture le refera.")
    return 0


def _tell_copies(tree: sqlite3.Connection, data: Path) -> Iterator[str]:
    copies = list_copies(data)
    if not copies:
        yield "Aucune copie : il s'en fait une avant d'écrire."
    batches = "SELECT id, made_at, who, why FROM batch ORDER BY id"
    # What each was made for is in the log of the one after it, the last in the tree.
    after = tree.execute(batches).fetchall()
    for at, file in copies:
        people, log = "? (copie abîmée)", []
        with suppress(sqlite3.Error):
            address = f"{file.resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(address, uri=True)) as copy:
                log = copy.execute(batches).fetchall()
                people = copy.execute("SELECT count(*) FROM person").fetchone()[0]
        made, last = at.isoformat(timespec="seconds"), log[-1][0] if log else 0
        why = next(
            (_say(*one) for key, on, *one in after if on == made and key > last), "?"
        )
        yield f"{file.name}  {_day(at)}, personnes : {people}, avant : {why}"
        after = log or after


def _say(who: str, why: str) -> str:
    # What a search says of itself is not shown as if it were true.
    return "une recherche" if is_research(who) else why


def _compare(tree: sqlite3.Connection) -> Iterator[str]:
    """What would change, then what was written since and would go."""
    same = True
    for title, queries in COMPARED.items():
        now, then = (
            {
                key: said
                for query in queries
                for key, *said in map(tuple, tree.execute(query.format(schema)))
            }
            for schema in ("main", "copy")
        )
        both = now.keys() & then.keys()
        for how, keys, rows in (
            ("en moins", now.keys() - both, now),
            ("en plus", then.keys() - both, then),
            ("autrement", {key for key in both if now[key] != then[key]}, now),
        ):
            same = same and not keys
            if keys and title == "Personnes":
                people = [f"{rows[key][1] or '?'} {key}" for key in sorted(keys)]
                yield from _list(f"{title} {how}", people)
                # A search could then be told of them.
                opened = [
                    f"{now[key][1] or '?'} {key}"
                    for key in sorted(keys & both)
                    if now[key][-1] and not then[key][-1]
                ]
                yield from _list("Ne seraient plus confidentielles", opened)
            elif keys:
                yield f"{title} {how} : {len(keys)}"
    opened = sum(
        tree.execute(
            f"SELECT count(*) FROM main.{table} AS now JOIN copy.{table} AS old"  # noqa: S608
            " ON old.id = now.id WHERE now.private AND NOT old.private"
        ).fetchone()[0]
        for table, columns in COLUMNS.items()
        if "private" in columns and table != "person"
    )
    if opened:
        yield f"Autres fiches qui ne seraient plus confidentielles : {opened}"
    if same:
        yield "Cette copie dit la même chose que l'arbre."
    lost = tree.execute(
        "SELECT made_at, who, why FROM main.batch AS one WHERE NOT EXISTS"
        " (SELECT 1 FROM copy.batch WHERE id = one.id AND made_at = one.made_at)"
        " AND EXISTS (SELECT 1 FROM main.change WHERE batch = one.id) ORDER BY id DESC"
    ).fetchall()
    others = [who for _, who, _ in lost if is_research(who) or who in IMPORTS]
    if others:
        searches = sum(map(is_research, others))
        yield (
            f"Écritures perdues : {searches} de recherches,"
            f" {len(others) - searches} d'imports"
        )
    yours = [one for one in lost if one["who"] not in others]
    yield f"Écrit par vous depuis cette copie, et perdu : {len(yours) or 'rien'}"
    for at, _, why in yours:
        yield f"  {_day(datetime.fromisoformat(at))}  {why}"


def _day(at: datetime) -> str:
    return f"{at.astimezone():%d/%m/%Y %H:%M}"


def _import(file: Path, data: Path) -> int:
    media = media_folder()
    try:
        if file.suffix.lower() in (".ged", ".gedcom"):
            report = import_gedcom(data, file)
        else:
            report = import_gramps(data, file)
    except LoopError as error:
        return _refuse(f"quelqu'un serait son propre ancêtre, {error}")
    except (BadFile, OSError, RuntimeError, sqlite3.Error) as error:
        return _refuse(error)

    tree = open_tree(data)
    _print(f"Import de {file.name}")
    for line in _lines(report, tree, media):
        _print(line)
    tree.close()
    return 0


def _refuse(why: object) -> int:
    _print(f"Import refusé : {why}.", sys.stderr)
    _print("L'arbre est resté comme il était.", sys.stderr)
    return 1


def _print(line: str, to=None) -> None:
    # The file could hold characters that give orders to a terminal.
    print("".join(c if c.isprintable() else "?" for c in line), file=to)


def _lines(report: Report, tree: sqlite3.Connection, media: Path | None) -> Iterator:
    yield ""
    yield f"{'':18} {'fichier':>8} {'arbre':>8}"
    for kind in KINDS:
        # The names of the tables come from the code.
        count = tree.execute(f"SELECT count(*) FROM {kind}").fetchone()[0]  # noqa: S608
        yield f"{NAMES[kind]:18} {report.in_file[kind]:8} {count:8}"
    yield ""
    yield (
        f"Fiches ajoutées : {report.added}, mises à jour : {report.updated},"
        f" inchangées : {report.unchanged}"
    )
    yield from _list(
        "Changées ici depuis, laissées telles quelles", report.changed_here
    )
    yield from _list(
        "Confidentielles d'après le fichier, et maintenant ici", report.closed
    )
    yield from _list(
        "Confidentielles ici, et pas dans le fichier, gardées ainsi",
        report.still_closed,
    )
    yield from _list("Supprimées ici, pas remises", report.deleted_here)
    yield from _list(
        "Parmi elles, confidentielles d'après le fichier (si vous en remettez une,"
        " importez-le encore)",
        report.deleted_private,
    )
    yield from _list("Absentes du fichier, gardées", report.not_in_file)
    yield from _list("Numéro déjà pris ou illisible, changé", report.renumbered)
    portraits = tree.execute(
        "SELECT person FROM media_link WHERE portrait = 1 ORDER BY person"
    )
    yield from _list("Portraits choisis ici, gardés", [row[0] for row in portraits])
    paths = tree.execute("SELECT id, path FROM media WHERE handle IS NULL ORDER BY id")
    sent = [key for key, path in paths if is_added(path)]
    yield from _list("Photos ajoutées ici, gardées", sent)
    # The number alone, as everywhere here: an agent can run this too, or a log keep it.
    (root,) = tree.execute("SELECT (SELECT root FROM tree)").fetchone()
    yield f"Personne au centre : {root or 'aucune dans le fichier, à choisir'}"

    yield ""
    yield "Gardé tel quel, faute de place prévue"
    for tag, count in report.kept.most_common():
        yield f"  {KEPT.get(tag, tag)} : {count}"
    if not report.kept:
        yield "  rien"

    if report.unread:
        yield ""
        yield "Pas lu dans le fichier, qui vient d'un autre logiciel"
        for tag, count in report.unread.most_common():
            yield f"  {tag} : {count}"

    yield ""
    yield "À regarder"
    for problem, title in PROBLEMS.items():
        yield from _list(f"  {title}", report.problems.get(problem, []))
    for title, query in CHECKS.items():
        yield from _list(f"  {title}", [row[0] for row in tree.execute(query)])
    yield from _documents(tree, media)

    yield ""
    located, regions = tree.execute(
        "SELECT count(country), count(region) FROM place"
    ).fetchone()
    yield f"Lieux dont le nom dit le pays : {located}, la région : {regions}"
    for country, names in tree.execute(
        "SELECT country, group_concat(DISTINCT region) FROM place"
        " WHERE country IS NOT NULL GROUP BY country ORDER BY country"
    ):
        yield f"  {country} : {(names or 'sans région').replace(',', ', ')}"


def _documents(tree: sqlite3.Connection, media: Path | None) -> Iterator[str]:
    yield from _list("  Photos et pièces gardées ici, introuvables", _lost_files(tree))
    if media is None:
        yield "  Documents non vérifiés : GENEACINE_MEDIA ne dit pas où ils sont"
        return
    missing, outside = [], []
    for key, path in tree.execute("SELECT id, path FROM media ORDER BY id"):
        if is_here(path):
            continue
        file = locate(media, path)
        if file is None:
            outside.append(key)
        elif not file.is_file():
            missing.append(key)
    yield from _list("  Documents introuvables", missing)
    yield from _list("  Documents hors du dossier, jamais ouverts", outside)


def _list(title: str, keys: list[str]) -> Iterator[str]:
    if keys:
        keys = list(dict.fromkeys(keys))
        more = f" et {len(keys) - SHOWN} autres" if len(keys) > SHOWN else ""
        yield f"{title} : {len(keys)} ({', '.join(keys[:SHOWN])}{more})"
