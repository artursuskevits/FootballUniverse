"""Access-list allocation for international club competitions (stage E1): who enters which round, and WHY.

Generic over confederations: the berths are data (regulation ``rounds[*].entry``), the ranking comes from
``coefficients.access_ranking``. Steps for an edition (season S):
1. Association ranking (end of S-2) -> berths per association: league positions (champion..sixth) and the cup winner.
2. Per association, berths are filled in prestige order (top competition first; inside a competition the cup berth before
   league berths, league berths by position). A league berth for position k goes to the best club placed k-th or lower that
   holds no berth yet, so a cup winner who already qualified through the league passes its berth down the table (UEFA
   principle). Clubs that are not eligible (dead, reserve/B team, sanctioned, unlicensed, registered with another
   association without a cross-pyramid route) are skipped with a recorded reason.
3. Title holders and European Performance Spots: decided on a first pass; a title holder that qualifies for an equal or
   better competition through its league leaves its berth VACANT.
4. Vacancies are filled from the lower rounds of the same path (``vacancy_chains``): the direct entrant with the highest
   club coefficient moves up, cascading. Suspended associations' berths stay vacant.
5. No club ever holds two berths in one season (checked).
Every entry records route, reason and basis (real result / estimated / simulated) for the Browser (E7).
"""
from __future__ import annotations

import numpy as np

POS = {"champion": 1, "runner_up": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6}


def _code_maps(w):
    at = w.tables["assocs"]
    return ({int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}, {at.str_cols["code"][i]: int(at.id[i]) for i in range(at.n)})


def top_league(w, aid: int) -> int:
    ct = w.tables["comps"]
    lg = np.nonzero((ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == 1))[0]
    return int(ct.id[lg[0]]) if len(lg) else 0


def eligibility(w, club: int, aid: int) -> tuple:
    """(eligible, reason) for an international club berth of association ``aid``."""
    cl = w.tables["clubs"]
    if not cl.has(int(club)):
        return False, "club not in the world"
    r = cl.row(int(club))
    if cl.cols["alive"][r] != 1:
        return False, "club no longer exists"
    if int(cl.cols["team_type"][r]) != 0:
        return False, "reserve/B/youth team (never takes an international club berth)"
    s = w.meta.get("intl_sanctions", {}).get(str(int(club)))
    if s:
        return False, f"sanctioned: {s}"
    if w.meta.get("intl_licences", {}).get(str(int(club))) is False:
        return False, "no licence for international club competitions"
    reg_assoc = int(cl.cols["assoc_id"][r])
    if reg_assoc == aid:
        return True, ""
    from . import regulations
    code_of, _ = _code_maps(w)
    route = regulations.cross_pyramid_route(regulations.snapshot(w), code_of.get(reg_assoc, ""))
    if route in ("host_pyramid", "own_and_host"):
        return True, f"registered with {code_of.get(reg_assoc)}; enters through the host pyramid (cross-pyramid rule)"
    return False, f"registered with {code_of.get(reg_assoc)}: qualifies through its own association, not this league"


def league_order(w, aid: int, season: int, initial: bool) -> tuple:
    """(clubs of the top league best first, basis). Final table of ``season`` when the world has it; otherwise estimated
    from reputation (labelled)."""
    comp = top_league(w, aid)
    if not comp:
        return [], "no national league in the world"
    sr, cl = w.tables["season_results"], w.tables["clubs"]
    if sr.n and not initial:
        idx = np.nonzero((sr.col("comp_id") == comp) & (sr.col("season") == season))[0]
        if len(idx):
            o = idx[np.argsort(sr.cols["pos"][idx], kind="stable")]
            return [int(c) for c in sr.cols["club_id"][o].tolist()], f"final table {season}"
    mem = np.nonzero((cl.col("comp_id") == comp) & (cl.col("alive") == 1))[0]
    order = cl.ids()[mem[np.lexsort((cl.ids()[mem], -cl.col("reputation")[mem]))]]
    basis = "estimated_initial: order by reputation (no final table before the world)" if initial else \
        f"estimated: the {season} season was not finished by the allocation date (order by reputation)"
    return [int(c) for c in order.tolist()], basis


def cup_winner(w, aid: int, season: int, initial: bool) -> tuple:
    if initial:
        return 0, "estimated_initial: cup winner before the world not in the data (berth passes to the league)"
    from . import cups as C
    ct, cu = w.tables["comps"], w.tables["cups"]
    cp = ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 1) & (ct.col("tier") == 1)]
    if not len(cp) or not cu.n:
        return 0, "no national cup in the world (berth passes to the league)"
    s = np.nonzero(np.isin(cu.col("comp_id"), cp) & (cu.col("season") == season) & (cu.col("state") == 1) & (cu.col("ctype") == C.CUP_NATIONAL))[0]
    if not len(s):
        return 0, f"cup {season} not decided by the allocation date (berth passes to the league)"
    return int(cu.cols["winner"][s[0]]), f"cup winner {season}"


