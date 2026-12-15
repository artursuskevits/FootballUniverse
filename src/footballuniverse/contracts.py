"""Contracts of players and managers: a separate record with history. A contract says who pays whom and until when;
``persons.club_id`` says which team a player is with (they differ for a loaned player); registration in a competition is a
third thing (``market.may_register``).

Wages and terms of existing players are ESTIMATES (no source gives them): the club's wage budget shared by level. Terms
agreed inside the simulation are marked ``origin`` = 1.
"""
from __future__ import annotations

import numpy as np

from . import dna, finance, knowledge, owners
from .ids import Kind
from . import staff as staff_module
from .state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, STAFF_MANAGER, World

ACTIVE_C, EXPIRED, TERMINATED, REPLACED, FUTURE = 0, 1, 2, 3, 4
YOUTH, PRO, STAFF = 1, 2, 3
OPENING_FILL = 0.78      # opening contracts use about three quarters of the wage budget: the rest is the room a club has to sign and renew (a budget is a ceiling, not the bill)
ROLES = {0: "-", 1: "key player", 2: "first team", 3: "rotation", 4: "backup", 5: "youth"}
ESTIMATED, AGREED = 0, 1


def reference_wage(ability) -> np.ndarray:
    """Yearly wage a player of this level asks in a rich league (euros)."""
    return 60_000.0 * np.exp((np.asarray(ability, dtype=np.float64) - 100.0) * 0.064)


def market_wage(w: World, ability, club_rows) -> np.ndarray:
    """What this club would normally pay for this level. The pay scale of a club is tied to what it can afford: its wage budget
    shared over its squad by level (``refresh_wage_scale``), the same structure the opening contracts have, so that re-pricing a
    whole squad at market wages gives the budget, never more. (Before 2026-12-09 the scale was an unnormalised 1.15 x average
    wage: every renewal and transfer re-priced a player 30-120% above his old contract and wage bills ran away from revenue.)"""
    ct = w.tables["clubs"]
    anchor = ct.cols["level_anchor"][club_rows].astype(np.float64)
    unit = ct.cols["wage_unit"][club_rows]
    typical = ct.cols["wage_budget"][club_rows] / np.maximum(ct.cols["squad_target"][club_rows], 18)
    scale = np.where(unit > 0, unit, 1.15 * typical)
    return np.maximum(600.0, scale * np.exp((np.asarray(ability, dtype=np.float64) - anchor) * 0.05))


def refresh_wage_scale(w: World) -> None:
    """Monthly: each club's pay for a player at its level, so that its squad at those wages costs 92% of its wage budget."""
    ct, pt = w.tables["clubs"], w.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0) & (pt.col("loan_from") == 0))[0]
    club = rows_of_clubs(w, pt.cols["club_id"][rows])
    ok = club >= 0
    rows, club = rows[ok], club[ok]
    age = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    weight = np.exp((pt.cols["ability"][rows].astype(np.float64) - ct.cols["level_anchor"][club]) * 0.05)         * np.where(age < 18, 0.08, np.where(age < 21, 0.5, 1.0))
    total = np.bincount(club, weights=weight, minlength=ct.n)[:ct.n]
    ct.cols["wage_unit"][:ct.n] = np.where(total > 0, ct.cols["wage_budget"][:ct.n] * OPENING_FILL / np.maximum(total, 1e-9), 0.0)   # the pay scale at which a normal squad costs OPENING_FILL of the budget


AMATEUR_PLAYER, SEMI_PROFESSIONAL, PROFESSIONAL = 0, 1, 2
STATUS_NAMES = ("amateur", "semi-professional", "professional")


