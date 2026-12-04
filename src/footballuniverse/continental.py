"""Continental club tournaments: qualification, slot allocation, seeded group draw, group stage, knockout.

Each confederation runs two tournaments per year (the generated "Champions Cup" tier 1 and "Second Cup" tier 2):
  qualification (previous league finish, association coefficient ranking) -> pot-seeded group draw (groups of 4, home and
  away) -> top two per group -> two-legged knockout (final single, neutral).

HONESTY NOTE: formats, slot tables, coefficient formula and prize amounts here are SYNTHETIC approximations. They are not
the regulations of UEFA/CONMEBOL/CAF/AFC/CONCACAF/OFC and every place that shows them labels them so (``FORMAT_ORIGIN``).
Real regulations are a later data task; everything below is data/constants, not logic, so they can be replaced.

All state lives in world tables (``cups`` with ctype=2 and a format snapshot, ``standings.grp`` for group tables, ``matches``
for every game), so a save taken mid-tournament resumes identically.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

from . import cups as C
from .competitions import league_rounds
from .ids import Kind

FORMAT_ORIGIN = "synthetic approximation, not a verified regulation"
START_MONTH, START_DAY = 9, 15          # one continental cycle per calendar year (synthetic)
GROUP_GAP = 14                          # days between group matchdays (Tuesdays when free)
KO_DELAY = 56                           # winter break between group stage and first knockout round
MAX_FIELD = 32
MIN_FIELD = 8
COEFF_YEARS = 5
PRIOR_ENTRIES = 4
# prize money as data: a future economy can turn these events into balance changes (nothing is paid out yet)
PRIZES = {1: {"group_stage": 2_000_000, "round_of": 1_000_000, "final_loser": 5_000_000, "winner": 10_000_000},
          2: {"group_stage": 500_000, "round_of": 250_000, "final_loser": 1_000_000, "winner": 2_500_000}}


def depth_allowed(rank: int, n: int) -> int:
    """How many clubs an association may send, by coefficient rank among its confederation (synthetic table)."""
    if rank < max(1, n // 4):
        return 4
    if rank < max(2, n // 2):
        return 3
    if rank < max(3, 3 * n // 4):
        return 2
    return 1


def _p2(n: int) -> int:
    return 1 << (int(n).bit_length() - 1) if n >= 1 else 0


def _club_assoc(w, ids) -> np.ndarray:
    cl = w.tables["clubs"]
    return np.array([int(cl.cols["assoc_id"][cl.row(int(c))]) for c in ids], dtype=np.int64)


def coefficients(w, season: int) -> dict:
    """Association coefficient = (points over the last 5 continental seasons + prior) / (club-entries + prior entries).
    The prior is derived from the association's configured strength so the ranking is defined in the first year."""
    at, ct, mt, sd = w.tables["assocs"], w.tables["comps"], w.tables["matches"], w.tables["standings"]
    prior = {int(at.id[r]): float(at.cols["strength"][r]) for r in range(at.n)}
    pts: dict = {}
    ent: dict = {}
    cont = ct.ids()[ct.col("kind") == 2]
    if len(cont) and mt.n:
        lo = season - COEFF_YEARS
        m = np.isin(mt.col("comp_id"), cont) & (mt.col("status") == 1) & (mt.col("season") >= lo) & (mt.col("season") < season)
        idx = np.nonzero(m)[0]
        if len(idx):
            h, a = mt.cols["home"][idx], mt.cols["away"][idx]
            hg, ag = mt.cols["hg"][idx], mt.cols["ag"][idx]
            hp = np.where(hg > ag, 2, np.where(hg == ag, 1, 0))
            ap = np.where(ag > hg, 2, np.where(hg == ag, 1, 0))
            clubs = np.concatenate([h, a]); p = np.concatenate([hp, ap])
            uc, inv = np.unique(clubs, return_inverse=True)
            tot = np.bincount(inv, weights=p)
            for c, t, aid in zip(uc.tolist(), tot.tolist(), _club_assoc(w, uc).tolist()):
                pts[aid] = pts.get(aid, 0.0) + t
        sm = np.isin(sd.col("comp_id"), cont) & (sd.col("grp") > 0) & (sd.col("season") >= lo) & (sd.col("season") < season)
        for aid in _club_assoc(w, sd.cols["club_id"][np.nonzero(sm)[0]]).tolist():
            ent[aid] = ent.get(aid, 0) + 1
    return {aid: (pts.get(aid, 0.0) + PRIOR_ENTRIES * prior[aid] * 0.08) / (ent.get(aid, 0) + PRIOR_ENTRIES) for aid in prior}


