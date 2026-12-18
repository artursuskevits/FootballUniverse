# Youth football and the labour market: findings and proposal (v0.5, 2026-12-15)

Status: findings are measured (small synthetic world, seed 3, `experiments/v05_popwatch.py`, `v05_cohort.py`, `v05_youth_trace.py`).
The proposal was approved on 2026-12-15 and is IMPLEMENTED (see "Implemented" at the end); "What is in the code (interim)" describes the state at df184a3.

## What was measured

| Question | Result |
|---|---|
| Why did youth sides fall 1101 -> 58 -> 4? | A side entered in year one only through the one-off seeding of "capable" academies (pool about 10 boys, under `MIN_POOL` 14). From year two it needed 14 eligible boys of its own. Regular intake is about 1 boy per club a year (ages 15-17, eligible under 19 for about 3.5 years): about 3,500 boys in the whole small world, about 16 a country. A four-team league of 14 needs about 56. No club is excluded for good: it simply never again has the boys. |
| Are boys lost? | Yes, at contract expiry. Of 4,589 boys under 17.5, 25% had no club a year later. Released by `contracts.expire` (not renewed): the renewal rule compared a 16-year-old with the first-team anchor (median 27 points below), so he was let go. About half of the renewal talks of boys ended in a refusal (the general acceptance model, plus 14% where the wage budget left no room). |
| Order of events | Youth competitions are formed at the season start; the yearly academy intake runs on the association's start month. A youth side is formed from the players on the roster on that day. |
| Population | Without any youth support the free pool grows without an exit: amateurs are exempt from the unemployment hazard and retire only at their personal horizon (about 35). |

## What is in the code (interim)

1. A club with a capable academy keeps the boys its youth side needs at contract end (`contracts._youth_side_keeps`).
2. Boys without a club join academies that are short (`youth.recruit_trialists`): existing persons only.
3. Joint teams: up to 6 clubs of a region, from 2 boys each, a group is complete at 14 (`youth._entrants`).
4. Upkeep intake: a capable academy takes on what its side lacks, over years of eligibility (`academy.upkeep_intake`), throttled by the share of boys under 20 who have no club (`queue_pressure`: 15% -> full, 40% -> none). The 40% figure is an experimental throttle, not a design.
5. `academy._keep_score` and renewals read the knowledge model (club view / public estimate), not true ability and potential.

Result (8 seasons): sides 243, 297, 262, 185, 120, 141, 159 (not 4, not zero); matches below 7 players 0-4 a year; creation for squad cover 3-4 a year; active players 35.9k -> 45.8k; free agents 1.6k -> 15.5k, of which amateurs 11.4k and rising.
The free pool still grows: amateurs have no exit that is not "retire".

## Proposal: separate youth supply from the professional labour market

1. **Youth reservoir by country, not by club.** Boys of youth age who play organised football are a function of the country (population, participation, facilities, coaching), materialised as persistent persons when they reach 15, and assigned to the nearest youth-running organisation. The demand of youth leagues (sides x pool / years of eligibility) is then met by the country's reservoir, not by each club's pro academy. Population grows with the number of youth sides a country really runs; nothing is created to fill a squad.
2. **Levels of detail, one person each, never deleted.**
   - *Active professional / semi-professional*: full daily simulation (as now).
   - *Registered amateur*: monthly step; plays in amateur and youth football; keeps ability decline, injuries, contracts.
   - *Dormant*: not on the labour market and not in the daily systems; ability and age advance lazily once a year; identity, history, ratings kept; can return (`comeback`) by a hazard that depends on age, country demand and former level, or be recalled by a club short of players. Dormant is not retirement.
   Move between levels by what a person does (months without a club, age, scope), not by a quota; no cap on the total.
3. **Separate throttles.** Youth intake responds to boys under 20 without a club; the adult labour market has its own; neither uses a global share of free agents.
4. **Order in the year.** Run the yearly intake and the age-category roll-over before the youth competitions are formed; record the pool at formation (done in `v05_youth_trace.py`).

## Not yet decided / open

- Whether the amateur and dormant tiers are worth their cost in the full real world (about 196k real persons): needs a measurement of the daily systems' cost per person.
- Calibration of the country reservoir against real participation (SYNTHETIC until sourced).


## Implemented (v0.5, after df184a3)

- `levels.py`: DORMANT life state (`persons.status` 2, `dormant_since`), registered amateur as a view, monthly drift to dormant for
  amateurs without a club (6+ months out, adult), return by own wish / club call (`academy._recall` pool) / country shortage,
  `wake` applies the time away once (ability rust, physical attributes, fitness). Retirement by age applies to dormant people.
