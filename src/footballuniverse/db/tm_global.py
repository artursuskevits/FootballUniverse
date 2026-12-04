"""Global Transfermarkt import plan: every association's competitions and clubs with their Transfermarkt ids, WITHOUT a hand-made
list of (European) leagues, and the Docker transfermarkt-api import driven from that plan.

Discovery (permitted source): Wikidata (CC0) stores Transfermarkt ids — P12758 competition id, P7223 team id, P2446 player id.
``fetch_crosswalk`` caches them (``data/wikidata/tm_competitions.json``, ``tm_clubs.json``) through the shared limiter (db/net.py).
No request goes to Transfermarkt for discovery.

Import (Transfermarkt data): the EXISTING Docker service (felipeall/transfermarkt-api ``bee4c49``, container
``footballgame-transfermarkt-api``, 127.0.0.1:8002) through ``tm_api.CachedApiTransport``: cache-first, offline by default. The plan
turns into requests ``/competitions/{code}/clubs`` -> ``/clubs/{id}/players`` in the persistent ``ImportQueue``; cached answers
(the legacy FootballGame cache) are satisfied offline, the rest stays pending. Live requests need the owner's explicit decision
(``live=True`` and ``tos_acknowledged=True``); see docs/TRANSFERMARKT_ACCESS.md for why they are not made by default:
* ``tmapi.transfermarkt.technology`` (the JSON API of upstream v5 and of ``tmkt``): robots.txt ``Disallow: /`` for every agent;
* ``www.transfermarkt.*`` (the HTML pages parsed by ``bee4c49``): robots.txt allows these paths, but ``license.xml`` (RSL)
  prohibits ``ai-all`` usage, and the terms do not grant reuse.

``attach_ids`` links canonical clubs to Transfermarkt ids by their Wikidata item (never by name) and reports clubs that would
then carry the same Transfermarkt id twice (two imports of one real club).

CLI:  python -m footballuniverse.db.tm_global crosswalk | plan [ISO3 ...] | status | discover | queue | run [--limit N] [--until-done] [--live --tos-acknowledged]
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

from . import net, wikidata

ENDPOINT = "https://query.wikidata.org/sparql"
Q_COMPETITIONS = """SELECT ?comp ?compLabel ?tm ?iso ?above ?below ?dissolved WHERE {
  ?comp wdt:P12758 ?tm.
  OPTIONAL { ?comp wdt:P17 ?c. ?c wdt:P298 ?iso }
  OPTIONAL { ?comp wdt:P2499 ?above } OPTIONAL { ?comp wdt:P2500 ?below } OPTIONAL { ?comp wdt:P576 ?dissolved }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }"""
Q_CLUBS = """SELECT ?club ?tm ?iso ?league ?dissolved WHERE {
  ?club wdt:P7223 ?tm.
  OPTIONAL { ?club wdt:P17 ?c. ?c wdt:P298 ?iso }
  OPTIONAL { ?club p:P118 ?st. ?st ps:P118 ?league. FILTER NOT EXISTS { ?st pq:P582 ?e } }
  OPTIONAL { ?club wdt:P576 ?dissolved } }"""
FILES = {"competitions": "tm_competitions.json", "clubs": "tm_clubs.json"}


def _qid(u: str | None) -> str | None:
    return u.rsplit("/", 1)[-1] if u else None


def crosswalk_path(kind: str, cache_dir=None) -> Path:
    return (Path(cache_dir) if cache_dir else wikidata.default_dir()) / FILES[kind]


def fetch_crosswalk(cache_dir=None, refresh: bool = False, log=print) -> dict:
    """Cache the Wikidata -> Transfermarkt id crosswalk. A refusal raises net.AccessRefused (nothing partial is cached)."""
    out = {}
    for kind, q in (("competitions", Q_COMPETITIONS), ("clubs", Q_CLUBS)):
        f = crosswalk_path(kind, cache_dir)
        if f.exists() and not refresh:
            out[kind] = json.loads(f.read_text(encoding="utf-8"))
            log(f"{kind}: cached, {len(out[kind]['rows'])} rows")
            continue
        body = net.fetch("wikidata", ENDPOINT, form={"query": q}, headers={"Accept": "application/sparql-results+json"},
                         user_agent=wikidata.USER_AGENT, timeout=300)
        rows = [{k: v["value"] for k, v in r.items()} for r in json.loads(body)["results"]["bindings"]]
        data = {"kind": kind, "retrieved": time.strftime("%Y-%m-%d"), "source": ENDPOINT, "licence": "CC0-1.0 (Wikidata)", "rows": rows}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        out[kind] = data
        log(f"{kind}: fetched {len(rows)} rows")
    return out


def load_crosswalk(cache_dir=None) -> dict:
    out = {}
    for kind in FILES:
        f = crosswalk_path(kind, cache_dir)
        out[kind] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"rows": []}
    return out


def build_plan(cw: dict, isos=None, as_of: str = "2026-07-01") -> dict:
    """Per association (ISO3 -> FIFA code): Transfermarkt competitions (with the Wikidata level chain when present) and clubs.
    Defunct items (P576 before ``as_of``) are left out; a competition without a country stays in ``unassigned`` (never guessed)."""
    iso_ok = set(isos) if isos else None
    comps: dict = {}
    for r in cw["competitions"]["rows"]:
        if (r.get("dissolved") or "9999")[:10] <= as_of:
            continue
        q = _qid(r["comp"])
        c = comps.setdefault(q, {"qid": q, "tm": r["tm"], "name": r.get("compLabel", q), "iso": set(), "above": None, "below": None})
        if r.get("iso"):
            c["iso"].add(r["iso"])
        c["above"] = c["above"] or _qid(r.get("above"))
        c["below"] = c["below"] or _qid(r.get("below"))
    clubs: dict = {}
    for r in cw["clubs"]["rows"]:
        if (r.get("dissolved") or "9999")[:10] <= as_of:
            continue
        q = _qid(r["club"])
        c = clubs.setdefault(q, {"qid": q, "tm": r["tm"], "iso": set(), "leagues": set()})
        if r.get("iso"):
            c["iso"].add(r["iso"])
        if r.get("league"):
            c["leagues"].add(_qid(r["league"]))
    plan = defaultdict(lambda: {"competitions": [], "clubs": []})
    unassigned = {"competitions": 0, "clubs": 0}
    for c in comps.values():
        if len(c["iso"]) != 1:
            unassigned["competitions"] += 1          # international or no/ambiguous country: not an association's competition
            continue
        iso = next(iter(c["iso"]))
        if iso_ok and iso not in iso_ok:
            continue
        plan[iso]["competitions"].append({k: c[k] for k in ("qid", "tm", "name", "above", "below")})
    for c in clubs.values():
        if len(c["iso"]) != 1:
            unassigned["clubs"] += 1
            continue
        iso = next(iter(c["iso"]))
        if iso_ok and iso not in iso_ok:
            continue
        plan[iso]["clubs"].append({"qid": c["qid"], "tm": c["tm"], "leagues": sorted(c["leagues"])})
    for iso, p in plan.items():                          # tiers from the Wikidata level chain of this country's TM competitions
        chain = {c["qid"]: {"name": c["name"], "above": c["above"], "below": c["below"]} for c in p["competitions"]}
        tiers = _tiers(chain)
        for c in p["competitions"]:
            c["tier"] = tiers.get(c["qid"])
        p["competitions"].sort(key=lambda c: (c["tier"] is None, c["tier"] or 0, c["name"]))
    return {"as_of": as_of, "associations": {i: {**plan[i], "code": wikidata.ISO_TO_FIFA.get(i, i)} for i in sorted(plan)},
            "unassigned": unassigned}


def _tiers(chain: dict) -> dict:
    referenced = {L["above"] for L in chain.values() if L["above"]}
    roots = [q for q, L in chain.items() if L["above"] is None and (L["below"] or q in referenced)]
    best: dict = {}
    for root in roots:                                   # the longest chain is the national one (as in wikidata._assign_tiers)
        t = {root: 1}
        changed = True
        while changed:
            changed = False
            for q, L in chain.items():
                if q not in t and L["above"] in t:
                    t[q] = t[L["above"]] + 1
                    changed = True
        if len(t) > len(best):
            best = t
    return best


def plan_summary(plan: dict) -> dict:
    a = plan["associations"]
    return {"associations": len(a), "competitions": sum(len(p["competitions"]) for p in a.values()),
            "competitions_with_tier": sum(1 for p in a.values() for c in p["competitions"] if c["tier"]),
            "clubs": sum(len(p["clubs"]) for p in a.values()), "unassigned": plan["unassigned"],
            "deepest_chains": sorted(((max((c["tier"] or 0) for c in p["competitions"]), p["code"]) for p in a.values() if p["competitions"]), reverse=True)[:15]}


class CacheIndex:
    """Read-only index of the existing Transfermarkt caches (nothing is deleted or rewritten):
    * ``raw/transfermarkt``: answers of the Docker transfermarkt-api (bee4c49) in tm_api.cache_name form;
    * ``raw/tmapi_alpha``: the older FootballGame tmapi JSON cache (club_<id>.json, club_<id>_squad.json, competition_<code>_clubs.json).
    From it: club -> its primary competition, competition -> member clubs, clubs with a cached squad."""

    def __init__(self, legacy_dir, live=None):
        d = Path(legacy_dir)
        self.club_comp: dict = {}
        self.comp_clubs: dict = defaultdict(set)
        self.squads: set = set()
        self.club_name: dict = {}
        self.profiles: dict = {}                 # club -> {name, league id/name, tier, country} from service profiles
        self.search_hits: dict = {}              # competition id -> {name, country} from /competitions/search/{country name}
        self.searched: set = set()               # cache file names of the searches already answered
        self.search_next: set = set()            # (query path, page) of further result pages still to ask
        tm, alpha = d / "raw" / "transfermarkt", d / "raw" / "tmapi_alpha"
        dirs = [x for x in (tm, Path(live) if live else None) if x and x.is_dir()]
        for f in (f for x in dirs for f in x.glob("*.json")):
            p = f.stem.split("__")
            if len(p) < 3:
                continue
            if p[0] == "competitions" and p[1] == "search":
                self.searched.add(f.name)
                d = _read(f)
                for r in d.get("results") or []:
                    if r.get("id") and r.get("country") and not _NOT_A_LEAGUE.search(r.get("name") or ""):
                        self.search_hits[str(r["id"])] = {"name": r.get("name"), "country": r.get("country")}
                pg, last = d.get("pageNumber") or 1, d.get("lastPageNumber") or 1
                if d.get("query") and pg < last:
                    self.search_next.add((search_path(d["query"]), int(pg) + 1))
            elif p[0] == "competitions" and p[2] == "clubs":
                for c in _read(f).get("clubs", []):
                    self.comp_clubs[p[1]].add(str(c["id"]))
                    self.club_name.setdefault(str(c["id"]), c.get("name"))
            elif p[0] == "clubs" and p[2] == "players":
                self.squads.add(p[1])
            elif p[0] == "clubs" and p[2] == "profile":
                pr = _read(f)
                lg = (pr.get("league") or {}).get("id")
                if lg:
                    self.club_comp[p[1]] = lg
                self.club_name[p[1]] = pr.get("name") or self.club_name.get(p[1])
                self.profiles[p[1]] = {"name": pr.get("name"), "league": pr.get("league") or {}, "file": f.name}
        for f in (alpha.glob("*.json") if alpha.is_dir() else []):
            s = f.stem
            if s.startswith("competition_") and s.endswith("_clubs"):
                data = _read(f).get("data") or {}
                self.comp_clubs[data.get("competitionId") or s[12:-6]].update(str(x) for x in data.get("clubIds", []))
            elif s.startswith("club_") and s.endswith("_squad"):
                self.squads.add(s[5:-6])
            elif s.startswith("club_"):
                data = _read(f).get("data") or {}
                lg = (data.get("baseDetails") or {}).get("primaryCompetitionId")
                if lg:
                    self.club_comp[s[5:]] = lg
                self.club_name.setdefault(s[5:], data.get("name"))
        for comp, members in self.comp_clubs.items():          # membership lists also tell a club's competition
            for c in members:
                self.club_comp.setdefault(c, comp)

    def summary(self) -> dict:
        return {"competitions": len(self.comp_clubs), "clubs_with_competition": len(self.club_comp), "squads": len(self.squads)}


def _read(f: Path) -> dict:
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def discover(plan: dict, index: CacheIndex, transport=None, season: int | None = 2025, log=lambda *_: None) -> dict:
    """Global discovery without a list of leagues. Seeds: every Wikidata club with a Transfermarkt id and every Wikidata
    Transfermarkt competition id. Closure: club -> its competition (cache, else ``/clubs/{id}/profile``) -> the competition's
    clubs (cache, else ``/competitions/{code}/clubs``) -> their competitions ... A competition's association is the majority
    country (Wikidata) of its member clubs; never guessed from the code.
    ``transport`` None = offline: what the caches cannot answer is returned under ``pending`` (requests a live run would make).
    With a transport, misses go through it (cache-first, live only if the owner enabled it); a refusal stops discovery
    (``stopped``), nothing is retried around it."""
    from .tm_api import CacheMiss, LiveAccessDisabled
    params = {"season_id": season} if season else None
    iso_of = {}
    for iso, p in plan["associations"].items():
        for c in p["clubs"]:
            iso_of[c["tm"]] = iso
    club_comp = dict(index.club_comp)
    comp_clubs = {k: set(v) for k, v in index.comp_clubs.items()}
    source = {k: "cache" for k in comp_clubs}
    pending = {"profiles": set(), "competitions": set()}
    stopped = None
    clubs = set(iso_of)
    comps = {c["tm"] for p in plan["associations"].values() for c in p["competitions"]}
    comps |= set(index.search_hits)                 # competitions found by searching a country name (associations without seeds)

    def ask(path):
        nonlocal stopped
        if transport is None or stopped:
            return None
        try:
            return transport.get(path, params if "/competitions/" in path else None)
        except (CacheMiss, LiveAccessDisabled):
            return None
        except Exception as e:                 # AccessRefused / transient: stop discovery here, keep everything found so far
            stopped = f"{type(e).__name__}: {e}"
            return None

    seen_clubs: set = set()
    seen_comps: set = set()
    while True:
        new_c = clubs - seen_clubs
        new_k = comps - seen_comps
        if not new_c and not new_k:
            break
        for c in sorted(new_c):
            seen_clubs.add(c)
            if c in club_comp:
                comps.add(club_comp[c])
                continue
            d = ask(f"/clubs/{c}/profile")
            lg = ((d or {}).get("league") or {}).get("id")
            if lg:
                club_comp[c] = lg
                comps.add(lg)
            else:
                pending["profiles"].add(c)
        for k in sorted(new_k):
            seen_comps.add(k)
            if k in comp_clubs:
                clubs |= comp_clubs[k]
                continue
            d = ask(f"/competitions/{k}/clubs")
            if d and d.get("clubs") is not None:
                comp_clubs[k] = {str(x["id"]) for x in d["clubs"]}
                source[k] = "service"
                clubs |= comp_clubs[k]
            else:
                pending["competitions"].add(k)
        if stopped:
            break
    # a league known only from its participant list has no tier/country yet: one member's profile tells both
    for k, m in comp_clubs.items():
        if m and not any(c in index.profiles for c in m):
            pending.setdefault("tier_profiles", set()).add(sorted(m, key=str)[0])
    members = defaultdict(set, {k: set(v) for k, v in comp_clubs.items()})
    for c, k in club_comp.items():
        members[k].add(c)
    competitions = {}
    for k in sorted(comps):
        m = members.get(k, set())
        isos = Counter(iso_of[c] for c in m if c in iso_of)
        top = isos.most_common(1)
        competitions[k] = {"clubs": len(m), "clubs_with_wikidata": sum(isos.values()),
                           "iso": top[0][0] if top and top[0][1] * 2 > sum(isos.values()) else None,
                           "members": "cache" if source.get(k) == "cache" else "service" if source.get(k) else "club profiles only"}
    all_clubs = set(club_comp) | set().union(*comp_clubs.values()) if comp_clubs else set(club_comp)
    all_clubs |= set(iso_of)
    return {"competitions": competitions, "clubs": len(all_clubs), "club_competition": club_comp,
            "squads_cached": len(all_clubs & index.squads), "squads_missing": sorted(all_clubs - index.squads, key=int),
            "pending": {k: sorted(v, key=str) for k, v in pending.items()}, "stopped": stopped}


def discovery_summary(res: dict) -> dict:
    comps = res["competitions"]
    by_iso = Counter(c["iso"] for c in comps.values() if c["iso"])
    return {"competitions_found": len(comps), "competitions_with_members": sum(1 for c in comps.values() if c["members"] != "club profiles only"),
            "competitions_assigned_to_association": sum(by_iso.values()), "associations": len(by_iso),
            "clubs": res["clubs"], "clubs_with_competition": len(res["club_competition"]),
            "squads_cached": res["squads_cached"], "squads_missing": len(res["squads_missing"]),
            "pending_profiles": len(res["pending"]["profiles"]), "pending_competitions": len(res["pending"]["competitions"]),
            "pending_tier_profiles": len(res["pending"].get("tier_profiles", [])),
            "stopped": res["stopped"]}


def priority_targets_path() -> Path:
    return net.state_path().with_name("tm_priority_targets.json")


def load_targets() -> dict:
    f = priority_targets_path()
    if not f.exists():
        return {"squads": set(), "codes_with_real_players": set(), "search_names": {}}
    d = json.loads(f.read_text(encoding="utf-8"))
    return {"squads": set(d.get("squads", [])), "codes_with_real_players": set(d.get("codes_with_real_players", [])),
            "search_names": dict(d.get("search_names", {}))}


# Generic league-name words: Transfermarkt's competition search matches competition names, not countries, so these find the
# national leagues of countries whose league name does not contain the country name. Each answer lists the country.
GENERIC_LEAGUE_TERMS = ("Premier League", "Super League", "First Division", "Division One", "Division 1", "National League",
                        "Premier Division", "Championship", "Ligue 1", "Ligue 2", "Championnat", "Elite", "Liga Nacional",
                        "Primera", "Segunda", "Campeonato", "Pro League", "Professional League", "Major League", "Liga")
# competitions a search may list that are never a league table (saves a participant-list request; tm_world still decides)
_NOT_A_LEAGUE = re.compile(r"\b(cup|copa|coupe|pokal|shield|super ?cup|supercopa|play-?offs?|u-?\d\d|youth|women|femin|femen|frauen|qualif)",
                           re.I)


def search_path(name: str) -> str:
    return "/competitions/search/" + urllib.parse.quote(name, safe="")


def enqueue(res: dict, queue, season: int | None = 2025, targets: dict | None = None, plan: dict | None = None,
            searched: set | None = None, search_next: set | None = None) -> dict:
    """What discovery could not answer offline, as requests in the persistent ImportQueue (tm_api): club profiles (-> league),
    competition participants, then squads. Resumable; running it live is the owner's decision (see module doc)."""
    params = {"season_id": season} if season else None
    added = Counter()
    # priorities (owner's order, then geography first): 0 competition lists and squads of clubs ALREADY in the world with a
    # synthetic squad (each answer turns synthetic players into real ones); 1 profiles of clubs of associations without any
    # real player; 2 other profiles; 3 other squads
    targets = targets or {"squads": set(), "codes_with_real_players": set()}
    code_of = {c["tm"]: p["code"] for p in (plan or {"associations": {}})["associations"].values() for c in p["clubs"]}
    for k in res["pending"]["competitions"]:
        added["competitions"] += queue.add(f"/competitions/{k}/clubs", params, priority=0)
    # associations still without any real player: one search by the country's name finds its competitions (discovery chain
    # association -> competition), each answered once (the cache file is the memory)
    for code, name in sorted((targets.get("search_names") or {}).items()):
        path = search_path(name)
        from .tm_api import cache_name
        if cache_name(path) not in (searched or set()):
            added["searches"] += queue.add(path, priority=0)
    if targets.get("search_names"):                    # generic league words, every result page (page 1 here, more below)
        for term in GENERIC_LEAGUE_TERMS:
            path = search_path(term)
            if cache_name(path) not in (searched or set()):
                added["searches"] += queue.add(path, priority=1)
    for path, page in sorted(search_next or ()):
        if cache_name(path, {"page_number": page}) not in (searched or set()):
            added["searches"] += queue.add(path, {"page_number": page}, priority=1)
    for c in res["pending"].get("tier_profiles", []):
        added["tier_profiles"] += queue.add(f"/clubs/{c}/profile", priority=0)
    for c in res["pending"]["profiles"]:
        pr = 1 if code_of.get(c) and code_of[c] not in targets["codes_with_real_players"] else 2
        added["profiles"] += queue.add(f"/clubs/{c}/profile", priority=pr)
    for c in res["squads_missing"]:
        added["squads"] += queue.add(f"/clubs/{c}/players", params, priority=0 if c in targets["squads"] else 3)
    return dict(added)


