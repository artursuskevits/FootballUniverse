import sys, json, numpy as np
from kernel_numpy import Sim
from worldgen import make_world
n=int(sys.argv[1]); seasons=int(sys.argv[2])
w=make_world(n); sim=Sim(w)
rows=[]
for s in range(seasons):
    for _ in range(len(w["sched_h"])): sim.step_week()
    res=np.concatenate(sim.season_results)
    hg,ag=res[:,2],res[:,3]
    rep=sim.S["club_rep"]; pts=sim.pts.copy()
    corr=float(np.corrcoef(rep,pts)[0,1])
    top=sim.S["club_league"]
    sim.rollover()
    S=sim.S
    rows.append(dict(season=s,goals_per_match=float((hg+ag).mean()),home_win=float((hg>ag).mean()),draw=float((hg==ag).mean()),
        corr_rep_pts=corr,players=len(S["pid"]),mean_age=float(S["age"].mean()),mean_ca=float(S["ca"].mean()),
        ca_u21=float(S["ca"][S["age"]<=21].mean()),ca_25_29=float(S["ca"][(S["age"]>=25)&(S["age"]<=29)].mean()),
        retired=sim.n_retired,transfers=sim.n_transfers,fin_median=float(np.median(S["club_fin"]))))
for r in rows[::max(1,seasons//8)]+[rows[-1]]: print(json.dumps({k:(round(v,3) if isinstance(v,float) else v) for k,v in r.items()}))
