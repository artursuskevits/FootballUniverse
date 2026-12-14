"""Squad planning for the sporting director: the next seasons, the transfer policy and registration.

Everything about future level is a range taken from the club's own estimate (``knowledge.py``), never from true values.
State in ``w.meta["career"]``: ``policy`` (weights of the chosen transfer policy).
"""
from __future__ import annotations

import numpy as np

from . import contracts, director as D, knowledge as K, market, registration
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, World

POS = ("GK", "DEF", "MID", "FWD")
WANT = (3, 8, 8, 5)                                  # a full first team by position
HORIZON = 4                                          # this season and three more
# what each policy likes about a player: weights of the features in ``_features``
POLICIES = {
    "balanced": {},
    "youth": {"young": 1.0, "upside": 0.5, "local": 0.3},
    "trade": {"young": 0.6, "upside": 1.0, "cheap": 0.4},
    "win_now": {"level": 1.0, "peak": 0.6},
    "moneyball": {"bargain": 1.0, "cheap": 0.5},
    "local": {"local": 1.0},
    "recovery": {"cheap": 1.0, "young": 0.2},
    "international": {"abroad": 1.0},
}
MAX_AGE = {"youth": 23, "trade": 23, "win_now": 31, "recovery": 27}


# ------------------------------------------------------------------------------------------------------------------- policy
def policy(w: World) -> dict:
    """{policy: weight}, the weights summing to 1."""
    c = D.career(w)
    p = {k: float(v) for k, v in (c or {}).get("policy", {}).items() if k in POLICIES and float(v) > 0}
    total = sum(p.values())
    return {k: v / total for k, v in p.items()} if total else {"balanced": 1.0}


def set_policy(w: World, weights: dict) -> dict:
    """One policy or a mix of several ({"youth": 2, "local": 1})."""
    bad = [k for k in weights if k not in POLICIES]
    if bad:
        raise D.DirectorError(f"unknown transfer policy: {', '.join(bad)}")
    D.career(w)["policy"] = {k: float(v) for k, v in weights.items() if float(v) > 0}
    return {"message": "Transfer policy saved."}


def max_age(w: World) -> int:
    p = policy(w)
    return int(round(sum(MAX_AGE.get(k, 27) * v for k, v in p.items())))


