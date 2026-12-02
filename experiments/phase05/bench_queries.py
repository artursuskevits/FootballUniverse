"""Football Browser + global transfer search benchmarks on the same world, three implementations:
 numpy (columnar scan / sorted index), sqlite (indexed tables), python objects (list scans).
Queries only touch the VisibleView (perceived values); hidden fields are not queryable.
usage: python bench_queries.py N
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

import numpy as np

from browser_api import VisibleView, perceived_columns
from common import N_ATTR, peak_mb, rss_mb
from kernel_numpy import Sim
from worldgen import make_world


def stats(ts):
    a = np.array(ts) * 1000.0
    return {"p50_ms": round(float(np.percentile(a, 50)), 3), "p95_ms": round(float(np.percentile(a, 95)), 3), "runs": len(a)}


def timeit(fn, plist, max_runs=20, budget_s=8.0):
    ts = []
    t_all = time.perf_counter()
    for p in plist[:max_runs]:
        t = time.perf_counter()
        r = fn(*p)
        ts.append(time.perf_counter() - t)
        if time.perf_counter() - t_all > budget_s and len(ts) >= 3:
            break
    return stats(ts), r


class Q:  # python-object record with only browser-visible fields
    __slots__ = ("pid", "club", "age", "posg", "nat", "contract_end", "minutes", "goals", "wage", "pca", "ppa")


def main():
    n = int(sys.argv[1])
    rng = np.random.default_rng(99)
    out = {"players": n, "env": "i5-1334U 16GB win11 py3.14 numpy2.3 sqlite3.50"}
    w = make_world(n)
    sim = Sim(w)
    t = time.perf_counter()
    for _ in range(len(w["sched_h"])):
        sim.step_week()
    out["t_prep_season_s"] = time.perf_counter() - t
    S = sim.S
    A = S["n_assoc"]
    knowledge = rng.uniform(0.2, 1.0, A)
    t = time.perf_counter()
    per = perceived_columns(S, knowledge)
    out["t_perceived_refresh_s"] = time.perf_counter() - t
    view = VisibleView(S, per)
    # ---- leakage checks
    leak = {}
    try:
        view.col("pa")
        leak["hidden_pa_blocked"] = False
    except PermissionError:
        leak["hidden_pa_blocked"] = True
    top_true = set(np.argsort(-S["pa"])[:200].tolist())
    top_perc = set(np.argsort(-per["ppa"])[:200].tolist())
    leak["top200_overlap_true_vs_perceived"] = len(top_true & top_perc) / 200.0
    out["leakage"] = leak

    pid, club, age, posg, nat = (view.col(k) for k in ("pid", "club", "age", "posg", "nat"))
    cend, minutes, goals, wage = (view.col(k) for k in ("contract_end", "minutes", "goals", "wage"))
    pca, ppa = view.col("pca"), view.col("ppa")
    club_assoc, club_league, year = S["club_assoc"], S["club_league"], S["year"]
    abroad_assoc = np.where(club >= 0, club_assoc[np.maximum(club, 0)], 255)

    # parameter sets
    nat_counts = np.bincount(nat, minlength=A)
    nats = np.nonzero(nat_counts >= max(10, n // 20000))[0]
    P1 = [(int(rng.choice(nats)),) for _ in range(40)]
    P2 = [(int(rng.integers(0, 4)), float(np.percentile(pca, rng.uniform(55, 80)))) for _ in range(40)]
    P3 = [(int(rng.integers(0, 4)), float(np.percentile(pca, rng.uniform(60, 90))), float(np.percentile(wage, rng.uniform(50, 90)))) for _ in range(40)]
    cl_sizes = np.bincount(club_league)
    leagues = np.nonzero(cl_sizes >= min(10, cl_sizes.max()))[0]
    P4 = [(int(rng.choice(leagues)),) for _ in range(40)]
    P7 = [(int(rng.integers(0, n)),) for _ in range(200)]
    P8 = [(int(rng.integers(0, S["n_clubs"])),) for _ in range(200)]

    res = {"numpy_scan": {}, "numpy_indexed": {}, "sqlite": {}, "python_objects": {}}

    # ---------- numpy scan ----------
    def q1_scan(a):
        m = (nat == a) & (age <= 21) & (abroad_assoc != a) & (club >= 0) & (cend <= year) & (minutes >= 900)
        return np.nonzero(m)[0]

    def q2_scan(g, thr):
        m = (posg == g) & (age >= 17) & (age <= 23) & (pca >= thr) & (cend <= year + 1)
        idx = np.nonzero(m)[0]
        return idx[np.argsort(-ppa[idx])[:50]]

    def q3_scan(g, thr, wmax):
        m = (posg == g) & (age <= 30) & (wage <= wmax) & (pca >= thr)
        idx = np.nonzero(m)[0]
        r = pca[idx] / np.maximum(wage[idx], 1.0)
        return idx[np.argsort(-r)[:50]]

    def q4_scan(L):
        lc = np.where(club >= 0, club_league[np.maximum(club, 0)], -1)
        idx = np.nonzero(lc == L)[0]
        return idx[np.argsort(-goals[idx].astype(np.int32))[:20]]

    def q5_scan():
        m = (club >= 0) & (abroad_assoc != nat)
        key = nat[m].astype(np.int64) * 256 + abroad_assoc[m]
        c = np.bincount(key, minlength=256 * 256)
        return np.argsort(-c)[:20]

    res["numpy_scan"]["Q1_estonian_style"] = timeit(q1_scan, P1)[0]
    res["numpy_scan"]["Q2_young_expiring_ranked_by_perceived_pa"] = timeit(q2_scan, P2)[0]
    res["numpy_scan"]["Q3_value_for_money_global"] = timeit(q3_scan, P3)[0]
    res["numpy_scan"]["Q4_top_scorers_league"] = timeit(q4_scan, P4)[0]
    res["numpy_scan"]["Q5_migration_flows"] = timeit(q5_scan, [()] * 20)[0]

    # ---------- numpy indexed ----------
    t = time.perf_counter()
    order_nat = np.argsort(nat, kind="stable")
    nat_start = np.searchsorted(nat[order_nat], np.arange(A + 1))
    order_g_pca = {g: np.nonzero(posg == g)[0] for g in range(4)}
    order_g_pca = {g: v[np.argsort(-pca[v], kind="stable")] for g, v in order_g_pca.items()}
    order_g_ppa = {g: np.nonzero(posg == g)[0] for g in range(4)}
    order_g_ppa = {g: v[np.argsort(-ppa[v], kind="stable")] for g, v in order_g_ppa.items()}
    pid_order = np.argsort(pid)
    pid_sorted = pid[pid_order]
    squad = sim.squad
    res["numpy_indexed"]["_index_build_s"] = round(time.perf_counter() - t, 3)

    def q1_idx(a):
        c = order_nat[nat_start[a]:nat_start[a + 1]]
        m = (age[c] <= 21) & (abroad_assoc[c] != a) & (club[c] >= 0) & (cend[c] <= year) & (minutes[c] >= 900)
        return c[m]

    def q2_idx(g, thr):
        o = order_g_ppa[g]
        found = []
        for i in range(0, len(o), 4000):
            c = o[i:i + 4000]
            m = (age[c] >= 17) & (age[c] <= 23) & (pca[c] >= thr) & (cend[c] <= year + 1)
            found.extend(c[m].tolist())
            if len(found) >= 50:
                break
        return found[:50]

    def q3_idx(g, thr, wmax):
        o = order_g_pca[g]
        k = int(np.searchsorted(-pca[o], -thr, side="right"))
        c = o[:k]
        m = (age[c] <= 30) & (wage[c] <= wmax)
        c = c[m]
        r = pca[c] / np.maximum(wage[c], 1.0)
        return c[np.argsort(-r)[:50]]

    def q4_idx(L):
        cl = np.nonzero(club_league == L)[0]
        idx = squad[cl].ravel()
        idx = idx[idx >= 0]
        return idx[np.argsort(-goals[idx].astype(np.int32))[:20]]

    def q7_idx(p):
        i = pid_order[np.searchsorted(pid_sorted, p)]
        return (int(pid[i]), int(club[i]), int(age[i]), float(pca[i]))

    def q8_idx(c):
        r = squad[c]
        return r[r >= 0]

    res["numpy_indexed"]["Q1_estonian_style"] = timeit(q1_idx, P1)[0]
    res["numpy_indexed"]["Q2_young_expiring_ranked_by_perceived_pa"] = timeit(q2_idx, P2)[0]
    res["numpy_indexed"]["Q3_value_for_money_global"] = timeit(q3_idx, P3)[0]
    res["numpy_indexed"]["Q4_top_scorers_league"] = timeit(q4_idx, P4)[0]
    res["numpy_indexed"]["Q7_profile_lookup"] = timeit(q7_idx, P7, 200)[0]
    res["numpy_indexed"]["Q8_club_squad"] = timeit(q8_idx, P8, 200)[0]

    # Q9: similar players on perceived attributes (visible-only vector)
    t = time.perf_counter()
    noise = (np.random.default_rng(5).normal(0, 1.2, S["att"].shape)).astype(np.float32)
    patt = np.clip(S["att"].astype(np.float32) + noise, 1, 20).astype(np.int8)
    res["numpy_indexed"]["_perceived_attr_build_s"] = round(time.perf_counter() - t, 3)

    def q9(i):
        g = posg[i]
        c = order_g_pca[int(g)]
        v = patt[i].astype(np.float32)
        step, best = 400_000, []
        d_all = []
        for k in range(0, len(c), step):
            cc = c[k:k + step]
            d = ((patt[cc].astype(np.float32) - v) ** 2).sum(1)
            d_all.append((d, cc))
        d = np.concatenate([x[0] for x in d_all])
        cc = np.concatenate([x[1] for x in d_all])
        return cc[np.argsort(d)[:10]]

    res["numpy_indexed"]["Q9_similar_players_43dim"] = timeit(q9, [(int(x),) for x in rng.integers(0, n, 20)], 10)[0]

    # ---------- sqlite ----------
    dbp = os.path.join(os.environ.get("TEMP", "."), f"p05_q_{n}.db")
    if os.path.exists(dbp):
        os.remove(dbp)
    con = sqlite3.connect(dbp)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute("PRAGMA cache_size=-400000")
    t = time.perf_counter()
    con.execute("CREATE TABLE players(pid INTEGER PRIMARY KEY, club INT, age INT, posg INT, nat INT, contract_end INT, minutes INT, goals INT, wage REAL, pca REAL, ppa REAL)")
    con.execute("CREATE TABLE clubs(id INTEGER PRIMARY KEY, assoc INT, league INT)")
    cols = [pid.tolist(), club.tolist(), age.tolist(), posg.tolist(), nat.tolist(), cend.tolist(), minutes.tolist(), goals.tolist(), wage.tolist(), pca.tolist(), ppa.tolist()]
    con.executemany("INSERT INTO players VALUES(?,?,?,?,?,?,?,?,?,?,?)", zip(*cols))
    con.executemany("INSERT INTO clubs VALUES(?,?,?)", zip(range(S["n_clubs"]), club_assoc.tolist(), club_league.tolist()))
    con.commit()
    t_ins = time.perf_counter() - t
    t = time.perf_counter()
    con.execute("CREATE INDEX i_nat ON players(nat, age)")
    con.execute("CREATE INDEX i_pos ON players(posg, pca)")
    con.execute("CREATE INDEX i_posppa ON players(posg, ppa)")
    con.execute("CREATE INDEX i_club ON players(club)")
    con.execute("CREATE INDEX i_cl ON clubs(league)")
    con.commit()
    res["sqlite"]["_build"] = {"insert_s": round(t_ins, 2), "index_s": round(time.perf_counter() - t, 2), "db_mb": round(os.path.getsize(dbp) / 2**20, 1)}
    con.execute("ANALYZE")

    def s1(a):
        return con.execute("SELECT p.pid FROM players p JOIN clubs c ON c.id=p.club WHERE p.nat=? AND p.age<=21 AND c.assoc<>p.nat AND p.club>=0 AND p.contract_end<=? AND p.minutes>=900", (a, year)).fetchall()

    def s2(g, thr):
        return con.execute("SELECT pid FROM players WHERE posg=? AND age BETWEEN 17 AND 23 AND pca>=? AND contract_end<=? ORDER BY ppa DESC LIMIT 50", (g, thr, year + 1)).fetchall()

    def s3(g, thr, wmax):
        return con.execute("SELECT pid, pca/MAX(wage,1) r FROM players WHERE posg=? AND pca>=? AND age<=30 AND wage<=? ORDER BY r DESC LIMIT 50", (g, thr, wmax)).fetchall()

    def s4(L):
        return con.execute("SELECT p.pid FROM players p JOIN clubs c ON c.id=p.club WHERE c.league=? ORDER BY p.goals DESC LIMIT 20", (L,)).fetchall()

    def s5():
        return con.execute("SELECT p.nat, c.assoc, COUNT(*) n FROM players p JOIN clubs c ON c.id=p.club WHERE p.club>=0 AND c.assoc<>p.nat GROUP BY p.nat, c.assoc ORDER BY n DESC LIMIT 20").fetchall()

    def s7(p):
        return con.execute("SELECT * FROM players WHERE pid=?", (p,)).fetchone()

    def s8(c):
        return con.execute("SELECT pid FROM players WHERE club=?", (c,)).fetchall()

    res["sqlite"]["Q1_estonian_style"] = timeit(s1, P1)[0]
    res["sqlite"]["Q2_young_expiring_ranked_by_perceived_pa"] = timeit(s2, P2)[0]
    res["sqlite"]["Q3_value_for_money_global"] = timeit(s3, P3)[0]
    res["sqlite"]["Q4_top_scorers_league"] = timeit(s4, P4)[0]
    res["sqlite"]["Q5_migration_flows"] = timeit(s5, [()] * 5)[0]
    res["sqlite"]["Q7_profile_lookup"] = timeit(s7, P7, 200)[0]
    res["sqlite"]["Q8_club_squad"] = timeit(s8, P8, 200)[0]
    con.close()
    try:
        os.remove(dbp)
    except OSError:
        pass

    # ---------- python objects (list scans) ----------
    t = time.perf_counter()
    objs = []
    L = [pid.tolist(), club.tolist(), age.tolist(), posg.tolist(), nat.tolist(), cend.tolist(), minutes.tolist(), goals.tolist(), wage.tolist(), pca.tolist(), ppa.tolist()]
    for row in zip(*L):
        o = Q()
        (o.pid, o.club, o.age, o.posg, o.nat, o.contract_end, o.minutes, o.goals, o.wage, o.pca, o.ppa) = row
        objs.append(o)
    res["python_objects"]["_build_s"] = round(time.perf_counter() - t, 2)
    ca_l, cl_l = club_assoc.tolist(), club_league.tolist()

    def o1(a):
        return [o.pid for o in objs if o.nat == a and o.age <= 21 and o.club >= 0 and ca_l[o.club] != a and o.contract_end <= year and o.minutes >= 900]

    def o2(g, thr):
        c = [o for o in objs if o.posg == g and 17 <= o.age <= 23 and o.pca >= thr and o.contract_end <= year + 1]
        c.sort(key=lambda o: -o.ppa)
        return c[:50]

    def o3(g, thr, wmax):
        c = [o for o in objs if o.posg == g and o.age <= 30 and o.wage <= wmax and o.pca >= thr]
        c.sort(key=lambda o: -o.pca / max(o.wage, 1.0))
        return c[:50]

    def o4(Lg):
        c = [o for o in objs if o.club >= 0 and cl_l[o.club] == Lg]
        c.sort(key=lambda o: -o.goals)
        return c[:20]

    def o5():
        d = {}
        for o in objs:
            if o.club >= 0 and ca_l[o.club] != o.nat:
                k = (o.nat, ca_l[o.club])
                d[k] = d.get(k, 0) + 1
        return sorted(d.items(), key=lambda x: -x[1])[:20]

    res["python_objects"]["Q1_estonian_style"] = timeit(o1, P1, 10, 6.0)[0]
    res["python_objects"]["Q2_young_expiring_ranked_by_perceived_pa"] = timeit(o2, P2, 10, 6.0)[0]
    res["python_objects"]["Q3_value_for_money_global"] = timeit(o3, P3, 10, 6.0)[0]
    res["python_objects"]["Q4_top_scorers_league"] = timeit(o4, P4, 10, 6.0)[0]
    res["python_objects"]["Q5_migration_flows"] = timeit(o5, [()] * 5, 5, 6.0)[0]
    del objs

    out["queries"] = res
    out["rss_mb"] = rss_mb()
    out["peak_mb"] = peak_mb()
    os.makedirs("results", exist_ok=True)
    with open(f"results/queries_{n}.json", "w") as f:
        json.dump(out, f, indent=1)
    print("done", n)


if __name__ == "__main__":
    main()
