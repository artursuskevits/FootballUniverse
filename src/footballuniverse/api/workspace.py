"""The sporting director's workspace and Squad Planner: only what a director of the club may see.

Players are shown with the public perceived rating and a market value estimated from it (the same view anybody has);
scouting (block D) refines this view for players the club has studied. Hidden values never appear here.
Policy (planned sales/purchases, transfer and loan lists, notes) is stored in the career: the director sets policy, he does not
pick the team (the head coach does)."""
from __future__ import annotations

import numpy as np

from .. import contracts, director as D, market, orgs, owners, registration, staff, stages
from ..calendar import format_day
from ..state import ACTIVE, ROLE_PLAYER, STAFF_MANAGER
from . import queries as Q

POS = ("GK", "DEF", "MID", "FWD")
PLAN_STATUS = ("", "keep", "sell", "loan out", "key player", "prospect")
TEAMS = {0: "First team", 1: "Reserve", 2: "B team", 3: "U23", 4: "U21", 5: "U19", 6: "U18", 7: "Youth"}


def _need_club(w):
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    return cid, w.tables["clubs"].row(cid)


def _wage_of(w, p: int) -> int:
    c = contracts.current(w, p)
    return int(w.tables["contracts"].cols["wage"][c]) if c >= 0 else 0


def finance_block(w, crow: int) -> dict:
    ct, co = w.tables["clubs"], w.tables["contracts"]
    cid = int(ct.id[crow])
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)
    bill = int(co.cols["wage"][np.nonzero(act)[0]].sum()) if co.n else 0
    budget = int(ct.cols["wage_budget"][crow])
    return {"balance": int(ct.cols["balance"][crow]), "revenue": int(ct.cols["revenue"][crow]), "transfer_budget": int(ct.cols["transfer_budget"][crow]),
            "wage_budget": budget, "wage_bill": bill, "wage_room": budget - bill,
            "crisis": int(ct.cols["crisis"][crow]), "crisis_label": ("none", "strained", "serious", "severe")[int(ct.cols["crisis"][crow])]}


def _player_line(w, r: int, perc: np.ndarray, j: int, value: float, stats: dict) -> dict:
    pt, co = w.tables["persons"], w.tables["contracts"]
    pid = int(pt.id[r])
    c = contracts.current(w, r)
    age = (w.calendar.today - int(pt.cols["birth_day"][r])) / 365.25
    cp = D.career(w)
    d = {"id": pid, "name": pt.str_cols["name"][r], "age": int(age), "position": POS[int(pt.cols["position"][r])],
         "nation": Q._assoc_name(w, int(pt.cols["nation_assoc"][r])), "perceived": int(perc[j]), "value": int(value),
         "wage": int(co.cols["wage"][c]) if c >= 0 else 0, "contract_end": format_day(int(co.cols["end"][c])) if c >= 0 else None,
         "contract_months": max(0, int((int(co.cols["end"][c]) - w.calendar.today) / 30.4)) if c >= 0 else 0,
         "registered": not bool(pt.cols["unlisted"][r]), "stats": stats.get(pid),
         "availability": Q._availability(w, r), "plan": cp["planned"].get(str(pid), ""), "note": cp["notes"].get(str(pid), ""),
         "listed": str(pid) in cp.get("listed", {}), "loan_listed": str(pid) in cp.get("loan_listed", {})}
    return d


