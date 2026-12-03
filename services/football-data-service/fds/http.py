"""Polite, cache-first HTTP for adapters.

* cache first: a cached response is never re-requested while it is fresh;
* per-adapter policy: an adapter may be live-enabled only when its terms allow it (default: Wikidata only); Transfermarkt and
  Sofascore are NOT live-enabled (their terms forbid bulk/automated access) - they work from local data/caches only until the
  owner explicitly approves access (env FDS_LIVE_ALLOWED);
* minimum interval between requests per host; a 403/429/captcha answer puts the adapter on cool-down and raises: the service never
  retries around a refusal, never rotates identities and never solves CAPTCHAs.
"""
from __future__ import annotations

import os
import time
import urllib.parse
import urllib.request
from typing import Callable, Dict, Optional
from urllib.error import HTTPError, URLError

from .store import Store, sha256_text

DEFAULT_LIVE = {"wikidata"}
MIN_INTERVAL = {"wikidata": 3.0, "openfootball": 2.0}
USER_AGENT = "FootballUniverseDataService/0.1 (open-source offline football simulation; local cache)"


class AccessRefused(Exception):
    """The source refused (403/429/captcha) or live access is not permitted for this adapter."""


class LiveNotAllowed(AccessRefused):
    pass


def live_allowed() -> set:
    raw = os.environ.get("FDS_LIVE_ALLOWED")
    return set(x.strip() for x in raw.split(",") if x.strip()) if raw is not None else set(DEFAULT_LIVE)


def retry_after_seconds(v) -> "float | None":
    """Retry-After as seconds (delta-seconds or HTTP date); None when absent/unparseable."""
    if not v:
        return None
    try:
        return max(0.0, float(v))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return max(0.0, parsedate_to_datetime(v).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


class Http:
    def __init__(self, store: Store, fetcher: Optional[Callable[[str, Optional[bytes], Dict[str, str]], str]] = None, sleep: Callable[[float], None] = time.sleep):
        self.store = store
        self.fetcher = fetcher or self._urllib
        self.sleep = sleep
        self.requests_made = 0

    @staticmethod
    def _urllib(url: str, data: Optional[bytes], headers: Dict[str, str]) -> str:
        req = urllib.request.Request(url, data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read().decode("utf-8")

    def get(self, adapter: str, url: str, data: Optional[dict] = None, ttl: float = 30 * 86400, headers: Optional[dict] = None) -> str:
        key = sha256_text(adapter + "|" + url + "|" + (urllib.parse.urlencode(sorted(data.items())) if data else ""))
        hit = self.store.cache_get(key)
        if hit is not None:
            return hit
        if adapter not in live_allowed():
            raise LiveNotAllowed(f"live access for '{adapter}' is not enabled (terms of the source / owner approval required); "
                                 f"only locally cached or imported data can be served")
        st = self.store.acquire_slot(adapter, MIN_INTERVAL.get(adapter, 5.0))       # shared by every process/job using this store
        if st[0] == "cooldown":
            raise AccessRefused(f"'{adapter}' is cooling down until {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st[1]))} ({st[2]}); not retrying")
        if st[1] > 0:
            self.sleep(st[1])
        h = {"User-Agent": USER_AGENT}
        h.update(headers or {})
        try:
            body = self.fetcher(url, urllib.parse.urlencode(data).encode() if data else None, h)
        except HTTPError as e:
            if e.code in (403, 429, 503):
                wait = retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
                secs = wait if wait is not None else 3600.0
                self.store.set_cooldown(adapter, secs, f"HTTP {e.code}" + (f", Retry-After {int(wait)} s" if wait is not None else ", no Retry-After: 1 h"))
                raise AccessRefused(f"{adapter} answered HTTP {e.code}: access refused; cool-down {int(secs)} s (shared, persisted), no bypass attempted") from e
            raise
        except URLError as e:
            raise AccessRefused(f"network unavailable for {adapter}: {e.reason}") from e
        self.requests_made += 1
        if "captcha" in body[:4000].lower():
            self.store.set_cooldown(adapter, 86400, "CAPTCHA page")
            raise AccessRefused(f"{adapter} returned a CAPTCHA page: stopping (no bypass)")
        self.store.cache_put(key, adapter, body, ttl)
        return body
