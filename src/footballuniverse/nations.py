"""National teams: 211 teams, head coaches, citizenships and eligibility, call-ups, international windows, friendlies,
qualifying groups, finals tournaments (World Championship + continental championships), dynamic Elo rating.

Design
* A national team is a ``Kind.TEAM`` entity (table ``nteams``). It has NO players of its own: during an international window
  the squad is ``nt_squad`` = ordinary club players (same person_id) called up. ``Runtime.refresh`` overlays the squads on
  ``rt.grp`` under the team id, so the normal match engine fields them; ``pstats`` rows keyed by the team id are the
  international statistics (caps = apps, goals, minutes). Nothing is duplicated.
* International windows (and tournament blocks) are *blackout days* for every club competition: leagues, cups and continental
  matches are never scheduled in them, so a called-up player can never play two matches at once.
* Eligibility: birth association (``persons.nation_assoc``) plus rows of ``citizen``. SIMPLIFIED rule (not FIFA's full
  regulations): friendlies never bind a player; the first *competitive* appearance for a team binds him to it.
* Everything here is a SYNTHETIC approximation: window dates, field sizes, qualification slots (World Cup slots follow the
  published 2026 allocation by confederation, the qualifying path itself is synthetic), tie-breaks, K-factors.
* Not modelled yet (needs the match-simulation upgrade): fatigue from club minutes, injuries, suspensions, substitutions.
"""
from __future__ import annotations

import datetime as _dt
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .ids import Kind
from .state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, STAFF_NT_COACH

FORMAT_ORIGIN = "synthetic approximation, not a verified regulation"
FRIENDLY_NAME = "International Friendlies"
MIN_CLUB_SQUAD = 14                # a club keeps its called-up players only if it would otherwise drop below this
MIN_POOL = 14                      # fewer eligible players -> the team does not enter competitions ("inactive")
SQUAD = (3, 7, 7, 6)               # GK, DEF, MID, FWD
WINDOW_STARTS = ((3, 20), (6, 1), (9, 3), (10, 8), (11, 12))
K_BY_TIER = {1: 60.0, 2: 40.0, 3: 20.0}
# finals tournaments: year%4, month, day, field, groups.  The World Cup slots follow the published 2026 allocation.
WORLD_CUP = dict(name="World Championship", mod=2, start=(6, 11), field=48, groups=12,
                 slots={"UEFA": 16, "CAF": 9, "AFC": 8, "CONMEBOL": 6, "CONCACAF": 6, "OFC": 1})
CONTINENTAL = {"UEFA": dict(mod=0, start=(6, 14), field=24, groups=6), "CONMEBOL": dict(mod=0, start=(6, 20), field=16, groups=4),
               "OFC": dict(mod=0, start=(6, 25), field=8, groups=2), "CAF": dict(mod=3, start=(1, 13), field=24, groups=6),
               "AFC": dict(mod=3, start=(1, 12), field=24, groups=6), "CONCACAF": dict(mod=3, start=(6, 21), field=16, groups=4)}
HORIZON_YEARS = 4


# ---------------------------------------------------------------------------------------------------------- calendar
# FIFA windows are data (data/intl_calendar_v1.json: the real 2026-2030 calendar, projected after it, SYNTHETIC before it).
# A window blocks every CLUB match in the world. A finals tournament blocks only the clubs of its own confederation (the World
# Cup: all), and only when the world actually holds that edition (``blocked_days``). ``is_blackout`` without a world is the
# conservative union of every possible block (used by world-less planning helpers and tests).
_CAL = Path(__file__).parent / "data" / "intl_calendar_v1.json"


@lru_cache(maxsize=None)
def calendar_data() -> dict:
    return json.loads(_CAL.read_text(encoding="utf-8"))


def _monday_on_or_after(dt: _dt.date) -> _dt.date:
    return dt + _dt.timedelta(days=(7 - dt.weekday()) % 7)


@lru_cache(maxsize=None)
def fifa_windows(year: int) -> tuple:
    """((first day, last day, status), ...) of the international windows starting in ``year``."""
    lst = calendar_data()["fifa_windows"]["windows"]
    parsed = [(_dt.date.fromisoformat(x["start"]), _dt.date.fromisoformat(x["end"]), x["status"]) for x in lst]
    years = sorted({s.year for s, _, _ in parsed})
    if years[0] <= year <= years[-1]:
        return tuple((s.toordinal(), e.toordinal(), st) for s, e, st in parsed if s.year == year)
    if year > years[-1]:
        out = []
        for s, e, _ in parsed:
            if s.year != years[-1]:
                continue
            t = _dt.date(year, s.month, s.day)
            t -= _dt.timedelta(days=t.weekday())                 # Monday of that week
            out.append((t.toordinal(), t.toordinal() + (e - s).days, "SYNTHETIC"))
        return tuple(out)
    out = []
    for month, dmin in WINDOW_STARTS:                             # before the data: the older synthetic rule
        if month == 6 and year % 4 != 1:
            continue
        st = _monday_on_or_after(_dt.date(year, month, dmin)).toordinal()
        out.append((st, st + 6, "SYNTHETIC"))
    return tuple(out)


@lru_cache(maxsize=None)
def window_days(year: int) -> frozenset:
    s: set = set()
    for a, b, _ in fifa_windows(year):
        s.update(range(a, b + 1))
    return frozenset(s)


def in_window(day: int) -> bool:
    y = _dt.date.fromordinal(int(day)).year
    return day in window_days(y) or day in window_days(y - 1)       # a window may run over New Year


