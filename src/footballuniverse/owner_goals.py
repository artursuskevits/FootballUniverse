"""The owner's objectives for the director, the discussions about them and the end-of-season review.

Objectives follow from the club's place in its division, its money, its owner's strategy and its squad; they are measured
from what happens in the simulation. The review splits the director's work into areas, so that results (mostly the coach's
work) do not hide the rest. State in ``w.meta["career"]``: ``objectives``, ``season_base``, ``reviews``, ``talks``.
"""
from __future__ import annotations

import numpy as np

from . import director as D, finance, market, negotiation, owners, staff
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, STAFF_MANAGER, World

AREAS = ("results", "finances", "transfers", "development", "long-term", "staff", "promises")
TOPICS = ("lower expectations", "youth project", "long-term plan", "sell to fund", "coach change")
TALK_GAP = 90                                        # days before the same subject can be raised again


def _crow(w: World) -> int:
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    return w.tables["clubs"].row(cid)


def _squad(w: World, cid: int) -> np.ndarray:
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == cid))[0]


def _wage_bill(w: World, cid: int) -> int:
    co = w.tables["contracts"]
    from . import contracts
    return int(co.col("wage")[(co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)].sum()) if co.n else 0


def _squad_value(w: World, cid: int) -> int:
    rows = _squad(w, cid)
    return int(market.market_value(w, rows).sum()) if len(rows) else 0


def _division(w: World, crow: int) -> tuple:
    """(number of clubs, expected place 1..n, tier) of the club in its division."""
    ct, comps = w.tables["clubs"], w.tables["comps"]
    comp = int(ct.cols["comp_id"][crow])
    if not comp:
        return 0, 0, 0
    n = int(((ct.col("comp_id") == comp) & (ct.col("alive") == 1)).sum())
    place = int(round(float(staff._expected_place(w, np.array([crow]))[0]) * max(n - 1, 0))) + 1
    tier = int(comps.cols["tier"][comps.row(comp)]) if "tier" in comps.cols else 1
    return n, place, tier


def _net_transfers(w: World, cid: int, since: int) -> int:
    lg = w.tables["ledger"]
    if not lg.n:
        return 0
    mine = (lg.col("club_id") == cid) & (lg.col("day") >= since) & np.isin(
        lg.col("cat"), [finance.C["transfer income"], finance.C["transfer fees paid"]])
    return int(lg.col("amount")[mine].sum())


def _youth_share(w: World, cid: int, since: int) -> float:
    """Share of the club's minutes since ``since`` played by footballers of 21 or younger."""
    mp, pt = w.tables["mplayers"], w.tables["persons"]
    if not mp.n:
        return 0.0
    mine = (mp.col("team_id") == cid) & (mp.col("day") >= since)
    total = float(mp.col("minutes")[mine].sum())
    if not total:
        return 0.0
    ids, mins = mp.col("person_id")[mine], mp.col("minutes")[mine].astype(float)
    age = np.array([(w.calendar.today - pt.cols["birth_day"][pt.row(int(p))]) / 365.25 if pt.has(int(p)) else 30 for p in ids.tolist()])
    return float(mins[age < 22].sum() / total)


def _homegrown(w: World, crow: int, rows: np.ndarray) -> int:
    from . import registration
    hg = registration.homegrown_level(w, rows, crow)
    return int(((hg == registration.HOMEGROWN_CLUB) | (hg == registration.HOMEGROWN_ASSOC)).sum())


# --------------------------------------------------------------------------------------------------------------- objectives
def _continental_exists(w: World, crow: int) -> bool:
    """Is there a continental competition the club's country could play in? (Not every world has them.)"""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    aid = int(ct.cols["assoc_id"][crow])
    if not at.has(aid):
        return False
    confed = int(at.cols["confed_id"][at.row(aid)])
    return any(int(c["confed_id"]) == confed for c in w.meta.get("intl", {}).get("confeds", {}).values())


