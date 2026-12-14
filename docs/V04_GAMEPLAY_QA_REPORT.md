# v0.4 gameplay QA report

2026-12-14. Numbers come from `experiments/v04_compare.py`, `experiments/v04_scenarios.py`, `experiments/v04_save_check.py`
and browser checks. Aggregates only.

## How the scenarios were played

Six scenarios on one hybrid world built from the pinned snapshot (10 548 clubs, 265 813 persons), through the HTTP API the
interface calls (`experiments/v04_scenarios.py`), with the same simple policy: scouts look for players of 18-23, the best
affordable one gets an offer, open talks are answered. The interface itself was checked by hand on a synthetic world (next
section). **The six scenarios were not clicked through by hand.** No budget or squad was edited. Invariant checks after
each scenario: 0 problems.

| | club | what happened |
|---|---|---|
| A | JK Trans Narva | 143 players studied, network 11 -> 20 countries; nobody affordable was signed; 4 older players listed, 3 sold for EUR 0.87m; youth policy saved |
| B | Ajax Amsterdam | 100 studied; one signing for EUR 14.7m, 4 sales for EUR 25.3m |
| C | Real Madrid | 99 studied, two reports compared; offer of EUR 235m, counter accepted, terms sent; not completed within the run |
| D | CR Flamengo | 89 studied; offer accepted for registration when the window opens (2027-03-01) |
| E | semi-professional (Al Orobah) | 88 studied; nobody affordable, squad still short in every line |
| F | unemployed director | took a job, left it, the spell stayed in the career record, applied to 5 clubs; no second post within 30 days |

## Why nothing was bought (scenarios A and E)

`experiments/v04_affordability.py`, all players of 18-25 under contract elsewhere whom the club rates at least as high as
its fifteenth man. Each obstacle counted on its own; the shares overlap.

| | Narva Trans | semi-professional |
|---|---:|---:|
| transfer budget / free wage room, EUR | 355 942 / 110 195 | 2 279 890 / 930 948 |
| players good enough | 48 618 | 81 608 |
| transfer fee above budget | 61% | 9% |
| wage demand above the room | 33% | 15% |
| would not come | 46% | 51% |
| registration rule | 4% | 0% |
| pass all four (estimate from 1 500 sampled) | about 11 000 | about 39 000 |
| watched by the scouts and affordable | **0** | **0** |

So the market was not closed to them: **the search was**. Scout tasks and the automatic department ignore the budget unless
"max value" and "max wage" are set, and the scripted director did not set them. The same scenarios with those two filters
(already in the task form) found 37 and 40 affordable candidates out of the 40 listed, against 0 before, and bids went
out. Neither signing was completed within the run: Narva's talks had not concluded, and the small club's scripted wage offer
(1.3 times the typical wage) did not fit its wage budget. Automatic tasks should take the budget as a limit (technical
debt, not changed in v0.4).

## The public rating against its own stated error

The old test demanded a largest miss of 4 points, which was how v0.3 built the rating (bounded noise on the truth). The
estimate now states its error, and the test holds it to that: mean miss near 0.798 sd, the 80% range holding 70-90%, no
6 sd miss. Measured on 6 seeds each of the tiny and small synthetic worlds, 2 worlds after 200 days and the full hybrid
world (rating points 1-20, active players):

| | mean miss | 99th percentile | largest | inside the 80% range | spread of error / stated |
|---|---:|---:|---:|---:|---:|
| synthetic, 6+6 seeds | 1.33-1.42 | 4-5 | 6-8 | 75-78% | 1.05-1.13 |
| synthetic after 200 days | 1.31 | 4 | 7-8 | 78-79% | 1.02-1.03 |
| full hybrid, 257 082 players | 1.16 | 4 | 8 | 84% | 0.92 |

By age, visibility and position the spread stays within 0.89-1.10 and the 80% range holds 70-85%; the four goal positions
differ by less than 2 points of coverage. Some groups are offset: teenagers of a new synthetic world and well-known players
are rated about 9-11 ability points (one rating point) low (technical debt). Leaks: the API responses carry no ability or
potential (existing test), and a new test shuffles every potential and requires the public ratings and a club's estimates of
players it has not studied to stay identical.

## Found by these runs and fixed

