import asyncio
import json
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Lock
from types import SimpleNamespace

import pytest
from argon2 import PasswordHasher
from fastapi import APIRouter, WebSocket
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from starlette.routing import Mount
from starlette.websockets import WebSocketDisconnect

from geneacine import access, password
from geneacine.app import create_app
from geneacine.password import set_password

PASSWORD = "l'été à Valbrume"  # noqa: S105
HERE = {"Origin": "https://127.0.0.1"}
PAGE = {"Accept": "text/html,*/*"}


@pytest.fixture(autouse=True)
def quick_hash(monkeypatch):
    monkeypatch.setattr(password, "HASHER", PasswordHasher(1, 8, 1))


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = SimpleNamespace(value=1_000_000.0)
    fake = SimpleNamespace(time=lambda: now.value, monotonic=lambda: now.value)
    monkeypatch.setattr(access, "time", fake)
    return now


@pytest.fixture
def frontend(tmp_path):
    """What a build looks like."""
    folder = tmp_path / "dist"
    chunks = {
        "connexion.html": {
            "file": "assets/login.js",
            "assets": ["assets/opening.js"],
            "imports": ["_shared.js"],
        },
        "_shared.js": {
            "file": "assets/shared.js",
            "css": ["assets/shared.css"],
            "assets": ["assets/font.woff2"],
            "imports": ["_shared.js"],
        },
        "index.html": {"file": "assets/tree.js", "imports": ["_shared.js"]},
    }
    names = ["index.html", *(path[1:] for path in (access.LOGIN, *access.INSTALL))]
    names += [
        f"assets/{name}"
        for name in (
            *("login.js", "opening.js", "shared.js", "shared.css", "font.woff2"),
            "tree.js",
        )
    ]
    for name in names:
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"content of {name}")
    (folder / ".vite").mkdir()
    (folder / ".vite/manifest.json").write_text(json.dumps(chunks))
    return folder


@pytest.fixture
def app(data, frontend):
    set_password(data, PASSWORD)
    return create_app(frontend)


def browser(app):
    # Over HTTPS, since the client does not send a Secure cookie otherwise.
    return TestClient(app, base_url="https://127.0.0.1", follow_redirects=False)


def sign_in(client, word=PASSWORD, **headers):
    return client.post("/api/session", content=word, headers=HERE | headers)


@pytest.fixture
def stranger(app):
    return browser(app)


@pytest.fixture
def client(app):
    client = browser(app)
    assert sign_in(client).status_code == 204
    return client


def every_route(app):
    for route in iter_route_contexts(app.routes):
        if isinstance(route.original_route, Mount):
            yield "GET", f"{route.original_route.path}/index.html"
        else:
            for method in route.methods or ["GET"]:
                yield method, route.path


def test_every_route_is_closed_without_a_session(app, stranger):
    @app.get("/api/added-later")
    def added_later():
        return "secret"

    @app.post("/added/{key}")
    def added_too(key: str):
        return "secret"

    router = APIRouter(prefix="/api")
    router.add_api_route("/in-a-router", added_later)
    app.include_router(router)

    # The app keeps the mounted interface last: what follows it is never reached.
    app.router.routes.sort(key=lambda route: isinstance(route, Mount))
    routes = set(every_route(app))
    assert {("GET", "/api/added-later"), ("POST", "/added/{key}")} < routes
    assert ("GET", "/api/in-a-router") in routes
    assert ("GET", "/index.html") in routes
    for method, path in routes - access.PUBLIC:
        answer = stranger.request(method, path, headers=HERE)
        assert answer.status_code == 401, (method, path)
        assert "secret" not in answer.text


def test_only_the_login_page_is_public(frontend, stranger, client):
    files = [f"/{f.relative_to(frontend)}" for f in frontend.rglob("*") if f.is_file()]
    shown = {file for file in files if stranger.get(file).status_code == 200}
    assert shown == {
        "/connexion.html",
        "/manifest.webmanifest",
        "/icone.svg",
        "/icone-192.png",
        "/icone-512.png",
        "/assets/login.js",
        "/assets/opening.js",
        "/assets/shared.js",
        "/assets/shared.css",
        "/assets/font.woff2",
    }
    assert client.get("/").text == "content of index.html"
    assert client.get("/assets/tree.js").status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/connexion.html/",
        "//connexion.html",
        "/connexion.html/../index.html",
        "/assets/login.js/../tree.js",
        "/api/health/",
        "/api/health/../ancestry",
        "/CONNEXION.HTML",
        "",
        "/nowhere",
    ],
)
def test_no_path_goes_around(app, path):
    # Straight to the application: a client would tidy the dots up.
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": [(b"host", b"127.0.0.1")],
    }
    sent = []

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, None, send))
    assert sent[0]["status"] == 401


