# Universal Competition Engine

Status 2026-12-03: subphases **A**, **B**, **C** and **D** (10 pilot regulations) and the minimal **Browser** pages are
implemented and tested. **E** (real international regulations) is not started. Decisions: D-037..D-045.

## A. Audit: where did "24 clubs" come from?

Measured with `experiments/league_size_audit.py` (results in `experiments/results/league_size_audit.json`).

* No data structure had a 24 limit: `round_robin` handled any n, and the standings and matches columns are int16/int32.
* **The real cause was the old scheduler in `competitions.start_season`.** It put exactly one round per week from the season
  start, skipped international-window weeks (`nations.is_blackout`) and added a 21-day winter break. It also **never looked
  at the season window**: if the rounds didn't fit, the season simply ran on.
* `close_season` then chose the first start date after the last match, so **the association silently skipped a whole season**.
* Measured with that scheduler: **22 clubs already overran** for every start month tested (Feb, Mar, Jul, Aug). 20 clubs
  fit. So "24" was never the real capacity. It was a comment in the Wikidata importer
  (`ENGINE_MAX_LEAGUE_SIZE = 24`, "double round robin = 46 rounds: the most that fits one calendar year").
* **Real-world impact** (real mode, 800 days): ENG 2026/27 ended 2027-10-02 (the regular 2027/28 start was 2027-08-07);
  ESP, ARG and USA overran the same way. The 2027 seasons of those countries were never played.

### Fix (`src/footballuniverse/schedule.py`)
* **Season window:** from the season start to `offseason_days` (14) before the association's next *regular* start.
* **Slots:** the weekend day of each week (Saturday, or Sunday for odd tiers) plus the Wednesday. No slot falls in a
  blackout. Autumn-start associations get a date-based winter break (22 Dec – 11 Jan).
* **Weekends are used first** (consecutive from the start: same behaviour as before for leagues that fit). Midweek slots
  are added, evenly spread, only for the rounds the weekends can't hold.
* **Feasibility:** a format needing more slots than the window has raises `ScheduleInfeasible`. Nothing is postponed
  without bound, and no match is dropped.
* Capacity is derived from the calendar, not set as a constant: `schedule.max_double_round_robin(...)` gives ≥ 30 for an
  August start; a 38-club double round robin from March 2026 (a World Cup year) needs 74 slots and has 73, so it is rejected.
* `close_season` logs `SeasonStartDelayed` whenever the next start is not the regular one (for example, a cup that ran
  late). Before, this was silent.
* Importers: Wikidata's `ENGINE_MAX_LEAGUE_SIZE` is now `UNSTRUCTURED_TABLE_MAX`. It is a **data-quality heuristic**
  (format-less participant lists above 24 clubs are almost always zones or groups listed as one item), not an engine limit.
  Each division created must also pass `schedule.association_fits` (its default format must fit that association's
  calendar). Failures are reported separately (`calendar_infeasible_not_simulated`).
* Result in real mode (2 seasons): 0 overruns (was 4), 0 delayed starts, consistency checks clean.
* Performance (`experiments/results/engine_perf_2026-12-03.json`): synthetic small world, 3 years, identical matches: +5% simulation time.

## B. Formats as data (`formats.py`, runtime `stages.py`)

A competition season is a list of **stages** joined by entrant rules. There is one engine; no country has its own code.

| stage type | parameters |
|---|---|
| `league` | `legs` (1, 2, 3, 4 …), `groups` (parallel tables), `inter_group_legs` (conference systems: unequal number of matches between participants), `group_draw` snake/random/region, `carry` none/full/points/half_points (rounding up/down) |
| `knockout` | `legs`, `final_legs`, `seeding` table (fixed bracket 1–N) / reseed / random / pots, `replay`, `extra_time`, `penalties`, `neutral_final`; any field size (byes for the best seeds), `rounds` for a partial knockout |
| `aggregate` | `of`: annual table = sum of the match records of earlier league stages (Apertura + Clausura) |

* Entrants are `"members"` or `{from: stage, pos: [a, b], per_group}`. Stages with `parallel_with` share calendar slots
  (Championship Group and Relegation Group).
* `outcome.order` composes the final ranking used for titles, promotion/relegation and international places. For example,
  Scotland: `[[championship, 1, 6], [relegation, 1, 6]]`, so a club in the Championship Group always ranks above any club
  in the Relegation Group. `outcome.champion` names the deciding stage (for example, a Liguilla winner is placed first).
