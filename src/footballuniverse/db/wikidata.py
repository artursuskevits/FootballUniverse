"""Wikidata provider (CC0 data, https://www.wikidata.org/wiki/Wikidata:Licensing) via the public SPARQL endpoint, used the
permitted way: one small query per country, generic User-Agent, >= 3 s between requests, results cached on disk so that world
creation is fully OFFLINE and the import is resumable (a country with a cache file is never queried again).

SEASON-AWARE (schema 2): the query reads *league season* items (P3450 'sports season of league', P580/P582 dates) and their
participants (P1923). A division of the world is the participant list of ONE season - the latest season that has started on the
world start date - never a union of seasons and never 'current P118 membership' (that property is stale: it made J1 League 25 clubs,
the 2025 season has 20). Participants of different seasons are never mixed into one championship.

Rules that protect data quality
* a league's tier comes from the Wikidata level chain (P2499/P2500), propagated in BOTH directions; leagues without any chain are
  reported with a reason (women's, youth, cup/other, unchained) - a tier is never guessed;
* clubs with a dissolution date (P576) on or before the world start are 'dissolved' (historical) and not imported; reserve teams
  (II / B / U21 ...) are teams of their organisation, not clubs; both are counted in the report;
* Wikidata gives participants but NO format. A DATED season table of any size is simulated: as one table when its double round
  robin fits the association's season window, otherwise in the fewest groups that fit (labelled SYNTHETIC "format UNKNOWN") -
  D-043, D-047. An UNDATED membership list (P118) above UNSTRUCTURED_TABLE_MAX stays out as a data-quality problem (stale entries
  likely); that is the only remaining use of the 24. Parallel regional leagues of one level are separate divisions;
* a club is never merged with an existing club by name alone: same association AND same normalised name.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .openfootball import core, is_reserve, norm
from .. import regulations
from . import refdata
from .importers import _ALIASES

ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "FootballUniverseOfflineSim/0.1 (open-source offline football simulation; local cache)"
MIN_INTERVAL = 3.0
from .. import schedule

LICENSE = "CC0-1.0 (Wikidata)"
SOURCE = "wikidata"
SCHEMA = 2
SINCE = "2023-01-01"                 # seasons older than this are not downloaded
UNSTRUCTURED_TABLE_MAX = 24          # data-quality heuristic for UNDATED membership lists only (module doc); NOT an engine or group limit
ENGINE_MAX_LEAGUE_SIZE = UNSTRUCTURED_TABLE_MAX   # deprecated alias kept for older scripts
MIN_LEAGUE_SIZE = 6
ROOT_MIN_SHARED = 0.30               # D-047: share of clubs a Wikidata chain root needs with a top division known from another source
_DATA = Path(__file__).resolve().parents[1] / "data" / "iso_fifa.json"
ISO_TO_FIFA = json.loads(_DATA.read_text(encoding="utf-8"))["map"]
_NOT_MENS_LEAGUE = re.compile(r"women|femenil|feminin|femenin|frauen|ladies|girls|\bw[- ]?league|youth|junior|\bu-?\d\d|reserve|futsal|beach|veteran|senior", re.I)
_OTHER_SPORT = re.compile(r"basket|b[aá]squet|volei|voley|volley|handball|balonmano|hockey|rugby|beach soccer|water ?polo|baseball|b[eé]isbol|cricket|netball|kabaddi|e-?sports|f[uú]tbol sala|calcio a 5|corfball|bandy", re.I)
_MOJIBAKE = re.compile("[ÃÂÐÑØÙ][\x80-\xbf]|â€")
_CUP = re.compile(r"\bcup\b|copa|coupe|pokal|trophy|super ?cup|champions league|play-?offs?\b|all japan|football championship", re.I)


def default_dir() -> Path:
    return Path(os.environ.get("FU_WIKIDATA") or Path(__file__).resolve().parents[3] / "data" / "wikidata")


QUERY = """SELECT ?league ?leagueLabel ?above ?below ?season ?seasonLabel ?start ?end ?club ?clubLabel ?clubCountry ?clubCountryLabel ?inception ?dissolved ?cityLabel ?venueLabel WHERE {
  ?country wdt:P298 "%(iso)s".
  ?league wdt:P17 ?country.
  ?season wdt:P3450 ?league; wdt:P580 ?start; wdt:P1923 ?club.
  FILTER(?start >= "%(since)sT00:00:00Z"^^xsd:dateTime)
  ?club wdt:P31/wdt:P279* wd:Q476028.
  OPTIONAL { ?season wdt:P582 ?end }
  OPTIONAL { ?league wdt:P2499 ?above } OPTIONAL { ?league wdt:P2500 ?below }
  OPTIONAL { ?club wdt:P17 ?clubCountry } OPTIONAL { ?club wdt:P571 ?inception } OPTIONAL { ?club wdt:P576 ?dissolved }
  OPTIONAL { ?club wdt:P159 ?city } OPTIONAL { ?club wdt:P115 ?venue }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 30000"""


QUERY_MEMBERSHIP = """SELECT ?club ?clubLabel ?league ?leagueLabel ?above ?below ?clubCountry ?clubCountryLabel ?inception ?dissolved ?cityLabel ?venueLabel WHERE {
  ?country wdt:P298 "%(iso)s".
  ?league wdt:P17 ?country.
  ?club wdt:P31/wdt:P279* wd:Q476028; p:P118 ?st. ?st ps:P118 ?league. FILTER NOT EXISTS { ?st pq:P582 ?end }
  FILTER NOT EXISTS { ?league wdt:P641 ?sport. FILTER(?sport != wd:Q2736) }
  OPTIONAL { ?league wdt:P2499 ?above } OPTIONAL { ?league wdt:P2500 ?below }
  OPTIONAL { ?club wdt:P17 ?clubCountry } OPTIONAL { ?club wdt:P571 ?inception } OPTIONAL { ?club wdt:P576 ?dissolved }
  OPTIONAL { ?club wdt:P159 ?city } OPTIONAL { ?club wdt:P115 ?venue }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 30000"""


def fetch_country(iso: str, cache_dir=None, refresh: bool = False, kind: str = "seasons") -> dict:
    """Return the cached result for a country, querying Wikidata (politely) only when there is no cache. A failed or empty
    response is never cached as success (empty results are cached only as an explicit 'no season data' record)."""
    d = Path(cache_dir) if cache_dir else default_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / (f"seasons_{iso}.json" if kind == "seasons" else f"clubs_{iso}.json")
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    from . import net
    last_err = None
    restricted = False
    for attempt in range(4):
        # a country too large for one query (USA: thousands of amateur leagues) is retried once restricted to leagues WITH a level chain;
        # the restriction is recorded in the cache file, so a reader knows lower/unchained leagues are not covered.
        # Network goes through the shared FDS limiter (db/net.py): a refusal (403/429/503/CAPTCHA) raises AccessRefused and is never
        # retried; only transient failures (timeouts, 5xx, unreadable bodies) are tried again, each attempt taking a new slot.
        qtext = QUERY if kind == "seasons" else QUERY_MEMBERSHIP
        if attempt == 3 and kind != "seasons":
            qtext = qtext.replace("?league wdt:P17 ?country.", "?league wdt:P17 ?country. FILTER EXISTS { ?league wdt:P2499|wdt:P2500 ?chain }")
            restricted = True
        try:
            body = net.fetch("wikidata", ENDPOINT, form={"query": qtext % {"iso": iso, "since": SINCE}},
                             headers={"Accept": "application/sparql-results+json"}, user_agent=USER_AGENT)
            rows = json.loads(body)["results"]["bindings"]
            break
        except net.Transient as e:
            last_err = e
        except (ValueError, KeyError) as e:
            last_err = e
    else:
        raise RuntimeError(f"Wikidata query for {iso} failed after 4 attempts ({last_err}); nothing cached")
    out = {"schema": SCHEMA if kind == "seasons" else 1, "kind": kind, "iso": iso, "retrieved": time.strftime("%Y-%m-%d"), "source": "https://query.wikidata.org/sparql", "licence": LICENSE,
           "since": SINCE, "restricted_to_chained_leagues": restricted, "truncated": len(rows) >= 30000, "rows": [{k: v["value"] for k, v in r.items()} for r in rows]}
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def make_squad_manager_name(rng) -> str:
    from .generator import _names
    return _names(rng, 1, ())[0]


def _slug_name(name: str | None) -> str:
    s = refdata.slug(name or "")
    return _ALIASES.get(s, s)




def repair_text(v: str) -> str:
    """Undo UTF-8 text that was decoded as cp1252/latin-1 (mojibake such as 'DivisiÃ³n'); unchanged when it does not round-trip."""
    for _ in range(2):
        if not _MOJIBAKE.search(v):
            break
        for enc in ("cp1252", "latin-1"):
            try:
                v = v.encode(enc).decode("utf-8")
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
        else:
            break
    return v


def clean_rows(rows: list, stats: dict | None = None) -> list:
    """Repair mojibake in every text value. A label with LOST characters (U+FFFD) takes the clean label of the same entity from
    another row when there is one; otherwise it is kept and counted (the country needs a re-fetch)."""
    st = stats if stats is not None else {}
    good: dict = {}
    out = []
    for r in rows:
        n = {}
        for k, v in r.items():
            if isinstance(v, str) and not v.startswith("http"):
                f = repair_text(v)
                if f != v:
                    st["labels_repaired"] = st.get("labels_repaired", 0) + 1
                v = f
            n[k] = v
        for ent in ("club", "league", "season", "clubCountry"):
            lab = n.get(ent + "Label")
            if n.get(ent) and lab and "\ufffd" not in lab:
                good[n[ent]] = lab
        out.append(n)
    for n in out:
        for ent in ("club", "league", "season", "clubCountry"):
            lab = n.get(ent + "Label")
            if lab and "\ufffd" in lab:
                if n.get(ent) in good:
                    n[ent + "Label"] = good[n[ent]]
                    st["lost_characters_restored_from_other_row"] = st.get("lost_characters_restored_from_other_row", 0) + 1
                else:
                    st["labels_with_lost_characters"] = st.get("labels_with_lost_characters", 0) + 1
    return out


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


@dataclass
class Season:
    qid: str
    label: str
    start: str                                        # ISO date
    end: str | None
    clubs: dict = field(default_factory=dict)         # club qid -> info


@dataclass
class Division:
    league_qid: str
    name: str
    tier: int | None = None
    above: str | None = None
    below: str | None = None
    seasons: dict = field(default_factory=dict)       # season qid -> Season
    excluded: str | None = None                       # reason when the competition is not a men's football league (never tiered)
    chain_note: str | None = None                     # why a league with a level chain still has no tier

    def season_as_of(self, as_of: str, max_age_days: int = 640):
        """The participant list of ONE season: the latest that has started on `as_of` (never a union of seasons).
        Returns (season, stale_reason) - a season that began more than `max_age_days` before `as_of` is stale (no newer data)."""
        started = [s for s in self.seasons.values() if s.start <= as_of or s.qid == "membership"]      # undated membership is a snapshot of "now"
        if not started:
            return None, "no season has started by the world start date"
        s = max(started, key=lambda x: (x.start, len(x.clubs)))
        age = 0 if s.qid == "membership" else (date.fromisoformat(as_of) - date.fromisoformat(s.start)).days
        return s, (f"latest season in Wikidata ({s.label}) began {age} days before the world start" if age > max_age_days else None)


def classify_unplaced(name: str) -> str:
    if _OTHER_SPORT.search(name):
        return "competition of another sport (multi-sport club membership); not football"
    if _NOT_MENS_LEAGUE.search(name):
        return "women's / youth / reserve / futsal competition (not modelled as a men's division)"
    if _CUP.search(name):
        return "cup or other knockout competition (not a league division)"
    return "league without a level chain (P2499/P2500) in Wikidata: place in the pyramid unknown"


def parse(data: dict, membership: dict | None = None, stats: dict | None = None) -> dict:
    """Season data first. Leagues for which Wikidata has NO season participants (e.g. K League 1) fall back to the undated current
    P118 membership of ``membership`` - as one pseudo-season labelled so, trusted only when its size is plausible (see import)."""
    data = dict(data, rows=clean_rows(data["rows"], stats))
    leagues = _parse_rows(data)
    if membership:
        membership = dict(membership, rows=clean_rows(membership["rows"], stats))
        for q, M in _parse_membership(membership).items():
            L = leagues.get(q)
            if L is None:
                leagues[q] = M
            else:
                if not any(len(x.clubs) >= MIN_LEAGUE_SIZE for x in L.seasons.values()):
                    L.seasons.update(M.seasons)
                L.above = L.above or M.above
                L.below = L.below or M.below
    for L in leagues.values():
        if _OTHER_SPORT.search(L.name) or _NOT_MENS_LEAGUE.search(L.name):
            L.excluded = classify_unplaced(L.name)                 # kept out BEFORE tiering: a basketball chain must never claim a football tier
    _assign_tiers(leagues)
    return leagues


def _parse_membership(data: dict) -> dict:
    out: dict = {}
    for r in data["rows"]:
        L = out.setdefault(qid(r["league"]), Division(qid(r["league"]), r.get("leagueLabel", "")))
        L.above = qid(r["above"]) if r.get("above") else L.above
        L.below = qid(r["below"]) if r.get("below") else L.below
        S = L.seasons.setdefault("membership", Season("membership", "current P118 membership (undated, not season-verified)", data["retrieved"], None))
        S.clubs.setdefault(qid(r["club"]), {"qid": qid(r["club"]), "name": r.get("clubLabel", ""), "country": qid(r["clubCountry"]) if r.get("clubCountry") else None,
                                            "country_label": r.get("clubCountryLabel"), "inception": (r.get("inception") or "")[:10] or None,
                                            "dissolved": (r.get("dissolved") or "")[:10] or None, "city": r.get("cityLabel"), "venue": r.get("venueLabel")})
    return out


def _parse_rows(data: dict) -> dict:
    """Group cached rows into leagues -> seasons -> participants; compute tiers from the level chain in both directions."""
    leagues: dict = {}
    for r in data["rows"]:
        L = leagues.setdefault(qid(r["league"]), Division(qid(r["league"]), r.get("leagueLabel", "")))
        if r.get("above"):
            L.above = qid(r["above"])
        if r.get("below"):
            L.below = qid(r["below"])
        sq = qid(r["season"])
        S = L.seasons.setdefault(sq, Season(sq, r.get("seasonLabel", sq), r["start"][:10], (r.get("end") or "")[:10] or None))
        c = S.clubs.setdefault(qid(r["club"]), {"qid": qid(r["club"]), "name": r.get("clubLabel", ""), "country": qid(r["clubCountry"]) if r.get("clubCountry") else None,
                                                "country_label": r.get("clubCountryLabel"), "inception": (r.get("inception") or "")[:10] or None,
                                                "dissolved": (r.get("dissolved") or "")[:10] or None, "city": r.get("cityLabel"), "venue": r.get("venueLabel")})
    return leagues


def _assign_tiers(leagues: dict) -> None:
    # tiers: top = no league above but a league declared below (or referenced as 'above' by another); then propagate down (above known) and up (below known) to a fixed point
    referenced = {L.above for L in leagues.values() if L.above}            # a league that another league lists as 'above' it
    leagues = {q: L for q, L in leagues.items() if not L.excluded}
    roots = [q for q, L in leagues.items() if L.above is None and (L.below or q in referenced)]

    def chain(root: str) -> dict:
        tiers = {root: 1}
        changed = True
        while changed:
            changed = False
            for q, L in leagues.items():
                if q in tiers:
                    continue
                if L.above in tiers:
                    tiers[q] = tiers[L.above] + 1; changed = True
                elif L.below in tiers and tiers[L.below] > 1:
                    tiers[q] = tiers[L.below] - 1; changed = True
        return tiers

    # ONE national chain per country. Regional leagues often lack P2499 ("above") and would otherwise all look like tier 1
    # (Japan: Kanto, Kyushu... next to J1). The national root is the one with real season data, then the longest chain;
    # the other roots and everything hanging only from them stay UNPLACED (never a guessed tier).
    chains = {r: chain(r) for r in roots}

    def score(r):
        L = leagues[r]
        real = any(s.qid != "membership" for s in L.seasons.values())
        return (real, len(chains[r]), max((len(s.clubs) for s in L.seasons.values()), default=0))
    main = max(roots, key=score) if roots else None
    tiers = chains.get(main, {})
    for q, L in leagues.items():
        L.tier = tiers.get(q)
        if L.tier is None and any(q in c for r, c in chains.items() if r != main):
            L.chain_note = (f"level chain not linked to the national top division ({leagues[main].name}): place in the pyramid unknown "
                            f"(Wikidata lacks P2499/P2500 between them)") if main else None


@dataclass
class ImportReport:
    countries: dict = field(default_factory=dict)
    divisions: int = 0
    clubs: int = 0
    matched_existing: int = 0
    matched_by_transfermarkt_id: list = field(default_factory=list)  # (code, name, qid, tm id): same club by id, not created twice (D-051)
    cross_registered: int = 0
    unplaced_leagues: list = field(default_factory=list)       # (code, name, clubs, reason)
    multi_group_divisions: list = field(default_factory=list)  # (code, name, tier, participants): too large for one table, clubs imported without a division
    calendar_infeasible: list = field(default_factory=list)    # (code, name, tier, participants): default format does not fit the season window
    regional_groups: list = field(default_factory=list)        # (code, name, tier, participants): parallel leagues of one level that could NOT be simulated
    regional_groups_simulated: list = field(default_factory=list)  # (code, name, tier, participants, region): parallel division of a level (C pyramids)
    large_tables_simulated: list = field(default_factory=list)     # (code, name, tier, participants, groups): dated table > UNSTRUCTURED_TABLE_MAX
    formats: dict = field(default_factory=dict)                    # comp id -> labelled SYNTHETIC format (groups inferred from size)
    club_regions: dict = field(default_factory=dict)               # club id -> region code of its regional division
    stale_leagues: list = field(default_factory=list)
    duplicate_tier_candidates: list = field(default_factory=list)
    dissolved_clubs: int = 0
    reserve_clubs: int = 0
    skipped_no_national_league: list = field(default_factory=list)
    synthetic_squad_players: int = 0
    real_squads: int = 0
    real_players: int = 0
    squad_dates: dict = field(default_factory=dict)       # month of the Wikipedia revision used -> clubs
    as_of: str = ""
    text_repair: dict = field(default_factory=dict)       # mojibake repaired / lost characters (see clean_rows)
    squad_dedupe: dict = field(default_factory=dict)      # real-squad players skipped as duplicates (TM id / listed by two clubs)

    def as_dict(self) -> dict:
        return {"as_of": self.as_of, "countries": self.countries, "divisions": self.divisions, "clubs": self.clubs, "matched_existing_clubs": self.matched_existing, "matched_by_transfermarkt_id": self.matched_by_transfermarkt_id,
                "clubs_registered_with_other_association": self.cross_registered, "unplaced_leagues": self.unplaced_leagues,
                "multi_group_divisions_not_simulated": self.multi_group_divisions, "calendar_infeasible_not_simulated": self.calendar_infeasible, "regional_groups_not_simulated": self.regional_groups,
                "regional_groups_simulated": self.regional_groups_simulated, "large_tables_simulated": self.large_tables_simulated, "stale_leagues": self.stale_leagues,
                "duplicate_tier_candidates": self.duplicate_tier_candidates, "dissolved_clubs_skipped": self.dissolved_clubs,
                "reserve_teams_skipped": self.reserve_clubs, "skipped_no_national_league": self.skipped_no_national_league,
                "synthetic_squad_players": self.synthetic_squad_players, "real_squads": self.real_squads, "real_squad_players": self.real_players,
                "squad_revision_months": self.squad_dates, "text_repair": self.text_repair, "squad_dedupe": self.squad_dedupe, "licence": LICENSE, "schema": SCHEMA}


def import_into_catalog(world, cat, cache_dir=None, online: bool = False, isos=None, as_of: str | None = None) -> ImportReport:
    """Add divisions/clubs missing from the catalog from CACHED country files (``online`` allows fetching missing ones)."""
    from ..ids import Kind
    from .registry import make_squad
    from . import wikisquads                      # lazy: wikisquads imports constants of this module
    rep = ImportReport()
    d = Path(cache_dir) if cache_dir else default_dir()
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    confed_of = {r[0]: r[1] for r in cat.conn.execute("SELECT a.code, c.code FROM associations a JOIN confederations c ON c.id = a.confed_id")}
    strength = {r[0]: r[1] for r in cat.conn.execute("SELECT id, strength FROM associations")}
    have_tiers: dict = {}
    for aid, tier in cat.conn.execute("SELECT assoc_id, tier FROM competitions WHERE kind = 'league'"):
        have_tiers.setdefault(aid, set()).add(tier)
    existing = {(aid, core(nm)) for aid, nm in cat.conn.execute("SELECT assoc_id, name FROM clubs")}
    # identity by id before name (D-051): a Wikidata club whose Transfermarkt id (P7223) is already a club of the catalog IS that club
    from . import tm_global
    tm_existing = {e: i for e, i in cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='club'")}
    wd_linked = {i for (i,) in cat.conn.execute("SELECT internal_id FROM external_refs WHERE provider='wikidata' AND entity_type='club'")}
    qid_tm: dict = {}
    for r in tm_global.load_crosswalk()["clubs"]["rows"]:
        qid_tm.setdefault(r["club"].rsplit("/", 1)[-1], set()).add(r["tm"])
    qid_tm = {q: next(iter(t)) for q, t in qid_tm.items() if len(t) == 1}

    def same_by_id(c):
        return tm_existing.get(qid_tm.get(c.get("qid")))
    top_clubs: dict = {}                          # clubs of the tier-1 division another source already supplies (root check, D-047)
    for aid, nm in cat.conn.execute("SELECT c.assoc_id, c.name FROM clubs c JOIN competitions k ON k.id = c.competition_id WHERE k.kind = 'league' AND k.tier = 1"):
        top_clubs.setdefault(aid, set()).add(core(nm))
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    from ..calendar import day_to_date
    as_of = as_of or day_to_date(int(today)).isoformat()
    rep.as_of = as_of
    no_league = regulations.codes_without_national_league()
    cross_codes = {e["code"] for e in regulations.load()["entries"] if e.get("registered_clubs") or e.get("cross_pyramid_qualification")}
    by_name = {_slug_name(n): code for _, code, n in refdata.associations_full()}
    comp_rows, club_rows, persons, prov, refs, extras, cits = [], [], [], [], [], [], []
    tm_ids = {str(r[0]) for r in cat.conn.execute("SELECT external_id FROM external_refs WHERE provider = 'transfermarkt' AND entity_type = 'person'")}
    assign = wikisquads.player_assignment()
    for iso in (isos or sorted(ISO_TO_FIFA)):
        f = d / f"seasons_{iso}.json"
        mf = d / f"clubs_{iso}.json"
        mdata = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else None
        if not f.exists() and not online:
            if mdata is None:
                continue
            # dated seasons not fetched yet, but the cached membership is real data: use it (undated, lowered confidence);
            # nothing is written to the cache, so a later season fetch still happens
            data = {"rows": [], "retrieved": mdata.get("retrieved", "unknown"), "seasons_not_fetched": True}
        else:
            data = fetch_country(iso, d)
        code = ISO_TO_FIFA[iso]
        aid = code_id.get(code)
        leagues = parse(data, mdata, rep.text_repair)
        stat = rep.countries.setdefault(code, {"retrieved": data["retrieved"], "divisions": 0, "clubs": 0, "seasons": {}})
        if aid is None or not leagues:
            continue
        if code in no_league:                       # e.g. LIE: the leagues found for it belong to the host pyramid (queried under SUI)
            rep.skipped_no_national_league.append(code)
            continue
        have = set(have_tiers.get(aid, set()))
        bad_root = _unlinked_root(leagues, top_clubs.get(aid))
        if bad_root:                                   # the chain does not start at the national top division: no tier is trusted
            for L in leagues.values():
                if L.tier is not None and not L.excluded:
                    L.tier, L.chain_note = None, bad_root
        # one candidate division per tier: the league whose chosen season is newest (then largest); the rest are reported
        cands: dict = {}
        for L in leagues.values():
            if L.excluded:
                rep.unplaced_leagues.append((code, L.name, max((len(s.clubs) for s in L.seasons.values()), default=0), L.excluded))
                continue
            if L.tier is None:
                n = max((len(s.clubs) for s in L.seasons.values()), default=0)
                rep.unplaced_leagues.append((code, L.name, n, L.chain_note or classify_unplaced(L.name)))
                continue
            if _NOT_MENS_LEAGUE.search(L.name):
                rep.unplaced_leagues.append((code, L.name, max(len(s.clubs) for s in L.seasons.values()), classify_unplaced(L.name)))
                continue
            S, stale = L.season_as_of(as_of)
            if S is None:
                continue
            if stale:
                rep.stale_leagues.append((code, L.name, stale))
                continue
            if S.qid == "membership" and len(S.clubs) > UNSTRUCTURED_TABLE_MAX:
                rep.unplaced_leagues.append((code, L.name, len(S.clubs), "undated P118 membership is larger than any single season table: stale entries likely, no season data to verify"))
                continue
            cands.setdefault(L.tier, []).append((S.start, len(S.clubs), L, S))
        for tier in sorted(cands):
            # dated season participants always beat undated P118 membership (whose "start" is only the retrieval date)
            ranked = sorted(cands[tier], key=lambda x: (x[3].qid != "membership", x[0], x[1]), reverse=True)
            # several leagues of one level hanging from the SAME league above = parallel regional groups (Japan's regional leagues
            # below the JFL): none of them is "the" division of that tier, so their clubs are imported without a division
            top_above = ranked[0][2].above
            dated = ranked[0][3].qid != "membership"                  # same kind of evidence only: a dated table is never "parallel" to an undated claim
            parallel = [x for x in ranked if top_above and x[2].above == top_above and len(x[3].clubs) >= MIN_LEAGUE_SIZE and (x[3].qid != "membership") == dated]
            regional = len(parallel) > 1
            picks = parallel if regional else ranked[:1]
            for _, n, L, S in ranked:
                if not any(L is p[2] for p in picks):
                    rep.duplicate_tier_candidates.append((code, L.name, tier, n, "another league claims this tier; kept: dated season data first, then the newest season"))
            if tier in have or (tier > 1 and (tier - 1) not in have):
                continue
            for gi, (_, _, L, S) in enumerate(picks):
                if len(S.clubs) < MIN_LEAGUE_SIZE:
                    continue
                clubs = [c for c in sorted(S.clubs.values(), key=lambda c: c["name"])]
                live = []
                for c in clubs:
                    if c["dissolved"] and c["dissolved"] <= as_of:
                        rep.dissolved_clubs += 1               # historical club: dissolved before the world start
                    elif is_reserve(c["name"]):
                        rep.reserve_clubs += 1                 # a team of its organisation, not a club
                    else:
                        live.append(c)
                # clubs already imported from another source keep their division (never duplicated); only NEW clubs form this table
                n_live = sum(1 for c in live if (aid, core(c["name"])) not in existing and same_by_id(c) is None)
                groups = _groups_that_fit(code, confed_of.get(code, "UEFA"), n_live, today)
                dated = S.qid != "membership"
                # D-043: regional parallel divisions and large dated tables are simulated now (engine limits removed in A-C);
                # an undated membership list above UNSTRUCTURED_TABLE_MAX stays out (data quality, not an engine limit)
                playable = (MIN_LEAGUE_SIZE <= n_live and groups is not None
                            and (n_live <= UNSTRUCTURED_TABLE_MAX or dated)
                            and (not regional or groups == 1))
                cid = None
                if playable:
                    cid = int(world.ids.allocate(Kind.COMPETITION))
                    comp_rows.append((cid, aid, None, L.name, "league", tier, float(max(1.0, strength.get(aid, 40) - 9 * (tier - 1))), f"{SOURCE}:{data['retrieved']}"))
                    prov.append((cid, "*", f"{SOURCE}:{L.league_qid}", f"retrieved:{data['retrieved']}", LICENSE, 0.7,
                                 f"level chain from Wikidata (P2499/P2500); participants of {S.label} ({S.qid}, started {S.start}); game format NOT taken from this source"))
                    if S.qid == "membership":
                        prov[-1] = prov[-1][:5] + (0.45, prov[-1][6] + "; membership is undated P118 data, confidence lowered")
                    have.add(tier); have_tiers.setdefault(aid, set()).add(tier)
                    rep.divisions += 1; stat["divisions"] += 1
                    if regional:
                        rep.regional_groups_simulated.append((code, L.name, tier, n_live, gi + 1))
                    if n_live > UNSTRUCTURED_TABLE_MAX:
                        rep.large_tables_simulated.append((code, L.name, tier, n_live, groups))
                    if groups > 1:
                        rep.formats[cid] = {"key": f"synthetic:groups-{groups}:{cid}", "status": "SYNTHETIC",
                                            "origin": f"format UNKNOWN: {n_live} participants (Wikidata, {S.label}) do not fit one double "
                                                      f"round robin in the season window; engine splits them into {groups} groups (labelled assumption)",
                                            "stages": [{"id": "groups", "type": "league", "legs": 2, "groups": groups}]}
                elif regional:
                    rep.regional_groups.append((code, L.name, tier, len(live)))
                elif n_live < MIN_LEAGUE_SIZE <= len(live):
                    rep.unplaced_leagues.append((code, L.name, len(live), f"only {n_live} of {len(live)} clubs are not already in another "
                                                 f"division of this association (stale undated list likely): no table of {n_live} is invented"))
                elif n_live > UNSTRUCTURED_TABLE_MAX or n_live < MIN_LEAGUE_SIZE:
                    rep.multi_group_divisions.append((code, L.name, tier, len(live)))
                else:
                    rep.calendar_infeasible.append((code, L.name, tier, len(live)))
                stat["seasons"][L.name] = S.label
                for rank, c in enumerate(live):
                    key = core(c["name"])
                    if (aid, key) in existing:
                        rep.matched_existing += 1
                        continue
                    k_same = same_by_id(c)
                    if k_same is not None:                      # same Transfermarkt id: the club already exists (maybe under another name)
                        rep.matched_existing += 1
                        rep.matched_by_transfermarkt_id.append((code, c["name"], c["qid"], qid_tm[c["qid"]]))
                        if k_same not in wd_linked:
                            refs.append((SOURCE, "club", c["qid"], k_same, "same Transfermarkt id (P7223)", 0.95))
                            wd_linked.add(k_same)
                        continue
                    existing.add((aid, key))
                    reg_aid = aid
                    other = by_name.get(_slug_name(c.get("country_label")))
                    if other and other != code and other in cross_codes and code_id.get(other):
                        reg_aid = code_id[other]                # registered with another association than the pyramid owner (LIE clubs in SUI)
                        rep.cross_registered += 1
                    k = int(world.ids.allocate(Kind.CLUB))
                    rep_val = int(round(max(5.0, min(85.0, strength.get(aid, 40) - 9 * (tier - 1) + 4 - 8 * rank / max(1, len(live) - 1)))))
                    club_rows.append((k, reg_aid, cid, c["name"], rep_val, f"{SOURCE}:{data['retrieved']}"))
                    if regional and playable:
                        rep.club_regions[k] = gi + 1
                    note = "; ".join(x for x in (f"city {c['city']}" if c["city"] else "", f"venue {c['venue']}" if c["venue"] else "",
                                                 f"inception {c['inception']}" if c["inception"] else "") if x) or "no extra facts"
                    where = f"participant of {S.label}" + ("" if playable else (" (one of several parallel regional groups of this level: club placed without a division)" if regional else " (multi-group/regional division: no single table, club placed without a division)"))
                    prov.append((k, "*", f"{SOURCE}:{c['qid']}", f"retrieved:{data['retrieved']}", LICENSE, 0.7,
                                 f"{where} (Wikidata P1923); {note}; reputation = labelled spread, not a rating"))
                    refs.append((SOURCE, "club", c["qid"], k, "qid", 1.0))
                    sq = wikisquads.load_squad(c["qid"])
                    if sq is not None:
                        sq = wikisquads.dedupe_squad(sq, tm_ids, assign, rep.squad_dedupe)   # one club per person across ALL cached squads; TM players never twice
                        if len(sq["players"]) < wikisquads.MIN_REAL_SQUAD:
                            rep.squad_dedupe["squads_too_small_after_dedupe_kept_synthetic"] = rep.squad_dedupe.get("squads_too_small_after_dedupe_kept_synthetic", 0) + 1
                            sq = None
                    if sq is not None:                                       # real squad (Wikipedia template at the world start date + Wikidata facts)
                        before = len(persons)
                        wikisquads.real_squad_rows(sq, k, aid, code_id, strength.get(aid, 40) - 9 * (tier - 1), world, rng, today, persons, extras, cits, prov, refs)
                        mid = int(world.ids.allocate(Kind.PERSON))
                        persons.append((mid, make_squad_manager_name(rng), int(today - 48 * 365), aid, "staff", "manager", k, "synthetic:manager"))
                        prov.append((mid, "*", "synthetic:manager", f"day:{today}", "generated-internal", 1.0, "no real manager data"))
                        rep.real_squads += 1; rep.real_players += len(persons) - before - 1
                        rep.squad_dates[sq["revision_time"][:7]] = rep.squad_dates.get(sq["revision_time"][:7], 0) + 1
                    else:
                        make_squad(world, rng, k, aid, aid, today, persons, prov, "synthetic:wikidata-club-squad", "real club, real squad unknown: synthetic squad")
                    rep.clubs += 1; stat["clubs"] += 1
    cat.insert_competitions(comp_rows)
    cat.insert_clubs(club_rows)
    cat.insert_persons(persons)
    cat.insert_person_extra(extras)
    cat.insert_citizenships(cits)
    cat.insert_refs(refs)
    cat.insert_provenance(prov)
    rep.synthetic_squad_players = sum(1 for p in persons if p[4] == "player" and str(p[7]).startswith("synthetic"))
    return rep


_LOWER_DIVISION_NAME = re.compile(r"\b(segunda|tercera|cuarta|quinta|second|third|fourth|fifth|serie [b-e]|ascenso)\b|"
                                  r"\b(division|divisi[oó]n|liga|league|divisjon) ?[2-9]\b|\b[2-9]\. ?(liga|division|divisjon|lig)\b", re.I)


def _unlinked_root(leagues: dict, known_top: set | None) -> str | None:
    """Reason why the root (tier 1) of the Wikidata level chain is NOT the national top division, or None if it may be.
    Wikidata often lacks the P2499 link from a lower chain to the top league (Paraguay's Tercera Division, El Salvador's Tercera
    Division looked like tier 1). Two checks, both conservative (a refused chain is reported, never guessed):
    * when another source already supplies the top division, the root must share clubs with it;
    * a root whose name says it is a lower division (Segunda, Tercera, Serie B, Liga 2 ...) is never tier 1."""
    roots = [L for L in leagues.values() if L.tier == 1 and not L.excluded]
    if not roots:
        return None
    root = roots[0]
    if _LOWER_DIVISION_NAME.search(root.name):
        return f"level chain starts at '{root.name}', which is named as a lower division: link to the national top division missing in Wikidata, place unknown"
    if known_top:
        top = [k for k in (_club_key(n) for n in known_top) if k]
        clubs = [k for k in {_club_key(c["name"]) for S in root.seasons.values() for c in S.clubs.values()} if k]
        shared = sum(1 for a in clubs if any(a <= b or b <= a for b in top))
        # measured on the local data (2026-12-03): true top divisions share >= 0.44 of either roster (stale membership lists and
        # other name forms lower it), wrong roots <= 0.25 (Paraguay's Division Intermedia, Ascenso MX, regional leagues: 0).
        # Iceland's top division (0.25, Icelandic name forms) is refused too: conservative, reported, never a wrong pyramid.
        if clubs and max(shared / len(clubs), shared / max(1, len(top))) < ROOT_MIN_SHARED:
            return (f"level chain starts at '{root.name}', which shares {shared} of {len(clubs)} clubs with the known top division: "
                    f"not shown to be the same league, place in the pyramid unknown")
    return None


_CLUB_AFFIX = {"f", "c", "fc", "sc", "cf", "ac", "afc", "cd", "sd", "ud", "club", "football", "futbol", "fútbol", "fk", "sk", "nk", "ik",
               "if", "bk", "kf", "pfc", "cs", "as", "us", "ss", "sv", "tsv", "vfb", "vfl", "de", "del", "la", "el", "the", "s", "a", "fbc"}


def _club_key(name: str) -> frozenset:
    """Club identity tokens for comparing two sources' rosters (affixes such as FC/SC/club removed). Used ONLY to test whether two
    lists describe the same league; never to merge clubs (club merging needs the same association and the same normalised name)."""
    return frozenset(t for t in core(name).split() if t not in _CLUB_AFFIX)


def _groups_that_fit(code: str, confed: str, n: int, today: int, max_groups: int = 8):
    """Fewest groups (double round robin inside each) whose rounds fit the association's season window; None if none.
    A real dated table is kept as ONE table whenever the calendar holds it (D-047: no group-size cap; the former bound of 24
    per group was the format-less heuristic reused, not a rule of football or of the engine). Groups are used only when one
    table does not fit, and are then labelled a SYNTHETIC format."""
    for g in range(1, max_groups + 1):
        m = -(-n // g)
        if m < 2:
            return None
        if schedule.association_fits(code, confed, 2 * (m - 1 + (m & 1)), today):
            return g
    return None


def apply_world_extras(w, rep: "ImportReport") -> None:
    """After the world is built from the catalog: labelled formats of grouped divisions and the regions of clubs in
    parallel regional divisions (persisted in the world, not in the catalog)."""
    from .. import stages
    for cid, spec in rep.formats.items():
        if w.tables["comps"].has(int(cid)):
            stages.assign(w, int(cid), spec)
    cl = w.tables["clubs"]
    for k, reg in rep.club_regions.items():
        if cl.has(int(k)):
            cl.cols["region"][cl.row(int(k))] = int(reg)
    w.version += 1


def covered_codes(cache_dir=None, as_of: str = "2026-07-01") -> set:
    """Association codes whose cached season data yields a playable top division (used to avoid synthetic clones in hybrid mode)."""
    d = Path(cache_dir) if cache_dir else default_dir()
    out = set()
    no_league = regulations.codes_without_national_league()
    for iso, code in ISO_TO_FIFA.items():
        f = d / f"seasons_{iso}.json"
        if code in no_league or not f.exists():
            continue
        mf = d / f"clubs_{iso}.json"
        mdata = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else None
        # same data (seasons + membership fallback) and same ranking as import_into_catalog: dated season first, then newest
        cands = []
        leagues = parse(json.loads(f.read_text(encoding="utf-8")), mdata)
        # the import refuses a chain whose root is named as a lower division (El Salvador's Tercera Division): such a country is
        # NOT covered, or hybrid mode would neither import it nor fill it (the club-sharing half of the check needs the other
        # sources and only matters where they already supply the top division, i.e. where the country is covered anyway)
        if _unlinked_root(leagues, None):
            continue
        for L in leagues.values():
            if L.tier == 1 and not L.excluded:
                S, stale = L.season_as_of(as_of)
                if S and not stale:
                    cands.append((S.qid != "membership", S.start, len(S.clubs)))
        if cands and MIN_LEAGUE_SIZE <= max(cands)[2] <= UNSTRUCTURED_TABLE_MAX:
            out.add(code)
    return out
