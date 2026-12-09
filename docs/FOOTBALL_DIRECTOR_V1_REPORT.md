# Football Director v1 — report

First playable version of the sporting-director career inside the autonomous world. The user is an ordinary `STAFF_DIRECTOR` person
(`director.py`, state in `w.meta["career"]`): the same market, finance, contract, registration and staff mechanisms as AI directors, no separate economy.
The AI skips planning for the user's club and keeps its own rules for everyone else.

## What exists (by block)

| Block | Content | Code |
|---|---|---|
| A career + time | wizard (name, age, nationality, experience, any club or unemployed, settings), time control: day/week/month/to date/next match/window/event/season end, configurable auto-stops, autosave `<name>-auto` after long advances, cancel | `director.py`, `api/app.py`, `web/src/director.tsx` |
| B workspace | finances, squad status, needs by position, decisions, expiring contracts, Squad Planner (first/reserve/youth/loaned/unregistered, depth, registration, planned moves, notes) | `api/workspace.py` |
| C transfers + contracts | search with filters/sort/saved searches/shortlist; availability enquiry; bids (transfer, loan, instalments, bonuses, sell-on, swap, buy option/obligation, release clause); seller counter; player negotiation over days (wage, years, promised status, signing and appearance bonus, release clause, option; the player can counter or go elsewhere); incoming offers wait for the user and lapse after 8 days; transfer/loan lists (clubs notice, nobody is invented); offer a player to a club; renew; release | `dealing.py`, `market.py` hooks, `api/search.py`, `web/src/transfers.tsx` |
| D scouting | estimate = truth + per-(scout, player) bias + noise that shrinks with viewings; ranges with confidence; scouts disagree; assignments (player, country, profile); weekly viewings; reports to the inbox; candidates go to the shortlist | `scouting.py` |
| E coach/staff/owner | coach advice (play/rest/sign): he decides from trust and character and remembers; hire/fire staff (user hires his own; only a caretaker coach is appointed for him); owner requests for transfer/wage budget (60-day gap per kind), monthly dismissal review with the AI formula | `relations.py` |
| F job market | vacant posts or "owner would consider a change", applications answered in 7–14 days, approaches (always when unemployed), accept/decline, dismissal does not end the career | `relations.py` |
| G inbox/browser | inbox kinds and filters, bookmarks (shortlist), saved filters, watchlist, compare (public values + own scouting range) | `api/search.py`, `director.py` |
| H scenarios | headless scenarios A–D (`experiments/director_scenarios.py`, results in `experiments/results/director_scenarios_tiny.json`) + real-browser checks below | |

## Information rules (kept)
True CA/PA never leave the server: search, sort, filter, compare and scouting payloads carry only the public rating (±3), public value and the club's own
estimates. Tests `test_scouting_is_uncertain_not_leaky`, `test_search_compare_and_saved_searches_use_public_values_only`, squad-planner secrecy test.
More viewings narrow the range but never remove a scout's own bias (test: mean error falls but stays > 0.3 rating points, and ranges can miss the truth).

## Tests
`tests/test_director.py`: 16 tests (career, time plans, inbox, workspace/planner, buy flow through the market, incoming offer hold and lapse, renewal/list/release,
scouting uncertainty, region assignment, coach/owner/staff/jobs, search/compare). Also green after the changes: `test_staff`, `test_registration`, `test_distress`,
`test_economy`, `test_api`, `test_phase1b`, youth tests. Fast suite: see "Checks" at the end. Full suite (about 66 min) and the full-snapshot stress were **not** run in this session.

## Scenarios (headless, tiny synthetic world, seed 5, one year each, simple "player" policy)
| | A small club | B mid club | C big club | D unemployed |
|---|---|---|---|---|
| result | offer sent, player wanted more than the wage budget; owner asked, walked away | same | one signing completed, 8 incoming offers rejected | applied to 5 clubs, hired after 10 days |
| invariants | clean | clean | clean | clean |
| wall time | 15 s | 18 s | 24 s | 3 s |

