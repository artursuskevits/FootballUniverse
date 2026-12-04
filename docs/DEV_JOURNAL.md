# DEV JOURNAL — historical session reports

Moved here from `NEXT_SESSION.md` on 2026-12-03 (Competition Engine B–D session) so that NEXT_SESSION only describes the
current state. Entries are kept as written at the time; statements that were later superseded are listed under
"Corrected statements" at the end of this file and in `docs/DECISIONS.md`.


## Competition Engine E3 (2026-12-04): CONMEBOL and Concacaf
- Engine generalised (no per-confederation code): groups, cross-league phase, fixed quotas with bases, exclusive competition
  groups, allocation stages, calendar-year cycles, title-holder rules, previous-finalist berths, own club rankings, per-round extra
  time, all draws checked for prohibited pairs, date deviation metric (D-060..D-064).
- Data: `intl_conmebol_v1.json`, `intl_concacaf_v1.json` (Wikipedia; official PDFs 403 / concacaf.com 404, not bypassed; PARTIAL).
  Title holders checked by Transfermarkt id in the local catalog: Palmeiras 1023, Boca Juniors 189, Lanus 333, Toluca 1804,
  Alajuelense 6478, Mount Pleasant 68653.
- Bugs found while building: a club moving on from a finished round was taken for a double qualification (fixed: only pending
  places count); a vacant Recopa holder berth was filled from Libertadores qualifying (fixed: vacancy chains stay in one group);
  group matchdays required a 3-day gap, so the every-other-day Club Shield moved 64 matches (fixed: engine rest rule).
- Tests: `tests/test_intl_e3.py` (21, incl. save/load mid-qualification and mid-group-stage, determinism, prohibited pairs);
  `test_intl.py` / `test_intl_real.py` widened to three confederations (requirement change). Fast 263 green, full 375 green,
  stress 4/4 on the full pinned snapshot: build 253 s, three seasons 146 s, intl stress test 423 s, `IntlMatchMoved` 2 (was 249),
  `MatchRescheduled` 0, `MinimumRestWaived` 0. A before/after comparison run was stopped on the owner's instruction; the cause of
  the drop stays an unconfirmed hypothesis (NEXT_SESSION tech debt).

## Universal Competition Engine A+B (commit 9ea6a08), as recorded at the time
- **A done:** the "24-club limit" was the old one-round-per-week scheduler without a season window; 22 clubs already overran and the
  association silently skipped a season (real world: ENG, ESP, ARG, USA). `schedule.py` plans inside the window (weekends first, then
  Wednesdays), rejects infeasible formats (`ScheduleInfeasible`), logs `SeasonStartDelayed`. Wikidata's 24 is now
  `UNSTRUCTURED_TABLE_MAX`, a labelled data-quality heuristic, plus a calendar-feasibility gate. Audit: `experiments/league_size_audit.py`.
- **B core done:** `formats.py` + `stages.py` (league/knockout/aggregate stages, groups, inter-group legs, split + carry, Apertura/Clausura,
  playoffs, replays, final-order composition, reserved days for future stages). Schema 5 (v4 saves migrate). API standings are stage-aware
  (`?stage=`). Tests: `tests/test_competition_engine.py`.
- **Next:** finish B (head-to-head tiebreaks, other point schemes, byes/play-in), then C pyramids, D real national regulations, E international,
  F Browser pages. No real league has a real format assigned yet (all use the labelled engine default).
- National-team 0-3 forfeit (D-036) is still the temporary fallback; replacement (generated eligible pool or explicit simulation limit) not done.
- Network import still paused (Wikidata 429); nothing network-related was run this session.

## State (implemented and tested)
Core SoA world, event log, snapshots (SCHEMA 4), knockout/cup engine with per-competition format snapshot, calendar conflict resolution (international windows = blackout), continental club tournaments (synthetic formats), national teams (`nations.py`: Elo, call-ups, qualifiers, World Cup 48, continental championships), regulations as versioned data (`regulations_v2.json`, snapshot in `w.meta`), real/hybrid/synthetic modes, individual player profile import (exact birth dates, 2nd citizenships, foot, height), API + Football Browser pages (national teams, groups, brackets, club coverage box).

**Liechtenstein fix:** LIE has NO league but SEVEN clubs (FC Vaduz, Balzers, Triesen, Schaan, Ruggell, Triesenberg, USV Eschen/Mauren; source UEFA page, footer dated 2023-07-26). `db/registry.py` creates them in hybrid/real. Swiss divisions are missing from the dataset, so they have `comp_id=0`, are reported as `incomplete_coverage` in `w.meta["club_registry_coverage"]` and in the club profile API/UI, and play the LIE cup (cup entry = registration, not league membership). League-based European places go only to clubs registered with the organising association.

