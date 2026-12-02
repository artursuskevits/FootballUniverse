"""Reference simulation kernel, NumPy structure-of-arrays implementation.

Workload per week: recovery/injury healing for ALL players, league fixtures for ALL leagues (lineup selection by
position-weighted attributes x freshness, Poisson goals, scorers, minutes, fatigue, injuries, standings, result log),
weekly AI transfer decisions with a global market search (sequential, with competition for the same players).
Season rollover: attribute-level development/aging, contracts, retirement, free-agent allocation, youth intake,
finances, per-player-season archive written to disk.
Not included (stated limitation): cups, continental/international competitions, promotion/relegation, in-match subs.
Independent RNG streams per subsystem (SeedSequence.spawn).
"""
from __future__ import annotations

import json
import os

import numpy as np

from common import (GK, DEF, FWD, MID, N_ATTR, PHYS, POS_PATTERN, QUOTA, ROLE_PROFILE, SCORER_POS_W, SMAX, W,
                    PERSIST_ARRAYS, state_hash)
from worldgen import compute_ca

STREAMS = ["match", "injury", "dev", "contract", "youth", "transfer"]
A4 = np.arange(4)


class Sim:
    def __init__(self, world: dict, seed: int = 7, archive_dir: str | None = None):
        self.S = {k: v for k, v in world.items()}
        self.seed = seed
        ss = np.random.SeedSequence(seed).spawn(len(STREAMS))
        self.rng = {n: np.random.Generator(np.random.PCG64(s)) for n, s in zip(STREAMS, ss)}
        self.archive_dir = archive_dir
        self.week = 0
        self.t = {}
        self.season_results = []
        C = self.S["n_clubs"]
        self.pts = np.zeros(C, np.int32)
        self.gf = np.zeros(C, np.int32)
        self.ga = np.zeros(C, np.int32)
        self.played = np.zeros(C, np.int16)
        self.transfers_log = []
        self.n_matches = 0
        self.n_transfers = 0
        self.champions = []
        self.build_squads()
        self.build_market_index()

    # ---------- timing ----------
    def tick(self, key, t0):
        import time
        self.t[key] = self.t.get(key, 0.0) + (time.perf_counter() - t0)

    # ---------- indexes ----------
    def build_squads(self):
        S = self.S
        club = S["club"]
        C = S["n_clubs"]
        ids = np.nonzero(club >= 0)[0]
        order = ids[np.argsort(club[ids], kind="stable")]
        cs = club[order]
        counts = np.bincount(cs, minlength=C)
        starts = np.cumsum(counts) - counts
        pos = np.arange(len(order)) - starts[cs]
        sq = np.full((C, SMAX), -1, np.int32)
        ok = pos < SMAX
        sq[cs[ok], pos[ok]] = order[ok]
        self.squad = sq
        self.smax = int(min(counts.max(), SMAX))
        self.counts = counts

    def build_market_index(self):
        S = self.S
        ca = S["ca"]
        posg = S["posg"]
        order = np.argsort(-ca, kind="stable")
        self.market = {g: order[posg[order] == g] for g in range(4)}

    # ---------- weekly ----------
    def step_week(self):
        import time
        S = self.S
        t0 = time.perf_counter()
        fat, inj = S["fatigue"], S["inj"]
        np.maximum(fat - 9.0, 0.0, out=fat)
        inj -= (inj > 0).astype(np.uint8)
        self.tick("recover", t0)

        if self.week < len(S["sched_h"]):
            t0 = time.perf_counter()
            self.play_fixtures(S["sched_h"][self.week], S["sched_a"][self.week])
            self.tick("matches", t0)
        t0 = time.perf_counter()
        self.transfer_step()
        self.tick("transfers", t0)
        self.week += 1

    def play_fixtures(self, H, Aw):
        S = self.S
        rng_m, rng_i = self.rng["match"], self.rng["injury"]
        M = len(H)
        teams = np.concatenate([H, Aw])
        T = len(teams)
        sm = self.smax
        sq = self.squad[teams, :sm]
        valid = sq >= 0
        idx = np.where(valid, sq, 0)
        fat, inj = S["fatigue"], S["inj"]
        avail = valid & (inj[idx] == 0)
        score = np.where(avail, S["ca"][idx] * (1.0 - fat[idx] / 200.0), -1.0).astype(np.float32)
        g = S["posg"][idx]
        key = np.where(avail, g.astype(np.float32) * 1000.0 - score, 1e6)
        order = np.argsort(key, axis=1)
        g_s = np.take_along_axis(g, order, 1)
        av_s = np.take_along_axis(avail, order, 1)
        onehot = (g_s[:, :, None] == A4[None, None, :]) & av_s[:, :, None]
        cum = np.cumsum(onehot, axis=2 - 1) - 1  # cumulative along slot axis
        rank = np.take_along_axis(cum, g_s[:, :, None].astype(np.int64), 2)[:, :, 0]
        sel_s = av_s & (rank < QUOTA[g_s])
        sel = np.zeros_like(avail)
        np.put_along_axis(sel, order, sel_s, 1)

        gm = np.zeros((T, 4), np.float32)
        for q in range(4):
            m = sel & (g == q)
            gm[:, q] = (np.where(m, score, 0.0)).sum(1) / QUOTA[q]
        attack = 0.35 * gm[:, MID] + 0.65 * gm[:, FWD]
        defence = 0.25 * gm[:, GK] + 0.75 * gm[:, DEF]
        lam_h = np.clip(1.45 * np.exp(0.035 * (attack[:M] - defence[M:])), 0.05, 6.0)
        lam_a = np.clip(1.15 * np.exp(0.035 * (attack[M:] - defence[:M])), 0.05, 6.0)
        goals = np.empty(T, np.int64)
        goals[:M] = rng_m.poisson(lam_h)
        goals[M:] = rng_m.poisson(lam_a)
        gl = np.minimum(goals, 8)

        # scorers
        wts = np.where(sel, SCORER_POS_W[g] * np.maximum(score, 1.0), 0.0)
        cw = np.cumsum(wts, axis=1)
        tot = cw[:, -1]
        u = rng_m.random((T, 8)) * tot[:, None]
        sc_slot = (cw[:, None, :] < u[:, :, None]).sum(2)
        sc_slot = np.minimum(sc_slot, sm - 1)
        have = (np.arange(8)[None, :] < gl[:, None]) & (tot[:, None] > 0)
        scorers = np.take_along_axis(idx, sc_slot, 1)[have]
        N = len(S["pid"])
        gadd = np.bincount(scorers, minlength=N)
        S["goals"][:] = np.minimum(S["goals"].astype(np.int64) + gadd, 255).astype(np.uint8)
        sel_idx = idx[sel]
        S["minutes"][sel_idx] += 90
        S["apps"][sel_idx] += 1
        fat[sel_idx] = np.minimum(fat[sel_idx] + 22.0, 100.0)
        # injuries (injury stream)
        p = 0.004 * (S["prone"][sel_idx] / 10.0) * (1.0 + fat[sel_idx] / 100.0)
        hit = rng_i.random(len(sel_idx)) < p
        hit_idx = sel_idx[hit]
        inj[hit_idx] = rng_i.integers(1, 9, len(hit_idx)).astype(np.uint8)

        # standings + result log
        hg, ag = goals[:M], goals[M:]
        C = S["n_clubs"]
        hp = np.where(hg > ag, 3, np.where(hg == ag, 1, 0))
        ap = np.where(ag > hg, 3, np.where(hg == ag, 1, 0))
        self.pts += (np.bincount(H, weights=hp, minlength=C) + np.bincount(Aw, weights=ap, minlength=C)).astype(np.int32)
        self.gf += (np.bincount(H, weights=hg, minlength=C) + np.bincount(Aw, weights=ag, minlength=C)).astype(np.int32)
        self.ga += (np.bincount(H, weights=ag, minlength=C) + np.bincount(Aw, weights=hg, minlength=C)).astype(np.int32)
        self.played += (np.bincount(H, minlength=C) + np.bincount(Aw, minlength=C)).astype(np.int16)
        self.season_results.append(np.stack([H, Aw, hg.astype(np.int32), ag.astype(np.int32)], 1).astype(np.int32))
        self.n_matches += M
        self.last_goals = goals

    # ---------- transfers ----------
    def transfer_step(self):
        S = self.S
        rng = self.rng["transfer"]
        C = S["n_clubs"]
        in_window = self.week < 8 or 22 <= self.week < 26
        n_dec = int(C * (0.02 if in_window else 0.003))
        if n_dec == 0:
            return
        self.build_market_index()
        club, ca, value, age, posg = S["club"], S["ca"], S["value"], S["age"], S["posg"]
        buyers = rng.choice(C, size=n_dec, replace=False)
        moved = set()
        for c in buyers:
            c = int(c)
            if self.counts[c] >= SMAX - 4:
                continue
            row = self.squad[c, :self.smax]
            row = row[row >= 0]
            if len(row) == 0:
                continue
            # need = group with lowest mean of its top-quota abilities
            need, worst = 0, 1e9
            for q in range(4):
                mine = np.sort(ca[row[posg[row] == q]])[::-1][:QUOTA[q]]
                m = mine.mean() if len(mine) == QUOTA[q] else 0.0
                if m < worst:
                    worst, need = m, q
            budget = S["club_fin"][c] * 0.25
            cand = self.market[need][:6000]
            ok = (club[cand] != c) & (value[cand] <= budget) & (age[cand] <= 34) & (ca[cand] > worst + 2.0)
            cand = cand[ok]
            if len(cand) == 0:
                continue
            utility = ca[cand] - 8.0 * (value[cand] / max(budget, 1.0))
            for j in np.argsort(-utility)[:5]:
                p = int(cand[j])
                if p in moved:
                    continue
                seller = int(club[p])
                fee = float(value[p]) * (1.0 + 0.05 * rng.random())
                if seller >= 0:
                    S["club_fin"][seller] += fee
                    self.counts[seller] -= 1
                S["club_fin"][c] -= fee
                club[p] = c
                self.counts[c] += 1
                moved.add(p)
                self.n_transfers += 1
                break
        if moved:
            self.build_squads()

    # ---------- season rollover ----------
    def rollover(self):
        import time
        S = self.S
        year = S["year"]
        t0 = time.perf_counter()
        N = len(S["pid"])
        # archive: player-season rows + results + standings
        rows = {k: S[k].copy() for k in ("pid", "club", "age", "apps", "minutes", "goals")}
        rows["ca"] = S["ca"].astype(np.float16)
        res = np.concatenate(self.season_results) if self.season_results else np.zeros((0, 4), np.int32)
        if self.archive_dir:
            os.makedirs(self.archive_dir, exist_ok=True)
            np.savez(os.path.join(self.archive_dir, f"season_{year}.npz"), **rows, results=res,
                     pts=self.pts, gf=self.gf, ga=self.ga)
        self.tick("archive", t0)

        t0 = time.perf_counter()
        rng = self.rng["dev"]
        age = S["age"]
        att = S["att"]
        minutes = S["minutes"].astype(np.float32)
        sched_weeks = max(1, len(S["sched_h"]))
        pt = np.clip(minutes / (sched_weeks * 90.0), 0, 1)
        gap = np.clip((S["pa"].astype(np.float32) - S["ca"]) / 100.0, 0, 1)
        a = age.astype(np.float32)
        rate = np.where(a <= 21, 0.30, np.where(a <= 27, 0.06, -0.10 - 0.03 * np.maximum(a - 30, 0))).astype(np.float32)
        phys_mask = np.zeros(N_ATTR, np.float32)
        phys_mask[list(PHYS)] = 1.0
        step = 100_000
        for i in range(0, N, step):
            sl = slice(i, i + step)
            n = len(att[sl])
            base = (rate[sl] * (0.4 + gap[sl]) * (0.5 + pt[sl]))[:, None]
            noise = rng.standard_normal((n, N_ATTR), dtype=np.float32) * 0.35
            d = base + noise
            d = np.where((d < 0) & (a[sl, None] > 30), d * (1.0 + 0.5 * phys_mask[None, :]), d)
            d = d + rng.random((n, N_ATTR), dtype=np.float32)
            att[sl] = np.clip(att[sl].astype(np.int16) + np.floor(d).astype(np.int16), 1, 20).astype(np.uint8)
        age += 1
        S["ca"] = compute_ca(att, S["posg"])
        self.tick("development", t0)

        t0 = time.perf_counter()
        rc = self.rng["contract"]
        club = S["club"]
        S["year"] = year + 1
        expiring = (S["contract_end"] <= year) & (club >= 0)
        p_renew = 0.55 + 0.3 * (S["ca"] / 100.0)
        release = expiring & (rc.random(N) > p_renew)
        club[release] = -1
        S["contract_end"][expiring & ~release] = (year + 1 + rc.integers(1, 5, int(np.count_nonzero(expiring & ~release)))).astype(np.uint16)
        a = S["age"].astype(np.float32)
        p_ret = np.clip((a - 32.0) * 0.18, 0.0, 1.0)
        retire = (rc.random(N) < p_ret) | (S["age"] >= 40)
        # retired -> archive-only: drop from active arrays
        keep = ~retire
        self.n_retired = int(retire.sum())
        if retire.any():
            for k in PERSIST_ARRAYS:
                S[k] = S[k][keep]
        club = S["club"]
        # reset season stats
        S["minutes"][:] = 0
        S["apps"][:] = 0
        S["goals"][:] = 0
        S["fatigue"][:] = 0
        S["inj"][:] = 0
        self.tick("contracts", t0)

        t0 = time.perf_counter()
        # fill squads: best free agents to richest deficit clubs, rest youth
        rng_y = self.rng["youth"]
        C = S["n_clubs"]
        cnt = np.bincount(club[club >= 0], minlength=C)
        deficit = np.maximum(S["club_target"] - cnt, 0)
        slots = np.repeat(np.arange(C), deficit)
        order_c = np.argsort(-S["club_rep"][slots] + rng_y.random(len(slots)) * 3.0, kind="stable")
        slots = slots[order_c]
        fa = np.nonzero(club < 0)[0]
        fa = fa[np.argsort(-S["ca"][fa], kind="stable")]
        n_fa = min(len(fa), len(slots))
        club[fa[:n_fa]] = slots[:n_fa]
        S["contract_end"][fa[:n_fa]] = (S["year"] + rng_y.integers(1, 4, n_fa)).astype(np.uint16)
        rest = slots[n_fa:]
        if len(rest):
            self.add_youth(rest, rng_y)
        # leftover free agents are released permanently (keep free-agent pool bounded)
        club = S["club"]
        fa_left = club < 0
        if fa_left.any():
            keep = ~fa_left
            for k in PERSIST_ARRAYS:
                S[k] = S[k][keep]
        # finances
        club = S["club"]
        wages = np.bincount(club, weights=S["wage"].astype(np.float64), minlength=C)
        revenue = S["club_rep"].astype(np.float64) ** 2 * 3.0e4 * 1.1
        S["club_fin"] = np.maximum(S["club_fin"] + revenue - wages * 0.9, -5e7)
        # champions per league
        lg = S["league_assoc"]
        champ = {}
        cl = self.S["club_league"]
        order = np.lexsort((-self.gf + self.ga, -self.pts, cl))
        first = np.unique(cl[order], return_index=True)[1]
        self.champions.append(order[first].astype(np.int32))
        self.pts[:] = 0; self.gf[:] = 0; self.ga[:] = 0; self.played[:] = 0
        self.season_results = []
        self.week = 0
        self.build_squads()
        self.build_market_index()
        self.tick("youth_fin_index", t0)

    def add_youth(self, clubs_for, rng):
        S = self.S
        n = len(clubs_for)
        N0 = len(S["pid"])
        posg = POS_PATTERN[rng.integers(0, len(POS_PATTERN), n)].astype(np.uint8)
        rep = S["club_rep"][clubs_for]
        ab = np.clip(rng.normal(8 + 0.45 * rep, 6.0), 3, 80).astype(np.float32)
        age = rng.integers(16, 19, n).astype(np.uint8)
        gap = rng.gamma(2.0, 8.0, n)
        pa = np.clip(ab + gap, ab, 100).astype(np.uint8)
        prof = ROLE_PROFILE[posg]
        v = 2.0 + (ab[:, None] / 100.0) * 14.0 * (0.45 + 0.55 * prof) + rng.normal(0, 1.3, (n, N_ATTR))
        att = np.clip(np.round(v), 1, 20).astype(np.uint8)
        ca = compute_ca(att, posg)
        wage = ((ab / 100.0) ** 2 * 4.0e6 * (0.3 + rep / 100.0)).astype(np.float32)
        new = {
            "pid": np.arange(S["next_pid"], S["next_pid"] + n, dtype=np.int64), "club": clubs_for.astype(np.int32),
            "age": age, "posg": posg, "att": att, "pa": pa, "ca": ca,
            "nat": S["club_assoc"][clubs_for].astype(np.uint8),
            "contract_end": (S["year"] + rng.integers(2, 5, n)).astype(np.uint16), "wage": wage,
            "value": (wage * rng.uniform(8, 20, n)).astype(np.float32), "prone": rng.integers(1, 21, n).astype(np.uint8),
            "fatigue": np.zeros(n, np.float32), "inj": np.zeros(n, np.uint8), "minutes": np.zeros(n, np.uint16),
            "apps": np.zeros(n, np.uint8), "goals": np.zeros(n, np.uint8), "pers": rng.integers(1, 21, (n, 8)).astype(np.uint8),
        }
        S["next_pid"] += n
        for k in PERSIST_ARRAYS:
            S[k] = np.concatenate([S[k], new[k]])

    # ---------- running ----------
    def run_season(self):
        n_weeks = len(self.S["sched_h"])
        for _ in range(n_weeks):
            self.step_week()
        self.rollover()

    # ---------- persistence ----------
    def arrays(self):
        a = {k: self.S[k] for k in PERSIST_ARRAYS}
        for k in ("club_fin",):
            a[k] = self.S[k]
        a.update({"pts": self.pts, "gf": self.gf, "ga": self.ga, "played": self.played})
        a["results_cat"] = np.concatenate(self.season_results) if self.season_results else np.zeros((0, 4), np.int32)
        return a

    def rng_states(self):
        return {n: g.bit_generator.state for n, g in self.rng.items()}

    def scalars(self):
        return {"week": self.week, "year": self.S["year"], "next_pid": self.S["next_pid"],
                "n_matches": self.n_matches, "n_transfers": self.n_transfers}

    def hash(self):
        return state_hash(self.arrays(), {**self.rng_states(), **self.scalars()})

    def save(self, path):
        arr = self.arrays()
        meta = {"rng": self.rng_states(), "scalars": self.scalars(),
                "results": [r.tolist() for r in self.season_results] if len(self.season_results) < 0 else None}
        np.savez(path, **arr,
                 results_lens=np.array([len(r) for r in self.season_results], np.int64), meta=np.array(json.dumps(meta, default=str)))

    def load(self, path):
        z = np.load(path, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        for k in PERSIST_ARRAYS + ["club_fin"]:
            self.S[k] = z[k]
        self.pts, self.gf, self.ga, self.played = z["pts"], z["gf"], z["ga"], z["played"]
        for n, st in meta["rng"].items():
            self.rng[n].bit_generator.state = st
        sc = meta["scalars"]
        self.week, self.S["year"], self.S["next_pid"] = sc["week"], sc["year"], sc["next_pid"]
        self.n_matches, self.n_transfers = sc["n_matches"], sc["n_transfers"]
        cat, lens = z["results_cat"], z["results_lens"]
        self.season_results = []
        o = 0
        for l in lens:
            self.season_results.append(cat[o:o + l])
            o += l
        self.build_squads()
        self.build_market_index()
