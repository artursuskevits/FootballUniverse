"""One integration cycle of the overnight run: pin a snapshot of the live Transfermarkt layer, build the real world from it,
check integrity and invariants, write the importer's priority targets, record metrics. Usage: overnight_cycle.py <label>"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(label: str) -> dict:
    from footballuniverse import invariants
    from footballuniverse.db import tm_world
    from footballuniverse.db.modes import create_world
    snap = tm_world.make_snapshot(label)
    t = time.perf_counter()
    w, cat, rep = create_world("real")
    out = {"label": label, "snapshot": snap, "build_s": round(time.perf_counter() - t, 1), "integrity": cat.integrity_check(),
           "invariants": invariants.check_invariants(w), "targets": tm_world.write_priority_targets(cat)}
    tl = w.meta["transfermarkt_live"]
    out["transfermarkt_live"] = {k: v for k, v in tl.items() if not isinstance(v, (list, dict)) or k in ("snapshot",)}
    out["nationality_names_unresolved"] = tl.get("nationality_names_unresolved")
    out["unplaced_reasons"] = {}
    for _, _, why in tl["unplaced"]:
        key = why.split(":")[0][:80]
        out["unplaced_reasons"][key] = out["unplaced_reasons"].get(key, 0) + 1
    f = ROOT / "experiments" / "results" / f"overnight_cycle_{label}.json"
    f.write_text(json.dumps({**out, "unplaced": tl["unplaced"], "equivalent_divisions": tl["equivalent_divisions"],
                             "per_association": tl["per_association"], "name_matches": tl["clubs_matched_by_name_association"],
                             "same_name_birth": tl["players_same_name_and_birth_skipped"]}, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else time.strftime("%H%M"))
