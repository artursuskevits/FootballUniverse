"""Runtime of multi-stage league competitions (subphase B). The format is data (``formats.py``); this module schedules
stages inside the season window planned by ``schedule.py``, moves clubs between stages, plays knockout stages and builds
the season's final ranking.

Persistence: everything needed to continue lives in World tables/meta, so a world saved in the middle of any stage reloads
and plays on identically.
* ``stages`` table: one row per (competition, season, stage): phase, state (0 waiting, 1 running, 2 done), size,
  rounds/cur_round (knockouts), first/last scheduled day, winner (knockouts).
* ``standings.stage``/``grp`` + carried record ``c_*``; ``matches.stage``/``replay``.
* ``w.meta['format_registry'][key]`` = immutable normalised spec; ``w.meta['comp_formats'][comp]`` = assigned key (applies
  from the next season start); ``w.meta['season_formats']['comp:season']`` = {key, plan} snapshot for non-default formats
  (the plan, i.e. reserved days per phase, is dropped when the season is closed; the key stays as history).
"""
from __future__ import annotations

import numpy as np

from . import formats, schedule, tables
from .ids import Kind

WAITING, RUNNING, DONE = 0, 1, 2


# ------------------------------------------------------------------------------------------------------- formats
def assign(w, comp_id: int, spec: dict) -> str:
    """Assign a format to a competition (effective from its next season start). Registry entries are immutable."""
    spec = formats.normalise(spec)
    reg = w.meta.setdefault("format_registry", {})
    key = spec["key"]
    if key in reg and reg[key] != spec:
        raise formats.FormatError(f"format key {key} already registered with a different spec (keys are immutable versions)")
    reg[key] = spec
    w.meta.setdefault("comp_formats", {})[str(int(comp_id))] = key
    w.log_event("FormatAssigned", {"comp_id": int(comp_id), "format": key})
    return key


_DEFAULT_NORM = formats.normalise(formats.DEFAULT)


def assigned(w, comp_id: int) -> dict:
    key = w.meta.get("comp_formats", {}).get(str(int(comp_id)))
    return w.meta["format_registry"][key] if key else _DEFAULT_NORM


def season_spec(w, comp_id: int, season: int) -> dict:
    """The format a competition season was STARTED with (snapshot), not the current assignment."""
    snap = w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}")
    return w.meta["format_registry"][snap["key"]] if snap else _DEFAULT_NORM


def _plan(w, comp_id: int, season: int):
    snap = w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}")
    return snap.get("plan") if snap else None


# ------------------------------------------------------------------------------------------------------- tables
def _stage_cfg(w, comp_id: int, season: int, si: int) -> dict:
    spec = season_spec(w, comp_id, season)
    st = spec["stages"][si] if si < len(spec["stages"]) else {}
    return {"tiebreak": st.get("tiebreak", list(formats.DEFAULT_TIEBREAK)), "h2h_reapply": st.get("h2h_reapply", False),
            "points": st.get("points", [3, 1, 0])}


def stage_rows(w, comp_id: int, season: int, si: int, grp: int | None = None) -> np.ndarray:
    """Standings rows of one stage (optionally one group), ranked by the stage's regulation criteria (tables.py)."""
    sd = w.tables["standings"]
    m = (sd.col("comp_id") == comp_id) & (sd.col("season") == season) & (sd.col("stage") == si)
    if grp is not None:
        m &= sd.col("grp") == grp
    idx = np.nonzero(m)[0]
    cfg = _stage_cfg(w, comp_id, season, si)
    crit = cfg["tiebreak"] if grp is not None or len(set(sd.col("grp")[idx].tolist())) <= 1 else tables.without_h2h(cfg["tiebreak"])
    return tables.order(w, idx, crit, comp_id, season, si, cfg["h2h_reapply"], cfg["points"])


def ranking(w, comp_id: int, season: int, si: int) -> list:
    """[(standings row, group, position in group)] over all groups: by position, then (between groups) by the criteria
    without head-to-head."""
    sd = w.tables["standings"]
    m = (sd.col("comp_id") == comp_id) & (sd.col("season") == season) & (sd.col("stage") == si)
    idx = np.nonzero(m)[0]
    groups = sorted(set(sd.cols["grp"][idx].tolist()))
    out = []
    for g in groups:
        for p, r in enumerate(stage_rows(w, comp_id, season, si, g).tolist(), 1):
            out.append((r, g, p))
    if len(groups) > 1:
        cfg = _stage_cfg(w, comp_id, season, si)
        cross = tables.order(w, idx, tables.without_h2h(cfg["tiebreak"]), comp_id, season, si, False, cfg["points"])
        key = {int(r): i for i, r in enumerate(cross.tolist())}
        out.sort(key=lambda t: (t[2], key[t[0]]))
    return out


