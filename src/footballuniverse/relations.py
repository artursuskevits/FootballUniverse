"""The director's working relationships: head coach (advice only), staff (hire/fire), owner (requests, dismissal) and the job market.

Nobody here is scripted for the user. The owner judges the director with the same formula as he judges AI directors (``staff.review``),
the coach answers from his own character and his trust in the director, candidates and clubs decide from their own interests.
"""
from __future__ import annotations

import numpy as np

from . import contracts, director as D, owners, staff
from .calendar import format_day
from . import scouting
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


def _country(w: World, aid: int) -> str:
    at = w.tables["assocs"]
    return str(at.str_cols["name"][at.row(aid)]) if at.has(aid) else ""


def _too_small(w: World, person_id: int) -> bool:
    """Somebody with a big name does not take a post far below it."""
    st, ct = w.tables["staff"], w.tables["clubs"]
    s = staff.row_of(w, person_id)
    return s >= 0 and float(st.cols["reputation"][s]) > float(ct.cols["reputation"][_crow(w)]) + 30.0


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
        pid = int(pt.id[r])
        row = {"id": pid, "name": pt.str_cols["name"][r], "age": int((w.calendar.today - pt.cols["birth_day"][r]) / 365.25),
               "skill": _label(sk), "_sk": sk, "standing": D.reputation_label(float(st.cols["reputation"][s])), "ask": int(wage_scale * (0.7 + sk / 20.0 * 0.6)),
               "countries": sorted(x for x in (_country(w, a) for a in scouting.countries(w, pid)) if x),
               "would_join": not _too_small(w, pid)}
        if role == STAFF_SCOUT:
            spec = scouting.speciality(w, pid)
            row.update(position=scouting.POSITIONS[spec["pos"]] if spec["pos"] >= 0 else None, ages=spec["age"] or None,
                       potential_skill=_label(spec["potential"]))
        if role == STAFF_MANAGER:
            ch = staff.character(w, pid)
            row.update(formation=staff._forms()[int(ch["formation"])], goal=staff.GOALS[int(ch["goal"])])
        out.append(row)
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
    if _too_small(w, person_id):
        raise D.DirectorError("he is not interested: he wants a bigger club")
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
    if role == STAFF_MANAGER and w.calendar.today - int(D.career(w).get("coach_change_approved", -999)) > 90:
        staff.remember(w, staff.row_of(w, D.user_person_id(w)), "m_owner", -8)     # done without asking the owner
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
            "wishes": wish, "advice": D.career(w).get("advice", [])[-12:][::-1], "formations": staff._forms(),
            "active": {"players": len([1 for e in prefs(w)["players"].values() if e["until"] >= w.calendar.today]), "formation": bool(prefs(w).get("formation")), "youth": bool(prefs(w).get("youth"))}}


ADVICE = ("sign", "play", "rest", "formation", "youth")
PREF_DAYS = 56


def prefs(w: World) -> dict:
    return D.career(w).setdefault("coach_pref", {"players": {}, "formation": None, "youth": None})


def coach_nudges(w: World, teams: np.ndarray, R: np.ndarray, young: np.ndarray, taste: np.ndarray) -> np.ndarray:
    """Match selection hook: (n, width) extra value for players the coach agreed to use more or less, and a taste bonus for a formation he
    agreed to try. Small on purpose: a nudge among equals, never an order (a clearly better player still plays)."""
    out = np.zeros(young.shape)
    c = D.career(w)
    if c is None or not c.get("club_id") or "coach_pref" not in c:
        return out
    hit = np.nonzero(teams == int(c["club_id"]))[0]
    if not len(hit):
        return out
    p, today = c["coach_pref"], w.calendar.today
    pt = w.tables["persons"]
    for i in hit.tolist():
        for pid, e in p["players"].items():
            if e["until"] >= today and pt.has(int(pid)):
                out[i][R[i] == pt.row(int(pid))] += e["bonus"]
        if p.get("youth") and p["youth"]["until"] >= today:
            out[i] += young[i] * p["youth"]["bonus"]
        if p.get("formation") and p["formation"]["until"] >= today:
            taste[i, int(p["formation"]["f"])] += 0.05
    return out


