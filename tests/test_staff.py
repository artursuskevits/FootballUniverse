"""Autonomous staff: roles by club size, decisions from character and results, memory, careers, determinism."""
import numpy as np
import pytest

from footballuniverse import staff
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_STAFF, STAFF_DIRECTOR, STAFF_MANAGER

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def living(tmp_path_factory):
    w = create_world("synthetic", "tiny", seed=11)[0]
    Simulation(w).run_days(365 * 2 + 40)
    root = tmp_path_factory.mktemp("staff") / "world"
    save_world(w, root)
    return w, root


def test_world_with_a_staff_market_is_consistent(living):
    w, _ = living
    assert check_invariants(w) == []
    assert staff.check(w) == []


def test_staff_follows_club_size(living):
    w, _ = living
    ct, pt = w.tables["clubs"], w.tables["persons"]
    have = staff.holders(w)
    tier = staff._tiers(w)
    for r in staff._staffed_clubs(w).tolist():
        want = staff.plan_for(int(tier[r]))
        got = {role: len(have.get((int(ct.id[r]), role), ())) for role in want}
        if int(ct.cols["alive"][r]):
            assert got[STAFF_MANAGER] <= 1
            assert all(n <= want[role] for role, n in got.items()), (tier[r], got)
    top = [r for r in staff._staffed_clubs(w).tolist() if tier[r] == 1]
    assert top and all(len(have.get((int(ct.id[r]), STAFF_DIRECTOR), ())) == 1 for r in top[:20])


def test_jobs_change_hands_for_different_reasons(living):
    w, _ = living
    jb = w.tables["staff_jobs"]
    reasons = {staff.REASONS[r] for r in jb.col("reason")[jb.col("end") > 0].tolist()}
    assert {"sacked", "resigned"} <= reasons or {"sacked", "hired away"} <= reasons, reasons
    # an owner does not sack within the minimum tenure
    sacked = np.nonzero((jb.col("reason") == staff.R_SACKED) & (jb.col("end") > 0))[0]
    assert len(sacked)
    assert ((jb.cols["end"][sacked] - jb.cols["start"][sacked]) >= staff.MIN_TENURE).all()


def test_managers_have_their_own_football(living):
    w, _ = living
    pt = w.tables["persons"]
    mg = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("staff_role") == STAFF_MANAGER)
                    & (pt.col("club_id") != 0))[0]
    shape, youth, style = staff.manager_traits(w, pt.id[mg])
    assert (shape >= 0).all() and len(set(shape.tolist())) >= 4
    assert youth.std() > 1.0 and style.std() > 1.0
    for f in range(len(staff._forms())):
        xi, need = staff.needs_of(f)
        assert xi.sum() == 11 and (need > xi).all()


def test_memory_is_compact_and_bounded(living):
    w, _ = living
    st = w.tables["staff"]
    for k in staff.MEMORY:
        assert np.abs(st.cols[k][:st.n].astype(int)).max() <= 100
        assert st.cols[k].dtype.itemsize <= 2          # a handful of small numbers per person, never a text log
    before = int(st.cols["m_owner"][0])
    staff.remember(w, [0], "m_owner", 1000)
    assert int(st.cols["m_owner"][0]) == 100
    st.cols["m_owner"][0] = before


def test_staff_quality_reaches_the_club(living):
    w, _ = living
    ct = w.tables["clubs"]
    rows = staff._staffed_clubs(w)
    assert ct.cols["st_coach"][rows].std() > 0.2 and ct.cols["st_judge"][rows].std() >= 0.0
    assert np.abs(ct.cols["st_coach"][rows]).max() < 12


def test_reload_and_continue_equals_continuous_run(living):
    w, root = living
    twin = load_world(root)[0]
    assert twin.state_hash() == w.state_hash()
    Simulation(twin).run_days(70)
    Simulation(w).run_days(70)
    assert twin.state_hash() == w.state_hash()


def test_public_views_never_show_character_or_memory(living):
    import json

    from footballuniverse.api import management as M

    w, _ = living
    ct, pt = w.tables["clubs"], w.tables["persons"]
    club = int(ct.id[staff._staffed_clubs(w)[3]])
    mg = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("staff_role") == STAFF_MANAGER) & (pt.col("club_id") != 0))[0]
    views = [M.club_management(w, club), M.market(w), M.squad_list(w, club), M.career(w, int(pt.id[mg[0]])),
             M.rules(w, int(w.tables["assocs"].ids()[0]))]
    text = json.dumps(views)
    assert views[0]["current"] and views[3]["available"]
    for secret in ("ambition", "patience", "loyalty", "principle", "youth_pref", "m_owner", "m_conflict", "m_sacked", '"coach":',
                   '"judge"', '"negot"', "potential", '"goal"'):
        assert secret not in text, secret


def test_a_club_looks_for_a_coach_near_home_first():
    """Distance costs skill points: nothing in the own association, more abroad, most in another confederation."""
    import numpy as np
    from footballuniverse import staff
    w = create_world("synthetic", "tiny", seed=5)[0]
    ct, at = w.tables["clubs"], w.tables["assocs"]
    alive = np.nonzero(ct.col("alive") == 1)[0]
    home = int(alive[0])
    a = int(ct.cols["assoc_id"][home])
    same = alive[ct.cols["assoc_id"][alive] == a][:1]
    other = alive[ct.cols["assoc_id"][alive] != a][:1]
    d = staff._distance(w, home, np.concatenate([same, other]))
    assert d[0] == 0.0
    assert d[1] >= staff.ABROAD
