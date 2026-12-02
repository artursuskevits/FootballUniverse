"""Deterministic synthetic global football world (211 associations, 6 confederations).

No network, no legacy data. Output: dict of numpy arrays (structure-of-arrays).
"""
from __future__ import annotations

import numpy as np

from common import (CONF_COUNTS, N_ATTR, POS_PATTERN, ROLE_PROFILE, SMAX, W)

START_YEAR = 2026


def circle_schedule(club_ids: np.ndarray):
    """Double round robin by circle method. Returns list of (H, A) arrays per round (2*(n-1) rounds)."""
    n = len(club_ids)
    ids = list(club_ids)
    rounds = []
    for r in range(n - 1):
        h, a = [], []
        for i in range(n // 2):
            x, y = ids[i], ids[n - 1 - i]
            if i == 0 and r % 2 == 1:
                x, y = y, x
            h.append(x)
            a.append(y)
        rounds.append((np.array(h, np.int32), np.array(a, np.int32)))
        ids = [ids[0]] + [ids[-1]] + ids[1:-1]
    second = [(a, h) for (h, a) in rounds]
    return rounds + second


def compute_ca(att: np.ndarray, posg: np.ndarray) -> np.ndarray:
    """Ability at the player's own position group on a ~0-100 scale (chunked)."""
    out = np.empty(len(att), dtype=np.float32)
    step = 200_000
    for i in range(0, len(att), step):
        m = att[i:i + step].astype(np.float32) @ W.T  # [n,4]
        out[i:i + step] = m[np.arange(len(m)), posg[i:i + step]] * 5.0
    return out


def make_world(n_players: int, seed: int = 12345) -> dict:
    rng = np.random.default_rng(seed)
    A = 211
    conf = np.repeat(np.arange(6), CONF_COUNTS).astype(np.uint8)
    base = np.array([1.5, 0.0, 0.3, 0.0, 1.2, -1.5])
    score = base[conf] + rng.normal(0, 1.0, A)
    order = np.argsort(-score)
    strength = np.empty(A, dtype=np.float32)
    strength[order] = 100.0 * (np.arange(1, A + 1) ** -0.30)  # 100 .. ~20

    n_clubs_target = max(n_players // 25, A * 6)
    w = strength.astype(np.float64) ** 1.5 * rng.lognormal(0, 0.35, A)
    w /= w.sum()
    c_a = 6 + np.floor((n_clubs_target - A * 6) * w).astype(int)
    c_a += c_a % 2

    club_assoc, club_league, club_tier, club_rep = [], [], [], []
    league_assoc, league_tier, league_clubs = [], [], []
    for a in range(A):
        n = int(c_a[a])
        L = max(1, -(-n // 22))
        base_sz = 2 * (n // L // 2)
        sizes = [base_sz] * L
        r = n - sum(sizes)
        i = 0
        while r > 0:
            sizes[i % L] += 2
            r -= 2
            i += 1
        for tier, sz in enumerate(sizes):
            lid = len(league_assoc)
            league_assoc.append(a)
            league_tier.append(tier)
            first = len(club_assoc)
            for k in range(sz):
                club_assoc.append(a)
                club_league.append(lid)
                club_tier.append(tier)
                rep = strength[a] * (0.8 ** tier) * (1.15 - 0.30 * k / sz) + rng.normal(0, 3)
                club_rep.append(min(100.0, max(5.0, rep)))
            league_clubs.append(np.arange(first, first + sz, dtype=np.int32))
    C = len(club_assoc)
    club_assoc = np.array(club_assoc, np.uint8)
    club_league = np.array(club_league, np.int32)
    club_tier = np.array(club_tier, np.uint8)
    club_rep = np.array(club_rep, np.float32)

    # squad sizes summing exactly to n_players
    mean = n_players / C
    sizes = np.clip(np.round(mean + rng.normal(0, 1.5, C)), 16, 40).astype(int)
    diff = n_players - int(sizes.sum())
    while diff != 0:
        step = 1 if diff > 0 else -1
        cand = np.nonzero((sizes + step >= 16) & (sizes + step <= 40))[0]
        take = rng.choice(cand, size=min(abs(diff), len(cand)), replace=False)
        sizes[take] += step
        diff -= step * len(take)
    N = n_players
    club = np.repeat(np.arange(C, dtype=np.int32), sizes)
    slot = np.arange(N) - np.repeat(np.cumsum(sizes) - sizes, sizes)
    posg = POS_PATTERN[slot % len(POS_PATTERN)].astype(np.uint8)
    rep_p = club_rep[club]
    ab = np.clip(rng.normal(15 + 0.62 * rep_p, 7.0), 5, 95).astype(np.float32)
    age = np.clip(np.round(rng.normal(25.5, 4.5, N)), 16, 40).astype(np.uint8)
    gap = rng.gamma(2.0, 6.0, N) * np.clip((24 - age.astype(np.float32)) / 8.0, 0, 1)
    pa = np.clip(ab + gap, ab, 100).astype(np.uint8)
    prof = ROLE_PROFILE[posg]  # [N,43]
    att = np.empty((N, N_ATTR), dtype=np.uint8)
    step = 200_000
    for i in range(0, N, step):
        sl = slice(i, i + step)
        v = 2.0 + (ab[sl, None] / 100.0) * 14.0 * (0.45 + 0.55 * prof[sl]) + rng.normal(0, 1.3, (len(prof[sl]), N_ATTR))
        att[sl] = np.clip(np.round(v), 1, 20).astype(np.uint8)
    ca = compute_ca(att, posg)
    nat_home = club_assoc[club]
    foreign = rng.random(N) > 0.85
    nat = np.where(foreign, rng.choice(A, size=N, p=w), nat_home).astype(np.uint8)
    contract_end = (START_YEAR + rng.integers(0, 5, N)).astype(np.uint16)
    wage = ((ab / 100.0) ** 2 * 4.0e6 * (0.3 + rep_p / 100.0)).astype(np.float32)
    value = (wage * rng.uniform(8, 20, N)).astype(np.float32)
    prone = rng.integers(1, 21, N).astype(np.uint8)
    pers = rng.integers(1, 21, (N, 8)).astype(np.uint8)  # hidden personality block

    # fixtures: per round, concat all leagues
    per_league = [circle_schedule(lc) for lc in league_clubs]
    max_rounds = max(len(s) for s in per_league)
    sched_h, sched_a = [], []
    for r in range(max_rounds):
        hs = [s[r][0] for s in per_league if r < len(s)]
        as_ = [s[r][1] for s in per_league if r < len(s)]
        sched_h.append(np.concatenate(hs))
        sched_a.append(np.concatenate(as_))

    fin = (club_rep.astype(np.float64) ** 2 * 3.0e4).astype(np.float64)
    return {
        "n_assoc": A, "n_clubs": C, "n_leagues": len(league_assoc),
        "assoc_conf": conf, "assoc_strength": strength,
        "club_assoc": club_assoc, "club_league": club_league, "club_tier": club_tier, "club_rep": club_rep,
        "club_fin": fin, "club_target": sizes.astype(np.int32),
        "league_assoc": np.array(league_assoc, np.int32), "league_tier": np.array(league_tier, np.uint8),
        "sched_h": sched_h, "sched_a": sched_a,
        "pid": np.arange(N, dtype=np.int64), "club": club, "age": age, "posg": posg, "att": att, "pa": pa, "ca": ca,
        "nat": nat, "contract_end": contract_end, "wage": wage, "value": value, "prone": prone,
        "fatigue": np.zeros(N, np.float32), "inj": np.zeros(N, np.uint8),
        "minutes": np.zeros(N, np.uint16), "apps": np.zeros(N, np.uint8), "goals": np.zeros(N, np.uint8),
        "pers": pers, "year": START_YEAR, "next_pid": N,
    }


if __name__ == "__main__":
    import sys, time
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30000
    t = time.perf_counter()
    w = make_world(n)
    print(n, "players", w["n_clubs"], "clubs", w["n_leagues"], "leagues", w["n_assoc"], "assoc",
          f"{time.perf_counter()-t:.1f}s", "weeks", len(w["sched_h"]))
