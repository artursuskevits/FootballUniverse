"""Can this club get this player? One answer for scouting, the automatic department and the screens.

Built from what a club can know: the public value, the wage the player would ask (public information and temperament), the
contract, the club's own money and the registration rules. It estimates, it does not negotiate: the seller may ask more.
Looking at a player the club cannot afford is never forbidden; it is only said plainly.
"""
from __future__ import annotations

import numpy as np

from . import contracts, market
from .state import World

AFFORDABLE, INSTALMENTS, TOO_DEAR, UNLIKELY, BLOCKED = 0, 1, 2, 3, 4
STATUS = ("affordable", "affordable in instalments", "beyond our means", "unlikely to come", "cannot be registered")
FEE_MARKUP = 1.25          # what a seller usually asks over the public value
CONTRACT_YEARS = 3
SIGNING_SHARE = 0.2        # signing-on money of a free player, share of a year's wage
STEP_DOWN = 25.0           # reputation points: further down than this and he is unlikely to come
CRISIS_NO_FEES = 2         # a club in a crisis this deep does not pay fees


def money(w: World, club_id: int) -> dict:
    """What the club has to spend: transfer budget, room left in the wage budget, and whether it may pay fees at all."""
    ct, co = w.tables["clubs"], w.tables["contracts"]
    crow = ct.row(club_id)
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == club_id)
    bill = float(co.col("wage")[act].sum())
    crisis = int(ct.cols["crisis"][crow])
    budget = 0.0 if crisis >= CRISIS_NO_FEES else max(float(ct.cols["transfer_budget"][crow]), 0.0)
    return {"budget": budget, "wage_room": max(float(ct.cols["wage_budget"][crow]) * 1.05 - bill, 0.0), "crisis": crisis}


def assess(w: World, club_id: int, rows: np.ndarray, registration: bool = False) -> dict:
    """Arrays in the order of ``rows``: ``fee``, ``wage``, ``total`` (fee, signing money and wages of a contract), ``status``.

    Registration is checked player by player, so ask for it only for a short list."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    rows = np.asarray(rows, dtype=np.int64)
    n = len(rows)
    crow = ct.row(club_id)
    have = money(w, club_id)
    c = pt.cols["contract"][rows] - 1
    left = np.where(c >= 0, co.cols["end"][np.maximum(c, 0)] - w.calendar.today, 0) if co.n else np.zeros(n)
    free = (pt.cols["club_id"][rows] == 0) | ((c >= 0) & (left < 183))     # no fee: a free agent or a pre-contract
    fee = np.where(free, 0.0, market.market_value(w, rows) * FEE_MARKUP) if n else np.zeros(0)
    wage = contracts.demand(w, rows, np.full(n, crow)) if n else np.zeros(0)
    signing = np.where(free, wage * SIGNING_SHARE, 0.0)
    status = np.full(n, AFFORDABLE, dtype=np.int8)
    status[fee > have["budget"]] = INSTALMENTS                    # up to three payments; the first must fit the budget
    status[(fee > 3.0 * have["budget"]) | (wage > have["wage_room"])] = TOO_DEAR
    cur = contracts.rows_of_clubs(w, pt.cols["club_id"][rows])
    here = np.where(cur >= 0, ct.cols["reputation"][np.maximum(cur, 0)], 0.0)
    status[(status < TOO_DEAR) & (here - ct.cols["reputation"][crow] > STEP_DOWN)] = UNLIKELY
    if registration and n:
        from . import academy
        _, squads = academy._club_players(w)
        for i in np.nonzero(status < TOO_DEAR)[0].tolist():
            if not market.may_register(w, int(rows[i]), crow, squads):
                status[i] = BLOCKED
    return {"fee": fee, "wage": wage, "total": fee + signing + wage * CONTRACT_YEARS, "status": status, "free": free}


def within_reach(w: World, club_id: int, rows: np.ndarray) -> np.ndarray:
    """Which of these players the club could go for today (money and willingness; registration is not checked)."""
    return assess(w, club_id, rows)["status"] <= INSTALMENTS
