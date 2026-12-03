"""Persistent store of the Football Data Service (SQLite, stdlib only): HTTP/response cache, job queue with resumable items,
normalised entities with external ids and per-field provenance.  Nothing here talks to the network."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, adapter TEXT, fetched REAL, ttl REAL, body TEXT);
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, adapter TEXT, kind TEXT, params TEXT, status TEXT,
  total INTEGER DEFAULT 0, done INTEGER DEFAULT 0, error TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS job_items (job_id INTEGER, key TEXT, status TEXT, error TEXT, PRIMARY KEY (job_id, key));
CREATE TABLE IF NOT EXISTS competitions (uid TEXT PRIMARY KEY, source TEXT, ext_id TEXT, country TEXT, name TEXT, tier INTEGER,
  season TEXT, season_start TEXT, status TEXT, retrieved TEXT, licence TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS clubs (id INTEGER PRIMARY KEY AUTOINCREMENT, canonical_name TEXT, country TEXT, key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS club_sources (club_id INTEGER, source TEXT, ext_id TEXT, name TEXT, comp_uid TEXT, season TEXT,
  retrieved TEXT, licence TEXT, PRIMARY KEY (source, ext_id, comp_uid));
CREATE TABLE IF NOT EXISTS packs (name TEXT PRIMARY KEY, version TEXT, sha256 TEXT, licence TEXT, imported REAL, rows INTEGER);
CREATE INDEX IF NOT EXISTS ix_cs_club ON club_sources(club_id);
CREATE TABLE IF NOT EXISTS source_state (adapter TEXT PRIMARY KEY, next_allowed REAL DEFAULT 0, cooldown_until REAL DEFAULT 0, reason TEXT, refusals INTEGER DEFAULT 0);
"""

