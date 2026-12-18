# Build a Nation (v0.5 state)

Not a mode. The loops that exist: results -> standing -> market -> income -> facilities -> youth -> squads -> results; and
back: wear of infrastructure, fading interest, economic slumps, owners giving up. Staff leaving, wage pressure from rivals
and failed campaigns as separate causes are not modelled. No controlled experiment has been run, so no claim is made that a
small country can be built into a power in a given time.

## Controlled experiments (2026-12-14)

Synthetic small, seed 3, eight seasons; one control world and one world with all interventions at once
(`experiments/v05_interventions.py`, test worlds only). Countries share a world, so their markets touch. One seed: read these
as one observation each, not as effect sizes. Country codes are the synthetic world's countries, not the real ones.

| Intervention | Measure after 8 seasons | Control | Treated |
| --- | --- | --- | --- |
| EST: coaching, infrastructure, investment, interest held up | youth index | -4.3 | 6.7 |
| | league reputation (start 70.3) | 67.6 | 70.3 |
| | country strength (start 114.1) | 112.2 | 109.9 |
| GHA: academies built up once | country strength (start 110.5) | 110.8 | 118.2 |
| | league reputation (start 64.9) | 67.0 | 70.4 |
| | players sold abroad in season 8 | 30 | 15 |
| CHN: owners rich for 4 seasons, then not | league reputation, season 4 / 8 (start 52.8) | 54.1 / 59.6 | 55.9 / 56.8 |
| | country strength, season 3 / 8 (start 91.4) | 95.5 / 101.3 | 98.2 / 100.6 |

- **GHA** shows the clearest chain: better academies, stronger top-division squads, a better ranked league.
- **EST** raised the youth level but not top-division strength within eight years: a partial result.
- **CHN** rose in the boom and ended below the control's league reputation; no crisis followed the withdrawal. The effects are
  small against the difference between runs.
- **Crisis of a great club (ENG)** was not measured by the country figures; see below.

### Crisis of a great club (followed separately)

The most reputed club of the country got debt of twice its revenue, an emptied account and an owner with nothing left.

| Day | Crisis level | Debt, millions | Wage budget, millions | Reputation |
| --- | --- | --- | --- | --- |
| 0 | 0 | 0 | 149 | 68 |
| 40 | 3 | 669 | 149 | 68 |
| 400 | 1 | 176 | 128 | 69 |
| 799 | 1 | 142 | 162 | 70 |

The club reaches the worst level and climbs out within about a year. Debt falls far faster than revenue alone would allow, so
a creditors' write-down (`distress.py`) is the likely route; the events of this run were not kept to confirm it. **The crisis
left no sporting mark:** reputation and budgets were back or higher within two years. For a great club this is too forgiving,
and it is recorded as a model limit.

### Crisis of a great club with a journal (final code, 2026-12-18, `experiments/v05_giant_crisis.py`, small synthetic, seed 3, ENG, 900 days)

Same shock; this time the events and the financial journal were kept, so the route out is known and no longer a guess.

| Day | Date | Crisis level | Debt, millions | Overdue, millions | Wage budget, millions | Transfer budget, millions | Reputation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | Sep 2026 | 3 | 669 | 310 | 149 | 54 | 68 |
| 156 | Feb 2027 | 3 | 234 | 112 | 149 | 47 | 66 |
| 215 | Apr 2027 | 1 | 164 | 0 | 149 | 47 | 66 |
| 459 | Dec 2027 | 1 | 142 | 0 | 173 | 0 | 69 |
| 703 | Aug 2028 | 0 | 78 | 0 | 229 | 0 | 71 |
| 825 | Dec 2028 | 0 | 4 | 0 | 229 | 0 | 70 |

- **Route out, from the events:** day 3 level 3; day 156 `DebtRestructured` (claims 989m, 35% kept, 435m written off, covenant of 1,095 days); day 184 `OwnerChanged` (an investor, strategy "Win now"); day 215 `FinancialRecovery` to level 1. After that the club repays in instalments under the covenant, with a transfer budget of zero from late 2027 to the end, and leaves the crisis in August 2028.
- **Sporting mark:** reputation dips two points and comes back within two years; the transfer budget is zero for more than a year; the wage budget does not fall. The earlier note that the crisis left no sporting mark stands for the pitch, but not for the club's buying power.
- The control world (no shock) is in the same folder of results; its ledger shows dividends paid and no restructuring.
- **Still not covered:** the owner leaving without a successor, a one-off prize as the way out, and obligations to creditors being tested one by one (the covenant is exercised here, not tested case by case).

### Paired experiments (two seeds, six seasons)
The four interventions of the table in `DYNAMIC_FOOTBALL_ECONOMY.md` ("Controlled paired experiments") each give a direction in two seeds, not an effect size: developing a country raises its youth index and lowers its revenue; a boom followed by withdrawal leaves revenue about 9% under the control. League-strength noise is about +-4, so no claim of "build a nation in N years" is made.
