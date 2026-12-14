# Dynamic economy (v0.5 state)

New: income per head with cycles and slumps in constant prices; brand feeds following (65% squad, 35% brand); league standing
feeds the domestic market; owner money is a multi-year programme from the owner's own wealth; facilities follow revenue.
Unchanged from v0.4: TV deals every three years, sponsors, market values, crises and distress rules.

Not done: decomposition of the rise in crises, comparison of international fees with reality.

## Why clubs fell into crisis, and why signings played less (added 2026-12-14)

Measured on synthetic small, seed 3 (`experiments/v05_analysis.py`), before the change:

- clubs in crisis rose 0, 11, 23, 33 of 1,200 over four seasons;
- in crisis clubs, player wages were 108 to 152% of revenue, against 45 to 48% in sound clubs;
- the revenue forecast includes expected continental money; a club that reached a continental competition once saw its
  forecast, and so its wage budget, jump 10 to 30 times, signed contracts of several years, and lost the money the next season;
- some of the same clubs had paid dividends out of the windfall.

Implemented: the wage budget counts 30% of expected continental money (`economy2.LASTING_SHARE`); a club that owes money pays
no dividend.

**Partial.** Same seed after the change, third year: 21 crisis clubs instead of 26, worst 1% wage bill 2.2 times budget instead
of 2.6. The rest comes from contracts already signed and from clubs that keep players beyond their budget to fill a squad;
that is not solved. One seed, three years.

Signings' minutes (same runs): the median rose from 730 to 945 over four seasons, so the fall seen in the earlier run
(710 to 515) did not reproduce on current code. Players under 21 stay well below older ones (642 against 1,025) and free
signings below paid ones (760 against 1,065). The cause of the earlier fall was not isolated.
