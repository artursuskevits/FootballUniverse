"""Competition engine v0 (Phase 1D start): national calendars, round-robin leagues of any size, formations, coach lineup
selection, match simulation, standings, per-club/competition/season player statistics, season close with promotion and
relegation. Everything lives in the World tables (saved, hashed); ``Runtime`` holds only derived caches that are pure
functions of the persisted state (so a reloaded world plays exactly like a continuous one).

Matches themselves: ``matchday`` / ``matchengine``. Not implemented: transfers.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import cups
from . import nations
from .calendar import day_to_date
from .calendars import has_winter_break, next_start_on_or_after, season_start_day
from .ids import Kind
from .formats import league_rounds, round_robin  # noqa: F401  (re-exported for continental/nations)
from . import tables
from .state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, STAFF_MANAGER, World

KIND_LEAGUE = 0
GK, DEF, MID, FWD = 0, 1, 2, 3


@dataclass(frozen=True)
class Rules:
    """Verifiable league rules. Tiebreak order: points, goal difference, goals for, club id (stable placeholder)."""
    win: int = 3
    draw: int = 1
    # formats (rounds, groups, stages) are data in formats.py; the winter break and season window live in schedule.POLICY


RULES = Rules()


# --------------------------------------------------------------------------------------------------------- runtime
class Runtime:
    def __init__(self, w: World):
        self.w = w
        self.version = -1
        self.grp = {}                 # club id -> person rows (active players)
        self.mgr = {}                 # club id -> manager person id
        self.youth_own = {}           # youth team -> its own player rows
        self.pidx = {}                # (person, club, comp, season) -> pstats row (current seasons only)
        self.comps_of_assoc = {}      # assoc id -> list of comp ids (leagues, by tier)
        self.tie_rows = {}            # tie id -> match rows (knockout)
        self.round_ties = {}          # (comp, season, round) -> tie ids
        self.busy = {}                # day -> set of club ids with a pending match (calendar conflict detection)
        self.reserved = {}            # day -> clubs whose later competition stage holds that day (stages.reservations)
        self._pend_days = np.zeros(0, dtype=np.int64)
        self._pend_rows = np.zeros(0, dtype=np.int64)
        self._confed = {}             # club id -> confederation id (None = a national team)
        self._blk_key, self._blk = None, {}
        self.rebuild()

    def rebuild(self) -> None:
        w = self.w
        ct = w.tables["comps"]
        d: dict = {}
        order = np.lexsort((ct.col("tier"), ct.col("assoc_id")))
        for r in order.tolist():
            if ct.cols["kind"][r] == KIND_LEAGUE:
                d.setdefault(int(ct.cols["assoc_id"][r]), []).append(int(ct.id[r]))
        self.comps_of_assoc = d
        self._rebuild_pending()
        from . import stages
        self.reserved = stages.reservations(w)
        self.tie_rows, self.round_ties = {}, {}
        mt = w.tables["matches"]
        if mt.n:
            for r in np.nonzero(mt.col("tie") != 0)[0].tolist():
                t = int(mt.cols["tie"][r])
                self.tie_rows.setdefault(t, []).append(r)
                lst = self.round_ties.setdefault((int(mt.cols["comp_id"][r]), int(mt.cols["season"][r]), int(mt.cols["round"][r])), [])
                if t not in lst:
                    lst.append(t)
        ps = w.tables["pstats"]
        if ps.n:
            keep = np.nonzero(ps.col("season") >= self._min_active_season())[0]
            self.pidx = {(int(p), int(c), int(k), int(s)): int(i) for i, p, c, k, s in zip(
                keep, ps.col("person_id")[keep], ps.col("club_id")[keep], ps.col("comp_id")[keep], ps.col("season")[keep])}

    def _min_active_season(self) -> int:
        a = self.w.tables["assocs"]
        return int(a.col("season_year").min()) if a.n else 0

    def _rebuild_pending(self) -> None:
        m = self.w.tables["matches"]
        if not m.n:
            return
        st = m.col("status")
        idx = np.nonzero(st == 0)[0]
        days = m.col("day")[idx].astype(np.int64)
        self.busy = {}
        # matches already PLAYED today or yesterday still count for the minimum rest of a match booked for tomorrow (a round
        # drawn after today's matches); pop_day keeps them the same way, so a reloaded world books exactly like a continuous one
        recent = np.nonzero((st != 0) & (m.col("day") >= self.w.calendar.today - 1))[0]
        for r in np.concatenate([recent, idx]).tolist():
            s = self.busy.setdefault(int(m.cols["day"][r]), set())
            s.add(int(m.cols["home"][r])); s.add(int(m.cols["away"][r]))
        o = np.argsort(days, kind="stable")
        self._pend_days, self._pend_rows = days[o], idx[o]

    def register_ties(self, comp: int, season: int, rnd: int, ties: np.ndarray, rows: np.ndarray) -> None:
        lst = self.round_ties.setdefault((comp, season, rnd), [])
        for t, r in zip(ties.tolist(), rows.tolist()):
            self.tie_rows.setdefault(t, []).append(r)
            if t not in lst:
                lst.append(t)

    # --- international calendar: which days are closed to which teams
    def confed_of(self, team: int):
        """Confederation id of a club; None for a national team (windows and tournament blocks are its own days)."""
        c = self._confed.get(team, -1)
        if c == -1:
            cl = self.w.tables["clubs"]
            if cl.n and cl.has(team):
                at = self.w.tables["assocs"]
                c = int(at.cols["confed_id"][at.row(int(cl.cols["assoc_id"][cl.row(team)]))])
            else:
                c = None
            self._confed[team] = c
        return c

    def confed_blocks(self, confed_id: int) -> frozenset:
        key = self.w.tables["nt_edition"].n
        if key != self._blk_key:
            self._blk_key, self._blk = key, {}
        b = self._blk.get(confed_id)
        if b is None:
            b = self._blk[confed_id] = nations.blocked_days(self.w, confed_id)
        return b

    def blocker(self, teams=None, confeds=None, windows_only: bool = False):
        """day -> True if the day is closed to any of ``teams`` (or to clubs of ``confeds``): an international window for
        clubs, or a finals tournament of the club's own confederation (the World Cup: all). ``windows_only``: international
        club competitions, whose qualifiers are played during a summer tournament as in reality (called-up players are
        away from their clubs, ``nations.overlay_squads``)."""
        cf = set(confeds or ())
        for t in (teams if teams is not None else ()):
            c = self.confed_of(int(t))
            if c is not None:
                cf.add(c)
        if not cf:
            return lambda d: False
        if windows_only:
            return nations.in_window
        blocks = [self.confed_blocks(c) for c in sorted(cf)]
        return lambda d: nations.in_window(d) or any(d in b for b in blocks)

    def free_day(self, clubs, preferred: int, max_shift: int = 70, waive: bool = True):
        """First day >= preferred on which none of ``clubs`` has a match the day before, that day or the day after
        (minimum rest). Scheduling conflicts are resolved by postponing, never by double-booking."""
        cl = set(int(c) for c in clubs)
        closed = self.blocker(cl)
        for shift in range(max_shift + 1):
            d = preferred + shift
            if closed(d):
                continue                                   # international windows / own-confederation tournaments
            if not any(cl & self.busy.get(x, set()) or cl & self.reserved.get(x, set()) for x in (d - 1, d, d + 1)):
                return d
        if not waive:
            return None                                    # caller splits the group instead of waiving the rest rule
        # before the rest rule is touched, a domestic league match is postponed to a day with full rest (real calendars give
        # the knockout tie the date); only matches that can move without a new conflict are moved
        from . import intl
        for shift in range(max_shift + 1):
            d = preferred + shift
            if closed(d) or cl & self.reserved.get(d, set()) or cl & self.busy.get(d, set()):
                continue
            if any(cl & self.reserved.get(x, set()) for x in (d - 1, d + 1)):
                continue
            if intl.make_room(self.w, self, cl, d, strict=True, reason="knockout tie date, rest rule kept")                     and not any(cl & self.busy.get(x, set()) for x in (d - 1, d, d + 1)):
                return d
        # saturated calendar (e.g. a top flight on Sun+Wed and a second tier on Sat+Wed leave no day with a rest day on
        # both sides for a cup tie between them): the minimum-rest rule is WAIVED, logged, never a double booking
        for shift in range(max_shift + 1):
            d = preferred + shift
            if closed(d):
                continue
            if not (cl & self.busy.get(d, set()) or cl & self.reserved.get(d, set())):
                self.w.meta.setdefault("rest_waivers", []).append([int(d), sorted(cl)])
                self.w.log_event("MinimumRestWaived", {"day": int(d), "preferred": int(preferred), "clubs": sorted(cl)})
                return d
        raise RuntimeError(f"no free day within {max_shift} days of {preferred} for {len(cl)} clubs")

    def add_pending(self, rows: np.ndarray, days: np.ndarray) -> None:
        m = self.w.tables["matches"]
        for r, d in zip(rows.tolist(), days.tolist()):
            s = self.busy.setdefault(int(d), set())
            s.add(int(m.cols["home"][r])); s.add(int(m.cols["away"][r]))
        d = np.concatenate([self._pend_days, days.astype(np.int64)])
        r = np.concatenate([self._pend_rows, rows.astype(np.int64)])
        o = np.lexsort((r, d))                    # by day, then row: the order a reloaded world rebuilds (pop_day)
        self._pend_days, self._pend_rows = d[o], r[o]

    def unbook(self, row: int) -> None:
        """Take one pending match out of the calendar structures (before it is moved)."""
        m = self.w.tables["matches"]
        d = int(m.cols["day"][row])
        keep = self._pend_rows != row
        self._pend_rows, self._pend_days = self._pend_rows[keep], self._pend_days[keep]
        s = self.busy.get(d)
        if s is not None:
            s.discard(int(m.cols["home"][row])); s.discard(int(m.cols["away"][row]))

    def move_match(self, row: int, day: int) -> None:
        """Re-date a pending (already unbooked) match; the stage window and the association's season end follow it."""
        w = self.w
        m = w.tables["matches"]
        m.cols["day"][row] = day
        self.add_pending(np.array([row]), np.array([day]))
        comp, season, si = int(m.cols["comp_id"][row]), int(m.cols["season"][row]), int(m.cols["stage"][row])
        stt = w.tables["stages"]
        if stt.n:
            r = np.nonzero((stt.col("comp_id") == comp) & (stt.col("season") == season) & (stt.col("stage") == si))[0]
            for x in r.tolist():
                if int(stt.cols["last_day"][x]) < day:
                    stt.cols["last_day"][x] = day
        ct, at = w.tables["comps"], w.tables["assocs"]
        aid = int(ct.cols["assoc_id"][ct.row(comp)])
        if aid and at.has(aid):
            ar = at.row(aid)
            if int(at.cols["season_end"][ar]) < day:
                at.cols["season_end"][ar] = day

    def pop_day(self, day: int) -> np.ndarray:
        lo = np.searchsorted(self._pend_days, day, "left")
        hi = np.searchsorted(self._pend_days, day, "right")
        rows = self._pend_rows[lo:hi]
        # keep the day itself (its clubs still need rest before tomorrow); forget days that can no longer constrain a booking
        for old in [x for x in self.busy if x < int(day) - 1]:
            del self.busy[old]
        self._pend_days, self._pend_rows = self._pend_days[hi:], self._pend_rows[hi:]
        return rows

    # --- squads
    def refresh(self) -> None:
        if self.version == self.w.version:
            return
        pt = self.w.tables["persons"]
        role, st, club = pt.col("role"), pt.col("status"), pt.col("club_id")
        pl = np.nonzero((role == ROLE_PLAYER) & (st == ACTIVE) & (club != 0))[0]
        order = pl[np.argsort(club[pl], kind="stable")]
        cl = club[order]
        uniq, start = np.unique(cl, return_index=True)
        ends = np.append(start[1:], len(cl))
        self.grp = {int(c): order[s:e] for c, s, e in zip(uniq, start, ends)}
        mg = np.nonzero((role == ROLE_STAFF) & (st == ACTIVE) & (pt.col("staff_role") == STAFF_MANAGER) & (club != 0))[0]
        self.mgr = {int(c): int(i) for c, i in zip(club[mg], pt.ids()[mg])}
        nations.overlay_squads(self)
        from . import youth
        youth.overlay_squads(self)
        self.version = self.w.version

    def pstat_rows(self, keys: list) -> list:
        out, missing = [], []
        for k in keys:
            r = self.pidx.get(k)
            out.append(r)
            if r is None:
                missing.append(k)
        if missing:
            ps = self.w.tables["pstats"]
            start = ps.n
            ids = self.w.ids.allocate_many(Kind.RECORD, len(missing))
            ps.append(ids, person_id=np.array([k[0] for k in missing]), club_id=np.array([k[1] for k in missing]),
                      comp_id=np.array([k[2] for k in missing]), season=np.array([k[3] for k in missing]))
            for j, k in enumerate(missing):
                self.pidx[k] = start + j
            out = [self.pidx[k] for k in keys]
        return out


