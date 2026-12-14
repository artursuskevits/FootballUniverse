"""Where players come from and where they go, season by season.

    python experiments/v05_population.py tiny 5 8      (scale, seed, seasons)

Counts every new academy player by the code path that asked for him, retirements by reason, releases, and the players
without a club by career scope (professional / semi-professional / amateur) and age."""
from __future__ import annotations

import collections
import sys
import time

import numpy as np

from footballuniverse import academy, youth
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

SOURCES: collections.Counter = collections.Counter()


def _spy() -> None:
    real = academy.youth_intake

    def spy(*a, **k):
        ids = real(*a, **k)
        frame = sys._getframe(1)
        name = frame.f_code.co_name
        if name == "fill_squad":
            name = f"fill_squad<{frame.f_back.f_code.co_name}"
        SOURCES[name] += len(ids)
        return ids

    academy.youth_intake = youth.academy.youth_intake = spy


def main(scale: str = "tiny", seed: str = "5", seasons: str = "8") -> None:
    _spy()
    w = create_world("synthetic", scale, seed=int(seed))[0]
    sim = Simulation(w)
    ct = w.tables["clubs"]
    seen = collections.Counter()
    gone = collections.Counter()
    last = 0
    for year in range(1, int(seasons) + 1):
        t = time.time()
        SOURCES.clear()
        gone.clear()
        for _ in range(365):
            sim.step_day()
            for ev in w.events.since(last):
                if ev.type == "PlayerRetired":
                    gone["retired"] += 1
                elif ev.type == "PlayersReleased":
                    gone["released"] += len(ev.payload["person_ids"])
            last = w.events.last_seq
        pt = w.tables["persons"]
        act = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
        free = act & (pt.col("club_id") == 0)
        age = (w.calendar.today - pt.col("birth_day")) / 365.25
        scopes = {n: int((free & (pt.col("scope") == s)).sum()) for s, n in enumerate(("pro", "semi", "amateur"))}
        bands = [int((free & (age >= a) & (age < b)).sum()) for a, b in ((0, 19), (19, 21), (21, 24), (24, 28), (28, 99))]
        first = (ct.col("alive") == 1) & (ct.col("team_type") == 0)
        size = np.bincount(np.searchsorted(np.sort(ct.ids()), pt.col("club_id")[act & ~free]), minlength=ct.n)
        order = np.argsort(ct.ids())
        by_row = np.zeros(ct.n)
        by_row[order] = size
        league, outside = first & (ct.col("comp_id") != 0), first & (ct.col("comp_id") == 0)
        print(f"season {year} ({time.time() - t:.0f}s): active {int(act.sum())} in clubs {int((act & ~free).sum())} free {int(free.sum())}"
              f" {scopes} free by age <19,19-21,21-24,24-28,28+ {bands}", flush=True)
        print(f"   new {dict(SOURCES)}  gone {dict(gone)}", flush=True)
        print(f"   squads: in a league {int(league.sum())} clubs median {np.median(by_row[league]) if league.any() else 0:.0f}; outside every league "
              f"{int(outside.sum())} clubs median {np.median(by_row[outside]) if outside.any() else 0:.0f}, under 11: {int((by_row[outside] < 11).sum())}",
              flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
