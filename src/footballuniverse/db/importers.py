"""Importers into the catalog: reference data, the legacy generated dataset (read-only), and custom database packs.

Legacy data is Transfermarkt-derived with unresolved redistribution rights: it is read from a local path, never copied
into the repository (``data/`` is git-ignored) and marked ``legacy:transfermarkt-derived`` / licence ``unverified``.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..calendar import ymd_to_day
from ..ids import Kind
from ..state import World
from . import refdata
from .catalog import Catalog
from .model import Provenance

LEGACY_SOURCE = "legacy:transfermarkt-derived"
_ALIASES = {"hongkong": "hong-kong", "turks-and-caicosinseln": "turks-and-caicos-islands", "south-korea": "korea-republic", "korea-south": "korea-republic", "north-korea": "dpr-korea", "iran": "ir-iran", "turkey": "turkiye",
            "ivory-coast": "cote-d-ivoire", "dr-congo": "congo-dr", "cape-verde": "cabo-verde", "gambia": "the-gambia",
            "united-states": "usa", "kyrgyzstan": "kyrgyz-republic", "macau": "macau-china", "china": "china-pr",
            "st-kitts-and-nevis": "st-kitts-and-nevis", "saint-lucia": "st-lucia", "curacao": "curacao",
            "united-states-of-america": "usa", "czech-republic": "czechia", "bosnia-herzegovina": "bosnia-and-herzegovina",
            "ireland": "republic-of-ireland", "sao-tome-and-principe": "sao-tome-and-principe",
            "saint-vincent-and-the-grenadines": "st-vincent-grenadines", "saint-kitts-and-nevis": "st-kitts-and-nevis",
            "usa": "usa", "macao": "macau-china", "st-kitts-nevis": "st-kitts-and-nevis"}
_OLD_ALIASES = {"usa": "united-states", "united-states-of-america": "united-states", "czech-republic": "czechia",
            "korea-south": "south-korea", "south-korea": "south-korea", "ivory-coast": "ivory-coast",
            "cote-d-ivoire": "ivory-coast", "bosnia-herzegovina": "bosnia-and-herzegovina", "turkiye": "turkey",
            "china": "china-pr", "republic-of-ireland": "republic-of-ireland", "ireland": "republic-of-ireland",
            "north-macedonia": "north-macedonia", "dr-congo": "dr-congo", "cape-verde": "cape-verde"}


class ImportReport:
    def __init__(self):
        self.added = {"competitions": 0, "clubs": 0, "persons": 0}
        self.skipped: list = []
        self.unmatched_countries: set = set()

    def as_dict(self) -> dict:
        return {"added": self.added, "skipped": len(self.skipped), "unmatched_countries": sorted(self.unmatched_countries)}


def insert_reference(world: World, cat: Catalog) -> dict:
    """Insert the six confederations and 211 associations with ids from the world's allocator (fixed order)."""
    conf = {c: int(world.ids.allocate(Kind.CONFEDERATION)) for c, _ in refdata.CONFEDERATIONS}
    cat.insert_confederations([(conf[c], c, n) for c, n in refdata.CONFEDERATIONS])
    assocs = refdata.associations_full()
    ids = world.ids.allocate_many(Kind.ASSOCIATION, len(assocs))
    cat.insert_associations([(int(ids[i]), conf[assocs[i][0]], assocs[i][1], assocs[i][2], 'member', 50.0)
                             for i in range(len(assocs))])
    return {refdata.slug(assocs[i][2]): int(ids[i]) for i in range(len(assocs))}


def _assoc_lookup(cat: Catalog) -> dict:
    return {refdata.slug(n): i for i, n in cat.conn.execute("SELECT id, name FROM associations")}


def _resolve_country(name: str, lookup: dict):
    s = refdata.slug(name)
    s = _ALIASES.get(s, s)
    return lookup.get(s)


