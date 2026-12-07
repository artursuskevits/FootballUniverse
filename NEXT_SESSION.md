# NEXT_SESSION — start here

Football Universe = simulation FOUNDATION, not a finished game. Historical session reports: `docs/DEV_JOURNAL.md`.
**Database stage CLOSED 2026-12-04 (checkpoint after 31e4414 + closing audit). Results and limits: `docs/OVERNIGHT_DATA_IMPORT_REPORT.md`
(section 'Closing audit'); commands/state: `docs/OVERNIGHT_PLAN.md`. Real world: 138 associations with a league, 400 divisions
(155 regional groups), 7,359 clubs, 196,033 real players (all 16,285 live answers integrated). Importer finished, NOT running; hourly task
paused. Next stage not started (owner decides). Known engine bottleneck: lineup selection (85 % of season time).**
**Competition Engine E1+E2 DONE and pushed (d24f1c4). E3 DONE 2026-12-04, accepted by the owner (local commits, NOT pushed;
push only after separate permission): CONMEBOL (Libertadores, Sudamericana, Recopa) and Concacaf (Champions Cup, Central
American Cup, Caribbean Cup, CFU Club Shield, Leagues Cup) on the SAME generic engine (D-060..D-064, `docs/COMPETITION_ENGINE.md`
section E3; all PARTIAL, official PDFs 403/404 not bypassed). Full suite 375 green; stress 4/4 on the full pinned snapshot
(7,359 clubs, 196,033 real persons, three confederations, three seasons). International matches moved off regulation dates in
3 full-world seasons: 249 before E3 -> 2 after (cause UNCONFIRMED, see section 6). Next: E4 (AFC) only after the owner's go-ahead.**
Read first: `CLAUDE.md`, `AGENTS.md`, `docs/COMPETITION_ENGINE.md`, `docs/DATA_SERVICE_AUDIT_2026-12.md`, `docs/DECISIONS.md` (D-037..D-064), `docs/TRANSFERMARKT_ACCESS.md`, `DESIGN.md` (UI).

**2026-12-07: Competition Engine E4-E7 DONE (supersedes the E-stage remarks above and in section 2). Next per
`docs/WEEKEND_PLAN.md` (owner: continue despite the deadline, hourly schedule stays OFF): data sources research, identity
resolution, Football DNA Engine (dna-1 DONE, no statistics yet), Browser attributes (DONE), realism checks (first pass in WEEKEND_REPORT). Sofascore automated collection is NOT permitted (D-068).**

## 1. Commit
- Repo `C:\Users\DESKTOP 4\source\repos\FootballUniverse`, branch `master`, remote `origin` (GitHub artursuskevits/FootballUniverse).
- Pushed with the user's permission: up to `b1c39cf`, then the Global Data Service v3 commits (see `git log`). Push again only with permission.

## 2. Status (2026-12-04)
Stage 1 "Foundation", Universal Competition Engine: **A, B, C, D (10 pilots, all PARTIAL), Browser pages for formats done**;
E1+E2 done (UEFA as data, calendar priority); E3 done (CONMEBOL, Concacaf); E4-E7 not started. No economy, transfers, personalities or career gameplay (out of scope until stage 2+).

**Temporary main priority: Global Football Data Service v3** (`docs/DATA_SERVICE_AUDIT_2026-12.md`, D-046..D-049):
- A done: Docker/FDS/upstream/terms audit. Core network = `db/net.py` over the FDS shared limiter (no direct curl/urllib anywhere).
- B partial: `python -m footballuniverse.db.discovery run seasons` (resumable FDS job, adapter `core:wikidata`) — **paused on HTTP 429
  at 35/185** (resume continues at CHN; job and cool-down in `data/fds/host_state.sqlite`). 34 of 35 fetched associations have NO dated
  season items in Wikidata: growth comes from membership and level chains, not season files.
