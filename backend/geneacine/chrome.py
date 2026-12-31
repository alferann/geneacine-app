"""Drives the Chrome of a visit: what it opens, what is touched there, what it received.

It is driven by the DevTools protocol over a pipe, with nothing more to install. It says
what it is to the sites, and does what they ask of programs: what their `robots.txt`
closes stays closed, and two pages of a site are as far apart as it asks. In front of a
page that wants a human, it stops: nothing is solved there, nor tried again.

Each address is looked at here before it leaves, the ones of scripts and redirections
too; relay.py then looks at where it really leads. A page is looked at once more before
it is shown: a file that comes in the place of a page is kept as the site gave it.

What Chrome answers comes from pages that anybody can write.
"""

import asyncio
import json
import re
import sqlite3
import time
from base64 import b64decode
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import unquote_to_bytes, urlsplit

from .pieces import LARGEST, REFUSED, SILENT, Bad, site_of, withheld
from .robots import Rules, read_rules

# In seconds: for a page to open, for the rest of it once it did, and without any news
# of it to say that it is there. A robots.txt has the time of a page of its own.
SLOWEST, REST, QUIET, SLOWEST_RULES = 60, 15, 0.7, 20
# Including all delays and robots.txt requests, within the desk's ten minutes.
LONGEST_CALL = 9 * 60
# Between two pages of a site: even when it asks for less, and the longest that is worth
# waiting for.
SHORTEST_DELAY, LONGEST_DELAY = 5, 120
# In characters, of what is shown at once: the rest is asked for.
SHOWN = 30_000
FRAMES, IMAGES, NOTES, MOST_SHOWN = 10, 2000, 5, 20_000
# Of an address, and of what is looked at before it leaves. A page writes what it wants
# there, and the time to look at it grows faster than it does.
LONGEST_ASKED, LONGEST_CHECKED, MOST_TYPED = 4000, 20_000, 50
# In bytes, of a file received in parts.
PART = 2**20
# How the files that say where they stop do it, not far from their last byte.
ENDS = {b"%PDF-": b"%%EOF", b"\x89PNG": b"IEND", b"\xff\xd8": b"\xff\xd9"}
FOOT = 2048
# In bytes: an image that a drawn page received, larger than a piece of it often is.
WHOLE = 100 * 2**10
# As many images of the same size are the pieces of one.
MOSAIC = 4
SCRIPT = Path(__file__).with_name("page.js").read_text()
TEXTS = ("text/", "application/xhtml", "application/xml", "application/json")
SENDING = {"toucher", "valider", "deplacer", "zoomer", "dezoomer", "retour"}
TURNING = {"toucher", "valider", "retour"}
# What only comes to ask whether somebody is there. The mark of a site that looks at its
# visitors without asking them anything (`size=invisible`) is not one.
CHECK = re.compile(
    r"https://(challenges\.cloudflare\.com/|([\w-]+\.)*(hcaptcha|captcha-delivery"
    r"|arkoselabs|funcaptcha)\.com/|(www\.)?(google\.com|recaptcha\.net)/recaptcha/"
    r"(api2|enterprise)/anchor\?(?!.*size=invisible))"
)
CHECK_HEADERS = ("cf-mitigated", "x-amzn-waf-action", "x-datadome-captcha")
# Only in a short page: a long one can speak of robots. And not « reCAPTCHA », that a
# site has to name even when it asks nothing: CHECK sees the one that asks.
SHORT = 2000
CHECK_WORDS = re.compile(
    r"(?<!re)captcha|access denied|accès refusé|anti-?(scraping|bot|robot)"
    r"|are you (a )?(human|robot)|(you( are|['’]re)|i( am|['’]m)) (a )?human"
    r"|(êtes|es)[- ](vous|tu)( pas)? (bien )?(un )?(humain|être humain|robot)"
    r"|(êtes|es) (bien )?(un )?(humain|être humain)|pas un robot"
    r"|(êtes|es) pas une machine|not a (ro)?bot\b|pardon our interruption"
    r"|you( are|['’]re) not a machine|vérification de sécurité en cours"
    r"|checking your browser|vérification de votre navigateur"
    r"|(recopie[rz]|saisi(r|ssez)|type|enter) (the|les) (lettres|caract[eè]res|letters"
    r"|characters)|unusual traffic|trafic (inhabituel|anormal)"
    r"|automated (access|requests)",
    re.I,
)

NOT_NOTHING = "ce n’est pas « rien trouvé »"
STOPPED = (
    "refusé : ce site refuse les robots, ou demande de prouver qu’on est humain."
    f" La visite s’arrête là, {NOT_NOTHING}. À ouvrir à la main :"
)
UNSAID = f"ce texte ne peut pas être envoyé, {NOT_NOTHING}"
CLOSED = f"le robots.txt de ce site ferme cette page aux robots, {NOT_NOTHING}"
TOO_LONG = f"une adresse de cette page est trop longue, {NOT_NOTHING}"
LEFT = (
    f"ce site demande plus de {LONGEST_DELAY} secondes entre deux pages : le laisser,"
    f" {NOT_NOTHING}"
)
ENOUGH = "toutes les pages permises à cette recherche ont été ouvertes"
ENDLESS = f"cette page ne finit pas de s’ouvrir, {NOT_NOTHING}"
CHANGED = "la page a changé : « relire », puis prendre le nouveau numéro"
IN_PIECES = (
    "registre consultable, image entière indisponible : la page la dessine en"
    " morceaux. Essayer le téléchargement que le site propose ; sinon le dire dans"
    " « attentes », avec la cote et la vue"
)
IN_GRID = (
    f"{IN_PIECES}. Si la vue montre au contraire une image entière, donner son"
    " « numero »"
)
JOINED = (
    "cette image en touche une autre : deux pages, ou les morceaux d’une même vue."
    " Regarder la vue. Deux pages : donner le « numero » de celle de l’acte. Des"
    " morceaux : l’image entière est indisponible, essayer le téléchargement que le"
    " site propose, sinon le dire dans « attentes », avec la cote et la vue"
)
CUT_OFF = f"ce fichier est arrivé coupé, {NOT_NOTHING} : réessayer"
TOO_LARGE = f"cette pièce dépasse {LARGEST >> 20} Mo"


