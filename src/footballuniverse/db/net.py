"""The one way the core importers reach the network: through the Football Data Service's shared limiter.

No third network layer: this module reuses ``fds.store.Store`` (``source_state``: request slots and cool-downs shared by every process
that uses the same SQLite file, persisted across restarts) and the FDS rules from ``fds.http``:

* a source must be live-enabled (``FU_LIVE_ALLOWED``, default ``wikidata,wikipedia`` = the sources whose terms permit polite automated
  use); Transfermarkt and Sofascore are never live here unless the owner enables them after the terms are confirmed;
* HTTP 403/429/503 and CAPTCHA pages put the source on cool-down (``Retry-After`` honoured; 1 h without it; 24 h for a CAPTCHA) and
  raise ``AccessRefused``: the caller stops, nothing is retried around a refusal;
* other failures (timeouts, 5xx, broken bodies) raise ``Transient``: a caller may try again later, each attempt takes a new slot.

Host processes share ``data/fds/host_state.sqlite`` (``FU_NET_STATE``). The FDS Docker container keeps its own volume: SQLite
locking does not work across the Docker Desktop VM boundary, so the two are not forced onto one file.
"""
from __future__ import annotations

import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.error import HTTPError, URLError

_SVC = Path(__file__).resolve().parents[3] / "services" / "football-data-service"
if _SVC.is_dir() and str(_SVC) not in sys.path:
    sys.path.insert(0, str(_SVC))

from fds.http import AccessRefused, LiveNotAllowed, retry_after_seconds  # noqa: E402
from fds.store import Store  # noqa: E402

__all__ = ["AccessRefused", "LiveNotAllowed", "Transient", "fetch", "store", "live_allowed", "MIN_INTERVAL", "retry_after_seconds"]

DEFAULT_LIVE = "wikidata,wikipedia"
MIN_INTERVAL = {"wikidata": 3.0, "wikipedia": 1.2, "statsbomb": 0.5}
_stores: dict = {}


class Transient(Exception):
    """A failure that is not a refusal (timeout, 5xx other than 503, unreadable body)."""


def state_path() -> Path:
    return Path(os.environ.get("FU_NET_STATE") or Path(__file__).resolve().parents[3] / "data" / "fds" / "host_state.sqlite")


def store() -> Store:
    p = str(state_path())
    if p not in _stores:
        _stores[p] = Store(p)
    return _stores[p]


def live_allowed() -> set:
    return {x.strip() for x in os.environ.get("FU_LIVE_ALLOWED", DEFAULT_LIVE).split(",") if x.strip()}


def _urllib(url: str, data, headers: dict, timeout: float) -> str:
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def fetch(source: str, url: str, form: dict | None = None, headers: dict | None = None, user_agent: str | None = None,
          timeout: float = 120.0, fetcher=None, sleep=time.sleep) -> str:
    """One polite request for ``source``. Raises LiveNotAllowed / AccessRefused / Transient; never retries a refusal."""
    if source not in live_allowed():
        raise LiveNotAllowed(f"live access for '{source}' is not enabled (FU_LIVE_ALLOWED); only local caches can be used")
    st = store().acquire_slot(source, MIN_INTERVAL.get(source, 5.0))
    if st[0] == "cooldown":
        raise AccessRefused(f"'{source}' is cooling down until {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st[1]))} ({st[2]}); not retrying")
    if st[1] > 0:
        sleep(st[1])
    h = {"User-Agent": user_agent or "FootballUniverseOfflineSim/0.1 (open-source offline football simulation; local cache)"}
    h.update(headers or {})
    data = urllib.parse.urlencode(form).encode() if form else None
    try:
        body = (fetcher or _urllib)(url, data, h, timeout)
    except HTTPError as e:
        if e.code in (403, 429, 503):
            wait = retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
            secs = wait if wait is not None else 3600.0
            store().set_cooldown(source, secs, f"HTTP {e.code}" + (f", Retry-After {int(wait)} s" if wait is not None else ", no Retry-After: 1 h"))
            raise AccessRefused(f"{source} answered HTTP {e.code}: refused; cool-down {int(secs)} s (shared, persisted); not retrying") from e
        raise Transient(f"{source} HTTP {e.code}") from e
    except (URLError, TimeoutError, OSError) as e:
        raise Transient(f"{source}: network error {getattr(e, 'reason', e)}") from e
    if "captcha" in body[:4000].lower():
        store().set_cooldown(source, 86400, "CAPTCHA page")
        raise AccessRefused(f"{source} returned a CAPTCHA page: stopping (no bypass)")
    return body
