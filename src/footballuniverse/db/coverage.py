"""Global coverage matrix: for every association, what the world really contains, what is known but not simulated, and why.

Computed from a world and its import reports (``w.meta``), so a save always describes itself. Vocabulary:
* known competitions = leagues found in the local sources (simulated + found-but-not-simulated with at least MIN_KNOWN_CLUBS
  clubs, each with its reason); smaller found items (season items, bare ids) are counted apart as minor items;
* simulated = league divisions in the world; pyramid depth = distinct tiers; regional groups = parallel divisions of one tier;
* squad completeness = real players / all players in the association's clubs (synthetic players are labelled);
* status: ``no national league (confirmed)`` is NOT a gap; ``no league in local data`` IS a gap (unknown is not absent).
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .. import regulations

MIN_KNOWN_CLUBS = 6          # a found item listing fewer clubs is counted apart ("minor items"), not as a known league

STATUSES = ("several tiers", "top division only", "clubs without a simulated league", "no league in local data (gap)",
            "no national league (confirmed)")


def _reg_status(entry: dict) -> str:
    st = (entry.get("status") or "").lower() if entry else ""
    return "VERIFIED" if st.startswith("verified") else "PARTIAL" if st.startswith(("partly", "partial")) else "UNKNOWN"


def matrix(w) -> dict:
    at, cl, pt, ct, cf = (w.tables[k] for k in ("assocs", "clubs", "persons", "comps", "confeds"))
    meta = w.meta
    reg = regulations.load()
    no_league = regulations.codes_without_national_league(reg)
    conf = dict(zip(cf.ids().tolist(), cf.str_cols["code"]))
    wd = meta.get("wikidata") or {}
    of = meta.get("openfootball") or {}
    wd_countries = wd.get("countries") or {}
    of_assocs = set(of.get("associations") or [])
    unplaced = defaultdict(list)
    minor = Counter()
    for code, name, n, reason in wd.get("unplaced_leagues") or []:
        if reason.startswith(("competition of another sport", "cup or other knockout")):
            continue                                        # not a football league division: not counted as a known league
        if int(n) < MIN_KNOWN_CLUBS:
            minor[code] += 1                                # a Wikidata item naming fewer clubs than a league (season items, bare ids)
            continue
        unplaced[code].append({"name": name, "clubs": int(n), "reason": reason})
    pilots = defaultdict(list)                              # real pilot regulations (realformats): per-competition status
    for c in (meta.get("real_formats") or {}).get("competitions") or []:
        pilots[c["assoc"]].append(c.get("status", "UNKNOWN"))
    registry = Counter(c["assoc"] for c in meta.get("club_registry_coverage") or [] if c.get("status") != "present_in_data")

    alive = cl.col("alive") == 1
    club_ids = cl.ids()
    league_rows = np.nonzero((ct.col("kind") == 0))[0]
    clubs_in_comp = Counter(cl.col("comp_id")[alive].tolist())
    # players per club: total and real (vectorised)
    pl = pt.col("role") == 0
    pc = pt.col("club_id")[pl]
    real = (pt.col("origin")[pl] != 0)
    tot_per = Counter(pc.tolist())
    real_per = Counter(pc[real].tolist())

    rows = []
    for r in range(at.n):
        aid, code = int(at.id[r]), at.str_cols["code"][r]
        leagues = [{"name": ct.str_cols["name"][i], "tier": int(ct.cols["tier"][i]), "clubs": int(clubs_in_comp.get(int(ct.id[i]), 0)),
                    "real": bool(ct.cols["origin"][i] == 1)}
                   for i in league_rows if int(ct.cols["assoc_id"][i]) == aid]
        leagues.sort(key=lambda x: (x["tier"], x["name"]))
        per_tier = Counter(x["tier"] for x in leagues)
        mine = alive & (cl.col("assoc_id") == aid)
        cids = club_ids[mine].tolist()
        n_tot = sum(tot_per.get(c, 0) for c in cids)
        n_real = sum(real_per.get(c, 0) for c in cids)
        squads = Counter("empty" if not tot_per.get(c) else "real" if real_per.get(c, 0) == tot_per[c] else
                         "synthetic" if not real_per.get(c) else "partly real" for c in cids)
        e = regulations.entry(reg, code)
        not_sim = unplaced.get(code, [])
        sources = []
        if code in of_assocs:
            sources.append("OpenFootball (CC0)")
        wc = wd_countries.get(code) or {}
        if wc.get("divisions") or wc.get("clubs"):
            sources.append(f"Wikidata (CC0, retrieved {wc.get('retrieved', '?')})")
        if any(x["real"] for x in leagues) and not sources:
            sources.append("legacy Transfermarkt cache (2026-05, private, local only)")
        if n_real:
            sources.append("real squads: Transfermarkt (legacy 2026-05 cache and/or live snapshot) and/or Wikipedia squads")
        tml = ((meta.get("transfermarkt_live") or {}).get("per_association") or {}).get(code)
        if tml:
            snap = ((meta.get("transfermarkt_live") or {}).get("snapshot") or {})
            sources.append(f"Transfermarkt (live snapshot {str(snap.get('created', '?'))[:10]}; Data: Transfermarkt)")
        if registry.get(code):
            sources.append("regulations registry (club names only)")
        if code in no_league:
            status = "no national league (confirmed)"
        elif not leagues:
            status = "clubs without a simulated league" if cids else "no league in local data (gap)"
        else:
            status = "several tiers" if len(per_tier) > 1 else "top division only"
        gaps = []
        if status == "no league in local data (gap)":
            gaps.append("no league found in the local sources")
        if status == "top division only":
            gaps.append("lower tiers not in the local data")
        if not_sim:
            gaps.append(f"{len(not_sim)} known league(s) not simulated")
        if cids and n_real < n_tot:
            gaps.append("squads partly or wholly synthetic (labelled)")
        reg_status = _reg_status(e)
        if pilots.get(code):
            reg_status = "VERIFIED" if all(x == "VERIFIED" for x in pilots[code]) else "PARTIAL"
        if reg_status == "UNKNOWN" and leagues:
            gaps.append("regulation not audited (engine default format, labelled SYNTHETIC)")
        rows.append({
            "id": aid, "code": code, "association": at.str_cols["name"][r], "confed": conf.get(int(at.cols["confed_id"][r]), ""), "status": status,
            "competitions_known": len(leagues) + len(not_sim), "competitions_simulated": len(leagues),
            "competitions_real": sum(1 for x in leagues if x["real"]), "known_not_simulated": not_sim,
            "minor_items_not_counted": int(minor.get(code, 0)),
            "pyramid_depth": len(per_tier), "lowest_tier": max(per_tier) if per_tier else None,
            "regional_groups": sum(n for n in per_tier.values() if n > 1), "leagues": leagues,
            "clubs": len(cids), "registry_clubs": int(registry.get(code, 0)),
            "teams_non_first": int((mine & (cl.col("team_type") != 0)).sum()),
            "players_real": n_real, "players_synthetic": n_tot - n_real,
            "squad_completeness": round(n_real / n_tot, 3) if n_tot else None, "squads": dict(squads),
            "sources": sources, "regulation_status": reg_status, "pilot_regulations": len(pilots.get(code, [])), "data_date": wc.get("retrieved") if (wc.get("divisions") or wc.get("clubs")) else None, "gaps": gaps})
    by_status = Counter(x["status"] for x in rows)
    summary = {
        "associations": len(rows), "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "with_simulated_league": sum(1 for x in rows if x["competitions_simulated"]),
        "with_real_players_in_clubs": sum(1 for x in rows if x["players_real"]),
        "competitions_known": sum(x["competitions_known"] for x in rows), "competitions_simulated": sum(x["competitions_simulated"] for x in rows),
        "minor_items_not_counted": sum(x["minor_items_not_counted"] for x in rows),
        "regional_groups": sum(x["regional_groups"] for x in rows), "clubs": sum(x["clubs"] for x in rows),
        "players_real": sum(x["players_real"] for x in rows), "players_synthetic": sum(x["players_synthetic"] for x in rows),
        "note": "A top division alone is not full coverage. A confirmed absence of a national league is not a gap; a league missing "
                "from the local data is a gap, not absence of football.",
    }
    return {"summary": summary, "rows": rows}