def status_of(w: World, person_rows: np.ndarray) -> np.ndarray:
    """Whether a player lives from football, by his wage against the income of the country that pays it: under a twelfth of
    it he is an amateur who gets expenses, under half of it he needs another job (SYNTHETIC thresholds; no register of real
    playing statuses is available)."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    c = pt.cols["contract"][person_rows] - 1
    if not co.n:
        return np.full(len(person_rows), PROFESSIONAL, dtype=np.int8)
    have = c >= 0
    wage = np.where(have, co.cols["wage"][np.maximum(c, 0)], 0).astype(float)
    club = rows_of_clubs(w, pt.cols["club_id"][person_rows])
    income = np.where(club >= 0, finance.price_level(w, np.maximum(club, 0)), 15_000.0)
    out = np.where(wage >= 0.5 * income, PROFESSIONAL, np.where(wage >= income / 12.0, SEMI_PROFESSIONAL, AMATEUR_PLAYER))
    lost = (club >= 0) & (ct.cols["amateur"][np.maximum(club, 0)] == 1)          # a club that lost professional status
    return np.where(lost, np.minimum(out, SEMI_PROFESSIONAL), out).astype(np.int8)


def current(w: World, person_row: int) -> int:
    """Row of the person's contract, -1 without one."""
    return int(w.tables["persons"].cols["contract"][person_row]) - 1


def sign(w: World, person_rows, club_rows, wage, years, role, kind=PRO, signing=0, origin=AGREED, clause=0, option=0) -> np.ndarray:
    """New contracts (the previous one of each person is closed as replaced). Returns the contract rows."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    p = np.atleast_1d(np.asarray(person_rows, dtype=np.int64))
    n = len(p)
    if not n:
        return p
    full = lambda v, d: np.broadcast_to(np.asarray(v), (n,)).astype(d)  # noqa: E731
    old = pt.cols["contract"][p] - 1
    old = old[old >= 0]
    old = old[co.cols["state"][old] == ACTIVE_C]
    co.cols["state"][old] = REPLACED
    co.cols["ended"][old] = w.calendar.today
    clubs = full(club_rows, np.int64)
    years = full(years, np.int64)
    wage = np.rint(full(wage, np.float64)).astype(np.int64)
    co.append(w.ids.allocate_many(Kind.RECORD, n), person_id=pt.id[p], club_id=ct.id[clubs], start=np.full(n, w.calendar.today),
              end=_end_day(w, clubs, years), wage=wage, role=full(role, np.int8), kind=full(kind, np.int8),
              appearance_bonus=wage // 400,
              signing=full(signing, np.int64), clause=full(clause, np.int64), option=full(option, np.int8),
              origin=full(origin, np.int8), state=np.zeros(n, dtype=np.int8))
    rows = np.arange(co.n - n, co.n)
    pt.cols["contract"][p] = rows + 1
    return rows


def _end_day(w: World, club_rows: np.ndarray, years: np.ndarray) -> np.ndarray:
    """Contracts run to the day before a season of the club's country starts."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    from .calendar import ymd_to_day
    today, date = w.calendar.today, w.calendar.date
    month = np.array([int(at.cols["start_month"][at.row(int(a))]) or 7 if a and at.has(int(a)) else 7
                      for a in ct.cols["assoc_id"][club_rows]])
    first = {m: ymd_to_day(date.year + (1 if ymd_to_day(date.year, m, 1) <= today + 90 else 0), m, 1) for m in set(month.tolist())}
    return np.array([first[int(m)] + 365 * (int(y) - 1) - 1 for m, y in zip(month, years)], dtype=np.int64)


def end(w: World, rows: np.ndarray, state: int) -> None:
    """Close contract rows; the persons keep nothing active."""
    co, pt = w.tables["contracts"], w.tables["persons"]
    rows = rows[co.cols["state"][rows] == ACTIVE_C]
    co.cols["state"][rows] = state
    co.cols["ended"][rows] = w.calendar.today
    for r in rows.tolist():
        p = pt.row(int(co.cols["person_id"][r]))
        if pt.cols["contract"][p] == r + 1:
            pt.cols["contract"][p] = 0


