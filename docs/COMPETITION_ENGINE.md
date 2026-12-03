# Universal Competition Engine

Status 2026-12-03: subphase **A** (calendar audit, league-size limit removed) and the core of subphase **B** (multi-stage
formats) are implemented and tested. C–F are not started (see "Not done" below).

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
| `league` | `legs` (1, 2, 3, 4 …), `groups` (parallel tables), `inter_group_legs` (conference systems: unequal number of matches between participants), `group_draw` snake/random, `carry` none/full/points/half_points (rounding up/down) |
| `knockout` | `legs`, `final_legs`, `seeding` table (fixed bracket 1–N) / reseed / random, `replay`, `extra_time`, `penalties`, `neutral_final`; the field must be a power of two |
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
  `season_formats` (snapshot per season). Saves are schema 5; v4 saves migrate (zero defaults = one stage, nothing carried).
* Consistency: the match history explains `value − c_value` of every standings row. A club appears at most once per stage
  table. A finished knockout stage always has a winner.
* The engine default (no format assigned) is still a double round robin, labelled `engine default (format not taken from a
  regulation)`.

### Limits of B (explicit)
* Points are 3/1/0 for every format. Another scheme is rejected by validation, not ignored.
* Tiebreaks: points, goal difference, goals for, club id. **Head-to-head is not implemented yet.**
* Knockout fields must be a power of two (no byes or play-in rounds yet). There is no away-goals rule.
* Fixed-bracket seeding does not avoid same-group pairings.
* Group assignment by region (`fixed` assignment from data) is not implemented. Regional divisions belong to subphase C
  as separate competitions of one tier.
* Promotion/relegation between tiers still uses the old simple rule (up to 2 swaps per pair of consecutive tiers, closed
  tiers excluded) on the composed final ranking. Playoffs between divisions, parallel divisions and unequal flows are
  subphase C.
* No real regulation is assigned yet. Every real league still uses the engine default (subphase D).

## Not done (C–F)
C pyramids (parallel divisions of one tier, regional→national promotion, unequal flows, reserve-team rules, inter-division
playoffs); D real national regulations (EST, ENG, SCO, BEL, ARG, BRA, MEX, MLS, AUS, JPN, NGA, SUI/LIE) with sources, check
dates and confidence; E real international regulations; F Football Browser (stages/groups/playoffs/pyramids pages) and
integration runs. The national-team 0-3 forfeit (D-036) is still the temporary fallback.
