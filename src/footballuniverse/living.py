"""The director's academy and his life between transfer windows: youth plans, academy history, personal news, open tasks and
the record of his career. Everything comes from what happened in the simulation; nothing is invented.

State in ``w.meta["career"]``: ``dev_plans`` (per youngster), ``settings["news"]`` ("all", "important" or "off").
"""
from __future__ import annotations

import numpy as np

from . import contracts, director as D, knowledge as K, market, negotiation
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, World

POS = ("GK", "DEF", "MID", "FWD")
YOUTH_AGE = 20                                       # up to this age a player is part of the academy work
ROLES = ("first team", "rotation", "cover", "youth team", "loan")
NEWS_LEVELS = ("all", "important", "off")


def _club(w: World) -> tuple:
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    return cid, w.tables["clubs"].row(cid)


def _season_minutes(w: World, ids: np.ndarray, since: int) -> dict:
    mp = w.tables["mplayers"]
    if not mp.n:
        return {}
    sel = np.isin(mp.col("person_id"), ids) & (mp.col("day") >= since)
    out: dict = {}
    for p, m in zip(mp.col("person_id")[sel].tolist(), mp.col("minutes")[sel].tolist()):
        out[p] = out.get(p, 0) + m
    return out


def _season_start(w: World) -> int:
    c = D.career(w)
    return int(c.get("season_base", {}).get("day", c["since"]))


def _range(mu: float, sd: float) -> list:
    return [round(float(np.clip((mu - 1.28 * sd) / 10.0, 1, 20)), 1), round(float(np.clip((mu + 1.28 * sd) / 10.0, 1, 20)), 1)]


# ------------------------------------------------------------------------------------------------------------------ academy
def academy_overview(w: World) -> dict:
    """The club's youngsters: what the club thinks of them, how much they play, how ready they look."""
    cid, crow = _club(w)
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    from . import orgs
    teams = orgs.teams_of(w, orgs.org_of(w, cid))
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    mine = (np.isin(pt.col("club_id"), teams) | np.isin(pt.col("loan_from"), teams))
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & mine
                      & ((age <= YOUTH_AGE) | (pt.col("squad") == 1)))[0]
    squad = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == cid) & (pt.col("squad") == 0))[0]
    first = np.sort(K.perceived(w, cid, squad))[::-1] if len(squad) else np.array([80.0])
    bar11 = float(first[min(10, len(first) - 1)])
    bar20 = float(first[min(19, len(first) - 1)])
    est = K.estimate(w, cid, rows)
    minutes = _season_minutes(w, pt.id[rows], _season_start(w))
    plans = D.career(w).get("dev_plans", {})
    out = []
    for i, r in enumerate(rows.tolist()):
        pid = int(pt.id[r])
        mu, sd, pot, pot_sd = (float(est[k][i]) for k in ("mu", "sd", "pot", "pot_sd"))
        a = float(age[r])
        readiness = "ready for the first team" if mu >= bar20 else "ready for a loan" if mu >= bar20 - 18 and a >= 17 else "keep developing"
        advice = ("give him first-team minutes" if mu >= bar11 else "train with the first team" if mu >= bar20 else
                  "find him a loan" if readiness == "ready for a loan" and minutes.get(pid, 0) < 450 else
                  "release at the end of the contract" if pot < bar20 - 15 and a >= 19 else "stay in the youth team")
        c = contracts.current(w, r)
        team = int(pt.cols["club_id"][r])
        out.append({"id": pid, "name": pt.str_cols["name"][r], "age": int(a), "position": POS[int(pt.cols["position"][r])],
                    "team": ct.str_cols["name"][ct.row(team)] if team else None,
                    "group": "on loan" if pt.cols["loan_from"][r] else "U17" if a < 17 else "U19" if a < 19 else "U21",
                    "level": _range(mu, sd), "potential": _range(pot, pot_sd), "minutes": int(minutes.get(pid, 0)),
                    "contract_end": format_day(int(co.cols["end"][c])) if c >= 0 else None,
                    "readiness": readiness, "advice": advice, "plan": plans.get(str(pid))})
    out.sort(key=lambda x: (-x["level"][1], x["name"]))
    counts = {g: sum(p["group"] == g for p in out) for g in ("U17", "U19", "U21", "on loan")}
    depth = {p: sum(x["position"] == p for x in out) for p in POS}
    return {"players": out, "groups": counts, "depth": depth, "roles": list(ROLES)}


