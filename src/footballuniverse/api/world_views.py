"""World trends and history (v0.5). Everything here is read from what the simulation recorded; nothing is computed from a
player's hidden attributes, and a club's strength is the public reading of its squad.

History starts when a world is created or first played with v0.5: earlier years are not reconstructed."""
from __future__ import annotations

import numpy as np

from .. import finance, owners
from ..state import World

NOTE = "SIMULATED. History is kept from the first season played in this world with this version; earlier years are not reconstructed."
TOP = 12
CLUB_METRICS = ("reputation", "brand", "strength", "revenue")
COUNTRY_METRICS = ("league_rep", "market", "gdp", "interest", "infrastructure", "coaching")


def _names(w: World, table: str) -> dict:
    t = w.tables[table]
    return dict(zip(t.ids().tolist(), t.str_cols["name"]))


def _value(x: float, metric: str) -> float:
    return round(float(x), 3 if metric in ("interest", "infrastructure", "coaching") else 1)


def _country_history(w: World, metric: str) -> tuple:
    """(years, {association id: values per year, None where there is no row})."""
    h = w.tables["econ_hist"]
    if not h.n:
        return [], {}
    years = sorted(set(h.col("year").tolist()))
    at = {y: i for i, y in enumerate(years)}
    out: dict = {}
    for a, y, v in zip(h.col("assoc_id").tolist(), h.col("year").tolist(), h.col(metric).tolist()):
        if v == 0.0 and metric == "coaching":
            continue                                    # rows written before the column existed
        out.setdefault(int(a), [None] * len(years))[at[y]] = _value(v, metric)
    return years, out


def countries_trend(w: World, metric: str = "league_rep", span: int = 10, top: int = TOP) -> dict:
    """The leading, rising and falling countries by one measure over ``span`` years."""
    if metric not in COUNTRY_METRICS:
        metric = "league_rep"
    years, series = _country_history(w, metric)
    name = _names(w, "assocs")
    rows = []
    for aid, values in series.items():
        seen = [(y, v) for y, v in zip(years, values) if v is not None]
        if not seen:
            continue
        last_year, now = seen[-1]
        first = next((v for y, v in seen if y >= last_year - span), now)
        rows.append({"id": aid, "name": name.get(aid, ""), "now": now, "change": _value(now - first, metric), "values": values})
    rows.sort(key=lambda r: (-r["now"], r["name"]))
    for rank, r in enumerate(rows, 1):
        r["rank"] = rank
    moved = sorted(rows, key=lambda r: (-r["change"], r["name"]))
    return {"metric": metric, "metrics": list(COUNTRY_METRICS), "years": years, "leaders": rows[:top],
            "rising": [r for r in moved[:top] if r["change"] > 0],
            "falling": [r for r in moved[::-1][:top] if r["change"] < 0]}


def _clubs_change(w: World, span: int) -> tuple:
    h = w.tables["clubhist"]
    if not h.n:
        return [], []
    year, club, rep = h.col("year"), h.col("club_id"), h.col("reputation").astype(int)
    last = int(year.max())
    order = np.lexsort((year, club))
    order = order[year[order] >= last - span]
    club, rep, year = club[order], rep[order], year[order]
    ids, start = np.unique(club, return_index=True)
    stop = np.append(start[1:], len(club)) - 1
    change = rep[stop] - rep[start]
    live = year[stop] == last
    name = _names(w, "clubs")
    rows = [{"id": int(i), "name": name.get(int(i), ""), "now": int(rep[b]), "change": int(c)}
            for i, b, c, ok in zip(ids, stop, change, live) if ok and c != 0]
    rows.sort(key=lambda r: (-r["change"], r["name"]))
    return [r for r in rows[:TOP] if r["change"] > 0], [r for r in rows[::-1][:TOP] if r["change"] < 0]


