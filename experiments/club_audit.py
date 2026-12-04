"""Audit of Transfermarkt clubs that are DISCOVERED (known to the importer) but NOT SIMULATED in the real world.

Discovered = exactly the importer's set (tm_global.discover offline over both caches: Wikidata clubs with a Transfermarkt id,
competition participant lists, club profiles). Simulated = a club of the real world carrying that Transfermarkt id.
Each missing club gets the FIRST matching reason (order below); the evidence is the source data, never a guess:
  historical   - dissolved per Wikidata (P576)
  inactive     - Transfermarkt profile with no current league and an empty squad
  youth        - youth team by name or its competition is a youth league
  reserve      - reserve / second team by name (II, B, Reserves, Amateure ...) or its competition is a reserve league
  no division  - its competition is known but not simulated (tier unknown, regional championship, play-offs, equivalent division,
                 list mostly of already placed clubs, international ...); reason of the competition kept
  incomplete   - known only from a Wikidata Transfermarkt id (no profile, no participant list), or profile without a league
  other        - none of the above (listed for review)
Writes experiments/results/club_audit_<label>.json with counts per reason, per country and examples as Transfermarkt ids only.
Usage: .venv/Scripts/python.exe experiments/club_audit.py <label>
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YOUTH = re.compile(r"\b(u-?\s?\d{2}|sub-?\s?\d{2}|youth|juniors?|jugend|juvenil|primavera|academy|akademi|yth)\b", re.I)
RESERVE = re.compile(r"(\bII\b|\bIII\b|\bIV\b|\s B$|\s B\s|\breserves?\b|\bamateure\b|\breserva\b|\bfuturo\b|\bjong\b|\bpromesas\b|\b2\b$)", re.I)


def main(label: str) -> dict:
    from footballuniverse.db import tm_global as g
    from footballuniverse.db import tm_world, wikidata
    from footballuniverse.db.modes import create_world
    plan = g.build_plan(g.load_crosswalk())
    index = g.CacheIndex(g._legacy_dir(), g.live_dir())
    res = g.discover(plan, index)
    club_comp = res["club_competition"]
    members = defaultdict(set)
    for c, k in club_comp.items():
        members[k].add(c)
    discovered = set(club_comp) | {c for k in index.comp_clubs.values() for c in k}
    cw = g.load_crosswalk()["clubs"]["rows"]
    tm_qid, tm_iso = {}, {}
    for r in cw:
        tm_qid.setdefault(r["tm"], r["club"].rsplit("/", 1)[-1])
        tm_iso.setdefault(r["tm"], r.get("iso"))
    discovered |= set(tm_qid)
    # dissolved per Wikidata (membership caches carry P576)
    dissolved = {}
    for f in wikidata.default_dir().glob("clubs_*.json"):
        for r in json.loads(f.read_text(encoding="utf-8")).get("rows", []):
            if r.get("dissolved"):
                dissolved[r["club"].rsplit("/", 1)[-1]] = r["dissolved"][:10]
    # simulated: Transfermarkt ids of the real world's clubs
    w, cat, rep = create_world("real")
    alive_ids = {int(i) for i, a in zip(w.tables["clubs"].ids().tolist(), w.tables["clubs"].col("alive").tolist()) if a == 1}
    simulated = {e for e, i in cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='club'") if int(i) in alive_ids}
    tl = w.meta.get("transfermarkt_live") or {}
    unplaced = {code: why for code, _name, why in tl.get("unplaced", [])}
    profiles = {}
    live = g.live_dir()
    for f in live.glob("clubs__*__profile.json"):
        profiles[f.name.split("__")[1]] = json.loads(f.read_text(encoding="utf-8"))
    names = {}
    for cid, p in profiles.items():
        names[cid] = p.get("name") or ""

    def reason(c):
        q = tm_qid.get(c)
        if q and q in dissolved:
            return "historical (dissolved per Wikidata)", None
        p = profiles.get(c)
        nm = names.get(c, "")
        comp = club_comp.get(c)
        why = unplaced.get(comp, "") if comp else ""
        if p is not None and not p.get("league") and not (p.get("squad") or {}).get("size"):
            return "inactive (Transfermarkt profile: no current league, empty squad)", None
        if YOUTH.search(nm) or "Youth" in why:
            return "youth team", comp
        if RESERVE.search(nm) or "Reserve" in why:
            return "reserve / second team", comp
        if comp and "no single country" in why:                 # e.g. FS 'International Friendlies': a list of friendlies, not a league
            return "incomplete data (league unknown: seen only in a friendlies / international participant list)", comp
        if comp:
            if why:
                key = why.split(":")[-1].strip() if why.startswith("unplaced") else why
                key = re.sub(r"\d+ of \d+", "N of M", key)[:90]
                return f"no simulated division: {key}", comp
            if comp in res["competitions"] and res["competitions"][comp]["iso"] is None:
                return "no simulated division: competition without a single country", comp
            return "other (competition known and simulated, club absent)", comp
        if p is not None and (p.get("squad") or {}).get("size"):
            return "no simulated division: Transfermarkt profile names no current league (squad listed)", None
        if p is not None:
            return "incomplete data (profile without a league)", None
        return "incomplete data (known only from a Wikidata Transfermarkt id: no profile, no participant list)", None

    missing = sorted(discovered - simulated, key=lambda x: int(x) if x.isdigit() else 0)
    by = Counter()
    by_group = Counter()
    by_country = defaultdict(Counter)
    examples = defaultdict(list)
    comps_by_reason = defaultdict(Counter)
    for c in missing:
        r, comp = reason(c)
        by[r] += 1
        grp = r.split(":")[0].split(" (")[0]
        by_group[grp] += 1
        by_country[tm_iso.get(c) or "?"][grp] += 1
        if comp:
            comps_by_reason[r][comp] += 1
        if len(examples[r]) < 8:
            examples[r].append({"tm": c, "competition": comp})
    out = {"label": label, "discovered": len(discovered), "simulated_with_tm_id": len(simulated & discovered),
           "simulated_clubs_total": len(alive_ids), "discovered_not_simulated": len(missing),
           "by_group": dict(by_group.most_common()), "by_reason": dict(by.most_common()),
           "top_countries": {k: dict(v) for k, v in sorted(by_country.items(), key=lambda x: -sum(x[1].values()))[:25]},
           "examples_tm_ids": examples,
           "top_competitions_by_reason": {r: [(k, n, (res["competitions"].get(k) or {}).get("iso")) for k, n in c.most_common(15)] for r, c in comps_by_reason.items()},
           "note": "simulated clubs without a Transfermarkt id (OpenFootball / Wikidata / registry) are not part of this comparison"}
    (ROOT / "experiments" / "results" / f"club_audit_{label}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


if __name__ == "__main__":
    o = main(sys.argv[1] if len(sys.argv) > 1 else "final")
    print(json.dumps({k: o[k] for k in ("discovered", "simulated_with_tm_id", "simulated_clubs_total", "discovered_not_simulated", "by_group", "by_reason")}, ensure_ascii=False, indent=1))
