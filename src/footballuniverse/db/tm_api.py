"""Integration with the EXISTING local transfermarkt-api service (``felipeall/transfermarkt-api`` running in the Docker
container ``footballgame-transfermarkt-api``, default ``http://127.0.0.1:8002``). Nothing is re-created or re-deployed.

What the service is (read from its source, verified offline): a FastAPI wrapper that *scrapes transfermarkt.com live* for every
request. Therefore a call through it is an automated collection from Transfermarkt, whose terms restrict that. Consequently:

  * the transport is CACHE-FIRST and OFFLINE BY DEFAULT: a cache hit never touches the network, a miss raises ``CacheMiss``;
  * live requests need ``live=True`` AND ``tos_acknowledged=True`` (an explicit, logged decision of the project owner);
  * the cache uses the legacy file naming (``clubs__<id>__players__season_id-2025.json``) so the already downloaded data is reused
    as is and is never refreshed without need;
  * live mode uses the shared FDS limiter (request slots, cool-downs), retries with back-off on transient errors only, a persistent
    resumable queue and a request log. A refusal (403/429/503) is never retried. Nothing in this module bypasses an access restriction.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ..calendar import ymd_to_day
from . import net
from .model import ExternalRef, PersonRecord, PlayerSeasonStat, Provenance
from .providers import ProviderInfo, SourceProvider

DEFAULT_URL = "http://127.0.0.1:8002"


class CacheMiss(RuntimeError):
    """Not in the cache and live access is not enabled."""


class LiveAccessDisabled(RuntimeError):
    pass


class TransientError(RuntimeError):
    pass


def cache_name(path: str, params: dict | None = None) -> str:
    """Legacy-compatible cache file name: /clubs/1002/players + {season_id: 2025} -> clubs__1002__players__season_id-2025.json"""
    base = "__".join(x for x in path.strip("/").split("/") if x)
    base = re.sub(r"[^A-Za-z0-9_\-.]", "_", base)
    if params:
        base += "__" + "__".join(f"{k}-{params[k]}" for k in sorted(params))
    return base + ".json"


class CachedApiTransport:
    def __init__(self, cache_dir, base_url: str = DEFAULT_URL, live: bool = False, tos_acknowledged: bool = False,
                 min_interval: float = 1.0, retries: int = 3, backoff: float = 2.0, timeout: float = 30.0, log_path=None,
                 sleep=time.sleep, clock=time.monotonic):
        self.cache = Path(cache_dir)
        self.base_url, self.live, self.tos = base_url.rstrip("/"), live, tos_acknowledged
        self.min_interval, self.retries, self.backoff, self.timeout = min_interval, retries, backoff, timeout
        self.log_path = Path(log_path) if log_path else None
        self._sleep, self._clock, self._last = sleep, clock, -1e9
        self.stats = {"cache_hits": 0, "live_requests": 0, "retries": 0}

    def _log(self, msg: str) -> None:
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")

    def cached(self, path: str, params: dict | None = None) -> bool:
        return (self.cache / cache_name(path, params)).is_file()

    def get(self, path: str, params: dict | None = None) -> dict:
        f = self.cache / cache_name(path, params)
        if f.is_file():
            self.stats["cache_hits"] += 1
            return json.loads(f.read_text(encoding="utf-8"))
        if not self.live:
            raise CacheMiss(f"{path} {params or ''} is not cached and live access is disabled")
        if not self.tos:
            raise LiveAccessDisabled("live access requires tos_acknowledged=True (the service scrapes transfermarkt.com)")
        data = self._fetch(path, params)
        self.cache.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
        return data

    def _fetch(self, path: str, params: dict | None) -> dict:
        """Live request through the shared FDS limiter (db/net.py, source "transfermarkt"): request slots and cool-downs are shared
        with every other process. 403/429/503 = refusal: shared cool-down (Retry-After honoured), AccessRefused, NO retry.
        Only transient failures (500/502/504, timeouts, connection errors) are retried with back-off."""
        from . import net
        url = self.base_url + "/" + path.lstrip("/") + (("?" + urllib.parse.urlencode(params)) if params else "")
        last_err = None
        for attempt in range(self.retries + 1):
            st = net.store().acquire_slot("transfermarkt", self.min_interval)
            if st[0] == "cooldown":
                raise net.AccessRefused(f"transfermarkt is cooling down ({st[2]}); not retrying")
            if st[1] > 0:
                self._sleep(st[1])
            self.stats["live_requests"] += 1
            try:
                with urllib.request.urlopen(url, timeout=self.timeout) as r:
                    body = json.loads(r.read().decode("utf-8"))
                self._log(f"OK {path} {params or ''}")
                return body
            except urllib.error.HTTPError as e:
                if e.code in (403, 429, 503):
                    wait = net.retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
                    secs = wait if wait is not None else 3600.0
                    net.store().set_cooldown("transfermarkt", secs, f"HTTP {e.code} via local transfermarkt-api")
                    self._log(f"REFUSED {e.code} {path}: cool-down {int(secs)} s")
                    raise net.AccessRefused(f"{path}: HTTP {e.code} (refused); shared cool-down {int(secs)} s; not retrying") from e
                if e.code in (500, 502, 504):
                    last_err = e
                else:
                    self._log(f"FAIL {e.code} {path}")
                    raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last_err = e
            self.stats["retries"] += 1
            self._log(f"RETRY {attempt + 1} {path}: {last_err}")
            self._sleep(self.backoff ** attempt)
        raise TransientError(f"{path}: {last_err}")

    def health(self) -> bool:
        """Is the local service reachable? (Contacts only the local container's root, which does not scrape.)"""
        try:
            with urllib.request.urlopen(self.base_url + "/", timeout=3) as r:
                return r.status < 500
        except Exception:
            return False


class TransfermarktApiProvider(SourceProvider):
    info = ProviderInfo("transfermarkt", "service scrapes transfermarkt.com; ToS restrict automated collection (user-supplied link)",
                        True, False, "felipeall/transfermarkt-api via local Docker container; cache-first, live gated")
    capabilities = frozenset({"competitions", "squad", "player", "season_stats"})
    PROVIDER = "transfermarkt"

    def _prov(self, raw_ref: str, conf: float = 0.9) -> Provenance:
        return Provenance("transfermarkt-api", "", "unverified (local use only)", conf, raw_ref)

    # --- discovery
    def competition_clubs(self, competition_code: str, season: str | int | None = None) -> list:
        params = {"season_id": season} if season else None
        d = self.transport.get(f"/competitions/{competition_code}/clubs", params)
        return [(str(c["id"]), c["name"]) for c in d.get("clubs", [])]

    def squad_records(self, club_id: str, season: str | int | None = None) -> list:
        """Players of one club as canonical PersonRecords (birth date, citizenships, positions, foot, height in the extras)."""
        params = {"season_id": season} if season else None
        d = self.transport.get(f"/clubs/{club_id}/players", params)
        out = []
        for p in d.get("players", []):
            dob = p.get("dateOfBirth") or p.get("date_of_birth")
            birth = 0
            if dob and re.match(r"^\d{4}-\d{2}-\d{2}", dob):
                y, m, dd = (int(x) for x in dob[:10].split("-"))
                birth = ymd_to_day(y, m, dd)
            nat = p.get("nationality") or []
            prov = self._prov(f"clubs/{club_id}/players#{p['id']}")
            rec = PersonRecord(name=p["name"], birth_day=birth, nation_code=nat[0] if nat else "", position=p.get("position", ""),
                               club_name=str(club_id), refs=[ExternalRef(self.PROVIDER, "person", str(p["id"]))], provenance=prov,
                               field_provenance={"birth_day": prov if birth else Provenance("unknown", confidence=0.0),
                                                 "position": prov, "nation_code": prov})
            rec.extra = {"citizenships": nat, "height_cm": p.get("height"), "foot": p.get("foot"),
                         "market_value": p.get("marketValue", p.get("market_value")), "contract": p.get("contract")}
            out.append(rec)
        return out

    def player_stats(self, player_id: str) -> list:
        d = self.transport.get(f"/players/{player_id}/stats")
        return [PlayerSeasonStat(self.PROVIDER, str(player_id), str(s.get("competition_id", s.get("competitionID", ""))),
                                 str(s.get("club_id", s.get("clubID", ""))), str(s.get("season_id", s.get("seasonID", ""))),
                                 int(s.get("minutes_played") or 0), int(s.get("appearances") or 0), int(s.get("goals") or 0),
                                 int(s.get("assists") or 0)) for s in d.get("stats", [])]


# ---------------------------------------------------------------------------------------------------- resumable queue
class ImportQueue:
    """Persistent queue of API paths: dedupe by (path, params), resume after interruption, per-task attempts and errors."""

    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute("CREATE TABLE IF NOT EXISTS tasks(key TEXT PRIMARY KEY, path TEXT, params TEXT, status TEXT DEFAULT 'pending',"
                        " attempts INTEGER DEFAULT 0, error TEXT DEFAULT '')")
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(tasks)")}
        if "priority" not in cols:                 # v2: lower number first (discovery before squads); old queues migrate in place
            self.db.execute("ALTER TABLE tasks ADD COLUMN priority INTEGER DEFAULT 5")
        if "updated" not in cols:
            self.db.execute("ALTER TABLE tasks ADD COLUMN updated TEXT DEFAULT ''")
        self.db.commit()

    @staticmethod
    def key(path: str, params: dict | None) -> str:
        return cache_name(path, params)

    def add(self, path: str, params: dict | None = None, priority: int = 5) -> bool:
        k = self.key(path, params)
        cur = self.db.execute("INSERT OR IGNORE INTO tasks(key, path, params, priority) VALUES (?,?,?,?)",
                              (k, path, json.dumps(params or {}), priority))
        if cur.rowcount == 0:                      # known task: only ever RAISE its priority (a later, better reason to fetch it)
            self.db.execute("UPDATE tasks SET priority=? WHERE key=? AND priority>? AND status IN ('pending','retry')", (priority, k, priority))
        self.db.commit()
        return cur.rowcount == 1

    def next_batch(self, n: int = 50) -> list:
        return self.db.execute("SELECT key, path, params, attempts FROM tasks WHERE status IN ('pending','retry') "
                               "ORDER BY priority, attempts, key LIMIT ?", (n,)).fetchall()

    def mark(self, key: str, status: str, error: str = "", attempt: bool = False) -> None:
        self.db.execute("UPDATE tasks SET status=?, error=?, attempts=attempts+?, updated=? WHERE key=?",
                        (status, error[:200], 1 if attempt else 0, time.strftime("%Y-%m-%dT%H:%M:%S"), key))
        self.db.commit()

    def counts_by_priority(self) -> dict:
        out: dict = {}
        for p, st, n in self.db.execute("SELECT priority, status, COUNT(*) FROM tasks GROUP BY priority, status"):
            out.setdefault(str(p), {})[st] = n
        return out

    def counts(self) -> dict:
        return dict(self.db.execute("SELECT status, COUNT(*) FROM tasks GROUP BY status").fetchall())

    def run(self, transport: CachedApiTransport, limit: int | None = None, max_attempts: int = 3) -> dict:
        """Process pending tasks (cache hits are free). With a non-live transport misses are left pending, not failed."""
        done = failed = skipped = 0
        rows = self.db.execute("SELECT key, path, params, attempts FROM tasks WHERE status IN ('pending','retry') ORDER BY priority, key").fetchall()
        for key, path, params, attempts in rows:
            if limit is not None and done + failed >= limit:
                break
            params = json.loads(params) or None
            try:
                transport.get(path, params)
                self.db.execute("UPDATE tasks SET status='done', error='' WHERE key=?", (key,))
                done += 1
            except (CacheMiss, LiveAccessDisabled):
                skipped += 1
            except net.AccessRefused as e:    # refusal / cool-down: stop the whole run, the task stays pending (no retry around it)
                return {"done": done, "failed": failed, "skipped_not_cached": skipped, "stopped": str(e)[:200],
                        **{f"queue_{k}": v for k, v in self.counts().items()}}
            except Exception as e:             # transient or permanent: retry up to max_attempts, then mark failed
                st = "failed" if attempts + 1 >= max_attempts else "retry"
                self.db.execute("UPDATE tasks SET status=?, attempts=attempts+1, error=? WHERE key=?", (st, str(e)[:200], key))
                failed += st == "failed"
            self.db.commit()
        return {"done": done, "failed": failed, "skipped_not_cached": skipped, **{f"queue_{k}": v for k, v in self.counts().items()}}


def cache_coverage(cache_dir) -> dict:
    """Coverage of an existing cache directory, deduplicated by player id."""
    d = Path(cache_dir)
    comps, clubs, players, rows = set(), set(), set(), 0
    for f in d.glob("*.json"):
        parts = f.stem.split("__")
        if parts[0] == "competitions" and len(parts) > 2 and parts[2] == "clubs":
            comps.add(parts[1])
        elif parts[0] == "clubs" and len(parts) > 2 and parts[2] == "players":
            clubs.add(parts[1])
            try:
                for p in json.loads(f.read_text(encoding="utf-8")).get("players", []):
                    rows += 1
                    players.add(str(p["id"]))
            except (ValueError, KeyError):
                pass
    return {"competitions": len(comps), "clubs_with_squads": len(clubs), "player_rows": rows, "unique_players": len(players)}
