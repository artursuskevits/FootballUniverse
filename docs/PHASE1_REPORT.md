# Phase 1 report (1A World Foundation + 1B Global Database)

Date: 2026-12-02. Result: 49 pytest tests pass (`.venv\Scripts\python -m pytest`, ~4.5 s). Legacy: 51 unittest pass, git tree clean.

## Components
**1A** (`src/footballuniverse/`): stable 64-bit ids with kind tag, never reused (`ids`); independent named RNG streams, order-free,
state-saved (`rng`); day-precision calendar (`calendar`); append-only event log with sequence + SHA-256 hash chain in SQLite (`events`);
command bus shared by user/AI, executed only at day boundaries, rejected commands leave the world unchanged (`commands`);
columnar NumPy entity tables + `World` + exact `state_hash` (`state`); placeholder living systems: monthly development/finance,
yearly retirement + youth intake (`systems`); driver with safe stop points and "poisoned world" on mid-day failure (`sim`);
atomic snapshots: temp dir + fsync + per-file SHA-256 manifest + atomic CURRENT pointer + fallback to previous snapshot +
event-log truncation + chain verification + schema-version guard (`persistence`); invariants and health metrics (`invariants`);
headless runner `fu-run`.
**1B** (`db/`): 6 confederations / 211 associations reference (`refdata`); canonical model with per-field provenance (`model`);
SQLite catalog with versioning and 14 integrity checks (`catalog`); deterministic synthetic generator at tiny/small/medium/large
scales covering all 211 associations (`generator`); independent `TransfermarktProvider` / `SofascoreProvider` over fixtures with
network hard-disabled (`providers`); identity matching that never merges by name alone (`matching`); experimental stats->1-20
attribute estimator (`attributes`); read-only legacy importer, custom database packs (all-or-nothing), catalog->world loader
(`importers`, `loader`).

## Decisions
Python+NumPy hot state, SQLite for events/catalog; snapshots instead of replaying events (event log is history + tamper evidence);
retired people/clubs are flagged, never removed; hidden columns (`ability`, `potential`) are tagged on tables for the future
visibility layer; Sofascore/Transfermarkt are interchangeable behind one canonical model; legacy data stays out of git.

## Measurements (this machine)
large synthetic world: 12,000 clubs, 348,000 persons generated + catalog written in 1.7 s; one simulated year 1.9 s; save 0.4 s;
load 0.3 s with identical state hash; invariants clean. These are foundation systems only, not real match simulation.

## Tests cover
Continuous run == run-after-reload (exact hash, repeated save/load cycles, commands), world independence, retired ids stable and not
reused, fault injection at 4 save stages, corrupted snapshot fallback, tampered event log, event truncation, schema guard, poisoned
world, invariants detection, 3 seeds x 20 years health metrics, 211/6 coverage, generator determinism, provider fixtures,
capability refusal, no name-only merges, attribute rules, legacy import (22k legacy players), custom packs, catalog version guard.

## Problems found / caveats
- 211 association list was written from memory; one entry (New Caledonia) is flagged unverified to reach 211 (Q-1B-1).
- Sofascore/Transfermarkt ToS unreadable; Sofascore squads, player stats and match stats endpoints unverified; no confederation field
  in Sofascore categories, so automatic six-confederation discovery needs our own category->association mapping (docs/DATA_SOURCES.md).
- Legacy import needs country aliases extended (unmatched countries are reported, not guessed); legacy gives age only -> estimated birth date.
- Systems are placeholders: no matches, transfers, contracts, finance depth. Ability from catalog loader is a placeholder.
- Windows cannot fsync directories (best-effort); concurrent writers to one world dir are not locked yet.
- Event log stores every retirement individually; at large scale consider batching.

## Not implemented
1C Browser, 1D simulation, 1E transfers, 1F dynamic world, 1G director career; API/React; any network import; columnar stats archive.

## Proposed next step
Phase 1C Football Browser v0 (read API with the visibility layer from `experiments/phase05/browser_api.py`) together with the start of
1D (competition calendars, fixtures, match results with per-club/competition stats split), after the owner decides on the data-source ToS questions.