def import_legacy_generated(world: World, cat: Catalog, legacy_dir, today_year: int = 2026,
                            max_players: int | None = None) -> ImportReport:
    """Import ``clubs/leagues/players.generated.json`` of the legacy project as raw material (read-only)."""
    d = Path(legacy_dir)
    leagues = json.loads((d / "leagues.generated.json").read_text(encoding="utf-8"))
    clubs = json.loads((d / "clubs.generated.json").read_text(encoding="utf-8"))
    players = json.loads((d / "players.generated.json").read_text(encoding="utf-8"))
    lookup = _assoc_lookup(cat)
    rep = ImportReport()
    stamp = f"legacy-import:{d.name}"
    comp_map, club_map = {}, {}
    comp_rows, club_rows, prov, refs = [], [], [], []
    for lg in leagues:
        aid = _resolve_country(lg.get("country", ""), lookup)
        if aid is None:
            rep.unmatched_countries.add(lg.get("country", ""))
            rep.skipped.append(("league", lg["id"]))
            continue
        cid = int(world.ids.allocate(Kind.COMPETITION))
        comp_map[lg["id"]] = (cid, aid)
        comp_rows.append((cid, aid, None, lg["name"], "league", 1, float(lg.get("strength", 50)), LEGACY_SOURCE))
        prov.append((cid, "*", LEGACY_SOURCE, stamp, "unverified", 0.8, lg["id"]))
    cat.insert_competitions(comp_rows)
    seen_club = set()
    for c in clubs:
        if c["league_id"] not in comp_map:
            rep.skipped.append(("club", c["id"]))
            continue
        comp_id, aid = comp_map[c["league_id"]]
        key = (aid, c["name"])
        if key in seen_club:
            rep.skipped.append(("club-duplicate", c["id"]))
            continue
        seen_club.add(key)
        cid = int(world.ids.allocate(Kind.CLUB))
        club_map[c["id"]] = (cid, aid)
        club_rows.append((cid, aid, comp_id, c["name"], int(c.get("reputation", 50)), LEGACY_SOURCE))
        prov.append((cid, "*", LEGACY_SOURCE, stamp, "unverified", 0.8, c["id"]))
    cat.insert_clubs(club_rows)
    person_rows, seen_ext, seen_key = [], set(), set()
    for i, p in enumerate(players):
        if max_players is not None and i >= max_players:
            break
        if p["id"] in seen_ext or p.get("club_id") not in club_map:
            rep.skipped.append(("player", p["id"]))
            continue
        nat = _resolve_country(p.get("nationality", ""), lookup)
        if nat is None:
            rep.unmatched_countries.add(p.get("nationality", ""))
        birth = ymd_to_day(today_year - int(p.get("age", 25)), 7, 1)      # age only -> estimated birth date
        club_id, _ = club_map[p["club_id"]]
        key = (p["name"], birth, nat, "player")
        if key in seen_key:
            rep.skipped.append(("player-duplicate-key", p["id"]))
            continue
        seen_ext.add(p["id"]); seen_key.add(key)
        pid = int(world.ids.allocate(Kind.PERSON))
        person_rows.append((pid, p["name"], birth, nat, "player", p.get("position", "MID"), club_id, LEGACY_SOURCE))
        prov.append((pid, "*", LEGACY_SOURCE, stamp, "unverified", 0.8, p["id"]))
        prov.append((pid, "birth_day", LEGACY_SOURCE, stamp, "unverified", 0.4, "estimated from age"))
        if p["id"].startswith("tm_"):
            refs.append(("transfermarkt", "person", p["id"][3:], pid, "provider-id", 1.0))
    cat.insert_persons(person_rows)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    rep.added = {"competitions": len(comp_rows), "clubs": len(club_rows), "persons": len(person_rows)}
    return rep


class PackError(ValueError):
    pass


def import_custom_pack(world: World, cat: Catalog, pack: dict) -> ImportReport:
    """Custom database support: a JSON pack with ``pack{name,version,license}``, ``clubs`` and ``players``.
    Validates everything first; on any error nothing is imported."""
    meta = pack.get("pack") or {}
    name = str(meta.get("name", "")).strip()
    if not name:
        raise PackError("pack.name required")
    source = f"custom:{name}"
    lookup = _assoc_lookup(cat)
    errors, clubs, players = [], pack.get("clubs", []), pack.get("players", [])
    club_names = set()
    for c in clubs:
        if _resolve_country(c.get("association", ""), lookup) is None:
            errors.append(f"club {c.get('name')!r}: unknown association {c.get('association')!r}")
        k = (c.get("association"), c.get("name"))
        if k in club_names:
            errors.append(f"duplicate club {k}")
        club_names.add(k)
    seen = set()
    for p in players:
        if (p.get("association"), p.get("club")) not in club_names:
            errors.append(f"player {p.get('name')!r}: unknown club {p.get('club')!r}")
        try:
            y, m, dd = (int(x) for x in p["birth"].split("-"))
            ymd_to_day(y, m, dd)
        except Exception:
            errors.append(f"player {p.get('name')!r}: bad birth date")
        k = (p.get("name"), p.get("birth"), p.get("nation"))
        if k in seen:
            errors.append(f"duplicate player {k}")
        seen.add(k)
        if _resolve_country(p.get("nation", ""), lookup) is None:
            errors.append(f"player {p.get('name')!r}: unknown nation {p.get('nation')!r}")
    if errors:
        raise PackError("; ".join(errors[:20]))
    stamp, lic = meta.get("version", ""), meta.get("license", "unverified")
    club_ids, rows, prov = {}, [], []
    for c in clubs:
        aid = _resolve_country(c["association"], lookup)
        cid = int(world.ids.allocate(Kind.CLUB))
        club_ids[(c["association"], c["name"])] = cid
        rows.append((cid, aid, None, c["name"], int(c.get("reputation", 50)), source))
        prov.append((cid, "*", source, stamp, lic, 1.0, ""))
    cat.insert_clubs(rows)
    prow = []
    for p in players:
        y, m, dd = (int(x) for x in p["birth"].split("-"))
        pid = int(world.ids.allocate(Kind.PERSON))
        prow.append((pid, p["name"], ymd_to_day(y, m, dd), _resolve_country(p["nation"], lookup), "player",
                     p.get("position", "MID"), club_ids[(p["association"], p["club"])], source))
        prov.append((pid, "*", source, stamp, lic, 1.0, ""))
    cat.insert_persons(prow)
    cat.insert_provenance(prov)
    rep = ImportReport()
    rep.added = {"competitions": 0, "clubs": len(rows), "persons": len(prow)}
    return rep
