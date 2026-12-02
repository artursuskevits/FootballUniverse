"""Write a generated world as raw binary files for the C# kernel (identical input world)."""
import json, os, sys, numpy as np
from worldgen import make_world
n=int(sys.argv[1]); out=sys.argv[2]
w=make_world(n); os.makedirs(out,exist_ok=True)
def put(name,a): np.ascontiguousarray(a).tofile(os.path.join(out,name))
for k in ("att","age","posg","pa","ca","club","contract_end","wage","prone","club_rep","club_fin","club_target","club_league"): put(k+".bin",w[k])
H=w["sched_h"];A=w["sched_a"]
put("sched_off.bin",np.cumsum([0]+[len(h) for h in H]).astype(np.int32)); put("sched_h.bin",np.concatenate(H).astype(np.int32)); put("sched_a.bin",np.concatenate(A).astype(np.int32))
json.dump({"players":n,"clubs":w["n_clubs"],"weeks":len(H),"year":w["year"]},open(os.path.join(out,"meta.json"),"w"))
print("ok",n)
