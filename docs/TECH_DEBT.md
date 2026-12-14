# Technical debt and open questions

Opened 2026-12-14 with v0.4. Nothing here was fixed for v0.4 unless it says so.

## Open balance questions (measured, not tuned)

Synthetic small world, seed 3, season two, v0.3 against v0.4 (`V04_GAMEPLAY_QA_REPORT.md`):

| | v0.3 | v0.4 |
|---|---:|---:|
| clubs in financial crisis (of 1 200) | 37 | 61 |
| median league minutes of a signed player | 710 | 515 |

One seed and one scale: the causes are not established. Also open: free agents pile up in season two in both versions.

## Scouting and candidate search

- Scout automation and scout tasks ignore what the club can pay unless the director sets "max value" and "max wage". For a
  small club the department therefore watches players it cannot sign (`V04_GAMEPLAY_QA_REPORT.md`, "Why nothing was
  bought"). Candidate fix: automatic tasks take the club's budget and wage room as limits.
- The scouting centre lists only the 40 most recently seen players, without paging, sorting or a price filter.
- The offer flow does not show before the offer that the typical wage will not fit under the wage budget.

## Knowledge model

- The public estimate has small systematic offsets in some groups (teenagers of a new synthetic world about 11 ability
  points low; well-known players about 9-10 low on the full world and after 200 days). The stated ranges stay close to
  nominal overall.

## Missing features

- Radar and percentile comparison charts for scouting (range bars and one value scatter only).
- Reep identifier pilot.
- Video, data-analysis or training observation modes; per-position attribute knowledge.
- Heat, shot and pass maps: the match engine has no coordinates.
- Hand-clicked pass through gameplay scenarios A-F (they ran through the interface's API).

## Performance and tests

- Slower than v0.3 (full world +22%, second synthetic season +29%) against a guide of 10%.
- The integration set is long; international module fixtures dominate it.
- `test_hybrid_and_real_modes_if_real_data_present` takes 461 s alone (339 s on v0.3) against a 600 s guard, so it times
  out in a full run with six workers. With four it passed in 575 s, a thin margin. Give it a larger guard or run it alone;
  its comment ("~1 min") is out of date.
- Possible speed-ups, not yet tried or measured: keep a club's candidate estimates between planning passes and update
  only what was newly observed; read the knowledge table for all candidates of a search at once; plan outside transfer
  windows less often.
- Slower real-world season (+36%) than v0.3.

## v0.5 (measured or known, not done)

- Free players pile up: 17k of 49k after five seasons on the small world (v0.4 and v0.5 alike). No player is deleted; the
  population has no balance model for amateurs.
- Global migration (F1-F5), ownership assessment and new clubs (H3-H5), the split of club crises by cash flow (G6), the
  transfer-quality question (median minutes of bought players) and the controlled experiments A-E are not done.
- No long run on the real or hybrid world with v0.5; no manual scenarios for mid/top European, South American and Asian clubs.
- The synthetic generator starts some clubs of tiny countries at reputation 99 (also v0.4).
- Club strategy changes are not logged as events; line-chart end labels can overlap.

- Manager vacancies are filled on the first of the month. In the full run on `910b04e`,
  `test_staff_do_not_retire_by_player_rules` saw 2 of 424 clubs without a manager on the day it looked; it passes on later code.
  A gap of days is plausible, but which departure opens it after the monthly fill was not traced.
- The inbox season test failed in the same full run and passes on later code; the cause was not isolated (likely sensitivity to
  the world's random path within the test file).
