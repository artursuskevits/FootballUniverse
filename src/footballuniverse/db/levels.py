"""League level for players without a market value (replaces the flat "league strength 50 minus 10" estimate).

Evidence: (1) the median value-based ability of the same competition; (2) for other divisions of that association, one
observed tier step below; (3) otherwise continental berths, real national-team results and transfers, combined by how well
each predicts the leagues that do have values. Everything here is an ESTIMATE.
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


MIN_MOVES = 8
MARKET_BLEND = 0.35                 # weight of the non-market evidence for a league that has market values
ALIASES = {"korea republic": "korea south", "south korea": "korea south", "ir iran": "iran", "china pr": "china",
           "cote d ivoire": "ivory coast", "usa": "united states", "cabo verde": "cape verde", "congo dr": "dr congo",
           "czechia": "czech republic", "turkiye": "turkey", "korea dpr": "dpr korea", "korea north": "dpr korea", "gambia": "the gambia"}


def country_key(name: str) -> str:
    from .identity import tokens
    k = " ".join(tokens(name))
    return ALIASES.get(k, k)


def national_elo(rows) -> dict:
    """{country key: Elo} from REAL international results (date, home, away, home goals, away goals, neutral)."""
    elo: dict = {}
    for _date, home, away, hg, ag, neutral in sorted(rows):
        if hg is None or ag is None:
            continue
        h, a = country_key(home), country_key(away)
        rh, ra = elo.get(h, 1500.0), elo.get(a, 1500.0)
        expect = 1.0 / (1.0 + 10 ** (-(rh - ra + (0 if neutral else 80)) / 400.0))
        score = 1.0 if hg > ag else 0.0 if hg < ag else 0.5
        d = 30.0 * max(1.0, abs(hg - ag) ** 0.5) * (score - expect)
        elo[h], elo[a] = rh + d, ra - d
    return elo


def real_elo(since: str = "2012-01-01") -> dict:
    """Empty when the local history database is absent: that estimator is then simply not used."""
    from .history import History
    h = History()
    if not h.available():
        return {}
    db = h._db()
    try:
        return national_elo([tuple(r) for r in db.execute(
            "SELECT date, home, away, hg, ag, neutral FROM intl_results WHERE date >= ?", (since,))])
    finally:
        db.close()


def competition_levels(rows: list, scores: dict, elo: dict | None = None, moves: dict | None = None, report: dict | None = None) -> dict:
    """rows: (competition id, FIFA code, confed, tier, ability or None-if-no-value). -> {competition: (level, basis)}

    Leagues without market values get a weighted mean of up to three estimates, each fitted on top divisions that do have
    values and weighted by its leave-one-out error there: continental club berths (``scores``, from continental results),
    the national team's real Elo (``elo`` {code: rating}) and the transfer neighbourhood (``moves`` {competition: [other
    competition of every player who moved between the two]}). No country has a ceiling."""
    elo, moves = elo or {}, moves or {}
    comps: dict = {}
    for comp, code, confed, tier, ab in rows:
        c = comps.setdefault(comp, {"code": code, "confed": confed, "tier": tier, "valued": []})
        if ab is not None:
            c["valued"].append(ab)
    out = {k: (float(np.median(c["valued"])), "market values of the competition") for k, c in comps.items() if len(c["valued"]) >= MIN_VALUED}
    valued = dict(out)
    top = {c["code"]: out[k][0] for k, c in comps.items() if c["tier"] == 1 and k in out}
    steps = [top[c["code"]] - out[k][0] for k, c in comps.items() if c["tier"] == 2 and k in out and c["code"] in top]
    step = max(4.0, float(np.median(steps)) if len(steps) >= 5 else TIER_STEP)

    def neighbours(k):
        v = [valued[o][0] for o in moves.get(k, []) if o in valued and o != k]
        return float(np.median(v)) if len(v) >= MIN_MOVES else None

    features = {
        "continental berths": lambda k: scores[comps[k]["code"]][1] if comps[k]["code"] in scores else None,
        "national team results": lambda k: elo.get(comps[k]["code"]),
        "transfers to and from valued leagues": neighbours,
    }
    train = [k for k in sorted(valued) if comps[k]["tier"] == 1]

    def fit(feature, k, skip=None):
        x = feature(k)
        if x is None:
            return None
        pts = [(feature(t), valued[t][0], comps[t]["confed"]) for t in train if t not in (skip, k)]
        pts = [p for p in pts if p[0] is not None]
        if feature is features["continental berths"]:             # berth counts only compare inside a confederation
            own = [p for p in pts if p[2] == comps[k]["confed"]]
            pts = own if len(own) >= 4 else pts
        if len(pts) < 4:
            return None
        xs, ys = np.array([p[0] for p in pts], dtype=float), np.array([p[1] for p in pts], dtype=float)
        slope = max(0.0, float(np.polyfit(xs, ys, 1)[0])) if xs.std() > 0 else 0.0
        return float(ys.mean() + slope * (x - xs.mean()))

    errors = {}
    for name, f in features.items():
        e = [fit(f, k, skip=k) - valued[k][0] for k in train if fit(f, k, skip=k) is not None]
        errors[name] = float(np.sqrt(np.mean(np.square(e)))) if len(e) >= 4 else 25.0
    if report is not None:
        report["leave_one_out_rmse"] = {k: round(v, 1) for k, v in errors.items()}

    def combine(k):
        parts = [(n, fit(f, k)) for n, f in features.items()]
        parts = [(n, v) for n, v in parts if v is not None]
        if not parts:
            return None
        w = np.array([1.0 / max(1.0, errors[n]) ** 2 for n, _ in parts])
        return float((w * [v for _, v in parts]).sum() / w.sum()), " + ".join(n for n, _ in parts)

    # Market values are not the only evidence: a top division that the other estimates put clearly above its values moves part
    # of the way up, with its lower divisions. Nothing is lowered and nothing is capped.
    lift = {}
    for k in train:
        got = combine(k)
        if got and got[0] > valued[k][0]:
            lift[comps[k]["code"]] = MARKET_BLEND * (got[0] - valued[k][0])
    if report is not None:
        report["lift"] = {k: int(round(lift[c["code"]])) for k, c in comps.items() if c["code"] in lift and round(lift[c["code"]])}

    for k, c in sorted(comps.items(), key=lambda kv: (kv[1]["tier"], kv[0])):
        if k in out:
            continue
        if c["code"] in top:
            out[k] = (top[c["code"]] - step * max(0, c["tier"] - 1), "top division of the association")
            continue
        got = combine(k)
        if got:
            out[k] = (got[0] - step * max(0, c["tier"] - 1), got[1])
    return out


def transfer_moves(cat, comp_of_person: dict) -> dict:
    """{competition: [other competition, ...]} from the squads' "signed from" facts (club names that are unambiguous)."""
    import re
    from .identity import tokens
    clubs: dict = {}
    for cid, name, comp in cat.conn.execute("SELECT id, name, competition_id FROM clubs"):
        clubs.setdefault(tokens(name), set()).add(comp)
    moves: dict = {}
    for pid, note in cat.conn.execute("SELECT entity_id, raw_ref FROM provenance WHERE raw_ref LIKE '%signedFrom %'"):
        here = comp_of_person.get(pid)
        m = re.search(r"signedFrom ([^;]+)", note or "")
        there = clubs.get(tokens(m.group(1))) if m else None
        if here is None or not there or len(there) != 1:
            continue
        other = next(iter(there))
        if other is not None and other != here:
            moves.setdefault(here, []).append(other)
            moves.setdefault(other, []).append(here)
    return moves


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
    names = {code: country_key(name) for code, name in cat.conn.execute("SELECT code, name FROM associations")}
    elo = real_elo()
    info: dict = {}
    levels = competition_levels([(r[2], r[3], r[4], r[5], ability[r[0]] if r[1] else None) for r in rows], berth_scores(),
                                {c: elo[n] for c, n in names.items() if n in elo},
                                transfer_moves(cat, {r[0]: r[2] for r in rows}), info)
    lift = info.pop("lift", {})
    todo = [r for r in rows if not r[1] and r[2] in levels]
    spread = [np.std([ability[r[0]] for r in rows if r[1] and r[2] == k]) for k, v in levels.items() if v[1].startswith("market")]
    sd = float(np.median(spread)) if spread else 13.0
    raised = 0
    for r in rows:
        if r[1] and r[2] in lift:
            row = pt.row(int(r[0]))
            ab = min(195, ability[r[0]] + lift[r[2]])
            pt.cols["ability"][row] = ab
            pt.cols["potential"][row] = max(int(pt.cols["potential"][row]), estimate_potential(ab, max(15, int((w.calendar.today - int(r[6])) / 365.25))))
            raised += 1
    if not todo:
        w.version += 1
        return {"players": 0, "raised_with_values": raised, **info}
    ids = np.array([r[0] for r in todo], dtype=np.int64)
    u = _uniform(w.seed ^ 0x1EE7, ids, 2)
    noise = _normal(u[:, 0], u[:, 1]) * sd
    basis: dict = {}
    for r, z in zip(todo, noise.tolist()):
        level, why = levels[r[2]]
        age = (w.calendar.today - int(r[6])) / 365.25
        adj = next(a for limit, a in AGE_ADJ if age < limit)
        level += lift.get(r[2], 0)
        ab = int(np.clip(round(level + adj + z - (FRINGE if why.startswith("market") else 0)), 15, 190))
        row = pt.row(int(r[0]))
        pt.cols["ability"][row] = ab
        pt.cols["potential"][row] = estimate_potential(ab, max(15, int(age)))
        basis[why] = basis.get(why, 0) + 1
    w.version += 1
    return {"players": len(todo), "raised_with_values": raised, "leagues_lifted": len(lift), "basis": basis, "spread": round(sd, 1), **info}
