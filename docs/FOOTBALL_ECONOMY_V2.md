# Football economy, second model (v0.3)

Code: `economy2.py` (new), `finance.py` (money movement and the ledger, shared), `distress.py`, `owners.py`, `market.py`.
**Only new worlds use it.** A world saved before v0.3 has no `economy_model` marker and goes on with the first model, so
loading an old save does not change anybody's income. To get the new economy, start a new world.

## Why

In the first model every club's income was a slice of its own country's market (population × income). A club could never
earn more than its share of that cake: Real Madrid made €196M a year while its published revenue is about €1.16bn.

## Income

| Source | Rule |
|---|---|
| Broadcasting | The division's pool (data file, renegotiated every three years from the league's share of the world audience) split equal / by place / by popularity. Divisions without a pool get a share of the home market |
| Sponsorship | Four contracts per club (shirt, kit, stadium, partners), one to five years, signed at what the club was worth then; a bonus after a top-quarter finish |
| Commercial and merchandising | Home market (smaller share where a large television deal exists) plus the following abroad |
| Tickets, season tickets, hospitality | Attendance × price at the club's own ground; price from income per head and squad appeal; hospitality grows with the squad's level |
| Prizes | Domestic league and cup; continental money per competition and match (`data/economy_v2.json`) |
| Transfers | Fees received |

**Following abroad** (`clubs.following`) is concentrated: it halves around the ninth most watched squad in the world and
is a twentieth around the thirtieth. Each July it moves part of the way towards what the squad, the finishing place and
continental matches now justify: faster upwards (14% a year of the gap) than downwards (7%). There is no cap on who can
grow: a small club that builds a great squad gains an audience over several seasons.

Owner money, loans and repayments are financing, not income.

## Costs

Player wages (from contracts), staff wages, administration, stadium upkeep, training ground, academy, scouting, match day
costs, travel, signing bonuses and compensation, performance bonuses, debt interest, transfer fees, building projects.
Taxes and amortisation are not modelled. The club page shows operating profit separately from transfers, building and
financing; the last column is the change in cash.

## Budgets

Set in each club's own financial year: January for calendar-year leagues, July otherwise.

* Wage budget: expected revenue × the owner's wage share, cut in a crisis and by the weight of debt.
* Transfer budget: what is left after wages, running costs and debt service, plus part of spare cash, recent sales and a
  little credit, scaled by the owner's appetite. Zero in serious difficulty. A rich club with a heavy wage bill gets little.

## Transfers

* Player values use the same curve the imported levels were read from (the first model valued players two to three times
  lower).
* A club considers players clearly better than its own if it can pay.
* Playing status follows from the wage against the country's income (professional / semi-professional / amateur,
  synthetic thresholds); nobody is paid a fee for a player who is not a professional.
* Registration windows use published 2026 dates for six associations and a synthetic calendar elsewhere. Talks,
  pre-contracts and free agents are not bound by them: a deal opened while the buyer's window is shut waits for it and
  registers the player then, while talks opened inside a window end if they miss the deadline. The user and the AI follow
  the same functions (the AI itself only starts bids while its window is open).

## What changes over time

Country economies drift; owners come and go; audiences move with results; broadcasting deals are resold; sponsor deals
are renewed at the new value; insolvency, restructuring, investors and liquidation work as before. Nothing is scripted.

## Limits

* Revenue of clubs without published figures is an estimate and can be far off: Ajax and Dinamo Zagreb come out lower
  than commonly reported, and the model's total for England and Spain is above UEFA's.
* Sponsors, owners, wages and playing status are synthetic.
* No taxes, amortisation, financial fair play or salary caps.
