"""The web application: the API, and the built interface when there is one."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    ancestry,
    atlas,
    chronology,
    climbing,
    comparing,
    confine,
    deciphering,
    editing,
    filing,
    fun_facts,
    gallery,
    gaps,
    linking,
    migrations,
    news,
    next_page,
    origins,
    person,
    portraits,
    research,
    saving,
    search,
)
from .access import known_hosts, protect
from .bin import tidy
from .images import Images
from .tree import data_folder

log = logging.getLogger(__name__)
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(frontend: Path = FRONTEND) -> FastAPI:
    app = FastAPI(title="geneacine", docs_url=None, redoc_url=None, openapi_url=None)
    # Inside the guard: what is refused is not even compressed.
    # Level 4 is several times faster than the default 9 on the map files, for nearly
    # the same size.
    app.add_middleware(GZipMiddleware, compresslevel=4)
    protect(app, data_folder(), frontend)
    # Without this, a page visited elsewhere could reach the app by DNS rebinding.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=known_hosts())
    parts = (ancestry, atlas, chronology, climbing, comparing, deciphering, editing)
    others = (filing, fun_facts, gallery, gaps, linking, migrations, news, next_page)
    for part in (*parts, *others, origins, person, portraits, research, search):
        app.include_router(part.router)
    app.add_exception_handler(saving.Refused, saving.tell)
    # It may have been stopped between the tree and a file.
    tidy(data_folder())
    app.state.images = Images(data_folder())
    # The photos on their way from the browser.
    app.state.receiving = 0
    if open_door := confine.missing():
        log.warning("The documents are less protected: %s", open_door)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    return app