def _ranked_clubs(w, assoc_id: int) -> np.ndarray:
    """Clubs of the association's top league, best first: last completed season's table, else reputation (synthetic fallback)."""
    ct, cl, sr = w.tables["comps"], w.tables["clubs"], w.tables["season_results"]
    lg = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == 0) & (ct.col("tier") == 1))[0]
    at = w.tables["assocs"]
    from . import regulations
    if not len(lg) or regulations.qualifies_via_cup(w, at.str_cols["code"][at.row(assoc_id)]):
        # association without a national league (or whose rules say so): the national cup winner qualifies
        cu = w.tables["cups"]
        cp = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == 1) & (ct.col("tier") == 1))[0]
        if not len(cp) or not cu.n:
            return np.zeros(0, dtype=np.int64)
        s = np.nonzero((cu.col("comp_id") == int(ct.id[cp[0]])) & (cu.col("state") == 1))[0]
        if not len(s):
            return np.zeros(0, dtype=np.int64)
        last = s[np.argmax(cu.col("season")[s])]
        return np.array([int(cu.cols["winner"][last])], dtype=np.int64)
    comp = int(ct.id[lg[0]])
    order = np.zeros(0, dtype=np.int64)
    # league places belong to clubs REGISTERED with the organising association; a club of another association playing in this
    # pyramid (e.g. Vaduz in the Swiss league) qualifies through its own association's path
    if sr.n:
        m = sr.col("comp_id") == comp
        if m.any():
            last = sr.col("season")[m].max()
            idx = np.nonzero(m & (sr.col("season") == last))[0]
            order = sr.cols["club_id"][idx[np.argsort(sr.cols["pos"][idx], kind="stable")]]
    if not len(order):
        mem = np.nonzero((cl.col("comp_id") == comp) & (cl.col("alive") == 1))[0]
        order = cl.ids()[mem[np.lexsort((cl.ids()[mem], -cl.col("reputation")[mem]))]]
    code_of = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}

    def eligible(club: int) -> bool:
        r = cl.row(int(club))
        if cl.cols["alive"][r] != 1:
            return False
        if int(cl.cols["team_type"][r]) != 0:
            return False                     # reserve/B/youth teams never take an international club place (place passes on)
        reg_assoc = int(cl.cols["assoc_id"][r])
        if reg_assoc == assoc_id:
            return True
        # registered elsewhere: the registered association's cross-pyramid rule decides (default: own association only)
        return regulations.cross_pyramid_route(regulations.snapshot(w), code_of.get(reg_assoc, "")) in ("host_pyramid", "own_and_host")
    alive = np.array([eligible(c) for c in order], dtype=bool) if len(order) else np.zeros(0, dtype=bool)
    return order[alive]


def qualify(w, confed_id: int, season: int) -> tuple:
    """Ordered list of qualified clubs (best qualification first) and the coefficient map."""
    at = w.tables["assocs"]
    coef = coefficients(w, season)
    rows = np.nonzero(at.col("confed_id") == confed_id)[0]
    aids = [int(at.id[r]) for r in rows]
    aids.sort(key=lambda a: (-coef[a], a))
    ranked = {a: _ranked_clubs(w, a) for a in aids}
    n = len(aids)
    out: list = []
    for d in range(1, 7):
        for rank, a in enumerate(aids):
            if len(ranked[a]) >= d and (d <= depth_allowed(rank, n) or len(out) < MIN_FIELD * 2 and d <= 6):
                out.append(int(ranked[a][d - 1]))
    return out, coef


def _group_draw(rng, field: np.ndarray, assoc: np.ndarray, groups: int) -> tuple:
    """Pot-seeded draw: ``field`` ordered strongest first, pot k = k-th slice of ``groups`` clubs; each group takes one per
    pot. Same-association clashes inside a group are minimised by repeated shuffling (reported, not hidden)."""
    best, best_c = None, 10 ** 9
    for _ in range(60):
        g = np.zeros((groups, 4), dtype=np.int64)
        for pot in range(4):
            sl = field[pot * groups:(pot + 1) * groups]
            g[:, pot] = sl[rng.permutation(groups)]
        al = {int(c): int(a) for c, a in zip(field, assoc)}
        clashes = sum(4 - len({al[int(x)] for x in row}) for row in g)
        if clashes < best_c:
            best, best_c = g, clashes
        if clashes == 0:
            break
    return best, best_c


