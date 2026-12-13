# Football Universe v0.3 — Football Economy & Data Accuracy

**To get the new economy, start a new world.** Saves made before v0.3 load and go on with the old economy.
After updating, restart the game server so the interface and the engine match.

## What changed

* **Club money** is built from broadcasting, sponsorship contracts, commercial income, a following abroad, match days and
  competitions; budgets come from what a club can afford. Real Madrid now earns about €1.17bn a year instead of €196M.
  Details: `FOOTBALL_ECONOMY_V2.md`; sources: `FINANCIAL_DATA_SOURCES.md`.
* **Stadiums** have real names and capacities where open data has them.
* **Transfer market:** player values match the level they were read from; fees of €100m+ happen; no fees for players who
  are not professionals.
* **Managers** are judged on current results against what the squad and money promise; far more realistic turnover.
* **Divisions** of seven European countries use 2026/27 participants; duplicate clubs merged; small synthetic worlds have
  normally sized leagues; synthetic and hybrid worlds start with some free agents.
* **South American and Oceanian cups of 2026** are played.
* **Transfer windows** use published dates for seven countries. You can negotiate at any time; a deal made while your
  window is shut completes when it opens.
* **Estonia** has squad list limits taken from the federation's regulations.
* **New finance pages** (English and Russian): income sources, operating profit and cash, obligations, sponsors,
  television deals, country comparison, and where each figure comes from.

## QA items

| Item | Status |
|---|---|
| QA-002 old divisions | partly fixed: 7 countries updated, Netherlands could not be matched |
| QA-004 poor giants | fixed for new worlds |
| QA-006 no free agents | fixed for synthetic and hybrid; real worlds still start with none |
| QA-016 two-club leagues | fixed |
| QA-024 missing 2026 cups | fixed |

## Known limits

* Revenue is real only as a starting point for eleven clubs; all others are estimates. Al Hilal comes out far too poor,
  Palmeiras and Ajax low, the totals for England and Spain high.
* International transfer fees are still several times smaller than in reality; too many small moves carry a fee.
* Wages in lower divisions are too high for part-time football.
* Free agents triple in the second season of the full world (as before v0.3).
* League reputation moves very slowly and not at all in tiny worlds.
* Registration rules are PARTIAL for seven countries and unknown (unrestricted) elsewhere.
* About ten clubs are still imported twice under different spellings.
* No taxes, amortisation or financial fair play. No new professions.

## Measurements

Multi-season runs and before/after tables: `WORLD_BALANCING_V2_REPORT.md`. Data quality: `DATA_ACCURACY_REPORT.md`.

## Checks

* Full suite on the final code (2026-12-13): 571 of 571 passed.
* Stress on the full pinned snapshot: all 4 passed. Three passed in one run; the fourth expected the South American
  history to start in 2027, was updated for the 2026 cups and passed on its own rerun.
* Old saves: copies of two pre-v0.3 saves loaded, played 400 days, resaved and reloaded to the same state. One
  (`ui_formats`) already had two integrity violations when loaded (players without a position, inconsistent match
  statistics); v0.3 neither added to nor repaired them.
* Interface: type check and build passed; 1,212 translation keys, none missing.
* Full real world: build about 355 s, seasons about 490 s and 710 s (v0.2: 296 s, 580 s and 680 s).
