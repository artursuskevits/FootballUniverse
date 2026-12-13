# Negotiation and personality (v0.4)

Code: `negotiation.py`, `market.py`, `dealing.py`. Personalities are a simulation model, not statements about real people.

## Player's choice
Money is only one term. Added: competition for his place when a starting role is offered, loyalty to his club, closeness to
home, and the earlier ones (step up or down, ambition, adaptation, playing time). Several clubs may talk to him at once; he
takes the best overall offer.

## Promises
Starting role, playing time, development plan, continental football, future move. A promise helps only when the club can
plausibly keep it (at most three count). It is stored and judged after a year against minutes, continental participation or
whether a good offer was refused. A broken one is reported, lowers the director's standing and counts against the club in the
next talk with that player. The director still does not pick the team.

## Confirmed defects fixed
| | before | now |
|---|---|---|
| swap | the second player moved without being asked | he must want the move, otherwise the deal fails |
| obligation to buy | accepted without budget check | must fit the budget when agreed; paid in 3 parts if money later runs short |
| buy option | registration not checked | registration and budget checked |
| AI planning | nothing while the window was shut | free players and expiring contracts are approached |
| non-professionals | free at any age | training compensation under 23 (SYNTHETIC: 25% of value) |
| conflicting commitments | a player with a future contract could be sold again | refused |

## Deal cost
`deal_cost` separates guaranteed money (fee, wages over the contract, signing bonus, obligation) from conditional (add-ons,
appearance bonuses, option), with the instalment schedule.

## Not modelled
Agent fees, profit-share clauses (sell-on of the whole fee only), loyalty payments.
