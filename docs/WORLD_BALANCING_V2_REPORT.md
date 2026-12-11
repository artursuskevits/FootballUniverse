# World balancing with the v0.3 economy

Measured with `experiments/economy_snapshot.py`; raw results in `experiments/results/`.

## Ten seasons, three synthetic worlds (tiny: 612 clubs, seeds 5, 11, 23)

| | season 1 | season 5 | season 10 |
|---|---|---|---|
| World club revenue, €bn | 14.1-15.0 | 15.0-16.0 | 16.7-17.7 |
| Wages / revenue | 0.43-0.45 | 0.49-0.50 | 0.48 |
| Transfer fees / revenue | 0.17-0.20 | 0.14-0.15 | 0.13-0.15 |
| Total debt, €bn | 0.01-0.02 | 0.22-0.32 | 0.21-0.80 |
| Clubs in serious difficulty (of 422 with accounts) | 0 | 9-13 | 14 |
| Clubs that disappeared | 0 | 0 | 0 |
| Players | about 8,030 | about 9,180 | about 9,280 |
| Free agents | 10-14 | about 690 | 737-762 |
| Mean ability (hidden scale) | 87.5-88.7 | 85.0-85.9 | 83.9-85.0 |
| Mean ability of the best 500 | 138-141 | 139-142 | 139-142 |
| Managers sacked a season | 106-128 | 150-165 | 145-167 |
| Share of revenue held by the 20 richest | 0.48-0.50 | 0.49-0.51 | 0.48-0.51 |
| Money put in by owners, €bn a season | 0.06-0.18 | 0.21-0.40 | 0.23-0.38 |
| Integrity violations | 0 | 0 | 0 |

Reading:

* No runaway inflation: revenue grows by about 2% a year, in step with the country economies.
* Debt stays under 5% of a season's revenue. The number of clubs in difficulty levels off around 3%.
* Concentration of money does not grow.
* Player numbers and free agents rise for about five seasons and then level off. No player is deleted to achieve this.
* Mean ability slips by about 4 points as the population grows with young players; the best 500 do not decline. The
  slowdown is visible but the curve has not fully flattened after ten seasons.
* About a third of clubs change manager in a season, which is in the range of real professional football.

## Thirty seasons (tiny world, seed 41)

| | season 1 | 10 | 20 | 30 |
|---|---|---|---|---|
| Revenue, €bn | 13.1 | 15.8 | 18.6 | 21.7 |
| Wages / revenue | 0.42 | 0.47 | 0.48 | 0.47 |
| Debt, €bn | 0.01 | 0.17 | 0.15 | 0.25 |
| Clubs in serious difficulty | 0 | 20 | 20 | 10 |
| Clubs that disappeared (total) | 0 | 0 | 3 | 4 |
| Players | 7,977 | 9,186 | 9,351 | 9,489 |
| Free agents | 12 | 726 | 838 | 851 |
| Mean ability | 87.2 | 83.1 | 82.9 | 84.1 |
| Best 500 ability | 139.4 | 140.0 | 139.9 | 140.6 |
| Integrity violations | 0 | 0 | 0 | 0 |

Revenue grows 1.8% a year over thirty years; the largest fee of a season stays between €55m and €220m with no trend
upwards. The slide of mean ability seen over ten seasons stops around season 12. A season takes 19-55 s, growing slowly
with the amount of history. No run longer than thirty seasons was made.

## Known limitation: league reputation hardly moves in tiny worlds

A club's reputation moves by trading places with others in its own division, so the average of a division is conserved.
In a tiny world with two or three clubs per league, a country's league reputation therefore never changes. Changes in
league strength need larger divisions, and even there they are slow. Continental results do not yet feed into it.

## Full real world

Two seasons from 1 July 2026, seed 1, about 248,000 players. "v0.2" is the same measurement before the changes
(`economy_baseline_v02.json` against `economy_v03_final.json`). Money in euros.

### Named clubs

| Club | Revenue v0.2 | Revenue v0.3, start | after season 2 | Transfer budget v0.2 | v0.3, start | after season 2 |
|---|---|---|---|---|---|---|
| Real Madrid * | 196m | 1,171m | 1,203m | 17m | 283m | 353m |
| Barcelona * | 188m | 972m | 1,029m | 7.6m | 253m | 265m |
| Manchester City * | 405m | 828m | 863m | 15m | 227m | 52m |
| Manchester United * | 350m | 789m | 803m | 11m | 221m | 0 |
| Bayern Munich * | 531m | 860m | 852m | 39m | 249m | 241m |
| Paris Saint-Germain * | 365m | 827m | 849m | 12m | 169m | 241m |
| Newcastle United * | 351m | 398m | 420m | 34m | 100m | 99m |
| Benfica * | 47m | 287m | 284m | 2.4m | 66m | 62m |
| Flamengo * | 141m | 247m | 255m | 9.7m | 90m | 58m |
| Urawa Red Diamonds * | 126m | 61m | 62m | 15m | 13m | 4.2m |
| Vissel Kobe * | 104m | 49m | 52m | 9.1m | 15m | 1.1m |
| Ajax | 143m | 105m | 136m | 12m | 21m | 10m |
| Dinamo Zagreb | 15m | 20m | 33m | 0.2m | 6.1m | 21m |
| Palmeiras | 134m | 68m | 70m | 14m | 31m | 8.6m |
| Ulsan HD | 26m | 13m | 12m | 0.5m | 2.9m | 0 |
| Jeonbuk | 28m | 14m | 16m | 0.6m | 2.8m | 0.6m |
| Flora | 4.3m | 2.1m | 2.3m | 0.2m | 0.6m | 0.3m |
| Levadia | 3.9m | 2.4m | 3.1m | 0.2m | 0.2m | 0.4m |
| Narva Trans | 2.8m | 1.3m | 1.6m | 0.1m | 0.3m | 0.2m |
| AFC Wimbledon (England, tier 4) | | 8.6m | 8.9m | | 3.2m | 2.1m |
| Tartu Welco (Estonia, tier 2) | | 0.5m | 0.5m | | 0.2m | 0.2m |
| Narva Trans U21 (Estonia, tier 3, amateur level) | | 0.16m | | | 0.03m | |
| Al Hilal | not found | 32m | | | 1.7m | |

