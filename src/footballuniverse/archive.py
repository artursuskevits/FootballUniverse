"""Long-term compact history: immutable compressed chunks kept beside the live tables.

A chunk is a set of NumPy columns, narrowed to the smallest integer type that holds them and zlib-compressed. Chunks are
written once into ``<world>/archive/`` and never rewritten, so a snapshot only lists them. Kinds:

* ``lines`` / ``events``: player lines and timelines of matches that left the live window (``matchday.prune``);
* ``attrs``: the yearly attribute snapshot of every active player (``development``).

``meta`` of a chunk is (kind, first day, last day, sha1 of the blob); the reader decompresses only chunks whose day range
can hold what it asks for.
"""
from __future__ import annotations

import hashlib
import io
import zlib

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


def add(w, kind: str, first_day: int, last_day: int, columns: dict) -> None:
    blob = pack(columns)
    w.archive.append({"kind": kind, "first": int(first_day), "last": int(last_day), "sha": hashlib.sha1(blob).hexdigest(),
                      "blob": blob})


def chunks(w, kind: str, day: int | None = None):
    for c in w.archive:
        if c["kind"] == kind and (day is None or c["first"] <= day <= c["last"]):
            yield unpack(c["blob"])


def match_rows(w, kind: str, match_id: int, day: int) -> dict | None:
    """The archived rows of one match (columns), or None."""
    for c in chunks(w, kind, day):
        sel = c["match_id"] == match_id
        if sel.any():
            return {k: v[sel] for k, v in c.items()}
    return None


def size_bytes(w) -> int:
    return sum(len(c["blob"]) for c in w.archive)
