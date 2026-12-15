"""Which signings take a club's wage bill beyond its wage budget, and through which code path.

    python experiments/v05_budget_audit.py OUT.json [--scale tiny] [--seed 5] [--seasons 3] [--mode synthetic]

Wraps contracts.sign: for every new contract of a player (staff excluded) it records the code path that asked for it (the
calling function), the club that pays, the club's wage bill before and after against its wage budget, years, and whether the
club was in crisis. The bill is kept as a running total from the contract table (refreshed every day).
Written to JSON: counts by site, share that left the bill above the budget, and the money above the budget they added.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

from footballuniverse import contracts
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ROLE_PLAYER

STATS: dict = collections.defaultdict(lambda: collections.Counter())
BILL: dict = {}


def _bill(w) -> np.ndarray:
    """What the market rules count: yearly wages of the players registered at each club (first teams; staff and reserve sides
    are outside the rule)."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    live = np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("status") == 0) & (pt.col("club_id") != 0) & (pt.col("contract") > 0)
                      & (pt.col("loan_from") == 0))[0]
    club = contracts.rows_of_clubs(w, pt.cols["club_id"][live])
    ok = club >= 0
    return np.bincount(club[ok], co.cols["wage"][pt.cols["contract"][live][ok] - 1].astype(float), minlength=ct.n)


def install(w):
    real = contracts.sign

    def audited(w_, person_rows, club_rows, wage, years, *a, **k):
        p = np.atleast_1d(np.asarray(person_rows, dtype=np.int64))
        if len(p) and w_.tables["economy"].n:
            ct, pt = w_.tables["clubs"], w_.tables["persons"]
            site = sys._getframe(1).f_code.co_name
            if site in ("cover", "_sign", "<lambda>"):
                site = f"{site}<{sys._getframe(2).f_code.co_name}"
            if BILL.get("day") != w_.calendar.today:
                BILL["day"], BILL["bill"] = w_.calendar.today, _bill(w_)
            clubs = np.broadcast_to(np.asarray(club_rows, dtype=np.int64), (len(p),))
            pay = np.maximum(clubs, 0)
            wg = np.broadcast_to(np.asarray(wage, dtype=float), (len(p),))
            staff = pt.cols["role"][p] != ROLE_PLAYER
            for i in range(len(p)):
                if staff[i] or ct.cols["org_id"][pay[i]] != 0:
                    continue
                b, bud = BILL["bill"][pay[i]], float(ct.cols["wage_budget"][pay[i]])
                c0 = int(pt.cols["contract"][p[i]]) - 1                          # the contract this one replaces leaves the bill
                oc = w_.tables["contracts"]
                gone = float(oc.cols["wage"][c0]) if c0 >= 0 and oc.cols["state"][c0] == contracts.ACTIVE_C and pt.cols["club_id"][p[i]] == ct.id[pay[i]] else 0.0
                b -= gone
                after = b + wg[i]
                s = STATS[site]
                s["signed"] += 1
                if bud > 0 and after > bud:
                    s["over_after"] += 1
                    s["over_money"] += int(after - max(b, bud))
                    if b > bud:
                        s["already_over"] += 1
                if int(ct.cols["crisis"][pay[i]]) >= 2:
                    s["in_crisis"] += 1
                BILL["bill"][pay[i]] = after
        return real(w_, person_rows, club_rows, wage, years, *a, **k)

    for mod in (contracts,):
        mod.sign = audited
    import footballuniverse.market as mk
    import footballuniverse.dealing as dl
    import footballuniverse.academy as ac
    for m in (mk, dl, ac):
        if hasattr(m, "contracts"):
            m.contracts = contracts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="tiny")
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--seasons", type=int, default=3)
    ap.add_argument("--mode", default="synthetic")
    a = ap.parse_args()
    w = create_world(a.mode, a.scale, seed=a.seed)[0]
    install(w)
    sim = Simulation(w)
    out = {}
    for y in range(1, a.seasons + 1):
        STATS.clear()
        sim.run_days(365)
        out[y] = {k: dict(v) for k, v in sorted(STATS.items())}
        print(f"season {y}", flush=True)
        for k, v in sorted(STATS.items()):
            print(f"  {k:32s} {dict(v)}", flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