def test_a_page_asked_without_a_session_leads_to_the_login(stranger):
    for path in ("/", "/index.html", "/nowhere"):
        answer = stranger.get(path, headers=PAGE)
        assert (answer.status_code, answer.headers["location"]) == (303, access.LOGIN)
    for asked, kept in (
        ("centre=I%201%0d%0aX&next=//evil.example", "?centre=I%201%0D%0AX"),
        ("personne=I%262&centre=I1&next=//evil", "?centre=I1&personne=I%262"),
        ("next=//evil.example&centre=", ""),
        ("document=O1&qui=I1&vue=index&evil=1", "?vue=index&document=O1&qui=I1"),
        ("annuler=a12&nouveautes=oui&evil=1", "?nouveautes=oui&annuler=a12"),
        ("recherches=oui", "?recherches=oui"),
        ("personne=I2&vue=flux&centre=I1", "?vue=flux&centre=I1&personne=I2"),
        (
            "branche=I5&vue=trajets&trajet=vie~P1~P2",
            "?vue=trajets&trajet=vie~P1~P2&branche=I5",
        ),
        ("moment=E1&vue=chronologie", "?vue=chronologie&moment=E1"),
    ):
        answer = stranger.get(f"/?{asked}", headers=PAGE)
        assert answer.headers["location"] == access.LOGIN + kept


def test_the_login_page_follows_a_new_build(frontend, stranger):
    listing = frontend / ".vite/manifest.json"
    (frontend / "assets/login2.js").write_text("new")
    assert stranger.get("/assets/login2.js").status_code == 401
    listing.write_text(listing.read_text().replace("login.js", "login2.js"))
    assert stranger.get("/assets/login2.js").text == "new"


def test_the_login_page_does_not_lead_to_itself_when_it_is_not_built(data, tmp_path):
    stranger = browser(create_app(tmp_path / "none"))
    assert stranger.get(access.LOGIN, headers=PAGE).status_code == 404


def test_a_websocket_needs_a_session_and_our_own_page(app, stranger, client):
    @app.websocket("/live")
    async def live(socket: WebSocket):
        await socket.accept()
        await socket.send_text("secret")

    app.router.routes.insert(0, app.router.routes.pop())
    refused = [
        (stranger, HERE),
        (client, {}),
        (client, {"Origin": "https://a.example"}),
    ]
    for who, headers in refused:
        with pytest.raises(WebSocketDisconnect):
            with who.websocket_connect("wss://127.0.0.1/live", headers=headers):
                pass
    with client.websocket_connect("wss://127.0.0.1/live", headers=HERE) as socket:
        assert socket.receive_text() == "secret"


