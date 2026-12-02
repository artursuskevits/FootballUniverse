"""Experimental: starting 1-20 attribute estimates from real season statistics.

Not final game balance (that arrives with Phase 1D). It demonstrates the required inputs: competition strength, age,
position, minutes and statistic reliability, and returns per-estimate reliability so low-evidence players stay near a
prior instead of being over-fitted. Everything is deterministic and clamped to [1, 20]; hidden potential is never set here.
"""
from __future__ import annotations

from dataclasses import dataclass

K_MINUTES = 900.0          # minutes at which statistics get half weight against the prior
MIN_FULL_RELIABILITY = 2700
# per-90 benchmark (mean, sd) by position for goal involvement
BENCH = {"GK": (0.0, 0.05), "DEF": (0.10, 0.12), "MID": (0.22, 0.18), "FWD": (0.50, 0.25)}


@dataclass(frozen=True)
class SeasonLine:
    minutes: int
    goals: int = 0
    assists: int = 0
    rating: float | None = None           # provider rating on ~6..8 scale if available
    competition_strength: float = 50.0    # 0..100
    competition_id: str = ""


@dataclass(frozen=True)
class Estimate:
    overall: float            # 1..20
    attack: float
    reliability: float        # 0..1 (how much the statistics, not the prior, drove the number)


def prior_overall(strength: float, age: float) -> float:
    base = 4.0 + 10.0 * (max(0.0, min(100.0, strength)) / 100.0) ** 1.1
    age_adj = -1.2 if age < 19 else (-0.4 if age < 22 else (-0.6 if age > 34 else 0.0))
    return base + age_adj


def estimate(lines: list, position: str, age: float) -> Estimate:
    """Combine several season lines (different competitions/clubs allowed) into one estimate."""
    pos = position if position in BENCH else "MID"
    tot_min = sum(l.minutes for l in lines)
    if tot_min <= 0:
        s = 30.0
        return Estimate(_clamp(prior_overall(s, age)), _clamp(prior_overall(s, age) - 1), 0.0)
    w_strength = sum(l.competition_strength * l.minutes for l in lines) / tot_min
    prior = prior_overall(w_strength, age)
    rel = tot_min / (tot_min + K_MINUTES)
    if tot_min < 450:
        rel *= 0.5                         # very small samples are penalised further
    mean, sd = BENCH[pos]
    gi90 = sum(l.goals + 0.6 * l.assists for l in lines) * 90.0 / tot_min
    z_gi = (gi90 - mean) / sd
    rated = [(l.rating, l.minutes) for l in lines if l.rating is not None]
    if rated:
        r_avg = sum(r * m for r, m in rated) / sum(m for _, m in rated)
        z_perf = 0.6 * ((r_avg - 6.7) / 0.45) + 0.4 * z_gi * (0.0 if pos == "GK" else 1.0)
    else:
        z_perf = z_gi * (0.0 if pos == "GK" else 0.7)
    z_perf = max(-3.0, min(3.0, z_perf))
    overall = prior + 1.6 * z_perf * rel
    attack = prior - 1.0 + 1.8 * z_gi * rel * (0.0 if pos == "GK" else 1.0)
    return Estimate(_clamp(overall), _clamp(attack), rel)


def _clamp(x: float) -> float:
    return round(max(1.0, min(20.0, x)), 2)