@lru_cache(maxsize=None)
def _blackouts(year: int) -> frozenset:
    """World-less conservative union: windows + every tournament block the world's calendar could hold (all confederations)."""
    s: set = set(window_days(year))
    d = _dt.date
    if year % 4 == 2:
        s.update(range(d(year, 6, 8).toordinal(), d(year, 7, 14).toordinal()))
    if year % 4 in (0, 3):
        s.update(range(d(year, 6, 10).toordinal(), d(year, 7, 11).toordinal()))
    if year % 4 == 3:
        s.update(range(d(year, 1, 8).toordinal(), d(year, 2, 10).toordinal()))
    return frozenset(s)


def is_blackout(day: int) -> bool:
    return day in _blackouts(_dt.date.fromordinal(int(day)).year)


def tournament_blocks(w) -> list:
    """[(confed_id (0 = all), first day, last day, comp_id, season)] of the finals tournaments the world holds."""
    ed = w.tables["nt_edition"]
    cfg = calendar_data()["tournament_blocks"]
    spans = {int(k): v for k, v in cfg["span_days_by_field"].items()}
    out = []
    for i in np.nonzero(ed.col("etype") == 0)[0].tolist() if ed.n else []:
        field = int(ed.cols["field"][i])
        span = spans.get(field) or spans[min(spans, key=lambda k: abs(k - field))]
        s = int(ed.cols["start_day"][i])
        out.append((int(ed.cols["confed_id"][i]), s - int(cfg["lead_days"]), s + span, int(ed.cols["comp_id"][i]), int(ed.cols["season"][i])))
    return out


def blocked_days(w, confed_id: int) -> frozenset:
    """Tournament-block days for the clubs of one confederation (windows are separate: ``in_window``)."""
    out: set = set()
    for conf, a, b, _, _ in tournament_blocks(w):
        if conf in (0, confed_id):
            out.update(range(a, b + 1))
    return frozenset(out)


@lru_cache(maxsize=None)
def window_starts(year: int) -> tuple:
    return tuple(a for a, _, _ in fifa_windows(year))


def matchdays(from_day: int, years: int = 3) -> list:
    y0 = _dt.date.fromordinal(from_day).year
    out = []
    for y in range(y0, y0 + years + 1):
        for s in window_starts(y):
            for off in (3, 6):
                if s + off >= from_day:
                    out.append(s + off)
    return out


# ------------------------------------------------------------------------------------------------------------ lookups
def _maps(w) -> dict:
    nt, at = w.tables["nteams"], w.tables["assocs"]
    return {"team_of": {int(a): int(i) for a, i in zip(nt.col("assoc_id"), nt.ids())},
            "assoc_of": {int(i): int(a) for a, i in zip(nt.col("assoc_id"), nt.ids())}}


def team_of_assoc(w, aid: int) -> int:
    return _maps(w)["team_of"].get(int(aid), 0)


def _rows_of(pt, pids: np.ndarray) -> np.ndarray:
    ids = pt.ids()
    order = np.argsort(ids, kind="stable")
    pos = np.searchsorted(ids[order], pids)
    pos = np.minimum(pos, len(ids) - 1)
    rows = order[pos]
    ok = ids[rows] == pids
    return np.where(ok, rows, -1)


def ensure_comp(w, name: str, confed_id: int, tier: int) -> int:
    ct = w.tables["comps"]
    sel = np.nonzero((ct.col("kind") == 3) & (ct.col("confed_id") == confed_id) & (ct.col("tier") == tier))[0]
    for r in sel:
        if ct.str_cols["name"][int(r)] == name:
            return int(ct.id[int(r)])
    cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
    ct.append(np.array([cid]), assoc_id=0, confed_id=confed_id, tier=tier, kind=3, strength=90.0, origin=0, name=[name])
    return cid


def friendly_comp(w) -> int:
    return ensure_comp(w, FRIENDLY_NAME, 0, 3)


# --------------------------------------------------------------------------------------------------------- eligibility
def eligible_pairs(w) -> tuple:
    """(person rows, association ids) of every active player age 17-41 with every association he may represent."""
    pt, ct = w.tables["persons"], w.tables["citizen"]
    today = w.calendar.today
    age = (today - pt.col("birth_day")) / 365.25
    ok = (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0) & (pt.col("position") < 4) & (age >= 17) & (age <= 41)
    rows = np.nonzero(ok)[0]
    assoc = pt.col("nation_assoc")[rows]
    if ct.n:
        crow = _rows_of(pt, ct.col("person_id"))
        good = (crow >= 0)
        good[good] = ok[crow[good]]
        rows = np.concatenate([rows, crow[good]])
        assoc = np.concatenate([assoc, ct.col("assoc_id")[good]])
    return rows, assoc


def _tied(w) -> dict:
    """person id -> team id for players with a competitive appearance for a national team."""
    ps, nt, ctb = w.tables["pstats"], w.tables["nteams"], w.tables["comps"]
    if not ps.n or not nt.n:
        return {}
    fr = friendly_comp(w)
    m = np.isin(ps.col("club_id"), nt.ids()) & (ps.col("comp_id") != fr) & (ps.col("apps") > 0)
    idx = np.nonzero(m)[0]
    return {int(p): int(t) for p, t in zip(ps.cols["person_id"][idx], ps.cols["club_id"][idx])}


# ---------------------------------------------------------------------------------------------------------------- init
def _names(rng, n: int) -> list:
    from .db.generator import _names as gen
    return gen(rng, n, ())


