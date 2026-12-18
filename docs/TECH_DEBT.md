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

- Population over decades is not measured on the final code. Small world before the fixes: 17k free of 49k after five
  seasons. Real world, final code: 23,957 without a club of 238,397 after two seasons. No player is deleted.
- Migration: no work permits or quotas; adaptation only affects selection. See GLOBAL_MIGRATION_ENGINE.
- Financial crises are fewer, not solved; contracts beyond budget remain. A great club recovers from a debt crisis in a year.
- No 100-season run and no long run of the final code; continental champion diversity came out empty in the lab.
- Manual scenarios not covered: a completed signing, South American and mid/top European careers, real/hybrid in the UI.
- Club strategy changes are not logged as events; line-chart end labels can overlap.
- Full-world intl stress (three seasons): `IntlDrawConstraintRelaxed` 8 and `IntlPotAdjusted` 9, against 1 and 2 recorded at
  stage E3. Invariants hold; payloads not inspected, cause unknown.
- `scripts/test.py` run from a copy of the repository silently skips real-data tests unless `FU_LEGACY_DATA` is set.

- Manager vacancies are filled on the first of the month. In the full run on `910b04e`,
  `test_staff_do_not_retire_by_player_rules` saw 2 of 424 clubs without a manager on the day it looked; it passes on later code.
  A gap of days is plausible, but which departure opens it after the monthly fill was not traced.
- The inbox season test failed in the same full run and passes on later code; the cause was not isolated (likely sensitivity to
  the world's random path within the test file).

## Youth and labour (v0.5, after the levels of detail)
- The free pool is not yet at rest in 8 seasons (small world, seeds 3 and 11: +1.5k, +1.5k, +0.9k, +0.4k a year; amateurs 7.5k, dormant 5.6k at the end). A 30-season run must show whether it settles; nothing caps it.
- All dormancy, return, reservoir and participation numbers are SYNTHETIC (levels.py, reservoir.py); none is calibrated to real participation.
- Registered amateurs are a view, not a cheaper update: they still get the monthly development step. Measured cost (market 54%, competitions 32%, development 6%) says the saving would be under 1%.
- Dormant people are not shown on the person page beyond the status label; a "returned to football" news item does not exist yet.
- Real world (9,043 clubs, 233k persons) measured: 806–984 s a season, 0.9 to 1.6 GB of memory over 5 seasons, one snapshot 630 MB; hybrid 3 seasons 767–829 s. The free pool is still rising after 5 seasons (42.5k, +1.5k last year).
- The dormant pool is kept whole until the age rule retires it: save size 1.0 GB after 30 small seasons (all persons 108k). A compact archive of long-dormant people is not built.
- Small world at 30 seasons is still slowly growing (all persons +6k a year); only tiny (100 seasons) reaches rest.
- Migration: about 56% of permanent moves are international and the routes are diffuse (top-50 route overlap year to year about 4%, 43% of moves on last year's routes). Not compared with real transfer data; SYNTHETIC.
- Coach search distance cost (`staff.ABROAD`, `OTHER_CONFEDERATION`) is SYNTHETIC and not calibrated against real coach careers (D-101).
- Paired experiments (docs/DYNAMIC_FOOTBALL_ECONOMY.md) use two seeds and 6 seasons: directions, not effect sizes; league-strength noise is about ±4.
- AI clubs buy young players through the owner strategy (Buy and resell talent 0.53–0.56 players aged 19 or less per club a season, Academy development 0.26–0.30), not through a dedicated academy-purchase session.

## Draw audit on the real snapshot (v0.5)
Full real world (9,026 clubs), 3 seasons, every IntlDrawConstraintRelaxed / IntlPotAdjusted event with its payload (`experiments/v05_draw_audit.py`):
- IntlDrawConstraintRelaxed 3, 4, 2; IntlPotAdjusted 5, 3, 2 a season. In the real world they do not rise; the earlier 1→8 and 2→9 came from the small/hybrid worlds.
- Every case is a field where one association holds more clubs than the rule can spread: AFC ACLE league phase (KSA 4–5 of 16, JPN 5 of 16), UCL league phase (ENG 6–7 of 36), AFC ACL2 playoff (3 entrants). The reason texts are arithmetic ("no draw with at most 2 opponents per association exists for these pots").
- Verdict: natural consequence of coefficient-driven berth allocation concentrating slots in a strong association, not a defect. The rule is unchanged; the relaxation is logged as designed (step order: pot adjustment, then the opponent cap, then the same-association tie).
- Open: whether the allocation should cap berths per association in a 16-club field is a design question, not a draw bug.
