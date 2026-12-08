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
# used only when a division on the engine default is too large to play everyone twice inside its season window
CROWDED = {"key": "engine-default:single-round-robin", "name": "Single round robin",
           "origin": "engine default for a division too large for a double round robin (SYNTHETIC)",
           "stages": [{"id": "league", "type": "league", "legs": 1}]}
TYPES = ("league", "knockout", "aggregate")
CARRY = ("none", "full", "points", "half_points")
SEEDINGS = ("table", "reseed", "random", "pots")
# ranking criteria (higher is better after the sign each one implies); h2h_* are computed on a mini-table of the tied clubs
CRITERIA = {"points", "goal_difference", "goals_for", "fewer_goals_against", "wins", "away_goals_for", "away_wins",
            "points_per_game", "fewer_losses", "h2h_points", "h2h_goal_difference", "h2h_goals_for", "h2h_away_goals_for",
            "h2h_wins", "lots", "id_placeholder",
            # league phase of a Swiss model (UEFA 2024-): the record of the opponents met, and the club coefficient
            "opp_points", "opp_goal_difference", "opp_goals_for", "club_coefficient"}
H2H = {"h2h_points", "h2h_goal_difference", "h2h_goals_for", "h2h_away_goals_for", "h2h_wins"}
# engine default = the pre-B order (club id as a stable, labelled placeholder for the unknown final criterion)
DEFAULT_TIEBREAK = ("points", "goal_difference", "goals_for", "id_placeholder")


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
            st["entrants"] = ent = {"parts": ent["parts"]} if "parts" in ent else {"parts": [ent]}
            for part in ent["parts"]:
                _check_part(s, sid, part, ids)
        if t in ("league", "aggregate"):
            pts = st.setdefault("points", [3, 1, 0])
            if len(pts) != 3 or any(not isinstance(x, int) or x < 0 for x in pts) or not pts[0] > pts[1] >= pts[2]:
                raise FormatError(f"stage {sid}: points must be [win, draw, loss] integers with win > draw >= loss")
            tb = st.setdefault("tiebreak", list(DEFAULT_TIEBREAK))
            bad = [c for c in tb if c not in CRITERIA]
            if bad or not tb or tb[0] != "points":
                raise FormatError(f"stage {sid}: tiebreak must start with 'points' and use {sorted(CRITERIA)}; bad: {bad}")
            st.setdefault("h2h_reapply", False)
            if t == "aggregate" and set(tb) & H2H:
                raise FormatError(f"stage {sid}: head-to-head is not available on an aggregate table (no matches of its own)")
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
        if t == "knockout":
            st.setdefault("legs", 1)
            st.setdefault("final_legs", 1)
            st.setdefault("seeding", "table")
            st.setdefault("replay", False)
            st.setdefault("extra_time", True)
            st.setdefault("penalties", True)
            st.setdefault("neutral_final", False)
            st.setdefault("rounds", 0)                 # 0 = play to a single winner; k = stop after k rounds (play-in, qualifying)
            st.setdefault("avoid_same_group", False)   # first-round draw constraint (clubs from one group of the source table)
            if st["legs"] not in (1, 2) or st["final_legs"] not in (1, 2) or st["seeding"] not in SEEDINGS:
                raise FormatError(f"stage {sid}: legs/final_legs 1 or 2, seeding one of {SEEDINGS}")
            if st["replay"] and st["legs"] != 1:
                raise FormatError(f"stage {sid}: replays only for single-match ties")
            if not st["penalties"] and not st["replay"]:
                raise FormatError(f"stage {sid}: a knockout needs penalties or replays to always produce a winner")
        ids.add(sid)
    s["stages"] = stages
    out = s.setdefault("outcome", {})
    if "order" not in out:
        last_league = [x for x in stages if x["type"] in ("league", "aggregate")]
        if last_league:
            out["order"] = [[last_league[-1]["id"], 1, 10 ** 6]]
        else:                                   # knockout-only (play-offs): the last knockout decides, no table order
            out["order"] = []
            out.setdefault("champion", stages[-1]["id"])
    for seg in out["order"]:
        if seg[0] not in ids or stage(s, seg[0])["type"] == "knockout":
            raise FormatError(f"outcome.order must name league/aggregate stages ({seg[0]})")
    if out.get("champion") and out["champion"] not in ids:
        raise FormatError("outcome.champion names an unknown stage")
    for name, z in (out.get("zones") or {}).items():
        _check_zone(s, name, z, ids)
    s.setdefault("origin", "unspecified")
    return s


