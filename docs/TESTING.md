# Testing strategy (since 2026-12-04)

Goal: a fast daily development loop while keeping every existing check. No test is deleted, weakened, skipped or hidden.
Speed comes only from choosing **which** tests run when, from shared fixtures and from parallel runs.

## Commands
Run from the repo root (`.venv\Scripts\python scripts\test.py <mode>`). Extra pytest arguments go after `--`.
| mode | what | when | measured 2026-12-13, 12 logical cores, 16 GB |
|---|---|---|---|
| `smoke` | 15 tests across all areas | after every edit | ~9 s |
| `changed [BASE] [--deep]` | test files that import a changed module, plus smoke (or `fast` for core changes) | while working | depends |
| `fast` | `unit` tests | before every commit | 2 min 38 s with `-n 6` (224 tests) |
| `gameplay` | director, knowledge, scouting, preplay, windows, economy | after gameplay changes | minutes |
| `integration` | integration tests that are not slow | after data / world-building changes | |
| `full` | everything except stress | end of a stage, core changes | about 2 h with `-n 2` (v0.3) |
| `stress` | multi-season runs, load checks; `FU_STRESS_WORLD=full` = pinned 190k-player world | end of a stage | about 1 h 50 min (v0.3) |
| `files <paths>` | given files / node ids | targeted | |

`fast`, `integration`, `full` and `stress` write the 50 slowest tests to `experiments/results/durations_<mode>.txt`.
`pyproject` deselects stress by default: to run a stress test by node id add `-m stress`.

## World cache and early warnings
- `tests/worldcache.py`: `world_after(days, seed=..., confeds=...)` gives a private copy of a synthetic world in a given state.
  The key covers all package source and data files, the save schema, Python/NumPy and the parameters; states are continued
  from the nearest earlier day. `FU_TEST_CACHE=off` disables it. Never use it where building or saving is what is tested.
- `tests/test_stress_structure.py`: seconds-long checks that the stress expectations (`tests/stress_expectations.py`) match
  the regulations.

## Categories (pytest markers)

Assigned in `tests/conftest.py` from **measured** durations (`pytest --durations=0`), so the lists live in one place:

- `smoke`: one or two fast tests per area (ids, calendar/rollover, generator, competition engine, pyramid, Wikidata, real-data
  positions, Transfermarkt world/queue/runner, network guard).
- `unit`: fast and isolated (tiny/basic synthetic worlds, fixtures in `tmp_path`).
- `integration`: builds the real / hybrid / full global world or a module fixture of it (`INTEGRATION_MODULES`, `INTEGRATION_TESTS`).
- `slow`: a single test measured at 5 s or more (`SLOW_TESTS`).
- `stress`: `tests/test_stress.py`. Covers a 2-season real world, a hybrid-medium season with save/load equality, a synthetic-large season, and (stages E1-E3) three seasons of UEFA, CONMEBOL and Concacaf editions in ONE real world (consecutive editions, results feeding the next edition, one place per club and exclusive competition group, no rest waivers, no match in a FIFA window) followed by save/load in the middle of the next editions. The intl stress test prints the snapshot used, clubs, real persons, the confederations with real regulations, build/run times, calendar-move counts and the date deviation (official vs synthetic). Invariants and competition consistency are checked after every season. The standalone measurement script with timings and memory is `experiments/load_test.py`.

Rules:
- A new test measured at 5 s or more goes into `SLOW_TESTS`.
- A new module building the real/hybrid world goes into `INTEGRATION_MODULES`.
- The conftest refuses to run the whole suite if a listed name no longer exists (renamed test), so no test silently drops out of its category.

## Isolation

- `FU_TM_SNAPSHOT=off`: tests never read the live Transfermarkt layer. They use open data plus the legacy cache (about 2.5k clubs), never the 190k world.
- `FU_NET_STATE` defaults to a per-process temporary file, so network state and priority targets are never in `data/fds`.
- This also makes `pytest-xdist` workers independent.
- Worlds: tests use `generate_world("tiny"/"small")` where a small world proves the point. Expensive worlds are module fixtures shared by the tests of a module.

