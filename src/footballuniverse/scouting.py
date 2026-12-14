"""The director's scouting department: scouts, assignments, observations and reports.

Knowledge itself lives in ``knowledge.py`` and follows the same rules for every club. This module decides whom the director's
scouts watch and turns what they saw into reports. True ability and potential never leave the model: a report is an estimate
with a range, built from public information and the club's own observations.

State in ``w.meta["career"]``: ``assign`` (assignments), ``scout_auto`` (the department may give itself tasks).
"""
from __future__ import annotations

import numpy as np

from . import affordability as A, director as D, dna, knowledge as K, staff
from .calendar import format_day
from .state import ACTIVE, ROLE_PLAYER, STAFF_SCOUT, World

KINDS = ("player", "region", "competition", "profile", "club", "free", "expiring", "replacement")
POSITIONS = ("GK", "DEF", "MID", "FWD")
SKILL_BANDS = ((8, "poor"), (12, "fair"), (16, "good"), (21, "excellent"))
MAX_FOLLOWED = 6                                     # players one scout can follow at once
WEEK_COST = 0.00002                                  # travel per scout on a search, share of yearly revenue
FILTERS = ("pos", "role", "age_min", "age_max", "rating_min", "rating_max", "potential_min", "value_max", "wage_max", "budget")
# how a search treats money: look mostly at players the club can get (default), only at them, or at everybody
BUDGET_MODES = ("prefer", "only", "any")
FUTURE_SHARE = 4                                     # in "prefer", one new name in four may be beyond the club for now
STALE_DAYS = 365


def band(skill: int) -> str:
    return next(label for hi, label in SKILL_BANDS if skill < hi)


# ------------------------------------------------------------------------------------------------------------------- scouts
def _observer(w: World, scout_pid: int) -> tuple:
    """(skill 1-20, home association id, name) of a scout, or of the director himself."""
    pt, st = w.tables["persons"], w.tables["staff"]
    r = pt.row(scout_pid)
    s = staff.row_of(w, scout_pid)
    if s < 0:
        return 8, int(pt.cols["nation_assoc"][r]), pt.str_cols["name"][r]
    skill = int(st.cols["scout"][s]) if int(pt.cols["staff_role"][r]) == STAFF_SCOUT else int(st.cols["judge"][s])
    return max(1, skill), int(pt.cols["nation_assoc"][r]), pt.str_cols["name"][r]


def speciality(w: World, scout_pid: int) -> dict:
    """What a scout is especially good at (a stable trait of the person): a position, an age group and judging potential."""
    u = dna._uniform(w.seed ^ 0x5BEC, np.array([scout_pid], dtype=np.int64), 3)[0]
    st, s = w.tables["staff"], staff.row_of(w, scout_pid)
    youth = int(st.cols["youthc"][s]) if s >= 0 else 8
    return {"pos": int(u[0] * 6) if u[0] * 6 < 4 else -1, "age": ("young", "prime", "")[int(u[1] * 3)],
            "potential": int(np.clip(round(0.6 * youth + 8 * u[2]), 1, 20))}


def countries(w: World, scout_pid: int) -> set:
    """Countries whose football the scout knows personally: his own and those where he has worked."""
    pt, ct, jobs = w.tables["persons"], w.tables["clubs"], w.tables["staff_jobs"]
    out = {int(pt.cols["nation_assoc"][pt.row(scout_pid)])}
    if jobs.n:
        for c in jobs.col("club_id")[jobs.col("person_id") == scout_pid].tolist():
            if c and ct.has(c):
                out.add(int(ct.cols["assoc_id"][ct.row(c)]))
    return out


def bias_of(w: World, scout_pid: int, rows: np.ndarray, club_id: int) -> np.ndarray:
    """Systematic error of this scout for each of these players."""
    pt = w.tables["persons"]
    skill = _observer(w, scout_pid)[0]
    spec, age = speciality(w, scout_pid), K.ages(w, rows)
    sd = K.bias_sd(skill, K.familiarity(w, club_id, rows, countries(w, scout_pid)), age)
    sd = sd * np.where(pt.cols["position"][rows] == spec["pos"], 0.8, 1.0)
    if spec["age"]:
        sd = sd * np.where((age < 22) == (spec["age"] == "young"), 0.85, 1.05)
    return sd


def capacity(w: World, scout_pid: int) -> int:
    """Players a scout on a search can look at in a week."""
    return 3 + _observer(w, scout_pid)[0] // 3


