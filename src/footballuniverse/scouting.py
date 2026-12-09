"""Scouting and uncertainty: what the director's club knows about players it has not signed.

The true level (CA) and potential (PA) of a player are never shown. A scout's report is an ESTIMATE: truth + a bias that belongs to
this scout-and-player pair (it never goes away, and another scout has another one) + noise that shrinks with every observation.
The reported range is centred on that estimate, so a report can be wrong, reports of different scouts can disagree, and no number of
reports from one scout reveals the truth. Quality depends on the scout's skill, how well he knows the region, how many times he has
seen the player, the player's age (young players are harder), the level of the competition and the time spent.

State (``w.meta["career"]``): ``assign`` (assignments), ``know`` (per player: views, last day, reports by scout). All compact.
"""
from __future__ import annotations

import numpy as np

from . import director as D, dna, staff
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, STAFF_SCOUT, World

MAX_KNOW = 4000
KINDS = ("player", "region", "competition", "profile")
WEEKLY_VIEWS = {"player": 1, "region": 6, "competition": 6, "profile": 4}
SKILL_BANDS = ((8, "poor"), (12, "fair"), (16, "good"), (21, "excellent"))


def band(skill: int) -> str:
    return next(label for hi, label in SKILL_BANDS if skill < hi)


# ------------------------------------------------------------------------------------------------------------------ estimates
def _normal_for(w: World, pid: int, salt: int) -> float:
    """A deterministic N(0,1) for (player, salt): the same scout always makes the same 'mistake' about the same player."""
    u = dna._uniform(w.seed ^ 0x5C007 ^ (salt & 0xFFFFFF), np.array([pid], dtype=np.int64), 2)
    return float(dna._normal(u[:, 0], u[:, 1])[0])


def _observer(w: World, scout_pid: int) -> tuple:
    """(skill 1-20, home association id, name) of a scout, or of the director himself."""
    pt, st = w.tables["persons"], w.tables["staff"]
    r = pt.row(scout_pid)
    s = staff.row_of(w, scout_pid)
    if s < 0:
        return 8, int(pt.cols["nation_assoc"][r]), pt.str_cols["name"][r]
    skill = int(st.cols["scout"][s]) if int(pt.cols["staff_role"][r]) == STAFF_SCOUT else int(st.cols["judge"][s])
    return max(1, skill), int(pt.cols["nation_assoc"][r]), pt.str_cols["name"][r]


def _familiarity(w: World, home: int, p: int) -> float:
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    club = int(pt.cols["club_id"][p])
    assoc = int(ct.cols["assoc_id"][ct.row(club)]) if club and ct.has(club) else int(pt.cols["nation_assoc"][p])
    if assoc == home:
        return 0.8
    if at.has(assoc) and at.has(home) and at.cols["confed_id"][at.row(assoc)] == at.cols["confed_id"][at.row(home)]:
        return 1.0
    return 1.3


def _level_factor(w: World, p: int) -> float:
    """Lower divisions are watched less and recorded worse."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["comps"]
    club = int(pt.cols["club_id"][p])
    if not club or not ct.has(club):
        return 1.25                                               # a free agent has no recent games to watch
    comp = int(ct.cols["comp_id"][ct.row(club)])
    tier = int(co.cols["tier"][co.row(comp)]) if comp and co.has(comp) else 5
    return 0.95 if tier <= 1 else 1.0 if tier == 2 else 1.15 if tier == 3 else 1.3


def sd_of(w: World, scout_pid: int, p: int, views: int) -> tuple:
    """(bias sd, noise sd) in CA points for this scout, this player, this many views."""
    pt = w.tables["persons"]
    skill, home, _ = _observer(w, scout_pid)
    age = (w.calendar.today - int(pt.cols["birth_day"][p])) / 365.25
    agef = 1.3 if age < 19 else 1.1 if age < 23 else 1.0 if age < 28 else 0.9
    bias = (14.0 - 0.4 * skill) * _familiarity(w, home, p) * agef * _level_factor(w, p)
    noise = 18.0 * agef / np.sqrt(max(views, 1))
    return float(bias), float(noise)


def estimate(w: World, scout_pid: int, pid: int, views: int, k: int = 0) -> dict:
    """One scout's view of a player after ``views`` observations. ``k`` seeds the observation noise (a new look gives a new reading)."""
    pt = w.tables["persons"]
    p = pt.row(pid)
    bias_sd, noise_sd = sd_of(w, scout_pid, p, views)
    ca = float(pt.cols["ability"][p])
    pa = float(pt.cols["potential"][p])
    age = (w.calendar.today - int(pt.cols["birth_day"][p])) / 365.25
    e_bias = _normal_for(w, pid, scout_pid) * bias_sd
    e_noise = _normal_for(w, pid, scout_pid * 131 + 7 + k) * noise_sd
    est = ca + e_bias + e_noise
    sd = float(np.hypot(bias_sd, noise_sd))
    half = 1.28 * sd
    young = float(np.clip((26.0 - age) / 8.0, 0.0, 1.0))                  # potential is only uncertain while a player can still grow
    pot_sd = sd * (0.6 + 1.2 * young)
    pot_est = max(est, pa + _normal_for(w, pid, scout_pid + 99991) * pot_sd + 0.0 * e_noise) if young > 0 else est
    conf = "high" if sd < 7.5 else "medium" if sd < 11.5 else "low"
    f = lambda x: float(np.clip(x / 10.0, 1.0, 20.0))                       # noqa: E731
    return {"lo": round(f(est - half), 1), "hi": round(f(est + half), 1), "mid": round(f(est), 1),
            "plo": round(f(pot_est - 1.28 * pot_sd), 1), "phi": round(f(pot_est + 1.28 * pot_sd), 1), "confidence": conf, "sd": round(sd, 1)}


