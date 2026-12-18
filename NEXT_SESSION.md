# NEXT_SESSION — start here

**Latest: v0.5 Dynamic Football Universe, finished (2026-12-18), branch `develop`.** What is in, what is partial, the checks:
`docs/V05_RELEASE_NOTES.md`; measurements: `docs/WORLD_EVOLUTION_REPORT.md`, `docs/YOUTH_AND_LABOUR_ARCHITECTURE.md`; play-testing:
`docs/V05_GAMEPLAY_QA_REPORT.md`; decisions D-093..D-101; open items: `docs/TECH_DEBT.md`. Save schema 18.
Full-world runs need `FU_LEGACY_DATA` and `FU_TM_SNAPSHOT` (C:/ form) or real-data tests fail; `scripts/test.py` checks this itself.
**Do not start v0.6 without the owner.** `master`, `v0.1-alpha`, `v0.4` and Legacy stay untouched.

---

**Latest: v0.4 Director Gameplay Depth (2026-12-14), branch `develop`.** Summary and known limits:
`docs/V04_RELEASE_NOTES.md`; measurements and scenarios: `docs/V04_GAMEPLAY_QA_REPORT.md`; decisions D-089..D-092.
The task said to stop after the final report: **do not start v0.5 without the owner.** Open points for the owner: speed
against v0.3, AI club crises in season two, the free-agent pile. `master` and tag `v0.1-alpha` stay untouched.

---

**Earlier: Football Intelligence Tools Audit (2026-12-13), documentation and developer tools only; no game code changed.**
Read `docs/FOOTBALL_INTELLIGENCE_ROADMAP.md` (code comparison, v0.4-v0.6 proposals), `docs/FOOTBALL_DOCS_AUDIT.md`,
`docs/FOOTBALL_DATA_OPPORTUNITIES.md`, `docs/TEST_INFRASTRUCTURE_AUDIT.md`. **(v0.4 has since been built; see above.)** Main measured finding: a scout report is less accurate than the free public rating, and AI clubs know
players better than the user's scouts can (roadmap section 0). Football Docs MCP is registered at user scope
(`~/.claude/tools/football-docs`); it is a developer tool, the game must never depend on it.

---

**Previous stage: v0.3 Football Economy & Data Accuracy (2026-12-11), branch `develop`; summary and known limits:
`docs/V03_RELEASE_NOTES.md`.** The task said to stop after the final report: do not start new game mechanics without the owner.
`master` and tag `v0.1-alpha` stay untouched. The new economy applies to new worlds
only (`meta["economy_model"] == 2`). Do not edit files in `src/footballuniverse/data/` while tests are running: worlds
built before and after the edit differ and the determinism tests fail.

---

**Earlier: Gameplay QA & World Consistency Audit (2026-12-10), branch `develop`; report with every finding:
`docs/GAMEPLAY_QA_REPORT.md`.** Seasons already under way are now played up to the world's first day, which the player chooses.
Waiting for the owner's decisions (do not start them without one): club economy of the giants (QA-004), Europe's divisions being
2025/26 data (QA-002), South American and Oceanian cups of 2026 (QA-024), no free agents at start (QA-006), the tiny synthetic
preset (QA-016), and the new mechanics listed under "Чего не хватает". `master` and tag `v0.1-alpha` stay untouched.
Worlds created before this stage keep their skipped season; the other fixes apply to old saves too.
Final checks (2026-12-11): full suite 550 passed, 7 failed on QA-029 and one club-count expectation; fixed, those 7 re-run green
(the whole suite was not run a second time). Stress on the full snapshot: 4 of 4 passed. The stage is finished.

---

**v0.2 (UI/UX & Localization) is on branch `develop`; report: `docs/UI_UX_LOCALIZATION_REPORT.md`. Current status: waiting for the
owner's own evaluation of the new interface. Do not start new work before that feedback, and do not update `master`.** The v0.1
Alpha is tagged `v0.1-alpha`. The text below describes the state at v0.1.

