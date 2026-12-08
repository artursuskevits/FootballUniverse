"""Youth/reserve competitions and long-term history storage."""
import shutil

import numpy as np
import pytest

from footballuniverse import archive, youth
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    w = create_world("synthetic", "small", seed=5)[0]
    Simulation(w).run_days(420)
    root = tmp_path_factory.mktemp("youth") / "world"
    save_world(w, root)
    return w, root


def test_youth_competitions_play_with_one_person_per_player(saved):
    w, _ = saved
    mt = w.tables["matches"]
    assert (youth.is_youth_match(w, mt.col("comp_id")) & (mt.col("status") == 1)).sum() > 500
    assert check_invariants(w) == []
    assert w.events.counts.get("YouthSeasonEnded")
    pt, cl = w.tables["persons"], w.tables["clubs"]
    assert len(np.unique(pt.ids())) == pt.n
    borrowed = cl.ids()[cl.col("borrowed") == 1]
    assert len(borrowed) and not np.isin(pt.col("club_id"), borrowed).any()      # entry teams own nobody


def test_youth_age_limit(saved):
    w, _ = saved
    ps, pt, ct = w.tables["pstats"], w.tables["persons"], w.tables["comps"]
    comps = ct.ids()[ct.col("kind") == youth.KIND_YOUTH]
    sel = np.nonzero(np.isin(ps.col("comp_id"), comps) & (ps.col("minutes") > 0))[0]
    assert len(sel)
    ref = np.array([w.meta["youth_ref"][str(int(s))] for s in ps.col("season")[sel]])
    birth = pt.col("birth_day")[[pt.row(int(p)) for p in ps.col("person_id")[sel]]]
    limit = max([youth.DEFAULT_CATEGORY, *youth.CATEGORIES.values()])[0]
    assert ((ref - birth) / 365.25).max() < limit + youth.OVERAGE_SPAN


def test_season_archive_keeps_everything_and_survives_save(saved, tmp_path):
    _, root = saved
    shutil.copytree(root, tmp_path / "a")                       # a save is portable: copy the directory
    w, _ = load_world(tmp_path / "a")
    mt, ps = w.tables["matches"], w.tables["pstats"]
    season = int(mt.col("season")[mt.col("status") == 1].min())
    mid = int(mt.ids()[np.nonzero((mt.col("season") == season) & (mt.col("status") == 1))[0][0]])
    n_matches, goals = mt.n, int(ps.col("goals").sum())
    assert archive.compact(w, season + 1) > 0
    assert w.tables["matches"].n < n_matches
    assert archive.view(w, "matches").n == n_matches
    assert int(archive.view(w, "pstats").col("goals").sum()) == goals
    assert archive.view(w, "matches", where=lambda c: c["id"] == mid).n == 1
    assert check_invariants(w) == []
    save_world(w, tmp_path / "a")
    assert all(c["blob"] is None for c in w.archive)
    shutil.copytree(tmp_path / "a", tmp_path / "b")
    loaded, _ = load_world(tmp_path / "b")
    assert loaded.state_hash() == w.state_hash()
    assert archive.view(loaded, "matches", where=lambda c: c["id"] == mid).n == 1
    Simulation(w).run_days(20)
    Simulation(loaded).run_days(20)
    assert loaded.state_hash() == w.state_hash()


def test_a_division_too_large_for_two_rounds_plays_one_instead_of_stopping_the_world():
    from footballuniverse import formats, stages
    from footballuniverse.competitions import runtime
    from footballuniverse.calendar import ymd_to_day
    from footballuniverse.db.modes import create_world

    w = create_world("synthetic", "small", seed=5)[0]
    cl, ct = w.tables["clubs"], w.tables["comps"]
    comp = int(ct.ids()[ct.col("kind") == 0][0])
    aid = int(ct.cols["assoc_id"][ct.row(comp)])
    members = cl.ids()[(cl.col("assoc_id") != aid) & (cl.col("comp_id") != 0)][:38]
    stages.start_competition(w, runtime(w), comp, 2031, members, (ymd_to_day(2031, 8, 1), ymd_to_day(2032, 3, 15)), 8, 1)
    assert stages.season_spec(w, comp, 2031)["key"] == formats.CROWDED["key"]
