# Youth ecosystem (v0.5 state)

Done: academy potential follows the club's level anchor (which now moves), facilities and staff (which now follow money), the
country's youth index (which now follows facilities, coaching and interest) and a heavy-tailed yearly vintage per country.

Not done: separate models of how many boys and how well trained; participation; the population balance of free and amateur
players (see DYNAMIC_WORLD_BASELINE and TECH_DEBT).

## Population balance (added 2026-12-14)

Measured cause of the growth of players without a club (synthetic small, seed 3): youth sides short on match day were topped
up to eleven with newly created players who stayed for good — 3,211 in the first season and 4,066 in the second, against
1,412 and 468 from the yearly academy intake.

Implemented:

- a youth side plays short-handed; the academy takes people on only below seven (`youth.FEWEST`);
- a senior squad short of players first recalls unattached players of the country, amateurs included (`academy._recall`);
- an amateur without a club is no longer subject to the joblessness retirement hazard: age alone decides;
- career paths are counted each year (professional, semi-professional, amateur, with and without a club) and charted on the
  World page; the free-agent list shows each player's path.

Not yet verified: the size of the population over ten or more seasons with these changes.
