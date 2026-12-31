"""Who gets in: the sessions, and what is refused without one.

Everything is refused unless `Guard` lets it through. A route added elsewhere is
closed without its author having to think of it.
"""

import asyncio
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock
from urllib.parse import quote, urlencode

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect, HTTPConnection
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.websockets import WebSocketClose

from .application import open_application
from .password import LONGEST, is_right

log = logging.getLogger(__name__)

THIS_MACHINE = ("127.0.0.1", "localhost")
LOGIN = "/connexion.html"
# What goes through the login: the view, who and what is open in it, its filters, and
# the sheet of what is new.
# The interface has the same list, in address.ts.
ADDRESS = (
    *("vue", "centre", "personne", "document", "avec", "trajet", "branche", "moment"),
    *("qui", "type", "lieu", "depuis", "jusqua", "tri"),
    *("nouveautes", "annuler", "recherches"),
)
# What the login page needs beside its own files, to be installed on a phone.
INSTALL = (
    "/manifest.webmanifest",
    "/icone.svg",
    "/icone-192.png",
    "/icone-512.png",
)
PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/session"),
    ("POST", "/api/session"),
    *(("GET", path) for path in (LOGIN, *INSTALL)),
}

# The prefix forbids another host or an unencrypted page to set it.
COOKIE = "__Host-geneacine"
DAY = 24 * 3600
SESSION = 30 * DAY
# The browser keeps its token longer than the session, to stay a known one.
KNOWN = 365 * DAY
BROWSERS_KEPT = 20
# Seconds to wait after the first wrong password, the second...
WAITS = (0, 0, 2, 4, 8, 15, 30, 60)
# Somebody could send a password one byte at a time, on a thousand connections.
SLOWEST = 10
READ_AT_ONCE = 20

HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self';"
        " frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


class NoPassword(Exception):
    """None was ever chosen."""


class WrongPassword(Exception):
    pass


class TooSoon(Exception):
    """Too many wrong passwords: the next try is in `seconds`."""

    def __init__(self, seconds: int):
        super().__init__(seconds)
        self.seconds = seconds


@dataclass
class Tries:
    wrong: int = 0
    next_at: float = 0


class Door:
    """Opens and closes the sessions.

    Behind a proxy every request comes from the same address, so the wrong passwords
    are counted for each known browser, and together for all the others. Somebody who
    keeps trying slows the others down, but not a browser that was signed in before.
    """

    def __init__(self, data: Path):
        self.data = data
        self.tries: dict[bytes | None, Tries] = {}
        self.counting = Lock()
        # One hash at a time, whatever the number of requests: the memory is short.
        self.hashing = Lock()

    def has_password(self) -> bool:
        with closing(open_application(self.data)) as base:
            return _hash(base) is not None

    def is_open(self, token: str | None) -> bool:
        if not token:
            return False
        with closing(open_application(self.data)) as base:
            return _known(base, token, since=int(time.time()))

    def open(self, token: str | None, password: str) -> str:
        """The token of a new session, which replaces the one this browser had."""
        with closing(open_application(self.data)) as base:
            expected = _hash(base)
            known = bool(token) and _known(base, token)
        if expected is None:
            raise NoPassword
        browser = _fingerprint(token) if known else None
        self._count(browser)
        with self.hashing:
            right = is_right(password, expected)
        new = secrets.token_urlsafe(32)
        if not right or not self._keep(new, browser, expected):
            raise WrongPassword
        with self.counting:
            self.tries.pop(browser, None)
        return new

    def knows(self, token: str | None) -> bool:
        """Whether this browser was signed in once, even if it no longer is."""
        with closing(open_application(self.data)) as base:
            return bool(token) and _known(base, token)

    def close(self, token: str) -> None:
        with closing(open_application(self.data)) as base:
            base.execute(
                "UPDATE browser SET open_until = 0 WHERE fingerprint = ?",
                (_fingerprint(token),),
            )

    def _count(self, browser: bytes | None) -> None:
        """Count a try as wrong before knowing, so that many at once gain nothing."""
        with self.counting:
            now = time.monotonic()
            tries = self.tries.setdefault(browser, Tries())
            if now < tries.next_at:
                raise TooSoon(math.ceil(tries.next_at - now))
            tries.next_at = now + WAITS[min(tries.wrong, len(WAITS) - 1)]
            tries.wrong += 1

    def _keep(self, token: str, old: bytes | None, expected: str) -> bool:
        with closing(open_application(self.data)) as base:
            base.execute("BEGIN IMMEDIATE")
            # Not if the password was replaced while this one was checked.
            kept = base.execute(
                "INSERT INTO browser (fingerprint, open_until)"
                " SELECT ?, ? FROM password WHERE hash = ?",
                (_fingerprint(token), int(time.time()) + SESSION, expected),
            ).rowcount
            base.execute("DELETE FROM browser WHERE fingerprint = ?", (old,))
            base.execute(
                "DELETE FROM browser WHERE id NOT IN"
                " (SELECT id FROM browser ORDER BY id DESC LIMIT ?)",
                (BROWSERS_KEPT,),
            )
            base.execute("COMMIT" if kept else "ROLLBACK")
        return bool(kept)


