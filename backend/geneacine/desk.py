"""All that a search can do here: read the tree, take a piece, visit a site in the
browser when there is one, hand in its proposal.

    python -I -m geneacine.desk LINE

Claude is given these tools and no terminal: a list of allowed commands still lets it
run those that only read, `id` or `cat`. It starts this process itself and speaks to it
over its standard input, one JSON message on each line (Model Context Protocol). Which
tree this reads was decided by who launched Claude, and nothing that Claude says can
name another one.

What it hands in is checked like a lot, on a copy of the tree, and waits in the queue:
nothing here writes in the tree.
"""

import asyncio
import json
import sqlite3
import sys
from base64 import b64decode, b64encode
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

from . import pieces, reading, visit
from .application import open_application
from .cli import answer_search, read_as_search, read_journal
from .images import Images, Unprotected, Unreadable
from .kinship import find_path, read_lead, without_known
from .proposal import LARGEST, Bad, line, submit
from .research import LONGEST, PROPOSED
from .tree import data_folder, scratch

NAME = "geneacine"
# In characters: beyond what Claude Code usually shows of an answer, it would put it in
# a file that this search has no tool to open.
SHOWN = 400_000
MOST_PAGES = 100_000


# What the tools do


class Desk:
    def __init__(self, data: Path, line: int):
        self.data, self.line = data, line
        self.browser = visit.Browser(data)

    def find(self, mots: str) -> dict:
        return read_as_search(self.data, reading.find, mots)

    def read(self, numero: str) -> dict:
        return read_as_search(self.data, reading.read, numero)

    def places(self) -> dict:
        return read_as_search(self.data, reading.read_unplaced)

    def journal(self, numero: str | None = None) -> dict:
        return read_journal(self.data, numero)

    def take(
        self, adresse: str | None = None, piece: int | None = None, page: int = 1
    ) -> dict:
        if (adresse is None) == (piece is None):
            raise Bad("« adresse », ou « piece » et « page »")
        with closing(open_application(self.data)) as base:
            self._check(base)
            if adresse is not None:
                found = pieces.take(base, self.line, adresse)
            else:
                found = pieces.turn(base, self.line, piece, page)
        return self._show(found)

    def _check(self, base: sqlite3.Connection) -> None:
        if not base.execute(
            "SELECT 1 FROM research WHERE id = ? AND state = 'en_cours'",
            (self.line,),
        ).fetchone():
            raise Bad("cette recherche est arrêtée")

    def _show(self, found: dict) -> dict:
        shown = pieces.show(found)
        # Its address only: the page is public, and the search reads others on the web.
        if pieces.withheld(found["address"]):
            raise Bad(pieces.REFUSED)
        said = {
            "piece": found["id"],
            "adresse": found["address"],
            "prise_le": found["taken_at"],
            "page": found["page"],
            "pages": pieces.count_pages(found),
        }
        return said | ({"texte": shown} if isinstance(shown, str) else {"image": shown})

    def open(self, adresse: str) -> dict:
        return self._look({"ouvrir": adresse})

    def act(self, geste: str, **avec: int | str) -> dict:
        return self._look({"agir": geste, "avec": avec})

    def _look(self, asked: dict) -> dict:
        with closing(open_application(self.data)) as base:
            self._check(base)
        found = self.browser.ask(asked)
        view = found.pop("vue", None)
        # Drawn by what comes from the pages: opened nowhere else than in draw.py.
        with suppress(Unreadable, Unprotected), scratch(self.data) as folder:
            if view:
                file = folder.resolve() / "vue"
                file.write_bytes(b64decode(view))
                found["image"] = asyncio.run(Images(self.data).rewrite(file))
        return found

    def keep(self, numero: int | None = None) -> dict:
        with closing(open_application(self.data)) as base:
            self._check(base)
            found = self.browser.ask({"garder": numero})
            page, content = found["page"], b64decode(found["contenu"])
            given = base, self.line, page, found["adresse"], content
            return self._show(pieces.receive(*given))

    def propose(
        self,
        lot: dict | None = None,
        a_demander: str | None = None,
        a_chercher: list | None = None,
        parente: dict | None = None,
    ) -> dict:
        kept = {
            "lot": lot or {},
            "a_demander": a_demander and line(LONGEST)(a_demander),
            "a_chercher": [_read_next(one) for one in a_chercher or ()],
        }
        if parente:
            kept["parente"] = read_lead(parente)
        if len(kept["a_chercher"]) > PROPOSED:
            raise Bad(f"{PROPOSED} recherches de plus au maximum")
        text = json.dumps(kept, ensure_ascii=False)
        if len(text.encode(errors="replace")) > LARGEST:
            raise Bad(f"cette proposition dépasse {LARGEST >> 10} Ko")
        found = {}
        with closing(open_application(self.data)) as base:
            if lot or not (a_demander or parente):
                said = as_lot(base, self.line, kept["lot"])
                found = submit(self.data, said, write=False)
            if "refuse" in found:
                return found
            if parente:
                # Tried as if it was for the tree, where it never goes.
                kin = kept["parente"]
                said = as_lot(base, self.line, without_known(kin["lot"]))
                if wrong := submit(self.data, said, write=False).get("refuse"):
                    return {
                        "refuse": [
                            one | {"ou": f"parente.{one['ou']}"} for one in wrong
                        ]
                    }
                find_path(kin["lot"], kin["connu"])
            done = base.execute(
                "UPDATE research SET proposal = ? WHERE id = ? AND state = 'en_cours'",
                (text, self.line),
            )
        if not done.rowcount:
            raise Bad("cette recherche est arrêtée")
        return {"deposee": True} | found


