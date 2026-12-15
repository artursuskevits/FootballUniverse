"""Between the world and the match engine: the coaches pick squads and instructions, the engine plays, the results go back
(score, standings, per-player statistics and ratings, fatigue, injuries, suspensions, match records).

Detail of STORAGE differs, never the simulation: every match gets team statistics and every player's season totals for good;
player lines and timelines stay in the live tables for ``DETAIL_DAYS`` days and then move to the compressed ``archive``
(nothing is dropped).

Substitutions and bench size come from ``matchrules`` per competition.
Suspensions: a sending-off or five bookings in one season bar the next match(es) of THAT competition. Registration limits
exist only for national squads (``nations``).
"""
from __future__ import annotations

import numpy as np

from . import archive, contracts, cups, development, dna, labour, matchengine as E, matchrules, migration, nations, registration, staff, tables, tactics as T
from .ids import Kind
from .matchskills import NAMES, _M

DETAIL_DAYS = 21
_LOAD = np.array([1.0, 0.9, 1.0, 1.12])          # injury risk by training intensity (0 = not set)
YELLOWS_FOR_BAN = 5
K = {n: i for i, n in enumerate(NAMES)}
_MD = (_M.T / 100.0).astype(np.float32)          # stored shape (1/100 point per attribute) -> composites
_ROLE_SKILLS = {
    T.GK: {"shot_stopping": 3, "keeper_command": 1, "keeper_distribution": .7},
    T.CB: {"tackling": 2, "marking": 2, "aerial": 1.5, "buildup": .7},
    T.FB: {"tackling": 1.2, "marking": 1, "crossing": 1, "pace": 1, "stamina": .8, "buildup": .6},
    T.DM: {"tackling": 1.5, "marking": 1.2, "buildup": 1.5, "pressing": 1},
    T.CM: {"buildup": 1.5, "creation": 1.2, "pressing": 1, "tackling": .6, "movement": .4},
    T.AM: {"creation": 2, "carrying": 1, "buildup": 1, "long_range": .7, "finishing": .5},
    T.W: {"carrying": 1.5, "crossing": 1, "pace": 1, "finishing": .8, "creation": .6},
    T.ST: {"finishing": 2.5, "movement": 1.5, "aerial": .6, "pace": .5},
}
ROLE_VALUE = np.zeros((8, len(NAMES)))
for _r, _w in _ROLE_SKILLS.items():
    for _s, _v in _w.items():
        ROLE_VALUE[_r, K[_s]] = _v
ROLE_VALUE /= ROLE_VALUE.sum(1, keepdims=True)

TEAM_COLS = tuple(f"{s}_{n}" for s in ("h", "a") for n in E.TEAM)
PSTAT_FROM_ENGINE = ("goals", "assists", "shots", "sot", "xg", "xa", "passes", "passes_ok", "key_passes", "dribbles", "dribbles_ok",
                     "tackles", "interceptions", "duels", "duels_won", "yellow", "red", "saves", "conceded")


class PlayerCache:
    """The SHAPE of every player's profile (what does not change with the level), computed once at a fixed reference so a
    reloaded world gets exactly the same numbers."""

    def __init__(self, w):
        self.w = w
        self.done = np.zeros(0, dtype=bool)
        self.dev = np.zeros((0, len(NAMES)), dtype=np.float32)
        self.role = np.zeros(0, dtype=np.int8)
        self.hidden = np.zeros((0, 3), dtype=np.float32)          # consistency, injury proneness, pressure

    def need(self, rows: np.ndarray) -> None:
        pt = self.w.tables["persons"]
        if len(self.done) < pt.n:
            grow = pt.n - len(self.done)
            self.done = np.concatenate([self.done, np.zeros(grow, dtype=bool)])
            self.dev = np.concatenate([self.dev, np.zeros((grow, len(NAMES)), dtype=np.float32)])
            self.role = np.concatenate([self.role, np.zeros(grow, dtype=np.int8)])
            self.hidden = np.concatenate([self.hidden, np.zeros((grow, 3), dtype=np.float32)])
        todo = np.unique(rows[~self.done[rows]])
        if not len(todo):
            return
        p = dna.profiles(self.w, pt.id[todo], level=100, neutral=True)
        self.dev[todo] = p["values"][:, :len(dna.VISIBLE)] @ _M.T - 10.0
        self.role[todo] = p["role"]
        h = dna.HIDDEN.index
        self.hidden[todo] = p["hidden"][:, [h("consistency"), h("injury_proneness"), h("pressure")]]
        self.done[todo] = True

    def skills(self, rows: np.ndarray) -> np.ndarray:
        """Current attributes composites (1-20): the level enters here and nowhere else."""
        self.need(rows)
        pt = self.w.tables["persons"]
        level = pt.cols["ability"][rows].astype(np.float32) / 10.0
        out = level[:, None] + self.dev[rows] * np.clip(level / 10.0, 0.5, 1.2)[:, None]
        out += pt.cols["attr_d"][rows].astype(np.float32) @ _MD          # development and age (development.py)
        return np.clip(out, 1.0, 20.0)


