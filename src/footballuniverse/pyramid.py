"""Football pyramids (subphase C): divisions, movement rules, inter-division play-offs, eligibility, regional groups.

A pyramid is DATA per association (``assign``), resolved to competition ids and kept immutable in
``w.meta['pyramid_registry'][key]``; the pyramid used by a season is snapshotted at its start (``season_pyramids``).
Without an assigned pyramid the association uses the labelled ENGINE DEFAULT (``default_spec``): the old rule (up to two
direct swaps between consecutive single-division tiers, closed tiers excluded); tiers with several divisions get NO movement
("unknown", never an invented rule).

spec = {
  "key", "origin", "status",
  "divisions": {id: {"comp": comp id, "tier": t, "regions": [region codes], "closed": bool}},
  "movements": [                                     # applied in order at the association's season close
     {"id", "type": "direct", "from": div, "to": div | [divs], "zone": zone, "assign": "region|origin|balance",
      "if_ineligible": "next_eligible" | "skip"},
     {"id", "type": "playoff", "upper": div, "lower": div | [divs], "participants": [{"division": d, "zone": zone}, ...],
      "format": {stages... (formats.py; "seed" parts = positions in the participant list)}, "winners": zone of the play-off
      format (default "champion"), "if_ineligible": "next_eligible" | "skip"}
  ],
  "eligibility": {"reserve_max_tier": t, "reserve_below_first_team": bool, "reserve_same_division": bool,
                  "vacancy": "promote_next" | "none"},
  "rebalance": [{"divisions": [...], "mode": "region" | "balance"}],
  "suspended_seasons": [season, ...]                 # temporary absence of promotion/relegation
}
zone = a name of the division format's ``outcome.zones`` or an inline zone ({"order": true, "pos"|"from_bottom": [a, b]},
{"table": stage, ...}, {"winner_of": stage}).

Sporting merit and the RIGHT to move are separate: a club in a promotion zone that is not eligible (reserve-team rule,
licence data in ``w.meta['licences'][club] = {"max_tier": t, "source": ...}``) is denied (``PromotionDenied``) and, if the
rule says so, the place passes to the next eligible club.
"""
from __future__ import annotations

import copy

import numpy as np

from . import formats, stages
from .ids import Kind

KIND_PLAYOFF = 4
DEFAULT_KEY = "engine-default:pyramid"


