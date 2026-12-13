"""What players want, what the director can promise them, what a deal really costs.

Personalities are a SIMULATION MODEL (a stable draw per person): they describe no real player's real character.
Promises live in the ``promises`` table and are checked a year later against what actually happened.
"""
from __future__ import annotations

import numpy as np

from . import contracts, dna, knowledge as K, staff
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, World

PROMISES = ("starting role", "playing time", "development plan", "continental football", "future move")
OPEN, KEPT, BROKEN = 0, 1, 2
FIRST = (1, 4, 4, 2)                                 # starters per position
NOT_KEPT_PENALTY = 0.12                              # how much a broken promise weighs in his next talk with the club
PRO_TRAINING_AGE = 23


# -------------------------------------------------------------------------------------------------------------- personality
def personality(w: World, person_id: int) -> dict:
    """What matters to this player, 0..1 each."""
    u = dna._uniform(w.seed ^ 0x9E15, np.array([person_id], dtype=np.int64), 4)[0]
    return {"money": float(u[0]), "playing_time": float(u[1]), "loyalty": float(u[2]), "home": float(u[3])}


def _position_rivals(w: World, person_row: int, club_row: int) -> int:
    """Players at the club in his position whom the club rates above him."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cid = int(ct.id[club_row])
    rows = np.nonzero((pt.col("club_id") == cid) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                      & (pt.col("position") == pt.cols["position"][person_row]))[0]
    rows = rows[rows != person_row]
    if not len(rows):
        return 0
    candidate = K.perceived(w, cid, np.array([person_row]))[0]
    return int((K.training_view(w, cid, rows) > candidate).sum())


def plays_continentally(w: World, club_id: int) -> bool:
    t = w.tables["standings"]
    intl = w.meta.get("intl")
    if not intl or not t.n:
        return False
    comps = [int(c) for c in intl.get("comp_index", {})]
    mine = t.col("club_id") == club_id
    if not mine.any():
        return False
    season = int(t.col("season")[mine].max())
    return bool(comps) and bool(np.isin(t.col("comp_id")[mine & (t.col("season") >= season - 1)], comps).any())


def preference(w: World, person_row: int, club_row: int, role: int) -> float:
    """The part of a player's view of a move that depends on who he is: competition for his place, continental football,
    loyalty to his club and closeness to home."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    who = personality(w, int(pt.id[person_row]))
    club = int(ct.id[club_row])
    out = 0.0
    if role <= 2:                                                  # a starting place is only worth something if there is one
        crowd = _position_rivals(w, person_row, club_row) - FIRST[int(pt.cols["position"][person_row])]
        out -= max(crowd + 1, 0) * 0.04 * who["playing_time"]
    cur = int(pt.cols["club_id"][person_row])
    if cur and cur != club:
        out -= 0.08 * who["loyalty"]
    nation, target = int(pt.cols["nation_assoc"][person_row]), int(ct.cols["assoc_id"][club_row])
    if nation == target:
        out += 0.10 * who["home"]
    elif at.has(nation) and at.has(target) and at.cols["confed_id"][at.row(nation)] != at.cols["confed_id"][at.row(target)]:
        out -= 0.06 * who["home"]
    return float(out)


