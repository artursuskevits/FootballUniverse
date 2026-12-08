"""Youth and reserve competitions. Every format, age category and over-age allowance here is SYNTHETIC (game rules, not
real regulations).

An organisation enters its youth competition with a TEAM row (``clubs.borrowed`` = 1 when it was created for the entry and
owns no players). Its squad for a match is borrowed from the organisation: nobody is copied and nobody changes club, so
minutes, injuries, fatigue, bans and development are those of one person. Real youth teams that own players (imported
data) keep them and may also borrow. Senior matches of a day are played first; nobody plays twice on one day.
"""
from __future__ import annotations

import numpy as np

from . import academy, cups, orgs
from .calendar import day_to_date, ymd_to_day
from .formats import league_rounds
from .ids import Kind
from .state import World

KIND_YOUTH, KIND_RESERVE = 8, 9
CUP_TIER = 8
ORIGIN = "SYNTHETIC youth/reserve format (not a real regulation)"
# association code -> (age limit at season start, over-age players allowed on the sheet)
CATEGORIES = {"ENG": (21, 3), "NED": (21, 3), "ITA": (20, 4), "GER": (19, 2), "ESP": (19, 2), "FRA": (19, 3), "USA": (19, 1)}
DEFAULT_CATEGORY = (19, 3)
OVERAGE_SPAN = 3            # an over-age player is at most this many years above the limit
CORE = 16                   # the best players of a first team do not play youth football
MIN_POOL, MAX_GROUP = 12, 20
_TYPE_OF_LIMIT = {19: 5, 20: 4, 21: 4}
_YOUTH_TYPES = (3, 4, 5, 6, 7)


def category(w, assoc_row: int) -> tuple:
    return CATEGORIES.get(w.tables["assocs"].str_cols["code"][assoc_row], DEFAULT_CATEGORY)


def _comp(w, assoc_id: int, kind: int, tier: int, name: str) -> int:
    ct, at = w.tables["comps"], w.tables["assocs"]
    sel = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == kind) & (ct.col("tier") == tier))[0]
    if len(sel):
        return int(ct.id[sel[0]])
    ar = at.row(assoc_id)
    cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
    ct.append(np.array([cid]), assoc_id=assoc_id, confed_id=int(at.cols["confed_id"][ar]), tier=tier, kind=kind,
              strength=float(at.cols["strength"][ar]) * 0.5, name=[f"{at.str_cols['name'][ar]} {name}"])
    return cid


def _org_squads(w) -> dict:
    return academy._club_players(w)[1]


def _entrants(w, assoc_row: int, limit: int) -> list:
    """Team ids of the youth competition: top-flight organisations, second-tier ones with a real academy, and any youth team
    that already has a squad of its own."""
    cl, comps, at = w.tables["clubs"], w.tables["comps"], w.tables["assocs"]
    aid = int(at.id[assoc_row])
    here = np.nonzero((cl.col("assoc_id") == aid) & (cl.col("alive") == 1))[0].tolist()
    squads = _org_squads(w)
    youth_team: dict = {}                                       # org -> existing youth team (the strongest category first)
    for r in sorted(here, key=lambda r: (int(cl.cols["borrowed"][r]), int(cl.cols["team_type"][r]), int(cl.id[r]))):
        t, org = int(cl.cols["team_type"][r]), int(cl.cols["org_id"][r])
        tid = int(cl.id[r])
        if t in _YOUTH_TYPES and org and not cl.cols["comp_id"][r] and (cl.cols["borrowed"][r] or len(squads.get(tid, ())) >= 11):
            youth_team.setdefault(org, tid)
    out = []
    for r in here:
        if cl.cols["team_type"][r] != orgs.FIRST or not cl.cols["comp_id"][r]:
            continue
        tid = int(cl.id[r])
        tier = int(comps.cols["tier"][comps.row(int(cl.cols["comp_id"][r]))])
        if tid in youth_team or tier == 1 or (tier == 2 and cl.cols["youth_facilities"][r] >= 11):
            if tid not in youth_team:
                new = orgs.add_team(w, tid, _TYPE_OF_LIMIT.get(limit, 5), name=f"{cl.str_cols['name'][r]} U{limit}")
                cl.cols["borrowed"][cl.row(new)] = 1
                youth_team[tid] = new
            out.append(youth_team[tid])
    return out