* **The whole season is planned at its start** (`schedule.plan_phases`). A later phase can't be squeezed out by an
  earlier one. Days reserved for stages that haven't started belong to every club of the competition
  (`stages.reservations`), and cups (`Runtime.free_day`) avoid them. If a booking still conflicts, the round moves to the
  next free day, but never past the next phase or the season window. Otherwise: `ScheduleInfeasible`.
* Replays: a level first match gets no extra time or penalties. The replay is played at the other ground on the round's
  reserved slot and decides by extra time and penalties.
* Persistence: `stages` table, `standings.stage` + carried record `c_*`, `matches.stage`/`replay`, and meta
  `format_registry` (immutable keyed specs), `comp_formats` (assignment, applies from the next season),
  `season_formats` (snapshot per season). Saves are schema 6 (v4/v5 migrate; zero defaults = one stage, nothing carried, points scheme 0 = 3/1/0).
* Consistency: the match history explains `value − c_value` of every standings row. A club appears at most once per stage
  table. A finished knockout stage always has a winner.
* The engine default (no format assigned) is still a double round robin, labelled `engine default (format not taken from a
  regulation)`.

### B completion (D-040)
* **Tie-breaks** are a list per stage (`tiebreak`): points, goal difference, goals for, fewer goals against, wins, away goals,
  away wins, points per game, fewer defeats, head-to-head points / goal difference / goals / away goals / wins (a mini-table of
  the clubs still level, any number of clubs), `lots` (deterministic, not the club id) and `id_placeholder` (engine default only,
  labelled). `h2h_reapply: true` re-applies the head-to-head criteria to the clubs that are still level (UEFA style).
* **Point schemes** per stage (`points: [win, draw, loss]`, e.g. 2/1/0), stored on the standings row (`pscheme`).
* **Knockouts of any size**: the best seeds get byes; `rounds: k` gives a partial knockout (play-in, eliminators) without a final;
  `final_legs`, `neutral_final`. **Draw constraints**: `avoid_same_group` (backtracking).
* **Outcome as data**: named zones in `outcome.zones` (`pos`, `from_bottom`, `winner_of`, `runner_up_of`, `table`), recorded per
  season in the `zones` table; champion, promotion, play-off, relegation and continental places are separate paths.
* No away-goals rule unless a regulation asks for it (none of the pilots does).

## C. Pyramids and organisations (`pyramid.py`, `orgs.py`, D-041, D-042)
* A pyramid is association data: divisions (`comp`, `tier`, `regions`, `closed`) and movements: `direct` (a zone of one division
  to one or several divisions, `assign` by region/balance) or `playoff` (an inter-division play-off: its own competition, kind 4,
  whose participants are known only when the divisions it draws from have finished; any format of section B).
* Participant counts may change between seasons; closed divisions reject movements; `suspended_seasons`; `rebalance` redraws
  regional groups by club region.
