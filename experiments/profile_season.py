"""cProfile of one simulated season (365 days) of a world: where the simulation time goes.
Usage: .venv/Scripts/python.exe experiments/profile_season.py <mode> [scale]  -> experiments/results/profile_season_<mode>.json"""
import cProfile
import json
import pstats
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(mode="real", scale="small"):
    from footballuniverse.db.modes import create_world
    from footballuniverse.sim import Simulation
    w, cat, rep = create_world(mode, scale)
    sim = Simulation(w)
    pr = cProfile.Profile()
    t = time.perf_counter()
    pr.enable()
    sim.run_days(365)
    pr.disable()
    total = time.perf_counter() - t
    st = pstats.Stats(pr)
    rows = []
    for (f, ln, fn), (cc, nc, tt, ct, _) in st.stats.items():
        rows.append({"func": f"{Path(f).name}:{ln}:{fn}", "calls": nc, "self_s": round(tt, 2), "cum_s": round(ct, 2)})
    out = {"mode": mode, "scale": scale, "season_s": round(total, 1),
           "top_cumulative": sorted(rows, key=lambda r: -r["cum_s"])[:30], "top_self": sorted(rows, key=lambda r: -r["self_s"])[:20]}
    (ROOT / "experiments" / "results" / f"profile_season_{mode}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = main(*sys.argv[1:3])
    print("season_s", o["season_s"])
    for r in o["top_cumulative"][:22]:
        print(f'{r["cum_s"]:8.2f} {r["self_s"]:7.2f} {r["calls"]:9d} {r["func"]}')
    print("--- self")
    for r in o["top_self"][:12]:
        print(f'{r["self_s"]:8.2f} {r["calls"]:9d} {r["func"]}')
