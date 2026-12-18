# v0.5 Dynamic Football Universe - release notes (2026-12-18)

All world numbers below come from SYNTHETIC worlds unless a row says real or hybrid. Real data stays out of Git.

## Implemented

* v0.4 stabilization (V04_STABILIZATION_REPORT).
* Earned club and league standing, brand, moving level anchors (DYNAMIC_REPUTATION_ENGINE); starting reputation no longer piles up at the top.
* National development with economic cycles and youth vintages (FOOTBALL_NATION_DEVELOPMENT); owner investment programmes (OWNERS_AND_INVESTORS).
* Levels of detail: professional, semi-professional, amateur and dormant people; who goes dormant and who returns (D-097, D-098).
* National youth reservoir with placement by need; an unplaceable intake is not created; a short squad recalls existing people first (D-099).
* The youth year has a fixed order that a test checks (D-100).
* Migration: routes from the success of signings, adaptation penalty, league standing in wage demands (GLOBAL_MIGRATION_ENGINE); a club looks for a coach near home first (D-101).
* Financial sustainability: wage budgets count on part of continental money only, no dividends while in debt, restructuring with a covenant, a complete financial journal.
* Save schema 18 with a migration from 17; a v0.4 save opens and plays on.
* "World trends" page, club and country history, investment news; free-agent list with career paths.
* Test infrastructure: `scripts/test.py` modes, real-data preflight with a data manifest and expected commit, the user's saves compared before and after.
* Gameplay QA through the built-in browser, three passes (V05_GAMEPLAY_QA_REPORT); defects found in the third pass fixed: a counter offer typed in millions was sent as euros (now a readout and a refusal below the buyer's own offer), a deal waiting for a closed window looked frozen (now says when the window opens), a talk that waited months was dropped without a letter on the day it closed.

## Measured (details: WORLD_EVOLUTION_REPORT, YOUTH_AND_LABOUR_ARCHITECTURE, DYNAMIC_FOOTBALL_ECONOMY, BUILD_A_NATION_MODEL)

| Run | Result |
| --- | --- |
| Small world, 3 seeds, 10 seasons | the seeds agree; about 131 s a season |
| Small world, 30 seasons | growth slowing, **not at rest** |
| Tiny world, 100 seasons | at rest from about season 70 |
| Real world, 5 seasons | 0 invariant problems, no club died; free agents still rising (8.6k to 42.5k), **not at rest** |
| Hybrid world, 3 seasons | 0 invariant problems, no club died |
| v0.4 against v0.5, same world, 3 seasons | 328 s against 346 s (+5%, noise about 10%) |
| v0.4 save opened by v0.5 | migrated, data equal, 0 problems |
| Paired experiments (two seeds, six seasons) | directions only, not effect sizes |
| Great-club debt crisis | 3 to 0 in about 21 months by restructuring, a new owner and instalments; transfer budget zero for over a year |

## Partial, not complete

* Migration: no work permits or quotas; the international share (56%) and its diffuse routes are not compared with real data.
* All dormancy, return, reservoir and coach-distance numbers are synthetic guesses, not calibrated against real careers.
* AI clubs buy young players through owner strategies; there is no separate academy-purchase mechanism.
* No regional geography of talent; the dormant pool is never archived.
* The real world's free pool and the small world at 30 seasons have not come to rest; one cannot say where they settle.
* Not repeated on the final code: an owner leaving without a successor, a one-off prize as the way out of a crisis.
* Not covered by hand in the browser: English interface and light theme, South American and Asian clubs, owner objectives.
* Observed in play and not fixed (V05_GAMEPLAY_QA_REPORT): a free agent's public value is far below his value after joining; the free-agent negotiation page keeps empty labels; "ready for the first team" is shown for most young players; two charts are empty until a second year.

## Out of scope, not built

Club Owner, Federation and Agent gameplay, the World Simulator profession, a full world editor, mass import of external data, a Match Engine rework, spatial match simulation, next-generation Football DNA, interface redesign, new professions.

## Checks

Code `ee02521`; pinned snapshot; data manifest of 19,608 files made before the runs and verified after.

| Run | Result |
| --- | --- |
| Full suite (`-n 4`, real data) on `174d41d` | 661 passed, 1 skipped, 1 failed (2 h 16 min) |
| The failure: `test_renewals_in_one_month_share_the_room_that_is_left` | the test depended on the dice (only one of six players had a 77-97% chance of accepting); fixed on `ee02521` by fixing the dice, assertions unchanged; the file then ran 7 passed |
| The one skip: `test_stress_structure` (full world only) | run with `FU_STRESS_WORLD=full`: 3 passed |
| Stress, full pinned world, on `ee02521` | 4 passed (4 h 08 min) |
| Data manifest (19,608 files) checked again after all runs | equal |

The full suite was not re-run after the one-test fix: the change is a test file only, and that file was re-run.
