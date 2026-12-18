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

## State at the end of v0.5 (2026-12-18)

Done (decisions D-097 to D-101, architecture and measurements in `YOUTH_AND_LABOUR_ARCHITECTURE.md`):

- **Levels of detail (D-097).** A person is professional, semi-professional, amateur or dormant; dormant people are kept but skipped by the daily systems.
- **Who goes dormant and who comes back (D-098).** Rules by age, level and months without a club; a dormant person can return to football.
- **National youth reservoir (D-099).** One yearly draw per country from the places of its academies, football culture, popularity, infrastructure and coach education; boys are placed by need (full academies, small academies, joint regional teams). A youth intake nobody can place is not created; a squad that cannot field eleven asks existing people (free, dormant) before new ones are made.
- **The youth year has an order, and it is checked (D-100).** Contracts, ageing, trials, intake, then competitions; a test asserts no violation.
- **AI clubs and young players.** Buying young is purposeful and driven by the owner's strategy: per club and season "Buy and resell talent" signs 0.53 to 0.56 players aged 19 or less, "Academy development" 0.26 to 0.30, "Financial stability" 0.04, "Win now" 0.02. About 30% go to the youth squad, 60 to 65% to the first squad. There is **no separate academy-purchase mechanism**; nothing was added for it.
- Measured: 10, 30 and 100 seasons (small and tiny), the real world for five seasons, a hybrid world for three.

Partial or not done:

- All dormancy, return, reservoir and coach-distance numbers are SYNTHETIC and not calibrated against real participation or real careers.
- Regional geography of talent does not exist (only the country).
- The dormant pool is never archived to a compact store; the save grows (1.0 GB after 30 small seasons).
- The small world at 30 seasons and the real world at 5 are not at rest; only the tiny world (100 seasons) is.
- No news item "returned to football" and no person page for dormant people beyond their status.