class PyramidError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------------- spec
def default_spec(w, aid: int) -> dict:
    """The engine default (labelled): old swap rule between consecutive single-division tiers."""
    from . import regulations
    from .competitions import runtime
    rt = runtime(w)
    ct, cl, at = w.tables["comps"], w.tables["clubs"], w.tables["assocs"]
    code = at.str_cols["code"][at.row(aid)]
    by_tier: dict = {}
    for c in rt.comps_of_assoc.get(aid, []):
        by_tier.setdefault(int(ct.cols["tier"][ct.row(c)]), []).append(c)
    divs = {f"T{t}" if len(cs) == 1 else f"T{t}-{i + 1}": {"comp": c, "tier": t}
            for t, cs in by_tier.items() for i, c in enumerate(cs)}
    mv = []
    tiers = sorted(by_tier)
    for t1, t2 in zip(tiers, tiers[1:]):
        if len(by_tier[t1]) != 1 or len(by_tier[t2]) != 1 or t2 != t1 + 1:
            continue                                        # regional/parallel divisions: movement unknown, none invented
        if regulations.is_closed(w, code, t1):
            continue
        n1 = int(((cl.col("comp_id") == by_tier[t1][0]) & (cl.col("alive") == 1)).sum())
        n2 = int(((cl.col("comp_id") == by_tier[t2][0]) & (cl.col("alive") == 1)).sum())
        k = min(2, n1 // 4, n2 // 4) or (1 if min(n1, n2) >= 2 else 0)
        if k:
            mv.append({"id": f"down{t1}", "type": "direct", "from": f"T{t1}", "to": f"T{t2}", "zone": {"order": True, "from_bottom": [1, k]}, "if_ineligible": "skip"})
            mv.append({"id": f"up{t2}", "type": "direct", "from": f"T{t2}", "to": f"T{t1}", "zone": {"order": True, "pos": [1, k]}, "if_ineligible": "next_eligible"})
    return normalise({"key": DEFAULT_KEY, "origin": "engine default (old swap rule; not a regulation)", "status": "SYNTHETIC",
                      "divisions": divs, "movements": mv})


def normalise(spec: dict) -> dict:
    s = copy.deepcopy(spec)
    divs = s.get("divisions") or {}
    if not s.get("key"):
        raise PyramidError("pyramid needs a key")
    if not divs and s.get("movements"):
        raise PyramidError("movements need divisions")         # no divisions = association without a league (valid)
    for mv in s.setdefault("movements", []):
        t = mv.setdefault("type", "direct")
        mv.setdefault("if_ineligible", "next_eligible" if t == "direct" else "next_eligible")
        touched = ([mv["from"]] + (mv["to"] if isinstance(mv["to"], list) else [mv["to"]])) if t == "direct" else \
            [mv["upper"]] + (mv["lower"] if isinstance(mv["lower"], list) else [mv["lower"]]) + [p["division"] for p in mv["participants"]]
        for d in touched:
            if d not in divs:
                raise PyramidError(f"movement {mv.get('id')}: unknown division {d}")
            if divs[d].get("closed"):
                raise PyramidError(f"movement {mv.get('id')}: division {d} is closed (no promotion/relegation)")
        if t == "playoff":
            mv.setdefault("winners", "champion")
            fmt = dict(mv["format"])
            fmt.setdefault("key", f"{s['key']}:{mv['id']}")
            mv["format"] = formats.normalise(fmt)
    el = s.setdefault("eligibility", {})
    el.setdefault("reserve_max_tier", 0)
    el.setdefault("reserve_below_first_team", True)
    el.setdefault("reserve_same_division", False)
    el.setdefault("vacancy", "promote_next")
    s.setdefault("rebalance", [])
    s.setdefault("suspended_seasons", [])
    s.setdefault("origin", "unspecified")
    s.setdefault("status", "UNKNOWN")
    return s


def assign(w, aid: int, spec: dict) -> str:
    """Assign a pyramid to an association (effective from its next season start). Creates the play-off competitions."""
    spec = normalise(spec)
    ct, at = w.tables["comps"], w.tables["assocs"]
    ar = at.row(aid)
    for mv in spec["movements"]:
        if mv["type"] != "playoff" or mv.get("comp"):
            continue
        cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
        up = spec["divisions"][mv["upper"]]
        ct.append(np.array([cid]), assoc_id=aid, confed_id=int(at.cols["confed_id"][ar]), tier=int(up["tier"]), kind=KIND_PLAYOFF,
                  strength=float(at.cols["strength"][ar]), origin=1,
                  name=[mv.get("name") or f"{ct.str_cols['name'][ct.row(up['comp'])]} play-off ({mv['id']})"])
        mv["comp"] = cid
        stages.assign(w, cid, mv["format"])
    reg = w.meta.setdefault("pyramid_registry", {})
    if spec["key"] in reg and reg[spec["key"]] != spec:
        raise PyramidError(f"pyramid key {spec['key']} already registered with a different spec")
    reg[spec["key"]] = spec
    w.meta.setdefault("assoc_pyramids", {})[str(int(aid))] = spec["key"]
    w.log_event("PyramidAssigned", {"assoc_id": int(aid), "pyramid": spec["key"]})
    return spec["key"]


def season_spec(w, aid: int, season: int) -> dict:
    key = w.meta.get("season_pyramids", {}).get(f"{int(aid)}:{int(season)}")
    return w.meta["pyramid_registry"][key] if key else default_spec(w, aid)


def _comp_div(spec) -> dict:
    return {d["comp"]: k for k, d in spec["divisions"].items()}


# ------------------------------------------------------------------------------------------------------- zones
def zone_size(zdef, n: int, fmt: dict | None) -> int:
    if isinstance(zdef, str):
        z = (fmt or {}).get("outcome", {}).get("zones", {}).get(zdef)
        if zdef == "champion":
            return 1
        if z is None:
            raise PyramidError(f"zone {zdef} is not defined by the division's format")
        zdef = z
    if "winner_of" in zdef or "runner_up_of" in zdef:
        return 1
    a, b = zdef.get("pos") or zdef.get("from_bottom")
    return max(0, min(b, n) - a + 1)


def zone(w, comp: int, season: int, zdef, order: list) -> list:
    if isinstance(zdef, str):
        if zdef == "champion":
            return [order[0][0]] if order else []
        zdef = stages.season_spec(w, comp, season).get("outcome", {}).get("zones", {})[zdef]
    return stages.zone_clubs(w, comp, season, zdef, order)


# ------------------------------------------------------------------------------------------------------- season start
def league_windows(w, assoc_row: int, season: int, window: tuple, month: int) -> dict:
    """{division comp: (first, last)}: a division whose clubs play an inter-division play-off afterwards must finish
    early enough to leave the play-off's calendar slots (the tail of the season window) free. Several play-offs of one
    division are planned one after another, so their slots add up. Divisions without play-offs keep the whole window."""
    from . import schedule
    at, cl = w.tables["assocs"], w.tables["clubs"]
    aid = int(at.id[assoc_row])
    key = w.meta.get("assoc_pyramids", {}).get(str(aid))
    if not key:
        return {}
    spec = w.meta["pyramid_registry"][key]
    if season in spec["suspended_seasons"]:
        return {}
    need: dict = {}
    for mv in spec["movements"]:
        if mv["type"] != "playoff":
            continue
        n = 0
        for p in mv["participants"]:
            c = spec["divisions"][p["division"]]["comp"]
            n += zone_size(p["zone"], int(((cl.col("comp_id") == c) & (cl.col("alive") == 1)).sum()), stages.assigned(w, c))
        r = int(sum(formats.phase_rounds(mv["format"], max(n, 2))))
        tier = int(spec["divisions"][mv["upper"]]["tier"])            # play-offs use the upper division's slots
        for p in mv["participants"]:
            c = spec["divisions"][p["division"]]["comp"]
            need.setdefault(c, []).append((r, tier))
    out = {}
    for c, lst in need.items():
        first_slot = window[1]
        total = 0
        for r, tier in lst:
            total += r
            wk, mw = schedule.slots(window[0], window[1], month, tier)
            days = np.sort(np.concatenate([wk, mw]))
            if len(days) > total:
                first_slot = min(first_slot, int(days[-total]))
        if first_slot < window[1]:
            out[c] = (window[0], first_slot - 3)          # minimum rest before the first play-off slot
    return out


def start(w, rt, assoc_row: int, season: int, window: tuple, month: int) -> int:
    """Snapshot the pyramid and plan its play-offs (after the participating divisions' last reserved day). Returns the last
    reserved day (0 if none)."""
    at, cl = w.tables["assocs"], w.tables["clubs"]
    aid = int(at.id[assoc_row])
    key = w.meta.get("assoc_pyramids", {}).get(str(aid))
    if not key:
        return 0
    w.meta.setdefault("season_pyramids", {})[f"{aid}:{season}"] = key
    spec = w.meta["pyramid_registry"][key]
    if season in spec["suspended_seasons"]:
        return 0
    stt = w.tables["stages"]
    last = 0
    for mv in spec["movements"]:
        if mv["type"] != "playoff":
            continue
        comps = [spec["divisions"][p["division"]]["comp"] for p in mv["participants"]]
        n = 0
        for p in mv["participants"]:
            c = spec["divisions"][p["division"]]["comp"]
            size = int(((cl.col("comp_id") == c) & (cl.col("alive") == 1)).sum())
            n += zone_size(p["zone"], size, stages.assigned(w, c))
        rows = np.nonzero(np.isin(stt.col("comp_id"), comps) & (stt.col("season") == season))[0]
        after = int(stt.col("last_day")[rows].max()) + 3 if len(rows) else window[0]
        reserve = [int(x) for x in cl.ids()[np.isin(cl.col("comp_id"), comps) & (cl.col("alive") == 1)].tolist()]
        tier = int(spec["divisions"][mv["upper"]]["tier"])
        last = max(last, stages.plan_deferred(w, rt, mv["comp"], season, n, (after, window[1]), month, tier, reserve))
    return last


def advance(w, rt) -> None:
    """Start play-offs whose source divisions have finished (entrants known only now)."""
    pend = w.meta.get("deferred_pending")
    if not pend:
        return
    stt = w.tables["stages"]
    for key in list(pend):
        comp, season = (int(x) for x in key.split(":"))
        aid = int(w.tables["comps"].cols["assoc_id"][w.tables["comps"].row(comp)])
        spec = season_spec(w, aid, season)
        mv = next(m for m in spec["movements"] if m.get("comp") == comp)
        src = [spec["divisions"][p["division"]]["comp"] for p in mv["participants"]]
        rows = np.nonzero(np.isin(stt.col("comp_id"), src) & (stt.col("season") == season))[0]
        if not len(rows) or (stt.col("state")[rows] != stages.DONE).any():
            continue
        entrants = _playoff_entrants(w, spec, mv, season)
        pend.pop(key)
        stages.start_deferred(w, rt, comp, season, np.array(entrants, dtype=np.int64))


def _playoff_entrants(w, spec, mv, season) -> list:
    """Participants in regulation order; a club not eligible for the upper division is replaced by the next eligible club
    of its own table when the rule says so (otherwise the place is lost and the field is completed by the next club anyway,
    so the format keeps its shape)."""
    out = []
    upper = mv["upper"]
    for p in mv["participants"]:
        comp = spec["divisions"][p["division"]]["comp"]
        order = stages.final_order(w, comp, season)
        cand = zone(w, comp, season, p["zone"], order)
        rest = [c for c, _ in order if c not in cand]
        if p["division"] == upper:
            out += cand
            continue
        for c in cand:
            if eligible(w, spec, c, upper, {})[0]:
                out.append(c)
            else:
                w.log_event("PromotionDenied", {"club": int(c), "to": upper, "via": mv["id"], "reason": eligible(w, spec, c, upper, {})[1]})
                if mv["if_ineligible"] == "next_eligible":
                    pos = [c2 for c2 in rest if c2 not in out and eligible(w, spec, c2, upper, {})[0]]
                    after = [c2 for c2 in pos if [x for x, _ in order].index(c2) > [x for x, _ in order].index(c)]
                    if after:
                        out.append(after[0]); rest.remove(after[0])
    return out


# ------------------------------------------------------------------------------------------------------- eligibility
def _tier(spec, div):
    return int(spec["divisions"][div]["tier"])


def eligible(w, spec, club: int, dest: str, planned: dict) -> tuple:
    """(allowed, reason) for ``club`` to play in division ``dest`` next season, given already planned moves {club: div}."""
    cl = w.tables["clubs"]
    r = cl.row(club)
    el = spec["eligibility"]
    tier = _tier(spec, dest)
    lic = w.meta.get("licences", {}).get(str(int(club)))
    if lic and lic.get("max_tier") and tier < int(lic["max_tier"]):
        return False, f"licence: highest permitted tier {lic['max_tier']} ({lic.get('source', 'unspecified')})"
    if int(cl.cols["team_type"][r]) != 0:
        if el["reserve_max_tier"] and tier < el["reserve_max_tier"]:
            return False, f"reserve team: may not play above tier {el['reserve_max_tier']}"
        org = int(cl.cols["org_id"][r])
        cdiv = _comp_div(spec)
        first_div = planned.get(org) or cdiv.get(int(cl.cols["comp_id"][cl.row(org)]))
        if first_div:
            if not el["reserve_same_division"] and first_div == dest:
                return False, "two teams of one organisation may not share a division"
            if el["reserve_below_first_team"] and tier <= _tier(spec, first_div):
                return False, "reserve team must play below its first team"
    return True, ""


# ------------------------------------------------------------------------------------------------------- season close
def _resolve_dest(w, spec, club: int, to, counts: dict, mode: str) -> tuple:
    if not isinstance(to, list):
        return to, "single destination"
    cl = w.tables["clubs"]
    reg = int(cl.cols["region"][cl.row(club)])
    if mode in ("region", "origin") and reg:
        hit = [d for d in to if reg in (spec["divisions"][d].get("regions") or [])]
        if hit:
            return hit[0], f"region {reg}"
    if mode in ("region", "origin"):
        sr = w.tables["season_results"]
        comps = {spec["divisions"][d]["comp"]: d for d in to}
        idx = np.nonzero((sr.col("club_id") == club) & np.isin(sr.col("comp_id"), list(comps)))[0] if sr.n else []
        if len(idx):
            last = idx[np.argmax(sr.col("season")[idx])]
            return comps[int(sr.cols["comp_id"][last])], "previous division (origin)"
    d = min(to, key=lambda x: (counts.get(x, 0), to.index(x)))
    return d, "balance (region unknown: assumption)"


def close(w, assoc_row: int, season: int, orders: dict) -> tuple:
    """Apply the season's movements. ``orders`` = {comp: final order [(club, row)]}. Returns (moves, denied)."""
    at, cl = w.tables["assocs"], w.tables["clubs"]
    aid = int(at.id[assoc_row])
    spec = season_spec(w, aid, season)
    cdiv = _comp_div(spec)
    if season in spec["suspended_seasons"]:
        w.log_event("MovementsSuspended", {"assoc_id": aid, "season": season, "pyramid": spec["key"]})
        return [], []
    current = {int(c): cdiv[int(k)] for c, k in zip(cl.ids().tolist(), cl.col("comp_id").tolist()) if int(k) in cdiv and cl.cols["alive"][cl.row(int(c))] == 1}
    planned: dict = {}            # club -> destination division
    why: dict = {}
    denied = []

    def counts():
        res: dict = {}
        for c, d in current.items():
            d2 = planned.get(c, d)
            res[d2] = res.get(d2, 0) + 1
        return res

    for mv in spec["movements"]:
        if mv["type"] == "direct":
            comp = spec["divisions"][mv["from"]]["comp"]
            order = orders.get(comp, [])
            if not order:
                continue
            cand = zone(w, comp, season, mv["zone"], order)
            seq = [c for c, _ in order]
            relegation = isinstance(mv["to"], str) and _tier(spec, mv["to"]) > _tier(spec, mv["from"]) or \
                (isinstance(mv["to"], list) and _tier(spec, mv["to"][0]) > _tier(spec, mv["from"]))
            for c in cand:
                if c in planned:
                    continue
                dest, how = _resolve_dest(w, spec, c, mv["to"], counts(), mv.get("assign", "region"))
                ok, reason = (True, "") if relegation else eligible(w, spec, c, dest, planned)
                if ok:
                    planned[c], why[c] = dest, f"{mv['id']}: {how}"
                    continue
                denied.append({"club": int(c), "to": dest, "reason": reason, "movement": mv["id"]})
                w.log_event("PromotionDenied", {"club": int(c), "to": dest, "reason": reason, "movement": mv["id"]})
                if mv["if_ineligible"] == "next_eligible":
                    for c2 in seq[seq.index(c) + 1:]:
                        if c2 in planned or c2 in cand:
                            continue
                        if eligible(w, spec, c2, dest, planned)[0]:
                            planned[c2], why[c2] = dest, f"{mv['id']}: place passed on from {int(c)}"
                            break
        else:
            pc = mv["comp"]
            snap = w.meta.get("season_formats", {}).get(f"{pc}:{season}") or {}
            parts = [int(x) for x in snap.get("members", [])]
            if not parts:
                continue
            porder = stages.final_order(w, pc, season) if stages.season_spec(w, pc, season)["outcome"]["order"] else []
            wins = zone(w, pc, season, mv["winners"], porder) if mv["winners"] != "champion" else \
                [int(w.tables["stages"].cols["winner"][stages._stage_row(w, pc, season, len(stages.season_spec(w, pc, season)["stages"]) - 1)])]
            for c in parts:
                d0 = current.get(c)
                if c in wins and d0 != mv["upper"]:
                    planned[c], why[c] = mv["upper"], f"{mv['id']}: play-off winner"
                elif c not in wins and d0 == mv["upper"]:
                    dest, how = _resolve_dest(w, spec, c, mv["lower"], counts(), "origin")
                    planned[c], why[c] = dest, f"{mv['id']}: play-off loser ({how})"
    # reserve teams: forced moves when their first team's new division makes their place illegal
    el = spec["eligibility"]
    order_div = sorted(spec["divisions"], key=lambda d: _tier(spec, d))
    for c, d in list(current.items()):
        if int(cl.cols["team_type"][cl.row(c)]) == 0:
            continue
        dest = planned.get(c, d)
        ok, reason = eligible(w, spec, c, dest, planned)
        if ok:
            continue
        lower = [x for x in order_div if _tier(spec, x) > _tier(spec, dest)]
        first_lower = [x for x in lower if _tier(spec, x) == min(_tier(spec, y) for y in lower)] if lower else []
        if not first_lower:
            denied.append({"club": int(c), "to": dest, "reason": reason + " (no lower division: stays)", "movement": "reserve-rule"})
            continue
        nd, how = _resolve_dest(w, spec, c, first_lower if len(first_lower) > 1 else first_lower[0], counts(), "region")
        planned[c], why[c] = nd, f"forced: {reason}"
        w.log_event("ReserveTeamForcedDown", {"club": int(c), "from": dest, "to": nd, "reason": reason})
        if el["vacancy"] == "promote_next" and d == dest:
            # the vacated place goes to the best club of the lower division that is not moving and is eligible
            comp = spec["divisions"][nd]["comp"]
            for c2, _ in orders.get(comp, []):
                if c2 not in planned and eligible(w, spec, c2, dest, planned)[0]:
                    planned[c2], why[c2] = dest, f"vacancy of {int(c)} filled"
                    break
    # regional groups redrawn for next season: every club that will play in these divisions is (re)assigned
    for rb in spec["rebalance"]:
        divs = rb["divisions"]
        pool = sorted(c for c, d in current.items() if planned.get(c, d) in divs)
        cnt = {d: 0 for d in divs}
        target: dict = {}
        rest = []
        for c in pool:
            reg = int(cl.cols["region"][cl.row(c)])
            hit = [d for d in divs if reg and reg in (spec["divisions"][d].get("regions") or [])] if rb.get("mode", "region") == "region" else []
            if hit:
                target[c] = (hit[0], "regional group (region)")
                cnt[hit[0]] += 1
            else:
                rest.append(c)
        for c in rest:
            d = min(divs, key=lambda x: (cnt[x], divs.index(x)))
            cnt[d] += 1
            target[c] = (d, "regional group (balance: region unknown, assumption)")
        for c, (d, how) in target.items():
            if planned.get(c, current[c]) != d:
                planned[c], why[c] = d, how
    moves = []
    for c, d in planned.items():
        if current.get(c) == d:
            continue
        frm = current.get(c)
        to_comp = spec["divisions"][d]["comp"]
        cl.cols["comp_id"][cl.row(c)] = to_comp
        moves.append({"club": int(c), "from": spec["divisions"][frm]["comp"] if frm else 0, "to": to_comp,
                      "dir": int(np.sign(_tier(spec, frm) - _tier(spec, d))) if frm else 0, "why": why.get(c, "")})
    return moves, denied
