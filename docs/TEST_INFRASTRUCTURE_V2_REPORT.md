# Test infrastructure v2 (v0.4)

2026-12-14. 12 logical cores, 15.7 GB, Windows 11. Commands and categories: `docs/TESTING.md`.

## What changed

- Categories reassigned from a measured `--durations` run: 10 modules moved to `integration` (the international modules had
  been counted as fast unit tests), 35 tests of 5 s or more marked `slow`.
- `scripts/test.py`: a `gameplay` mode; long modes write their 50 slowest tests to `experiments/results/`.
- `tests/worldcache.py`: a synthetic world in a given state is built once and each test gets its own copy. The key covers
  every package source and data file, the save schema, Python, NumPy and the parameters.
- `tests/test_stress_structure.py`: seconds-long checks that stress expectations still match the regulations, so a stale
  expectation is found before the two-hour stress run.

No test was removed. The cache is not used by generator, determinism, save/load or migration tests.

A fault of the cache found during v0.4: a cached world came back without its event history, so a test that looked for
past events found none. The history is now restored with the world.

## Before and after

| fast set | tests | time |
|---|---:|---:|
| v0.3 categories, `-n 4` | 404 passed | 20 min 32 s |
| v0.4 categories, `-n 6` | 224 passed, 1 skipped | 2 min 38 s |

The two sets are not the same: the difference in tests moved to `integration` and `slow`, which `full` still runs.
`smoke`: 15 tests, 9 s.

## Worker count

Four heavy files (competition engine, match engine, pyramid, development), `--dist loadfile`, machine otherwise idle:

| workers | wall time |
|---:|---:|
| 2 | 676 s |
| 4 | 571 s |
| 6 | 545 s |

With four files, four workers already hold one each, so 6 adds little; the longest file sets the floor. Use `-n 4` for a
few files and `-n 6` for the whole suite.

## Remaining bottlenecks

- The international module fixtures (three seasons of several confederations) and the season-long development and pyramid
  tests dominate `integration`; one file cannot be split across workers with `loadfile`.
- The stress run is bounded by simulation speed, which is slower in v0.4 (see the QA report).
- Under heavy parallel load the API test of the hybrid and real worlds can exceed its job timeout.
