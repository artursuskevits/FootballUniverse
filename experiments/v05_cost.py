"""Cost of every daily system per call and per season on a saved world: python v05_cost.py WORLD_DIR [--days N]
Times each system of systems.SYSTEMS (and the monthly/yearly spikes) so a level-of-detail change is argued from numbers."""
from __future__ import annotations
import argparse, collections, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from footballuniverse.persistence import load_world
from footballuniverse.sim import Simulation
from footballuniverse import systems

ap = argparse.ArgumentParser(); ap.add_argument("world"); ap.add_argument("--days", type=int, default=120); ap.add_argument("--out")
a = ap.parse_args()
w, _ = load_world(Path(a.world))
tot = collections.Counter(); calls = collections.Counter(); worst = collections.defaultdict(float)
def wrap(f):
    def g(world):
        t = time.perf_counter(); f(world); d = time.perf_counter() - t
        tot[f.__name__] += d; calls[f.__name__] += 1; worst[f.__name__] = max(worst[f.__name__], d)
    g.__name__ = f.__name__; return g
sim = Simulation(w, tuple(wrap(s) for s in systems.SYSTEMS))
pt = w.tables["persons"]
t0 = time.perf_counter(); sim.run_days(a.days); wall = time.perf_counter() - t0
out = {"persons": int(pt.n), "days": a.days, "wall_s": round(wall, 1),
       "systems": {k: {"total_s": round(v, 2), "per_day_ms": round(1000 * v / calls[k], 1), "worst_s": round(worst[k], 2)} for k, v in tot.most_common()}}
print(json.dumps(out, indent=1))
if a.out: Path(a.out).write_text(json.dumps(out, indent=1))
