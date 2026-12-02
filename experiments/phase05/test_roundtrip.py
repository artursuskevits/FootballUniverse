"""Exact save/restore test + save/load cost at scale.  python test_roundtrip.py [N ...]"""
import json, os, sys, time, tempfile, numpy as np
from kernel_numpy import Sim
from worldgen import make_world
def run_weeks(sim, k):
    for _ in range(k):
        if sim.week >= len(sim.S["sched_h"]): sim.rollover()
        sim.step_week()
def total_weeks(sim): return len(sim.S["sched_h"])
def exact_test(n, extra_weeks_before_save, extra_after):
    w = make_world(n)
    A = Sim(make_world(n), seed=7)
    nw = total_weeks(A)
    pre = nw + extra_weeks_before_save    # crosses a season rollover before the save point
    # continuous
    for _ in range(pre):
        if A.week >= nw: A.rollover()
        A.step_week()
    h_before = A.hash()
    path = os.path.join(tempfile.gettempdir(), f"p05_save_{n}.npz")
    t = time.perf_counter(); A.save(path); t_save = time.perf_counter() - t
    for _ in range(extra_after):
        if A.week >= nw: A.rollover()
        A.step_week()
    h_cont = A.hash()
    B = Sim(make_world(n), seed=12345)          # different seed: everything must come from the save
    t = time.perf_counter(); B.load(path); t_load = time.perf_counter() - t
    h_loaded = B.hash()
    for _ in range(extra_after):
        if B.week >= nw: B.rollover()
        B.step_week()
    h_resumed = B.hash()
    size = os.path.getsize(path); os.remove(path)
    return dict(n=n, state_equal_after_load=(h_loaded == h_before), continuation_equal=(h_resumed == h_cont),
                hash_before=h_before[:16], hash_after_load=h_loaded[:16], hash_cont=h_cont[:16], hash_resumed=h_resumed[:16],
                t_save_s=round(t_save, 3), t_load_s=round(t_load, 3), save_mb=round(size / 2**20, 1))
if __name__ == "__main__":
    out = {"exact": [], "cost": []}
    out["exact"].append(exact_test(30000, 12, 20))   # save mid-season 2, continue 20 weeks (crosses nothing) 
    out["exact"].append(exact_test(30000, 3, 30))    # continue across another rollover
    out["exact"].append(exact_test(100000, 20, 30))
    for n in map(int, sys.argv[1:] or [30000, 100000, 300000, 500000, 1000000]):
        sim = Sim(make_world(n), seed=7)
        for _ in range(10): sim.step_week()
        p = os.path.join(tempfile.gettempdir(), f"p05_cost_{n}.npz"); pc = p + ".c.npz"
        t = time.perf_counter(); sim.save(p); ts = time.perf_counter() - t
        arr = sim.arrays(); meta = sim.save.__func__
        t = time.perf_counter(); np.savez_compressed(pc, **arr); tsc = time.perf_counter() - t
        t = time.perf_counter(); sim.load(p); tl = time.perf_counter() - t
        out["cost"].append(dict(n=n, save_s=round(ts, 2), load_s=round(tl, 2), save_mb=round(os.path.getsize(p) / 2**20, 1),
                                 savez_compressed_s=round(tsc, 2), compressed_mb=round(os.path.getsize(pc) / 2**20, 1)))
        os.remove(p); os.remove(pc)
    json.dump(out, open("results/roundtrip.json", "w"), indent=1); print(json.dumps(out, indent=1))
