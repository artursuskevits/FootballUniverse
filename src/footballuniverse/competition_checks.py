"""Consistency checks between match history (source of truth), standings and player statistics."""
from __future__ import annotations

import numpy as np

from .competitions import RULES
from .state import World


def check_competition_consistency(w: World) -> list:
    v: list = []
    mt, sd, ps = w.tables["matches"], w.tables["standings"], w.tables["pstats"]
    if not mt.n:
        return v
    idx = np.nonzero(mt.col("status") == 1)[0]
    hr, ar = mt.col("hrow")[idx], mt.col("arow")[idx]
    hg, ag = mt.col("hg")[idx].astype(np.int64), mt.col("ag")[idx].astype(np.int64)
    n = sd.n
    exp = {k: np.zeros(n, dtype=np.int64) for k in ("played", "won", "drawn", "lost", "gf", "ga", "pts")}
    for rr, f, a in ((hr, hg, ag), (ar, ag, hg)):
        np.add.at(exp["played"], rr, 1)
        np.add.at(exp["gf"], rr, f)
        np.add.at(exp["ga"], rr, a)
        np.add.at(exp["won"], rr, f > a)
        np.add.at(exp["drawn"], rr, f == a)
        np.add.at(exp["lost"], rr, f < a)
        np.add.at(exp["pts"], rr, np.where(f > a, RULES.win, np.where(f == a, RULES.draw, 0)))
    for k, e in exp.items():
        if not np.array_equal(e, sd.col(k).astype(np.int64)):
            v.append(f"standings.{k} differs from match history")
    if np.any(sd.col("won") + sd.col("drawn") + sd.col("lost") != sd.col("played")):
        v.append("standings: W+D+L != played")
    if int(ps.col("goals").sum()) != int((hg + ag).sum()):
        v.append("player goals != match goals")
    if int(ps.col("apps").sum()) > 22 * len(idx):
        v.append("more appearances than lineup slots")
    if int(ps.col("assists").sum()) > int(ps.col("goals").sum()):
        v.append("more assists than goals")
    if np.any(ps.col("minutes") != 90 * ps.col("apps").astype(np.int64)):
        v.append("minutes != 90 * apps (substitutions are not modelled)")
    if np.any(mt.col("home") == mt.col("away")):
        v.append("a club plays itself")
    ct, cl = w.tables["comps"], w.tables["clubs"]
    if cl.n and ct.n:
        cc = cl.col("comp_id")
        if np.any((cc != 0) & ~np.isin(cc, ct.ids())):
            v.append("club in unknown competition")
    return v