- C done on local data: membership used without season files (D-048), chain-root check + no artificial groups (D-047), loanee dedupe.
- D/E not started: no new squads (TM/Sofascore live access not permitted, terms unconfirmed); Sofascore = design + permitted packs only.
- Transfermarkt (D-050, priority set by the owner): `python -m footballuniverse.db.tm_global crosswalk|status|discover|queue|run`.
  Global discovery without a league list (Wikidata TM ids -> club -> league -> clubs), reads BOTH legacy caches, persistent queue
  (11,924 requests pending: 5,954 club profiles, 24 competition lists, 5,946 squads). Docker `footballgame-transfermarkt-api` (bee4c49)
  runs on 8002. Live collection only by the owner (`FU_LIVE_ALLOWED` + `--live --tos-acknowledged`); the AI agent does not run it
  (tmapi robots `Disallow: /`, www license.xml `ai-all` prohibited). Real world: 498 clubs got TM ids; 2 duplicate candidates (GRE).
- F done: coverage matrix (`db/coverage.py`, `/api/coverage`, Browser "Data coverage", `docs/GLOBAL_COVERAGE.md`).
- Before/after (real world, `experiments/results/coverage_metrics_before_v3.json` / `_after_v3.json`): associations with a real league
  83 -> 110; real players in own clubs 55 -> 55; divisions 114 -> 161; regional groups 2 -> 4; clubs 1,771 -> 2,520; players 42,693 -> 57,601;
  unique real players 25,703 -> 25,631 (loanee double entries removed); duplicates 0 -> 0; integrity issues 0 -> 0; known leagues 532
  (+470 minor items); save 3.2 -> 4.3 MB; world creation 6.1 -> 5.5-8.3 s; 0.42 -> 0.39 s per 1,000 matches.
- Clean install verified in a fresh venv + fresh clone: `pip install -e .[api,dev]`, tests, `fu-serve`, `npm ci && npm run build`,
  `datasetup fetch` + `verify`, real world (open data only and with `FU_LEGACY_DATA`), save/load hash, 14 days after load.
  Note: the private cache is found by default only as the sibling `../FootballGame/data`; otherwise set `FU_LEGACY_DATA`.

## 3. Save schema
`state.SCHEMA_VERSION = 6` (v4 and v5 saves migrate on load). v6 added `standings.pscheme`, `clubs.org_id / team_type / region`
and the `zones` table. Meta keys of the engine: `format_registry`, `comp_formats`, `season_formats`, `pyramid_registry`,
`assoc_pyramids`, `season_pyramids`, `licences`, `rest_waivers`, `nt_pool_fill`, `real_formats`, `season_end` (per-association
season end from data), `intl` (international editions, history, comp index), `intl_sanctions`, `intl_licences`.

## 4. Mechanics (implemented and tested)
- Core: SoA world, deterministic RNG streams, event log, snapshots (reload = continuous run, state hash), invariants.
- Calendar (`schedule.py`): season window, weekend slots then Wednesdays, `ScheduleInfeasible`, whole season planned at start,
  reserved days for later stages; pyramid tail windows for inter-division play-offs (D-042); minimum-rest waiver only when no
  day with rest exists (`MinimumRestWaived`), never a double booking.
- Formats as data (`formats.py`, `stages.py`, `tables.py`): league / knockout / aggregate stages, groups (snake, random, by region),
  inter-group legs, split + carry, Apertura/Clausura, any-size knockout with byes and play-in, draw constraints, configurable
  tie-break lists incl. head-to-head mini-tables and re-application, point schemes, named zones (champion, promotion, play-off,
  relegation, continental).
- Pyramids (`pyramid.py`): several divisions per tier, regional groups, unequal flows, inter-division play-offs (own competition,
  kind 4), participant-count changes, closed leagues, suspended seasons, regional rebalance, eligibility separate from merit
  (licence hook in `meta.licences`, reserve-team rules, forced relegation, vacancy filling). Engine default is labelled SYNTHETIC.
- Organisations (`orgs.py`): first team / reserve / B / U23 / U21 / U19 / U18 as teams of one organisation, one `person_id`
  across teams. No youth simulation.
- Real pilot regulations (`realformats.py`, `data/competition_formats_v1.json`): EST, ENG, SCO, BEL, SUI(+LIE), ARG, MEX, USA/MLS,
  JPN, NGA with season, sources, check date, per-section status (overall status is computed) and recorded mismatches.
