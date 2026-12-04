"""Coverage report for all 211 associations: what is REAL in the local dataset, what is synthetic, what is unknown.

Usage: python experiments/coverage_report.py [out_dir]   ->  docs/GLOBAL_COVERAGE.md + experiments/results/global_coverage.json
Built from a `real` mode world (real data + registry clubs only, no synthetic filling of countries) so every number is
"what the local dataset really contains". Missing data is reported as a GAP, never as absence of football.
Status vocabulary (regulations): VERIFIED / PARTIAL / UNKNOWN / SYNTHETIC.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path


from footballuniverse.db.modes import create_world

ROOT = Path(__file__).resolve().parents[1]


LAYER_SNIPPET = """
import json, numpy as np
from footballuniverse.db.modes import create_world
w, cat, rep = create_world("real", "small", 1)
cl, pt, ct = w.tables["clubs"], w.tables["persons"], w.tables["comps"]
pl = pt.col("role") == 0
real = pl & (pt.col("origin") != 0)
with_real = set(np.unique(pt.col("club_id")[real]).tolist())
print(json.dumps({"clubs": int(cl.n), "leagues": int((ct.col("kind") == 0).sum()), "players": int(pl.sum()), "real_players": int(real.sum()),
                  "clubs_with_real_players": len(with_real), "wikipedia_real_players": (rep.get("wikipedia_squads") or {}).get("real_players", 0) + (rep.get("wikidata") or {}).get("real_squad_players", 0),
                  "wikidata_divisions": (rep.get("wikidata") or {}).get("divisions", 0)}))
"""

LAYERS = [("open, redistributable (OpenFootball + Wikidata, CC0)", {"FU_LEGACY_DATA": "__none__", "FU_WIKIPEDIA": "__none__", "FU_TM_SNAPSHOT": "off"}),
          ("open, local cache (+ Wikipedia squads, CC BY-SA, not redistributed)", {"FU_LEGACY_DATA": "__none__", "FU_TM_SNAPSHOT": "off"}),
          ("extended local (+ private Transfermarkt legacy cache)", {"FU_TM_SNAPSHOT": "off"}),
          ("+ live Transfermarkt snapshot (owner-confirmed permission, not redistributed)", {})]


def layer_counts() -> list:
    """Coverage per data layer, each built in a clean process so no cache/env leaks between layers."""
    import os
    import subprocess
    out = []
    for name, env in LAYERS:
        e = dict(os.environ, PYTHONIOENCODING="utf-8")
        for k, v in env.items():
            e[k] = str(ROOT / "data" / v) if v == "__none__" else v
        r = subprocess.run([sys.executable, "-c", LAYER_SNIPPET], env=e, capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise RuntimeError(r.stderr[-2000:])
        out.append(dict(layer=name, **json.loads(r.stdout.strip().splitlines()[-1])))
    return out


def main() -> None:
    from footballuniverse.db import coverage
    t0 = time.time()
    w, cat, rep = create_world("real", "small", 1)
    created = round(time.time() - t0, 1)
    m = coverage.matrix(w)
    rows, s = m["rows"], m["summary"]
    out = ROOT / "experiments" / "results" / "global_coverage.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"mode": "real", "generated": time.strftime("%Y-%m-%d"), "world_creation_s": created, **m}, ensure_ascii=False, indent=1), encoding="utf-8")
    by: dict = {}
    for x in rows:
        b = by.setdefault(x["confed"], {"assocs": 0, "with_league": 0, "several_tiers": 0, "with_real_players": 0, "known": 0, "simulated": 0, "clubs": 0, "real_players": 0})
        b["assocs"] += 1; b["with_league"] += x["competitions_simulated"] > 0; b["several_tiers"] += x["pyramid_depth"] > 1
        b["with_real_players"] += x["players_real"] > 0; b["known"] += x["competitions_known"]; b["simulated"] += x["competitions_simulated"]
        b["clubs"] += x["clubs"]; b["real_players"] += x["players_real"]
    md = ["# Global coverage of the local real dataset (generated)", "",
          f"Generated {time.strftime('%Y-%m-%d')} by `experiments/coverage_report.py` from a `real`-mode world (same data as the Browser page *Data coverage*, `/api/coverage`). "
          "**Gaps are not absence of football; a confirmed absence of a national league is not a gap.** A top division alone is not full coverage. "
          "Regulation statuses: VERIFIED / PARTIAL / UNKNOWN / SYNTHETIC.", "",
          f"Associations {s['associations']}: " + ", ".join(f"{k} {v}" for k, v in s["by_status"].items()) + ".",
          f"Leagues known {s['competitions_known']}, simulated {s['competitions_simulated']}, regional groups {s['regional_groups']}; clubs {s['clubs']}; "
          f"players real {s['players_real']}, synthetic (labelled) {s['players_synthetic']}; world creation {created} s.", ""]
    layers = layer_counts()
    md += ["## By data layer", "", "Same world start (2026-07-01), same code; only the available data differs.", "",
           "| Layer | Clubs | Leagues | Players | Real players | Of which from Wikipedia squads | Clubs with real players |", "|---|---|---|---|---|---|---|"]
    md += [f"| {L['layer']} | {L['clubs']} | {L['leagues']} | {L['players']} | {L['real_players']} | {L['wikipedia_real_players']} | {L['clubs_with_real_players']} |" for L in layers]
    md += ["", "## By confederation", "", "| Confed | Associations | With a simulated league | Several tiers | With real players | Leagues known | Simulated | Clubs | Real players |",
           "|---|---|---|---|---|---|---|---|---|"]
    for k, b in sorted(by.items()):
        md.append(f"| {k} | {b['assocs']} | {b['with_league']} | {b['several_tiers']} | {b['with_real_players']} | {b['known']} | {b['simulated']} | {b['clubs']} | {b['real_players']} |")
    md += ["", "## By association", "", "| Code | Association | Confed | Status | Known | Simulated | Tiers | Groups | Clubs | Real players | Squads real | Regulation | Sources | Main gaps |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in sorted(rows, key=lambda r: (r["confed"], r["code"])):
        sc = "—" if x["squad_completeness"] is None else f"{round(100 * x['squad_completeness'])}%"
        md.append(f"| {x['code']} | {x['association']} | {x['confed']} | {x['status']} | {x['competitions_known']} | {x['competitions_simulated']} | {x['pyramid_depth'] or '—'} | "
                  f"{x['regional_groups'] or '—'} | {x['clubs']} | {x['players_real']} | {sc} | {x['regulation_status']} | {'; '.join(x['sources']) or '—'} | {'; '.join(x['gaps'][:3]) or '—'} |")
    (ROOT / "docs" / "GLOBAL_COVERAGE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(s, ensure_ascii=False))


if __name__ == "__main__":
    main()
