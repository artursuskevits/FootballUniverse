"""National-team competitions besides the finals tournaments (stage E6): the Nations Leagues (UEFA, Concacaf) with leagues,
groups, promotion/relegation and a finals knockout, and the FIFA World Cup inter-confederation play-offs.

Data: ``data/intl_nt_v1.json`` (``nations_leagues``, ``tournaments.WC.playoff``) with statuses and sources. What is real and
what is an engine rule is labelled there and in every edition record (``w.meta["nt"]["nl"]`` / ``["ko"]``).

Calendar: every match is on a national-team matchday of a FIFA window (``nations.window_matchdays``), so club calendars
never see these matches. A team never has two matches on one day: group matchdays skip the days a team is already booked
(qualifiers, another competition) and spill into the next window; the finals-four days of the Nations League are RESERVED
for the quarter-finalists when the quarter-finals are drawn, so qualifier groups drawn later keep them free.

Knockouts use the ordinary cup machinery for each match (``tie`` / ``leg`` rows, extra time + penalties from the
``cups`` row of type ``CUP_NT_KO`` = format snapshot); this module draws the rounds and keeps the bracket. Its cups row has
state 2 while running and 1 with the winner once decided.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

from . import cups as C
from .ids import Kind


def _st(w) -> dict:
    return w.meta.setdefault("nt", {})


def _windows_from(day: int, years: int = 3) -> list:
    from .nations import fifa_windows
    y0 = _dt.date.fromordinal(int(day)).year
    out = []
    for y in range(y0, y0 + years + 1):
        out.extend((a, b) for a, b, _ in fifa_windows(y) if a >= day)
    return out


def _window_in_month(day: int, month: int):
    """First FIFA window starting on/after ``day`` whose first day is in ``month``."""
    for a, b in _windows_from(day):
        if _dt.date.fromordinal(a).month == month:
            return a, b
    return None


def reserved(w) -> dict:
    """day -> set of teams holding a reservation (Nations League finals four)."""
    out: dict = {}
    for day, teams in _st(w).get("reserve", []):
        out.setdefault(int(day), set()).update(int(t) for t in teams)
    return out


def _busy(rt, w, day: int, teams) -> bool:
    """A team plays the day before, that day or the day after (minimum rest), or holds a reservation that day."""
    return not _free_rest(rt, w, day, teams)


def _rating(w, t: int) -> float:
    nt = w.tables["nteams"]
    return float(nt.cols["elo"][nt.row(int(t))])


# ---------------------------------------------------------------------------------------------------------- knockouts
def _ko_cup(w, comp: int, season: int) -> int:
    cu = w.tables["cups"]
    ci = C.cup_row(w, comp, season)
    if ci >= 0:
        return ci
    cu.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=season, base_day=w.calendar.today, rounds=0, cur_round=0,
              round_last=0, state=2, entrants=0, ctype=C.CUP_NT_KO, ngroups=0, **C.cfg_columns(C.NT_FINALS))
    return cu.n - 1


def _book_ties(w, rt, comp: int, season: int, rnd: int, pairs: list, days: list, neutral: bool) -> list:
    """One tie per pair (len(days) legs, the second leg reversed). Returns the tie ids."""
    mt = w.tables["matches"]
    pa = np.array(pairs, dtype=np.int64).reshape(-1, 2)
    ties = w.ids.allocate_many(Kind.RECORD, len(pa))
    legs = len(days)
    for k, d in enumerate(days):
        h, a = (pa[:, 0], pa[:, 1]) if k % 2 == 0 else (pa[:, 1], pa[:, 0])
        m0 = mt.n
        mt.append(w.ids.allocate_many(Kind.MATCH, len(pa)), comp_id=comp, season=season, round=rnd, day=int(d), home=h, away=a,
                  hg=0, ag=0, status=0, hrow=-1, arow=-1, tie=ties, leg=k + 1, legs=legs, neutral=1 if neutral else 0)
        rt.add_pending(np.arange(m0, mt.n), np.full(len(pa), int(d)))
        rt.register_ties(comp, season, rnd, ties, np.arange(m0, mt.n))
    return [int(t) for t in ties]


def _tie_rows_played(w, rt, ties: list) -> bool:
    mt = w.tables["matches"]
    rows = [r for t in ties for r in rt.tie_rows.get(int(t), [])]
    return bool(rows) and bool((mt.col("status")[np.array(rows)] == 1).all())


def _free_rest(rt, w, d: int, teams) -> bool:
    """No team has a match the day before, that day or the day after, and none holds a reservation on that day."""
    res = reserved(w).get(int(d), set())
    for t in teams:
        t = int(t)
        if t in res or any(t in rt.busy.get(x, ()) for x in (d - 1, d, d + 1)):
            return False
    return True


def window_days(rt, w, teams, start: int, n: int, gap: int = 3, month=None, max_windows: int = 10) -> list:
    """``n`` days (``gap`` apart) inside ONE FIFA window on/after ``start`` (the first window in ``month`` if given), free for
    every team with a rest day on both sides: matchdays first, then the other window days; the next window if this one
    is full. Never a day outside a window (club calendars stay untouched), never a double booking."""
    from .nations import window_matchdays
    wins = _windows_from(int(start) - 16)
    wins = [(a, b) for a, b in wins if b >= start]
    if month is not None:
        k = next((i for i, (a, _b) in enumerate(wins) if _dt.date.fromordinal(a).month == int(month)), 0)
        wins = wins[k:]
    for a, b in wins[:max_windows]:
        mds = window_matchdays(a, b)
        cands = sorted((d for d in range(max(a, int(start)), b + 1)), key=lambda d: (d not in mds, d))
        chosen = []
        for _ in range(n):
            prev = chosen[-1] if chosen else -10 ** 9
            d = next((d for d in cands if d >= prev + gap and _free_rest(rt, w, d, teams)), None)
            if d is None:
                break
            chosen.append(int(d))
        if len(chosen) == n:
            return chosen
    raise RuntimeError(f"no free FIFA window days for national teams {sorted(int(t) for t in teams)} from {start}")


def reserve(w, teams, days) -> None:
    _st(w).setdefault("reserve", []).extend([[int(d), [int(t) for t in teams]] for d in days])


# ----------------------------------------------------------------------------------------------------- Nations Leagues
def nl_specs() -> dict:
    from .nations import nt_data
    return nt_data()["nations_leagues"]


def _nl_key(key: str, E: int) -> str:
    return f"{key}:{E}"


def _composition(w, key: str, spec: dict, E: int, conf: int) -> tuple:
    """{league letter: [teams]} from the previous edition's promotion/relegation, else by rating (ESTIMATED)."""
    from .nations import _active_teams
    active = _active_teams(w, conf)
    letters = [L for L, _n, _g in spec["leagues"]]
    prev = _st(w).get("nl", {}).get(_nl_key(key, E - spec["cycle"][0]))
    if prev and prev.get("next"):
        comp = {L: [t for t in prev["next"].get(L, []) if t in set(active)] for L in letters}
        placed = {t for v in comp.values() for t in v}
        comp[letters[-1]].extend(sorted((t for t in active if t not in placed), key=lambda t: -_rating(w, t)))
        return comp, "promotion and relegation of the simulated previous edition"
    order = sorted(active, key=lambda t: (-_rating(w, t), t))
    comp, p = {}, 0
    for i, (L, n, _g) in enumerate(spec["leagues"]):
        take = len(order) - p if i == len(letters) - 1 else min(int(n), len(order) - p)
        comp[L] = order[p:p + take]
        p += take
    return comp, spec.get("first_edition_rule", "ESTIMATED: by rating")


