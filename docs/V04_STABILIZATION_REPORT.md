# v0.4 stabilization (done 2026-12-14, before the v0.5 work)

Commits `3e9d484` (A1-A3) and `042b11d` (A3-A4); A5 came with `cbabf2b` and after.

## A1 Money-aware scouting
`affordability.py`: transfer budget (0 in a serious crisis), wage room, full cost (fee or value x1.25, signing, three years of
wages), registration and whether the player would come. Statuses: affordable, instalments, beyond our means, unlikely to come,
cannot be registered. Automatic scouting looks mostly within reach (mode "prefer"; "only", "any"); a manual search is never
limited by money. Limit: fee, wage and interest are estimates made from public information, not the other club's answer.

## A2 Scouting centre
All studied players (no 40 limit): search, filters, affordability, stale flag, sorting, pages, comparison of up to four.
Old reports are kept; the director's own club never forgets.

## A3 Leak through wage demands; rating bias
Demands were built on true ability and could be probed by making offers. They now use the public reading plus a stable streak of
self-belief. Teenagers were under-rated by about 11 points on a new world, and in an older world well-known adults by 6-14: the
squad level used as a prior included academy children. The prior now comes from adults and from offsets by age and minutes read
from public signals. Measure: `experiments/v05_rating_bias.py` (day 0 within 2, day 400 within 1.1 by age).

## A4 Training and homegrown status
Registration periods with dates (schema 17). Homegrown needs 1095 days between 15 and 21; the basis is shown as recorded,
estimated (history from older saves) or unknown.

## A5 Performance
Measured with cProfile on the tiny synthetic world, seed 5. Public self-belief is drawn once per person, the news no longer
rescans all unsaved events every day, and only the last four years of moves keep a scouting route open. Sixth season: 74 s ->
61 s; first season unchanged. Market planning (about half of a season) and the match engine (a quarter) are still the main costs
and were not restructured.
