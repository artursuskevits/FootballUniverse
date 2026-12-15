"""Youth and reserve competitions. Every format, age category and over-age allowance here is SYNTHETIC (game rules, not
real regulations).

An organisation enters its youth competition with a TEAM row (``clubs.borrowed`` = 1 when it was created for the entry and
owns no players). Its squad for a match is borrowed from the organisation: nobody is copied and nobody changes club, so
minutes, injuries, fatigue, bans and development are those of one person. Real youth teams that own players (imported
data) keep them and may also borrow. Senior matches of a day are played first; nobody plays twice on one day.
"""
from __future__ import annotations

import numpy as np

from . import academy, cups, knowledge, labour, orgs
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
FEWEST = 7                  # the Laws of the Game: a match can be played with seven (short of that the academy finds more)
MIN_POOL, MIN_PART, MAX_GROUP = 14, 2, 20
MAX_PARTNERS = 6            # clubs in one joint youth team (a youth cooperation, as the German youth development associations)
CAPACITY = 0.45             # academy capacity (academy.intake_scale) at which a club raises youth players to fill its side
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


def _pools(w, assoc_row: int, limit: int) -> dict:
    """Organisation -> number of players it could field in the youth competition (young enough, not in its core)."""
    cl, pt = w.tables["clubs"], w.tables["persons"]
    aid = int(w.tables["assocs"].id[assoc_row])
    squads = _org_squads(w)
    ref = ymd_to_day(w.calendar.date.year, 1, 1)
    out = {}
    for r in np.nonzero((cl.col("assoc_id") == aid) & (cl.col("alive") == 1) & (cl.col("team_type") == orgs.FIRST)
                        & (cl.col("comp_id") != 0))[0].tolist():
        rows = squads.get(int(cl.id[r]))
        if rows is None or not len(rows):
            continue
        rows = rows[np.argsort(-pt.cols["ability"][rows], kind="stable")]
        age = (ref - pt.cols["birth_day"][rows]) / 365.25
        core = np.arange(len(rows)) < CORE
        out[int(cl.id[r])] = int(((age < limit + 0.5) & (~core | (pt.cols["squad"][rows] == 1))).sum())
    return out


STAGES = ("trials", "intake", "formation")     # the youth year of an association, in this order


def note_stage(w, stage: str, assoc_ids, day: int | None = None) -> None:
    """Record that a stage of the youth year ran for these associations today. The order is checked where the next stage
    runs (``_check_order``): trials, then the yearly intake, then the formation of the competitions. A violation is kept in
    ``meta["youth_cycle"]["problems"]`` (never silently), and a test asserts there are none."""
    cyc = w.meta.setdefault("youth_cycle", {"stages": {}, "problems": []})
    day = w.calendar.today if day is None else day
    for a in ([assoc_ids] if isinstance(assoc_ids, (int, np.integer)) else list(assoc_ids)):
        entry = cyc["stages"].setdefault(str(int(a)), {})
        if stage == "formation":
            _check_order(w, cyc, int(a), entry, day)
        entry[stage] = int(day)


def _check_order(w, cyc: dict, assoc_id: int, entry: dict, day: int) -> None:
    """The competitions of an association are formed after its trials and intake of the same year and not much later."""
    problem = None
    t, i = entry.get("trials"), entry.get("intake")
    if i is None and t is None and day - w.calendar.start_day < 300:
        return                                  # the world's first season starts from a registered snapshot: no yearly cycle ran yet
    if i is None or t is None:
        problem = "formation without a yearly intake and trials"
    elif not (t <= i <= day):
        problem = f"stages out of order (trials {t}, intake {i}, formation {day})"
    elif day - i > 200:
        problem = f"formation {day - i} days after the intake"
    if problem and len(cyc["problems"]) < 100:
        cyc["problems"].append({"assoc_id": assoc_id, "day": int(day), "problem": problem})


TRIAL_MIN_AGE = 15.0