def _draw_groups(w, teams: list, gsize: int) -> list:
    n = len(teams)
    if n < 2:
        return []
    g = max(1, int(round(n / gsize)))
    while g > 1 and n / g < 3:
        g -= 1
    order = sorted(teams, key=lambda t: (-_rating(w, t), t))
    groups = [[] for _ in range(g)]
    rng = w.rng.get("nations")
    for p0 in range(0, n, g):
        chunk = order[p0:p0 + g]
        for t, k in zip(chunk, rng.permutation(g)[:len(chunk)].tolist()):
            groups[k].append(int(t))
    return [x for x in groups if len(x) >= 2]


def start_nations_league(w, rt, key: str, E: int) -> None:
    from .competitions import league_rounds
    from .nations import _confed_ids, ensure_comp, window_matchdays, matchdays
    spec = nl_specs()[key]
    conf = _confed_ids(w).get(spec["confed"])
    if conf is None:
        return
    st_nl = _st(w).setdefault("nl", {})
    k = _nl_key(key, E)
    if k in st_nl:
        return
    comp_of, basis = _composition(w, key, spec, E, conf)
    ed = (spec.get("editions") or {}).get(str(E), {})
    rec = {"key": key, "season": E, "name": spec["name"], "status": ed.get("status", "SYNTHETIC"), "note": ed.get("note", ""),
           "composition_basis": basis, "leagues": {}, "phase": "groups", "next": {}, "order": [], "ko": None}
    st, mt = w.tables["standings"], w.tables["matches"]
    double = spec.get("group_rounds") == "double"
    months = set(spec.get("group_windows", []))
    today = w.calendar.today
    mds = [d for a, b in _windows_from(today) if _dt.date.fromordinal(a).year == E and _dt.date.fromordinal(a).month in months
           for d in window_matchdays(a, b)]
    mds = sorted(set(mds + [d for d in matchdays(today) if d > (max(mds) if mds else today)]))
    for L, _n, gsize in spec["leagues"]:
        teams = comp_of.get(L, [])
        groups = _draw_groups(w, teams, int(gsize))
        if not groups:
            continue
        comp = ensure_comp(w, f"{spec['name']} {L}", conf, 2)
        rec["leagues"][L] = {"comp": comp, "groups": groups}
        for gi, mem in enumerate(groups):
            mem_a = np.array(mem, dtype=np.int64)
            base = st.n
            st.append(w.ids.allocate_many(Kind.RECORD, len(mem)), comp_id=comp, season=E, club_id=mem_a, grp=gi + 1)
            p = 0
            for r, pairs in enumerate(league_rounds(len(mem), double)):
                while p < len(mds) and _busy(rt, w, mds[p], mem):
                    p += 1
                if p >= len(mds):
                    break
                day = mds[p]
                p += 1
                m0 = mt.n
                mt.append(w.ids.allocate_many(Kind.MATCH, len(pairs)), comp_id=comp, season=E, round=r + 1, day=day,
                          home=mem_a[pairs[:, 0]], away=mem_a[pairs[:, 1]], hg=0, ag=0, status=0, hrow=base + pairs[:, 0],
                          arow=base + pairs[:, 1])
                rt.add_pending(np.arange(m0, mt.n), np.full(len(pairs), day))
    st_nl[k] = rec
    w.log_event("NationsLeagueStarted", {"key": key, "season": E, "leagues": {L: len(v["groups"]) for L, v in rec["leagues"].items()},
                                         "teams": int(sum(len(g) for v in rec["leagues"].values() for g in v["groups"])),
                                         "status": rec["status"], "composition": basis})


