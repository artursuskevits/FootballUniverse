"""Append-only domain event log with sequence numbers and a running SHA-256 hash chain."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

GENESIS_HASH = "0" * 64


def _jsonable(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(f"not JSON serialisable: {type(o)}")


def canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=_jsonable)


@dataclass(frozen=True)
class Event:
    seq: int
    day: int
    type: str
    payload_json: str
    hash: str

    @property
    def payload(self) -> dict:
        return json.loads(self.payload_json)


def chain_hash(prev: str, day: int, etype: str, payload_json: str) -> str:
    return hashlib.sha256(f"{prev}|{day}|{etype}|{payload_json}".encode("utf-8")).hexdigest()


class EventLog:
    """In-memory tail of events not yet persisted plus chain state. Persistence lives in ``EventStore``."""

    def __init__(self, last_seq: int = 0, last_hash: str = GENESIS_HASH):
        self.last_seq = last_seq
        self.last_hash = last_hash
        self.persisted_seq = last_seq
        self._pending: list[Event] = []
        self.counts: dict[str, int] = {}

    def append(self, day: int, etype: str, payload: dict | None = None) -> Event:
        pj = canonical_json(payload or {})
        h = chain_hash(self.last_hash, day, etype, pj)
        self.last_seq += 1
        ev = Event(self.last_seq, int(day), etype, pj, h)
        self.last_hash = h
        self._pending.append(ev)
        self.counts[etype] = self.counts.get(etype, 0) + 1
        return ev

    def pending(self) -> list[Event]:
        return list(self._pending)

    def since(self, seq: int) -> list[Event]:
        """Pending events after ``seq``. They are numbered without gaps, so nothing has to be searched."""
        if not self._pending:
            return []
        return self._pending[max(0, int(seq) - self._pending[0].seq + 1):]

    def mark_persisted(self) -> None:
        self.persisted_seq = self.last_seq
        self._pending.clear()


class EventStore:
    """SQLite persistence of the event log (WAL off; durability via explicit commit)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.execute("PRAGMA journal_mode=DELETE")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, day INTEGER NOT NULL, "
            "type TEXT NOT NULL, payload TEXT NOT NULL, hash TEXT NOT NULL)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS ix_events_day ON events(day)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS ix_events_type ON events(type)")
        self.conn.commit()

    def max_seq(self) -> int:
        r = self.conn.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()
        return int(r[0])

    def append(self, events: list[Event]) -> None:
        with self.conn:
            self.conn.executemany(
                "INSERT OR REPLACE INTO events(seq,day,type,payload,hash) VALUES (?,?,?,?,?)",
                [(e.seq, e.day, e.type, e.payload_json, e.hash) for e in events])

    def truncate_after(self, seq: int) -> int:
        with self.conn:
            cur = self.conn.execute("DELETE FROM events WHERE seq > ?", (seq,))
        return cur.rowcount

    def verify_chain(self, upto_seq: int) -> tuple[bool, str]:
        prev = GENESIS_HASH
        expect = 1
        for seq, day, etype, payload, h in self.conn.execute(
                "SELECT seq,day,type,payload,hash FROM events WHERE seq<=? ORDER BY seq", (upto_seq,)):
            if seq != expect:
                return False, f"gap at seq {expect} (found {seq})"
            if chain_hash(prev, day, etype, payload) != h:
                return False, f"hash mismatch at seq {seq}"
            prev = h
            expect += 1
        if expect - 1 != upto_seq:
            return False, f"log ends at {expect - 1}, expected {upto_seq}"
        return True, prev

    def query(self, etype: str | None = None, day_from: int | None = None, day_to: int | None = None,
              limit: int = 1000) -> list[Event]:
        sql, args = "SELECT seq,day,type,payload,hash FROM events WHERE 1=1", []
        if etype:
            sql += " AND type=?"; args.append(etype)
        if day_from is not None:
            sql += " AND day>=?"; args.append(day_from)
        if day_to is not None:
            sql += " AND day<=?"; args.append(day_to)
        sql += " ORDER BY seq LIMIT ?"; args.append(limit)
        return [Event(*r) for r in self.conn.execute(sql, args)]

    def close(self) -> None:
        self.conn.close()
