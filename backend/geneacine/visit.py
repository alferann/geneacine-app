"""The browser as a search uses it: knocks at the service of browser.py, for the desk.

One visit is one connection, that ends with this process whatever happens to it. A visit
can end before the search: the next page opens another one, and the count of the pages
goes on.
"""

import json
import select
import socket
from contextlib import suppress
from pathlib import Path

from .browser import KEY, LONGEST
from .pieces import Bad, site_of

# For one start of a search.
PAGES = 40
# In seconds, for one answer: a site can ask for two minutes between two pages, and a
# page can lead to others.
SLOWEST = 10 * 60
ABSENT = "il n’y a pas de navigateur sur ce serveur : faire sans"
OVER = "cette visite est finie : « ouvrir » en commence une autre"


def is_there(data: Path) -> bool:
    return (data / KEY).exists()


class Browser:
    def __init__(self, data: Path):
        self.data = data
        self.way: socket.socket | None = None
        # The pages of the visits that are over, and of this one.
        self.before = self.pages = 0
        # The sites that did not want it: they are not asked twice.
        self.refused: set[str] = set()

    def ask(self, said: dict) -> dict:
        address = said.get("ouvrir")
        if address is not None and (site := site_of(address)) in self.refused:
            raise Bad(f"refusé : {site} a déjà refusé ce navigateur")
        if self.way and select.select([self.way], [], [], 0)[0]:
            # Nothing was asked: it can only say that it is over.
            self.close()
        if self.way is None:
            if address is None:
                raise Bad(OVER)
            self._enter()
        # A link, frame or redirect can return to a site that ended an earlier visit.
        limits = {"reste": PAGES - self.before, "refuses": list(self.refused)}
        found = self._exchange(said | limits)
        self.pages = found.pop("pages", self.pages)
        if why := found.get("erreur"):
            if found.get("fini", True):
                self.close()
            if found.get("fini"):
                # A link can have led to another one.
                if found["site"]:
                    self.refused.add(found["site"])
                if address:
                    self.refused.add(site)
            raise Bad(why)
        return found | {"pages_restantes": PAGES - self.before - self.pages}

    def _enter(self) -> None:
        try:
            now = json.loads((self.data / KEY).read_text())
            there = "127.0.0.1", now["port"]
            self.way = socket.create_connection(there, SLOWEST)
        except (OSError, ValueError):
            raise Bad(ABSENT) from None
        self.lines = self.way.makefile("rb")
        # It says that it is ready, or why it is not.
        if why := self._exchange(now["key"]).get("erreur"):
            self.close()
            raise Bad(why)

    def _exchange(self, said: dict | str) -> dict:
        line = said if isinstance(said, str) else json.dumps(said)
        try:
            self.way.sendall(line.encode() + b"\n")
            return json.loads(self.lines.readline(2 * LONGEST))
        except (OSError, ValueError):
            # It opened a page, perhaps.
            self.pages += 1
            self.close()
            raise Bad(OVER) from None

    def close(self) -> None:
        self.before += self.pages
        self.pages = 0
        if self.way is None:
            return
        with suppress(OSError):
            self.lines.close()
            self.way.close()
        self.way = None