def _group_tables(w, comp: int, E: int) -> list:
    """[[team, ...] by position] per group."""
    sd = w.tables["standings"]
    rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == E))[0]
    out = []
    for gno in sorted(set(sd.cols["grp"][rows].tolist())):
        r = rows[sd.cols["grp"][rows] == gno]
        gd = sd.cols["gf"][r].astype(np.int64) - sd.cols["ga"][r]
        o = np.lexsort((sd.cols["club_id"][r], -sd.cols["gf"][r], -gd, -sd.cols["pts"][r]))
        out.append([(int(sd.cols["club_id"][i]), int(sd.cols["pts"][i]), int(gd[j]), max(1, int(sd.cols["played"][i])))
                    for j, i in zip(o.tolist(), r[o].tolist())])
    return out


def _groups_done(w, rec: dict) -> bool:
    mt = w.tables["matches"]
    comps = [v["comp"] for v in rec["leagues"].values()]
    m = np.isin(mt.col("comp_id"), comps) & (mt.col("season") == rec["season"]) & (mt.col("tie") == 0)
    return bool(m.any()) and bool((mt.col("status")[m] == 1).all())


def _finish_groups(w, rt, k: str, rec: dict) -> None:
    spec = nl_specs()[rec["key"]]
    letters = [L for L, _n, _g in spec["leagues"] if L in rec["leagues"]]
    tables = {L: _group_tables(w, rec["leagues"][L]["comp"], rec["season"]) for L in letters}
    nxt = {L: [t for g in tables[L] for t, *_ in g] for L in letters}
    up, down = [], []
    form = lambda row: (-row[1] / row[3], -row[2] / row[3], row[0])    # noqa: E731  points and goal difference per match
    for hi, lo in zip(letters, letters[1:]):
        # as many go down as come up, so league sizes are kept when the two leagues have different group counts
        # (UEFA C has four groups, D two): the best group winners go up, the worst last places go down
        k_move = min(len(tables[hi]), len(tables[lo]))
        for row in sorted((g[0] for g in tables[lo]), key=form)[:k_move]:
            nxt[lo].remove(row[0]); nxt[hi].append(row[0]); up.append(row[0])
        for row in sorted((g[-1] for g in tables[hi]), key=form, reverse=True)[:k_move]:
            nxt[hi].remove(row[0]); nxt[lo].append(row[0]); down.append(row[0])
    rec["next"], rec["promoted"], rec["relegated"] = nxt, up, down
    order = []
    for L in letters:                                              # final order: league by league, by group position then form
        rows = sorted(((pos, -p / pl, -gd / pl, t) for g in tables[L] for pos, (t, p, gd, pl) in enumerate(g)))
        order.extend(t for *_x, t in rows)
    rec["order"] = order
    rec["phase"] = "finals"
    # finals: the best of league A (top two per group)
    A = letters[0]
    cand = sorted(((pos, -p / pl, -gd / pl, t, gi) for gi, g in enumerate(tables[A]) for pos, (t, p, gd, pl) in enumerate(g) if pos < 2))
    k_n = 8 if len(cand) >= 8 else (4 if len(cand) >= 4 else 0)
    w.log_event("NationsLeagueGroupsFinished", {"key": rec["key"], "season": rec["season"], "promoted": up, "relegated": down,
                                                "finalists": k_n})
    if not k_n:
        rec["winner"] = order[0] if order else 0
        rec["phase"] = "done"
        return
    seeds = [c[3] for c in cand[:k_n]]
    grp = {c[3]: c[4] for c in cand[:k_n]}
    comp = rec["leagues"][A]["comp"]
    fin = spec["finals"]
    ci = _ko_cup(w, comp, rec["season"])
    w.tables["cups"].cols["entrants"][ci] = k_n
    ko = {"comp": comp, "ci": ci, "seeds": seeds, "rounds": []}
    rec["ko"] = ko
    today = w.calendar.today
    if k_n == 8:
        pairs = []
        top, bot = seeds[:4], seeds[4:][::-1]
        for i in range(4):                                         # 1v8, 2v7, ...; a same-group pair swaps with the next
            if grp[top[i]] == grp[bot[i]] and i + 1 < 4:
                bot[i], bot[i + 1] = bot[i + 1], bot[i]
            pairs.append([bot[i], top[i]])                         # the better team plays the second leg at home
        from .nations import window_matchdays
        ties, days = [], []
        for pr in pairs:
            d1, d2 = window_days(rt, w, pr, today + 1, 2, month=int(fin["qf_month"]))
            ties += _book_ties(w, rt, comp, rec["season"], 1, [pr], [d1, d2], False)
            days.append((d1, d2))
        ko["rounds"].append({"name": "Quarter-finals", "ties": ties, "pairs": pairs})
        ff = _window_in_month(max(max(d) for d in days) + 1, int(fin["final_four_month"]))
        if ff:                                                     # reserve the finals-four days for every quarter-finalist
            fd = window_matchdays(*ff)[:2]
            reserve(w, seeds, fd)
            ko["ff_days"] = [int(d) for d in fd]
        _set_round(w, ci, 1, max(max(d) for d in days))
    else:
        _final_four(w, rt, rec, seeds, today)