def cache_of(rt) -> PlayerCache:
    if getattr(rt, "players", None) is None:
        rt.players = PlayerCache(rt.w)
    return rt.players


def fatigue_now(pt, rows: np.ndarray, today: int) -> np.ndarray:
    """0..1: what is left of the last matches' load (about 15 points of 100 come back per day)."""
    days = np.maximum(0, today - pt.cols["fit_day"][rows])
    return np.clip(pt.cols["fatigue"][rows] - 15.0 * days, 0, 100) / 100.0


def suitability(natural: np.ndarray, alt: np.ndarray, familiarity: np.ndarray) -> np.ndarray:
    """(..., roles): how much of himself a player brings to each role, including a position he has been learning."""
    out = T.SUITABILITY[natural].copy()
    learned = alt > 0
    if learned.any():
        i = np.nonzero(learned)
        role = alt[learned] - 1
        base = out[(*i, role)]
        out[(*i, role)] = base + np.clip(familiarity[learned] / 100.0, 0, 1) * np.clip(0.99 - base, 0, None)
    return out


def select(rt, teams: np.ndarray, comps: np.ndarray, youth: bool = False) -> dict:
    """Every coach of the day picks formation, XI and bench at once. Returns (teams, SQUAD) person rows (-1 = empty)."""
    w = rt.w
    pt = w.tables["persons"]
    groups = [rt.grp.get(int(t), np.zeros(0, dtype=np.int64)) for t in teams]
    if youth:                                                # nobody plays twice on one day
        groups = [g[pt.cols["fit_day"][g] != w.calendar.today] if len(g) else g for g in groups]
    n, width = len(teams), max(11, max((len(g) for g in groups), default=11))
    R = np.full((n, width), -1, dtype=np.int64)
    for i, g in enumerate(groups):
        R[i, :len(g)] = g
    real = R >= 0
    flat = R[real]
    cache = cache_of(rt)
    skill = np.zeros((n, width, len(NAMES)), dtype=np.float32)
    skill[real] = cache.skills(flat)
    prole = np.zeros((n, width), dtype=np.int64)
    prole[real] = cache.role[flat]
    fat = np.zeros((n, width))
    fat[real] = fatigue_now(pt, flat, w.calendar.today)
    injured = np.zeros((n, width), dtype=bool)
    injured[real] = pt.cols["inj_until"][flat] > w.calendar.today
    banned = np.zeros((n, width), dtype=bool)
    banned[real] = (pt.cols["ban"][flat] > 0)
    banned &= pt.cols["ban_comp"][np.where(real, R, 0)] == comps[:, None]
    fit_count = (real & ~injured & ~banned).sum(1)
    # the injured play only when the club cannot field eleven without them
    open_ = real & ~banned & (~injured | (fit_count < 11)[:, None])
    unlisted = np.zeros((n, width), dtype=bool)
    unlisted[real] = pt.cols["unlisted"][flat] == 1
    enough = (open_ & ~unlisted).sum(1) >= registration.MIN_FIELD           # a club short of listed players may use anyone it has
    nteams = w.tables["nteams"]
    national = np.array([bool(nteams.n and nteams.has(int(t))) for t in teams], dtype=bool)      # lists bind clubs, not national teams
    open_ &= ~unlisted | (~enough | national)[:, None]

    alt, fam, in_youth = (np.zeros((n, width), dtype=np.int64) for _ in range(3))
    alt[real], fam[real], in_youth[real] = pt.cols["alt_role"][flat], pt.cols["alt_fam"][flat], pt.cols["squad"][flat]
    suit = suitability(prole, alt, fam)                                       # (n, width, 8)
    value = (skill @ ROLE_VALUE.T) * suit
    value -= (4.0 * np.clip(fat - 0.15, 0, None) + 50.0 * injured + (0.0 if youth else 3.0) * in_youth)[:, :, None]    # senior sides use the youth squad only if needed
    value = np.where(open_[:, :, None], value, -1e9)

    coaches = np.array([rt.mgr.get(int(t), 0) for t in teams], dtype=np.int64)
    nt = w.tables["nteams"]
    for i, t in enumerate(teams.tolist()):
        if not coaches[i] and nt.n and nt.has(t):
            coaches[i] = int(nt.cols["coach"][nt.row(t)])
    taste = T.formation_taste(w.seed, coaches)
    fav, youth_pref, style = staff.manager_traits(w, coaches)          # the coach's own football, from his character
    known = np.nonzero(fav >= 0)[0]
    taste[known, fav[known]] += 0.05
    young = np.zeros((n, width), dtype=bool)
    young[real] = (w.calendar.today - pt.cols["birth_day"][flat]) / 365.25 < 21.0
    from . import relations
    nudge = relations.coach_nudges(w, teams, R, young, taste)          # advice from the sporting director that the coach has accepted (he may drop it)
    lift = ((youth_pref - 10.0) * 0.12)[:, None] * young + nudge       # a manager who believes in youth picks it a little earlier
    settle = np.zeros((n, width))                                      # a foreigner who has just arrived is trusted a little less
    settle[real] = migration.settling(w, flat, np.broadcast_to(teams[:, None], R.shape)[real])
    lift = lift - settle
    value = np.where(value > -1e8, value + lift[:, :, None], value)
    row = np.arange(n)
    best_total = np.full(n, -np.inf)
    xi = np.full((n, 11), -1, dtype=np.int64)
    quality = np.zeros(n)
    form = np.zeros(n, dtype=np.int64)
    for f, slots in enumerate(T.FORM_SLOTS):
        used = np.zeros((n, width), dtype=bool)
        pick = np.full((n, 11), -1, dtype=np.int64)
        total = np.zeros(n)
        for j, role in enumerate(slots.tolist()):
            v = np.where(used, -1e9, value[:, :, role])
            c = v.argmax(1)
            ok = v[row, c] > -1e8
            pick[ok, j] = c[ok]
            used[row[ok], c[ok]] = True
            total += np.where(ok, v[row, c], 0.0)
        score = total * taste[:, f]
        better = score > best_total
        best_total = np.where(better, score, best_total)
        quality = np.where(better, total / 11.0, quality)
        xi[better], form[better] = pick[better], f

    used = np.zeros((n, width), dtype=bool)
    for j in range(11):
        ok = xi[:, j] >= 0
        used[row[ok], xi[ok, j]] = True
    fit_value = np.where(injured, -1e9, value.max(2))
    squad = np.concatenate([xi, np.full((n, E.SQUAD - 11), -1, dtype=np.int64)], axis=1)
    for j in range(11, E.SQUAD):
        if j == 11:                                                           # a goalkeeper on the bench first
            v = np.where(used | (prole != T.GK), -1e9, fit_value)
            none = v.max(1) <= -1e8
            v[none] = np.where(used, -1e9, fit_value)[none]
        else:
            v = np.where(used, -1e9, fit_value)
        c = v.argmax(1)
        ok = v[row, c] > -1e8
        squad[ok, j] = c[ok]
        used[row[ok], c[ok]] = True

    have = squad >= 0
    c = np.where(have, squad, 0)
    rows = np.where(have, R[row[:, None], c], -1)
    natural = prole[row[:, None], c]
    role = natural.copy()
    role[:, :11] = T.FORM_SLOTS[form]
    chosen = suit[row[:, None], c]
    sk = skill[row[:, None], c] * (np.take_along_axis(chosen, role[:, :, None], 2)[:, :, 0] * have)[:, :, None].astype(np.float32)
    h = np.zeros((n, E.SQUAD, 3), dtype=np.float32)
    h[have] = cache.hidden[rows[have]]
    return {"rows": rows, "role": role.astype(np.int8), "skill": sk.astype(np.float32), "fatigue": np.where(have, fat[row[:, None], c], 0.0),
            "hidden": h, "form": form, "quality": quality,
            "tactics": _styled(T.base_tactics(w.seed, coaches), style, fav >= 0)}


