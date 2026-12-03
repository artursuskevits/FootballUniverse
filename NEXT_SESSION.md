# NEXT_SESSION — start here

Football Universe = simulation FOUNDATION, not a finished game. Historical session reports: `docs/DEV_JOURNAL.md`.
Read first: `CLAUDE.md`, `AGENTS.md`, `docs/COMPETITION_ENGINE.md`, `docs/DECISIONS.md` (D-037..D-045), `DESIGN.md` (UI).

## 1. Commit
- Repo `C:\Users\DESKTOP 4\source\repos\FootballUniverse`, branch `master`, remote `origin` (GitHub artursuskevits/FootballUniverse).
- Last pushed: `9ea6a08` (Competition Engine A+B). Local commits after it (B completion, C, D pilots, NT pool, import, Browser, docs) are
  **NOT pushed**: push only with the user's permission (`git log origin/master..master` lists them).

## 2. Status (2026-12-03)
Stage 1 "Foundation", Universal Competition Engine: **A, B, C, D (10 pilots, all PARTIAL), Browser pages for formats done**;
E (international regulations) not started. No economy, transfers, personalities or career gameplay (out of scope until stage 2+).

## 3. Save schema
`state.SCHEMA_VERSION = 6` (v4 and v5 saves migrate on load). v6 added `standings.pscheme`, `clubs.org_id / team_type / region`
and the `zones` table. Meta keys of the engine: `format_registry`, `comp_formats`, `season_formats`, `pyramid_registry`,
`assoc_pyramids`, `season_pyramids`, `licences`, `rest_waivers`, `nt_pool_fill`, `real_formats`.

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
- England's simulated season runs later than the real one (league ends around June, play-offs in July): slot calendar, not the real
  fixture list.
- National-team blackouts are global (January in AFCON / Asian Cup years closes every association).
- Japanese regional leagues (tier 5) are simulated but outside the J.League pyramid (no promotion to the JFL).
- Ability/potential in real mode are estimates from market value (labelled). Synthetic mode gives Liechtenstein a league (documented
  fiction); real/hybrid modes have 7 LIE clubs and no league (D-032).
- Clean install was checked statically only (no network, no setuptools in `.venv`): dependencies declared in `pyproject.toml`
  (`.[api,dev]`, `httpx` for the API tests; data JSON packaged).

## 7. Current tasks (open in this stage)
- Push of the local commits: waits for the user's permission.
- Wikidata: still HTTP 429; resume only after the limit is lifted, through the shared limiter (D-035), in the order of
  `docs/DEV_JOURNAL.md` ("Stopped on purpose").

## 8. Next tasks (priority order)
1. E: real international regulations (UEFA league phase, CONMEBOL, Concacaf, CAF, AFC, OFC, Club World Cup) as per-edition data.
2. More real national regulations beyond the 10 pilots; verify the PARTIAL sections from official documents that were not read.
3. Per-association national-team windows instead of global blackouts; real fixture-date calendars where known.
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
