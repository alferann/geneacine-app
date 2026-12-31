import json
import os
import resource
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from add_proofs import add_proofs
from argon2 import PasswordHasher
from build_family import FAMILY, MEDIA
from desk_with_site import use_site
from fastapi.testclient import TestClient
from test_living import Family

from geneacine import agents, areas, password
from geneacine.app import create_app
from geneacine.application import open_application
from geneacine.importing import import_gramps
from geneacine.tree import batch, open_tree

FAKES = Path(__file__).with_name("fakes")
PAGE = "<h1>Mariages</h1><p>1838 : Firmin Tisserel et Eulalie Brisevent</p>"

# A test on a trapped tree that goes wrong stops alone, not the whole machine.
resource.setrlimit(resource.RLIMIT_AS, (2_000_000_000, resource.RLIM_INFINITY))

# In memory when there is such a place: the trees made here do not outlive the test,
# and SQLite waits for the disk at each batch.
if os.access("/dev/shm", os.W_OK):  # noqa: S108
    os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", "/dev/shm")  # noqa: S108


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """The default data folder is under it: never the real one, even by mistake. Nor the
    real Claude or Codex: what stands for them is found first, in every test."""
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("PATH", f"{FAKES}:{os.environ['PATH']}")
    return folder


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    """Never the real tree, even by mistake."""
    folder = tmp_path / "data"
    monkeypatch.setenv("GENEACINE_DATA", str(folder))
    monkeypatch.setenv("GENEACINE_MEDIA", str(MEDIA))
    return folder


@pytest.fixture(autouse=True)
def region_names(monkeypatch):
    """A few of them: the real ones are fetched, and may not be there."""
    file = Path(__file__).with_name("region_names.json")
    monkeypatch.setattr(areas, "NAMES", file)
    return file


@pytest.fixture(scope="session")
def ready(tmp_path_factory):
    """The invented family with its proofs and its leads, to be copied."""
    folder = tmp_path_factory.mktemp("ready")
    import_gramps(folder, FAMILY)
    add_proofs(folder)
    return folder


@pytest.fixture(scope="session")
def certificate(tmp_path_factory):
    """For an invented site in https on this machine."""
    folder = tmp_path_factory.mktemp("site")
    subprocess.run(  # noqa: S603
        "openssl req -x509 -newkey rsa:2048 -nodes -keyout key -out cert -days 2"
        " -subj /CN=site.invalid -addext subjectAltName=DNS:site.invalid".split(),
        cwd=folder,
        check=True,
        capture_output=True,
    )
    return folder


@pytest.fixture
def family(data):
    """An open batch in an empty tree."""
    with closing(open_tree(data)) as tree, batch(tree, "test", "a family"):
        yield Family(tree)


@pytest.fixture
def client(tmp_path, data, monkeypatch):
    """A browser that is signed in."""
    monkeypatch.setattr(password, "HASHER", PasswordHasher(1, 8, 1))
    password.set_password(data, "l'été à Valbrume")
    here = {"Origin": "https://127.0.0.1"}
    client = TestClient(
        create_app(tmp_path / "none"), "https://127.0.0.1", headers=here
    )
    client.post("/api/session", content="l'été à Valbrume").raise_for_status()
    return client


@pytest.fixture
def queue(client, ready, data, monkeypatch):
    """The queue of searches, on the invented family and somebody confidential."""
    from test_news import write
    from test_research import bear, conceal

    monkeypatch.setattr("geneacine.tree._write_gedcom", lambda tree: True)
    shutil.copytree(ready, data, dirs_exist_ok=True)
    write(data, lambda tree: (bear(tree), conceal(tree)))
    # The documents are read by themselves: only where that is what is tried.
    client.put("/api/reading/all", params={"running": False}).raise_for_status()
    return client


@pytest.fixture
def base(queue, data):
    with closing(open_application(data)) as base:
        base.row_factory = sqlite3.Row
        yield base


@pytest.fixture
def fakes(monkeypatch):
    """Two programs that stand for Claude and Codex, and know the same options."""
    monkeypatch.setattr(agents, "TICK", 0.05)


@pytest.fixture
def plan(home, fakes):
    """What they will do."""

    def write(**said):
        for name in ("claude", "codex"):
            (home / f"{name}.json").write_text(json.dumps(said))

    write()
    return write


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The real desk, with an invented site behind it."""
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "registre.png").write_bytes(
        (MEDIA / "actes" / "registre.png").read_bytes()
    )
    (folder / "releve.html").write_text(PAGE)
    use_site(folder, monkeypatch.setattr)
    return folder
