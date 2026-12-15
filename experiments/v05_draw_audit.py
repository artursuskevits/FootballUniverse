"""What lies behind IntlDrawConstraintRelaxed and IntlPotAdjusted: every such event of a multi-season run, with its payload and
the make-up of the field it concerns.

    FU_TM_SNAPSHOT=<pinned latest.json> FU_LEGACY_DATA=<legacy data> PYTHONPATH=<checkout>/src \\
        python experiments/v05_draw_audit.py OUT.json [--mode real] [--seasons 3] [--scale small]

For each event: edition, round, reason, the competition's name, number of entrants, entrants per association (largest five),
how many of them are 'vacant' or carry no real association, and the pots/groups used. Works on v0.4 and v0.5 code (same event
names), so the counts can be compared on the same snapshot."""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation

TYPES = ("IntlDrawConstraintRelaxed", "IntlPotAdjusted", "IntlLeaguePhaseFieldCut", "IntlLeaguePhaseFormatReduced", "IntlDrawFailed")


def _field(w, key: str, rid: str) -> dict:
    ed = w.meta.get("intl", {}).get("editions", {}).get(key)
    if not ed:
        return {}
    rnd = ed.get("rounds", {}).get(rid, {})
    ent = [c for c in rnd.get("entrants", []) if c]
    ct = w.tables["clubs"]
    by = collections.Counter(int(ct.cols["assoc_id"][ct.row(int(c))]) for c in ent if ct.has(int(c)))
    at = w.tables["assocs"]
    code = lambda a: at.str_cols["code"][at.row(a)] if at.has(a) else str(a)         # noqa: E731
    return {"entrants": len(ent), "largest_associations": [(code(a), n) for a, n in by.most_common(5)],
            "associations": len(by), "round_keys": sorted(k for k in rnd.keys() if k != "entrants")[:8]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--mode", default="real")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--seasons", type=int, default=3)
    a = ap.parse_args()
    w = create_world(a.mode, a.scale, seed=1)[0] if a.mode == "synthetic" else create_world(a.mode)[0]
    sim = Simulation(w)
    out, last = [], w.events.last_seq
    counts = collections.Counter()
    for y in range(1, a.seasons + 1):
        for _ in range(365):
            sim.step_day()
            for ev in w.events.since(last):
                if ev.type in TYPES:
                    p = dict(ev.payload)
                    counts[(y, ev.type)] += 1
                    out.append({"season_run": y, "date": str(w.calendar.date), "type": ev.type, **p,
                                "field": _field(w, str(p.get("edition", "")), str(p.get("round", "")))})
            last = w.events.last_seq
        print(f"season {y}: " + ", ".join(f"{t} {counts[(y, t)]}" for t in TYPES if counts[(y, t)]), flush=True)
    Path(a.out).write_text(json.dumps({"events": out, "counts": {f"{y}:{t}": n for (y, t), n in counts.items()}}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
