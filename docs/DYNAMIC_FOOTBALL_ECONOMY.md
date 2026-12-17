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

## Measured: the 30% rule for continental money (v0.5, 2026-12-15)

Small synthetic world, seed 3, 4 seasons, `experiments/v05_lab.py --lasting X` (X = share of the expected continental income a
wage budget counts on). One seed: indicative only.

| X | wage budget / revenue (yr 4) | clubs in crisis level 2-3 (yr 4) | total debt (yr 4) | dead clubs |
|---|---|---|---|---|
| 0.0 | 0.476 | 14 | 74 M | 0 |
| 0.3 (rule) | 0.489 | 16 | 74 M | 0 |
| 1.0 | 0.515 | 22 | 116 M | 0 |

Counting on all the continental money (1.0) raises wage budgets, crises (+57% against 0) and debt (+57%); counting on none costs
about 2.7% of the wage share. 0.3 sits next to the cautious end without any visible loss. No catastrophic case in any setting; more seeds needed before the value is called calibrated.

## Controlled paired experiments (v0.5, small world, 6 seasons, seeds 3 and 11)
Each intervention is a test-world hook (`experiments/v05_interventions.py`, nothing of it exists in the game) compared with a control of the same seed (`experiments/v05_pairs.py`). Means over seasons 3–6; "revenue" is the last season. Invariants held in all 10 runs (0 problems), no club died.

| Intervention (target country) | Seed | Strength | Youth index | Revenue | Crisis clubs (max) |
| --- | --- | --- | --- | --- | --- |
| A develop (EST: grounds and coach education +0.5) | 3 / 11 | −1.4 / +6.7 | +3.7 / +2.9 | −23% / −11% | 1 / 0 |
| B academies (GHA: built up once) | 3 / 11 | +2.6 / +0.4 | −0.8 / −0.7 | +29% / −12% | 0 / 0 |
| C boom then withdrawal (CHN) | 3 / 11 | +2.8 / −1.8 | −1.1 / +2.2 | −9% / −9% | 0 / 0 |
| D debt crisis of the biggest club (ENG) | 3 / 11 | +2.7 / −6.4 | −0.9 / +1.7 | −31% / −5% | 0 / 1 |

Reading (two seeds, small countries; the league-strength noise between runs is about ±4 points):
- A: the youth index rises in both seeds (+3 to +4) and costs revenue in both (the money goes into grounds and coaching); strength does not follow reliably in six seasons.
- B: no consistent effect on strength, youth index or revenue once the one-off build-up is over; the academy effect needs more than six seasons or is small against the clubs' own spending.
- C: after the money is withdrawn, the country's revenue is about 9% under the control in both seeds (nothing lasting is left from the boom); strength during the boom is not consistently higher.
- D: the country's revenue is lower in both seeds (−31%, −5%), with one crisis club at most and no closed club; the crisis of one big club is absorbed (restructuring, `distress.py`) without a chain failure. Strength differences have opposite signs, so no claim is made.
- Not claimed: any effect size. These are directions in two seeds; three or more seeds and longer runs would be needed.
