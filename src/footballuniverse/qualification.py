"""Berth allocation for international club competitions (stages E1-E3): who enters which round, and WHY.

Generic over confederations; everything specific is regulation data (``rounds[*].entry``):
* Access: ``reg['access'] == 'ranks'`` (UEFA: an entry covers the associations ranked a..b by the association coefficient,
  ``coefficients.access_ranking``) or ``'fixed'`` (CONMEBOL, Concacaf: an entry names its association; quotas are fixed by the
  regulation, no association ranking exists).
* A berth has a BASIS, resolved against what the world actually holds for the domestic season ``edition season + offset``:
  ``order`` k (league position k; passed down the table if that club already has a place), ``next`` (best-placed club of the
  table without a place: "aggregate table, best team not yet qualified"), ``cup`` (national cup winner, else passed to the
  league), ``zone`` (a sporting decision of the league's own format: Apertura/Clausura champion, conference winner,
  regular-season leader ... via ``stages.zone_clubs``; a world format without that decision passes the berth to the table,
  labelled). Tables of a season not finished at the allocation date are PROVISIONAL (labelled); seasons before the world are
  ESTIMATED from reputation (labelled ``estimated_initial``).
* Specials: title holders (rule ``vacate_if_qualified``: UEFA; ``extra``: CONMEBOL, the holder enters its round and its
  domestic berth passes down), European Performance Spots (UEFA), previous finalists' associations (Central American Cup).
* Exclusive groups (``competitions[*].group``): a club holds at most ONE place per group in an edition (Libertadores and
  Sudamericana are one group). Compatible competitions are separate groups (Recopa, Leagues Cup, the regional cups), so one
  club may hold a Libertadores place AND play the Recopa.
* Allocation stages (``reg['allocation']``): rounds are allocated on different dates (Concacaf: regional cups and the
  Leagues Cup in summer, the Champions Cup's domestic berths in December). A later stage sees every place already taken in
  the edition, including clubs that reached a round through another competition (flows), so a club qualifying twice
  passes its domestic berth down ("next eligible club").
Vacancies of special berths are filled from ``vacancy_chains`` (the direct entrant with the best seeding value of the
listed rounds moves up, cascading). Every entry records route, reason and basis.
"""
from __future__ import annotations

import numpy as np

POS = {"champion": 1, "runner_up": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7}


def _code_maps(w):
    at = w.tables["assocs"]
    return ({int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}, {at.str_cols["code"][i]: int(at.id[i]) for i in range(at.n)})


def top_league(w, aid: int, tier: int = 1) -> int:
    ct = w.tables["comps"]
    lg = np.nonzero((ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == tier))[0]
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
        # a club of another association playing in this pyramid (Wales -> England, Canada -> MLS): it may take the host
        # league's berths only if it actually plays in this association's league system
        comp = int(cl.cols["comp_id"][r])
        ct = w.tables["comps"]
        if comp and ct.has(comp) and int(ct.cols["assoc_id"][ct.row(comp)]) == aid:
            return True, f"registered with {code_of.get(reg_assoc)}; enters through the host pyramid (cross-pyramid rule)"
        return False, f"registered with {code_of.get(reg_assoc)}; not playing in this association's league"
    return False, f"registered with {code_of.get(reg_assoc)}: qualifies through its own association, not this league"


def _season_finished(w, comp: int, season: int) -> bool:
    sr = w.tables["season_results"]
    return bool(sr.n and np.any((sr.col("comp_id") == comp) & (sr.col("season") == season)))


