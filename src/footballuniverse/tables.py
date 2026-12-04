"""League table ranking with configurable criteria (subphase B completion).

``order(...)`` ranks standings rows by an ordered list of criteria taken from the stage's regulation (``formats.CRITERIA``):
* plain criteria use the club's whole stage record (incl. a carried record): points, goal difference, goals for, fewer goals
  against, wins, fewer losses, away goals/wins (from the stage's matches), points per game (tables of unequal size);
* ``h2h_*`` criteria are computed on a MINI-TABLE of exactly the clubs still tied (their matches against each other in this
  stage), for two clubs and for three or more alike;
* a contiguous block of h2h criteria is applied to the whole tied group first; with ``h2h_reapply`` (UEFA style) a subgroup
  that is still tied and smaller than the group gets the whole h2h block again on its own mini-table, otherwise ranking
  continues with the criteria after the block;
* ``lots`` = drawing of lots, deterministic per world seed / competition / season / club; ``id_placeholder`` = club id, the
  labelled placeholder of the engine default (no regulation known).
Every criterion is "higher is better" after its sign. Unresolvable ties end with the club id, so the order is total.
"""
from __future__ import annotations

import numpy as np

from .formats import H2H
from .rng import stable_name_hash

DEFAULT_POINTS = (3, 1, 0)


def point_scheme(w, idx: int) -> tuple:
    """Points (win, draw, loss) of a standings row's scheme index (0 = default 3/1/0, others in meta)."""
    if idx == 0:
        return DEFAULT_POINTS
    return tuple(w.meta["point_schemes"][idx])


def scheme_index(w, pts) -> int:
    pts = list(pts)
    if pts == list(DEFAULT_POINTS):
        return 0
    lst = w.meta.setdefault("point_schemes", [list(DEFAULT_POINTS)])
    if pts not in lst:
        lst.append(pts)
    return lst.index(pts)


def points_arrays(w, rows: np.ndarray) -> tuple:
    """(win, draw, loss) point arrays for standings rows (vectorised; default scheme when the column is 0)."""
    sch = w.tables["standings"].cols["pscheme"][rows]
    if not sch.any():
        n = len(rows)
        return np.full(n, 3), np.full(n, 1), np.zeros(n, dtype=np.int64)
    table = np.array([point_scheme(w, i) for i in range(int(sch.max()) + 1)], dtype=np.int64)
    return table[sch, 0], table[sch, 1], table[sch, 2]