# ------------------------------------------------------------------------------------------------------------------ knowledge
def _know(w: World) -> dict:
    return D.career(w).setdefault("know", {})


def _assign(w: World) -> list:
    return D.career(w).setdefault("assign", [])


def own_squad_known(w: World) -> None:
    """The club's own players are known well from training and matches: 12 'views' by the club's best judge, kept fresh monthly."""


def view(w: World, pid: int) -> dict | None:
    """What the club knows about this player (None = nothing beyond public information)."""
    c = D.career(w)
    if c is None:
        return None
    k = c.get("know", {}).get(str(pid))
    if not k or not k["reports"]:
        return None
    reports = []
    for scout, rep in k["reports"].items():
        reports.append({"scout": rep["scout"], "scout_id": int(scout), "date": format_day(rep["day"]), "views": rep["views"], **{x: rep[x] for x in ("lo", "hi", "plo", "phi", "confidence")}})
    reports.sort(key=lambda r: r["date"], reverse=True)
    lo = float(np.mean([r["lo"] for r in reports]))
    hi = float(np.mean([r["hi"] for r in reports]))
    best = min(reports, key=lambda r: (r["hi"] - r["lo"]))
    return {"views": int(k["n"]), "last": format_day(int(k["last"])), "reports": reports, "range": [round(lo, 1), round(hi, 1)],
            "potential": [round(float(np.mean([r["plo"] for r in reports])), 1), round(float(np.mean([r["phi"] for r in reports])), 1)],
            "confidence": best["confidence"], "agree": bool(max(r["lo"] for r in reports) <= min(r["hi"] for r in reports))}