def weekly(w: World) -> None:
    """The coach reviews what he agreed to: a stubborn coach drops advice early, and it lapses on its own."""
    c = D.career(w)
    if c is None or "coach_pref" not in c:
        return
    p, today = c["coach_pref"], w.calendar.today
    rows = staff.holders(w).get((D.user_club_id(w), STAFF_MANAGER), [])
    if not rows:
        p["players"], p["formation"], p["youth"] = {}, None, None                # a new coach starts afresh
        return
    s = staff.row_of(w, int(w.tables["persons"].id[rows[0]]))
    stubborn = float(w.tables["staff"].cols["principle"][s]) / 20.0
    rng = w.rng.get("coach")
    p["players"] = {k: e for k, e in p["players"].items() if e["until"] >= today and rng.random() > 0.08 * stubborn}
    for k in ("formation", "youth"):
        if p.get(k) and (p[k]["until"] < today or rng.random() < 0.08 * stubborn):
            p[k] = None


def advise(w: World, kind: str, pid: int) -> dict:
    """The director recommends; the coach decides. If he agrees, the advice tilts his selection for eight weeks (a nudge, not an order);
    he may drop it earlier, and a clearly better player still plays."""
    if kind not in ADVICE:
        raise D.DirectorError(f"advice can be: {', '.join(ADVICE)}")
    cid = D.user_club_id(w)
    pt, st = w.tables["persons"], w.tables["staff"]
    rows = staff.holders(w).get((cid, STAFF_MANAGER), [])
    if not rows:
        raise D.DirectorError("you have no head coach to advise")
    r = rows[0]
    s = staff.row_of(w, int(pt.id[r]))
    c = D.career(w)
    key = pid if kind in ("sign", "play", "rest") else -1
    if any(a["player"] == key and a["kind"] == kind and w.calendar.today - a["day"] < 30 for a in c.get("advice", [])):
        raise D.DirectorError("you have just told him this")
    trust = float(st.cols["m_director"][s]) / 100.0
    stubborn = float(st.cols["principle"][s]) / 20.0
    squad = D.squad_rows(w, cid)
    squad = squad[pt.cols["loan_from"][squad] == 0]
    rng = w.rng.get("coach")
    name, effect = "", ""
    if kind in ("sign", "play", "rest"):
        if not pt.has(pid):
            raise D.DirectorError("no such player")
        p = pt.row(pid)
        name = pt.str_cols["name"][p]
        ca = float(pt.cols["ability"][p])
        mine = int(pt.cols["club_id"][p]) == cid
        if kind != "sign" and not mine:
            raise D.DirectorError("choose one of your own players")
        median = float(np.median(pt.cols["ability"][squad])) if len(squad) else 0.0
        fits = ca > median
        if kind == "sign":
            u = (1.0 if fits else -1.0) + trust - 1.2 * stubborn * (0.0 if fits else 1.0) + rng.normal(0, 0.4)
        else:
            u = trust - 1.1 * stubborn + rng.normal(0, 0.5)
    elif kind == "formation":
        forms = staff._forms()
        if not 0 <= pid < len(forms):
            raise D.DirectorError("unknown formation")
        name = forms[pid]
        u = trust - 1.3 * stubborn + (0.6 if int(st.cols["formation"][s]) == pid else 0.0) + rng.normal(0, 0.5)
    else:
        name = "more games for the young"
        u = trust - 0.9 * stubborn + (float(st.cols["youth_pref"][s]) - 10.0) / 12.0 + rng.normal(0, 0.5)
    ok = u > 0
    pref, until = prefs(w), w.calendar.today + PREF_DAYS
    if ok:
        if kind == "play":
            pref["players"][str(pid)] = {"bonus": 6.0, "until": until}; effect = "He will pick him more often for the next eight weeks."
        elif kind == "rest":
            pref["players"][str(pid)] = {"bonus": -8.0, "until": until}; effect = "He will rest him for a while."
        elif kind == "formation":
            pref["formation"] = {"f": pid, "until": until}; effect = "He will try the shape."
        elif kind == "youth":
            pref["youth"] = {"bonus": 4.0, "until": until}; effect = "He will give the young more minutes."
        else:
            D.career(w)["planned"].setdefault(str(pid), "wished by the coach")
            effect = "He has put the player on his wish list."
    mood = {"sign": ("He is the type of player I want. Go ahead.", "I do not see him playing for us."),
            "play": ("Fair point, I will give him a chance.", "I pick the team. I will decide who plays."),
            "rest": ("Agreed, he needs a rest.", "I pick the team. I will decide who plays."),
            "formation": ("I like it. We will try it.", "I have my own shape and I trust it."),
            "youth": ("Yes, the young deserve a run.", "Experience wins matches. I will not rush them.")}[kind]
    reply = mood[0] if ok else mood[1]
    staff.remember(w, s, "m_director", 3 if ok else -2 if stubborn > 0.5 else 0)
    c.setdefault("advice", []).append({"kind": kind, "player": key, "name": name, "day": w.calendar.today, "date": format_day(w.calendar.today),
                                       "accepted": bool(ok), "reply": reply, "effect": effect})
    c["advice"] = c["advice"][-40:]
    return {"accepted": bool(ok), "message": f"{pt.str_cols['name'][r]}: \"{reply}\" {effect}".strip()}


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


