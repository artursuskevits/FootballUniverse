"""Minimal deterministic world seeding for Phase 1A (the full global generator arrives in Phase 1B: ``footballuniverse.db``)."""
from __future__ import annotations

import numpy as np

from .calendar import ymd_to_day
from .ids import Kind
from .persistence import new_world
from .state import ACTIVE, World


def seed_basic_world(seed: int = 1, n_clubs: int = 40, squad: int = 25, start_year: int = 2025) -> World:
    w = new_world(seed, ymd_to_day(start_year, 7, 1))
    rng = w.rng.get("worldgen")
    cids = w.ids.allocate_many(Kind.CLUB, n_clubs)
    rep = rng.integers(20, 95, n_clubs).astype(np.int16)
    w.tables["clubs"].append(cids, assoc_id=0, balance=rep.astype(np.int64) * 100_000, reputation=rep,
                             founded_day=w.calendar.today - 365 * 40, alive=1,
                             name=[f"Club {i + 1}" for i in range(n_clubs)])
    n = n_clubs * squad
    pids = w.ids.allocate_many(Kind.PERSON, n)
    age_days = rng.integers(16 * 365, 37 * 365, n)
    pot = np.clip(rng.normal(110, 25, n), 40, 190).astype(np.int16)
    ab = np.clip(pot - rng.integers(0, 40, n), 20, 190).astype(np.int16)
    w.tables["persons"].append(pids, birth_day=(w.calendar.today - age_days).astype(np.int32), ability=ab,
                               potential=pot, club_id=np.repeat(cids, squad), status=ACTIVE,
                               created_day=w.calendar.today, retired_day=0, nation_assoc=0, role=0,
                               position=rng.choice(4, n, p=[0.10, 0.35, 0.35, 0.20]).astype(np.int8),
                               name=[f"Player {int(i) & 0xFFFFFFFF}" for i in pids])
    w.log_event("WorldBootstrapped", {"clubs": n_clubs, "persons": n, "seed": seed})
    w.meta["generator"] = {"name": "seed_basic_world", "n_clubs": n_clubs, "squad": squad}
    return w
