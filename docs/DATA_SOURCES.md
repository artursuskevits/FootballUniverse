# Data sources (Transfermarkt, Sofascore) - research status 2026-12-02

Principle: the importer is an independent subsystem; the core only knows the canonical model (`db/model.py`).
Adapters: `TransfermarktProvider`, `SofascoreProvider` (`db/providers.py`). Identity: `db/matching.py` (never by name alone).
Network access is disabled in code (`NetworkTransport` refuses). No mass import or pilot runs without separate approval.

## Sofascore (unofficial API, base `api.sofascore.com/api/v1/`)
Sources read: `probberechts/soccerdata` `sofascore.py` + docs (Apache-2.0), `apdmatos/sofascore-api` (MIT; only a Swagger doc server
with 2 paths), `robots.txt`. Sofascore Terms of Use page was unreadable (navigation only) => ToS NOT verified.

| Need | Status | Evidence |
|---|---|---|
| Global competition catalogue | partial | `config/default-unique-tournaments/EN/football` (curated "default" list, not proven exhaustive); `sport/football/categories` (apdmatos spec) |
| Auto-discovery of all 6 confederations | NOT supported | categories have id/name/slug/alpha2, no confederation field; mapping category->association->confederation must be ours (needs refdata + alias table). Unverified whether international/continental categories exist |
| Seasons | yes | `unique-tournament/{id}/seasons` |
| Standings | yes | `.../season/{sid}/standings/total` |
| Historical results | yes | `.../rounds`, `.../events/round/{n}` (status.code 100 = finished) |
| Clubs/squads, player profiles, managers | unverified | no reader code seen in either repo |
| Player season stats (batch per tournament) | unverified | no endpoint found in sources read; per-player requests must not be assumed |
| Detailed match stats / lineups / incidents | unverified | same |
Access: no Cloudflare/rate-limit info in docs; soccerdata warns scraping breaks on site changes; last-commit dates not seen.
Implemented offline (fixture-tested): competitions, seasons, standings, results. Everything else raises `CapabilityUnavailable`.
Next research step (needs approval + ToS review): inspect the public site's network calls manually for team squad, player
profile and `top-players`-style tournament statistics endpoints, then enable capabilities one by one with fixtures.

## Transfermarkt
Legacy importer cached "tmapi-alpha" payloads (`player_{id}.json`: `data.id/name/lifeDates.dateOfBirth/nationalityDetails`;
`club_{id}_squad.json`). Adapter covers `player` and `squad` over these shapes. ToS unreadable earlier; redistribution unknown.

## Stats -> 1-20 attributes
`db/attributes.py` (experimental): prior from competition strength and age, shrunk toward statistics by reliability
`minutes/(minutes+900)` (halved below 450 min), position-specific per-90 benchmarks, multiple club/competition lines
weighted by minutes. Hidden potential is never derived here. Real calibration needs real statistics (not available yet).

## Provenance
Catalog table `provenance(entity_id, field, source, retrieved_at, license, confidence, raw_ref)`; synthetic records are
`synthetic:v1`, legacy imports `legacy:transfermarkt-derived` with license `unverified` (birth date flagged as estimated from age).

## Terms of service finding (2026-12-02, supplied by the project owner)
Both Transfermarkt (`/intern/anb`) and Sofascore (terms and conditions) restrict automated collection. Consequences:
- No scraping or unofficial-API calls are made; `NetworkTransport` stays disabled; adapters work only on files supplied offline.
- Real data requires a permitted route: a licensed data feed/API agreement, or openly licensed datasets (to be researched; check licence per dataset).
- World creation never depends on imports: the synthetic generator (`meta data_origin = synthetic`) is the default and is labelled as such in the UI.

## 2026-12-03 additions
See `docs/SOURCES_AUDIT_2026-12.md` (licence verdicts per source), `docs/GLOBAL_COVERAGE.md` (per association) and `docs/SPECIAL_CASES_AUDIT_2026-12.md`. Provenance finding: the legacy `generated` market values/contracts/wages/attributes were computed by the old engine; only raw-cache and profile values are imported as real (see NEXT_SESSION.md).
