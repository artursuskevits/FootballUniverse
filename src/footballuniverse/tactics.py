"""Formations, slot roles, positional suitability and the coach's tactical choice. The coach decides, never the user.

A tactic is eight numbers in [-1, 1]. None of them is good by itself: each trades something and meets the opponent's choices
inside ``matchengine`` (press against build-up quality and direct passing, a high line against fast forwards, width against
aerial defence, mentality against counter-attacks).
"""
from __future__ import annotations

import numpy as np

from .dna import ROLES, _uniform

GK, CB, FB, DM, CM, AM, W, ST = range(8)
FORMATIONS = {
    "4-4-2": (GK, FB, CB, CB, FB, W, CM, CM, W, ST, ST),
    "4-3-3": (GK, FB, CB, CB, FB, DM, CM, CM, W, W, ST),
    "3-5-2": (GK, CB, CB, CB, FB, FB, DM, CM, AM, ST, ST),
    "5-3-2": (GK, FB, FB, CB, CB, CB, CM, CM, CM, ST, ST),
    "4-2-3-1": (GK, FB, CB, CB, FB, DM, DM, W, AM, W, ST),
    "3-4-3": (GK, CB, CB, CB, FB, FB, CM, CM, W, W, ST),
    "5-4-1": (GK, FB, FB, CB, CB, CB, W, CM, CM, W, ST),
}
FORM_NAMES = tuple(FORMATIONS)
FORM_SLOTS = np.array([FORMATIONS[n] for n in FORM_NAMES], dtype=np.int64)          # (formations, 11)

SETTINGS = ("mentality", "tempo", "width", "line", "press", "directness", "counter", "set_pieces")
MENTALITY, TEMPO, WIDTH, LINE, PRESS, DIRECT, COUNTER, SETPIECE = range(8)

# how much of himself a player of one role (row) brings to a slot of another (column)
_S = {("CB", "FB"): .90, ("CB", "DM"): .90, ("FB", "CB"): .89, ("FB", "W"): .91, ("FB", "DM"): .88, ("DM", "CM"): .96,
      ("DM", "CB"): .92, ("CM", "DM"): .95, ("CM", "AM"): .95, ("CM", "W"): .89, ("AM", "CM"): .94, ("AM", "W"): .94,
      ("AM", "ST"): .90, ("W", "AM"): .94, ("W", "ST"): .91, ("W", "FB"): .87, ("W", "CM"): .89, ("ST", "W"): .89,
      ("ST", "AM"): .90, ("CM", "FB"): .85, ("CM", "CB"): .83, ("DM", "FB"): .87, ("FB", "CM"): .87}
SUITABILITY = np.array([[1.0 if a == b else 0.35 if "GK" in (a, b) else _S.get((a, b), 0.78) for b in ROLES] for a in ROLES])


def base_tactics(seed: int, coach_ids: np.ndarray) -> np.ndarray:
    """(n, 8): each coach's own preferences, fixed for the coach."""
    u = _uniform(seed ^ 0x7AC71C, np.asarray(coach_ids, dtype=np.int64), len(SETTINGS) + len(FORM_NAMES))
    return (u[:, :len(SETTINGS)] - 0.5) * 1.4


def formation_taste(seed: int, coach_ids: np.ndarray) -> np.ndarray:
    """(n, formations): multiplier a coach puts on each shape."""
    u = _uniform(seed ^ 0x7AC71C, np.asarray(coach_ids, dtype=np.int64), len(SETTINGS) + len(FORM_NAMES))
    return 1.0 + 0.05 * u[:, len(SETTINGS):]


def adapt(base: np.ndarray, gap: np.ndarray) -> np.ndarray:
    """Match plan against this opponent. ``gap``: own XI quality minus theirs (1-20 points): an underdog sits deeper and
    counters, a favourite pushes up."""
    g = np.clip(gap / 2.5, -1.0, 1.0)
    t = base.copy()
    t[:, MENTALITY] += 0.35 * g
    t[:, LINE] += 0.25 * g
    t[:, PRESS] += 0.20 * g
    t[:, COUNTER] -= 0.40 * g
    return np.clip(t, -1.0, 1.0)
