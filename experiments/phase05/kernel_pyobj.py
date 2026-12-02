"""Same reference workload as kernel_numpy.py, written in the object-oriented Python style of the legacy engine
(one object per player, lists/dicts, per-club loops). Used as the measured stand-in for 'Python, object model'.
Starts from exactly the same generated world (converted from the numpy world). Not a copy of legacy code."""
from __future__ import annotations

import math
import random
import sys
import time

import numpy as np

from common import N_ATTR, PHYS, POS_PATTERN, QUOTA, SCORER_POS_W, W, rss_mb, peak_mb
from worldgen import make_world

W_LIST = [list(map(float, row)) for row in W]
SC_W = [float(x) for x in SCORER_POS_W]
PHYS_SET = set(PHYS)


class P:
    __slots__ = ("pid", "club", "age", "posg", "att", "pa", "ca", "nat", "contract_end", "wage", "value", "prone",
                 "fatigue", "inj", "minutes", "apps", "goals", "pers")


def calc_ca(att, g):
    w = W_LIST[g]
    return sum(a * x for a, x in zip(att, w)) * 5.0


def poisson(rng, lam):
    L = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


class ObjSim:
    def __init__(self, world, seed=7):
        S = world
        self.world = S
        self.rng = random.Random(seed)
        self.year = S["year"]
        self.week = 0
        n = len(S["pid"])
        att = S["att"].tolist()
        pers = S["pers"].tolist()
        self.players = []
        C = S["n_clubs"]
        self.squads = [[] for _ in range(C)]
        cols = {k: S[k].tolist() for k in ("pid", "club", "age", "posg", "pa", "ca", "nat", "contract_end", "wage", "value", "prone")}
        for i in range(n):
            p = P()
            for k in cols:
                setattr(p, k, cols[k][i])
            p.att = att[i]
            p.pers = pers[i]
            p.fatigue = 0.0
            p.inj = 0
            p.minutes = p.apps = p.goals = 0
            self.players.append(p)
            self.squads[p.club].append(p)
        self.sched = list(zip(S["sched_h"], S["sched_a"]))
        self.club_rep = S["club_rep"].tolist()
        self.club_fin = S["club_fin"].tolist()
        self.club_target = S["club_target"].tolist()
        self.club_league = S["club_league"].tolist()
        self.pts = [0] * C
        self.n_matches = 0
        self.goals_total = 0
        self.t = {}

    def tick(self, k, t0):
        self.t[k] = self.t.get(k, 0.0) + time.perf_counter() - t0

    def step_week(self):
        t0 = time.perf_counter()
        for p in self.players:
            if p.fatigue > 0:
                p.fatigue = max(0.0, p.fatigue - 9.0)
            if p.inj > 0:
                p.inj -= 1
        self.tick("recover", t0)
        if self.week < len(self.sched):
            t0 = time.perf_counter()
            H, A = self.sched[self.week]
            for h, a in zip(H.tolist(), A.tolist()):
                self.play(h, a)
            self.tick("matches", t0)
        self.week += 1

    def lineup(self, club):
        by = [[], [], [], []]
        for p in self.squads[club]:
            if p.inj == 0:
                by[p.posg].append((p.ca * (1.0 - p.fatigue / 200.0), p))
        sel, gm = [], [0.0] * 4
        for g in range(4):
            by[g].sort(key=lambda x: -x[0])
            take = by[g][:int(QUOTA[g])]
            sel.extend(take)
            gm[g] = sum(s for s, _ in take) / float(QUOTA[g])
        return sel, gm

    def play(self, h, a):
        rng = self.rng
        sh, gh = self.lineup(h)
        sa, ga = self.lineup(a)
        att_h = 0.35 * gh[2] + 0.65 * gh[3]
        att_a = 0.35 * ga[2] + 0.65 * ga[3]
        def_h = 0.25 * gh[0] + 0.75 * gh[1]
        def_a = 0.25 * ga[0] + 0.75 * ga[1]
        lam_h = min(6.0, max(0.05, 1.45 * math.exp(0.035 * (att_h - def_a))))
        lam_a = min(6.0, max(0.05, 1.15 * math.exp(0.035 * (att_a - def_h))))
        g_h, g_a = poisson(rng, lam_h), poisson(rng, lam_a)
        for sel, goals in ((sh, g_h), (sa, g_a)):
            wts = [SC_W[p.posg] * max(s, 1.0) for s, p in sel]
            tot = sum(wts)
            for _ in range(min(goals, 8)):
                if tot <= 0:
                    break
                u = rng.random() * tot
                acc = 0.0
                for (s, p), w in zip(sel, wts):
                    acc += w
                    if acc >= u:
                        p.goals += 1
                        break
            for s, p in sel:
                p.minutes += 90
                p.apps += 1
                p.fatigue = min(100.0, p.fatigue + 22.0)
                if rng.random() < 0.004 * (p.prone / 10.0) * (1.0 + p.fatigue / 100.0):
                    p.inj = rng.randint(1, 8)
        self.pts[h] += 3 if g_h > g_a else (1 if g_h == g_a else 0)
        self.pts[a] += 3 if g_a > g_h else (1 if g_h == g_a else 0)
        self.n_matches += 1
        self.goals_total += g_h + g_a

    def rollover(self):
        t0 = time.perf_counter()
        rng = self.rng
        archive = [(p.pid, p.club, p.age, p.apps, p.minutes, p.goals, p.ca) for p in self.players]
        self.last_archive_rows = len(archive)
        self.tick("archive", t0)
        t0 = time.perf_counter()
        sched_weeks = max(1, len(self.sched))
        for p in self.players:
            a = p.age
            gap = min(1.0, max(0.0, (p.pa - p.ca) / 100.0))
            pt = min(1.0, p.minutes / (sched_weeks * 90.0))
            rate = 0.30 if a <= 21 else (0.06 if a <= 27 else -0.10 - 0.03 * max(a - 30, 0))
            base = rate * (0.4 + gap) * (0.5 + pt)
            att = p.att
            gauss = rng.gauss
            rnd = rng.random
            old = a > 30
            for i in range(N_ATTR):
                d = base + gauss(0.0, 0.35)
                if d < 0 and old and i in PHYS_SET:
                    d *= 1.5
                d += rnd()
                v = att[i] + math.floor(d)
                att[i] = 1 if v < 1 else (20 if v > 20 else v)
            p.age = a + 1
            p.ca = calc_ca(att, p.posg)
        self.tick("development", t0)
        t0 = time.perf_counter()
        self.year += 1
        keep = []
        for p in self.players:
            if p.contract_end <= self.year - 1 and rng.random() > 0.55 + 0.3 * p.ca / 100.0:
                p.club = -1
            if rng.random() < min(1.0, max(0.0, (p.age - 32.0) * 0.18)) or p.age >= 40:
                continue
            p.minutes = p.apps = p.goals = 0
            p.fatigue = 0.0
            p.inj = 0
            keep.append(p)
        self.players = keep
        C = len(self.squads)
        self.squads = [[] for _ in range(C)]
        free = []
        for p in self.players:
            if p.club >= 0:
                self.squads[p.club].append(p)
            else:
                free.append(p)
        free.sort(key=lambda p: -p.ca)
        slots = []
        for c in range(C):
            slots.extend([c] * max(0, self.club_target[c] - len(self.squads[c])))
        slots.sort(key=lambda c: -self.club_rep[c] + rng.random() * 3.0)
        for p, c in zip(free, slots):
            p.club = c
            p.contract_end = self.year + rng.randint(1, 3)
            self.squads[c].append(p)
        self.players = [p for p in self.players if p.club >= 0]
        for c in slots[len(free):]:
            p = P()
            g = int(POS_PATTERN[rng.randrange(len(POS_PATTERN))])
            ab = min(80.0, max(3.0, rng.gauss(8 + 0.45 * self.club_rep[c], 6.0)))
            p.pid, p.club, p.age, p.posg = -1, c, rng.randint(16, 18), g
            p.att = [min(20, max(1, round(2 + ab / 100 * 14 * 0.7 + rng.gauss(0, 1.3)))) for _ in range(N_ATTR)]
            p.pa = int(min(100, ab + rng.gammavariate(2.0, 8.0)))
            p.ca = calc_ca(p.att, g)
            p.nat = 0
            p.contract_end = self.year + rng.randint(2, 4)
            p.wage = (ab / 100.0) ** 2 * 4.0e6
            p.value = p.wage * 12
            p.prone = rng.randint(1, 20)
            p.pers = [rng.randint(1, 20) for _ in range(8)]
            p.fatigue, p.inj, p.minutes, p.apps, p.goals = 0.0, 0, 0, 0, 0
            self.players.append(p)
            self.squads[c].append(p)
        self.pts = [0] * C
        self.week = 0
        self.tick("contracts_youth", t0)