def openings(w: World, q: str = "", limit: int = 60) -> list:
    """Clubs that could take a director now: the post is vacant, or the owner is looking for a change."""
    ct, at, comps = w.tables["clubs"], w.tables["assocs"], w.tables["comps"]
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
        comp = int(ct.cols["comp_id"][r])
        out.append({"club_id": cid, "club": name, "reputation": int(ct.cols["reputation"][r]), "tier": int(tier[r]),
                    "nation": str(at.str_cols["name"][at.row(int(ct.cols["assoc_id"][r]))]),
                    "competition": str(comps.str_cols["name"][comps.row(comp)]) if comp and comps.has(comp) else "",
                    "chance": "good" if margin > 6 else "possible" if margin > -4 else "unlikely", "applied": any(a["club_id"] == cid and a["state"] == "pending" for a in c.get("apps", [])), "why": "vacant" if not hold.get((cid, STAFF_DIRECTOR)) else "the owner would consider a change",
                    "_m": margin})
    out.sort(key=lambda x: (-x["_m"] if x["_m"] < 0 else 0, -x["reputation"]) if False else (-min(x["_m"], 8.0), -x["reputation"]))
    for o in out:
        o.pop("_m")
    return out[:limit] if limit else out


OFFER_DAYS = 30


def apply(w: World, club_id: int) -> dict:
    c = D.career(w)
    ct = w.tables["clubs"]
    if not ct.has(club_id):
        raise D.DirectorError("no such club")
    if any(o["club_id"] == club_id for o in c.get("offers", [])):
        raise D.DirectorError("this club has already made you an offer")
    if not any(o["club_id"] == club_id for o in openings(w, limit=0)):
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
    for o in c.get("offers", []):
        D.resolve(w, "job_offer", "club", o["club_id"])
    D.take_post(w, club_id)
    c["offers"] = []
    c["apps"] = []
    return {"message": f"You are the new sporting director of {ct.str_cols['name'][ct.row(club_id)]}."}


