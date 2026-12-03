"""Competition formats as DATA (subphase B of the Universal Competition Engine).

A competition season is a list of *stages* connected by entrant rules. There is ONE engine; no country has its own code.

Stage types
* ``league``   - round robin. ``legs`` = matches per pair (1, 2, 3, 4 ...); ``groups`` = parallel groups (separate tables);
                 ``inter_group_legs`` = matches between clubs of DIFFERENT groups (conference systems: unequal number of
                 matches between participants); ``group_draw`` = ``snake`` (seeded by the previous ranking) | ``random``.
                 ``carry`` = take the record of an earlier stage: ``full`` (points, goals, games), ``points``,
                 ``half_points`` (rounding ``up``/``down``) or ``none``.
* ``knockout`` - ties drawn from a ranking: ``seeding`` = ``table`` (1 v N, 2 v N-1, fixed bracket) | ``reseed`` (best
                 remaining v worst remaining every round) | ``random``; ``legs`` (1 or 2) and ``final_legs``; a single
                 match is hosted by the better seed unless ``neutral_final``; ``replay`` = a drawn single match is replayed
                 (the replay goes to extra time and penalties); ``extra_time``/``penalties``. Field must be a power of two.
* ``aggregate`` - a table without matches: the sum of earlier league stages (annual table of Apertura + Clausura).

Entrants: ``"members"`` (the clubs registered in the competition this season) or
``{"from": <stage>, "pos": [a, b], "per_group": bool}`` (positions a..b of that stage's table, of every group if per_group).
Stages with the same ``phase`` run in parallel on the same calendar slots (Championship and Relegation groups); the
default phase is "after the previous stage".

``outcome.order`` composes the season's final ranking (used for titles, promotion/relegation and international places):
``[[stage, a, b], ...]``. ``outcome.champion`` names the stage that decides the title (a knockout winner, or a table top);
the champion is placed first and the rest keep the composed order. Default: the last league stage's table.

Engine default (no format assigned): a single double round robin, labelled ``engine default`` - NOT a regulation.
Points are 3/1/0 for every format at the moment (a different scheme is rejected by validation, not ignored).
"""
from __future__ import annotations

import copy
import json

import numpy as np


