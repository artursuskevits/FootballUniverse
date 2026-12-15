"""The football population season by season, sampled on the SAME dates every season.

    python experiments/v05_popwatch.py OUT.json [--scale small] [--seed 3] [--seasons 10] [--mode synthetic]
                                       [--checkpoint DIR] [--resume]

Dates (every year): 1 of each month, plus 28 June (before contracts run out) and 2 July (right after), 5 September (after the
window). At each: active players, with and without a club, the unattached by career scope and age, how long they have been
without a club, who came back to a club since the last sample, who retired (by reason and age), and the yearly flow counters
(`labour.note`): new players by the code path that asked for them, calls for existing players, short-handed sides and matches.
`--checkpoint DIR` saves the world and the results after every season; `--resume` continues from there (RNG and state included).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

from footballuniverse import labour
from footballuniverse.db.modes import create_world
from footballuniverse import levels
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_FORMER_PLAYER, ROLE_PLAYER

EXTRA = {(6, 28), (7, 2), (9, 5)}


def _sample(w, prev_free: set, retired: dict) -> tuple[dict, set]:
    pt = w.tables["persons"]
    act = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    free = act & (pt.col("club_id") == 0)
    ids = pt.ids()
    free_ids = set(ids[free].tolist())
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    scope = pt.col("scope")
    since = pt.col("released_day")
    days = (w.calendar.today - since)[free & (since > 0)]
    back = [i for i in prev_free if i not in free_ids]
    alive_back = 0
    if back:
        rows = np.array([pt.row(int(i)) for i in back])
        alive_back = int(((pt.col("status")[rows] == ACTIVE) & (pt.col("club_id")[rows] != 0)).sum())
    return {
        "date": str(w.calendar.date), "active": int(act.sum()), "in_club": int((act & ~free).sum()), "free": int(free.sum()),
        "free_by_scope": {n: int((free & (scope == s)).sum()) for s, n in enumerate(("pro", "semi", "amateur"))},
        "free_by_age": {k: int((free & (age >= a) & (age < b)).sum()) for k, (a, b) in
                        {"<19": (0, 19), "19-21": (19, 21), "21-24": (21, 24), "24-28": (24, 28), "28-33": (28, 33), "33+": (33, 99)}.items()},
        "all_by_age": {k: int((act & (age >= a) & (age < b)).sum()) for k, (a, b) in
                       {"<19": (0, 19), "19-24": (19, 24), "24-30": (24, 30), "30-35": (30, 35), "35+": (35, 99)}.items()},
        "free_days_median": float(np.median(days)) if len(days) else 0.0,
        "free_over_365d": int((days > 365).sum()),
        "returned_to_a_club": alive_back,
        "retired_since_last": dict(retired),
        "levels": levels.census(w),
        "people_total": int(((pt.col("role") == ROLE_PLAYER) | (pt.col("role") == ROLE_FORMER_PLAYER)).sum()),
    }, free_ids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--seasons", type=int, default=10)
    ap.add_argument("--mode", default="synthetic")
    ap.add_argument("--checkpoint")
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    ck = Path(a.checkpoint) if a.checkpoint else None
    state_file = ck / "popwatch.json" if ck else None
    if a.resume and ck and state_file.exists():
        w, _ = load_world(ck / "world")
        res = json.loads(state_file.read_text(encoding="utf-8"))
        print(f"resumed at {w.calendar.date}, {len(res['samples'])} samples", flush=True)
    else:
        w = create_world(a.mode, a.scale, seed=a.seed)[0]
        res = {"args": vars(a), "samples": [], "flow": {}, "season_seconds": []}
    sim = Simulation(w)
    last_seq = w.events.last_seq
    prev_free: set = set()
    retired: dict = {}
    end = date(2026 + a.seasons, 7, 1)          # synthetic worlds start on 1 July 2026
    t0 = time.time()
    while w.calendar.date < end:
        sim.step_day()
        for ev in w.events.since(last_seq):
            if ev.type == "PlayerRetired":
                k = ev.payload.get("reason", "?")
                retired[k] = retired.get(k, 0) + 1
        last_seq = w.events.last_seq
        d = w.calendar.date
        if d.day == 1 or (d.month, d.day) in EXTRA:
            s, prev_free = _sample(w, prev_free, retired)
            res["samples"].append(s)
            retired = {}
            res["flow"] = w.meta.get("flow", {})
            if d.month == 7 and d.day == 1:
                res["season_seconds"].append(round(time.time() - t0))
                t0 = time.time()
                print(f"{d}: active {s['active']} free {s['free']} {s['free_by_scope']} levels {s['levels']} flow {w.meta.get('flow', {}).get(str(d.year - 1), {})}",
                      flush=True)
                if ck:
                    ck.mkdir(parents=True, exist_ok=True)
                    save_world(w, ck / "world")
                    state_file.write_text(json.dumps(res), encoding="utf-8")
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