_AFFIX = {"fc", "afc", "cf", "sc", "ac", "as", "cd", "ud", "sd", "fk", "sk", "bk", "if", "ik", "club", "football", "futbol", "calcio", "sporting"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


def core(name: str) -> str:
    toks = [t for t in norm(name).split() if t not in _AFFIX]
    return " ".join(toks) or norm(name)


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=60)
        self.conn.executescript(SCHEMA)
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")       # readers never block the limiter writer
        self.lock = threading.RLock()

    @contextmanager
    def tx(self):
        """Explicit write transaction (the connection is in autocommit mode so the shared limiter can use BEGIN IMMEDIATE)."""
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")

    # ------------------------------------------------------------------ cache
    def cache_get(self, key: str, max_age: Optional[float] = None) -> Optional[str]:
        with self.lock:
            r = self.conn.execute("SELECT fetched, ttl, body FROM cache WHERE key=?", (key,)).fetchone()
        if not r:
            return None
        ttl = max_age if max_age is not None else r[1]
        if ttl and time.time() - r[0] > ttl:
            return None
        return r[2]

    def cache_put(self, key: str, adapter: str, body: str, ttl: float = 0) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?)", (key, adapter, time.time(), ttl, body))

    def cache_stats(self) -> Dict[str, Any]:
        with self.lock:
            rows = self.conn.execute("SELECT adapter, COUNT(*), COALESCE(SUM(LENGTH(body)),0) FROM cache GROUP BY adapter").fetchall()
        return {a: {"entries": n, "bytes": b} for a, n, b in rows}

    # ------------------------------------------------------------------ shared rate limit / cool-down (all processes using this file)
    def acquire_slot(self, adapter: str, min_interval: float) -> tuple:
        """Reserve the next request slot for `adapter` atomically (BEGIN IMMEDIATE: one writer across processes).
        Returns ("wait", seconds) or ("cooldown", until, reason). The reservation is stored, so it survives restarts."""
        with self.lock:
            c = self.conn
            c.execute("BEGIN IMMEDIATE")
            try:
                r = c.execute("SELECT next_allowed, cooldown_until, reason FROM source_state WHERE adapter=?", (adapter,)).fetchone()
                now = time.time()
                nxt, cool, why = (r if r else (0.0, 0.0, None))
                if cool and cool > now:
                    c.execute("COMMIT")
                    return ("cooldown", cool, why)
                slot = max(now, nxt or 0.0)
                c.execute("INSERT INTO source_state (adapter, next_allowed, cooldown_until, reason) VALUES (?,?,0,NULL) "
                          "ON CONFLICT(adapter) DO UPDATE SET next_allowed=excluded.next_allowed", (adapter, slot + min_interval))
                c.execute("COMMIT")
                return ("wait", slot - now)
            except Exception:
                c.execute("ROLLBACK")
                raise

    def set_cooldown(self, adapter: str, seconds: float, reason: str) -> float:
        until = time.time() + seconds
        with self.lock:
            self.conn.execute("INSERT INTO source_state (adapter, next_allowed, cooldown_until, reason, refusals) VALUES (?,0,?,?,1) "
                              "ON CONFLICT(adapter) DO UPDATE SET cooldown_until=MAX(cooldown_until, excluded.cooldown_until), reason=excluded.reason, refusals=refusals+1",
                              (adapter, until, reason))
        return until

    def source_states(self) -> dict:
        with self.lock:
            rows = self.conn.execute("SELECT adapter, next_allowed, cooldown_until, reason, refusals FROM source_state").fetchall()
        now = time.time()
        return {a: {"cooling_down": bool(cu and cu > now), "cooldown_seconds_left": max(0, round((cu or 0) - now)), "reason": r, "refusals": n} for a, na, cu, r, n in rows}

    # ------------------------------------------------------------------ jobs
    def job_create(self, adapter: str, kind: str, params: dict, items: Iterable[str]) -> int:
        items = list(items)
        with self.tx():
            cur = self.conn.execute("INSERT INTO jobs (adapter,kind,params,status,total,created,updated) VALUES (?,?,?,?,?,?,?)",
                                    (adapter, kind, json.dumps(params, sort_keys=True), "queued", len(items), time.time(), time.time()))
            jid = cur.lastrowid
            self.conn.executemany("INSERT OR IGNORE INTO job_items VALUES (?,?,?,NULL)", [(jid, k, "pending") for k in items])
        return int(jid)

    def job_get(self, jid: int) -> Optional[dict]:
        with self.lock:
            r = self.conn.execute("SELECT id,adapter,kind,params,status,total,done,error,created,updated FROM jobs WHERE id=?", (jid,)).fetchone()
        if not r:
            return None
        return {"id": r[0], "adapter": r[1], "kind": r[2], "params": json.loads(r[3]), "status": r[4], "total": r[5], "done": r[6], "error": r[7], "created": r[8], "updated": r[9]}

    def job_next_pending_item(self, jid: int) -> Optional[str]:
        with self.lock:
            r = self.conn.execute("SELECT key FROM job_items WHERE job_id=? AND status='pending' ORDER BY key LIMIT 1", (jid,)).fetchone()
        return r[0] if r else None

    def job_item_done(self, jid: int, key: str, error: Optional[str] = None) -> None:
        with self.tx():
            self.conn.execute("UPDATE job_items SET status=?, error=? WHERE job_id=? AND key=?", ("failed" if error else "done", error, jid, key))
            n = self.conn.execute("SELECT COUNT(*) FROM job_items WHERE job_id=? AND status!='pending'", (jid,)).fetchone()[0]
            self.conn.execute("UPDATE jobs SET done=?, updated=? WHERE id=?", (n, time.time(), jid))

    def job_set_status(self, jid: int, status: str, error: Optional[str] = None) -> None:
        with self.lock:
            self.conn.execute("UPDATE jobs SET status=?, error=?, updated=? WHERE id=?", (status, error, time.time(), jid))

    def jobs_resumable(self) -> List[int]:
        """Jobs interrupted by a restart ('running') go back to the queue; their finished items are not repeated."""
        with self.lock:
            self.conn.execute("UPDATE jobs SET status='queued' WHERE status='running'")
            return [r[0] for r in self.conn.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id")]

    def job_failed_items(self, jid: int) -> List[dict]:
        with self.lock:
            return [{"key": k, "error": e} for k, e in self.conn.execute("SELECT key, error FROM job_items WHERE job_id=? AND status='failed'", (jid,))]

    # ------------------------------------------------------------------ entities
    def upsert_competition(self, c: dict) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO competitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                              (c["uid"], c["source"], c["ext_id"], c["country"], c["name"], c.get("tier"), c.get("season"), c.get("season_start"),
                               c.get("status", "unknown"), c.get("retrieved"), c.get("licence"), c.get("note")))

    def add_club(self, source: str, ext_id: str, name: str, country: str, comp_uid: str, season: str, retrieved: str, licence: str) -> int:
        """Normalise + deduplicate: a club is the pair (country, core name); every source id is kept (never merged by name ACROSS countries)."""
        key = f"{country}|{core(name)}"
        with self.tx():
            r = self.conn.execute("SELECT id FROM clubs WHERE key=?", (key,)).fetchone()
            if r is None:
                r2 = self.conn.execute("SELECT club_id FROM club_sources WHERE source=? AND ext_id=? LIMIT 1", (source, ext_id)).fetchone()
                cid = r2[0] if r2 else self.conn.execute("INSERT INTO clubs (canonical_name,country,key) VALUES (?,?,?)", (name, country, key)).lastrowid
            else:
                cid = r[0]
            self.conn.execute("INSERT OR IGNORE INTO club_sources VALUES (?,?,?,?,?,?,?,?)", (cid, source, ext_id, name, comp_uid, season, retrieved, licence))
        return int(cid)

    def report(self) -> dict:
        with self.lock:
            q = self.conn.execute
            comps = q("SELECT source, COUNT(*) FROM competitions GROUP BY source").fetchall()
            clubs = q("SELECT COUNT(*) FROM clubs").fetchone()[0]
            multi = q("SELECT COUNT(*) FROM (SELECT club_id FROM club_sources GROUP BY club_id HAVING COUNT(DISTINCT source) > 1)").fetchone()[0]
            by_country = q("SELECT country, COUNT(*) FROM clubs GROUP BY country ORDER BY 2 DESC").fetchall()
            by_source = q("SELECT source, COUNT(DISTINCT club_id) FROM club_sources GROUP BY source").fetchall()
            jobs = q("SELECT status, COUNT(*) FROM jobs GROUP BY status").fetchall()
        return {"competitions_by_source": dict(comps), "canonical_clubs": clubs, "clubs_seen_in_several_sources": multi,
                "clubs_by_country": dict(by_country), "clubs_by_source": dict(by_source), "jobs": dict(jobs)}

    def export_clubs(self) -> List[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT c.id, c.canonical_name, c.country FROM clubs c ORDER BY c.country, c.canonical_name").fetchall()
            out = []
            for cid, nm, ct in rows:
                srcs = self.conn.execute("SELECT source, ext_id, comp_uid, season, retrieved, licence FROM club_sources WHERE club_id=? ORDER BY source, ext_id", (cid,)).fetchall()
                out.append({"name": nm, "country": ct, "sources": [dict(zip(("source", "ext_id", "competition", "season", "retrieved", "licence"), s)) for s in srcs]})
        return out


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()