def round_robin(n: int) -> list:
    """Circle method. Returns a list of (k,2) int arrays (home_idx, away_idx), n-1 rounds (n even) or n rounds (odd)."""
    m = n + (n & 1)
    arr = np.arange(m)
    rounds = []
    for r in range(m - 1):
        a, b = arr[: m // 2], arr[::-1][: m // 2]
        pairs = np.stack([a, b], axis=1)
        if r % 2 == 1:
            pairs = pairs[:, ::-1]
        rounds.append(pairs[(pairs < n).all(axis=1)])
        arr = np.concatenate([arr[:1], arr[-1:], arr[1:-1]])
    return rounds


def league_rounds(n: int, double: bool = True) -> list:
    r = round_robin(n)
    return r + [p[:, ::-1] for p in r] if double else r


DEFAULT_KEY = "engine-default:double-round-robin"
DEFAULT = {"key": DEFAULT_KEY, "name": "Double round robin", "origin": "engine default (format not taken from a regulation)",
           "stages": [{"id": "league", "type": "league", "legs": 2}]}
TYPES = ("league", "knockout", "aggregate")
CARRY = ("none", "full", "points", "half_points")


class FormatError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------------- validation
def normalise(spec: dict) -> dict:
    """Fill defaults (phase numbers, entrants) and return a new dict. Raises FormatError on an invalid spec."""
    s = copy.deepcopy(spec)
    if not s.get("key"):
        raise FormatError("format needs a unique 'key'")
    stages = s.get("stages") or []
    if not stages:
        raise FormatError("format has no stages")
    ids, phase = set(), 0
    for i, st in enumerate(stages):
        sid = st.get("id")
        if not sid or sid in ids:
            raise FormatError(f"stage {i}: missing or duplicate id")
        t = st.get("type")
        if t not in TYPES:
            raise FormatError(f"stage {sid}: unknown type {t!r}")
        if "parallel_with" in st:
            other = next((x for x in stages[:i] if x["id"] == st["parallel_with"]), None)
            if other is None:
                raise FormatError(f"stage {sid}: parallel_with must name an earlier stage")
            st["phase"] = other["phase"]
        else:
            phase = max([x["phase"] for x in stages[:i]], default=-1) + 1 if t != "aggregate" else phase
            st["phase"] = phase
        ent = st.setdefault("entrants", "members" if i == 0 else None)
        if t == "aggregate":
            if not st.get("of") or any(o not in ids for o in st["of"]):
                raise FormatError(f"stage {sid}: aggregate 'of' must list earlier stages")
            st["entrants"] = {"union": list(st["of"])}
        elif ent is None:
            raise FormatError(f"stage {sid}: entrants required")
        elif ent != "members":
            if ent.get("from") not in ids or len(ent.get("pos", [])) != 2 or ent["pos"][0] < 1 or ent["pos"][1] < ent["pos"][0]:
                raise FormatError(f"stage {sid}: entrants must be 'members' or {{from: earlier stage, pos: [a, b]}}")
            if stage(s, ent["from"])["type"] == "knockout":
                raise FormatError(f"stage {sid}: entrants can only be taken from a league or aggregate table")
        if t == "league":
            st.setdefault("legs", 2)
            st.setdefault("groups", 1)
            st.setdefault("inter_group_legs", 0)
            st.setdefault("group_draw", "snake")
            if st["legs"] < 1 or st["groups"] < 1 or not 0 <= st["inter_group_legs"] <= st["legs"]:
                raise FormatError(f"stage {sid}: need legs >= 1, groups >= 1, 0 <= inter_group_legs <= legs")
            if st["inter_group_legs"] and st["groups"] < 2:
                raise FormatError(f"stage {sid}: inter_group_legs needs groups >= 2")
            c = st.setdefault("carry", {"mode": "none"})
            if c.get("mode") not in CARRY or (c["mode"] != "none" and c.get("from") not in ids):
                raise FormatError(f"stage {sid}: carry mode must be one of {CARRY} with 'from' an earlier stage")
            c.setdefault("rounding", "up")
            if st.get("points", [3, 1, 0]) != [3, 1, 0]:
                raise FormatError(f"stage {sid}: only 3/1/0 points are supported by the engine at the moment")
        if t == "knockout":
            st.setdefault("legs", 1)
            st.setdefault("final_legs", 1)
            st.setdefault("seeding", "table")
            st.setdefault("replay", False)
            st.setdefault("extra_time", True)
            st.setdefault("penalties", True)
            st.setdefault("neutral_final", False)
            if st["legs"] not in (1, 2) or st["final_legs"] not in (1, 2) or st["seeding"] not in ("table", "reseed", "random"):
                raise FormatError(f"stage {sid}: legs/final_legs 1 or 2, seeding table|reseed|random")
            if st["replay"] and st["legs"] != 1:
                raise FormatError(f"stage {sid}: replays only for single-match ties")
            if not st["penalties"] and not st["replay"]:
                raise FormatError(f"stage {sid}: a knockout needs penalties or replays to always produce a winner")
        ids.add(sid)
    s["stages"] = stages
    out = s.setdefault("outcome", {})
    if "order" not in out:
        last_league = [x for x in stages if x["type"] in ("league", "aggregate")]
        if not last_league:
            raise FormatError("outcome.order is required when the format has no league stage")
        out["order"] = [[last_league[-1]["id"], 1, 10 ** 6]]
    for seg in out["order"]:
        if seg[0] not in ids or stage(s, seg[0])["type"] == "knockout":
            raise FormatError(f"outcome.order must name league/aggregate stages ({seg[0]})")
    if out.get("champion") and out["champion"] not in ids:
        raise FormatError("outcome.champion names an unknown stage")
    s.setdefault("origin", "unspecified")
    return s


def stage(spec: dict, sid: str) -> dict:
    return next(x for x in spec["stages"] if x["id"] == sid)


def stage_index(spec: dict, sid: str) -> int:
    return next(i for i, x in enumerate(spec["stages"]) if x["id"] == sid)


def sizes(spec: dict, n_members: int) -> dict:
    """Number of entrants of every stage for ``n_members`` registered clubs. Raises FormatError on impossible ranges."""
    out: dict = {}
    for st in spec["stages"]:
        e = st["entrants"]
        if e == "members":
            n = n_members
        elif "union" in e:
            n = max(out[x] for x in e["union"])
        else:
            src = stage(spec, e["from"])
            a, b = e["pos"]
            per = out[e["from"]] if src["type"] != "league" else -(-out[e["from"]] // src["groups"]) if e.get("per_group") else out[e["from"]]
            if e.get("per_group") and src["type"] != "league":
                raise FormatError(f"stage {st['id']}: per_group needs a league source")
            if b > per and b < 10 ** 6:
                raise FormatError(f"stage {st['id']}: positions {a}-{b} but {e['from']} has only {per} per table")
            b = min(b, per)
            n = (b - a + 1) * (src["groups"] if e.get("per_group") else 1)
        if st["type"] == "league" and n < 2 * st["groups"]:
            raise FormatError(f"stage {st['id']}: {n} clubs cannot form {st['groups']} groups of at least 2")
        if st["type"] == "knockout" and (n < 2 or n & (n - 1)):
            raise FormatError(f"stage {st['id']}: knockout field {n} is not a power of two")
        out[st["id"]] = n
    return out


# --------------------------------------------------------------------------------------------------------- pairings
def group_sizes(n: int, groups: int) -> list:
    base, extra = divmod(n, groups)
    return [base + (1 if g < extra else 0) for g in range(groups)]


def league_schedule(n: int, legs: int = 2, groups: int = 1, inter_group_legs: int = 0, gs: list | None = None) -> tuple:
    """Rounds for a league stage of ``n`` clubs (club index 0..n-1; group g = the indices of the g-th block of
    ``group_sizes``). Returns (rounds: list of (k,2) arrays, group of each index). Every round is a perfect matching
    (a club plays at most once). Intra-group pairs meet ``legs`` times, inter-group pairs ``inter_group_legs`` times."""
    gs = list(gs) if gs is not None else group_sizes(n, groups)
    grp = np.repeat(np.arange(groups), gs)
    starts = np.concatenate([[0], np.cumsum(gs)[:-1]])
    rounds: list = []
    # inter-group legs: full round robin over everybody (each pair once per leg), mirrored on odd legs
    full = round_robin(n) if inter_group_legs else []
    for k in range(inter_group_legs):
        rounds += [p if k % 2 == 0 else p[:, ::-1] for p in full]
    # remaining intra-group legs: groups play their own round robins in parallel
    intra = legs - inter_group_legs
    if intra:
        per = [round_robin(m) for m in gs]
        R = max(len(p) for p in per)
        for k in range(intra):
            leg_k = k + inter_group_legs
            for r in range(R):
                parts = [p[r] + s for p, s in zip(per, starts) if r < len(p) and len(p[r])]
                pr = np.concatenate(parts) if parts else np.zeros((0, 2), dtype=np.int64)
                rounds.append(pr if leg_k % 2 == 0 else pr[:, ::-1])
    return [r for r in rounds if len(r)], grp


def league_rounds_count(n: int, st: dict) -> int:
    return len(league_schedule(n, st["legs"], st["groups"], st["inter_group_legs"])[0])


def knockout_rounds(n: int, st: dict) -> list:
    """Calendar slots needed per knockout round: legs (+1 reserved slot for a replay when replays are allowed)."""
    k = int(np.log2(n))
    out = []
    for r in range(k):
        legs = st["final_legs"] if r == k - 1 else st["legs"]
        out.append(legs + (1 if st["replay"] else 0))
    return out


def phase_rounds(spec: dict, n_members: int) -> list:
    """Calendar slots needed by every phase (parallel stages share slots: the phase needs the max of its stages)."""
    sz = sizes(spec, n_members)
    need: dict = {}
    for st in spec["stages"]:
        if st["type"] == "aggregate":
            continue
        r = league_rounds_count(sz[st["id"]], st) if st["type"] == "league" else sum(knockout_rounds(sz[st["id"]], st))
        need[st["phase"]] = max(need.get(st["phase"], 0), r)
    return [need[p] for p in sorted(need)]


def assign_groups(ranked_clubs: np.ndarray, groups: int, mode: str, rng) -> tuple:
    """Returns (order, group sizes): block g of the order is group g. ``ranked_clubs`` is strongest first.
    snake: 1->A, 2->B, ..., G->last, G+1->last, ... (balanced pots); random: uniform."""
    n = len(ranked_clubs)
    if groups == 1:
        return ranked_clubs[rng.permutation(n)], [n]
    if mode == "random":
        perm = ranked_clubs[rng.permutation(n)]
        gs = group_sizes(n, groups)
    else:
        slots = []
        for i in range(n):
            row, col = divmod(i, groups)
            slots.append(col if row % 2 == 0 else groups - 1 - col)
        slots = np.array(slots)
        perm = np.concatenate([ranked_clubs[slots == g] for g in range(groups)])
        gs = [int((slots == g).sum()) for g in range(groups)]
    # inside each group the schedule position is random (home/away pattern does not follow the seed)
    out, k = [], 0
    for m in gs:
        blk = perm[k:k + m]
        out.append(blk[rng.permutation(m)])
        k += m
    return np.concatenate(out), gs


def spec_hash(spec: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]
