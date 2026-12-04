# Weekend progress (state file for resuming sessions)

Plan: `docs/WEEKEND_PLAN.md`. Deadline: Mon 2026-12-07 08:00 Tallinn. Update this file after every significant change.

## Resume protocol (read first)
1. `git status`, `git log --oneline -5` in FootballUniverse. Check running python processes (`tasklist /FI "IMAGENAME eq python.exe"`)
   and the lock files listed under "Running processes". If another Claude session is working (recent edits < 20 min, a
   running pytest/sim started by it), do NOT start parallel development.
2. Continue from "Next concrete action". Python: `.venv\Scripts\python.exe`. Answer the owner in Russian.
3. Standing rules: no secrets/SQLite/raw data in Git; never bypass 403/429/CAPTCHA; never delete data or saves; label
   synthetic data; never merge by name alone; hidden attributes never in API/UI; never weaken tests.

## Current stage
Stage 1 — E4/E5 code + data done, tests re-running after the MemoryError fix; E6 (national teams on real data) code written
(`data/intl_nt_v1.json`, `nations.py` data-driven editions, new `nt_leagues.py`: Nations Leagues + WC inter-confederation
play-offs, rankings history, affiliation), `tests/test_intl_e6.py` written, first run pending. Nothing of E4-E6 committed yet.

## Completed
- E1–E3 pushed (origin/master 04ce192).
- Weekend plan saved (this session, 2026-12-04).
- E4/E5 engine extensions (uncommitted): zones (`reg.zones`, round `zone`, `zone_rounds`), `best_places` flow, away goals
  (`away_goals`, cups.tie_result / play_knockout_extras), round `cycle` (inactive rounds), global body FIFA (confed_id 0,
  `champion_of` / `champions_of` + ranking pathway / `host`), `in_quota` title-holder rule, non-world associations kept as
  vacant UNKNOWN berths, league-phase field cut keeps the largest drawable field, projected dates keep round order.
- Data: `intl_afc_v1.json`, `intl_caf_v1.json`, `intl_ofc_v1.json`, `intl_fifa_v1.json` (generator:
  scratchpad gen_e4e5.py — regenerate from the JSON if the scratchpad is gone; the JSON files are the source of truth now).
- Smoke: all 6 confederations + FIFA, small world, 2026-07 -> 2029-07: checks clean, ICC 2027/2028 + CWC 2029 played.

## Last working commit
04ce192 (E3 docs). E4/E5 work is in the working tree, not committed yet.

## Running processes
None started by the weekend work that must survive the session (no importer yet).

## Import queues
None yet (Sofascore not started).

## Check results
- MemoryError ROOT CAUSE (2026-12-04): `intl._feasible_pots` swapped the same two clubs forever in small pots (cap 1), logging
  an event per swap -> unbounded memory (6.8 GB, then MemoryError). Fixed: bounded loop + the incoming club may not create a
  new excess. Repro (small world seed 3, AFC+CAF+OFC, Aug 2028) now passes at ~108 MB.
- tests/test_intl_e4.py: data/quota/in-quota tests green; module-world tests hit a MemoryError when run while another heavy
  python process was alive — being investigated (event growth over 830 days, AFC+CAF+OFC small world).
- tests/test_intl_e5.py: being re-run after the projected-date order fix.
- tests/test_intl.py, test_intl_e3.py (scoped to 3 confeds), test_intl_real.py (expects all 7 data files), test_cups.py: green.

## Limits / findings
- Scheduled task `football-universe-weekend` was created in Auto mode. Unattended runs may be refused app-level actions
  (disabling the schedule at the deadline may need the owner); tasks run only while the Claude app is open and the PC awake.
- Small synthetic world: some AFC associations have fewer clubs than berths (vacant, labelled); league-stage draws relax the
  2-per-association opponent cap there (logged).
- 2029 CWC host undecided -> host berth vacant (31 clubs, one group of 3). OFC Professional League not simulated -> OFC
  Champions League winner used as labelled APPROXIMATION for ICC/CWC after 2026.

## Next concrete action
Finish E4/E5 tests (MemoryError investigation), commit E4/E5, then E6 (national-team real calendars from the research notes
in this session: WC 2030 8 Jun-21 Jul hosts MAR/POR/ESP + ARG/PAR/URU auto-qualified; Euro 2028 9 Jun-9 Jul; Asian Cup
23 Dec 2027-21 Jan 2028 KSA; AFCON 2027 19 Jun-17 Jul KEN/TAN/UGA, biennial; Gold Cup 2027 17 Jun-11 Jul; Copa America 2028
USA 9 Jun-9 Jul 16 teams; UEFA Nations League 2026-27 dates; CONCACAF Nations League 2026-27), then E7 Browser.