def _styled(tactics: np.ndarray, style: np.ndarray, known: np.ndarray) -> np.ndarray:
    """A coach with a character leans to attack or defence by his own style (1-20)."""
    out = tactics.copy()
    out[:, T.MENTALITY] = np.clip(out[:, T.MENTALITY] + np.where(known, (style - 10.0) / 25.0, 0.0), -1.0, 1.0)
    return out


def ratings(res: dict, home_goals: np.ndarray, away_goals: np.ndarray) -> np.ndarray:
    """(matches, 2, SQUAD) marks from 3.0 to 10.0 for what a player did in HIS job: a forward is not rated on goals alone and a
    defender or keeper is not ignored because he scored none."""
    s = res["stat"]
    c = lambda n: s[..., E.S[n]]                                          # noqa: E731
    group = np.array([0, 1, 1, 2, 2, 2, 3, 3])[res["role"]]               # GK DEF MID ATT
    by = lambda gk, de, mi, at: np.array([gk, de, mi, at])[group]         # noqa: E731
    mark = by(6.5, 6.1, 6.05, 6.2) + c("goals") * by(1.3, 1.1, .95, .85) + c("assists") * .6 + c("key_passes") * by(.1, .12, .1, .1) + c("xa") * .5
    mark += c("sot") * .08 - (c("shots") - c("sot")) * .05 - c("big_missed") * .2
    mark += c("dribbles_ok") * .09 - (c("dribbles") - c("dribbles_ok")) * .05
    mark += c("tackles") * by(.05, .13, .12, .11) + c("interceptions") * by(.04, .09, .09, .1)
    mark += (c("duels_won") - (c("duels") - c("duels_won"))) * by(0, .07, .05, .04)
    mark += (c("passes_ok") - 0.80 * c("passes")) * by(.02, .025, .03, .02)
    mark -= c("fouls") * .06 + c("yellow") * .3 + c("red") * 1.5 + c("offsides") * .05
    # the keeper against the quality of what he faced; the defence shares goals and clean sheets
    mark += np.where(group == 0, c("saves") * .12 + (c("xg_faced") - c("conceded")) * .55, 0.0)
    mark -= c("conceded") * by(.12, .22, .10, .03)
    long = c("minutes") >= 60
    mark += np.where(long & (c("conceded") == 0), by(.5, .55, .2, 0.0), 0.0)
    margin = np.clip(home_goals - away_goals, -3, 3)
    mark += (np.stack([margin, -margin], axis=1) * 0.13)[:, :, None]
    weight = np.clip(c("minutes") / 45.0, 0.25, 1.0)                      # a cameo cannot be a disaster or a masterpiece
    return np.clip(6.4 + (mark - 6.4) * weight, 3.0, 10.0)