\* calibrated to a published figure: the match is by construction.

Plausibility problems that remain: Al Hilal is far too poor (no published figure on file, and money from a state-backed
owner is not represented in its starting position); Palmeiras and Ajax come out low; Korean clubs are small.

### Transfer market

| | v0.2 s1 | v0.3 s1 | v0.2 s2 | v0.3 s2 |
|---|---|---|---|---|
| All moves | 17,983 | 18,555 | 22,169 | 19,828 |
| Moves with a fee | 13,159 | 10,909 | 15,587 | 10,552 |
| Total fees | 2.8bn | 9.1bn | 6.6bn | 10.9bn |
| International fees | 0.58bn | 1.35bn | 1.29bn | 1.60bn |
| Fees over 100m | 0 | 4 | 0 | 5 |
| Fees over 50m | 0 | 14 | 8 | 18 |
| Fees over 20m | 2 | 49 | 38 | 63 |
| Largest fee | 32m | 212m | 86m | 262m |
| Free transfers | 2,209 | 1,175 | 3,047 | 2,572 |
| Loans | 1,921 | 1,151 | 1,181 | 1,090 |
| Fees / revenue | 0.03 | 0.14 | 0.07 | 0.17 |

Against FIFA's Global Transfer Report 2025 (about US$13.1bn of international fees): the scale of the top of the market is
now believable, but **international fees are still several times too small** (1.4-1.6bn): clubs buy mostly at home.
Too many moves carry a fee (about 10,000 a season, most of them small).

### Money, people, stability

| | v0.2 s1 | v0.3 s1 | v0.2 s2 | v0.3 s2 |
|---|---|---|---|---|
| World club revenue | 91bn | 65bn | 91bn | 65bn |
| Wages / revenue | 0.45 | 0.44 | 0.48 | 0.47 |
| Total debt | 0.01bn | 0.02bn | 0.11bn | 0.13bn |
| Clubs in serious difficulty | 3 | 12 | 10 | 34 |
| Share of revenue held by the 20 richest | 0.10 | 0.20 | 0.10 | 0.20 |
| Players | 248,859 | 248,202 | 253,527 | 252,898 |
| Free agents | 10,283 | 10,993 | 31,479 | 32,557 |
| Managers sacked | | 1,233 | | 1,903 |
| Clubs that disappeared | | 0 | | 0 |
| Integrity violations | | 0 | | 0 |

Median yearly wage by division level, v0.2 to v0.3: top 45k to 35k, second 28k to 20k, third 31k to 22k, fourth 32k to
20k, fifth and below 27k to 18k. Lower divisions are still paid too much for what are in reality part-time players.

**Free agents triple in the second season, exactly as before v0.3.** It is not caused by the new economy; in the
synthetic worlds the number levels off around season five. The full world has not been run long enough to show that.

## Sackings

v0.2 recorded 319 sackings in nine months across the full world. Managers are now judged on current results against what
the squad and money promise, with the cost of dismissal weighed against it. No quota and no random sackings. A club's
first season has no expectation to compare with until the division has finished one.

## Director scenarios (full real world, 1 July 2026)

Run through the game's own API, then checked in the browser (Real Madrid, Flora). No integrity violations in any.

| Club | Budgets: wages / transfers | Buy | Sell | Contract | Registration |
|---|---|---|---|---|---|
| Flora | €1.1m / €0.57m | signed a player for €230k | listed, several offers arrived | renewed | Estonian limits, PARTIAL |
| Dinamo Zagreb | €13m / €6.1m | signed for €2.6m | listed, offers arrived | renewed | Croatia UNKNOWN, said so |
| Real Madrid | €610m / €280m | signed for €111m; three targets refused by the non-EU limit | listed, offers arrived | renewed | Spain, PARTIAL |
| Flamengo | €120m / €90m | club agreed €50m; the player's wage did not fit the wage budget, so the deal lapsed | listed, no offer in the period | renewed | Brazil UNKNOWN |
| Al Hilal | €17m / €17m | agreed while the window was shut, joined after it opened on 22 July | listed, small offers arrived | renewed | foreign limit refused most targets |

The Al Hilal run exposed that offers were refused outright while a window was shut; this was fixed during v0.3.