def compensation(w: World, person_rows: np.ndarray) -> None:
    """Termination by the club: it pays part of what was left."""
    co, pt, ct = w.tables["contracts"], w.tables["persons"], w.tables["clubs"]
    rows = pt.cols["contract"][person_rows] - 1
    rows = rows[rows >= 0]
    if not len(rows):
        return
    left = np.clip((co.cols["end"][rows] - w.calendar.today) / 365.25, 0, 2.0)
    clubs = np.array([ct.row(int(c)) for c in co.cols["club_id"][rows]], dtype=np.int64)
    keep = ct.cols["owner"][clubs] > 0
    cash = np.clip(ct.cols["balance"][clubs], 0, None)
    pay = np.minimum(co.cols["wage"][rows] * left * 0.35, cash * 0.1)      # settled by agreement
    finance.post(w, clubs[keep], "signing bonuses and compensation", -pay[keep], ref=co.cols["person_id"][rows][keep])
    end(w, rows, TERMINATED)


def terminate_club(w: World, club_rows: np.ndarray) -> None:
    """Bankruptcy: the most expensive third of the contracts end without compensation."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    from . import academy
    for r in club_rows.tolist():
        rows = np.nonzero((pt.col("club_id") == ct.id[r]) & (pt.col("status") == ACTIVE) & (pt.col("contract") > 0))[0]
        if not len(rows):
            continue
        wage = co.cols["wage"][pt.cols["contract"][rows] - 1]
        gone = rows[np.argsort(-wage, kind="stable")][:max(0, min(len(rows) // 3, len(rows) - 16))]
        end(w, pt.cols["contract"][gone] - 1, TERMINATED)
        academy.release(w, gone)


def cut_to_budget(w: World, club_row: int, annual_budget: float) -> None:
    """Insolvency: contracts of the least value for their wage end without compensation until the wage bill fits."""
    from . import academy, market
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    rows = np.nonzero((pt.col("club_id") == ct.id[club_row]) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                      & (pt.col("contract") > 0) & (pt.col("loan_from") == 0))[0]
    if len(rows) <= 16:
        return
    cs = pt.cols["contract"][rows] - 1
    wage = co.cols["wage"][cs].astype(float)
    if wage.sum() <= annual_budget:
        return
    order = np.argsort(-(wage / np.maximum(market.market_value(w, rows), 1.0)), kind="stable")
    left = wage.sum() - np.cumsum(wage[order])                        # the bill after each contract is ended
    fits = np.nonzero(left <= annual_budget)[0]
    k = int(np.clip((fits[0] + 1) if len(fits) else len(rows), 1, len(rows) - 16))
    gone = rows[order][:k]
    end(w, pt.cols["contract"][gone] - 1, TERMINATED)
    academy.release(w, gone, compensate=False)


def _club_row_map(ct) -> tuple:
    order = np.argsort(ct.ids(), kind="stable")
    return ct.ids()[order], order


def rows_of_clubs(w: World, club_ids: np.ndarray) -> np.ndarray:
    """Club rows of many ids (-1 unknown)."""
    ct = w.tables["clubs"]
    if not ct.n:
        return np.full(len(club_ids), -1)
    keys, order = _club_row_map(ct)
    i = np.minimum(np.searchsorted(keys, club_ids), len(keys) - 1)
    return np.where(keys[i] == club_ids, order[i], -1)


def cover(w: World) -> None:
    """Everybody with a club and no contract gets one: opening squads (estimated), academy players, emergency signings."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    player = (pt.col("role") == ROLE_PLAYER) | ((pt.col("role") == ROLE_STAFF) & np.isin(pt.col("staff_role"), tuple(staff_module.SHARE)))
    need = np.nonzero(player & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0) & (pt.col("contract") == 0))[0]
    if not len(need):
        return
    clubs = rows_of_clubs(w, pt.cols["club_id"][need])
    org = ct.cols["org_id"][clubs]
    payer = np.where(org != 0, rows_of_clubs(w, org), clubs)          # reserve teams are paid by the organisation
    ok = (payer >= 0) & (ct.cols["owner"][np.maximum(payer, 0)] > 0)
    need, payer = need[ok], payer[ok]
    if not len(need):
        return
    rng = w.rng.get("contracts")
    n = len(need)
    opening = w.tables["contracts"].n == 0
    age = (w.calendar.today - pt.cols["birth_day"][need]) / 365.25
    staff = pt.cols["role"][need] == ROLE_STAFF
    ability = pt.cols["ability"][need].astype(np.float64)
    if opening:                                                      # the wage budget shared by level inside each squad
        anchor = ct.cols["level_anchor"][payer]
        weight = np.where(staff, 0.0, np.exp((ability - anchor) * 0.05) * np.where(age < 18, 0.08, np.where(age < 21, 0.5, 1.0)))
        total = np.bincount(payer, weights=weight, minlength=ct.n)
        wage = ct.cols["wage_budget"][payer] * OPENING_FILL * weight / np.maximum(total[payer], 1e-9)
        years = rng.choice([1, 2, 3, 4, 5], n, p=[0.34, 0.30, 0.2, 0.11, 0.05])
    else:
        wage = market_wage(w, ability, payer) * np.where(age < 18, 0.08, np.where(age < 21, 0.4, 0.85))
        years = np.where(age < 21, rng.integers(2, 4, n), rng.integers(1, 3, n))
    if not opening:
        # an emergency or academy contract is paid from what the club's wage budget still has: a club already at its limit
        # offers the lowest terms (a quarter of the usual wage at the least), not the market rate
        live = np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0) & (pt.col("contract") > 0)
                          & (pt.col("loan_from") == 0))[0]
        crow = rows_of_clubs(w, pt.cols["club_id"][live])
        bill = np.bincount(crow[crow >= 0], w.tables["contracts"].cols["wage"][pt.cols["contract"][live][crow >= 0] - 1].astype(float), minlength=ct.n)
        room = np.maximum(ct.cols["wage_budget"][:ct.n] - bill, 0.0)
        asked = np.bincount(payer[~staff], wage[~staff], minlength=ct.n)
        factor = np.clip(room / np.maximum(asked, 1.0), 0.25, 1.0)
        wage = np.where(staff, wage, wage * factor[payer])
    share = np.array([staff_module.SHARE.get(int(r), 0.015) for r in pt.cols["staff_role"][need]])
    wage = np.where(staff, np.maximum(ct.cols["revenue"][payer] * share, 600.0), np.maximum(wage, 600.0))
    kind = np.where(staff, STAFF, np.where(age < 18, YOUTH, PRO))
    role = np.where(staff, 0, np.where(age < 19, 5, np.clip(np.rint(2.5 - (ability - ct.cols["level_anchor"][payer]) / 10.0), 1, 4)))
    sign(w, need, payer, wage, years, role, kind=kind, origin=ESTIMATED)
    if opening:
        refresh_wage_scale(w)       # or every wage asked before the first month-end would be priced on a rough fallback


