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

## Not done

- One hundred seasons.
- Long runs of the final code.
- Continental champion diversity: the lab did not record it (the field came out empty).
