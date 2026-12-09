"""Windowed balance metrics of a living synthetic world (one row per simulated year, never cumulative).

  balance_run.py <scale> <seed> <years> [out.json]        e.g. balance_run.py tiny 11 10 out.json

Aggregates only; nothing here reads or prints hidden attributes of a single person except in group means, which is
allowed for engine diagnostics (the Browser never sees them)."""
import json
import sys
import time
from pathlib import Path

import numpy as np

from footballuniverse import academy, finance, market
from footballuniverse.calendar import day_to_date
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, RETIRED, ROLE_PLAYER

AGES = ((0, 21), (21, 25), (25, 30), (30, 35), (35, 60))


def _mean(x):
    return round(float(np.mean(x)), 2) if len(x) else None


def _window(w, lo, hi, start_day, events_before) -> dict:
    pt, ct, tr = w.tables["persons"], w.tables["clubs"], w.tables["transfers"]
    today = w.calendar.today
    age = (today - pt.col("birth_day")) / 365.25
    play = pt.col("role") == ROLE_PLAYER
    act = play & (pt.col("status") == ACTIVE)
    club = act & (pt.col("club_id") != 0)
    free = act & academy.free_agent_mask(w)
    ab, po = pt.col("ability").astype(float), pt.col("potential").astype(float)
    founder = pt.col("created_day") <= start_day
    out = {"day": int(today), "year": day_to_date(int(today)).year, "active_players": int(act.sum()), "free_agents": int(free.sum()),
           "retired_in_window": int(((pt.col("retired_day") > lo) & (pt.col("retired_day") <= hi) & play).sum()),
           "new_persons_in_window": int(((pt.col("created_day") > lo) & (pt.col("created_day") <= hi) & play).sum()),
           "mean_age_club": _mean(age[club]), "mean_ability_club": _mean(ab[club]), "mean_ability_free": _mean(ab[free]),
           "mean_ability_founders": _mean(ab[club & founder]), "mean_ability_new": _mean(ab[club & ~founder]),
           "mean_potential_under21": _mean(po[club & (age < 21)]), "mean_ability_under21": _mean(ab[club & (age < 21)]),
           "ability_by_age": {f"{a}-{b}": _mean(ab[club & (age >= a) & (age < b)]) for a, b in AGES},
           "count_by_age": {f"{a}-{b}": int((club & (age >= a) & (age < b)).sum()) for a, b in AGES}}
    lg = finance.archive.view(w, "ledger")
    day, cat, amt = lg.col("day"), lg.col("cat"), lg.col("amount")
    m = (day > lo) & (day <= hi)
    s = lambda name: int(amt[m & (cat == finance.C[name])].sum())  # noqa: E731
    income = int(amt[m & (amt > 0) & ~np.isin(cat, [finance.C[k] for k in ("opening balance", "owner investment", "loan", "transfer income")])].sum())
    rows = finance.business_clubs(w)
    bal, debt = ct.col("balance")[rows], ct.col("debt")[rows]
    wages = -s("player wages") - s("staff wages")
    out.update(revenue=income, wages=wages, wage_ratio=round(wages / income, 3) if income else None,
               transfer_fees=-s("transfer fees paid"), owner_investment=s("owner investment"), dividends=-s("dividends"),
               debt_interest=-s("debt interest"), loans_taken=s("loan"), loan_repaid=-s("loan repayment"),
               result=int(amt[m & ~np.isin(cat, [finance.C[k] for k in ("opening balance", "owner investment", "loan", "loan repayment", "dividends")])].sum()),
               cash_total=int(bal.sum()), cash_median=int(np.median(bal)), debt_total=int(debt.sum()),
               clubs_in_debt=int((debt > 0).sum()), crisis=[int((ct.col("crisis")[rows] == k).sum()) for k in range(4)],
               clubs_negative_cash=int((bal < 0).sum()))
    k = (tr.col("day") > lo) & (tr.col("day") <= hi)
    kinds = tr.col("kind")[k]
    fee = tr.col("fee")[k]
    out["transfers"] = {market.KIND_NAMES[i]: int((kinds == i).sum()) for i in range(len(market.KIND_NAMES))}
    paid = (kinds == 0) & (fee > 0)
    out["paid_transfers"], out["mean_fee"] = int(paid.sum()), int(fee[paid].mean()) if paid.any() else 0
    pr = np.array([pt.row(int(p)) for p in tr.col("person_id")[k]], dtype=np.int64)
    if len(pr):
        out["mean_transfer_age"] = _mean(((tr.col("day")[k] - pt.col("birth_day")[pr]) / 365.25))
        ar = ct.col("assoc_id")
        a_from = np.array([ar[ct.row(int(c))] if c else 0 for c in tr.col("from_club")[k]])
        a_to = np.array([ar[ct.row(int(c))] if c else 0 for c in tr.col("to_club")[k]])
        out["international_share"] = round(float(((a_from != a_to) & (a_from != 0)).mean()), 3)
    ev = {}
    for e in w.events.pending():
        ev[e.type] = ev.get(e.type, 0) + 1
    out["events"] = {t: n - events_before.get(t, 0) for t, n in ev.items() if n - events_before.get(t, 0) and
                     t in ("ClubBankrupt", "DebtRestructured", "FinancialCrisis", "OwnerChanged", "PlayerRetired", "FreeAgentsSigned", "ContractRenewed")}
    out["_events_total"] = ev
    return out


def run(scale: str, seed: int, years: int, mode: str = "synthetic") -> list:
    w = create_world(mode, scale, seed=seed)[0]
    sim = Simulation(w)
    start = w.calendar.today
    rows, lo, before = [], start, {}
    for y in range(1, years + 1):
        t0 = time.time()
        sim.run_days(365)
        r = _window(w, lo, w.calendar.today, start, before)
        before = r.pop("_events_total")
        r["seconds"] = round(time.time() - t0, 1)
        r["invariants"] = len(check_invariants(w))
        rows.append(r)
        lo = w.calendar.today
        print(json.dumps({k: r[k] for k in ("year", "active_players", "free_agents", "mean_ability_club", "wages", "revenue", "debt_total", "paid_transfers", "seconds")}), flush=True)
    return rows


if __name__ == "__main__":
    a = sys.argv[1:]
    res = run(a[0], int(a[1]), int(a[2]))
    if len(a) > 3:
        Path(a[3]).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
