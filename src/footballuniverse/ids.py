"""Stable entity identifiers.

An id is a 64-bit integer: ``(kind << 48) | sequence``. Ids are allocated from monotonically increasing per-kind
counters and are never reused, including for retired people and defunct clubs. External provider ids live in
the database layer (``db.refs``), never in the id itself.
"""
from __future__ import annotations

from enum import IntEnum

import numpy as np

KIND_SHIFT = 48
SEQ_MASK = (1 << KIND_SHIFT) - 1


class Kind(IntEnum):
    CONFEDERATION = 1
    ASSOCIATION = 2
    COMPETITION = 3
    CLUB = 4
    PERSON = 5      # players and staff share one person id space (a person can change roles)
    OWNER = 6
    MATCH = 8       # a played or scheduled match (history row)
    RECORD = 9      # standings / statistics / season-result rows
    TEAM = 7        # a squad inside a club (first team, reserves, youth) or a national team


def make_id(kind: Kind, seq: int) -> int:
    if not 0 < seq <= SEQ_MASK:
        raise ValueError(f"sequence out of range: {seq}")
    return (int(kind) << KIND_SHIFT) | seq


def kind_of(entity_id: int) -> Kind:
    return Kind(int(entity_id) >> KIND_SHIFT)


def seq_of(entity_id: int) -> int:
    return int(entity_id) & SEQ_MASK


def kinds_of(ids: np.ndarray) -> np.ndarray:
    return (ids.astype(np.int64) >> KIND_SHIFT).astype(np.int64)


class IdAllocator:
    """Per-kind monotonic counters. Persisted in the save; allocation order never depends on anything else."""

    def __init__(self, counters: dict[int, int] | None = None):
        self._next: dict[int, int] = {int(k): int(v) for k, v in (counters or {}).items()}

    def allocate(self, kind: Kind) -> int:
        seq = self._next.get(int(kind), 1)
        self._next[int(kind)] = seq + 1
        return make_id(kind, seq)

    def allocate_many(self, kind: Kind, n: int) -> np.ndarray:
        if n < 0:
            raise ValueError("n must be >= 0")
        start = self._next.get(int(kind), 1)
        self._next[int(kind)] = start + n
        return (np.int64(int(kind)) << np.int64(KIND_SHIFT)) | np.arange(start, start + n, dtype=np.int64)

    def next_seq(self, kind: Kind) -> int:
        return self._next.get(int(kind), 1)

    def to_dict(self) -> dict[str, int]:
        return {str(k): v for k, v in sorted(self._next.items())}

    @classmethod
    def from_dict(cls, d: dict) -> "IdAllocator":
        return cls({int(k): int(v) for k, v in d.items()})
