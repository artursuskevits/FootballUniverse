"""Stress category: multi-season runs of large worlds and load checks. Minutes each; NEVER part of the default run
(pyproject addopts deselects `stress`). Run: `.venv\\Scripts\\python scripts\\test.py stress` (or `pytest -m stress`).

By default the real/hybrid worlds here are the test world (open data + legacy cache, FU_TM_SNAPSHOT=off, ~2.5k clubs). With
FU_STRESS_WORLD=full they use the pinned Transfermarkt snapshot (the full ~7.4k-club / ~196k-real-player world; local data only).
The checks are the same as the production ones: invariants and competition consistency after EVERY season, save/load equality.
The standalone measurement script with timings and memory is experiments/load_test.py.
"""
import os
import shutil
import tempfile
from pathlib import Path

import pytest

import stress_expectations as X
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db import realdata
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

pytestmark = pytest.mark.stress
needs_real = pytest.mark.skipif(not realdata.available(), reason="legacy dataset not present")


@pytest.fixture(autouse=True)
def _world_size(monkeypatch):
    if os.environ.get("FU_STRESS_WORLD") == "full":
        # conftest points FU_NET_STATE at a temporary file, and the snapshot directory is derived from it: resolve the real
        # snapshots/latest.json with the default state path and pin it by absolute path (before 2026-12-04 this mode silently
        # fell back to the test world because the snapshot was looked up in the temporary directory)
        from footballuniverse.db import tm_world
        with monkeypatch.context() as m:
            m.delenv("FU_NET_STATE", raising=False)
            m.delenv("FU_TM_LIVE_DIR", raising=False)
            latest = tm_world.snapshot_dir() / "latest.json"
        if not latest.exists():
            pytest.fail(f"FU_STRESS_WORLD=full but no pinned snapshot at {latest}")
        monkeypatch.setenv("FU_TM_SNAPSHOT", str(latest))


def _played(w) -> int:
    m = w.tables["matches"]
    return int((m.col("status") == 1).sum()) if m.n else 0


def _seasons_clean(w, n: int):
    sim = Simulation(w)
    for year in range(1, n + 1):
        m0 = _played(w)
        sim.run_days(365)
        assert _played(w) > m0, f"season {year}: no matches played"
        assert check_invariants(w) == [], f"season {year}"
        assert check_competition_consistency(w) == [], f"season {year}"


@needs_real
def test_real_world_two_seasons_hold_invariants_every_season():
    w, _cat, rep = create_world("real")
    _require_full_size(w, rep)
    _seasons_clean(w, 2)


@needs_real
def test_hybrid_medium_season_then_save_load_equals_continuous():
    w, _cat, _rep = create_world("hybrid", "medium")
    _seasons_clean(w, 1)
    tmp = Path(tempfile.mkdtemp(prefix="fu_stress_"))
    try:
        save_world(w, tmp / "save")
        w2, _v = load_world(tmp / "save")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(30)
        Simulation(w2).run_days(30)
        assert w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _require_full_size(w, rep):
    """FU_STRESS_WORLD=full means the pinned full world: fewer clubs or real persons than it has is a lost snapshot, not a result."""
    if os.environ.get("FU_STRESS_WORLD") == "full":
        clubs = int((w.tables["clubs"].col("alive") == 1).sum())
        assert clubs >= X.FULL_MIN_CLUBS and (rep.get("persons_real") or 0) >= X.FULL_MIN_REAL_PERSONS, \
            f"FU_STRESS_WORLD=full but the world has {clubs} clubs and {rep.get('persons_real')} real persons"


def _describe(w, rep, capsys, title):
    """Print what world the stress test really ran on (snapshot, clubs, real players, confederations with regulations)."""
    from footballuniverse.db import tm_world
    snap = os.environ.get("FU_TM_SNAPSHOT") or "off (test world: open data + legacy cache)"
    meta = tm_world.load_snapshot() if os.environ.get("FU_TM_SNAPSHOT") else None
    cl = w.tables["clubs"]
    st = w.meta.get("intl", {})
    with capsys.disabled():
        print()
        print(f"[{title}] snapshot: {snap}" + (f" (created {meta['created']}, {len(meta['files'])} files)" if meta else ""))
        print(f"[{title}] clubs: {int((cl.col('alive') == 1).sum())}, real persons: {rep.get('persons_real')}, "
              f"synthetic persons: {rep.get('persons_synthetic')}")
        print(f"[{title}] confederations with real regulations: " +
              ", ".join(f"{c} ({st['confeds'][c]['data']})" for c in st.get("confeds", {})))


def _national_teams_clean(w):
    """E6: every finals tournament of 2027-2028 has a winner, the qualifiers decided the Euro field before its draw."""
    import numpy as np
    from footballuniverse import nations
    ed, cu, nq, ct = (w.tables[k] for k in ("nt_edition", "cups", "nt_qual", "comps"))
    played = []
    for c, s, e in zip(ed.col("comp_id").tolist(), ed.col("season").tolist(), ed.col("etype").tolist()):
        if e == 0 and s in (2027, 2028):
            r = np.nonzero((cu.col("comp_id") == c) & (cu.col("season") == s) & (cu.col("ctype") == 3))[0]
            name = ct.str_cols["name"][ct.row(c)]
            assert len(r) and cu.cols["winner"][r[0]], (name, s)
            played.append(name)
            if name == "UEFA European Championship":
                m = (nq.col("comp_id") == c) & (nq.col("season") == s)
                assert (nq.col("via")[m] == nations.VIA_QUAL).sum() > 0
    assert len(played) >= 5, played
    assert not [e for e in w.events.pending() if e.type == "QualifiersFinishedAfterFinalsDraw"]