def monthly_wages(w: World) -> None:
    """Pay every active contract. A loan moves part of the wage to the borrowing club."""
    co, pt = w.tables["contracts"], w.tables["persons"]
    act = np.nonzero(co.col("state") == ACTIVE_C)[0]
    if not len(act):
        return
    ct = w.tables["clubs"]
    wage = co.cols["wage"][act] / 12.0
    payer = rows_of_clubs(w, co.cols["club_id"][act])
    share = co.cols["loan_share"][act] / 100.0
    host = rows_of_clubs(w, co.cols["loan_to"][act])
    total = np.zeros(ct.n)
    np.add.at(total, payer, wage * np.where(host >= 0, 1.0 - share, 1.0))
    np.add.at(total, host[host >= 0], (wage * share)[host >= 0])
    rows = np.nonzero((total > 0) & (ct.col("owner") > 0))[0]
    finance.post(w, rows, "player wages", -total[rows])
    # appearance bonuses for the month's football
    minutes = pt.col("min_month")
    p = np.array([pt.row(int(i)) for i in co.cols["person_id"][act]], dtype=np.int64)
    bonus = np.zeros(ct.n)
    np.add.at(bonus, payer, co.cols["appearance_bonus"][act] * np.floor(minutes[p] / 90.0))
    rows = np.nonzero((bonus > 0) & (ct.col("owner") > 0))[0]
    finance.post(w, rows, "performance bonuses", -bonus[rows])