def observe(w: World, scout_pid: int, pid: int) -> dict:
    """The scout watches the player once more: knowledge grows, his report is refreshed."""
    c = D.career(w)
    know = _know(w)
    k = know.setdefault(str(pid), {"n": 0, "last": 0, "reports": {}})
    rep = k["reports"].get(str(scout_pid))
    views = (rep["views"] if rep else 0) + 1
    est = estimate(w, scout_pid, pid, views, k=views)
    k["n"] = int(k["n"]) + 1
    k["last"] = w.calendar.today
    k["reports"][str(scout_pid)] = {"scout": _observer(w, scout_pid)[2], "day": w.calendar.today, "views": views, **est}
    if len(know) > MAX_KNOW:
        for old in sorted(know, key=lambda x: know[x]["last"])[: MAX_KNOW // 10]:
            if int(old) not in c.get("watch", []) and old not in c.get("planned", {}):
                del know[old]
    return est


def recommend(w: World, pid: int, est: dict) -> str:
    """A scout's advice from his own estimate against the level of the club (not from the truth)."""
    ct = w.tables["clubs"]
    crow = D.user_club_row(w)
    level = float(ct.cols["level_anchor"][crow]) / 10.0
    if est["hi"] < level - 1.5:
        return "not good enough for us"
    if est["lo"] > level + 0.5:
        return "would improve the first team: recommend a bid"
    if est["phi"] > est["hi"] + 1.5 and est["plo"] > level:
        return "a prospect worth following"
    return "useful depth; keep watching"


# ------------------------------------------------------------------------------------------------------------------ assignments
def scouts(w: World) -> list:
    cid = D.user_club_id(w)
    out = []
    pt = w.tables["persons"]
    mine = D.user_person_id(w)
    for r in staff.holders(w).get((cid, STAFF_SCOUT), []):
        pid = int(pt.id[r])
        skill, home, name = _observer(w, pid)
        out.append({"id": pid, "name": name, "skill": band(skill), "region": _assoc_name(w, home), "busy": sum(1 for a in _assign(w) if a["scout"] == pid and not a["done"])})
    skill, home, name = _observer(w, mine)
    out.append({"id": mine, "name": f"{name} (you)", "skill": band(skill), "region": _assoc_name(w, home), "busy": sum(1 for a in _assign(w) if a["scout"] == mine and not a["done"])})
    return out


def _assoc_name(w: World, aid: int) -> str:
    at = w.tables["assocs"]
    return str(at.str_cols["name"][at.row(aid)]) if at.has(aid) else ""


def assign(w: World, kind: str, scout: int, target: int = 0, pos: str = "", age_max: int = 0, rating_min: int = 0, weeks: int = 6) -> dict:
    if kind not in KINDS:
        raise D.DirectorError(f"kind must be one of {KINDS}")
    if scout not in [s["id"] for s in scouts(w)]:
        raise D.DirectorError("he is not one of your scouts")
    pt, at, ct = w.tables["persons"], w.tables["assocs"], w.tables["comps"]
    busy = [a for a in _assign(w) if a["scout"] == scout and not a["done"]]
    limit = 6 if kind == "player" else 1
    if kind == "player":
        if not pt.has(target) or pt.cols["role"][pt.row(target)] != ROLE_PLAYER:
            raise D.DirectorError("no such player")
        if any(a["kind"] == "player" and a["target"] == target for a in busy):
            raise D.DirectorError("he is already following this player")
        if len([a for a in busy if a["kind"] == "player"]) >= limit or any(a["kind"] != "player" for a in busy):
            raise D.DirectorError("this scout is busy: give him fewer tasks or end one")
    else:
        if busy:
            raise D.DirectorError("this scout is busy: end his current task first")
        if kind == "region" and not at.has(target):
            raise D.DirectorError("choose a country")
        if kind == "competition" and not ct.has(target):
            raise D.DirectorError("choose a competition")
    c = D.career(w)
    c["aseq"] = int(c.get("aseq", 0)) + 1
    a = {"id": c["aseq"], "kind": kind, "scout": int(scout), "target": int(target), "pos": pos, "age_max": int(age_max), "rating_min": int(rating_min),
         "start": w.calendar.today, "weeks": int(np.clip(weeks, 2, 26)) if kind != "player" else 0, "week": 0, "found": [], "done": False}
    _assign(w).append(a)
    return {"id": a["id"], "message": "Assignment given. Reports arrive in the inbox."}


def cancel(w: World, aid: int) -> dict:
    for a in _assign(w):
        if a["id"] == aid and not a["done"]:
            a["done"] = True
            return {"message": "Assignment ended."}
    raise D.DirectorError("no such assignment")


def _pool(w: World, a: dict) -> np.ndarray:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cid = D.user_club_id(w)
    m = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid)
    if a["kind"] == "region":
        club_assoc = np.zeros(pt.n, dtype=np.int64)
        has = pt.col("club_id") != 0
        club_assoc[has] = [int(ct.cols["assoc_id"][ct.row(int(x))]) for x in pt.col("club_id")[has]] if has.any() else []
        club_assoc[~has] = pt.col("nation_assoc")[~has]
        m &= club_assoc == a["target"]
    elif a["kind"] == "competition":
        keep = ct.ids()[ct.col("comp_id") == a["target"]]
        m &= np.isin(pt.col("club_id"), keep)
    if a["pos"] in ("GK", "DEF", "MID", "FWD"):
        m &= pt.col("position") == ("GK", "DEF", "MID", "FWD").index(a["pos"])
    if a["age_max"]:
        m &= (w.calendar.today - pt.col("birth_day")) / 365.25 <= a["age_max"]
    rows = np.nonzero(m)[0]
    if a["rating_min"] and len(rows):
        from .api import queries as Q
        rows = rows[Q.perceived_rating(pt.id[rows], pt.cols["ability"][rows]) >= a["rating_min"]]       # a scout starts from what is public
    return rows