def test_the_cookie_is_closed_and_its_token_is_not_kept(stranger, data):
    header = sign_in(stranger).headers["set-cookie"]
    assert header.startswith("__Host-geneacine=")
    attributes = {part.strip().lower() for part in header.split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= attributes
    assert not any(part.startswith("domain") for part in attributes)
    token = stranger.cookies[access.COOKIE]
    content = (data / "application.sqlite").read_bytes()
    assert token.encode() not in content
    assert PASSWORD.encode() not in content
    assert b"$argon2id$" in content


def test_the_files_are_for_their_owner_only(app, data):
    assert stat.S_IMODE(data.stat().st_mode) == 0o700
    assert stat.S_IMODE((data / "application.sqlite").stat().st_mode) == 0o600


def test_a_wrong_password_opens_nothing(stranger):
    for word in ("", PASSWORD + " ", PASSWORD.upper()):
        browser_ = browser(stranger.app)
        stranger.app.middleware_stack = None  # a new door, not slowed down
        answer = sign_in(browser_, word)
        assert answer.status_code == 401
        assert "set-cookie" not in answer.headers
        assert browser_.get("/").status_code == 401


def test_an_invented_token_opens_nothing(stranger):
    for token in ("x", "", "' OR 1=1 --"):
        cookie = {"Cookie": f"{access.COOKIE}={token}"}
        assert stranger.get("/", headers=cookie).status_code == 401


def test_the_same_accents_typed_in_another_way_are_right(stranger):
    assert sign_in(stranger, "l'e\u0301te\u0301 a\u0300 Valbrume").status_code == 204


def test_a_session_ends_by_itself(client, clock):
    clock.value += access.SESSION - 1
    assert client.get("/").status_code == 200
    clock.value += 1
    assert client.get("/").status_code == 401


def test_a_session_outlives_a_restart(client, frontend):
    cookie = {"Cookie": f"{access.COOKIE}={client.cookies[access.COOKIE]}"}
    restarted = browser(create_app(frontend))
    assert restarted.get("/", headers=cookie).status_code == 200


def test_signing_out_ends_this_session_only(app, client):
    other = browser(app)
    sign_in(other)
    copy = {"Cookie": f"{access.COOKIE}={client.cookies[access.COOKIE]}"}
    assert client.delete("/api/session", headers=HERE).status_code == 204
    assert browser(app).get("/", headers=copy).status_code == 401
    assert other.get("/").status_code == 200


def test_signing_in_again_ends_the_session_it_replaces(app, client):
    copy = {"Cookie": f"{access.COOKIE}={client.cookies[access.COOKIE]}"}
    assert sign_in(client).status_code == 204
    assert client.get("/").status_code == 200
    assert browser(app).get("/", headers=copy).status_code == 401


def test_a_new_password_ends_every_session_at_once(client, data):
    set_password(data, "un autre mot de passe")
    assert client.get("/").status_code == 401
    assert sign_in(client).status_code == 401
    assert sign_in(client, "un autre mot de passe").status_code == 204


def test_the_old_password_opens_nothing_while_it_is_replaced(
    stranger, data, monkeypatch
):
    def slow(word, expected):
        set_password(data, "un autre mot de passe")
        return True

    monkeypatch.setattr(access, "is_right", slow)
    assert sign_in(stranger).status_code == 401
    assert stranger.get("/").status_code == 401


def test_without_a_password_nothing_opens(data, frontend):
    stranger = browser(create_app(frontend))
    assert stranger.get("/api/session").json() == {"open": False, "password": False}
    assert stranger.get("/").status_code == 401
    assert sign_in(stranger, "").status_code == 503


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "https://a.example",
        "https://127.0.0.1.a.example",
        "https://127.0.0.1:3000",
        "ftp://127.0.0.1",
        "http://[",
    ],
)
def test_another_page_writes_nothing(client, app, origin):
    @app.put("/api/thing")
    def thing():
        return "written"

    app.router.routes.insert(0, app.router.routes.pop())
    headers = {} if origin is None else {"Origin": origin}
    for method, path in [
        ("PUT", "/api/thing"),
        ("POST", "/api/session"),
        ("DELETE", "/api/session"),
    ]:
        assert client.request(method, path, headers=headers).status_code == 403
    assert client.get("/").status_code == 200
    assert client.put("/api/thing", headers=HERE).json() == "written"


def test_an_unencrypted_page_writes_only_on_this_machine(app, monkeypatch, frontend):
    monkeypatch.setenv("GENEACINE_HOSTS", "arbre.example")
    app = create_app(frontend)
    for host, status in {
        "http://127.0.0.1:8200": 204,
        "http://localhost:8200": 204,
        "http://arbre.example": 403,
        "https://arbre.example": 204,
    }.items():
        client = TestClient(app, base_url=host)
        answer = client.post("/api/session", content=PASSWORD, headers={"Origin": host})
        assert answer.status_code == status, host


def test_the_known_hosts_are_whole_names(monkeypatch, frontend):
    monkeypatch.setenv("GENEACINE_HOSTS", "Arbre.example, autre.example")
    app = create_app(frontend)
    for host, status in {
        "arbre.example": 200,
        "autre.example": 200,
        "x.example": 400,
    }.items():
        client = TestClient(app, base_url=f"https://{host}")
        assert client.get("/api/health").status_code == status
    for host in ("*", "*.example", "https://arbre.example", "arbre.example:443"):
        monkeypatch.setenv("GENEACINE_HOSTS", host)
        with pytest.raises(ValueError, match="GENEACINE_HOSTS"):
            create_app(frontend)


def test_nothing_is_given_to_the_whole_internet(client):
    from_funnel = {"Tailscale-Funnel-Request": "?1"}
    for path in ("/", "/connexion.html", "/api/session", "/api/health"):
        assert client.get(path, headers=from_funnel).status_code == 403


def test_repeated_wrong_passwords_wait_longer_and_longer(stranger, clock):
    waits = []
    for _ in range(12):
        answer = sign_in(stranger, "wrong")
        if answer.status_code == 429:
            waits.append(int(answer.headers["retry-after"]))
            # Even the right one: otherwise the answer would tell which it is.
            assert sign_in(stranger).status_code == 429
            clock.value += waits[-1]
            answer = sign_in(stranger, "wrong")
        assert answer.status_code == 401
    assert waits[:6] == [2, 4, 8, 15, 30, 60]
    assert set(waits[6:]) == {60}
    clock.value += 60
    assert sign_in(stranger).status_code == 204


def test_an_address_header_does_not_help_to_try_more(stranger):
    answers = [
        sign_in(stranger, "wrong", **{"X-Forwarded-For": f"100.64.0.{i}"}).status_code
        for i in range(5)
    ]
    assert answers == [401, 401, 401, 429, 429]