def _hash(base: sqlite3.Connection) -> str | None:
    row = base.execute("SELECT hash FROM password").fetchone()
    return row and row[0]


def _known(base: sqlite3.Connection, token: str, since: int = -1) -> bool:
    return bool(
        base.execute(
            "SELECT 1 FROM browser WHERE fingerprint = ? AND open_until > ?",
            (_fingerprint(token), since),
        ).fetchone()
    )


def _fingerprint(token: str) -> bytes:
    return sha256(token.encode()).digest()


class Guard:
    """Refuses what has no session, and puts the security headers on every answer."""

    def __init__(self, app: ASGIApp, door: Door, frontend: Path):
        self.app = app
        self.door = door
        self.frontend = frontend

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        answer = await self._refusal(HTTPConnection(scope)) or self.app
        if scope["type"] != "http":
            refused = answer is not self.app
            await (WebSocketClose(1008) if refused else answer)(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(HEADERS)
                # The build names its files after their content: they never change.
                lasting = scope["path"].startswith("/assets/")
                headers["Cache-Control"] = (
                    "private, max-age=31536000, immutable"
                    if lasting and message["status"] in (200, 206, 304)
                    else "no-store"
                )
            await send(message)

        await answer(scope, receive, send_with_headers)

    async def _refusal(self, request: HTTPConnection) -> Response | None:
        # Tailscale marks so what its Funnel brings from the whole Internet.
        if "tailscale-funnel-request" in request.headers:
            return JSONResponse({"detail": "Pas depuis Internet."}, 403)
        method = request.scope.get("method", "WEBSOCKET")
        method = "GET" if method == "HEAD" else method
        if method != "GET" and not _from_here(request):
            return JSONResponse({"detail": "Demande venue d’une autre page."}, 403)
        path = request.scope["path"]
        if (method, path) in PUBLIC:
            return None
        # Read each time: the interface can be built again under a running server.
        # Before the database: this page is the one that says it cannot be read.
        if method == "GET" and path in _login_files(self.frontend):
            return None
        token = request.cookies.get(COOKIE)
        try:
            if await run_in_threadpool(self.door.is_open, token):
                return None
        except (OSError, sqlite3.Error) as error:
            log.error("application.sqlite cannot be read: %r", error)
            if not _wants_a_page(request, method):
                return JSONResponse({"detail": "Le serveur a un problème."}, 503)
        if _wants_a_page(request, method):
            said = request.query_params if path == "/" else {}
            asked = {name: said[name] for name in ADDRESS if said.get(name)}
            query = f"?{urlencode(asked, quote_via=quote)}" if asked else ""
            return RedirectResponse(LOGIN + query, 303)
        return JSONResponse({"detail": "Il faut se connecter."}, 401)


def _wants_a_page(request: HTTPConnection, method: str) -> bool:
    return method == "GET" and "text/html" in request.headers.get("accept", "")


def _from_here(request: HTTPConnection) -> bool:
    """Whether a page of ours sent it. The host itself was checked before."""
    scheme, _, host = request.headers.get("origin", "").partition("://")
    if host != request.headers.get("host"):
        return False
    return scheme == "https" or (
        scheme == "http" and host.partition(":")[0] in THIS_MACHINE
    )


def _login_files(frontend: Path) -> set[str]:
    """The scripts, styles and fonts of the login page, as the build lists them."""
    try:
        chunks = json.loads((frontend / ".vite" / "manifest.json").read_text())
    except (OSError, ValueError):
        return set()  # not built, or being built
    files, seen, left = set(), set(), [LOGIN.removeprefix("/")]
    while left:
        name = left.pop()
        if name in seen:
            continue
        seen.add(name)
        chunk = chunks.get(name, {"file": name})
        files.update([chunk["file"], *chunk.get("css", []), *chunk.get("assets", [])])
        left += chunk.get("imports", [])
    return {f"/{file}" for file in files}


def known_hosts() -> list[str]:
    """This machine, and the names that GENEACINE_HOSTS adds, separated by commas."""
    added = os.environ.get("GENEACINE_HOSTS", "").replace(",", " ").split()
    for host in added:
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            raise ValueError(
                f"GENEACINE_HOSTS: {host!r} is not a whole name, without https:// or *"
            )
    return [*THIS_MACHINE, *(host.lower() for host in added)]


def protect(app: FastAPI, data: Path, frontend: Path) -> None:
    door = Door(data)
    # The passwords being received from browsers never seen before.
    strangers = 0
    app.add_middleware(Guard, door=door, frontend=frontend)

    @app.get("/api/session")
    def session(request: Request) -> dict[str, bool]:
        token = request.cookies.get(COOKIE)
        return {"open": door.is_open(token), "password": door.has_password()}

    @app.post("/api/session", status_code=204)
    async def sign_in(request: Request) -> Response:
        """The body is the password, as plain text."""
        nonlocal strangers
        token = request.cookies.get(COOKIE)
        stranger = not await run_in_threadpool(door.knows, token)
        if stranger and strangers >= READ_AT_ONCE:
            raise HTTPException(503, "Trop de demandes. Réessayez dans un instant.")
        strangers += stranger
        try:
            password = await _short_text(request)
        finally:
            strangers -= stranger
        try:
            new = await run_in_threadpool(door.open, token, password)
        except NoPassword:
            raise HTTPException(503, "Aucun mot de passe n’est choisi.") from None
        except WrongPassword:
            raise HTTPException(401, "Ce n’est pas le bon mot de passe.") from None
        except TooSoon as error:
            seconds = error.seconds
            raise HTTPException(
                429,
                "Trop d’essais. Réessayez dans"
                f" {seconds} seconde{'s' if seconds > 1 else ''}.",
                {"Retry-After": str(seconds)},
            ) from None
        response = Response(status_code=204)
        response.set_cookie(
            COOKIE, new, KNOWN, secure=True, httponly=True, samesite="strict"
        )
        return response

    @app.delete("/api/session", status_code=204)
    def sign_out(request: Request) -> None:
        door.close(request.cookies[COOKIE])


async def _short_text(request: Request) -> str:
    """The body, given up as soon as it is too long for a password."""
    body = b""
    try:
        async with asyncio.timeout(SLOWEST):
            async for part in request.stream():
                body += part
                if len(body) > LONGEST:
                    raise HTTPException(413, "Ce mot de passe est trop long.")
    except (TimeoutError, ClientDisconnect):
        raise HTTPException(408, "Le mot de passe n’est pas arrivé.") from None
    try:
        return body.decode()
    except UnicodeDecodeError:
        raise HTTPException(400, "Ce mot de passe est illisible.") from None
