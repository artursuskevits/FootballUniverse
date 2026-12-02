"""Shared constants and helpers for Phase 0.5 experiments (no legacy code touched)."""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager

import numpy as np
import psutil

N_ATTR = 43  # 14 technical + 14 mental + 8 physical + 7 goalkeeping (FM-like 1-20 scale)
GK, DEF, MID, FWD = 0, 1, 2, 3
QUOTA = np.array([1, 4, 4, 2], dtype=np.int64)  # 4-4-2 lineup
SMAX = 44  # max squad slots per club
SEASON_WEEKS = 46
CONF_NAMES = ["UEFA", "CAF", "AFC", "CONCACAF", "CONMEBOL", "OFC"]
CONF_COUNTS = [55, 54, 46, 35, 10, 11]  # 211 FIFA associations

# attribute index groups
TECH = range(0, 14)
MENT = range(14, 28)
PHYS = range(28, 36)
GKA = range(36, 43)

_W = {
    GK: {36: 3, 37: 2, 38: 1, 39: 3, 40: 1, 41: 4, 42: 2, 24: 1, 17: 1, 18: 1},
    DEF: {9: 3, 12: 3, 6: 2, 24: 3, 15: 2, 18: 2, 16: 1, 35: 2, 31: 1, 33: 1.5, 10: 1, 19: 1, 25: 1},
    MID: {10: 3, 19: 2, 26: 2, 25: 1.5, 27: 2, 34: 2, 13: 2, 4: 1.5, 2: 1, 17: 1, 12: 1, 15: 1},
    FWD: {3: 4, 23: 3, 2: 2, 33: 2, 28: 2, 17: 2, 4: 1.5, 13: 1.5, 15: 1, 7: 1, 6: 1, 21: 1},
}


def attribute_weights() -> np.ndarray:
    w = np.zeros((4, N_ATTR), dtype=np.float32)
    for g, d in _W.items():
        for k, v in d.items():
            w[g, k] = v
        w[g] /= w[g].sum()
    return w


W = attribute_weights()
ROLE_PROFILE = (W / W.max(axis=1, keepdims=True)).astype(np.float32)
POS_PATTERN = np.array([0, 1, 1, 2, 2, 3, 1, 2, 0, 1, 2, 3, 1, 2, 3, 0, 1, 2, 1, 3, 2, 1, 2, 0], dtype=np.uint8)
SCORER_POS_W = np.array([0.01, 0.08, 0.25, 0.66], dtype=np.float32)

PERSIST_ARRAYS = [  # player-level arrays persisted in a save
    "pid", "club", "age", "posg", "att", "pa", "ca", "nat", "contract_end", "wage", "value", "prone",
    "fatigue", "inj", "minutes", "apps", "goals", "pers",
]


def rss_mb() -> float:
    return psutil.Process().memory_info().rss / 2**20


def peak_mb() -> float:
    info = psutil.Process().memory_info()
    return getattr(info, "peak_wset", info.rss) / 2**20


@contextmanager
def timer(store: dict, key: str):
    t = time.perf_counter()
    yield
    store[key] = store.get(key, 0.0) + (time.perf_counter() - t)


def state_hash(arrays: dict, rng_states: dict) -> str:
    h = hashlib.sha256()
    for k in sorted(arrays):
        a = np.ascontiguousarray(arrays[k])
        h.update(k.encode())
        h.update(str(a.dtype).encode())
        h.update(str(a.shape).encode())
        h.update(a.tobytes())
    h.update(json.dumps(rng_states, sort_keys=True, default=str).encode())
    return h.hexdigest()


def dump_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