def decline_offer(w: World, club_id: int) -> dict:
    c = D.career(w)
    c["offers"] = [o for o in c.get("offers", []) if o["club_id"] != club_id]
    D.resolve(w, "job_offer", "club", club_id)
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
            c.setdefault("offers", []).append({"club_id": a["club_id"], "until": today + OFFER_DAYS, "date": format_day(today)})
            D.post(w, "job_offer", f"{name} offer you the director's post", "Decide within a month.", {"type": "jobs"}, action=True,
                   key=f"offer{a['club_id']}{today}", ref={"club": a["club_id"]})
        else:
            D.post(w, "news", f"{name} have turned your application down", "", {"type": "jobs"}, action=False, key=f"rej{a['club_id']}{today}")
    for o in [o for o in c.get("offers", []) if o["until"] < today]:
        D.resolve(w, "job_offer", "club", o["club_id"])
        if ct.has(o["club_id"]):
            D.post(w, "news", f"The offer from {ct.str_cols['name'][ct.row(o['club_id'])]} has lapsed", "You did not answer in time.", {"type": "jobs"},
                   key=f"lapse{o['club_id']}{today}")
    c["offers"] = [o for o in c.get("offers", []) if o["until"] >= today]
    c["apps"] = [a for a in c.get("apps", []) if a["state"] == "pending" or today - a["due"] < 60]
    if today % 30 == 0 and (not c["club_id"] or float(c["reputation"]) > 55) and len(c.get("offers", [])) < 3:
        ops = [o for o in openings(w) if o["chance"] != "unlikely"]
        if ops and rng.random() < (0.9 if not c["club_id"] else 0.25):
            o = ops[int(rng.integers(0, min(len(ops), 12)))]
            if not any(x["club_id"] == o["club_id"] for x in c.get("offers", [])):
                c.setdefault("offers", []).append({"club_id": o["club_id"], "until": today + OFFER_DAYS, "date": format_day(today)})
                D.post(w, "job_offer", f"{o['club']} approach you about their director's post", "Decide within a month.", {"type": "jobs"}, action=True,
                       key=f"appr{o['club_id']}{today}", ref={"club": o["club_id"]})


def jobs_view(w: World, q: str = "") -> dict:
    c = D.career(w)
    ct = w.tables["clubs"]
    offers = [{**o, "until_date": format_day(o["until"]), "club": str(ct.str_cols["name"][ct.row(o["club_id"])]), "reputation": int(ct.cols["reputation"][ct.row(o["club_id"])])} for o in c.get("offers", []) if ct.has(o["club_id"])]
    apps = [{**a, "club": str(ct.str_cols["name"][ct.row(a["club_id"])]), "date": format_day(a["day"])} for a in c.get("apps", [])[-15:][::-1] if ct.has(a["club_id"])]
    hist = []
    for h in c["history"][::-1]:
        hist.append({"club": str(ct.str_cols["name"][ct.row(h["club_id"])]) if ct.has(h["club_id"]) else "", "from": format_day(h["from"]), "to": format_day(h["to"]) if h["to"] else "now", "reason": h["reason"]})
    return {"employed": bool(c["club_id"]), "reputation": D.reputation_label(float(c["reputation"])), "offers": offers, "applications": apps, "openings": openings(w, q), "history": hist}


# ------------------------------------------------------------------------------------------------------------------ the director's own contract
def _my_contract(w: World) -> int:
    pt = w.tables["persons"]
    r = pt.row(D.user_person_id(w))
    return int(pt.cols["contract"][r]) - 1


def contract_view(w: World) -> dict:
    c = D.career(w)
    co = w.tables["contracts"]
    k = _my_contract(w) if c["club_id"] else -1
    if k < 0:
        return {"has": False, "note": "You have no contract: you are between jobs."}
    wage, end = int(co.cols["wage"][k]), int(co.cols["end"][k])
    left = max(end - w.calendar.today, 0)
    return {"has": True, "wage": wage, "ends": format_day(end), "months_left": int(left / 30.4),
            "compensation_if_dismissed": int(wage * min(left / 365.25, 1.0)),
            "rules": "If the owner dismisses you, you are paid the rest of the contract up to one year. If you resign, nothing is paid. "
                     "When the contract ends the owner either extends it by a year or lets you go.",
            "log": c.get("contract_log", [])[-8:][::-1]}


