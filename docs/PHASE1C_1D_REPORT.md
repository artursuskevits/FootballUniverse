# Phase 1C + start of 1D - report (2026-12-02)

## Implemented
- Foundation fixes: official 211 FIFA associations (`db/fifa_members.txt`); player vs staff lifecycles (staff do not retire by player ageing, former players keep identity); SQLite catalog vs NumPy consistency checks; single-writer save lock; synthetic data labelled as such.
- Football Browser v0 (FastAPI `api/`, React+TS `web/`): world create/load/save, home with champions, confederations, 211 associations, association/competition/club/player/staff profiles, global search, filterable/sortable server-paged player list, time advance with progress.
- Visibility: only a public "perceived rating" (1-20, noise about +-3) is exposed; ability/potential are not returned, sortable or filterable. Scouting reports are shown as "Not implemented yet".
- Phase 1D start: national calendars, round-robin leagues of any size, 7 formations chosen by coach, Poisson match model, standings, match history, per-player/club/competition/season stats, season close with promotion/relegation.

## Verification
- pytest: 80 passed. `npm run build` OK (196 kB JS).
- Real browser: world creation, time advance + UI refresh, confederation -> association -> league table -> club -> player chain, global search, player filters (FWD, age>=30, rating>=14).
- API: sort by `ability`/`potential`/`rating` rejected (400); responses contain no ability/potential fields. Save -> load: identical state hash, 0 invariant violations.
- Large world (12,000 clubs, 336,000 players): creation ~2 s; one simulated year 35.8 s (150,040 matches); list/filter/search queries 3-270 ms (first call builds the name index).

## Not implemented
Cups, continental and international competitions, playoffs, head-to-head tiebreaks, substitutions/injuries, team entities (reserves/youth/national), scouting, transfers, economy, director career. World starts 1 Jul, so spring-start leagues wait for their first season. Real data import is blocked pending a permitted source (see DATA_SOURCES.md).

## Run
See README (`fu-serve`, `npm run build` in `web/`).