Football Universe v0.1 Alpha: a playable Football Director game on top of the simulation foundation.
**Current status: stabilization is finished; the next stage is the owner's own play-testing (`docs/ALPHA_RELEASE_NOTES.md`). Do not
start new mechanics before that feedback.** Sections below marked "history" describe earlier stages as they were then; where they
disagree with section 2c, section 2c wins. Historical reports: `docs/DEV_JOURNAL.md`, `docs/WEEKEND_REPORT.md`.
Read first: `CLAUDE.md`, `AGENTS.md`, this file, `docs/DECISIONS.md`, `docs/PLAYER_DATA_SOURCES.md`, `DESIGN.md` (UI).

## 1. Repository
`C:\Users\DESKTOP 4\source\repos\FootballUniverse`, branch `master`, remote `origin` (GitHub artursuskevits/FootballUniverse).
The owner allows push after successful checks. Legacy `FootballGame` is never modified. One agent per repository at a time.
Hourly scheduled task stays OFF.

## 2a. History: Autonomous Football World and World Balancing (done; results in `docs/WORLD_BALANCING_REPORT.md`)
Task text: blocks A-F (free agents/youth/bankruptcies, Personality Engine + staff market, registration rules, balancing,
history/performance/Browser, final integration). Final report goes to `docs/WORLD_BALANCING_REPORT.md`.
- **A done (checkpoint 1)**: `labour.py` (free agents compare their level with the market they can reach, lower demands,
  semi-professional/amateur scope, return, no deletion), `distress.py` (insolvency from the club's state: liquidity, arrears,
  burden, assets, investors, restructuring, loss of professional status, liquidation with successor club), academy intake scaled
  by division/owner/money (root cause of the free-agent growth, measured in `experiments/balance_run.py`), youth competitions from
  real pools plus joint regional teams (`youth._entrants`). Schema 14. Tests `tests/test_distress.py`.
- **B engine done (checkpoint 2)**: `staff.py` (characters, memory, utility decisions, jobs, careers), tables `staff`,
  `staff_jobs`, club effects `clubs.st_*`; tests `tests/test_staff.py`. Open: owner memory, player grudges, Browser pages.
- **C done (checkpoint 3)**: `registration.py` + `data/registration_v1.json` (squad lists, homegrown quotas, foreigner limits,
  permits, minors; pilots ENG, ESP, GER, USA, KSA, JPN; every entry PARTIAL, none VERIFIED; unknown = unrestricted), one rule
  engine for the market (`market.may_register`) and for match selection (`persons.unlisted`, `matchday.select`). Tests
  `tests/test_registration.py`.
- **Browser (E, first part)**: club "Management" tab, staff "Job market" tab, person career card, association "Registration"
  tab (`api/management.py`, `web/src/business.tsx`), screenshots `docs/screenshots/management-*.jpg`.
- Test changes this stage: `test_phase1a::test_retired_keep_ids...` also counts `NewCareerStarted` (former players who start a
  staff career keep their identity; same accounting, nothing weakened); invariant "active manager without club" is replaced,
  when the staff engine is on, by `staff.check` (a manager may be between jobs).

## 2. History: status on 2026-12-08
- **Living Football World, blocks A-F implemented** (youth competitions, history chunks, economy, owners, contracts, transfer
  market, Browser pages, news): `docs/LIVING_WORLD.md` (SYNTHETIC rules and limits to review). Block G checks done and measured
  (see `docs/LIVING_WORLD.md`, section G); balancing is only preliminary.
- **Player Development & Youth Engine done** (D-079..D-083): `docs/DEVELOPMENT_ENGINE.md`. Next stage waits for the owner.
- Competition Engine A-E7 done (UEFA, CONMEBOL, Concacaf, AFC, CAF, OFC, world club and national-team tournaments; PARTIAL
  regulations): `docs/COMPETITION_ENGINE.md`.
