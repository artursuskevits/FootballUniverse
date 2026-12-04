"""Real-data starting database from locally available legacy datasets (offline, read-only).

Sources (all produced earlier by the legacy project from a local Transfermarkt API):
  * ``generated/{leagues,clubs,players}.generated.json``  merged legacy dataset (clubs, players, market values)
  * ``raw/transfermarkt/clubs__<tm club id>__players*.json``  raw squads with birth dates, height, foot, citizenships
Everything is deduplicated by Transfermarkt player id (and checked again by a name+birth+nationality key); synthetic
fillers and the legacy game's invented attributes are NOT imported. Ability numbers are an *estimate* from market value,
age and competition strength (no match statistics are imported yet) and are labelled as such in the catalog.

Nothing here touches the network and nothing is copied into the repository (``data/`` stays outside Git).
Redistribution rights of the underlying Transfermarkt data are unresolved: keep local.
"""
from __future__ import annotations

import glob
import os
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..calendar import ymd_to_day
from ..ids import Kind
from . import refdata
from .importers import _ALIASES, _assoc_lookup, _resolve_country

SOURCE = "legacy:transfermarkt-derived"
LICENSE = "unverified (local use only)"
_POS_GROUP = {"goalkeeper": "GK", "centre-back": "DEF", "right-back": "DEF", "left-back": "DEF", "defender": "DEF",
              "defensive midfield": "MID", "central midfield": "MID", "attacking midfield": "MID", "right midfield": "MID",
              "left midfield": "MID", "midfielder": "MID", "left winger": "FWD", "right winger": "FWD",
              "centre-forward": "FWD", "second striker": "FWD", "striker": "FWD", "attack": "FWD"}
_CODE_GROUP = {"GK": "GK", "DEF": "DEF", "MID": "MID", "FWD": "FWD",
               "CB": "DEF", "LB": "DEF", "RB": "DEF", "LWB": "DEF", "RWB": "DEF", "SW": "DEF",
               "DM": "MID", "CDM": "MID", "CM": "MID", "AM": "MID", "CAM": "MID", "LM": "MID", "RM": "MID",
               "LW": "FWD", "RW": "FWD", "ST": "FWD", "CF": "FWD", "SS": "FWD"}
_TIER_NAMES = {"championship": 2, "laliga_2": 2, "serie_b": 2, "bundesliga_2": 2, "ligue_2": 2}


@dataclass
class LegacyPlayer:
    tm_id: str
    name: str
    position: str
    position_detail: str
    club_slug: str
    nationalities: list
    birth: tuple | None           # (y, m, d) exact, from raw cache
    age: int
    height: int
    foot: str
    market_value: float
    contract_end: int
    raw: bool = False             # enriched from raw cache
    profile: bool = False         # enriched from an individual player profile (raw/tmapi_alpha)
    mv_source: str = ""           # provenance of market_value: 'raw:<cache date>' / 'profile:<determined>' / '' = unknown (NOT real)
    mv_computed: float = 0.0      # the legacy engine's own computed value (rebalanced/capped): kept for audit, never used as real
    contract_source: str = ""     # 'raw' / 'profile' / '' = unknown (the legacy engine filled random 2026-2030 years)


@dataclass
class LegacyData:
    leagues: list
    clubs: list
    players: list
    report: dict = field(default_factory=dict)


def default_legacy_dir() -> Path:
    import os
    env = os.environ.get("FU_LEGACY_DATA")
    return Path(env) if env else Path(__file__).resolve().parents[4] / "FootballGame" / "data"


def available(legacy_dir=None) -> bool:
    d = Path(legacy_dir) if legacy_dir else default_legacy_dir()
    return (d / "generated" / "players.generated.json").is_file()


def _club_tm_id(club: dict) -> str:
    m = re.search(r"/wappen/\w+/(\d+)\.", club.get("logo_url") or "")
    return m.group(1) if m else ""


