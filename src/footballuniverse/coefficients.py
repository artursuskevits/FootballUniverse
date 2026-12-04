"""Confederation coefficients (stage E1/E2): association and club coefficients computed from the world's own history.

Rules are data (``data/intl_<confed>_v1.json`` -> ``coefficients``); nothing here is specific to one confederation except
what the data says. Distinct notions, never mixed:
* association coefficient: sum of the association's season values over ``window`` seasons (access-list ranking, EPS);
* club coefficient: max(own points over ``window`` seasons, ``club_floor_share`` x association coefficient) (draw seeding);
* sporting strength (ability), reputation and national-team Elo live elsewhere and are not used here, except reputation as
  the labelled tie-break between equal club coefficients in seeding.

Season values are DERIVED from match history + the edition records in ``w.meta['intl']`` (no separate state), so a reloaded
world computes the same values. Seasons before the world: the data's real five-season totals split evenly (ESTIMATED
split, labelled); club points before the world are unknown (0, so the floor applies: ESTIMATED).
"""
from __future__ import annotations

import math

import numpy as np


def _trunc(x: float, nd: int) -> float:
    f = 10 ** nd
    return math.floor(x * f + 1e-9) / f


def _lp_bonus(cfg: dict, rank: int) -> float:
    b = float(cfg.get("participation", 0.0))
    for a, z, amt in cfg.get("per_place", []):
        b += amt * max(0, z - max(rank, a) + 1)
    return b


def season_points(w, confed: str, season: int) -> dict:
    """{'club': {club: pts}, 'assoc': {code: pts}, 'clubs': {code: n entered}, 'value': {code: season value}} of one
    simulated edition, or None if the world holds no such edition."""
    from . import intl
    st = w.meta.get("intl", {})
    ed = st.get("editions", {}).get(f"{confed}:{season}")
    if not ed:
        return None
    reg = intl.regulation(w, confed)
    rules = reg["coefficients"]
    mt = w.tables["matches"]
    comps = st["confeds"][confed]["comps"]
    assoc_of = {int(e["club"]): e["assoc"] for e in ed["entries"] if e.get("club")}
    in_lp = set()
    for r in reg["rounds"]:
        if r["type"] == "league_phase":
            in_lp |= set(int(c) for c in ed["rounds"][r["id"]].get("entrants", []))
    main = set(rules["main_phases"])
    club: dict = {}
    assoc: dict = {}
    sel = (mt.col("season") == season) & (mt.col("status") == 1) if mt.n else np.zeros(0, dtype=bool)
    for r in reg["rounds"]:
        comp = int(comps[r["comp"]])
        si = intl.stage_index(reg, r["id"])
        qual = r["phase"] not in main or (r.get("pairing") == "lp_kpo" and rules.get("kpo_counts_as") == "qualifying")
        wp, dp = rules["match_points"]["qualifying" if qual else "main"]
        idx = np.nonzero(sel & (mt.col("comp_id") == comp) & (mt.col("stage") == si))[0] if mt.n else []
        for i in idx.tolist() if len(idx) else []:
            h, a = int(mt.cols["home"][i]), int(mt.cols["away"][i])
            hg, ag = int(mt.cols["hg"][i]), int(mt.cols["ag"][i])
            # extra time counts as part of the match; a shoot-out does not change the result for coefficient points
            ph = wp if hg > ag else dp if hg == ag else 0.0
            pa = wp if ag > hg else dp if hg == ag else 0.0
            for c, p in ((h, ph), (a, pa)):
                code = assoc_of.get(c)
                if code is None:
                    continue
                assoc[code] = assoc.get(code, 0.0) + p
                if not qual or c not in in_lp:             # qualifying points count for a club only if it never reached a league phase
                    club[c] = club.get(c, 0.0) + p
        rd = ed["rounds"][r["id"]]
        if r["type"] == "league_phase" and rd.get("order"):
            bcfg = rules["lp_bonus"][reg["competitions"][r["comp"]]["lp_bonus"]]
            for rank, c in enumerate(rd["order"], 1):
                c = int(c)
                b = _lp_bonus(bcfg, rank)
                code = assoc_of.get(c)
                if code is None:
                    continue
                assoc[code] = assoc.get(code, 0.0) + b
                club[c] = club.get(c, 0.0) + max(b, float(bcfg.get("club_minimum", 0.0)))
        if r["phase"] == "knockout" and r.get("pairing") != "lp_kpo" and rd.get("state", 0) >= 1:
            kb = float(reg["competitions"][r["comp"]]["ko_bonus"])
            for c in rd.get("entrants", []):
                c = int(c)
                code = assoc_of.get(c)
                if code is None:
                    continue
                assoc[code] = assoc.get(code, 0.0) + kb
                club[c] = club.get(c, 0.0) + kb
    clubs: dict = {}
    for c, code in assoc_of.items():
        clubs[code] = clubs.get(code, 0) + 1
    nd = int(rules.get("truncate", 3))
    value = {code: _trunc(assoc.get(code, 0.0) / n, nd) for code, n in clubs.items() if n}
    return {"club": club, "assoc": assoc, "clubs": clubs, "value": value}