def _entrants(w, comp_id: int, season: int, spec: dict, st: dict) -> np.ndarray:
    """Clubs entering stage ``st``, strongest seed first (parts in the order the regulation lists them)."""
    sd = w.tables["standings"]
    out: list = []
    if st["entrants"] == "members":
        # the competition's participants in seed order, frozen at its start (season snapshot)
        snap = w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}") or {}
        return np.array(snap.get("members") or [], dtype=np.int64)
    for part in st["entrants"]["parts"]:
        if "from" in part:
            a, b = part["pos"]
            rk = ranking(w, comp_id, season, formats.stage_index(spec, part["from"]))
            if part.get("group"):                          # one group only (e.g. a conference's own play-off bracket)
                target = sorted({g for _, g, _ in rk})[part["group"] - 1]
                sel = [r for r, g, p in rk if g == target and a <= p <= b]
            elif part.get("per_group"):
                sel = [r for r, g, p in rk if a <= p <= b]
            else:
                sel = [r for i, (r, g, p) in enumerate(rk, 1) if a <= i <= b]
            out += [int(sd.cols["club_id"][r]) for r in sel]
        elif "seed" in part:
            a, b = part["seed"]
            snap = w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}") or {}
            out += [int(c) for c in (snap.get("members") or [])[a - 1:b]]
        elif "winners_of" in part:
            out += ko_outcome(w, comp_id, season, spec, formats.stage_index(spec, part["winners_of"]))[0]
        else:
            out += ko_outcome(w, comp_id, season, spec, formats.stage_index(spec, part["losers_of"]))[1]
    return np.array(out, dtype=np.int64)


# ------------------------------------------------------------------------------------------------------- start
def start_competition(w, rt, comp_id: int, season: int, members: np.ndarray, window: tuple, start_month: int, tier: int) -> int:
    """Plan the whole season of one league competition inside ``window`` and start its first phase.
    Returns the last reserved day. Raises schedule.ScheduleInfeasible / formats.FormatError instead of overrunning."""
    crowded = w.meta.get("comp_formats", {}).get(str(int(comp_id))) == formats.CROWDED["key"]
    if crowded:
        del w.meta["comp_formats"][str(int(comp_id))]          # decided anew each season
    spec = assigned(w, comp_id)
    n = len(members)
    rounds = formats.phase_rounds(spec, n)
    mset = set(int(x) for x in members.tolist())

    def usable(d):
        return not any(mset & rt.busy.get(x, set()) for x in (d - 1, d, d + 1))

    name = w.tables["comps"].str_cols["name"][w.tables["comps"].row(comp_id)]
    closed = rt.blocker(members.tolist())
    what = f"{name} {season} ({n} clubs, {spec['key']})"
    try:
        plan = _plan_avoiding_intl(w, rt, rounds, window, start_month, tier, usable, closed, members.tolist(), what)
    except schedule.ScheduleInfeasible:
        aid = int(w.tables["comps"].cols["assoc_id"][w.tables["comps"].row(comp_id)])
        # a regulated format or pyramid is never changed: only a country entirely on engine defaults may play one round
        if spec["key"] != formats.DEFAULT_KEY or str(aid) in w.meta.get("assoc_pyramids", {}):
            raise
        assign(w, comp_id, formats.CROWDED)
        spec = assigned(w, comp_id)
        rounds = formats.phase_rounds(spec, n)
        plan = _plan_avoiding_intl(w, rt, rounds, window, start_month, tier, usable, closed, members.tolist(), what)
    sizes = formats.sizes(spec, n)
    if spec["key"] != formats.DEFAULT_KEY:
        w.meta.setdefault("season_formats", {})[f"{comp_id}:{season}"] = {"key": spec["key"], "plan": [p.tolist() for p in plan],
                                                                          "window": [int(window[0]), int(window[1])]}
    stt = w.tables["stages"]
    for si, st in enumerate(spec["stages"]):
        days = plan[st["phase"]] if st["type"] != "aggregate" else plan[max(0, min(st["phase"], len(plan) - 1))]
        stt.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp_id, season=season, stage=si, phase=st["phase"],
                   state=WAITING, size=sizes[st["id"]], rounds=0, cur_round=0,
                   first_day=int(days[0]) if len(days) else 0, last_day=int(days[-1]) if len(days) else 0, winner=0)
    rep = w.tables["clubs"].cols["reputation"]
    order = members[np.lexsort((members, -rep[[w.tables["clubs"].row(int(c)) for c in members.tolist()]]))]
    if spec["key"] != formats.DEFAULT_KEY:
        w.meta["season_formats"][f"{comp_id}:{season}"]["members"] = [int(c) for c in order.tolist()]
    for si, st in enumerate(spec["stages"]):
        if st["phase"] == 0 and st["type"] != "aggregate":
            _start_stage(w, rt, comp_id, season, spec, si, order, plan)
    rt.reserved = reservations(w)
    return int(max(int(p[-1]) for p in plan if len(p)))


def _plan_avoiding_intl(w, rt, rounds, window, start_month, tier, usable, closed, clubs, what):
    """Plan the season's days. Top divisions (tier <= 2) keep clear of their confederation's continental club-competition
    match days (+-1 day) when the window allows it; otherwise they are planned without that preference (logged) and a clash
    is resolved when the continental tie is drawn (the domestic match is moved, ``intl.make_room``)."""
    from . import intl
    avoid = intl.league_avoid_days(w, rt, clubs, tier, window)
    if avoid:
        try:
            return schedule.plan_phases(rounds, window[0], window[1], start_month, tier,
                                        lambda d: d not in avoid and (usable is None or usable(d)), what=what, blocked=closed)
        except schedule.ScheduleInfeasible:
            w.log_event("LeagueUsesContinentalDates", {"what": what, "note": "the window is too short to avoid every continental date"})
    return schedule.plan_phases(rounds, window[0], window[1], start_month, tier, usable, what=what, blocked=closed)


def _stage_row(w, comp_id, season, si) -> int:
    stt = w.tables["stages"]
    r = np.nonzero((stt.col("comp_id") == comp_id) & (stt.col("season") == season) & (stt.col("stage") == si))[0]
    return int(r[0])