class Gone(Exception):
    """Chrome stopped, or says what cannot be read."""


class Refused(Bad):
    """The site does not want this browser on this page: the visit is over."""

    def __init__(self, address: str):
        super().__init__(f"{STOPPED} {_cut(address, 2000)}")
        self.site = _read_site(address)


class Chrome:
    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        tasks: asyncio.TaskGroup,
        seen: dict[str, float],
    ):
        self.reader, self.writer, self.tasks = reader, writer, tasks
        self.running: set[asyncio.Task] = set()
        # When each site gave its last page, whatever the visit.
        self.seen = seen
        self.turns: dict[str, asyncio.Lock] = {}
        # The sites that its pages asked for.
        self.asked: set[str] = set()
        self.waiting: dict[int, asyncio.Future] = {}
        self.sent = 0
        # The session of each window, by the number of its frame, and the one looked at.
        self.windows: dict[str, str] = {}
        self.window = ""
        # The window that only reads the robots.txt, one at a time.
        self.usher = ""
        self.rules_for: tuple[str, str | None] = ("", "")
        self.told: asyncio.Future | None = None
        self.one_by_one = asyncio.Lock()
        self.rules: dict[str, Rules | None] = {}
        self.looking = asyncio.Lock()
        # What was typed on each site: a script can send a field, then empty it.
        self.typed: dict[str | None, list[str]] = {}
        # Pages opened, and how many can be.
        self.pages = self.most = 0
        self.limit: asyncio.Timeout | None = None
        self.deadline = 0.0
        # The windows that wait for their page, the sites of its redirections, and what
        # is on its way.
        self.opening: dict[str, str] = {}
        self.through: dict[str, set[str]] = {}
        self.flying: set[tuple[str, str]] = set()
        self.moved = 0.0
        self.left = 0
        # What went wrong, and what is told with the page.
        self.refused = ""
        self.closed: set[str] = set()
        self.wrong = ""
        self.notes: dict[str, None] = {}
        self.messages: list[str] = []
        # A URL can give different images in two windows, or on two successive views.
        self.origins: dict[tuple[str, str], str] = {}
        self.images: dict[tuple[str, str], tuple[str, int, str]] = {}
        self.received: dict[str, tuple[tuple[str, str], str]] = {}
        self.view: tuple[str, int] = ("", 0)
        # The window that opened each other one.
        self.openers: dict[str, str] = {}
        # The window of each frame, and the page that each window shows.
        self.inside: dict[str, str] = {}
        self.showing: dict[str, str] = {}
        # A file that came in the place of a page: the page that asked for it, its
        # address, its kind, its bytes.
        self.file: tuple[str, str, str, bytes] | None = None
        # One is received at a time, and only for the page that asked for it: `round`
        # changes with the page, and each frame has the one of its request.
        self.round, self.rounds = 0, dict[str, int]()
        self.getting = asyncio.Lock()
        self.receiving: asyncio.Timeout | None = None
        self.offered: tuple[str, str, bytes] | None = None
        # The page as it was last read: each number is a place in a frame, or an
        # address.
        self.address = ""
        # The page that came last, even before it is read.
        self.latest = ""
        self.shown: list[tuple[int, int] | str] = []
        self.sizes: list[list[int]] = []
        self.drawn = False
        self.text = ""
        self.at = 0

    # Speaking to it

    async def listen(self) -> None:
        """As long as it runs. Then Gone, that ends whatever was waiting for it."""
        try:
            while True:
                said = json.loads((await self.reader.readuntil(b"\0"))[:-1])
                if waiting := self.waiting.pop(said.get("id"), None):
                    if not waiting.done():
                        waiting.set_result(said)
                elif "method" in said:
                    self._hear(
                        said["method"], said["params"], said.get("sessionId", "")
                    )
        except (OSError, EOFError, asyncio.LimitOverrunError):
            raise Gone from None
        except (ValueError, RecursionError, AttributeError, KeyError, TypeError):
            # Whoever took it over can say anything.
            raise Gone from None

    def _hear(self, method: str, said: dict, session: str) -> None:
        match method:
            case "Fetch.requestPaused":
                self._start(self._look(said))
            case "Target.attachedToTarget":
                window, session = said["targetInfo"]["targetId"], said["sessionId"]
                self.windows[window] = session
                self.openers[window] = said["targetInfo"].get("openerId", "")
                self._send("Page.enable", {}, session)
                most = {"maxResourceBufferSize": LARGEST}
                most["maxTotalBufferSize"] = 2 * LARGEST
                self._send("Network.enable", most, session)
                self._send("Runtime.runIfWaitingForDebugger", {}, session)
            case "Target.detachedFromTarget":
                for window, one in [*self.windows.items()]:
                    if one == said["sessionId"]:
                        del self.windows[window]
                        self.openers.pop(window, None)
                        self.showing.pop(window, None)
                        self.opening.pop(window, None)
                        self.through.pop(window, None)
                        self._forget(one)
            case "Page.frameDetached":
                self.through.pop(said["frameId"], None)
                self.inside.pop(said["frameId"], None)
            case "Page.frameAttached":
                for window, one in self.windows.items():
                    if one == session:
                        self.inside[said["frameId"]] = window
            case "Page.frameNavigated":
                frame = said["frame"]
                if frame["id"] in self.windows:
                    shown = f"{frame['url']}{frame.get('urlFragment', '')}"
                    self.showing[frame["id"]] = shown
            case "Page.navigatedWithinDocument":
                if said["frameId"] in self.windows:
                    self.showing[said["frameId"]] = str(said["url"])
            case "Page.javascriptDialogOpening":
                # At once: until then, nothing answers in this page.
                accept = said["type"] == "beforeunload"
                self._send("Page.handleJavaScriptDialog", {"accept": accept}, session)
                if not accept and len(self.messages) < NOTES:
                    self.messages.append(_cut(said["message"]))
            case "Network.requestWillBeSent":
                one = session, said["requestId"]
                self.flying.add(one)
                # img.currentSrc keeps the first address, never the one after a 302.
                self.origins.setdefault(one, str(said["request"]["url"]))
                self.moved = time.monotonic()
            case "Network.responseReceived":
                self._note_answer(said, session)
            case "Network.dataReceived":
                # One that Chrome already had says nothing else of its size.
                one = session, said["requestId"]
                if one in self.images:
                    address, size, origin = self.images[one]
                    size += int(said["dataLength"])
                    self.images[one] = address, size, origin
            case "Network.loadingFinished" | "Network.loadingFailed":
                one = session, said["requestId"]
                self.flying.discard(one)
                self.origins.pop(one, None)
                if method == "Network.loadingFailed":
                    self._give_up(one[1], said["errorText"])
                self.moved = time.monotonic()
                if one in self.images:
                    address, size, origin = self.images[one]
                    if method == "Network.loadingFailed":
                        del self.images[one]
                    else:
                        size = max(size, int(said["encodedDataLength"]))
                        self.images[one] = address, size, origin

    def _forget(self, session: str) -> None:
        """Only this window has gone away or changed its page."""
        self.flying = {one for one in self.flying if one[0] != session}
        for kept in (self.origins, self.images):
            for one in [one for one in kept if one[0] == session]:
                del kept[one]

    def _give_up(self, number: str, why: str) -> None:
        """Chrome itself refuses some redirections, without a word before."""
        for window, opened in [*self.opening.items()]:
            if opened == number:
                del self.opening[window]
                self.wrong = self.wrong or _say_wrong(why)

    def _note_answer(self, said: dict, session: str) -> None:
        answer, number = said["response"], said["requestId"]
        origin = self.origins.pop((session, number), "")
        if answer["status"] in (401, 403, 429):
            self._note(f"{_read_site(answer['url'])} a refusé une partie de la page")
        elif str(answer["mimeType"]).startswith("image/"):
            self.images[session, number] = str(answer["url"]), 0, origin
            while len(self.images) > IMAGES:
                self.images.pop(next(iter(self.images)))

    def _note(self, said: str) -> None:
        if len(self.notes) < NOTES:
            self.notes[said] = None

    def _start(self, do: Coroutine) -> None:
        async def safely() -> None:
            try:
                await do
            except Bad:
                # It is about a page that is no longer there.
                pass
            except (ValueError, AttributeError, KeyError, TypeError):
                raise Gone from None

        task = self.tasks.create_task(safely())
        self.running.add(task)
        task.add_done_callback(self.running.discard)

    def _send(self, method: str, given: dict, session: str = "") -> int:
        self.sent += 1
        said = {"id": self.sent, "method": method, "params": given}
        if session:
            said["sessionId"] = session
        self.writer.write(json.dumps(said).encode() + b"\0")
        return self.sent

    async def call(self, method: str, session: str = "", **given: object) -> dict:
        answer = asyncio.get_running_loop().create_future()
        number = self._send(method, given, session)
        self.waiting[number] = answer
        try:
            said = await answer
        finally:
            self.waiting.pop(number, None)
        if "error" in said:
            raise Bad(CHANGED)
        if not isinstance(said.get("result"), dict):
            raise Gone
        return said["result"]

    async def start(self) -> None:
        # For the whole browser: new windows, frames and workers with it.
        stages = [{"requestStage": "Request"}]
        stages += [{"requestStage": "Response", "resourceType": "Document"}]
        await self.call("Fetch.enable", patterns=stages)
        follow = {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}
        await self.call("Target.setAutoAttach", filter=[{"type": "page"}], **follow)
        self.usher, self.window = [
            (await self.call("Target.createTarget", url="about:blank"))["targetId"]
            for _ in range(2)
        ]
        while not {self.usher, self.window} <= self.windows.keys():
            await asyncio.sleep(0.01)

    # Each address, before it leaves

    async def _look(self, paused: dict) -> None:
        document = paused["resourceType"] == "Document"
        if "responseStatusCode" in paused or "responseErrorReason" in paused:
            goes = await self._receive(paused)
        else:
            goes = await self._ask(paused, document)
        said = {"requestId": paused["requestId"]}
        if goes:
            self._send("Fetch.continueRequest", said)
        else:
            # Aborted, a page leaves the one that was there.
            said["errorReason"] = "Aborted" if document else "BlockedByClient"
            self._send("Fetch.failRequest", said)

    async def _ask(self, paused: dict, document: bool) -> bool:
        """Whether it leaves, whatever asked for it in the browser."""
        address, frame = str(paused["request"]["url"]), paused["frameId"]
        long = len(address) > LONGEST_ASKED
        if long:
            address = address[:LONGEST_ASKED]
        site = None if long else _read_site(address)
        if frame == self.usher:
            if not self.refused and (site in self.closed or CHECK.match(address)):
                self._refuse_rules(address)
                site = None
            elif self.refused:
                site = None
            if site:
                self.asked.add(site)
            elif self.told and not self.told.done():
                self.told.set_result((0, b""))
            return bool(site)
        if self.refused or site in self.closed:
            if document:
                self.refused = self.refused or address
            return False
        top = document and frame in self.windows
        if frame == self.window:
            self._leave()
        if top:
            self.opening[frame] = paused.get("networkId", "")
        if document:
            self.rounds[frame] = self.round
        try:
            if long:
                raise Bad(TOO_LONG)
            if site is None or paused["resourceType"] == "Prefetch":
                raise Bad(f"cette page ne s’ouvre pas en https, {NOT_NOTHING}")
            if document:
                if CHECK.match(address):
                    # The page that shows it, or the check itself in its place.
                    self.refused = address if top else self.latest or address
                    raise Refused(self.refused)
                await _check(address, REFUSED)
            page = (address if top else self.latest or address) if document else None
            rules = await self._read_rules(site, page)
            url = urlsplit(address)
            path = (url.path or "/") + ("?" + url.query if url.query else "")
            # One at a time: whatever a page asks for, the end of the visit is heard
            # between two of them.
            async with self.looking:
                allowed = rules.allow(path)
                await asyncio.sleep(0)
            if not allowed:
                self._note(f"le robots.txt de {site} ferme une partie de la page")
                raise Bad(CLOSED)
            if document:
                again = "redirectedRequestId" in paused
                await self._turn(site, rules.delay, frame, again)
        except Bad as error:
            if top:
                self.wrong = self.wrong or str(error)
                self.opening.pop(frame, None)
            elif document:
                self._note(str(error))
            return False
        if self.refused:
            return False
        self.asked.add(site)
        self.left += 1
        return True

    async def _turn(self, site: str, delay: float, frame: str, again: bool) -> None:
        """Wait for the time of this page. A redirection is still the same one."""
        if delay > LONGEST_DELAY:
            raise Bad(LEFT)
        delay = max(delay, SHORTEST_DELAY)
        if not again or frame not in self.through:
            if self.pages >= self.most:
                raise Bad(ENOUGH)
            self.pages += 1
            self.through[frame] = set()
        if site not in self.through[frame]:
            self.through[frame].add(site)
            # A visit can end while several frames wait. Only pages that actually
            # leave should delay the next visit.
            async with self.turns.setdefault(site, asyncio.Lock()):
                await self._sleep(self.seen.get(site, 0) + delay - time.monotonic())
                self.seen[site] = time.monotonic()

    async def _sleep(self, seconds: float) -> None:
        """The page is not to blame for the time that its site asks for."""
        if seconds > 0:
            self._extend(seconds)
            await asyncio.sleep(seconds)

    def _extend(self, seconds: float) -> None:
        # It can be over at this very moment.
        with suppress(RuntimeError):
            if self.limit:
                self.limit.reschedule(min(self.deadline, self.limit.when() + seconds))

    async def _read_rules(self, site: str, page: str | None) -> Rules:
        """What its robots.txt says. When it does not answer, nothing is known."""
        async with self.one_by_one:
            if site not in self.rules:
                self.rules_for = site, page
                self.rules[site] = await self._fetch_rules(site)
        if site in self.closed and page is not None:
            self.refused = self.refused or page
            raise Refused(self.refused)
        if found := self.rules[site]:
            return found
        raise Bad(SILENT)

    def _refuse_rules(self, address: str) -> None:
        site, page = self.rules_for
        if page is not None:
            # The reader needs the page that was requested, not robots.txt.
            self.refused = self.refused or page or address
        elif site:
            self.closed.add(site)
            self._note(f"{site} a refusé une partie de la page")

    async def _fetch_rules(self, site: str) -> Rules | None:
        self.told = asyncio.get_running_loop().create_future()
        session = self.windows[self.usher]
        there = {"url": f"https://{site}/robots.txt"}
        self._send("Page.navigate", there, session)
        self._extend(SLOWEST_RULES)
        try:
            async with asyncio.timeout(SLOWEST_RULES):
                status, said = await self.told
        except TimeoutError:
            self._send("Page.stopLoading", {}, session)
            return None
        if 200 <= status < 300:
            return read_rules(said.decode(errors="replace"))
        # There is none, or it is not shown: nothing is closed.
        return Rules() if 400 <= status < 500 else None

    async def _receive(self, paused: dict) -> bool:
        """Whether this page is to be shown: neither a refusal, nor a file."""
        frame, status = paused["frameId"], paused.get("responseStatusCode", 0)
        said = {
            one["name"].lower(): str(one["value"])
            for one in paused.get("responseHeaders", ())
        }
        challenge = any(one in said for one in CHECK_HEADERS)
        if not challenge and status in (301, 302, 303, 307, 308) and "location" in said:
            return True
        self.through.pop(frame, None)
        address = str(paused["request"]["url"])
        if frame == self.usher:
            # Reading a large body can outlast the wait for this site's rules.
            told = self.told
            if challenge or status == 429:
                self._refuse_rules(address)
                status = 0
            body = (
                await self._body(paused)
                if 200 <= status < 300 and status != 204
                else b""
            )
            if told and not told.done():
                told.set_result((status, body))
            return False
        top = frame in self.windows
        if top:
            self.latest = address
            self.moved = time.monotonic()
            if site := _read_site(address):
                self.seen[site] = max(self.moved, self.seen.get(site, 0))
        try:
            if challenge or top and status in (403, 429):
                # Of a frame, the page that shows it is the one to open.
                self.refused = address if top else self.latest
                return False
            if not status or status >= 400:
                if top:
                    self.wrong = _say_failure(status, paused)
                return not top
            kind = said.get("content-type", "").partition(";")[0].strip().lower()
            sent = said.get("content-disposition", "").lower().startswith("attachment")
            if (
                kind == "application/pdf"
                or top
                and (sent or kind and not kind.startswith(TEXTS))
            ):
                await self._keep_file(address, kind, said, paused)
                return False
            if top:
                self._forget(self.windows[frame])
            return True
        finally:
            self.opening.pop(frame, None)

    def _page_of(self, frame: str) -> str | None:
        """The page that this frame is in, or that opened a window for it. None when it
        is neither in the window that is looked at nor in one that it opened: another
        site could give its own file there for one of this page."""
        window = frame if frame in self.windows else self.inside.get(frame, "")
        if self.window not in (window, self.openers.get(window)):
            return None
        page = self.showing.get(window, "")
        # A window that was only opened for the file shows nothing yet.
        return page if _read_site(page) else self.showing.get(self.window, "")

    async def _keep_file(
        self, address: str, kind: str, said: dict, paused: dict
    ) -> None:
        frame = paused["frameId"]
        mine = self.rounds.get(frame)
        if (page := self._page_of(frame)) is None:
            return
        # Whoever opened a window can also send it elsewhere: only what this page asked
        # for itself is cited with it. The browser writes this header, not the page.
        sent = {name.lower(): one for name, one in paused["request"]["headers"].items()}
        site = _read_site(str(sent.get("referer", "")))
        if not site or site != _read_site(page):
            page = address
        length = said.get("content-length", "")
        content = None
        if not (length.isdecimal() and int(length) > LARGEST):
            async with self.getting:
                if mine != self.round:
                    return
                try:
                    async with asyncio.timeout(None) as self.receiving:
                        content = await self._receive_file(paused)
                except TimeoutError:
                    return
                finally:
                    self.receiving = None
        if mine != self.round:
            return
        if content is not None and _is_whole(content, said):
            self.file = page, address, kind, content
            return
        why = f"ce fichier dépasse {LARGEST >> 20} Mo" if content is None else CUT_OFF
        if frame in self.windows:
            self.wrong = why
        else:
            # The page around it can still be read.
            self._note(why)

    def _leave(self) -> None:
        """What the page that was there still receives is no longer waited for: it
        would be taken for a file of the next one."""
        self.round += 1
        self.rounds.clear()
        if self.receiving and not self.receiving.expired():
            self.receiving.reschedule(asyncio.get_running_loop().time())

    async def _receive_file(self, paused: dict) -> bytes | None:
        """In parts, for a site does not always say its size: None when it is too large,
        and the rest is then not asked for."""
        number = paused["requestId"]
        given = await self.call("Fetch.takeResponseBodyAsStream", requestId=number)
        stream, content, over = str(given["stream"]), bytearray(), False
        try:
            while not over and len(content) <= LARGEST:
                part = await self.call("IO.read", handle=stream, size=PART)
                content += _decode(part | {"body": part["data"]})
                over = bool(part["eof"])
        finally:
            self._send("IO.close", {"handle": stream})
        return bytes(content) if len(content) <= LARGEST else None

    async def _body(self, paused: dict) -> bytes:
        number = paused["requestId"]
        return _decode(await self.call("Fetch.getResponseBody", requestId=number))

    # What is asked of it

    async def do(self, asked: dict) -> dict:
        self.closed.update(asked.get("refuses", ()))
        if self.refused:
            raise Refused(self.refused)
        self.most = asked.get("reste", 0)
        self.wrong, self.left = "", 0
        self.notes.clear()
        self.messages.clear()
        self.opening.clear()
        self.deadline = asyncio.get_running_loop().time() + LONGEST_CALL
        try:
            async with asyncio.timeout(SLOWEST) as self.limit:
                match asked:
                    case {"ouvrir": str(address)}:
                        return await self.open(address)
                    case {"agir": str(gesture), "avec": dict(given)}:
                        return await self.act(gesture, given)
                    case {"garder": int() | None as number}:
                        return await self.keep(number)
        except TimeoutError:
            self._leave()
            if session := self.windows.get(self.window):
                self._send("Page.stopLoading", {}, session)
            raise Bad(ENDLESS) from None
        finally:
            self.limit = None
        raise Bad("cette demande est inconnue")

    async def open(self, address: str) -> dict:
        """What the page at this address shows, once it is loaded."""
        site = site_of(address)
        # What follows a # never leaves by itself: the scripts of the page read it.
        await _check(address, REFUSED)
        if self.rules.get(site) is None:
            # It may answer this time.
            self.rules.pop(site, None)
        self.file = self.offered = None
        self._leave()
        session = self._here()
        for window in [*self.windows]:
            # Nothing of the site before stays beside this one.
            if window not in (self.usher, self.window):
                # It can have closed itself meanwhile.
                with suppress(Bad):
                    await self.call("Target.closeTarget", targetId=window)
        found = await self.call("Page.navigate", session, url=address)
        await self._settle()
        if self.file:
            return self._show_file()
        if wrong := found.get("errorText"):
            raise Bad(_say_wrong(wrong))
        return await self.read()

    def _here(self) -> str:
        """The window that is looked at, or another one once it is closed."""
        if self.window not in self.windows:
            left = [one for one in self.windows if one != self.usher]
            if not left:
                raise Gone
            self.window = left[-1]
        return self.windows[self.window]

    async def _settle(self) -> None:
        """Wait until the page has what it asked for, or most of it."""
        until = time.monotonic() + REST
        self.moved = time.monotonic()
        while True:
            if self.refused:
                raise Refused(self.refused)
            now = time.monotonic()
            if self.opening:
                until = now + REST
            elif now > until or not self.flying and now - self.moved > QUIET:
                break
            await asyncio.sleep(0.05)
        if self.wrong:
            raise Bad(self.wrong)

    def _show_file(self) -> dict:
        page, address, kind, content = self.file
        self.file, self.offered = None, (page, address, content)
        size = len(content) >> 10
        said = {"adresse": _cut(address, 2000), "genre": _cut(kind), "ko": size}
        return {"adresse": page, "fichier": said}

    async def read(self) -> dict:
        """The text of the page, with a number for all that can be touched."""
        session = self._here()
        tree = await self.call("Page.getFrameTree", session)
        self.shown, self.sizes, self.drawn, self.at = [], [], False, 0
        texts, fields, title = [], [], ""
        for place, frame in enumerate(_frames(tree["frameTree"])[:FRAMES]):
            try:
                found, context = await self._read_frame(session, frame)
            except Bad:
                if place == 0:
                    raise
                # It went away meanwhile.
                continue
            if found is None:
                continue
            if place == 0:
                self.view = session, context
                self.address, title = str(found["adresse"]), _cut(found["titre"])
            text = str(found["texte"])
            if found["controle"] or (
                len(text) < SHORT
                and CHECK_WORDS.search(f"{_cut(found['titre'])}\n{text}")
            ):
                raise Refused(self.address)
            self.shown += [
                (context, at) for at in range(min(int(found["nombre"]), MOST_SHOWN))
            ]
            self.sizes += found["images"]
            self.drawn = self.drawn or bool(found["dessin"])
            texts.append(text)
            fields += found["champs"]
        self.text = "\n".join(one for one in texts if one)
        # Bind the numbers to the responses now. A script can load another view
        # between the screenshot and the request to keep it.
        self.received = {}
        for key, (address, _, origin) in self.images.items():
            if key[0] == session:
                self.received[address] = key, address
                if origin:
                    self.received[origin] = key, address
        if self.drawn or not self.sizes:
            self._add_received()
        others = await self._list_windows()
        view = await self.call(
            "Page.captureScreenshot", session, format="jpeg", quality=70
        )
        return (
            {"adresse": _cut(self.address, 2000), "titre": title}
            | self.go_on()
            | ({"champs": _bound(fields)} if fields else {})
            | ({"fenetres": others} if len(others) > 1 else {})
            | ({"messages": [*self.messages]} if self.messages else {})
            | ({"manque": [*self.notes]} if self.notes else {})
            | {"vue": str(view["data"])}
        )

    async def _read_frame(self, session: str, frame: str) -> tuple[dict | None, int]:
        world = {"frameId": frame, "worldName": "geneacine"}
        made = await self.call("Page.createIsolatedWorld", session, **world)
        context = made["executionContextId"]
        await self._run(context, SCRIPT + ";0")
        return await self._run(context, f"ours.read({len(self.shown) + 1})"), context

    async def _run(self, context: int, code: str, **more: object) -> object:
        """In the world apart of a frame, where the page has no hold."""
        found = await self.call(
            "Runtime.evaluate",
            self._here(),
            **{"expression": code, "contextId": context, "returnByValue": True} | more,
        )
        if "exceptionDetails" in found:
            raise Bad(CHANGED)
        return found["result"].get("value", found["result"].get("objectId"))

    def _add_received(self) -> None:
        """A page can have received in one piece an image that it draws, or that it only
        hands over: the last ones, for a viewer also has those of the views before."""
        keys = dict.fromkeys(key for key, _ in self.received.values())
        seen = [self.images[key][:2] for key in keys]
        for address, size in [one for one in seen[::-1] if one[1] >= WHOLE][:NOTES]:
            self.shown.append(address)
            said = f"{len(self.shown)} image reçue par la page, {size >> 10} Ko"
            self.text += f"\n⟦{said}⟧ {_cut(address)}"

    async def _list_windows(self) -> list[dict]:
        found = await self.call("Target.getTargets", filter=[{"type": "page"}])
        known = {one["targetId"]: one for one in found["targetInfos"]}
        return [
            {"numero": number, "titre": _cut(known[one]["title"])}
            | ({"ici": True} if one == self.window else {})
            for number, one in self._count_windows()
            if one in known
        ]

    def _count_windows(self) -> list[tuple[int, str]]:
        return [*enumerate((one for one in self.windows if one != self.usher), 1)]

    def go_on(self) -> dict:
        """What comes next in the text of the page."""
        said = self.text[self.at : self.at + SHOWN]
        self.at += SHOWN
        return {"texte": said} | ({"suite": True} if self.at < len(self.text) else {})

    async def act(self, gesture: str, given: dict) -> dict:
        if not self.address:
            raise Bad("aucune page n’est ouverte : « ouvrir » d’abord")
        if gesture == "suite":
            return {"adresse": _cut(self.address, 2000)} | self.go_on()
        number, said = given.get("numero"), given.get("texte")
        if gesture in ("remplir", "choisir") and said is None:
            raise Bad(f"« {gesture} » demande « numero » et « texte »")
        point = given.get("x"), given.get("y")
        known, pages = {*self.windows}, self.pages
        self.offered = None
        if gesture != "relire":
            # Otherwise the one that a slow site gave since then.
            self.file = None
        if gesture in SENDING:
            await self._wait_for_site(gesture)
        # Somebody can have become confidential since it was typed.
        if gesture not in ("fenetre", "relire", "montrer"):
            await self._check_forms(number, said or "")
        match gesture:
            case "toucher":
                await self._touch(number, point)
            case "remplir" | "choisir":
                do = "fill" if gesture == "remplir" else "choose"
                context, place = self._find(number)
                code = f"ours.{do}({place}, {json.dumps(said)})"
                if not await self._run(context, code):
                    raise Bad(f"« {gesture} » n’a pas marché : {number}, « {said} »")
            case "valider":
                context, place = self._find(number)
                await self._run(context, f"ours.focus({place})")
                await self._press_enter()
            case "montrer":
                await self._reach(number)
            case "deplacer":
                await self._drag(*_read_point(point))
            case "zoomer" | "dezoomer":
                x, y = _read_point(point)
                turn = -120 if gesture == "zoomer" else 120
                for _ in range(3):
                    await self._mouse("mouseWheel", x, y, deltaX=0, deltaY=turn)
            case "fenetre":
                chosen = dict(self._count_windows()).get(number)
                if chosen is None:
                    raise Bad("aucune fenêtre n’a ce numéro")
                await self._go_to(chosen)
            case "retour":
                await self.call(
                    "Runtime.evaluate", self._here(), expression="history.back()"
                )
            case "relire":
                pass
            case _:
                raise Bad(f"« {gesture} » n’est pas un geste connu")
        return await self._see(gesture, known, pages)

    async def _see(self, gesture: str, known: set[str], pages: int) -> dict:
        """What the gesture did, in the window that it opened when it did."""
        try:
            await self._settle()
        finally:
            if gesture in SENDING and self.left:
                if site := _read_site(self.address):
                    self.seen[site] = max(time.monotonic(), self.seen.get(site, 0))
                # A viewer turns its pages without opening one.
                if gesture in TURNING and pages == self.pages:
                    self.pages += 1
        new = [one for one in self.windows if one not in known]
        if self.file:
            for one in new:
                # It was only there for the file.
                self._send("Target.closeTarget", {"targetId": one})
            return self._show_file()
        if new:
            await self._go_to(new[-1])
        return await self.read()

    async def _go_to(self, window: str) -> None:
        self.window = window
        await self.call("Target.activateTarget", targetId=window)

    async def _wait_for_site(self, gesture: str) -> None:
        """What is touched can turn a page: not before its time."""
        if gesture in TURNING and self.pages >= self.most:
            raise Bad(ENOUGH)
        if site := _read_site(self.address):
            rules = await self._read_rules(site, self.address)
            delay = max(rules.delay, SHORTEST_DELAY)
            await self._sleep(self.seen.get(site, 0) + delay - time.monotonic())

    async def _check_forms(self, number: int | None, said: str) -> None:
        """All that would leave with the form: a name is often in two fields, and other
        ones can be between them. Without a space, it is all read together, as an
        address is. With all that was typed on this site before."""
        place, new = -1, said
        if said:
            here, place = self._find(number)
        for context in {one[0] for one in self.shown if isinstance(one, tuple)}:
            skip = place if said and context == here else -1
            with suppress(Bad):
                said += f" {await self._run(context, f'ours.written({skip})')}"
        typed = self.typed.setdefault(_read_site(self.address), [])
        await _check("&".join(" ".join([*typed, said]).split()), UNSAID)
        if new:
            typed.append(new)
            del typed[:-MOST_TYPED]

    def _find(self, number: int | None) -> tuple[int, int]:
        """The frame and the place there of what has this number."""
        if number and number <= len(self.shown):
            found = self.shown[number - 1]
            if isinstance(found, tuple):
                return found
        raise Bad("« numero » : un de ceux que la page montre")

    async def _reach(self, number: int | None) -> tuple[float, float] | None:
        """Bring it into the view, and say where it is there."""
        context, place = self._find(number)
        one = await self._run(context, f"ours.at({place})", returnByValue=False)
        if not one:
            raise Bad(CHANGED)
        with suppress(Bad):
            session = self._here()
            await self.call("DOM.scrollIntoViewIfNeeded", session, objectId=one)
            found = await self.call("DOM.getContentQuads", session, objectId=one)
            for quad in found["quads"]:
                return sum(quad[::2]) / 4, sum(quad[1::2]) / 4
        return None

    async def _touch(self, number: int | None, point: tuple) -> None:
        if number is not None:
            context, place = self._find(number)
            await _check(str(await self._run(context, f"ours.leads({place})")), REFUSED)
        if number is None:
            point = _read_point(point)
        elif (point := await self._reach(number)) is None:
            await self._run(context, f"ours.press({place})")
            return
        await self._mouse("mouseMoved", *point)
        for what in ("mousePressed", "mouseReleased"):
            await self._mouse(what, *point, button="left", clickCount=1)

    async def _drag(self, x: float, y: float) -> None:
        """Bring this point to the middle of the view."""
        found = await self.call("Page.getLayoutMetrics", self._here())
        view = found["cssVisualViewport"]
        to = view["clientWidth"] / 2, view["clientHeight"] / 2
        await self._mouse("mouseMoved", x, y)
        await self._mouse("mousePressed", x, y, button="left", clickCount=1)
        for step in range(1, 6):
            part = step / 5
            there = x + (to[0] - x) * part, y + (to[1] - y) * part
            await self._mouse("mouseMoved", *there, button="left", buttons=1)
        await self._mouse("mouseReleased", *to, button="left", clickCount=1)

    async def _mouse(self, what: str, x: float, y: float, **more: object) -> None:
        given = {"type": what, "x": x, "y": y} | more
        await self.call("Input.dispatchMouseEvent", self._here(), **given)

    async def _press_enter(self) -> None:
        key = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13}
        for more in ({"type": "keyDown", "text": "\r"}, {"type": "keyUp"}):
            await self.call("Input.dispatchKeyEvent", self._here(), **key | more)

    # What it received

    async def keep(self, number: int | None) -> dict:
        """The image or the file, byte for byte as the site gave it."""
        if number is None and self.offered:
            return _hand_over(*self.offered)
        if number is None:
            number = self._largest()
        if not 0 < number <= len(self.shown):
            raise Bad("« numero » : un de ceux que la page montre")
        session, context = self.view
        if (
            self._here() != session
            or await self._run(context, "location.href") != self.address
        ):
            raise Bad(CHANGED)
        address = self.shown[number - 1]
        if isinstance(address, tuple):
            context, place = address
            address = str(await self._run(context, f"ours.source({place})"))
        if address.startswith("data:"):
            head, _, said = address.partition(",")
            content = unquote_to_bytes(said)
            if head.endswith(";base64"):
                content = b64decode(content)
            return _hand_over(self.address, self.address, content)
        # It is not asked for again: the site could refuse it, or give another one.
        found = self.received.get(address.partition("#")[0])
        if found is None:
            raise Bad("ce numéro n’est pas une image que la page a reçue")
        (target, request), given = found
        if (target, request) in self.flying:
            raise Bad("cette image n’est pas encore arrivée en entier : « relire »")
        # Its body would not even fit in one message.
        if self.images.get((target, request), ("", 0))[1] > LARGEST:
            raise Bad(TOO_LARGE)
        body = await self.call("Network.getResponseBody", target, requestId=request)
        return _hand_over(self.address, given, _decode(body))

    def _largest(self) -> int:
        if self.drawn:
            raise Bad(IN_PIECES)
        if not self.sizes:
            raise Bad(
                "cette page ne montre aucune image : donner le « numero » de celle"
                " qu’elle a reçue, s’il y en a une"
            )
        _, width, height, *_ = max(self.sizes, key=lambda one: one[1] * one[2])
        if sum(one[1:3] == [width, height] for one in self.sizes) >= MOSAIC:
            raise Bad(IN_PIECES)
        # A register that unrolls shows the page before or the one after too: the wrong
        # one would prove something else.
        near = [one for one in self.sizes if 2 * one[1] * one[2] >= width * height]
        near.sort(key=lambda one: -one[3])
        if len(near) > 1 and 2 * near[1][3] >= near[0][3]:
            raise Bad(
                "plusieurs grandes images dans la page : donner le « numero » de celle"
                " de l’acte, après l’avoir vue avec « montrer »"
            )
        number, *_, joined = near[0]
        if joined:
            raise Bad(IN_GRID if joined > 1 else JOINED)
        return number


