# Dynamic reputation (`reputation.py`) - SIMULATION model

| Measure | Stored | Moves with | Speed |
|---|---|---|---|
| Sporting strength | no (read from `knowledge.public`) | the squad | at once |
| International form `clubs.elo` | yes | every competitive result against expectation; continental K=32, domestic K=16, margin | per match |
| Standing `clubs.reputation` | yes | 0.55 strength + 0.25 form + 0.20 brand | 25% of the gap a season |
| Brand `clubs.brand` | yes | follows standing; titles add to it | up 6%, down 2.5% a season |
| League standing `economy.league_rep` | yes | 0.40 squads + 0.45 international + 0.15 names | 20% a season |
| Level anchor | yes | the club's best 16, relative to the world | 25% a season |

* The international part counts in proportion to matches played abroad: n / (n + 20); old matches fade by 0.6 a season.
* Scales are read from the world when it starts (quantiles) and continue beyond their ends: no country has a ceiling.
* UEFA-style coefficients stay a separate, official-style calculation.
* Following (and so money) draws on the squad (65%) and the brand (35%).

Tests: `tests/test_reputation.py`. Known limits: all national top flights share one scale of results until clubs meet abroad;
the synthetic generator starts some clubs of very small countries at reputation 99 (as in v0.4), and the engine then has to
correct that over years.

## Synthetic starting values (added 2026-12-14)

The generator drew a club's level around its association's strength and cut it at 99, so in a small synthetic world 19 of
1,200 clubs (in some small countries too) started at 96 or above. This is older than v0.5 and was the same in v0.4. The
starting reputation now approaches 99 above 80 instead of being cut off (`generator.starting_reputation`); squad levels are
unchanged and nothing limits later growth. Real-data worlds are not affected. Existing saves keep their values.
