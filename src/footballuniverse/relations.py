"""The director's working relationships: head coach (advice only), staff (hire/fire), owner (requests, dismissal) and the job market.

Nobody here is scripted for the user. The owner judges the director with the same formula as he judges AI directors (``staff.review``),
the coach answers from his own character and his trust in the director, candidates and clubs decide from their own interests.
"""
from __future__ import annotations

import numpy as np

from . import contracts, director as D, owners, staff
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, STAFF_DIRECTOR, STAFF_MANAGER, STAFF_SCOUT, World

ASK_GAP = 60                       # days between two budget requests
MIN_TENURE = staff.MIN_TENURE


def _crow(w: World) -> int:
    return D.user_club_row(w)


def _label(x: float) -> str:
    return "very low" if x < 5 else "low" if x < 9 else "average" if x < 13 else "high" if x < 17 else "very high"


# ------------------------------------------------------------------------------------------------------------------ staff
def staff_view(w: World) -> dict:
    cid = D.user_club_id(w)
    pt, st, co = w.tables["persons"], w.tables["staff"], w.tables["contracts"]
    hold = staff.holders(w)
    mine = []
    for role, name in staff.ROLE_NAMES.items():
        for r in hold.get((cid, role), []):
            s = staff.row_of(w, int(pt.id[r]))
            sk = int(st.cols[staff.SKILL_OF[role]][s]) if s >= 0 else 0
            c = int(pt.cols["contract"][r]) - 1
            mine.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "role": name, "role_code": role, "skill": _label(sk),
                         "wage": int(co.cols["wage"][c]) if c >= 0 else 0, "until": format_day(int(co.cols["end"][c])) if c >= 0 else None,
                         "since": format_day(int(st.cols["since"][s])) if s >= 0 else None, "you": int(pt.id[r]) == D.user_person_id(w)})
    need = [staff.ROLE_NAMES[role] for r, role in staff.vacancies(w) if r == _crow(w)]
    return {"staff": mine, "vacancies": need, "roles": {str(k): v for k, v in staff.ROLE_NAMES.items() if k != STAFF_DIRECTOR}}


def candidates(w: World, role: int) -> list:
    if role not in staff.ROLE_NAMES or role == STAFF_DIRECTOR:
        raise D.DirectorError("choose a role you can hire for")
    pt, st = w.tables["persons"], w.tables["staff"]
    rows = staff._seekers(w, role)
    out = []
    ct = w.tables["clubs"]
    wage_scale = float(ct.cols["revenue"][_crow(w)]) * staff.SHARE[role]
    for r in rows.tolist():
        s = staff.row_of(w, int(pt.id[r]))
        if s < 0:
            continue
        sk = int(st.cols[staff.SKILL_OF[role]][s])
        out.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "age": int((w.calendar.today - pt.cols["birth_day"][r]) / 365.25),
                    "skill": _label(sk), "_sk": sk, "standing": D.reputation_label(float(st.cols["reputation"][s])), "ask": int(wage_scale * (0.7 + sk / 20.0 * 0.6))})
    out.sort(key=lambda x: -x["_sk"])
    for o in out:
        o.pop("_sk")
    return out[:25]


def hire(w: World, person_id: int, role: int) -> dict:
    pt = w.tables["persons"]
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    if role == STAFF_DIRECTOR or role not in staff.ROLE_NAMES:
        raise D.DirectorError("that role is not for hire")
    if not pt.has(person_id):
        raise D.DirectorError("no such person")
    r = pt.row(person_id)
    if int(pt.cols["role"][r]) != ROLE_STAFF or int(pt.cols["staff_role"][r]) != role or int(pt.cols["club_id"][r]) != 0:
        raise D.DirectorError("he is not available for this post")
    have = staff.holders(w).get((cid, role), [])
    cap = staff.plan_for(int(staff._tiers(w)[_crow(w)])).get(role, 1) + 1
    if len(have) >= cap:
        raise D.DirectorError(f"the club already has enough {staff.ROLE_NAMES[role].lower()}s: release one first")
    st = w.tables["staff"]
    staff._clear_contract(w, r)
    pt.cols["club_id"][r] = cid
    pt.cols["moved_day"][r] = w.calendar.today
    s = staff.row_of(w, person_id)
    st.cols["since"][s] = w.calendar.today
    st.cols["promised"][s] = int(w.tables["clubs"].cols["transfer_budget"][_crow(w)])
    st.cols["m_owner"][s] = 10
    staff._open_job(w, person_id, cid, role)
    contracts.cover(w)
    w.log_event("StaffAppointed", {"person_id": person_id, "club_id": cid, "staff_role": role})
    w.version += 1
    return {"message": f"{pt.str_cols['name'][r]} has joined as {staff.ROLE_NAMES[role].lower()}."}