def test_a_stranger_does_not_slow_a_known_browser_down(app, stranger, client):
    client.delete("/api/session", headers=HERE)
    for _ in range(10):
        sign_in(stranger, "wrong")
    assert sign_in(stranger).status_code == 429
    assert sign_in(client).status_code == 204
    # Neither does it stop the sessions already open.
    assert client.get("/").status_code == 200


def test_a_known_browser_is_slowed_down_too(client):
    answers = [sign_in(client, "wrong").status_code for _ in range(5)]
    assert answers == [401, 401, 401, 429, 429]


def test_many_tries_at_once_hash_a_few_times_one_by_one(app, monkeypatch):
    running, hashed = Lock(), []

    def check(word, expected):
        assert running.acquire(blocking=False), "two hashes at once"
        hashed.append(word)
        running.release()
        return False

    monkeypatch.setattr(access, "is_right", check)
    with TestClient(app, base_url="https://127.0.0.1") as client:
        with ThreadPoolExecutor(20) as pool:
            answers = list(
                pool.map(lambda _: sign_in(client, "wrong").status_code, range(60))
            )
    assert sorted(set(answers)) == [401, 429]
    assert len(hashed) == 3


def test_a_long_body_is_not_read_to_its_end(stranger, monkeypatch):
    monkeypatch.setattr(access, "is_right", None)  # never reached
    sent = []

    def endless():
        for _ in range(1000):
            sent.append(1)
            yield b"x" * 1000

    assert sign_in(stranger, endless()).status_code == 413
    assert sign_in(stranger, b"\xff").status_code == 400


def test_the_known_browsers_are_not_kept_without_end(app, data):
    for _ in range(access.BROWSERS_KEPT + 3):
        assert sign_in(browser(app)).status_code == 204
    with closing(sqlite3.connect(data / "application.sqlite")) as base:
        count = base.execute("SELECT count(*) FROM browser").fetchone()[0]
    assert count == access.BROWSERS_KEPT


def test_the_headers_are_on_every_answer(stranger, client):
    for answer in (
        stranger.get("/"),
        stranger.get(access.LOGIN),
        sign_in(stranger, "wrong"),
        client.get("/"),
        client.get("/api/nowhere"),
    ):
        assert "default-src 'self'" in answer.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.headers["referrer-policy"] == "same-origin"
        assert answer.headers["cache-control"] == "no-store"
    assert "immutable" in client.get("/assets/tree.js").headers["cache-control"]
    # Otherwise the refusal would last after the login.
    assert stranger.get("/assets/tree.js").headers["cache-control"] == "no-store"


def test_a_broken_database_lets_nobody_in(client, data):
    (data / "application.sqlite").write_bytes(b"not a database" * 100)
    assert client.get("/api/tree").status_code == 503
    # The page that says so still has its scripts and styles.
    assert client.get("/", headers=PAGE).headers["location"] == access.LOGIN
    assert client.get("/assets/login.js").status_code == 200


def slow_sign_in(app, token=None, gone=False):
    """A password announced, of which only one byte comes."""
    parts = [{"type": "http.request", "body": b"x", "more_body": True}]
    headers = [(b"host", b"127.0.0.1"), (b"origin", b"https://127.0.0.1")]
    if token:
        headers.append((b"cookie", f"{access.COOKIE}={token}".encode()))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/session",
        "query_string": b"",
        "headers": headers,
    }

    async def receive():
        if parts:
            return parts.pop()
        if gone:
            return {"type": "http.disconnect"}
        await asyncio.Event().wait()

    async def run():
        sent = []

        async def send(message):
            sent.append(message)

        await app(scope, receive, send)
        return sent[0]["status"]

    return run()


def test_passwords_that_never_come_do_not_pile_up(app, client, monkeypatch):
    monkeypatch.setattr(access, "SLOWEST", 0.5)

    async def many():
        slow = [slow_sign_in(app) for _ in range(access.READ_AT_ONCE + 30)]
        known = slow_sign_in(app, client.cookies[access.COOKIE])
        *strangers, one = await asyncio.gather(*slow, known)
        return strangers, one

    strangers, known = asyncio.run(many())
    assert sorted(strangers) == [408] * access.READ_AT_ONCE + [503] * 30
    # Those who fill the queue do not shut a known browser out of it.
    assert known == 408
    assert sign_in(client).status_code == 204


def test_a_connection_cut_in_the_middle_is_not_an_error(app):
    assert asyncio.run(slow_sign_in(app, gone=True)) == 408


def test_a_build_in_progress_does_not_stop_who_is_signed_in(client, frontend):
    (frontend / ".vite/manifest.json").write_text('{"connexion.html": {"fi')
    assert client.get("/").status_code == 200


def test_a_lost_database_lets_nobody_in(client, data):
    (data / "application.sqlite").unlink()
    assert client.get("/").status_code == 401
    assert sign_in(client).status_code == 503