def _new_coach(w, aid: int, team: int, rng) -> int:
    pt, at = w.tables["persons"], w.tables["assocs"]
    pid = int(w.ids.allocate_many(Kind.PERSON, 1)[0])
    age = float(rng.uniform(40, 64))
    skill = int(np.clip(rng.normal(64, 14), 30, 95))
    pt.append(np.array([pid]), birth_day=int(w.calendar.today - age * 365.25), ability=skill, potential=skill, club_id=0, status=ACTIVE,
              created_day=w.calendar.today, retired_day=0, nation_assoc=aid, role=ROLE_STAFF, position=4,
              staff_role=STAFF_NT_COACH, origin=0, name=_names(rng, 1))
    w.tables["nt_coach"].append(w.ids.allocate_many(Kind.RECORD, 1), team_id=team, person_id=pid, from_day=w.calendar.today, to_day=0)
    w.version += 1
    return pid


def init(w) -> None:
    nt, at, pt, cz = w.tables["nteams"], w.tables["assocs"], w.tables["persons"], w.tables["citizen"]
    if nt.n or not at.n:
        return
    rng = w.rng.get("nations")
    aids = at.ids()
    tids = w.ids.allocate_many(Kind.TEAM, len(aids))
    nt.append(tids, assoc_id=aids, elo=1500.0, elo_peak=1500.0, active=0)
    # citizenships: real data brings its own (loader); synthetic players get second citizenships (~6%)
    if True:
        syn = np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("origin") == 0) & (pt.col("status") == ACTIVE))[0]
        pick = syn[rng.random(len(syn)) < 0.06]
        conf = at.col("confed_id")
        nat_row = np.searchsorted(aids, pt.col("nation_assoc")[pick])
        other = np.empty(len(pick), dtype=np.int64)
        for i, (r, nr) in enumerate(zip(pick, nat_row)):
            same = np.nonzero(conf == conf[nr])[0] if rng.random() < 0.6 else np.arange(len(aids))
            other[i] = aids[same[rng.integers(0, len(same))]]
        keep = other != pt.col("nation_assoc")[pick]
        cz.append(w.ids.allocate_many(Kind.RECORD, int(keep.sum())), person_id=pt.ids()[pick][keep], assoc_id=other[keep],
                  basis=rng.choice([1, 2], int(keep.sum())).astype(np.int8), since=int(w.calendar.today))
    for i, aid in enumerate(aids.tolist()):
        nt.cols["coach"][i] = _new_coach(w, aid, int(tids[i]), rng)
    recompute_ratings(w, initial=True)
    w.log_event("NationalTeamsCreated", {"teams": int(len(aids)), "rating": "Elo, initialised from the quality of eligible players",
                                         "format_origin": FORMAT_ORIGIN})


def recompute_ratings(w, initial: bool = False) -> None:
    nt, pt = w.tables["nteams"], w.tables["persons"]
    rows, assoc = eligible_pairs(w)
    ab = pt.cols["ability"][rows].astype(np.float64)
    o = np.lexsort((-ab, assoc))
    assoc_s, ab_s = assoc[o], ab[o]
    uniq, start = np.unique(assoc_s, return_index=True)
    ends = np.append(start[1:], len(assoc_s))
    pool = {int(a): ab_s[s:e] for a, s, e in zip(uniq, start, ends)}
    means = {a: float(v[:23].mean()) for a, v in pool.items() if len(v) >= MIN_POOL}
    mu = np.mean(list(means.values())) if means else 0.0
    sd = np.std(list(means.values())) or 1.0
    for i in range(nt.n):
        a = int(nt.cols["assoc_id"][i])
        act = a in means
        nt.cols["active"][i] = 1 if act else 0
        if initial:
            e = 1500.0 + 130.0 * (means[a] - mu) / sd if act else 1000.0
            nt.cols["elo"][i] = nt.cols["elo_peak"][i] = e


# ------------------------------------------------------------------------------------------------------------ call-ups
def overlay_squads(rt) -> None:
    w = rt.w
    sq, pt = w.tables["nt_squad"], w.tables["persons"]
    if not sq.n:
        return
    rows = _rows_of(pt, sq.col("person_id"))
    teams = sq.col("team_id")
    ok = rows >= 0
    for t in np.unique(teams[ok]).tolist():
        rt.grp[int(t)] = rows[ok & (teams == t)]
    # a called-up player is away from his club for the whole call-up: windows close every club calendar anyway, but a finals
    # tournament closes only its own confederation's clubs (a club elsewhere keeps playing without him). A club left with
    # fewer than MIN_CLUB_SQUAD players keeps its squad (labelled limitation: no emergency registrations yet).
    away = set(rows[ok].tolist())
    if away:
        clubs = pt.cols["club_id"][rows[ok]]
        for c in np.unique(clubs).tolist():
            g = rt.grp.get(int(c))
            if g is None:
                continue
            keep = g[~np.isin(g, rows[ok])]
            if len(keep) >= MIN_CLUB_SQUAD:
                rt.grp[int(c)] = keep


def expire_squads(w) -> None:
    sq = w.tables["nt_squad"]
    if not sq.n:
        return
    keep = np.nonzero(sq.col("until") >= w.calendar.today)[0]
    if len(keep) == sq.n:
        return
    t, p, u = sq.cols["team_id"][keep].copy(), sq.cols["person_id"][keep].copy(), sq.cols["until"][keep].copy()
    ids = sq.id[keep].copy()
    sq.n = 0
    if len(keep):
        sq.append(ids, team_id=t, person_id=p, until=u)
    w.version += 1