def fire(w: World, person_id: int) -> dict:
    pt = w.tables["persons"]
    cid = D.user_club_id(w)
    if not pt.has(person_id) or int(pt.cols["club_id"][pt.row(person_id)]) != cid or person_id == D.user_person_id(w):
        raise D.DirectorError("he does not work for you")
    r = pt.row(person_id)
    role = int(pt.cols["staff_role"][r])
    if int(pt.cols["role"][r]) != ROLE_STAFF or role not in staff.ROLE_NAMES:
        raise D.DirectorError("he is not a member of staff")
    name = pt.str_cols["name"][r]
    s = staff.row_of(w, person_id)
    staff.remember(w, s, "m_director", -40)
    staff._leave(w, r, staff.R_SACKED)
    if role == STAFF_MANAGER:
        D.post(w, "coach", "You dismissed the head coach", "The owner will appoint a caretaker; you can hire a new one from the staff page.", {"type": "staff"}, action=False,
               key=f"fire{person_id}")
    return {"message": f"{name} has been dismissed; compensation is paid."}


# ------------------------------------------------------------------------------------------------------------------ head coach
def coach_view(w: World) -> dict:
    cid = D.user_club_id(w)
    pt, st = w.tables["persons"], w.tables["staff"]
    rows = staff.holders(w).get((cid, STAFF_MANAGER), [])
    if not rows:
        return {"coach": None, "note": "The club has no head coach at the moment."}
    r = rows[0]
    s = staff.row_of(w, int(pt.id[r]))
    ch = staff.character(w, int(pt.id[r]))
    trust = int(st.cols["m_director"][s])
    squad = D.squad_rows(w, cid)
    squad = squad[pt.cols["loan_from"][squad] == 0]
    depth = np.bincount(pt.cols["position"][squad].astype(int), minlength=4)[:4]
    need = staff.needs_of(int(st.cols["formation"][s]))[1]
    wish = [{"position": p, "have": int(depth[i]), "wants": int(need[i])} for i, p in enumerate(("GK", "DEF", "MID", "FWD")) if depth[i] < need[i]]
    return {"coach": {"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "formation": staff._forms()[int(ch["formation"])], "goal": staff.GOALS[int(ch["goal"])],
                      "trust_in_you": "strong" if trust > 30 else "good" if trust > 5 else "neutral" if trust > -15 else "uneasy" if trust > -40 else "poor"},
            "wishes": wish, "advice": D.career(w).get("advice", [])[-12:][::-1]}