def set_objectives(w: World) -> None:
    """At appointment and at the start of each of the club's seasons. Unfinished multi-season objectives are kept."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return
    ct = w.tables["clubs"]
    crow = _crow(w)
    cid = int(c["club_id"])
    today = w.calendar.today
    plan = owners.of(w, crow)
    s, n, place, tier = plan["plan"], *_division(w, crow)
    ambition = plan["ambition"]
    keep = [o for o in c.get("objectives", []) if o.get("club_id") == cid and o.get("seasons_left", 0) > 0 and not o.get("done")]
    out = list(keep)

    def add(kind: str, target: float, weight: float, seasons: int = 1) -> None:
        if kind not in [o["kind"] for o in out]:
            out.append({"kind": kind, "target": target, "weight": weight, "seasons_left": seasons, "seasons": seasons,
                        "club_id": cid, "set": today, "done": False})

    if n:
        if tier > 1 and place <= 3 and ambition >= 9:
            add("promotion", 3, 3.0)
        elif place > n - max(n // 6, 2) and place > n / 2:
            add("avoid relegation", max(n - max(n // 6, 2), 1), 3.0)
        else:
            target = place - (1 if ambition >= 13 else 0) + (1 if ambition <= 7 else 0)
            add("league position", int(np.clip(target, 1, n)), 3.0)
        if tier == 1 and place <= 4 and ambition >= 11 and _continental_exists(w, crow):
            add("continental football", 1, 1.5)
    bill, budget = _wage_bill(w, cid), int(ct.cols["wage_budget"][crow])
    if ct.cols["crisis"][crow] >= 1 or bill > budget:
        add("cut wages", int(bill * 0.92), 2.0)
    if s["youth"] >= 0.6:
        add("youth minutes", 0.12, 1.5, seasons=3 if s["youth"] >= 0.9 else 1)
    if s["local"] >= 0.8:
        rows = _squad(w, cid)
        add("homegrown players", _homegrown(w, crow, rows) + 2, 1.0, seasons=3)
    if s["resale"] >= 0.5:
        add("squad value", int(_squad_value(w, cid) * 1.1), 1.5)
    if plan["strategy"] in (5, 6):
        add("transfer balance", 0, 1.5)
    c["objectives"] = out
    c.pop("may_keep_sales", None)                     # what the owner agreed to lasts one season
    c["season_base"] = {"club_id": cid, "day": today, "balance": int(ct.cols["balance"][crow]), "value": _squad_value(w, cid),
                        "wages": bill, "place": int(ct.cols["last_pos"][crow])}


def current(w: World, o: dict) -> tuple:
    """(value now, met) for one objective."""
    c = D.career(w)
    ct = w.tables["clubs"]
    crow, cid = _crow(w), int(c["club_id"])
    since = int(c.get("season_base", {}).get("day", c["since"]))
    kind, target = o["kind"], o["target"]
    if kind in ("league position", "avoid relegation", "promotion"):
        place = _place_now(w, crow)
        return place, bool(place) and place <= target
    if kind == "continental football":
        v = negotiation.plays_continentally(w, cid)
        return int(v), v
    if kind == "cut wages":
        v = _wage_bill(w, cid)
        return v, v <= target
    if kind == "youth minutes":
        v = round(_youth_share(w, cid, since), 3)
        return v, v >= target
    if kind == "homegrown players":
        v = _homegrown(w, crow, _squad(w, cid))
        return v, v >= target
    if kind == "squad value":
        v = _squad_value(w, cid)
        return v, v >= target
    v = _net_transfers(w, cid, since)
    return v, v >= target


def _place_now(w: World, crow: int) -> int:
    from . import stages
    ct, sd = w.tables["clubs"], w.tables["standings"]
    cid, comp = int(ct.id[crow]), int(ct.cols["comp_id"][crow])
    if not comp or not sd.n:
        return 0
    mine = np.nonzero((sd.col("comp_id") == comp) & (sd.col("club_id") == cid))[0]
    if not len(mine):
        return 0
    season = int(sd.col("season")[mine].max())
    row = mine[sd.cols["season"][mine] == season][-1]
    if not sd.cols["played"][row] + sd.cols["c_played"][row]:
        return 0
    for i, _, place in stages.ranking(w, comp, season, int(sd.cols["stage"][row])):
        if int(sd.cols["club_id"][i]) == cid:
            return int(place)
    return 0


def objectives(w: World) -> list:
    _crow(w)
    out = []
    for o in D.career(w).get("objectives", []):
        value, met = current(w, o)
        out.append({"kind": o["kind"], "target": o["target"], "now": value, "met": bool(met), "seasons": o["seasons"],
                    "seasons_left": o["seasons_left"], "importance": "main" if o["weight"] >= 3 else "important" if o["weight"] >= 1.5 else "secondary"})
    return out


# --------------------------------------------------------------------------------------------------------------- discussion
def discuss(w: World, topic: str) -> dict:
    """Raise a subject with the owner. He may agree, meet half way or refuse; agreeing changes what he expects."""
    if topic not in TOPICS:
        raise D.DirectorError(f"topic must be one of {TOPICS}")
    c = D.career(w)
    crow = _crow(w)
    ct, st = w.tables["clubs"], w.tables["staff"]
    talks = c.setdefault("talks", [])
    if any(t["topic"] == topic and w.calendar.today - t["day"] < TALK_GAP for t in talks):
        raise D.DirectorError("you have asked the owner recently: wait a little")
    plan = owners.of(w, crow)
    s = staff.row_of(w, D.user_person_id(w))
    trust = float(st.cols["m_owner"][s]) / 100.0
    noise = float(w.rng.get("owner").normal(0, 0.25))
    lean = {"lower expectations": (plan["patience"] - plan["ambition"]) / 20.0,
            "youth project": plan["plan"]["youth"] - 0.45,
            "long-term plan": (plan["patience"] - 10) / 12.0,
            "sell to fund": plan["plan"]["sell"] - 0.5,
            "coach change": float(staff._expectation_gap(w, np.array([crow]))[0]) + float(staff._form_shortfall(w, np.array([crow]))[0])}[topic]
    u = lean + 0.6 * trust + noise
    answer = "agrees" if u > 0.2 else "compromise" if u > -0.15 else "refuses"
    effect = ""
    objs = c.get("objectives", [])
    if answer != "refuses":
        if topic == "lower expectations":
            for o in objs:
                if o["kind"] in ("league position", "avoid relegation", "promotion"):
                    o["target"] = int(o["target"]) + (3 if answer == "agrees" else 1)
            effect = "the league target is easier"
            if answer == "compromise":
                objs.append({"kind": "cut wages", "target": int(_wage_bill(w, c["club_id"]) * 0.95), "weight": 1.5, "seasons": 1,
                             "seasons_left": 1, "club_id": c["club_id"], "set": w.calendar.today, "done": False})
                effect = "the league target is a little easier, but wages must come down"
        elif topic in ("youth project", "long-term plan"):
            for o in objs:
                if o["kind"] in ("league position", "promotion"):
                    o["weight"] = 2.0 if answer == "agrees" else 2.5
            if topic == "youth project" and "youth minutes" not in [o["kind"] for o in objs]:
                objs.append({"kind": "youth minutes", "target": 0.12 if answer == "agrees" else 0.18, "weight": 2.0, "seasons": 3,
                             "seasons_left": 3, "club_id": c["club_id"], "set": w.calendar.today, "done": False})
            effect = "results weigh less and the plan is judged over several seasons"
        elif topic == "sell to fund":
            c["may_keep_sales"] = 1.0 if answer == "agrees" else 0.5
            effect = "money from sales goes back into transfers" if answer == "agrees" else "half of the money from sales goes back into transfers"
        else:
            c["coach_change_approved"] = w.calendar.today
            effect = "you may replace the head coach"
        staff.remember(w, s, "m_owner", 1)
    else:
        staff.remember(w, s, "m_owner", -4 if topic in ("lower expectations", "coach change") else -2)
    record = {"day": w.calendar.today, "date": format_day(w.calendar.today), "topic": topic, "answer": answer, "effect": effect}
    talks.append(record)
    c["talks"] = talks[-30:]
    text = {"agrees": "The owner agrees", "compromise": "The owner offers a compromise", "refuses": "The owner refuses"}[answer]
    D.post(w, "owner", f"{text}: {topic}", effect, {"type": "director"}, key=f"talk{topic}{w.calendar.today}")
    w.version += 1
    return {"answer": answer, "effect": effect, "message": f"{text}."}


# ------------------------------------------------------------------------------------------------------------------- review
def _score(x: float) -> int:
    return int(round(float(np.clip(x, 0, 100))))


def season_review(w: World, season: int) -> dict | None:
    """At the end of the club's own season: what happened, how the director's areas went, what the owner makes of it."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return None
    ct, pt, st, sr = w.tables["clubs"], w.tables["persons"], w.tables["staff"], w.tables["season_results"]
    crow, cid = _crow(w), int(c["club_id"])
    base = c.get("season_base") or {"day": c["since"], "balance": int(ct.cols["balance"][crow]), "value": 0, "wages": 0, "place": 0}
    since = int(base["day"])
    mine = np.nonzero((sr.col("club_id") == cid) & (sr.col("season") == season))[0] if sr.n else []
    place = int(sr.cols["pos"][mine[-1]]) if len(mine) else 0
    before = np.nonzero((sr.col("club_id") == cid) & (sr.col("season") == season - 1))[0] if sr.n else []
    last_place = int(sr.cols["pos"][before[-1]]) if len(before) else 0
    n, expected, _tier = _division(w, crow)

    goals = []
    for o in c.get("objectives", []):
        value, met = (place, bool(place) and place <= o["target"]) if o["kind"] in ("league position", "avoid relegation", "promotion") else current(w, o)
        o["seasons_left"] -= 1
        o["done"] = o["seasons_left"] <= 0 or met and o["seasons"] > 1
        goals.append({"kind": o["kind"], "target": o["target"], "now": value, "met": bool(met), "weight": o["weight"],
                      "final": o["done"]})

    squad = _squad(w, cid)
    share = _youth_share(w, cid, since)
    net = _net_transfers(w, cid, since)
    balance = int(ct.cols["balance"][crow]) - int(base["balance"])
    revenue = max(float(ct.cols["revenue"][crow]), 1.0)
    bill, budget = _wage_bill(w, cid), max(int(ct.cols["wage_budget"][crow]), 1)

    signings = []
    tr, mp = w.tables["transfers"], w.tables["mplayers"]
    if tr.n:
        for i in np.nonzero((tr.col("to_club") == cid) & (tr.col("day") >= since))[0].tolist():
            pid = int(tr.cols["person_id"][i])
            if not pt.has(pid) or int(pt.cols["club_id"][pt.row(pid)]) != cid:
                continue
            minutes = int(mp.col("minutes")[(mp.col("person_id") == pid) & (mp.col("team_id") == cid)].sum()) if mp.n else 0
            fee = int(tr.cols["fee"][i])
            worth = int(market.market_value(w, np.array([pt.row(pid)]))[0])
            verdict = "good" if minutes >= 900 and worth >= fee * 0.8 else "poor" if minutes < 300 else "too early to say"
            signings.append({"id": pid, "name": pt.str_cols["name"][pt.row(pid)], "fee": fee, "minutes": minutes, "verdict": verdict})

    best = []
    if mp.n:
        sel = (mp.col("team_id") == cid) & (mp.col("day") >= since) & (mp.col("minutes") >= 20)
        ids, ratings = mp.col("person_id")[sel], mp.col("rating")[sel].astype(float)
        if len(ids):
            u, inv = np.unique(ids, return_inverse=True)
            count = np.bincount(inv)
            mean = np.bincount(inv, ratings) / count
            enough = count >= 8
            for k in [i for i in np.argsort(-mean).tolist() if enough[i]][:3]:
                if pt.has(int(u[k])):
                    best.append({"id": int(u[k]), "name": pt.str_cols["name"][pt.row(int(u[k]))], "rating": round(float(mean[k] / 10.0), 2),
                                 "matches": int(count[k])})

    promises = [p for p in negotiation.view(w, cid) if p["state"] != "open"]
    s = staff.row_of(w, D.user_person_id(w))
    coach = staff.holders(w).get((cid, STAFF_MANAGER), [])
    coach_trust = 0.0
    if coach:
        cs = staff.row_of(w, int(pt.id[coach[0]]))
        coach_trust = float(st.cols["m_director"][cs]) if cs >= 0 else 0.0
    expiring = 0
    if len(squad):
        cr = pt.cols["contract"][squad] - 1
        expiring = int(((cr >= 0) & (w.tables["contracts"].cols["end"][np.maximum(cr, 0)] - w.calendar.today < 365)).sum())
    age = float(((w.calendar.today - pt.cols["birth_day"][squad]) / 365.25).mean()) if len(squad) else 27.0

    good = sum(x["verdict"] == "good" for x in signings)
    poor = sum(x["verdict"] == "poor" for x in signings)
    areas = {
        "results": _score(60 + (expected - place) * 8) if place and expected else 50,
        "finances": _score(60 + balance / revenue * 150 - max(bill / budget - 1.0, 0) * 200),
        "transfers": _score(55 + 15 * good - 12 * poor + np.sign(net) * min(abs(net) / revenue * 60, 15)),
        "development": _score(35 + share * 250),
        "long-term": _score(75 - max(age - 26.0, 0) * 8 - expiring * 3),
        "staff": _score(55 + coach_trust * 0.5),
        "promises": _score(75 - 30 * sum(p["state"] == "broken" for p in promises) + 5 * sum(p["state"] == "kept" for p in promises)),
    }
    total = sum(o["weight"] for o in goals if o["final"])
    met = sum(o["weight"] for o in goals if o["final"] and o["met"])
    if place and place <= expected:          # short of the stretch target, but where the club was expected: half credit
        met += 0.5 * sum(o["weight"] for o in goals if o["final"] and not o["met"] and o["kind"] == "league position")
    goal_score = met / total if total else 0.5
    overall = _score(0.55 * goal_score * 100 + 0.45 * float(np.mean(list(areas.values()))))
    delta = int(np.clip(round((overall - 55) * 0.5), -20, 20))
    if s >= 0:
        staff.remember(w, s, "m_owner", delta)
    verdict = "very satisfied" if overall >= 75 else "satisfied" if overall >= 55 else "has doubts" if overall >= 40 else "dissatisfied"

    advice = []
    if expiring >= 5:
        advice.append("many contracts run out within a year")
    if age > 28.5:
        advice.append("the squad is ageing")
    if share < 0.05:
        advice.append("young players hardly play")
    if bill > budget:
        advice.append("the wage bill is above budget")
    if areas["results"] < 45:
        advice.append("strengthen the first team or talk to the owner about expectations")
    tasks = ["renew or replace expiring contracts", "set the transfer policy and scouting tasks", "plan the registration list"]

    out = {"season": season, "club_id": cid, "club": ct.str_cols["name"][crow], "date": format_day(w.calendar.today), "place": place,
           "clubs": n, "last_place": last_place, "expected_place": expected, "continental": negotiation.plays_continentally(w, cid),
           "youth_share": round(share, 3), "transfer_balance": net, "balance_change": balance, "squad_value": _squad_value(w, cid),
           "best": best, "signings": sorted(signings, key=lambda x: -x["fee"])[:8], "goals": goals, "areas": areas,
           "overall": overall, "owner": verdict, "advice": advice, "tasks": tasks,
           "coach_results_share": "mostly the head coach" if place and place > expected + 2 else "shared"}
    c.setdefault("reviews", []).append(out)
    c["reviews"] = c["reviews"][-12:]
    D.post(w, "owner", "Season review is ready", f"The owner is {verdict}.", {"type": "season"}, key=f"review{cid}:{season}")
    w.version += 1
    return out