def recruit_trialists(w, assoc_row: int, limit: int) -> int:
    """Boys of the country who have no club (released at the end of a scholarship, or refused new terms) are the existing supply
    for the youth sides that are short: an academy with a capable staff takes them on trial and signs them, up to the pool a
    side needs, the best academies first. Nobody is created here and nobody is taken from another club. Returns how many signed."""
    cl, pt, at = w.tables["clubs"], w.tables["persons"], w.tables["assocs"]
    aid = int(at.id[assoc_row])
    ref = ymd_to_day(w.calendar.date.year, 1, 1)
    age = (ref - pt.col("birth_day")) / 365.25
    boys = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") == 0) & (pt.col("nation_assoc") == aid)
                      & (age >= TRIAL_MIN_AGE) & (age < limit + 0.5))[0]
    if not len(boys):
        return 0
    pools = _pools(w, assoc_row, limit)
    rows = np.array([cl.row(o) for o in pools], dtype=np.int64)
    if not len(rows):
        return 0
    scale = academy.intake_scale(w, rows)
    capable = [(o, r) for o, r, s in zip(pools, rows.tolist(), scale.tolist()) if s >= CAPACITY and pools[o] < MIN_POOL]
    capable.sort(key=lambda x: (-int(cl.cols["youth_facilities"][x[1]]), x[0]))
    seen = knowledge.public(w, boys)[0]
    boys = boys[np.argsort(-seen, kind="stable")]               # the best of them are noticed first
    taken = 0
    free = list(boys.tolist())
    for o, r in capable:
        if not free:
            break
        need = MIN_POOL - pools[o]
        pick, free = free[:need], free[need:]
        academy._sign(w, r, np.array(pick, dtype=np.int64))
        pt.cols["squad"][np.array(pick, dtype=np.int64)] = 1
        taken += len(pick)
    labour.note(w, "youth_trialists_signed", taken)
    return taken


def _entrants(w, assoc_row: int, limit: int) -> tuple:
    """(team ids, {team: partner organisations}) of the youth competition. SYNTHETIC rules, from what clubs really have:

    * an organisation with a pool of ``MIN_POOL`` eligible players enters its own team (any division: a small club with
      a good youth intake qualifies, a big one with an empty academy does not);
    * organisations with a smaller pool (at least ``MIN_PART``) of the same region combine into one joint team of up to
      ``MAX_PARTNERS`` clubs: their players stay at their clubs, one person, one record;
    * existing youth teams that own players (imported data) keep them and may also borrow."""
    cl, at = w.tables["clubs"], w.tables["assocs"]
    aid = int(at.id[assoc_row])
    here = np.nonzero((cl.col("assoc_id") == aid) & (cl.col("alive") == 1))[0].tolist()
    squads = _org_squads(w)
    youth_team: dict = {}                                       # org -> existing youth team (the strongest category first)
    for r in sorted(here, key=lambda r: (int(cl.cols["borrowed"][r]), int(cl.cols["team_type"][r]), int(cl.id[r]))):
        t, org = int(cl.cols["team_type"][r]), int(cl.cols["org_id"][r])
        tid = int(cl.id[r])
        if t in _YOUTH_TYPES and org and not cl.cols["comp_id"][r] and (cl.cols["borrowed"][r] or len(squads.get(tid, ())) >= 11):
            youth_team.setdefault(org, tid)
    pools = _pools(w, assoc_row, limit)
    rows = np.array([cl.row(o) for o in pools], dtype=np.int64)
    capable = dict(zip(pools, (academy.intake_scale(w, rows) >= CAPACITY).tolist())) if len(rows) else {}
    # a side enters on the players its organisation really has. Until v0.5 a club with a capable academy entered whatever its
    # pool in every season, and the shortfall was made up with new players each time (1,000 to 2,700 a year in the small world,
    # twice the regular intake). Now the academy's one-off seeding of a new organisation (an initial condition, `_fill_pools`)
    # lets a capable club in once; after that the side must be there: otherwise it does not enter, and its boys join a joint team.
    seeded = set(w.meta.get("academies_seeded", []))
    own = [o for o, n in pools.items() if n >= MIN_POOL or (capable[o] and o not in seeded)
           or o in youth_team and len(squads.get(youth_team[o], ())) >= 11]
    small = sorted((o for o, n in pools.items() if MIN_PART <= n < MIN_POOL and o not in own),
                   key=lambda o: (int(cl.cols["region"][cl.row(o)]), o))
    joint, cur, size = [], [], 0
    for o in small:
        if cur and cl.cols["region"][cl.row(o)] != cl.cols["region"][cl.row(cur[0])]:
            cur, size = [], 0                                     # a group never spans regions: what is left of a region's clubs is left out
        if len(cur) == MAX_PARTNERS:
            cur, size = [], 0
        cur.append(o)
        size += pools[o]
        if size >= MIN_POOL:                                      # the group is complete as soon as it has a side's worth of boys
            joint.append(cur)
            cur, size = [], 0
    out, partners = [], {}
    for o in own + [g[0] for g in joint]:
        if o not in youth_team:
            tag = "" if o in own else " Alliance"
            new = orgs.add_team(w, o, _TYPE_OF_LIMIT.get(limit, 5), name=f"{cl.str_cols['name'][cl.row(o)]}{tag} U{limit}")
            cl.cols["borrowed"][cl.row(new)] = 1
            youth_team[o] = new
        out.append(youth_team[o])
    for g in joint:
        partners[youth_team[g[0]]] = [int(x) for x in g]
    return out, partners