- National teams (`nations.py`): call-ups with sporting citizenship; pool repair; labelled synthetic pool players when real
  coverage is too thin; emergency call-up instead of a forfeit (D-039 replaces D-036).
- Import (`db/wikidata.py`, `db/openfootball.py`): regional parallel divisions and dated large tables are simulated (D-043).
- API + Browser: real zones per table row, tie-break caption, stage selector, group tables, knockout stages, play-off pages,
  format and reliability panel, association Pyramid tab (D-045).

## 5. Verified results (measured, files in `experiments/results/`)
- Real world with pilots, 2.2 years (`real_formats_run_2026-12-03.json`): 73,027 matches, 0 consistency violations, 0 invariant
  issues, 0.521 s per 1,000 matches; correct match counts (Championship play-offs 7/season, MLS 225, Liga MX 334, ARG 450,
  J.League play-offs 3, Swiss barrage 2); `NationalPoolRepaired` 2, `SyntheticNationalPoolPlayers` 1, no forfeits.
- Calendar stress (`calendar_stress_2026-12-03.json`): 20+24 clubs with play-off 0 violations; saturated 34 clubs 1 rest waiver;
  36 + play-off and 38 rejected with `ScheduleInfeasible`; reservations about 6 days per club, 92-94% released unused.
- Import reprocess, local cache only (`import_reprocess_before/after.json`): clubs in a simulated division 1,713 -> 1,731 of 1,771;
  divisions 112 -> 114 (Tohoku and Shikoku regional leagues); 216 leagues unplaced (151 without a Wikidata level chain,
  14 undated membership lists > 24, 19 women/youth, 11 Japanese chains not linked to J1, ...). Nigeria: only the NPFL is cached.
- Synthetic small world, 20 years, seed 1 (`small_20y_seed1_engineBCD.json`, 135 s): invariants and consistency clean; windowed
  metrics as in the earlier 100-year runs (distinct champions per 10 seasons 0.42, top-club title share 0.42, repeat rate 0.25,
  league goals/match 2.74, Elo std 82).
- Performance, equal matches (`engine_perf_BCD_2026-12-03.json`): synthetic small, 1,095 days, 31,439 matches in both: 9ea6a08
  10.98 s vs now 12.16 s (+11%).
- Full test suite: 283 tests, exit code 0; frontend build (tsc + vite) clean.
- Browser checked in a real browser (dark/light, 1440x900 and 1024x768): `docs/screenshots/formats-*.jpg`.

## 6. Limits (known, labelled)
- Every pilot competition is PARTIAL; no competition is fully VERIFIED. All other real championships use the labelled engine default.
- World data differs from the pilot seasons (recorded per competition): ENG League One 22/24 and League Two 23/24 clubs, BEL 16/18,
  SUI Promotion League 6/18, JPN calendar Feb -> Aug and NGA Oct -> Aug in the world data, no lower tiers for EST/SCO/ARG/NGA.
- Domestic dates are a slot calendar, not the real fixture list (England now ends by 31 May, play-offs 19-30 May: D-058).
- International club competitions: only UEFA is data; the other confederations still run the SYNTHETIC continental cup (E3-E5).
  Real AFCON / Gold Cup / Asian Cup dates are not world tournaments yet (E6); tournament blocks come from the world's own editions.
- Japanese regional leagues (tier 5) are simulated but outside the J.League pyramid (no promotion to the JFL).
- Ability/potential in real mode are estimates from market value (labelled). Synthetic mode gives Liechtenstein a league (documented
  fiction); real/hybrid modes have 7 LIE clubs and no league (D-032).
- Clean install was checked statically only (no network, no setuptools in `.venv`): dependencies declared in `pyproject.toml`
  (`.[api,dev]`, `httpx` for the API tests; data JSON packaged).