def _read_next(said: dict) -> dict:
    """Only its form: a search is not told that a question names somebody masked."""
    if not isinstance(said, dict):
        raise Bad("« a_chercher » : des objets avec « question » et « personne »")
    question, person = said.get("question"), said.get("personne")
    return {
        "question": line(LONGEST)(question) if question else "",
        "personne": person and line()(person),
    }


def as_lot(base: sqlite3.Connection, line: int, said: dict) -> dict:
    """The lot of a proposal as `lot` reads it: with its session, and the files of the
    pieces that its records cite. Always the same, so that it is written only once."""
    (session,) = base.execute(
        "SELECT session FROM research WHERE id = ?", (line,)
    ).fetchone()
    acts = said.get("actes")
    if "session" in said:
        raise Bad("« session » ne s’écrit pas ici")
    started = session.rpartition(" ")[2]
    lot = said | {"session": f"{started}Z"}
    if isinstance(acts, dict):
        lot["actes"] = {
            name: _with_piece(base, line, act) if isinstance(act, dict) else act
            for name, act in acts.items()
        }
    return lot


def _with_piece(base: sqlite3.Connection, line: int, act: dict) -> dict:
    if "image" in act:
        raise Bad("« image » ne s’écrit pas ici : « piece » et son numéro")
    if "piece" not in act:
        return act
    number = act["piece"]
    if type(number) is not int:
        raise Bad("« piece » est un numéro")
    piece = pieces.read_piece(base, line, number)
    act = {name: value for name, value in act.items() if name != "piece"}
    # A link that lasts is better, when it is on the site that really gave the piece.
    try:
        site = pieces.site_of(act.get("adresse") or "")
        same = site == urlsplit(piece["address"]).hostname
    except Bad:
        same = False
    image = pieces.as_image(piece)
    if not image and "numero" in act:
        # Nobody checked that it is the same: the tree would say that this act says it.
        raise Bad(
            "une page de texte ne complète pas un acte de l’arbre : la citer par un"
            " acte nouveau, sans « numero », avec « pas_le_meme_que »"
        )
    # The text of a page stays out of the tree: its address is all that leads to it.
    if not image or not same:
        act["adresse"] = piece["address"]
    return act | ({"image": image} if image else {})


# How they are said


def _tool(do: Callable, name: str, said: str, needs: str = "", **takes: dict) -> dict:
    return {
        "do": do,
        "shown": {
            "name": name,
            "description": said,
            "inputSchema": {
                "type": "object",
                "properties": takes,
                "required": needs.split(),
                "additionalProperties": False,
            },
            "_meta": {"anthropic/maxResultSizeChars": SHOWN},
        },
    }


def _text(said: str) -> dict:
    return {"type": "string", "description": said}


def _whole(said: str) -> dict:
    most = {"minimum": 1, "maximum": MOST_PAGES}
    return {"type": "integer", "description": said} | most