def callup(w, teams: list, until: int, reset: bool = True, force: bool = False) -> list:
    """Select squads for ``teams`` (strongest first). Returns the teams that got a valid squad. A player is in at most one squad.
    ``force``: the teams have a match scheduled (emergency call-up from the match day), so a team whose pool fell below the minimum
    after it entered a competition (flag ``active`` recomputed to 0) is still completed with labelled synthetic players (D-039)
    instead of leaving the match without a side (2026-12-04: Turkmenistan, real world, third season)."""
    nt, pt, sq = w.tables["nteams"], w.tables["persons"], w.tables["nt_squad"]
    expire_squads(w)
    rng = w.rng.get("nations")
    rows, assoc = eligible_pairs(w)
    tied = _tied(w)
    pid = pt.ids()[rows]
    if tied:
        tied_assoc = {t: int(nt.cols["assoc_id"][nt.row(t)]) for t in set(tied.values())}
        keep = np.array([(int(p) not in tied) or tied_assoc[tied[int(p)]] == int(a) for p, a in zip(pid, assoc)], dtype=bool)
        rows, assoc = rows[keep], assoc[keep]
    ab = pt.cols["ability"][rows].astype(np.float64)
    pos = pt.cols["position"][rows]
    order_team = sorted(teams, key=lambda t: -float(nt.cols["elo"][nt.row(t)]))      # strongest teams choose first
    taken = np.zeros(pt.n, dtype=bool)
    if not reset and sq.n:
        er = _rows_of(pt, sq.col("person_id"))
        taken[er[er >= 0]] = True
    by_assoc: dict = {}
    for i, a in enumerate(assoc.tolist()):
        by_assoc.setdefault(a, []).append(i)
    if reset:
        sq.n = 0
    out_t, out_p = [], []
    got = []
    team_of = {}                                       # person row -> team that called him up in this call
    fill = _fill_rows(w)
    for t in order_team:
        a = int(nt.cols["assoc_id"][nt.row(t)])
        idx = np.array(by_assoc.get(a, []), dtype=np.int64)
        idx = idx[~taken[rows[idx]]] if len(idx) else idx
        if len(idx) < SQUAD_SIZE:
            idx = _repair_pool(w, t, a, idx, rows, assoc, by_assoc, taken, team_of, out_t, out_p, tied, ab)
        if len(idx) < MIN_POOL and not nt.cols["active"][nt.row(t)] and not force:
            continue                                   # inactive team (no competitions): never padded
        if len(idx) < MIN_POOL:
            # real coverage is not enough: labelled synthetic players of this association complete the pool (D-039)
            own = [r for r in fill.get(a, []) if not taken[r]]
            if len(own) + len(idx) < MIN_POOL:
                _create_fill(w, a, MIN_POOL - len(own) - len(idx), idx, rows, ab)
                if len(taken) < pt.n:
                    taken = np.concatenate([taken, np.zeros(pt.n - len(taken), dtype=bool)])
                fill = _fill_rows(w)
                own = [r for r in fill.get(a, []) if not taken[r]]
            base = len(rows)
            rows = np.concatenate([rows, np.array(own, dtype=np.int64)])
            assoc = np.concatenate([assoc, np.full(len(own), a, dtype=assoc.dtype)])
            ab = np.concatenate([ab, pt.cols["ability"][np.array(own, dtype=np.int64)].astype(np.float64)])
            pos = np.concatenate([pos, pt.cols["position"][np.array(own, dtype=np.int64)]])
            idx = np.concatenate([idx, np.arange(base, base + len(own), dtype=np.int64)])
        if len(idx) < MIN_POOL:
            continue
        comp = float(pt.cols["ability"][pt.row(int(nt.cols["coach"][nt.row(t)]))]) / 100.0
        score = ab[idx] + rng.normal(0, 1, len(idx)) * (1.0 - comp) * 14.0       # a weaker coach misjudges players
        sc = dict(zip(idx.tolist(), score.tolist()))
        chosen = []
        for p, need in enumerate(SQUAD):
            sel = sorted(idx[pos[idx] == p].tolist(), key=lambda i: (-sc[i], i))
            chosen.extend(sel[:need])
        if len(chosen) < 23:
            cs = set(chosen)
            rest = sorted((i for i in idx.tolist() if i not in cs), key=lambda i: (-sc[i], i))
            chosen.extend(rest[:23 - len(chosen)])
        for i in chosen:
            taken[rows[i]] = True
            team_of[int(rows[i])] = t
            out_t.append(t); out_p.append(int(pt.ids()[rows[i]]))
        got.append(t)
    if out_t:
        sq.append(w.ids.allocate_many(Kind.RECORD, len(out_t)), team_id=np.array(out_t), person_id=np.array(out_p),
                  until=until)
    w.version += 1
    return got


SQUAD_SIZE = sum(SQUAD)


def _repair_pool(w, t, a, idx, rows, assoc, by_assoc, taken, team_of, out_t, out_p, tied, ab):
    """A team short of players gets back dual nationals (not tied by a competitive cap) that a stronger team called up,
    as long as that team can replace each of them from its own untaken pool (best replacement first). Returns the new
    candidate index array for ``t``."""
    pt = w.tables["persons"]
    nt = w.tables["nteams"]
    have = list(idx.tolist())
    cands = [i for i in by_assoc.get(a, []) if taken[rows[i]] and int(rows[i]) in team_of and team_of[int(rows[i])] != t]
    cands.sort(key=lambda i: -ab[i])
    for i in cands:
        if len(have) >= SQUAD_SIZE:
            break
        r = int(rows[i])
        other = team_of[r]
        pid = int(pt.ids()[r])
        if tied.get(pid) == other:
            continue
        a2 = int(nt.cols["assoc_id"][nt.row(other)])
        mine = {int(rows[x]) for x in have}
        repl = [j for j in by_assoc.get(a2, []) if not taken[rows[j]] and int(rows[j]) not in mine]
        if not repl:
            continue
        j = max(repl, key=lambda j: (ab[j], -j))
        k = next(k for k in range(len(out_p)) if out_p[k] == pid and out_t[k] == other)
        out_p[k] = int(pt.ids()[rows[j]])
        taken[rows[j]] = True
        team_of[int(rows[j])] = other
        taken[r] = False
        team_of.pop(r)
        have.append(i)
        w.log_event("NationalPoolRepaired", {"team": int(t), "player": pid, "released_by": int(other),
                                             "replacement": int(pt.ids()[rows[j]])})
    return np.array(have, dtype=np.int64)