def _fill_pools(w, rt, teams: list, assoc_row: int) -> None:
    """The academy raises what an organisation lacks to field a youth side."""
    cl, pt = w.tables["clubs"], w.tables["persons"]
    rt.refresh()
    for t in teams:
        compose(rt, t)
        have = rt.grp.get(t, np.zeros(0, dtype=np.int64))
        keepers = int((pt.cols["position"][have] == 0).sum()) if len(have) else 0
        short = max(MIN_POOL - len(have), 2 - keepers)
        if short <= 0:
            continue
        org = orgs.org_of(w, t)
        ids = academy.youth_intake(w, cl.row(org), assoc_row, short, ages=(15, 17), have=have)
        rows = np.array([pt.row(int(i)) for i in ids], dtype=np.int64)
        pt.cols["squad"][rows] = 1
        pt.cols["position"][rows[:max(0, 2 - keepers)]] = 0
        _register(w, rt, org, rows)


def _schedule(w, rt, comp: int, season: int, teams: list, first: int, last: int) -> int:
    """Weekly rounds on one weekday; double round robin when it fits the window, otherwise single."""
    first += (-day_to_date(first).weekday()) % 7                          # Monday
    closed = rt.blocker(teams)                     # no youth football in international windows or finals blocks
    days = [d for d in range(first, last + 1, 7) if not closed(d)]
    slots = len(days)
    n = len(teams)
    rounds = league_rounds(n, double=True)
    if len(rounds) > slots:
        rounds = league_rounds(n, double=False)
    rounds = rounds[:slots]
    if not rounds:
        return 0
    sd, mt = w.tables["standings"], w.tables["matches"]
    order = w.rng.get("youth").permutation(n)
    ids = np.array(teams, dtype=np.int64)[order]
    base = sd.n
    sd.append(w.ids.allocate_many(Kind.RECORD, n), comp_id=comp, season=season, club_id=ids)
    end = first
    for k, pairs in enumerate(rounds):
        if not len(pairs):
            continue
        day = days[k]
        m0, m = mt.n, len(pairs)
        mt.append(w.ids.allocate_many(Kind.MATCH, m), comp_id=comp, season=season, round=k + 1, day=np.full(m, day),
                  home=ids[pairs[:, 0]], away=ids[pairs[:, 1]], hg=0, ag=0, status=0, hrow=base + pairs[:, 0],
                  arow=base + pairs[:, 1])
        rt.add_pending(np.arange(m0, mt.n), np.full(m, day))
        end = day
    return end


def _cup(w, rt, assoc_id: int, season: int, teams: list, base: int, limit: int) -> int:
    fmt = cups.KnockoutFormat("Youth cup", two_leg_semis=False, round_gap=21, origin=ORIGIN)
    comp = cups.ensure_comp(w, assoc_id, CUP_TIER, f"U{limit} Cup")
    rounds = cups.n_rounds(len(teams))
    ent = np.array(teams, dtype=np.int64)
    pairs, byes = cups.draw_round(w.rng.get("youth"), ent, np.zeros(len(ent), dtype=np.int64), True, 1 << rounds)
    last = base
    if len(pairs):
        last = cups._append_matches(w, rt, comp, season, 1, [base], pairs, 1, False)
    w.tables["cups"].append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=season, base_day=base, rounds=rounds,
                            cur_round=1, round_last=last, state=0, entrants=len(ent), ctype=cups.CUP_NATIONAL,
                            **cups.cfg_columns(fmt))
    if len(byes):
        w.tables["cup_byes"].append(w.ids.allocate_many(Kind.RECORD, len(byes)), comp_id=comp, season=season, club_id=byes)
    return base + fmt.round_gap * (rounds - 1)