def set_development_plan(w: World, pid: int, role: str, minutes: int = 0, months: int = 6) -> dict:
    """What the club intends for a youngster and when it will look again. Nothing is guaranteed: the coach picks the team."""
    cid, _ = _club(w)
    pt = w.tables["persons"]
    if not pt.has(pid):
        raise D.DirectorError("no such player")
    r = pt.row(pid)
    if int(pt.cols["club_id"][r]) != cid and int(pt.cols["loan_from"][r]) != cid:
        raise D.DirectorError("he is not your player")
    plans = D.career(w).setdefault("dev_plans", {})
    if not role:
        plans.pop(str(pid), None)
        return {"message": "Plan removed."}
    if role not in ROLES:
        raise D.DirectorError(f"role must be one of {ROLES}")
    due = w.calendar.today + 30 * int(np.clip(months, 1, 24))
    plans[str(pid)] = {"role": role, "minutes": int(np.clip(minutes, 0, 4000)), "set": format_day(w.calendar.today),
                       "review": format_day(due), "review_day": due, "told": False}
    return {"message": "Development plan saved."}


def review_plans(w: World) -> None:
    """Weekly: a plan whose review date has come reaches the inbox, with what actually happened."""
    c = D.career(w)
    pt = w.tables["persons"]
    for key, plan in c.get("dev_plans", {}).items():
        if plan["told"] or plan["review_day"] > w.calendar.today or not pt.has(int(key)):
            continue
        plan["told"] = True
        pid = int(key)
        played = _season_minutes(w, np.array([pid]), _season_start(w)).get(pid, 0)
        name = pt.str_cols["name"][pt.row(pid)]
        D.post(w, "contract", f"Time to review {name}'s development plan",
               f"Planned: {plan['role']}, {plan['minutes']} minutes. Played this season: {played}.", {"type": "person", "id": pid},
               key=f"plan{pid}{plan['review_day']}")


def academy_history(w: World) -> dict:
    """Players the academy produced: where they are, what they played and what they brought in."""
    cid, crow = _club(w)
    pt, ct, tr, mp = w.tables["persons"], w.tables["clubs"], w.tables["transfers"], w.tables["mplayers"]
    org = int(ct.cols["org_id"][crow]) or cid
    rows = np.nonzero((pt.col("academy") == org) & (pt.col("role") == ROLE_PLAYER))[0]
    ids = pt.id[rows]
    minutes: dict = {}
    if mp.n:
        sel = (mp.col("team_id") == cid) & np.isin(mp.col("person_id"), ids)
        for p, m in zip(mp.col("person_id")[sel].tolist(), mp.col("minutes")[sel].tolist()):
            minutes[p] = minutes.get(p, 0) + m
    fees: dict = {}
    if tr.n:
        sel = (tr.col("from_club") == cid) & np.isin(tr.col("person_id"), ids)
        for p, f in zip(tr.col("person_id")[sel].tolist(), tr.col("fee")[sel].tolist()):
            fees[p] = fees.get(p, 0) + f
    caps = set(w.tables["nt_squad"].col("person_id").tolist()) if w.tables["nt_squad"].n else set()
    listed = []
    for r, pid in zip(rows.tolist(), ids.tolist()):
        if not (minutes.get(pid) or fees.get(pid) or pid in caps):
            continue
        club = int(pt.cols["club_id"][r])
        listed.append({"id": int(pid), "name": pt.str_cols["name"][r], "club": ct.str_cols["name"][ct.row(club)] if club else None,
                       "still_here": club == cid, "minutes": int(minutes.get(pid, 0)), "sold_for": int(fees.get(pid, 0)),
                       "national_team": pid in caps, "active": bool(pt.cols["status"][r] == ACTIVE)})
    listed.sort(key=lambda x: (-x["sold_for"], -x["minutes"]))
    return {"graduates": int(len(rows)), "first_team": sum(1 for p in minutes.values() if p), "sold": len(fees),
            "income": int(sum(fees.values())), "internationals": sum(1 for p in ids.tolist() if p in caps), "players": listed[:60]}


