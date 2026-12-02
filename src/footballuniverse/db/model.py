"""Canonical, provider-independent data model. Adapters map provider payloads into these records; nothing downstream
knows which provider a record came from except through ``Provenance`` and ``ExternalRef``."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Provenance:
    """Where one field value came from. ``license`` is free text describing known terms; ``'unverified'`` if unknown."""
    source: str                    # e.g. "synthetic:v1", "legacy:transfermarkt-derived", "sofascore", "custom:<pack>"
    retrieved_at: str = ""         # ISO date/time of retrieval or generation
    license: str = "unverified"
    confidence: float = 1.0        # 0..1
    raw_ref: str = ""              # provider-side id/URL/file reference


@dataclass(frozen=True)
class ExternalRef:
    provider: str                  # "transfermarkt" | "sofascore" | "legacy" | ...
    entity_type: str               # "club" | "person" | "competition" | "association"
    external_id: str
    method: str = "provider-id"    # how the link was established: provider-id | exact-key | manual | candidate
    confidence: float = 1.0


@dataclass
class CompetitionRecord:
    name: str
    kind: str                      # league | cup | continental | international
    assoc_code: str = ""           # owning association (domestic), empty for continental/international
    confed_code: str = ""          # owning confederation (continental), empty for domestic
    tier: int = 1
    strength: float = 50.0         # 0..100 competition strength (feeds attribute derivation)
    refs: list = field(default_factory=list)
    provenance: Provenance | None = None


@dataclass
class ClubRecord:
    name: str
    assoc_code: str
    competition_name: str = ""
    reputation: int = 50
    refs: list = field(default_factory=list)
    provenance: Provenance | None = None


@dataclass
class PersonRecord:
    name: str
    birth_day: int                 # day ordinal, see calendar.py; 0 = unknown
    nation_code: str               # association code
    role: str = "player"           # player | staff
    position: str = ""             # GK | DEF | MID | FWD for players; coach role for staff
    club_name: str = ""
    refs: list = field(default_factory=list)
    provenance: Provenance | None = None
    field_provenance: dict = field(default_factory=dict)   # field -> Provenance (per-field origin)


@dataclass
class PlayerSeasonStat:
    """Season statistics of a person for one (competition, club) split; never attributed to an end-of-season club."""
    provider: str
    person_ref: str
    competition_ref: str
    club_ref: str
    season: str
    minutes: int
    matches: int
    goals: int = 0
    assists: int = 0
    rating: float | None = None
    xg: float | None = None
