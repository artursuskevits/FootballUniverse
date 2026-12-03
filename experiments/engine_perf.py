"""Performance of the competition engine: world creation + N simulated days (synthetic small world).
Usage: .venv/Scripts/python.exe experiments/engine_perf.py [days] [out.json]"""
import json
import sys
import time

from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.sim import Simulation


def main(days=365, out=None):
    t0 = time.perf_counter()
    w, _ = generate_world("small", seed=1)
    t1 = time.perf_counter()
    Simulation(w).run_days(days)
    t2 = time.perf_counter()
    res = {"world": "synthetic small seed 1", "days": days, "create_s": round(t1 - t0, 2), "simulate_s": round(t2 - t1, 2),
           "matches": int(w.tables["matches"].n), "violations": check_competition_consistency(w)}
    print(json.dumps(res))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 365, sys.argv[2] if len(sys.argv) > 2 else None)
