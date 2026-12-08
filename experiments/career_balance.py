"""Long-run balance of development, academies and retirements.

python experiments/career_balance.py [years] [clubs] [squad] [seed] [out.json]
"""
import json
import sys
import time

import numpy as np

from footballuniverse import archive
from footballuniverse.calendar import ymd_to_day
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

SMALL = 20          # associations with the fewest clubs count as "small"


def snapshot(w, small_assocs, since: int) -> dict:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    today = w.calendar.today
    act = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    age = (today - pt.col("birth_day")[act]) / 365.25
    ab, po = pt.col("ability")[act].astype(float), pt.col("potential")[act].astype(float)
    prime = (age >= 23) & (age < 30)
    retired = np.nonzero((pt.col("retired_day") > since) & (pt.col("role") != 1))[0]
    ret_age = (pt.col("retired_day")[retired] - pt.col("birth_day")[retired]) / 365.25
    natural = retired[pt.col("released_day")[retired] == 0]
    nat_age = (pt.col("retired_day")[natural] - pt.col("birth_day")[natural]) / 365.25
    born = (pt.col("created_day") > since) & (pt.col("academy") != 0)
    small = np.isin(pt.col("nation_assoc")[act], small_assocs)
    sizes = np.unique(pt.col("club_id")[act], return_counts=True)[1]
    resist_free = int(((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0)
                                & (pt.col("released_day") > 0)).sum())
    gone_young = float((ret_age < 22).mean()) if len(retired) else None
    return {"players": int(len(act)), "free_agents": resist_free, "exits_under_22": gone_young, "squad_min_mean_max": [int(sizes.min()), round(float(sizes.mean()), 1), int(sizes.max())],
            "age_mean": round(float(age.mean()), 2),
            "age_shares_u20_20s_30plus": [round(float((age < 20).mean()), 3), round(float(((age >= 20) & (age < 30)).mean()), 3), round(float((age >= 30).mean()), 3)],
            "ability_mean": round(float(ab.mean()), 2), "prime_ability_mean": round(float(ab[prime].mean()), 2),
            "prime_ability_std": round(float(ab[prime].std()), 2), "potential_mean": round(float(po.mean()), 2),
            "over_140_150_170": [int((ab >= 140).sum()), int((ab >= 150).sum()), int((ab >= 170).sum())],
            "intake": int(born.sum()), "retired": int(len(retired)),
            "retire_age_mean": round(float(nat_age.mean()), 2) if len(natural) else None,
            "retire_age_p5_p95": [round(float(np.percentile(nat_age, q)), 1) for q in (5, 95)] if len(natural) else None,
            "all_exit_age_mean": round(float(ret_age.mean()), 2) if len(retired) else None,
            "small_players": int(small.sum()), "small_prime_ability": round(float(ab[small & prime].mean()), 2) if (small & prime).any() else None,
            "small_best": int(ab[small].max()) if small.any() else None}


def main() -> None:
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    clubs = int(sys.argv[2]) if len(sys.argv) > 2 else 422
    squad = int(sys.argv[3]) if len(sys.argv) > 3 else 22
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    out_path = sys.argv[5] if len(sys.argv) > 5 else None
    w, _ = generate_world("tiny", seed=seed, total_clubs=clubs, squad=squad)
    cl, at = w.tables["clubs"], w.tables["assocs"]
    counts = np.array([(cl.col("assoc_id") == a).sum() for a in at.ids()])
    small_assocs = at.ids()[np.argsort(counts, kind="stable")[:SMALL]]
    sim = Simulation(w)
    rows, t0 = [], time.perf_counter()
    start = since = w.calendar.today
    for y in range(1, years + 1):
        t = time.perf_counter()
        sim.run_until(ymd_to_day(2026 + y, 7, 2))
        row = {"year": y, **snapshot(w, small_assocs, since), "seconds": round(time.perf_counter() - t, 1),
               "archive_mb": round(archive.size_bytes(w) / 1e6, 1), "person_rows": w.tables["persons"].n}
        since = w.calendar.today
        if y % 10 == 0 or y == years:
            row["violations"] = check_invariants(w)[:5]
        rows.append(row)
        print(json.dumps(row), flush=True)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"years": years, "clubs": clubs, "squad": squad, "seed": seed, "start_day": start,
                       "seconds": round(time.perf_counter() - t0, 1), "rows": rows}, f)


if __name__ == "__main__":
    main()
