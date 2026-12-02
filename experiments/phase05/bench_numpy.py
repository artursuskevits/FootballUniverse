"""Run the NumPy reference kernel at a given scale and print JSON metrics.
usage: python bench_numpy.py N [seasons] [archive_dir]
"""
from __future__ import annotations

import json
import sys
import time

import numpy as np

from common import peak_mb, rss_mb
from kernel_numpy import Sim
from worldgen import make_world


def main():
    n = int(sys.argv[1])
    seasons = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    arch = sys.argv[3] if len(sys.argv) > 3 else None
    r0 = rss_mb()
    t = time.perf_counter()
    w = make_world(n)
    t_gen = time.perf_counter() - t
    t = time.perf_counter()
    sim = Sim(w, archive_dir=arch)
    t_init = time.perf_counter() - t
    mem_world = rss_mb() - r0
    weeks = []
    out = {"players": n, "clubs": w["n_clubs"], "leagues": w["n_leagues"], "match_weeks": len(w["sched_h"]),
           "t_worldgen_s": t_gen, "t_init_s": t_init, "mem_world_mb": mem_world, "seasons": []}
    for s in range(seasons):
        sim.t = {}
        m0, tr0 = sim.n_matches, sim.n_transfers
        t = time.perf_counter()
        wk = []
        for _ in range(len(w["sched_h"])):
            tw = time.perf_counter()
            sim.step_week()
            wk.append(time.perf_counter() - tw)
        t_weeks = time.perf_counter() - t
        t = time.perf_counter()
        sim.rollover()
        t_roll = time.perf_counter() - t
        res = {"season": s, "t_weeks_s": t_weeks, "t_rollover_s": t_roll, "t_total_s": t_weeks + t_roll,
               "week_p50_s": float(np.percentile(wk, 50)), "week_max_s": float(max(wk)),
               "matches": sim.n_matches - m0, "transfers": sim.n_transfers - tr0, "phase_s": dict(sim.t),
               "active_players": int(len(sim.S["pid"])), "rss_mb": rss_mb(), "peak_mb": peak_mb()}
        out["seasons"].append(res)
    # sanity stats from last results: mean goals/match, home win share (from standings of last played season not kept) -> recompute from log
    out["rng_hash"] = sim.hash()[:16]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
