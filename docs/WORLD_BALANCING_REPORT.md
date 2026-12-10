# World balancing report (Alpha stabilization, 2026-12-09)

Scope: wages / budgets / revenue / debt, free agents, ability drift, club-strength spread, J1 and K League, multi-year runs.
Nothing here is calibrated against real data beyond what the importer provides; every number is a property of the synthetic
rules or of the pinned Transfermarkt-derived snapshot (`data/tm_live/snapshots/latest.json`, local only, not in Git).

## 1. Starting budgets (the critical problem) — fixed structurally, no extra money

**Symptom.** A small or mid club could hardly sign anybody: at world creation its wage bill already used 100%+ of its wage budget,
and every later renewal or signing was re-priced above the old contract.

**Causes found**
1. Opening contracts were scaled to 100% of the wage budget, so there was no room at all on day 1.
2. The pay scale used for renewals/transfers (`contracts.market_wage`) was not the same structure as the opening contracts, so
   re-pricing a squad at market wages cost more than the budget (every renewal was +30–120%).
3. AI clubs signed players whose wage did not fit under their ceiling; the public "usual wage" shown to the user ignored the
   club's own scale.

**Changes** (no universal budget increase, no artificial money)
- `contracts.OPENING_FILL = 0.78`: opening wage bills use about 78% of the budget; the club's pay unit (`clubs.wage_unit`) is derived
  from the same number, so "a squad at market wages" costs about the budget and never more.
- Renewals: room = budget − bill + the contract's own wage.
- `market.plan_club` skips a candidate when `bill + wage > ceiling × 0.97`.
- `dealing.availability` returns `wage_hint` ("expected wage here") and `wage_room` (budget × 1.05 − bill) so the user sees what a
  signing would cost *before* offering; free agents are covered too.
- Poor clubs stay poor: the budget itself is unchanged; the room appears from the bill being below the budget at the start,
  from expiring contracts and from sales/terminations (release pays compensation up to one year, as before).

**Measured** (tiny, 10 years, seed 11/12): bill/budget median 0.81 at start, 0.85 in year 1, 0.96 in year 3 — a mild creep remains and
is documented as tech debt (it levels off, the 30-year tiny run is stable). In the real snapshot a small club (Kalev Tallinn, wage budget
€460k, bill 88%) has €56–78k of room at the start, enough for a free agent at its own pay level; the free-agent GK signed in the browser
at €64k.

## 2. Free-agent surge in the small world — diagnosed, documented, not "fixed"

Facts (small world, seed 11): no club closures, no oversized squads. About 2,000 contracts that were created at world opening
expire together in summer 2027 (the opening cohort is synchronised) and ~3,300 players become free; the pool then stays at
≈ 6–7k (≈ 14–17% of 36–52k players) and is mostly amateur-scope players with no professional demand.
Tiny and the 30-year tiny run do not show it (free agents ≈ 4%).

Experiments
- Making renewals harder or easier changed nothing measurable (reverted: it also exposed a latent staff-invariant bug, see tech debt).
- Academy intake now feels the labour queue (`academy._labour_pressure`: intake falls to a quarter when more than 5% of players have no club):
  small effect (6318 → 5964 free agents at year 2). Kept, harmless.
- Sampled cohort (contracts ending Dec 2026–Jun 2027, 1,076): 152 re-signed at the same club, 614 moved to another club, 310 became free agents; the free ones had median age 34 and clearly lower ability than those who stayed (80 vs 94). The market re-signs the useful players; the surplus is old/low-level.

Decision (user rule: do not postpone the release for endless calibration): documented steady state, listed in `NEXT_SESSION.md`
as tech debt: *small/medium synthetic worlds accumulate players and free agents (+4%/yr players, ability +0.7/yr) because intake is
not tied to club demand*. Tiny does not drift (see §4). Real/hybrid worlds were not run for several years in this stage (see §5).

## 3. Club-strength spread and J1 / K League (real snapshot, top-14 players mean per club)

