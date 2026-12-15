"""Where do boys go? Take everyone aged 17 or younger on a first-team roster shortly after the youth seeding and follow them
for two years: still at the club, moved to another club, without a club (and since when), retired.

    python experiments/v05_cohort.py OUT.json [--scale small] [--seed 3]"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import numpy as np

import sys

from footballuniverse import academy
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    w = create_world("synthetic", a.scale, seed=a.seed)[0]
    sim = Simulation(w)
    pt = w.tables["persons"]
    sim.run_days(430)                                              # past the first season start and the seeding
    why: dict = {}
    watch: set = set()
    real_release = academy.release

    def release(w_, rows, compensate=True):
        f = sys._getframe(1)
        name = f"{f.f_code.co_name}<{sys._getframe(2).f_code.co_name}"
        for i in w_.tables["persons"].id[rows].tolist():
            if i in watch:
                why.setdefault(i, name)
        return real_release(w_, rows, compensate)

    academy.release = release
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    cohort = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == 0) & (pt.col("club_id") != 0) & (age <= 17.5))[0]
    ids = pt.id[cohort].copy()
    club0 = pt.cols["club_id"][cohort].copy()
    watch.update(ids.tolist())
    print("cohort", len(ids), "date", w.calendar.date, flush=True)
    out = {"cohort": len(ids), "start": str(w.calendar.date)}
    for step in (1, 2):
        sim.run_days(365)
        rows = np.array([pt.row(int(i)) for i in ids])
        st, cl = pt.cols["status"][rows], pt.cols["club_id"][rows]
        ag = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
        res = collections.Counter()
        for k in range(len(ids)):
            if st[k] != ACTIVE:
                res["retired_or_gone"] += 1
            elif cl[k] == club0[k]:
                res["same club"] += 1
            elif cl[k] == 0:
                res["no club (age<=19)" if ag[k] <= 19 else "no club (age>19)"] += 1
            else:
                res["other club"] += 1
        out[f"after_{step}y"] = dict(res)
        out[f"released_by_{step}y"] = dict(collections.Counter(why.values()))
        out[f"after_{step}y_age_le_19_at_same_club"] = int(((st == ACTIVE) & (cl == club0) & (ag <= 19.5)).sum())
        print(step, dict(res), dict(collections.Counter(why.values())), flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