def reservations(w) -> dict:
    """day -> clubs that must stay free that day: the reserved days of stages not started yet belong to every club of the
    competition (who plays is decided later). Derived from persisted state, so it is rebuilt after a reload."""
    stt = w.tables["stages"]
    out: dict = {}
    if not stt.n:
        from . import intl
        return intl.reservations(w)
    cl = w.tables["clubs"]
    for comp in np.unique(stt.col("comp_id")[stt.col("state") == WAITING]).tolist():
        clubs = None
        for r in np.nonzero((stt.col("comp_id") == comp) & (stt.col("state") == WAITING))[0].tolist():
            plan = _plan(w, comp, int(stt.cols["season"][r]))
            if not plan:
                continue
            if clubs is None:
                snap = w.meta["season_formats"][f"{int(comp)}:{int(stt.cols['season'][r])}"]
                clubs = set(snap["reserve"]) if "reserve" in snap else set(cl.ids()[cl.col("comp_id") == comp].tolist())
            for d in plan[int(stt.cols["phase"][r])]:
                out.setdefault(int(d), set()).update(clubs)
    from . import intl
    for d, clubs in intl.reservations(w).items():           # international rounds not drawn yet
        out.setdefault(d, set()).update(clubs)
    return out


def _window_limit(w, comp_id, season, plan, phase) -> int:
    """Latest day a round of ``phase`` may move to: just before the next phase, or the end of the season window."""
    if phase + 1 < len(plan) and len(plan[phase + 1]):
        return int(plan[phase + 1][0]) - 2
    snap = w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}") or {}
    return int(snap.get("window", [0, int(plan[phase][-1])])[1])


def _deferred(w, comp_id, season) -> bool:
    return bool((w.meta.get("season_formats", {}).get(f"{int(comp_id)}:{int(season)}") or {}).get("deferred"))


def plan_deferred(w, rt, comp_id: int, season: int, n: int, window: tuple, start_month: int, tier: int, reserve: list) -> int:
    """Plan a competition whose participants are known only later (inter-division play-offs): reserve its days for every
    club that may take part, create its stage rows; ``start_deferred`` starts it. Returns the last reserved day."""
    spec = assigned(w, comp_id)
    rounds = formats.phase_rounds(spec, n)
    rs = set(int(c) for c in reserve)

    def usable(d):
        return not any(rs & rt.busy.get(x, set()) for x in (d - 1, d, d + 1))

    name = w.tables["comps"].str_cols["name"][w.tables["comps"].row(comp_id)]
    plan = _plan_avoiding_intl(w, rt, rounds, window, start_month, tier, usable, rt.blocker(sorted(rs)), sorted(rs),
                               f"{name} {season} ({n} participants)")
    sizes = formats.sizes(spec, n)
    w.meta.setdefault("season_formats", {})[f"{comp_id}:{season}"] = {"key": spec["key"], "plan": [p.tolist() for p in plan],
                                                                      "window": [int(window[0]), int(window[1])], "deferred": True,
                                                                      "reserve": sorted(rs), "expected": int(n)}
    stt = w.tables["stages"]
    for si, st in enumerate(spec["stages"]):
        days = plan[min(st["phase"], len(plan) - 1)]
        stt.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp_id, season=season, stage=si, phase=st["phase"], state=WAITING,
                   size=sizes[st["id"]], rounds=0, cur_round=0, first_day=int(days[0]) if len(days) else 0,
                   last_day=int(days[-1]) if len(days) else 0, winner=0)
    w.meta.setdefault("deferred_pending", {})[f"{comp_id}:{season}"] = True
    rt.reserved = reservations(w)
    return int(max(int(p[-1]) for p in plan if len(p)))


def start_deferred(w, rt, comp_id: int, season: int, entrants: np.ndarray) -> None:
    spec = season_spec(w, comp_id, season)
    snap = w.meta["season_formats"][f"{comp_id}:{season}"]
    snap["members"] = [int(c) for c in entrants.tolist()]
    plan = snap["plan"]
    if len(entrants) != snap["expected"]:
        w.log_event("PlayoffFieldChanged", {"comp_id": comp_id, "season": season, "expected": snap["expected"], "actual": int(len(entrants))})
    if len(entrants) < 2:
        stt = w.tables["stages"]
        for r in np.nonzero((stt.col("comp_id") == comp_id) & (stt.col("season") == season))[0].tolist():
            stt.cols["state"][r] = DONE
        w.log_event("PlayoffCancelled", {"comp_id": comp_id, "season": season, "participants": [int(c) for c in entrants.tolist()]})
        rt.reserved = reservations(w)
        return
    for si, st in enumerate(spec["stages"]):
        if st["phase"] == 0 and st["type"] != "aggregate" and formats.dependencies(st) == []:
            _start_stage(w, rt, comp_id, season, spec, si, entrants if st["entrants"] == "members" else _entrants(w, comp_id, season, spec, st), plan)
    rt.reserved = reservations(w)


def champion(w, comp_id: int, season: int) -> int:
    """Title winner: the outcome.champion stage (knockout winner / table top), else the top of the final order."""
    spec = season_spec(w, comp_id, season)
    ch = spec.get("outcome", {}).get("champion")
    if ch:
        si = formats.stage_index(spec, ch)
        if spec["stages"][si]["type"] == "knockout":
            return int(w.tables["stages"].cols["winner"][_stage_row(w, comp_id, season, si)])
        rk = ranking(w, comp_id, season, si)
        return int(w.tables["standings"].cols["club_id"][rk[0][0]]) if rk else 0
    fo = final_order(w, comp_id, season)
    return fo[0][0] if fo else 0