def load_legacy(legacy_dir=None) -> LegacyData:
    d = Path(legacy_dir) if legacy_dir else default_legacy_dir()
    gen = d / "generated"
    leagues = json.loads((gen / "leagues.generated.json").read_text(encoding="utf-8"))
    clubs = json.loads((gen / "clubs.generated.json").read_text(encoding="utf-8"))
    players = json.loads((gen / "players.generated.json").read_text(encoding="utf-8"))
    rep = {"generated_rows": len(players), "fillers_skipped": 0, "duplicate_ids_skipped": 0}
    # raw cache: unique by tm id, remembering the club it was listed under
    raw, raw_club, raw_ts, raw_conflicts = {}, {}, {}, 0
    raw_files = glob.glob(str(d / "raw" / "transfermarkt" / "clubs__*__players*.json"))
    raw_rows = 0
    for f in sorted(raw_files):
        cid = Path(f).name.split("__")[1]
        doc = json.loads(Path(f).read_text(encoding="utf-8"))
        ts = str(doc.get("updatedAt") or "")
        for p in doc.get("players", []):
            raw_rows += 1
            pid = str(p["id"])
            if pid in raw:
                raw_conflicts += 1
            if pid not in raw or ts > raw_ts[pid]:         # several files may list a player: the NEWEST acquisition wins (updatedAt), not the first read
                raw[pid] = p
                raw_club[pid] = cid
                raw_ts[pid] = ts
    rep.update({"raw_files": len(raw_files), "raw_rows": raw_rows, "raw_unique_players": len(raw), "raw_players_listed_in_several_files": raw_conflicts})
    tm_to_slug = {_club_tm_id(c): c["id"] for c in clubs if _club_tm_id(c)}
    out, seen = [], set()
    for p in players:
        pid = str(p["id"])
        if not pid.startswith("tm_"):
            rep["fillers_skipped"] += 1
            continue
        tid = pid[3:]
        if tid in seen:
            rep["duplicate_ids_skipped"] += 1
            continue
        seen.add(tid)
        out.append(_merge(tid, p, raw.get(tid), p["club_id"]))
    left_out, left_by_club = 0, {}
    for tid, p in raw.items():                      # raw-only players whose club exists in the merged dataset
        if tid in seen:
            continue
        slug = tm_to_slug.get(raw_club[tid])
        if slug is None:
            left_out += 1
            left_by_club[raw_club[tid]] = left_by_club.get(raw_club[tid], 0) + 1
            continue
        seen.add(tid)
        out.append(_merge(tid, None, p, slug))
    rep["raw_only_added"] = sum(1 for x in out if x.raw and x.age == 0) if False else len(out) - (len(players) - rep["fillers_skipped"] - rep["duplicate_ids_skipped"])
    rep["raw_only_left_out_no_club"] = left_out
    rep["raw_only_left_out_by_tm_club"] = dict(sorted(left_by_club.items(), key=lambda kv: -kv[1]))   # reason: the club is not in the merged club list
    rep["unique_players"] = len(out)
    rep["import_csv"] = "data/import/players_source.csv (wsc_* sample rows) is not real data and is not imported"
    rep["profiles"] = apply_profiles(out, d)
    n = len(out)
    rep["provenance_audit"] = {
        "market_value_real": sum(1 for x in out if x.mv_source), "market_value_unknown": sum(1 for x in out if not x.mv_source),
        "market_value_computed_by_legacy_engine_not_used": sum(1 for x in out if x.mv_computed),
        "contract_real": sum(1 for x in out if x.contract_source), "contract_unknown_legacy_random": sum(1 for x in out if not x.contract_source),
        "players": n,
        "computed_by_legacy_engine_not_real": ["attributes (technical/physical/mental)", "potential and hidden traits", "wage", "release clause",
                                               "player reputation", "club finances", "club reputation", "transfer policy", "market value rebalancing"]}
    return LegacyData(leagues, clubs, out, rep)