def advise(w: World, kind: str, pid: int) -> dict:
    """The director recommends; the coach decides (and remembers how it was done)."""
    if kind not in ("sign", "play", "rest"):
        raise D.DirectorError("advice can be: sign, play, rest")
    cid = D.user_club_id(w)
    pt, st = w.tables["persons"], w.tables["staff"]
    rows = staff.holders(w).get((cid, STAFF_MANAGER), [])
    if not rows:
        raise D.DirectorError("you have no head coach to advise")
    r = rows[0]
    s = staff.row_of(w, int(pt.id[r]))
    if not pt.has(pid):
        raise D.DirectorError("no such player")
    c = D.career(w)
    if any(a["player"] == pid and a["kind"] == kind and w.calendar.today - a["day"] < 30 for a in c.get("advice", [])):
        raise D.DirectorError("you have just told him this")
    p = pt.row(pid)
    trust = float(st.cols["m_director"][s]) / 100.0
    stubborn = float(st.cols["principle"][s]) / 20.0
    ca = float(pt.cols["ability"][p])
    squad = D.squad_rows(w, cid)
    squad = squad[pt.cols["loan_from"][squad] == 0]
    mine = int(pt.cols["club_id"][p]) == cid
    rng = w.rng.get("coach")
    if kind == "sign":
        median = float(np.median(pt.cols["ability"][squad])) if len(squad) else 0.0
        fits = ca > median
        u = (1.0 if fits else -1.0) + trust - 1.2 * stubborn * (0.0 if fits else 1.0) + rng.normal(0, 0.4)
        ok = u > 0
        reply = "He is the type of player I want. Go ahead." if ok and fits else "I could use him, if the price is right." if ok else "I do not see him playing for us."
    else:
        if not mine:
            raise D.DirectorError("choose one of your own players")
        u = trust - 1.1 * stubborn + rng.normal(0, 0.5)
        ok = u > 0
        reply = ("Fair point, I will give him a chance." if kind == "play" else "Agreed, he needs a rest.") if ok else "I pick the team. I will decide who plays."
    staff.remember(w, s, "m_director", 3 if ok else -2 if stubborn > 0.5 else 0)
    c.setdefault("advice", []).append({"kind": kind, "player": pid, "name": pt.str_cols["name"][p], "day": w.calendar.today, "date": format_day(w.calendar.today),
                                       "accepted": bool(ok), "reply": reply})
    c["advice"] = c["advice"][-40:]
    return {"accepted": bool(ok), "message": f"{pt.str_cols['name'][r]}: \"{reply}\""}


# ------------------------------------------------------------------------------------------------------------------ owner
def owner_view(w: World) -> dict:
    cid = D.user_club_id(w)
    ct, st = w.tables["clubs"], w.tables["staff"]
    crow = _crow(w)
    rows = np.array([crow])
    amb, pat, gen = (float(owners.trait(w, k, rows)[0]) for k in ("ambition", "patience", "generosity"))
    s = staff.row_of(w, D.user_person_id(w))
    trust = int(st.cols["m_owner"][s])
    gap = float(staff._expectation_gap(w, rows)[0])
    c = D.career(w)
    last = min(int(c.get("ask_day", {}).get(k, -999)) for k in ("transfer_budget", "wage_budget")) if isinstance(c.get("ask_day"), dict) else -999
    return {"owner": {"ambition": _label(amb), "patience": _label(pat), "generosity": _label(gen), "has_owner": int(ct.cols["owner"][crow]) > 0},
            "confidence": "high" if trust > 30 else "good" if trust > 0 else "shaky" if trust > -30 else "very low",
            "expectation": "above expectations" if gap < -0.1 else "as expected" if gap < 0.1 else "below expectations" if gap < 0.3 else "far below expectations",
            "budgets": {"transfer": int(ct.cols["transfer_budget"][crow]), "wage": int(ct.cols["wage_budget"][crow])},
            "can_ask": True, "next_ask": None, "ask_days": {k: format_day(int(c.get("ask_day", {}).get(k, -999)) + ASK_GAP) for k in ("transfer_budget", "wage_budget") if k in c.get("ask_day", {})},
            "requests": c.get("owner_log", [])[-10:][::-1]}