def _fill_rows(w) -> dict:
    """assoc -> person rows of the ACTIVE labelled synthetic national-pool players (meta ``nt_pool_fill``)."""
    pt = w.tables["persons"]
    out: dict = {}
    for pid, a in (w.meta.get("nt_pool_fill") or {}).items():
        if pt.has(int(pid)):
            r = pt.row(int(pid))
            if pt.cols["status"][r] == ACTIVE:
                out.setdefault(int(a), []).append(int(r))
    return out


def _create_fill(w, a: int, n: int, idx, rows, ab) -> None:
    """Create ``n`` labelled SYNTHETIC players for association ``a`` (no club; positions completing the squad shape;
    level just below the association's own real pool, or a low default when it has none). Never copies a person."""
    pt = w.tables["persons"]
    rng = w.rng.get("nations")
    level = float(np.percentile(ab[idx], 25)) - 3.0 if len(idx) else 42.0
    have = np.bincount(pt.cols["position"][rows[idx]].astype(np.int64), minlength=4) if len(idx) else np.zeros(4, dtype=np.int64)
    want = []
    for p, need in enumerate(SQUAD):
        want += [p] * max(0, need - int(have[p]))
    while len(want) < n:
        want.append(len(want) % 4)
    want = want[:n]
    pids = w.ids.allocate_many(Kind.PERSON, n)
    age = rng.uniform(19, 32, n)
    skill = np.clip(rng.normal(level, 4.0, n), 25, 90).astype(np.int64)
    pt.append(pids, birth_day=(w.calendar.today - age * 365.25).astype(np.int64), ability=skill, potential=skill, club_id=0,
              status=ACTIVE, created_day=w.calendar.today, retired_day=0, nation_assoc=a, role=ROLE_PLAYER,
              position=np.array(want, dtype=np.int64), staff_role=0, origin=0, name=_names(rng, n))
    reg = w.meta.setdefault("nt_pool_fill", {})
    for p in pids.tolist():
        reg[str(int(p))] = int(a)
    w.version += 1
    w.log_event("SyntheticNationalPoolPlayers", {"assoc_id": int(a), "players": [int(p) for p in pids.tolist()],
                                                 "reason": "eligible real players insufficient for a squad (coverage limit)",
                                                 "label": "synthetic, generated; not real persons"})


# ------------------------------------------------------------------------------------------------------------- matches
def _add_match(w, rt, comp: int, season: int, rnd: int, day: int, h: int, a: int, hrow: int = -1, arow: int = -1, neutral: int = 0) -> int:
    mt = w.tables["matches"]
    m0 = mt.n
    mt.append(w.ids.allocate_many(Kind.MATCH, 1), comp_id=comp, season=season, round=rnd, day=day, home=h, away=a, hg=0, ag=0,
              status=0, hrow=hrow, arow=arow, neutral=neutral)
    rt.add_pending(np.array([m0]), np.array([day]))
    return m0


def schedule_friendlies(w, rt, mds: list, rnd: int, available: set) -> int:
    nt = w.tables["nteams"]
    rng = w.rng.get("nations")
    comp = friendly_comp(w)
    year = _dt.date.fromordinal(mds[0]).year
    n = 0
    for md in mds:
        free = [int(t) for t, act in zip(nt.ids(), nt.col("active")) if act and int(t) in available and int(t) not in rt.busy.get(md, ())]
        if len(free) < 2:
            continue
        elo = np.array([float(nt.cols["elo"][nt.row(t)]) for t in free]) + rng.normal(0, 60, len(free))
        order = np.argsort(-elo)
        for k in range(0, len(order) - 1, 2):
            a, b = free[order[k]], free[order[k + 1]]
            if rng.random() < 0.5:
                a, b = b, a
            _add_match(w, rt, comp, year, rnd, md, a, b)
            n += 1
    return n


# --------------------------------------------------------------------------------------------------------------- Elo
def after_matches(w, rows: np.ndarray, hg: np.ndarray, ag: np.ndarray) -> None:
    nt = w.tables["nteams"]
    if not nt.n:
        return
    mt, ct = w.tables["matches"], w.tables["comps"]
    comp = mt.cols["comp_id"][rows]
    kinds = {int(c): int(ct.cols["kind"][ct.row(int(c))]) for c in np.unique(comp)}
    for i, r in enumerate(rows.tolist()):
        if kinds[int(comp[i])] != 3:
            continue
        h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
        rh, ra = nt.row(h), nt.row(a)
        tier = int(ct.cols["tier"][ct.row(int(comp[i]))])
        dr = float(nt.cols["elo"][rh]) - float(nt.cols["elo"][ra]) + (0.0 if mt.cols["neutral"][r] else 60.0)
        exp = 1.0 / (1.0 + 10.0 ** (-dr / 400.0))
        g1, g2 = int(hg[i]), int(ag[i])
        res = 1.0 if g1 > g2 else 0.5 if g1 == g2 else 0.0
        gd = abs(g1 - g2)
        mult = 1.0 if gd <= 1 else 1.5 if gd == 2 else (11.0 + gd) / 8.0
        delta = K_BY_TIER.get(tier, 20.0) * mult * (res - exp)
        nt.cols["elo"][rh] += delta
        nt.cols["elo"][ra] -= delta
        nt.cols["elo_peak"][rh] = max(nt.cols["elo_peak"][rh], nt.cols["elo"][rh])
        nt.cols["elo_peak"][ra] = max(nt.cols["elo_peak"][ra], nt.cols["elo"][ra])
        for rr, f, g in ((rh, g1, g2), (ra, g2, g1)):
            nt.cols["games"][rr] += 1
            nt.cols["gf"][rr] += f
            nt.cols["ga"][rr] += g
            nt.cols["won"][rr] += f > g
            nt.cols["drawn"][rr] += f == g
            nt.cols["lost"][rr] += f < g


