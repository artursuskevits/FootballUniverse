"""League-level metrics of a simulated world, for the Match Engine's acceptance (same script before and after).

python experiments/match_metrics.py [days] [scale] [seed]
"""
import json
import sys
import time

import numpy as np

from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation


def league_metrics(w) -> dict:
    mt, sd, ct = w.tables["matches"], w.tables["standings"], w.tables["comps"]
    league = {int(ct.id[i]) for i in range(ct.n) if ct.cols["kind"][i] == 0}
    sel = (mt.col("status") == 1) & (mt.col("tie") == 0) & np.isin(mt.col("comp_id"), list(league))
    hg, ag = mt.col("hg")[sel].astype(int), mt.col("ag")[sel].astype(int)
    out = {"league_matches": int(sel.sum()), "goals_per_match": round(float((hg + ag).mean()), 3),
           "home_win": round(float((hg > ag).mean()), 3), "draw": round(float((hg == ag).mean()), 3),
           "away_win": round(float((hg < ag).mean()), 3),
           "goal_distribution_0_to_6plus": [round(float(((np.minimum(hg + ag, 6)) == k).mean()), 3) for k in range(7)]}
    # dispersion of finished tables: points per game of the champion and the spread inside a league
    champ, spread = [], []
    keys = np.stack([sd.col("comp_id"), sd.col("season"), sd.col("grp"), sd.col("stage")], axis=1)
    for k in np.unique(keys, axis=0):
        rows = np.nonzero((keys == k).all(axis=1))[0]
        played = sd.col("played")[rows].astype(float)
        if len(rows) >= 10 and played.min() >= 2 * (len(rows) - 1) * 0.9:
            ppg = sd.col("pts")[rows] / played
            champ.append(ppg.max())
            spread.append(ppg.std())
    if champ:
        out.update(finished_tables=len(champ), champion_ppg=round(float(np.mean(champ)), 3), ppg_std=round(float(np.mean(spread)), 3))
    return out


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 365
    scale = sys.argv[2] if len(sys.argv) > 2 else "small"
    w, _cat, _ = create_world("synthetic", scale, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    t = time.perf_counter()
    Simulation(w).run_days(days)
    seconds = time.perf_counter() - t
    out = league_metrics(w)
    played = int((w.tables["matches"].col("status") == 1).sum())
    out.update(days=days, scale=scale, matches=played, seconds=round(seconds, 1), seconds_per_1000=round(1000 * seconds / played, 3))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