def _call_up_academy(w, rt, team: int) -> None:
    """A club that cannot put out eleven calls boys up from its academy. It happens to clubs the monthly cover does not look
    after (outside every league, still in a cup): their contracts run out one by one until nobody is left."""
    from . import academy, contracts
    ct, at = w.tables["clubs"], w.tables["assocs"]
    if not ct.has(team):
        return
    r = ct.row(team)
    a = int(ct.cols["assoc_id"][r])
    labour.note(w, "senior_short_calls")
    academy.fill_squad(w, r, at.row(a) if a and at.has(a) else None, rt.grp.get(team, np.zeros(0, dtype=np.int64)), academy.MIN_SQUAD, "matchday")
    if w.tables["economy"].n:
        contracts.cover(w)
    w.version += 1
    rt.refresh()


def play(w, rt, rows: np.ndarray, youth: bool = False) -> tuple:
    """Play the day's matches. Returns (home goals, away goals)."""
    mt, pt = w.tables["matches"], w.tables["persons"]
    n = len(rows)
    home, away = mt.cols["home"][rows].copy(), mt.cols["away"][rows].copy()
    comp, season = mt.cols["comp_id"][rows].copy(), mt.cols["season"][rows].copy()
    teams = np.stack([home, away], axis=1).ravel()
    nteams = w.tables["nteams"]
    for t in teams.tolist():
        if not youth and not (nteams.n and nteams.has(t)) and len(rt.grp.get(int(t), ())) < 11:
            _call_up_academy(w, rt, int(t))
        if not len(rt.grp.get(int(t), ())):
            if not (nteams.n and nteams.has(t)):
                raise RuntimeError(f"team {t} has no players to field")
            # a national team without a squad for this match: emergency call-up instead of a forfeit (nations, D-039)
            nations.callup(w, [int(t)], w.calendar.today + 7, reset=False, force=True)
            rt.refresh()
    pick = select(rt, teams, np.repeat(comp, 2), youth)
    shape = (n, 2)
    sq_rows = pick["rows"].reshape(n, 2, E.SQUAD)
    max_subs, et_subs, bench = matchrules.arrays(w, comp)
    sq_rows[np.broadcast_to(np.arange(E.SQUAD)[None, None, :] >= 11 + bench[:, None, None], sq_rows.shape)] = -1
    present = sq_rows >= 0
    starters = present[:, :, :11].sum(axis=2)
    labour.note(w, "matches_below_11", int((starters < 11).any(axis=1).sum()))
    labour.note(w, "matches_below_7", int((starters < 7).any(axis=1).sum()))
    rng = w.rng.get("match")
    skill = pick["skill"].reshape(n, 2, E.SQUAD, len(NAMES)).copy()
    hidden = pick["hidden"].reshape(n, 2, E.SQUAD, 3)
    knockout = mt.cols["tie"][rows] != 0
    # form of the day: inconsistent players vary more; big matches lift or shrink according to nerve
    form = rng.standard_normal((n, 2, E.SQUAD)) * (21.0 - hidden[..., 0]) * 0.055
    form += (hidden[..., 2] - 11.0) * 0.04 * knockout[:, None, None]
    skill = np.clip(skill + (form * present)[..., None].astype(np.float32), 0.0, 20.0).astype(np.float32)
    load = _LOAD[np.clip(pt.cols["intensity"][:pt.n], 0, 3)]
    quality = pick["quality"].reshape(shape)
    gap = quality - quality[:, ::-1]
    tac = T.adapt(pick["tactics"], gap.ravel()).reshape(n, 2, 8)
    squads = E.Squads(skill=skill, role=pick["role"].reshape(n, 2, E.SQUAD).copy(), present=present,
                      fatigue=pick["fatigue"].reshape(n, 2, E.SQUAD).astype(np.float32),
                      injury_prone=np.where(present, (0.4 + hidden[..., 1] / 18.0) * load[np.maximum(sq_rows, 0)], 0.0).astype(np.float32),
                      tactics=tac.copy(),
                      neutral=mt.cols["neutral"][rows] == 1, max_subs=max_subs, et_subs=et_subs)
    batch = E.MatchBatch(squads, rng)
    batch.play(0, 90)
    et = np.zeros(n, dtype=np.int8)
    pens = np.zeros((n, 2), dtype=np.int64)
    goals = lambda: (batch.team[:, 0, E.TS["goals"]].astype(np.int64), batch.team[:, 1, E.TS["goals"]].astype(np.int64))  # noqa: E731
    if knockout.any():
        hg, ag = goals()
        level, extra = cups.knockout_needs(w, rt, rows, hg, ag)
        play_et = level & extra
        batch.play(90, 120, play_et)
        et[play_et] = 1
        hg, ag = goals()
        level, _ = cups.knockout_needs(w, rt, rows, hg, ag)
        pens = batch.shootout(level)
    res = batch.finish()
    hg, ag = goals()
    mt.cols["hg"][rows], mt.cols["ag"][rows], mt.cols["status"][rows] = hg, ag, 1
    mt.cols["et"][rows], mt.cols["hpen"][rows], mt.cols["apen"][rows] = et, pens[:, 0], pens[:, 1]
    _record(w, rt, rows, home, away, comp, season, sq_rows, res, hg, ag, pick["form"].reshape(shape), tac)
    return hg, ag