async def _check(said: str, why: str) -> None:
    """Nothing leaves either when the tree does not answer, or when it is too long to
    be looked at."""
    if len(said) > LONGEST_CHECKED:
        raise Bad(why)
    try:
        masked = await asyncio.to_thread(withheld, said)
    except (OSError, RuntimeError, sqlite3.Error):
        masked = True
    if masked:
        raise Bad(why)


def _say_failure(status: int, paused: dict) -> str:
    if status == 401:
        return f"cette page demande un compte, {NOT_NOTHING}"
    if status:
        return f"le site répond {status}, {NOT_NOTHING}"
    return _say_wrong(paused["responseErrorReason"])


def _say_wrong(why: str) -> str:
    return f"cette page ne s’ouvre pas, {NOT_NOTHING} ({_cut(why)})"


def _read_site(address: str) -> str | None:
    """None when it does not go in https to the usual port."""
    try:
        said = urlsplit(address)
        fine = (
            said.scheme == "https"
            and said.port in (None, 443)
            and "@" not in said.netloc
        )
    except ValueError:
        return None
    return said.hostname if fine else None


def _read_point(point: tuple) -> tuple[int, int]:
    if None in point:
        raise Bad("« x » et « y » : un point de la vue, en pixels")
    return point


def _frames(tree: dict) -> list[str]:
    found = [tree["frame"]["id"]]
    for child in tree.get("childFrames", ()):
        found += _frames(child)
    return found