# --------------------------------------------------------------------------------------------------------------------- news
def personal_news(w: World, limit: int = 40) -> dict:
    """News about people and clubs this director cares about, picked from the world's real news."""
    from . import news as N
    c = D.career(w)
    level = c["settings"].get("news", "all")
    nw, pt, ct = w.tables["news"], w.tables["persons"], w.tables["clubs"]
    if level == "off" or not nw.n:
        return {"level": level, "rows": []}
    cid = int(c["club_id"])
    former = {int(h["club_id"]) for h in c["history"] if h["club_id"] != cid}
    watched = {int(p) for p in c.get("watch", [])}
    tr = w.tables["transfers"]
    ex_players: set = set()
    for h in c["history"]:
        if tr.n:
            gone = (tr.col("from_club") == h["club_id"]) & (tr.col("day") >= h["from"])
            ex_players |= set(tr.col("person_id")[gone].tolist())
    coaches: set = set()
    jobs = w.tables["staff_jobs"]
    for h in c["history"]:
        sel = (jobs.col("club_id") == h["club_id"]) & (jobs.col("role") == 1) & (jobs.col("start") >= h["from"] - 3650)
        coaches |= set(jobs.col("person_id")[sel].tolist())
    rivals: set = set()
    if cid:
        comp = int(ct.cols["comp_id"][ct.row(cid)])
        if comp:
            peers = np.nonzero((ct.col("comp_id") == comp) & (ct.col("alive") == 1))[0]
            order = peers[np.argsort(-ct.cols["reputation"][peers], kind="stable")]
            at = int(np.nonzero(ct.id[order] == cid)[0][0]) if cid in ct.id[order] else 0
            rivals = {int(ct.id[r]) for r in order[max(at - 2, 0):at + 3].tolist()} - {cid}
    org = int(ct.cols["org_id"][ct.row(cid)]) or cid if cid else 0
    rows = []
    pid_col, club_col, other_col = nw.col("person_id"), nw.col("club_id"), nw.col("other_id")
    interesting = np.isin(pid_col, list(watched | ex_players | coaches) or [-1]) | np.isin(club_col, list(former | rivals) or [-1])
    if org:
        ids = pt.id[np.nonzero(pt.col("academy") == org)[0]]
        interesting |= np.isin(pid_col, ids) & (club_col != cid)
    for i in np.nonzero(interesting)[0][::-1].tolist():
        person, club, other = int(pid_col[i]), int(club_col[i]), int(other_col[i])
        etype = N.TYPES[int(nw.cols["etype"][i])]
        if person in watched:
            why, weight = "a player you follow", 2
        elif person in ex_players:
            why, weight = "a former player of yours", 2 if etype == "PlayerTransferred" else 1
        elif person in coaches:
            why, weight = "a coach you worked with", 1
        elif club in former:
            why, weight = "a former club of yours", 1
        elif club in rivals:
            why, weight = "a rival", 1 if etype == "PlayerTransferred" else 0
        else:
            why, weight = "an academy graduate", 1
        if level == "important" and weight < 2:
            continue
        rows.append({"row": i, "date": format_day(int(nw.cols["day"][i])), "type": etype, "why": why, "important": weight >= 2,
                     "player_id": person or None, "player": pt.str_cols["name"][pt.row(person)] if person and pt.has(person) else None,
                     "club_id": club or None, "club": ct.str_cols["name"][ct.row(club)] if club and ct.has(club) else None,
                     "other": ct.str_cols["name"][ct.row(other)] if other and ct.has(other) else None})
        if len(rows) >= limit:
            break
    return {"level": level, "rows": rows}


def set_news_level(w: World, level: str) -> dict:
    if level not in NEWS_LEVELS:
        raise D.DirectorError(f"level must be one of {NEWS_LEVELS}")
    D.career(w)["settings"]["news"] = level
    return {"message": "Saved."}