def attach_ids(cat, cw: dict) -> dict:
    """Add Transfermarkt club ids to canonical clubs that carry a Wikidata item (external_refs), never by name. Not attached
    (reported): a TM id already on a DIFFERENT canonical club (the same real club imported twice: duplicate candidate),
    and a canonical club that already has another TM id (conflict)."""
    tm_of: dict = {}
    for r in cw["clubs"]["rows"]:
        tm_of.setdefault(_qid(r["club"]), set()).add(r["tm"])
    refs = cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='club'").fetchall()
    owner = {ext: iid for ext, iid in refs}
    has_tm = {iid: ext for ext, iid in refs}
    rep = Counter()
    dup, rows = [], []
    for qid, iid in cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='wikidata' AND entity_type='club'").fetchall():
        tms = tm_of.get(qid)
        if not tms:
            rep["wikidata_clubs_without_tm_id"] += 1
            continue
        if len(tms) > 1:
            rep["wikidata_item_with_several_tm_ids"] += 1
            continue
        tm = next(iter(tms))
        if tm in owner:
            if owner[tm] == iid:
                rep["already_linked"] += 1
            else:
                dup.append({"tm": tm, "wikidata": qid, "club": iid, "other_club": owner[tm]})
            continue
        if iid in has_tm:
            rep["club_has_other_tm_id"] += 1
            continue
        rows.append(("transfermarkt", "club", tm, iid, "wikidata:P7223", 0.95))
        owner[tm], has_tm[iid] = iid, tm
        rep["linked"] += 1
    cat.conn.executemany("INSERT OR IGNORE INTO external_refs VALUES (?,?,?,?,?,?)", rows)
    rep["same_tm_id_on_two_clubs"] = len(dup)
    return {**rep, "duplicate_candidates": dup[:100]}