def league_order(w, aid: int, season: int, initial: bool, tier: int = 1) -> tuple:
    """(clubs of the league best first, basis): final table of ``season``; the provisional table if that season is still
    running; otherwise estimated from reputation (labelled)."""
    comp = top_league(w, aid, tier)
    if not comp:
        return [], "no national league in the world"
    sr, cl = w.tables["season_results"], w.tables["clubs"]
    if sr.n and not initial:
        idx = np.nonzero((sr.col("comp_id") == comp) & (sr.col("season") == season))[0]
        if len(idx):
            o = idx[np.argsort(sr.cols["pos"][idx], kind="stable")]
            return [int(c) for c in sr.cols["club_id"][o].tolist()], f"final table {season}"
    if not initial:
        from . import stages
        try:
            prov = [c for c, _ in stages.final_order(w, comp, season)]
        except Exception:                               # no stage plan for that season in the world
            prov = []
        if prov:
            mem = set(int(c) for c in cl.ids()[(cl.col("comp_id") == comp) & (cl.col("alive") == 1)].tolist())
            rest = [c for c in _by_reputation(w, comp) if c not in set(prov)]
            return [c for c in prov if c in mem] + rest, f"PROVISIONAL table {season} on the allocation date (season not finished)"
    basis = "estimated_initial: order by reputation (no final table before the world)" if initial else \
        f"estimated: no {season} table of this league in the world (order by reputation)"
    order = _by_reputation(w, comp)
    if initial:
        real = [c for confed in w.meta.get("intl", {}).get("confeds", {}).values() for c in confed.get("participants", [])]
        first = [c for c in real if c in set(order)]
        if first:                                   # who really took part leads; their order among themselves is by reputation
            return [c for c in order if c in first] + [c for c in order if c not in first], \
                "participants of the real edition first (OpenFootball), order by reputation (estimated_initial)"
    return order, basis


def _by_reputation(w, comp: int) -> list:
    cl = w.tables["clubs"]
    mem = np.nonzero((cl.col("comp_id") == comp) & (cl.col("alive") == 1))[0]
    order = cl.ids()[mem[np.lexsort((cl.ids()[mem], -cl.col("reputation")[mem]))]]
    return [int(c) for c in order.tolist()]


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


def zone_holders(w, aid: int, season: int, initial: bool, name: str | None, zdef: dict | None, tier: int = 1) -> tuple:
    """(clubs, basis) of a sporting decision of the association's league (its format's own zone or an inline definition)."""
    if initial:
        return [], "estimated_initial: decision before the world not in the data (berth passes to the table)"
    comp = top_league(w, aid, tier)
    if not comp:
        return [], "no national league in the world"
    from . import stages
    try:
        spec = stages.season_spec(w, comp, season)
    except Exception:
        return [], f"no {season} season of this league in the world (berth passes to the table)"
    z = zdef
    if z is None:
        if name == "champion":
            ch = stages.champion(w, comp, season) if _season_finished(w, comp, season) else 0
            return ([ch], f"league champion {season}") if ch else ([], f"{season} champion not decided by the allocation date")
        z = (spec.get("outcome", {}).get("zones") or {}).get(name)
        if z is None:
            return [], f"the world's format of this league has no '{name}' (berth passes to the table; approximation)"
    try:
        clubs = stages.zone_clubs(w, comp, season, z)
    except Exception:
        clubs = []
    if not clubs:
        return [], f"'{name or z}' {season} not decided by the allocation date (berth passes to the table)"
    return [int(c) for c in clubs], f"{name or 'decision'} {season} (league format)"


# ------------------------------------------------------------------------------------------------------------ berths
def _comp_group(reg, comp: str) -> str:
    return reg["competitions"][comp].get("group", "main")


def zone_of(reg: dict, code: str) -> str:
    """Zone of an association in a zoned confederation (AFC West/East), '' if the regulation has no zones."""
    for z, codes in (reg.get("zones") or {}).items():
        if code in codes:
            return z
    return ""


def berths(reg: dict, ranking: list, rounds: list) -> dict:
    """code -> [berth] in the order the association fills them (prestige order). berth = {round, basis, label, real}."""
    tier = {k: v["tier"] for k, v in reg["competitions"].items()}
    order_in_comp: dict = {}
    for r in reg["rounds"]:
        order_in_comp.setdefault(r["comp"], []).append(r["id"])
    out: dict = {}
    if reg.get("access", "ranks") == "ranks":
        rank_of = {c: i + 1 for i, (c, _) in enumerate(ranking)}
        keyed: dict = {}
        for r in rounds:
            depth = -order_in_comp[r["comp"]].index(r["id"])            # later round of the competition = more prestigious
            for e in r.get("entry", []):
                if "pos" not in e:
                    continue
                a, b = e["ranks"]
                for code, rk in rank_of.items():
                    if a <= rk <= b:
                        if e["pos"] == "cup_winner":
                            keyed.setdefault(code, []).append(((tier[r["comp"]], 0, depth), {"round": r["id"], "basis": {"cup": "winner"}}))
                        else:
                            k = POS[e["pos"]]
                            keyed.setdefault(code, []).append(((tier[r["comp"]], 1, k), {"round": r["id"], "basis": {"order": k}}))
        for code, lst in keyed.items():
            lst.sort(key=lambda t: t[0])
            out[code] = [b for _, b in lst]
        return out
    # fixed quotas: the data lists every association's berths in its regulation order (best competition, best basis first)
    ids = {r["id"] for r in rounds}
    for r in reg["rounds"]:
        if r["id"] not in ids:
            continue
        for e in r.get("entry", []):
            if "assoc" not in e:
                continue
            for _ in range(int(e.get("count", 1))):
                out.setdefault(e["assoc"], []).append({"round": r["id"], "basis": e["basis"], "label": e.get("label", ""),
                                                       "real": e.get("real", "")})
    # best competition first, inside it the latest entry round first (group stage before qualifying), then data order
    pri = {r["id"]: (tier[r["comp"]], -order_in_comp[r["comp"]].index(r["id"])) for r in reg["rounds"]}
    for code in out:
        out[code].sort(key=lambda b: pri[b["round"]])
    return out