def scouts(w: World) -> list:
    cid = D.user_club_id(w)
    pt = w.tables["persons"]
    mine = D.user_person_id(w)
    ids = [int(pt.id[r]) for r in staff.holders(w).get((cid, STAFF_SCOUT), [])] + [mine]
    out = []
    for pid in ids:
        skill, home, name = _observer(w, pid)
        spec = speciality(w, pid)
        busy = [a for a in _assign(w) if a["scout"] == pid and not a["done"]]
        out.append({"id": pid, "name": f"{name} (you)" if pid == mine else name, "skill": band(skill), "region": _assoc_name(w, home),
                    "countries": sorted(x for x in (_assoc_name(w, a) for a in countries(w, pid)) if x),
                    "position": POSITIONS[spec["pos"]] if spec["pos"] >= 0 else None, "ages": spec["age"] or None,
                    "potential_skill": band(spec["potential"]), "capacity": capacity(w, pid), "busy": len(busy)})
    return out


def _assoc_name(w: World, aid: int) -> str:
    at = w.tables["assocs"]
    return str(at.str_cols["name"][at.row(aid)]) if at.has(aid) else ""


def _assign(w: World) -> list:
    return D.career(w).setdefault("assign", [])


# ------------------------------------------------------------------------------------------------------------- observations
def _match_quality(w: World, rows: np.ndarray) -> np.ndarray:
    """How much there is to see this week: a match played in full is 1, training and reputation only 0.25."""
    pt, mp = w.tables["persons"], w.tables["mplayers"]
    ids = pt.id[rows]
    minutes = np.zeros(len(rows))
    if mp.n:
        recent = mp.col("day") >= w.calendar.today - 7
        who, mins = mp.col("person_id")[recent], mp.col("minutes")[recent].astype(np.float64)
        if len(who):
            u, inv = np.unique(who, return_inverse=True)
            total = np.bincount(inv, mins)
            at = np.minimum(np.searchsorted(u, ids), len(u) - 1)
            minutes = np.where(u[at] == ids, total[at], 0.0)
    return np.clip(0.25 + 0.75 * minutes / 90.0, 0.25, 1.0)


def watch(w: World, scout_pid: int, rows: np.ndarray) -> None:
    """One week of watching these players."""
    if not len(rows):
        return
    club = D.user_club_id(w)
    K.observe(w, np.full(len(rows), club), np.full(len(rows), scout_pid), rows, bias_of(w, scout_pid, rows, club),
              _match_quality(w, rows))


def observe(w: World, scout_pid: int, pid: int) -> dict:
    """The scout watches one player once more; returns the club's view of him afterwards."""
    watch(w, scout_pid, np.array([w.tables["persons"].row(pid)]))
    return view(w, pid)


def _scale(x) -> float:
    return round(float(np.clip(x / 10.0, 1.0, 20.0)), 1)


def _confidence(sd: float) -> str:
    return "high" if sd < 8.5 else "medium" if sd < 11.5 else "low"


def _range(mu: float, sd: float) -> tuple:
    return _scale(mu - 1.28 * sd), _scale(mu + 1.28 * sd)


def estimate(w: World, scout_pid: int, pid: int, views: int, k: int = 0) -> dict:
    """What a report by this scout after ``views`` full observations would look like (nothing is stored; used for analysis
    and tests). Deterministic for the same arguments."""
    pt = w.tables["persons"]
    rows = np.array([pt.row(pid)])
    age = float(K.ages(w, rows)[0])
    sb = float(bias_of(w, scout_pid, rows, D.user_club_id(w))[0])
    key = np.array([((int(scout_pid) * 1_000_003) ^ int(pid)) & 0xFFFFFFFFFFFF])
    pair = float(K._z(w.seed ^ K._SEED_PAIR, key)[0])
    noise = float(K._z(w.seed ^ 0x40153, key * 131 + int(k))[0]) * K.NOISE_SD * (1.3 if age < 19 else 1.0) / np.sqrt(max(views, 1))
    common = K.COMMON_SD * float(K._z(w.seed ^ K._SEED_COMMON, np.array([pid]))[0])
    var = sb ** 2 + K.NOISE_SD ** 2 * (1.7 if age < 19 else 1.0) / max(views, 1)
    mu_pub, sd_pub = (float(x[0]) for x in K.public(w, rows))
    ca, pa = float(pt.cols["ability"][rows[0]]), float(pt.cols["potential"][rows[0]])
    precision = 1 / sd_pub ** 2 + 1 / var
    mu = (mu_pub / sd_pub ** 2 + (ca + common + sb * pair + noise) / var) / precision
    sd = float(np.sqrt(1 / precision))
    young = float(np.clip((24.0 - age) / 6.0, 0.0, 1.0))
    pot = max(mu, mu + young * (pa + common + 1.6 * sb * pair + noise - mu))
    lo, hi = _range(mu, sd)
    plo, phi = _range(pot, sd * (1.0 + young))
    return {"lo": lo, "hi": hi, "mid": _scale(mu), "plo": plo, "phi": phi, "confidence": _confidence(sd), "sd": round(sd, 1)}


