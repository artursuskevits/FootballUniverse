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

## E. International club competitions (D-054..D-064)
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
| AFC Champions League Elite / Two / Challenge, CAF Champions League / Confederation Cup, OFC Champions League, FIFA Club World Cup, FIFA Intercontinental Cup | — | not in the data yet (stages E4-E5) | — | the old synthetic continental cup runs for AFC/CAF/OFC | UNKNOWN (real) / SYNTHETIC (simulated stand-in) |
| CONMEBOL and Concacaf competitions | see E3 below | | | | PARTIAL |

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

### E3. CONMEBOL and Concacaf on the same engine (D-060..D-064)
The E1/E2 engine was generalised, not copied: `intl.py` names no confederation and no competition. New general mechanisms:
* **Round types**: `groups` (pots by seeding, flow entrants in the last pot when `flow_entrants_last`, title holder drawn first
  into group A, at most one club per association per group relaxed step by step only when no draw exists and logged, prohibited
  pairs never in one group, circle-method single or double round robin `intl.round_robin`) and `cross_league` (each club plays
  `games` clubs of the OTHER league only, one table per league: Leagues Cup).
* **Flows as data**: league-phase `places` [a, b, round, kind] (UEFA `top`/`middle` are translated to it), `group_places`
  [position, round, kind] (`rank_places` orders them by group record), finals with onward flows (a regional final sends both
  finalists to the Champions Cup), a third-place round. A club reaching a round of an exclusive group in which it already holds a
  pending place does not take a second one (`IntlDoubleQualification`).
* **Pairings**: `seeded` (country protection), `same_assoc` (Sudamericana first stage), `seeds_vs_rest` (drawn: group winners v
  runners-up), `ranked` (no draw: best seed v worst other by group record), `slots` (fixed positions A1 v B2 ...), `fixed`
  (Recopa: the Libertadores winner hosts the second leg), `bracket`; `host` (`higher_seed`) for single matches and second legs.
* **Knockout rule per round**: `extra_time: false` goes straight to penalties (CONMEBOL two-legged ties and qualifying);
  `intl.ko_format(w, comp, stage)` is used by the cup engine, and `competition_checks` accepts penalties without extra time only
  in such rounds (`intl.no_extra_time_rows`).
* **Access as data**: `access: "fixed"` = per-association quotas listed in the regulation (no association ranking; UEFA keeps
  `ranks`). Each berth has a basis: `order` k, `next` (best-placed club without a place: "best not yet qualified"), `cup`
  (national cup winner, else passed to the table), `zone` / `zone_def` (a sporting decision of the league's own world format:
  Apertura/Clausura champion, conference champion, Liguilla runner-up; a format without it passes the berth to the table,
  labelled), `season` offset (calendar-year leagues, Liga MX of the previous cycle), `tier`. Fixed berths of one association
  are filled best competition first, latest round first (group stage before qualifying).
* **Exclusive groups** (`competitions[*].group`): at most one place per club per group and edition (Libertadores + Sudamericana
  = one group); compatible competitions are separate groups, so one club plays the Recopa AND the Libertadores, or the Leagues
  Cup AND the Champions Cup. A rule against two incompatible places is not a rule against two compatible competitions.
* **Calendar cycles and allocation stages**: `allocation` lists stages with dates relative to the edition season ("-12-15" =
  December before a calendar-year edition; Concacaf "07-01" summer and "12-10" December); a round waits for its stage
  (`alloc`). Later stages see every place already held, including flows from other competitions, so a club qualified through a
  regional cup frees its domestic berth for the next club. `dates_season` = the season the regulation's dates belong to; other
  seasons are projected by whole weeks; per-round `dates_status` marks reconstructed days SYNTHETIC.
* **Title holders**: rule `vacate_if_qualified` (UEFA) or `extra` (CONMEBOL: the holder enters, its domestic berth passes down);
  `previous_finalists` gives a finalist's association an extra berth (Central American Cup). Results of each final feed the next
  edition (title holders, Recopa pairing, finalists) and `history` / `season_results`.
* **Rankings per confederation** (`coefficients.ranking_type`): `uefa` (unchanged) or `club_points`: the confederation's own
  club ranking from the world's own history (3/1 points per match over 10 seasons + round bonuses; SYNTHETIC because the real
  CONMEBOL/Concacaf formulas were not readable). The UEFA coefficient is never used outside UEFA. Vacancy chains never cross
  competition groups.