- Football DNA Engine v2 (`dna-2`) done: `dna.py`, `dna_stats.py`, `db/wyscout.py`, `db/identity.py`, `db/levels.py`,
  calibration `src/footballuniverse/data/dna_calibration_v2.json`, tests `tests/test_dna*.py` (D-065..D-071).
- StatsBomb (recent matches, local only, D-074) added in `db/statsbomb.py`; undated identity matching D-072; level evidence
  beyond market values D-073 (`db/levels.py`). Full real world: 2,915 players with observations (389 in both sources),
  96,288 unvalued re-estimated, 17,495 valued raised in 81 divisions, 504 raised by national-team selection.
- **Match Engine done** (2026-12-07, D-075..D-078): `matchengine.py`, `tactics.py`, `matchday.py`; match page `/match/:id`.
  Mechanics, calibration and limits: `docs/MATCH_ENGINE_PLAN.md`.
- Browser: player attributes and `/compare` (up to four players), checked dark 1440x900 and light 1024x768.
- `academy.sign_free_agents` is now only an emergency step when the economy is on.

## 3. Save schema
`state.SCHEMA_VERSION = 14` (v14: staff market, distress, registration; v13: economy, contracts, market, news) (older saves migrate on load; v7 `dna`, v8 `dna_obs`, v9 `dna_src`, v10 match records, player
condition and extended `pstats`; v11 development, academy columns and the archive). Worlds saved before DNA v2 keep their old abilities: create a new world to get them.

## 3a. Real data (local only, never in Git)
Snapshot: `$env:FU_TM_SNAPSHOT="data\tm_live\snapshots\latest.json"` (7,359 clubs, 196,033 real persons). Statistics:
`data/wyscout/` (rebuild commands in `docs/PLAYER_DATA_SOURCES.md`; tests ignore it through `FU_WYSCOUT_DIR`).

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

## 5. History: verified results of earlier stages (alpha results are in 2c)
- Match Engine (2026-12-07): full suite 457 passed; stress on the full pinned snapshot (4 tests) passed, three seasons of it
  simulated in 516 s; one season 91,018 matches in 196 s, peak 0.94 GB. Calibration: `docs/MATCH_ENGINE_PLAN.md`.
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
- Japanese regional leagues (tier 5) are simulated but outside the J.League pyramid (no promotion to the JFL).
- Ability/potential in real mode are estimates from market value (labelled). Synthetic mode gives Liechtenstein a league (documented
  fiction); real/hybrid modes have 7 LIE clubs and no league (D-032).
- Clean install was checked statically only (no network, no setuptools in `.venv`): dependencies declared in `pyproject.toml`
  (`.[api,dev]`, `httpx` for the API tests; data JSON packaged).

## 7. Next stage: the owner's play-testing of v0.1 Alpha
Not started on purpose: owner/federation/agent modes, editor.
Match Engine debt: `docs/MATCH_ENGINE_PLAN.md`. Open DNA limits (do not spend long on them): too little statistics coverage;
J1 median about 96 and K League 92 on the 1-200 scale are probably low; StatsBomb samples per player are small in
tournaments; DM/AM read as CM; Sofascore: no automated collection (D-068). The owner should register at StatsBomb.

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

## 9. User rules
Free/offline only, local AI; push after successful checks; ask before any new download; no live Transfermarkt/Sofascore scraping without approval; hidden attributes
(true ability/potential) never in API/UI; no fake data for unimplemented mechanics; synthetic/estimated data labelled; do not delete
saves or data; imported real data stays out of Git; "unknown is not absent"; registration / pyramid / international qualification
are separate; regulations are versioned data with VERIFIED/PARTIAL/UNKNOWN/SYNTHETIC; never change test expectations only to pass;
frontend verified in a real browser (dark+light, 1440x900 + 1024x768, screenshots in `docs/screenshots`); Wikidata 429: no new
network processes until lifted, never bypass limits.