def view(w: World, pid: int) -> dict | None:
    """What the club knows about this player from its own observations (None = only public information)."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return None
    club = int(c["club_id"])
    ev = K.studied(w, club).get(int(pid))
    pt, t = w.tables["persons"], w.tables["know"]
    if not ev or not pt.has(pid):
        return None
    rows = np.array([pt.row(pid)])
    age = K.ages(w, rows)
    reports = []
    for r in ev:
        observer = int(t.cols["observer"][r])
        var = float(K.evidence_var(w, np.array([r]), age)[0])
        sd = float(np.sqrt(var + K.COMMON_SD ** 2))
        lo, hi = _range(float(t.cols["level"][r]), sd)
        plo, phi = _range(max(float(t.cols["pot"][r]), float(t.cols["level"][r])), sd * 1.4)
        name = _observer(w, observer)[2] if pt.has(observer) else "Former scout"
        reports.append({"scout": name, "scout_id": observer, "date": format_day(int(t.cols["last_day"][r])),
                        "views": int(t.cols["looks"][r]), "lo": lo, "hi": hi, "plo": plo, "phi": phi,
                        "confidence": _confidence(sd)})
    reports.sort(key=lambda x: x["date"], reverse=True)
    est = K.estimate(w, club, rows)
    mu, sd, pot, pot_sd = (float(est[k][0]) for k in ("mu", "sd", "pot", "pot_sd"))
    last = max(int(t.cols["last_day"][r]) for r in ev)
    return {"views": int(sum(int(t.cols["looks"][r]) for r in ev)), "last": format_day(last), "reports": reports,
            "range": list(_range(mu, sd)), "potential": list(_range(pot, pot_sd)), "confidence": _confidence(sd),
            "agree": bool(max(r["lo"] for r in reports) <= min(r["hi"] for r in reports)),
            "stale_days": int(w.calendar.today - last)}


def club_level(w: World, club_id: int) -> float:
    """The level of the club's first team as the club itself judges it (ability points)."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = np.nonzero((pt.col("club_id") == club_id) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    if not len(rows):
        return float(ct.cols["level_anchor"][ct.row(club_id)])
    return float(np.sort(K.perceived(w, club_id, rows))[::-1][:11].mean())


def recommend(w: World, pid: int, est: dict) -> str:
    """A scout's advice from his own estimate against the level of the club (not from the truth)."""
    club = D.user_club_id(w)
    level = club_level(w, club) / 10.0
    pt = w.tables["persons"]
    dear = pt.has(pid) and int(pt.cols["club_id"][pt.row(pid)]) != club \
        and int(A.assess(w, club, np.array([pt.row(pid)]))["status"][0]) == A.TOO_DEAR
    lo, hi = est["range"] if "range" in est else (est["lo"], est["hi"])
    plo, phi = est["potential"] if "potential" in est else (est["plo"], est["phi"])
    if hi < level - 1.5:
        return "a prospect worth following" if phi > level + 0.5 else "not good enough for us"
    if lo > level - 0.5:
        return "would improve the first team, but he is beyond our means today" if dear else \
            "would improve the first team: recommend a bid"
    if phi > hi + 1.5 and plo > level - 1.0:
        return "a prospect worth following"
    return "useful depth; keep watching"