def squad_plan(w) -> dict:
    cid, crow = _need_club(w)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    teams = orgs.teams_of(w, orgs.org_of(w, cid))
    base = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    own = np.nonzero(base & np.isin(pt.col("club_id"), teams) & (pt.col("loan_from") == 0))[0]
    out_on_loan = np.nonzero(base & np.isin(pt.col("loan_from"), teams))[0]
    in_on_loan = np.nonzero(base & np.isin(pt.col("club_id"), teams) & (pt.col("loan_from") != 0))[0]
    rows = np.unique(np.concatenate([own, out_on_loan, in_on_loan]))
    ids = pt.id[rows]
    perc = Q.perceived_rating(ids, pt.cols["ability"][rows])
    value = market.market_value(w, rows, perc.astype(float) * 10.0 + 5.0)
    stats = Q._stats_for(w, ids)
    where = {int(r): j for j, r in enumerate(rows.tolist())}
    lines = {int(r): _player_line(w, int(r), perc, where[int(r)], float(value[where[int(r)]]), stats) for r in rows.tolist()}
    groups = {"first": [], "reserve": [], "youth": [], "loaned_out": [], "loaned_in": [], "unregistered": []}
    for r in own.tolist():
        team = int(pt.cols["club_id"][r])
        tt = int(ct.cols["team_type"][ct.row(team)])
        d = lines[r]
        d["team"] = TEAMS.get(tt, "Team")
        d["squad"] = "youth" if int(pt.cols["squad"][r]) == 1 and tt == 0 else ("first" if tt == 0 else "reserve" if tt in (1, 2, 3) else "youth")
        if pt.cols["unlisted"][r]:
            groups["unregistered"].append(d)
        groups[d["squad"]].append(d)
    for r in out_on_loan.tolist():
        d = lines[r]
        d["host"] = Q._club_name(w, int(pt.cols["club_id"][r]))
        d["host_id"] = int(pt.cols["club_id"][r])
        groups["loaned_out"].append(d)
    for r in in_on_loan.tolist():
        d = lines[r]
        d["parent"] = Q._club_name(w, int(pt.cols["loan_from"][r]))
        groups["loaned_in"].append(d)
    for g in groups.values():
        g.sort(key=lambda x: ({"GK": 0, "DEF": 1, "MID": 2, "FWD": 3}[x["position"]], -x["perceived"]))
    first = groups["first"] + [p for p in groups["reserve"] if p["age"] >= 19]
    depth = {}
    for pos in POS:
        mine = [p for p in first if p["position"] == pos]
        depth[pos] = {"count": len(mine), "want": int([3, 8, 8, 5][POS.index(pos)]),
                      "best": [{"id": p["id"], "name": p["name"], "perceived": p["perceived"], "age": p["age"]} for p in
                               sorted(mine, key=lambda x: -x["perceived"])[:5]],
                      "ageing": sum(1 for p in mine if p["age"] >= 31), "expiring": sum(1 for p in mine if 0 < p["contract_months"] <= 6)}
    rule = registration.describe(w, str(w.tables["assocs"].str_cols["code"][w.tables["assocs"].row(int(ct.cols["assoc_id"][crow]))]))
    return {"club_id": cid, "groups": groups, "depth": depth, "needs": _needs(w, crow), "registration": rule,
            "policy": {"status": list(PLAN_STATUS[1:])}, "finance": finance_block(w, crow)}


def _league_position(w, crow: int) -> int:
    """Place in the table of the club's league as it stands now; 0 before the club has played."""
    sd, ct = w.tables["standings"], w.tables["clubs"]
    cid, comp = int(ct.id[crow]), int(ct.cols["comp_id"][crow])
    if not comp or not sd.n:
        return 0
    league = sd.col("comp_id") == comp
    if not league.any():
        return 0
    season = int(sd.col("season")[league].max())
    mine = np.nonzero(league & (sd.col("season") == season) & (sd.col("club_id") == cid))[0]
    if not len(mine):
        return 0
    row = mine[np.argmax(sd.cols["stage"][mine])]
    if not sd.cols["played"][row] + sd.cols["c_played"][row]:
        return 0
    for i, _, place in stages.ranking(w, comp, season, int(sd.cols["stage"][row])):
        if int(sd.cols["club_id"][i]) == cid:
            return int(place)
    return 0


def _needs(w, crow: int) -> list:
    cid = int(w.tables["clubs"].id[crow])
    pt = w.tables["persons"]
    rows = D.squad_rows(w, cid)
    rows = rows[(w.calendar.today - pt.cols["birth_day"][rows]) >= 19 * 365]
    return [{"position": POS[p], "urgency": round(u, 1)} for u, p, _ in market.squad_needs(w, crow, rows)]