def _comp_for(w, confed_id: int, tier: int) -> int:
    ct = w.tables["comps"]
    s = np.nonzero((ct.col("kind") == 2) & (ct.col("confed_id") == confed_id) & (ct.col("tier") == tier))[0]
    return int(ct.id[s[0]]) if len(s) else 0


def start_continental_season(w, rt, year: int) -> int:
    """Start both tournaments of every confederation. Returns the number of tournaments started."""
    cf, cups, sd, mt = w.tables["confeds"], w.tables["cups"], w.tables["standings"], w.tables["matches"]
    cl = w.tables["clubs"]
    start = _dt.date(year, START_MONTH, START_DAY).toordinal()
    first = start + 1 + (2 - _dt.date.fromordinal(start + 1).weekday()) % 7      # first Wednesday after the start date
    rng = w.rng.get("schedule")
    started = 0
    fmt = C.FORMATS[C.CUP_CONT]
    real = {int(c["confed_id"]) for c in w.meta.get("intl", {}).get("confeds", {}).values()}
    for conf_id in cf.ids().tolist():
        if int(conf_id) in real:
            continue                                       # this confederation runs its real regulation (intl.py)
        done = set()
        if cups.n:
            c1, c2 = _comp_for(w, conf_id, 1), _comp_for(w, conf_id, 2)
            if np.any(((cups.col("comp_id") == c1) | (cups.col("comp_id") == c2)) & (cups.col("state") == 0)):
                continue                                   # previous cycle still running
        order, coef = qualify(w, conf_id, year)
        order = [c for c in order if c not in done]
        rest = list(order)
        for tier in (1, 2):
            comp = _comp_for(w, conf_id, tier)
            size = min(MAX_FIELD, _p2(len(rest)))
            if not comp or size < MIN_FIELD:
                continue
            field = np.array(rest[:size], dtype=np.int64)
            rest = rest[size:]
            assoc = _club_assoc(w, field)
            # strongest first: association coefficient, then reputation (seeding pots)
            rep = np.array([int(cl.cols["reputation"][cl.row(int(c))]) for c in field])
            key = np.array([coef[int(a)] for a in assoc])
            o = np.lexsort((field, -rep, -key))
            field, assoc = field[o], assoc[o]
            groups = size // 4
            g, clashes = _group_draw(rng, field, assoc, groups)
            rounds = C.n_rounds(size // 2)
            sprows = sd.n
            sd.append(w.ids.allocate_many(Kind.RECORD, size), comp_id=comp, season=year, club_id=g.ravel(),
                      grp=np.repeat(np.arange(1, groups + 1), 4).astype(np.int8))
            sched = league_rounds(4, True)
            last = 0
            for gi in range(groups):
                gclubs = g[gi]
                base = sprows + gi * 4
                prev = 0
                for r, pairs in enumerate(sched):
                    pref = max(first + GROUP_GAP * r, prev + 3)
                    day = rt.free_day(gclubs, pref)
                    prev = day
                    m0 = mt.n
                    mt.append(w.ids.allocate_many(Kind.MATCH, len(pairs)), comp_id=comp, season=year, round=r + 1, day=day,
                              home=gclubs[pairs[:, 0]], away=gclubs[pairs[:, 1]], hg=0, ag=0, status=0,
                              hrow=base + pairs[:, 0], arow=base + pairs[:, 1])
                    rt.add_pending(np.arange(m0, mt.n), np.full(len(pairs), day))
                    last = max(last, day)
            cups.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=year, base_day=last + KO_DELAY, rounds=rounds,
                        cur_round=0, round_last=last, state=0, entrants=size, ctype=C.CUP_CONT, ngroups=groups, **C.cfg_columns(fmt))
            w.log_event("ContinentalStarted", {"comp_id": comp, "season": year, "confed_id": int(conf_id), "clubs": int(size),
                                               "groups": int(groups), "tier": tier, "association_clashes_in_groups": int(clashes),
                                               "format_origin": FORMAT_ORIGIN, "qualification": "league finish + coefficient slots",
                                               "prizes": PRIZES[tier]})
            started += 1
    return started