def dashboard(w: World, metric: str = "league_rep", span: int = 10) -> dict:
    ct, pt, tr, inv = w.tables["clubs"], w.tables["persons"], w.tables["transfers"], w.tables["investments"]
    span = int(np.clip(span, 1, 100))
    name, assoc_name = _names(w, "clubs"), _names(w, "assocs")
    clubs = finance.business_clubs(w) if ct.n else np.zeros(0, dtype=np.int64)

    def club_row(r: int, **extra) -> dict:
        return {"id": int(ct.id[r]), "name": ct.str_cols["name"][r], "country": assoc_name.get(int(ct.cols["assoc_id"][r]), ""),
                **extra}

    rich = sorted(clubs.tolist(), key=lambda r: (-int(ct.cols["revenue"][r]), ct.str_cols["name"][r]))[:TOP]
    bad = [r for r in clubs.tolist() if ct.cols["crisis"][r] >= 2]
    bad.sort(key=lambda r: (-int(ct.cols["reputation"][r]), ct.str_cols["name"][r]))
    running = []
    for i in (np.nonzero(inv.col("state") == owners.RUNNING)[0].tolist() if inv.n else []):
        cid = int(inv.cols["club_id"][i])
        running.append({"id": cid, "name": name.get(cid, ""), "purpose": owners.PURPOSES[int(inv.cols["purpose"][i])],
                        "since": int(inv.cols["since"][i]), "years": int(inv.cols["years"][i]), "total": int(inv.cols["total"][i])})
    running.sort(key=lambda r: (-r["total"], r["name"]))
    # international moves of the last twelve months, by the country a player left and the one he joined
    flows: dict = {}
    if tr.n and ct.n:
        from ..contracts import rows_of_clubs
        recent = (tr.col("day") >= w.calendar.today - 365) & (tr.col("from_club") != 0) & (tr.col("to_club") != 0)
        a, b = rows_of_clubs(w, tr.col("from_club")[recent]), rows_of_clubs(w, tr.col("to_club")[recent])
        ok = (a >= 0) & (b >= 0)
        src, dst, fee = ct.cols["assoc_id"][a[ok]], ct.cols["assoc_id"][b[ok]], tr.col("fee")[recent][ok]
        for s, d, f in zip(src.tolist(), dst.tolist(), fee.tolist()):
            if s == d:
                continue
            flows.setdefault(s, [0, 0, 0, 0])
            flows.setdefault(d, [0, 0, 0, 0])
            flows[s][0] += 1
            flows[s][2] += f
            flows[d][1] += 1
            flows[d][3] += f
    traffic = [{"id": int(a), "name": assoc_name.get(int(a), ""), "out": v[0], "in": v[1], "earned": int(v[2]), "spent": int(v[3])}
               for a, v in flows.items()]
    rising, falling = _clubs_change(w, span)
    return {"note": NOTE, "span": span, "countries": countries_trend(w, metric, span), "population": w.meta.get("population", []),
            "clubs_rising": rising, "clubs_falling": falling,
            "richest": [club_row(r, revenue=int(ct.cols["revenue"][r])) for r in rich],
            "crises": {"total": len(bad), "rows": [club_row(r, reputation=int(ct.cols["reputation"][r])) for r in bad[:TOP]]},
            "investments": {"total": len(running), "rows": running[:TOP]},
            "exporters": sorted(traffic, key=lambda r: (-r["earned"], -r["out"], r["name"]))[:TOP],
            "importers": sorted(traffic, key=lambda r: (-r["spent"], -r["in"], r["name"]))[:TOP]}


def club_history(w: World, cid: int) -> dict:
    ct, h, inv = w.tables["clubs"], w.tables["clubhist"], w.tables["investments"]
    r = ct.row(cid)
    rows = np.nonzero(h.col("club_id") == cid)[0] if h.n else np.zeros(0, dtype=np.int64)
    years = [{"year": int(h.cols["year"][i]), "reputation": int(h.cols["reputation"][i]), "brand": round(float(h.cols["brand"][i]), 1),
              "strength": round(float(h.cols["strength"][i]), 1), "revenue": int(h.cols["revenue"][i])} for i in rows.tolist()]
    programmes = [{"purpose": owners.PURPOSES[int(inv.cols["purpose"][i])], "since": int(inv.cols["since"][i]),
                   "years": int(inv.cols["years"][i]), "total": int(inv.cols["total"][i]),
                   "state": ("running", "completed", "stopped")[int(inv.cols["state"][i])]}
                  for i in (np.nonzero(inv.col("club_id") == cid)[0].tolist() if inv.n else [])]
    brand = float(ct.cols["brand"][r])
    return {"note": NOTE, "years": years, "investments": programmes, "brand": round(brand, 1) if brand else None,
            "reputation": int(ct.cols["reputation"][r])}


def country_history(w: World, aid: int) -> dict:
    w.tables["assocs"].row(aid)
    out: dict = {"note": NOTE, "years": [], "series": {}}
    for metric in COUNTRY_METRICS:
        years, series = _country_history(w, metric)
        out["years"] = years
        out["series"][metric] = series.get(int(aid), [])
    return out