def _check_part(s, sid, part, ids) -> None:
    if "from" in part:
        if part["from"] not in ids or len(part.get("pos", [])) != 2 or part["pos"][0] < 1 or part["pos"][1] < part["pos"][0]:
            raise FormatError(f"stage {sid}: entrant part {{from: earlier stage, pos: [a, b]}} expected")
        if stage(s, part["from"])["type"] == "knockout":
            raise FormatError(f"stage {sid}: a table part must name a league/aggregate stage; use winners_of/losers_of for knockouts")
    elif "seed" in part:
        if len(part["seed"]) != 2 or part["seed"][0] < 1 or part["seed"][1] < part["seed"][0]:
            raise FormatError(f"stage {sid}: seed part needs [a, b] (positions in the supplied participant list)")
    elif "winners_of" in part or "losers_of" in part:
        src = part.get("winners_of") or part.get("losers_of")
        if src not in ids or stage(s, src)["type"] != "knockout":
            raise FormatError(f"stage {sid}: winners_of/losers_of must name an earlier knockout stage")
    else:
        raise FormatError(f"stage {sid}: unknown entrant part {part}")


ZONE_KEYS = ("table", "order", "winner_of", "runner_up_of")


def _check_zone(s, name, z, ids) -> None:
    """A zone names a set of clubs decided by the season: {table: stage, pos|from_bottom: [a, b]}, {order: pos|from_bottom},
    {winner_of: knockout stage}, {runner_up_of: knockout stage}. Zones are data for promotion, relegation and qualification."""
    if "table" in z:
        if z["table"] not in ids or stage(s, z["table"])["type"] == "knockout":
            raise FormatError(f"zone {name}: table must be a league/aggregate stage")
    elif "winner_of" in z or "runner_up_of" in z:
        src = z.get("winner_of") or z.get("runner_up_of")
        if src not in ids or stage(s, src)["type"] != "knockout":
            raise FormatError(f"zone {name}: winner_of/runner_up_of must name a knockout stage")
    elif "order" not in z:
        raise FormatError(f"zone {name}: needs one of {ZONE_KEYS}")
    if ("table" in z or "order" in z) and not (("pos" in z) ^ ("from_bottom" in z)):
        raise FormatError(f"zone {name}: give pos [a, b] or from_bottom [a, b]")


def stage(spec: dict, sid: str) -> dict:
    return next(x for x in spec["stages"] if x["id"] == sid)


def stage_index(spec: dict, sid: str) -> int:
    return next(i for i, x in enumerate(spec["stages"]) if x["id"] == sid)


def ko_field(n: int) -> tuple:
    """(bracket size P = next power of two, rounds to a single winner, byes) for a knockout field of n."""
    k = max(1, int(np.ceil(np.log2(max(n, 2)))))
    return 2 ** k, k, 2 ** k - n


def ko_rounds_played(n: int, st: dict) -> int:
    P, k, _ = ko_field(n)
    return min(st.get("rounds") or k, k)


def ko_survivors(n: int, st: dict) -> int:
    P, k, _ = ko_field(n)
    return P >> ko_rounds_played(n, st)


def ko_last_round_losers(n: int, st: dict) -> int:
    P, k, byes = ko_field(n)
    r = ko_rounds_played(n, st)
    ties = P >> r
    return ties - byes if r == 1 else ties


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
            n = 0
            for part in e["parts"]:
                if "from" in part:
                    src = stage(spec, part["from"])
                    a, b = part["pos"]
                    if part.get("per_group") and src["type"] != "league":
                        raise FormatError(f"stage {st['id']}: per_group needs a league source")
                    if part.get("group") and (src["type"] != "league" or not 1 <= part["group"] <= src["groups"]):
                        raise FormatError(f"stage {st['id']}: group {part['group']} does not exist in {part['from']}")
                    grouped = part.get("per_group") or part.get("group")
                    per = -(-out[part["from"]] // src["groups"]) if grouped else out[part["from"]]
                    if b > per and b < 10 ** 6:
                        raise FormatError(f"stage {st['id']}: positions {a}-{b} but {part['from']} has only {per} per table")
                    b = min(b, per)
                    n += (b - a + 1) * (src["groups"] if part.get("per_group") else 1)    # "group": k = one group only
                elif "seed" in part:
                    a, b = part["seed"]
                    n += max(0, min(b, n_members) - a + 1)
                elif "winners_of" in part:
                    n += ko_survivors(out[part["winners_of"]], stage(spec, part["winners_of"]))
                else:
                    n += ko_last_round_losers(out[part["losers_of"]], stage(spec, part["losers_of"]))
        if st["type"] == "league" and n < 2 * st["groups"]:
            raise FormatError(f"stage {st['id']}: {n} clubs cannot form {st['groups']} groups of at least 2")
        if st["type"] == "knockout" and n < 2:
            raise FormatError(f"stage {st['id']}: knockout needs at least 2 entrants")
        out[st["id"]] = n
    return out


def dependencies(st: dict) -> list:
    """Stage ids whose results a stage needs before it can start."""
    e = st["entrants"]
    deps = []
    if st["type"] == "aggregate":
        deps = list(st["of"])
    elif e != "members":
        for part in e["parts"]:
            if "seed" not in part:
                deps.append(part.get("from") or part.get("winners_of") or part.get("losers_of"))
    if (st.get("carry") or {}).get("mode", "none") != "none":
        deps.append(st["carry"]["from"])
    return deps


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
    _, k, _ = ko_field(n)
    out = []
    for r in range(ko_rounds_played(n, st)):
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
