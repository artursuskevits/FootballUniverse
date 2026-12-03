"""Comparing squad sources honestly (pure functions, no network).

Control sample = the ORIGINAL, unmodified Transfermarkt snapshot (raw club files of the legacy project, each with its own
`updatedAt` date) - not the merged world. Identity of a player = Transfermarkt id (P2446 on the Wikidata item of the Wikipedia
article), never the name. Identity of a club = Transfermarkt club id (Wikidata P7223), never the name.

Two different questions are kept apart:
* `compare_sources` - the SAME date in both sources: does Wikipedia list the same people at the same club?
* `squad_changes`   - the SAME source at two dates: how much did the squad change (transfers, loans, youth promotions)?

Coverage problems are reported separately instead of hiding inside precision/recall: clubs without a page, Wikipedia players
without any external id (red links / no Wikidata item), players found at ANOTHER club (transfer / loan / disagreement).
"""
from __future__ import annotations

import glob
import json
from collections import Counter
from pathlib import Path


def load_tm_snapshot(legacy_dir) -> dict:
    """{tm_club_id: {"date": updatedAt, "players": {tm_player_id: name}}} from the raw club files only (no generated data)."""
    out: dict = {}
    for f in sorted(glob.glob(str(Path(legacy_dir) / "raw" / "transfermarkt" / "clubs__*__players*.json"))):
        cid = Path(f).name.split("__")[1]
        doc = json.loads(Path(f).read_text(encoding="utf-8"))
        ts = str(doc.get("updatedAt") or "")[:10]
        cur = out.get(cid)
        if cur and cur["date"] >= ts:                       # several files for one club: the newest wins, never a union
            continue
        out[cid] = {"date": ts, "players": {str(p["id"]): p.get("name", "") for p in doc.get("players", [])}}
    return out


def compare_sources(tm: dict, wp: dict, missing_pages=()) -> dict:
    """tm: {club: set(tm ids)}; wp: {club: [ {"tm": id|None, "loan_out": bool, "name": str} ]} for the same date.
    Clubs are keyed by the same club identity on both sides. Returns coverage + identity metrics."""
    missing_pages = set(missing_pages)
    clubs = sorted(tm)
    compared = [c for c in clubs if c in wp]
    where_tm = {}                                           # tm player -> tm club (global, for cross-club matching)
    for c in clubs:
        for p in tm[c]:
            where_tm[p] = c
    m = Counter({k: 0 for k in ("tm_players_in_compared_clubs", "wp_players", "wp_loan_out_entries", "wp_unidentified", "same_club", "same_club_on_loan_list",
                                 "other_club_in_sample", "wp_identified_not_in_tm_sample", "tm_only")})
    m["tm_clubs"] = len(clubs)
    m["clubs_compared"] = len(compared)
    m["clubs_missing_page"] = sum(1 for c in clubs if c in missing_pages)
    m["clubs_without_wikipedia_squad"] = len(clubs) - len(compared) - m["clubs_missing_page"]
    seen_wp = set()
    for c in compared:
        m["tm_players_in_compared_clubs"] += len(tm[c])
        for p in wp[c]:
            m["wp_players"] += 1
            if p.get("loan_out"):
                m["wp_loan_out_entries"] += 1
            t = p.get("tm")
            if not t:
                m["wp_unidentified"] += 1                   # counted separately: no external id, cannot be compared
                continue
            t = str(t)
            seen_wp.add(t)
            home = where_tm.get(t)
            if home == c:
                m["same_club_on_loan_list" if p.get("loan_out") else "same_club"] += 1
            elif home is not None:
                m["other_club_in_sample"] += 1              # same person, other club in the TM snapshot: transfer/loan/disagreement
            else:
                m["wp_identified_not_in_tm_sample"] += 1    # e.g. a signing from outside the compared leagues
    for c in compared:
        for t in tm[c]:
            if t not in seen_wp:
                m["tm_only"] += 1
    ident_squad = m["same_club"] + m["other_club_in_sample"] + m["wp_identified_not_in_tm_sample"]
    out = dict(m)
    out["share_clubs_compared"] = round(m["clubs_compared"] / max(1, m["tm_clubs"]), 3)
    out["share_wp_unidentified"] = round(m["wp_unidentified"] / max(1, m["wp_players"]), 3)
    out["precision_identified"] = round(m["same_club"] / max(1, ident_squad), 3)
    out["recall"] = round((m["same_club"] + m["same_club_on_loan_list"]) / max(1, m["tm_players_in_compared_clubs"]), 3)
    return out


def squad_changes(a: dict, b: dict) -> dict:
    """Same source, two dates. a/b: {club: [players with "tm" or None, "name"]}. Players keyed by tm id, else by name."""
    def key(p):
        return ("tm", str(p["tm"])) if p.get("tm") else ("name", (p.get("name") or "").strip().lower())
    m = Counter()
    for c in sorted(set(a) & set(b)):
        ka, kb = {key(p) for p in a[c]}, {key(p) for p in b[c]}
        m["clubs"] += 1
        m["kept"] += len(ka & kb)
        m["left"] += len(ka - kb)
        m["joined"] += len(kb - ka)
    out = dict(m)
    out["turnover"] = round((m["left"] + m["joined"]) / max(1, 2 * m["kept"] + m["left"] + m["joined"]), 3)
    return out
