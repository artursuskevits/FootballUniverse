"""Why signings do not play: every permanent signing that has had time to show (migration.outcomes) is sorted by what the
tables say about him.

    python experiments/v05_signings.py OUT.json [--scale small] [--seed 3] [--seasons 4] [--load DIR]

Groups: abroad / at home, free / paid, age. Failure = under 300 minutes for the buyer. Causes (the first that fits):
 left       he is no longer at the buying club (sold, loaned out, released)
 injured    a long injury now (inj_days)
 below      his ability is under the average of the club's best sixteen by more than 5 (bought for the squad, not the XI)
 old        31 or older
 settling   from another country and the first year (the new settling-in effect)
 other      none of these (position glut, form, coach, chance)"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from footballuniverse import migration
from footballuniverse.db.modes import create_world
from footballuniverse.persistence import load_world
from footballuniverse.sim import Simulation


def analyse(w) -> dict:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    o = migration.outcomes(w)
    if not len(o["person"]):
        return {}
    rows = np.array([pt.row(int(p)) for p in o["person"].tolist()])
    crow = np.array([ct.row(int(c)) if ct.has(int(c)) else -1 for c in o["buyer"].tolist()])
    abroad = o["source"] != o["target"]
    free = o["fee"] == 0
    minutes = o["minutes"]
    fail = minutes < migration.BENCHED
    here = pt.cols["club_id"][rows] == o["buyer"]
    inj = pt.cols["inj_days"][rows] > 200
    # average of the buying club's best sixteen
    best16 = {}
    for r in np.unique(crow[crow >= 0]).tolist():
        mem = np.nonzero((pt.col("club_id") == ct.id[r]) & (pt.col("status") == 0) & (pt.col("role") == 0))[0]
        a = np.sort(pt.cols["ability"][mem])[::-1][:16]
        best16[r] = float(a.mean()) if len(a) else 0.0
    mean16 = np.array([best16.get(int(r), 0.0) for r in crow])
    below = pt.cols["ability"][rows] < mean16 - 5
    old = o["age"] >= 31
    cause = np.where(~here, "left", np.where(inj, "injured", np.where(below, "below", np.where(old, "old",
             np.where(abroad, "settling", "other")))))

    def block(mask):
        n = int(mask.sum())
        return {"n": n, "median_minutes": float(np.median(minutes[mask])) if n else 0.0, "failure_share": round(float(fail[mask].mean()), 3) if n else 0.0}

    return {"all": block(np.ones(len(minutes), dtype=bool)), "abroad": block(abroad), "home": block(~abroad), "free": block(free),
            "paid": block(~free), "under_21": block(o["age"] < 21), "21_to_28": block((o["age"] >= 21) & (o["age"] < 28)),
            "28_plus": block(o["age"] >= 28),
            "failure_causes": {c: int(((cause == c) & fail).sum()) for c in ("left", "injured", "below", "old", "settling", "other")}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--seasons", type=int, default=4)
    ap.add_argument("--load", default="")
    a = ap.parse_args()
    w = load_world(Path(a.load))[0] if a.load else create_world("synthetic", a.scale, seed=a.seed)[0]
    sim = Simulation(w)
    out = {}
    for y in range(1, a.seasons + 1):
        sim.run_days(365)
        out[y] = analyse(w)
        print(y, json.dumps(out[y]), flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