def _reserve_teams(w, aid: int) -> list:
    """Reserve and B teams outside the main pyramid that own a squad."""
    cl = w.tables["clubs"]
    squads = _org_squads(w)
    sel = ((cl.col("assoc_id") == aid) & (cl.col("alive") == 1) & (cl.col("comp_id") == 0) & np.isin(cl.col("team_type"), (1, 2)))
    return [int(t) for t in cl.ids()[sel].tolist() if len(squads.get(int(t), ())) >= 11]


def start_season(w: World, rt, assoc_row: int, season: int, start: int, window_end: int) -> int:
    """Draw the association's youth league(s), youth cup and reserve league. Returns the last scheduled day (0: none)."""
    if w.meta.get("youth") is False:
        return 0
    at, cl = w.tables["assocs"], w.tables["clubs"]
    aid = int(at.id[assoc_row])
    limit, over = category(w, assoc_row)
    academy.ensure_clubs(w)
    teams = _entrants(w, assoc_row, limit)
    last = 0
    if len(teams) >= 4:
        # ages are measured on 1 January of the season year: one reference for the whole season
        w.meta.setdefault("youth_ref", {})[str(season)] = int(ymd_to_day(season, 1, 1))
        w.meta.setdefault("youth_teams", {}).update({str(t): [limit, over, season] for t in teams})
        w.version += 1
        _fill_pools(w, rt, teams, assoc_row)
        ordered = sorted(teams, key=lambda t: (int(cl.cols["region"][cl.row(t)]), t))
        ngroups = (len(ordered) + MAX_GROUP - 1) // MAX_GROUP
        for g, chunk in enumerate(np.array_split(np.array(ordered), ngroups)):
            suffix = f"U{limit} League" if ngroups == 1 else f"U{limit} League, group {g + 1}"
            comp = _comp(w, aid, KIND_YOUTH, g + 1, suffix)
            last = max(last, _schedule(w, rt, comp, season, chunk.tolist(), start + 14, window_end))
        if window_end - start >= 160:
            last = max(last, _cup(w, rt, aid, season, teams, start + 30, limit))
        w.log_event("YouthSeasonStarted", {"assoc_id": aid, "season": season, "teams": len(teams), "age_limit": limit,
                                           "over_age": over, "format_origin": ORIGIN})
    reserves = _reserve_teams(w, aid)
    if len(reserves) >= 4:
        comp = _comp(w, aid, KIND_RESERVE, 1, "Reserve League")
        last = max(last, _schedule(w, rt, comp, season, reserves, start + 14, window_end))
    return last


def close_season(w: World, assoc_id: int, season: int) -> None:
    ct, sd, sr = w.tables["comps"], w.tables["standings"], w.tables["season_results"]
    comps = ct.ids()[(ct.col("assoc_id") == assoc_id) & np.isin(ct.col("kind"), (KIND_YOUTH, KIND_RESERVE))]
    champions = {}
    for comp in comps.tolist():
        rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == season))[0]
        if not len(rows):
            continue
        gf, ga = sd.col("gf")[rows].astype(int), sd.col("ga")[rows].astype(int)
        order = rows[np.lexsort((sd.col("club_id")[rows], -gf, -(gf - ga), -sd.col("pts")[rows].astype(int)))]
        k = len(order)
        sr.append(w.ids.allocate_many(Kind.RECORD, k), comp_id=comp, season=season, club_id=sd.col("club_id")[order],
                  pos=np.arange(1, k + 1), pts=sd.col("pts")[order], gf=sd.col("gf")[order], ga=sd.col("ga")[order], move=0)
        champions[int(comp)] = int(sd.col("club_id")[order[0]])
    if champions:
        w.log_event("YouthSeasonEnded", {"assoc_id": int(assoc_id), "season": int(season), "champions": champions})


