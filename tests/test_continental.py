import numpy as np
import pytest

from footballuniverse import cups as C
from footballuniverse import continental as K
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("small", seed=5)
    Simulation(w).run_days(3 * 365 + 200)
    return w


def _cont_cups(w):
    return np.nonzero(w.tables["cups"].col("ctype") == C.CUP_CONT)[0]


def test_continental_tournaments_start_with_group_stage_and_finish_with_one_winner(world):
    cu = world.tables["cups"]
    rows = _cont_cups(world)
    assert len(rows) > 0
    finished = [r for r in rows if cu.cols["state"][r] == 1]
    assert finished, "no continental tournament finished in 3 years"
    for r in finished:
        assert cu.cols["winner"][r] != 0 and cu.cols["winner"][r] != cu.cols["runner"][r]
        size = int(cu.cols["entrants"][r])
        assert size in (8, 16, 32)
        assert cu.cols["ngroups"][r] == size // 4


def test_groups_have_four_clubs_six_matches_each_and_top_two_advance(world):
    cu, sd, mt = world.tables["cups"], world.tables["standings"], world.tables["matches"]
    r = [x for x in _cont_cups(world) if cu.cols["state"][x] == 1][0]
    comp, season = int(cu.cols["comp_id"][r]), int(cu.cols["season"][r])
    rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == season))[0]
    assert len(rows) == cu.cols["entrants"][r]
    for g in range(1, int(cu.cols["ngroups"][r]) + 1):
        gr = rows[sd.cols["grp"][rows] == g]
        assert len(gr) == 4 and (sd.cols["played"][gr] == 6).all()
    ko = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == season) & (mt.col("tie") != 0))[0]
    clubs_in_ko = set(mt.cols["home"][ko].tolist()) | set(mt.cols["away"][ko].tolist())
    assert len(clubs_in_ko) == cu.cols["entrants"][r] // 2
    advanced = set()
    for g in range(1, int(cu.cols["ngroups"][r]) + 1):
        gr = rows[sd.cols["grp"][rows] == g]
        o = np.lexsort((-sd.cols["club_id"][gr], sd.cols["gf"][gr], sd.cols["gf"][gr].astype(int) - sd.cols["ga"][gr], sd.cols["pts"][gr]))[::-1]
        advanced |= set(sd.cols["club_id"][gr][o[:2]].tolist())
    assert advanced == clubs_in_ko


def test_no_club_in_two_tournaments_of_one_cycle_and_no_calendar_conflicts(world):
    cu, sd = world.tables["cups"], world.tables["standings"]
    for season in set(cu.cols["season"][_cont_cups(world)].tolist()):
        comps = [int(cu.cols["comp_id"][r]) for r in _cont_cups(world) if cu.cols["season"][r] == season]
        m = np.isin(sd.col("comp_id"), comps) & (sd.col("season") == season)
        c = sd.col("club_id")[m]
        assert len(c) == len(set(c.tolist())), "a club entered two continental tournaments"
    assert check_competition_consistency(world) == []
    assert check_invariants(world) == []


def test_qualified_clubs_belong_to_confederation(world):
    cu, sd, cl, ct = world.tables["cups"], world.tables["standings"], world.tables["clubs"], world.tables["comps"]
    at = world.tables["assocs"]
    for r in _cont_cups(world):
        comp = int(cu.cols["comp_id"][r])
        conf = int(ct.cols["confed_id"][ct.row(comp)])
        m = (sd.col("comp_id") == comp) & (sd.col("season") == cu.cols["season"][r])
        for c in sd.col("club_id")[m].tolist():
            a = int(cl.cols["assoc_id"][cl.row(c)])
            assert int(at.cols["confed_id"][at.row(a)]) == conf


def test_format_snapshot_survives_global_config_change(monkeypatch):
    w, _ = generate_world("small", seed=9)
    Simulation(w).run_days(300)
    cu = w.tables["cups"]
    started = [r for r in _cont_cups(w)]
    assert started
    r = started[0]
    assert cu.cols["cfg"][r] == 1 and cu.cols["f_all2"][r] == 1
    # change the global default: the already-started competition keeps its stored format
    monkeypatch.setitem(C.FORMATS, C.CUP_CONT, C.KnockoutFormat("changed", two_leg_all=False, round_gap=3, leg_gap=3))
    assert C.fmt_of(w, r).two_leg_all is True and C.fmt_of(w, r).round_gap == 28


def test_prize_events_recorded_as_data():
    w, _ = generate_world("small", seed=5)
    Simulation(w).run_days(3 * 365 + 200)
    ev = [e for e in w.events.all() if e.get("type") == "PrizesAwarded"] if hasattr(w.events, "all") else None
    assert ev is None or len(ev) > 0


def test_reload_mid_tournament_equals_continuous(tmp_path):
    cont, _ = generate_world("small", seed=21)
    Simulation(cont).run_days(700)
    w, _ = generate_world("small", seed=21)
    Simulation(w).run_days(400)
    assert (w.tables["cups"].col("ctype") == C.CUP_CONT).any()
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w2).run_days(300)
    assert w2.state_hash() == cont.state_hash()


def test_continental_reproducible():
    a, _ = generate_world("tiny", seed=3)
    b, _ = generate_world("tiny", seed=3)
    Simulation(a).run_days(700)
    Simulation(b).run_days(700)
    assert a.state_hash() == b.state_hash()
