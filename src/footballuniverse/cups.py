"""Generic knockout engine (Phase 1D): draws with seeding and byes, single- and two-leg ties, extra time, penalty shoot-outs.

One engine for every knockout competition (national cups, super cups, later continental knockout phases): the shape of a
competition is a ``KnockoutFormat`` (data), not code. Match rows live in the ``matches`` table (``tie``/``leg``/``legs``);
the ``cups`` table holds one row per competition instance (season). Winners are always *derived* from match rows
(aggregate, then penalties), so the match history stays the single source of truth.

Formats below are SYNTHETIC defaults (not real regulations) and are labelled so wherever they are shown.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ids import Kind

KIND_CUP = 1
CUP_NATIONAL, CUP_SUPER = 0, 1
ROUND_GAP = 14            # days between rounds of a national cup (Wednesdays; league matches are Sat/Sun)
FIRST_ROUND_OFFSET = 18   # first cup round = season start + 18 days
SUPERCUP_OFFSET = 4


@dataclass(frozen=True)
class KnockoutFormat:
    name: str
    two_leg_semis: bool = True
    min_clubs_for_two_leg: int = 16
    final_neutral: bool = True
    extra_time: bool = True
    penalties: bool = True
    origin: str = "synthetic default (not a real regulation)"
    two_leg_all: bool = False       # every round two-legged except the final
    round_gap: int = ROUND_GAP
    leg_gap: int = 7
    all_neutral: bool = False       # tournament held at one host: every match neutral
    min_wait: int = 6               # minimum days between a round's end and the next round's draw date
    replay: bool = False            # a level single match is replayed (no extra time/penalties in the first match)
    away_goals: bool = False        # two legs level on aggregate: more away goals wins (CAF), then extra time/penalties

    def legs_for(self, round_idx: int, rounds: int, entrants: int) -> int:
        if self.two_leg_all:
            return 1 if round_idx == rounds - 1 else 2
        if self.two_leg_semis and rounds >= 3 and round_idx == rounds - 2 and entrants >= self.min_clubs_for_two_leg:
            return 2
        return 1

    def neutral_for(self, round_idx: int, rounds: int) -> bool:
        return self.all_neutral or (self.final_neutral and round_idx == rounds - 1)


NATIONAL_CUP = KnockoutFormat("National cup")
SUPER_CUP = KnockoutFormat("Super cup", two_leg_semis=False)
CUP_CONT = 2
CUP_NT_FINAL, CUP_NT_QUAL = 3, 4          # national-team finals tournament / qualifying groups
CUP_NT_KO = 5                              # national-team knockout run by nt_leagues (Nations League finals, play-offs): state 2 while running
CONTINENTAL_KO = KnockoutFormat("Continental knockout", two_leg_all=True, round_gap=28, leg_gap=14,
                                origin="synthetic default (approximation, not a verified regulation)")
# Defaults for NEW competitions only. A started competition keeps the snapshot stored in its ``cups`` row.
NT_FINALS = KnockoutFormat("National-team finals knockout", two_leg_semis=False, round_gap=4, leg_gap=3, all_neutral=True, min_wait=2,
                            origin="synthetic default (approximation, not a verified regulation)")
NT_QUAL = KnockoutFormat("National-team qualifying groups", two_leg_semis=False,
                         origin="synthetic default (approximation, not a verified regulation)")
FORMATS = {CUP_NATIONAL: NATIONAL_CUP, CUP_SUPER: SUPER_CUP, CUP_CONT: CONTINENTAL_KO, CUP_NT_FINAL: NT_FINALS, CUP_NT_QUAL: NT_QUAL, CUP_NT_KO: NT_FINALS}


def cfg_columns(fmt: KnockoutFormat) -> dict:
    return dict(cfg=1, f_semis=int(fmt.two_leg_semis), f_all2=int(fmt.two_leg_all), f_min2=fmt.min_clubs_for_two_leg,
                f_neutral=int(fmt.final_neutral), f_et=int(fmt.extra_time), f_pens=int(fmt.penalties),
                f_rgap=fmt.round_gap, f_lgap=fmt.leg_gap, f_allneu=int(fmt.all_neutral), f_wait=fmt.min_wait)


def fmt_of(w, ci: int) -> KnockoutFormat:
    """The format a competition instance was started with (snapshot), not the current global default."""
    c = w.tables["cups"].cols
    if not c["cfg"][ci]:
        return FORMATS[int(c["ctype"][ci])]            # rows written before format snapshots existed
    return KnockoutFormat("snapshot", two_leg_semis=bool(c["f_semis"][ci]), min_clubs_for_two_leg=int(c["f_min2"][ci]),
                          final_neutral=bool(c["f_neutral"][ci]), extra_time=bool(c["f_et"][ci]), penalties=bool(c["f_pens"][ci]),
                          two_leg_all=bool(c["f_all2"][ci]), round_gap=int(c["f_rgap"][ci]), leg_gap=int(c["f_lgap"][ci]),
                          all_neutral=bool(c["f_allneu"][ci]), min_wait=int(c["f_wait"][ci]) or 6)


def cup_row(w, comp: int, season: int) -> int:
    c = w.tables["cups"]
    s = np.nonzero((c.col("comp_id") == comp) & (c.col("season") == season))[0]
    return int(s[0]) if len(s) else -1


def n_rounds(n: int) -> int:
    return max(1, int(np.ceil(np.log2(max(n, 2)))))


def round_name(round_idx: int, rounds: int) -> str:
    rem = rounds - 1 - round_idx
    return {0: "Final", 1: "Semi-finals", 2: "Quarter-finals", 3: "Round of 16"}.get(rem, f"Round {round_idx + 1}")


def draw_round(rng, entrants: np.ndarray, seed_key: np.ndarray, first_round: bool, size: int) -> tuple:
    """Pair clubs. ``entrants`` club ids, ``seed_key`` larger = stronger seed. Round 1 of a non-power-of-two field: the
    top seeds get byes, everybody else is drawn at random. Returns (pairs (k,2), byes ids)."""
    n = len(entrants)
    byes = np.zeros(0, dtype=np.int64)
    pool = entrants
    if first_round and n < size:
        nb = size - n
        order = np.lexsort((entrants, -seed_key))
        byes, pool = entrants[order[:nb]], entrants[order[nb:]]
    pool = pool[rng.permutation(len(pool))]
    return pool.reshape(-1, 2), byes


def _append_matches(w, rt, comp: int, season: int, rnd: int, days: list, pairs: np.ndarray, legs: int, neutral: bool) -> int:
    mt = w.tables["matches"]
    last = 0
    n = len(pairs)
    ties = w.ids.allocate_many(Kind.RECORD, n)
    all_clubs = pairs.ravel()
    prev = 0
    for k in range(legs):
        h, a = (pairs[:, 0], pairs[:, 1]) if k % 2 == 0 else (pairs[:, 1], pairs[:, 0])
        m0 = mt.n
        pref = max(days[k], prev + 3)
        # conflict resolution: one common day with rest for every club within a week; if the clubs' other commitments leave
        # none (e.g. 128 clubs, some in continental competitions on different weekdays), each tie gets its own nearest day
        # with rest, as real cup rounds spread over several days. The rest waiver stays the last resort of a single tie.
        day = rt.free_day(all_clubs, pref, max_shift=7, waive=False)
        if day is not None:
            tdays = np.full(n, day, dtype=np.int64)
        else:
            tdays = np.zeros(n, dtype=np.int64)
            for j in range(n):
                tdays[j] = rt.free_day([int(h[j]), int(a[j])], pref)
                rt.busy.setdefault(int(tdays[j]), set()).update((int(h[j]), int(a[j])))   # seen by the next ties
            w.log_event("CupRoundSpread", {"comp_id": int(comp), "season": int(season), "round": int(rnd), "leg": k + 1,
                                           "days": sorted({int(x) for x in tdays.tolist()})})
        days = list(days)
        days[k] = int(tdays.max())
        prev = days[k]
        mt.append(w.ids.allocate_many(Kind.MATCH, n), comp_id=comp, season=season, round=rnd, day=tdays, home=h, away=a,
                  hg=0, ag=0, status=0, hrow=-1, arow=-1, tie=ties, leg=k + 1, legs=legs, neutral=1 if neutral else 0)
        rt.add_pending(np.arange(m0, mt.n), tdays)
        rt.register_ties(comp, season, rnd, ties, np.arange(m0, mt.n))
        last = max(last, days[k])
    return last


def assocs_with_active_cups(w) -> set:
    cu, ct = w.tables["cups"], w.tables["comps"]
    if not cu.n:
        return set()
    act = cu.col("comp_id")[cu.col("state") == 0]
    if not len(act):
        return set()
    rows = np.searchsorted(ct.ids(), act) if False else [ct.row(int(c)) for c in act]
    return {int(ct.cols["assoc_id"][r]) for r in rows}


def cup_last_day(base: int, rounds: int, entrants: int, fmt: KnockoutFormat) -> int:
    last = base + ROUND_GAP * (rounds - 1)
    return last + (7 if fmt.legs_for(rounds - 1, rounds, entrants) == 2 else 0)


def _league_entrants(w, assoc_id: int) -> tuple:
    cl = w.tables["clubs"]
    ct = w.tables["comps"]
    m = (cl.col("assoc_id") == assoc_id) & (cl.col("alive") == 1)
    from . import regulations
    at = w.tables["assocs"]
    if not regulations.entry(regulations.snapshot(w), at.str_cols["code"][at.row(assoc_id)]).get("cup_reserve_teams", False):
        m &= cl.col("team_type") == 0        # reserve/B/youth teams enter the national cup only where the regulation says so
    ids = cl.ids()[m]
    # cup membership is registration with the association, NOT league membership; a club whose division is missing from the
    # data (comp_id 0) still enters its national cup, seeded below every placed club
    tier = np.array([int(ct.cols["tier"][ct.row(int(c))]) if int(c) else 99 for c in cl.col("comp_id")[m]], dtype=np.int64) if len(ids) else np.zeros(0, dtype=np.int64)
    rep = cl.col("reputation")[m].astype(np.int64)
    return ids, -tier * 10000 + rep          # lower tier number = stronger seed, then reputation


def ensure_comp(w, assoc_id: int, tier: int, suffix: str) -> int:
    ct = w.tables["comps"]
    sel = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == KIND_CUP) & (ct.col("tier") == tier))[0]
    if len(sel):
        return int(ct.id[sel[0]])
    at = w.tables["assocs"]
    ar = at.row(assoc_id)
    cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
    ct.append(np.array([cid]), assoc_id=assoc_id, confed_id=int(at.cols["confed_id"][ar]), tier=tier, kind=KIND_CUP,
              strength=float(at.cols["strength"][ar]), name=[f"{at.str_cols['name'][ar]} {suffix}"])
    return cid


def start_national_cup(w, rt, assoc_row: int, season: int, start: int, fmt: KnockoutFormat | None = None) -> int:
    """Create and draw round 1 of the association's cup. Returns the cup's last scheduled day (0 if no cup possible)."""
    fmt = fmt or FORMATS[CUP_NATIONAL]
    at, cups = w.tables["assocs"], w.tables["cups"]
    aid = int(at.id[assoc_row])
    ent, seed = _league_entrants(w, aid)
    if len(ent) < 4:
        return 0
    comp = ensure_comp(w, aid, 1, "Cup")
    rounds = n_rounds(len(ent))
    size = 1 << rounds
    base = start + FIRST_ROUND_OFFSET
    rng = w.rng.get("schedule")
    pairs, byes = draw_round(rng, ent, seed, True, size)
    # lower-tier club hosts (cup tradition); equal tier: first drawn
    ct = w.tables["clubs"]
    cc = ct.col("comp_id")
    comp_tier = {int(c): int(w.tables["comps"].cols["tier"][w.tables["comps"].row(int(c))]) for c in np.unique(cc[cc != 0])}
    tier_of = lambda club: comp_tier.get(int(cc[ct.row(int(club))]), 99)   # noqa: E731
    flip = np.array([tier_of(p[1]) > tier_of(p[0]) for p in pairs], dtype=bool) if len(pairs) else np.zeros(0, dtype=bool)
    pairs = np.where(flip[:, None], pairs[:, ::-1], pairs) if len(pairs) else pairs
    legs = fmt.legs_for(0, rounds, len(ent))
    last = base
    if len(pairs):
        last = _append_matches(w, rt, comp, season, 1, [base + fmt.leg_gap * k for k in range(legs)], pairs, legs, fmt.neutral_for(0, rounds))
    cups.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=season, base_day=base, rounds=rounds, cur_round=1,
                round_last=last, state=0, entrants=len(ent), ctype=CUP_NATIONAL, **cfg_columns(fmt))
    if len(byes):
        w.tables["cup_byes"].append(w.ids.allocate_many(Kind.RECORD, len(byes)), comp_id=comp, season=season, club_id=byes)
    w.log_event("CupStarted", {"comp_id": comp, "season": season, "entrants": int(len(ent)), "rounds": rounds,
                               "byes": int(len(byes)), "format": fmt.name, "format_origin": fmt.origin})
    return cup_last_day(base, rounds, len(ent), fmt)


def tie_result(w, rt, tie: int) -> tuple:
    """(winner club id, loser club id, agg_winner, agg_loser, decided_by) from stored match rows only."""
    mt = w.tables["matches"]
    rows = rt.tie_rows[tie]
    clubs = {}
    pen = {}
    et = False
    for r in rows:
        h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
        clubs[h] = clubs.get(h, 0) + int(mt.cols["hg"][r])
        clubs[a] = clubs.get(a, 0) + int(mt.cols["ag"][r])
        if mt.cols["hpen"][r] or mt.cols["apen"][r]:
            pen[h], pen[a] = int(mt.cols["hpen"][r]), int(mt.cols["apen"][r])
        et = et or bool(mt.cols["et"][r])
    (c1, g1), (c2, g2) = sorted(clubs.items())
    if g1 == g2 and not pen and len(rows) > 1:
        # level aggregate decided without a shoot-out: away goals (only rounds whose regulation has the rule get here)
        away = {c1: 0, c2: 0}
        for r in rows:
            away[int(mt.cols["away"][r])] += int(mt.cols["ag"][r])
        if away[c1] != away[c2]:
            win, lose = (c1, c2) if away[c1] > away[c2] else (c2, c1)
            return win, lose, g1, g2, "away goals"
    if g1 != g2:
        win, lose, how = (c1, c2, "aggregate" if len(rows) > 1 else "regulation") if g1 > g2 else (c2, c1, "aggregate" if len(rows) > 1 else "regulation")
        if et:
            how = "extra time"
    else:
        win, lose = (c1, c2) if pen[c1] > pen[c2] else (c2, c1)
        how = "penalties"
    return win, lose, max(g1, g2), min(g1, g2), how


def play_knockout_extras(w, rt, rows: np.ndarray, hg: np.ndarray, ag: np.ndarray, rng, h_rate: np.ndarray, a_rate: np.ndarray) -> tuple:
    """For played cup rows decide extra time and penalties where the tie is level after the deciding leg.
    Returns (hg, ag, et, hpen, apen) arrays aligned with rows."""
    mt = w.tables["matches"]
    n = len(rows)
    et = np.zeros(n, dtype=np.int8)
    hp = np.zeros(n, dtype=np.int8)
    ap = np.zeros(n, dtype=np.int8)
    hg, ag = hg.copy(), ag.copy()
    fcache: dict = {}
    from . import intl
    intl_comps = {int(c) for c in w.meta.get("intl", {}).get("comp_index", {})}
    for i in range(n):
        r = int(rows[i])
        tie = int(mt.cols["tie"][r])
        if tie == 0 or mt.cols["leg"][r] != mt.cols["legs"][r]:
            continue
        key = (int(mt.cols["comp_id"][r]), int(mt.cols["season"][r]), int(mt.cols["stage"][r]))
        if key not in fcache and key[0] in intl_comps:
            fcache[key] = intl.ko_format(w, key[0], key[2])     # per round: extra time, or straight to penalties
        if key not in fcache:
            ci = cup_row(w, key[0], key[1])
            fm = fmt_of(w, ci) if ci >= 0 else None
            if fm is None:
                from . import stages
                fm = stages.ko_format(w, *key) or FORMATS[CUP_NATIONAL]      # knockout stage of a league competition
            fcache[key] = fm
        fm = fcache[key]
        if fm.replay and not mt.cols["replay"][r]:
            continue                                     # level after the first match: a replay decides (stages.py)
        h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
        prior_h = prior_a = 0
        for pr in rt.tie_rows.get(tie, ()):
            if pr == r:
                continue
            if mt.cols["home"][pr] == h:
                prior_h += int(mt.cols["hg"][pr]); prior_a += int(mt.cols["ag"][pr])
            else:
                prior_h += int(mt.cols["ag"][pr]); prior_a += int(mt.cols["hg"][pr])
        if hg[i] + prior_h != ag[i] + prior_a:
            continue
        if fm.away_goals and len(rt.tie_rows.get(tie, ())) > 1:
            # away goals: h's away goals are those it scored as the visitor in the earlier legs; a's include this match
            away_h = sum(int(mt.cols["ag"][pr]) for pr in rt.tie_rows[tie] if pr != r and int(mt.cols["away"][pr]) == h)
            away_a = int(ag[i]) + sum(int(mt.cols["ag"][pr]) for pr in rt.tie_rows[tie] if pr != r and int(mt.cols["away"][pr]) == a)
            if away_h != away_a:
                continue
        if fm.extra_time:
            et[i] = 1
            eh, ea = int(rng.poisson(h_rate[i] / 3.0)), int(rng.poisson(a_rate[i] / 3.0))
            hg[i] += eh; ag[i] += ea
        if hg[i] + prior_h == ag[i] + prior_a:
            # shoot-out: 5 kicks each (75% conversion), then sudden death; the final tally is stored on the match
            sh = int(rng.binomial(5, 0.75)); sa = int(rng.binomial(5, 0.75))
            while sh == sa:
                sh += int(rng.random() < 0.75); sa += int(rng.random() < 0.75)
            hp[i], ap[i] = sh, sa
    return hg, ag, et, hp, ap


def advance_cups(w, rt) -> None:
    """Resolve finished rounds and draw the next ones; close finished cups. Called once per simulated day."""
    cups, mt, sr = w.tables["cups"], w.tables["matches"], w.tables["season_results"]
    if not cups.n:
        return
    today = w.calendar.today
    for ci in np.nonzero((cups.col("state") == 0) & (cups.col("round_last") <= today))[0].tolist():
        if int(cups.cols["cur_round"][ci]) == 0:
            if int(cups.cols["ctype"][ci]) == CUP_NT_QUAL:
                from . import nations
                nations.finish_qualifiers(w, rt, ci)
            else:
                from . import continental
                continental.finish_group_phase(w, rt, ci)
            continue
        comp, season, rnd = int(cups.cols["comp_id"][ci]), int(cups.cols["season"][ci]), int(cups.cols["cur_round"][ci])
        ties = rt.round_ties.get((comp, season, rnd), [])
        if not ties:
            continue
        rows_all = np.concatenate([np.asarray(rt.tie_rows[t]) for t in ties])
        if not (mt.col("status")[rows_all] == 1).all():
            continue
        results = [tie_result(w, rt, t) for t in ties]
        winners = np.array([r[0] for r in results], dtype=np.int64)
        rounds = int(cups.cols["rounds"][ci])
        fmt = fmt_of(w, ci)
        if rnd >= rounds:
            win, lose = results[0][0], results[0][1]
            cups.cols["state"][ci], cups.cols["winner"][ci], cups.cols["runner"][ci] = 1, win, lose
            sr.append(w.ids.allocate_many(Kind.RECORD, 2), comp_id=comp, season=season, club_id=np.array([win, lose]),
                      pos=np.array([1, 2]), pts=0, gf=np.array([results[0][2], results[0][3]]), ga=np.array([results[0][3], results[0][2]]), move=0)
            w.log_event("CupWon", {"comp_id": comp, "season": season, "winner": win, "runner_up": lose, "decided_by": results[0][4]})
            if int(cups.cols["ctype"][ci]) == CUP_CONT:
                from . import continental
                continental.award_final(w, comp, season, win, lose)
            continue
        cb = w.tables["cup_byes"]
        byes = (cb.col("club_id")[(cb.col("comp_id") == comp) & (cb.col("season") == season)] if rnd == 1 and cb.n
                else np.zeros(0, dtype=np.int64))
        field = np.concatenate([winners, byes]).astype(np.int64)
        rng = w.rng.get("schedule")
        pairs, _ = draw_round(rng, field, np.zeros(len(field), dtype=np.int64), False, len(field))
        nxt = rnd + 1
        legs = fmt.legs_for(nxt - 1, rounds, int(cups.cols["entrants"][ci]))
        base = max(int(cups.cols["base_day"][ci]) + fmt.round_gap * (nxt - 1), today + fmt.min_wait)
        last = _append_matches(w, rt, comp, season, nxt, [base + fmt.leg_gap * k for k in range(legs)], pairs, legs, fmt.neutral_for(nxt - 1, rounds))
        cups.cols["cur_round"][ci], cups.cols["round_last"][ci] = nxt, last
        w.log_event("CupRoundDrawn", {"comp_id": comp, "season": season, "round": nxt, "name": round_name(nxt - 1, rounds), "ties": int(len(pairs)), "legs": legs})


def start_supercup(w, rt, assoc_id: int, season: int, start: int) -> int:
    """League champion vs cup winner of the previous season (runner-up of the league if the same club). 0 = not possible."""
    ct, cups, sr = w.tables["comps"], w.tables["cups"], w.tables["season_results"]
    prev = season - 1
    lg = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == 0) & (ct.col("tier") == 1))[0]
    cp = np.nonzero((ct.col("assoc_id") == assoc_id) & (ct.col("kind") == KIND_CUP) & (ct.col("tier") == 1))[0]
    if not len(lg) or not len(cp) or not sr.n:
        return 0
    def pos(c, p):
        s = np.nonzero((sr.col("comp_id") == int(ct.id[c])) & (sr.col("season") == prev) & (sr.col("pos") == p))[0]
        return int(sr.cols["club_id"][s[0]]) if len(s) else 0
    champ, cupw = pos(lg[0], 1), pos(cp[0], 1)
    if not champ or not cupw:
        return 0
    other = pos(lg[0], 2) if champ == cupw else cupw
    if not other:
        return 0
    comp = ensure_comp(w, assoc_id, 2, "Super Cup")
    day = start + SUPERCUP_OFFSET
    pairs = np.array([[champ, other]], dtype=np.int64)
    _append_matches(w, rt, comp, season, 1, [day], pairs, 1, True)
    cups.append(w.ids.allocate_many(Kind.RECORD, 1), comp_id=comp, season=season, base_day=day, rounds=1, cur_round=1,
                round_last=day, state=0, entrants=2, ctype=CUP_SUPER, **cfg_columns(FORMATS[CUP_SUPER]))
    w.log_event("SuperCupScheduled", {"comp_id": comp, "season": season, "champion": champ, "opponent": other})
    return day
