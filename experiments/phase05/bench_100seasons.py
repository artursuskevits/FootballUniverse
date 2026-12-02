"""100 consecutive seasons with the NumPy kernel, writing the columnar season archive (real rows, real disk)."""
import json, os, sys, time, shutil, numpy as np
from common import rss_mb, peak_mb
from kernel_numpy import Sim
from worldgen import make_world
n=int(sys.argv[1]); seasons=int(sys.argv[2]); arch=sys.argv[3]
if os.path.exists(arch): shutil.rmtree(arch)
w=make_world(n); sim=Sim(w, archive_dir=arch)
rows=[]; t0=time.perf_counter()
for s in range(seasons):
    ts=time.perf_counter()
    for _ in range(len(w["sched_h"])): sim.step_week()
    sim.rollover()
    dt=time.perf_counter()-ts
    if s%10==0 or s==seasons-1:
        S=sim.S
        rows.append(dict(season=s,t_season_s=dt,players=int(len(S["pid"])),mean_ca=float(S["ca"].mean()),mean_age=float(S["age"].mean()),
            fin_median=float(np.median(S["club_fin"])),next_pid=int(S["next_pid"]),rss_mb=rss_mb(),peak_mb=peak_mb()))
size=sum(os.path.getsize(os.path.join(arch,f)) for f in os.listdir(arch))
out=dict(players=n,seasons=seasons,total_s=time.perf_counter()-t0,archive_bytes=size,archive_files=len(os.listdir(arch)),
         total_people_records=int(sim.S["next_pid"]),checkpoints=rows,hash=sim.hash()[:16])
os.makedirs("results",exist_ok=True); json.dump(out,open(f"results/seasons100_{n}.json","w"),indent=1); print(json.dumps({k:v for k,v in out.items() if k!="checkpoints"}))
