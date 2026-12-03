"""Independent source adapters. Every adapter declares what it is allowed to do (`live`, `licence`, `terms`) and produces the same
normalised records: competitions (country, tier, season, status) and club participants. Adding a source = adding one class."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .http import Http, live_allowed
from .store import Store, core

ISO_PATH = Path(__file__).with_name("iso_fifa.json")
SPARQL = "https://query.wikidata.org/sparql"
_SEASON_Q = """SELECT ?league ?leagueLabel ?above ?below ?season ?seasonLabel ?start ?end ?club ?clubLabel ?dissolved WHERE {
  ?country wdt:P298 "%(iso)s". ?league wdt:P17 ?country.
  ?season wdt:P3450 ?league; wdt:P580 ?start; wdt:P1923 ?club. FILTER(?start >= "%(since)sT00:00:00Z"^^xsd:dateTime)
  ?club wdt:P31/wdt:P279* wd:Q476028. OPTIONAL { ?season wdt:P582 ?end }
  OPTIONAL { ?league wdt:P2499 ?above } OPTIONAL { ?league wdt:P2500 ?below } OPTIONAL { ?club wdt:P576 ?dissolved }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 30000"""
_MEMBER_Q = """SELECT ?league ?leagueLabel ?above ?below ?club ?clubLabel ?dissolved WHERE {
  ?country wdt:P298 "%(iso)s". ?league wdt:P17 ?country.
  ?club wdt:P31/wdt:P279* wd:Q476028; p:P118 ?st. ?st ps:P118 ?league. FILTER NOT EXISTS { ?st pq:P582 ?end }
  OPTIONAL { ?league wdt:P2499 ?above } OPTIONAL { ?league wdt:P2500 ?below } OPTIONAL { ?club wdt:P576 ?dissolved }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 30000"""


def _qid(u: str) -> str:
    return u.rsplit("/", 1)[-1]


class Adapter:
    name = "base"
    licence = "unknown"
    live = False
    terms = ""

    def describe(self) -> dict:
        return {"name": self.name, "licence": self.licence, "live_capable": self.live, "live_enabled": self.name in live_allowed() and self.live,
                "terms": self.terms}

    def discover(self, country: str) -> List[dict]:
        raise NotImplementedError

    def fetch(self, comp: dict) -> List[dict]:
        raise NotImplementedError


class WikidataAdapter(Adapter):
    name = "wikidata"
    licence = "CC0-1.0"
    live = True
    terms = "CC0 data; public SPARQL endpoint used politely (>= 3 s between requests, generic User-Agent, cached); no dump downloaded."

    def __init__(self, http: Http, as_of: str = "2026-07-01", since: str = "2023-01-01"):
        self.http, self.as_of, self.since = http, as_of, since
        self._clubs: Dict[str, List[dict]] = {}

    def _rows(self, query: str, iso: str) -> list:
        body = self.http.get("wikidata", SPARQL + "?format=json&query=" + _urlq(query % {"iso": iso, "since": self.since}), headers={"Accept": "application/sparql-results+json"})
        return [{k: v["value"] for k, v in r.items()} for r in json.loads(body)["results"]["bindings"]]

    def discover(self, country: str) -> List[dict]:
        leagues: Dict[str, dict] = {}
        for r in self._rows(_SEASON_Q, country):
            L = leagues.setdefault(_qid(r["league"]), {"name": r.get("leagueLabel", ""), "above": None, "below": None, "seasons": {}})
            L["above"] = _qid(r["above"]) if r.get("above") else L["above"]
            L["below"] = _qid(r["below"]) if r.get("below") else L["below"]
            S = L["seasons"].setdefault(_qid(r["season"]), {"label": r.get("seasonLabel", ""), "start": r["start"][:10], "clubs": {}})
            S["clubs"][_qid(r["club"])] = {"ext_id": _qid(r["club"]), "name": r.get("clubLabel", ""), "dissolved": (r.get("dissolved") or "")[:10] or None}
        have_season = {q for q, L in leagues.items() if any(len(s["clubs"]) >= 6 for s in L["seasons"].values())}
        for r in self._rows(_MEMBER_Q, country):                   # undated fallback, only for leagues without season participants
            q = _qid(r["league"])
            L = leagues.setdefault(q, {"name": r.get("leagueLabel", ""), "above": None, "below": None, "seasons": {}})
            L["above"] = L["above"] or (_qid(r["above"]) if r.get("above") else None)
            L["below"] = L["below"] or (_qid(r["below"]) if r.get("below") else None)
            if q not in have_season:
                S = L["seasons"].setdefault("membership", {"label": "current P118 membership (undated)", "start": self.as_of, "clubs": {}})
                S["clubs"][_qid(r["club"])] = {"ext_id": _qid(r["club"]), "name": r.get("clubLabel", ""), "dissolved": (r.get("dissolved") or "")[:10] or None}
        tiers = tier_chain(leagues)
        out = []
        for q, L in leagues.items():
            started = [s for s in L["seasons"].values() if s["start"] <= self.as_of]
            if not started:
                continue
            S = max(started, key=lambda s: (s["start"], len(s["clubs"])))
            sid = [k for k, v in L["seasons"].items() if v is S][0]
            uid = f"wikidata:{q}:{sid}"
            self._clubs[uid] = [c for c in S["clubs"].values() if not (c["dissolved"] and c["dissolved"] <= self.as_of)]
            out.append({"uid": uid, "source": self.name, "ext_id": q, "country": country, "name": L["name"], "tier": tiers.get(q), "season": S["label"],
                        "season_start": S["start"], "status": "undated-membership" if sid == "membership" else "season-participants",
                        "retrieved": time.strftime("%Y-%m-%d"), "licence": self.licence,
                        "note": "" if tiers.get(q) else "no level chain: place in the pyramid unknown (never guessed)"})
        return out

    def fetch(self, comp: dict) -> List[dict]:
        if comp["uid"] not in self._clubs:
            self.discover(comp["country"])
        return self._clubs.get(comp["uid"], [])


def tier_chain(leagues: dict) -> Dict[str, int]:
    referenced = {L["above"] for L in leagues.values() if L["above"]}
    tiers = {q: 1 for q, L in leagues.items() if L["above"] is None and (L["below"] or q in referenced)}
    changed = True
    while changed:
        changed = False
        for q, L in leagues.items():
            if q in tiers:
                continue
            if L["above"] in tiers:
                tiers[q] = tiers[L["above"]] + 1; changed = True
            elif L["below"] in tiers and tiers[L["below"]] > 1:
                tiers[q] = tiers[L["below"]] - 1; changed = True
    return tiers


def _urlq(s: str) -> str:
    import urllib.parse
    return urllib.parse.quote(s)


_HEADER = re.compile(r"^=\s*(?P<country>[^|]+?)\s*\|\s*(?P<league>.+?)\s+(?P<season>\d{4}(?:[/-]\d{2,4})?)\s*$")
_MATCH = re.compile(r"^\s*(?:\d{1,2}[:.]\d{2}\s+)?(?P<h>.+?)\s{1,}v\s{1,}(?P<a>.+?)\s{2,}(?:\d+-\d+|-)|^\s*(?:\d{1,2}[:.]\d{2}\s+)?(?P<h2>\S.*?)\s+v\s+(?P<a2>\S.*?)\s*$")


class OpenFootballAdapter(Adapter):
    name = "openfootball"
    licence = "CC0-1.0"
    live = False
    terms = "Public-domain Football.TXT data; read from local clones (git clone), no scraping."

    def __init__(self, root: str):
        self.root = Path(root)

    def discover(self, country: str) -> List[dict]:
        out = []
        for f in sorted(self.root.rglob("*.txt")):
            try:
                head = next((ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("=")), "")
            except OSError:
                continue
            m = _HEADER.match(head)
            if not m or (country and not _same_country(m["country"], country)):
                continue
            rel = str(f.relative_to(self.root)).replace("\\", "/")
            out.append({"uid": f"openfootball:{rel}", "source": self.name, "ext_id": rel, "country": country or m["country"], "name": m["league"], "tier": None,
                        "season": m["season"], "season_start": None, "status": "season-file", "retrieved": time.strftime("%Y-%m-%d"), "licence": self.licence,
                        "note": "tier not given by this source"})
        return out

    def fetch(self, comp: dict) -> List[dict]:
        text = (self.root / comp["ext_id"]).read_text(encoding="utf-8")
        teams = {}
        for ln in text.splitlines():
            m = _MATCH.match(ln)
            if m:
                for t in (m["h"] or m["h2"], m["a"] or m["a2"]):
                    t = re.sub(r"\s+\d+-\d+.*$", "", t).strip()
                    teams[core(t)] = t
        return [{"ext_id": k.replace(" ", "-"), "name": v, "dissolved": None} for k, v in sorted(teams.items())]


def _same_country(a: str, b: str) -> bool:
    return core(a) == core(b) or core(a).startswith(core(b)) or core(b).startswith(core(a))


class PackAdapter(Adapter):
    """User database packs: {"manifest": {...}, "clubs": [...], "sha256": <of the canonical clubs JSON>}. Checked before import."""
    name = "packs"
    licence = "per pack (declared in the manifest)"
    live = False
    terms = "Local files supplied by the user; checksum verified; the pack's own licence is recorded and never assumed."

    def __init__(self, directory: str):
        self.dir = Path(directory)

    @staticmethod
    def checksum(clubs: list) -> str:
        return hashlib.sha256(json.dumps(clubs, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()

    def load(self, path: Path) -> dict:
        pack = json.loads(path.read_text(encoding="utf-8"))
        if pack.get("sha256") != self.checksum(pack.get("clubs", [])):
            raise ValueError(f"pack {path.name}: checksum mismatch - refusing to import")
        if not pack.get("manifest", {}).get("licence"):
            raise ValueError(f"pack {path.name}: manifest has no licence - refusing to import")
        return pack

    def discover(self, country: str) -> List[dict]:
        out = []
        for f in sorted(self.dir.glob("*.pack.json")):
            pack = self.load(f)
            m = pack["manifest"]
            comps = {}
            for c in pack["clubs"]:
                if country and c.get("country") != country:
                    continue
                comps.setdefault((c["country"], c.get("competition", "")), 0)
                comps[(c["country"], c.get("competition", ""))] += 1
            for (ct, nm), n in comps.items():
                out.append({"uid": f"packs:{m['name']}:{ct}:{nm}", "source": self.name, "ext_id": f"{m['name']}:{nm}", "country": ct, "name": nm, "tier": None, "season": m.get("season"),
                            "season_start": None, "status": "pack", "retrieved": m.get("created"), "licence": m["licence"], "note": f"pack {m['name']} {m.get('version', '')}"})
        return out

    def fetch(self, comp: dict) -> List[dict]:
        pname = comp["uid"].split(":")[1]
        for f in self.dir.glob("*.pack.json"):
            pack = self.load(f)
            if pack["manifest"]["name"] == pname:
                return [{"ext_id": c.get("ext_id") or core(c["name"]), "name": c["name"], "dissolved": None} for c in pack["clubs"]
                        if c.get("country") == comp["country"] and c.get("competition", "") == comp["name"]]
        return []


class TransfermarktAdapter(Adapter):
    """Local-data only. Transfermarkt's terms do not allow bulk automated access, so there is NO live crawling here; the legacy
    scraper endpoints stay available but are gated (see main.py). This adapter reads already-cached upstream-format responses
    (``/competitions/{id}/clubs`` JSON files) from a directory and keeps their provenance."""
    name = "transfermarkt"
    licence = "proprietary - local cache for private research only; not redistributable"
    live = False
    terms = "No live automated access unless the owner explicitly approves it (FDS_LIVE_ALLOWED); never bypasses blocks or CAPTCHAs."

    def __init__(self, cache_dir: Optional[str]):
        self.dir = Path(cache_dir) if cache_dir else None

    def discover(self, country: str) -> List[dict]:
        out = []
        if not self.dir or not self.dir.exists():
            return out
        for f in sorted(self.dir.glob("competitions__*__clubs*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if "clubs" not in d:
                continue
            out.append({"uid": f"transfermarkt:{d.get('id', f.stem)}:{d.get('seasonId', '')}", "source": self.name, "ext_id": f.name, "country": country, "name": d.get("name") or d.get("id", f.stem),
                        "tier": None, "season": d.get("seasonId"), "season_start": None, "status": "local-cache", "retrieved": time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)),
                        "licence": self.licence, "note": "country/tier are not in the cached response; assigned by the caller"})
        return out

    def fetch(self, comp: dict) -> List[dict]:
        d = json.loads((self.dir / comp["ext_id"]).read_text(encoding="utf-8"))
        return [{"ext_id": str(c.get("id")), "name": c.get("name", ""), "dissolved": None} for c in d.get("clubs", [])]


class SofascoreAdapter(Adapter):
    """Placeholder with an explicit contract: Sofascore offers no free licence for bulk/automated use, so no live access is
    implemented and none will be added without the owner's written approval; data can arrive only through database packs."""
    name = "sofascore"
    licence = "proprietary - no free licence for bulk use"
    live = False
    terms = "No live access; use database packs prepared from permitted exports."

    def discover(self, country: str) -> List[dict]:
        return []

    def fetch(self, comp: dict) -> List[dict]:
        return []


def build_adapters(http: Http, of_root: Optional[str], packs_dir: Optional[str], tm_cache: Optional[str]) -> Dict[str, Adapter]:
    a: Dict[str, Adapter] = {"wikidata": WikidataAdapter(http), "transfermarkt": TransfermarktAdapter(tm_cache), "sofascore": SofascoreAdapter()}
    if of_root:
        a["openfootball"] = OpenFootballAdapter(of_root)
    if packs_dir:
        a["packs"] = PackAdapter(packs_dir)
    return a