def _fill_pools(w, rt, teams: list, assoc_row: int) -> None:
    """A newly entered organisation's academy is seeded ONCE with the cohorts a running academy would hold (about five years of
    its normal intake, ages 15-19): an initial condition of the world, like the first-team squads. After that nothing is
    created to fill a youth side: it fields the players the academy really has. (Until 2026-12-09 every team was topped up to
    ``MIN_POOL`` every season; that alone created about as many players a year as the whole pyramid could absorb and was the
    main source of the growth in free agents.)"""
    cl, pt = w.tables["clubs"], w.tables["persons"]
    seeded = set(w.meta.setdefault("academies_seeded", []))
    rt.refresh()
    rng = w.rng.get("youth")
    for t in teams:
        org = orgs.org_of(w, t)
        if org in seeded:
            continue
        seeded.add(int(org))
        row = cl.row(org)
        scale = float(academy.intake_scale(w, np.array([row]))[0])
        if scale < CAPACITY:
            continue                                            # a small club does not keep an academy to fill a side
        have = rt.grp.get(t, np.zeros(0, dtype=np.int64))
        n = int(np.clip(rng.poisson(5 * (0.5 + cl.cols["youth_facilities"][row] / 11.0) * scale), 0, 24)) - len(have)
        if n <= 0:
            continue
        ids = academy.youth_intake(w, row, assoc_row, n, ages=(15, 19), have=have, why="youth_seed")
        rows = np.array([pt.row(int(i)) for i in ids], dtype=np.int64)
        pt.cols["squad"][rows] = 1
        _register(w, rt, org, rows)
    w.meta["academies_seeded"] = sorted(seeded)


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
    recruit_trialists(w, assoc_row, limit)
    note_stage(w, "formation", aid)
    teams, partners = _entrants(w, assoc_row, limit)
    last = 0
    if len(teams) >= 4:
        # ages are measured on 1 January of the season year: one reference for the whole season
        w.meta.setdefault("youth_ref", {})[str(season)] = int(ymd_to_day(season, 1, 1))
        w.meta.setdefault("youth_teams", {}).update({str(t): [limit, over, season] + ([partners[t]] if t in partners else []) for t in teams})
        w.version += 1
        _fill_pools(w, rt, [t for t in teams if t not in partners], assoc_row)
        ordered = sorted(teams, key=lambda t: (int(cl.cols["region"][cl.row(t)]), t))
        ngroups = (len(ordered) + MAX_GROUP - 1) // MAX_GROUP
        for g, chunk in enumerate(np.array_split(np.array(ordered), ngroups)):
            suffix = f"U{limit} League" if ngroups == 1 else f"U{limit} League, group {g + 1}"
            comp = _comp(w, aid, KIND_YOUTH, g + 1, suffix)
            last = max(last, _schedule(w, rt, comp, season, chunk.tolist(), start + 14, window_end))
        if window_end - start >= 160:
            last = max(last, _cup(w, rt, aid, season, teams, start + 30, limit))
        labour.note(w, "youth_sides_entered", len(teams))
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