def _set_round(w, ci: int, rnd: int, last: int) -> None:
    cu = w.tables["cups"]
    cu.cols["cur_round"][ci], cu.cols["round_last"][ci], cu.cols["rounds"][ci] = rnd, int(last), max(int(cu.cols["rounds"][ci]), rnd)


def _final_four(w, rt, rec: dict, four: list, today: int) -> None:
    from .nations import window_matchdays
    ko = rec["ko"]
    spec = nl_specs()[rec["key"]]
    _release(w, four)                                              # their own reservation; the days must still be free
    if ko.get("ff_days"):
        fd = window_days(rt, w, four, max(today + 1, ko["ff_days"][0]), 2)
    else:
        fd = window_days(rt, w, four, today + 1, 2, month=int(spec["finals"]["final_four_month"]))
    if ko.get("ff_days") and fd[0] != ko["ff_days"][0]:
        w.log_event("NationsLeagueFinalsMoved", {"key": rec["key"], "season": rec["season"], "planned": ko["ff_days"], "days": fd,
                                                 "reason": "a finalist was booked on the planned day (calendar priority)"})
    four = sorted(four, key=lambda t: (-_rating(w, t), t))
    pairs = [[four[0], four[3]], [four[1], four[2]]]
    ties = _book_ties(w, rt, ko["comp"], rec["season"], len(ko["rounds"]) + 1, pairs, [fd[0]], True)
    ko["rounds"].append({"name": "Semi-finals", "ties": ties, "pairs": pairs})
    ko["final_day"] = int(fd[1]) if len(fd) > 1 else int(fd[0]) + 3
    _set_round(w, ko["ci"], len(ko["rounds"]), fd[0])


