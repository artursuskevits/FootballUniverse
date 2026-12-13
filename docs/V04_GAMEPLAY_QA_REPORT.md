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

## Found by these runs and fixed

1. A scout task with an age, position or rating filter from the form failed with a server error. Fixed, test added.
2. After a player refused a club, clubs came back with the same bid every few days. A club that was told no now waits half a
   year (the user's players only). Many different clubs can still bid for one listed player.
3. Prices: values built on the public estimate were 42% lower in total than v0.3 (which priced by hidden true ability), and
   crises doubled. Calibrated (D-090).
4. Speed: two seasons took 1.85 times as long as v0.3. Caching (D-091) brought it to the figures below.
5. Migrated careers had no owner objectives until the next season. They get them on load.
6. The interface check also fixed: range bars, the value scatter (NaN positions), English attribute names inside Russian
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

Open points: in the second season v0.4 has more clubs in crisis (61 against 37, of 1 200) with 11% lower fees, and movers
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

The guide of at most 10% is **not met** after the first months. The extra time is new work: clubs weigh their own knowledge
of each candidate and also plan outside transfer windows. No country or club was removed to gain speed.

## Not done

Percentile and radar comparison charts (range bars and one value scatter only); a Reep identifier pilot; video or training
observation modes; a hand-played pass through scenarios A-F in the interface.
