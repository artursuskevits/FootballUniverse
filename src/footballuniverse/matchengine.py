"""Possession-chain match engine, vectorised over all matches of a day. One model for every match in the world.

A possession is: build-up (build-up skill against the press) -> progression by pass, dribble, cross, through ball or long ball
(an individual duel plus the two units) -> chance -> shot, with fouls, offsides, corners, free kicks and penalties coming out
of those duels. Goals are not drawn in advance: the score is what the possessions produced. Every action names the player
who did it, so statistics are the match itself and not a distribution of a score afterwards.

Only attributes act (the level is inside them, ``matchskills``); no ability bonus and no market value. The engine knows
nothing about the world: it takes arrays (``Squads``) and returns arrays, so it can be tested in isolation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import tactics as T
from .matchskills import NAMES

K = {n: i for i, n in enumerate(NAMES)}
SQUAD = 20                      # 11 starters + 9 substitutes
SEGMENT = 5                     # minutes between coach decisions / fatigue updates
STAT = ("minutes", "goals", "assists", "shots", "sot", "xg", "xa", "passes", "passes_ok", "key_passes", "dribbles", "dribbles_ok",
        "tackles", "interceptions", "duels", "duels_won", "fouls", "yellow", "red", "saves", "conceded", "offsides",
        "crosses", "corners", "big_missed", "xg_faced")
S = {n: i for i, n in enumerate(STAT)}
TEAM = ("goals", "shots", "sot", "xg", "possession", "passes", "passes_ok", "corners", "fouls", "yellow", "red", "offsides",
        "subs", "penalties")
TS = {n: i for i, n in enumerate(TEAM)}
EV_GOAL, EV_PEN_GOAL, EV_PEN_MISS, EV_YELLOW, EV_RED, EV_SUB, EV_INJURY, EV_BIG_CHANCE = range(8)
EVENT_NAMES = ("goal", "penalty goal", "penalty missed", "yellow card", "red card", "substitution", "injury", "big chance missed")

# who does what, by the role a player is playing (GK, CB, FB, DM, CM, AM, W, ST)
_W = {
    "build": (.8, 2.4, 2.0, 2.6, 2.2, 1.2, .9, .5),
    "create": (.03, .25, 1.3, .8, 1.8, 3.0, 2.4, 1.0),
    "dribble": (.0, .30, 1.6, .9, 1.9, 2.4, 2.5, .7),
    "cross": (.0, .05, 2.6, .3, .8, 1.4, 3.0, .4),
    "shoot": (.0, .13, .22, .65, 1.45, 2.3, 2.1, 3.6),
    # aerial = the defenders' side of every ball in the air; setpiece = who attacks a corner or free kick (some centre-backs go
    # forward, the rest of the line stays); target = who attacks an open-play cross (centre-backs stay back)
    "aerial": (.0, 1.8, .6, .8, .7, .5, .5, 2.6),
    "setpiece": (.0, .55, .18, .7, .7, .6, .6, 3.0),
    "target": (.0, .08, .20, .35, .8, 1.3, 1.1, 3.4),
    "press": (.02, .8, 1.1, 1.8, 1.7, 1.3, 1.3, 1.1),
    "defend": (.02, 3.0, 2.2, 2.0, 1.3, .6, .6, .25),
}
W_ROLE = {k: np.array(v) for k, v in _W.items()}
UNIT = {"build": "build", "press": "press", "create": "create", "defend": "defend", "attack": "shoot", "aerial": "aerial"}

# calibration constants (targets: experiments/results/match_targets_wyscout.json)
K_DUEL = 0.064                  # logit per attribute point of the two players in a duel
K_UNIT = 0.064                  # logit per point of difference between the two units
K_SHOT = 0.075                  # logit per point of finishing against shot stopping
SHOT_BIAS = -0.21               # real profiles: those who shoot finish above their level more than keepers stop above theirs,
SHOT_LEVEL = 0.045              # less so at lower levels (logit per point of match level below 10; level kept in 6..11)
HOME = 0.120                    # logit for the home side in build-up, progression and finishing
POSSESSIONS = 9.6               # per segment, both teams, counter-attacks not included
FOUL_BUILD, FOUL_DUEL = 0.052, 0.115
YELLOW_P, RED_P = 0.148, 0.0028
INJURY_P = 0.0010               # per player and segment (about one match in two has an injury)
SUB_MINUTES = (45, 60, 70, 80)


def _logit(p):
    return np.log(p / (1.0 - p))


def _sig(x):
    return 1.0 / (1.0 + np.exp(-x))


@dataclass
class Squads:
    """Everything the engine knows about the players: (matches, 2, SQUAD[, skills]) arrays; side 0 is home."""
    skill: np.ndarray           # float32 effective attributes (1-20) in the role the player is listed for
    role: np.ndarray            # int8 role code he plays (0..7)
    present: np.ndarray         # bool: a player exists in this slot
    fatigue: np.ndarray         # float32 0..1 at kick-off
    injury_prone: np.ndarray    # float32 around 1.0
    tactics: np.ndarray         # (matches, 2, 8)
    neutral: np.ndarray         # (matches,) bool
    max_subs: np.ndarray        # (matches,) int
    et_subs: np.ndarray | None = None   # (matches,) extra substitutions allowed in extra time; None = one


class MatchBatch:
    def __init__(self, sq: Squads, rng: np.random.Generator):
        self.sq, self.rng = sq, rng
        M = sq.skill.shape[0]
        self.M = M
        self.et_subs = np.ones(M, dtype=np.int64) if sq.et_subs is None else sq.et_subs
        self.on = np.zeros((M, 2, SQUAD), dtype=bool)
        self.on[:, :, :11] = sq.present[:, :, :11]
        self.used = self.on.copy()                  # has been on the pitch
        self.started = self.on.copy()
        self.role = sq.role.copy()
        self.fat = sq.fatigue.astype(np.float64).copy()
        self.stat = np.zeros((M * 2 * SQUAD, len(STAT)))
        self.team = np.zeros((M, 2, len(TEAM)))
        self.on_min = np.where(self.on, 0, -1).astype(np.int16)
        self.off_min = np.full((M, 2, SQUAD), -1, dtype=np.int16)
        self.injured = np.zeros((M, 2, SQUAD), dtype=bool)
        self.subs = np.zeros((M, 2), dtype=np.int64)
        self.events: list = []                      # (match, minute, type, side, slot, slot2) arrays
        self.breaks: list = []                      # (match, side) that won the ball with room to counter
        self.time = np.zeros((M, 2))
        self.minute = np.zeros(M, dtype=np.int64)
        self.eff = sq.skill.astype(np.float32).copy()
        self.cum = {k: np.zeros((M, 2, SQUAD)) for k in W_ROLE}
        self.unit = {k: np.zeros((M, 2)) for k in UNIT}
        self.keeper_slot, self.taker, self.pen_taker = (np.zeros((M, 2), dtype=np.int64) for _ in range(3))
        self.dirty: list = []                       # matches whose pitch changed since the last refresh
        # the level of this match: absolute terms are measured from it, so a weak league is not a goalless one
        self.ref = sq.skill[:, :, :11, K["composure"]].mean((1, 2)).astype(float)
        self.bias = SHOT_BIAS + SHOT_LEVEL * (10.0 - np.clip(self.ref, 6.0, 11.0))

    # ------------------------------------------------------------------------------------------------ helpers
    def _flat(self, m, side, slot):
        return (m * 2 + side) * SQUAD + slot

    def _add(self, name, m, side, slot, v=1.0):
        if len(m):
            np.add.at(self.stat[:, S[name]], (m * 2 + side) * SQUAD + slot, v)

    def _tadd(self, name, m, side, v=1.0):
        if len(m):
            np.add.at(self.team[:, :, TS[name]], (m, side), v)

    def _event(self, kind, m, side, slot, slot2=None, during=True):
        if len(m):
            when = self.minute[m] + (self.rng.integers(1, SEGMENT + 1, len(m)) if during else 0)
            self.events.append((m.copy(), when, np.full(len(m), kind), np.broadcast_to(side, m.shape).copy(),
                                slot.copy(), np.full(len(m), -1) if slot2 is None else slot2.copy()))

    def _pick(self, kind, m, side, exclude=None):
        """One player per match of ``m`` from ``side``, by the role weights of the action."""
        c = self.cum[kind][m, side]
        if exclude is not None:
            w = np.diff(c, axis=1, prepend=0.0)
            w[np.arange(len(m)), exclude] = 0.0
            ex = np.cumsum(w, axis=1)
            c = np.where((ex[:, -1] > 0)[:, None], ex, c)                   # a side with only the excluded player left keeps him
        u = self.rng.random(len(m)) * c[:, -1]
        return np.minimum((c <= u[:, None]).sum(1), SQUAD - 1)

    def _sk(self, name, m, side, slot):
        return self.eff[m, side, slot, K[name]]

    def _u(self, unit, m, side):
        return self.unit[unit][m, side]

    def _refresh(self, m: np.ndarray):
        """Fatigue-adjusted attributes, action weights and unit strengths for the matches ``m`` (all arrays are updated in place:
        a substitution or a red card only costs the match it happened in)."""
        tired = np.clip(self.fat[m] - 0.30, 0.0, None).astype(np.float32)
        eff = self.sq.skill[m] * (1.0 - 0.22 * tired)[..., None]
        self.eff[m] = eff
        on, role = self.on[m], self.role[m]
        col = lambda n: eff[..., K[n]]                                      # noqa: E731
        quality = {"setpiece": col("aerial"), "target": col("aerial"), "build": col("buildup"), "create": col("creation"), "dribble": col("carrying"), "cross": col("crossing"),
                   "shoot": (col("movement") + col("finishing")) * 0.5, "aerial": col("aerial"), "press": col("pressing"),
                   "defend": (col("tackling") + col("marking")) * 0.5}
        short = np.clip(11 - on.sum(2), 0, None) * 0.9                       # points every unit loses per missing player
        unit_of = {kind: unit for unit, kind in UNIT.items()}
        for kind, base in W_ROLE.items():
            r = base[role] * on
            q = quality[kind]
            w = r * (q * q) * 0.01
            w[:, :, 0] += 1e-9                                              # never an empty distribution
            self.cum[kind][m] = np.cumsum(w, axis=2)
            if kind in unit_of:
                self.unit[unit_of[kind]][m] = (r * q).sum(2) / np.maximum(r.sum(2), 1e-9) - short
        self.keeper_slot[m] = np.argmax(np.where(on, (role == T.GK) * 100 + col("shot_stopping"), -1.0), axis=2)
        self.taker[m] = np.argmax(np.where(on & (role != T.GK), col("set_pieces"), -1.0), axis=2)
        self.pen_taker[m] = np.argmax(np.where(on & (role != T.GK), col("finishing") + col("composure"), -1.0), axis=2)

    # ------------------------------------------------------------------------------------------------ one possession
    def _foul(self, m, d, fouler, in_box_p):
        """``d`` is the fouling side. Returns the matches where it was a penalty and those with a free kick."""
        rng = self.rng
        self._add("fouls", m, d, fouler)
        self._tadd("fouls", m, d)
        f = self._flat(m, d, fouler)
        booked = self.stat[f, S["yellow"]] > 0
        hot = 1.0 + 0.04 * (self._sk("aggression", m, d, fouler) - self._sk("discipline", m, d, fouler))
        red = rng.random(len(m)) < RED_P * hot
        yellow = ~red & (rng.random(len(m)) < YELLOW_P * hot * np.where(booked, 0.45, 1.0))
        card = np.zeros(len(m), dtype=bool)                  # at most one card per player in one batch of possessions
        card[np.unique(f, return_index=True)[1]] = True
        sent = self.stat[f, S["red"]] > 0
        red &= card & ~sent
        yellow &= card & ~sent
        second = yellow & booked
        if yellow.any():
            self._add("yellow", m[yellow], d[yellow], fouler[yellow])
            self._tadd("yellow", m[yellow], d[yellow])
            self._event(EV_YELLOW, m[yellow], d[yellow], fouler[yellow])
        off = red | second
        if off.any():
            mo, so, po = m[off], d[off], fouler[off]
            keep = self.on[mo].sum(2)[np.arange(len(mo)), so] > 7          # a side never drops below seven
            mo, so, po = mo[keep], so[keep], po[keep]
            first = np.unique(mo * 2 + so, return_index=True)[1]          # one sending off per side per batch
            mo, so, po = mo[first], so[first], po[first]
            self._add("red", mo, so, po)
            self._tadd("red", mo, so)
            self._event(EV_RED, mo, so, po)
            self.on[mo, so, po] = False
            self.off_min[mo, so, po] = self.minute[mo]
            self.dirty.append(mo)
        pen = rng.random(len(m)) < in_box_p
        return pen

    def _shot(self, m, a, shooter, xg, creator, header, penalty=False):
        """Resolve shots. Returns (which end in a corner, which were goals)."""
        rng, d = self.rng, 1 - a
        keeper = self.keeper_slot[m, d]
        fin = np.where(header, self._sk("aerial", m, a, shooter) * 0.5 + self._sk("finishing", m, a, shooter) * 0.5,
                       self._sk("finishing", m, a, shooter))
        stop = self._sk("shot_stopping", m, d, keeper)
        nerve = 0.015 * (self._sk("composure", m, a, shooter) - self.ref[m])
        home = np.where((a == 0) & ~self.sq.neutral[m], HOME, 0.0)
        p_goal = _sig(_logit(xg) + K_SHOT * (fin - stop) + nerve + home + (0.0 if penalty else self.bias[m]))
        p_goal = np.where(self.role[m, d, keeper] == T.GK, p_goal, np.minimum(0.9, p_goal * 1.8))   # an outfield player in goal
        goal = rng.random(len(m)) < p_goal
        on_target = goal | (rng.random(len(m)) < _sig(_logit(0.295) + 0.05 * (fin - self._u("defend", m, d))))
        self._add("shots", m, a, shooter)
        self._tadd("shots", m, a)
        self._add("xg", m, a, shooter, xg)
        self._tadd("xg", m, a, xg)
        self._add("xg_faced", m, d, keeper, np.where(on_target, xg, 0.0))
        self._add("sot", m[on_target], a[on_target], shooter[on_target])
        self._tadd("sot", m[on_target], a[on_target])
        has = creator >= 0
        self._add("key_passes", m[has], a[has], creator[has])
        self._add("xa", m[has], a[has], creator[has], xg[has])
        if goal.any():
            g, ga, gs = m[goal], a[goal], shooter[goal]
            self._add("goals", g, ga, gs)
            self._tadd("goals", g, ga)
            assist = np.where(rng.random(len(g)) < 0.74, creator[goal], -1)
            ok = assist >= 0
            self._add("assists", g[ok], ga[ok], assist[ok])
            if not penalty:                                   # a penalty goal has its own event
                self._event(EV_GOAL, g, ga, gs, assist)
            cm, cp = np.nonzero(self.on[g, 1 - ga])                        # every opponent on the pitch conceded it
            self._add("conceded", g[cm], (1 - ga)[cm], cp)
        saved = on_target & ~goal
        self._add("saves", m[saved], d[saved], keeper[saved])
        big = ~goal & (xg >= 0.30)
        self._add("big_missed", m[big], a[big], shooter[big])
        self._event(EV_BIG_CHANCE, m[big], a[big], shooter[big])
        return ~goal & (rng.random(len(m)) < np.where(on_target, 0.28, 0.14)), goal

    def _header(self, m, a, creator, base_xg, who="setpiece"):
        """A cross or set piece in the air: an aerial duel, then possibly a header."""
        rng, d = self.rng, 1 - a
        target = self._pick(who, m, a, exclude=creator)
        marker = self._pick("aerial", m, d)
        p = _sig(_logit(0.40) + K_DUEL * (self._sk("aerial", m, a, target) - self._sk("aerial", m, d, marker))
                 + K_UNIT * (self._u("aerial", m, a) - self._u("aerial", m, d))
                 + 0.03 * (self._sk("keeper_command", m, d, self.keeper_slot[m, d]) * -1 + self.ref[m]))
        won = rng.random(len(m)) < p
        for side, who, w in ((a, target, won), (d, marker, ~won)):
            self._add("duels", m, side, who)
            self._add("duels_won", m[w], side[w], who[w])
        corner = ~won & (rng.random(len(m)) < 0.27)
        if won.any():
            i = np.nonzero(won)[0]
            xg = np.full(len(i), base_xg) * np.exp(rng.normal(0, 0.35, len(i)))
            c2 = self._shot(m[i], a[i], target[i], np.clip(xg, 0.01, 0.6), creator[i], np.ones(len(i), dtype=bool))[0]
            corner[i] = c2
        return corner

    def _corners(self, m, a, depth=0):
        if not len(m):
            return
        taker = self.taker[m, a]
        self._add("corners", m, a, taker)
        self._tadd("corners", m, a)
        self._add("passes", m, a, taker)
        self._tadd("passes", m, a)
        quality = (self._sk("set_pieces", m, a, taker) - self.ref[m]) * 0.04 + 0.10 * self.sq.tactics[m, a, T.SETPIECE]
        deliver = self.rng.random(len(m)) < _sig(_logit(0.55) + quality)
        again = self._header(m[deliver], a[deliver], taker[deliver], 0.095)
        if depth < 2:
            self._corners(m[deliver][again], a[deliver][again], depth + 1)

    def _set_piece(self, m, a, pen):
        """After a foul on side ``a``: penalty, or a free kick that may be struck or delivered."""
        rng = self.rng
        pm, pa = m[pen], a[pen]
        if len(pm):
            taker = self.pen_taker[pm, pa]
            self._tadd("penalties", pm, pa)
            keeper = self.keeper_slot[pm, 1 - pa]
            scored = self._shot(pm, pa, taker, np.full(len(pm), 0.77), np.full(len(pm), -1), np.zeros(len(pm), dtype=bool),
                                penalty=True)[1]
            self._event(EV_PEN_GOAL, pm[scored], pa[scored], taker[scored])
            self._event(EV_PEN_MISS, pm[~scored], pa[~scored], taker[~scored], keeper[~scored])
        fm, fa = m[~pen], a[~pen]
        dangerous = rng.random(len(fm)) < 0.20 * (1.0 + 0.2 * self.sq.tactics[fm, fa, T.SETPIECE])
        fm, fa = fm[dangerous], fa[dangerous]
        if not len(fm):
            return
        taker = self.taker[fm, fa]
        direct = rng.random(len(fm)) < 0.28
        i = np.nonzero(direct)[0]
        if len(i):
            xg = np.clip(0.065 * np.exp(0.09 * (self._sk("set_pieces", fm[i], fa[i], taker[i]) - self.ref[fm[i]] - 1.0)), 0.02, 0.18)
            c = self._shot(fm[i], fa[i], taker[i], xg, np.full(len(i), -1), np.zeros(len(i), dtype=bool))[0]
            self._corners(fm[i][c], fa[i][c])
        j = np.nonzero(~direct)[0]
        c = self._header(fm[j], fa[j], taker[j], 0.085)
        self._corners(fm[j][c], fa[j][c])

    def _possession(self, m, a, counter):
        """A batch of possessions: match ``m[i]``, side ``a[i]``. The same match may appear many times."""
        rng = self.rng
        d = 1 - a
        tac_a, tac_d = self.sq.tactics[m, a], self.sq.tactics[m, d]
        home = np.where(~self.sq.neutral[m], np.where(a == 0, HOME, -HOME), 0.0)
        # --- build-up ------------------------------------------------------------------------------------
        passer = self._pick("build", m, a)
        helper = self._pick("build", m, a, exclude=passer)
        presser = self._pick("press", m, d)
        press = tac_d[:, T.PRESS]
        direct = tac_a[:, T.DIRECT]
        edge = self._u("build", m, a) - self._u("press", m, d)
        p_build = _sig(_logit(0.755) + K_UNIT * edge + K_DUEL * 0.5 * (self._sk("buildup", m, a, passer) - self._sk("pressing", m, d, presser))
                       - 0.40 * press * (1.0 - 0.5 * np.clip(direct, 0, 1)) + 0.14 * np.clip(-direct, 0, 1)
                       - 0.10 * np.clip(tac_a[:, T.COUNTER], 0, 1) - 0.08 * tac_a[:, T.TEMPO] + home)
        built = counter | (rng.random(len(m)) < p_build)
        lam = 3.45 * (1.0 - 0.30 * direct) * (1.0 - 0.10 * tac_a[:, T.TEMPO]) * np.clip(1.0 + 0.05 * edge, 0.6, 1.5)
        lam = np.where(counter, 1.2, lam) * np.where(built, 1.0, 0.55)
        n_pass = 1 + rng.poisson(np.clip(lam, 0.3, 9.0))
        acc = _sig(_logit(0.918) + 0.09 * ((self._sk("buildup", m, a, passer) + self._sk("buildup", m, a, helper)) / 2 - self._u("press", m, d))
                   - 0.18 * press - 0.25 * direct)
        ok = rng.binomial(n_pass, acc)
        ok = np.where(built, ok, np.minimum(ok, n_pass - 1))
        for who, tries, good in ((passer, (n_pass + 1) // 2, (ok + 1) // 2), (helper, n_pass // 2, ok // 2)):
            self._add("passes", m, a, who, tries)
            self._add("passes_ok", m, a, who, good)
        self._tadd("passes", m, a, n_pass)
        self._tadd("passes_ok", m, a, ok)
        np.add.at(self.time, (m, a), n_pass + 1.0)
        # foul in midfield stops the move: the ball stays
        foul = rng.random(len(m)) < FOUL_BUILD * (1.0 + 0.35 * press)
        if foul.any():
            i = np.nonzero(foul)[0]
            fouler = self._pick("press", m[i], d[i])
            self._foul(m[i], d[i], fouler, 0.0)
            self._set_piece(m[i], a[i], np.zeros(len(i), dtype=bool))
        lost = ~built & ~foul
        if lost.any():
            i = np.nonzero(lost)[0]
            mm, dd, who = m[i], d[i], presser[i]
            r = rng.random(len(i))
            self._add("interceptions", mm[r < 0.45], dd[r < 0.45], who[r < 0.45])
            tk = (r >= 0.45) & (r < 0.75)
            self._add("tackles", mm[tk], dd[tk], who[tk])
            self._add("duels", mm[tk], dd[tk], who[tk])
            self._add("duels_won", mm[tk], dd[tk], who[tk])
            self._add("duels", mm[tk], a[i][tk], passer[i][tk])
            self._break(mm, dd, 0.30 + 0.25 * press[i])
        go = built & ~foul
        i = np.nonzero(go)[0]
        if not len(i):
            return
        self._progress(m[i], a[i], counter[i], home[i])

    def _progress(self, m, a, counter, home):
        rng, d, n = self.rng, 1 - a, len(m)
        tac_a, tac_d = self.sq.tactics[m, a], self.sq.tactics[m, d]
        line = tac_d[:, T.LINE]
        # method: 0 pass, 1 dribble, 2 cross, 3 through ball, 4 long ball
        w = np.stack([0.46 - 0.12 * tac_a[:, T.DIRECT], np.full(n, 0.19), 0.20 + 0.10 * tac_a[:, T.WIDTH],
                      0.10 + 0.04 * line + 0.05 * counter, 0.05 + 0.06 * np.clip(tac_a[:, T.DIRECT], -0.8, 1)], axis=1)
        w = np.clip(w, 0.01, None).cumsum(1)
        method = (w <= (rng.random(n) * w[:, -1])[:, None]).sum(1)
        actor = np.zeros(n, dtype=np.int64)
        defender = self._pick("defend", m, d)
        skill_a, skill_d = np.zeros(n), np.zeros(n)
        for code, kind, mine, theirs in ((0, "create", "creation", "marking"), (1, "dribble", "carrying", "tackling"),
                                         (2, "cross", "crossing", "marking"), (3, "create", "creation", "marking"),
                                         (4, "build", "buildup", "aerial")):
            s = method == code
            if s.any():
                actor[s] = self._pick(kind, m[s], a[s])
                skill_a[s] = self._sk(mine, m[s], a[s], actor[s])
                skill_d[s] = self._sk(theirs, m[s], d[s], defender[s])
        runner = self._pick("shoot", m, a, exclude=actor)
        speed = self._sk("pace", m, a, runner) - self._sk("pace", m, d, defender)
        p0 = np.array([0.40, 0.55, 0.33, 0.34, 0.27])[method]
        adj = (K_DUEL * (skill_a - skill_d) + K_UNIT * (self._u("create", m, a) - self._u("defend", m, d)) + home
               + 0.22 * tac_a[:, T.MENTALITY] + 0.09 * tac_d[:, T.MENTALITY] + 0.35 * counter - 0.10 * tac_a[:, T.TEMPO] ** 2)
        # high line: space behind for quick runners, less room in front; wide play beats a narrow block, not a tall one
        adj += np.where(method >= 3, 0.24 * line + 0.07 * line * speed, -0.26 * line + 0.10 * np.clip(-tac_a[:, T.DIRECT], 0, 1))
        adj += np.where(method == 2, 0.20 * (tac_a[:, T.WIDTH] - tac_d[:, T.WIDTH]), 0.0)
        adj += np.where(method <= 1, -0.12 * tac_a[:, T.WIDTH] + 0.12 * tac_d[:, T.WIDTH], 0.0)
        success = rng.random(n) < _sig(_logit(p0) + adj)
        offside = (method >= 3) & (rng.random(n) < np.clip(0.20 + 0.12 * line - 0.006 * (self._sk("movement", m, a, runner) - self.ref[m]), 0.03, 0.45))
        success &= ~offside
        crosses = method == 2
        self._add("crosses", m[crosses], a[crosses], actor[crosses])
        passing = method != 1
        self._add("passes", m[passing], a[passing], actor[passing])
        self._add("passes_ok", m[passing], a[passing], actor[passing], (success[passing]).astype(float))
        self._tadd("passes", m[passing], a[passing])
        self._tadd("passes_ok", m[passing], a[passing], success[passing].astype(float))
        drib = method == 1
        self._add("dribbles", m[drib], a[drib], actor[drib])
        self._add("dribbles_ok", m[drib & success], a[drib & success], actor[drib & success])
        self._add("duels", m[drib], a[drib], actor[drib])
        self._add("duels", m[drib], d[drib], defender[drib])
        self._add("duels_won", m[drib & success], a[drib & success], actor[drib & success])
        self._add("duels_won", m[drib & ~success], d[drib & ~success], defender[drib & ~success])
        self._add("offsides", m[offside], a[offside], runner[offside])
        self._tadd("offsides", m[offside], a[offside])
        # fouls in the duel
        hard = 1.0 + 0.35 * tac_d[:, T.PRESS] + 0.03 * (self._sk("aggression", m, d, defender) - self._sk("discipline", m, d, defender))
        foul = ~offside & (rng.random(n) < FOUL_DUEL * np.clip(hard, 0.4, 2.0) * np.where(method == 1, 1.5, 0.85))
        if foul.any():
            i = np.nonzero(foul)[0]
            pen = self._foul(m[i], d[i], self._pick("press", m[i], d[i]), np.where(success[i], 0.034, 0.009))
            self._set_piece(m[i], a[i], pen)
        failed = ~success & ~foul & ~offside
        if failed.any():
            i = np.nonzero(failed)[0]
            r = rng.random(len(i))
            mm, dd, who = m[i], d[i], defender[i]
            tk = (method[i] == 1) | (r < 0.30)
            self._add("tackles", mm[tk], dd[tk], who[tk])
            inter = ~tk & (r < 0.75)
            self._add("interceptions", mm[inter], dd[inter], who[inter])
            self._break(mm, dd, 0.22 + 0.15 * np.clip(self.sq.tactics[mm, a[i], T.MENTALITY], -1, 1))
            blocked = (method[i] == 2) & (r < 0.26)
            self._corners(m[i][blocked], a[i][blocked])
        won = np.nonzero(success & ~foul)[0]
        if not len(won):
            return
        self._chance(m[won], a[won], method[won], actor[won], runner[won], counter[won])

    def _chance(self, m, a, method, actor, runner, counter):
        rng, d, n = self.rng, 1 - a, len(m)
        tac_a, tac_d = self.sq.tactics[m, a], self.sq.tactics[m, d]
        make = _sig(_logit(0.37) + 0.07 * (self._u("attack", m, a) - self._u("defend", m, d)) + 0.12 * tac_a[:, T.TEMPO]
                    + 0.30 * counter + np.where(method >= 3, 0.9, 0.0))
        has = rng.random(n) < make
        crossed = has & (method == 2)
        if crossed.any():
            i = np.nonzero(crossed)[0]
            c = self._header(m[i], a[i], actor[i], 0.11, "target")
            self._corners(m[i][c], a[i][c])
        i = np.nonzero(has & (method != 2))[0]
        if not len(i):
            return
        m, a, d, method, actor, counter = m[i], a[i], d[i], method[i], actor[i], counter[i]
        n = len(i)
        # a dribbler may finish his own run; otherwise the move finds a runner
        own = (method == 1) & (rng.random(n) < 0.45)
        shooter = np.where(own, actor, np.where(method >= 3, runner[i], self._pick("shoot", m, a, exclude=actor)))
        shooter = np.where(shooter == actor, np.where(own, actor, self._pick("shoot", m, a, exclude=actor)), shooter)
        low_block = -self.sq.tactics[m, d, T.LINE]
        long = (method <= 1) & (rng.random(n) < np.clip(0.38 + 0.12 * low_block - 0.15 * counter, 0.1, 0.65))
        base = np.where(long, 0.031, np.where(method >= 3, 0.185, 0.102)) * np.where(counter, 1.3, 1.0)
        base = base * np.exp(rng.normal(0, 0.45, n) + 0.05 * (self._sk("movement", m, a, shooter) - self._sk("marking", m, d, self._pick("defend", m, d))))
        fin_bonus = np.where(long, 0.06 * (self._sk("long_range", m, a, shooter) - self.ref[m]), 0.0)
        xg = np.clip(base * np.exp(fin_bonus), 0.01, 0.75)
        creator = np.where(own, -1, actor)
        c = self._shot(m, a, shooter, xg, creator, np.zeros(n, dtype=bool))[0]
        self._corners(m[c], a[c])

    def _break(self, m, side, chance):
        """Winning the ball may open a counter-attack: the winner's coach decides how often to take it."""
        tac = self.sq.tactics[m, side]
        take = self.rng.random(len(m)) < chance * (0.45 + 0.22 * tac[:, T.COUNTER]) * (1.0 + 0.30 * tac[:, T.LINE])
        if take.any():
            self.breaks.append((m[take], side[take]))

    def _segment(self, m, n):
        """All possessions of one five-minute slice: sides alternate; then the counter-attacks they opened."""
        mm = np.repeat(m, n)
        order = np.arange(len(mm)) - np.repeat(np.cumsum(n) - n, n)
        side = (order + np.repeat(self.rng.integers(0, 2, len(m)), n)) % 2
        self.breaks = []
        self._possession(mm, side, np.zeros(len(mm), dtype=bool))
        breaks, self.breaks = self.breaks, []
        if breaks:
            bm = np.concatenate([x[0] for x in breaks])
            self._possession(bm, np.concatenate([x[1] for x in breaks]), np.ones(len(bm), dtype=bool))

    # ------------------------------------------------------------------------------------------------ the coach and the body
    def _substitute(self, m, side, out_slot, injury=False):
        """Bring on the best available substitute for the role of ``out_slot``; returns the matches where it happened."""
        role = self.role[m, side, out_slot]
        bench = self.sq.present[m, side] & ~self.used[m, side]
        fit = T.SUITABILITY[self.sq.role[m, side], role[:, None]]
        q = self.sq.skill[m, side].mean(2) * fit * (1.0 - 0.3 * self.fat[m, side])
        q = np.where(bench, q, -1.0)
        new = q.argmax(1)
        ok = q[np.arange(len(m)), new] > 0
        ok &= (role != T.GK) | (self.sq.role[m, side, new] == T.GK) | injury
        m, out_slot, new, role = m[ok], out_slot[ok], new[ok], role[ok]
        if not len(m):
            return m
        self.on[m, side, out_slot] = False
        self.off_min[m, side, out_slot] = self.minute[m]
        self.on[m, side, new] = True
        self.used[m, side, new] = True
        self.on_min[m, side, new] = self.minute[m]
        own = self.sq.role[m, side, new]
        penalty = (T.SUITABILITY[own, role] / np.maximum(T.SUITABILITY[own, own], 1e-9)).astype(np.float32)
        self.sq.skill[m, side, new] *= penalty[:, None]
        self.role[m, side, new] = role
        self.subs[m, side] += 1
        self._tadd("subs", m, np.full(len(m), side))
        self._event(EV_SUB, m, np.full(len(m), side), new, out_slot, during=False)
        self.dirty.append(m)
        return m

    def _injuries(self, m):
        for side in (0, 1):
            risk = INJURY_P * self.sq.injury_prone[m, side] * (1.0 + 2.0 * self.fat[m, side] ** 2) * self.on[m, side]
            hit = self.rng.random(risk.shape) < risk
            rows = np.nonzero(hit.any(1))[0]
            if not len(rows):
                continue
            mm, slot = m[rows], hit[rows].argmax(1)
            self.injured[mm, side, slot] = True
            self._event(EV_INJURY, mm, np.full(len(mm), side), slot, during=False)
            can = self.subs[mm, side] < self.sq.max_subs[mm] + np.where(self.minute[mm] >= 90, self.et_subs[mm], 0)
            done = self._substitute(mm[can], side, slot[can], injury=True)
            off = ~np.isin(mm, done)                          # no substitute left: the team plays with one fewer
            self.on[mm[off], side, slot[off]] = False
            self.off_min[mm[off], side, slot[off]] = self.minute[mm[off]]
            self.dirty.append(mm[off])

    def _coach(self, m, minute):
        """Planned changes: tired and poor performers off; the score changes the instructions."""
        rng = self.rng
        goals = self.team[m, :, TS["goals"]]
        if minute >= 60:
            for side in (0, 1):
                diff = goals[:, side] - goals[:, 1 - side]
                chase = np.where(diff < 0, 1.0, 0.0) * (0.12 if minute < 75 else 0.20)
                protect = np.where(diff > 0, 1.0, 0.0) * (0.08 if minute < 75 else 0.14)
                t = self.sq.tactics
                t[m, side, T.MENTALITY] = np.clip(t[m, side, T.MENTALITY] + chase - protect, -1, 1)
                t[m, side, T.TEMPO] = np.clip(t[m, side, T.TEMPO] + chase - protect * 0.5, -1, 1)
                t[m, side, T.LINE] = np.clip(t[m, side, T.LINE] + chase * 0.5 - protect, -1, 1)
        if minute not in SUB_MINUTES and minute != 105:
            return
        want = {45: 0.35, 60: 1.6, 70: 1.7, 80: 1.2, 105: 0.8}[minute]
        for side in (0, 1):
            extra = minute > 90
            left = self.sq.max_subs[m] + (self.et_subs[m] if extra else 0) - self.subs[m, side]
            k = np.minimum(rng.poisson(want, len(m)), np.minimum(left, 3))
            for j in range(3):
                s = m[k > j]
                if not len(s):
                    break
                perf = (self.stat[(s[:, None] * 2 + side) * SQUAD + np.arange(SQUAD), S["yellow"]]) * 0.15
                urge = self.fat[s, side] + perf + rng.random((len(s), SQUAD)) * 0.35
                urge = np.where(self.on[s, side] & (self.role[s, side] != T.GK) & self.started[s, side], urge, -1.0)
                out = urge.argmax(1)
                ok = urge[np.arange(len(s)), out] > 0
                self._substitute(s[ok], side, out[ok])

    # ------------------------------------------------------------------------------------------------ the clock
    def play(self, start: int, end: int, which: np.ndarray | None = None) -> None:
        m = np.arange(self.M) if which is None else np.nonzero(which)[0]
        if not len(m):
            return
        stamina = self.sq.skill[..., K["stamina"]]
        for minute in range(start, end, SEGMENT):
            self.minute[m] = minute
            self._coach(m, minute)
            self._injuries(m)
            self._refresh(m)
            self.dirty = []
            tempo = self.sq.tactics[m, :, T.TEMPO].mean(1)
            n = self.rng.poisson(POSSESSIONS * (1.0 + 0.10 * tempo))
            self._segment(m, n)
            if self.dirty:                        # sendings off take effect from the next slice
                self._refresh(np.unique(np.concatenate(self.dirty)))
                self.dirty = []
            on = self.on[m]
            self.stat[:, S["minutes"]][(m[:, None, None] * 2 + np.arange(2)[None, :, None]) * SQUAD + np.arange(SQUAD)] += SEGMENT * on
            load = 1.0 + 0.30 * self.sq.tactics[m, :, T.PRESS] + 0.20 * self.sq.tactics[m, :, T.TEMPO]
            drain = 0.030 * load[:, :, None] * (1.45 - np.clip(stamina[m], 1, 20) / 25.0)
            self.fat[m] = np.clip(self.fat[m] + drain * on, 0.0, 1.0)
        self.minute[m] = end

    def shootout(self, which: np.ndarray) -> np.ndarray:
        """(matches, 2) penalty scores: five each, then sudden death; takers in order of nerve and finishing."""
        score = np.zeros((self.M, 2), dtype=np.int64)
        m = np.nonzero(which)[0]
        if not len(m):
            return score
        self._refresh(m)
        q = np.where(self.on, self.eff[..., K["finishing"]] + self.eff[..., K["composure"]], -1.0)
        order = np.argsort(-q, axis=2, kind="stable")
        n_on = np.maximum(self.on.sum(2), 1)
        live = m
        for kick in range(60):
            for side in (0, 1):
                taker = order[live, side, kick % n_on[live, side]]
                keeper = self.keeper_slot[live, 1 - side]
                nerve = self.eff[live, side, taker, K["composure"]] + self.eff[live, side, taker, K["finishing"]]
                p = _sig(_logit(0.76) + 0.05 * (nerve / 2 - self.eff[live, 1 - side, keeper, K["shot_stopping"]]))
                score[live, side] += self.rng.random(len(live)) < p
            if kick >= 4:
                live = live[score[live, 0] == score[live, 1]]
                if not len(live):
                    break
        for x in live.tolist():                                  # sixty kicks each and level: one coin decides
            score[x, int(self.rng.integers(0, 2))] += 1
        return score

    def finish(self) -> dict:
        """Close the clocks and return the arrays of the batch."""
        still = self.on
        self.off_min = np.where(still, self.minute[:, None, None], self.off_min)
        total = np.maximum(self.time.sum(1, keepdims=True), 1.0)
        self.team[:, :, TS["possession"]] = np.round(100.0 * self.time / total)
        self.team[:, 1, TS["possession"]] = 100.0 - self.team[:, 0, TS["possession"]]
        events = [np.concatenate([e[i] for e in self.events]) if self.events else np.zeros(0, dtype=np.int64) for i in range(6)]
        return {"stat": self.stat.reshape(self.M, 2, SQUAD, len(STAT)), "team": self.team, "used": self.used,
                "started": self.started, "role": self.role, "on_min": self.on_min, "off_min": self.off_min,
                "injured": self.injured, "fatigue": self.fat, "events": events}
