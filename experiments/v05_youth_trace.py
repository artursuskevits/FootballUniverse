"""Life cycle of youth sides over several seasons: what each organisation's eligible pool is at the moment the youth
competition is formed, against the date of the yearly intake, the ages in the pool, and who enters or stays out.

    python experiments/v05_youth_trace.py OUT.json [--scale small] [--seed 3] [--seasons 3] [--follow 12]

The wrappers only observe. ``--follow N`` follows the N organisations with the biggest first-year pool through every season."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from footballuniverse import academy, youth
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation

LOG: list = []
FOLLOW: dict = {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--seasons", type=int, default=3)
    ap.add_argument("--follow", type=int, default=12)
    a = ap.parse_args()
    w = create_world("synthetic", a.scale, seed=a.seed)[0]
    real_ent, real_yearly = youth._entrants, academy.yearly

    def yearly(w_, month):
        LOG.append({"event": "academy.yearly", "date": str(w_.calendar.date), "month": month})
        return real_yearly(w_, month)

    def entrants(w_, assoc_row, limit):
        out = real_ent(w_, assoc_row, limit)
        cl, pt = w_.tables["clubs"], w_.tables["persons"]
        pools = youth._pools(w_, assoc_row, limit)
        seeded = set(w_.meta.get("academies_seeded", []))
        ref = youth.ymd_to_day(w_.calendar.date.year, 1, 1)
        squads = youth._org_squads(w_)
        teams = set(out[0])
        row = {"event": "entrants", "date": str(w_.calendar.date), "assoc_row": int(assoc_row), "limit": limit, "orgs": len(pools),
               "pool_hist": np.bincount(np.minimum(np.array(list(pools.values()), dtype=int), 30), minlength=31).tolist() if pools else [],
               "entered": len(out[0]), "joint": len(out[1]), "seeded_orgs": len(seeded & set(pools)), "ages_hist": {}}
        ages = []
        for o in pools:
            rows = squads.get(o)
            if rows is not None and len(rows):
                ages += ((ref - pt.cols["birth_day"][rows]) / 365.25).astype(int).tolist()
        row["ages_hist"] = {int(k): int(v) for k, v in zip(*np.unique(ages, return_counts=True))} if ages else {}
        LOG.append(row)
        for o, n in pools.items():
            FOLLOW.setdefault(o, []).append({"date": str(w_.calendar.date), "pool": n, "seeded": o in seeded,
                                             "has_team": any(orgs_of == o for orgs_of in [youth.orgs.org_of(w_, t) for t in teams]),
                                             "senior_squad": int(len(squads.get(o, ()))), "intake_scale": float(academy.intake_scale(w_, np.array([cl.row(o)]))[0])})
        return out

    youth._entrants, academy.yearly = entrants, yearly
    sim = Simulation(w)
    for y in range(a.seasons):
        sim.run_days(365)
        print("season", y + 1, [r for r in LOG if r["event"] == "entrants"][-1:] and sum(r["entered"] for r in LOG if r["event"] == "entrants" and r["date"][:4] == str(w.calendar.date.year)), flush=True)
    best = sorted(FOLLOW, key=lambda o: -(FOLLOW[o][0]["pool"] if FOLLOW[o] else 0))[: a.follow]
    Path(a.out).write_text(json.dumps({"log": LOG, "followed": {str(o): FOLLOW[o] for o in best}}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