# -------------------------------------------------------------------------------------------------------------------- tasks
def tasks(w: World) -> list:
    """What the club's own state asks of the director right now. No invented daily chores."""
    cid, crow = _club(w)
    c = D.career(w)
    pt, co, deals = w.tables["persons"], w.tables["contracts"], w.tables["deals"]
    today = w.calendar.today
    out = []

    def add(kind: str, count: int, link: str, urgent: bool = False) -> None:
        if count:
            out.append({"kind": kind, "count": int(count), "link": link, "urgent": urgent})

    if deals.n:
        live = (deals.col("stage") <= market.TERMS) & ((deals.col("buyer") == cid) | (deals.col("seller") == cid))
        add("negotiations waiting for you", int((live & np.isin(deals.col("user"), market.WAITING_FOR_USER)).sum()), "/director/transfers", True)
    squad = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == cid) & (pt.col("loan_from") == 0))[0]
    cr = pt.cols["contract"][squad] - 1
    left = np.where(cr >= 0, co.cols["end"][np.maximum(cr, 0)] - today, 9999)
    add("contracts ending within six months", int(((left > 0) & (left <= 200)).sum()), "/director/squad")
    loaned = np.nonzero((pt.col("loan_from") == cid) & (pt.col("status") == ACTIVE))[0]
    played = _season_minutes(w, pt.id[loaned], today - 60) if len(loaned) else {}
    add("loaned players who hardly play", sum(1 for p in pt.id[loaned].tolist() if played.get(p, 0) < 90), "/director/squad")
    add("development plans to review", sum(1 for k, v in c.get("dev_plans", {}).items() if v["review_day"] <= today), "/director/academy")
    from . import scouting
    add("scouts without a task", sum(1 for s in scouting.scouts(w) if not s["busy"] and s["id"] != D.user_person_id(w)), "/director/scouting")
    add("promises falling due", sum(1 for p in negotiation.view(w, cid) if p["state"] == "open"
                                    and p["due"] <= format_day(today + 90)), "/director/transfers")
    from . import owner_goals
    add("owner objectives not met yet", sum(1 for o in owner_goals.objectives(w) if not o["met"]), "/director/owner")
    order = {True: 0, False: 1}
    return sorted(out, key=lambda x: order[x["urgent"]])


# ------------------------------------------------------------------------------------------------------------------- career
def career_record(w: World) -> dict:
    """The director's posts, the deals made in each and how he left."""
    c = D.career(w)
    ct, tr, pt = w.tables["clubs"], w.tables["transfers"], w.tables["persons"]
    spells = []
    for h in c["history"]:
        cid, start, end = int(h["club_id"]), int(h["from"]), int(h["to"]) or w.calendar.today
        row = ct.row(cid)
        bought = sold = spent = income = 0
        best = None
        if tr.n:
            period = (tr.col("day") >= start) & (tr.col("day") <= end)
            inn = np.nonzero(period & (tr.col("to_club") == cid))[0]
            out = np.nonzero(period & (tr.col("from_club") == cid))[0]
            bought, sold = len(inn), len(out)
            spent, income = int(tr.col("fee")[inn].sum()), int(tr.col("fee")[out].sum())
            gains = []
            for i in inn.tolist():
                pid = int(tr.cols["person_id"][i])
                if pt.has(pid):
                    gains.append((int(market.market_value(w, np.array([pt.row(pid)]))[0]) - int(tr.cols["fee"][i]), pid))
            if gains and max(gains)[0] > 0:
                pid = max(gains)[1]
                best = {"id": pid, "name": pt.str_cols["name"][pt.row(pid)]}
        reviews = [r for r in c.get("reviews", []) if r["club_id"] == cid]
        goals = [g for r in reviews for g in r["goals"] if g["final"]]
        spells.append({"club_id": cid, "club": ct.str_cols["name"][row], "from": format_day(start),
                       "to": format_day(int(h["to"])) if h["to"] else None, "left": h["reason"] or None, "seasons": len(reviews),
                       "bought": bought, "sold": sold, "spent": spent, "income": income, "best_signing": best,
                       "goals_met": sum(g["met"] for g in goals), "goals": len(goals),
                       "best_place": min((r["place"] for r in reviews if r["place"]), default=None),
                       "owner_view": reviews[-1]["owner"] if reviews else None})
    return {"spells": spells[::-1], "reputation": D.reputation_label(float(c["reputation"]))}
