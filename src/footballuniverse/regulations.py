"""Versioned competition regulations as DATA (``data/regulations_v<N>.json``), not exceptions scattered through code.

A world takes a snapshot of the regulations when it is created (``w.meta['regulations']``), so editing the file never changes
a world that already started. Unknown is not absent: an association without an entry (or a null field) is *unaudited*.

Separate concepts (never interchangeable): geographic country of a club, football association it is registered with
(``clubs.assoc_id``), confederation, competition organiser (``comps.assoc_id``), pyramid membership (``clubs.comp_id``),
and the right of international qualification (decided in ``continental`` from these rules).
"""
from __future__ import annotations

import json
from pathlib import Path

VERSION = 2
_DATA = Path(__file__).with_name("data")


def load(version: int = VERSION) -> dict:
    return json.loads((_DATA / f"regulations_v{version}.json").read_text(encoding="utf-8"))


def snapshot(w, version: int = VERSION) -> dict:
    if "regulations" not in w.meta:
        w.meta["regulations"] = load(version)
    return w.meta["regulations"]


def entry(reg: dict, code: str) -> dict:
    return next((e for e in reg["entries"] if e["code"] == code), {})


def codes_without_national_league(reg: dict | None = None) -> set:
    reg = reg or load()
    return {e["code"] for e in reg["entries"] if e.get("has_national_league") is False}


def is_closed(w, assoc_code: str, tier: int) -> bool:
    return tier in (entry(snapshot(w), assoc_code).get("closed_league_tiers") or [])


def qualifies_via_cup(w, assoc_code: str) -> bool:
    return entry(snapshot(w), assoc_code).get("intl_qualification_via") == "cup"


def registered_clubs(reg: dict | None = None) -> list:
    """Clubs that the regulations say exist for an association, independent of whether the association has a league:
    ``[(assoc_code, club_entry), ...]``. A missing league never removes a club."""
    reg = reg or load()
    return [(e["code"], c) for e in reg["entries"] for c in e.get("registered_clubs", [])]


def cross_pyramid_route(reg: dict | None, registered_code: str) -> str:
    """How clubs registered with ``registered_code`` but playing in another association's pyramid reach international
    competitions: 'own_association' (default, also when UNKNOWN: never silently take a host place), 'host_pyramid', 'own_and_host'."""
    e = entry(reg or load(), registered_code)
    return (e.get("cross_pyramid_qualification") or {}).get("route", "own_association")


def registered_cross_pyramid(reg: dict | None = None) -> list:
    """``[(registered code, club name, host code), ...]`` clubs that are registered with one association and play in another pyramid."""
    reg = reg or load()
    return [(e["code"], c["name"], c["plays_in"]) for e in reg["entries"] for c in e.get("registered_cross_pyramid", [])]