def _round_base(spec: dict, plan: list, phase: int) -> int:
    return int(sum(len(p) for p in plan[:phase]))


def _day_ok(rt, clubs, d) -> bool:
    cl = set(int(c) for c in clubs)
    return not any(cl & rt.busy.get(x, set()) for x in (d - 1, d, d + 1))


def _resolve_day(rt, clubs, d: int, limit: int, what: str) -> int:
    """A planned day is used as is when free; a conflict (e.g. a cup tie booked after planning) moves it to the first free
    day before ``limit``; if there is none the competition cannot be played as planned -> ScheduleInfeasible."""
    if _day_ok(rt, clubs, d):
        return d
    closed = rt.blocker([int(c) for c in clubs])
    for x in range(d + 1, limit):
        if not closed(x) and _day_ok(rt, clubs, x):
            return x
    raise schedule.ScheduleInfeasible(f"{what}: no free day between {d} and {limit} for a planned round")


def _start_stage(w, rt, comp_id: int, season: int, spec: dict, si: int, entrants: np.ndarray, plan: list) -> None:
    st = spec["stages"][si]
    stt, sd, mt = w.tables["stages"], w.tables["standings"], w.tables["matches"]
    sr = _stage_row(w, comp_id, season, si)
    rng = w.rng.get("schedule")
    days = [int(x) for x in plan[st["phase"]]]
    base = _round_base(spec, plan, st["phase"])
    stt.cols["state"][sr] = RUNNING
    rt.reserved = reservations(w)
    if st["type"] == "aggregate":
        _build_aggregate(w, comp_id, season, spec, si)
        stt.cols["state"][sr] = DONE
        return
    if st["type"] == "knockout":
        _start_knockout(w, rt, comp_id, season, spec, si, entrants, days, base)
        return
    order = None
    if st["group_draw"] == "region":
        # fixed groups by the clubs' region (conferences, regional zones); unknown regions -> labelled snake fallback
        cl = w.tables["clubs"]
        reg = [int(cl.cols["region"][cl.row(int(c))]) for c in entrants.tolist()]
        keys = sorted(set(reg))
        if 0 not in keys and len(keys) == st["groups"]:
            o = sorted(range(len(reg)), key=lambda i: (keys.index(reg[i]), i))
            order = entrants[o]
            gs = [reg.count(k) for k in keys]
        else:
            w.log_event("GroupDrawFallback", {"comp_id": comp_id, "season": season, "stage": st["id"],
                                              "reason": "club regions unknown or not matching the number of groups"})
    if order is None:
        order, gs = formats.assign_groups(entrants, st["groups"], "snake" if st["group_draw"] == "region" else st["group_draw"], rng)
    rounds, grp = formats.league_schedule(len(order), st["legs"], st["groups"], st["inter_group_legs"], gs)
    if len(rounds) > len(days):
        raise schedule.ScheduleInfeasible(f"stage {st['id']}: {len(rounds)} rounds but {len(days)} reserved days")
    n = len(order)
    s0 = sd.n
    sd.append(w.ids.allocate_many(Kind.RECORD, n), comp_id=comp_id, season=season, club_id=order,
              grp=(grp + 1) if st["groups"] > 1 else 0, stage=si, pscheme=tables.scheme_index(w, st.get("points", [3, 1, 0])))
    c = st["carry"]
    if c["mode"] != "none":
        src = formats.stage_index(spec, c["from"])
        srows = {int(sd.cols["club_id"][r]): r for r in np.nonzero((sd.col("comp_id") == comp_id) & (sd.col("season") == season) & (sd.col("stage") == src))[0].tolist()}
        for j, club in enumerate(order.tolist()):
            r0 = srows.get(int(club))
            if r0 is None:
                continue
            if c["mode"] == "full":
                cols = ("played", "won", "drawn", "lost", "gf", "ga", "pts")
                vals = {k: int(sd.cols[k][r0]) for k in cols}
            else:
                p = int(sd.cols["pts"][r0])
                if c["mode"] == "half_points":
                    p = (p + 1) // 2 if c["rounding"] == "up" else p // 2
                vals = {"pts": p}
            for k, v in vals.items():
                sd.cols["c_" + k][s0 + j] = v
                sd.cols[k][s0 + j] = v
    limit = _window_limit(w, comp_id, season, plan, st["phase"]) + 1 if st["phase"] > 0 else days[-1] + 1
    homes, aways, dd, rr = [], [], [], []
    what = f"comp {comp_id} {season} stage {st['id']}"
    prev = -10 ** 9
    for r, pairs in enumerate(rounds):
        cl = order[pairs.ravel()]
        if st["phase"] > 0 or _deferred(w, comp_id, season):
            # a later phase is created when the previous one ends: planned days are re-checked against bookings made since
            d0 = max(days[r], prev + 3, w.calendar.today + 2)
            # a conflict moves the round to the next free day; later rounds follow (prev + 3) but never past the limit
            d = _resolve_day(rt, cl, d0, limit, what)
        else:
            d = days[r]
        prev = d
        homes.append(pairs[:, 0]); aways.append(pairs[:, 1])
        dd.append(np.full(len(pairs), d)); rr.append(np.full(len(pairs), base + r + 1))
    h, a = np.concatenate(homes), np.concatenate(aways)
    day_arr, rnd = np.concatenate(dd), np.concatenate(rr)
    m0 = mt.n
    mt.append(w.ids.allocate_many(Kind.MATCH, len(h)), comp_id=comp_id, season=season, round=rnd, day=day_arr,
              home=order[h], away=order[a], hg=0, ag=0, status=0, hrow=s0 + h, arow=s0 + a, stage=si)
    rt.add_pending(np.arange(m0, mt.n), day_arr)
    stt.cols["first_day"][sr], stt.cols["last_day"][sr], stt.cols["rounds"][sr] = int(day_arr.min()), int(day_arr.max()), len(rounds)
    if si > 0:
        w.log_event("StageStarted", {"comp_id": comp_id, "season": season, "stage": st["id"], "clubs": int(n),
                                     "groups": st["groups"], "rounds": len(rounds), "carry": c["mode"]})


