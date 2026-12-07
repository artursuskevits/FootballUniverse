"""The match engine in isolation: equal and unequal sides built directly as arrays (no world). Used by calibration and tests.

python experiments/match_engine_lab.py [matches]
"""
import json
import sys
import time

import numpy as np

from footballuniverse import matchengine as E
from footballuniverse import tactics as T
from footballuniverse.matchskills import NAMES


def squads(n: int, home_level=12.0, away_level=12.0, seed=0, spread=1.4, tactics=None, neutral=False) -> E.Squads:
    rng = np.random.default_rng(seed)
    roles = np.array(T.FORMATIONS["4-3-3"] + (0, 1, 2, 3, 4, 5, 6, 7, 4), dtype=np.int8)
    level = np.stack([np.full(n, home_level), np.full(n, away_level)], axis=1)
    skill = (level[:, :, None, None] + rng.normal(0, spread, (n, 2, E.SQUAD, len(NAMES)))).clip(1, 20).astype(np.float32)
    tac = np.zeros((n, 2, 8)) if tactics is None else np.broadcast_to(tactics, (n, 2, 8)).copy()
    return E.Squads(skill=skill, role=np.broadcast_to(roles, (n, 2, E.SQUAD)).copy(), present=np.ones((n, 2, E.SQUAD), dtype=bool),
                    fatigue=np.zeros((n, 2, E.SQUAD), dtype=np.float32), injury_prone=np.ones((n, 2, E.SQUAD), dtype=np.float32),
                    tactics=tac, neutral=np.full(n, neutral), max_subs=np.full(n, 5))


def play(sq: E.Squads, seed=1) -> dict:
    b = E.MatchBatch(sq, np.random.default_rng(seed))
    b.play(0, 90)
    return b.finish()


def summary(r: dict) -> dict:
    team, stat = r["team"], r["stat"]
    g = team[:, :, E.TS["goals"]]
    total = g.sum(1)
    n = len(g)
    per = {k: round(float(team[:, :, E.TS[k]].sum() / n), 3) for k in E.TEAM if k != "possession"}
    for k in ("assists", "dribbles", "dribbles_ok", "tackles", "interceptions", "crosses"):
        per[k] = round(float(stat[..., E.S[k]].sum() / n), 3)
    group = np.array([0, 1, 1, 2, 2, 2, 3, 3])[r["role"]]
    share = {}
    for k in ("goals", "assists", "shots", "passes", "interceptions", "fouls", "dribbles", "minutes"):
        tot = max(1e-9, stat[..., E.S[k]].sum())
        share[k] = {p: round(float(stat[..., E.S[k]][group == i].sum() / tot), 3) for i, p in enumerate(("GK", "DF", "MD", "FW"))}
    return {"home_win": round(float((g[:, 0] > g[:, 1]).mean()), 3), "draw": round(float((g[:, 0] == g[:, 1]).mean()), 3),
            "away_win": round(float((g[:, 0] < g[:, 1]).mean()), 3),
            "goal_distribution_0_to_6plus": [round(float((np.minimum(total, 6) == k).mean()), 3) for k in range(7)],
            "injuries": round(float(r["injured"].sum() / n), 3), "per_match": per, "share_by_position": share}


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    t = time.perf_counter()
    out = summary(play(squads(n)))
    out["seconds_per_1000"] = round((time.perf_counter() - t) * 1000 / n, 3)
    print(json.dumps(out))