# --------------------------------------------------------------------------------------------------------- the system
def runtime(w: World) -> Runtime:
    if w.rt is None:
        w.rt = Runtime(w)
    return w.rt


def season_label_for(w: World, comp_id: int, season: int) -> str:
    """'2026/27' if the competition's matches of that season cross the calendar year, else '2026'."""
    m = w.tables["matches"]
    sel = (m.col("comp_id") == comp_id) & (m.col("season") == season)
    if not sel.any():
        a = w.tables["assocs"]
        r = a.row(int(w.tables["comps"].cols["assoc_id"][w.tables["comps"].row(comp_id)]))
        return f"{season}/{(season + 1) % 100:02d}" if has_winter_break(int(a.cols["start_month"][r])) else str(season)
    last = int(m.col("day")[sel].max())
    return f"{season}/{(season + 1) % 100:02d}" if day_to_date(last).year > season else str(season)


def start_season(w: World, assoc_row: int) -> None:
    """Plan and start every league competition of the association inside its season window (``schedule.py``), then its
    cups. A format that does not fit raises ``ScheduleInfeasible``: never an overrun into the next season."""
    from . import distress, schedule, stages
    distress.rollover(w, int(w.tables["assocs"].id[assoc_row]))        # liquidated clubs leave, successors take their places
    rt = runtime(w)
    at, ct = w.tables["assocs"], w.tables["comps"]
    aid = int(at.id[assoc_row])
    start = int(at.cols["next_start"][assoc_row])
    season = int(day_to_date(start).year)
    month, offset = int(at.cols["start_month"][assoc_row]), int(at.cols["start_offset"][assoc_row])
    window = schedule.season_window(season, month, offset, start, season_end=w.meta.get("season_end", {}).get(at.str_cols["code"][assoc_row]))
    clubs = w.tables["clubs"]
    last_day, started = start, []
    from . import pyramid
    cut = pyramid.league_windows(w, assoc_row, season, window, month)
    for cid in rt.comps_of_assoc.get(aid, []):
        members = clubs.ids()[(clubs.col("comp_id") == cid) & (clubs.col("alive") == 1)]
        if len(members) < 2:
            continue
        tier = int(ct.cols["tier"][ct.row(cid)])
        last_day = max(last_day, stages.start_competition(w, rt, cid, season, members, cut.get(cid, window), month, tier))
        started.append(cid)
        if "preplay" in w.meta:                            # a season already under way at world start: real fixtures if known
            from . import realresults
            realresults.apply(w, rt, cid, season)
            mt = w.tables["matches"]
            mine = (mt.col("comp_id") == cid) & (mt.col("season") == season)
            if mine.any():
                last_day = max(last_day, int(mt.col("day")[mine].max()))
    last_day = max(last_day, pyramid.start(w, rt, assoc_row, season, window, month))
    cup_end = cups.start_national_cup(w, rt, assoc_row, season, start)
    sc = cups.start_supercup(w, rt, aid, season, start)
    from . import youth
    last_day = max(last_day, cup_end, sc, youth.start_season(w, rt, assoc_row, season, start, window[1]))
    at.cols["state"][assoc_row] = 1
    at.cols["season_year"][assoc_row] = season
    at.cols["season_end"][assoc_row] = last_day
    w.log_event("SeasonStarted", {"assoc_id": aid, "season": season, "competitions": started, "last_day": last_day})