## 10. Commands (PowerShell; always `.venv`, plain `python` lacks numpy)
```powershell
.venv\Scripts\python.exe scripts\test.py full -- -n 4 --dist loadfile   # run in the background; once per finished stage
cd web; npm run build; cd ..                         # frontend (tsc + vite)
.venv\Scripts\fu-serve --saves saves --port 8000     # Browser at http://127.0.0.1:8000
.venv\Scripts\python.exe experiments\real_formats_run.py 2 out.json
.venv\Scripts\python.exe experiments\calendar_stress.py
.venv\Scripts\python.exe experiments\import_reprocess.py out.json
```
Tool quirk: bash heredocs with apostrophes fail; write such files with the Write tool.

- **D checkpoint 1**: wage scale tied to the wage budget (`contracts.refresh_wage_scale`, `clubs.wage_unit`) and one-off academy seeding. Tiny 10y seeds 11/12: wages/revenue 0.61 (was 0.77), debt 0.1bn (was 3.2bn), mean club CA flat ~87.5, free agents ~400 stable. Next: small-world runs, CA drift by cohort, club-strength spread (DNA debt), transfers analytics, 30y/100y runs, E, F.

## 2b. Football Director gameplay v1 (started 2026-12-09)
- **A done**: `director.py` (career in `w.meta["career"]`, the user is an ordinary STAFF director person; inbox with idempotent keys; `TimePlan`
  modes days/date/match/window/event/season_end; stops configurable per kind), `/api/career*`, `/api/inbox*`, `/api/time/advance` modes +
  `/api/time/cancel`, autosave `<name>-auto` after advances >= 14 days. UI: career wizard (`web/src/director.tsx`), Inbox, Continue menu.
  The staff engine never reviews/sacks/poaches/retires the user (`staff._not_user`); AI market planning and contract renewals skip the
  user's club (the user decides). Tests `tests/test_director.py`.
- Known limitation A: start-date scenarios are only the world's own start (synthetic worlds accept `start_year` in the API only).
- Next: B workspace + Squad Planner, C user transfers (deals table gets `user` flag), D scouting, E coach/owner/staff, F jobs, G inbox/browser, H scenarios.
- **B, C done**: workspace + Squad Planner (`api/workspace.py`, `/director`, `/director/squad`); user transfers (`dealing.py`, deals table columns
  `user/exp/years/opt/seen/signing/bonus/clause/wage_ask`): availability, bids (transfer/loan, instalments, bonuses, sell-on, swap, buy option/obligation,
  release clause), seller counters, player terms (wage, years, status, signing/appearance bonus, clause, option; player may counter), incoming offers held
  for the user (lapse after 8 days), transfer/loan lists (clubs notice listed players, no buyer is created), "offer to club" (club answers from need/budget),
  renewals, release. Search `api/search.py` (public values only). Pages `web/src/transfers.tsx`. Limit: scouting reports/attribute filters come in D.
- **D done**: `scouting.py` — estimates = truth + per-(scout,player) bias + noise shrinking with viewings; ranges with confidence, scouts can disagree,
  assignments (player/country/profile) with weekly viewings and inbox reports, candidates go to the shortlist. UI `/director/scouting`, report card on player page.
  Search/sort/API expose only public ratings (test checks no `ability` in scouting payloads). Limit: own-squad players are not scouted (public view only);
  attribute-level scout opinions not yet.
- **E, F done** (limits as of then; coach selection effect and the director contract came later, see 2c): `relations.py` — head coach (advice play/rest; he decides from trust and character; wishes from his formation), staff hire/fire (user hires his own
  staff; only a caretaker manager is auto-appointed), owner (budget requests with 60-day gap; monthly dismissal review with the same formula as AI directors),
  job market (vacant or "owner would consider a change" clubs, applications answered in 7–14 days, approaches when unemployed, dismissal never ends the career).
  UI `/director/people`, `/director/jobs`. Limits: coach advice changes trust/answers only, not lineups; no director wage/contract; academy tools = squad planner youth group + renew/release.
- **G, H done**: compare/shortlist/saved searches; headless scenarios `experiments/director_scenarios.py`; report `docs/FOOTBALL_DIRECTOR_V1_REPORT.md`.
  Time bar and wide tables fixed for 1024 px. Director limits are listed in the report.


