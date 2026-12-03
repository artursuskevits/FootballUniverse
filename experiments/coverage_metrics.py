"""Before/after metrics of the real dataset (Global Football Data Service v3, section 12): one JSON per measurement.

Usage: .venv/Scripts/python.exe experiments/coverage_metrics.py <label> [days_to_simulate=60]
Writes experiments/results/coverage_metrics_<label>.json. Built from a `real` mode world (real data + registry clubs, no synthetic
countries), so every number is what the local dataset contains. Nothing is downloaded.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def folder_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def main(label: str, days: int = 60) -> dict:
    from footballuniverse.db.modes import create_world
    from footballuniverse.persistence import save_world
    from footballuniverse.sim import Simulation
    t0 = time.perf_counter()
    w, cat, rep = create_world("real", "small", 1)
    created = time.perf_counter() - t0
    at, cl, pt, ct = (w.tables[k] for k in ("assocs", "clubs", "persons", "comps"))
    alive = cl.col("alive") == 1
    league = ct.col("kind") == 0
    real_league = league & (ct.col("origin") == 1)
    players = pt.col("role") == 0
    real_players = players & (pt.col("origin") != 0)
    # associations
    assoc_real_league = {int(a) for a in ct.col("assoc_id")[real_league].tolist()}
    assoc_real_players = {int(a) for a in pt.col("nation_assoc")[real_players].tolist() if a}
    club_assoc_real_players = {int(cl.cols["assoc_id"][cl.row(int(c))]) for c in set(pt.col("club_id")[real_players].tolist()) if c and cl.has(int(c))}
    # divisions per (association, tier): parallel divisions of one level = regional groups
    per_level = Counter((int(a), int(t)) for a, t in zip(ct.col("assoc_id")[real_league].tolist(), ct.col("tier")[real_league].tolist()))
    regional = sum(n for n in per_level.values() if n > 1)
    # squads
    cats = Counter()
    for c in cl.ids()[alive].tolist():
        ps = players & (pt.col("club_id") == c)
        tot = int(ps.sum())
        rl = int((ps & (pt.col("origin") != 0)).sum())
        cats["empty" if not tot else "real" if rl == tot else "synthetic" if rl == 0 else "partly real"] += 1
    # duplicates among real players: same normalised name + same birth date (a person must exist once)
    import unicodedata

    def norm(s):
        return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)).lower().strip()
    names = pt.str_cols["name"]
    keys = Counter((norm(names[i]), int(pt.cols["birth_day"][i])) for i in np.nonzero(real_players)[0].tolist())
    dups = sum(n - 1 for n in keys.values() if n > 1)
    integrity = cat.integrity_check()
    # size and simulation
    tmp = Path(tempfile.mkdtemp())
    save_world(w, tmp / "save")
    m0 = w.tables["matches"].n
    t1 = time.perf_counter()
    Simulation(w).run_days(days)
    sim = time.perf_counter() - t1
    played = int((w.tables["matches"].col("status") == 1).sum()) if w.tables["matches"].n else 0
    out = {
        "label": label, "measured": time.strftime("%Y-%m-%d %H:%M"),
        "associations_with_real_league": len(assoc_real_league),
        "associations_with_real_players_by_nationality": len(assoc_real_players),
        "associations_with_real_players_in_their_clubs": len(club_assoc_real_players),
        "competitions_total": int(ct.n), "league_divisions": int(league.sum()), "real_league_divisions": int(real_league.sum()),
        "parallel_divisions_regional_groups": regional,
        "clubs_alive": int(alive.sum()), "teams_non_first": int((alive & (cl.col("team_type") != 0)).sum()),
        "organisations": int(len(set(np.where(cl.col("org_id")[alive] > 0, cl.col("org_id")[alive], cl.ids()[alive]).tolist()))),
        "players_total": int(players.sum()), "real_players_unique": int(real_players.sum()),
        "squads": dict(cats), "duplicate_real_players_same_name_and_birth": dups,
        "catalog_integrity_issues": len(integrity),
        "sources": {"openfootball": rep.get("openfootball", {}).get("divisions"), "wikidata_divisions": rep.get("wikidata", {}).get("divisions"),
                    "wikidata_clubs": rep.get("wikidata", {}).get("clubs"), "wikipedia_squad_players": rep.get("wikisquads", {}).get("players") if isinstance(rep.get("wikisquads"), dict) else None},
        "world_creation_s": round(created, 2), "save_size_bytes": folder_size(tmp / "save"),
        "local_source_bytes": {d: folder_size(ROOT / "data" / d) for d in ("wikidata", "wikipedia", "openfootball")},
        "simulated_days": days, "matches_played": played, "matches_scheduled_at_start": int(m0),
        "seconds_per_1000_matches": round(1000 * sim / max(1, played), 3),
    }
    # overnight additions: pyramid depth, per confederation / association, Transfermarkt live layer, memory, cache size
    from footballuniverse.db import coverage
    mx = coverage.matrix(w)
    out["max_pyramid_depth"] = max((r["pyramid_depth"] for r in mx["rows"]), default=0)
    per_conf = {}
    for r in mx["rows"]:
        c = per_conf.setdefault(r["confed"] or "?", Counter())
        c["associations"] += 1
        c["with_simulated_league"] += bool(r["competitions_simulated"])
        c["with_real_players_in_clubs"] += bool(r["players_real"])
        c["divisions"] += r["competitions_simulated"]
        c["clubs"] += r["clubs"]
        c["players_real"] += r["players_real"]
        c["players_synthetic"] += r["players_synthetic"]
    out["per_confederation"] = {k: dict(v) for k, v in sorted(per_conf.items())}
    out["per_association"] = {r["code"]: {k: r[k] for k in ("status", "competitions_simulated", "pyramid_depth", "clubs", "players_real",
                                                            "players_synthetic", "squad_completeness")} for r in mx["rows"]}
    tl = w.meta.get("transfermarkt_live") or {}
    out["transfermarkt_live"] = {k: tl.get(k) for k in ("snapshot", "divisions_created", "regional_groups", "clubs_created",
                                                       "clubs_created_without_division", "real_players", "squads_real", "squads_synthetic",
                                                       "synthetic_squads_upgraded", "players_already_in_world_by_tm_id")}
    out["transfermarkt_live"]["unplaced_leagues"] = len(tl.get("unplaced") or [])
    out["transfermarkt_live"]["equivalent_divisions"] = len(tl.get("equivalent_divisions") or [])
    out["tm_live_cache_bytes"] = folder_size(ROOT / "data" / "tm_live" / "raw")
    try:
        import psutil
        out["rss_mb_after_sim"] = round(psutil.Process().memory_info().rss / 2 ** 20)
    except ImportError:
        pass
    f = ROOT / "experiments" / "results" / f"coverage_metrics_{label}.json"
    f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return out


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 60)
