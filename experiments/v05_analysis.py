"""Why clubs get into crisis and why signings play less: decompositions over a few seasons.

    python experiments/v05_analysis.py small 3 5"""
from __future__ import annotations

import sys

import numpy as np

from footballuniverse import finance, migration
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


def flows(w, rows, since) -> dict:
    """Money in (+) and out (-) by ledger category for these clubs since ``since``, as a share of their revenue."""
    lg, ct = w.tables["ledger"], w.tables["clubs"]
    sel = (lg.col("day") >= since) & np.isin(lg.col("club_id"), ct.ids()[rows])
    total = np.bincount(lg.col("cat")[sel], lg.col("amount")[sel].astype(float), minlength=len(finance.CATEGORIES))
    revenue = max(float(ct.cols["revenue"][rows].sum()), 1.0)
    return {finance.CATEGORIES[i]: round(float(total[i]) / revenue, 3) for i in np.argsort(-np.abs(total))[:9] if total[i]}


def main(scale="small", seed="3", seasons="5") -> None:
    w = create_world("synthetic", scale, seed=int(seed))[0]
    sim = Simulation(w)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    print("ledger columns", list(w.tables["ledger"].cols), flush=True)
    for year in range(1, int(seasons) + 1):
        since = w.calendar.today
        sim.run_days(365)
        rows = finance.business_clubs(w)
        bad = rows[ct.cols["crisis"][rows] >= 2]
        good = rows[ct.cols["crisis"][rows] == 0]
        wages = ct.cols["wage_budget"][rows].astype(float) / np.maximum(ct.cols["revenue"][rows].astype(float), 1)
        print(f"season {year}: crisis>=2 {len(bad)} of {len(rows)}; median wage budget/revenue all {np.median(wages):.2f}"
              f" crisis {np.median(wages[ct.cols['crisis'][rows] >= 2]) if len(bad) else 0:.2f}; debt/revenue crisis "
              f"{(ct.cols['debt'][bad].sum() / max(ct.cols['revenue'][bad].sum(), 1)) if len(bad) else 0:.2f}")
        if len(bad):
            print("  crisis clubs", flows(w, bad, since))
            print("  sound clubs ", flows(w, good, since))
        o = migration.outcomes(w, days=365 + migration.SETTLE_DAYS)
        if len(o["minutes"]):
            young, abroad = o["age"] < 21, o["source"] != o["target"]
            med = lambda m: (int(np.median(o["minutes"][m])), int(m.sum())) if m.any() else None      # noqa: E731
            size = np.bincount(np.searchsorted(np.sort(ct.ids()), pt.col("club_id")[(pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                                                                                      & (pt.col("club_id") != 0)]), minlength=ct.n)
            print(f"  signings (median minutes, n): all {med(np.ones(len(young), bool))} under21 {med(young)} 21+ {med(~young)} "
                  f"abroad {med(abroad)} home {med(~abroad)} free {med(o['fee'] == 0)} paid {med(o['fee'] > 0)}; "
                  f"never played {float((o['minutes'] == 0).mean()):.2f}; median squad {int(np.median(size[size > 0]))}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
