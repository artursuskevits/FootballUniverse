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
from .rng import stable_name_hash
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
    double_round_robin: bool = True
    break_days: int = 21            # winter break for autumn-start associations, after half the rounds


RULES = Rules()


def round_robin(n: int) -> list:
    """Circle method. Returns a list of (k,2) int arrays (home_idx, away_idx), n-1 rounds (n even) or n rounds (odd)."""
    m = n + (n & 1)
    arr = np.arange(m)
    rounds = []
    for r in range(m - 1):
        a, b = arr[: m // 2], arr[::-1][: m // 2]
        pairs = np.stack([a, b], axis=1)
        if r % 2 == 1:
            pairs = pairs[:, ::-1]
        rounds.append(pairs[(pairs < n).all(axis=1)])
        arr = np.concatenate([arr[:1], arr[-1:], arr[1:-1]])
    return rounds


def league_rounds(n: int, double: bool = True) -> list:
    r = round_robin(n)
    return r + [p[:, ::-1] for p in r] if double else r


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
        self._pend_days = np.zeros(0, dtype=np.int64)
        self._pend_rows = np.zeros(0, dtype=np.int64)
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
        for r, d in zip(idx.tolist(), days.tolist()):
            s = self.busy.setdefault(d, set())
            s.add(int(m.cols["home"][r])); s.add(int(m.cols["away"][r]))
        o = np.argsort(days, kind="stable")
        self._pend_days, self._pend_rows = days[o], idx[o]

    def register_ties(self, comp: int, season: int, rnd: int, ties: np.ndarray, rows: np.ndarray) -> None:
        lst = self.round_ties.setdefault((comp, season, rnd), [])
        for t, r in zip(ties.tolist(), rows.tolist()):
            self.tie_rows.setdefault(t, []).append(r)
            if t not in lst:
                lst.append(t)

    def free_day(self, clubs, preferred: int, max_shift: int = 70) -> int:
        """First day >= preferred on which none of ``clubs`` has a match the day before, that day or the day after
        (minimum rest). Scheduling conflicts are resolved by postponing, never by double-booking."""
        cl = set(int(c) for c in clubs)
        for shift in range(max_shift + 1):
            d = preferred + shift
            if nations.is_blackout(d):
                continue                                   # international windows / tournaments: no club matches
            if not any(cl & self.busy.get(x, set()) for x in (d - 1, d, d + 1)):
                return d
        raise RuntimeError(f"no free day within {max_shift} days of {preferred} for {len(cl)} clubs")

    def add_pending(self, rows: np.ndarray, days: np.ndarray) -> None:
        m = self.w.tables["matches"]
        for r, d in zip(rows.tolist(), days.tolist()):
            s = self.busy.setdefault(int(d), set())
            s.add(int(m.cols["home"][r])); s.add(int(m.cols["away"][r]))
        d = np.concatenate([self._pend_days, days.astype(np.int64)])
        r = np.concatenate([self._pend_rows, rows.astype(np.int64)])
        o = np.argsort(d, kind="stable")
        self._pend_days, self._pend_rows = d[o], r[o]

    def pop_day(self, day: int) -> np.ndarray:
        lo = np.searchsorted(self._pend_days, day, "left")
        hi = np.searchsorted(self._pend_days, day, "right")
        rows = self._pend_rows[lo:hi]
        self.busy.pop(int(day), None)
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


_EMPTY_LINEUP = Lineup(0, np.zeros(0, dtype=np.int64), np.full(11, -1, dtype=np.int64), 0.0, 0.0, np.zeros(11), np.zeros(11), 0.0)   # forfeiting side: no appearances, no goals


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
    rt = runtime(w)
    at, ct, mt, sd = w.tables["assocs"], w.tables["comps"], w.tables["matches"], w.tables["standings"]
    aid = int(at.id[assoc_row])
    season = int(day_to_date(int(at.cols["next_start"][assoc_row])).year)
    start = int(at.cols["next_start"][assoc_row])
    brk = RULES.break_days if has_winter_break(int(at.cols["start_month"][assoc_row])) else 0
    clubs = w.tables["clubs"]
    rng = w.rng.get("schedule")
    last_day, started = start, []
    for cid in rt.comps_of_assoc.get(aid, []):
        members = clubs.ids()[(clubs.col("comp_id") == cid) & (clubs.col("alive") == 1)]
        n = len(members)
        if n < 2:
            continue
        members = members[rng.permutation(n)]
        rounds = league_rounds(n, RULES.double_round_robin)
        nr = len(rounds)
        s_start = sd.n
        sd.append(w.ids.allocate_many(Kind.RECORD, n), comp_id=cid, season=season, club_id=members)
        tier = int(ct.cols["tier"][ct.row(cid)])
        homes, aways, days, rnds = [], [], [], []
        prev_day = -10 ** 9
        for r, pairs in enumerate(rounds):
            day = max(start + 7 * r + (brk if r >= nr // 2 else 0) + (tier % 2), prev_day + 7)
            msets = set(int(x) for x in members.tolist())
            while nations.is_blackout(day) or any(msets & rt.busy.get(x, set()) for x in (day - 1, day, day + 1)):
                day += 7                                    # skip international windows and already-booked days (same weekday)
            prev_day = day
            homes.append(pairs[:, 0]); aways.append(pairs[:, 1])
            days.append(np.full(len(pairs), day)); rnds.append(np.full(len(pairs), r + 1))
        h, a = np.concatenate(homes), np.concatenate(aways)
        day_arr, rnd_arr = np.concatenate(days), np.concatenate(rnds)
        m0 = mt.n
        mt.append(w.ids.allocate_many(Kind.MATCH, len(h)), comp_id=cid, season=season, round=rnd_arr, day=day_arr,
                  home=members[h], away=members[a], hg=0, ag=0, status=0, hrow=s_start + h, arow=s_start + a)
        rt.add_pending(np.arange(m0, mt.n), day_arr)
        last_day = max(last_day, int(day_arr.max()))
        started.append(cid)
    cup_end = cups.start_national_cup(w, rt, assoc_row, season, start)
    sc = cups.start_supercup(w, rt, aid, season, start)
    last_day = max(last_day, cup_end, sc)
    at.cols["state"][assoc_row] = 1
    at.cols["season_year"][assoc_row] = season
    at.cols["season_end"][assoc_row] = last_day
    w.log_event("SeasonStarted", {"assoc_id": aid, "season": season, "competitions": started, "last_day": last_day})


def _final_table(w: World, comp_id: int, season: int):
    sd = w.tables["standings"]
    idx = np.nonzero((sd.col("comp_id") == comp_id) & (sd.col("season") == season))[0]
    pts, gf, ga = (sd.col(c)[idx].astype(np.int64) for c in ("pts", "gf", "ga"))
    o = np.lexsort((sd.col("club_id")[idx], -gf, -(gf - ga), -pts))
    return idx[o]


def close_season(w: World, assoc_row: int) -> None:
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
    moves = []
    from . import regulations
    acode = at.str_cols["code"][assoc_row]
    for (c1, b1, k1, cl1), (c2, b2, k2, cl2) in zip(tiers, tiers[1:]):
        k = min(2, k1 // 4, k2 // 4) or (1 if min(k1, k2) >= 2 else 0)
        if regulations.is_closed(w, acode, int(w.tables["comps"].cols["tier"][w.tables["comps"].row(c1)])):
            k = 0                                           # closed league: no automatic promotion/relegation
        for i in range(k):
            down, up = int(cl1[-1 - i]), int(cl2[i])
            clubs.cols["comp_id"][clubs.row(down)] = c2
            clubs.cols["comp_id"][clubs.row(up)] = c1
            sr.cols["move"][b1 + k1 - 1 - i] = -1
            sr.cols["move"][b2 + i] = 1
            moves.append({"up": up, "down": down, "from": c2, "to": c1})
    at.cols["state"][assoc_row] = 0
    nxt, _ = next_start_on_or_after(int(at.cols["season_end"][assoc_row]) + 1, int(at.cols["start_month"][assoc_row]),
                                    int(at.cols["start_offset"][assoc_row]))
    at.cols["next_start"][assoc_row] = nxt
    w.version += 1
    w.log_event("SeasonEnded", {"assoc_id": aid, "season": season, "champions": champs, "moves": moves})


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
    forfeit_h, forfeit_a = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    nteams = w.tables["nteams"]
    for i in range(n):
        for cid, lst, ff in ((int(home[i]), lus_h, forfeit_h), (int(away[i]), lus_a, forfeit_a)):
            lu = rt.lu.get(cid)
            if lu is None or getattr(lu, "key", None) != (int(comp[i]), int(season[i])):
                lu = build_lineup(rt, cid, int(comp[i]), int(season[i]))
                if lu is None:
                    if not (nteams.n and nteams.has(cid)):
                        raise RuntimeError(f"club {cid} has no players to field")
                    # a national team that could not call up a squad (pool taken by teams of dual nationals) forfeits 0-3, as in
                    # international match regulations; nothing is cached so the next window calls up again
                    ff[i] = True
                    lst.append(_EMPTY_LINEUP)
                    continue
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
    if forfeit_h.any() or forfeit_a.any():
        hg = np.where(forfeit_h, 0, np.where(forfeit_a, 3, hg))
        ag = np.where(forfeit_a, 0, np.where(forfeit_h, 3, ag))
        both = forfeit_h & forfeit_a
        hg[both], ag[both] = 0, 0
        h_rate = np.where(forfeit_h | forfeit_a, 0.0, h_rate); a_rate = np.where(forfeit_h | forfeit_a, 0.0, a_rate)
        w.log_event("Forfeits", {"matches": [int(mt.ids()[r]) for r in rows[forfeit_h | forfeit_a]], "reason": "no squad could be called up", "score": "0-3"})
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
        np.add.at(sd.cols["pts"], rr, np.where(f > a, RULES.win, np.where(f == a, RULES.draw, 0)).astype(np.int16))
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
    waiting = cups.assocs_with_active_cups(w)
    for r in np.nonzero((state == 1) & (end < today))[0].tolist():
        if int(at.id[r]) in waiting:
            continue                      # season closes only after the association's cups are decided
        close_season(w, r)
    for r in np.nonzero((at.col("state") == 0) & (at.col("next_start") == today))[0].tolist():
        start_season(w, r)
    from . import continental
    continental.maybe_start(w, rt)
    play_day(w)
    cups.advance_cups(w, rt)
