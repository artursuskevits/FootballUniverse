"""Profile the LEGACY engine for one season on data/generated (read-only; writes only to results/)."""
import cProfile, pstats, sys, time, json, io, os
sys.path.insert(0, os.path.abspath("."))
from football_sim import SimulationEngine, load_world
import psutil
p = psutil.Process()
t = time.perf_counter(); world = load_world("data/generated", start_year=2026); t_load = time.perf_counter() - t
t = time.perf_counter(); eng = SimulationEngine(world, random_seed=42); t_init = time.perf_counter() - t
rss_init = p.memory_info().rss / 2**20
pr = cProfile.Profile(); t = time.perf_counter()
pr.enable(); eng.simulate_season(); pr.disable()
t_season = time.perf_counter() - t
out = {"players_loaded": len(world.players), "clubs": len(world.clubs), "t_load_s": t_load, "t_engine_init_s": t_init,
       "rss_after_init_mb": rss_init, "t_season_profiled_s": t_season, "rss_after_season_mb": p.memory_info().rss / 2**20}
for sort in ("tottime", "cumulative"):
    s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats(sort).print_stats(18); out["top_" + sort] = s.getvalue()
open("experiments/phase05/results/legacy_profile.json", "w").write(json.dumps(out, indent=1))
print("done", t_season)
