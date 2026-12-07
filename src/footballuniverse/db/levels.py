"""League level for players without a market value (replaces the flat "league strength 50 minus 10" estimate).

Evidence, in order: (1) the median value-based ability of the same competition; (2) otherwise a fit of those medians against
the association's real berths in continental club competitions (regulation data), top divisions of the same confederation
first; (3) lower divisions: the top division minus the observed step between tiers. Everything here is an ESTIMATE.
Applied once, when a world is created; players with a market value are not touched.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..dna import _normal, _uniform

DATA = Path(__file__).resolve().parents[1] / "data"
MIN_VALUED = 30
FRINGE = 4                          # an unvalued player of a league that has values is usually below its median
TIER_STEP = 12.0                    # used when the data cannot give the step
AGE_ADJ = ((19, -14), (21, -8), (24, -3), (31, 0), (34, -3), (99, -7))


def berth_scores() -> dict:
    """{FIFA code: (confederation, score)}: berths in the regulation data, better competition and later entry weigh more."""
    out: dict = {}
    for f in sorted(DATA.glob("intl_*_v1.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        comps = list(d.get("competitions") or {})
        for rnd in d.get("rounds") or []:
            if rnd.get("comp") not in comps:
                continue
            weight = max(1, 3 - comps.index(rnd["comp"])) * (0.7 if rnd.get("phase") == "qualifying" else 1.0)
            for e in rnd.get("entry") or []:
                if isinstance(e, dict) and e.get("assoc"):
                    c, s = out.get(e["assoc"], (d.get("confed"), 0.0))
                    out[e["assoc"]] = (c, s + weight)
    return out


def competition_levels(rows: list, scores: dict) -> dict:
    """rows: (competition id, FIFA code, confed, tier, ability or None-if-no-value). -> {competition: (level, basis)}"""
    comps: dict = {}
    for comp, code, confed, tier, ab in rows:
        c = comps.setdefault(comp, {"code": code, "confed": confed, "tier": tier, "valued": []})
        if ab is not None:
            c["valued"].append(ab)
    out = {k: (float(np.median(c["valued"])), "market values of the competition") for k, c in comps.items() if len(c["valued"]) >= MIN_VALUED}
    top = {c["code"]: out[k][0] for k, c in comps.items() if c["tier"] == 1 and k in out}
    steps = [top[c["code"]] - out[k][0] for k, c in comps.items() if c["tier"] == 2 and k in out and c["code"] in top]
    step = float(np.median(steps)) if len(steps) >= 5 else TIER_STEP
    step = max(4.0, step)
    points: dict = {}
    for k, c in comps.items():
        if c["tier"] == 1 and k in out and c["code"] in scores:
            points.setdefault(c["confed"], []).append((scores[c["code"]][1], out[k][0]))
    pooled = [p for v in points.values() for p in v]

    def fit(confed: str, score: float):
        pts = points.get(confed, [])
        pts = pts if len(pts) >= 4 else pooled
        if len(pts) < 4:
            return None
        x, y = np.array(pts, dtype=float).T
        slope = max(0.0, float(np.polyfit(x, y, 1)[0])) if x.std() > 0 else 0.0
        return float(np.median(y) + slope * (score - np.median(x)))

    for k, c in sorted(comps.items()):
        if k in out:
            continue
        base = top.get(c["code"])
        basis = "top division of the association"
        if base is None and c["code"] in scores:
            base = fit(c["confed"], scores[c["code"]][1])
            basis = "continental berths of the association, fitted to leagues with market values"
        if base is not None:
            out[k] = (float(base - step * max(0, c["tier"] - 1)), basis)
    return out


def impute_unvalued(w, cat) -> dict:
    """Re-estimate ability (and potential) of real players without a market value. Returns a report."""
    from .realdata import estimate_potential
    pt = w.tables["persons"]
    rows = cat.conn.execute(
        "SELECT e.person_id, e.market_value, c.competition_id, a.code, f.code, co.tier, p.birth_day FROM person_extra e "
        "JOIN persons p ON p.id = e.person_id JOIN clubs c ON c.id = p.club_id JOIN associations a ON a.id = c.assoc_id "
        "JOIN confederations f ON f.id = a.confed_id JOIN competitions co ON co.id = c.competition_id "
        "WHERE p.role = 'player' AND p.origin NOT LIKE 'synthetic%' ORDER BY e.person_id").fetchall()
    rows = [r for r in rows if pt.has(int(r[0]))]
    ability = {r[0]: int(pt.cols["ability"][pt.row(int(r[0]))]) for r in rows}
    levels = competition_levels([(r[2], r[3], r[4], r[5], ability[r[0]] if r[1] else None) for r in rows], berth_scores())
    todo = [r for r in rows if not r[1] and r[2] in levels]
    if not todo:
        return {"players": 0, "competitions": {}}
    spread = [np.std([ability[r[0]] for r in rows if r[1] and r[2] == k]) for k, v in levels.items() if v[1].startswith("market")]
    sd = float(np.median(spread)) if spread else 13.0
    ids = np.array([r[0] for r in todo], dtype=np.int64)
    u = _uniform(w.seed ^ 0x1EE7, ids, 2)
    noise = _normal(u[:, 0], u[:, 1]) * sd
    basis: dict = {}
    for r, z in zip(todo, noise.tolist()):
        level, why = levels[r[2]]
        age = (w.calendar.today - int(r[6])) / 365.25
        adj = next(a for limit, a in AGE_ADJ if age < limit)
        ab = int(np.clip(round(level + adj + z - (FRINGE if why.startswith("market") else 0)), 15, 190))
        row = pt.row(int(r[0]))
        pt.cols["ability"][row] = ab
        pt.cols["potential"][row] = estimate_potential(ab, max(15, int(age)))
        basis[why] = basis.get(why, 0) + 1
    w.version += 1
    return {"players": len(todo), "basis": basis, "spread": round(sd, 1)}
