"""Competition engine v0 (Phase 1D start): national calendars, round-robin leagues of any size, formations, coach lineup
selection, match simulation, standings, per-club/competition/season player statistics, season close with promotion and
relegation. Everything lives in the World tables (saved, hashed); ``Runtime`` holds only derived caches that are pure
functions of the persisted state (so a reloaded world plays exactly like a continuous one).

Not implemented yet (explicit): continental and international competitions, substitutions, injuries/cards, fatigue,
playoffs, head-to-head tiebreaks, transfers. Only league competitions (kind 0) are simulated.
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
from .rng import stable_name_hash
from . import tables
from .state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, STAFF_MANAGER, World

KIND_LEAGUE = 0
GK, DEF, MID, FWD = 0, 1, 2, 3
FORMATIONS = {"4-4-2": (4, 4, 2), "4-3-3": (4, 3, 3), "3-5-2": (3, 5, 2), "5-3-2": (5, 3, 2),
              "4-5-1": (4, 5, 1), "3-4-3": (3, 4, 3), "5-4-1": (5, 4, 1)}
FORM_NAMES = tuple(FORMATIONS)
FORM_COUNTS = np.array([FORMATIONS[n] for n in FORM_NAMES], dtype=np.int64)
OUT_OF_POSITION = 0.75
SCORER_W = np.array([0.0, 0.12, 0.45, 1.0])
ASSIST_W = np.array([0.02, 0.15, 0.5, 0.35])
HOME_BASE, AWAY_BASE, GOAL_K = 1.50, 1.15, 0.011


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
        self.lu = {}                  # club id -> Lineup, valid while ver == version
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
        self.lu = {}
        nations.overlay_squads(self)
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


@dataclass
class Lineup:
    form: int
    rows: np.ndarray          # person rows of the XI
    prow: np.ndarray          # pstats rows
    att: float
    dfn: float
    scorer_w: np.ndarray
    assist_w: np.ndarray
    total: float


def _select(pools: list, counts) -> tuple:
    """Greedy XI for one formation. pools[p] = (rows desc by ability, ability). Returns (rows, effective ability, pos)."""
    need = (1, int(counts[0]), int(counts[1]), int(counts[2]))
    used, rows, eff, pos = set(), [], [], []
    leftovers_needed = []
    for p in (GK, DEF, MID, FWD):
        r, a = pools[p]
        take = min(need[p], len(r))
        rows.extend(r[:take].tolist()); eff.extend(a[:take].tolist()); pos.extend([p] * take)
        used.update(r[:take].tolist())
        leftovers_needed.append(need[p] - take)
    if any(leftovers_needed):
        rest = [(a, r) for p in (GK, DEF, MID, FWD) for r, a in zip(*[pools[p][0].tolist(), pools[p][1].tolist()]) if r not in used]
        rest.sort(key=lambda t: (-t[0], t[1]))
        it = iter(rest)
        for p, k in zip((GK, DEF, MID, FWD), leftovers_needed):
            for _ in range(k):
                try:
                    a, r = next(it)
                except StopIteration:
                    break
                rows.append(r); eff.append(a * OUT_OF_POSITION); pos.append(p)
    return np.array(rows, dtype=np.int64), np.array(eff, dtype=np.float64), np.array(pos, dtype=np.int64)




def build_lineup(rt: Runtime, club_id: int, comp_id: int, season: int):
    pt = rt.w.tables["persons"]
    prow_all = rt.grp.get(club_id)
    if prow_all is None or len(prow_all) < 1:
        return None
    ab = pt.cols["ability"][prow_all].astype(np.float64)
    pos = pt.cols["position"][prow_all]
    pools = []
    for p in (GK, DEF, MID, FWD):
        m = pos == p
        rr, aa = prow_all[m], ab[m]
        o = np.lexsort((rr, -aa))
        pools.append((rr[o], aa[o]))
    mgr = rt.mgr.get(club_id, 0)
    best = None
    for f in range(len(FORM_NAMES)):
        rows, eff, ps = _select(pools, FORM_COUNTS[f])
        if len(rows) < 1:
            continue
        bias = 1.0 + 0.04 * ((stable_name_hash(f"style:{mgr}:{f}") % 1000) / 1000.0) if mgr else 1.0
        score = float(eff.sum()) * bias
        if best is None or score > best[0]:
            best = (score, f, rows, eff, ps)
    if best is None:
        return None
    _, f, rows, eff, ps = best
    nD, nM, nF = (int(x) for x in FORM_COUNTS[f])
    def line(p, fb):
        x = eff[ps == p]
        return float(x.mean()) if len(x) else fb
    g = line(GK, float(eff.mean()))
    d, m, fw = line(DEF, g), line(MID, g), line(FWD, g)
    att = (fw * nF * 1.5 + m * nM * 0.6) / (nF * 1.5 + nM * 0.6)
    dfn = (g * 1.5 + d * nD + m * nM * 0.4) / (1.5 + nD + 0.4 * nM)
    k = len(rows)
    keys = [(int(pt.id[r]), club_id, comp_id, season) for r in rows.tolist()]
    prow = np.array(rt.pstat_rows(keys), dtype=np.int64)
    pad = lambda x: np.concatenate([x, np.zeros(11 - k)]) if k < 11 else x     # noqa: E731
    sw = pad(SCORER_W[ps] * eff / 100.0)
    aw = pad(ASSIST_W[ps] * eff / 100.0)
    prow = np.concatenate([prow, np.full(11 - k, -1, dtype=np.int64)]) if k < 11 else prow
    rows = np.concatenate([rows, np.full(11 - k, -1, dtype=np.int64)]) if k < 11 else rows
    return Lineup(f, rows, prow, float(att), float(dfn), sw, aw, float(eff.sum()))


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
    from . import schedule, stages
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
    last_day = max(last_day, pyramid.start(w, rt, assoc_row, season, window, month))
    cup_end = cups.start_national_cup(w, rt, assoc_row, season, start)
    sc = cups.start_supercup(w, rt, aid, season, start)
    last_day = max(last_day, cup_end, sc)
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
    mt, ct, pt, ps, sd = w.tables["matches"], w.tables["clubs"], w.tables["persons"], w.tables["pstats"], w.tables["standings"]
    n = len(rows)
    home, away = mt.cols["home"][rows], mt.cols["away"][rows]
    comp, season = mt.cols["comp_id"][rows], mt.cols["season"][rows]
    lus_h, lus_a = [], []
    nteams = w.tables["nteams"]
    for i in range(n):
        for cid, lst in ((int(home[i]), lus_h), (int(away[i]), lus_a)):
            lu = rt.lu.get(cid)
            if lu is None or getattr(lu, "key", None) != (int(comp[i]), int(season[i])):
                lu = build_lineup(rt, cid, int(comp[i]), int(season[i]))
                if lu is None and nteams.n and nteams.has(cid):
                    # a national team without a squad for this match: emergency call-up (repair / labelled synthetic
                    # fill, nations.callup, D-039) instead of the former 0-3 forfeit
                    nations.callup(w, [cid], w.calendar.today + 7, reset=False, force=True)
                    rt.refresh()
                    lu = build_lineup(rt, cid, int(comp[i]), int(season[i]))
                if lu is None:
                    raise RuntimeError(f"team {cid} has no players to field")
                lu.key = (int(comp[i]), int(season[i]))      # type: ignore[attr-defined]
                rt.lu[cid] = lu
            lst.append(lu)
    att_h = np.array([l.att for l in lus_h]); def_h = np.array([l.dfn for l in lus_h])
    att_a = np.array([l.att for l in lus_a]); def_a = np.array([l.dfn for l in lus_a])
    rng = w.rng.get("match")
    neutral = mt.cols["neutral"][rows] == 1
    h_rate = np.where(neutral, (HOME_BASE + AWAY_BASE) / 2, HOME_BASE) * np.exp(GOAL_K * (att_h - def_a))
    a_rate = np.where(neutral, (HOME_BASE + AWAY_BASE) / 2, AWAY_BASE) * np.exp(GOAL_K * (att_a - def_h))
    hg = rng.poisson(h_rate)
    ag = rng.poisson(a_rate)
    hg, ag = np.minimum(hg, 12), np.minimum(ag, 12)
    mt.cols["hg"][rows], mt.cols["ag"][rows], mt.cols["status"][rows] = hg, ag, 1
    ko = mt.cols["tie"][rows] != 0
    if ko.any():
        kr = rows[ko]
        khg, kag, ket, khp, kap = cups.play_knockout_extras(w, rt, kr, hg[ko], ag[ko], rng, h_rate[ko], a_rate[ko])
        hg[ko], ag[ko] = khg, kag
        mt.cols["hg"][rows], mt.cols["ag"][rows] = hg, ag
        mt.cols["et"][kr], mt.cols["hpen"][kr], mt.cols["apen"][kr] = ket, khp, kap
    et_flag = mt.cols["et"][rows] == 1
    # standings (league matches only)
    lg = (~ko) & (mt.cols["hrow"][rows] >= 0)           # friendlies have no standings rows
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
    # appearances, goals, assists
    for lus, goals in ((lus_h, hg), (lus_a, ag)):
        prow = np.stack([l.prow for l in lus])
        valid = prow >= 0
        np.add.at(ps.cols["apps"], prow[valid], 1)
        np.add.at(ps.cols["minutes"], prow[valid], np.where(et_flag[:, None] & valid, 120, 90)[valid])
        sw = np.stack([l.scorer_w for l in lus]); aw = np.stack([l.assist_w for l in lus])
        cs, ca = np.cumsum(sw, axis=1), None
        for g in range(int(goals.max()) if n else 0):
            idx = np.nonzero(goals > g)[0]
            if not len(idx):
                break
            tot = cs[idx, -1]
            si = np.minimum((cs[idx] < (rng.random(len(idx)) * tot)[:, None]).sum(axis=1), 10)
            np.add.at(ps.cols["goals"], prow[idx, si], 1)
            has_assist = rng.random(len(idx)) < 0.72
            a2 = aw[idx].copy()
            a2[np.arange(len(idx)), si] = 0.0
            ca = np.cumsum(a2, axis=1)
            ai = np.minimum((ca < (rng.random(len(idx)) * ca[:, -1])[:, None]).sum(axis=1), 10)
            sel = has_assist & (ca[:, -1] > 0)
            np.add.at(ps.cols["assists"], prow[idx[sel], ai[sel]], 1)
    nations.after_matches(w, rows, hg, ag)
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
