"""Consistency checks between match history (source of truth), standings and player statistics."""
from __future__ import annotations

import numpy as np

from .competitions import RULES  # noqa: F401
from . import tables
from .state import World


def check_competition_consistency(w: World) -> list:
    v: list = []
    mt, sd, ps = w.tables["matches"], w.tables["standings"], w.tables["pstats"]
    if not mt.n:
        return v
    allp = np.nonzero(mt.col("status") == 1)[0]
    idx = allp[(mt.col("tie")[allp] == 0) & (mt.col("hrow")[allp] >= 0)]                      # league matches feed standings
    hr, ar = mt.col("hrow")[idx], mt.col("arow")[idx]
    hg, ag = mt.col("hg")[idx].astype(np.int64), mt.col("ag")[idx].astype(np.int64)
    ahg, aag = mt.col("hg")[allp].astype(np.int64), mt.col("ag")[allp].astype(np.int64)
    n = sd.n
    exp = {k: np.zeros(n, dtype=np.int64) for k in ("played", "won", "drawn", "lost", "gf", "ga", "pts")}
    for rr, f, a in ((hr, hg, ag), (ar, ag, hg)):
        np.add.at(exp["played"], rr, 1)
        np.add.at(exp["gf"], rr, f)
        np.add.at(exp["ga"], rr, a)
        np.add.at(exp["won"], rr, f > a)
        np.add.at(exp["drawn"], rr, f == a)
        np.add.at(exp["lost"], rr, f < a)
        pw, pdw, pl = tables.points_arrays(w, rr)
        np.add.at(exp["pts"], rr, np.where(f > a, pw, np.where(f == a, pdw, pl)))
    live = sd.col("season") >= w.meta.get("cold_season", 0)      # older seasons' matches are in the archive
    for k, e in exp.items():
        # a stage may start with a record carried over from an earlier stage (c_*); only the rest comes from its matches
        if not np.array_equal(e[live], (sd.col(k).astype(np.int64) - sd.col("c_" + k).astype(np.int64))[live]):
            v.append(f"standings.{k} differs from match history")
    if np.any(sd.col("won") + sd.col("drawn") + sd.col("lost") != sd.col("played")):
        v.append("standings: W+D+L != played")
    # matches replayed from real data (realresults.py) are known by their score only: nobody is credited with their goals
    real = w.meta.get("preseason", {}).get("real_matches")
    scored = int((ahg + aag).sum())
    if real:
        known = np.isin(mt.ids()[allp], np.array(real, dtype=np.int64))
        scored -= int((ahg + aag)[known].sum())
    if int(ps.col("goals").sum()) != scored:
        v.append("player goals != match goals")
    n_et = int(mt.col("et")[allp].sum())
    apps = int(ps.col("apps").astype(np.int64).sum())
    if apps > (11 + 5) * 2 * len(allp) + 2 * n_et:
        v.append("more appearances than starters and permitted substitutes")
    if np.any(ps.col("starts") > ps.col("apps")):
        v.append("more starts than appearances")
    if int(ps.col("assists").sum()) > int(ps.col("goals").sum()):
        v.append("more assists than goals")
    minutes = int(ps.col("minutes").astype(np.int64).sum())
    if minutes > 22 * (90 * len(allp) + 30 * n_et):
        v.append("more minutes than the matches lasted")
    if np.any(ps.col("sot") > ps.col("shots")) or np.any(ps.col("goals") > ps.col("sot")) or np.any(ps.col("passes_ok") > ps.col("passes")):
        v.append("player statistics are inconsistent (goals <= on target <= shots, completed <= passes)")
    ms = w.tables["mstats"]
    if ms.n:
        order = np.argsort(mt.ids())
        row = order[np.searchsorted(mt.ids()[order], ms.col("match_id"))]
        if np.any(ms.col("h_goals") != mt.col("hg")[row]) or np.any(ms.col("a_goals") != mt.col("ag")[row]):
            v.append("team statistics goals differ from the score")
    # knockout rules
    pen = (mt.col("hpen")[allp] != 0) | (mt.col("apen")[allp] != 0)
    bad_pen = pen & (mt.col("et")[allp] == 0)
    if np.any(bad_pen):
        from . import intl
        sel = allp[bad_pen]
        if not np.all(intl.no_extra_time_rows(w, sel)):      # only rounds whose regulation goes straight to penalties
            v.append("penalties without extra time")
    ko_pen_level = pen & (mt.col("hpen")[allp] == mt.col("apen")[allp])
    if np.any(ko_pen_level):
        v.append("shoot-out without a winner")
    # minimum rest: no club has two matches less than 2 days apart
    if mt.n:
        clubs2 = np.concatenate([mt.col("home"), mt.col("away")])
        days2 = np.concatenate([mt.col("day"), mt.col("day")]).astype(np.int64)
        o = np.lexsort((days2, clubs2))
        c2, d2 = clubs2[o], days2[o]
        close = (c2[1:] == c2[:-1]) & (d2[1:] - d2[:-1] < 2)
        waived = {(int(c), int(d)) for d, cs in w.meta.get("rest_waivers", []) for c in cs}
        if waived and np.any(close):
            # documented waivers (Runtime.free_day on a saturated calendar): a one-day gap is allowed, a same-day clash never
            i = np.nonzero(close)[0]
            ok = [(d2[j + 1] - d2[j] == 1) and ((int(c2[j]), int(d2[j])) in waived or (int(c2[j]), int(d2[j + 1])) in waived) for j in i.tolist()]
            close[i[np.array(ok, dtype=bool)]] = False
        if np.any(close):
            v.append(f"rest violation: {int(close.sum())} consecutive-day or same-day matches for a club")
    # no club plays twice on one day
    if mt.n:
        clubs = np.concatenate([mt.col("home"), mt.col("away")])
        days = np.concatenate([mt.col("day"), mt.col("day")]).astype(np.int64)
        key = np.stack([days, clubs], axis=1)
        _, cnt = np.unique(key, axis=0, return_counts=True)
        if np.any(cnt > 1):
            v.append(f"calendar conflict: {int((cnt > 1).sum())} club-days with two matches")
    st = w.tables["stages"]
    if st.n:
        done_ko = np.nonzero(st.col("state") == 2)[0]
        from . import stages as _stages
        for r in done_ko.tolist():
            spec = _stages.season_spec(w, int(st.cols["comp_id"][r]), int(st.cols["season"][r]))
            si = int(st.cols["stage"][r])
            stg = spec["stages"][si] if si < len(spec["stages"]) else None
            # a partial knockout ("rounds": k, e.g. a play-in) yields k-round survivors, not one winner
            if stg and stg["type"] == "knockout" and not stg.get("rounds") and not st.cols["winner"][r]:
                v.append("finished knockout stage without a winner")
        # a club appears at most once per stage table
        key = np.stack([sd.col("comp_id"), sd.col("season").astype(np.int64), sd.col("stage").astype(np.int64), sd.col("club_id")], axis=1)
        if len(key) and len(np.unique(key, axis=0)) != len(key):
            v.append("a club appears twice in one stage table")
    cu = w.tables["cups"]
    if cu.n:
        done = np.nonzero((cu.col("state") == 1) & (cu.col("ctype") != 4))[0]          # qualifying groups have no single winner
        if np.any(cu.col("winner")[done] == 0):
            v.append("finished cup without a winner")
    if np.any(mt.col("home") == mt.col("away")):
        v.append("a club plays itself")
    ct, cl = w.tables["comps"], w.tables["clubs"]
    if cl.n and ct.n:
        cc = cl.col("comp_id")
        if np.any((cc != 0) & ~np.isin(cc, ct.ids())):
            v.append("club in unknown competition")
    return v
