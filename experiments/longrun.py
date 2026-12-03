"""Autonomous long-horizon runs with sporting-plausibility metrics (not only technical invariants).

Usage: python experiments/longrun.py <scale> <years> <seed> [out.json]
Metrics are reported as observed; formulas are never tuned to make one seed pass.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
import time

import numpy as np

from footballuniverse.calendar import age_years
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation


def code_version() -> dict:
    """Which code produced the numbers (results are meaningless without it)."""
    def git(*a):
        try:
            return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout.strip()
        except Exception:                                   # noqa: BLE001
            return None
    st = git("status", "--porcelain", "--untracked-files=no")
    from footballuniverse import regulations
    return {"git_commit": git("rev-parse", "HEAD"), "dirty": bool(st), "dirty_files": st.splitlines()[:20] if st else [],
            "python": platform.python_version(), "numpy": np.__version__, "regulations_version": regulations.VERSION}


def metrics(w) -> dict:
    mt, pt, ct, sr, nt = w.tables["matches"], w.tables["persons"], w.tables["comps"], w.tables["season_results"], w.tables["nteams"]
    played = np.nonzero(mt.col("status") == 1)[0]
    comp_kind = {int(c): int(ct.cols["kind"][ct.row(int(c))]) for c in np.unique(mt.col("comp_id"))}
    lg = played[np.array([comp_kind[int(c)] == 0 for c in mt.col("comp_id")[played]], dtype=bool)]
    goals = (mt.col("hg")[lg].astype(float) + mt.col("ag")[lg])
    act = np.nonzero((pt.col("role") == 0) & (pt.col("status") == 0))[0]
    ages = age_years(pt.col("birth_day")[act], w.calendar.today)
    # title concentration in top leagues: share of titles of the most successful club per association
    top = ct.ids()[(ct.col("kind") == 0) & (ct.col("tier") == 1)]
    share, distinct = [], []
    for c in top.tolist():
        s = np.nonzero((sr.col("comp_id") == c) & (sr.col("pos") == 1))[0]
        if len(s) >= 5:
            _, cnt = np.unique(sr.cols["club_id"][s], return_counts=True)
            share.append(cnt.max() / len(s)); distinct.append(len(cnt) / len(s))
    # WINDOWED metrics (the cumulative ones above mechanically fall as history grows: distinct/len(s) <= pool/len(s)).
    # Last 10 completed seasons per top league: distinct champions, share of the most successful club, year-over-year repeat rate.
    wd, wsh, rep = [], [], []
    for c in top.tolist():
        s = np.nonzero((sr.col("comp_id") == c) & (sr.col("pos") == 1))[0]
        if len(s) < 10:
            continue
        s = s[np.argsort(sr.cols["season"][s], kind="stable")]
        champs = sr.cols["club_id"][s][-10:]
        _, cnt = np.unique(champs, return_counts=True)
        wd.append(len(cnt) / 10); wsh.append(cnt.max() / 10)
        rep.append(float((champs[1:] == champs[:-1]).mean()))
    elo = nt.col("elo")
    return {"matches_played": int(len(played)), "league_goals_per_match": round(float(goals.mean()), 3),
            "league_goals_std": round(float(goals.std()), 3), "home_win_share": round(float((mt.col("hg")[lg] > mt.col("ag")[lg]).mean()), 3),
            "draw_share": round(float((mt.col("hg")[lg] == mt.col("ag")[lg]).mean()), 3),
            "active_players": int(len(act)), "age_mean": round(float(ages.mean()), 2), "age_p5": float(np.percentile(ages, 5)),
            "age_p95": float(np.percentile(ages, 95)),
            "title_share_of_top_club_mean": round(float(np.mean(share)), 3) if share else None,
            "distinct_champions_per_season_mean": round(float(np.mean(distinct)), 3) if distinct else None,
            "window10_distinct_champions_per_season": round(float(np.mean(wd)), 3) if wd else None,
            "window10_top_club_title_share": round(float(np.mean(wsh)), 3) if wsh else None,
            "window10_champion_repeat_rate": round(float(np.mean(rep)), 3) if rep else None,
            "elo_min": round(float(elo.min())), "elo_max": round(float(elo.max())), "elo_std": round(float(elo.std()), 1),
            "persons_total": int(pt.n), "matches_rows": int(mt.n), "pstats_rows": int(w.tables["pstats"].n)}


def main() -> None:
    scale, years, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    out = sys.argv[4] if len(sys.argv) > 4 else None
    w, _ = generate_world(scale, seed=seed)
    sim = Simulation(w)
    series = []
    t0 = time.time()
    for y in range(1, years + 1):
        t = time.time()
        sim.run_days(365)
        row = {"year": y, "seconds": round(time.time() - t, 1)}
        if y in (1, 5, 10, 20, 30, 50, 75, 100) or y == years:
            row.update(metrics(w))
        series.append(row)
        print(json.dumps(row), flush=True)
    res = {"code": code_version(), "scale": scale, "years": years, "seed": seed, "total_seconds": round(time.time() - t0, 1),
           "invariants": check_invariants(w)[:5], "consistency": check_competition_consistency(w)[:5], "series": series}
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
    print("DONE", json.dumps({k: v for k, v in res.items() if k != "series"}))


if __name__ == "__main__":
    main()