# ----------------------------------------------------------------------------------------------------------------- promises
def credible(w: World, person_row: int, club_row: int, promise: str) -> bool:
    """A promise moves a player only if the club can plausibly keep it."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    age = float(K.ages(w, np.array([person_row]))[0])
    first = FIRST[int(pt.cols["position"][person_row])]
    rivals = _position_rivals(w, person_row, club_row)
    if promise == "starting role":
        return rivals < first
    if promise == "playing time":
        return rivals < first * 2
    if promise == "development plan":
        return age < 23 and int(ct.cols["st_youth"][club_row]) >= 8
    if promise == "continental football":
        return plays_continentally(w, int(ct.id[club_row]))
    return promise == "future move"


def promise_bonus(w: World, person_row: int, club_row: int, promises: list) -> float:
    """What credible promises are worth to him; the same promise counts once, three at most."""
    who = personality(w, int(w.tables["persons"].id[person_row]))
    worth = {"starting role": 0.08 + 0.08 * who["playing_time"], "playing time": 0.04 + 0.06 * who["playing_time"],
             "development plan": 0.08, "continental football": 0.10, "future move": 0.06 + 0.06 * (1.0 - who["loyalty"])}
    good = [p for p in dict.fromkeys(promises) if p in worth and credible(w, person_row, club_row, p)]
    return float(sum(sorted((worth[p] for p in good), reverse=True)[:3]))


def record(w: World, person_id: int, club_id: int, promises: list) -> None:
    from .ids import Kind
    t = w.tables["promises"]
    for p in dict.fromkeys(promises):
        if p in PROMISES:
            t.append(w.ids.allocate_many(Kind.RECORD, 1), person_id=person_id, club_id=club_id, kind=PROMISES.index(p),
                     made=w.calendar.today, due=w.calendar.today + 365, state=OPEN)


def broken_by(w: World, club_id: int, person_id: int) -> int:
    t = w.tables["promises"]
    if not t.n:
        return 0
    return int(((t.col("person_id") == person_id) & (t.col("club_id") == club_id) & (t.col("state") == BROKEN)).sum())


def _kept(w: World, i: int) -> bool:
    """Did the club do what it said, judged by what happened since the promise?"""
    t, mp, pt = w.tables["promises"], w.tables["mplayers"], w.tables["persons"]
    pid, cid, kind, made = (int(t.cols[k][i]) for k in ("person_id", "club_id", "kind", "made"))
    promise = PROMISES[kind]
    if promise == "continental football":
        return plays_continentally(w, cid)
    if promise == "future move":
        c = w.meta.get("career") or {}
        return str(pid) not in c.get("refused_moves", {})
    r = pt.row(pid)
    if int(pt.cols["inj_days"][r]) > 200 or int(pt.cols["loan_from"][r]) == cid:
        return True                                                  # hurt for most of it, or out on a development loan
    mine = (mp.col("person_id") == pid) & (mp.col("day") >= made) if mp.n else np.zeros(0, dtype=bool)
    mt = w.tables["matches"]
    games = int((((mt.col("home") == cid) | (mt.col("away") == cid)) & (mt.col("status") == 1) & (mt.col("day") >= made)).sum()) if mt.n else 0
    if games < 10:
        return True                                                  # too little was played to say
    share = float(mp.col("minutes")[mine].sum()) / (90.0 * games) if mp.n else 0.0
    need = {"starting role": 0.5, "playing time": 0.25, "development plan": 0.2}[promise]
    return share >= need


def check_promises(w: World) -> None:
    """Daily: judge the promises that fall due."""
    t = w.tables["promises"]
    if not t.n:
        return
    due = np.nonzero((t.col("state") == OPEN) & (t.col("due") <= w.calendar.today))[0]
    if not len(due):
        return
    from . import director as D
    pt = w.tables["persons"]
    for i in due.tolist():
        pid, cid = int(t.cols["person_id"][i]), int(t.cols["club_id"][i])
        if not pt.has(pid) or int(pt.cols["club_id"][pt.row(pid)]) != cid and int(pt.cols["loan_from"][pt.row(pid)]) != cid:
            t.cols["state"][i] = KEPT                                # he left: nothing more is owed
            continue
        ok = _kept(w, i)
        t.cols["state"][i] = KEPT if ok else BROKEN
        if ok or not D.is_user_club(w, cid):
            continue
        name = pt.str_cols["name"][pt.row(pid)]
        D.post(w, "contract", f"{name} says a promise was broken", f"Promised: {PROMISES[int(t.cols['kind'][i])]}. He will remember it when you talk again.",
               {"type": "person", "id": pid}, key=f"promise{int(t.id[i])}")
        me = staff.row_of(w, D.user_person_id(w))
        if me >= 0:
            staff.remember(w, me, "m_promise", -15)
            staff.remember(w, me, "m_owner", -5)
        w.log_event("PromiseBroken", {"person_id": pid, "club_id": cid, "promise": PROMISES[int(t.cols["kind"][i])]})


def view(w: World, club_id: int) -> list:
    t, pt = w.tables["promises"], w.tables["persons"]
    out = []
    if not t.n:
        return out
    for i in np.nonzero(t.col("club_id") == club_id)[0][::-1][:40].tolist():
        pid = int(t.cols["person_id"][i])
        out.append({"player_id": pid, "player": pt.str_cols["name"][pt.row(pid)] if pt.has(pid) else "",
                    "promise": PROMISES[int(t.cols["kind"][i])], "made": format_day(int(t.cols["made"][i])),
                    "due": format_day(int(t.cols["due"][i])), "state": ("open", "kept", "broken")[int(t.cols["state"][i])]})
    return out


# ------------------------------------------------------------------------------------------------------- consent, cost
def swap_consents(w: World, person_row: int, club_row: int) -> bool:
    """A player offered in exchange has to want the move too."""
    from . import market
    return market._attraction(w, person_row, club_row, 3) >= -0.15


def training_compensation(w: World, person_row: int, value: float) -> float:
    """SYNTHETIC: a young player who is not a professional still costs his trainers something; an older amateur is free."""
    age = float(K.ages(w, np.array([person_row]))[0])
    return value * 0.25 if age < PRO_TRAINING_AGE else 0.0


def has_future_contract(w: World, person_id: int) -> bool:
    co = w.tables["contracts"]
    return bool(co.n) and bool(((co.col("person_id") == person_id) & (co.col("state") == contracts.FUTURE)).any())


def deal_cost(fee: int, installments: int = 1, addon: int = 0, sellon: int = 0, wage: int = 0, years: int = 0, signing: int = 0,
              appearance_bonus: int = 0, option: int = 0, obligation: bool = False) -> dict:
    """The whole price of a deal. ``guaranteed`` is what will certainly be paid, ``conditional`` only if something happens."""
    parts = max(1, int(installments))
    guaranteed = int(fee) + int(wage) * int(years) + int(signing) + (int(option) if obligation else 0)
    return {"fee": int(fee), "schedule": [int(fee / parts)] * parts, "wages": int(wage) * int(years), "signing": int(signing),
            "conditional": int(addon) + int(appearance_bonus) * 30 * int(years) + (0 if obligation else int(option)),
            "sell_on_share": int(sellon), "guaranteed": guaranteed}