- `reservoir.py`: one yearly draw per country (places x participation: population, culture, popularity, infrastructure, coach
  education), placed by need among full academies / small academies / clubs without one (joint regional teams). Free boys go to
  trials first. The queue throttle of youth intake (boys under 20 without a club) is separate from the adult labour throttle.
- `youth.note_stage` / `_check_order`: trials -> intake -> formation, violations kept in `meta["youth_cycle"]["problems"]`.
- Cost measured before the change (small world, 2034, 69k person rows, 120 days): market 54%, competitions 32%, development 6%,
  careers 4%. Both big shares scale with clubs, not with free people, so dormant is not a speed measure; its effect is the pool.

### Small world, seed 3, 8 seasons, against df184a3 (same seed, same horizon)

| Year | Youth sides (df184a3 -> now) | Matches <7 players | Free agents (pro/semi/amateur) | Dormant |
|---|---|---|---|---|
| 2028 | 243 -> 282 | 7 -> 6 | 5.0k -> 5.7k | 26 |
| 2030 | 262 -> 366 | 1 -> 5 | 8.2k -> 8.0k | 1,006 |
| 2032 | 120 -> 261 | 3 -> 0 | 12.6k -> 11.0k (3.2k/1.7k/6.0k) | 3,007 |
| 2034 | 159 -> 271 | 0 -> 0 | 15.5k -> 12.3k (2.7k/1.8k/7.8k) | 5,555 |

Active players 45.8k -> 43.9k, but active + dormant 49.5k: the fall is NOT proof of a fix, since part of it is dormant. The
free pool still grows (+1.5k, +1.5k, +0.9k, +0.4k a year): slowing, not yet at rest. Pros without a club 2.7k. Emergency creation for squad cover 5 a year.

### Second seed, performance, determinism (small world, 8 seasons)

- Seed 11: youth sides 276, 330, 363, 302, 221, 242, 258 (2028-2034); matches under 7 players 0-4 a year; free agents 12.1k (pro 2.7k, semi 1.8k, amateur 7.5k), dormant 5.6k. Same picture as seed 3.
- Seconds per season, same code before (`df184a3`) and after, runs not isolated from other load: 116-154 against 113-168 (seed 3). Save folder 450 MB -> 474 MB (+5%: the dormant keep their rows).
- Save/load: a world with 5,731 dormant people run 70 days straight and with a save and load in the middle has the same state hash (`experiments/v05_resume_check.py`).
- Open: whether the pool comes to rest (30-season run), real-world cost, calibration (all SYNTHETIC).

## Long runs on the levels-of-detail code (v0.5)
Fifteen samples a season (`experiments/v05_popwatch.py`, checkpoint per season). Same code for all runs; nothing capped, nobody deleted.

| Run | Seasons | Seconds a season | Active (end) | Free agents (pro / semi / amateur) | Dormant | All persons | Save |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small, seed 3 | 30 | 180 | 52,600 | 19,300 (3,750 / 3,100 / 12,500) | 20,100 | 108,000 | 1.0 GB |
| small, seed 11 | 10 | 132 | 45,000 | 13,200 (2,970 / 1,850 / 8,390) | 8,030 | 62,800 | - |
| small, seed 23 | 10 | 131 | 45,400 | 13,500 (3,150 / 1,920 / 8,470) | 8,240 | 63,800 | - |
| tiny, seed 5 | 100 | 59 | 16,200 | 5,500 (1,200 / 1,000 / 3,300) | 4,400 | 44,600 | 0.8 GB |

- Three seeds agree at ten seasons (active 45.0–45.4k, free 13.2–13.5k, dormant 8.0–8.2k).
- Tiny settles: from about season 70 active 16.2–16.3k, free 5.4–5.5k, dormant 4.4k are flat for thirty seasons. This is a result of the rules (intake, dormancy, return, ageing, retirement at the age rule), not of a cap.
- Small, 30 seasons: not at rest yet. Active growth slowed (49.6k in 2045, 52.6k in 2054); dormant levelled at about 20k from 2048; free amateurs still rise (+500 a year). All persons grow about 6k a year, the dormant pool being kept until the age rule retires it.
- Youth sides 280–400 over thirty seasons and rise with the world; squad cover calls fall from 52 (first season) to 1–9 a year; no season shows a collapse of youth competitions.
- Save size grows with the persons kept: 474 MB at 8 seasons, 1.0 GB at 30 (small). Keeping dormant people costs disk, not daily time (the daily systems skip them).
- Not shown: whether the dormant pool should be archived to a compact store after many years; recorded as technical debt.