def _build_aggregate(w, comp_id, season, spec, si) -> None:
    """Annual table: the match records (without carried values) of the listed stages, summed per club."""
    st = spec["stages"][si]
    sd = w.tables["standings"]
    tot: dict = {}
    cols = ("played", "won", "drawn", "lost", "gf", "ga", "pts")
    for o in st["of"]:
        oi = formats.stage_index(spec, o)
        for r in np.nonzero((sd.col("comp_id") == comp_id) & (sd.col("season") == season) & (sd.col("stage") == oi))[0].tolist():
            t = tot.setdefault(int(sd.cols["club_id"][r]), dict.fromkeys(cols, 0))
            for k in cols:
                t[k] += int(sd.cols[k][r]) - int(sd.cols["c_" + k][r])
    clubs = sorted(tot)
    s0 = sd.n
    sd.append(w.ids.allocate_many(Kind.RECORD, len(clubs)), comp_id=comp_id, season=season, club_id=np.array(clubs, dtype=np.int64), stage=si)
    for j, c in enumerate(clubs):
        for k in cols:
            sd.cols[k][s0 + j] = tot[c][k]
            sd.cols["c_" + k][s0 + j] = tot[c][k]                   # no matches of its own: everything is "carried"


# ------------------------------------------------------------------------------------------------------- knockout
def bracket(n: int) -> list:
    """Seed order of a standard bracket: 1 and 2 can only meet in the final. bracket(8) = [1, 8, 4, 5, 2, 7, 3, 6]."""
    order = [1]
    while len(order) < n:
        m = 2 * len(order) + 1
        order = [x for s in order for x in (s, m - s)]
    return order


def _ko_slots(spec, si, n):
    st = spec["stages"][si]
    per = formats.knockout_rounds(n, st)
    return per, np.concatenate([[0], np.cumsum(per)[:-1]]).astype(int)


def _source_group(w, comp_id, season, spec, st) -> dict:
    """club -> group of the source table it qualified from (for avoid_same_group); clubs from other parts get unique keys."""
    sd = w.tables["standings"]
    out = {}
    for part in st["entrants"]["parts"]:
        if "from" in part:
            si = formats.stage_index(spec, part["from"])
            for r in np.nonzero((sd.col("comp_id") == comp_id) & (sd.col("season") == season) & (sd.col("stage") == si))[0].tolist():
                out[int(sd.cols["club_id"][r])] = (si, int(sd.cols["grp"][r]))
    return out


def _constrained_pairs(top: list, bottom: list, ok, rng=None) -> list:
    """Pair every club of ``top`` with one of ``bottom`` such that ok(a, b) holds (backtracking; candidates in seed order,
    or in random order when ``rng`` is given). Falls back to the unconstrained order only if no valid draw exists."""
    cand = {a: ([b for b in bottom] if rng is None else [bottom[i] for i in rng.permutation(len(bottom))]) for a in top}
    res, used = [], set()

    def go(i):
        if i == len(top):
            return True
        for b in cand[top[i]]:
            if b not in used and ok(top[i], b):
                used.add(b); res.append((top[i], b))
                if go(i + 1):
                    return True
                used.discard(b); res.pop()
        return False

    if go(0):
        return res
    return list(zip(top, cand[top[0]] if rng is not None else bottom))


def first_round(w, comp_id, season, spec, si, entrants: np.ndarray, rng=None) -> tuple:
    """(ties [(better seed, worse seed)], byes [club]) of round 1. Seeds 1..byes get a bye (field not a power of two)."""
    st = spec["stages"][si]
    n = len(entrants)
    P, k, nbye = formats.ko_field(n)
    ent = [int(c) for c in entrants.tolist()]
    seed = {c: i for i, c in enumerate(ent)}
    grp = _source_group(w, comp_id, season, spec, st) if st["avoid_same_group"] else {}
    ok = (lambda a, b: grp.get(a, ("x", a)) != grp.get(b, ("y", b))) if grp else (lambda a, b: True)
    byes = ent[:nbye]
    rest = ent[nbye:]
    if st["seeding"] in ("table", "reseed"):
        # fixed bracket of size P: positions with a seed > n are byes for their opponent
        slots = bracket(P)
        pairs = [(slots[i], slots[i + 1]) for i in range(0, P, 2)]
        ties = [(ent[a - 1], ent[b - 1]) for a, b in pairs if a <= n and b <= n]
        if grp and not all(ok(a, b) for a, b in ties):
            tops = [a for a, b in ties]
            ties = _constrained_pairs(tops, sorted([b for a, b in ties], key=seed.get), ok)
        return ties, byes
    r = rng or w.rng.get("schedule")
    if st["seeding"] == "pots":
        h = len(rest) // 2
        return _constrained_pairs(rest[:h], rest[h:], ok, r), byes
    perm = [rest[i] for i in r.permutation(len(rest))]          # random draw (constraint: re-pair within the draw order)
    h = len(perm) // 2
    ties = _constrained_pairs(perm[:h], perm[h:], ok, r)
    return [tuple(sorted(t, key=seed.get)) for t in ties], byes