* **Draw safety**: every drawn pairing (seeded, same-association, seeds v rest, league-phase brackets, groups) is checked; a
  prohibited pair is never drawn (the draw fails with `DrawFailed` instead); country protection is relaxed only when no valid
  draw exists, first the seeded split, then same-association ties, each step logged with the reason and field data. Pairings
  fixed by results (bracket, slots, ranked) cannot apply a draw restriction; such a meeting is logged
  (`IntlProhibitedPairByResults`).
* **Date deviation metric** (`intl.date_deviation`): per confederation, `official` (the regulation's own dated season) and
  `synthetic` (projected seasons, SYNTHETIC rounds) separately: matches, matches on a candidate date, mean and max distance.

| Competition | Season | Source | Confirmed | Approximations | Status |
|---|---|---|---|---|---|
| CONMEBOL Libertadores | 2026 rules, world editions from 2027 | Wikipedia 2026 Copa Libertadores, read 2026-12-04 (CONMEBOL PDFs: HTTP 403, not bypassed) | 47 clubs (BRA 7, ARG 6, others 4, + 2 title holders); qualifying 6/13+3/8, 8 groups of 4, Q3 losers -> Sudamericana groups, thirds -> Sudamericana play-offs, R16 winners v runners-up, single neutral final; straight to penalties except the final | national bases simplified (league decision of the world's format, else table); Q3 drawn by seeding (real: fixed path); pots by the engine's club ranking; fair-play tiebreak skipped | PARTIAL |
| CONMEBOL Sudamericana | 2026 rules | Wikipedia 2026 Copa Sudamericana | 44 clubs (ARG/BRA 6 to groups, 32 in a single-match same-association first stage), 8 groups of 4, runners-up v Libertadores thirds (ranked), R16 v group winners | final date SYNTHETIC (one week before the Libertadores final) | PARTIAL |
| CONMEBOL Recopa | 2026 rules | Wikipedia 2026 Recopa | Libertadores v Sudamericana winners, two legs, the Libertadores winner hosts the 2nd leg; Recopa 2027 entrants Palmeiras (LIB 2026) and Boca (SUD 2026); Recopa title holder Lanús (2026); club ids (TM 1023, TM 189) checked in the local catalog | — | PARTIAL |
| Concacaf Champions Cup | 2027 (fed by the 2026 cycle) | Wikipedia 2026 Concacaf Champions Cup (concacaf.com: 404) | 27 clubs, 5 byes, 22 in round one, paths from MLS, Liga MX, CPL, US Open Cup, Canadian Championship, Leagues Cup, Central American and Caribbean Cups | dates SYNTHETIC (2026 weekdays one year later); bracket by a seeded draw; final hosted by the better seed (real: better record); Liga MX "better aggregate" champion = Clausura champion | PARTIAL |
| Concacaf Central American Cup | 2026 | Wikipedia 2025/2026 Central American Cup | quotas CRC/SLV/GUA/HON/PAN 3, NCA 2, BLZ 1, +1 per previous finalist (2026: CRC, GUA); 4 groups of 5, QF, SF, play-in, final; 6 Champions Cup places | group matchday days SYNTHETIC | PARTIAL |
| Concacaf Caribbean Cup | 2026 | Wikipedia 2025/2026 Caribbean Cup | DOM/JAM/TRI 2, HAI/SUR 1 + Club Shield finalists; 2 groups of 5, SF, final, third place; 3 Champions Cup places | matchday days SYNTHETIC | PARTIAL |
| CFU Club Shield | 2026 | Wikipedia 2025 Club Shield | single-venue groups, SF, final, two places in the Caribbean Cup | one champion per FIFA member in the world (20); non-FIFA members not in the world; dates SYNTHETIC | PARTIAL |
| Leagues Cup | 2026 | Wikipedia 2025/2026 Leagues Cup | 18 Liga MX + 18 MLS, three cross-league matches, top 4 per league to QF, SF, third place, final; 3 Champions Cup places | 3/2/1 shoot-out points not supported (3/1/0); MLS clubs by the previous season's table; dates SYNTHETIC | PARTIAL |

Remaining approximations (E3): official regulation PDFs unread (403/404); national allocation details (champion play-offs,
licence replacements) simplified per entry; club rankings SYNTHETIC; Leagues Cup shoot-out points; Concacaf exact bracket and
final host; dates of rounds marked SYNTHETIC; the world starts in July 2026, so the first CONMEBOL edition (2027) and all
initial domestic bases are ESTIMATED from reputation (labelled `estimated_initial`).

### E4/E5. AFC, CAF, OFC and FIFA on the same engine
Data only plus general mechanisms: zones (`reg.zones`, West/East), `best_places` flow, away goals (`away_goals`), round
`cycle`, a global body (FIFA: `champion_of` / `champions_of` / `host`), the `in_quota` title-holder rule, associations absent
from the world kept as vacant UNKNOWN berths. Data: `intl_afc_v1.json`, `intl_caf_v1.json`, `intl_ofc_v1.json`,
`intl_fifa_v1.json`; every section carries its status and source. Approximations: 2029 Club World Cup host undecided (berth
vacant); the OFC Professional League is not simulated (OFC Champions League winner used, labelled).

### E6. National teams (`nations.py`, `nt_leagues.py`, `data/intl_nt_v1.json`)
World Cup and qualifiers, Euro, Copa America, AFCON, Asian Cup, Gold Cup, OFC Nations Cup, UEFA and Concacaf Nations
Leagues, World Cup inter-confederation play-offs, friendlies, FIFA windows, Elo ranking, eligibility distinct from
citizenship. Real dates and hosts where published; later cycles SYNTHETIC. Every finals entrant records its basis.
* A national team is never booked twice and keeps a rest day; squads are never doubled.
* Qualifiers finish before the finals draw: teams busy with Nations League knockouts go into smaller groups; if that is not
  enough, more groups are used (`QualifierFormatAdjusted`).
* Nations League: as many teams go down as come up, so league sizes are kept (SIMPLIFIED: no play-outs).
* A finals field of four or more is played; below that `FinalsNotPlayed` is logged (the real-data world has 5 OFC teams).
* Planning before a world exists (importers, generator) closes only the confederation's own tournaments, as a world does.
Not modelled: youth teams (architecture only), national-team injuries and suspensions, host reserve places of Euro 2028.

### E7. Football Browser
International hub, club competition pages (participants with qualification basis, rounds, tables, places, coefficients,
winners with real/simulated labels, statuses, sources), national tournaments, Nations Leagues, rankings, and an
International tab for clubs and national teams. No hidden attribute is exposed (tested).

### UEFA: remaining limits (task list before closing stage E)
1. Fixed coefficient points for clubs eliminated in qualifying (UEFA gives a fixed amount by round): not modelled.
2. Real vacancy reallocation rules (UEFA rebalances case by case): one generic rule (best club coefficient moves up, cascading).
3. Exact knockout bracket (R16 tree by league-phase pairs, QF/SF draw): pair structure modelled, tree not verified.
4. Initial club coefficients and past league results: 20 % of the association coefficient and reputation-ordered tables
   (ESTIMATED); real five-season club coefficients and 2025/26 final tables are not in the data.
5. Causes of `IntlPotAdjusted` and `IntlDrawConstraintRelaxed`: both come from the ESTIMATED equal club-coefficient floors
   (several clubs of one association share a value and land in one pot). Each event logs the association and pot. Verify with
   real coefficients when available; never relax without an event; prohibited pairs are never relaxed (tested).
6. Calendar moves (`IntlMatchMoved`): 249 in 3 seasons of the full world before E3, 2 after E3 (stress 2026-12-04, three
   confederations; UEFA synthetic dates 2,028 of 2,030 matches on a regulation date, max 1 day off; CONMEBOL 900/900, Concacaf
   564/564). Cause of the drop UNCONFIRMED (hypothesis: one free day instead of a 3-day gap between group/league-phase
   matchdays; per-association `league_avoid_days`); no match was deleted and no constraint weakened (rest, windows, prohibited
   pairs unchanged and tested).

## Not done
Youth national teams; national-team injuries and suspensions.
Japan: the regional leagues (tier 5) are not linked to the JFL (Regional Champions League format and 7 of 9 regional leagues are
missing from the world). Real fixture-date calendars for domestic leagues; further national regulations beyond the pilots.
