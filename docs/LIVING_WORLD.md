# Living Football World (blocks A-F, 2026-12-08)

Everything below is local and deterministic. Rules marked **SYNTHETIC** are game rules, not real regulations: please review.

## A. Youth, reserve competitions, history (`youth.py`, `archive.py`)
- Youth leagues and youth cups per association, reserve leagues where at least 4 reserve/B teams outside the pyramid have squads.
  One `person_id`: youth teams borrow players from their organisation, so minutes, injuries, fatigue, bans and development are shared.
- **SYNTHETIC** formats: age limit ENG/NED U21 (3 over-age), ITA U20 (4), GER/ESP U19 (2), FRA U19 (3), USA U19 (1), others U19 (3);
  over-age up to 3 years above; the 16 best first-team players do not play youth matches; entrants are top-tier clubs, second-tier
  clubs with youth facilities 11+, and existing youth teams with squads; at least 12 eligible players; groups of at most 20.
- History: matches and player statistics older than 5 seasons move to compressed immutable chunks, read lazily through
  `archive.view`. Chunks are verified (size, sha1) and travel with the save directory.

## B. Economy (`finance.py`)
- Money moves only through `finance.post`, which writes a ledger line with a reason; invariants check that balances equal the
  ledger and that transfer money nets to zero between clubs.
- Countries have population, income per head, interest, infrastructure, investment climate and appeal that drift yearly.
  Inputs in `data/nation_economy_v1.json` are labelled estimates.
- Crisis levels 0-3; restructuring after 12 months and bankruptcy after 36 months (debts written off, new owner, the most
  expensive third of contracts ended, the club continues). **SYNTHETIC**, no sporting sanctions.

## C. Owners (`owners.py`)
Eight strategies with numbers that finance, contracts and the market read (wage share, transfer spend, preferred ages, local
players, resale, academy and infrastructure priority, readiness to sell). All owners are synthetic.

## D. Contracts (`contracts.py`)
Separate records with history: dates, wage, role, appearance and signing bonuses, extension option, release clause,
termination with compensation, youth/professional, pre-agreements, renewals and refusals. Unknown real terms are estimates.

## E. Transfer market (`market.py`)
- Clubs plan by squad need, level, strategy and budget, and judge players through noisy scouting, never true ability.
- Transfers, loans (option or obligation to buy), free agents, pre-contracts, swaps, instalments, add-ons, sell-on shares,
  release clauses, counter-offers, refusals by club and player, competing bids.
- **SYNTHETIC**: transfer windows, minors' international moves, optional foreigner limit (`meta["foreign_limit"]`).
- **SYNTHETIC academy exit**: a released player under 21 well below the club's level leaves professional football with
  probability 0.75. The identity and history stay.

## F. Browser and news (`api/business.py`, `news.py`, `web/src/business.tsx`)
Club tabs Finances, Contracts, Transfers, News; player contracts and transfer history; Transfer centre (moves, free agents,
expiring contracts); Economy and country pages with leagues; Youth football; News written from logged events with local templates.
Visibility: yearly accounts, cash and debt are treated as published and rounded; budgets and wages are outside estimates;
release clauses, owners' wealth and character, scouting opinions and talks in progress are never sent.

## Limits and open items
- Retired persons stay in the persons table (historical players are not yet separated).
- Most reserve teams do not play; youth entry is limited to the top tiers.
- Work permits and homegrown rules are not modelled; registration limits are not applied on matchday.
- Only appearance bonuses are paid; staff contracts exist only for managers; swaps are very rare.
- Calibration is preliminary. Five-year small synthetic world, seed 11: wages 22bn -> 29bn and debt 0.07bn -> 2.4bn still rising,
  mean ability 87.7 -> 90.4, free agents about 8,000 (far above the pre-economy level), one bankruptcy, 1,900-2,400 paid
  transfers a year.
- **Slower**: full real world 335 s and 390 s a season (195 s and 230 s before this task, about +70%), resident memory 1.5 GB
  after two seasons (peak before: 1.98 GB, not measured as a peak now). Most test runs got longer for the same reason.
- No multi-year economic balancing of the full real world: only integrity was checked there.

## G. Verification (2026-12-08)
- Full suite: 476 passed, 4 failed (youth matches in international windows: fixed in code; three checks counted youth entry
  teams as league clubs: adapted); the affected files were then rerun and pass. The full suite was not repeated afterwards.
- Stress on the full pinned snapshot: 3 passed; the hybrid medium world failed on a calendar crash that also happens on
  `c1fd9ba` (36-club default division). **SYNTHETIC** fix: such a division plays one round; rerun passed.
- Full real world, two seasons (`experiments/results/years_real_2.json`): 256,157 matches, 0 invariant and 0 consistency issues.
