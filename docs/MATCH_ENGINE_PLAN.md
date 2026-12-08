# Match Engine (implemented 2026-12-07)

Code: `matchengine.py` (the match), `tactics.py` (formations, suitability, coach choice), `matchday.py` (world <-> engine),
`matchskills.py` (attributes -> composites), `api/matchview.py` + `web/src/match.tsx`. Tests: `tests/test_match_engine.py`.

## Model
- Possession chains, NumPy over all matches of a day; each 5-minute slice is one batch, counter-attacks a second wave.
  No 3D physics. One model for every match of the world: no level of detail in the simulation, only in storage.
- Possession: build-up (passers against pressing) -> progression (pass, dribble, cross, through ball, long ball against the
  chosen defender and units) -> chance (xG by type) -> shot against the goalkeeper. Fouls, cards, penalties, free kicks,
  corners, headers, offsides, interceptions, tackles and duels come out of the same draws; goals are never decided first.
- Attributes: level (ability) enters once, through the attributes; there is no separate ability or market-value bonus.
  Form of the day from hidden consistency, nerve in knockouts, injury proneness, positional suitability, age (pace/stamina).
- Tactics: mentality, tempo, width, line, press, directness, counter, set pieces. Each trades something; a round robin of six
  presets keeps every net advantage below 0.30 points per match (tested). The coach chooses formation, XI, bench and
  settings, adapts to the gap in quality and reacts to the score after minute 60. The user (sporting director) does not.
- Match management: up to 5 substitutions (+1 in extra time), forced changes for injuries, sendings-off, extra time,
  penalty shootouts. Fatigue (recovers about 15/100 per day), injuries (median 15 days), bans (red 1-2 matches,
  5 yellows = 1) per competition.
- Storage: team statistics of every match for good; season totals per player, club, competition and season (`pstats`);
  player lines and timeline for 21 days (`matchday.DETAIL_DAYS`), for ever for `meta["followed_comps"]`.

## Calibration
Targets: `experiments/results/match_targets_wyscout.json` (five leagues 2017/18, CC BY 4.0 aggregates).

| League matches, one season | goals | home/draw/away | champion / spread (points per game) |
|---|---|---|---|
| target | 2.63 | .453/.245/.302 | 2.50 / .47 |
| synthetic small, seed 1 | 2.71 | .454/.223/.324 | 2.30 / .56 |
| full real snapshot (first 150 days) | 2.45 | .441/.263/.295 | 2.00 / .42 |

Per match (full real world): shots 22.8 (23.6), passes 860 (857), corners 9.8 (10.0), yellows 3.5 (3.8), xG 2.63; reds .18
(.18) and penalties .29 (.30) on the synthetic world; injuries about .45; substitutions 8.3 (5.7 in the three-sub era).

Equal squads on neutral ground, advantage in attribute points -> win/draw/loss: 0: .35/.30/.34; 0.5: .40/.30/.30;
1: .48/.28/.24; 2: .63/.23/.14; 4: .85/.12/.03.

## Performance (full real snapshot, 196,033 real persons, one season)
91,018 matches in 196 s (2.15 s per 1,000; matchday 157 s of it, squad selection 18 s), peak memory 0.94 GB, no invariant
violations. The old score model took about 0.4-0.5 s per 1,000: the engine is about four times dearer by design.

## Follow-up 2026-12-08
- Defender goals: about 21 % of all goals before; 10.7 % in the synthetic world after separate aerial / set-piece / target weights.
- Strength gap: caused by the compressed market value -> ability estimate (XI spread inside a league 2-11 points of 200),
  not by the engine (D-083).
- FIFA match moved 29 days: a late first round left no regulation date for the next one and the fallback skipped past the
  following round without freeing a day. Fixed; largest move in a two-season real run is 4 days.
- Substitution limits per competition (`matchrules.py`); old lines and events are archived (D-081).

## Known limits (tech debt)
- Synthetic leagues: draws low, away wins and spread high. Real leagues: fewer goals and flatter tables than the target,
  mostly because estimated abilities inside a real league lie close together. Not fitted per league.
- Defenders score about 21 % of goals (Wyscout 11 %); wingers count as forwards.
- Five substitutions everywhere: per-competition substitution and registration rules are not in the data (only national
  call-ups exist). Bans do not carry across competitions; no appeals; fatigue ignores travel.
- DM/AM read from CM profiles (DNA limit). Interceptions use a narrower definition than Wyscout.
- Ratings are a heuristic balanced by position, not validated against a provider's ratings.
- Weeks without followed competitions lose player lines after 21 days; the UI cannot yet follow a competition.
- Saves made before schema v10 keep old results as scores only.