def finish_group_phase(w, rt, ci: int) -> None:
    """Shared by continental club tournaments and national-team finals: rank every group, advance winners, runners-up and (when
    the group count is not a power of two half) the best third-placed teams, then draw the first knockout round."""
    cups, mt, sd = w.tables["cups"], w.tables["matches"], w.tables["standings"]
    comp, season = int(cups.cols["comp_id"][ci]), int(cups.cols["season"][ci])
    gm = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == season) & (mt.col("tie") == 0))[0]
    if not len(gm) or not (mt.col("status")[gm] == 1).all():
        return
    rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == season))[0]
    groups = int(cups.cols["ngroups"][ci])
    ctype = int(cups.cols["ctype"][ci])
    cand, awards = [], []
    tier = 1
    if ctype == C.CUP_CONT:
        ct = w.tables["comps"]
        tier = 1 if comp == _comp_for(w, int(ct.cols["confed_id"][ct.row(comp)]), 1) else 2
    for gno in range(1, groups + 1):
        r = rows[sd.cols["grp"][rows] == gno]
        gd = sd.cols["gf"][r].astype(np.int64) - sd.cols["ga"][r]
        o = np.lexsort((sd.cols["club_id"][r], -sd.cols["gf"][r], -gd, -sd.cols["pts"][r]))      # pts, GD, GF, then id
        for pos, i in enumerate(r[o].tolist()):
            cand.append((pos, -int(sd.cols["pts"][i]), -int(gd[o][pos]), -int(sd.cols["gf"][i]), int(sd.cols["club_id"][i]), gno))
            if ctype == C.CUP_CONT:
                awards.append([int(sd.cols["club_id"][i]), PRIZES[tier]["group_stage"]])
    cand.sort()
    nadv = 1 << int(np.ceil(np.log2(2 * groups)))
    adv = cand[:nadv]
    seeds, others = adv[:nadv // 2], adv[nadv // 2:]
    rng = w.rng.get("schedule")
    gof = {c[4]: c[5] for c in adv}
    perm = rng.permutation(len(others))
    for _ in range(200):
        if all(gof[others[perm[i]][4]] != gof[seeds[i][4]] for i in range(len(seeds))):
            break
        perm = rng.permutation(len(others))
    pairs = np.array([[others[perm[i]][4], seeds[i][4]] for i in range(len(seeds))], dtype=np.int64)   # lower seed hosts leg 1
    fmt = C.fmt_of(w, ci)
    rounds = int(cups.cols["rounds"][ci])
    base = max(int(cups.cols["base_day"][ci]), w.calendar.today + fmt.min_wait)
    legs = fmt.legs_for(0, rounds, int(cups.cols["entrants"][ci]))
    last = C._append_matches(w, rt, comp, season, 1, [base + fmt.leg_gap * k for k in range(legs)], pairs, legs, fmt.neutral_for(0, rounds))
    cups.cols["base_day"][ci], cups.cols["cur_round"][ci], cups.cols["round_last"][ci] = base, 1, last
    w.log_event("GroupsFinished", {"comp_id": comp, "season": season, "qualified": int(nadv), "best_third_placed": int(max(0, nadv - 2 * groups))})
    if ctype == C.CUP_CONT:
        w.log_event("PrizesAwarded", {"comp_id": comp, "season": season, "stage": "group_stage", "awards": awards,
                                      "note": "recorded only; no balance is changed until the economy exists"})


def award_final(w, comp: int, season: int, winner: int, runner: int) -> None:
    ct = w.tables["comps"]
    conf = int(ct.cols["confed_id"][ct.row(comp)])
    tier = 1 if comp == _comp_for(w, conf, 1) else 2
    p = PRIZES[tier]
    w.log_event("PrizesAwarded", {"comp_id": comp, "season": season, "stage": "final",
                                  "awards": [[int(winner), p["winner"]], [int(runner), p["final_loser"]]],
                                  "note": "recorded only; no balance is changed until the economy exists"})


def maybe_start(w, rt) -> None:
    d = _dt.date.fromordinal(w.calendar.today)
    if d.month == START_MONTH and d.day == START_DAY:
        start_continental_season(w, rt, d.year)