def weekly(w: World) -> None:
    """Weekly: every active assignment looks at players; finished ones report."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return
    rng = w.rng.get("scouting")
    pt = w.tables["persons"]
    mine = [pid for pid in [s["id"] for s in scouts(w)]]
    for a in _assign(w):
        if a["done"]:
            continue
        if a["scout"] not in mine:
            a["done"] = True                                           # the scout left the club: the task ends
            D.post(w, "scouting", "A scouting task ended: the scout has left", "", {"type": "scouting"}, key=f"sl{a['id']}")
            continue
        a["week"] += 1
        if a["kind"] == "player":
            if not pt.has(a["target"]):
                a["done"] = True
                continue
            est = observe(w, a["scout"], a["target"])
            if a["week"] in (3, 8):
                _report(w, a, a["target"], est)
            if a["week"] >= 8:
                a["done"] = True
            continue
        pool = _pool(w, a)
        if len(pool):
            pick = pool[rng.integers(0, len(pool), min(WEEKLY_VIEWS[a["kind"]], len(pool)))]
            for r in pick.tolist():
                est = observe(w, a["scout"], int(pt.id[r]))
                if recommend(w, int(pt.id[r]), est).startswith(("would", "a prospect")) and int(pt.id[r]) not in a["found"]:
                    a["found"].append(int(pt.id[r]))
        if a["week"] >= a["weeks"]:
            a["done"] = True
            _summary(w, a)


def _report(w: World, a: dict, pid: int, est: dict) -> None:
    pt = w.tables["persons"]
    name = pt.str_cols["name"][pt.row(pid)]
    _, _, scout = _observer(w, a["scout"])
    D.post(w, "scouting", f"{scout}: report on {name}",
           f"Rating {est['lo']}–{est['hi']}, potential {est['plo']}–{est['phi']} (confidence {est['confidence']}). {recommend(w, pid, est).capitalize()}.",
           {"type": "person", "id": pid}, key=f"rep{a['id']}{a['week']}")


def _summary(w: World, a: dict) -> None:
    pt = w.tables["persons"]
    _, _, scout = _observer(w, a["scout"])
    what = {"region": _assoc_name(w, a["target"]), "competition": (w.tables["comps"].str_cols["name"][w.tables["comps"].row(a["target"])]
                                                                      if w.tables["comps"].has(a["target"]) else "the competition"), "profile": "the world"}[a["kind"]]
    found = [pid for pid in a["found"][:6] if pt.has(pid)]
    names = ", ".join(pt.str_cols["name"][pt.row(p)] for p in found) or "nobody who would help"
    D.post(w, "scouting", f"{scout} has finished scouting {what}", f"Candidates: {names}.", {"type": "scouting"}, key=f"sum{a['id']}")
    for pid in found:
        if str(pid) not in D.career(w)["watch"]:
            D.career(w)["watch"].append(pid)                              # candidates go to the shortlist


def overview(w: World) -> dict:
    c = D.career(w)
    pt = w.tables["persons"]
    items = []
    for a in _assign(w)[-30:][::-1]:
        t = ""
        if a["kind"] == "player" and pt.has(a["target"]):
            t = pt.str_cols["name"][pt.row(a["target"])]
        elif a["kind"] == "region":
            t = _assoc_name(w, a["target"])
        elif a["kind"] == "competition":
            ct = w.tables["comps"]
            t = str(ct.str_cols["name"][ct.row(a["target"])]) if ct.has(a["target"]) else ""
        items.append({"id": a["id"], "kind": a["kind"], "scout": _observer(w, a["scout"])[2], "target": t, "player_id": a["target"] if a["kind"] == "player" else None,
                      "pos": a["pos"], "age_max": a["age_max"], "week": a["week"], "weeks": a["weeks"], "done": a["done"], "found": len(a["found"])})
    know = c.get("know", {})
    recent = sorted(know.items(), key=lambda kv: -kv[1]["last"])[:25]
    studied = []
    for pid, k in recent:
        if not pt.has(int(pid)):
            continue
        v = view(w, int(pid))
        r = pt.row(int(pid))
        club = int(pt.cols["club_id"][r])
        studied.append({"id": int(pid), "name": pt.str_cols["name"][r], "age": int((w.calendar.today - pt.cols["birth_day"][r]) / 365.25),
                        "position": ("GK", "DEF", "MID", "FWD")[int(pt.cols["position"][r])], "club": w.tables["clubs"].str_cols["name"][w.tables["clubs"].row(club)] if club else None,
                        "range": v["range"], "potential": v["potential"], "confidence": v["confidence"], "views": v["views"], "last": v["last"]})
    return {"scouts": scouts(w), "assignments": items, "studied": studied}