def _owner_view(w, crow: int) -> dict:
    """What the owner thinks of the director (public attitude, not the internal memory) and what he asks for."""
    ct = w.tables["clubs"]
    cid = D.user_person_id(w)
    s = staff.row_of(w, cid)
    trust = int(w.tables["staff"].cols["m_owner"][s]) if s >= 0 else 0
    label = "very satisfied" if trust >= 40 else "satisfied" if trust >= 15 else "neutral" if trust > -15 else "dissatisfied" if trust > -40 else "close to dismissing you"
    plan = owners.of(w, crow)
    return {"attitude": label, "strategy": plan.get("name", ""), "trust": trust}


def _season_state(w, crow: int) -> dict:
    """Where the club's country is in its calendar, so that an empty fixture list can be explained."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    r = at.row(int(ct.cols["assoc_id"][crow]))
    playing = int(at.cols["state"][r]) == 1
    return {"playing": playing, "next_start": None if playing else format_day(int(at.cols["next_start"][r])),
            "has_league": bool(int(ct.cols["comp_id"][crow]))}


def workspace(w) -> dict:
    cid, crow = _need_club(w)
    ct, pt, co, mt = w.tables["clubs"], w.tables["persons"], w.tables["contracts"], w.tables["matches"]
    today = w.calendar.today
    c = D.career(w)
    squad = D.squad_rows(w, cid)
    sq = squad[pt.cols["loan_from"][squad] == 0]
    injured = int((pt.cols["inj_until"][sq] > today).sum())
    age = (today - pt.cols["birth_day"][sq]) / 365.25
    # expiring contracts
    cr = pt.cols["contract"][sq] - 1
    left = np.where(cr >= 0, co.cols["end"][np.maximum(cr, 0)] - today, 9999)
    exp = sq[(left <= 200) & (left > 0)]
    perc = Q.perceived_rating(pt.id[exp], pt.cols["ability"][exp]) if len(exp) else np.zeros(0)
    expiring = [{"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "age": int((today - pt.cols["birth_day"][r]) / 365.25),
                 "position": POS[int(pt.cols["position"][r])], "perceived": int(perc[i]), "months": int(left[np.nonzero(sq == r)[0][0]] / 30.4)}
                for i, r in enumerate(exp.tolist())]
    expiring.sort(key=lambda x: x["months"])
    # negotiations
    deals = w.tables["deals"]
    neg = []
    if deals.n:
        live = np.nonzero((deals.col("stage") <= 1) & ((deals.col("buyer") == cid) | (deals.col("seller") == cid)))[0]
        for d in live.tolist():
            pid = int(deals.cols["person_id"][d])
            neg.append({"id": int(deals.id[d]), "player_id": pid, "player": pt.str_cols["name"][pt.row(pid)] if pt.has(pid) else "",
                        "side": "buying" if int(deals.cols["buyer"][d]) == cid else "selling", "stage": ("fee", "terms")[int(deals.cols["stage"][d])],
                        "kind": market.KIND_NAMES[int(deals.cols["kind"][d])], "fee": int(deals.cols["offer"][d]), "next": format_day(int(deals.cols["next_day"][d]))})
    # fixtures
    last, nxt = [], []
    if mt.n:
        mine = np.nonzero((mt.col("home") == cid) | (mt.col("away") == cid))[0]
        done = mine[mt.cols["status"][mine] == 1]
        done = done[np.argsort(-mt.cols["day"][done])][:5]
        for m in done.tolist():
            home = int(mt.cols["home"][m]) == cid
            gf, ga = (int(mt.cols["hg"][m]), int(mt.cols["ag"][m])) if home else (int(mt.cols["ag"][m]), int(mt.cols["hg"][m]))
            opp = int(mt.cols["away"][m] if home else mt.cols["home"][m])
            last.append({"match_id": int(mt.id[m]), "date": format_day(int(mt.cols["day"][m])), "opponent": Q._club_name(w, opp), "opponent_id": opp,
                         "home": home, "score": f"{gf}-{ga}", "result": "W" if gf > ga else "D" if gf == ga else "L"})
        todo = mine[(mt.cols["status"][mine] == 0) & (mt.cols["day"][mine] >= today)]
        for m in todo[np.argsort(mt.cols["day"][todo])][:5].tolist():
            home = int(mt.cols["home"][m]) == cid
            opp = int(mt.cols["away"][m] if home else mt.cols["home"][m])
            nxt.append({"date": format_day(int(mt.cols["day"][m])), "opponent": Q._club_name(w, opp), "opponent_id": opp, "home": home})
    pos = _league_position(w, crow)
    mgr = [r for r in staff.holders(w).get((cid, STAFF_MANAGER), [])]
    manager = {"id": int(pt.id[mgr[0]]), "name": pt.str_cols["name"][mgr[0]]} if mgr else None
    box = D.inbox(w, state="todo", limit=8)
    recent = D.inbox(w, state="inbox", limit=8)["messages"]
    return {"date": format_day(today), "club": {"id": cid, "name": ct.str_cols["name"][crow], "reputation": int(ct.cols["reputation"][crow])},
            "director": {"name": c["name"], "reputation": D.reputation_label(float(c["reputation"])), "since": format_day(int(c["since"]))},
            "finance": finance_block(w, crow),
            "squad": {"size": int(len(sq)), "target": int(ct.cols["squad_target"][crow]) or 24, "average_age": round(float(age.mean()), 1) if len(age) else 0.0,
                      "injured": injured, "unregistered": int(pt.cols["unlisted"][sq].sum())},
            "needs": _needs(w, crow), "expiring": expiring[:10], "negotiations": neg, "decisions": box["messages"], "todo": box["todo"],
            "owner": _owner_view(w, crow), "manager": manager, "last": last, "next": nxt,
            "season": _season_state(w, crow),
            "window_open": D.window_state(w, cid), "events": [{"date": m["date"], "kind": m["kind"], "title": m["title"], "link": m["link"]} for m in recent],
            "league_position": pos, "window": "open" if D.window_state(w, cid) else "closed"}


# ------------------------------------------------------------------------------------------------------------------ policy actions
def _own_player(w, pid: int) -> int:
    cid, _ = _need_club(w)
    pt = w.tables["persons"]
    if not pt.has(pid):
        raise D.DirectorError("no such player")
    r = pt.row(pid)
    teams = orgs.teams_of(w, orgs.org_of(w, cid))
    if int(pt.cols["club_id"][r]) not in teams and int(pt.cols["loan_from"][r]) not in teams:
        raise D.DirectorError("he is not your player")
    return r


def set_plan(w, pid: int, status: str) -> dict:
    _own_player(w, pid) if status not in ("buy",) else None
    if status not in PLAN_STATUS:
        raise D.DirectorError("unknown plan status")
    c = D.career(w)
    if status:
        c["planned"][str(pid)] = status
    else:
        c["planned"].pop(str(pid), None)
    return {"ok": True}


def set_note(w, pid: int, text: str) -> dict:
    c = D.career(w)
    if not w.tables["persons"].has(pid):
        raise D.DirectorError("no such person")
    text = text.strip()[:300]
    if text:
        c["notes"][str(pid)] = text
    else:
        c["notes"].pop(str(pid), None)
    return {"ok": True}


def move_team(w, pid: int, team: str) -> dict:
    """First team <-> youth squad of the same organisation: an internal assignment, never a transfer."""
    r = _own_player(w, pid)
    pt = w.tables["persons"]
    if int(pt.cols["loan_from"][r]):
        raise D.DirectorError("a loaned player cannot be moved")
    if team not in ("first", "youth"):
        raise D.DirectorError("team must be first or youth")
    pt.cols["squad"][r] = 0 if team == "first" else 1
    w.version += 1
    return {"ok": True}
