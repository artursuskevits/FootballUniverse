"""Determinism of save/load on a world with dormant people: A runs N days straight, B runs N/2, saves, loads, runs N/2; hashes must match."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
src, n = Path(sys.argv[1]), int(sys.argv[2])
a, _ = load_world(src); Simulation(a).run_days(n)
b, _ = load_world(src); Simulation(b).run_days(n // 2)
with tempfile.TemporaryDirectory() as t:
    save_world(b, Path(t) / "w"); b, _ = load_world(Path(t) / "w")
Simulation(b).run_days(n - n // 2)
from footballuniverse import levels
print("dormant", levels.census(a)["dormant"], "hash equal:", a.state_hash() == b.state_hash())