def _berths(reg: dict, ranking: list) -> dict:
    """code -> [(prestige key, round id, kind, k)] in prestige order."""
    rank_of = {c: i + 1 for i, (c, _) in enumerate(ranking)}
    tier = {k: v["tier"] for k, v in reg["competitions"].items()}
    order_in_comp: dict = {}
    for r in reg["rounds"]:
        order_in_comp.setdefault(r["comp"], []).append(r["id"])
    out: dict = {}
    for r in reg["rounds"]:
        depth = -order_in_comp[r["comp"]].index(r["id"])            # later round of the competition = more prestigious
        for e in r.get("entry", []):
            if "pos" not in e:
                continue
            a, b = e["ranks"]
            for code, rk in rank_of.items():
                if a <= rk <= b:
                    if e["pos"] == "cup_winner":
                        key = (tier[r["comp"]], 0, depth)
                        out.setdefault(code, []).append((key, r["id"], "cup", 0))
                    else:
                        k = POS[e["pos"]]
                        out.setdefault(code, []).append(((tier[r["comp"]], 1, k), r["id"], "league", k))
    for code in out:
        out[code].sort(key=lambda t: t[0])
    return out


def _fill(w, berths, code, aid, season, initial, taken: dict, pre: dict, excluded: list):
    """Fill one association's berths. ``taken`` club -> round id (whole edition); ``pre`` = pre-assigned specials."""
    order, basis = league_order(w, aid, season, initial)
    cw, cbasis = cup_winner(w, aid, season, initial)
    out = []
    elig_cache = {}

    def ok(c):
        if c not in elig_cache:
            e, why = eligibility(w, c, aid)
            elig_cache[c] = (e, why)
            if not e:
                excluded.append({"club": int(c), "assoc": code, "reason": why})
        return elig_cache[c][0]

    for _key, rid, kind, k in berths:
        club, route, reason, b = 0, "", "", basis
        if kind == "cup":
            if cw and cw not in taken and cw not in pre and ok(cw):
                club, route, reason, b = cw, "cup_winner", "domestic cup winner", cbasis
            else:
                for c in order:
                    if c not in taken and c not in pre and ok(c):
                        why = "cup winner already qualified" if cw else cbasis
                        club, route, reason = c, "cup_berth_to_league", f"cup berth passed to the best-placed club without a berth ({why})"
                        break
        else:
            for i, c in enumerate(order):
                if i >= k - 1 and c not in taken and c not in pre and ok(c):
                    club, route = c, f"league:{k}"
                    reason = f"league position {k}" if i == k - 1 else f"league berth {k} passed down to position {i + 1}"
                    break
        if club:
            taken[club] = rid
            out.append({"club": int(club), "round": rid, "assoc": code, "route": route, "reason": reason, "basis": b})
        else:
            out.append({"club": 0, "round": rid, "assoc": code, "route": "vacant", "reason": "no eligible club for this berth", "basis": basis})
    return out


