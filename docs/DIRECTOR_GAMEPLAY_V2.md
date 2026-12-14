# Director gameplay 2.0 (v0.4)

## Owner (`owner_goals.py`)
Objectives follow from the club's expected place in its division, money, the owner's strategy and ambition: league place,
promotion or avoiding relegation, continental football, wage bill, youth minutes, homegrown players, squad value, transfer
balance. Youth and homegrown projects run over several seasons. Different clubs get different objectives.

Discussions: lower expectations, youth project, long-term plan, money from sales back into transfers, coach change. The
owner agrees, compromises or refuses (strategy, patience, trust); agreeing changes the objectives, refusing costs trust.
Dismissing the coach without asking costs trust as well.

Season review, at the end of the club's own season: place against last season and expectation, best players, youth minutes,
transfer balance, signings judged good / poor / too early, objectives, seven areas (results, finances, transfers,
development, long-term, staff, promises), the owner's verdict, advice and next tasks. A finish far below expectation is
marked as mostly the head coach's share. API: `GET /api/director/goals`, `POST /api/director/goals/discuss`.

## Coach and staff
The coach stays autonomous; the director advises and sees the reaction. Candidates show countries known, scout speciality
or coach formation and aim, and whether they would join at all.

## Limits
Cup runs are not part of the review; staff do not yet weigh competing job offers when the director hires them.

Judging (2026-12-14): a continental target is set only where the club's confederation has such a competition; a league target that is missed by a club finishing where it was expected to counts half, not nothing.
