"""Migration measurements on a simulated world, season by season (aggregates only).

    python experiments/v05_migration.py OUT.json [--scale small] [--seed 3] [--seasons 4] [--load DIR]

Per season: permanent moves and the international share; per country group (by the strength of its top division) what it
exports and imports; retention of young talents (age <= 23, top tenth of the world by true ability: an experiment may read
the truth, the game never shows it) in their home country; stability of the main country-to-country routes (overlap with
the year before); staff moves, international or domestic; and what clubs do with young signings (age <= 19): first team or
youth squad, own first team or youth side."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from footballuniverse.calendar import ymd_to_day
from footballuniverse.db.modes import create_world
from footballuniverse.persistence import load_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


def country_groups(w) -> dict:
    """assoc id -> 0 weak / 1 middle / 2 strong, by the mean ability of the players of its clubs."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    cr = np.array([ct.row(int(c)) for c in pt.col("club_id")[rows].tolist()])
    ok = cr >= 0
    assoc = ct.col("assoc_id")[cr[ok]]
    ab = pt.col("ability")[rows][ok].astype(float)
    ids = np.unique(assoc)
    mean = {int(a): float(ab[assoc == a].mean()) for a in ids}
    order = sorted(mean, key=mean.get)
    n = len(order)
    return {a: min(2, 3 * i // n) for i, a in enumerate(order)}


def season_record(w, since: int, prev_routes: dict | None) -> tuple:
    pt, ct, tr = w.tables["persons"], w.tables["clubs"], w.tables["transfers"]
    grp = country_groups(w)
    out: dict = {"date": int(w.calendar.today)}
    assoc_of = {int(i): int(a) for i, a in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}
    ttype = {int(i): int(t) for i, t in zip(ct.ids().tolist(), ct.col("team_type").tolist())}
    sel = np.nonzero((tr.col("day") >= since) & np.isin(tr.col("kind"), (0, 2, 3)) &
                     (tr.col("from_club") != 0) & (tr.col("to_club") != 0))[0] if tr.n else np.zeros(0, dtype=int)
    exp = {0: 0, 1: 0, 2: 0}
    imp = {0: 0, 1: 0, 2: 0}
    dom = {0: 0, 1: 0, 2: 0}
    routes: dict = {}
    for i in sel.tolist():
        a, b = assoc_of.get(int(tr.cols["from_club"][i])), assoc_of.get(int(tr.cols["to_club"][i]))
        if not a or not b:
            continue
        if a == b:
            dom[grp.get(a, 1)] += 1
        else:
            exp[grp.get(a, 1)] += 1
            imp[grp.get(b, 1)] += 1
            routes[(a, b)] = routes.get((a, b), 0) + 1
    out.update(permanent_moves=int(len(sel)), international=int(sum(exp.values())),
               exported_by_group=exp, imported_by_group=imp, domestic_by_group=dom)
    # route stability: the ten biggest routes against last year's ten
    top = {k for k, _ in sorted(routes.items(), key=lambda kv: -kv[1])[:50]}
    if prev_routes is not None and top:
        prev = {k for k, _ in sorted(prev_routes.items(), key=lambda kv: -kv[1])[:50]}
        out["route_overlap_top50"] = round(len(top & prev) / max(1, len(top | prev)), 3)
        n = sum(routes.values())
        out["moves_on_last_years_routes"] = round(sum(v for k, v in routes.items() if k in prev_routes) / max(1, n), 3)
        out["top50_routes_share_of_moves"] = round(sum(routes[k] for k in top) / max(1, n), 3)
    out["routes_total"] = len(routes)
    # retention of talents: young, true ability in the top tenth of young players; where do they play now
    act = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    age = (w.calendar.today - pt.col("birth_day")[act]) / 365.25
    young = act[(age <= 23) & (age >= 16)]
    if len(young):
        ab = pt.col("ability")[young].astype(float)
        talent = young[ab >= np.quantile(ab, 0.9)]
        home = pt.col("nation_assoc")[talent]
        club = pt.col("club_id")[talent]
        at = np.array([assoc_of.get(int(c), 0) for c in club.tolist()])
        abroad = (at != 0) & (at != home)
        rec = {}
        for g in (0, 1, 2):
            m = np.array([grp.get(int(h), 1) == g for h in home.tolist()])
            if m.sum():
                rec[g] = {"talents": int(m.sum()), "abroad_share": round(float(abroad[m].mean()), 3),
                          "unattached_share": round(float((at[m] == 0).mean()), 3)}
        out["talent_retention_by_home_group"] = rec
    # staff moves and the youth signings of the season
    out["staff_moves"] = dict(STAFF)
    STAFF.update(domestic=0, international=0, other=0)
    from footballuniverse import owners
    by_strategy: dict = {}
    first = ct.col("alive") == 1
    for r in np.nonzero(first & (ct.col("team_type") == 0))[0].tolist():
        by_strategy.setdefault(owners.STRATEGIES[owners.of(w, r)["strategy"]]["name"], [0, 0])[1] += 1
    young_sign = {"signings": 0, "youth_squad": 0, "first_squad": 0, "into_youth_side": 0, "abroad": 0}
    for i in sel.tolist():
        p = int(tr.cols["person_id"][i])
        if not pt.has(p):
            continue
        r = pt.row(p)
        age_at = (int(tr.cols["day"][i]) - int(pt.cols["birth_day"][r])) / 365.25
        if age_at > 19:
            continue
        young_sign["signings"] += 1
        br = ct.row(int(tr.cols["to_club"][i])) if ct.has(int(tr.cols["to_club"][i])) else -1
        if br >= 0:
            by_strategy.setdefault(owners.STRATEGIES[owners.of(w, br)["strategy"]]["name"], [0, 0])[0] += 1
        if int(pt.cols["club_id"][r]) == int(tr.cols["to_club"][i]):
            young_sign["youth_squad" if int(pt.cols["squad"][r]) == 1 else "first_squad"] += 1
        if ttype.get(int(tr.cols["to_club"][i]), 0) != 0:
            young_sign["into_youth_side"] += 1
        a, b = assoc_of.get(int(tr.cols["from_club"][i])), assoc_of.get(int(tr.cols["to_club"][i]))
        young_sign["abroad"] += int(bool(a and b and a != b))
    young_sign["by_owner_strategy_[signings, clubs]"] = by_strategy
    out["young_signings_19_and_under"] = young_sign
    return out, routes


prev_routes_seq: list = [0]
_cache: dict = {}
STAFF = {"domestic": 0, "international": 0, "other": 0}


def collect_events(w, assoc_of) -> None:
    """Every day: the log keeps only what has not been saved yet, so it is read before it can be trimmed."""
    for e in w.events.since(prev_routes_seq[0]):
        if e.type == "StaffMoved":
            a, b = assoc_of.get(int(e.payload.get("from_club") or 0)), assoc_of.get(int(e.payload.get("to_club") or 0))
            STAFF["other" if not (a and b) else "domestic" if a == b else "international"] += 1
    prev_routes_seq[0] = w.events.last_seq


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
    year = w.calendar.date.year
    prev_routes_seq[0] = w.events.last_seq
    prev = None
    rec = {"args": vars(a), "seasons": []}
    for i in range(a.seasons):
        since, t = w.calendar.today, time.time()
        end = ymd_to_day(year + i + 1, 6, 25)
        ct = w.tables["clubs"]
        amap = {int(i): int(x) for i, x in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}
        while w.calendar.today < end:
            sim.step_day()
            if w.calendar.date.day == 1:
                amap = {int(i): int(x) for i, x in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}
            collect_events(w, amap)
        r, prev = season_record(w, since, prev)
        r["seconds"] = round(time.time() - t, 1)
        rec["seasons"].append(r)
        Path(a.out).write_text(json.dumps(rec), encoding="utf-8")
        print(f"season {i + 1}: {json.dumps(r)}", flush=True)


if __name__ == "__main__":
    main()
