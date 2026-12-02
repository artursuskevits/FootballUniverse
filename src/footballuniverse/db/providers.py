"""Independent source adapters over one canonical model.

Nothing in the core depends on a particular provider. Each adapter:
  * declares ``ProviderInfo`` (licence/ToS status, what is verified) and its ``capabilities``;
  * talks to the outside only through a ``Transport`` (offline fixtures by default);
  * maps raw payloads to canonical records with provenance and external references.

NETWORK POLICY: ``NetworkTransport`` is intentionally non-functional. No mass or pilot import runs without a separate
approval after a Terms-of-Service review (docs/DATA_SOURCES.md). Adapters never try to bypass access restrictions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from ..calendar import ymd_to_day
from .model import (CompetitionRecord, ExternalRef, PersonRecord, PlayerSeasonStat, Provenance)


class CapabilityUnavailable(NotImplementedError):
    """The provider (or our verified knowledge of it) does not support this operation."""


class NetworkDisabled(RuntimeError):
    pass


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    license_status: str            # free text, e.g. "ToS unreadable - unverified"
    tos_checked: bool
    redistribution_allowed: bool | None   # None = unknown
    notes: str = ""


class Transport(Protocol):
    def get(self, path: str, params: dict | None = None) -> dict: ...


class FixtureTransport:
    """Serves canned payloads keyed by path; used for offline development and tests."""

    def __init__(self, payloads: dict):
        self.payloads = payloads
        self.calls: list = []

    def get(self, path: str, params: dict | None = None) -> dict:
        self.calls.append((path, params))
        if path not in self.payloads:
            raise KeyError(f"no fixture for {path}")
        return self.payloads[path]


class NetworkTransport:
    """Deliberately refuses to connect. Enabling real network access requires a separate decision and ToS review."""

    def __init__(self, enabled: bool = False, tos_acknowledged: bool = False):
        self.enabled, self.tos_acknowledged = enabled, tos_acknowledged

    def get(self, path: str, params: dict | None = None) -> dict:
        raise NetworkDisabled("network access is disabled in this build (see docs/DATA_SOURCES.md)")


class SourceProvider:
    info: ProviderInfo
    capabilities: frozenset = frozenset()

    def __init__(self, transport: Transport):
        self.transport = transport

    def _need(self, cap: str) -> None:
        if cap not in self.capabilities:
            raise CapabilityUnavailable(f"{self.info.name}: '{cap}' not verified/supported")

    def provenance(self, raw_ref: str = "", confidence: float = 1.0, retrieved_at: str = "") -> Provenance:
        return Provenance(self.info.name, retrieved_at, self.info.license_status, confidence, raw_ref)

    # canonical operations; unsupported ones raise CapabilityUnavailable
    def competitions(self) -> list:
        raise CapabilityUnavailable(f"{self.info.name}: competitions")

    def seasons(self, competition_ref: str) -> list:
        raise CapabilityUnavailable(f"{self.info.name}: seasons")

    def standings(self, competition_ref: str, season_ref: str) -> list:
        raise CapabilityUnavailable(f"{self.info.name}: standings")

    def results(self, competition_ref: str, season_ref: str) -> list:
        raise CapabilityUnavailable(f"{self.info.name}: results")

    def squad(self, club_ref: str) -> list:
        raise CapabilityUnavailable(f"{self.info.name}: squad")

    def player(self, player_ref: str):
        raise CapabilityUnavailable(f"{self.info.name}: player")

    def season_stats(self, competition_ref: str, season_ref: str) -> list:
        """Batch statistics for a whole competition-season (preferred over per-player requests)."""
        raise CapabilityUnavailable(f"{self.info.name}: season_stats")


# ----------------------------------------------------------------------------------------------- Sofascore
class SofascoreProvider(SourceProvider):
    """Unofficial JSON API (api.sofascore.com/api/v1). Endpoints below are the ones seen in soccerdata's reader
    (Apache-2.0); every other capability is UNVERIFIED and therefore not enabled. Terms of Service could not be read
    (page returned navigation only), so nothing may be fetched from the network by default."""

    info = ProviderInfo("sofascore", "ToS unreadable; unofficial API; unverified", False, None,
                        "robots.txt covers www only. Endpoint stability unknown; library docs warn that site changes break it.")
    capabilities = frozenset({"competitions", "seasons", "standings", "results"})
    PATHS = {
        "competitions": "config/default-unique-tournaments/EN/football",
        "seasons": "unique-tournament/{tid}/seasons",
        "standings": "unique-tournament/{tid}/season/{sid}/standings/total",
        "rounds": "unique-tournament/{tid}/season/{sid}/rounds",
        "events": "unique-tournament/{tid}/season/{sid}/events/round/{rnd}",
    }
    # unverified, listed for the research backlog only (NOT enabled): categories list, team squads, player profile,
    # manager, player season statistics (per tournament/top players), lineups, match statistics, incidents.

    def competitions(self) -> list:
        self._need("competitions")
        data = self.transport.get(self.PATHS["competitions"])
        out = []
        for t in data.get("uniqueTournaments", []):
            cat = t.get("category") or {}
            rec = CompetitionRecord(name=t["name"], kind="league", assoc_code=(cat.get("slug") or ""),
                                    refs=[ExternalRef("sofascore", "competition", str(t["id"]))],
                                    provenance=self.provenance(f"unique-tournament/{t['id']}"))
            rec.category = {"id": cat.get("id"), "name": cat.get("name"), "slug": cat.get("slug")}  # type: ignore[attr-defined]
            out.append(rec)
        return out

    def seasons(self, competition_ref: str) -> list:
        self._need("seasons")
        data = self.transport.get(self.PATHS["seasons"].format(tid=competition_ref))
        return [{"season_ref": str(s["id"]), "name": s.get("name"), "year": s.get("year")} for s in data.get("seasons", [])]

    def standings(self, competition_ref: str, season_ref: str) -> list:
        self._need("standings")
        data = self.transport.get(self.PATHS["standings"].format(tid=competition_ref, sid=season_ref))
        rows = []
        for st in data.get("standings", []):
            for r in st.get("rows", []):
                rows.append({"team_ref": str(r["team"]["id"]), "team": r["team"]["name"], "played": r.get("matches"),
                             "won": r.get("wins"), "drawn": r.get("draws"), "lost": r.get("losses"),
                             "gf": r.get("scoresFor"), "ga": r.get("scoresAgainst"), "points": r.get("points")})
        return rows

    def results(self, competition_ref: str, season_ref: str) -> list:
        self._need("results")
        rounds = self.transport.get(self.PATHS["rounds"].format(tid=competition_ref, sid=season_ref)).get("rounds", [])
        out = []
        for rd in rounds:
            n = rd.get("round")
            data = self.transport.get(self.PATHS["events"].format(tid=competition_ref, sid=season_ref, rnd=n))
            for e in data.get("events", []):
                if (e.get("status") or {}).get("code") != 100:     # 100 = finished
                    continue
                out.append({"event_ref": str(e["id"]), "round": n, "ts": e.get("startTimestamp"),
                            "home_ref": str(e["homeTeam"]["id"]), "away_ref": str(e["awayTeam"]["id"]),
                            "home_goals": (e.get("homeScore") or {}).get("current"),
                            "away_goals": (e.get("awayScore") or {}).get("current")})
        return out


# ------------------------------------------------------------------------------------------- Transfermarkt
class TransfermarktProvider(SourceProvider):
    """Adapter for the 'tmapi-alpha'-style payloads the legacy importer cached (data.id, data.name,
    data.lifeDates.dateOfBirth, data.nationalityDetails...). ToS could not be read, so network use stays disabled."""

    info = ProviderInfo("transfermarkt", "ToS unreadable; derived data redistribution unknown", False, None,
                        "Legacy cache layout only; live endpoints unverified.")
    capabilities = frozenset({"player", "squad"})

    def __init__(self, transport: Transport, nationality_resolver: Callable[[int], str] | None = None):
        super().__init__(transport)
        self.nationality_resolver = nationality_resolver or (lambda nid: "")

    def player(self, player_ref: str) -> PersonRecord:
        self._need("player")
        d = self.transport.get(f"player_{player_ref}")["data"]
        dob = (d.get("lifeDates") or {}).get("dateOfBirth")
        birth = 0
        if dob:
            y, m, dd = (int(x) for x in dob[:10].split("-"))
            birth = ymd_to_day(y, m, dd)
        nid = ((d.get("nationalityDetails") or {}).get("nationalities") or {}).get("nationalityId") or 0
        prov = self.provenance(f"player/{d['id']}")
        rec = PersonRecord(name=d["name"], birth_day=birth, nation_code=self.nationality_resolver(int(nid)),
                           refs=[ExternalRef("transfermarkt", "person", str(d["id"]))], provenance=prov,
                           field_provenance={"name": prov, "birth_day": prov if dob else Provenance("unknown", confidence=0.0),
                                             "nation_code": prov})
        return rec

    def squad(self, club_ref: str) -> list:
        self._need("squad")
        d = self.transport.get(f"club_{club_ref}_squad")["data"]
        return [str(p["playerId"]) for p in d.get("squad", [])]
