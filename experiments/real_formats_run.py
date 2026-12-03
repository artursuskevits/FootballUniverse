"""Multi-year run of the REAL world with the pilot regulations (subphase D): per pilot competition and season the champion,
matches played, play-off matches, and the engine events that show where rules bent (promotion denied, group-draw fallback,
play-off field changed, rest waived, delayed seasons, synthetic national-pool players); consistency violations; runtime per
1,000 matches. Usage: .venv/Scripts/python.exe experiments/real_formats_run.py [years] [out.json]"""
import json
import sys
import time
from collections import Counter

import numpy as np

from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation

WATCH = ("PromotionDenied", "GroupDrawFallback", "PlayoffFieldChanged", "PlayoffCancelled", "MinimumRestWaived", "SeasonStartDelayed",
         "SyntheticNationalPoolPlayers", "NationalPoolRepaired", "ReserveTeamForcedDown", "MovementsSuspended", "Forfeits")


def main(years=2, out=None):
    t0 = time.perf_counter()
    w, cat, rep = create_world("real")
    t1 = time.perf_counter()
    Simulation(w).run_days(int(365 * years))
    t2 = time.perf_counter()
    ct, mt, sr, cl = w.tables["comps"], w.tables["matches"], w.tables["season_results"], w.tables["clubs"]
    name = lambda c: ct.str_cols["name"][ct.row(int(c))]                                  # noqa: E731
    cname = lambda c: cl.str_cols["name"][cl.row(int(c))] if cl.has(int(c)) else str(c)  # noqa: E731
    comps = []
    for r in rep["real_formats"]["competitions"]:
        if not r.get("applied"):
            continue
        cid = r["comp_id"]
        per = {}
        for s in sorted(set(mt.col("season")[mt.col("comp_id") == cid].tolist())):
            m = (mt.col("comp_id") == cid) & (mt.col("season") == s)
            res = np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == s))[0]
            champ = cname(sr.cols["club_id"][res[np.argmin(sr.col("pos")[res])]]) if len(res) else None
            per[int(s)] = {"matches_played": int((m & (mt.col("status") == 1)).sum()), "matches_total": int(m.sum()),
                           "knockout_matches": int((m & (mt.col("tie") != 0)).sum()), "champion": champ, "finished": bool(len(res))}
        comps.append({"assoc": r["assoc"], "name": r["name"], "status": r["status"], "seasons": per})
    playoffs = []
    for p in w.meta.get("pyramid_registry", {}).values():
        for mv in p["movements"]:
            if mv["type"] == "playoff":
                m = mt.col("comp_id") == mv["comp"]
                playoffs.append({"pyramid": p["key"], "playoff": name(mv["comp"]), "matches": int((m & (mt.col("status") == 1)).sum())})
    ev = Counter(e.type for e in w.events.pending() if e.type in WATCH)
    moves = [m for e in w.events.pending() if e.type == "SeasonEnded" for m in e.payload["moves"]]
    res = {"years": years, "create_s": round(t1 - t0, 1), "simulate_s": round(t2 - t1, 1), "matches": int(mt.n),
           "seconds_per_1000_matches": round((t2 - t1) / max(1, int((mt.col("status") == 1).sum())) * 1000, 3),
           "violations": check_competition_consistency(w), "invariants": check_invariants(w), "events": dict(ev),
           "moves": len(moves), "moves_why": dict(Counter(m["why"].split(":")[0] for m in moves).most_common(20)),
           "competitions": comps, "playoffs": playoffs, "calendars": rep["real_formats"]["calendars"]}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 2, sys.argv[2] if len(sys.argv) > 2 else None)
