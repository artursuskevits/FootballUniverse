# Progress report: calendar, cups, continental tournaments, real data, design system

## Done and verified (tests green, large-world run clean)
- **Knockout engine** (`cups.py`): national cups, super cups, two-leg ties, extra time, penalties, neutral finals.
- **Calendar conflict resolution**: busy-day map, minimum rest, postponement, seasons close after cups; consistency check for rest violations.
- **Per-competition format snapshot** (`cups.cfg*` columns): a started competition keeps the format it started with; changing the global default does not alter it (test `test_format_snapshot_survives_global_config_change`). Legacy rows (cfg=0) fall back to defaults. Schema version 3.
- **Continental tournaments** (`continental.py`) for all six confederations, two per confederation per year: qualification by last league finish and an association coefficient ranking (5-year window with a strength-based prior), slot depth table, pot-seeded groups of 4 (association clashes minimised and reported), double round robin, top two to a two-legged knockout, single neutral final, prize money recorded as `PrizesAwarded` events (no balances change yet), winners/runners-up in `season_results`. **Formats, slot tables, coefficient formula and prizes are SYNTHETIC approximations and labelled so in API/UI.**
- API `/api/competitions/{id}/groups`, bracket excludes group matches; UI Groups/Bracket/History tabs for continental competitions.
- Large world (348k players), 3 simulated years: 43-52 s per year, 36 continental tournaments all finished, competition consistency and world invariants clean. Reload-mid-tournament equals continuous run; same seed reproducible.
- Real/hybrid world modes from the local legacy dataset (offline, deduplicated): 22,230 real players, 821 real clubs, 58 leagues in 53 countries (see PHASE1C_1D_REPORT / DATA_SOURCES). Transfermarkt API provider is cache-first, live calls disabled unless explicitly enabled and ToS-acknowledged; none were made.
- Design system (DESIGN.md, tokens, sidebar, Ctrl+K, history, breadcrumbs, bookmarks, compact mode).
- Sofascore capability map: `docs/SOFASCORE_MAP.md` (research only, nothing verified against live responses; recommendation: no production dependency).

## NOT done (no fake data was added for these)
- National teams, World Cup, continental national championships, qualifiers, international windows.
- FM-style attribute set, multi-position proficiency, hidden personality (only ability/potential exist).
- Match-sim upgrades (substitutions, fatigue, injuries, cards, suspensions, ratings, coach philosophies).
- Youth/reserve teams; FIFA Club World Cup; real continental regulations.
- Browser: country/club rankings pages, coach profiles, match reports, player comparison, saved filters, configurable columns.
- History archiving for multi-decade runs (matches table grows ~200k rows/year at 348k players; archiving not yet implemented).
- Multi-seed decade-scale autonomous runs; only 3-year large and 5-year small runs done.
- Direction B remainder: importing provider squad records beyond the cache; coverage reports.
- `git push`: FootballUniverse has no remote configured.

## Update 2026-12-02 (end of session)
Implemented and verified: Liechtenstein clubs via registry (tests in `tests/test_regulations.py`), cup entry by registration, host-league qualification filter, profile import, newest-file raw merge, squad top-up for the 4 formerly skipped clubs, api `bracket` restored. Approximate/labelled: club reputation 30 and squads of registry clubs, squad top-ups, ability estimated from market value, synthetic tournament formats, NT binding rule. Long runs: only small 100y seed 1 (see NEXT_SESSION.md). Remaining: see NEXT_SESSION.md.

## Update 2026-12-03
Provenance of real data corrected (market values, contracts); 211-association coverage report; source and special-case audits (research, mostly PARTIAL); regulations status codes; 100-season x 3 seeds long runs with windowed metrics (earlier concentration drop = aggregation artefact). Approximate: ability from real value (estimate); everything in the special-case audit that is PARTIAL/UNKNOWN. Not done: CC0 importers, real confederation formats, history archive, medium/large runs, new Browser pages.