def _features(w: World, rows: np.ndarray) -> dict:
    """Each feature from -1 to 1, from what the club can see."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    club = D.user_club_id(w)
    crow = ct.row(club)
    est = K.estimate(w, club, rows)
    mu, pot = est["mu"], est["pot"]
    age = K.ages(w, rows)
    squad = np.nonzero((pt.col("club_id") == club) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    level = float(np.sort(K.perceived(w, club, squad))[::-1][:11].mean()) if len(squad) else 80.0
    value = market.market_value(w, rows).astype(float)
    wage = contracts.market_wage(w, mu, np.full(len(rows), crow)).astype(float)
    budget = max(float(ct.cols["transfer_budget"][crow]), 1.0)
    wages = max(float(ct.cols["wage_budget"][crow]), 1.0)
    home = K.assoc_of(w, rows) == int(ct.cols["assoc_id"][crow])
    local = pt.cols["nation_assoc"][rows] == int(ct.cols["assoc_id"][crow])
    fair = market.market_value(w, rows, mu).astype(float)         # what the club's own estimate says he is worth
    return {"young": np.clip((24.0 - age) / 6.0, -1, 1), "peak": np.clip(1.0 - np.abs(age - 27.0) / 5.0, -1, 1),
            "upside": np.clip((pot - mu) / 25.0, 0, 1), "level": np.clip((mu - level) / 15.0, -1, 1),
            "bargain": np.clip((fair - value) / np.maximum(fair, 1.0), -1, 1),
            "cheap": np.clip(1.0 - value / budget - 4.0 * wage / wages, -1, 1),
            "local": np.where(local, 1.0, -0.5), "abroad": np.where(home, -0.3, 1.0)}


def policy_fit(w: World, rows: np.ndarray) -> np.ndarray:
    """How well each player suits the chosen policy, -1 .. 1 (0 for a balanced policy)."""
    out = np.zeros(len(rows))
    p = policy(w)
    if set(p) == {"balanced"} or not len(rows):
        return out
    f = _features(w, rows)
    for name, share in p.items():
        likes = POLICIES[name]
        total = sum(likes.values())
        for feature, weight in likes.items():
            out += share * weight / total * f[feature]
    return np.clip(out, -1, 1)


def fit_label(x: float) -> str:
    return "fits the transfer policy" if x >= 0.25 else "against the transfer policy" if x <= -0.25 else ""


# ------------------------------------------------------------------------------------------------------------------ outlook
def _growth(age: np.ndarray) -> np.ndarray:
    """Share of the gap to the estimated potential closed during one season."""
    return np.select([age < 19, age < 21, age < 23, age < 25], [0.35, 0.3, 0.2, 0.1], 0.0)


def _decline(age: np.ndarray) -> np.ndarray:
    return np.select([age >= 34, age >= 32, age >= 30], [9.0, 6.0, 3.0], 0.0)


def _range(mu: float, sd: float) -> list:
    return [round(float(np.clip((mu - 1.28 * sd) / 10.0, 1, 20)), 1), round(float(np.clip((mu + 1.28 * sd) / 10.0, 1, 20)), 1)]


def outlook(w: World) -> dict:
    """The squad over the coming seasons: who is under contract, how good he may be, what wages and places come free."""
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    pt, ct, co, deals = (w.tables[k] for k in ("persons", "clubs", "contracts", "deals"))
    crow = ct.row(cid)
    today = w.calendar.today
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                      & ((pt.col("club_id") == cid) | (pt.col("loan_from") == cid)))[0]
    incoming = []
    if deals.n:
        live = np.nonzero((deals.col("stage") <= 1) & (deals.col("buyer") == cid))[0]
        incoming = [pt.row(int(p)) for p in deals.cols["person_id"][live].tolist() if pt.has(int(p))]
    est = K.estimate(w, cid, rows)
    mu, sd, pot = est["mu"].copy(), est["sd"], est["pot"]
    age = K.ages(w, rows)
    pos = pt.cols["position"][rows]
    c = pt.cols["contract"][rows] - 1
    end = np.where(c >= 0, co.cols["end"][np.maximum(c, 0)], today)
    wage = np.where(c >= 0, co.cols["wage"][np.maximum(c, 0)], 0)
    loaned_in = (pt.cols["loan_from"][rows] != 0) & (pt.cols["loan_from"][rows] != cid)
    planned = D.career(w)["planned"]
    listed = D.career(w).get("listed", {})
    rule = registration._club_rule(w, crow)
    facts = registration._facts(w, rows, crow, rule or {})
    fit = policy_fit(w, rows)
    order = np.argsort(-mu, kind="stable")
    first: set = set()
    for p, want in enumerate((1, 4, 4, 2)):
        first |= set([i for i in order.tolist() if pos[i] == p][:want])
    core = set(order[:18].tolist())
    seasons, players = [], []
    for i, r in enumerate(rows.tolist()):
        pid = str(int(pt.id[r]))
        tags = []
        if i in first:
            tags.append("key player")
        if age[i] <= 21 and pot[i] - mu[i] > 15:
            tags.append("develop")
        if planned.get(pid) == "sell" or pid in listed:
            tags.append("for sale")
        if planned.get(pid) == "loan out" or (age[i] <= 21 and i not in core):
            tags.append("loan candidate")
        if i in core and end[i] - today <= 365:
            tags.append("renew")
        if age[i] >= 32:
            tags.append("find a successor")
        players.append({"id": int(pid), "name": pt.str_cols["name"][r], "position": POS[int(pos[i])], "age": int(age[i]),
                        "wage": int(wage[i]), "contract_end": format_day(int(end[i])) if c[i] >= 0 else None,
                        "on_loan_here": bool(loaned_in[i]), "tags": tags, "fit": fit_label(float(fit[i])), "seasons": []})
    level = mu.astype(float)
    start_year = w.calendar.date.year if w.calendar.date.month >= 7 else w.calendar.date.year - 1
    for k in range(HORIZON):
        later = age + k
        if k:
            level = level + _growth(later - 1) * np.maximum(pot - level, 0) - _decline(later - 1)
        spread = np.sqrt(sd ** 2 + (K.drift_per_year_array(age) * k * 0.6) ** 2)
        under = (end - today) > 365 * k - 30 if k else np.ones(len(rows), dtype=bool)
        under &= ~(loaned_in & (k > 0))
        for i in range(len(rows)):
            players[i]["seasons"].append({"age": int(later[i]), "under_contract": bool(under[i]),
                                          "level": _range(float(level[i]), float(spread[i]))})
        senior = under & (later >= 19)
        depth = {p: int((senior & (pos == j)).sum()) for j, p in enumerate(POS)}
        needs = [p for j, p in enumerate(POS) if depth[p] < WANT[j]]
        foreign = int((senior & facts["foreign"]).sum())
        hg = int((senior & ((facts["homegrown"] == registration.HOMEGROWN_CLUB) | (facts["homegrown"] == registration.HOMEGROWN_ASSOC))).sum())
        unknown = int((senior & (facts["homegrown"] == registration.HOMEGROWN_UNKNOWN)).sum())
        seasons.append({"season": f"{start_year + k}/{(start_year + k + 1) % 100:02d}", "players": int(under.sum()),
                        "wages": int(wage[under].sum()), "freed_wages": int(wage[~under].sum()), "depth": depth,
                        "needs": needs, "ageing": int((senior & (later >= 31)).sum()), "foreigners": foreign,
                        "homegrown": hg, "homegrown_unknown": unknown})
    return {"seasons": seasons, "players": players, "want": dict(zip(POS, WANT)), "policy": policy(w),
            "wage_budget": int(ct.cols["wage_budget"][crow]),
            "incoming": [{"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "position": POS[int(pt.cols["position"][r])]}
                         for r in incoming]}


# ------------------------------------------------------------------------------------------------------------- registration
def registration_view(w: World, pid: int) -> dict:
    """Could the club register this player today, and what is not known."""
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    if not pt.has(pid):
        raise D.DirectorError("no such player")
    r, crow = pt.row(pid), ct.row(cid)
    aid = int(ct.cols["assoc_id"][crow])
    code = str(at.str_cols["code"][at.row(aid)]) if at.has(aid) else ""
    about = registration.describe(w, code)
    rule = registration._club_rule(w, crow)
    squad = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == cid))[0]
    can = registration.may_join(w, r, crow, {cid: squad})
    hg = int(registration.homegrown_level(w, np.array([r]), crow)[0])
    problems, unknown, places = [], [], None
    if rule:
        facts = registration._facts(w, np.append(squad, r), crow, rule)
        listed = np.append(~pt.cols["unlisted"][squad].astype(bool), False)
        lst, fr = rule.get("list"), rule.get("foreigners")
        if lst and lst.get("max") is not None:
            used = int((listed & ~facts["exempt"]).sum())
            places = {"used": used, "max": int(lst["max"]), "needs_one": not bool(facts["exempt"][-1])}
            if places["needs_one"] and used >= places["max"]:
                problems.append("the registration list is full")
        if fr and facts["foreign"][-1] and int((listed & facts["foreign"]).sum()) >= fr["max"]:
            problems.append("the limit on foreign players is reached")
        if not registration._permit_ok(w, r, crow, rule):
            problems.append("he would not get a work permit")
    if not can and not problems:
        problems.append("registration rules would not allow it")
    if about["status"] != "VERIFIED":
        unknown.append("the rules of this country are not fully confirmed")
    if hg == registration.HOMEGROWN_UNKNOWN:
        unknown.append("where he trained as a youth is not on record")
    return {"can_register": bool(can), "rule_status": about["status"], "problems": problems, "unknown": unknown,
            "homegrown": {registration.HOMEGROWN_CLUB: "trained at this club", registration.HOMEGROWN_ASSOC: "trained in this country",
                          registration.HOMEGROWN_UNKNOWN: "unknown"}.get(hg, "not homegrown"),
            "basis": registration.homegrown_basis(w, r, crow), "places": places}
