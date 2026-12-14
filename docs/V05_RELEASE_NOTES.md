# v0.5 Dynamic Football Universe - partial, NOT released (2026-12-14)

## Implemented

* v0.4 stabilization (V04_STABILIZATION_REPORT).
* Earned club and league standing, brand, moving level anchors (DYNAMIC_REPUTATION_ENGINE).
* Synthetic starting reputation no longer piles up at the top of the scale.
* National development with economic cycles and youth vintages (FOOTBALL_NATION_DEVELOPMENT).
* Owner investment programmes (OWNERS_AND_INVESTORS).
* Recall of existing players before new ones are made; youth sides play short-handed; amateurs counted separately and not
  retired for being without a club; career-path census and chart.
* Routes from the success of signings, adaptation penalty, league standing in wage demands (GLOBAL_MIGRATION_ENGINE).
* Wage budgets count on part of continental money only; no dividends while in debt.
* "World trends" page, club and country history, investment news.
* Fixes: a club left without players no longer stops the simulation; a career cannot start at a youth side; tests cannot
  reach the user's saves.

## Partially implemented

* Migration: adaptation is a selection penalty only; no work permits or quotas; effect over decades not measured.
* Population: the causes found are fixed, but the size over ten or more seasons is not measured on the final code.
* Financial crises: fewer, not solved (contracts signed beyond budget remain). A great club climbs out of a debt crisis
  within a year and loses nothing on the pitch.
* Build a Nation: an emergent effect shown clearly only for academies (one seed, eight seasons).
* Autonomous club strategies: owner strategies and investment programmes; no separate sporting strategy engine.
* Youth ecosystem and talent geography: vintages and national youth level; no regional geography.

## Missing

* A 100-season run; long runs of the final code; continental champion diversity measurement.
* Manual checks listed as not covered in V05_GAMEPLAY_QA_REPORT, including a completed signing.
* Work permits, registration quotas, agents, federations (some are out of scope for v0.5).

## Saves

Schema 17. A v0.4 save opens and plays on; history and development baselines start from that day.

## Checks

| Run | Code | Result |
| --- | --- | --- |
| Full suite on a pinned snapshot with verified data checksums (19,608 files) | `910b04e` | 600 passed, 20 skipped, **2 failed** |
| Stress, full real world, same snapshot | `910b04e` | 1 passed, 3 skipped |
| The two failed tests and their files | later code | passed; see TECH_DEBT |

No full or stress run has been made on the current code, so the release criteria are not met and there is **no `v0.5` tag**.
