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
    w, _cat, _rep = create_world("real")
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


@needs_real
def test_real_world_international_editions_over_three_seasons_then_reload_mid_edition():
    """Stage E: three UEFA editions in a row (simulated title holders, coefficient-driven access lists), every season clean,
    no club twice in an edition, no rest waivers; then save/load in the middle of the fourth edition's league phase."""
    from footballuniverse import coefficients, nations
    w, _cat, _rep = create_world("real")
    _seasons_clean(w, 3)
    eds = w.meta["intl"]["editions"]
    for s in (2026, 2027, 2028):
        ed = eds[f"UEFA:{s}"]
        assert ed["finished"], s
        clubs = [e["club"] for e in ed["entries"] if e["club"]]
        assert len(clubs) == len(set(clubs)) > 150
        lps = [c for k in ("UCL-LP", "UEL-LP", "UECL-LP") for c in ed["rounds"][k]["entrants"]]
        assert len(lps) == len(set(lps)) == 108
    for code in ("UCL", "UEL", "UECL"):
        assert [h[0] for h in w.meta["intl"]["history"][f"UEFA:{code}"]] == [2026, 2027, 2028]
    _r, status = coefficients.access_ranking(w, "UEFA", 2029)
    assert status.startswith("mixed")
    ev = [e.type for e in w.events.pending()]
    assert ev.count("MinimumRestWaived") == 0
    mt = w.tables["matches"]
    comps = [int(c) for c in w.meta["intl"]["comp_index"]]
    for r in range(mt.n):
        if int(mt.cols["comp_id"][r]) in comps:
            assert not nations.in_window(int(mt.cols["day"][r]))
    Simulation(w).run_days(110)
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
