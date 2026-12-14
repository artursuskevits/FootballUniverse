# v0.4 — Director Gameplay Depth

2026-12-14. You are still the sporting director, not the head coach. Free, local and offline as before.

## New

- **Scouting** (`SCOUTING_ENGINE_V2.md`): one knowledge model for you and every AI club. Estimates are ranges that narrow
  with viewings; scouts differ; knowledge ages; nobody sees true ability.
- **Scouting networks** (`GLOBAL_SCOUTING_NETWORKS.md`): where a club has eyes follows from its squad, staff, past signings
  and watched players.
- **Squad planning** (`SQUAD_PLANNING_V2.md`): four seasons ahead, transfer policies, a registration view, training history.
- **Negotiations** (`NEGOTIATION_ENGINE_V2.md`): player personality, promises that are checked, the full cost of a deal.
- **Owner, academy, career** (`DIRECTOR_GAMEPLAY_V2.md`): objectives and discussions, a season review, development plans,
  personal news, tasks, a career record.
- New screens: scouting centre, squad outlook, academy, owner, your career. Russian and English.

## Changed behaviour

- AI clubs buy on what they know, so they misjudge players as you can; more of the market is international.
- Market prices come from the public estimate (they used the hidden true ability before).
- A club that was told no for your player does not ask again for half a year.
- A player offered in exchange has to agree.

## Saves

Schema 16. v0.3 saves load: scouting reports become observations, and a career gets owner objectives. A save written by
v0.4 cannot be opened by v0.3.

## Known limits

- Slower than v0.3: about 22% on the full world, 29% in the second season of the small synthetic world, 36% in the
  real-world API test.
- Scout tasks ignore what the club can pay unless "max value" and "max wage" are set.
- Second season: more AI clubs in financial crisis than v0.3 (61 against 37 of 1 200) and movers play fewer minutes.
- Free agents still pile up in the second season, as in v0.3 (squads start above target, intake exceeds retirements).
- A listed player who refuses to leave still draws bids from many different clubs.
- No percentile or radar charts, no video observation, no heat or shot maps (the engine has no coordinates).
- The gameplay scenarios were run through the interface's API, not clicked through.

Details: `TECH_DEBT.md`, `V04_GAMEPLAY_QA_REPORT.md`, `TEST_INFRASTRUCTURE_V2_REPORT.md`.
