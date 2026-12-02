"""History storage + queries over a real 100-season archive written by bench_100seasons.py.
Compares: columnar npz archive (numpy), SQLite with indexes. usage: python bench_history.py N archive_dir"""
import glob, json, os, sqlite3, sys, time, numpy as np
from common import rss_mb, peak_mb
n=int(sys.argv[1]); arch=sys.argv[2]
files=sorted(glob.glob(os.path.join(arch,"season_*.npz")), key=lambda p:int(os.path.basename(p)[7:-4]))
out={"players_per_season":n,"seasons":len(files),"archive_bytes":sum(os.path.getsize(f) for f in files)}
r0=rss_mb(); t=time.perf_counter()
cols={k:[] for k in ("pid","club","age","apps","minutes","goals","ca")}; season=[]; nres=0; res_rows=0
for i,f in enumerate(files):
    z=np.load(f)
    for k in cols: cols[k].append(z[k])
    season.append(np.full(len(z["pid"]),i,np.uint8)); res_rows+=len(z["results"])
T={k:np.concatenate(v) for k,v in cols.items()}; T["season"]=np.concatenate(season)
rows=len(T["pid"]); out.update(rows=rows,t_load_all_s=round(time.perf_counter()-t,2),mem_table_mb=round(rss_mb()-r0,0),match_rows=res_rows,
    bytes_per_row_disk=round(out["archive_bytes"]/rows,1))
# comparisons
rng=np.random.default_rng(3); maxpid=int(T["pid"].max()); pids=rng.choice(T["pid"],200)
q={}
def timeit(fn,args,maxn=50):
    ts=[]
    for a in args[:maxn]:
        t=time.perf_counter(); fn(*a); ts.append(time.perf_counter()-t)
    a=np.array(ts)*1000; return {"p50_ms":round(float(np.percentile(a,50)),3),"p95_ms":round(float(np.percentile(a,95)),3),"runs":len(a)}
# numpy scan
def career_scan(p): m=T["pid"]==p; return np.nonzero(m)[0]
t=time.perf_counter(); order=np.argsort(T["pid"],kind="stable"); ps=T["pid"][order]; idx_build=time.perf_counter()-t
def career_idx(p):
    a=np.searchsorted(ps,p,"left"); b=np.searchsorted(ps,p,"right"); return order[a:b]
def alltime_scorers(): c=np.bincount(T["pid"],weights=T["goals"],minlength=maxpid+1); return np.argsort(-c)[:20]
def season_scorers(s): m=T["season"]==s; i=np.nonzero(m)[0]; return i[np.argsort(-T["goals"][i].astype(np.int32))[:20]]
def club_history(c): m=T["club"]==c; return np.unique(T["season"][m])
nc=int(T["club"].max())+1
q["numpy_scan"]={"career_of_player":timeit(career_scan,[(int(p),) for p in pids],10),
                 "club_history":timeit(club_history,[(int(c),) for c in rng.integers(0,nc,20)],10),
                 "alltime_top_scorers":timeit(alltime_scorers,[()]*3,3),"season_top_scorers":timeit(season_scorers,[(int(s),) for s in rng.integers(0,len(files),20)],20)}
q["numpy_indexed"]={"_index_build_s":round(idx_build,2),"career_of_player":timeit(career_idx,[(int(p),) for p in pids])}
# sqlite
dbp=os.path.join(os.environ.get("TEMP","."),f"p05_h_{n}.db")
if os.path.exists(dbp): os.remove(dbp)
con=sqlite3.connect(dbp); con.execute("PRAGMA journal_mode=OFF"); con.execute("PRAGMA synchronous=OFF"); con.execute("PRAGMA cache_size=-400000")
con.execute("CREATE TABLE ps(season INT,pid INT,club INT,age INT,apps INT,minutes INT,goals INT,ca INT)")
t=time.perf_counter(); B=2_000_000
for i in range(0,rows,B):
    sl=slice(i,i+B); con.executemany("INSERT INTO ps VALUES(?,?,?,?,?,?,?,?)",zip(T["season"][sl].tolist(),T["pid"][sl].tolist(),T["club"][sl].tolist(),T["age"][sl].tolist(),T["apps"][sl].tolist(),T["minutes"][sl].tolist(),T["goals"][sl].tolist(),T["ca"][sl].astype(np.float32).round().astype(np.int16).tolist()))
con.commit(); t_ins=time.perf_counter()-t; t=time.perf_counter()
con.execute("CREATE INDEX i_pid ON ps(pid,season)"); con.execute("CREATE INDEX i_club ON ps(club,season)"); con.execute("CREATE INDEX i_season ON ps(season,goals)"); con.commit()
t_idx=time.perf_counter()-t
q["sqlite"]={"_build":{"insert_s":round(t_ins,1),"index_s":round(t_idx,1),"db_mb":round(os.path.getsize(dbp)/2**20,0),"bytes_per_row":round(os.path.getsize(dbp)/rows,1)}}
q["sqlite"]["career_of_player"]=timeit(lambda p: con.execute("SELECT season,club,apps,minutes,goals FROM ps WHERE pid=? ORDER BY season",(p,)).fetchall(),[(int(p),) for p in pids])
q["sqlite"]["club_history"]=timeit(lambda c: con.execute("SELECT DISTINCT season FROM ps WHERE club=?",(c,)).fetchall(),[(int(c),) for c in rng.integers(0,nc,20)],20)
q["sqlite"]["season_top_scorers"]=timeit(lambda s: con.execute("SELECT pid,goals FROM ps WHERE season=? ORDER BY goals DESC LIMIT 20",(s,)).fetchall(),[(int(s),) for s in rng.integers(0,len(files),20)],20)
q["sqlite"]["alltime_top_scorers"]=timeit(lambda: con.execute("SELECT pid,SUM(goals) g FROM ps GROUP BY pid ORDER BY g DESC LIMIT 20").fetchall(),[()]*2,2)
con.close(); os.remove(dbp)
out["queries"]=q; out["rss_mb"]=rss_mb(); out["peak_mb"]=peak_mb()
json.dump(out,open(f"results/history_{n}.json","w"),indent=1); print(json.dumps(out)[:1500])