def allocate(w, confed: str, season: int, reg: dict, title_holders: dict, initial: bool) -> dict:
    from . import coefficients
    code_of, id_of = _code_maps(w)
    cf = w.tables["confeds"]
    conf_id = int(cf.ids()[list(cf.str_cols["code"]).index(confed)])
    at = w.tables["assocs"]
    members = {at.str_cols["code"][i] for i in range(at.n) if int(at.cols["confed_id"][i]) == conf_id}
    ranking, rstatus = coefficients.access_ranking(w, confed, season)
    ranking = [(c, v) for c, v in ranking if c in members]
    suspended = set(reg.get("suspended_associations", {}))
    berths = _berths(reg, ranking)
    tier = {k: v["tier"] for k, v in reg["competitions"].items()}
    comp_of = {r["id"]: r["comp"] for r in reg["rounds"]}
    lp_of = {r["comp"]: r["id"] for r in reg["rounds"] if r["type"] == "league_phase"}
    th_round = {"UCL": lp_of.get("UCL"), "UEL": lp_of.get("UCL"), "UECL": lp_of.get("UEL")}

    def run(pre: dict):
        taken = dict(pre)
        entries, excluded = [], []
        for code, _v in ranking:
            if code in suspended:
                for _k, rid, kind, k in berths.get(code, []):
                    entries.append({"club": 0, "round": rid, "assoc": code, "route": "vacant",
                                    "reason": f"association suspended: {reg['suspended_associations'][code]}", "basis": "regulation"})
                continue
            if code not in id_of:
                continue
            entries += _fill(w, berths.get(code, []), code, id_of[code], season - 1, initial, taken, pre, excluded)
        return entries, taken, excluded

    # pass 1: league/cup berths only -> who of the title holders / EPS associations needs a special berth
    e1, taken1, _ = run({})
    pre: dict = {}
    specials = []
    cl = w.tables["clubs"]
    for comp in ("UCL", "UEL", "UECL"):
        th = title_holders.get(comp)
        rid = th_round.get(comp)
        if not rid or not any(x.get("title_holder") == comp for r in reg["rounds"] for x in r.get("entry", [])):
            continue
        club = int(th.get("club") or 0) if th else 0
        if not club or not cl.has(club):
            specials.append({"club": 0, "round": rid, "assoc": "", "route": f"title_holder:{comp}", "basis": (th or {}).get("basis", ""),
                             "reason": (th or {}).get("note") or "title holder unknown in this world: berth vacant"})
            continue
        aid = int(cl.cols["assoc_id"][cl.row(club)])
        okk, why = eligibility(w, club, aid)
        via = taken1.get(club)
        if not okk:
            specials.append({"club": 0, "round": rid, "assoc": code_of.get(aid, ""), "route": f"title_holder:{comp}", "basis": th.get("basis", ""),
                             "reason": f"title holder not eligible ({why}): berth vacant"})
        elif via and tier[comp_of[via]] <= tier[comp_of[rid]]:
            specials.append({"club": 0, "round": rid, "assoc": code_of.get(aid, ""), "route": f"title_holder:{comp}", "basis": th.get("basis", ""),
                             "reason": f"title holder qualified through its league for {comp_of[via]}: berth vacant (rebalanced)"})
        elif club not in pre:
            pre[club] = rid
            specials.append({"club": club, "round": rid, "assoc": code_of.get(aid, ""), "route": f"title_holder:{comp}",
                             "basis": th.get("basis", ""), "reason": f"{comp} title holder"})
    n_eps = sum(int(x.get("eps", 0)) for r in reg["rounds"] for x in r.get("entry", []))
    if n_eps:
        eps, est = coefficients.eps_associations(w, confed, season, n_eps)
        for code in eps:
            rid = lp_of["UCL"]
            pick = 0
            if code in id_of and code not in suspended:
                order, basis = league_order(w, id_of[code], season - 1, initial)
                for c in order:
                    via = taken1.get(c)
                    if c in pre or (via and comp_of[via] == "UCL"):
                        continue
                    if eligibility(w, c, id_of[code])[0]:
                        pick = c
                        break
            if pick:
                pre[pick] = rid
                specials.append({"club": pick, "round": rid, "assoc": code, "route": "eps", "basis": est,
                                 "reason": f"European Performance Spot of {code} (best-placed club not qualified for the UCL)"})
            else:
                specials.append({"club": 0, "round": rid, "assoc": code, "route": "eps", "basis": est,
                                 "reason": f"European Performance Spot of {code}: no eligible club, berth vacant"})
    entries, taken, excluded = run(pre)
    entries = specials + entries
    clubs = [e["club"] for e in entries if e["club"]]
    seed = coefficients.club_coefficients(w, confed, season - 1, clubs)
    # vacancies from the special berths: highest club coefficient from the chain's rounds moves up, cascading
    chains = reg.get("vacancy_chains", {})
    moves = []

    def fill_vacancy(rid, chain_key):
        cands = [e for e in entries if e["club"] and e["round"] in chains.get(chain_key, []) and e["route"] not in ("moved_up",)]
        if not cands:
            return
        best = max(cands, key=lambda e: (seed.get(e["club"], 0.0), int(cl.cols["reputation"][cl.row(e["club"])]), -e["club"]))
        old = best["round"]
        moves.append({"club": best["club"], "from": old, "to": rid, "reason": f"vacancy in {rid} ({chain_key})"})
        best["reason"] = f"{best['reason']}; moved up from {old} to fill a vacancy in {rid} (highest club coefficient of {', '.join(chains[chain_key])})"
        best["route_original"] = best["route"]
        best["round"] = rid
        taken[best["club"]] = rid
        if old in chains:                                     # cascade: the berth it left is filled from further down
            fill_vacancy(old, old)

    for e in list(entries):
        if e["club"] == 0 and e["route"].startswith("title_holder:"):
            fill_vacancy(e["round"], e["route"])
        elif e["club"] == 0 and e["route"] == "eps":
            fill_vacancy(e["round"], "eps")
    seen = set()
    for e in entries:
        if e["club"]:
            assert e["club"] not in seen, f"club {e['club']} holds two berths"
            seen.add(e["club"])
    direct: dict = {r["id"]: [] for r in reg["rounds"]}
    for e in entries:
        if e["club"]:
            direct[e["round"]].append(e["club"])
    return {"ranking": [[c, v] for c, v in ranking], "ranking_status": rstatus, "entries": entries, "excluded": excluded,
            "moves": moves, "direct": direct, "seed_coef": {str(c): v for c, v in seed.items()}}
