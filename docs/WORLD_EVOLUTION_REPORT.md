# World evolution: v0.4 against v0.5

SYNTHETIC worlds, simulated data. Same scale and seed for both versions; `experiments/v05_lab.py`.

**What these v0.5 runs contain.** Code at `035b85d`: dynamic reputation, nation development, investments, route fading. They
do **not** contain the later population, migration, starting-reputation and wage-budget changes. They must not be quoted as
the behaviour of the final version.

## Same window, same seeds (synthetic small, 1,200 clubs)

Country strength = mean of the 8 best top-division squads. Rank correlation is between start and end (1 = no change).

| Run | Seasons | Strength rank corr. | League reputation rank corr. / mean change | Clubs in crisis (level 2+) | Revenue x start |
| --- | --- | --- | --- | --- | --- |
| v0.4 seed 3 | 5 | 0.95 | 1.00 / 0.1 | 55 | 1.11 |
| v0.5 seed 3 | 5 | 0.86 | 0.98 / 3.0 | 33 | 1.22 |
| v0.4 seed 11 | 5 | 0.95 | 1.00 / 0.1 | 66 | 1.13 |
| v0.5 seed 11 | 5 | 0.83 | 0.98 / 3.2 | 36 | 1.17 |
| v0.4 seed 23 | 5 | 0.94 | 1.00 / 0.2 | 48 | 1.12 |
| v0.5 seed 23 | 5 | 0.88 | 0.98 / 3.2 | 22 | 1.20 |
| v0.4 seed 3 | 7 | 0.90 | 1.00 / 0.2 | 53 | 1.18 |
| v0.5 seed 3 | 7 | 0.80 | 0.96 / 4.8 | 40 | 1.35 |
| v0.5 seed 3 | 10 | 0.65 | 0.90 / 7.2 | 22 | 1.56 |
| v0.5 seed 11 | 10 | 0.66 | 0.92 / 8.2 | 21 | 1.48 |
| v0.4 seed 23 | 10 | 0.87 | 1.00 / 0.4 | 41 | 1.25 |
| v0.5 seed 23 | 10 | 0.70 | 0.92 / 7.9 | 20 | 1.56 |

## Thirty seasons (synthetic tiny, seed 3)

| | v0.4 | v0.5 |
| --- | --- | --- |
| Strength rank correlation | 0.88 | 0.54 |
| Top 10 countries still in the top 10 | 7 | 6 |
| League reputation rank correlation / mean change | 1.00 / 0.2 | 0.66 / 6.8 |
| Top-20 clubs' share of revenue | 0.502 to 0.433 | 0.488 to 0.452 |
| Clubs folded | 7 | 11 |
| Players without a club at the end | 965 | 1,139 |

Largest movers in the v0.5 run (league reputation): up GER 44 to 66, KOR 34 to 58, IND 31 to 57, CHA 33 to 53; down LTU 82
to 66, MSR 64 to 51, OMA 72 to 60. In v0.4 no league reputation rose over thirty seasons.

## Reading

- v0.4's league reputations were effectively fixed. In v0.5 they move, and the movement accumulates with time.
- The correlation over ten seasons (0.65 to 0.70) is consistent across the three seeds, so it is not one lucky run.
- Crises were fewer in v0.5 even before the wage-budget fix.
- Both versions grew the pile of players without a club in the small world (about 2,000 to 20,000). That was the reason for the
  population work, which these runs do not include.

## Not done (state of 2026-12-14; see the final-code section below for what has been done since)

- Continental champion diversity: the lab did not record it (the field came out empty).

## Real and hybrid worlds (added 2026-12-14, code after the population, migration and budget changes)

Local pinned data, no network requests. No invariant problems and no club folded in either.

| | Real, start | Real, season 1 | Real, season 2 | Hybrid, season 1 |
| --- | --- | --- | --- | --- |
| Clubs in the world | 9,025 | | | 10,633 |
| Active players | 225,127 | 238,867 | 238,397 | 270,487 |
| Without a club | 0 | 6,392 | 23,957 | 7,714 |
| Clubs in crisis (level 2+) | 0 | 12 | 27 | 41 |
| Clubs with a negative balance | 0 | 225 | 408 | 429 |
| Moves abroad in the season | | 2,481 | 3,036 | 3,429 |

- Players without a club in the real world reached 10% after two seasons, measured at the end of the season just after
  contracts ran out. The yearly census, taken earlier in the year, counted 6,358. Whether the figure settles is **not
  measured**: this is the main open population question.
- Two seasons are too few to judge the movement of league reputations (England 92.4 to 92.6, Brazil 57.5 to 61.8).
- About 15 minutes of computing per season for the real world on this machine.

## The final code (2026-12-18)

The tables above come from earlier code. These runs are of the final code (levels of detail, national youth reservoir, return
to football, ordered youth year, coach search near home); full tables are in `YOUTH_AND_LABOUR_ARCHITECTURE.md`.

| Run | Result |
| --- | --- |
| Small world, seeds 3, 11, 23, 10 seasons | active players 45.0k to 45.4k, free 13.2k to 13.5k, dormant 8.0k to 8.2k, about 131 s a season; three seeds agree |
| Small world, seed 3, 30 seasons | 180 s a season; active 52.6k, free 19.3k, dormant 20.1k, 108k persons kept, save 1.0 GB; growth slowing (about +6k persons a year), **not at rest** |
| Tiny world, seed 5, 100 seasons | 59 s a season; **at rest from about season 70** (active about 16.2k, free about 5.5k, dormant about 4.4k) |
| Full real world, 5 seasons | 9,043 clubs, 806 to 984 s a season, memory 0.9 to 1.6 GB; free agents 8.6k, 29.9k, 36.8k, 40.9k, 42.5k (rising, slowing, **not at rest**); 0 invariant problems, no club died |
| Hybrid world, 3 seasons | 8,093 clubs, 767 to 829 s a season; free agents 10.3k, 35.1k, 43.1k; 0 invariant problems, no club died |
| Same world, v0.4 against v0.5, 3 seasons | 328 s against 346 s (+5%, one run each, noise about 10%); memory at the end 399 MB against 349 MB; free agents 11.8k against 6.7k |
| A v0.4 save opened by v0.5 | schema migrated, data equal, 0 problems, equal hash after reload |

Reading: the number of people without a club is now bounded by dormancy, return and the age rule rather than growing with
every season in the tiny world, and the three small-world seeds agree. The small world at 30 seasons and the real and hybrid
worlds at five and three seasons are still settling; one cannot say where they settle. The paired experiments (two seeds, six
seasons) are in `DYNAMIC_FOOTBALL_ECONOMY.md` and give directions only.