def _release(w, teams: list) -> None:
    res = _st(w).get("reserve", [])
    drop = {int(t) for t in teams}
    _st(w)["reserve"] = [[d, [t for t in ts if t not in drop]] for d, ts in res if [t for t in ts if t not in drop]]


def _advance_nl(w, rt, rec: dict) -> None:
    from . import cups as Cm
    ko = rec["ko"]
    cur = ko["rounds"][-1]
    if not _tie_rows_played(w, rt, cur["ties"]):
        return
    res = [Cm.tie_result(w, rt, t) for t in cur["ties"]]
    cur["winners"] = [r[0] for r in res]
    cur["losers"] = [r[1] for r in res]
    cur["decided_by"] = [r[4] for r in res]
    if cur["name"] == "Quarter-finals":
        _release(w, cur["losers"])
        _final_four(w, rt, rec, cur["winners"], w.calendar.today)
    elif cur["name"] == "Semi-finals":
        _release(w, cur["winners"] + cur["losers"])
        d = window_days(rt, w, cur["winners"] + cur["losers"], max(ko["final_day"], w.calendar.today + 1), 1, gap=2)[0]
        t1 = _book_ties(w, rt, ko["comp"], rec["season"], len(ko["rounds"]) + 1, [cur["losers"]], [d], True)
        t2 = _book_ties(w, rt, ko["comp"], rec["season"], len(ko["rounds"]) + 2, [cur["winners"]], [d], True)
        ko["rounds"].append({"name": "Third place", "ties": t1, "pairs": [cur["losers"]]})
        ko["rounds"].append({"name": "Final", "ties": t2, "pairs": [cur["winners"]]})
        _set_round(w, ko["ci"], len(ko["rounds"]), d)
    elif cur["name"] == "Final":
        third = ko["rounds"][-2]
        if not _tie_rows_played(w, rt, third["ties"]):
            return
        r3 = Cm.tie_result(w, rt, third["ties"][0])
        third["winners"], third["losers"], third["decided_by"] = [r3[0]], [r3[1]], [r3[4]]
        win, run = cur["winners"][0], cur["losers"][0]
        top = [win, run, r3[0], r3[1]]
        qf = ko["rounds"][0]
        qf_out = sorted(qf.get("losers", []), key=lambda t: (-_rating(w, t), t)) if qf["name"] == "Quarter-finals" else []
        rest = [t for t in rec["order"] if t not in set(top) | set(qf_out)]
        rec["order"] = top + qf_out + rest
        rec["winner"] = win
        rec["phase"] = "done"
        cu = w.tables["cups"]
        cu.cols["state"][ko["ci"]], cu.cols["winner"][ko["ci"]], cu.cols["runner"][ko["ci"]] = 1, win, run
        w.tables["season_results"].append(w.ids.allocate_many(Kind.RECORD, 2), comp_id=ko["comp"], season=rec["season"],
                                          club_id=np.array([win, run]), pos=np.array([1, 2]), pts=0, gf=0, ga=0, move=0)
        _st(w).setdefault("history", {}).setdefault(rec["key"], []).append([rec["season"], win, run])
        w.log_event("NationsLeagueWon", {"key": rec["key"], "season": rec["season"], "winner": win, "runner_up": run,
                                         "decided_by": cur["decided_by"][0]})


