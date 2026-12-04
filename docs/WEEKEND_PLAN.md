# Football Universe — Autonomous Weekend Development (owner's assignment, 2026-12-04)

Saved verbatim in substance from the owner's message of 2026-12-04 (Friday). Deadline: **Monday 7 December 2026, 08:00 Tallinn
time** (UTC+2). Working repository: `C:\Users\DESKTOP 4\source\repos\FootballUniverse`. Legacy FootballGame is NOT modified.

Main goal of the weekend: finish the international football engine, research available sources of individual player
statistics, enrich our database as much as possible and implement our own system of realistic football attributes.
Practical implementation, not only research and documentation.

## 0. Autonomous work and recovery after limits
* Save this assignment in `docs/WEEKEND_PLAN.md` (this file).
* Keep `docs/WEEKEND_PROGRESS.md`: current stage, completed tasks, last working commit, running processes, import queue
  state, check results, limits found, the next concrete action. Update it after significant changes so a new session
  continues without repeating finished work.
* Local scheduled task of Claude Code Desktop `football-universe-weekend`, every hour: "Read docs/WEEKEND_PLAN.md and
  docs/WEEKEND_PROGRESS.md in FootballUniverse. Check current processes, Git and project state. If the previous session is
  actively working, do not start parallel development. If work stopped and the normal Claude limit has recovered, continue
  from the last checkpoint. If the limit is still exhausted, wait for the next run. If the tasks are finished, disable the
  schedule."
* Only officially supported scheduling/resume mechanisms. Do not bypass Claude limits, switch accounts or connect paid APIs.
  If the schedule needs the owner's confirmation, say so before he leaves.
* Never two agents changing one repository at the same time. Permitted importers may run independently of the Claude session
  with a persistent queue, checkpoint, lock and PID.
* Do not confuse Claude limits with external provider limits. Provider refusals, Retry-After, CAPTCHA and cooldown are respected.
* Deadline Monday 7 Dec 08:00 Tallinn: then disable the schedule, stop active operations safely at a checkpoint and present
  actual results.

## 1. Finish E4–E7
Continue the current work (do not restart it): AFC, CAF, OFC; FIFA Club World Cup; FIFA Intercontinental Cup; national teams
and their international competitions; Football Browser integration. One universal engine. The agreed acceptance criteria
(previous assignment "E4–E7": targeted tests during development, ONE full + ONE stress run on the full snapshot at the end,
several consecutive seasons with 6 confederations + FIFA + national teams, no double qualification/booking/rest violation,
save/load mid international tournament, determinism, frontend build + browser check of the new pages, stress output prints
snapshot/clubs/real players). No extra comparative benchmarks or non-critical research after the checks pass. Then move on
automatically.

## 2. Sofascore Data Integration (next main priority)
No official partner key. The owner reports permission to use the unofficial API described at
https://github.com/apdmatos/sofascore-api (incomplete documentation, not a global importer). Check how the permission applies
to concrete endpoints and to automated retrieval; without the needed confirmation, only prepare the adapter and permitted test
data, then move to alternative sources. No block bypassing, no faked authorization, no paid RapidAPI.
* 2.1 Research: categories, countries/leagues/seasons, squads, player profiles, season aggregate stats, per-competition stats,
  Sofascore attribute overviews, minutes/starts/goals/assists, xG/xA, passes/key passes, dribbles, tackles/interceptions,
  duels, goalkeeping, average ratings, other useful data. Prefer aggregated/batch endpoints; do not collect millions of
  matches when far fewer requests suffice.
* 2.2 Pilot: England, Estonia, Finland, Brazil, Argentina, Japan, South Africa, USA, Australia, several lower divisions.
  Measure availability, player counts, field completeness, requests needed, matching quality with our base.
* 2.3 Importer (only after a permitted, successful pilot) inside the existing Football Data Service: resumable queue, cache,
  shared rate limiter, agreed access limits, single instance, checkpoints, disk-space control, raw response + provenance,
  versioned snapshots, bounded retries, clean stop on provider refusals, no re-download. Conservative pace. If availability
  or permission is insufficient, record the blocker and continue with the next tasks.
* 2.4 Global enrichment as wide as possible (not only top-5). Never overwrite real Transfermarkt facts with statistical
  guesses. Sofascore and Transfermarkt raw data are never published in Git.

## 3. Alternative football data research → `docs/PLAYER_DATA_SOURCES.md`
Transfermarkt endpoints/local cache, StatsBomb Open Data, Wyscout Open Dataset, SkillCorner Open Data, OpenFootball,
Wikidata, permitted open federation statistics, scientific datasets, other sources found. For each: data, coverage, freshness,
identifiable players, use for local non-commercial simulation, calibration, storing/distributing derived data, keys/paid.
An open GitHub repository is not automatic permission for third-party data in it. No stolen FM or FIFA/EA FC databases.
Research must lead to practical use of permitted data.

