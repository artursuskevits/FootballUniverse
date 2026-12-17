# Migration (v0.5)

All numbers below are SYNTHETIC game rules (`migration.py`). Nothing sets a quota or a minimum share of foreigners.

## Implemented

| Force | Where | Effect |
| --- | --- | --- |
| Success of earlier signings | `migration.yearly` | a club's permanent signings from a country, 300 days to 4 years old: +1 if the player made 900+ minutes for the buyer, -0.5 under 300; score = sum/4, kept between -0.5 and 1 |
| Where a club looks | `knowledge.network` | a positive route adds up to 0.5 to what the club knows of that country; a negative one shrinks it |
| Whom it prefers | `migration.fit` (market) | up to +6 ability points for a proven route; -3 for a player from another confederation who never played abroad |
| Staff knowledge | `knowledge.network` (v0.4) | where staff and scouts come from and have worked |
| Money | `contracts.demand`, budgets | unchanged: a club buys what it can pay |
| Attractiveness of leagues | `migration.reluctance` | wage demand x(1 + gap/100) for another country, gap = league reputation left minus joined, between -8% and +35% |
| Fading | `knowledge.ROUTE_DAYS`, 4-year window | a route nobody uses disappears |
| National effect | `finance` (v0.5) | exports raise interest and investment in the selling country |

Tests: `tests/test_migration.py` (success widens, failure narrows; a drop in standing costs more).

## Partially implemented

- Adaptation is one selection penalty. There is no settling-in period that changes a player's performance, no language model.
- Keeping and leaving is decided by wage demand, renewals and offers; a player does not weigh expected playing time.
- Staff move between countries and carry knowledge, but no staff migration market aims at it.

## Not implemented

Work permits, registration quotas, agents as route makers, feeder-club agreements.

## Measured

Effect on real flows over decades is not yet measured: the long runs in `WORLD_EVOLUTION_REPORT.md` were started on the code
before this engine unless that report says otherwise.

## v0.5 measurements (small world, 8 seasons old, seed 3; `experiments/v05_migration.py`)
- Permanent moves per season about 3,700; international share about 56% (2,070 of 3,700). Synthetic world with many small countries; not compared with real data.
- Exports by country group (weak/middle/strong by mean player level): about 720/650/710 a season; imports 440/660/990. Strong countries import 2.2× what weak ones do.
- Retention of young talents (age ≤ 23, top tenth by true ability; the experiment may read it, the game never shows it): weak countries keep 60–70% at home (30–40% abroad), middle 76–77%, strong 81–82%. Unattached: 4–10%.
- Route stability: 1,500–1,540 country-to-country routes a season; the 50 biggest overlap 4% year to year, but 43% of moves use a route that existed the year before. Corridors are diffuse, not fixed. Whether the real world is more concentrated (Brazil→Portugal) is a calibration question for the real snapshot.
- Staff: before the fix managers and directors moved exactly once per role per month and always abroad (the poaching search took the best coach of the whole world). Now a coach is fetched with a distance cost (`staff.ABROAD`, `staff.OTHER_CONFEDERATION`, SYNTHETIC): 4–8 domestic and 16–20 international a year. Still mostly abroad, because vacancies of the biggest clubs draw from a world list; no quota was used.
- Young signings (age ≤ 19) by AI clubs: 154–200 a season. Per club: "Buy and resell talent" 0.53–0.56, "Academy development" 0.26–0.30, "Financial stability" 0.04, "Win now" 0.02. So youth buying is purposeful by owner strategy, not a by-product. About 30% are placed in the youth squad of the club, 60–65% in the first squad; none goes to a separate youth side. There is no dedicated "academy purchase" session; the strategy only shifts the preferred age and resale weight.
