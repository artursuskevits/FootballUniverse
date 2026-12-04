"""Load test of the expanded worlds (pinned Transfermarkt snapshot) and multi-year runs.

  load_test.py load <mode> [scale]      create, RSS, simulate week / month / season, save, load, player search + filters
  load_test.py years <mode> <n> [scale] n years, invariants + competition consistency checked after EVERY season (year)
Writes experiments/results/load_<mode>[_<scale>].json or years_<mode>_<n>.json (aggregates only).
"""
import json
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
WATCH = ("PromotionDenied", "GroupDrawFallback", "PlayoffFieldChanged", "PlayoffCancelled", "MinimumRestWaived", "SeasonStartDelayed",
         "SyntheticNationalPoolPlayers", "NationalPoolRepaired", "ReserveTeamForcedDown", "MovementsSuspended", "Forfeits")


def rss_mb() -> int:
    return int(psutil.Process().memory_info().rss / 2 ** 20)


def played(w) -> int:
    m = w.tables["matches"]
    return int((m.col("status") == 1).sum()) if m.n else 0


def timed(fn):
    t = time.perf_counter()
    r = fn()
    return r, round(time.perf_counter() - t, 3)


def load(mode: str, scale: str = "small") -> dict:
    from footballuniverse.api import queries as Q
    from footballuniverse.db.modes import create_world
    from footballuniverse.invariants import check_invariants
    from footballuniverse.persistence import load_world, save_world
    from footballuniverse.sim import Simulation
    out = {"mode": mode, "scale": scale if mode == "hybrid" else None, "rss_mb_start": rss_mb()}
    (w, cat, rep), out["create_s"] = timed(lambda: create_world(mode, scale))
    pt, cl = w.tables["persons"], w.tables["clubs"]
    out.update(rss_mb_after_create=rss_mb(), persons=int(pt.n), clubs=int((cl.col("alive") == 1).sum()), comps=int(w.tables["comps"].n),
               real_persons=int((pt.col("origin") != 0).sum()))
    sim = Simulation(w)
    steps = {}
    for label, days in (("week", 7), ("month", 30 - 7), ("season", 365 - 30)):
        m0 = played(w)
        _, s = timed(lambda: sim.run_days(days))
        steps[label] = {"days": days, "seconds": s, "matches": played(w) - m0,
                        "seconds_per_1000_matches": round(1000 * s / max(1, played(w) - m0), 3), "rss_mb": rss_mb()}
    out["simulate"] = steps
    out["invariants_after_season"] = check_invariants(w)
    tmp = Path(tempfile.mkdtemp())
    try:
        _, out["save_s"] = timed(lambda: save_world(w, tmp / "save"))
        out["save_mb"] = round(sum(f.stat().st_size for f in (tmp / "save").rglob("*") if f.is_file()) / 2 ** 20, 1)
        (w2, _v), out["load_s"] = timed(lambda: load_world(tmp / "save"))
        out["rss_mb_after_load"] = rss_mb()
        out["load_roundtrip_same_counts"] = all(w2.tables[k].n == w.tables[k].n for k in ("persons", "clubs", "comps", "matches"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    views, out["views_build_s"] = timed(lambda: Q.Views(w))
    at = w.tables["assocs"]
    code = dict(zip(at.str_cols["code"], at.ids().tolist()))
    queries = {
        "name 'silva'": dict(q="silva"),
        "name 'muller' (accent-insensitive)": dict(q="muller"),
        "nation BRA": dict(nation=code.get("BRA", 0)),
        "position GK, age 18-21": dict(position="GK", age_min=18, age_max=21),
        "sort by perceived desc, page 1": dict(sort="perceived", order="desc"),
        "sort by name, page 200": dict(page=200),
        "nation ARG + position FWD, sort age": dict(nation=code.get("ARG", 0), position="FWD", sort="age"),
    }
    res = {}
    for k, kw in queries.items():
        try:
            r, s = timed(lambda: Q.players(w, views, **kw))
            res[k] = {"seconds": s, "total": r.get("total"), "rows": len(r.get("rows") or r.get("items") or [])}
        except Exception as e:                                     # an unsupported sort key is a finding, not a crash
            res[k] = {"error": f"{type(e).__name__}: {e}"}
    out["player_queries"] = res
    out["rss_mb_end"] = rss_mb()
    return out


def years(mode: str, n: int, scale: str = "small") -> dict:
    from footballuniverse.competition_checks import check_competition_consistency
    from footballuniverse.db.modes import create_world
    from footballuniverse.invariants import check_invariants
    from footballuniverse.sim import Simulation
    w, cat, rep = create_world(mode, scale)
    sim = Simulation(w)
    per = []
    for y in range(1, n + 1):
        m0 = played(w)
        _, s = timed(lambda: sim.run_days(365))
        inv, cons = check_invariants(w), check_competition_consistency(w)
        pt = w.tables["persons"]
        per.append({"year": y, "seconds": s, "matches": played(w) - m0, "invariants": len(inv), "invariant_examples": inv[:3],
                    "consistency": len(cons), "consistency_examples": cons[:3], "persons": int(pt.n),
                    "active_players": int(((pt.col("role") == 0) & (pt.col("status") == 0)).sum()),
                    "clubs_alive": int((w.tables["clubs"].col("alive") == 1).sum()), "rss_mb": rss_mb()})
        print(json.dumps(per[-1]), flush=True)
    ev = Counter(e.type for e in w.events.pending() if e.type in WATCH)
    return {"mode": mode, "years": n, "per_year": per, "events": dict(ev),
            "total_invariant_issues": sum(p["invariants"] for p in per), "total_consistency_issues": sum(p["consistency"] for p in per)}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "load":
        o = load(a[1], a[2] if len(a) > 2 else "small")
        f = f"load_{a[1]}" + (f"_{a[2]}" if len(a) > 2 else "")
    else:
        o = years(a[1], int(a[2]), a[3] if len(a) > 3 else "small")
        f = f"years_{a[1]}_{a[2]}"
    (ROOT / "experiments" / "results" / f"{f}.json").write_text(json.dumps(o, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps(o, ensure_ascii=False, default=str)[:3000])
