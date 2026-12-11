"""Economy measurements of one world: named clubs, countries, wages by level, and the transfer market over each season.

    python experiments/economy_snapshot.py --mode real --seasons 1 --out experiments/results/economy_baseline_v02.json

Used for the before/after comparison of the v0.3 economy; it only reads the world."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from footballuniverse import archive, finance, market, staff  # noqa: E402
from footballuniverse.db.modes import create_world  # noqa: E402
from footballuniverse.invariants import check_invariants  # noqa: E402
from footballuniverse.sim import Simulation  # noqa: E402

CLUBS = ["Real Madrid", "FC Barcelona", "Manchester City", "Manchester United", "Bayern Munich", "Paris Saint-Germain",
         "Newcastle United", "Ajax Amsterdam", "SL Benfica", "GNK Dinamo Zagreb", "CR Flamengo", "SE Palmeiras",
         "Al-Hilal SFC", "Vissel Kobe", "Urawa Red Diamonds", "Ulsan HD", "Jeonbuk Hyundai Motors", "FC Flora Tallinn",
         "FCI Levadia", "JK Trans Narva"]
COUNTRIES = ["ENG", "ESP", "GER", "ITA", "FRA", "NED", "POR", "CRO", "BRA", "ARG", "KSA", "JPN", "KOR", "USA", "NOR", "EST"]


def find_club(ct, name: str):
    from footballuniverse.db.openfootball import core, norm
    alive = [i for i in range(ct.n) if ct.cols["alive"][i] == 1 and ct.cols["team_type"][i] == 0]
    for test in (lambda n: n == name, lambda n: core(n) == core(name), lambda n: norm(name) in norm(n)):
        hit = [i for i in alive if test(ct.str_cols["name"][i])]
        if hit:
            return max(hit, key=lambda i: ct.cols["reputation"][i])
    return None


# one ordinary club from further down: the one with the middle income of that division when the run starts
LEVELS = {"small professional (England, tier 4)": ("ENG", 4), "semi-professional (Estonia, tier 2)": ("EST", 2),
          "amateur (Estonia, tier 4)": ("EST", 4)}
_picked: dict = {}


def level_clubs(w) -> dict:
    ct, at = w.tables["clubs"], w.tables["assocs"]
    if not _picked:
        rows = finance.business_clubs(w)
        tier = finance._club_tiers(w)
        for label, (code, t) in LEVELS.items():
            if code not in at.str_cols["code"]:
                continue
            aid = int(at.id[at.str_cols["code"].index(code)])
            m = rows[(ct.cols["assoc_id"][rows] == aid) & (tier[rows] == t)]
            if len(m):
                _picked[label] = int(ct.id[m[np.argsort(ct.cols["revenue"][m], kind="stable")][len(m) // 2]])
    return {label: ct.row(cid) for label, cid in _picked.items()}


def clubs_now(w) -> dict:
    ct, co = w.tables["clubs"], w.tables["contracts"]
    bill = {}
    act = co.col("state") == 0
    for c, wage in zip(co.col("club_id")[act].tolist(), co.col("wage")[act].tolist()):
        bill[c] = bill.get(c, 0) + wage
    out = {}
    wanted = {name: find_club(ct, name) for name in CLUBS}
    wanted.update(level_clubs(w))
    for name, r in wanted.items():
        if r is None:
            out[name] = None
            continue
        row = {k: int(ct.cols[k][r]) for k in ("reputation", "revenue", "tv", "sponsor", "merch", "capacity", "ticket", "balance",
                                               "wage_budget", "transfer_budget", "debt")}
        row.update(name=ct.str_cols["name"][r], wage_bill=int(bill.get(int(ct.id[r]), 0)))
        out[name] = row
    return out


def world_now(w) -> dict:
    ct, at, co, pt = w.tables["clubs"], w.tables["assocs"], w.tables["comps"], w.tables["persons"]
    rows = finance.business_clubs(w)
    tier = finance._club_tiers(w)
    con = w.tables["contracts"]
    act = con.col("state") == 0
    club_row = {int(i): r for r, i in enumerate(ct.ids().tolist())}
    countries = {}
    for code in COUNTRIES:
        if code not in at.str_cols["code"]:
            continue
        aid = int(at.id[at.str_cols["code"].index(code)])
        top = rows[(ct.cols["assoc_id"][rows] == aid) & (tier[rows] == 1)]
        if not len(top):
            continue
        ids = set(ct.ids()[top].tolist())
        wages = np.array([wg for c, wg in zip(con.col("club_id")[act].tolist(), con.col("wage")[act].tolist()) if c in ids])
        rev = ct.cols["revenue"][top]
        countries[code] = dict(clubs=len(top), revenue_total=int(rev.sum()), revenue_max=int(rev.max()),
                               revenue_median=int(np.median(rev)), transfer_budget_total=int(ct.cols["transfer_budget"][top].sum()),
                               wage_median=int(np.median(wages)) if len(wages) else 0,
                               wage_p90=int(np.percentile(wages, 90)) if len(wages) else 0,
                               wage_max=int(wages.max()) if len(wages) else 0)
    by_tier = {}
    wage_tier = {}
    for c, wg in zip(con.col("club_id")[act].tolist(), con.col("wage")[act].tolist()):
        r = club_row.get(c)
        if r is not None:
            wage_tier.setdefault(int(min(tier[r], 5)), []).append(wg)
    for t, v in sorted(wage_tier.items()):
        by_tier[str(t)] = dict(contracts=len(v), median=int(np.median(v)), p10=int(np.percentile(v, 10)), p90=int(np.percentile(v, 90)))
    rev = np.sort(ct.cols["revenue"][rows].astype(float))[::-1]
    total_wage = float(con.col("wage")[act].sum())
    return dict(
        clubs=int(len(rows)), revenue_total=int(rev.sum()), revenue_top20_share=round(float(rev[:20].sum() / max(rev.sum(), 1)), 4),
        revenue_top20=[int(x) for x in rev[:20]], wage_total=int(total_wage), wage_to_revenue=round(total_wage / max(rev.sum(), 1), 3),
        debt_total=int(ct.cols["debt"][rows].sum() + ct.cols["overdue"][rows].sum()),
        clubs_in_crisis=int((ct.cols["crisis"][rows] >= 2).sum()),
        players=int(((pt.col("status") == 0) & (pt.col("role") == 0)).sum()),
        free_agents=int(((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") == 0)).sum()),
        wages_by_tier=by_tier, countries=countries)


def health_between(w, first_day: int, last_day: int) -> dict:
    """Slow-moving signs of a world going wrong: squad levels, money from owners, failed clubs, sackings, how unequal the
    divisions are and how far league standing has moved apart."""
    ct, pt, sj = w.tables["clubs"], w.tables["persons"], w.tables["staff_jobs"]
    players = (pt.col("status") == 0) & (pt.col("role") == 0)
    ledger = archive.view(w, "ledger", where=lambda c: (c["day"] >= first_day) & (c["day"] < last_day))
    cat, amount = ledger.col("cat"), ledger.col("amount").astype(float)
    managers = (sj.col("role") == staff.STAFF_MANAGER) & (sj.col("end") >= first_day) & (sj.col("end") < last_day)
    rows = finance.business_clubs(w)
    tier = finance._club_tiers(w)
    top = rows[(tier[rows] == 1) & (ct.cols["comp_id"][rows] != 0)]
    ratios = []
    for comp in np.unique(ct.cols["comp_id"][top]).tolist():
        rev = ct.cols["revenue"][top[ct.cols["comp_id"][top] == comp]].astype(float)
        if len(rev) >= 8:
            ratios.append(rev.max() / max(float(np.median(rev)), 1.0))
    reps = w.tables["economy"].col("league_rep").astype(float)
    return dict(mean_ability=round(float(pt.col("ability")[players].mean()), 2),
                best_500_ability=round(float(np.sort(pt.col("ability")[players])[-500:].mean()), 2),
                owner_investment=int(amount[cat == finance.C["owner investment"]].sum()),
                clubs_gone=int((ct.col("alive") == 0).sum()),
                managers_sacked=int((managers & (sj.col("reason") == staff.R_SACKED)).sum()),
                richest_to_median_revenue=round(float(np.median(ratios)), 2) if ratios else None,
                league_reputation_mean=round(float(reps.mean()), 1), league_reputation_spread=round(float(reps.std()), 1))


def market_between(w, first_day: int, last_day: int) -> dict:
    tr, ct = w.tables["transfers"], w.tables["clubs"]
    sel = (tr.col("day") >= first_day) & (tr.col("day") < last_day)
    kind, fee = tr.col("kind")[sel], tr.col("fee")[sel].astype(float)
    a, b = tr.col("from_club")[sel], tr.col("to_club")[sel]
    paid = (kind == market.TRANSFER) & (fee > 0)
    assoc = dict(zip(ct.ids().tolist(), ct.col("assoc_id").tolist()))
    abroad = np.array([assoc.get(int(x)) != assoc.get(int(y)) for x, y in zip(a, b)], dtype=bool)
    f = np.sort(fee[paid])[::-1]
    return dict(moves=int(sel.sum()), by_kind={market.KIND_NAMES[k]: int((kind == k).sum()) for k in range(len(market.KIND_NAMES))},
                paid=int(paid.sum()), fees_total=int(f.sum()), international_paid=int((paid & abroad).sum()),
                international_fees=int(fee[paid & abroad].sum()),
                over_100m=int((f >= 1e8).sum()), over_50m=int((f >= 5e7).sum()), over_20m=int((f >= 2e7).sum()),
                over_5m=int((f >= 5e6).sum()), over_1m=int((f >= 1e6).sum()), top10=[int(x) for x in f[:10]],
                median_fee=int(np.median(f)) if len(f) else 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="real")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--seasons", type=int, default=1)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    t0 = time.time()
    w = create_world(args.mode, args.scale, args.seed)[0]
    sim = Simulation(w)
    sim.run_days(1)
    out = dict(mode=args.mode, scale=args.scale, seed=args.seed, build_seconds=round(time.time() - t0),
               start=dict(world=world_now(w), clubs=clubs_now(w)), seasons=[])
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    for s in range(args.seasons):
        t = time.time()
        first = w.calendar.today
        sim.run_days(365)
        out["seasons"].append(dict(season=s + 1, seconds=round(time.time() - t), market=market_between(w, first, w.calendar.today),
                                   world=world_now(w), clubs=clubs_now(w), health=health_between(w, first, w.calendar.today),
                                   violations=check_invariants(w)))
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print("season", s + 1, "done in", out["seasons"][-1]["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