def compose(rt, team: int, widen: bool = False) -> None:
    """``rt.grp[team]`` = its own players plus the eligible ones of the organisation, or of every partner organisation of a
    joint team (derived, nothing is stored). ``widen``: on a day the side is short, young players of the core may play too."""
    w = rt.w
    entry = w.meta.get("youth_teams", {}).get(str(team))
    if entry is None:
        return
    limit, over, season = entry[:3]
    cl, pt = w.tables["clubs"], w.tables["persons"]
    none = np.zeros(0, dtype=np.int64)
    org = int(cl.cols["org_id"][cl.row(team)])
    parts = entry[3] if len(entry) > 3 else [org]
    young, old = [], []
    for o in parts:
        senior = rt.grp.get(int(o), none)
        if not len(senior):
            continue
        senior = senior[np.argsort(-pt.cols["ability"][senior], kind="stable")]
        age = (w.meta["youth_ref"][str(season)] - pt.cols["birth_day"][senior]) / 365.25
        core = np.arange(len(senior)) < CORE
        mine = (age < limit + 0.5) & (~core | (pt.cols["squad"][senior] == 1) | widen)
        young.append(senior[mine])
        old.append(senior[(age >= limit + 0.5) & (age < limit + OVERAGE_SPAN) & ~core][:over])
    rt.grp[team] = np.concatenate([rt.youth_own.get(team, none)] + young + old)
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
    """Before youth matches: compose the borrowed squads. A side short on the day (injuries, bans, players used by the senior
    side) plays with fewer; only below ``FEWEST`` does the academy take people on. Until v0.5 every shortfall below eleven
    created new players for good, which was the main source of the pile of players without a club."""
    entries = w.meta.get("youth_teams", {})
    cl, at, pt = w.tables["clubs"], w.tables["assocs"], w.tables["persons"]
    for t, comp in zip(teams.tolist(), comps.tolist()):
        compose(rt, int(t))
        roster = len(rt.grp.get(int(t), ()))
        have = _available(w, rt, int(t), int(comp))
        if len(have) < 11 and str(t) in entries:
            compose(rt, int(t), widen=True)                    # a young player of the core steps in before anybody is invented
            have = _available(w, rt, int(t), int(comp))
        if len(have) < 11:                                    # why: nobody of the age in the club, or the ones there are hurt / banned
            labour.note(w, "youth_sides_below_11")
            labour.note(w, "youth_roster_below_11" if roster < 11 else "youth_unavailable_below_11")
        short = FEWEST - len(have)
        if short <= 0:
            continue
        w.log_event("SyntheticYouthPlayers", {"team": int(t), "n": int(short), "note": "no eligible player left to field a side"})
        r = cl.row(int(t))
        org = orgs.org_of(w, int(t))
        ids = academy.youth_intake(w, cl.row(org), at.row(int(cl.cols["assoc_id"][r])), short, ages=(15, 17), have=have, why="youth_fewest")
        rows = np.array([pt.row(int(i)) for i in ids], dtype=np.int64)
        pt.cols["squad"][rows] = 1
        if str(t) in entries:
            _register(w, rt, org, rows)
            compose(rt, int(t))
        else:                                                  # a reserve side keeps its own players
            pt.cols["club_id"][rows] = int(t)
            _register(w, rt, int(t), rows)
