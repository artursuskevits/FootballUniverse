"""Long-run laboratory: simulate a world season by season and record what changed. Runs on v0.4 and on v0.5 code (columns
that do not exist are simply left out), so both are measured the same way. Aggregates only.

    PYTHONPATH=<checkout>/src python experiments/v05_lab.py <out.json> [--scale small] [--seed 3] [--seasons 10]
        [--mode synthetic] [--save <dir>] [--load <dir>] [--intervention name:CODE]

The record is written after every season, so an interrupted run keeps what it did. ``--intervention`` is for controlled
experiments only (never part of a normal game): see ``v05_interventions.py``.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import psutil

from footballuniverse.calendar import ymd_to_day
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


def top_flights(w) -> dict:
    """{association id: rows of the clubs in its top division}."""
    ct, co = w.tables["clubs"], w.tables["comps"]
    tier = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    kind = dict(zip(co.ids().tolist(), co.col("kind").tolist()))
    out: dict = {}
    for r in np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0))[0].tolist():
        c = int(ct.cols["comp_id"][r])
        if tier.get(c) == 1 and kind.get(c) == 0:
            out.setdefault(int(ct.cols["assoc_id"][r]), []).append(r)
    return out


def snapshot(w, since: int, seconds: float) -> dict:
    pt, ct, at, e = w.tables["persons"], w.tables["clubs"], w.tables["assocs"], w.tables["economy"]
    player = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    rows = np.nonzero(player)[0]
    ability = pt.col("ability")[rows].astype(float)
    age = (w.calendar.today - pt.col("birth_day")[rows]) / 365.25
    club = pt.col("club_id")[rows]
    order = np.lexsort((-ability, club))
    ids, start, count = np.unique(club[order], return_index=True, return_counts=True)
    best = {int(c): float(ability[order[s:s + min(n, 16)]].mean()) for c, s, n in zip(ids, start, count) if c}
    code = {int(i): at.str_cols["code"][k] for k, i in enumerate(at.ids().tolist())}
    where = {int(a): r for r, a in enumerate(e.col("assoc_id").tolist())} if e.n else {}
    countries = {}
    for aid, clubs in top_flights(w).items():
        strength = sorted((best.get(int(ct.id[r]), 0.0) for r in clubs), reverse=True)[:8]
        d = {"clubs": len(clubs), "strength": round(float(np.mean(strength)), 2),
             "reputation": round(float(np.sort(ct.col("reputation")[clubs].astype(float))[::-1][:8].mean()), 2),
             "anchor": round(float(np.mean(ct.col("level_anchor")[clubs])), 2)}
        if "elo" in ct.cols:
            d["elo"] = round(float(np.sort(ct.col("elo")[clubs].astype(float))[::-1][:4].mean()), 1)
        d["revenue"] = int(ct.col("revenue")[clubs].sum())
        d["crisis"] = int((ct.col("crisis")[clubs] >= 2).sum())
        d["top_club"] = int(ct.col("reputation")[clubs].max())
        for col in ("repute",):
            if col in ct.cols:
                d["repute"] = round(float(np.sort(ct.col("repute")[clubs])[::-1][:8].mean()), 2)
        r = where.get(aid)
        if r is not None:
            for col in ("league_rep", "market", "gdp", "interest", "infrastructure", "investment", "coaching", "price"):
                if col in e.cols:
                    d[col] = round(float(e.cols[col][r]), 4)
        d["youth_index"] = round(float(at.cols["youth_index"][at.row(aid)]), 2)
        top = max(clubs, key=lambda x: best.get(int(ct.id[x]), 0.0))
        d["best_club"] = ct.str_cols["name"][top]
        countries[code.get(aid, str(aid))] = d
    alive = (ct.col("alive") == 1) & (ct.col("team_type") == 0)
    out = {"date": int(w.calendar.today), "seconds": round(seconds, 1),
           "memory_mb": int(psutil.Process().memory_info().rss / 1e6), "countries": countries,
           "active_players": int(len(rows)), "free_agents": int((club == 0).sum()),
           "free_agents_by_age": [int(((club == 0) & (age >= a) & (age < b)).sum()) for a, b in ((0, 21), (21, 24), (24, 28), (28, 32), (32, 99))],
           "median_age": round(float(np.median(age)), 2), "mean_ability": round(float(ability.mean()), 2),
           "top500_ability": round(float(np.sort(ability)[::-1][:500].mean()), 2), "elite_150": int((ability >= 150).sum()),
           "clubs_alive": int(alive.sum()), "clubs_dead": int((ct.col("alive") == 0).sum()),
           "crisis": [int((alive & (ct.col("crisis") == k)).sum()) for k in range(4)],
           "problems": len(check_invariants(w))}
    for col in ("revenue", "wage_budget", "balance", "transfer_budget", "debt"):
        if col in ct.cols:
            v = ct.col(col)[alive].astype(float)
            out[f"{col}_total"] = float(v.sum())
            if col == "revenue" and v.sum() > 0:
                s = np.sort(v)[::-1]
                out["revenue_top20_share"] = round(float(s[:20].sum() / v.sum()), 4)
            if col == "balance":
                out["clubs_negative_balance"] = int((v < 0).sum())
    tr = w.tables["transfers"]
    if tr.n:
        sel = np.nonzero((tr.col("day") >= since) & (tr.col("kind") != 4))[0]
        assoc = {int(i): int(a) for i, a in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}
        intl = 0
        for i in sel.tolist():
            a, b = assoc.get(int(tr.cols["from_club"][i])), assoc.get(int(tr.cols["to_club"][i]))
            intl += bool(a and b and a != b)
        out.update(moves=int(len(sel)), international=int(intl), fees=int(tr.col("fee")[sel].sum()),
                   paid=int((tr.col("fee")[sel] > 0).sum()))
    # winners of finished continental tournaments: the world keeps them as history[confed:code] = [[season, winner, runner-up], ...]
    hist = w.meta.get("intl", {}).get("history", {})
    champions = {}
    for key, rows in hist.items():
        won = [int(r[1]) for r in rows if int(r[1])]
        if won:
            champions[key] = {"titles": len(won), "distinct": len(set(won)), "top_share": round(max(map(won.count, set(won))) / len(won), 3),
                              "last": ct.str_cols["name"][ct.row(won[-1])] if ct.has(won[-1]) else str(won[-1])}
    out["continental_champions"] = champions
    out["population"] = (w.meta.get("population") or [None])[-1]
    if tr.n:
        assoc = {int(i): int(a) for i, a in zip(ct.ids().tolist(), ct.col("assoc_id").tolist())}
        sel = np.nonzero((tr.col("day") >= since) & (tr.col("from_club") != 0) & (tr.col("to_club") != 0) & (tr.col("kind") != 4))[0]
        for i in sel.tolist():
            a, b = assoc.get(int(tr.cols["from_club"][i])), assoc.get(int(tr.cols["to_club"][i]))
            if a and b and a != b and code.get(a) in countries:
                d = countries[code[a]]
                d["sold_abroad"] = d.get("sold_abroad", 0) + 1
                d["export_fees"] = d.get("export_fees", 0) + int(tr.cols["fee"][i])
    return out


NOTABLE = ("InfrastructureStarted", "InfrastructureCompleted", "InvestmentStarted", "InvestmentEnded", "OwnerChanged",
           "FinancialCrisis", "FinancialRecovery", "StrategyChanged", "StaffSacked", "CoachAppointed")


class _Watch:
    """Counts, per season, the events that belong to the clubs of one country and keeps the notable ones in order with their day:
    the recorded chain of cause and effect for a controlled experiment."""

    def __init__(self, w, code):
        at, ct = w.tables["assocs"], w.tables["clubs"]
        aid = int(at.id[at.str_cols["code"].index(code)])
        self.aid, self.last = aid, w.events.last_seq
        self.clubs = set(ct.ids()[ct.col("assoc_id") == aid].tolist())
        self.names = {int(i): n for i, n in zip(ct.ids().tolist(), ct.str_cols["name"])}
        self.counts: dict = {}

    def collect(self, w) -> list:
        out = []
        for ev in w.events.since(self.last):
            p = ev.payload
            club = p.get("club_id") or p.get("to") or 0
            mine = club in self.clubs
            if ev.type == "PlayerTransferred" and p.get("from") in self.clubs and p.get("to") not in self.clubs:
                self.counts["sold_abroad"] = self.counts.get("sold_abroad", 0) + 1
                self.counts["sold_abroad_fees"] = self.counts.get("sold_abroad_fees", 0) + int(p.get("fee", 0))
            elif mine and ev.type in NOTABLE:
                self.counts[ev.type] = self.counts.get(ev.type, 0) + 1
                out.append({"day": int(getattr(ev, "day", 0)), "type": ev.type, "club": self.names.get(club, club),
                            **{k: v for k, v in p.items() if k not in ("club_id", "person_ids")}})
        self.last = w.events.last_seq
        return out[:400]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--seasons", type=int, default=10)
    ap.add_argument("--mode", default="synthetic")
    ap.add_argument("--save", default="")
    ap.add_argument("--load", default="")
    ap.add_argument("--intervention", default="")
    ap.add_argument("--lasting", type=float, default=None, help="economy2.LASTING_SHARE: share of continental money a wage budget counts on")
    ap.add_argument("--watch", default="", help="country code: the events of its clubs are counted per season and the notable ones kept in order")
    ap.add_argument("--checkpoint", default="", help="folder: the world and the record are saved after every season")
    ap.add_argument("--resume", action="store_true", help="continue from --checkpoint (state and random streams are restored)")
    a = ap.parse_args()
    if a.lasting is not None:
        from footballuniverse import economy2
        economy2.LASTING_SHARE = a.lasting
    t0 = time.time()
    ck = Path(a.checkpoint) if a.checkpoint else None
    done = None
    if a.resume and ck and (ck / "record.json").exists():
        w = load_world(ck / "world")[0]
        done = json.loads((ck / "record.json").read_text(encoding="utf-8"))
        print(f"resumed after season {len(done['seasons'])}", flush=True)
    else:
        w = load_world(Path(a.load))[0] if a.load else create_world(a.mode, a.scale, seed=a.seed)[0]
    sim = Simulation(w)
    hook = None
    if a.intervention:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import v05_interventions
        hook = v05_interventions.build(w, a.intervention)
    record = done or {"args": vars(a), "clubs": int(w.tables["clubs"].n), "persons": int(w.tables["persons"].n), "seasons": []}
    if not done:
        record["start"] = snapshot(w, w.calendar.today, time.time() - t0)
    year = int(record["args"].get("start_year") or (w.calendar.date.year if not done else 2026))
    record["args"]["start_year"] = year
    me = psutil.Process()
    watch = _Watch(w, a.watch) if a.watch else None
    for i in range(len(record["seasons"]), a.seasons):
        since, t = w.calendar.today, time.time()
        end = ymd_to_day(year + i + 1, 6, 25)
        while w.calendar.today < end:
            sim.step_day()
            if hook and w.calendar.date.day == 1:
                hook(w)
        snap = snapshot(w, since, time.time() - t)
        if watch:
            record.setdefault("chain", []).extend(watch.collect(w))
            snap["watch_counts"] = dict(watch.counts)
            watch.counts.clear()
        snap["rss_mb"] = round(me.memory_info().rss / 2 ** 20)
        record["seasons"].append(snap)
        if ck:
            ck.mkdir(parents=True, exist_ok=True)
            save_world(w, ck / "world")
            snap["save_mb"] = round(sum(f.stat().st_size for f in (ck / "world").rglob("*") if f.is_file()) / 2 ** 20, 1)
            (ck / "record.json").write_text(json.dumps(record), encoding="utf-8")
        Path(a.out).write_text(json.dumps(record), encoding="utf-8")
        print(f"season {i + 1}/{a.seasons} {time.time() - t:.0f}s", flush=True)
    if a.save:
        save_world(w, Path(a.save))


if __name__ == "__main__":
    main()