def _final_table(w: World, comp_id: int, season: int):
    """Standings rows in final-ranking order (the format's outcome; champion first)."""
    from . import stages
    return np.array([r for _, r in stages.final_order(w, comp_id, season)], dtype=np.int64)


def close_season(w: World, assoc_row: int) -> None:
    from . import stages
    rt = runtime(w)
    at, clubs, sr = w.tables["assocs"], w.tables["clubs"], w.tables["season_results"]
    aid, season = int(at.id[assoc_row]), int(at.cols["season_year"][assoc_row])
    sd = w.tables["standings"]
    tiers, champs = [], {}
    for cid in rt.comps_of_assoc.get(aid, []):
        order = _final_table(w, cid, season)
        if not len(order):
            continue
        k = len(order)
        sr.append(w.ids.allocate_many(Kind.RECORD, k), comp_id=cid, season=season, club_id=sd.col("club_id")[order],
                  pos=np.arange(1, k + 1), pts=sd.col("pts")[order], gf=sd.col("gf")[order], ga=sd.col("ga")[order], move=0)
        base = sr.n - k
        tiers.append((cid, base, k, sd.col("club_id")[order]))
        champs[cid] = int(sd.col("club_id")[order[0]])
        stages.record_zones(w, cid, season, [(int(c), int(r)) for c, r in zip(sd.col("club_id")[order], order)])
    from . import youth
    youth.close_season(w, aid, season)
    from . import finance
    finance.season_prizes(w, aid, {cid: cl.tolist() for cid, _, _, cl in tiers})
    from . import pyramid
    orders = {cid: [(int(c), -1) for c in cl] for cid, _, _, cl in tiers}
    moves, denied = pyramid.close(w, assoc_row, season, orders)
    pos_of = {(cid, int(c)): b + i for cid, b, k, cl in tiers for i, c in enumerate(cl.tolist())}
    for m in moves:
        r = pos_of.get((m["from"], m["club"]))
        if r is not None:
            sr.cols["move"][r] = m["dir"]
    at.cols["state"][assoc_row] = 0
    nxt, _ = next_start_on_or_after(int(at.cols["season_end"][assoc_row]) + 1, int(at.cols["start_month"][assoc_row]),
                                    int(at.cols["start_offset"][assoc_row]))
    regular = season_start_day(season + 1, int(at.cols["start_month"][assoc_row]), int(at.cols["start_offset"][assoc_row]))
    if nxt != regular:
        # never silent: e.g. a cup that ran past the window delays the next season (and can skip a year)
        w.log_event("SeasonStartDelayed", {"assoc_id": aid, "season": season, "regular_start": regular, "next_start": nxt,
                                           "last_day": int(at.cols["season_end"][assoc_row])})
    at.cols["next_start"][assoc_row] = nxt
    w.version += 1
    for c in list(w.meta.get("season_formats", {})):
        cc, ss = c.split(":")
        if int(ss) == season and w.tables["comps"].has(int(cc)) and int(w.tables["comps"].cols["assoc_id"][w.tables["comps"].row(int(cc))]) == aid:
            stages.close_season_formats(w, int(cc), season)
    w.log_event("SeasonEnded", {"assoc_id": aid, "season": season, "champions": champs, "moves": moves, "denied": denied})


