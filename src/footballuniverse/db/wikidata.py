"""Wikidata provider (CC0 data, https://www.wikidata.org/wiki/Wikidata:Licensing) via the public SPARQL endpoint, used the
permitted way: one small query per country, generic User-Agent, >= 3 s between requests, results cached on disk so that world
creation is fully OFFLINE and the import is resumable (a country with a cache file is never queried again).

Query per country (ISO 3166 alpha-3 via property P298): current league memberships of association-football clubs
(P118 without an end qualifier) of leagues located in that country, with league level chain (P2499/P2500), club country,
inception, city, venue, coordinates and English aliases. NOT downloaded: the Wikidata dump, players (see NEXT_SESSION.md).

Rules that protect data quality
* a league's tier comes from the Wikidata level chain (P2499 'league level above'); leagues without a chain (e.g. women's
  leagues, regional groups) are reported, never guessed;
* current membership (no end date) only; historic membership is not a current squad/contract anywhere in this project;
* a club is never merged with an existing club by name alone: same association AND same normalised name AND (when both have
  one) same Wikidata QID.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .openfootball import core, norm
from .. import regulations
from . import refdata
from .importers import _ALIASES

ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "FootballUniverseOfflineSim/0.1 (open-source offline football simulation; local cache)"
MIN_INTERVAL = 3.0
LICENSE = "CC0-1.0 (Wikidata)"
SOURCE = "wikidata"
# ISO alpha-3 (as used by Wikidata P298) -> FIFA association code of the engine reference list. Pilot set; extend as needed.
ISO_TO_FIFA = {"KOR": "KOR", "IDN": "IDN", "CAN": "CAN", "NZL": "NZL", "FJI": "FIJ", "NCL": "NCL", "BLR": "BLR", "EST": "EST",
               "SAU": "KSA", "JPN": "JPN", "AUS": "AUS", "USA": "USA", "MEX": "MEX", "BRA": "BRA", "ARG": "ARG", "URY": "URU",
               "EGY": "EGY", "MAR": "MAR", "ZAF": "RSA", "NGA": "NGA", "CHE": "SUI", "LIE": "LIE"}
_last = [0.0]


def default_dir() -> Path:
    return Path(os.environ.get("FU_WIKIDATA") or Path(__file__).resolve().parents[3] / "data" / "wikidata")


QUERY = """SELECT ?club ?clubLabel ?league ?leagueLabel ?above ?below ?clubCountry ?clubCountryLabel ?inception ?cityLabel ?venueLabel ?coord ?alias WHERE {
  ?country wdt:P298 "%(iso)s".
  ?league wdt:P17 ?country.
  ?club wdt:P31 wd:Q476028; p:P118 ?st. ?st ps:P118 ?league. FILTER NOT EXISTS { ?st pq:P582 ?end }
  OPTIONAL { ?league wdt:P2499 ?above } OPTIONAL { ?league wdt:P2500 ?below }
  OPTIONAL { ?club wdt:P17 ?clubCountry } OPTIONAL { ?club wdt:P571 ?inception }
  OPTIONAL { ?club wdt:P159 ?city } OPTIONAL { ?club wdt:P115 ?venue } OPTIONAL { ?club wdt:P625 ?coord }
  OPTIONAL { ?club skos:altLabel ?alias FILTER(LANG(?alias) = "en") }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 6000"""


def fetch_country(iso: str, cache_dir=None, refresh: bool = False) -> dict:
    """Return the cached result for a country, querying Wikidata (politely) only when there is no cache."""
    d = Path(cache_dir) if cache_dir else default_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"clubs_{iso}.json"
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    wait = MIN_INTERVAL - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    p = subprocess.run(["curl", "-s", "-m", "90", "-A", USER_AGENT, "-H", "Accept: application/sparql-results+json",
                        "--data-urlencode", "query=" + QUERY % {"iso": iso}, ENDPOINT], capture_output=True, text=True, encoding="utf-8")
    _last[0] = time.time()
    try:
        rows = json.loads(p.stdout)["results"]["bindings"]
    except (ValueError, KeyError) as e:
        raise RuntimeError(f"Wikidata query for {iso} failed ({e}); nothing cached") from e
    out = {"iso": iso, "retrieved": time.strftime("%Y-%m-%d"), "source": "https://query.wikidata.org/sparql", "licence": LICENSE,
           "rows": [{k: v["value"] for k, v in r.items()} for r in rows]}
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


MAX_TEAMS = 24


def _slug_name(name: str | None) -> str:
    s = refdata.slug(name or "")
    return _ALIASES.get(s, s)


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


@dataclass
class Division:
    league_qid: str
    name: str
    tier: int | None = None
    above: str | None = None
    below: str | None = None
    clubs: dict = field(default_factory=dict)         # club qid -> info


def parse(data: dict) -> dict:
    """Group cached rows into leagues with clubs; compute tiers from the level chain."""
    leagues: dict = {}
    for r in data["rows"]:
        L = leagues.setdefault(qid(r["league"]), Division(qid(r["league"]), r.get("leagueLabel", "")))
        if r.get("above"):
            L.above = qid(r["above"])
        c = L.clubs.setdefault(qid(r["club"]), {"qid": qid(r["club"]), "name": r.get("clubLabel", ""), "aliases": set(), "country": qid(r["clubCountry"]) if r.get("clubCountry") else None,
                                                "country_label": r.get("clubCountryLabel"), "inception": (r.get("inception") or "")[:10] or None,
                                                "city": r.get("cityLabel"), "venue": r.get("venueLabel"), "coord": r.get("coord")})
        if r.get("alias"):
            c["aliases"].add(r["alias"])
        if r.get("below"):
            L.below = qid(r["below"])

    def depth(q: str, seen=()) -> int | None:
        L = leagues.get(q)
        if L is None or q in seen:
            return None
        if L.above is None:
            return 1 if L.below else None       # a top league must be linked downwards, else it is not a chain member
        d = depth(L.above, seen + (q,))
        return None if d is None else d + 1
    for q, L in leagues.items():
        L.tier = depth(q)
    return leagues


@dataclass
class ImportReport:
    countries: dict = field(default_factory=dict)
    divisions: int = 0
    clubs: int = 0
    matched_existing: int = 0
    cross_registered: int = 0
    unchained_leagues: list = field(default_factory=list)
    skipped_large: list = field(default_factory=list)
    skipped_no_national_league: list = field(default_factory=list)
    synthetic_squad_players: int = 0

    def as_dict(self) -> dict:
        return {"countries": self.countries, "divisions": self.divisions, "clubs": self.clubs, "matched_existing_clubs": self.matched_existing,
                "clubs_registered_with_other_association": self.cross_registered, "unchained_leagues": self.unchained_leagues, "skipped_too_large_for_one_table": self.skipped_large, "skipped_no_national_league": self.skipped_no_national_league,
                "synthetic_squad_players": self.synthetic_squad_players, "licence": LICENSE}


def import_into_catalog(world, cat, cache_dir=None, online: bool = False, isos=None) -> ImportReport:
    """Add divisions/clubs missing from the catalog from CACHED country files (``online`` allows fetching missing ones)."""
    from ..ids import Kind
    from .registry import make_squad
    rep = ImportReport()
    d = Path(cache_dir) if cache_dir else default_dir()
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    strength = {r[0]: r[1] for r in cat.conn.execute("SELECT id, strength FROM associations")}
    have_tiers: dict = {}
    for aid, tier in cat.conn.execute("SELECT assoc_id, tier FROM competitions WHERE kind = 'league'"):
        have_tiers.setdefault(aid, set()).add(tier)
    existing = {(aid, core(nm)) for aid, nm in cat.conn.execute("SELECT assoc_id, name FROM clubs")}
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    no_league = regulations.codes_without_national_league()
    cross_codes = {e["code"] for e in regulations.load()["entries"] if e.get("registered_clubs") or e.get("cross_pyramid_qualification")}
    by_name = {_slug_name(n): code for _, code, n in refdata.associations_full()}
    comp_rows, club_rows, persons, prov, refs = [], [], [], [], []
    for iso in (isos or sorted(ISO_TO_FIFA)):
        f = d / f"clubs_{iso}.json"
        if not f.exists() and not online:
            continue
        data = fetch_country(iso, d)
        code = ISO_TO_FIFA[iso]
        aid = code_id.get(code)
        leagues = parse(data)
        stat = rep.countries.setdefault(code, {"retrieved": data["retrieved"], "divisions": 0, "clubs": 0})
        if aid is None:
            continue
        if code in no_league:                       # e.g. LIE: the leagues found for it belong to the host pyramid (queried under SUI)
            rep.skipped_no_national_league.append(code)
            continue
        have = set(have_tiers.get(aid, set()))
        for L in sorted(leagues.values(), key=lambda x: (x.tier or 99, x.name)):
            if L.tier is None:
                rep.unchained_leagues.append((code, L.name, len(L.clubs)))
                continue
            if len(L.clubs) > MAX_TEAMS:
                rep.skipped_large.append((code, L.name, len(L.clubs)))      # regional groups / multi-group tiers are not modelled yet
                continue
            if L.tier in have or len(L.clubs) < 6 or (L.tier > 1 and (L.tier - 1) not in have):
                continue
            cid = int(world.ids.allocate(Kind.COMPETITION))
            comp_rows.append((cid, aid, None, L.name, "league", L.tier, float(max(1.0, strength.get(aid, 40) - 9 * (L.tier - 1))), f"{SOURCE}:{data['retrieved']}"))
            prov.append((cid, "*", f"{SOURCE}:{L.league_qid}", f"retrieved:{data['retrieved']}", LICENSE, 0.7, "league level chain from Wikidata (P2499); game format NOT taken from this source"))
            have.add(L.tier); have_tiers.setdefault(aid, set()).add(L.tier)
            rep.divisions += 1; stat["divisions"] += 1
            clubs = sorted(L.clubs.values(), key=lambda c: c["name"])
            for rank, c in enumerate(clubs):
                key = core(c["name"])
                if (aid, key) in existing:
                    rep.matched_existing += 1
                    continue
                existing.add((aid, key))
                reg_aid = aid
                other = by_name.get(_slug_name(c.get("country_label")))
                if other and other != code and other in cross_codes and code_id.get(other):
                    reg_aid = code_id[other]                # registered with another association than the pyramid owner (LIE clubs in SUI)
                    rep.cross_registered += 1
                k = int(world.ids.allocate(Kind.CLUB))
                rep_val = int(round(max(5.0, min(85.0, strength.get(aid, 40) - 9 * (L.tier - 1) + 4 - 8 * rank / max(1, len(clubs) - 1)))))
                club_rows.append((k, reg_aid, cid, c["name"], rep_val, f"{SOURCE}:{data['retrieved']}"))
                note = "; ".join(x for x in (f"city {c['city']}" if c["city"] else "", f"venue {c['venue']}" if c["venue"] else "",
                                             f"inception {c['inception']}" if c["inception"] else "") if x) or "no extra facts"
                prov.append((k, "*", f"{SOURCE}:{c['qid']}", f"retrieved:{data['retrieved']}", LICENSE, 0.7,
                             f"current member of {L.name} (Wikidata P118 without end date); {note}; reputation = labelled spread, not a rating"))
                refs.append((SOURCE, "club", c["qid"], k, "qid", 1.0))
                make_squad(world, rng, k, aid, aid, today, persons, prov, "synthetic:wikidata-club-squad", "real club, real squad unknown: synthetic squad")
                rep.clubs += 1; stat["clubs"] += 1
    cat.insert_competitions(comp_rows)
    cat.insert_clubs(club_rows)
    cat.insert_persons(persons)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    rep.synthetic_squad_players = sum(1 for p in persons if p[4] == "player")
    return rep




def covered_codes(cache_dir=None) -> set:
    """Association codes whose cached Wikidata data yields a playable top division (used to avoid synthetic clones in hybrid mode)."""
    d = Path(cache_dir) if cache_dir else default_dir()
    out = set()
    no_league = regulations.codes_without_national_league()
    for iso, code in ISO_TO_FIFA.items():
        f = d / f"clubs_{iso}.json"
        if code in no_league or not f.exists():
            continue
        if any(L.tier == 1 and 6 <= len(L.clubs) <= MAX_TEAMS for L in parse(json.loads(f.read_text(encoding="utf-8"))).values()):
            out.add(code)
    return out