**Real import:** the 4 formerly skipped clubs (FC Pas de la Casa, Zaria Balti, CSF Speranta Nisporeni, Academia Chisinau; only 8-9 scraped players) are now kept and topped up with labelled `synthetic:squad-topup` players. 194 raw-only players belong to 9 TM clubs absent from the club list (names unknown offline) and stay out; 44 filler rows are not real. Raw merge takes the newest `updatedAt` when several files list a player (2463 such players).

## Known issues / temporary solutions
- Regression found and fixed: `api/queries.py::bracket` header was lost in commit b3703f6 (was on GitHub for a while).
- Real-mode ability/potential are ESTIMATED from market value (labelled); provenance of market values/contracts (scraped vs computed by the old engine) NOT yet verified.
- Synthetic formats for continental/NT competitions; real UEFA/CAF/AFC/CONMEBOL/CONCACAF/OFC regulations not implemented; Apertura/Clausura and Russia's exclusion not supported.
- National teams: no fatigue/injuries/suspensions (needs match-sim upgrade); simplified binding rule (not FIFA's full rules).
- Liechtenstein: cup-winner European qualification is an engine assumption NOT confirmed by the source; Swiss lower divisions absent -> clubs unplaced; reputation 30 and squads are approximations.
- Synthetic mode still gives LIE a league (documented fiction).
- Audit of the 211 associations is a scaffold (`docs/WORLD_FOOTBALL_AUDIT.md`); other special cases (FC Andorra, Welsh clubs, Derry City, NZ clubs in A-League, Canadian clubs in MLS) are only listed in regulations data, not exercised with real data. The audit for other "similar wrong assumptions" was partial (cup entrants and continental ranking fixed; not exhaustively searched).
- Matches table grows ~200k rows/year at 348k players; no history archive yet.
- No automated API test yet for the club `coverage` field.

## Simulation results (`experiments/longrun.py`, `experiments/results/*.v2.json`, code commit d6a3385 + uncommitted regulation edits, dirty flag recorded)
Small world, 100 seasons, seeds 1, 2, 3 (~1060 s each, run in parallel): invariants and competition consistency CLEAN for all three. **The earlier "fall" of title concentration 0.57 -> 0.28 and of champion diversity 0.55 -> 0.06 was an AGGREGATION ARTEFACT**: those metrics were cumulative over all history (distinct champions / seasons mechanically falls like 1/n; top-club share of ALL titles dilutes as dynasties turn over). Windowed metrics (last 10 seasons per top league) are stable after ~year 20 and agree across seeds: distinct champions per 10 seasons 0.43, top-club title share 0.39-0.41, champion year-to-year repeat rate 0.22-0.24, league goals/match 2.71, Elo std 70-75 (shrinks from 100-120 at year 10 and then stabilises). Reading: leagues are probably MORE open than reality (real repeat rates in dominant leagues are far higher) because the model has no financial snowballing, owners, or transfers yet — an expected consequence of unfinished mechanics, not a bug; do not tune now. Medium 30y and large 10y NOT run (resource limits). Older file `small_100y_seed1.json` has the cumulative metrics only.

## New this session (2026-12-03)
- **Provenance fix (important):** the legacy generated dataset REWROTE Transfermarkt market values (median 2.5x raw; p10 0.6x, p90 13x), filled missing contract years with random 2026-2030, and computed attributes, potential, hidden traits, wage, release clause, player reputation, club finances, club reputation and transfer policy. The import now treats as real ONLY: market value from the raw cache (`raw:2026-05`) or the player profile (`profile:<determined date>`) -> 20,376 of 22,266 players; contract years from raw/profile -> 19,071 (3,195 unknown, no longer random). Legacy computed values are kept only for audit (`LegacyPlayer.mv_computed`). `report["provenance_audit"]` lists fields that are NOT real. Ability is still an ESTIMATE (log of real value; league prior + deterministic noise when unknown).
- 194 raw-only players: their 9 clubs (TM ids 64918 Athletic Club, 6688 Bilbao Athletic, 10773 RCD Espanyol B, 35199 TA Rennes, 35856 SVW Mainz, 5313 Vauban Strasbourg, 61436 AS Brest, 61607 FC Lyon, 97 SG Wattenscheid 09) are search hits of the legacy name search (`clubs__search__*.json`) — country/division of these clubs is NOT established by the data, so players stay out (not invented). Possible later: resolve via an authorised source, then add as clubs with `incomplete_coverage`.
- `docs/GLOBAL_COVERAGE.md` + `experiments/coverage_report.py`: all 211 associations (real mode: 22,266 real players, 825 real clubs + 7 registry clubs; 53/211 associations have real players/leagues).
- `docs/SOURCES_AUDIT_2026-12.md` (free-source licences; subagent research, several primary terms pages unreachable — marked "could not verify") and `docs/SPECIAL_CASES_AUDIT_2026-12.md` (Monaco, Welsh clubs, Andorra, Derry, NZ/Canada, closed leagues, Russia ban...). Verdicts: Wikidata, OpenFootball, martj42/international_results = CC0 usable; Wikipedia CC BY-SA; StatsBomb calibration only; TheSportsDB / API-Football research only; football-data.co.uk, FIFA, Transfermarkt, Sofascore, FBref NOT usable for bulk/automated use. No open source covers lower divisions / rosters / values outside Europe -> synthetic there, labelled.
- `regulations_v2.json`: `status_code` (VERIFIED/PARTIAL/UNKNOWN/SYNTHETIC) on every entry; RUS suspension (VERIFIED since 2022-02-28, not modelled), MON entry, WAL/AUS/CAN/IND updated (PARTIAL).

## New this session (2026-12-03, Global Database Expansion)
BEFORE -> AFTER (real mode, small): clubs 832 -> 1,747; leagues 53 -> 113 (OpenFootball +41 divisions/714 clubs, Wikidata +14 divisions/201 clubs; both CC0); real players 22,266 (unchanged: no free source has rosters outside the TM snapshot -> new clubs carry LABELLED synthetic squads, origins `synthetic:openfootball-club-squad` / `synthetic:wikidata-club-squad`); associations with a real league 53 -> 83; real clubs outside UEFA: CONMEBOL 154, CAF 274, AFC 210, CONCACAF 75, OFC 14. World creation with cached sources ~4-6 s. Details: `docs/GLOBAL_COVERAGE.md` (regenerated by `experiments/coverage_report.py`).
- `db/openfootball.py` (Football.TXT parser, resumable history DB, `core()` name key against duplicates, reserve teams = teams of the organisation), `db/wikidata.py` (SPARQL per country, P118/P2499/P2500 tier chain, cached JSON in `data/wikidata/`, >24-club tables skipped, no-national-league associations skipped; `covered_codes()` keeps hybrid from cloning those countries).
- Cross-pyramid registration (`registry.apply_cross_pyramid_registration`): Welsh/Canadian/NZ clubs are registered with their own association and play in the host pyramid; European places go by regulation `cross_pyramid_qualification.route` (own_association default, host_pyramid for WAL/CAN/NZL).
- API/UI: club `completeness` (real squad / partly / synthetic squad), `coverage`; competition `existence` vs `format_reliability` (existence of a real competition != reliability of its format).
- Tests: `tests/test_wikidata.py`, `tests/test_openfootball.py`; expectations in `test_realdata.py` updated for the new clubs.
Known gaps: Wikidata leagues skipped when >24 clubs (ARG/BRA/MLS/IDN need group/size handling); 171 leagues without a tier chain unplaced; USA/BLR queries returned empty (retry later), NCL 0 rows; martj42/international_results NOT imported yet; OpenFootball real-history DB not built into the API/Browser; stadiums/coordinates/aliases not stored; Docker Transfermarkt API / Football Data Service (section 2.1) NOT started.

## New this session (2026-12-03, Expansion II — closing state)
BEFORE (start of the day) -> AFTER (real mode, small, world start 2026-07-01): clubs 832 -> 1,771; leagues 53 -> 112; real players
22,266 -> 25,703 (+3,437 from Wikipedia squads after dedupe against TM); associations with real players 53 -> 55; with a real league 53 -> 83.
Wikidata 14 divisions / 227 clubs, OpenFootball 40 divisions / 712 clubs. Layers (`docs/GLOBAL_COVERAGE.md`): open CC0 only 1,771 clubs /
0 real players; + Wikipedia 3,443; + private TM 25,703.
- **Wikidata importer fixes found while measuring:** (1) mojibake from the earlier batch fetch (2,811 labels in ARG/CHE/EST/URY/...) is
  repaired in the parser (`repair_text`, `clean_rows`; a label with lost U+FFFD characters takes the clean label of the same entity);
  (2) leagues of other sports (multi-sport clubs: basketball, volleyball, futsal, hockey...) are excluded BEFORE tiering — they could
  claim a football tier; the membership query now also filters `P641 != Q2736` for future fetches; (3) ONE national level chain per
  country: Japanese regional leagues had no P2499 and all looked like tier 1 — the root with dated season data / longest chain wins, the
  others stay unplaced with a reason; (4) undated P118 membership never outranks a dated season (it had displaced J2 because its "start"
  is the retrieval date); (5) parallel leagues of one level under the same parent (Tohoku/Shikoku below the JFL) = regional groups:
  clubs imported without a division, `regional_groups_not_simulated`.
- **OpenFootball:** a season whose `# Stages` header lists groups (Nigeria National League 2025/26, Groups A-D, 34 clubs) is no longer
  imported as one 34-club table; clubs are kept without a division (`group_divisions_not_simulated`).
- **Cross-source player dedupe:** both Wikipedia-squad paths (clubs imported from Wikidata, and upgraded OpenFootball clubs) share
  `wikisquads.player_assignment` (each Wikidata person -> ONE club: the list where he is not loaned out, then newest revision) and
  skip TM ids already in the catalog: 83 + 10 duplicates removed, catalog integrity clean. Persons get `wikidata/person` external refs.
  `wikidata.covered_codes` now uses the membership fallback too (hybrid mode had generated a synthetic K League next to the real one).
- **Real mode without the private cache** now works (`modes.open_data_available`); previously it raised. Found by the layer measurement.
- **National team forfeit:** in the open-only world a team that was "active" could lose its whole call-up pool to stronger teams (dual
  nationals) and the simulation stopped ("no players to field"). Such a team now forfeits 0-3 (`Forfeits` event); a CLUB without players
  is still an error.
- **FDS shared limiter:** `source_state` table + `Store.acquire_slot` (BEGIN IMMEDIATE, shared by every process/job on the same file),
  `set_cooldown` honours `Retry-After` (seconds or HTTP date; default 1 h; CAPTCHA 24 h), survives restarts, shown in `/v2/sources`.
  Store uses autocommit + explicit `tx()` for multi-statement writes; WAL. Docker image not rebuilt after this change (rebuild:
  `docker compose build` in `services/football-data-service`).
- **Reproducibility:** pins recorded (`datasetup pin`): 7 git sources, `data_snapshots/wikidata_cache.zip` (CC0, 1.5 MB, 215 files),
  `data_sources/wikipedia_revisions.json` (128 revisions, ids only). `wikisquads` CLI: `build <ISO...>` / `manifest`.
- **Squad comparison method** (`db/squadcompare.py`, `experiments/squad_source_probe.py`): control = original raw TM club files, same
  date per club, change between dates measured apart, global cross-club matching, unidentified players counted separately. NOT RUN
  (needs network). Findings so far: `docs/PLAYER_SOURCES_PROBE_2026-12.md`.
- Tests added: `test_special_cases_real.py` (Toronto/Vancouver CAN in USA pyramid, Wellington/Auckland NZL in AUS, Swansea/Newport WAL
  in ENG, LIE 7 clubs/no league, no double registration, no reserve teams, group seasons, Wikidata table size <= 24, start date),
  Wikidata text/sport/chain/regional tests, OpenFootball group season, FDS Retry-After/shared slots, NT forfeit.

**Stopped on purpose (Wikidata HTTP 429, owner: no new network processes until lifted):** the `wikisquads` pilot build (stopped at SAU;
JPN/KOR complete) and the membership fetch (stopped around T; USA/BLR/NCL to retry). When allowed, in this order:
`experiments\squad_source_probe.py NED SWE`; `wikisquads build SAU EGY MAR ZAF NGA AUS NZL BRA ARG MEX URY BLR CAN`; remaining
membership files; `datasetup pin`; clean-folder restore test with network (`git clone` + `datasetup fetch` + `verify`).

**Known data gaps found today (not fixed, belong to the next stage or need data):** England tiers 3-4 come from OpenFootball 2023/24
(22/23 clubs; e.g. Cardiff City, now League One, is missing); MLS and Argentina (30 clubs) play a simplified double round robin;
the old 24-club "engine limit" is resolved (see Universal Competition Engine above); Argentina/MLS still need real formats (subphase D).

## Corrected statements (documentation check, 2026-12-03)
- Save schema: entries above say "SCHEMA 4" / "schema 5"; the current schema is **6** (`state.SCHEMA_VERSION`), v4/v5 migrate.
- "Real-mode market values/contracts provenance NOT yet verified" (Known issues) was superseded the same day by the provenance fix
  (only raw-cache/profile values count as real; legacy computed values kept for audit only).
- "martj42/international_results NOT imported; OpenFootball history not in the Browser" and "Football Data Service NOT started"
  (Global Database Expansion "Known gaps") were superseded: `db/history.py` holds the real history (martj42 + OpenFootball) shown on
  the Browser History page, and the FDS exists in `services/football-data-service` with the shared limiter (D-035).
- "Wikidata leagues skipped when > 24 clubs" and "regional groups not simulated" were superseded by D-043.
- "National team forfeits 0-3" (D-036) was replaced by D-039.
- "No real league has a real format assigned" was superseded by the 10 pilot regulations (D-044).
- Liechtenstein: consistent. Real/hybrid modes have 7 clubs and no league (D-032); synthetic mode still generates a LIE league
  (documented fiction, unchanged).

## Overnight Global Football Database Expansion 2026-12-03/04, as recorded at the time
- Live Transfermarkt import (owner-confirmed permission, 1 request / 3 s, Docker tm-api patched reproducibly) ran 17:25 → 07:07 and ended by itself
  (queue exhausted). 16,285 answers, 0 refusals, 98 failures (404) + 1 network error. 23 integration cycles, each with integrity and invariant checks.
- Real world before → after: associations with a league 110 → 138, with real players in own clubs 55 → 128, divisions 161 → 391 (regional
  groups 4 → 146), clubs 2,520 → 7,157, unique real players 25,631 → 189,554. Details and per-association table: `docs/OVERNIGHT_DATA_IMPORT_REPORT.md`.
- Fixes: birth-day spread by id (D-052), one TM id per created club, parser numbers patch, country and generic-term competition search,
  hybrid `covered_codes` root check (El Salvador), honest coverage layers. Tests 323 passed; frontend build OK; screenshots `docs/screenshots/overnight-*`.

## Database stage closing audit 2026-12-04, as recorded at the time
- Final snapshot (16,285 files) integrated; club audit (4,335 discovered TM clubs not simulated, by reason), pyramid depth, player
  distributions, load tests (real, hybrid medium), 5-season real and 3-season hybrid runs with 0 invariant / consistency issues, cProfile.
- Fixed (D-053): season rollover on the creation day (10,820 real players retired on day one = the 189,554 / 178,864 gap), legacy
  position codes (19,747 players without a position), national team with a match but a shrunken pool (crash, season 3), synthetic
  tables above 36 clubs (crash, hybrid medium / synthetic large), Wikidata resume loop status check, README attribution.

## Competition Engine E1+E2 2026-12-04, as recorded at the time
- Local commit 38e60ee (+ docs), NOT pushed. One generic international engine; UEFA UCL/UEL/UECL 2024-27 as data (all PARTIAL).
- Bugs found on the way: (1) a 2028 diagnostic moved 102 international matches: the world's Euro 2028 block stopped July
  qualifiers and projected finals fell into FIFA windows -> international club matches respect windows only, projected dates are
  moved out of windows by whole weeks (0 moves after). (2) The real-world league-phase draw needed same-association pairs (estimated
  coefficients put 6 English clubs in pot 1) -> pot adjustment (`IntlPotAdjusted`). (3) English Championship ran to 7 July with
  play-offs to 24 July -> season-end cap 31 May (D-058): league to 15 May, play-offs 19-30 May. (4) Global January stop in AFCON /
  Asian Cup years -> tournament blocks per confederation (D-057); 400-day real diagnostic: January 2027 domestic matches played in
  UEFA, Concacaf, CONMEBOL and OFC; 0 `MinimumRestWaived`, 0 `SeasonStartDelayed`.
- Tests: `tests/test_intl.py` 22 passed; `tests/test_intl_real.py` 3 passed (real + hybrid); fast suite passed.
- Full suite: 354 tests, exit 0 (after every fix below). Stress on the REAL full pinned snapshot (7,359 clubs, ~196k real players;
  first time the mode really used it, D-059): 4/4 passed — real 2 seasons 235 s, hybrid-medium + save/load 260 s, real 3 UEFA editions
  + reload in the fourth league phase 171 s, synthetic large 52 s. Found and fixed on the way: stress mode silently on the test world;
  10 rest violations (played day dropped from the conflict map); ScheduleInfeasible for 33-36-club synthetic tables after the May-31
  cap; 5 rest waivers of the English cup (cup rounds now spread over days). Remaining measured limit: 249 `IntlMatchMoved` in 3 seasons.