# ------------------------------------------------------------------------------------------------------------------ reports
def report(w: World, pid: int) -> dict | None:
    """The full scouting report on one player, or None while the club has not watched him. Every judgement is a code or a
    fixed phrase the interface translates."""
    v = view(w, pid)
    if v is None:
        return None
    from . import contracts, market
    pt, ct = w.tables["persons"], w.tables["clubs"]
    club = D.user_club_id(w)
    crow, r = ct.row(club), pt.row(pid)
    rows = np.array([r])
    est = K.estimate(w, club, rows)
    mu, sd, pot = float(est["mu"][0]), float(est["sd"][0]), float(est["pot"][0])
    age = float(K.ages(w, rows)[0])
    # attributes: the more was seen, the smaller the extra error
    views = float(est["views"][0])
    n = len(dna.VISIBLE)
    u = dna._uniform(w.seed ^ 0x5A77 ^ int(club), np.array([pid]), 2 * n)[0]
    extra = dna._normal(u[:n], u[n:]) * 3.0 / np.sqrt(1.0 + views)
    base = dna.public_profile(w, pid, mu / 10.0 - float(pt.cols["ability"][r]) / 10.0)
    attrs = {block: {a: int(np.clip(round(x + extra[dna.VISIBLE.index(a)]), 1, 20)) for a, x in values.items()}
             for block, values in base["attributes"].items()}
    flat = sorted(((x, a) for values in attrs.values() for a, x in values.items()), reverse=True)
    speed = {"physical": 0.6, "technical": 0.45, "goalkeeping": 0.45, "mental": 0.25}     # character shows slowest
    reliability = {block: _confidence(14.0 - min(views, 12.0) * speed[block]) for block in attrs}
    # place in the squad, money and risk, all from estimates
    squad = np.nonzero((pt.col("club_id") == club) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
                       & (pt.col("position") == pt.cols["position"][r]))[0]
    better = int((K.perceived(w, club, squad) > mu).sum()) if len(squad) else 0
    first = {0: 1, 1: 4, 2: 4, 3: 2}[int(pt.cols["position"][r])]
    status = "key player" if better == 0 else "first team" if better < first else "rotation" if better < first * 2 else "backup"
    wage = float(contracts.market_wage(w, np.array([mu]), np.array([crow]))[0])
    value = float(market.market_value(w, rows)[0])
    budget, wages = float(ct.cols["transfer_budget"][crow]), float(ct.cols["wage_budget"][crow])
    deal = A.assess(w, club, rows, registration=True)
    home = int(ct.cols["assoc_id"][crow])
    where = int(K.assoc_of(w, rows)[0])
    confeds = K.confederations(w)
    adaptation = "none needed" if where == home else "moderate" if confeds.get(where) == confeds.get(home) else "large"
    risks = []
    if value > max(budget, 1.0):
        risks.append("fee above the transfer budget")
    if wage > wages * 0.12:
        risks.append("wage is large for this club")
    if age >= 31:
        risks.append("decline expected with age")
    if int(pt.cols["inj_days"][r]) > 60:
        risks.append("a history of injuries")
    if int(pt.cols["exposure"][r]) < 25:
        risks.append("has played little lately")
    if sd >= 11.5:
        risks.append("too little is known")
    level = club_level(w, club)
    reasons = ["above the level of the first team" if mu > level else "below the level of the first team"]
    if pot > mu + 12:
        reasons.append("clear room to grow")
    if v["views"] < 4:
        reasons.append("more viewings are needed")
    from . import planning
    if label := planning.fit_label(float(planning.policy_fit(w, rows)[0])):
        reasons.append(label)
    return dict(v, attributes=attrs, reliability=reliability, role=base["role"], foot=base["foot"],
                strengths=[a for _x, a in flat[:3]], weaknesses=[a for _x, a in flat[-3:]], squad_status=status,
                expected_wage=int(wage), public_value=int(value), adaptation=adaptation, risks=risks,
                resale="good" if age < 24 and pot > mu + 8 else "limited" if age < 29 else "poor",
                recommendation=recommend(w, pid, v), reasons=reasons,
                affordability={"status": A.STATUS[int(deal["status"][0])], "fee": int(deal["fee"][0]),
                               "wage": int(deal["wage"][0]), "total": int(deal["total"][0]), "years": A.CONTRACT_YEARS})