def main():
    n = int(sys.argv[1])
    mode = sys.argv[2] if len(sys.argv) > 2 else "season"  # season | weeks:K
    r0 = rss_mb()
    t = time.perf_counter()
    w = make_world(n)
    t_gen = time.perf_counter() - t
    r1 = rss_mb()
    t = time.perf_counter()
    sim = ObjSim(w)
    t_conv = time.perf_counter() - t
    mem = rss_mb() - r1
    out = {"candidate": "python_objects", "players": n, "clubs": w["n_clubs"], "match_weeks": len(w["sched_h"]),
           "t_build_s": t_conv, "mem_objects_mb": mem, "bytes_per_player": mem * 2**20 / n}
    if mode == "build":
        print(__import__("json").dumps(out))
        return
    k = len(w["sched_h"]) if mode == "season" else int(mode.split(":")[1])
    t = time.perf_counter()
    wk = []
    for _ in range(k):
        tw = time.perf_counter()
        sim.step_week()
        wk.append(time.perf_counter() - tw)
    out["weeks_run"] = k
    out["t_weeks_s"] = time.perf_counter() - t
    out["week_p50_s"] = sorted(wk)[len(wk) // 2]
    out["matches"] = sim.n_matches
    out["goals_per_match"] = sim.goals_total / max(1, sim.n_matches)
    if mode == "season":
        t = time.perf_counter()
        sim.rollover()
        out["t_rollover_s"] = time.perf_counter() - t
        out["t_total_s"] = out["t_weeks_s"] + out["t_rollover_s"]
    out["phase_s"] = sim.t
    out["rss_mb"] = rss_mb()
    out["peak_mb"] = peak_mb()
    print(__import__("json").dumps(out))


if __name__ == "__main__":
    main()