Finding: in the small and mid scenarios the bot never completed a signing in a year because the wage-budget rule (shared with AI clubs) binds: the wage bill starts at
the budget, so any signing needs room (owner request or release). That is a balance question, not a crash; it is in tech debt below.

## Real-browser checks (built-in browser, dark 1440x900 and light 1024x768)
Mid club, synthetic tiny world: career wizard → workspace → search → player page → availability → offer with 2 instalments (a first payment above the transfer budget is refused
with a reason) → seller agrees → player's terms wait → contract offered → signed, inbox messages at each step (`docs/screenshots/director-*`). Scouting page with an assignment and
studied players, coach/staff/owner tabs, job market page, squad planner. Fixed during the pass: the time bar and the wide tables overflowed at 1024 px.
Scenario D (unemployed) was run headless and its page was seen only while employed; the browser flow from "no club" was not exercised.

## Performance (tiny world, 422 clubs, local)
Director endpoints answer in about 0.2 s (search, workspace, squad, scouting, owner, coach, inbox); the job market in 0.7 s (python loops over clubs: tech debt).
Search itself takes about 1 ms on a small world (vectorised). A simulated year with the user in the loop takes 15–25 s on tiny.

## Known bugs and limits
- Coach advice (alpha update): accepted advice now tilts selection for 8 weeks (`relations.coach_nudges` in `matchday.select`); the coach stays autonomous and may drop it. No manual tactics by design.
- Alpha update: the director has a contract (wage, term, renewal, resignation, dismissal pay); a new appointment gets 2 years.
- Start date in the wizard: only the start year for synthetic worlds; simulation parameters are not exposed in the new-game UI.
- Alpha update: real worlds were played in the browser (see `docs/ALPHA_RELEASE_NOTES.md` and `NEXT_SESSION.md` §2c); hybrid mode was not played separately.
- Public values of the top synthetic players in the tiny world are extreme (e.g. 1.7bn for a 19-year-old rated 20): the value curve is steep for the synthetic scale.
- A tiny-world club was seen with no goalkeeper at day 20 (generator/market, not changed).
- Availability enquiries post one inbox message each; many enquiries clutter the inbox.
- Free agents: none at the start of a tiny world; the real small world has ≈ 370 at the start.
- Academy tools are the planner's youth group plus renew/release; there is no separate academy-focus control.
- Competition lost / player counter / expiry flows are covered by the market logic and the one end-to-end test; the competing-bid case has no dedicated test.

## Checks
Fast suite (`scripts/test.py fast -- -n 4`) found 3 failures, all the same staff invariant ("open post at a club the person is not at"), also reproducible at the balancing commit `e568459`
before any director code: a player who retired during an open transfer and became staff was still moved by `market._complete`. Root cause fixed in `market._complete`
(deals for people who are no longer active players fail with "no longer available"); no test expectation was changed. The 3 tests and `test_director.py` pass afterwards
(`test_competition_engine.py`, `test_match_engine.py`, `test_director.py`: all green). The fast suite was not rerun in full after that one-line fix; the full suite and stress were not run.

## Run
```powershell
.venv/Scripts/fu-serve.exe --saves <folder> --port 8000
```
Open http://localhost:8000, go to "Worlds & saves", create a world (synthetic is fully offline), choose a club in the wizard that opens next.

## First career
1. Pick name, experience (it sets reputation and skills), a club or "unemployed".
2. Press "Continue" (advance until something needs your attention). Open the Inbox for what waits.
3. Director → Transfers: search, open a player, "Ask about availability", "Make an offer…". Answer counters and contract terms on the negotiation page.
4. Director → Scouting: send a scout; reports narrow the range, scouts may disagree.
5. Director → Coach, staff, owner: advise, hire, ask for budget. Jobs: apply when unemployed.

## Not done in this session (World Balancing remainder)
Small-world free-agent surge diagnosis, club-strength spread, CA drift by cohort, 30y/100y/real runs, full suite and stress, `docs/WORLD_BALANCING_REPORT.md` — still open; see `NEXT_SESSION.md`.