def _prior_value(w, confed: str, code: str, season: int):
    """Season value before the world (real five-season total / window, ESTIMATED split) or None."""
    from . import intl
    reg = intl.regulation(w, confed)
    init = reg["initial"]
    s0 = int(init["season"])
    win = int(reg["coefficients"]["window"])
    lag = int(reg["coefficients"]["access_lag"])
    last_real = s0 - lag                             # the ranking of edition s0 covers seasons s0-lag-win+1 .. s0-lag
    if season >= s0:
        return None
    total = dict((c, float(v)) for c, v in init["ranking"]).get(code)
    if total is None:
        return None
    # seasons inside the ranking window: the real total split evenly; seasons between the ranking and the world (e.g. 2025/26
    # for a 2026 world): the real value is not in the data -> the same even split. Both ESTIMATED.
    del last_real
    return total / win


def association_values(w, confed: str, season: int) -> tuple:
    """({code: season value}, status) for one season: simulated, or the ESTIMATED prior split."""
    sp = season_points(w, confed, season)
    if sp is not None and w.meta["intl"]["editions"][f"{confed}:{season}"].get("finished"):
        return sp["value"], "simulated"
    from . import intl
    reg = intl.regulation(w, confed)
    out = {}
    for code, _ in reg["initial"]["ranking"]:
        v = _prior_value(w, confed, code, season)
        if v is not None:
            out[code] = v
    if sp is not None:                               # an edition still running: its points so far (provisional)
        for code, v in sp["value"].items():
            out[code] = v
        return out, "provisional"
    return out, "estimated_prior"


def association_coefficient(w, confed: str, end_season: int) -> dict:
    """{code: coefficient} after season ``end_season`` (window seasons ending with it)."""
    from . import intl
    reg = intl.regulation(w, confed)
    win = int(reg["coefficients"]["window"])
    tot: dict = {}
    for s in range(end_season - win + 1, end_season + 1):
        vals, _ = association_values(w, confed, s)
        for code, v in vals.items():
            tot[code] = tot.get(code, 0.0) + v
    nd = int(reg["coefficients"].get("truncate", 3))
    return {c: _trunc(v, nd) for c, v in tot.items()}


def access_ranking(w, confed: str, season: int) -> tuple:
    """[(code, coefficient)] best first, used for the access list of edition ``season``; plus its status."""
    from . import intl
    reg = intl.regulation(w, confed)
    lag = int(reg["coefficients"]["access_lag"])
    init = reg["initial"]
    if season == int(init["season"]):
        return [(c, float(v)) for c, v in init["ranking"]], init["ranking_status"]
    co = association_coefficient(w, confed, season - lag)
    order = sorted(co.items(), key=lambda kv: (-kv[1], kv[0]))
    s0 = int(init["season"])
    if season - lag < s0:
        status = "ESTIMATED: real five-season totals split evenly (no simulated season in the window yet)"
    elif season - lag >= s0 + int(reg["coefficients"]["window"]) - 1:
        status = "simulated"
    else:
        status = "mixed: simulated seasons + ESTIMATED prior split"
    return order, status


