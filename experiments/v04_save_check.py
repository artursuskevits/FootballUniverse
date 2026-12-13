"""A career saved by one version and opened by another: make the save with v0.3, open it with v0.4.

Usage: PYTHONPATH=<v0.3>/src python experiments/v04_save_check.py make <dir>
       PYTHONPATH=<v0.4>/src python experiments/v04_save_check.py open <dir>
"""
import json
import sys

import numpy as np

from footballuniverse import dealing as DL, director as D
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation


def facts(w) -> dict:
    cid = D.user_club_id(w)
    ct = w.tables["clubs"]
    r = ct.row(cid)
    pt = w.tables["persons"]
    return {"club": cid, "date": w.calendar.today, "squad": sorted(pt.col("id")[pt.col("club_id") == cid].tolist()) if "id" in pt.cols
            else sorted(pt.ids()[pt.col("club_id") == cid].tolist()),
            "balance": int(ct.cols["balance"][r]), "booked": int(ct.cols["booked"][r]),
            "talks": sorted(n["id"] for n in DL.negotiations(w, False))}


def make(root: str) -> None:
    from footballuniverse.db.modes import create_world
    w = create_world("synthetic", "tiny", seed=5)[0]
    ct = w.tables["clubs"]
    rows = np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("borrowed") == 0))[0]
    club = int(ct.ids()[rows[np.argsort(ct.cols["reputation"][rows])][-5]])
    D.create(w, "Old Save", 40, "ENG", "scout", club)
    sim = Simulation(w)
    for _ in range(40):
        sim.step_day()
    pt = w.tables["persons"]
    cand = np.nonzero((pt.col("role") == 0) & (pt.col("status") == 0) & (pt.col("club_id") > 0) & (pt.col("club_id") != club))[0]
    for i in cand[:400].tolist():
        try:
            DL.make_offer(w, int(pt.ids()[i]), {"type": "transfer", "fee": 3_000_000})
            break
        except D.DirectorError:
            continue
    save_world(w, root)
    with open(root + "/facts.json", "w") as f:
        json.dump(facts(w), f)
    print("saved", json.dumps(facts(w))[:200])


def open_(root: str) -> None:
    w, name = load_world(root)
    before = json.load(open(root + "/facts.json"))
    after = facts(w)
    print("schema", w.schema_version, "same:", {k: before[k] == after[k] for k in before})
    print("invariants after load:", len(check_invariants(w) or []))
    from footballuniverse import knowledge, owner_goals, scouting
    D.career(w)
    print("objectives:", len(owner_goals.objectives(w)) if hasattr(owner_goals, "objectives") else "-")
    sim = Simulation(w)
    for _ in range(120):
        sim.step_day()
    print("after 120 days invariants:", len(check_invariants(w) or []), "talks:", len(DL.negotiations(w, False)),
          "know rows:", w.tables["know"].n)
    save_world(w, root)
    again, _ = load_world(root)
    print("hash equal after save/load:", again.state_hash() == w.state_hash())
    for _ in range(20):
        sim.step_day()
    s2 = Simulation(again)
    for _ in range(20):
        s2.step_day()
    print("same after 20 more days from the reload:", again.state_hash() == w.state_hash())


if __name__ == "__main__":
    {"make": make, "open": open_}[sys.argv[1]](sys.argv[2])