# ----------------------------------------------------------------------------------------------------------- editions
def _confed_code(w, cid: int) -> str:
    cf = w.tables["confeds"]
    return cf.str_cols["code"][cf.row(cid)]


def _confed_ids(w) -> dict:
    cf = w.tables["confeds"]
    return {cf.str_cols["code"][i]: int(cf.id[i]) for i in range(cf.n)}


def _active_teams(w, confed_id: int | None = None, exclude=()) -> list:
    nt, at = w.tables["nteams"], w.tables["assocs"]
    out = []
    for i in range(nt.n):
        if not nt.cols["active"][i]:
            continue
        ar = at.row(int(nt.cols["assoc_id"][i]))
        if confed_id is not None and int(at.cols["confed_id"][ar]) != confed_id:
            continue
        if int(nt.id[i]) in exclude:
            continue
        out.append(int(nt.id[i]))
    return out


def _pick_host(w, teams: list, rng) -> int:
    nt = w.tables["nteams"]
    if not teams:
        return 0
    wgt = np.array([max(1.0, float(nt.cols["elo"][nt.row(t)]) - 1100.0) for t in teams])
    return int(teams[int(rng.choice(len(teams), p=wgt / wgt.sum()))])


def plan_editions(w) -> None:
    ed, ct = w.tables["nt_edition"], w.tables["comps"]
    today = w.calendar.today
    year = _dt.date.fromordinal(today).year
    ids = _confed_ids(w)
    rng = w.rng.get("nations")
    have = {(int(c), int(s), int(e)) for c, s, e in zip(ed.col("comp_id"), ed.col("season"), ed.col("etype"))}
    specs = []
    for E in range(year, year + HORIZON_YEARS + 1):
        if E % 4 == WORLD_CUP["mod"]:
            specs.append((E, ensure_comp(w, WORLD_CUP["name"], 0, 1), 0, WORLD_CUP["start"], WORLD_CUP["field"], WORLD_CUP["groups"], None))
        for code, cfg in CONTINENTAL.items():
            if E % 4 == cfg["mod"]:
                specs.append((E, ensure_comp(w, f"{code} Championship", ids[code], 1), ids[code], cfg["start"], cfg["field"], cfg["groups"], code))
    for E, comp, conf, (mo, dy), field, groups, code in specs:
        if (comp, E, 0) in have:
            continue
        start = _dt.date(E, mo, dy).toordinal()
        if start <= today:
            continue
        qstart = _dt.date(E - 2 if (code is None or mo < 6) else E - 1, 3, 1).toordinal()
        pool = _active_teams(w, conf if conf else None)
        host = _pick_host(w, pool, rng)
        ed.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=E, etype=0, confed_id=conf, parent=0, field=field,
                  groups=groups, slots=field, host=host, start_day=start, qual_start=qstart, phase=0)
        names = [(c, ids[c]) for c in ids] if code is None else [(code, conf)]
        for cc, cid in names:
            n_conf = len(_active_teams(w, cid))
            slots = WORLD_CUP["slots"][cc] if code is None else field
            qc = ensure_comp(w, f"{cc} {'World Cup' if code is None else 'Championship'} Qualifiers", cid, 2)
            ed.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=qc, season=E, etype=1, confed_id=cid, parent=comp, field=n_conf,
                      groups=0, slots=slots, host=host, start_day=start, qual_start=qstart,
                      phase=(3 if qstart <= today else 0))       # qualifiers that should already be under way: seeded by rating
        w.log_event("EditionPlanned", {"comp_id": comp, "season": E, "host": host, "start": start, "field": field,
                                       "format_origin": FORMAT_ORIGIN})


