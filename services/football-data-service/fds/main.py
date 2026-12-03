"""Composition: the ORIGINAL upstream FastAPI app (Transfermarkt scraper, routes unchanged) + the v2 data-service router.

Policy layer for the legacy scraper routes: they stay backwards compatible but are cache-first and gated. Without the owner's
explicit approval (env FDS_LIVE_ALLOWED containing "transfermarkt") a legacy route answers from the local cache or returns
HTTP 403 explaining why - the service never crawls Transfermarkt on its own."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parent / "upstream"
if UPSTREAM.exists() and str(UPSTREAM) not in sys.path:
    sys.path.insert(0, str(UPSTREAM))

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters import build_adapters
from .api import make_router
from .http import Http, live_allowed
from .jobs import Runner
from .store import Store, sha256_text

LEGACY_PREFIXES = ("/competitions", "/clubs", "/players")


def build_app(data_dir: str = None, store: Store = None, http: Http = None, background: bool = True) -> FastAPI:
    data_dir = data_dir or os.environ.get("FDS_DATA", "/data")
    store = store or Store(os.path.join(data_dir, "fds.sqlite"))
    http = http or Http(store)
    adapters = build_adapters(http, os.environ.get("FDS_OPENFOOTBALL") or None, os.environ.get("FDS_PACKS") or None, os.environ.get("FDS_TM_CACHE") or None)
    runner = Runner(store, adapters)
    try:
        from app.main import app as upstream           # the unchanged upstream application, reused rather than rewritten
        app = upstream
    except Exception:                                  # unit tests without the upstream dependencies
        app = FastAPI(title="Football Data Service")
    app.title = "Football Data Service (fork of felipeall/transfermarkt-api, MIT)"
    app.include_router(make_router(store, runner, background))

    @app.middleware("http")
    async def legacy_gate(request: Request, call_next):
        if request.url.path.startswith(LEGACY_PREFIXES) and request.method == "GET":
            key = "legacy|" + str(request.url.path) + "?" + str(request.url.query)
            hit = store.cache_get("legacy:" + sha256_text(key))
            if hit is not None:
                return JSONResponse(content=__import__("json").loads(hit), headers={"X-FDS-Cache": "hit"})
            if "transfermarkt" not in live_allowed():
                return JSONResponse(status_code=403, content={"detail": "Live Transfermarkt access is disabled (its terms do not allow bulk automated use). "
                                                                      "Serve from cache/packs, or the owner may approve it explicitly with FDS_LIVE_ALLOWED=transfermarkt."})
            resp = await call_next(request)
            if resp.status_code == 200:
                body = b"".join([c async for c in resp.body_iterator])
                store.cache_put("legacy:" + sha256_text(key), "transfermarkt", body.decode("utf-8"), 7 * 86400)
                return JSONResponse(content=__import__("json").loads(body), headers={"X-FDS-Cache": "miss"})
            return resp
        return await call_next(request)

    app.state.store, app.state.runner = store, runner
    if background:
        runner.start()
    return app


def get_app() -> FastAPI:
    return build_app()