SELF_SD = 4.0                    # how far a player's opinion of himself strays from what the public sees
INTEREST_STEP, INTEREST_MAX = 0.03, 0.12


def self_level(w: World, person_rows: np.ndarray) -> np.ndarray:
    """How good a player thinks he is: what the public sees of him (reports, results, minutes, the club he plays for) moved
    by a stable streak of self-belief of his own. Never his true level: a wage demand can be probed again and again, so
    whatever it is built on can be read back."""
    pt = w.tables["persons"]
    noise = getattr(w, "_self_belief", None)          # a person's streak never changes: drawn once, never saved
    if noise is None or len(noise) < pt.n:
        done = 0 if noise is None else len(noise)
        u = dna._uniform(w.seed ^ 0x5E1F, pt.id[np.arange(done, pt.n)], 2)
        fresh = SELF_SD * dna._normal(u[:, 0], u[:, 1])
        noise = w._self_belief = fresh if noise is None else np.concatenate([noise, fresh])
    return knowledge.public(w, person_rows)[0] + noise[person_rows]


def _interest(w: World, person_rows: np.ndarray) -> np.ndarray:
    """How much more a player asks because several clubs are talking about him at once."""
    from . import market
    deals = w.tables["deals"]
    if not deals.n:
        return np.ones(len(person_rows))
    live = deals.col("person_id")[deals.col("stage") <= market.TERMS]
    ids, count = np.unique(live, return_counts=True)
    if not len(ids):
        return np.ones(len(person_rows))
    pid = w.tables["persons"].id[person_rows]
    at = np.minimum(np.searchsorted(ids, pid), len(ids) - 1)
    others = np.where(ids[at] == pid, count[at] - 1, 0)
    return 1.0 + np.clip(others * INTEREST_STEP, 0.0, INTEREST_MAX)


def demand(w: World, person_rows: np.ndarray, club_rows) -> np.ndarray:
    """What a player asks of this club: the club's usual pay for the level he believes he has, more for the ambitious and the
    sought-after, less the longer a free agent has waited. Built from public information and personality only."""
    pt = w.tables["persons"]
    ability = self_level(w, person_rows)
    greed = 1.0 + (dna.hidden_traits(w, pt.id[person_rows])[:, dna.HIDDEN.index("ambition")] - 11.0) / 50.0
    base = market_wage(w, ability, club_rows)
    rows = pt.cols["contract"][person_rows] - 1
    paid = np.where(rows >= 0, w.tables["contracts"].cols["wage"][np.maximum(rows, 0)], 0)
    age = (w.calendar.today - pt.cols["birth_day"][person_rows]) / 365.25
    base = np.maximum(base, paid * np.where(age < 24, 1.04, 1.0))               # nobody asks for more than he earns once he has peaked
    out = (pt.cols["club_id"][person_rows] == 0) & (pt.cols["released_day"][person_rows] > 0)
    months = np.where(out, (w.calendar.today - pt.cols["released_day"][person_rows]) / 30.4, 0.0)
    semi = np.where(pt.cols["scope"][person_rows] >= 1, 0.45, 1.0)               # he has accepted semi-professional pay
    from . import migration
    return base * greed * semi * migration.reluctance(w, person_rows, club_rows) * _interest(w, person_rows) * np.where(out, np.clip(0.92 ** (months / 2.0), 0.3, 1.0), 1.0)