def _fill(w, reg, blist, code, aid, season, initial, taken: dict, pre: dict, excluded: list, group_of: dict):
    """Fill one association's berths. ``taken``: group -> {club: round}; ``pre``: group -> pre-assigned specials."""
    cache: dict = {}

    def table(off, tier=1):
        k = ("t", off, tier)
        if k not in cache:
            cache[k] = league_order(w, aid, season + off, initial, tier)
        return cache[k]

    elig: dict = {}

    def ok(c):
        if c not in elig:
            e, why = eligibility(w, c, aid)
            elig[c] = (e, why)
            if not e:
                excluded.append({"club": int(c), "assoc": code, "reason": why})
        return elig[c][0]

    out = []
    for b in blist:
        rid = b["round"]
        g = group_of[rid]
        tk, pr = taken.setdefault(g, {}), pre.get(g, {})
        free = lambda c: c not in tk and c not in pr and ok(c)        # noqa: E731
        bs = b["basis"]
        off = int(bs.get("season", -1))
        tier = int(bs.get("tier", 1))
        order, basis = table(off, tier)
        club, route, reason = 0, "", ""
        if "cup" in bs:
            cw, cbasis = cup_winner(w, aid, season + off, initial)
            if cw and free(cw):
                club, route, reason, basis = cw, "cup_winner", "domestic cup winner", cbasis
            else:
                for c in order:
                    if free(c):
                        why = "cup winner already qualified or not eligible" if cw else cbasis
                        club, route, reason = c, "cup_berth_to_league", f"cup berth passed to the best-placed club without a place ({why})"
                        break
        elif "zone" in bs or "zone_def" in bs:
            name = bs.get("zone")
            zc, zbasis = zone_holders(w, aid, season + off, initial, name, bs.get("zone_def"), tier)
            pick = next((c for c in zc if free(c)), 0)
            if pick:
                club, route, reason, basis = pick, f"zone:{name or 'decision'}", f"{name or 'decision'} of the domestic league", zbasis
            else:
                for c in order:
                    if free(c):
                        why = "holder already qualified or not eligible" if zc else zbasis
                        club, route, reason = c, "zone_to_table", f"berth passed to the best-placed club without a place ({why})"
                        break
        elif "order" in bs:
            k = int(bs["order"])
            for i, c in enumerate(order):
                if i >= k - 1 and free(c):
                    club, route = c, f"league:{k}"
                    reason = f"league position {k}" if i == k - 1 else f"league berth {k} passed down to position {i + 1}"
                    break
        else:                                                          # next: best-placed club without a place
            for i, c in enumerate(order):
                if free(c):
                    club, route, reason = c, "table_next", f"best-placed club without a place (position {i + 1})"
                    break
        e = {"club": int(club), "round": rid, "assoc": code, "basis": basis}
        if b.get("label"):
            e["label"] = b["label"]
        if b.get("real"):
            e["real_rule"] = b["real"]
        if club:
            tk[club] = rid
            e.update(route=route, reason=reason)
        else:
            e.update(route="vacant", reason="no eligible club for this berth (unknown is not absent: the world may lack this "
                                             "association's clubs or league)")
        out.append(e)
    return out