## 7. Current tasks (open in this stage)
- Data v3 B: resume `discovery run seasons` after the 429 cool-down (it pauses itself on the next refusal; never loop around it).
- Data v3: 598 known leagues lack a Wikidata level chain (main gap); 98 associations have no league in the local data; 1,597 clubs
  have labelled synthetic squads. Iceland's lower tiers refused by the chain-root check (0.25 shared clubs, name forms).
- Data v3 D/E: Transfermarkt discovery is built (D-050); live squads only if the owner runs `tm_global run --live` personally; merge the
  2 Greek duplicate candidates by TM id; Sofascore packs.
- Wikidata pilot squads (`wikisquads build ...`) in the order of `docs/DEV_JOURNAL.md` ("Stopped on purpose"), through the limiter.

**Tech debt (recorded, not fixed now; only blockers of import/simulation are fixed):**
- E3 (not critical, recorded 2026-12-04): cause of the drop of `IntlMatchMoved` from 249 to 2 per 3 full-world seasons is an
  UNCONFIRMED hypothesis (group/league-phase matchdays now use the engine's rest rule of one free day instead of a 3-day gap;
  `league_avoid_days` now per association and competition). No comparison run was made (owner: no extra benchmarks after
  acceptance). Stress run: `IntlDrawConstraintRelaxed` 1 and `IntlPotAdjusted` 2 in 3 seasons; payloads not inspected.
- E3: Canadian MLS clubs take MLS berths only through the cross-pyramid rule; Leagues Cup shoot-out points (3/2/1) unsupported;
  Concacaf final host = better seed (real: better record); CONMEBOL Q3 fixed path drawn by seeding.
- UEFA remaining-limits list before closing stage E: `docs/COMPETITION_ENGINE.md` section E ("UEFA: remaining limits").
- Japanese regional leagues (tier 5) are not linked to the JFL (no regional promotion play-off).
- Calendars changed to fit formats must be confirmed per season against real fixture lists.
- FDS Docker image `footballuniverse-data-service:0.1` predates D-046 (rebuild before using it for jobs); Docker and host keep
  separate limiter state files by design.
- `All Japan Senior Football Championship` is classified as women/youth by the name filter ("senior"); it is a cup (unplaced either way).

## 8. Next tasks (priority order)
1. E4-E5 (after the owner's go-ahead): AFC, CAF, OFC, Club World Cup, Intercontinental Cup as data files for the same engine;
   then E6 national teams, E7 Browser pages for international competitions; before closing E: the UEFA remaining-limits list.
2. More real national regulations beyond the 10 pilots; verify the PARTIAL sections from official documents that were not read.
3. Real fixture-date calendars where known.
4. Japanese regional leagues -> JFL promotion (needs the regional play-off format); Nigeria lower tiers (no local data yet).
5. Historical archive (active vs history tables), medium 30y / large 10y runs.

## 9. User rules
Free/offline only, local AI; push only with permission; no live Transfermarkt/Sofascore scraping without approval; hidden attributes
(true ability/potential) never in API/UI; no fake data for unimplemented mechanics; synthetic/estimated data labelled; do not delete
saves or data; imported real data stays out of Git; "unknown is not absent"; registration / pyramid / international qualification
are separate; regulations are versioned data with VERIFIED/PARTIAL/UNKNOWN/SYNTHETIC; never change test expectations only to pass;
frontend verified in a real browser (dark+light, 1440x900 + 1024x768, screenshots in `docs/screenshots`); Wikidata 429: no new
network processes until lifted, never bypass limits.

## 10. Commands (PowerShell; always `.venv`, plain `python` lacks numpy)
```powershell
.venv\Scripts\python.exe -m pytest tests -q          # ~30 min: run in the background, log to a file, check the exit code
cd web; npm run build; cd ..                         # frontend (tsc + vite)
.venv\Scripts\fu-serve --saves saves --port 8000     # Browser at http://127.0.0.1:8000
.venv\Scripts\python.exe experiments\real_formats_run.py 2 out.json
.venv\Scripts\python.exe experiments\calendar_stress.py
.venv\Scripts\python.exe experiments\import_reprocess.py out.json
```
Tool quirk: bash heredocs with apostrophes fail; write such files with the Write tool.