## 2c. Alpha stabilization (2026-12-09) — STOP here, next stage is the user's own play-testing
Checkpoint 6ff4749 accepted as v0.1 Alpha; this stage added no big mechanics.
- **Budgets** (`contracts.OPENING_FILL=0.78`, wage unit from the same number, renewals room, AI ceiling in `market.plan_club`, `wage_hint`/`wage_room` in availability and UI): see `docs/WORLD_BALANCING_REPORT.md` §1.
- **Director influence**: coach advice (give/rest, formation, youth games, recommend signing) feeds `relations.coach_nudges` into `matchday.select` (added to `lift`) for 8 weeks; the coach can drop it (`weekly`) or refuse. Director contract (wage, term, renewal, resignation, dismissal pay up to one year; a new appointment gets 2 years). Job offers are `job_offer` inbox actions: they stop time, last 30 days, lapse with a message.
- **Real-snapshot browser verification** (real world seed 1; giant world seed 2): career creation, search with country filter, free-agent signing (Estonian club), buying with counter and terms at Real Madrid, transfer list, resign / apply / approach / accept (new employer), scouting assignment, coach advice, Inbox, Continue, Save, and load after a full close of the app through the launcher.
- **Bugs found by real play and fixed** (tests added): Save under another name wrote an unloadable save (event log not copied; `persistence.save_world` now copies persisted history when the target folder differs); applying to a club from the job search failed ("no vacancy") because the check used the top-60 list; job offers never stopped time; native `confirm/prompt` dialogs (silently "no" in embedded browsers) replaced by inline `ConfirmButton`/`TextButton`; Continue disabled while unemployed; date/search overlap in the top bar; own club offered in "sell to a club"; raw day number shown for offer expiry; career start did not run the opening day (budgets were 0 until the first advance); public market value of stars inflated (log knee at 80m).
- **Tech debt / open questions** (do not fix without a decision):
  1. Small/medium synthetic worlds drift (players +4%/yr, ability +0.7/yr, free agents ≈ 15% mostly amateurs): intake not tied to demand.
  2. Staff who give up after 2.5 unemployed years retire at any age (intended); the staff market has no owner memory or player grudges yet.
  3. Real data: J1/K League flat (sd 2–3); ability is an estimate from market value; ESP 3-non-EU quota without dual passports leaves stars unregistered; top public values still €200–260m.
  4. Mid-level European club scenario was verified only via job market and the headless bot; CA drift by cohort not decomposed; 100-year runs not repeated; the unemployed Continue button now works but the "status" message of the last advance stays visible.
  5. Wage bill creep: median bill/budget 0.81 → 0.96 in three tiny years (levels off).
  6. Cosmetic: in Real mode the world notice shows the base dataset's 825 clubs / 58 leagues (the world has 7,359 clubs), and the default world name is `small-1`.
  7. Stress on the full snapshot now takes 2 h (it took 12 min before the autonomous-world and director stages): simulation speed on the full world is worth profiling.
- **Defects found by the final full suite and fixed** (all existed at checkpoint 6ff4749): a goal could be credited to an empty
  squad slot when a side had one player left (`matchengine._pick`); a swap partner who had meanwhile become staff was still moved
  (`market._complete`); former players starting a staff career stayed "retired" and could never be hired (`staff.new_careers`);
  the `AppointStaff` command opened no post (`systems.cmd_appoint_staff`); the yearly staff retirement could retire the user's director.
- Test changes: two tests in `tests/test_foundation_fixes.py` were written before the autonomous staff market (owner approved the update):
  "no staff under 60 is retired" became "every such retirement is a StaffRetired exit and holds no post"; "StaffAppointed count == 1"
  became "exactly one user-issued appointment of this person at that club"; "one manager per club" counts managers in post.
- Final check results: `docs/ALPHA_RELEASE_NOTES.md`, section "Checks".