def play_day(w: World) -> None:
    rt = runtime(w)
    rows = rt.pop_day(w.calendar.today)
    if not len(rows):
        return
    rt.refresh()
    from . import matchday
    mt, sd = w.tables["matches"], w.tables["standings"]
    n = len(rows)
    from . import youth
    young = youth.is_youth_match(w, mt.cols["comp_id"][rows])
    hg, ag = np.zeros(n, dtype=np.int64), np.zeros(n, dtype=np.int64)
    known = np.zeros(n, dtype=bool)                          # real results (only while a season in progress is set up)
    scores = w.meta["preplay"]["scores"] if "preplay" in w.meta else {}
    if scores:
        for i, r in enumerate(rows.tolist()):
            real = scores.pop(str(int(mt.id[r])), None)
            if real is not None:
                known[i], (hg[i], ag[i]) = True, real
                mt.cols["hg"][r], mt.cols["ag"][r], mt.cols["status"][r] = real[0], real[1], 1
                w.meta["preplay"]["real"].append(int(mt.id[r]))
    senior = ~young & ~known
    if senior.any():                                         # senior football first
        hg[senior], ag[senior] = matchday.play(w, rt, rows[senior])
    if young.any():
        mine = rows[young]
        youth.ensure_fieldable(w, rt, np.concatenate([mt.cols["home"][mine], mt.cols["away"][mine]]),
                               np.concatenate([mt.cols["comp_id"][mine]] * 2))
        hg[young], ag[young] = matchday.play(w, rt, mine, youth=True)
    # standings (league matches only)
    lg = (mt.cols["tie"][rows] == 0) & (mt.cols["hrow"][rows] >= 0)      # friendlies have no standings rows
    hr, ar = mt.cols["hrow"][rows][lg], mt.cols["arow"][rows][lg]
    hgl, agl = hg[lg], ag[lg]
    for rr, f, a in ((hr, hgl, agl), (ar, agl, hgl)):
        np.add.at(sd.cols["played"], rr, 1)
        np.add.at(sd.cols["gf"], rr, f)
        np.add.at(sd.cols["ga"], rr, a)
        np.add.at(sd.cols["won"], rr, (f > a).astype(np.int16))
        np.add.at(sd.cols["drawn"], rr, (f == a).astype(np.int16))
        np.add.at(sd.cols["lost"], rr, (f < a).astype(np.int16))
        pw, pdw, pl = tables.points_arrays(w, rr)              # each row's regulation points scheme
        np.add.at(sd.cols["pts"], rr, np.where(f > a, pw, np.where(f == a, pdw, pl)).astype(np.int16))
    nations.after_matches(w, rows, hg, ag)
    from . import finance
    finance.match_income(w, rows[~young])
    w.log_event("MatchdayPlayed", {"matches": int(n), "goals": int(hg.sum() + ag.sum())})


def sys_competitions(w: World) -> None:
    at = w.tables["assocs"]
    if not at.n:
        return
    rt = runtime(w)
    today = w.calendar.today
    state, end, nxt = at.col("state"), at.col("season_end"), at.col("next_start")
    from . import stages
    waiting = cups.assocs_with_active_cups(w)
    open_comps = stages.unfinished_comps(w)
    if open_comps:
        ct = w.tables["comps"]
        waiting |= {int(ct.cols["assoc_id"][ct.row(c)]) for c in open_comps}
    for r in np.nonzero((state == 1) & (end < today))[0].tolist():
        if int(at.id[r]) in waiting:
            continue                      # season closes only after the association's cups are decided
        close_season(w, r)
    for r in np.nonzero((at.col("state") == 0) & (at.col("next_start") == today))[0].tolist():
        start_season(w, r)
    from . import continental
    continental.maybe_start(w, rt)
    play_day(w)
    from . import intl
    intl.daily(w, rt)                     # international club competitions (regulation data; only worlds that attached one)
    stages.advance(w, rt)
    from . import pyramid
    pyramid.advance(w, rt)
    cups.advance_cups(w, rt)