## Why the suite was slow (measured 2026-12-04, before)

The full suite took 807 s wall clock (674 s in calls, 126 s in setup).

- 22 tests of 10 s or more took 631 s. The 135 tests under 1 s took 19 s.
- `test_api::test_hybrid_and_real_modes_if_real_data_present` took 167 s. It builds the real world through the API and simulates 300 days.
- `test_tm_global::test_cli_live_needs_owner_switches` took 87 s, from a bug: `tm_global run` built the whole discovery index before handing over to the runner, which refused anyway. It is fixed, and the test now takes 2 s.
- Module fixtures: nations 26 s, continental 22 s, cups 16 s, regulations 15 s, openfootball 12 s, competitions 11 s, realdata 11 s.
- Several real/hybrid worlds are built per module with different seeds or modes on purpose: they test different things, so they are kept.

## Before / after (measured 2026-12-04, 12-core machine, same 327 tests, all passing)

| run | before | after |
|---|---:|---:|
| after every edit | full suite, 807 s | `smoke` 5 s |
| before a commit | full suite, 807 s | `fast` 65 s (30–40 s with `-n 6`) |
| full suite, sequential | 807 s | 507 s |
| full suite, parallel (`-n 6 --dist loadfile`) | — | 263 s |

The sequential full run got faster through the `tm_global run` fix (87 s → 2 s). The real-world API test also dropped
(167 s → 27 s) without a code change aimed at it: the "before" run overlapped with the multi-year load-test simulations, so
part of the before figure is most likely CPU contention, not the tests. The like-for-like gain is the tm_global fix plus parallelism.

## Parallel runs (pytest-xdist)

- Use `--dist loadfile`: module fixtures (nations, continental, cups and others) are built once per worker per file, not per test.
- Workers are independent: each worker gets its own `FU_NET_STATE` temp file, and the tests write only into `tmp_path`.
- Memory: every worker that builds a real world needs about 0.8 GB, so `-n 6` peaks at roughly 5 GB.
- Wall time is bounded by the longest file (`test_regulations`, about 2 min), so more than 6 workers does not help.

## What the stress category already found

On the first run (2026-12-04), `test_hybrid_medium_season_then_save_load_equals_continuous` failed. A reloaded world diverged from the continuous run 22 days after a save at season end.

- Cause: `save_world` wrote `meta.json` with sorted keys, so the regulation's zones `{relegated, barrage}` came back as `{barrage, relegated}`, and `record_zones` appended the Swiss Super League zone rows in another order.
- Synthetic worlds never showed it, because their formats do not have this key order.
- Fix: meta keeps its insertion order on save. Regression test: `test_phase1a::test_reload_keeps_the_key_order_of_world_meta` (smoke).
- Saves written before the fix keep their sorted order, so continuing such a save is deterministic, but not identical to a run that never saved.

Stage E1/E2 (2026-12-04), first run on the REAL full snapshot (D-059): `FU_STRESS_WORLD=full` had silently used the test world
(snapshot looked up in the temporary FU_NET_STATE directory) — fixed in the fixture, which now fails if the snapshot is missing.
The full world then found 10 rest violations in 2028 (a round drawn after the day's matches booked a club for the next day) and
ScheduleInfeasible for 33-36-club synthetic tables after the May-31 season-end cap. Regression test:
`test_intl::test_a_match_booked_after_todays_matches_keeps_the_minimum_rest_also_after_reload` (fails without the fix).

## Saved games
Test processes get an empty saves folder (`tests/conftest.py`). Start a server for checks only with
`scripts/qa_server.py <folder>`; it refuses the repository's `saves`.

## Real data and repository copies

Real-data tests look for `..\FootballGame\data` next to the repository. From a copy or worktree elsewhere set
`FU_LEGACY_DATA`; otherwise they are skipped without failing the run. Check the skip count with `-rs`.

## Long-run lab (v0.5)
`experiments/v05_lab.py OUT.json --scale small --seed 3 --seasons 10` writes one summary per season. Run it from a pinned
worktree (`PYTHONPATH=<worktree>/src`) so later edits do not change a run in progress.