def _start_knockout(w, rt, comp_id, season, spec, si, entrants, days, base) -> None:
    st = spec["stages"][si]
    n = len(entrants)
    ties, byes = first_round(w, comp_id, season, spec, si, entrants)
    stt = w.tables["stages"]
    sr = _stage_row(w, comp_id, season, si)
    stt.cols["rounds"][sr], stt.cols["cur_round"][sr] = formats.ko_rounds_played(n, st), 1
    _schedule_ko_round(w, rt, comp_id, season, spec, si, 0, np.array(ties, dtype=np.int64).reshape(-1, 2), days, base)
    w.log_event("StageStarted", {"comp_id": comp_id, "season": season, "stage": st["id"], "clubs": int(n), "type": "knockout",
                                 "seeding": st["seeding"], "byes": [int(b) for b in byes]})


def _schedule_ko_round(w, rt, comp_id, season, spec, si, r, pairs, days, base) -> None:
    """Ties of knockout round r (0-based); ``pairs`` = (better seed, worse seed). Single match at the better seed (neutral
    final if configured); two legs: the better seed is at home in the second leg."""
    from .cups import _append_matches
    st = spec["stages"][si]
    stt, mt = w.tables["stages"], w.tables["matches"]
    sr = _stage_row(w, comp_id, season, si)
    k_full = formats.ko_field(int(stt.cols["size"][sr]))[1]
    k = int(stt.cols["rounds"][sr])
    per, start = _ko_slots(spec, si, int(stt.cols["size"][sr]))
    is_final = r == k_full - 1
    legs = st["final_legs"] if is_final else st["legs"]
    slot_days = [max(int(d), w.calendar.today + 2) for d in days[start[r]:start[r] + legs]]
    rnd = base + int(start[r]) + 1
    ordered = pairs if legs == 1 else pairs[:, ::-1]                    # leg 1 at the worse seed when two legs
    m0 = mt.n
    last = _append_matches(w, rt, comp_id, season, rnd, slot_days, ordered, legs, bool(st["neutral_final"] and is_final))
    mt.cols["stage"][m0:mt.n] = si
    stt.cols["last_day"][sr] = last
    w.log_event("KnockoutRoundDrawn", {"comp_id": comp_id, "season": season, "stage": st["id"], "round": r + 1, "of": k,
                                       "ties": int(len(pairs)), "legs": legs})


def ko_format(w, comp_id: int, season: int, si: int):
    """KnockoutFormat view of a knockout stage, for the match engine's extra-time/penalty/replay decisions."""
    from .cups import KnockoutFormat
    spec = season_spec(w, comp_id, season)
    if si >= len(spec["stages"]) or spec["stages"][si]["type"] != "knockout":
        return None
    st = spec["stages"][si]
    return KnockoutFormat(f"stage {st['id']}", extra_time=st["extra_time"], penalties=st["penalties"], replay=st["replay"],
                          origin=spec["origin"])


def _round_result(w, rt, comp_id, season, rnd, si):
    """Per original tie of a knockout round of stage ``si``: (winner, loser) or None while a replay is pending; plus the
    ties needing one. Parallel knockout stages (e.g. two conference brackets) share round numbers: filter by stage."""
    from .cups import tie_result
    mt = w.tables["matches"]
    ties = [t for t in rt.round_ties.get((comp_id, season, rnd), []) if int(mt.cols["stage"][rt.tie_rows[t][0]]) == si]
    originals = [t for t in ties if mt.cols["replay"][rt.tie_rows[t][0]] == 0]
    replays = {}
    for t in ties:
        r0 = rt.tie_rows[t][0]
        if mt.cols["replay"][r0] == 1:
            replays[frozenset((int(mt.cols["home"][r0]), int(mt.cols["away"][r0])))] = t
    results, need = [], []
    for t in originals:
        rows = rt.tie_rows[t]
        last = rows[-1]
        h0 = mt.cols["home"][rows[0]]
        g1 = sum(int(mt.cols["hg"][x]) if mt.cols["home"][x] == h0 else int(mt.cols["ag"][x]) for x in rows)
        g2 = sum(int(mt.cols["ag"][x]) if mt.cols["home"][x] == h0 else int(mt.cols["hg"][x]) for x in rows)
        if g1 == g2 and not (mt.cols["hpen"][last] or mt.cols["apen"][last]):
            key = frozenset((int(mt.cols["home"][last]), int(mt.cols["away"][last])))
            if key in replays:
                results.append(tie_result(w, rt, replays[key])[:2])
            else:
                need.append(t)
                results.append(None)
        else:
            results.append(tie_result(w, rt, t)[:2])
    return results, need, originals


def _stage_rounds(w, comp_id, season, si) -> list:
    """Round numbers (matches.round) of a knockout stage's played/scheduled rounds, in order (from match history)."""
    mt = w.tables["matches"]
    m = (mt.col("comp_id") == comp_id) & (mt.col("season") == season) & (mt.col("stage") == si) & (mt.col("tie") != 0)
    return sorted(set(mt.col("round")[m].tolist()))