| League | clubs | mean | sd | max−min |
|---|---|---|---|---|
| Premier League | 20 | 159.7 | 5.7 | 20.6 |
| Serie A | 20 | 147.0 | 8.5 | 29.1 |
| Bundesliga | 18 | 146.4 | 9.7 | 38.2 |
| LaLiga | 20 | 144.0 | 11.1 | 39.1 |
| Ligue 1 | 18 | 143.2 | 9.8 | 37.3 |
| Primeira Liga | 18 | 126.6 | 14.1 | 46.9 |
| Super Lig | 18 | 125.2 | 11.7 | 41.8 |
| Eredivisie | 18 | 124.4 | 12.6 | 40.1 |
| **J1 League** | 20 | 106.4 | 2.6 | 10.1 |
| **K League 1** | 12 | 102.9 | 2.2 | 7.6 |
| Meistriliiga (EST) | 10 | 83.7 | 4.6 | 13.7 |

Reading: the importer estimates ability from Transfermarkt market values and the league strength; in leagues whose values are
compressed (J1, K League, Premier League's all-rich clubs) the spread is narrow (sd 2–3, range 8–10 ability points), i.e. the leagues
play as high-parity leagues; European second-tier leagues have sd 9–14. J1/K League are therefore **playable but flat**: titles will
be decided more by chance than in Europe. Not changed (importer data decision; an open question for the real-data stage).

## 4. Multi-year runs (synthetic, `experiments/balance_run.py`)

Tiny (422 clubs), seed 13, 30 years (every 5th year):

| year | players | free agents | mean club ability | wages | revenue | debt |
|---|---|---|---|---|---|---|
| 2027 | 7,913 | 2 | 88.1 | 7.8 bn | 13.9 bn | 13.8 m |
| 2032 | 9,414 | 342 | 86.3 | 9.6 | 16.9 | 41.3 m |
| 2037 | 9,497 | 339 | 86.0 | 10.3 | 18.7 | 56.2 m |
| 2042 | 9,949 | 469 | 86.5 | 11.1 | 20.5 | 34.2 m |
| 2047 | 9,713 | 378 | 86.3 | 12.3 | 22.8 | 28.1 m |
| 2052 | 9,777 | 420 | 86.8 | 13.3 | 25.2 | 35.5 m |

Stable: population flat after year 5, free agents ≈ 4%, wages/revenue ≈ 0.53–0.56 throughout, debt small and not growing, mean ability flat (±0.5).
Revenue and wages both grow ≈ 2%/yr together (inflation-like) — the ratio, not the level, is what matters.

Small (1,200 clubs), seed 11, 10 years (every 2nd year):

| year | players | free agents | mean club ability | wages | revenue | debt |
|---|---|---|---|---|---|---|
| 2027 | 36,256 | 85 | 89.6 | 20.1 bn | 35.2 bn | 43.5 m |
| 2029 | 41,430 | 5,921 | 92.8 | 23.7 | 40.7 | 59.4 m |
| 2031 | 46,160 | 6,070 | 94.3 | 24.6 | 42.6 | 140.7 m |
| 2033 | 49,451 | 6,907 | 95.5 | 24.0 | 42.5 | 170.5 m |
| 2035 | 51,435 | 7,190 | 96.6 | 24.2 | 45.1 | 139.3 m |

Wages/revenue stays ≈ 0.55 and debt remains small relative to revenue (0.3%); but the population grows +44% in 10 years and mean club ability drifts
+7 points (cohort inflation: intake exceeds retirement). This is the known limitation of §2. 100-year runs were not repeated in this stage; the tiny 30-year run is the
evidence for long-term stability of money, the small run for the drift.

CA drift by cohort was **not** separately decomposed; the aggregate (mean club ability) is the only drift measure reported. Next stage.

## 5. Real-snapshot behaviour seen in the browser (full real world, seed 1)
- 7,359 clubs, 196,033 real players (Real mode ignores the size setting; the "825 clubs / 58 leagues" in the UI notice counts only the base dataset); world creation ≈ 4 min (256 s), loading a save ≈ 1 s, one simulated day ≈ 1–7 s,
  a month ≈ 55 s, 61 days ≈ 190 s (10.7k matches).
- Public player values of the very top are inflated by the noisy public rating (e.g. 1.0bn for a rating-20 midfielder); fixed with a logarithmic
  knee above €80m (`market.VALUE_KNEE`): the top is now ≈ €200–260m. Order is unchanged.
- Spanish registration (25 + at most 3 non-EU) is applied to real rosters without dual passports: Real Madrid starts with 7 players unregistered. Documented as a data limit.