## 4. Player identity resolution
External ids, names and alternative spellings, birth date, nationality, club and club history, position, other features.
Never merge by name alone. Transfers, snapshot dates, loans, transliterations. Confidence levels; doubtful matches kept as
candidates. Measure precision on a manually checked sample.

## 5. Football DNA Engine
* 5.1 Attributes on 1–20: technical (finishing, long shots, passing, first touch, dribbling, technique, crossing, tackling,
  heading, set pieces), mental (anticipation, decisions, vision, concentration, composure, positioning, off the ball,
  teamwork, work rate, aggression, self-control, leadership), physical (pace, acceleration, stamina, strength, agility,
  balance, jumping), goalkeeping (reflexes, handling, positioning, aerial reach/command, one-on-ones, distribution, kicking,
  command of area), hidden (professionalism, ambition, consistency, adaptability, loyalty, injury proneness, pressure). May be
  improved with justification, avoiding duplicates; meaningful for match engine, training, transfers, scouting, development.
* 5.2 CA/PA on 1–200: CA consistent with attributes and positional efficiency (position-specific weights); PA an estimated
  ceiling, not a guaranteed future; no hard national ceilings; age, playing time, competition level, career history, real
  statistics and market value (age/market corrected).
* 5.3 Archetypes (playmaker, destroyer, box-to-box, inverted winger, pace forward, target man, false nine, centre-back
  styles, attacking/defensive full-backs, goalkeeper types): probabilistic mixes, not templates; clustering of real stats if
  possible; not permanently fixed to a player.
* 5.4 Statistical model: per-90, minutes, sample size, Bayesian shrinkage, opponent strength, competition level, team
  possession, tactical role, age, positional distributions, attribute correlations, probabilistic imputation, cross-league
  calibration, uncertainty. Pass completion is not passing ability without difficulty/role. No personality facts invented for
  real people. No LLM per player. Local NumPy (free ML libraries if useful). Compare a simple baseline with a richer model on a
  held-out sample; choose by quality and practicality.
* 5.5 Data tiers A (multi-source detailed), B (single-source detailed), C (basic + Transfermarkt), D (biography, positions,
  club context), E (synthetic, future youth). Every player gets a functional profile; missing values estimated
  probabilistically; deterministic from stable id + world seed + model version; store provenance, data quality, uncertainty.

## 6. Whole world
Integrate with real, hybrid and synthetic world creation; profiles for all available players; save compatibility via
migration or documented limits; no shrinking, lost persons or duplicates; efficient re-estimation when sources are added;
external updates never silently change players inside a running career.

## 7. Football Browser
Attributes in the player profile (technical, physical, mental, goalkeeping), positions, archetypes, comparison, current level
and potential estimate, data provenance and quality. Never expose exact hidden CA/PA, personality or other hidden values
through the game API, sorting or filters. Displayed estimates separate from the true simulation state. Prepare the
architecture for scouting (not the full system now).

## 8. Realism checks
Stars, average pros, young prospects, veterans, goalkeepers, lower divisions, semi-pros, all continents, Estonian league.
Evaluate CA/PA and attribute distributions, positions, ages, leagues, correlations, individual diversity, identity errors,
estimate reliability, implausible outliers. Held-out statistical sample where possible; do not fit to a few famous players;
check players without Sofascore separately; show example profiles explaining observed vs modelled attributes.

## 9. If everything else is done
Start integrating attributes into the existing match engine (team selection, positional efficiency, attacking/defensive
actions, chance creation/conversion, goalkeeping). No full new match engine at the expense of unfinished core tasks. No
transfers, economy, owners or career gameplay before the Football DNA Engine is finished.

## 10. Organisation
Allowed: choosing algorithms, researching permitted sources, adapters/importers, agreed mechanics, free dependencies in the
project environment, small local commits, pushing safe commits to the existing GitHub repository after successful checks.
Not allowed: deleting source data, modifying legacy FootballGame, force push, publishing private data or secrets, buying
anything, bypassing provider limits, disabling computer protection, widening system permissions, deleting/weakening tests,
endless research. Smoke/changed/fast/targeted tests during development; full and stress after large finished components; do
not repeat successful expensive checks without significant changes.

## 11. Final report → `docs/WEEKEND_REPORT.md`
Finished tasks; unfinished tasks and blockers; data sources; players with additional statistics; matched players; field
completeness; profiles created; model description; realism results; example players; UI changes; test results; latest
commits; recommended next actions. Update NEXT_SESSION.md, ROADMAP.md and project memory. Never present plans as
implementation.