def overlay_squads(rt) -> None:
    """Called when the squads are rebuilt: remember what youth teams own themselves. Borrowed squads are composed only
    for the teams that need one (``compose``), never for the whole world."""
    rt.youth_own = {int(t): rt.grp[int(t)] for t in rt.w.meta.get("youth_teams", {}) if int(t) in rt.grp}


def compose(rt, team: int) -> None:
    """``rt.grp[team]`` = its own players plus the eligible ones of the organisation (derived, nothing is stored)."""
    w = rt.w
    entry = w.meta.get("youth_teams", {}).get(str(team))
    if entry is None:
        return
    limit, over, season = entry
    cl, pt = w.tables["clubs"], w.tables["persons"]
    none = np.zeros(0, dtype=np.int64)
    org = int(cl.cols["org_id"][cl.row(team)])
    senior = rt.grp.get(org, none)
    if len(senior):
        senior = senior[np.argsort(-pt.cols["ability"][senior], kind="stable")]
        age = (w.meta["youth_ref"][str(season)] - pt.cols["birth_day"][senior]) / 365.25
        core = np.arange(len(senior)) < CORE
        young = senior[(age < limit + 0.5) & (~core | (pt.cols["squad"][senior] == 1))]
        old = senior[(age >= limit + 0.5) & (age < limit + OVERAGE_SPAN) & ~core][:over]
        rt.grp[team] = np.concatenate([rt.youth_own.get(team, none), young, old])
    if org in rt.mgr:
        rt.mgr[team] = rt.mgr[org]


def _register(w, rt, team: int, rows: np.ndarray) -> None:
    """Add new academy players to the squad caches in place (the same order a rebuild would give: by row)."""
    rt.grp[team] = np.concatenate([rt.grp.get(team, np.zeros(0, dtype=np.int64)), rows])
    w.version += 1
    rt.version = w.version


def is_youth_match(w, comp_ids: np.ndarray) -> np.ndarray:
    """Matches of youth/reserve leagues and youth cups."""
    ct = w.tables["comps"]
    out = np.zeros(len(comp_ids), dtype=bool)
    for c in np.unique(comp_ids).tolist():
        r = ct.row(int(c))
        k = int(ct.cols["kind"][r])
        if k in (KIND_YOUTH, KIND_RESERVE) or (k == cups.KIND_CUP and int(ct.cols["tier"][r]) == CUP_TIER):
            out[comp_ids == c] = True
    return out


def _available(w, rt, team: int, comp: int) -> np.ndarray:
    pt = w.tables["persons"]
    g = rt.grp.get(team, np.zeros(0, dtype=np.int64))
    if not len(g):
        return g
    out = (pt.cols["fit_day"][g] == w.calendar.today) | ((pt.cols["ban"][g] > 0) & (pt.cols["ban_comp"][g] == comp))
    return g[~out]


def ensure_fieldable(w, rt, teams: np.ndarray, comps: np.ndarray) -> None:
    """Before youth matches: compose the borrowed squads; a side that cannot put out eleven (departures, bans, players used
    by the senior side today) is completed by its academy."""
    entries = w.meta.get("youth_teams", {})
    cl, at, pt = w.tables["clubs"], w.tables["assocs"], w.tables["persons"]
    for t, comp in zip(teams.tolist(), comps.tolist()):
        compose(rt, int(t))
        have = _available(w, rt, int(t), int(comp))
        short = 11 - len(have)
        if short <= 0:
            continue
        r = cl.row(int(t))
        org = orgs.org_of(w, int(t))
        ids = academy.youth_intake(w, cl.row(org), at.row(int(cl.cols["assoc_id"][r])), short, ages=(15, 17), have=have)
        rows = np.array([pt.row(int(i)) for i in ids], dtype=np.int64)
        pt.cols["squad"][rows] = 1
        if str(t) in entries:
            _register(w, rt, org, rows)
            compose(rt, int(t))
        else:                                                  # a reserve side keeps its own players
            pt.cols["club_id"][rows] = int(t)
            _register(w, rt, int(t), rows)
