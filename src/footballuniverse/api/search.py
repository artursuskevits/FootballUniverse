"""The director's transfer search: filters, sorting and saved searches over every active player, vectorised (fast on hundreds of
thousands of players). Only public values are filterable or sortable: perceived rating, public market value, age, contract, status.
Scouting (scouting.py) adds the club's own estimates for the players it has studied; hidden values never enter here."""
from __future__ import annotations

import numpy as np

from .. import contracts, director as D, market
from ..calendar import format_day
from ..state import ACTIVE, ROLE_PLAYER
from . import queries as Q

SORTS = {"rating": "perceived", "value": "value", "age": "age", "wage": "wage", "contract": "months", "name": "name"}


def _arrays(w, rows: np.ndarray) -> dict:
    pt, co = w.tables["persons"], w.tables["contracts"]
    today = w.calendar.today
    perc = Q.perceived_rating(pt.id[rows], pt.cols["ability"][rows])
    value = market.market_value(w, rows, perc.astype(float) * 10.0 + 5.0)
    c = pt.cols["contract"][rows] - 1
    months = np.where(c >= 0, (co.cols["end"][np.maximum(c, 0)] - today) / 30.4, -1) if co.n else np.full(len(rows), -1.0)
    wage = np.where(c >= 0, co.cols["wage"][np.maximum(c, 0)], 0) if co.n else np.zeros(len(rows))
    age = (today - pt.cols["birth_day"][rows]) / 365.25
    return {"perceived": perc, "value": value, "months": months, "wage": wage, "age": age}


def search(w, f: dict, page: int = 1, size: int = 40) -> dict:
    cid = D.user_club_id(w)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    base = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    if cid:
        base &= pt.col("club_id") != cid
    if f.get("positions"):
        base &= np.isin(pt.col("position"), [Q.POSITIONS.index(p) for p in f["positions"] if p in Q.POSITIONS])
    if f.get("nation"):
        base &= pt.col("nation_assoc") == int(f["nation"])
    if f.get("club"):
        base &= pt.col("club_id") == int(f["club"])
    if f.get("assoc") or f.get("comp"):
        keep = np.ones(ct.n, dtype=bool)
        if f.get("assoc"):
            keep &= ct.col("assoc_id") == int(f["assoc"])
        if f.get("comp"):
            keep &= ct.col("comp_id") == int(f["comp"])
        base &= np.isin(pt.col("club_id"), ct.ids()[keep])
    status = f.get("status", "")
    if status == "free":
        base &= pt.col("club_id") == 0
    elif status == "employed":
        base &= pt.col("club_id") != 0
    elif status == "loan":
        base &= pt.col("loan_from") != 0
    rows = np.nonzero(base)[0]
    if f.get("q"):
        ql = str(f["q"]).lower()
        names = pt.str_cols["name"]
        rows = np.array([r for r in rows.tolist() if ql in names[r].lower()], dtype=np.int64)
    a = _arrays(w, rows)
    keep = np.ones(len(rows), dtype=bool)
    for key, lo, hi in (("age", "age_min", "age_max"), ("perceived", "rating_min", "rating_max"), ("value", "value_min", "value_max"),
                        ("wage", "wage_min", "wage_max"), ("months", "months_min", "months_max")):
        if f.get(lo) not in (None, ""):
            keep &= a[key] >= float(f[lo])
        if f.get(hi) not in (None, ""):
            keep &= a[key] <= float(f[hi])
    if status == "expiring":
        keep &= (a["months"] >= 0) & (a["months"] <= 6)
    if status == "listed" and D.career(w) is not None:
        keep &= False                                                # clubs' own lists are not public: only free agents and expiring deals are
    rows = rows[keep]
    a = {k: v[keep] for k, v in a.items()}
    sort = SORTS.get(f.get("sort", "rating"), "perceived")
    order = np.argsort(pt.str_cols["name"][rows] if sort == "name" else a[sort], kind="stable") if len(rows) else np.zeros(0, dtype=np.int64)
    if f.get("order", "desc") == "desc" and sort != "name" or (sort == "name" and f.get("order") == "desc"):
        order = order[::-1]
    page = max(1, int(page))
    sl = order[(page - 1) * size: page * size]
    crow = ct.row(cid) if cid else -1
    out = []
    mark = set(D.career(w)["watch"]) if D.career(w) else set()
    for i in sl.tolist():
        r = int(rows[i])
        club = int(pt.cols["club_id"][r])
        out.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "age": int(a["age"][i]), "position": Q.POSITIONS[int(pt.cols["position"][r])],
                    "nation": Q._assoc_name(w, int(pt.cols["nation_assoc"][r])), "club": Q._club_name(w, club) if club else None, "club_id": club or None,
                    "perceived": int(a["perceived"][i]), "value": int(a["value"][i]), "wage": int(a["wage"][i]),
                    "contract": format_day(int(w.tables["contracts"].cols["end"][pt.cols["contract"][r] - 1])) if pt.cols["contract"][r] > 0 else None,
                    "months": int(a["months"][i]) if a["months"][i] >= 0 else None, "free": club == 0, "watched": int(pt.id[r]) in mark})
    return {"total": int(len(rows)), "page": page, "size": size, "rows": out}


def watchlist(w) -> dict:
    c = D.career(w)
    pt = w.tables["persons"]
    rows = np.array([pt.row(int(p)) for p in c["watch"] if pt.has(int(p))], dtype=np.int64)
    out = []
    if len(rows):
        a = _arrays(w, rows)
        for i, r in enumerate(rows.tolist()):
            club = int(pt.cols["club_id"][r])
            out.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "age": int(a["age"][i]), "position": Q.POSITIONS[int(pt.cols["position"][r])],
                        "club": Q._club_name(w, club) if club else None, "club_id": club or None, "perceived": int(a["perceived"][i]), "value": int(a["value"][i]),
                        "note": c["notes"].get(str(int(pt.id[r])), "")})
    return {"rows": out}


def compare(w, ids: list) -> dict:
    """Side by side: public values and the club's own scouting range. Never true ability."""
    from .. import scouting
    pt = w.tables["persons"]
    rows = [pt.row(int(i)) for i in ids[:4] if pt.has(int(i))]
    out = []
    if rows:
        a = _arrays(w, np.array(rows, dtype=np.int64))
        for k, r in enumerate(rows):
            club = int(pt.cols["club_id"][r])
            v = scouting.view(w, int(pt.id[r]))
            out.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "age": int(a["age"][k]), "position": Q.POSITIONS[int(pt.cols["position"][r])],
                        "club": Q._club_name(w, club) if club else "free agent", "perceived": int(a["perceived"][k]), "value": int(a["value"][k]), "wage": int(a["wage"][k]),
                        "months": int(a["months"][k]) if a["months"][k] >= 0 else None,
                        "scouted": v and {"level": v["range"], "potential": v["potential"], "confidence": v["confidence"], "views": v["views"]}})
    return {"players": out}
