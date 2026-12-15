"""Domain invariants and world-health metrics. ``check_invariants`` returns a list of violation strings (empty = OK)."""
from __future__ import annotations

import numpy as np

from .calendar import age_years
from .ids import Kind, kinds_of, seq_of
from .state import ACTIVE, DORMANT, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, ROLE_STAFF, STAFF_MANAGER, World


def check_invariants(w: World) -> list:
    v: list = []
    pt, ct = w.tables["persons"], w.tables["clubs"]
    for t in w.tables.values():
        ids = t.ids()
        if len(np.unique(ids)) != len(ids):
            v.append(f"{t.name}: duplicate ids")
        if len(ids) and not np.all(kinds_of(ids) == int(t.kind)):
            v.append(f"{t.name}: id of wrong kind")
        if len(ids):
            nxt = w.ids.next_seq(t.kind)
            if int((ids & ((1 << 48) - 1)).max()) >= nxt:
                v.append(f"{t.name}: id at/above allocator counter (reuse risk)")
        for k, lst in t.str_cols.items():
            if len(lst) != t.n:
                v.append(f"{t.name}.{k}: string column length {len(lst)} != {t.n}")
        if t.indexed and len(t._row) != t.n:
            v.append(f"{t.name}: row index size mismatch")
    if pt.n:
        st, club = pt.col("status"), pt.col("club_id")
        if np.any((st != ACTIVE) & (st != RETIRED) & (st != DORMANT)):
            v.append("persons: invalid status")
        if np.any((st == DORMANT) & ((club != 0) | (pt.col("contract") != 0) | (pt.col("role") != ROLE_PLAYER))):
            v.append("persons: a dormant person must be a player without a club or a contract")
        if np.any((st == DORMANT) & (pt.col("dormant_since") <= 0)):
            v.append("persons: dormant without dormant_since")
        if np.any((st == RETIRED) & (club != 0)):
            v.append("persons: retired person still attached to a club")
        if np.any((st == RETIRED) & (pt.col("retired_day") <= 0)):
            v.append("persons: retired without retired_day")
        if np.any((st == RETIRED) & (pt.col("retired_day") > w.calendar.today)):
            v.append("persons: retired in the future")
        ab, po = pt.col("ability"), pt.col("potential")
        if np.any((ab < 1) | (ab > 200)):
            v.append("persons: ability out of range")
        att = np.unique(club[club != 0])
        known = ct.ids()
        missing = att[~np.isin(att, known)]
        if len(missing):
            v.append(f"persons: {len(missing)} club references to unknown clubs")
        if np.any(pt.col("birth_day") > w.calendar.today):
            v.append("persons: born in the future")
    if pt.n:
        role, st, club, sr = pt.col("role"), pt.col("status"), pt.col("club_id"), pt.col("staff_role")
        if np.any(role > ROLE_FORMER_PLAYER):
            v.append("persons: invalid role")
        if np.any((role == ROLE_STAFF) & (sr == 0)):
            v.append("persons: staff without staff_role")
        if np.any((role != ROLE_STAFF) & (sr != 0)):
            v.append("persons: staff_role set on non-staff")
        if np.any((role == ROLE_FORMER_PLAYER) & (st != RETIRED)):
            v.append("persons: former player must be retired")
        nopos = int(((role == ROLE_PLAYER) & (pt.col("position") > 3)).sum())
        if nopos:                                            # 2026-12-04: unmapped legacy codes (CB, ST ...) left real players without one
            v.append(f"persons: {nopos} players without a playing position")
        from . import staff
        if not staff.enabled(w) and np.any((role == ROLE_STAFF) & (st == ACTIVE) & (club == 0) & (sr == STAFF_MANAGER)):
            v.append("persons: active manager without club")       # with the staff market on, a manager may be between jobs
        v.extend(staff.check(w))
        mg = (role == ROLE_STAFF) & (st == ACTIVE) & (sr == STAFF_MANAGER) & (club != 0)
        mc = club[mg]
        if len(np.unique(mc)) != len(mc):
            v.append("clubs: more than one active manager")
    from .competition_checks import check_competition_consistency
    v.extend(check_competition_consistency(w))
    from . import contracts, finance, market
    v.extend(finance.check(w) + contracts.check(w) + market.check(w))
    if w.events.last_seq < 0:
        v.append("events: negative sequence")
    return v


def health_metrics(w: World) -> dict:
    """Metrics that show whether the world is actually healthy, not merely that the population is constant.
    Player and staff populations are measured separately (different lifecycles)."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    role, status = pt.col("role"), pt.col("status")
    act = np.nonzero((status == ACTIVE) & (role == ROLE_PLAYER))[0]
    sact = np.nonzero((status == ACTIVE) & (role == ROLE_STAFF))[0]
    m = {"day": w.calendar.today, "persons_total": pt.n, "active": int(len(act)),
         "retired": int((role == ROLE_FORMER_PLAYER).sum()), "staff_active": int(len(sact)),
         "staff_retired": int(((role == ROLE_STAFF) & (status == RETIRED)).sum()),
         "clubs_alive": int((ct.col("alive") == 1).sum())}
    if len(act):
        age = age_years(pt.col("birth_day")[act], w.calendar.today)
        ab = pt.col("ability")[act].astype(np.float64)
        m.update(mean_age=float(age.mean()), age_std=float(age.std()), max_age=int(age.max()),
                 mean_ability=float(ab.mean()), ability_std=float(ab.std()),
                 share_over_35=float((age >= 35).mean()), share_under_20=float((age < 20).mean()))
    if len(sact):
        sage = age_years(pt.col("birth_day")[sact], w.calendar.today)
        m.update(staff_mean_age=float(sage.mean()), staff_max_age=int(sage.max()))
    if ct.n:
        b = ct.col("balance").astype(np.float64)
        m.update(balance_mean=float(b.mean()), balance_p05=float(np.percentile(b, 5)),
                 balance_p95=float(np.percentile(b, 95)), clubs_negative=int((b < 0).sum()))
    if len(act) and ct.n:
        m["unattached_active"] = int((pt.col("club_id")[act] == 0).sum())
    return m