def _youth_side_keeps(w: World, p: np.ndarray, club: np.ndarray, age: np.ndarray, score: np.ndarray, staying: np.ndarray) -> np.ndarray:
    """A club that runs a youth side (a capable academy) keeps the boys the side needs: it compares a scholar with his peers,
    not with its first team (a 16-year-old is 25 points below a first-team anchor and nobody would ever keep him). Until v0.5
    a boy of the academy was let go at the end of his first contract unless he already played at the level of the first team:
    a quarter of each cohort was without a club a year later and the club's youth side lost its players. The boys kept are
    the best of those whose contract ends, up to the pool a side needs (``youth.MIN_POOL``) counting the boys who stay."""
    from . import academy, youth
    out = np.zeros(len(p), dtype=bool)
    boys = np.nonzero(age < 19.0)[0]
    if not len(boys) or w.meta.get("youth") is False:
        return out
    ct, pt = w.tables["clubs"], w.tables["persons"]
    uniq = np.unique(club[boys])
    capable = np.zeros(ct.n, dtype=bool)
    capable[uniq] = academy.intake_scale(w, uniq) >= youth.CAPACITY
    all_age = (w.calendar.today - pt.col("birth_day")) / 365.25
    young_stay = np.zeros(ct.n, dtype=np.int64)
    here = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0) & (all_age < 19.0)
    rows = np.nonzero(here)[0]
    due_rows = set(p.tolist())
    stay = np.array([r for r in rows.tolist() if r not in due_rows], dtype=np.int64)
    if len(stay):
        cr = rows_of_clubs(w, pt.cols["club_id"][stay])
        np.add.at(young_stay, cr[cr >= 0], 1)
    need = np.maximum(youth.MIN_POOL - young_stay, 0)
    order = boys[np.lexsort((-score[boys], club[boys]))]
    start = np.searchsorted(club[order], club[order], "left")
    rank = np.arange(len(order)) - start
    keep = capable[club[order]] & (rank < need[club[order]])
    out[order[keep]] = True
    return out


