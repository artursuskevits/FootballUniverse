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

import numpy as np

from footballuniverse import regulations
from footballuniverse.db import realdata
from footballuniverse.db.modes import create_world

ROOT = Path(__file__).resolve().parents[1]


def reg_status(entry: dict) -> str:
    st = (entry.get("status") or "").lower()
    if not entry:
        return "UNKNOWN"
    if st.startswith("verified"):
        return "VERIFIED"
    if st.startswith("partly") or st.startswith("partial"):
        return "PARTIAL"
    return "UNKNOWN"      # "unverified (general knowledge)" is a lead, not a verified rule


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

LAYERS = [("open, redistributable (OpenFootball + Wikidata, CC0)", {"FU_LEGACY_DATA": "__none__", "FU_WIKIPEDIA": "__none__"}),
          ("open, local cache (+ Wikipedia squads, CC BY-SA, not redistributed)", {"FU_LEGACY_DATA": "__none__"}),
          ("extended local (+ private Transfermarkt legacy cache)", {})]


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
    t0 = time.time()
    w, cat, rep = create_world("real", "small", 1)
    created = round(time.time() - t0, 1)
    at, cl, pt, ct, cf = (w.tables[k] for k in ("assocs", "clubs", "persons", "comps", "confeds"))
    reg = regulations.load()
    lg = rep["legacy"]
    conf = dict(zip(cf.ids().tolist(), cf.str_cols["code"]))
    pl = (pt.col("role") == 0)
    rows = []
    for r in range(at.n):
        aid = int(at.id[r])
        code = at.str_cols["code"][r]
        crow = np.nonzero(cl.col("assoc_id") == aid)[0]
        real_clubs = int((cl.col("origin")[crow] == 1).sum() - sum(1 for c in rep["club_registry_coverage"] if c["assoc"] == code and c["status"] != "present_in_data"))
        reg_clubs = int(sum(1 for c in rep["club_registry_coverage"] if c["assoc"] == code and c["status"] != "present_in_data"))
        cids = cl.ids()[crow]
        cat_counts = {"real club, real squad": 0, "real club, synthetic squad": 0, "real club, partly real squad": 0}
        for cid in cids:
            ps = pt.col("club_id") == cid
            ps = ps & (pt.col("role") == 0)
            tot = int(ps.sum()); rl = int((ps & (pt.col("origin") != 0)).sum())
            key = "real club, synthetic squad" if tot and rl == 0 else ("real club, real squad" if tot and rl == tot else "real club, partly real squad")
            cat_counts[key] += 1
        sq = pl & np.isin(pt.col("club_id"), cids)
        real_pl = int((sq & (pt.col("origin") != 0)).sum())
        syn_pl = int((sq & (pt.col("origin") == 0)).sum())
        comps = [(ct.str_cols["name"][i], int(ct.cols["tier"][i])) for i in np.nonzero((ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("origin") == 1))[0]]
        e = regulations.entry(reg, code)
        gaps = []
        if not comps:
            gaps.append("no real league in the dataset")
        if comps and len(comps) == 1:
            gaps.append("only one division available (lower tiers missing)")
        if real_pl == 0:
            gaps.append("no real players")
        gaps += ["no season statistics in the dataset", "no national cup/format data", "regulation not audited" if not e else "regulation partly audited"]
        rows.append({"code": code, "association": at.str_cols["name"][r], "confed": conf[int(at.cols["confed_id"][r])],
                     "real_leagues": [{"name": n, "tier": t} for n, t in sorted(comps, key=lambda x: x[1])], "real_clubs": real_clubs,
                     "registry_clubs": reg_clubs, "club_categories": cat_counts, "real_players": real_pl, "synthetic_players_in_real_clubs": syn_pl,
                     "squads": "real (partly incomplete)" if real_pl else ("synthetic (labelled)" if syn_pl else "none"), "statistics": "none",
                     "regulation_status": reg_status(e), "sources": [(s.get("url") or s.get("name") or s.get("title") or "source (no url recorded)") if isinstance(s, dict) else s for s in e.get("sources", [])] or ["Transfermarkt snapshot via legacy project (cache dated 2026-05-07..11)"] if (real_pl or comps) else [],
                     "data_date": "2026-05 (raw cache updatedAt)" if real_pl else None, "gaps": gaps,
                     "synthetic_supplement": "none in real mode; hybrid/synthetic modes fill the association with labelled synthetic clubs" if not (real_pl or reg_clubs) else "top-ups of incomplete squads and registry-club squads are labelled synthetic"})
    out = ROOT / "experiments" / "results" / "global_coverage.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"mode": "real", "legacy_report": {k: v for k, v in lg.items() if k != "raw_only_left_out_by_tm_club"}, "associations": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    by: dict = {}
    for x in rows:
        b = by.setdefault(x["confed"], {"assocs": 0, "with_real_players": 0, "real_clubs": 0, "real_players": 0, "registry_clubs": 0, "partly_audited": 0})
        b["assocs"] += 1; b["with_real_players"] += x["real_players"] > 0; b["real_clubs"] += x["real_clubs"]
        b["real_players"] += x["real_players"]; b["registry_clubs"] += x["registry_clubs"]; b["partly_audited"] += x["regulation_status"] != "UNKNOWN"
    md = ["# Global coverage of the local real dataset (generated)", "",
          "Generated by `experiments/coverage_report.py` from a `real`-mode world. **Gaps are not absence of football.** Statuses: VERIFIED / PARTIAL / UNKNOWN / SYNTHETIC.",
          f"Real players: {sum(x['real_players'] for x in rows)}; real clubs: {sum(x['real_clubs'] for x in rows)}; registry clubs (names from regulations, synthetic squads): {sum(x['registry_clubs'] for x in rows)}; "
          f"associations with real players: {sum(1 for x in rows if x['real_players'])}/{len(rows)}; with a real league: {sum(1 for x in rows if x['real_leagues'])}.", "",
          f"Clubs by category: " + ", ".join(f"{k}: {sum(x['club_categories'][k] for x in rows)}" for k in ("real club, real squad", "real club, partly real squad", "real club, synthetic squad")) + ".",
          f"Providers: OpenFootball {rep.get('openfootball', {}).get('divisions', 0)} divisions / {rep.get('openfootball', {}).get('clubs', 0)} clubs; Wikidata {rep.get('wikidata', {}).get('divisions', 0)} divisions / {rep.get('wikidata', {}).get('clubs', 0)} clubs (both CC0, cached offline). World creation (cached): {created} s; real-mode world: {cl.n} clubs, {int((pt.col('role') == 0).sum())} players, {int((ct.col('kind') == 0).sum())} leagues.", ""]
    layers = layer_counts()
    md += ["## By data layer", "", "Same world start (2026-07-01), same code; only the available data differs. Squads of clubs without real players are labelled synthetic.", "",
           "| Layer | Clubs | Leagues | Players | Real players | Of which from Wikipedia squads | Clubs with real players |", "|---|---|---|---|---|---|---|"]
    md += [f"| {L['layer']} | {L['clubs']} | {L['leagues']} | {L['players']} | {L['real_players']} | {L['wikipedia_real_players']} | {L['clubs_with_real_players']} |" for L in layers]
    md += [""]
    md += ["Wikipedia squads enter by two paths (clubs imported from Wikidata, and synthetic squads of OpenFootball clubs upgraded when the club links to a Wikidata item); the column counts both. Clubs and leagues are identical across layers: the private cache adds players, not structure, in this build.", "",
           "## By confederation", "", "| Confed | Associations | With real players | Real clubs | Real players | Registry clubs | Regulation PARTIAL/VERIFIED |", "|---|---|---|---|---|---|---|"]
    for k, b in sorted(by.items()):
        md.append(f"| {k} | {b['assocs']} | {b['with_real_players']} | {b['real_clubs']} | {b['real_players']} | {b['registry_clubs']} | {b['partly_audited']} |")
    md += ["", "## By association", "", "| Code | Association | Confed | Real leagues | Real clubs | Real players | Regulation | Main gaps |", "|---|---|---|---|---|---|---|---|"]
    for x in rows:
        md.append(f"| {x['code']} | {x['association']} | {x['confed']} | {', '.join(f'{l['name']} (T{l['tier']})' for l in x['real_leagues']) or '—'} | {x['real_clubs'] + x['registry_clubs']} | {x['real_players']} | {x['regulation_status']} | {'; '.join(x['gaps'][:3])} |")
    (ROOT / "docs" / "GLOBAL_COVERAGE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(by))


if __name__ == "__main__":
    main()
