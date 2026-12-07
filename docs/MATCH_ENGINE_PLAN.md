# Match Engine: plan for the next stage

Ready: `matchskills.py` gives TRUE composite skills per player (`SkillCache.get`) and phase strengths per line-up
(`team_ratings`). The current score model does not use them; switching it changes every simulated result, so it is its own stage.

## Order of work
1. Baseline: record the current model's goals per match, home advantage, draw share, upset rate and champion variety on the
   existing metric scripts. These are the acceptance numbers of the new engine.
2. Possession-chain model: each possession = build-up (buildup vs press) -> creation (creation vs defence) -> chance
   (attack, type: open play / cross / long shot / set piece) -> finish (finishing vs shot_stopping). Vectorised over all
   matches of a day.
3. Individual events from the same draws: scorer, assist, cards (discipline), minutes. One source of randomness per match,
   deterministic by seed; save/load must stay identical.
4. Roles and tactics: slot roles from the formation, out-of-position penalty, a few team instructions. Fatigue (stamina).
5. Calibration against step 1; then performance (target: not slower than today per 1,000 matches).

## Known constraints
- Line-up selection is already about 85 % of season time: `SkillCache` must be built once per season, not per match;
  `dna.profiles` loops in Python per player and will need vectorising for 200,000 players.
- International teams use the same interface.