class _Ctx:
    def __init__(self, w, rows: np.ndarray, comp: int, season: int, stage: int, scheme: tuple):
        self.w, self.comp, self.season, self.stage, self.scheme = w, comp, season, stage, scheme
        sd = w.tables["standings"]
        self.s = {k: {int(r): int(sd.cols[k][r]) for r in rows.tolist()} for k in ("pts", "gf", "ga", "won", "lost", "played")}
        self.club = {int(r): int(sd.cols["club_id"][r]) for r in rows.tolist()}
        mt = w.tables["matches"]
        if mt.n and rows.size:
            rs = set(int(r) for r in rows.tolist())
            m = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == season) & (mt.col("stage") == stage)
                           & (mt.col("tie") == 0) & (mt.col("status") == 1))[0]
            hr, ar = mt.col("hrow")[m], mt.col("arow")[m]
            keep = np.isin(hr, list(rs)) | np.isin(ar, list(rs))
            self.m = [(int(h), int(a), int(x), int(y)) for h, a, x, y in zip(hr[keep], ar[keep], mt.col("hg")[m][keep], mt.col("ag")[m][keep])]
        else:
            self.m = []

    def plain(self, c: str, r: int) -> float:
        s = self.s
        if c == "points":
            return s["pts"][r]
        if c == "goal_difference":
            return s["gf"][r] - s["ga"][r]
        if c == "goals_for":
            return s["gf"][r]
        if c == "fewer_goals_against":
            return -s["ga"][r]
        if c == "wins":
            return s["won"][r]
        if c == "fewer_losses":
            return -s["lost"][r]
        if c == "points_per_game":
            return s["pts"][r] / s["played"][r] if s["played"][r] else 0.0
        if c == "away_goals_for":
            return sum(y for h, a, x, y in self.m if a == r)
        if c == "away_wins":
            return sum(1 for h, a, x, y in self.m if a == r and y > x)
        if c.startswith("opp_"):
            return self._opponents(c, r)
        if c == "club_coefficient":
            from . import intl
            return intl.table_coefficient(self.w, self.comp, self.season, self.club[r])
        if c == "lots":
            return stable_name_hash(f"lots:{self.w.seed}:{self.comp}:{self.season}:{self.club[r]}") % 1_000_003
        if c == "id_placeholder":
            return -self.club[r]
        raise KeyError(c)

    def _opponents(self, c: str, r: int) -> float:
        """Sum over the opponents met in this stage of their points / goal difference / goals for (Swiss-model criteria)."""
        sd = self.w.tables["standings"]
        opp = [a for h, a, x, y in self.m if h == r] + [h for h, a, x, y in self.m if a == r]
        if c == "opp_points":
            return float(sum(int(sd.cols["pts"][o]) for o in opp))
        if c == "opp_goal_difference":
            return float(sum(int(sd.cols["gf"][o]) - int(sd.cols["ga"][o]) for o in opp))
        if c == "opp_goals_for":
            return float(sum(int(sd.cols["gf"][o]) for o in opp))
        raise KeyError(c)

    def mini(self, group: list) -> dict:
        g = set(group)
        win, draw, loss = self.scheme
        t = {r: dict(pts=0, gf=0, ga=0, away=0, won=0) for r in group}
        for h, a, x, y in self.m:
            if h in g and a in g:
                t[h]["gf"] += x; t[h]["ga"] += y; t[a]["gf"] += y; t[a]["ga"] += x; t[a]["away"] += y
                t[h]["pts"] += win if x > y else draw if x == y else loss
                t[a]["pts"] += win if y > x else draw if x == y else loss
                t[h]["won"] += x > y; t[a]["won"] += y > x
        return t

    @staticmethod
    def h2h(c: str, t: dict, r: int) -> float:
        x = t[r]
        return {"h2h_points": x["pts"], "h2h_goal_difference": x["gf"] - x["ga"], "h2h_goals_for": x["gf"],
                "h2h_away_goals_for": x["away"], "h2h_wins": x["won"]}[c]


def _split(group: list, key) -> list:
    vals = {r: key(r) for r in group}
    out = []
    for v in sorted(set(vals.values()), reverse=True):
        out.append([r for r in group if vals[r] == v])
    return out


def order(w, rows: np.ndarray, criteria, comp: int, season: int, stage: int, reapply: bool = False, scheme=DEFAULT_POINTS) -> np.ndarray:
    """Standings rows ranked by ``criteria`` (see module doc)."""
    rows = np.asarray(rows, dtype=np.int64)
    if len(rows) <= 1:
        return rows
    ctx = _Ctx(w, rows, comp, season, stage, tuple(scheme))
    C = list(criteria)

    def rank(group: list, ci: int) -> list:
        if len(group) <= 1:
            return group
        if ci >= len(C):
            return sorted(group, key=lambda r: ctx.club[r])
        c = C[ci]
        if c in H2H:
            cj = ci
            while cj < len(C) and C[cj] in H2H:
                cj += 1
            t = ctx.mini(group)
            parts = [group]
            for k in range(ci, cj):
                parts = [q for p in parts for q in (_split(p, lambda r, c=C[k]: ctx.h2h(c, t, r)) if len(p) > 1 else [p])]
            out = []
            for p in parts:
                if len(p) > 1 and reapply and len(p) < len(group):
                    out += rank(p, ci)                  # the h2h block again, on the mini-table of the remaining clubs
                else:
                    out += rank(p, cj)
            return out
        return [r for p in _split(group, lambda r: ctx.plain(c, r)) for r in rank(p, ci + 1)]

    return np.array(rank([int(r) for r in rows.tolist()], 0), dtype=np.int64)


def without_h2h(criteria) -> list:
    """Criteria usable across different groups (best third-placed clubs...): head-to-head is meaningless there."""
    return [c for c in criteria if c not in H2H]
