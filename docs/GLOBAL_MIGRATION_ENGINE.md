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