## Full real world, 5 seasons (v0.5, pinned snapshot, seed 3, `experiments/v05_lab.py --mode real`)
9,043 clubs (6,899 senior), 232,683 persons at the start. No invariant problems in any season, no club died.

| Season | Seconds | Process memory | Active players | Free agents | Moves (international) | Clubs in crisis level 1 / 2 / 3 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 909 | 903 MB | 246,340 | 8,644 | 16,797 (2,400) | 8 / 0 / 10 |
| 2 | 915 | 981 MB | 250,276 | 29,860 | 19,507 (3,285) | 23 / 2 / 19 |
| 3 | 914 | 1,212 MB | 252,148 | 36,823 | 19,000 (3,888) | 41 / 5 / 18 |
| 4 | 984 | 1,474 MB | 253,566 | 40,927 | 19,199 (4,266) | 62 / 6 / 23 |
| 5 | 806 | 1,581 MB | 254,402 | 42,469 | 20,443 (4,882) | 45 / 10 / 27 |

- The free pool keeps rising and the rise is slowing (+21k, +7k, +4k, +1.5k): the real world starts with every squad filled from the data, so the first years load the labour market. Not at rest after five seasons.
- International moves rise each year (2.4k to 4.9k): clubs learn routes and countries.
- Memory grows 0.9 to 1.6 GB over five seasons (people, history). One snapshot is about 630 MB; the save folder holds three (1.9 GB) plus a content-addressed archive (330 MB) and the event log (160 MB).
- Clubs in the deep crisis levels rise (10 clubs at level 2–3 in season 1, 37 in season 5); these are small clubs of the real data, no big club failed.

## Hybrid world, 3 seasons (v0.5, real data plus synthetic fill, small scale, seed 3)
8,093 clubs, 0 invariant problems, no club died, in all three seasons.

| Season | Seconds | Process memory | Active players | Free agents | Moves (international) | Clubs in crisis level 1 / 2 / 3 | Save |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 829 | 1,021 MB | 279,390 | 10,337 | 18,575 (3,203) | 27 / 1 / 54 | 442 MB |
| 2 | 767 | 1,127 MB | 284,701 | 35,063 | 21,855 (4,236) | 48 / 11 / 67 | 1.0 GB |
| 3 | 820 | 1,409 MB | 287,533 | 43,085 | 21,480 (4,920) | 64 / 14 / 68 | 1.7 GB |

- Same shape as the full real world: the free pool rises while the real squads are settling, international moves rise each year.
- Crisis levels 2–3 grow (55 clubs to 82) (top-20 revenue share falls 18.4% to 16.5%; which clubs are in crisis was not broken down).
- Save size grows fast with three retained snapshots (1.7 GB after three seasons); see technical debt.

## Speed and memory against v0.4 (small synthetic world, seed 3, three seasons, one machine, one run at a time)
Same script (`experiments/v05_lab.py`) on the tagged v0.4 code (a detached copy of tag `v0.4`) and on v0.5.

| Season | v0.4 seconds | v0.5 seconds | v0.4 memory | v0.5 memory |
| --- | --- | --- | --- | --- |
| 1 | 100 | 112 | 244 MB | 243 MB |
| 2 | 111 | 106 | 340 MB | 321 MB |
| 3 | 117 | 129 | 399 MB | 349 MB |
| Total | 328 | 346 (+5%) | | |

- One run per version: season-to-season noise is about ±10%, so the honest reading is "about the same speed". v0.5 does more per day (dormancy, reservoir, ordered youth year, staff distance) and keeps people out of the daily loops, which pays back in memory.
- The worlds differ (v0.4: 30.6k persons, 43.8k active after three seasons; v0.5: 29.4k, 39.2k): v0.5 holds fewer active players because people can go dormant. Free agents 11.8k (v0.4) against 6.7k (v0.5).
- 0 invariant problems and no dead clubs in either version.

## A v0.4 save opened by v0.5 (`experiments/v04_save_check.py`)
A career made with the tagged v0.4 code (tiny synthetic world, seed 5) was opened with v0.5: schema migrated to 18, club, date, squad, balance, booked money and talks all unchanged, 0 invariant problems after load and after 120 more days, the hash is equal after save and load, and equal again after 20 more days from the reload. Not checked: a v0.4 save of a real or hybrid world.