def start_qualifiers(w, rt, ei: int) -> None:
    ed, nt, st, mt, cups = w.tables["nt_edition"], w.tables["nteams"], w.tables["standings"], w.tables["matches"], w.tables["cups"]
    from .competitions import league_rounds
    from . import cups as C
    comp, E, conf = int(ed.cols["comp_id"][ei]), int(ed.cols["season"][ei]), int(ed.cols["confed_id"][ei])
    host = int(ed.cols["host"][ei])
    teams = _active_teams(w, conf, exclude=(host,))
    ed.cols["phase"][ei] = 1
    if len(teams) < 4:
        ed.cols["phase"][ei] = 3
        return
    g = max(1, -(-len(teams) // 5))
    elo = np.array([float(nt.cols["elo"][nt.row(t)]) for t in teams])
    order = [teams[i] for i in np.argsort(-elo, kind="stable")]
    groups = [[] for _ in range(g)]
    rng = w.rng.get("nations")
    for rnd0 in range(-(-len(order) // g)):
        chunk = order[rnd0 * g:(rnd0 + 1) * g]
        gi = rng.permutation(g)[:len(chunk)]
        for t, k in zip(chunk, gi.tolist()):
            groups[k].append(t)
    mds = matchdays(w.calendar.today + 1)
    last = 0
    sprow = st.n
    for gi, mem in enumerate(groups):
        mem_a = np.array(mem, dtype=np.int64)
        base = st.n
        st.append(w.ids.allocate_many(Kind.RECORD, len(mem)), comp_id=comp, season=E, club_id=mem_a, grp=gi + 1)
        p = 0
        for r, pairs in enumerate(league_rounds(len(mem), True)):
            while p < len(mds) and any(t in rt.busy.get(mds[p], ()) for t in mem):
                p += 1
            if p >= len(mds):
                break
            day = mds[p]
            p += 1
            m0 = mt.n
            mt.append(w.ids.allocate_many(Kind.MATCH, len(pairs)), comp_id=comp, season=E, round=r + 1, day=day, home=mem_a[pairs[:, 0]],
                      away=mem_a[pairs[:, 1]], hg=0, ag=0, status=0, hrow=base + pairs[:, 0], arow=base + pairs[:, 1])
            rt.add_pending(np.arange(m0, mt.n), np.full(len(pairs), day))
            last = max(last, day)
    cups.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=E, base_day=last, rounds=1, cur_round=0, round_last=last,
                state=0, entrants=len(teams), ctype=C.CUP_NT_QUAL, ngroups=g, **C.cfg_columns(C.FORMATS[C.CUP_NT_QUAL]))
    w.log_event("QualifiersStarted", {"comp_id": comp, "season": E, "teams": len(teams), "groups": g, "slots": int(ed.cols["slots"][ei]),
                                      "format_origin": FORMAT_ORIGIN})


def finish_qualifiers(w, rt, ci: int) -> None:
    cups, mt, sd, ed, nq = w.tables["cups"], w.tables["matches"], w.tables["standings"], w.tables["nt_edition"], w.tables["nt_qual"]
    comp, E = int(cups.cols["comp_id"][ci]), int(cups.cols["season"][ci])
    gm = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == E))[0]
    if not len(gm) or not (mt.col("status")[gm] == 1).all():
        return
    ei = int(np.nonzero((ed.col("comp_id") == comp) & (ed.col("season") == E) & (ed.col("etype") == 1))[0][0])
    rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == E))[0]
    cand = []
    for gno in sorted(set(sd.cols["grp"][rows].tolist())):
        r = rows[sd.cols["grp"][rows] == gno]
        gd = sd.cols["gf"][r].astype(np.int64) - sd.cols["ga"][r]
        o = np.lexsort((sd.cols["club_id"][r], -sd.cols["gf"][r], -gd, -sd.cols["pts"][r]))
        for pos, i in enumerate(r[o].tolist()):
            pl = max(1, int(sd.cols["played"][i]))
            cand.append((pos, -sd.cols["pts"][i] / pl, -int(gd[o][pos]) / pl, int(sd.cols["club_id"][i])))
    cand.sort()
    host = int(ed.cols["host"][ei])
    slots = int(ed.cols["slots"][ei]) - (1 if host and host in _active_teams(w, int(ed.cols["confed_id"][ei])) else 0)
    q = [c[3] for c in cand[:max(0, slots)]]
    parent = int(ed.cols["parent"][ei])
    if q:
        nq.append(w.ids.allocate_many(Kind.RECORD, len(q)), comp_id=parent, season=E, team_id=np.array(q), via=1)
    cups.cols["state"][ci] = 1
    ed.cols["phase"][ei] = 3
    w.log_event("QualifiersFinished", {"comp_id": comp, "season": E, "qualified": [int(x) for x in q]})


def start_finals(w, rt, ei: int) -> None:
    ed, nt, st, mt, cups, nq = (w.tables[k] for k in ("nt_edition", "nteams", "standings", "matches", "cups", "nt_qual"))
    from .competitions import league_rounds
    from .continental import _group_draw
    from . import cups as C
    comp, E, conf = int(ed.cols["comp_id"][ei]), int(ed.cols["season"][ei]), int(ed.cols["confed_id"][ei])
    host = int(ed.cols["host"][ei])
    field = int(ed.cols["field"][ei])
    ents = [(host, 0)] if host and nt.has(host) and nt.cols["active"][nt.row(host)] else []
    got = {t for t, _ in ents}
    qm = (nq.col("comp_id") == comp) & (nq.col("season") == E)
    for t in nq.cols["team_id"][np.nonzero(qm)[0]].tolist():
        if t not in got:
            ents.append((int(t), 1)); got.add(int(t))
    if len(ents) < field:                                         # seeded by rating: no qualification record available
        pool = sorted(_active_teams(w, conf if conf else None, exclude=got), key=lambda t: -float(nt.cols["elo"][nt.row(t)]))
        for t in pool[:field - len(ents)]:
            ents.append((t, 2)); got.add(t)
    field = (len(ents) // 4) * 4
    ed.cols["phase"][ei] = 2
    if field < 8:
        ed.cols["phase"][ei] = 3
        return
    ents = ents[:field]
    nq.append(w.ids.allocate_many(Kind.RECORD, 0), comp_id=comp, season=E, team_id=np.zeros(0, dtype=np.int64), via=0) if False else None
    ids_ = np.array([t for t, _ in ents], dtype=np.int64)
    elo = np.array([float(nt.cols["elo"][nt.row(int(t))]) for t in ids_])
    o = np.argsort(-elo, kind="stable")
    ids_ = ids_[o]
    at = w.tables["assocs"]
    confs = np.array([int(at.cols["confed_id"][at.row(int(nt.cols["assoc_id"][nt.row(int(t))]))]) for t in ids_])
    groups = field // 4
    hostpos = np.nonzero(ids_ == host)[0]
    g, clashes = _group_draw(w.rng.get("nations"), ids_, confs, groups)
    fmt = C.FORMATS[C.CUP_NT_FINAL]
    sched = league_rounds(4, False)
    base0 = st.n
    st.append(w.ids.allocate_many(Kind.RECORD, field), comp_id=comp, season=E, club_id=g.ravel(),
              grp=np.repeat(np.arange(1, groups + 1), 4).astype(np.int8))
    last = 0
    for gi in range(groups):
        gl = g[gi]
        b = base0 + gi * 4
        prev = 0
        for r, pairs in enumerate(sched):
            day = rt.free_day(gl, max(ed.cols["start_day"][ei] + 4 * r, prev + 3))
            prev = day
            m0 = mt.n
            mt.append(w.ids.allocate_many(Kind.MATCH, len(pairs)), comp_id=comp, season=E, round=r + 1, day=day, home=gl[pairs[:, 0]],
                      away=gl[pairs[:, 1]], hg=0, ag=0, status=0, hrow=b + pairs[:, 0], arow=b + pairs[:, 1], neutral=1)
            rt.add_pending(np.arange(m0, mt.n), np.full(len(pairs), day))
            last = max(last, day)
    nadv = 1 << int(np.ceil(np.log2(2 * groups)))
    cups.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=E, base_day=last + 3, rounds=C.n_rounds(nadv), cur_round=0,
                round_last=last, state=0, entrants=field, ctype=C.CUP_NT_FINAL, ngroups=groups, **C.cfg_columns(fmt))
    # squads for the whole tournament block
    callup(w, [int(t) for t in ids_], int(last + 40), reset=False)
    w.log_event("FinalsStarted", {"comp_id": comp, "season": E, "teams": int(field), "groups": int(groups), "host": host,
                                  "seeded_by_rating": int(sum(1 for _, v in ents if v == 2)), "group_clashes_by_confederation": int(clashes),
                                  "format_origin": FORMAT_ORIGIN})