1. A scout task with an age, position or rating filter from the form failed with a server error. Fixed, test added.
2. After a player refused a club, clubs came back with the same bid every few days. A club that was told no now waits half a
   year (the user's players only). Many different clubs can still bid for one listed player.
3. Prices: values built on the public estimate were 42% lower in total than v0.3 (which priced by hidden true ability), and
   crises doubled. Calibrated (D-090).
4. Speed: two seasons took 1.85 times as long as v0.3. Caching (D-091) brought it to the figures below.
5. Migrated careers had no owner objectives until the next season. They get them on load.
6. Found by the full suite: the owner set a continental target in a world without continental competitions, and judged a
   champion who then finished second, where expected, as a total failure and did not renew the director's contract.
7. The interface check also fixed: range bars, the value scatter (NaN positions), English attribute names inside Russian
   reports, raw event names in personal news, an unreadable button and chips on the dark banner in the light theme, and two
   different "public values" for one player (profile against negotiation).

## Interface check (built-in browser, synthetic world)

Scouting centre (assignments, studied players, scouts, network), squad outlook, academy, owner objectives, career (tasks,
news), player report, offer form and negotiation with promises. Russian and English, dark and light, 1920x1080, 1440x900,
1024x768: not every page in every combination. Wide tables scroll sideways at 1024. No browser errors after the scatter fix.

## Before and after: the world's market

Synthetic small world (1 200 clubs), seed 3, two seasons, v0.3 (`e5dd869`) against v0.4.

| | season 1: v0.3 / v0.4 | season 2: v0.3 / v0.4 |
|---|---|---|
| moves | 3 697 / 4 264 | 5 078 / 5 291 |
| international moves | 1 783 / 2 314 | 2 747 / 2 831 |
| across confederations | 1 426 / 1 804 | 2 117 / 2 158 |
| pairs of countries | 1 687 / 2 014 | 2 610 / 2 353 |
| paid moves | 2 247 / 2 011 | 2 063 / 1 846 |
| transfer fees, EUR bn | 4.67 / 4.23 | 5.24 / 4.66 |
| free agents signed | 1 116 / 1 708 | 2 682 / 2 765 |
| median age at a move | 25.7 / 26.1 | 25.9 / 26.1 |
| median league minutes for the new club | 705 / 675 | 710 / 515 |
| free agents at season end | 2 574 / 2 054 | 7 613 / 7 478 |
| clubs in financial crisis | 8 / 5 | 37 / 61 |
| retirements | 987 / 1 040 | 1 386 / 1 291 |

**Open balance questions** (also in `TECH_DEBT.md`). In the second season v0.4 has more clubs in crisis (61 against 37, of 1 200) with 11% lower fees, and movers
play less. Both are reported, not tuned away.

**Free-agent growth in season two** (both versions): squads start well above the target (about 29 players against 20,
youngsters included), contracts run out and clubs trim; the yearly intake (4.3-4.6 thousand) is three times the number of
retirements. Only about 60 places below target exist in the whole world, so it is not a failure to hire. Nobody is deleted
or forced to retire.

## Saves, determinism

`experiments/v04_save_check.py`: a career saved by v0.3 with open talks loads in v0.4 (schema 15 -> 16): same club, date,
squad, money and talks; 0 invariant problems; save/load in v0.4 gives the same state hash, and 20 more days from the reload
equal the continuous run.

## Performance against v0.3

| | v0.3 | v0.4 |
|---|---:|---:|
| synthetic small, first 90 days | 82 s | 90 s (+9%, measured before the last speed-up) |
| synthetic small, 100 days of season two | 67.8 s | 87.7 s (+29%) |
| full hybrid world, first 30 days | 46.6 s | 56.8 s (+22%) |
| memory, full world | 459 MB | 485 MB |
| save, full world | 173.7 MB | 175.6 MB |

| real-world API test, 300 days | 339 s | 461 s (+36%) |

The guide of at most 10% is **not met** after the first months. The extra time is new work: clubs weigh their own knowledge
of each candidate and also plan outside transfer windows. No country or club was removed to gain speed.

## Test runs

| run | code | result |
|---|---|---|
| full (without stress), `-n 6`, 1 h 57 min | `e2eabb3` | 598 passed, 2 failed, 1 skipped |
| the two failures | | the owner fault above (fixed); the real-world API test exceeded its 600 s guard under parallel load and passes alone in 461 s |
| owner and director tests | `8b2fa8f` | 29 passed |
| smoke / fast | `8b2fa8f` | 15 passed / 228 passed, 1 skipped |
| snapshot check of the structural tests | `3539a75` | 3 passed with `FU_STRESS_WORLD=full` |
| stress on the full pinned snapshot (`FU_STRESS_WORLD=full`, `-n 4`), 1 h 23 min | `8b2fa8f` | 4 passed (smoke and fast passed in the same chain) |

The skipped fast test is `test_pinned_full_snapshot_is_complete_when_it_is_asked_for`: it runs only with
`FU_STRESS_WORLD=full`. It had never run and looked for the files in the wrong folder; fixed. The full suite was then
repeated on the final code (table below).

**Release run.** Full suite without stress, `-n 4`, on `9dafc48`: **604 passed, 1 skipped**, 1 h 52 min. The real-world
API test took 575 s inside it, close to its 600 s guard. Stress ran on `8b2fa8f`; between the two commits only the
structural snapshot test (run separately, above) and documents changed. Later commits are documents only.

## Not done

Percentile and radar comparison charts (range bars and one value scatter only); a Reep identifier pilot; video or training
observation modes; a hand-played pass through scenarios A-F in the interface.
