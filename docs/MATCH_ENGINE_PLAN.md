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
Targets: `experiments/results/match_targets_wyscout.json` (five leagues 2017/18, CC BY 4.0 aggregates). Synthetic small
world, one season, seed 1 (`experiments/match_metrics.py`): goals 2.69 (target 2.63), home/draw/away .452/.218/.331
(.453/.245/.302), shots 23.0 (23.6), passes 861 (857), corners 9.8 (10.0), yellows 3.4 (3.8), reds .18 (.18),
penalties .29 (.30), xG 2.67; injuries about .45 per match; substitutions 8.3 (5.7 in the three-substitution era).
Points per game: champion 2.37 (2.50), spread inside a league .58 (.47).

Equal squads on neutral ground, advantage in attribute points -> win/draw/loss: 0: .36/.28/.35; 0.5: .42/.28/.30;
1: .51/.26/.23; 2: .64/.22/.14; 4: .87/.09/.04.

## Known limits (tech debt)
- Draws somewhat low, away wins and the spread inside synthetic leagues somewhat high; not calibrated on a full real season.
- Defenders score about 21 % of goals (Wyscout 11 %); wingers count as forwards.
- Five substitutions everywhere: per-competition substitution and registration rules are not in the data (only national
  call-ups exist). Bans do not carry across competitions; no appeals; fatigue ignores travel.
- DM/AM read from CM profiles (DNA limit). Interceptions use a narrower definition than Wyscout.
- Ratings are a heuristic balanced by position, not validated against a provider's ratings.
- Weeks without followed competitions lose player lines after 21 days; the UI cannot yet follow a competition.
- Saves made before schema v10 keep old results as scores only.
