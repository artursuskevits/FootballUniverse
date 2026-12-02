"""Headless autonomous runner: ``fu-run --root worlds/w1 --new --seed 1 --years 5``. No UI, no user needed."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .bootstrap import seed_basic_world
from .invariants import check_invariants, health_metrics
from .persistence import load_world, save_world
from .sim import Simulation


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fu-run", description="Run a Football Universe world autonomously.")
    ap.add_argument("--root", required=True, help="world directory")
    ap.add_argument("--new", action="store_true", help="create a new world (fails if one exists)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--clubs", type=int, default=40)
    ap.add_argument("--days", type=int, default=0)
    ap.add_argument("--years", type=float, default=0.0)
    ap.add_argument("--save-every", type=int, default=365, help="days between saves (0 = only at the end)")
    ap.add_argument("--check-every", type=int, default=30, help="days between invariant checks")
    args = ap.parse_args(argv)

    root = Path(args.root)
    if args.new:
        if (root / "CURRENT").exists():
            print("world already exists; refusing to overwrite", file=sys.stderr)
            return 2
        world = seed_basic_world(args.seed, args.clubs)
        save_world(world, root)
    else:
        world, name = load_world(root)
        print(f"loaded snapshot {name} at day {world.calendar.date}")
    sim = Simulation(world)
    total = args.days or int(args.years * 365)
    t0 = time.perf_counter()
    bad = 0

    def tick(w):
        nonlocal bad
        if args.check_every and w.day_counter % args.check_every == 0:
            v = check_invariants(w)
            if v:
                bad += len(v)
                print(f"[{w.calendar.date}] INVARIANT VIOLATIONS: {v}", file=sys.stderr)
        if args.save_every and w.day_counter % args.save_every == 0:
            save_world(w, root)

    sim.run_days(total, on_day=tick)
    save_world(world, root)
    print(json.dumps({"date": world.calendar.date.isoformat(), "seconds": round(time.perf_counter() - t0, 2),
                      "violations": bad, "hash": world.state_hash(), "health": health_metrics(world)}, indent=2))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