def renewals(w: World) -> None:
    """Monthly: contracts with half a year left. The club decides whom it wants to keep and what it can pay; the player
    may refuse (and then leaves when the contract ends, or signs elsewhere first)."""
    co, pt, ct = w.tables["contracts"], w.tables["persons"], w.tables["clubs"]
    today = w.calendar.today
    due = np.nonzero((co.col("state") == ACTIVE_C) & (co.col("end") > today) & (co.col("end") <= today + 183)
                     & (co.col("talks") == 0) & (co.col("kind") != STAFF) & (co.col("loan_to") == 0))[0]
    if not len(due):
        return
    rng = w.rng.get("contracts")
    p = np.array([pt.row(int(i)) for i in co.cols["person_id"][due]], dtype=np.int64)
    club = rows_of_clubs(w, co.cols["club_id"][due])
    from . import director
    ok = (pt.cols["status"][p] == ACTIVE) & (club >= 0)
    if director.active(w):                                       # the user's director renews (or not) the players of his own club
        ok &= co.cols["club_id"][due] != director.user_club_id(w)
    due, p, club = due[ok], p[ok], club[ok]
    co.cols["talks"][due] = 1
    age = (today - pt.cols["birth_day"][p]) / 365.25
    seen = pt.cols["ability"][p].astype(float)                   # the club's own view of its players (knowledge.training_view), not the truth
    for c in np.unique(club).tolist():
        sel = np.nonzero(club == c)[0]
        seen[sel] = knowledge.training_view(w, int(ct.id[c]), p[sel])
    level = seen - ct.cols["level_anchor"][club]
    score = level + np.where(age < 23, 14.0, 0.0) - np.clip(age - 31, 0, None) * 3.0 + rng.normal(0, 5.0, len(due))
    wanted = score > -8.0
    # a club does not let its squad run empty: the best of the leaving are offered terms while places are open
    expiring = np.bincount(club, minlength=ct.n)
    size = np.zeros(ct.n, dtype=np.int64)
    sizes = np.bincount(rows_of_clubs(w, pt.col("club_id")[(pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                                                            & (pt.col("club_id") != 0)]), minlength=ct.n)
    size[:] = sizes[:ct.n]
    places = np.maximum(ct.cols["squad_target"] [:ct.n] - 1 - (size - expiring), 0)
    order = np.lexsort((-score, club))
    start = np.searchsorted(club[order], club[order], "left")
    rank = np.empty(len(due), dtype=np.int64)
    rank[order] = np.arange(len(due)) - start
    wanted |= (rank < places[club]) & (score > -25.0)
    wanted |= _youth_side_keeps(w, p, club, age, score, size - expiring)
    ask = demand(w, p, club)
    wage_bill = np.zeros(ct.n)
    act = co.col("state") == ACTIVE_C
    np.add.at(wage_bill, rows_of_clubs(w, co.col("club_id")[act]), co.col("wage")[act])
    # one club renewing several players in the same month: each raise comes out of the room the earlier ones left
    old = co.cols["wage"][due].astype(float)
    offer = np.empty(len(due))
    raised = np.zeros(ct.n)
    for i in np.lexsort((-score, club)).tolist():
        c = int(club[i])
        room = float(ct.cols["wage_budget"][c]) - wage_bill[c] - raised[c] + old[i]
        offer[i] = min(ask[i] * 1.02, max(room, old[i] * 0.9))
        if wanted[i]:
            raised[c] += offer[i] - old[i]
    ambition = dna.hidden_traits(w, pt.id[p])[:, dna.HIDDEN.index("ambition")]
    outgrown = np.clip(level / 25.0, 0.0, 0.6) * ambition / 20.0
    accept = rng.random(len(due)) < np.clip((offer / np.maximum(ask, 1.0) - 0.75) * 3.0, 0.0, 0.97) - outgrown
    yes = wanted & accept
    if yes.any():
        years = np.where(age[yes] >= 33, 1, np.where(age[yes] >= 29, 2, rng.integers(2, 5, int(yes.sum()))))
        role = np.clip(np.rint(2.5 - level[yes] / 10.0), 1, 4)
        stars = level[yes] > 8
        sign(w, p[yes], club[yes], offer[yes], years, role, kind=np.where(age[yes] < 18, YOUTH, PRO),
             signing=np.zeros(int(yes.sum())), clause=np.where(stars, offer[yes] * 25, 0), option=(age[yes] < 24).astype(int))
        for i, r, v in zip(pt.id[p[yes]].tolist(), ct.id[club[yes]].tolist(), offer[yes].tolist()):
            w.log_event("ContractRenewed", {"person_id": i, "club_id": r, "wage": int(v)})
    for i, r in zip(pt.id[p[wanted & ~accept]].tolist(), ct.id[club[wanted & ~accept]].tolist()):
        w.log_event("ContractRefused", {"person_id": i, "club_id": r})


def expire(w: World) -> None:
    """Contracts past their end: an option may extend them, an agreed future contract takes over, otherwise the player
    is free."""
    co, pt, ct = w.tables["contracts"], w.tables["persons"], w.tables["clubs"]
    today = w.calendar.today
    over = np.nonzero((co.col("state") == ACTIVE_C) & (co.col("end") < today))[0]
    if not len(over):
        return
    from . import academy
    rng = w.rng.get("contracts")
    p = np.array([pt.row(int(i)) for i in co.cols["person_id"][over]], dtype=np.int64)
    active = pt.cols["status"][p] == ACTIVE
    end(w, over[~active], EXPIRED)
    over, p = over[active], p[active]
    option = (co.cols["option"][over] > 0) & (rng.random(len(over)) < 0.6) & (co.cols["loan_to"][over] == 0)
    co.cols["end"][over[option]] += 365 * co.cols["option"][over[option]].astype(np.int64)
    co.cols["option"][over[option]] = 0
    me = int((w.meta.get("career") or {}).get("person_id", 0)) if (w.meta.get("career") or {}).get("active") else 0
    staff = ~option & (co.cols["kind"][over] == STAFF) & (co.cols["person_id"][over] != me)       # the user's own contract is decided by his owner (relations.contract_daily)
    co.cols["end"][over[staff]] += 365
    rest = over[~option & ~staff]
    if not len(rest):
        return
    future = {int(co.cols["person_id"][r]): r for r in np.nonzero(co.col("state") == FUTURE)[0].tolist()}
    free = []
    for r in rest.tolist():
        pid = int(co.cols["person_id"][r])
        row = pt.row(pid)
        end(w, np.array([r]), EXPIRED)
        nxt = future.get(pid)
        if nxt is not None:
            co.cols["state"][nxt] = ACTIVE_C
            pt.cols["contract"][row] = nxt + 1
            old, new = int(pt.cols["club_id"][row]), int(co.cols["club_id"][nxt])
            pt.cols["club_id"][row] = new
            pt.cols["released_day"][row] = 0
            from . import market
            market.record(w, pid, old, new, market.PRE_CONTRACT, 0)
        else:
            free.append(row)
    if free:
        academy.release(w, np.array(free, dtype=np.int64))


def close_inactive(w: World) -> None:
    """Retired players and people without a club hold no active contract."""
    co, pt = w.tables["contracts"], w.tables["persons"]
    holders = np.nonzero(pt.col("contract") > 0)[0]
    gone = holders[(pt.cols["status"][holders] != ACTIVE) | (pt.cols["club_id"][holders] == 0)]
    if len(gone):
        end(w, pt.cols["contract"][gone] - 1, TERMINATED)
        pt.cols["contract"][gone] = 0


def compact(w: World) -> None:
    """Yearly: contracts closed more than two years ago move to the archive."""
    from . import archive
    co, pt = w.tables["contracts"], w.tables["persons"]
    old = np.isin(co.col("state"), (EXPIRED, TERMINATED, REPLACED)) & (co.col("ended") < w.calendar.today - 730)
    if not old.any():
        return
    archive.add(w, "contracts", int(co.col("start")[old].min()), int(co.col("ended")[old].max()),
                {"id": co.ids()[old], **{k: co.col(k)[old] for k in co.cols}})
    archive._drop(co, old)
    pt.cols["contract"][:pt.n] = 0
    act = np.nonzero(co.col("state") == ACTIVE_C)[0]
    pt.cols["contract"][[pt.row(int(i)) for i in co.cols["person_id"][act]]] = act + 1


def history(w: World, person_id: int):
    from . import archive
    return archive.view(w, "contracts", where=lambda c: c["person_id"] == person_id)


def check(w: World) -> list:
    co, pt = w.tables["contracts"], w.tables["persons"]
    out = []
    if not co.n:
        return out
    act = np.nonzero(co.col("state") == ACTIVE_C)[0]
    ids = co.col("person_id")[act]
    if len(np.unique(ids)) != len(ids):
        out.append("contracts: a person holds two active contracts")
    if len(np.unique(co.col("person_id")[co.col("state") == FUTURE])) != int((co.col("state") == FUTURE).sum()):
        out.append("contracts: two future contracts for one person")
    if np.any(co.col("wage")[act] < 0):
        out.append("contracts: negative wage")
    holders = np.nonzero(pt.col("contract") > 0)[0]
    if np.any(co.col("person_id")[pt.col("contract")[holders] - 1] != pt.ids()[holders]):
        out.append("contracts: person points to someone else's contract")
    return out