def live_dir() -> Path:
    """Where live answers of the service are written: separate from the fixed legacy snapshot (tests and the legacy import read
    only the legacy files; the live layer enters the world through pinned snapshots, tm_world.py)."""
    import os
    return Path(os.environ.get("FU_TM_LIVE_DIR") or net.state_path().parent.parent / "tm_live" / "raw")


def _legacy_dir() -> Path:
    from . import realdata
    return realdata.default_legacy_dir()


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else "status"
    if cmd == "crosswalk":
        fetch_crosswalk(refresh="--refresh" in a)
        return 0
    if cmd == "run":                                   # the long-running importer lives in tm_runner (lock, checkpoints, priorities);
        from . import tm_runner                        # dispatched before indexing the caches it does not use (was ~90 s per call)
        return tm_runner.main(["run", *a[1:]])
    cw = load_crosswalk()
    plan = build_plan(cw, [x for x in a[1:] if not x.startswith("--")] or None)
    if cmd == "plan":
        print(json.dumps(plan_summary(plan), indent=1))
        return 0
    index = CacheIndex(_legacy_dir(), live_dir())
    if cmd in ("status", "discover"):
        res = discover(plan, index)                      # offline: caches only
        out = {"plan": {k: v for k, v in plan_summary(plan).items() if k != "deepest_chains"}, "cache": index.summary(),
               "discovery": discovery_summary(res)}
        if cmd == "discover":
            f = net.state_path().with_name("tm_discovery.json")
            f.write_text(json.dumps({**res, "squads_missing": res["squads_missing"]}, indent=0), encoding="utf-8")
            out["written"] = str(f)
        print(json.dumps(out, indent=1))
        return 0
    if cmd == "queue":
        from .tm_api import CachedApiTransport, ImportQueue
        res = discover(plan, index)
        q = ImportQueue(net.state_path().with_name("tm_import_queue.sqlite"))
        t = CachedApiTransport(live_dir())                                 # offline unless the owner enables live
        print(json.dumps({"added": enqueue(res, q), "offline_run": q.run(t)}, indent=1, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
