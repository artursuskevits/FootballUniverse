"""The player's side of the labour market: what a player without a club can realistically expect, and what he does about it.

Nobody is deleted. A free agent compares his level with the clubs that could take him (the lowest levels of his own
country's league clubs, or of the whole world if he is willing to move) and with how long he has waited. The longer he
waits and the worse his prospects, the more likely he lowers his demands: first a SEMI-PROFESSIONAL scope (he accepts
semi-professional pay, which the wage demand reflects), later an AMATEUR scope (he leaves the professional market and
plays for pleasure). An amateur who improves, or who simply keeps trying, may come back. Retirement stays an individual
decision of the existing hazard (age, time out, level, ambition): this module only moves players between scopes.

SYNTHETIC: the probabilities below are game rules, not measurements of real careers."""
from __future__ import annotations

import numpy as np

from . import dna
from .state import ACTIVE, ROLE_PLAYER, World

PRO, SEMI, AMATEUR = 0, 1, 2
SCOPE_NAMES = ("professional", "semi-professional", "amateur")


def free_rows(w: World) -> np.ndarray:
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0)
                      & (pt.col("released_day") > 0) & (pt.col("scope") < AMATEUR))[0]


def floors(w: World) -> tuple:
    """({association: level a league club of it starts to look at}, the same for any club in the world)."""
    ct = w.tables["clubs"]
    sel = np.nonzero((ct.col("alive") == 1) & (ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    if not len(sel):
        return {}, 60.0
    anchor = ct.cols["level_anchor"][sel].astype(float)
    assoc = ct.cols["assoc_id"][sel]
    out = {}
    for a in np.unique(assoc).tolist():
        out[int(a)] = float(np.percentile(anchor[assoc == a], 20))
    return out, float(np.percentile(anchor, 5))


def prospects(w: World, rows: np.ndarray, dom: dict, world_floor: float) -> np.ndarray:
    """Level above (positive) or below (negative) what the market he can reach asks for."""
    pt = w.tables["persons"]
    own = np.array([dom.get(int(a), world_floor) for a in pt.cols["nation_assoc"][rows]])
    reachable = np.minimum(own, world_floor + 12.0)
    return pt.cols["ability"][rows].astype(float) - (reachable - 6.0)


def monthly(w: World) -> None:
    """Every month: free agents who have waited too long lower their demands; amateurs may come back."""
    pt = w.tables["persons"]
    rows = free_rows(w)
    rng = w.rng.get("labour")
    dom, world_floor = floors(w)
    if len(rows):
        months = (w.calendar.today - pt.cols["released_day"][rows]) / 30.4
        gap = prospects(w, rows, dom, world_floor)
        ambition = dna.hidden_traits(w, pt.id[rows])[:, dna.HIDDEN.index("ambition")]
        urge = months / 5.0 * (1.0 + np.clip(-gap, 0, None) / 12.0) * np.clip(1.35 - ambition / 22.0, 0.5, 1.5)
        p = np.clip(0.1 * urge - 0.06, 0.0, 0.5) * (months >= 2)
        p = np.where((pt.cols["scope"][rows] == SEMI) & (months < 5), 0.0, p)
        step = rng.random(len(rows)) < p
        pt.cols["scope"][rows[step]] += 1
        w.version += 1
    back = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("scope") == AMATEUR)
                      & (pt.col("club_id") == 0))[0]
    if len(back):
        gap = prospects(w, back, dom, world_floor)
        age = (w.calendar.today - pt.cols["birth_day"][back]) / 365.25
        ambition = dna.hidden_traits(w, pt.id[back])[:, dna.HIDDEN.index("ambition")]
        p = np.where(gap > 0, 0.03, 0.004) * np.clip(ambition / 12.0, 0.3, 1.6) * (age < 31)
        again = back[rng.random(len(back)) < p]
        if len(again):
            pt.cols["scope"][again] = SEMI
            pt.cols["released_day"][again] = w.calendar.today
            w.log_event("PlayersReturnedToMarket", {"person_ids": pt.id[again]})
            w.version += 1
    from . import levels
    levels.monthly(w)


def note(w: World, key: str, n: int = 1) -> None:
    """Count what happened to the population this calendar year (new players by the code path that asked for them, calls for
    existing players, short-handed sides). Kept in ``meta["flow"]``, one line a year, for the world pages and the lab."""
    if n:
        line = w.meta.setdefault("flow", {}).setdefault(str(w.calendar.date.year), {})
        line[key] = line.get(key, 0) + int(n)


def census(w: World) -> dict:
    """How many people play on each career path just now, and how many of them have no club. An amateur without a club is not
    a jobless professional: he plays for pleasure."""
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    path = status_of(w, rows)
    unattached = pt.cols["club_id"][rows] == 0
    out = {}
    for code, name in ((PRO, "professional"), (SEMI, "semi"), (AMATEUR, "amateur")):
        out[name] = int((path == code).sum())
        out[f"unattached_{name}"] = int(((path == code) & unattached).sum())
    from . import levels
    out.update(levels.census(w))               # people by level of detail: dormant people are not counted among the active ones
    return out


def record_census(w: World) -> None:
    """One line a year for the history pages."""
    year = w.calendar.date.year
    lines = [x for x in w.meta.get("population", []) if x["year"] != year]
    w.meta["population"] = (lines + [dict(census(w), year=year)])[-200:]


def status_of(w: World, rows: np.ndarray) -> np.ndarray:
    """0 professional, 1 semi-professional, 2 amateur: from the club's division (and status) or, without a club, the scope."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["comps"]
    from . import contracts
    club = contracts.rows_of_clubs(w, pt.cols["club_id"][rows])
    tier = np.zeros(ct.n, dtype=np.int64)
    tiers = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    tier = np.array([tiers.get(int(c), 0) for c in ct.col("comp_id")], dtype=np.int64)
    at_club = np.where(tier[np.maximum(club, 0)] >= 6, AMATEUR, np.where(tier[np.maximum(club, 0)] >= 4, SEMI, PRO))
    at_club = np.where(ct.cols["amateur"][np.maximum(club, 0)] == 1, np.maximum(at_club, SEMI), at_club)
    return np.where(club >= 0, at_club, pt.cols["scope"][rows])