@needs_real
def test_real_world_international_editions_over_three_seasons_then_reload_mid_edition(capsys):
    """Stages E1-E6: all confederations, FIFA and national teams in ONE real world for three seasons (consecutive editions, simulated title
    holders, history), every season clean, at most one place per club and exclusive competition group, no rest waivers, no
    match in a FIFA window; then save/load in the middle of the next editions."""
    import collections
    import time
    from footballuniverse import coefficients, intl, nations
    t0 = time.time()
    w, _cat, rep = create_world("real")
    t1 = time.time()
    _require_full_size(w, rep)
    _describe(w, rep, capsys, "intl stress")
    _seasons_clean(w, X.STRESS_SEASONS)
    t2 = time.time()
    eds = w.meta["intl"]["editions"]
    assert set(w.meta["intl"]["confeds"]) == X.CONFEDS
    for s in X.UEFA_SEASONS:
        ed = eds[f"UEFA:{s}"]
        assert ed["finished"], s
        clubs = [e["club"] for e in ed["entries"] if e["club"]]
        assert len(clubs) == len(set(clubs)) > 150
        lps = [c for k in ("UCL-LP", "UEL-LP", "UECL-LP") for c in ed["rounds"][k]["entrants"]]
        assert len(lps) == len(set(lps)) == X.UEFA_LEAGUE_PHASE_CLUBS
    for code in X.UEFA_CUPS:
        assert [h[0] for h in w.meta["intl"]["history"][f"UEFA:{code}"]] == list(X.UEFA_SEASONS)
    for key in X.FINISHED_EDITIONS:
        assert eds[key]["finished"], key
    h = w.meta["intl"]["history"]
    assert [x[0] for x in h["CONMEBOL:LIB"]] == [2026, 2027, 2028] and [x[0] for x in h["CONCACAF:CC"]] == [2026, 2027, 2028]
    assert {x[0] for x in h["CONMEBOL:REC"]} >= {2027, 2028, 2029}
    rec28 = eds["CONMEBOL:2028"]["rounds"]["REC-F"]["entrants"]
    assert set(rec28) == {next(x[1] for x in h[f"CONMEBOL:{c}"] if x[0] == 2027) for c in ("LIB", "SUD")}         # results feed the next edition
    for key, ed in eds.items():
        reg = intl.regulation(w, ed["confed"])
        per_group = collections.defaultdict(list)
        for e in ed["entries"]:
            if e["club"]:
                per_group[reg["competitions"][intl.round_def(reg, e["round"])["comp"]].get("group", "main")].append(e["club"])
        for g, lst in per_group.items():
            assert len(lst) == len(set(lst)), (key, g)
    for confed in ("AFC", "CAF", "OFC", "FIFA"):                                    # E4/E5: editions are played to the end
        done = [k for k, ed in eds.items() if k.startswith(confed + ":") and ed["finished"]]
        assert len(done) >= 2, (confed, done)
    _national_teams_clean(w)                                                        # E6
    _r, status = coefficients.access_ranking(w, "UEFA", 2029)
    assert status.startswith("mixed")
    ev = collections.Counter(e.type for e in w.events.pending())
    assert ev["MinimumRestWaived"] == 0
    mt = w.tables["matches"]
    comps = [int(c) for c in w.meta["intl"]["comp_index"]]
    for r in range(mt.n):
        if int(mt.cols["comp_id"][r]) in comps:
            assert not nations.in_window(int(mt.cols["day"][r]))
    moved = collections.Counter(e.payload["what"].split("-")[0] for e in w.events.pending() if e.type == "IntlMatchMoved")
    with capsys.disabled():
        print(f"[intl stress] build {t1 - t0:.0f} s, three seasons {t2 - t1:.0f} s")
        print(f"[intl stress] IntlMatchMoved by competition prefix: {dict(moved)}; MatchRescheduled: {ev['MatchRescheduled']}; "
              f"IntlDrawConstraintRelaxed: {ev['IntlDrawConstraintRelaxed']}; IntlPotAdjusted: {ev['IntlPotAdjusted']}; "
              f"IntlProhibitedPairByResults: {ev['IntlProhibitedPairByResults']}; IntlDoubleQualification: {ev['IntlDoubleQualification']}")
        for k, v in sorted(intl.date_deviation(w).items()):
            print(f"[intl stress] date deviation {k}: {v}")
    Simulation(w).run_days(110)                     # UEFA league phase, Libertadores quarter-finals, Concacaf group stages
    tmp = Path(tempfile.mkdtemp(prefix="fu_stress_intl_"))
    try:
        save_world(w, tmp / "save")
        w2, _v = load_world(tmp / "save")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(40)
        Simulation(w2).run_days(40)
        assert w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_synthetic_large_world_season_holds_invariants():
    w, cat, _rep = create_world("synthetic", "large")
    assert cat.integrity_check() == []
    _seasons_clean(w, 1)