* **Eligibility is separate from sporting merit**: `eligible()` checks licences (`meta.licences`, a hook without economics) and
  reserve-team rules (`reserve_max_tier`, never in the first team's division, below the first team). A refused club logs
  `PromotionDenied`; the place passes on or the vacancy is filled (`vacancy`); a reserve team pushed below the limit is
  `ReserveTeamForcedDown`.
* Calendar: a division followed by a play-off ends early enough for the play-off slots (`league_windows`); a saturated calendar
  may waive the minimum rest for one match (`MinimumRestWaived`), never double-books.
* Without an assigned pyramid the engine default applies, labelled SYNTHETIC (up to two clubs swap between consecutive
  single-division tiers; nothing is invented for parallel divisions).
* Organisations: a team row has `org_id` (its first team) and `team_type` (first, reserve, B, U23, U21, U19, U18); a person keeps
  one `person_id` across the teams of an organisation. No youth simulation.

## D. Real regulations, pilots (`realformats.py`, `data/competition_formats_v1.json`, D-044)
* Per association: the season, the calendar (start month with its own status), competitions and the pyramid. Per competition:
  participants, sources (official? read?), notes, format spec, and the status of 7 sections (participants, stages, ranking,
  points, movement, qualification, restrictions). The overall status is computed: VERIFIED only if every section is.
* `apply(w)` runs when a real/hybrid world is created. It matches competitions by association code and name, assigns formats and
  pyramids, sets club regions, and records mismatches between the world and the regulation season in `w.meta["real_formats"]`.
* Pilots and status: every pilot competition is **PARTIAL** (JPN J1/J2: stages, ranking, points and movement VERIFIED from the
  official overview; MLS participants VERIFIED). The other real championships use the labelled engine default.

## Browser (D-045)
Standings carry real zones (final = recorded zones + movements applied; projected = regulation and pyramid zones on the current
table), the real tie-break and points; stage selector, group tables, knockout stages (`/api/competitions/{id}/knockout`),
inter-division play-off pages, a format panel (status per section, sources, mismatches) and the association pyramid
(`/api/associations/{id}/pyramid`). Screenshots: `docs/screenshots/formats-*.jpg`.

## E. International club competitions (D-054..D-058)
One generic engine for every confederation (`intl.py`, `qualification.py`, `swiss.py`, `coefficients.py`); a confederation is a data
file `data/intl_<confed>_v1.json` (`CONFED_DATA`). There is no per-confederation code path: rounds, flows, pairings, seeding, dates,
coefficients and statuses are data. A confederation without a data file keeps the old SYNTHETIC continental cup (`continental.py`)
and is labelled so; that does NOT mean its real competitions do not exist ("unknown is not absent").

### E1. Regulations as data
* Versioned per regulation cycle: `valid_seasons` [2024, 2026] = the UEFA 2024-27 cycle; seasons after 2026/27 reuse the rules
  (`carry_forward`, status PARTIAL) with projected dates (SYNTHETIC, whole weeks, moved out of FIFA windows).
* A round: id, competition, phase, type (`ties` / `league_phase`), legs and candidate dates, entry rules (association rank band,
  league place, cup winner, title holder, EPS), flows (`winners`, `losers`, `top`, `middle` to other rounds or competitions),
  pairing (`seeded`, `lp_kpo`, `r16`, bracket), path (champions / league).
* Allocation at the cutoff (`allocation_cutoff` 06-20; the first season of a world on day 1): ranking by the access-list
  coefficient -> berths -> pass 1 -> title holders and EPS -> pass 2 -> vacancy cascade (`vacancy_chains`; the direct entrant with
  the highest club coefficient of the lower rounds moves up, cascading; an odd round gives its top seed a bye). Every entry
  carries route, reason and basis; `excluded` lists who was passed over and why; a club never holds two places (asserted).
* Eligibility (`qualification.eligibility`): alive club, first team, not sanctioned (`meta.intl_sanctions`), licensed
  (`meta.intl_licences`, default licensed: licensing UNKNOWN), registered with the association or a stated cross-pyramid route.
  A suspended association (RUS) keeps its berths vacant; prohibited pairs (data) are never drawn together.
* Initial edition: real access ranking (55 associations, VERIFIED), real title holders by Transfermarkt id (PSG, Aston Villa,
  Crystal Palace; never by name; unresolvable -> UNKNOWN, berth rebalanced), real EPS (ENG, ESP). The league order of the season
  before the world is not in the data: ESTIMATED from the world's own strength order (`estimated_initial` in every basis).

### E2. Formats, draws, coefficients, calendar
* League phase (Swiss): 36 clubs; UCL/UEL 4 pots x 9, two opponents per pot (one home, one away), 8 matches; UECL 6 pots x 6,
  one per pot, 3 home + 3 away (Euler orientation). Country protection (no own association, at most 2 per association) and
  prohibited pairs; pots are adjusted when one association would hold more than half a pot (`IntlPotAdjusted`); a relaxation is
  logged (`IntlDrawConstraintRelaxed`). Matchdays by peeling perfect matchings. Order by the regulation tiebreak.
* Knockout: 1-8 to the round of 16, 9-24 to the play-offs (9/10 v 23/24 ...), 25-36 out; two legs, no away goals, extra time and
  penalties (`intl.ko_format`), single final at a neutral venue. Qualifying ties: seeded draw with country protection.
* Coefficients (`coefficients.py`): association = sum of season values over 5 seasons (season value = points / clubs entered,
  truncated to 3 decimals), club = max(own 5-season points, 20 % of the association coefficient); access ranking for season S =
  end of S-2; EPS = two best season values of S-1. Seasons before the world: real five-season totals split evenly (ESTIMATED).
  Coefficient, strength, reputation, seeding and national-team Elo stay separate; no bonuses beyond the regulation's.
* Calendar: real FIFA windows 2026-2030 (`data/intl_calendar_v1.json`; 2026 Mar/Jun PARTIAL, the rest VERIFIED; later years
  projected SYNTHETIC) close every club calendar; a national-team finals tournament of the world blocks only its own
  confederation (World Cup: all); international club matches use regulation dates (windows only as a constraint, so summer
  qualifiers run during continental tournaments, as in reality); tier-1 leagues avoid international dates +-1; when a domestic
  match sits on an international date it is moved (`MatchRescheduled`); otherwise the international match moves (`IntlMatchMoved`).
  Autumn-start seasons end by 31 May unless the data says otherwise (JPN 06-06).

### Per-competition record
| Competition | Season | Source | Confirmed | Approximations | Status |
|---|---|---|---|---|---|
| UEFA Champions League | 2026/27 (rules 2024-27) | UEFA regulations 2024-27; Wikipedia 2026-27 UCL (access list as applied, dates), read 2026-12-04 | 36-club league phase, 8 matches, KO play-offs 9-24, final; access ranking 2026/27; title holder PSG; EPS ENG/ESP | Default access list reconstructed; vacancy moves by one generic rule; R16 bracket tree not verified; disciplinary tiebreak skipped; fixed points for clubs out in qualifying not modelled; matchday broadcast/same-city rules not modelled | PARTIAL |
| UEFA Europa League | 2026/27 | as above | 36-club league phase, 8 matches, KO structure; title holder Aston Villa | qualifying/LP dates partly reconstructed (Thursdays of UCL weeks); as above | PARTIAL |
| UEFA Conference League | 2026/27 | as above | 36 clubs, 6 matches (6 pots of 6); title holder Crystal Palace | as above | PARTIAL |
| Later editions (2027/28+) | projected | carried forward | — | rules carried forward, dates projected | PARTIAL / dates SYNTHETIC |
| CONMEBOL Libertadores / Sudamericana, Concacaf Champions Cup and regional qualifiers (Central American Cup, Caribbean Cup, Leagues Cup), AFC Champions League Elite / Two / Challenge, CAF Champions League / Confederation Cup, OFC Champions League, FIFA Club World Cup, FIFA Intercontinental Cup | — | not in the data yet (stage E3-E5) | — | the old synthetic continental cup runs for CONMEBOL/Concacaf/AFC/CAF/OFC | UNKNOWN (real) / SYNTHETIC (simulated stand-in) |

### Tests (stage E1/E2)
`tests/test_intl.py` (synthetic world with the UEFA regulation): data consistency, 36 per league phase from the access list,
projected dates, allocation reasons / no double places / RUS vacant / title-holder vacancy, sanctions and cross-border eligibility,
full edition with three winners, league-phase format per competition (matches, home/away, no repeat, country protection, order),
qualifying country protection, flows between rounds and competitions, knockout rules, calendar priority (>97 % on regulation
dates, windows closed, domestic matches outside their own blocks), coefficients, simulated title holders, save/load mid-qualification
and mid-league-phase, draw determinism, Swiss unit tests, called-up players, season-end cap.
`tests/test_intl_real.py` (real and hybrid worlds, integration). `tests/test_stress.py::test_real_world_international_editions_over_three_seasons_then_reload_mid_edition`.
Results: see `docs/DEV_JOURNAL.md` (stage E1/E2 entry).
Known limit (measured on the full pinned snapshot, 3 seasons): 249 international matches had to leave their regulation dates
(`IntlMatchMoved`), mostly the 2028 qualifiers of clubs whose calendar-year leagues are compressed around the world's Euro 2028
block; some second-tier rounds (UECL qualifying) then start a week or more late. Logged, never a double booking or a rest violation.

## Not done
E3-E5: CONMEBOL, Concacaf (with regional qualifiers), AFC, CAF, OFC, FIFA Club World Cup and Intercontinental Cup as data.
E6 national-team competitions (real AFCON/Gold Cup/Asian Cup dates as world tournaments, double windows). E7 Browser pages.
Japan: the regional leagues (tier 5) are not linked to the JFL (Regional Champions League format and 7 of 9 regional leagues are
missing from the world). Real fixture-date calendars for domestic leagues; further national regulations beyond the pilots.