def _bound(fields: list[dict]) -> list[dict]:
    kept, room = [], SHOWN
    for one in fields:
        room -= len(json.dumps(one))
        if room < 0:
            break
        kept.append(one)
    return kept


def _cut(said: object, most: int = 200) -> str:
    return str(said)[:most]


def _decode(body: dict) -> bytes:
    said = str(body["body"])
    return b64decode(said) if body.get("base64Encoded") else said.encode()


def _is_whole(content: bytes, said: dict) -> bool:
    """Chrome says nothing of a file that was cut off on its way."""
    length = said.get("content-length", "")
    if length.isdecimal() and "content-encoding" not in said:
        return len(content) == int(length)
    return next(
        (
            end in content[-FOOT:]
            for start, end in ENDS.items()
            if content.startswith(start)
        ),
        True,
    )


def _hand_over(page: str, address: str, content: bytes) -> dict:
    if len(content) > LARGEST:
        raise Bad(TOO_LARGE)
    return {"page": page, "adresse": _cut(address, 2000), "contenu": content}


@asynccontextmanager
async def driving(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, seen: dict[str, float]
) -> AsyncIterator[Chrome]:
    """When it stops, so does what is done with it."""
    async with asyncio.TaskGroup() as tasks:
        chrome = Chrome(reader, writer, tasks, seen)
        listening = tasks.create_task(chrome.listen())
        yield chrome
        for task in (listening, *chrome.running):
            task.cancel()
