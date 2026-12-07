"""The attribute interface of the future Match Engine: TRUE composite skills per player and per team (simulation only,
never the API). The current match model does not use it yet (see ``docs/MATCH_ENGINE_PLAN.md``).

A composite is a weighted mean of ``dna`` attributes on the 1-20 scale, so it carries both the level (profiles are centred
on the ability) and the style. Goalkeeping composites are only meaningful for goalkeepers and vice versa.
"""
from __future__ import annotations

import numpy as np

from . import dna

SKILLS = {
    "finishing": {"finishing": 3, "composure": 2, "off_the_ball": 1, "technique": 1},
    "long_range": {"long_shots": 3, "technique": 2, "decisions": 1},
    "creation": {"vision": 3, "passing": 2, "technique": 1, "decisions": 1},
    "buildup": {"passing": 3, "first_touch": 2, "composure": 1, "decisions": 1},
    "carrying": {"dribbling": 3, "acceleration": 2, "agility": 1, "balance": 1},
    "crossing": {"crossing": 3, "technique": 1},
    "movement": {"off_the_ball": 2, "anticipation": 2, "acceleration": 1},
    "pressing": {"work_rate": 2, "stamina": 2, "aggression": 1, "anticipation": 1},
    "tackling": {"tackling": 3, "positioning": 1, "decisions": 1},
    "marking": {"positioning": 3, "anticipation": 2, "concentration": 2},
    "aerial": {"heading": 2, "jumping": 2, "strength": 1},
    "pace": {"pace": 2, "acceleration": 1},
    "set_pieces": {"set_pieces": 3, "technique": 1},
    "discipline": {"self_control": 2, "decisions": 1},
    "aggression": {"aggression": 1},
    "composure": {"composure": 2, "decisions": 1},
    "stamina": {"stamina": 1},
    "shot_stopping": {"reflexes": 3, "handling": 2, "one_on_ones": 2, "gk_positioning": 1},
    "keeper_command": {"area_command": 2, "aerial_command": 2, "leadership": 1},
    "keeper_distribution": {"distribution": 2, "kicking": 1, "passing": 1},
}
NAMES = tuple(SKILLS)


def _matrix() -> np.ndarray:
    m = np.zeros((len(SKILLS), len(dna.VISIBLE)))
    for i, weights in enumerate(SKILLS.values()):
        for attr, v in weights.items():
            m[i, dna.VISIBLE.index(attr)] = v
    return m / m.sum(1, keepdims=True)


_M = _matrix()


class SkillCache:
    """Composites per person, computed once. Make a new cache when abilities change (a season boundary)."""

    def __init__(self, w):
        self.w = w
        self._rows: dict = {}

    def get(self, person_ids) -> np.ndarray:
        """(len(person_ids), len(NAMES)) array."""
        ids = [int(i) for i in person_ids]
        missing = sorted(set(ids) - self._rows.keys())
        if missing:
            values = dna.profiles(self.w, np.array(missing, dtype=np.int64))["values"][:, :len(dna.VISIBLE)]
            self._rows.update(zip(missing, values @ _M.T))
        return np.array([self._rows[i] for i in ids]).reshape(len(ids), len(NAMES))


def team_ratings(cache: SkillCache, keeper: int, defenders, midfielders, forwards) -> dict:
    """Phase strengths of a line-up (1-20): what a possession-based engine compares between the two sides."""
    col = {n: i for i, n in enumerate(NAMES)}
    d, m, f = (cache.get(x) for x in (defenders, midfielders, forwards))
    g = cache.get([keeper])[0]

    def mix(*parts):
        total = sum(weight * len(rows) for rows, _skills, weight in parts)
        return float(sum(weight * rows[:, [col[s] for s in skills]].mean(1).sum() for rows, skills, weight in parts if len(rows)) / total)

    return {
        "buildup": mix((d, ("buildup",), 1.0), (m, ("buildup",), 1.5)),
        "creation": mix((m, ("creation", "carrying"), 1.5), (f, ("creation", "carrying"), 1.0), (d, ("crossing",), 0.5)),
        "attack": mix((f, ("finishing", "movement"), 2.0), (m, ("movement", "long_range"), 0.7)),
        "press": mix((f, ("pressing",), 1.0), (m, ("pressing",), 1.5), (d, ("pressing",), 0.5)),
        "defence": mix((d, ("tackling", "marking"), 2.0), (m, ("tackling", "marking"), 1.0)),
        "aerial": mix((d, ("aerial",), 2.0), (m, ("aerial",), 1.0), (f, ("aerial",), 1.0)),
        "keeper": float(g[[col["shot_stopping"], col["keeper_command"]]] @ [0.8, 0.2]),
    }