def apply_profiles(players: list, d: Path) -> dict:
    """Enrich merged players from individual profile files (raw/tmapi_alpha/player_<id>.json): exact birth date, second
    nationality, preferred foot, height, contract year. One file per player id; if several versions ever exist the newest
    file wins (provenance: file mtime). Values already present from the raw club cache are kept and conflicts are counted."""
    base = d / "raw" / "tmapi_alpha"
    rep = {"files": 0, "matched": 0, "unmatched_ids": 0, "birth_upgraded": 0, "birth_conflicts": 0, "second_nationality_added": 0,
           "foot_filled": 0, "height_filled": 0, "contract_filled": 0, "market_value_filled": 0, "unreadable": 0}
    if not base.is_dir():
        return rep
    try:
        idmap = json.loads((base / "nationality_id_map.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idmap = {}
    newest: dict = {}
    for f in glob.glob(str(base / "player_*.json")):
        rep["files"] += 1
        try:
            x = json.loads(Path(f).read_text(encoding="utf-8"))["data"]
            pid = str(x["id"])
        except (OSError, ValueError, KeyError, TypeError):
            rep["unreadable"] += 1
            continue
        mt = os.path.getmtime(f)
        if pid not in newest or mt > newest[pid][0]:
            newest[pid] = (mt, x)
    by_id = {p.tm_id: p for p in players}
    for pid, (_, x) in newest.items():
        p = by_id.get(pid)
        if p is None:
            rep["unmatched_ids"] += 1
            continue
        rep["matched"] += 1
        p.profile = True
        life = x.get("lifeDates") or {}
        dob = life.get("dateOfBirth")
        if dob and not life.get("isDateOfBirthUnknown") and re.match(r"^\d{4}-\d{2}-\d{2}$", str(dob)):
            ymd = tuple(int(v) for v in str(dob).split("-"))
            if p.birth is None:
                p.birth = ymd
                rep["birth_upgraded"] += 1
            elif p.birth != ymd:
                rep["birth_conflicts"] += 1
        nd = ((x.get("nationalityDetails") or {}).get("nationalities") or {})
        for key in ("nationalityId", "secondNationalityId"):
            nm = idmap.get(str(nd.get(key) or 0))
            if nm and nm not in p.nationalities:
                p.nationalities.append(nm)
                if key == "secondNationalityId":
                    rep["second_nationality_added"] += 1
        attrs = x.get("attributes") or {}
        foot = ((attrs.get("preferredFoot") or {}).get("name") or "")
        if foot and not p.foot:
            p.foot = foot
            rep["foot_filled"] += 1
        if attrs.get("height") and not p.height:
            p.height = int(round(float(attrs["height"]) * 100))
            rep["height_filled"] += 1
        cu = str(attrs.get("contractUntil") or "")[:4]
        if cu.isdigit() and not p.contract_end:
            p.contract_end = int(cu)
            p.contract_source = "profile"
            rep["contract_filled"] += 1
        cur = ((x.get("marketValueDetails") or {}).get("current") or {})
        if not p.market_value and cur.get("currency") == "EUR" and float(cur.get("value") or 0) > 0:
            p.market_value = float(cur["value"])
            p.mv_source = "profile:" + str(cur.get("determined") or "unknown-date")
            rep["market_value_filled"] = rep.get("market_value_filled", 0) + 1
    return rep


def _merge(tid: str, g: dict | None, r: dict | None, club_slug: str) -> LegacyPlayer:
    name = (g or r)["name"]
    pos_detail = (r or {}).get("position", "") or ""
    # the legacy engine's file stores a DETAILED code (CB, DM, ST ...): the world knows only the four groups (2026-12-04: 19,747 real
    # players had no position because 'CB' etc. reached the loader unmapped); the detailed role stays in person_extra
    code = (g or {}).get("position") or ""
    pos = _CODE_GROUP.get(code.upper()) or _POS_GROUP.get(pos_detail.lower(), "MID")
    nat = (r or {}).get("nationality")
    nats = [x for x in nat] if isinstance(nat, list) else ([nat] if nat else [])
    if not nats and g and g.get("nationality"):
        nats = [g["nationality"]]
    birth = None
    dob = (r or {}).get("dateOfBirth")
    if dob and re.match(r"^\d{4}-\d{2}-\d{2}$", dob):
        y, m, dd = (int(x) for x in dob.split("-"))
        birth = (y, m, dd)
    # PROVENANCE: the legacy generator rewrote market values (median 2.5x the Transfermarkt value, capped by its own rules) and
    # filled missing contract years with random 2026-2030. Only values present in the raw cache / profiles are treated as real.
    mv = float((r or {}).get("marketValue") or 0)
    ce, ce_src = 0, ""
    if r and str(r.get("contract") or "")[:4].isdigit():
        ce, ce_src = int(str(r["contract"])[:4]), "raw"
    return LegacyPlayer(tid, name, pos, pos_detail or code, club_slug, nats, birth, int((g or r).get("age") or 0),
                        int((r or {}).get("height") or 0), (r or {}).get("foot") or "", mv, ce, raw=r is not None,
                        mv_source="raw:2026-05" if mv else "", mv_computed=float((g or {}).get("market_value") or 0), contract_source=ce_src)


# ---------------------------------------------------------------------------------------------------- estimates
def estimate_ability(market_value: float, age: int, league_strength: float, jitter: float = 0.0) -> int:
    """Estimated current ability on the 10..195 internal scale. Documented placeholder: market value on a log scale,
    blended with competition strength when the value is unknown. Replaced by statistics-based derivation later."""
    prior = 30 + 1.3 * league_strength
    if market_value and market_value > 0:
        mv = 40 + 35 * np.log10(max(market_value, 1e4) / 1e4)
        ab = 0.85 * mv + 0.15 * prior
    else:
        ab = prior - 10 + jitter          # unknown value: league prior + deterministic per-player noise (an estimate, labelled)
    return int(np.clip(round(ab), 15, 190))


def estimate_potential(ability: int, age: int) -> int:
    """Hidden potential ESTIMATE (never shown): young players may still grow; not a real known fact."""
    return int(np.clip(ability + max(0, 26 - age) * 3, ability, 200))


# ---------------------------------------------------------------------------------------------------- catalog import
@dataclass
class RealImportReport:
    leagues: int = 0
    clubs: int = 0
    players: int = 0
    managers_synthetic: int = 0
    countries: set = field(default_factory=set)
    unmatched_countries: set = field(default_factory=set)
    unmatched_nationalities: int = 0
    unresolved_names: set = field(default_factory=set)
    duplicate_key_candidates: list = field(default_factory=list)
    skipped: dict = field(default_factory=dict)
    topped_up_clubs: list = field(default_factory=list)    # (club name, real players, synthetic added)
    skipped_clubs: list = field(default_factory=list)      # (name, league_id, reason, squad size): never silently dropped

    def as_dict(self) -> dict:
        return {"leagues": self.leagues, "clubs": self.clubs, "players": self.players,
                "managers_synthetic": self.managers_synthetic, "countries": len(self.countries),
                "unmatched_countries": sorted(self.unmatched_countries), "players_without_resolved_nationality": self.unmatched_nationalities, "unresolved_nationality_names": sorted(self.unresolved_names),
                "duplicate_key_candidates": len(self.duplicate_key_candidates), "skipped": self.skipped,
                "topped_up_clubs": [dict(zip(("club", "real_players", "synthetic_added"), x)) for x in self.topped_up_clubs],
                "skipped_clubs": [dict(zip(("club", "league", "reason", "squad_size"), x)) for x in self.skipped_clubs]}


def real_assoc_codes(legacy: LegacyData, cat) -> set:
    lookup = _assoc_lookup(cat)
    out = set()
    for lg in legacy.leagues:
        aid = _resolve_country(lg.get("country", ""), lookup)
        if aid is not None:
            out.add(aid)
    return out


def import_real(world, cat, legacy: LegacyData, min_squad: int = 11, managers: bool = True) -> RealImportReport:
    """Insert real leagues, clubs, players (+extras, citizenships, external refs, provenance) into ``cat``.
    Ids come from ``world.ids`` so the catalog and the world stay consistent. Clubs with fewer than ``min_squad`` players
    are skipped (cannot field a team)."""
    from ..calendar import day_to_date
    rep = RealImportReport()
    lookup = _assoc_lookup(cat)
    today_year = day_to_date(world.calendar.today).year
    stamp = f"legacy-import:{today_year}"
    by_league: dict = {}
    for lg in legacy.leagues:
        aid = _resolve_country(lg.get("country", ""), lookup)
        if aid is None:
            rep.unmatched_countries.add(lg.get("country", ""))
            continue
        by_league[lg["id"]] = (lg, aid)
    # tiers within a country: explicit second-division names, else ordered by league strength
    per_country: dict = {}
    for lid, (lg, aid) in by_league.items():
        per_country.setdefault(aid, []).append(lid)
    tier = {}
    for aid, lids in per_country.items():
        lids.sort(key=lambda x: (-float(by_league[x][0].get("strength", 50)), x))
        for i, lid in enumerate(lids, start=1):
            tier[lid] = _TIER_NAMES.get(lid, i) if len(lids) > 1 else 1
    # players grouped by club
    squads: dict = {}
    for p in legacy.players:
        squads.setdefault(p.club_slug, []).append(p)
    comp_rows, club_rows, prov, refs = [], [], [], []
    comp_of, club_of = {}, {}
    for c in legacy.clubs:
        if c["league_id"] not in by_league:
            rep.skipped["club_unknown_league"] = rep.skipped.get("club_unknown_league", 0) + 1
            rep.skipped_clubs.append((c["name"], c["league_id"], "league not resolved to an association", len(squads.get(c["id"], []))))
            continue
        if not squads.get(c["id"]):
            rep.skipped["club_without_any_player"] = rep.skipped.get("club_without_any_player", 0) + 1
            rep.skipped_clubs.append((c["name"], c["league_id"], "no player records at all", 0))
            continue
        lg, aid = by_league[c["league_id"]]
        if c["league_id"] not in comp_of:
            cid = int(world.ids.allocate(Kind.COMPETITION))
            comp_of[c["league_id"]] = cid
            comp_rows.append((cid, aid, None, lg["name"], "league", tier[c["league_id"]], float(lg.get("strength", 50)), SOURCE))
            prov.append((cid, "*", SOURCE, stamp, LICENSE, 0.8, lg["id"]))
            rep.countries.add(aid)
        k = int(world.ids.allocate(Kind.CLUB))
        club_of[c["id"]] = (k, aid, comp_of[c["league_id"]], float(lg.get("strength", 50)))
        club_rows.append((k, aid, comp_of[c["league_id"]], c["name"], int(c.get("reputation", 50)), SOURCE))
        prov.append((k, "*", SOURCE, stamp, LICENSE, 0.8, c["id"]))
        tm = _club_tm_id(c)
        if tm:
            refs.append(("transfermarkt", "club", tm, k, "provider-id", 1.0))
    cat.insert_competitions(comp_rows)
    cat.insert_clubs(club_rows)
    rep.leagues, rep.clubs = len(comp_rows), len(club_rows)
    persons, extra, cit, seen_key = [], [], [], {}
    mid_rows = []
    clubs_by_id = {c["id"]: c["name"] for c in legacy.clubs}
    from .generator import _names
    for slug, (k, aid, _comp, strength) in club_of.items():
        p0 = len(persons)
        for p in squads[slug]:
            nat_ids = []
            for nm in p.nationalities:
                a = _resolve_country(nm, lookup)
                if a is not None and a not in nat_ids:
                    nat_ids.append(a)
            if not nat_ids:
                rep.unmatched_nationalities += 1
                rep.unresolved_names.update(p.nationalities)
            if p.birth:
                birth = ymd_to_day(*p.birth)
                est = 0
            else:
                birth = ymd_to_day(today_year - (p.age or 25), 7, 1)
                est = 1
            key = (p.name.lower(), birth, nat_ids[0] if nat_ids else 0)
            if key in seen_key:
                # same name + birth date + nationality under a different TM id: treated as a duplicate; the second id is
                # linked to the first person as a low-confidence candidate and reported for review
                rep.duplicate_key_candidates.append((p.tm_id, seen_key[key][0]))
                refs.append(("transfermarkt-candidate", "person", p.tm_id, seen_key[key][1], "candidate-duplicate", 0.6))
                continue
            pid = int(world.ids.allocate(Kind.PERSON))
            seen_key[key] = (p.tm_id, pid)
            persons.append((pid, p.name, birth, nat_ids[0] if nat_ids else None, "player", p.position or "MID", k, SOURCE))
            age = max(15, today_year - (p.birth[0] if p.birth else today_year - (p.age or 25)))
            ab = estimate_ability(p.market_value, age, strength, 0.0 if p.market_value else float(np.random.default_rng(int(p.tm_id) if p.tm_id.isdigit() else 0).normal(0, 8)))
            extra.append((pid, p.market_value or None, p.contract_end or None, p.height or None, p.foot or None,
                          p.position_detail or None, est, ab, estimate_potential(ab, age),
                          "market value (log) blended with competition strength; no match statistics"))
            for r, a in enumerate(nat_ids):
                cit.append((pid, a, r))
            refs.append(("transfermarkt", "person", p.tm_id, pid, "provider-id", 1.0))
            prov.append((pid, "*", SOURCE, stamp, LICENSE, 0.8, "tm_" + p.tm_id))
            prov.append((pid, "name", SOURCE, stamp, LICENSE, 0.95, ""))
            prov.append((pid, "birth_day", SOURCE, stamp, LICENSE, 0.4 if est else 0.95, "estimated from age" if est else "dateOfBirth"))
            prov.append((pid, "ability", "estimate:market-value" if p.market_value else "estimate:league-prior", stamp, "derived", 0.35 if p.market_value else 0.15, "not a statistic-based rating"))
            if p.market_value:
                prov.append((pid, "market_value", "transfermarkt:" + p.mv_source, stamp, LICENSE, 0.85, "real provider value; the legacy engine's rebalanced value is NOT used"))
            if p.contract_source:
                prov.append((pid, "contract_end", "transfermarkt:" + p.contract_source, stamp, LICENSE, 0.85, ""))
        n_real = len(persons) - p0
        if n_real < min_squad:
            # a real club whose scraped squad is incomplete stays in its league; the gap is filled with labelled synthetic players
            need = min_squad + 5 - n_real
            rep.topped_up_clubs.append((clubs_by_id[slug], n_real, need))
            tn = _names(world.rng.get("worldgen"), need, ())
            for j in range(need):
                pid = int(world.ids.allocate(Kind.PERSON))
                age = int(np.clip(world.rng.get("worldgen").normal(25, 4), 17, 36))
                persons.append((pid, tn[j], ymd_to_day(today_year - age, 7, 1), aid, "player", ("GK", "DEF", "MID", "FWD")[j % 4], k, "synthetic:squad-topup"))
                prov.append((pid, "*", "synthetic:squad-topup", stamp, "generated-internal", 1.0, "fills an incomplete scraped squad"))
        if managers:       # real manager data is not available: synthetic, clearly labelled
            mid = int(world.ids.allocate(Kind.PERSON))
            mid_rows.append((mid, k, aid))
    rng = world.rng.get("worldgen")
    mnames = _names(rng, len(mid_rows), ()) if mid_rows else []
    for (mid, k, aid), mname in zip(mid_rows, mnames):
        age = int(np.clip(rng.normal(48, 7), 32, 72))
        persons.append((mid, mname, ymd_to_day(today_year - age, 7, 1), aid, "staff", "manager", k,
                        "synthetic:manager"))
        prov.append((mid, "*", "synthetic:manager", stamp, "generated-internal", 1.0, "no real manager data"))
    rep.managers_synthetic = len(mid_rows)
    cat.insert_persons(persons)
    cat.insert_person_extra(extra)
    cat.insert_citizenships(cit)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    rep.players = len(extra)
    with cat.conn:
        cat.conn.execute("UPDATE associations SET strength = (SELECT MAX(strength) FROM competitions c WHERE c.assoc_id = associations.id "
                         "AND c.origin = ?) WHERE id IN (SELECT assoc_id FROM competitions WHERE origin = ?)", (SOURCE, SOURCE))
    return rep


def real_country_codes(legacy: LegacyData) -> set:
    """FIFA codes of associations covered by real leagues (resolved without a catalog)."""
    by = {refdata.slug(n): code for _, code, n in refdata.associations_full()}
    out = set()
    for lg in legacy.leagues:
        sl = refdata.slug(lg.get("country", ""))
        sl = _ALIASES.get(sl, sl)
        if sl in by:
            out.add(by[sl])
    return out
