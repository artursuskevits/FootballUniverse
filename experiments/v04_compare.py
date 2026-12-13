"""v0.3 against v0.4 on the same seed: what the world's market did. Aggregates only; runs on either code version.

Usage: PYTHONPATH=<checkout>/src python experiments/v04_compare.py <mode> <scale> <days> <seed> <out.json>
"""
import json
import sys
import time

import numpy as np
import psutil

from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation

PAID_OR_PERMANENT = (0, 2, 3, 5)                     # transfer, free transfer, end of contract, exchange
AGES = ((0, 20), (20, 23), (23, 28), (28, 32), (32, 99))


def club_maps(w):
    ct, at = w.tables["clubs"], w.tables["assocs"]
    confed = {int(i): int(c) for i, c in zip(at.ids().tolist(), at.col("confed_id").tolist())}
    return {int(i): int(a) for i, a in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}, confed


def moves(w, since: int) -> dict:
    tr, pt = w.tables["transfers"], w.tables["persons"]
    assoc, confed = club_maps(w)
    out = {"moves": 0, "paid": 0, "free_agent_signings": 0, "international": 0, "cross_confederation": 0, "loans": 0, "fees_total": 0}
    pairs, ages, movers = set(), [], []
    for i in np.nonzero(tr.col("day") >= since)[0].tolist() if tr.n else []:
        kind = int(tr.cols["kind"][i])
        if kind == 4:                                                   # back from a loan: not a market decision
            continue
        old, new, pid = (int(tr.cols[k][i]) for k in ("from_club", "to_club", "person_id"))
        out["moves"] += 1
        out["loans"] += kind == 1
        out["paid"] += int(tr.cols["fee"][i]) > 0
        out["fees_total"] += int(tr.cols["fee"][i])
        out["free_agent_signings"] += old == 0
        r = pt.row(pid)
        ages.append((int(tr.cols["day"][i]) - int(pt.cols["birth_day"][r])) / 365.25)
        source = assoc.get(old) if old else int(pt.cols["nation_assoc"][r])
        target = assoc.get(new)
        if source and target and source != target:
            out["international"] += 1
            pairs.add((source, target))
            out["cross_confederation"] += confed.get(source) != confed.get(target)
        movers.append((pid, new, int(tr.cols["day"][i])))
    out["country_pairs"] = len(pairs)
    out["median_age"] = round(float(np.median(ages)), 2) if ages else None
    out["median_minutes_after_move"], out["share_of_movers_playing"] = minutes_after(w, movers)
    return out


def minutes_after(w, movers) -> tuple:
    """Minutes for the new club in the 180 days after the move (only movers that old)."""
    mp = w.tables["mplayers"]
    old_enough = [m for m in movers if m[2] <= w.calendar.today - 180]
    if not old_enough or not mp.n:
        return None, None
    order = np.argsort(mp.col("person_id"), kind="stable")
    pid, day = mp.col("person_id")[order], mp.col("day")[order]
    played = (mp.col("off_min") - mp.col("on_min"))[order].astype(np.int64)
    team = mp.col("team_id")[order]
    totals = []
    for person, club, moved in old_enough:
        a, b = np.searchsorted(pid, person, "left"), np.searchsorted(pid, person, "right")
        sel = (day[a:b] >= moved) & (day[a:b] < moved + 180) & (team[a:b] == club)
        totals.append(int(np.clip(played[a:b][sel], 0, None).sum()))
    totals = np.array(totals)
    return float(np.median(totals)), round(float((totals > 0).mean()), 3)


def people(w, since: int) -> dict:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    today = w.calendar.today
    player = (pt.col("role") == 0) & (pt.col("status") == 0)
    free = player & (pt.col("club_id") == 0)
    age = (today - pt.col("birth_day")) / 365.25
    alive = (ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("borrowed") == 0)
    ids, counts = np.unique(pt.col("club_id")[player & (pt.col("club_id") > 0)], return_counts=True)
    size = dict(zip(ids.tolist(), counts.tolist()))
    squads = np.array([size.get(int(i), 0) for i in ct.ids()[alive].tolist()])
    target = ct.col("squad_target")[alive].astype(np.int64)
    out = {"active_players": int(player.sum()), "free_agents": int(free.sum()),
           "free_agents_released_this_year": int((free & (pt.col("released_day") >= since)).sum()),
           "free_agents_never_under_contract": int((free & (pt.col("released_day") == 0)).sum()),
           "free_agents_by_age": {f"{a}-{b}": int((free & (age >= a) & (age < b)).sum()) for a, b in AGES},
           "players_created_this_year": int((player & (pt.col("created_day") >= since)).sum()),
           "retired_this_year": int(((pt.col("role") == 0) & (pt.col("retired_day") >= since)).sum()),
           "clubs": int(alive.sum()), "squad_mean": round(float(squads.mean()), 2), "squad_target_mean": round(float(target.mean()), 2),
           "places_below_target": int(np.clip(target - squads, 0, None).sum()), "clubs_below_16": int((squads < 16).sum())}
    wages = ct.col("wage_budget")[alive]
    out["finance"] = {"clubs_in_crisis": int((ct.col("crisis")[alive] > 0).sum()), "clubs_negative_balance": int((ct.col("balance")[alive] < 0).sum()),
                      "clubs_wound_up": int(((ct.col("alive") == 0)).sum()), "wage_budget_total": int(wages.sum())}
    return out


def director_turnover(w, since: int) -> int | None:
    jobs = w.tables["staff_jobs"]
    if not jobs.n:
        return None
    return int(((jobs.col("role") != 1) & (jobs.col("start") >= since)).sum())


def main() -> None:
    mode, scale, days, seed, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    t0 = time.perf_counter()
    w = create_world(mode, scale, seed=seed)[0]
    sim = Simulation(w)
    result = {"mode": mode, "scale": scale, "seed": seed, "days": days, "create_seconds": round(time.perf_counter() - t0, 1), "years": []}
    peak = 0.0
    year_start, t_year = w.calendar.today, time.perf_counter()
    result["start"] = people(w, year_start)
    for day in range(1, days + 1):
        sim.step_day()
        if day % 30 == 0 or day == days:
            peak = max(peak, psutil.Process().memory_info().rss / 2 ** 20)
        if day % 365 == 0 or day == days:
            row = {"day": day, "seconds": round(time.perf_counter() - t_year, 1), "market": moves(w, year_start),
                   "people": people(w, year_start), "director_appointments": director_turnover(w, year_start)}
            if "know" in w.tables:
                k = w.tables["know"]
                row["knowledge_rows"] = int(k.n)
                row["players_studied"] = int(len(np.unique(k.col("person_id")))) if k.n else 0
            result["years"].append(row)
            result["peak_rss_mb"] = int(peak)
            with open(out, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=1)
            print(json.dumps(row), flush=True)
            year_start, t_year = w.calendar.today + 1, time.perf_counter()
    problems = check_invariants(w)
    result["invariant_problems"] = len(problems) if problems else 0
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