def renew_contract(w: World, years: int, wage: int) -> dict:
    """Ask the owner for a new contract. He answers from his trust in you, results and the club's money; he may counter on the wage."""
    c = D.career(w)
    k = _my_contract(w)
    if k < 0:
        raise D.DirectorError("you have no contract")
    years, wage = int(np.clip(int(years), 1, 5)), int(wage)
    co, ct, st = w.tables["contracts"], w.tables["clubs"], w.tables["staff"]
    crow = _crow(w)
    cur = int(co.cols["wage"][k])
    if wage < 1000:
        raise D.DirectorError("name a wage")
    if w.calendar.today - int(c.get("contract_ask", -999)) < 45:
        raise D.DirectorError("you asked recently")
    c["contract_ask"] = w.calendar.today
    rows = np.array([crow])
    s = staff.row_of(w, D.user_person_id(w))
    trust = float(st.cols["m_owner"][s]) / 100.0
    gap = float(staff._expectation_gap(w, rows)[0])
    gen = float(owners.trait(w, "generosity", rows)[0])
    ceiling = cur * (1.0 + 0.15 + 0.2 * trust - 0.3 * gap + (gen - 10) / 60.0)
    cap = max(float(ct.cols["revenue"][crow]) * staff.SHARE[STAFF_DIRECTOR] * 2.5, cur)
    ceiling = min(ceiling, cap)
    if gap > 0.3 or trust < -0.3:
        text, ok = "The owner does not want to commit to you for longer.", False
    elif wage <= ceiling:
        ok, text = True, f"The owner agrees: {years} more year(s) at {wage:,} a year."
        co.cols["wage"][k], co.cols["end"][k] = wage, max(int(co.cols["end"][k]), w.calendar.today) + 365 * years
    else:
        ok, text = False, f"The owner will not pay {wage:,}. He could go to about {int(max(ceiling, cur)):,} a year."
    c.setdefault("contract_log", []).append({"date": format_day(w.calendar.today), "text": text})
    c["contract_log"] = c["contract_log"][-20:]
    staff.remember(w, s, "m_owner", 2 if ok else -1)
    w.version += 1
    return {"accepted": ok, "message": text}


def resign(w: World) -> dict:
    c = D.career(w)
    if not c["club_id"]:
        raise D.DirectorError("you have no club")
    D.leave(w, "resigned")
    D.post(w, "news", "You have resigned", "Your career goes on: look for a new post in the job market.", {"type": "jobs"}, key=f"res{w.calendar.today}")
    return {"message": "You have left the club. No compensation is paid."}


def contract_daily(w: World) -> None:
    c = D.career(w)
    if c is None or not c["club_id"]:
        return
    k = _my_contract(w)
    if k < 0:
        return
    co = w.tables["contracts"]
    end, today = int(co.cols["end"][k]), w.calendar.today
    left = end - today
    if 0 < left <= 120 and today % 30 == 0:
        D.post(w, "owner", f"Your contract ends in {max(left // 30, 1)} months", "Talk to the owner about a new contract.", {"type": "director"}, key=f"ctr{end}{left // 30}")
    if left <= 1:
        st = w.tables["staff"]
        s = staff.row_of(w, D.user_person_id(w))
        rows = np.array([_crow(w)])
        gap = float(staff._expectation_gap(w, rows)[0])
        if float(st.cols["m_owner"][s]) > 0 and gap < 0.25:
            co.cols["end"][k] = end + 365
            D.post(w, "owner", "The owner extends your contract by a year", "Same terms.", {"type": "director"}, action=False, key=f"ext{end}")
        else:
            club = str(w.tables["clubs"].str_cols["name"][_crow(w)])
            D.leave(w, "contract ended")
            D.post(w, "dismissed", f"Your contract at {club} has ended and was not renewed", "Your career goes on: look for a new post.", {"type": "jobs"}, key=f"ended{end}")
