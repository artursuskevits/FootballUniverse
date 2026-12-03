"""Wikipedia squads vs the ORIGINAL Transfermarkt snapshot (control sample), on the same date; plus squad change between dates.

Identity: players by Transfermarkt id (Wikidata P2446 of the article's item), clubs by Transfermarkt club id (Wikidata P7223).
For every TM club of the chosen associations the Wikipedia revision in force at THAT club's snapshot date (`updatedAt`) is compared
(`compare_sources`); the change from that date to the world start (2026-07-01) is measured separately (`squad_changes`).
Coverage (clubs without a page / squad, players without any id) is reported next to precision and recall.
Needs network for uncached revisions/lookups (polite, cached, shared rate limiter). Usage:
    python experiments/squad_source_probe.py NED SWE
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from footballuniverse.db import realdata, squadcompare as sc, wikisquads as ws

OUT = Path(__file__).resolve().parent / "results" / "squad_source_probe.json"


def tm_club_assoc(legacy) -> dict:
    """tm club id -> association code via the legacy league list (country name -> FIFA code); the club list only REFERENCES raw clubs."""
    from footballuniverse.db import refdata
    from footballuniverse.db.importers import _ALIASES
    by = {refdata.slug(n): code for _, code, n in refdata.associations_full()}
    lg = {}
    for L in legacy.leagues:
        sl = refdata.slug(L.get("country", ""))
        lg[L["id"]] = by.get(_ALIASES.get(sl, sl), "")
    return {realdata._club_tm_id(c): lg.get(c.get("league_id"), "") for c in legacy.clubs if realdata._club_tm_id(c)}


def main(codes) -> None:
    d = realdata.default_legacy_dir()
    snap = sc.load_tm_snapshot(d)
    legacy = realdata.load_legacy(d)
    assoc = tm_club_assoc(legacy)
    cache = ws.default_dir()
    res = {}
    for code in codes:
        clubs = {cid: v for cid, v in snap.items() if assoc.get(cid) == code}
        if not clubs:
            res[code] = {"error": "no TM clubs for this association in the snapshot (check club country field)"}
            continue
        vals = " ".join('"%s"' % c for c in clubs)
        rows = ws.sparql('SELECT ?tmc ?club ?a WHERE { VALUES ?tmc { %s } ?club wdt:P7223 ?tmc. OPTIONAL { ?a schema:about ?club; schema:isPartOf <https://en.wikipedia.org/>. } }' % vals, cache)
        title = {r["tmc"]: r["a"].rsplit("/", 1)[-1].replace("_", " ") for r in rows if r.get("a")}
        tm, wp_same, wp_start, missing = {}, {}, {}, set()
        for cid, v in clubs.items():
            tm[cid] = set(v["players"])
            if cid not in title:
                missing.add(cid)
                continue
            for date, bucket in ((v["date"], wp_same), ("2026-07-01", wp_start)):
                rev = ws.revision_at(__import__("urllib.parse").parse.unquote(title[cid]), date, cache)
                if not rev:
                    continue
                pl = ws.parse_squad(rev["text"])
                if not pl:
                    continue
                qmap = ws.titles_to_qids([p["title"] for p in pl if p["title"]], cache)
                facts = ws.facts_by_qid([q for q in qmap.values() if q], cache)
                bucket[cid] = [{"tm": (facts.get(qmap.get(p["title"])) or {}).get("tm") if p["title"] else None, "loan_out": p["loan_out"], "name": p["name"]} for p in pl]
        res[code] = {"same_date": sc.compare_sources(tm, wp_same, missing), "change_snapshot_to_world_start": sc.squad_changes(wp_same, wp_start),
                     "clubs_without_tm_club_id_link_in_wikidata": len(missing), "snapshot_dates": sorted({v["date"] for v in clubs.values()})[:1] + sorted({v["date"] for v in clubs.values()})[-1:]}
        print(code, json.dumps(res[code]), flush=True)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:] or ["NED", "SWE"])
