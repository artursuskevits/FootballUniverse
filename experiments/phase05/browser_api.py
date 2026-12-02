"""Visibility layer for Football Browser / transfer search.

Hidden values (true CA/PA, personality) must never be filterable/sortable. The query layer only sees 'perceived' columns
produced by a scouting model: error shrinks with region knowledge and grows for young players (PA)."""
from __future__ import annotations

import numpy as np

HIDDEN_FIELDS = {"ca", "pa", "pers", "prone", "att"}


def _hash_uniform(pid: np.ndarray, salt: int) -> np.ndarray:
    x = (pid.astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15) + np.uint64(salt * 0xBF58476D1CE4E5B9 % (1 << 63)))
    x ^= x >> np.uint64(30)
    x *= np.uint64(0xBF58476D1CE4E5B9)
    x ^= x >> np.uint64(27)
    x *= np.uint64(0x94D049BB133111EB)
    x ^= x >> np.uint64(31)
    return ((x >> np.uint64(11)).astype(np.float64) + 0.5) / float(1 << 53)


def _hash_normal(pid: np.ndarray, salt: int) -> np.ndarray:
    u1, u2 = _hash_uniform(pid, salt), _hash_uniform(pid, salt + 17)
    return np.sqrt(-2.0 * np.log(u1)) * np.cos(2 * np.pi * u2)


def perceived_columns(S: dict, knowledge: np.ndarray, scout_quality: float = 0.7, user_salt: int = 1) -> dict:
    """Deterministic per-user noisy estimates. Stable across calls (same pid -> same noise) until knowledge changes."""
    pid = S["pid"]
    club_assoc = S["club_assoc"]
    region = np.where(S["club"] >= 0, club_assoc[np.maximum(S["club"], 0)], S["nat"])
    k = np.clip(knowledge[region] * 0.6 + scout_quality * 0.4, 0, 1)
    sd_ca = 1.0 + 8.0 * (1.0 - k)
    young = np.clip((24.0 - S["age"].astype(np.float32)) / 8.0, 0, 1)
    sd_pa = 3.0 + 12.0 * (1.0 - k) + 4.0 * young
    out = {
        "pca": (S["ca"] + sd_ca * _hash_normal(pid, user_salt)).astype(np.float32),
        "ppa": (S["pa"] + sd_pa * _hash_normal(pid, user_salt + 101)).astype(np.float32),
    }
    return out


class VisibleView:
    """Only columns a user may see. Any attempt to use a hidden field name raises."""

    def __init__(self, S: dict, perceived: dict):
        self._cols = {
            "pid": S["pid"], "club": S["club"], "age": S["age"], "posg": S["posg"], "nat": S["nat"],
            "contract_end": S["contract_end"], "minutes": S["minutes"], "goals": S["goals"], "apps": S["apps"],
            "wage": S["wage"], "value": S["value"], "pca": perceived["pca"], "ppa": perceived["ppa"],
        }

    def col(self, name: str) -> np.ndarray:
        if name in HIDDEN_FIELDS:
            raise PermissionError(f"hidden field '{name}' is not queryable")
        return self._cols[name]

    def fields(self):
        return sorted(self._cols)
