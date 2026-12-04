"""Closing audit of the expanded real world (one build, pinned Transfermarkt snapshot).

Writes experiments/results/data_audit_<label>.json with AGGREGATES only (no person names: the live layer may not be redistributed):
* integrity duplicates (provider ids only), the real-player accounting (total vs. sum over associations' clubs),
* pyramid depth per association (tiers, divisions per tier), distributions of real players (age, position, nationality,
  squad size, players per tier) and the anomalies found in them.
Usage: .venv/Scripts/python.exe experiments/data_audit.py <label>
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main(label: str) -> dict:
    from footballuniverse.db import coverage
    from footballuniverse.db.modes import create_world
    from footballuniverse.state import POSITIONS
    t0 = time.perf_counter()
    w, cat, rep = create_world("real")
    out = {"label": label, "build_s": round(time.perf_counter() - t0, 1)}
    at, cl, pt, ct = (w.tables[k] for k in ("assocs", "clubs", "persons", "comps"))
    today = int(w.calendar.today)

    # 1. integrity duplicates: provider ids and provenance notes, never names
    dups = []
    for name, bd, nat, role in cat.conn.execute("SELECT name, birth_day, nation_assoc_id, role FROM persons GROUP BY name, birth_day, nation_assoc_id, role HAVING COUNT(*) > 1"):
        ids = [i for (i,) in cat.conn.execute("SELECT id FROM persons WHERE name=? AND birth_day=? AND nation_assoc_id IS ? AND role=?", (name, bd, nat, role))]
        recs = []
        for i in ids:
            refs = cat.conn.execute("SELECT provider, external_id FROM external_refs WHERE internal_id=? AND entity_type='person'", (i,)).fetchall()
            note = cat.conn.execute("SELECT raw_ref FROM provenance WHERE entity_id=? LIMIT 1", (i,)).fetchone()
            recs.append({"refs": refs, "birth_unknown": bool(note and "birth UNKNOWN" in (note[0] or "")),
                         "birth_estimated": bool(note and "ESTIMATED from age" in (note[0] or ""))})
        dups.append(recs)
    out["integrity"] = cat.integrity_check()
    out["duplicate_groups"] = dups

    # 2. real-player accounting
    alive = cl.col("alive") == 1
    players = pt.col("role") == 0
    real = players & (pt.col("origin") != 0)
    cid = pt.col("club_id")
    alive_ids = set(cl.ids()[alive].tolist())
    all_club_ids = set(cl.ids().tolist())
    club_assoc = dict(zip(cl.ids().tolist(), cl.col("assoc_id").tolist()))
    acc = Counter()
    for c in cid[real].tolist():
        c = int(c)
        if c == 0:
            acc["without a club (free agent / national pool only)"] += 1
        elif c not in all_club_ids:
            acc["club id unknown to the world"] += 1
        elif c not in alive_ids:
            acc["club not alive (dissolved / inactive)"] += 1
        else:
            acc["in an alive club"] += 1
    out["real_players_total"] = int(real.sum())
    out["real_players_accounting"] = dict(acc)
    st = Counter(pt.col("status")[real].tolist())
    out["real_players_by_status"] = {str(k): v for k, v in st.items()}

    # 3. pyramid depth per association
    mx = coverage.matrix(w)
    pyr = {}
    for r in mx["rows"]:
        per_tier = Counter(x["tier"] for x in r["leagues"])
        pyr[r["code"]] = {"association": r["association"], "confed": r["confed"], "status": r["status"], "depth": r["pyramid_depth"],
                          "lowest_tier": r["lowest_tier"], "divisions_per_tier": {str(t): n for t, n in sorted(per_tier.items())},
                          "clubs": r["clubs"], "players_real": r["players_real"], "players_synthetic": r["players_synthetic"],
                          "known_not_simulated": len(r["known_not_simulated"])}
    out["pyramids"] = pyr
    out["depth_histogram"] = dict(sorted(Counter(v["depth"] for v in pyr.values()).items()))

    # 4. distributions of real players in alive clubs
    m = real & np.isin(cid, list(alive_ids))
    age = (today - pt.col("birth_day")[m]) / 365.25
    out["age"] = {"n": int(m.sum()), "min": round(float(age.min()), 1), "p01": round(float(np.percentile(age, 1)), 1), "median": round(float(np.median(age)), 1),
                  "p99": round(float(np.percentile(age, 99)), 1), "max": round(float(age.max()), 1),
                  "histogram": {f"{a}-{a + 4}": int(((age >= a) & (age < a + 5)).sum()) for a in range(10, 55, 5)},
                  "under_15": int((age < 15).sum()), "over_45": int((age > 45).sum())}
    origin = Counter(pt.col("origin")[m].tolist())
    out["birth_date_quality"] = {"dateOfBirth (real)": origin.get(1, 0), "estimated from age or unknown (origin 2)": origin.get(2, 0)}
    out["positions"] = {POSITIONS[k] or "n/a": v for k, v in sorted(Counter(pt.col("position")[m].tolist()).items())}
    nat = Counter(pt.col("nation_assoc")[m].tolist())
    code = dict(zip(at.ids().tolist(), at.str_cols["code"]))
    out["nationality"] = {"unknown": nat.get(0, 0), "distinct": len([k for k in nat if k]),
                          "top20": [(code.get(int(k), str(k)), v) for k, v in nat.most_common(21) if k][:20]}
    # foreigners per association's clubs (a high share may be real - Gulf leagues - or a nationality mapping error)
    pa = np.array([club_assoc.get(int(c), 0) for c in cid[m].tolist()])
    pn = pt.col("nation_assoc")[m]
    share = {}
    for a in set(pa.tolist()):
        sel = pa == a
        if sel.sum() >= 100:
            share[code.get(int(a), str(a))] = round(float((pn[sel] != a).mean()), 3)
    out["foreign_share_top"] = sorted(share.items(), key=lambda x: -x[1])[:15]
    out["foreign_share_bottom"] = sorted(share.items(), key=lambda x: x[1])[:10]
    # squads
    per_club = Counter(cid[players & np.isin(cid, list(alive_ids))].tolist())
    sizes = np.array([per_club.get(c, 0) for c in alive_ids])
    out["squad_size"] = {"clubs": len(alive_ids), "min": int(sizes.min()), "median": float(np.median(sizes)), "max": int(sizes.max()),
                         "under_16": int((sizes < 16).sum()), "over_45": int((sizes > 45).sum()), "empty": int((sizes == 0).sum())}
    gk = Counter(cid[players & (pt.col("position") == 0)].tolist())
    out["clubs_without_goalkeeper"] = int(sum(1 for c in alive_ids if per_club.get(c, 0) and not gk.get(c)))
    # players per tier
    comp_tier = dict(zip(ct.ids().tolist(), ct.col("tier").tolist()))
    club_tier = {int(c): int(comp_tier.get(int(k), 0)) for c, k in zip(cl.ids().tolist(), cl.col("comp_id").tolist())}
    tiers = Counter(club_tier.get(int(c), 0) for c in cid[m].tolist())
    out["real_players_per_tier"] = {("no division" if k == 0 else f"tier {k}"): v for k, v in sorted(tiers.items())}
    out["anomalies"] = [x for x in (
        f"{out['age']['under_15']} real players younger than 15" if out["age"]["under_15"] else None,
        f"{out['age']['over_45']} real players older than 45" if out["age"]["over_45"] else None,
        f"{out['nationality']['unknown']} real players without a nationality" if out["nationality"]["unknown"] else None,
        f"{out['squad_size']['under_16']} alive clubs with fewer than 16 players" if out["squad_size"]["under_16"] else None,
        f"{out['squad_size']['over_45']} alive clubs with more than 45 players" if out["squad_size"]["over_45"] else None,
        f"{out['clubs_without_goalkeeper']} clubs with players but no goalkeeper" if out["clubs_without_goalkeeper"] else None,
    ) if x]
    f = ROOT / "experiments" / "results" / f"data_audit_{label}.json"
    f.write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return out


def _has_note(cat) -> bool:
    return "note" in {r[1] for r in cat.conn.execute("PRAGMA table_info(provenance)")}


if __name__ == "__main__":
    o = main(sys.argv[1] if len(sys.argv) > 1 else "final")
    print(json.dumps({k: o[k] for k in ("build_s", "integrity", "real_players_total", "real_players_accounting", "depth_histogram", "age",
                                        "birth_date_quality", "positions", "squad_size", "clubs_without_goalkeeper", "real_players_per_tier", "anomalies")}, default=str))