def final_order(w, tournament_key: str, E: int) -> list:
    """Teams of the latest Nations League feeding ``tournament_key`` (Gold Cup), in its final order (finals first)."""
    best = None
    for k, rec in _st(w).get("nl", {}).items():
        if nl_specs().get(rec["key"], {}).get("feeds") == tournament_key and rec["season"] < E and rec.get("order"):
            if best is None or rec["season"] > best["season"]:
                best = rec
    return list(best["order"]) if best else []


# ------------------------------------------------------------------------------------- World Cup inter-confederation play-offs
def _start_playoff(w, rt, comp_wc: int, E: int, win: tuple) -> None:
    from .nations import VIA_PLAYOFF_ENTRY, ensure_comp, nt_data
    nq = w.tables["nt_qual"]
    m = (nq.col("comp_id") == comp_wc) & (nq.col("season") == E) & (nq.col("via") == VIA_PLAYOFF_ENTRY)
    ents = sorted({int(t) for t in nq.cols["team_id"][np.nonzero(m)[0]].tolist()}, key=lambda t: (-_rating(w, t), t))
    po = nt_data()["tournaments"]["WC"]["playoff"]
    rec = {"season": E, "wc": comp_wc, "entrants": ents, "status": po["status"], "rounds": [], "winners": [], "phase": "running"}
    _st(w).setdefault("playoffs", {})[f"{comp_wc}:{E}"] = rec
    berths = int(po["berths"])
    paths = [[] for _ in range(berths)]
    for i, t in enumerate(ents):                                    # snake: path seeds first, then the semi-finalists
        paths[i % berths if (i // berths) % 2 == 0 else berths - 1 - i % berths].append(t)
    rec["paths"] = paths
    comp = ensure_comp(w, po["name"], 0, 2)
    rec["comp"] = comp
    ci = _ko_cup(w, comp, E)
    w.tables["cups"].cols["entrants"][ci] = len(ents)
    rec["ci"] = ci
    _release(w, ents)                                              # reserved when the entrants were known
    semis = [[pth[-1], pth[-2]] for pth in paths if len(pth) >= 3]
    if semis:
        ties, last = [], 0
        for pr in semis:
            d = window_days(rt, w, pr, win[0], 1)[0]
            ties += _book_ties(w, rt, comp, E, 1, [pr], [d], True)
            last = max(last, d)
        rec["rounds"].append({"name": "Path semi-finals", "ties": ties, "pairs": semis})
        _set_round(w, ci, 1, last)
    else:
        _playoff_finals(w, rt, rec)
    w.log_event("PlayoffStarted", {"comp_id": comp, "season": E, "entrants": ents, "paths": paths, "status": po["status"]})


def reserve_playoff(w, wc_comp: int, E: int, teams: list) -> None:
    """Called when a confederation's World Cup qualifiers send teams to the play-offs: the March window of the World Cup year
    is reserved for them, so no competition booked later takes those days."""
    from .nations import window_matchdays
    win = _window_in_month(_dt.date(E, 1, 1).toordinal(), 3)
    if win and teams:
        reserve(w, teams, window_matchdays(*win))


def _playoff_finals(w, rt, rec: dict) -> None:
    won = {t for r in rec["rounds"] for t in r.get("winners", [])}
    pairs, direct = [], []
    for pth in rec["paths"]:
        alive = [t for t in pth[:1]] + [t for t in pth[1:] if t in won or len(pth) == 2]
        if len(pth) == 1:
            direct.append(pth[0])
        elif len(alive) >= 2:
            pairs.append(alive[:2])
    if direct:
        _qualify(w, rec, direct)
    if pairs:
        ties, last = [], 0
        for pr in pairs:
            d = window_days(rt, w, pr, w.calendar.today + 1, 1)[0]
            ties += _book_ties(w, rt, rec["comp"], rec["season"], len(rec["rounds"]) + 1, [pr], [d], True)
            last = max(last, d)
        rec["rounds"].append({"name": "Path finals", "ties": ties, "pairs": pairs})
        _set_round(w, rec["ci"], len(rec["rounds"]), last)
    else:
        _close_playoff(w, rec)


def _qualify(w, rec: dict, teams: list) -> None:
    from .nations import VIA_PLAYOFF_WIN
    if teams:
        w.tables["nt_qual"].append(w.ids.allocate_many(Kind.RECORD, len(teams)), comp_id=rec["wc"], season=rec["season"],
                                   team_id=np.array(teams, dtype=np.int64), via=VIA_PLAYOFF_WIN)
        rec["winners"].extend(int(t) for t in teams)


def _close_playoff(w, rec: dict) -> None:
    cu = w.tables["cups"]
    ws = rec["winners"] + [0, 0]
    rec["phase"] = "done"
    if ws[0]:
        cu.cols["state"][rec["ci"]], cu.cols["winner"][rec["ci"]], cu.cols["runner"][rec["ci"]] = 1, ws[0], ws[1]
    w.log_event("PlayoffFinished", {"comp_id": rec["comp"], "season": rec["season"], "qualified": rec["winners"],
                                    "note": "two berths: 'winner' and 'runner' of the cups row are the two path winners"})


def _advance_playoff(w, rt, rec: dict) -> None:
    from . import cups as Cm
    cur = rec["rounds"][-1]
    if not _tie_rows_played(w, rt, cur["ties"]):
        return
    res = [Cm.tie_result(w, rt, t) for t in cur["ties"]]
    cur["winners"], cur["losers"], cur["decided_by"] = [r[0] for r in res], [r[1] for r in res], [r[4] for r in res]
    if cur["name"] == "Path semi-finals":
        _playoff_finals(w, rt, rec)
    else:
        _qualify(w, rec, cur["winners"])
        _close_playoff(w, rec)


# ------------------------------------------------------------------------------------------------------------- daily
def daily(w, rt) -> None:
    from .nations import window_of, edition_meta
    today = int(w.calendar.today)
    d = _dt.date.fromordinal(today)
    win = window_of(today)
    st = _st(w)
    if win is not None:
        for key, spec in nl_specs().items():                      # a Nations League edition opens with its first group window
            mod, rem = spec["cycle"]
            if d.year % mod == rem and d.month == min(spec["group_windows"]):
                start_nations_league(w, rt, key, d.year)
        if d.month == 3:                                           # World Cup inter-confederation play-offs
            ed = w.tables["nt_edition"]
            for i in np.nonzero((ed.col("etype") == 0) & (ed.col("season") == d.year))[0].tolist():
                comp = int(ed.cols["comp_id"][i])
                if edition_meta(w, comp, d.year).get("key") == "WC" and f"{comp}:{d.year}" not in st.get("playoffs", {}):
                    _start_playoff(w, rt, comp, d.year, win)
    for k, rec in list(st.get("nl", {}).items()):
        if rec["phase"] == "groups" and _groups_done(w, rec):
            _finish_groups(w, rt, k, rec)
        elif rec["phase"] == "finals" and rec.get("ko"):
            _advance_nl(w, rt, rec)
    for rec in st.get("playoffs", {}).values():
        if rec["phase"] == "running" and rec["rounds"]:
            _advance_playoff(w, rt, rec)
    if st.get("reserve"):
        st["reserve"] = [x for x in st["reserve"] if int(x[0]) >= today]
