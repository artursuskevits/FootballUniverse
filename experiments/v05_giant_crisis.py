"""The debt crisis of a great club with a complete financial journal.

    python experiments/v05_giant_crisis.py OUT.json [--scale small] [--seed 3] [--country ENG] [--days 900] [--control]

The most reputed club of the country is handed two years' income of debt, an emptied account and an owner with nothing left
(the same shock as ``v05_interventions crisis``). Every day the club's debt, overdue payments, balance, crisis level, revenue
and wage budget are compared with the day before; each change is attributed to the mechanism that made it (the wrappers around
distress._shortfall / _pay / _investor / _restructure / _lose_status, or "yearly owner step" when none ran). Ledger lines of the
club, its events and the contracts ended by the restructuring go into the journal. ``--control`` runs the same world without
the shock. Nothing here exists in the game."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from footballuniverse import distress, finance
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation

TOUCHED: set = set()


def _wrap(name: str):
    real = getattr(distress, name)

    def wrapped(*a, **k):
        TOUCHED.add(name)
        return real(*a, **k)

    setattr(distress, name, wrapped)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--country", default="ENG")
    ap.add_argument("--days", type=int, default=900)
    ap.add_argument("--control", action="store_true")
    a = ap.parse_args()
    for n in ("_shortfall", "_pay", "_investor", "_restructure", "_lose_status"):
        _wrap(n)
    w = create_world("synthetic", a.scale, seed=a.seed)[0]
    sim = Simulation(w)
    sim.run_days(60)                                           # the world settles first
    at, ct, ow, lg = (w.tables[k] for k in ("assocs", "clubs", "owners", "ledger"))
    aid = int(at.id[at.str_cols["code"].index(a.country)])
    rows = np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("assoc_id") == aid))[0]
    r = int(sorted(rows.tolist(), key=lambda i: (-int(ct.cols["reputation"][i]), i))[0])
    cid, name = int(ct.id[r]), ct.str_cols["name"][r]
    if not a.control:
        revenue = float(ct.cols["revenue"][r])
        finance.post(w, np.array([r]), "arrears paid", -int(revenue))
        ct.cols["debt"][r] += int(2 * revenue)
        o = int(ct.cols["owner"][r]) - 1
        if o >= 0:
            ow.cols["wealth"][o] = 0
    journal, events, last = [], [], w.events.last_seq
    prev = None
    start_day = w.calendar.today
    ledger_seen = lg.n
    cats = {v: k for k, v in finance.C.items()}
    for _ in range(a.days):
        TOUCHED.clear()
        sim.step_day()
        cur = {k: int(ct.cols[k][r]) for k in ("debt", "overdue", "balance", "crisis", "revenue", "wage_budget", "transfer_budget", "reputation")}
        if prev is not None and (cur["debt"] != prev["debt"] or cur["overdue"] != prev["overdue"] or cur["crisis"] != prev["crisis"]):
            journal.append({"day": w.calendar.today - start_day, "date": str(w.calendar.date), **cur,
                            "d_debt": cur["debt"] - prev["debt"], "d_overdue": cur["overdue"] - prev["overdue"],
                            "mechanism": sorted(TOUCHED) or ["yearly owner / finance step"]})
        prev = cur
        for ev in w.events.since(last):
            if ev.payload.get("club_id") == cid and ev.type not in ("ContractRenewed", "ContractRefused"):
                events.append({"day": w.calendar.today - start_day, "type": ev.type, **{k: v for k, v in ev.payload.items() if k != "club_id"}})
        last = w.events.last_seq
    flows = {}
    mine = np.nonzero(lg.col("club_id")[ledger_seen:] == cid)[0] + ledger_seen if lg.n > ledger_seen else []
    for i in mine:
        yr = (int(lg.cols["day"][i]) - start_day) // 365
        key = f"year{yr}:{cats.get(int(lg.cols['cat'][i]), lg.cols['cat'][i])}"
        flows[key] = flows.get(key, 0) + int(lg.cols["amount"][i])
    out = {"club": name, "country": a.country, "control": a.control, "seed": a.seed, "journal": journal, "events": events,
           "ledger_by_year_and_category": dict(sorted(flows.items()))}
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(name, "debt now", int(ct.cols["debt"][r]), "events", len(events), "journal rows", len(journal))
    for j in journal[:25]:
        print(j["day"], j["debt"], j["d_debt"], j["crisis"], j["mechanism"])


if __name__ == "__main__":
    main()