def request(w: World, kind: str, amount: int, reason: str = "") -> dict:
    if kind not in ("transfer_budget", "wage_budget"):
        raise D.DirectorError("you can ask for the transfer or the wage budget")
    amount = int(amount)
    crow = _crow(w)
    ct, st = w.tables["clubs"], w.tables["staff"]
    cur = int(ct.cols[kind][crow])
    if amount <= 0:
        raise D.DirectorError("name an amount")
    c = D.career(w)
    asks = c.setdefault("ask_day", {})
    if not isinstance(asks, dict):
        asks = c["ask_day"] = {}
    if w.calendar.today - int(asks.get(kind, -999)) < ASK_GAP:
        raise D.DirectorError("you have asked the owner recently: wait a little")
    rows = np.array([crow])
    gen, pat = float(owners.trait(w, "generosity", rows)[0]), float(owners.trait(w, "patience", rows)[0])
    s = staff.row_of(w, D.user_person_id(w))
    trust = float(st.cols["m_owner"][s]) / 100.0
    gap = float(staff._expectation_gap(w, rows)[0])
    crisis = int(ct.cols["crisis"][crow])
    rel = amount / max(cur, 1)
    u = 0.9 * (gen - 10) / 10 + 1.2 * trust - 0.5 * gap - 1.8 * rel - 1.5 * crisis + 0.4 + (0.3 if reason else 0.0)
    if int(ct.cols["owner"][crow]) <= 0:
        u -= 0.5                                                      # a club with no owner cannot give out money it does not have
    rng = w.rng.get("owner")
    ok = u + rng.normal(0, 0.4) > 0
    got = amount if ok else (amount // 3 if u > -0.8 and crisis == 0 else 0)
    asks[kind] = w.calendar.today
    if got:
        ct.cols[kind][crow] = cur + got
        if kind == "transfer_budget":
            st.cols["promised"][s] = int(ct.cols[kind][crow])
        staff.remember(w, s, "m_owner", 2)
    else:
        staff.remember(w, s, "m_owner", -2)
    text = (f"The owner agrees: +{got:,} to the {kind.replace('_', ' ')}." if got == amount else
            f"The owner will give {got:,} of the {amount:,} you asked for." if got else "The owner turns the request down.")
    c.setdefault("owner_log", []).append({"date": format_day(w.calendar.today), "kind": kind, "asked": amount, "granted": got, "text": text})
    c["owner_log"] = c["owner_log"][-30:]
    D.post(w, "owner", text, "", {"type": "director"}, action=False, key=f"ask{w.calendar.today}{kind}")
    w.version += 1
    return {"granted": got, "message": text}


def review(w: World) -> None:
    """Monthly: the owner judges the director as he judges anyone (same inputs as staff.review). Dismissal is not the end of the career."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return
    ct, st = w.tables["clubs"], w.tables["staff"]
    crow = _crow(w)
    s = staff.row_of(w, D.user_person_id(w))
    if s < 0 or w.calendar.today - int(st.cols["since"][s]) < MIN_TENURE:
        return
    rows = np.array([crow])
    gap = float(staff._expectation_gap(w, rows)[0])
    form = float(ct.cols["form"][crow]) / 100.0 - 0.5
    pat, amb = float(owners.trait(w, "patience", rows)[0]), float(owners.trait(w, "ambition", rows)[0])
    trust, conflict = float(st.cols["m_owner"][s]) / 100.0, float(st.cols["m_conflict"][s]) / 100.0
    crisis = 1.0 if ct.cols["crisis"][crow] >= 2 else 0.0
    pressure = (1.6 * gap - 1.1 * form) * (0.6 + amb / 20.0)
    u = 2.4 * pressure - 1.6 * (pat / 20.0) - 0.9 - 0.7 * trust + 0.9 * conflict + 0.35 * crisis + 0.5
    p = float(np.clip(1.0 / (1.0 + np.exp(-u)) * 0.045, 0.0, 0.06))
    if gap > 0.15 and p > 0.02:
        D.post(w, "owner", "The owner is unhappy with results", "Your position is under pressure.", {"type": "director"}, action=False, key=f"warn{w.calendar.today // 90}")
    if w.rng.get("owner").random() < p:
        club = str(ct.str_cols["name"][crow])
        staff.remember(w, s, "m_sacked", 30)
        st.cols["reputation"][s] = max(1.0, float(st.cols["reputation"][s]) - 6.0)
        c["_dismissed"] = True
        D.leave(w, "sacked")
        c["_dismissed"] = False
        D.post(w, "dismissed", f"{club} have dismissed you", "Your career goes on: look for a new post in the job market.", {"type": "jobs"}, key=f"sacked{w.calendar.today}")
    else:
        c["reputation"] = float(st.cols["reputation"][s])


# ------------------------------------------------------------------------------------------------------------------ job market
def _fit(w: World, club_row: int) -> tuple:
    """(score, 'club wants a better name' margin) of the user for a club: his reputation against what the club expects of a director."""
    c = D.career(w)
    ct = w.tables["clubs"]
    rep = float(c["reputation"])
    need = float(ct.cols["reputation"][club_row]) * 0.4 + 2.0
    return rep - need, need


def _pressured(w: World) -> set:
    """Clubs whose owner is dissatisfied with the sitting director (results far below standing, or a crisis): they listen to applications."""
    ct, st = w.tables["clubs"], w.tables["staff"]
    pt = w.tables["persons"]
    out = set()
    hold = staff.holders(w)
    rows = staff._staffed_clubs(w)
    gap = staff._expectation_gap(w, rows)
    for crow, g in zip(rows.tolist(), gap.tolist()):
        cid = int(ct.id[crow])
        for h in hold.get((cid, STAFF_DIRECTOR), []):
            s = staff.row_of(w, int(pt.id[h]))
            if s < 0:
                continue
            settled = w.calendar.today - int(st.cols["since"][s]) > MIN_TENURE
            weaker = float(st.cols["reputation"][s]) < float(D.career(w)["reputation"]) - 3.0       # the owner would gladly upgrade
            if weaker or (settled and (g > 0.2 or ct.cols["crisis"][crow] >= 2 or int(st.cols["m_owner"][s]) < 0)):
                out.add(cid)
    return out


def openings(w: World, q: str = "") -> list:
    """Clubs that could take a director now: the post is vacant, or the owner is looking for a change."""
    ct = w.tables["clubs"]
    hold = staff.holders(w)
    pressed = _pressured(w)
    tier = staff._tiers(w)
    c = D.career(w)
    mine = int(c["club_id"])
    out = []
    ql = q.lower()
    for r in staff._staffed_clubs(w).tolist():
        cid = int(ct.id[r])
        if cid == mine or (hold.get((cid, STAFF_DIRECTOR)) and cid not in pressed):
            continue
        name = str(ct.str_cols["name"][r])
        if ql and ql not in name.lower():
            continue
        margin, need = _fit(w, r)
        out.append({"club_id": cid, "club": name, "reputation": int(ct.cols["reputation"][r]), "tier": int(tier[r]),
                    "chance": "good" if margin > 6 else "possible" if margin > -4 else "unlikely", "applied": any(a["club_id"] == cid and a["state"] == "pending" for a in c.get("apps", [])), "why": "vacant" if not hold.get((cid, STAFF_DIRECTOR)) else "the owner would consider a change",
                    "_m": margin})
    out.sort(key=lambda x: (-x["_m"] if x["_m"] < 0 else 0, -x["reputation"]) if False else (-min(x["_m"], 8.0), -x["reputation"]))
    for o in out:
        o.pop("_m")
    return out[:60]


def apply(w: World, club_id: int) -> dict:
    c = D.career(w)
    ct = w.tables["clubs"]
    if not ct.has(club_id):
        raise D.DirectorError("no such club")
    if any(o["club_id"] == club_id for o in c.get("offers", [])):
        raise D.DirectorError("this club has already made you an offer")
    if not any(o["club_id"] == club_id for o in openings(w)):
        raise D.DirectorError("the club has no vacancy for a director")
    if any(a["club_id"] == club_id and a["state"] == "pending" for a in c.setdefault("apps", [])):
        raise D.DirectorError("you have already applied")
    c["apps"].append({"club_id": club_id, "day": w.calendar.today, "due": w.calendar.today + 7 + int(w.rng.get("jobs").integers(0, 8)), "state": "pending"})
    return {"message": "Application sent. The club will answer within two weeks."}


def accept_offer(w: World, club_id: int) -> dict:
    c = D.career(w)
    off = [o for o in c.get("offers", []) if o["club_id"] == club_id]
    if not off:
        raise D.DirectorError("there is no such offer")
    ct = w.tables["clubs"]
    if staff.holders(w).get((club_id, STAFF_DIRECTOR)) and club_id not in _pressured(w):
        c["offers"] = [o for o in c["offers"] if o["club_id"] != club_id]
        raise D.DirectorError("the club has filled the post")
    D.take_post(w, club_id)
    c["offers"] = []
    c["apps"] = []
    return {"message": f"You are the new sporting director of {ct.str_cols['name'][ct.row(club_id)]}."}


def decline_offer(w: World, club_id: int) -> dict:
    c = D.career(w)
    c["offers"] = [o for o in c.get("offers", []) if o["club_id"] != club_id]
    return {"message": "Offer declined."}


def daily(w: World) -> None:
    """Applications are answered; offers expire; an unemployed director (or an ambitious one) receives approaches."""
    c = D.career(w)
    if c is None:
        return
    today = w.calendar.today
    ct = w.tables["clubs"]
    rng = w.rng.get("jobs")
    for a in c.get("apps", []):
        if a["state"] != "pending" or a["due"] > today or not ct.has(a["club_id"]):
            continue
        r = ct.row(a["club_id"])
        margin, _ = _fit(w, r)
        free = not staff.holders(w).get((a["club_id"], STAFF_DIRECTOR)) or a["club_id"] in _pressured(w)
        ok = free and rng.random() < 1.0 / (1.0 + np.exp(-margin / 5.0))
        a["state"] = "offer" if ok else "rejected"
        name = str(ct.str_cols["name"][r])
        if ok:
            c.setdefault("offers", []).append({"club_id": a["club_id"], "until": today + 14, "date": format_day(today)})
            D.post(w, "job", f"{name} offer you the director's post", "Decide within two weeks.", {"type": "jobs"}, key=f"offer{a['club_id']}{today}")
        else:
            D.post(w, "job", f"{name} have turned your application down", "", {"type": "jobs"}, action=False, key=f"rej{a['club_id']}{today}")
    c["offers"] = [o for o in c.get("offers", []) if o["until"] >= today]
    c["apps"] = [a for a in c.get("apps", []) if a["state"] == "pending" or today - a["due"] < 60]
    if today % 30 == 0 and (not c["club_id"] or float(c["reputation"]) > 55) and len(c.get("offers", [])) < 3:
        ops = [o for o in openings(w) if o["chance"] != "unlikely"]
        if ops and rng.random() < (0.9 if not c["club_id"] else 0.25):
            o = ops[int(rng.integers(0, min(len(ops), 12)))]
            if not any(x["club_id"] == o["club_id"] for x in c.get("offers", [])):
                c.setdefault("offers", []).append({"club_id": o["club_id"], "until": today + 14, "date": format_day(today)})
                D.post(w, "job", f"{o['club']} approach you about their director's post", "Decide within two weeks.", {"type": "jobs"}, key=f"appr{o['club_id']}{today}")


def jobs_view(w: World, q: str = "") -> dict:
    c = D.career(w)
    ct = w.tables["clubs"]
    offers = [{**o, "club": str(ct.str_cols["name"][ct.row(o["club_id"])]), "reputation": int(ct.cols["reputation"][ct.row(o["club_id"])])} for o in c.get("offers", []) if ct.has(o["club_id"])]
    apps = [{**a, "club": str(ct.str_cols["name"][ct.row(a["club_id"])]), "date": format_day(a["day"])} for a in c.get("apps", [])[-15:][::-1] if ct.has(a["club_id"])]
    hist = []
    for h in c["history"][::-1]:
        hist.append({"club": str(ct.str_cols["name"][ct.row(h["club_id"])]) if ct.has(h["club_id"]) else "", "from": format_day(h["from"]), "to": format_day(h["to"]) if h["to"] else "now", "reason": h["reason"]})
    return {"employed": bool(c["club_id"]), "reputation": D.reputation_label(float(c["reputation"])), "offers": offers, "applications": apps, "openings": openings(w, q), "history": hist}