# ------------------------------------------------------------------------------------------------------------------ assignments
def assign(w: World, kind: str, scout: int, target: int = 0, pos: str = "", age_max: int = 0, rating_min: int = 0, weeks: int = 6,
           **filters) -> dict:
    if kind not in KINDS:
        raise D.DirectorError(f"kind must be one of {KINDS}")
    if scout not in [s["id"] for s in scouts(w)]:
        raise D.DirectorError("he is not one of your scouts")
    unknown = set(filters) - set(FILTERS)
    if unknown:
        raise D.DirectorError(f"unknown filter: {', '.join(sorted(unknown))}")
    if filters.get("budget") and filters["budget"] not in BUDGET_MODES:
        raise D.DirectorError(f"budget must be one of {BUDGET_MODES}")
    pt, at, co, ct = (w.tables[k] for k in ("persons", "assocs", "comps", "clubs"))
    busy = [a for a in _assign(w) if a["scout"] == scout and not a["done"]]
    if kind in ("player", "replacement"):
        if not pt.has(target) or pt.cols["role"][pt.row(target)] != ROLE_PLAYER:
            raise D.DirectorError("no such player")
    if kind == "player":
        if any(a["kind"] == "player" and a["target"] == target for a in busy):
            raise D.DirectorError("he is already following this player")
        if len(busy) >= MAX_FOLLOWED or any(a["kind"] != "player" for a in busy):
            raise D.DirectorError("this scout is busy: give him fewer tasks or end one")
    else:
        if busy:
            raise D.DirectorError("this scout is busy: end his current task first")
        if kind == "region" and not at.has(target):
            raise D.DirectorError("choose a country")
        if kind == "competition" and not co.has(target):
            raise D.DirectorError("choose a competition")
        if kind == "club" and not ct.has(target):
            raise D.DirectorError("choose a club")
    c = D.career(w)
    c["aseq"] = int(c.get("aseq", 0)) + 1
    a = {"id": c["aseq"], "kind": kind, "scout": int(scout), "target": int(target), "pos": pos, "age_max": int(age_max),
         "rating_min": int(rating_min), "start": w.calendar.today, "weeks": int(np.clip(weeks, 2, 26)) if kind != "player" else 0,
         "week": 0, "found": [], "done": False, "filters": {k: v for k, v in filters.items() if v}}
    _assign(w).append(a)
    return {"id": a["id"], "message": "Assignment given. Reports arrive in the inbox."}


def cancel(w: World, aid: int) -> dict:
    for a in _assign(w):
        if a["id"] == aid and not a["done"]:
            a["done"] = True
            return {"message": "Assignment ended."}
    raise D.DirectorError("no such assignment")


def set_automation(w: World, on: bool) -> dict:
    """Let idle scouts look for cover in the positions the squad needs most. Nothing is bought or offered by itself."""
    D.career(w)["scout_auto"] = bool(on)
    return {"message": "Saved."}


