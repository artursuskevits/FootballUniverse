"""Long-term compact history: immutable compressed chunks kept beside the live tables.

A chunk is a set of NumPy columns, narrowed to the smallest integer type that holds them and zlib-compressed. Chunks are
written once into ``<world>/archive/`` and never rewritten, so a snapshot only lists them. Kinds:

* ``lines`` / ``events``: player lines and timelines of matches that left the live window (``matchday.prune``);
* ``attrs``: the yearly attribute snapshot of every active player (``development``);
* ``matches`` / ``mstats`` / ``pstats``: whole seasons older than ``HOT_SEASONS`` (``compact``); read through ``view``.

Memory: a chunk holds its compressed ``blob`` only until it is written to disk; afterwards it keeps ``path`` and is read
(and checked against its sha1) when somebody asks for it.

``meta`` of a chunk is (kind, first day, last day, sha1 of the blob); the reader decompresses only chunks whose day range
can hold what it asks for.
"""
from __future__ import annotations

import hashlib
import io
import zlib
from pathlib import Path

import numpy as np

# columns stored as fixed point: name -> factor
_SCALED = {"xg": 100, "xa": 100, "xg_faced": 100}


def _narrow(a: np.ndarray) -> np.ndarray:
    if a.dtype.kind not in "iu" or not a.size:
        return a
    return a.astype(np.result_type(np.min_scalar_type(int(a.min())), np.min_scalar_type(int(a.max()))))


def pack(columns: dict) -> bytes:
    out = {}
    for name, a in columns.items():
        a = np.asarray(a)
        if name in _SCALED:
            a = np.rint(a * _SCALED[name]).astype(np.int64)
        out[name] = _narrow(a)
    buf = io.BytesIO()
    np.savez(buf, **out)
    return zlib.compress(buf.getvalue(), 6)


def unpack(blob: bytes) -> dict:
    with np.load(io.BytesIO(zlib.decompress(blob)), allow_pickle=False) as z:
        return {k: (z[k] / _SCALED[k] if k in _SCALED else z[k]) for k in z.files}


def blob(c: dict) -> bytes:
    """The compressed bytes of a chunk: from memory, or read from disk and verified."""
    if c.get("blob") is not None:
        return c["blob"]
    data = Path(c["path"]).read_bytes()
    if hashlib.sha1(data).hexdigest() != c["sha"]:
        raise OSError(f"archive chunk damaged: {c['sha']}")
    return data


def add(w, kind: str, first_day: int, last_day: int, columns: dict) -> None:
    data = pack(columns)
    w.archive.append({"kind": kind, "first": int(first_day), "last": int(last_day), "sha": hashlib.sha1(data).hexdigest(),
                      "blob": data, "size": len(data)})


def chunks(w, kind: str, day: int | None = None):
    for c in w.archive:
        if c["kind"] == kind and (day is None or c["first"] <= day <= c["last"]):
            yield unpack(blob(c))


def match_rows(w, kind: str, match_id: int, day: int) -> dict | None:
    """The archived rows of one match (columns), or None."""
    for c in chunks(w, kind, day):
        sel = c["match_id"] == match_id
        if sel.any():
            return {k: v[sel] for k, v in c.items()}
    return None


def size_bytes(w) -> int:
    return sum(c["size"] for c in w.archive)


# ------------------------------------------------------------------------------------------------------- season history
HOT_SEASONS = 5            # seasons kept in the live tables (national-team qualifying spans up to three)


class View:
    """Read-only table assembled from archived seasons and the live table (same column interface as ``EntityTable``)."""

    def __init__(self, name: str, cols: dict):
        self.name, self.cols = name, cols
        self.id = cols["id"]
        self.n = len(self.id)

    def col(self, name: str) -> np.ndarray:
        return self.cols[name]

    def ids(self) -> np.ndarray:
        return self.id


def view(w, name: str, where=None, season: int | None = None):
    """Rows of ``matches`` / ``mstats`` / ``pstats`` over the whole history. ``where(columns) -> mask`` and ``season``
    keep only what is asked for in memory. Without archived chunks and filters the live table itself is returned."""
    t = w.tables[name]
    old = [c for c in w.archive if c["kind"] == name and (season is None or c["first"] <= season <= c["last"])]
    key = None
    if where is None and season is None:
        if not old:
            return t
        key = (name, len(w.archive), t.n, w.day_counter)       # the whole history: assembled once per day and kept
        if getattr(w, "view_cache", (None,))[0] == key:
            return w.view_cache[1]
    parts = []
    for c in old:
        parts.append(unpack(blob(c)))
    parts.append({"id": t.ids(), **{k: t.col(k) for k in t.cols}})
    out = []
    for p in parts:
        mask = np.ones(len(p["id"]), dtype=bool) if where is None else where(p)
        if season is not None and "season" in p:
            mask = mask & (p["season"] == season)
        out.append({k: v[mask] for k, v in p.items()})
    dtypes = {"id": np.int64, **t.dtypes}
    result = View(name, {k: np.concatenate([p[k] if k in p else np.zeros(len(p["id"]), dtype=d) for p in out]).astype(d)
                         for k, d in dtypes.items()})
    if key:
        w.view_cache = (key, result)
    return result


def _drop(t, mask: np.ndarray) -> None:
    keep = np.nonzero(~mask)[0]
    t.id[:len(keep)] = t.id[keep]
    for a in t.cols.values():
        a[:len(keep)] = a[keep]
        a[len(keep):t.n] = 0
    t.n = len(keep)


def compact(w, before_season: int) -> int:
    """Move every season older than ``before_season`` out of the live tables. Nothing is lost; row numbers of the live
    match tables change, so derived runtime caches are rebuilt. Returns the number of matches moved."""
    mt, ms, ps = w.tables["matches"], w.tables["mstats"], w.tables["pstats"]
    old_m = (mt.col("season") < before_season) & (mt.col("status") == 1)
    picks = (("matches", mt, old_m), ("mstats", ms, np.isin(ms.col("match_id"), mt.ids()[old_m])),
             ("pstats", ps, ps.col("season") < before_season))
    if not old_m.any():
        return 0
    first = int(mt.col("season")[old_m].min())
    moved = int(old_m.sum())
    for name, t, mask in picks:
        if mask.any():
            add(w, name, first, before_season - 1, {"id": t.ids()[mask], **{k: t.col(k)[mask] for k in t.cols}})
            _drop(t, mask)
    w.meta["cold_season"] = int(before_season)
    w.meta["archived_matches"] = int(w.meta.get("archived_matches", 0)) + moved
    w.rt = None
    w.log_event("HistoryArchived", {"before_season": int(before_season), "matches": moved})
    return moved


def sys_history(w) -> None:
    if w.calendar.date.month == 1 and w.calendar.date.day == 1:
        compact(w, w.calendar.date.year - int(w.meta.get("hot_seasons", HOT_SEASONS)))