def ko_outcome(w, comp_id: int, season: int, spec: dict, si: int) -> tuple:
    """(survivors in seed order, losers of the last played round in seed order) of a knockout stage, from match history."""
    from .competitions import runtime
    rt = runtime(w)
    st = spec["stages"][si]
    ent = [int(c) for c in _entrants(w, comp_id, season, spec, st).tolist()]
    seed = {c: i for i, c in enumerate(ent)}
    out_by_round = []
    for rnd in _stage_rounds(w, comp_id, season, si):
        res, need, _ = _round_result(w, rt, comp_id, season, rnd, si)
        out_by_round.append([r[1] for r in res if r is not None])
    gone = {c for lst in out_by_round for c in lst}
    surv = sorted([c for c in ent if c not in gone], key=seed.get)
    last = sorted(out_by_round[-1], key=seed.get) if out_by_round else []
    return surv, last


def _advance_knockout(w, rt, comp_id, season, spec, si) -> bool:
    """Called when the scheduled matches of the current round are played. Returns True when the stage is finished."""
    st = spec["stages"][si]
    stt, mt = w.tables["stages"], w.tables["matches"]
    sr = _stage_row(w, comp_id, season, si)
    n = int(stt.cols["size"][sr])
    k, cur = int(stt.cols["rounds"][sr]), int(stt.cols["cur_round"][sr])
    plan = _plan(w, comp_id, season)
    days = [int(x) for x in plan[st["phase"]]]
    base = _round_base(spec, plan, st["phase"])
    per, start = _ko_slots(spec, si, n)
    rnd = base + int(start[cur - 1]) + 1
    results, need, originals = _round_result(w, rt, comp_id, season, rnd, si)
    if need:
        from .cups import _append_matches
        day = max(days[start[cur - 1] + per[cur - 1] - 1], w.calendar.today + 2)   # the reserved replay slot of this round
        pairs = []
        for t in need:
            r0 = rt.tie_rows[t][-1]
            pairs.append((int(mt.cols["away"][r0]), int(mt.cols["home"][r0])))   # replay at the other ground
        m0 = mt.n
        last = _append_matches(w, rt, comp_id, season, rnd, [day], np.array(pairs, dtype=np.int64), 1, False)
        mt.cols["stage"][m0:mt.n] = si
        mt.cols["replay"][m0:mt.n] = 1
        stt.cols["last_day"][sr] = last
        w.log_event("ReplaysScheduled", {"comp_id": comp_id, "season": season, "stage": st["id"], "round": cur, "ties": len(pairs)})
        return False
    winners = [r[0] for r in results]
    k_full = formats.ko_field(n)[1]
    if cur >= k:
        if k == k_full:
            stt.cols["winner"][sr] = winners[0]
            w.log_event("StageWon", {"comp_id": comp_id, "season": season, "stage": st["id"], "winner": int(winners[0]), "runner_up": int(results[0][1])})
        return True
    ent = _entrants(w, comp_id, season, spec, st)
    seed_of = {int(c): i for i, c in enumerate(ent.tolist())}
    if cur == 1:
        # merge byes back into bracket order: recompute round 1 (deterministic from the tables) and keep slot positions
        P, _, nbye = formats.ko_field(n)
        if nbye:
            if st["seeding"] in ("table", "reseed"):
                slots = bracket(P)
                win_of = {frozenset(t): r[0] for t, r in zip([(int(mt.cols["home"][rt.tie_rows[t][0]]), int(mt.cols["away"][rt.tie_rows[t][0]])) for t in originals], results)}
                winners = []
                for i in range(0, P, 2):
                    a, b = slots[i], slots[i + 1]
                    ca = int(ent[a - 1]) if a <= n else None
                    cb = int(ent[b - 1]) if b <= n else None
                    winners.append(ca if cb is None else cb if ca is None else win_of[frozenset((ca, cb))])
            else:
                winners = [int(c) for c in ent[:nbye].tolist()] + winners
    if st["seeding"] == "random":
        r = w.rng.get("schedule")
        drawn = [winners[i] for i in r.permutation(len(winners))]
        pairs = np.array([sorted((drawn[2 * i], drawn[2 * i + 1]), key=lambda c: seed_of.get(c, 10 ** 6))
                          for i in range(len(drawn) // 2)], dtype=np.int64)
    elif st["seeding"] in ("reseed", "pots"):
        surv = sorted(winners, key=lambda c: seed_of.get(c, 10 ** 6))
        pairs = np.array([(surv[i], surv[-1 - i]) for i in range(len(surv) // 2)], dtype=np.int64)
    else:
        pairs = np.array([sorted((winners[2 * i], winners[2 * i + 1]), key=lambda c: seed_of.get(c, 10 ** 6))
                          for i in range(len(winners) // 2)], dtype=np.int64)
    stt.cols["cur_round"][sr] = cur + 1
    _schedule_ko_round(w, rt, comp_id, season, spec, si, cur, pairs, days, base)
    return False


# ------------------------------------------------------------------------------------------------------- daily
def advance(w, rt) -> None:
    """Close finished stages, run knockout rounds and start the next phase. Called once per day after the matches."""
    stt = w.tables["stages"]
    if not stt.n:
        return
    today = w.calendar.today
    running = np.nonzero((stt.col("state") == RUNNING) & (stt.col("last_day") <= today))[0]
    touched = set()
    for r in running.tolist():
        comp, season, si = int(stt.cols["comp_id"][r]), int(stt.cols["season"][r]), int(stt.cols["stage"][r])
        spec = season_spec(w, comp, season)
        st = spec["stages"][si]
        if st["type"] == "knockout":
            if not _advance_knockout(w, rt, comp, season, spec, si):
                continue
        stt.cols["state"][r] = DONE
        w.log_event("StageCompleted", {"comp_id": comp, "season": season, "stage": st["id"]})
        touched.add((comp, season))
    for comp, season in sorted(touched):
        _start_ready(w, rt, comp, season)


def _start_ready(w, rt, comp, season) -> None:
    spec = season_spec(w, comp, season)
    stt = w.tables["stages"]
    rows = np.nonzero((stt.col("comp_id") == comp) & (stt.col("season") == season))[0]
    state = {int(stt.cols["stage"][r]): int(stt.cols["state"][r]) for r in rows.tolist()}
    plan = _plan(w, comp, season)
    progressed = True
    while progressed:
        progressed = False
        for si, st in enumerate(spec["stages"]):
            if state.get(si) != WAITING:
                continue
            deps = [formats.stage_index(spec, x) for x in formats.dependencies(st)]
            earlier = [j for j, x in enumerate(spec["stages"]) if x["phase"] < st["phase"] and x["type"] != "aggregate"]
            if all(state.get(j) == DONE for j in set(deps) | set(earlier)):
                ent = np.zeros(0, dtype=np.int64) if st["type"] == "aggregate" else _entrants(w, comp, season, spec, st)
                _start_stage(w, rt, comp, season, spec, si, ent, plan)
                state[si] = int(stt.cols["state"][_stage_row(w, comp, season, si)])
                progressed = True


def unfinished_comps(w) -> set:
    stt = w.tables["stages"]
    if not stt.n:
        return set()
    return set(stt.col("comp_id")[stt.col("state") != DONE].tolist())


# ------------------------------------------------------------------------------------------------------- outcome
def final_order(w, comp_id: int, season: int) -> list:
    """[(club, standings row)] = the season's final ranking (outcome.order, champion first). Empty if nothing played."""
    spec = season_spec(w, comp_id, season)
    sd = w.tables["standings"]
    out, seen = [], set()
    for sid, a, b in spec["outcome"]["order"]:
        si = formats.stage_index(spec, sid)
        rk = ranking(w, comp_id, season, si)
        for i, (r, g, p) in enumerate(rk, 1):
            c = int(sd.cols["club_id"][r])
            if a <= i <= b and c not in seen:
                out.append((c, r)); seen.add(c)
    ch = spec["outcome"].get("champion")
    if ch and out:
        ci = formats.stage_index(spec, ch)
        if spec["stages"][ci]["type"] == "knockout":
            win = int(w.tables["stages"].cols["winner"][_stage_row(w, comp_id, season, ci)])
        else:
            rk = ranking(w, comp_id, season, ci)
            win = int(sd.cols["club_id"][rk[0][0]]) if rk else 0
        if win:
            i = next((j for j, (c, _) in enumerate(out) if c == win), None)
            if i is not None:
                out.insert(0, out.pop(i))
    return out


def zone_clubs(w, comp_id: int, season: int, z: dict, order: list | None = None) -> list:
    """Clubs selected by one zone definition (formats._check_zone), best first."""
    spec = season_spec(w, comp_id, season)
    sd = w.tables["standings"]
    if "winner_of" in z or "runner_up_of" in z:
        si = formats.stage_index(spec, z.get("winner_of") or z.get("runner_up_of"))
        r = _stage_row(w, comp_id, season, si)
        win = int(w.tables["stages"].cols["winner"][r])
        if not win:
            return []
        if "winner_of" in z:
            return [win]
        surv, last = ko_outcome(w, comp_id, season, spec, si)
        return last[:1]
    if "table" in z:
        lst = [int(sd.cols["club_id"][r]) for r, g, p in ranking(w, comp_id, season, formats.stage_index(spec, z["table"]))]
    else:
        lst = [c for c, _ in (order if order is not None else final_order(w, comp_id, season))]
    n = len(lst)
    if "pos" in z:
        a, b = z["pos"]
        return lst[a - 1:min(b, n)]
    a, b = z["from_bottom"]                                     # [1, 2] = the last two, best first
    lo, hi = max(0, n - b), n - a + 1
    return lst[lo:hi]


def record_zones(w, comp_id: int, season: int, order: list) -> dict:
    """Store the season's sporting decisions (zones of the regulation + 'champion') in the zones table."""
    spec = season_spec(w, comp_id, season)
    ch = champion(w, comp_id, season)
    zones = {"champion": [ch] if ch else []}
    for name, z in (spec.get("outcome", {}).get("zones") or {}).items():
        zones[name] = zone_clubs(w, comp_id, season, z, order)
    zt = w.tables["zones"]
    for name, clubs in zones.items():
        if clubs:
            zt.append(w.ids.allocate_many(Kind.RECORD, len(clubs)), comp_id=comp_id, season=season,
                      club_id=np.array(clubs, dtype=np.int64), rank=np.arange(1, len(clubs) + 1), zone=[name] * len(clubs))
    return zones


def season_zones(w, comp_id: int, season: int) -> dict:
    zt = w.tables["zones"]
    out: dict = {}
    if not zt.n:
        return out
    for r in np.nonzero((zt.col("comp_id") == comp_id) & (zt.col("season") == season))[0].tolist():
        out.setdefault(zt.str_cols["zone"][r], []).append(int(zt.cols["club_id"][r]))
    return out


def close_season_formats(w, comp_id: int, season: int) -> None:
    snap = w.meta.get("season_formats", {}).get(f"{comp_id}:{season}")
    if snap and "plan" in snap:
        snap.pop("plan")