# ------------------------------------------------------------------------------------------------------------ yearly
def yearly(w) -> None:
    nt, pt, cz = w.tables["nteams"], w.tables["persons"], w.tables["citizen"]
    rng = w.rng.get("nations")
    today = w.calendar.today
    nc = w.tables["nt_coach"]
    for i in range(nt.n):
        cr = pt.row(int(nt.cols["coach"][i]))
        age = (today - pt.cols["birth_day"][cr]) / 365.25
        if age > 68 or rng.random() < 0.07:
            t = int(nt.id[i])
            open_ = np.nonzero((nc.col("team_id") == t) & (nc.col("to_day") == 0))[0]
            nc.cols["to_day"][open_] = today
            nt.cols["coach"][i] = _new_coach(w, int(nt.cols["assoc_id"][i]), t, rng)
            w.log_event("CoachAppointed", {"team_id": t, "person_id": int(nt.cols["coach"][i])})
    # naturalisation (approximation of residence-based citizenship): ~0.3% of foreign-based adults, 5+ years in the world
    cl = w.tables["clubs"]
    age = (today - pt.col("birth_day")) / 365.25
    cand = np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0) & (age >= 24) & (age <= 33) &
                      (pt.col("created_day") <= today - 5 * 365))[0]
    pick = cand[rng.random(len(cand)) < 0.003]
    new_p, new_a = [], []
    have = {(int(p), int(a)) for p, a in zip(cz.col("person_id"), cz.col("assoc_id"))}
    for r in pick.tolist():
        a = int(cl.cols["assoc_id"][cl.row(int(pt.cols["club_id"][r]))])
        pid = int(pt.id[r])
        if a != int(pt.cols["nation_assoc"][r]) and (pid, a) not in have:
            new_p.append(pid); new_a.append(a)
    if new_p:
        cz.append(w.ids.allocate_many(Kind.RECORD, len(new_p)), person_id=np.array(new_p), assoc_id=np.array(new_a), basis=3, since=today)
        w.log_event("Naturalisations", {"count": len(new_p), "basis": "residence (approximation)"})


# ----------------------------------------------------------------------------------------------------------- system
def sys_nations(w) -> None:
    from .competitions import runtime
    at = w.tables["assocs"]
    if not at.n:
        return
    from . import regulations
    regulations.snapshot(w)                       # versioned competition rules are frozen into the world
    if not w.tables["nteams"].n:
        init(w)
    rt = runtime(w)
    rt.refresh()
    today = w.calendar.today
    d = _dt.date.fromordinal(today)
    nt, sq, ed = w.tables["nteams"], w.tables["nt_squad"], w.tables["nt_edition"]
    if d.month == 1 and d.day == 1 or not ed.n:
        plan_editions(w)
    if d.month == 7 and d.day == 1:
        yearly(w)
        recompute_ratings(w)
    expire_squads(w)
    # competition triggers
    for i in range(ed.n):
        ph = int(ed.cols["phase"][i])
        if ed.cols["etype"][i] == 1 and ph == 0 and ed.cols["qual_start"][i] <= today:
            start_qualifiers(w, rt, i)
        elif ed.cols["etype"][i] == 0 and ph < 2 and ed.cols["start_day"][i] <= today:
            start_finals(w, rt, i)
    # international windows
    if today in window_starts(d.year):
        year = d.year
        mds = [today + 3, today + 6]
        recompute_ratings(w)
        playing = set()
        for md in mds:
            playing |= set(rt.busy.get(md, ()))
        competitive = [t for t in playing if nt.has(t)]
        callup(w, competitive, today + 7, reset=False, force=True)  # teams with competitive matches choose first (and are always completed)
        rest = [int(t) for t, a in zip(nt.ids(), nt.col("active")) if a and int(t) not in set(competitive)]
        got = callup(w, rest, today + 7, reset=False)               # then the others; friendlies only for teams with a squad
        schedule_friendlies(w, rt, mds, window_starts(year).index(today) + 1, set(got))