def _record(w, rt, rows, home, away, comp, season, sq_rows, res, hg, ag, form, tac) -> None:
    pt, ps, mt = w.tables["persons"], w.tables["pstats"], w.tables["matches"]
    today, n = w.calendar.today, len(rows)
    rng = w.rng.get("match")
    mark = ratings(res, hg, ag)
    stat = res["stat"]
    used = res["used"] & (sq_rows >= 0)
    # bans served by this match (before new ones are given): every banned player of both squads for this competition
    ban, ban_comp = pt.cols["ban"], pt.cols["ban_comp"]
    for i in range(n):
        for t in (int(home[i]), int(away[i])):              # the squad of the team, borrowed players included
            g = rt.grp.get(t)
            if g is not None and len(g):
                due = g[(ban[g] > 0) & (ban_comp[g] == comp[i])]
                ban[due] -= 1
    m_i, side_i, slot_i = np.nonzero(used)
    prow = sq_rows[m_i, side_i, slot_i]
    pid = pt.id[prow].copy()
    team = np.where(side_i == 0, home[m_i], away[m_i])
    line = stat[m_i, side_i, slot_i]
    col = lambda name: line[:, E.S[name]]                                  # noqa: E731
    srow = np.array(rt.pstat_rows(list(zip(pid.tolist(), team.tolist(), comp[m_i].tolist(), season[m_i].tolist()))), dtype=np.int64)
    started = res["started"][m_i, side_i, slot_i]
    minutes = col("minutes").astype(np.int64)
    marks = mark[m_i, side_i, slot_i]
    np.add.at(ps.cols["apps"], srow, 1)
    np.add.at(ps.cols["starts"], srow, started.astype(np.int16))
    np.add.at(ps.cols["minutes"], srow, minutes)
    for name in PSTAT_FROM_ENGINE:
        np.add.at(ps.cols[name], srow, col(name).astype(ps.cols[name].dtype))
    back = np.isin(res["role"][m_i, side_i, slot_i], (T.GK, T.CB, T.FB))
    np.add.at(ps.cols["clean_sheets"], srow, (back & (minutes >= 60) & (col("conceded") == 0)).astype(np.int16))
    np.add.at(ps.cols["rating_sum"], srow, marks.astype(np.float32))
    np.add.at(ps.cols["rated"], srow, 1)
    # experience: minutes and the level of the match they were played at
    ability = pt.cols["ability"][np.maximum(sq_rows, 0)].astype(np.float64) * (sq_rows >= 0)
    level = ability[:, :, :11].sum((1, 2)) / np.maximum((sq_rows[:, :, :11] >= 0).sum((1, 2)), 1)
    np.add.at(pt.cols["min_month"], prow, minutes.astype(np.int16))
    np.add.at(pt.cols["lvl_month"], prow, (minutes * level[m_i]).astype(np.float32))
    # condition
    end = res["fatigue"][m_i, side_i, slot_i]
    pt.cols["fatigue"][prow] = np.clip(np.rint(end * 110.0), 0, 100).astype(np.int8)
    pt.cols["fit_day"][prow] = today
    hurt = res["injured"][m_i, side_i, slot_i]
    if hurt.any():
        days = np.clip(np.rint(np.exp(rng.normal(np.log(15.0), 0.95, int(hurt.sum())))), 3, 270).astype(np.int64)
        club = contracts.rows_of_clubs(w, pt.cols["club_id"][prow[hurt]])
        medic = np.where(club >= 0, w.tables["clubs"].cols["st_medic"][np.maximum(club, 0)], 0.0)
        days = np.clip(np.rint(days * np.clip(1.0 - 0.025 * medic, 0.6, 1.4)), 3, 270).astype(np.int64)   # good medical staff shorten spells
        pt.cols["inj_until"][prow[hurt]] = today + days
        if "preplay" not in w.meta:                  # abilities of a new world are those of its start date
            development.injury_damage(w, prow[hurt], days)
    # discipline
    yellow, red = col("yellow") > 0, col("red") > 0
    for k in np.nonzero(yellow | red)[0].tolist():
        r, c, s = int(prow[k]), int(comp[m_i[k]]), int(season[m_i[k]])
        if pt.cols["book_season"][r] != s:
            pt.cols["book_season"][r], pt.cols["bookings"][r] = s, 0
        ban = 0
        if red[k]:
            ban = 1 if col("yellow")[k] >= 2 else 2
        elif yellow[k]:
            pt.cols["bookings"][r] += 1
            if pt.cols["bookings"][r] >= YELLOWS_FOR_BAN:
                pt.cols["bookings"][r], ban = 0, 1
        if ban:
            pt.cols["ban"][r] = ban
            pt.cols["ban_comp"][r] = c
    # match records
    match_id = mt.id[rows].copy()
    team_values = res["team"].reshape(n, -1)
    ms = w.tables["mstats"]
    ms.append(w.ids.allocate_many(Kind.RECORD, n), match_id=match_id, h_form=form[:, 0], a_form=form[:, 1],
              h_mentality=np.rint(tac[:, 0, T.MENTALITY] * 100), a_mentality=np.rint(tac[:, 1, T.MENTALITY] * 100),
              **{c: team_values[:, i] for i, c in enumerate(TEAM_COLS)})
    mp = w.tables["mplayers"]
    mp.append(w.ids.allocate_many(Kind.RECORD, len(prow)), match_id=match_id[m_i], day=np.full(len(prow), today),
              comp_id=comp[m_i], person_id=pid, team_id=team, side=side_i, slot=slot_i, role=res["role"][m_i, side_i, slot_i],
              started=started, on_min=res["on_min"][m_i, side_i, slot_i], off_min=res["off_min"][m_i, side_i, slot_i],
              rating=np.rint(marks * 10), **{name: line[:, E.S[name]] for name in E.STAT})
    em, minute, kind, side, slot, slot2 = res["events"]
    if len(em):
        order = np.lexsort((kind, minute, em))
        em, minute, kind, side, slot, slot2 = (x[order] for x in (em, minute, kind, side, slot, slot2))
        who = pt.id[np.maximum(sq_rows[em, side, slot], 0)]
        other_side = np.where(kind == E.EV_PEN_MISS, 1 - side, side)
        other = np.where(slot2 >= 0, pt.id[np.maximum(sq_rows[em, other_side, np.maximum(slot2, 0)], 0)], 0)
        w.tables["mevents"].append(w.ids.allocate_many(Kind.RECORD, len(em)), match_id=match_id[em], day=np.full(len(em), today),
                                   comp_id=comp[em], minute=minute, kind=kind, side=side, person_id=who, person2_id=other)
    if w.calendar.date.day == 1:
        prune(w)


def prune(w) -> None:
    """Move player lines and timelines older than ``DETAIL_DAYS`` into the compressed archive (followed competitions stay
    live). Nothing is lost: the match page reads either place."""
    followed = np.array(w.meta.get("followed_comps", []), dtype=np.int64)
    for name, kind in (("mplayers", "lines"), ("mevents", "events")):
        t = w.tables[name]
        if not t.n:
            continue
        stay = (t.col("day") >= w.calendar.today - DETAIL_DAYS) | np.isin(t.col("comp_id"), followed)
        old, keep = np.nonzero(~stay)[0], np.nonzero(stay)[0]
        if not len(old):
            continue
        day = t.col("day")[old]
        archive.add(w, kind, day.min(), day.max(), {k: a[old] for k, a in t.cols.items() if k not in ("day", "comp_id")})
        t.id[:len(keep)] = t.id[keep]
        for a in t.cols.values():
            a[:len(keep)] = a[keep]
        t.n = len(keep)
