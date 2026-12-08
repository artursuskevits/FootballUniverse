# Player Development & Youth Engine (implemented 2026-12-08)

## Modules
- `development.py` — monthly growth and ageing of ability and 37 attributes; coaches pick training focus and intensity,
  position learning; slow decline of players without a club.
- `academy.py` — national and club youth values, intakes on each association's calendar, first/reserve/youth moves,
  squad sizes per team, release, free agents, retirement.
- `archive.py` — compressed, immutable columnar chunks (match lines, events, yearly attribute records), saved with the world.
- `matchrules.py` — substitution and bench limits per competition (default 5 + 1 in extra time, bench 9: SYNTHETIC).
- `api/careers.py` — public attribute history, development card, club academy page.

## Rules that matter
- Growth depends on age (with a personal timing shift), professionalism, ambition, facilities, coaching, minutes, level of
  matches, momentum, injuries, intensity and focus. Potential can bloom, be wasted or erode.
- Physical qualities decline from about 28, technical about 31.5, mental about 34, with personal differences.
- No fixed retirement age.
- Free agent = active player without a club. Stays in the world, declines gradually, may stay several seasons, can be signed;
  retirement hazard depends on age, time out, ambition, ability and injuries.
- No national ceiling on potential; every association has a non-zero chance of a world-class player.
- True ability, potential and personality never leave the engine through the API.

## Temporary stand-ins
- `academy.sign_free_agents` (same-country signing for shortages and an occasional upgrade) is replaced by the transfer market.
- The youth squad plays no matches: it only gives a development-exposure estimate.

## Measured
Balance runs: `experiments/career_balance.py`, results in `experiments/results/`.
Players with intake potential >= 140 (small world, intakes 2027-2030, followed to 2039): 24 % came within 5 of it,
54 % within 10, 10 % missed by more than 20, almost none by more than 40.

## Known limits
- Complete failures of top prospects are very rare (see above).
- No youth leagues or youth statistics; reserve teams play only where the pyramid has them.
- Country population, football culture, academy and facility values are synthetic.
- No contracts or transfer market. Attribute history has one record per year.
- Former players reach staff roles only through the existing manager-vacancy logic.

## Verification 2026-12-08
- Full suite 471 passed; stress on the full pinned snapshot 4 passed (three seasons in 659 s).
- 100 years, 422 clubs (`career_balance_100y_2026-12-08.json`, 39 min): no invariant violations at the 10-year checks, players
  in clubs 9.4-9.7 thousand, free agents at most 878, mean ability 92.7-94.2, smallest squad 20.
- Full real world: seasons 195 and 230 s, peak memory 1.98 GB (0.94 GB at the Match Engine stage), archive about 40-45 MB a
  season, save 257 MB after two seasons (save 1.6 s, load 0.7 s).
- Archive and person rows grow without bound over decades (141 MB and 81 thousand rows after 100 years of the small world).