def _ranking(w, confed, season, reg, members):
    from . import coefficients
    if reg.get("access", "ranks") == "fixed":
        # members of the confederation that are not in the world (non-FIFA members such as Zanzibar or Reunion, or a
        # world without that association) keep their berths: vacant, labelled UNKNOWN (unknown is not absent)
        _, id_of = _code_maps(w)
        codes = sorted(c for c in {e["assoc"] for r in reg["rounds"] for e in r.get("entry", []) if "assoc" in e}
                       if c in members or c not in id_of)
        return [(c, 0.0) for c in codes], "fixed quotas of the regulation (no association ranking)"
    ranking, rstatus = coefficients.access_ranking(w, confed, season)
    return [(c, v) for c, v in ranking if c in members], rstatus


def allocate(w, confed: str, season: int, reg: dict, title_holders: dict, initial: bool, stage: str | None = None,
             prior: dict | None = None, finalists: dict | None = None) -> dict:
    """Allocate the rounds of one allocation ``stage`` (all rounds if the regulation has one stage). ``prior``: group ->
    {club: round} of places already held in the edition (earlier stages and flows)."""
    from . import coefficients, intl
    code_of, id_of = _code_maps(w)
    stages_ = reg.get("allocation") or [{"id": "main"}]
    stage = stage or stages_[0]["id"]
    rounds = [r for r in reg["rounds"] if r.get("alloc", stages_[0]["id"]) == stage and intl.active(r, season)]
    if reg.get("access") == "global":
        return allocate_global(w, confed, season, reg, rounds, prior or {})
    cf = w.tables["confeds"]
    conf_id = int(cf.ids()[list(cf.str_cols["code"]).index(confed)])
    at = w.tables["assocs"]
    members = {at.str_cols["code"][i] for i in range(at.n) if int(at.cols["confed_id"][i]) == conf_id}
    rids = {r["id"] for r in rounds}
    ranking, rstatus = _ranking(w, confed, season, reg, members)
    suspended = set(reg.get("suspended_associations", {}))
    blist = berths(reg, ranking, rounds)
    tier = {k: v["tier"] for k, v in reg["competitions"].items()}
    comp_of = {r["id"]: r["comp"] for r in reg["rounds"]}
    group_of = {r["id"]: _comp_group(reg, r["comp"]) for r in reg["rounds"]}
    # previous finalists' associations: one extra "next" berth each (data: entry previous_finalists)
    for r in rounds:
        for e in r.get("entry", []):
            if "previous_finalists" in e:
                for code in (finalists or {}).get(e["previous_finalists"], []):
                    if code in members:
                        blist.setdefault(code, []).append({"round": r["id"], "basis": {"next": True}, "label": f"{code} finalist extra",
                                                           "real": f"extra berth: association of a {e['previous_finalists']} finalist of the previous edition"})
    prior = prior or {}
    th_rule = reg.get("title_holder_rule", "vacate_if_qualified")

    def run(pre: dict):
        taken = {g: dict(v) for g, v in prior.items()}
        for g, v in pre.items():
            taken.setdefault(g, {}).update(v)
        entries, excluded = [], []
        for code, _v in ranking:
            if code in suspended:
                for b in blist.get(code, []):
                    entries.append({"club": 0, "round": b["round"], "assoc": code, "route": "vacant",
                                    "reason": f"association suspended: {reg['suspended_associations'][code]}", "basis": "regulation"})
                continue
            if code not in id_of:
                for b in blist.get(code, []):
                    entries.append({"club": 0, "round": b["round"], "assoc": code, "route": "vacant", "basis": "UNKNOWN",
                                    "reason": "association not in the world (unknown is not absent)"})
                continue
            entries += _fill(w, reg, blist.get(code, []), code, id_of[code], season, initial, taken,
                             {g: {} for g in pre}, excluded, group_of)
        return entries, taken, excluded

    e1, taken1, _ = run({})
    pre: dict = {}
    specials = []
    cl = w.tables["clubs"]
    th_round = {}
    in_quota_merged = []
    for r in rounds:
        for x in r.get("entry", []):
            if x.get("title_holder"):
                th_round.setdefault(x["title_holder"], []).append((r["id"], x.get("rule", th_rule), x.get("zone_rounds")))
    for comp, lst in th_round.items():
        th = title_holders.get(comp)
        for rid, rule, zr in lst:
            club = int(th.get("club") or 0) if th else 0
            if zr and club and cl.has(club):                 # the holder plays in its own zone (AFC West/East)
                rid = zr.get(zone_of(reg, code_of.get(int(cl.cols["assoc_id"][cl.row(club)]), "")), rid)
            g = group_of[rid]
            base = {"round": rid, "route": f"title_holder:{comp}", "basis": (th or {}).get("basis", "")}
            if not club or not cl.has(club):
                specials.append({**base, "club": 0, "assoc": "", "reason": (th or {}).get("note") or "title holder unknown in this world: berth vacant"})
                continue
            aid = int(cl.cols["assoc_id"][cl.row(club)])
            okk, why = eligibility(w, club, aid)
            via = taken1.get(g, {}).get(club)
            if not okk:
                specials.append({**base, "club": 0, "assoc": code_of.get(aid, ""), "reason": f"title holder not eligible ({why}): berth vacant"})
            elif rule == "vacate_if_qualified" and via and tier[comp_of[via]] <= tier[comp_of[rid]]:
                specials.append({**base, "club": 0, "assoc": code_of.get(aid, ""),
                                 "reason": f"title holder qualified through its league for {comp_of[via]}: berth vacant (rebalanced)"})
            elif rule == "in_quota" and via and tier[comp_of[via]] <= tier[comp_of[rid]]:
                in_quota_merged.append((club, comp))       # qualified through its league: no extra berth (AFC, CAF)
            elif club not in pre.get(g, {}) and club not in prior.get(g, {}):
                pre.setdefault(g, {})[club] = rid
                why = f"{comp} title holder" + ("; its domestic berth passes to the next club (extra berth rule)" if rule == "extra" and via else "")
                if rule == "in_quota":
                    # the holder takes one of its association's places in that competition: the association's last berth
                    # of the competition is withdrawn (AFC: "title holder counts in the quota"; CAF: at most 2 per association)
                    code = code_of.get(aid, "")
                    lst = blist.get(code, [])
                    k = max((i for i, b in enumerate(lst) if comp_of[b["round"]] == comp_of[rid]), default=None)
                    if k is not None:
                        lost = lst.pop(k)
                        why += f"; counts in {code}'s quota (its last {comp_of[rid]} berth, {lost['round']}, is withdrawn)"
                specials.append({**base, "club": club, "assoc": code_of.get(aid, ""), "reason": why})
    eps_rounds = [(r["id"], int(x["eps"])) for r in rounds for x in r.get("entry", []) if x.get("eps")]
    if eps_rounds:
        n_eps = sum(n for _, n in eps_rounds)
        rid = eps_rounds[0][0]
        g = group_of[rid]
        eps, est = coefficients.eps_associations(w, confed, season, n_eps)
        for code in eps:
            pick = 0
            if code in id_of and code not in suspended:
                order, _basis = league_order(w, id_of[code], season - 1, initial)
                for c in order:
                    via = taken1.get(g, {}).get(c)
                    if c in pre.get(g, {}) or (via and comp_of[via] == comp_of[rid]):
                        continue
                    if eligibility(w, c, id_of[code])[0]:
                        pick = c
                        break
            if pick:
                pre.setdefault(g, {})[pick] = rid
                specials.append({"club": pick, "round": rid, "assoc": code, "route": "eps", "basis": est,
                                 "reason": f"European Performance Spot of {code} (best-placed club not qualified for {comp_of[rid]})"})
            else:
                specials.append({"club": 0, "round": rid, "assoc": code, "route": "eps", "basis": est,
                                 "reason": f"European Performance Spot of {code}: no eligible club, berth vacant"})
    entries, taken, excluded = run(pre)
    for club, comp in in_quota_merged:
        for e in entries:
            if e["club"] == club:
                e["reason"] = f"{e['reason']}; also {comp} title holder (counts in the quota: no extra berth)"
    entries = specials + entries
    clubs = [e["club"] for e in entries if e["club"]]
    seed = coefficients.seed_values(w, confed, season, clubs)
    chains = reg.get("vacancy_chains", {})
    moves = []

    def fill_vacancy(rid, chain_key):
        zr = intl.round_def(reg, rid).get("zone")
        cands = [e for e in entries if e["club"] and e["round"] in chains.get(chain_key, []) and e["route"] not in ("moved_up",)
                 and group_of[e["round"]] == group_of[rid]              # never across competition groups (Recopa != Libertadores)
                 and (not zr or intl.round_def(reg, e["round"]).get("zone") == zr)]      # nor across zones (AFC West/East)
        if not cands:
            return
        best = max(cands, key=lambda e: (seed.get(e["club"], 0.0), int(cl.cols["reputation"][cl.row(e["club"])]), -e["club"]))
        old = best["round"]
        moves.append({"club": best["club"], "from": old, "to": rid, "reason": f"vacancy in {rid} ({chain_key})"})
        best["reason"] = f"{best['reason']}; moved up from {old} to fill a vacancy in {rid} (best seeding value of {', '.join(chains[chain_key])})"
        best["route_original"] = best["route"]
        best["round"] = rid
        taken.setdefault(group_of[rid], {})[best["club"]] = rid
        if old in chains:                                     # cascade: the berth it left is filled from further down
            fill_vacancy(old, old)

    for e in list(entries):
        if e["club"] == 0 and e["route"].startswith("title_holder:") and e["round"] in rids:
            fill_vacancy(e["round"], e["route"])
        elif e["club"] == 0 and e["route"] == "eps":
            fill_vacancy(e["round"], "eps")
    seen: dict = {}
    for e in entries:
        if e["club"]:
            g = group_of[e["round"]]
            assert e["club"] not in seen.get(g, set()) and e["club"] not in prior.get(g, {}), \
                f"club {e['club']} holds two places in the exclusive group {g}"
            seen.setdefault(g, set()).add(e["club"])
    direct: dict = {r["id"]: [] for r in rounds}
    for e in entries:
        if e["club"]:
            direct[e["round"]].append(e["club"])
    return {"ranking": [[c, v] for c, v in ranking], "ranking_status": rstatus, "entries": entries, "excluded": excluded,
            "moves": moves, "direct": direct, "seed_coef": {str(c): v for c, v in seed.items()}}