def pool(w: World, a: dict) -> np.ndarray:
    """Everybody who matches the assignment, judged by public information only (potential: by the club's estimate)."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    cid = D.user_club_id(w)
    kind, f = a["kind"], a.get("filters", {})
    m = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid)
    if kind == "region":
        rows = np.nonzero(m)[0]
        m = np.zeros(pt.n, dtype=bool)
        m[rows[K.assoc_of(w, rows) == a["target"]]] = True
    elif kind == "competition":
        m &= np.isin(pt.col("club_id"), ct.ids()[ct.col("comp_id") == a["target"]])
    elif kind == "club":
        m &= pt.col("club_id") == a["target"]
    elif kind == "free":
        m &= pt.col("club_id") == 0
    elif kind == "expiring":
        c = pt.col("contract") - 1
        if not co.n:
            return np.zeros(0, dtype=np.int64)
        m &= (c >= 0) & (co.cols["end"][np.maximum(c, 0)] < w.calendar.today + 200)
    elif kind == "replacement":
        if not pt.has(a["target"]):
            return np.zeros(0, dtype=np.int64)
        m &= pt.col("position") == pt.cols["position"][pt.row(a["target"])]
    pos = f.get("pos") or a.get("pos")
    if pos in POSITIONS:
        m &= pt.col("position") == POSITIONS.index(pos)
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    if a.get("age_max") or f.get("age_max"):
        m &= age <= int(a.get("age_max") or f["age_max"])
    if f.get("age_min"):
        m &= age >= int(f["age_min"])
    rows = np.nonzero(m)[0]
    low = a.get("rating_min") or f.get("rating_min")
    if len(rows) and (low or f.get("rating_max")):
        rating = K.public_rating(w, rows)
        rows = rows[(rating >= int(low or 1)) & (rating <= int(f.get("rating_max") or 20))]
    if len(rows) and f.get("role") in dna.ROLES:
        rows = rows[dna.roles_of(w, rows) == dna.ROLES.index(f["role"])]
    if len(rows) and f.get("budget") == "only":
        rows = rows[A.within_reach(w, cid, rows)]
    if len(rows) and (f.get("value_max") or f.get("wage_max") or f.get("potential_min")):
        from . import contracts, market
        if f.get("value_max"):
            rows = rows[market.market_value(w, rows) <= float(f["value_max"])]
        if len(rows) and f.get("wage_max"):
            rows = rows[contracts.market_wage(w, K.public(w, rows)[0], np.full(len(rows), ct.row(cid))) <= float(f["wage_max"])]
        if len(rows) and f.get("potential_min"):
            rows = rows[K.estimate(w, cid, rows)["pot"] >= 10.0 * float(f["potential_min"])]
    return rows


def _choose(w: World, a: dict, rows: np.ndarray, n: int) -> np.ndarray:
    """Whom to watch this week: a second look at the best already seen (half), and new names, the most promising on public
    information with the scout's own hunches."""
    from . import planning
    pt = w.tables["persons"]
    club = D.user_club_id(w)
    mode = a.get("filters", {}).get("budget", "prefer")
    known = K.studied(w, club)
    seen = np.array([int(pt.id[r]) in known for r in rows.tolist()], dtype=bool)
    rng = w.rng.get("scouting")
    young = np.clip(23.0 - K.ages(w, rows), 0, 6) * 4.0
    out: list = []
    again = rows[seen]
    if len(again) and mode != "any":                           # a second look goes to players the club could get
        again = again[A.within_reach(w, club, again)]
    if len(again):
        est = K.estimate(w, club, again)
        order = np.argsort(-(est["mu"] + 0.5 * (est["pot"] - est["mu"])) + 3.0 * est["views"], kind="stable")
        out.extend(again[order][: n // 2].tolist())
    fresh = rows[~seen]
    if len(fresh):
        mu = K.public(w, fresh)[0] + young[~seen] + rng.normal(0.0, 12.0, len(fresh))
        if len(fresh) > 4 * n:                                   # the director's policy decides between near equals
            close = np.argsort(-mu, kind="stable")[: 8 * n]
            if mode != "any":
                reach = np.nonzero(A.within_reach(w, club, fresh))[0]
                close = np.union1d(close, reach[np.argsort(-mu[reach], kind="stable")][: 8 * n])
            fresh, mu = fresh[close], mu[close] + 15.0 * planning.policy_fit(w, fresh[close])
        ranked = fresh[np.argsort(-mu, kind="stable")]
        room = n - len(out)
        if mode == "any":
            out.extend(ranked[:room].tolist())
        else:
            # the money is checked before the watching: otherwise the department spends its weeks on players it can never sign
            every = ranked
            reach = A.within_reach(w, club, every)
            dear = max(1, room // FUTURE_SHARE) if mode == "prefer" else 0
            take = every[reach][: max(room - dear, 0)].tolist()
            take += every[~reach][: room - len(take)].tolist() if mode == "prefer" else []
            out.extend(take)
    return np.array(out[:n], dtype=np.int64)


def _auto(w: World) -> None:
    from . import market, planning
    c = D.career(w)
    if not c.get("scout_auto"):
        return
    pt = w.tables["persons"]
    club = D.user_club_id(w)
    rows = np.nonzero((pt.col("club_id") == club) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    needs = [p for _u, p, _l in market.squad_needs(w, D.user_club_row(w), rows)] or [2, 1, 3]
    idle = [s["id"] for s in scouts(w) if not s["busy"] and s["id"] != D.user_person_id(w)]
    for i, scout in enumerate(idle):
        assign(w, "profile", scout, pos=POSITIONS[needs[i % len(needs)]], age_max=planning.max_age(w), weeks=8)


def weekly(w: World) -> None:
    """Weekly: every active assignment looks at players; finished ones report."""
    c = D.career(w)
    if c is None or not c["club_id"]:
        return
    from . import finance
    pt, ct = w.tables["persons"], w.tables["clubs"]
    _auto(w)
    mine = [s["id"] for s in scouts(w)]
    travelling = 0
    for a in _assign(w):
        if a["done"]:
            continue
        if a["scout"] not in mine:
            a["done"] = True                                           # the scout left the club: the task ends
            D.post(w, "scouting", "A scouting task ended: the scout has left", "", {"type": "scouting"}, key=f"sl{a['id']}")
            continue
        a["week"] += 1
        if a["kind"] == "player":
            if not pt.has(a["target"]) or pt.cols["status"][pt.row(a["target"])] != ACTIVE:
                a["done"] = True
                continue
            est = observe(w, a["scout"], a["target"])
            if a["week"] in (3, 8):
                _report(w, a, a["target"], est)
            if a["week"] >= 8:
                a["done"] = True
            continue
        travelling += 1
        rows = pool(w, a)
        if len(rows):
            pick = _choose(w, a, rows, capacity(w, a["scout"]))
            watch(w, a["scout"], pick)
            for r in pick.tolist():
                pid = int(pt.id[r])
                if recommend(w, pid, view(w, pid)).startswith(("would", "a prospect")) and pid not in a["found"]:
                    a["found"].append(pid)
        if a["week"] >= a["weeks"]:
            a["done"] = True
            _summary(w, a)
    crow = D.user_club_row(w)
    cost = int(travelling * WEEK_COST * float(ct.cols["revenue"][crow]))
    if cost > 0:
        finance.post(w, np.array([crow]), "scouting", np.array([-cost]))


def _report(w: World, a: dict, pid: int, est: dict) -> None:
    pt = w.tables["persons"]
    name = pt.str_cols["name"][pt.row(pid)]
    scout = _observer(w, a["scout"])[2]
    (lo, hi), (plo, phi) = est["range"], est["potential"]
    D.post(w, "scouting", f"{scout}: report on {name}",
           f"Rating {lo}–{hi}, potential {plo}–{phi} (confidence {est['confidence']}). {recommend(w, pid, est).capitalize()}.",
           {"type": "person", "id": pid}, key=f"rep{a['id']}{a['week']}")


def _summary(w: World, a: dict) -> None:
    pt = w.tables["persons"]
    scout = _observer(w, a["scout"])[2]
    what = _target_name(w, a) or "the world"
    found = [pid for pid in a["found"] if pt.has(pid)]
    if found:
        est = K.estimate(w, D.user_club_id(w), np.array([pt.row(p) for p in found]))
        reach = A.within_reach(w, D.user_club_id(w), np.array([pt.row(p) for p in found]))
        order = np.lexsort((-(est["mu"] + 0.4 * (est["pot"] - est["mu"])), ~reach))
        found = [found[i] for i in order[:6].tolist()]
        dear = [pt.str_cols["name"][pt.row(found[k])] for k, i in enumerate(order[:6].tolist()) if not reach[i]]
    else:
        dear = []
    names = ", ".join(pt.str_cols["name"][pt.row(p)] for p in found if pt.str_cols["name"][pt.row(p)] not in dear)
    body = f"Candidates: {names or 'nobody who would help'}."
    if dear:
        body += f" Beyond our means for now: {', '.join(dear)}."
    D.post(w, "scouting", f"{scout} has finished scouting {what}", body, {"type": "scouting"}, key=f"sum{a['id']}")
    a["found"] = found
    for pid in found:
        if str(pid) not in D.career(w)["watch"]:
            D.career(w)["watch"].append(pid)                              # candidates go to the shortlist


def _target_name(w: World, a: dict) -> str:
    pt, co, ct = w.tables["persons"], w.tables["comps"], w.tables["clubs"]
    t = a["target"]
    if a["kind"] in ("player", "replacement"):
        return pt.str_cols["name"][pt.row(t)] if pt.has(t) else ""
    if a["kind"] == "region":
        return _assoc_name(w, t)
    if a["kind"] == "competition":
        return str(co.str_cols["name"][co.row(t)]) if co.has(t) else ""
    if a["kind"] == "club":
        return str(ct.str_cols["name"][ct.row(t)]) if ct.has(t) else ""
    return ""


SORTS = ("last", "name", "age", "rating", "potential", "views", "value", "wage", "fee")


def studied(w: World, q: str = "", pos: str = "", status: str = "", stale: str = "", sort: str = "last", desc: bool = True,
            page: int = 1, size: int = 40) -> dict:
    """Every player the club has watched: searched, filtered, sorted and paged. Nothing is dropped from the list; a report
    older than a year is marked as out of date."""
    c = D.career(w)
    if sort not in SORTS:
        raise D.DirectorError(f"sort must be one of {SORTS}")
    empty = {"rows": [], "total": 0, "page": 1, "pages": 0, "size": size}
    if c is None or not c["club_id"]:
        return empty
    from . import market
    club = int(c["club_id"])
    pt, ct, t = w.tables["persons"], w.tables["clubs"], w.tables["know"]
    known = K.studied(w, club)
    ids = [p for p in sorted(known) if pt.has(p)]
    if not ids:
        return empty
    rows = np.array([pt.row(p) for p in ids], dtype=np.int64)
    last = np.array([max(int(t.cols["last_day"][r]) for r in known[p]) for p in ids], dtype=np.int64)
    keep = np.ones(len(ids), dtype=bool)
    if pos in POSITIONS:
        keep &= pt.cols["position"][rows] == POSITIONS.index(pos)
    if stale in ("current", "stale"):
        keep &= (w.calendar.today - last > STALE_DAYS) == (stale == "stale")
    if q.strip():
        needle = q.strip().casefold()
        keep &= np.array([needle in str(pt.str_cols["name"][r]).casefold() for r in rows.tolist()], dtype=bool)
    rows, last = rows[keep], last[keep]
    if not len(rows):
        return empty
    deal = A.assess(w, club, rows)
    if status:
        match = np.array([A.STATUS[int(x)] == status for x in deal["status"]], dtype=bool)
        rows, last = rows[match], last[match]
        deal = {k: v[match] for k, v in deal.items()}
    if not len(rows):
        return empty
    est = K.estimate(w, club, rows)
    value = market.market_value(w, rows)
    key = {"last": last, "age": -pt.cols["birth_day"][rows], "rating": est["mu"], "potential": est["pot"], "views": est["views"],
           "value": value, "wage": deal["wage"], "fee": deal["fee"]}
    if sort == "name":
        order = np.array(sorted(range(len(rows)), key=lambda i: str(pt.str_cols["name"][rows[i]]).casefold(), reverse=desc))
    else:
        order = np.lexsort((pt.id[rows], -key[sort] if desc else key[sort]))
    total = len(rows)
    size = int(np.clip(size, 10, 200))
    pages = (total + size - 1) // size
    page = int(np.clip(page, 1, pages))
    out = []
    for i in order[(page - 1) * size: page * size].tolist():
        r = int(rows[i])
        cl = int(pt.cols["club_id"][r])
        mu, sd = float(est["mu"][i]), float(est["sd"][i])
        out.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r],
                    "age": int((w.calendar.today - pt.cols["birth_day"][r]) / 365.25),
                    "position": POSITIONS[int(pt.cols["position"][r])], "club": ct.str_cols["name"][ct.row(cl)] if cl else None,
                    "range": list(_range(mu, sd)), "potential": list(_range(float(est["pot"][i]), float(est["pot_sd"][i]))),
                    "confidence": _confidence(sd), "views": int(est["views"][i]), "last": format_day(int(last[i])),
                    "stale": bool(w.calendar.today - int(last[i]) > STALE_DAYS), "value": int(value[i]),
                    "fee": int(deal["fee"][i]), "wage": int(deal["wage"][i]), "status": A.STATUS[int(deal["status"][i])]})
    return {"rows": out, "total": total, "page": page, "pages": pages, "size": size}


def overview(w: World) -> dict:
    c = D.career(w)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    items = []
    for a in _assign(w)[-30:][::-1]:
        items.append({"id": a["id"], "kind": a["kind"], "scout": _observer(w, a["scout"])[2], "scout_id": a["scout"],
                      "target": _target_name(w, a), "player_id": a["target"] if a["kind"] == "player" else None, "pos": a["pos"],
                      "age_max": a["age_max"], "week": a["week"], "weeks": a["weeks"], "done": a["done"], "found": len(a["found"]),
                      "filters": a.get("filters", {})})
    club = int(c["club_id"])
    network, total, cash = [], 0, None
    if club:
        total = len(K.studied(w, club))
        have = A.money(w, club)
        cash = {"budget": int(have["budget"]), "wage_room": int(have["wage_room"]), "crisis": have["crisis"]}
        net = sorted(K.network(w, club).items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        network = [{"id": int(a), "country": _assoc_name(w, a), "strength": "strong" if s >= 0.75 else "fair" if s >= 0.35 else "weak"}
                   for a, s in net if _assoc_name(w, a)]
    return {"scouts": scouts(w) if club else [], "assignments": items, "studied": studied(w)["rows"], "studied_total": total, "money": cash,
            "network": network, "automation": bool(c.get("scout_auto"))}