NUMBER = "le numéro d’une personne, comme I0032"
GESTURES = {
    "toucher": "un lien, un bouton, une case, ou un point de la vue",
    "remplir": "un champ, avec « texte »",
    "choisir": "dans une liste, avec le « texte » d’un de ses choix",
    "valider": "la touche Entrée, dans un champ",
    "montrer": "amener ce numéro dans la vue",
    "deplacer": "amener un point de la vue en son milieu",
    "zoomer": "sur un point de la vue",
    "dezoomer": "de même",
    "fenetre": "aller à la fenêtre qui a ce numéro",
    "retour": "à la page d’avant",
    "relire": "la page, si elle a changé",
    "suite": "du texte, quand « suite » est vrai",
}
# Only there with the browser.
VISITING = ("ouvrir", "agir", "garder")
TOOLS = {
    one["shown"]["name"]: one
    for one in (
        _tool(
            Desk.find,
            "chercher",
            "Trouver des personnes de l’arbre par leur nom, à une faute près. Une"
            " personne masquée ne sort pas, et rien ne le dit.",
            "mots",
            mots=_text("prénom, nom, année"),
        ),
        _tool(
            Desk.read,
            "lire",
            "Tout ce que l’arbre dit d’une personne, et ce qui manque.",
            "numero",
            numero=_text(NUMBER),
        ),
        _tool(Desk.places, "lieux", "Les lieux de l’arbre sans coordonnées."),
        _tool(
            Desk.journal,
            "journal",
            "Les recherches sans résultat, ce qui attend l’utilisateur, ce qu’il a"
            " répondu ou annulé. À lire avant de chercher.",
            numero=_text(f"seulement pour cette personne : {NUMBER}"),
        ),
        _tool(
            Desk.take,
            "piece",
            "Prendre une pièce sur un site : l’image d’un acte, un PDF ou une page de"
            " texte. Elle est gardée telle que le site la donne, et montrée ici. Son"
            f" numéro se cite dans la proposition. {pieces.MOST} au plus.",
            adresse=_text("l’adresse du fichier ou de la page, en https"),
            piece=_whole("à la place : le numéro d’un PDF ou d’un TIFF déjà pris"),
            page=_whole("avec « piece » : la page à montrer, qui a son propre numéro"),
        ),
        _tool(
            Desk.open,
            "ouvrir",
            "Ouvrir une page dans un vrai navigateur, quand « piece » n’a rien donné."
            " Rend son texte, où ⟦12⟧ est le numéro de ce qui suit et se touche, ses"
            f" champs, et une vue. {visit.PAGES} pages au plus. Une page à la fois par"
            " site : la réponse peut prendre plusieurs minutes.",
            "adresse",
            adresse=_text("l’adresse de la page, en https"),
        ),
        _tool(
            Desk.act,
            "agir",
            "Faire un geste dans la page ouverte, et la lire de nouveau. Les numéros"
            " sont ceux de la dernière réponse. "
            + " ; ".join(f"{name} : {said}" for name, said in GESTURES.items())
            + ".",
            "geste",
            geste={"type": "string", "enum": [*GESTURES]},
            numero=_whole("de ce qui est à toucher, remplir ou montrer"),
            texte=_text("ce qu’il faut écrire ou choisir"),
            x=_whole("un point de la vue, en pixels depuis la gauche"),
            y=_whole("et depuis le haut"),
        ),
        _tool(
            Desk.keep,
            "garder",
            "Garder comme pièce l’image de la page ouverte, ou le fichier qu’elle vient"
            " de donner, tel que le site l’a envoyé. La pièce porte l’adresse de la"
            " page, et son numéro se cite dans la proposition.",
            numero=_whole("celui de l’image ; sans lui, la plus grande"),
        ),
        _tool(
            Desk.propose,
            "proposer",
            "Vérifier la proposition, et la déposer si rien n’est refusé. Une nouvelle"
            " remplace la précédente. « refuse » dit ce qu’il faut corriger.",
            lot={"type": "object", "description": "ce qui a été trouvé, en un lot"},
            parente={
                "type": "object",
                "description": "le chemin jusqu’à une personne connue, hors de l’arbre",
            },
            a_demander=_text(
                "la question sans laquelle cette recherche ne peut pas continuer"
            ),
            a_chercher={
                "type": "array",
                "maxItems": PROPOSED,
                "description": "ce qu’il faudrait chercher ensuite",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": _text("ce qu’il faut chercher"),
                        "personne": _text(NUMBER),
                    },
                },
            },
        ),
    )
}


def call(desk: Desk, name: str, given: dict) -> dict:
    """What the tool answers, as the protocol shows it."""
    tool = TOOLS[name]
    taken = tool["shown"]["inputSchema"]["properties"]
    kinds = {"string": str, "integer": int, "array": list, "object": dict}

    def answer() -> dict:
        for key, value in given.items():
            if key not in taken:
                raise Bad(f"« {name} » ne connaît pas « {key} »")
            if type(value) is not kinds[taken[key]["type"]]:
                raise Bad(f"« {key} » n’est pas du bon type")
            if type(value) is int and not 1 <= value <= MOST_PAGES:
                raise Bad(f"« {key} » est un numéro à partir de 1")
        for key in tool["shown"]["inputSchema"]["required"]:
            if key not in given:
                raise Bad(f"« {key} » manque")
        return tool["do"](desk, **given)

    found = answer_search(desk.data, answer)
    image = found.pop("image", None)
    said = json.dumps(found, ensure_ascii=False)
    content = [{"type": "text", "text": said}]
    if image:
        data = b64encode(image).decode()
        content.append({"type": "image", "data": data, "mimeType": "image/jpeg"})
    return {"content": content, "isError": "erreur" in found or "refuse" in found}


def serve(desk: Desk, asked: BinaryIO, to: BinaryIO) -> None:
    for message in map(json.loads, asked):
        if "id" not in message:
            continue
        given, found = message.get("params") or {}, None
        match message.get("method"):
            case "initialize":
                found = {
                    "protocolVersion": given["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": NAME, "version": "1"},
                }
            case "ping":
                found = {}
            case "tools/list":
                there = visit.is_there(desk.data)
                found = {
                    "tools": [
                        tool["shown"]
                        for name, tool in TOOLS.items()
                        if there or name not in VISITING
                    ]
                }
            case "tools/call" if given.get("name") in TOOLS:
                found = call(desk, given["name"], given.get("arguments") or {})
        said = {"error": {"code": -32601, "message": "unknown"}}
        if found is not None:
            said = {"result": found}
        said = {"jsonrpc": "2.0", "id": message["id"]} | said
        to.write(json.dumps(said).encode() + b"\n")
        to.flush()


if __name__ == "__main__":
    serve(Desk(data_folder(), int(sys.argv[1])), sys.stdin.buffer, sys.stdout.buffer)