# ------------------------------------------------------------------------------------------------- global body (E5)
def champion(w, key: str, season: int) -> tuple:
    """(club, basis) of the winner of competition ``key`` ('UEFA:UCL') in that confederation's edition ``season``: the
    world's simulated final, else a real result before the world listed in the global body's data (``initial.champions``),
    else (0, UNKNOWN). Future official results are never invented."""
    st = w.meta.get("intl", {})
    for s_, win, *_ in st.get("history", {}).get(key, []):
        if int(s_) == int(season) and win:
            return int(win), f"simulated: won the {key} final of edition {season}"
    for c in st.get("confeds", {}).values():
        k = c.get("known_champions", {}).get(f"{key}:{int(season)}")
        if k:
            return int(k["club"]), k["basis"] if k["club"] else k.get("note", "UNKNOWN")
    return 0, f"UNKNOWN: no {key} winner of edition {season} in the world or in the data"


def _pathway_pool(w, confed: str, comp: str, seasons: list) -> set:
    """Clubs that took part in ``comp`` of ``confed`` in the given editions (the world's own records)."""
    st = w.meta.get("intl", {})
    out: set = set()
    try:
        from . import intl
        reg = intl.regulation(w, confed)
    except KeyError:
        return out
    rids = {r["id"] for r in reg["rounds"] if r["comp"] == comp}
    for s_ in seasons:
        ed = st.get("editions", {}).get(f"{confed}:{s_}")
        if not ed:
            continue
        for rid in rids:
            out |= set(int(c) for c in ed["rounds"][rid].get("entrants", []))
    return out