def eps_associations(w, confed: str, season: int, n: int) -> tuple:
    """The ``n`` associations with the best season value of the previous season (European Performance Spots)."""
    from . import intl
    reg = intl.regulation(w, confed)
    init = reg["initial"]
    if season == int(init["season"]):
        return list(init["eps"]["associations"])[:n], init["eps"]["status"]
    vals, status = association_values(w, confed, season - 1)
    order = sorted(vals.items(), key=lambda kv: (-kv[1], kv[0]))
    return [c for c, _ in order[:n]], ("simulated" if status == "simulated" else "ESTIMATED")


def club_coefficients(w, confed: str, end_season: int, clubs) -> dict:
    """{club: coefficient} after season ``end_season``: max(own points over the window, floor share x association)."""
    from . import intl
    reg = intl.regulation(w, confed)
    win = int(reg["coefficients"]["window"])
    share = float(reg["coefficients"]["club_floor_share"])
    own: dict = {}
    for s in range(end_season - win + 1, end_season + 1):
        sp = season_points(w, confed, s)
        if sp:
            for c, p in sp["club"].items():
                own[c] = own.get(c, 0.0) + p
    ac = association_coefficient(w, confed, end_season)
    cl, at = w.tables["clubs"], w.tables["assocs"]
    code_of = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    nd = int(reg["coefficients"].get("truncate", 3))
    out = {}
    for c in clubs:
        c = int(c)
        code = code_of.get(int(cl.cols["assoc_id"][cl.row(c)])) if cl.has(c) else None
        out[c] = _trunc(max(own.get(c, 0.0), share * ac.get(code, 0.0)), nd)
    return out


# ------------------------------------------------------------------------------------------------ generic (stage E3)
def ranking_type(reg: dict) -> str:
    return reg.get("coefficients", {}).get("type", "uefa")


def club_points_ranking(w, confed: str, end_season: int, clubs) -> dict:
    """{club: points} of a confederation's OWN club ranking (type ``club_points``): per match points (data) in the
    confederation's competitions over ``window`` seasons, plus a per-round bonus for reaching a round (data), from the
    world's own history. The real rankings (CONMEBOL Ranking de Clubes, Concacaf Club Ranking) also count pre-world history
    and domestic titles; their formulas were not readable (official PDFs refused): SYNTHETIC approximation of the same
    idea, labelled. Clubs with no history get 0; the seeding tie-break is then reputation (labelled ESTIMATED)."""
    from . import intl
    reg = intl.regulation(w, confed)
    rules = reg["coefficients"]
    win = int(rules.get("window", 10))
    wp, dp = rules.get("match_points", [3.0, 1.0])
    st = w.meta.get("intl", {})
    comps = {int(c) for c in st.get("confeds", {}).get(confed, {}).get("comps", {}).values()}
    mt = w.tables["matches"]
    want = set(int(c) for c in clubs)
    pts = {c: 0.0 for c in want}
    if mt.n and comps:
        sel = np.isin(mt.col("comp_id"), list(comps)) & (mt.col("status") == 1) & (mt.col("season") > end_season - win) & \
            (mt.col("season") <= end_season)
        for i in np.nonzero(sel)[0].tolist():
            h, a = int(mt.cols["home"][i]), int(mt.cols["away"][i])
            hg, ag = int(mt.cols["hg"][i]), int(mt.cols["ag"][i])
            if h in want:
                pts[h] += wp if hg > ag else dp if hg == ag else 0.0
            if a in want:
                pts[a] += wp if ag > hg else dp if hg == ag else 0.0
    bonus = rules.get("round_bonus", {})
    for s in range(end_season - win + 1, end_season + 1):
        ed = st.get("editions", {}).get(f"{confed}:{s}")
        if not ed:
            continue
        for rid, b in bonus.items():
            for c in ed["rounds"].get(rid, {}).get("entrants", []):
                if int(c) in want:
                    pts[int(c)] += float(b)
    return {c: round(v, 3) for c, v in pts.items()}


def seed_values(w, confed: str, season: int, clubs) -> dict:
    """Seeding value of each club for an edition: UEFA club coefficient (end of the previous season) or the confederation's
    own club ranking. Never the UEFA system outside UEFA."""
    from . import intl
    reg = intl.regulation(w, confed)
    if ranking_type(reg) == "uefa":
        return club_coefficients(w, confed, season - 1, clubs)
    return club_points_ranking(w, confed, season - 1, clubs)
