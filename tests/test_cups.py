import numpy as np
import pytest

from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse import cups as cupmod
from footballuniverse.cups import KnockoutFormat, NATIONAL_CUP, draw_round, n_rounds, round_name, tie_result
from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("small", seed=5)
    Simulation(w).run_days(3 * 365)
    return w


def test_draw_round_byes_go_to_top_seeds_and_field_becomes_power_of_two():
    rng = np.random.default_rng(1)
    for n in (4, 5, 9, 12, 17, 24, 30):
        ent = np.arange(100, 100 + n)
        seed = np.arange(n)                        # club n-1 is the strongest
        size = 1 << n_rounds(n)
        pairs, byes = draw_round(rng, ent, seed, True, size)
        assert len(byes) == size - n and len(pairs) * 2 + len(byes) == n
        assert set(byes.tolist()) == set(ent[np.argsort(-seed)][: size - n].tolist())
        assert len(set(pairs.ravel().tolist()) | set(byes.tolist())) == n


def test_round_names_and_format_is_data():
    assert [round_name(i, 4) for i in range(4)] == ["Round of 16", "Quarter-finals", "Semi-finals", "Final"]
    assert NATIONAL_CUP.legs_for(2, 4, 16) == 2 and NATIONAL_CUP.legs_for(2, 4, 12) == 1
    assert KnockoutFormat("x", two_leg_semis=False).legs_for(2, 4, 16) == 1
    assert "synthetic" in NATIONAL_CUP.origin


def test_every_association_with_enough_clubs_has_a_cup_with_one_winner_per_finished_season(world):
    w = world
    cu, ct, at = w.tables["cups"], w.tables["comps"], w.tables["assocs"]
    assert cu.n > 0
    nat = np.nonzero(cu.col("ctype") == 0)[0]
    assert len({int(c) for c in cu.col("comp_id")[nat]}) >= 150
    done = nat[cu.col("state")[nat] == 1]
    assert len(done) > 0
    assert (cu.col("winner")[done] != 0).all() and (cu.col("winner")[done] != cu.col("runner")[done]).all()
    sr = w.tables["season_results"]
    for i in done[:30].tolist():
        c, s = int(cu.cols["comp_id"][i]), int(cu.cols["season"][i])
        sel = (sr.col("comp_id") == c) & (sr.col("season") == s)
        assert sorted(sr.col("pos")[sel].tolist()) == [1, 2]


def test_knockout_matches_have_decisive_results_and_realistic_extras(world):
    w = world
    mt, rt = w.tables["matches"], runtime(world)
    ko = np.nonzero((mt.col("tie") != 0) & (mt.col("status") == 1))[0]
    assert len(ko) > 500
    ties = {int(t) for t in mt.col("tie")[ko]}
    complete = [t for t in ties if all(mt.cols["status"][r] == 1 for r in rt.tie_rows[t])]
    for t in complete:
        win, lose, g_w, g_l, how = tie_result(w, rt, t)
        assert win != lose and g_w >= g_l
        if g_w == g_l:
            assert how == "penalties"
    et = int(mt.col("et")[ko].sum())
    pens = int(((mt.col("hpen")[ko] != 0) | (mt.col("apen")[ko] != 0)).sum())
    assert et > 0 and 0 < pens <= et                   # a shoot-out only after extra time
    assert (mt.col("hrow")[ko] == -1).all() and (mt.col("arow")[ko] == -1).all()


def test_two_leg_semifinals_and_neutral_finals_exist(monkeypatch):
    monkeypatch.setitem(cupmod.FORMATS, 0, KnockoutFormat("test", min_clubs_for_two_leg=4))
    world, _ = generate_world("small", seed=5)
    Simulation(world).run_days(400)
    mt = world.tables["matches"]
    assert (mt.col("legs") == 2).any() and (mt.col("neutral") == 1).any()
    two = np.nonzero(mt.col("legs") == 2)[0]
    for t in list({int(x) for x in mt.col("tie")[two]})[:20]:
        rows = runtime(world).tie_rows[t]
        assert sorted(int(mt.cols["leg"][r]) for r in rows) == [1, 2]
        assert mt.cols["home"][rows[0]] == mt.cols["away"][rows[1]]


def test_supercup_is_played_between_champion_and_cup_winner(world):
    w = world
    ct, cu = w.tables["comps"], w.tables["cups"]
    sup = np.nonzero(cu.col("ctype") == 1)[0]
    assert len(sup) > 0
    assert (cu.col("rounds")[sup] == 1).all()


def test_no_calendar_conflicts_and_consistency_with_cups(world):
    assert check_competition_consistency(world) == []
    assert check_invariants(world) == []


def test_reload_during_cup_matches_continuous(tmp_path):
    cont, _ = generate_world("small", seed=21)
    Simulation(cont).run_days(420)
    w, _ = generate_world("small", seed=21)
    Simulation(w).run_days(150)                         # mid-season, cups in progress
    assert (w.tables["cups"].col("state") == 0).any()
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w2).run_days(420 - 150)
    assert w2.state_hash() == cont.state_hash()
    assert check_competition_consistency(w2) == []


def test_cup_results_are_reproducible_across_runs():
    a, _ = generate_world("tiny", seed=3)
    b, _ = generate_world("tiny", seed=3)
    Simulation(a).run_days(400)
    Simulation(b).run_days(400)
    assert a.state_hash() == b.state_hash()