def allocate_global(w, confed: str, season: int, reg: dict, rounds: list, prior: dict) -> dict:
    """Entries of the global body's competitions (FIFA Intercontinental Cup, Club World Cup). Entry kinds:
    * ``champion_of`` 'CONF:COMP' + ``season`` offset (+ optional ``fallback`` 'CONF:COMP', labelled APPROXIMATION);
    * ``champions_of`` 'CONF:COMP' + ``seasons`` [a, b] offsets + ``quota`` + ``max_per_assoc``: the champions of those
      editions (one berth each; a club winning twice takes one), the rest by the confederation's own club ranking among the
      clubs of those editions (ranking pathway, ESTIMATED: FIFA's four-year ranking is approximated), at most
      ``max_per_assoc`` clubs per association (champions exempt);
    * ``host``: the host association's club, UNKNOWN while the host is not decided (vacant, never invented)."""
    from . import coefficients
    code_of, _ = _code_maps(w)
    cl = w.tables["clubs"]
    group_of = {r["id"]: _comp_group(reg, r["comp"]) for r in reg["rounds"]}
    taken = {g: dict(v) for g, v in prior.items()}
    entries = []

    def assoc(c):
        return code_of.get(int(cl.cols["assoc_id"][cl.row(c)]), "") if cl.has(c) else ""

    def ok(c):
        return bool(c) and cl.has(c) and int(cl.cols["alive"][cl.row(c)]) == 1

    for r in rounds:
        g = group_of[r["id"]]
        tk = taken.setdefault(g, {})
        for e in r.get("entry", []):
            base = {"round": r["id"], "label": e.get("label", ""), "real_rule": e.get("real", "")}
            if "champion_of" in e:
                s_ = season + int(e.get("season", -1))
                club, basis = champion(w, e["champion_of"], s_)
                route = f"champion:{e['champion_of']}"
                if not club and e.get("fallback"):
                    club, b2 = champion(w, e["fallback"], s_)
                    basis = f"APPROXIMATION ({e.get('fallback_note', 'qualifying competition not simulated')}): {b2}"
                    route = f"champion:{e['fallback']}"
                if ok(club) and club not in tk:
                    tk[club] = r["id"]
                    entries.append({**base, "club": club, "assoc": assoc(club), "route": route, "basis": basis,
                                    "reason": f"winner of {e['champion_of']} edition {s_}"})
                else:
                    entries.append({**base, "club": 0, "assoc": assoc(club) if club else "", "route": "vacant", "basis": basis,
                                    "reason": "already qualified" if club in tk else "winner unknown or not in the world: berth vacant"})
            elif "champions_of" in e:
                conf_, comp_ = e["champions_of"].split(":")
                a, b = e["seasons"]
                seasons = list(range(season + int(a), season + int(b) + 1))
                quota, cap = int(e["quota"]), int(e.get("max_per_assoc", 2))
                picked, per = [], {}
                for s_ in seasons:
                    club, basis = champion(w, e["champions_of"], s_)
                    if ok(club) and club not in tk and club not in picked and len(picked) < quota:
                        picked.append(club)
                        per[assoc(club)] = per.get(assoc(club), 0) + 1
                        tk[club] = r["id"]
                        entries.append({**base, "club": club, "assoc": assoc(club), "route": f"champion:{e['champions_of']}",
                                        "basis": basis, "reason": f"{e['champions_of']} winner of edition {s_} (champions pathway)"})
                    elif not club:
                        entries.append({**base, "club": 0, "assoc": "", "route": "champion_unknown", "basis": basis,
                                        "reason": f"{e['champions_of']} winner of edition {s_} unknown: its berth goes to the ranking pathway"})
                pool = sorted(c for c in _pathway_pool(w, conf_, comp_, seasons) if ok(c) and c not in tk)
                try:
                    vals = coefficients.seed_values(w, conf_, seasons[-1] + 1, pool) if pool else {}
                except KeyError:
                    vals = {}
                rep_ = {c: int(cl.cols["reputation"][cl.row(c)]) for c in pool}
                for c in sorted(pool, key=lambda c: (-vals.get(c, 0.0), -rep_[c], c)):
                    if len(picked) >= quota:
                        break
                    if per.get(assoc(c), 0) >= cap:
                        continue
                    picked.append(c)
                    per[assoc(c)] = per.get(assoc(c), 0) + 1
                    tk[c] = r["id"]
                    entries.append({**base, "club": c, "assoc": assoc(c), "route": f"ranking:{conf_}",
                                    "basis": f"ESTIMATED ranking pathway: {conf_} club ranking after edition {seasons[-1]} "
                                             f"({vals.get(c, 0.0)}), clubs of {e['champions_of']} {seasons[0]}-{seasons[-1]}",
                                    "reason": f"best-ranked club without a place, at most {cap} per association"})
                for _ in range(quota - len(picked)):
                    entries.append({**base, "club": 0, "assoc": "", "route": "vacant", "basis": "UNKNOWN",
                                    "reason": f"not enough eligible {conf_} clubs in the world for the pathway: berth vacant"})
            elif e.get("host"):
                entries.append({**base, "club": 0, "assoc": e.get("assoc", ""), "route": "host", "basis": e.get("status", "UNKNOWN"),
                                "reason": e.get("note", "host not decided: berth vacant (never invented)")})
    clubs = [x["club"] for x in entries if x["club"]]
    seed = coefficients.seed_values(w, confed, season, clubs) if clubs else {}
    direct: dict = {r["id"]: [] for r in rounds}
    for x in entries:
        if x["club"]:
            direct[x["round"]].append(x["club"])
    return {"ranking": [], "ranking_status": "no association ranking (global body)", "entries": entries, "excluded": [],
            "moves": [], "direct": direct, "seed_coef": {str(c): v for c, v in seed.items()}}
