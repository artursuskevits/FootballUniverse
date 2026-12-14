"""The shared knowledge model (knowledge.py): accuracy, equal rules for every club, staleness, sparsity and no leaks."""
import numpy as np
import pytest

from footballuniverse import knowledge as K
from footballuniverse.db.generator import generate_world
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

SEEDS = (3, 11, 23)


def _sample(w, n=600, seed=1):
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    return np.random.default_rng(seed).choice(rows, min(n, len(rows)), replace=False)


@pytest.fixture(scope="module")
def worlds():
    return [generate_world("small", seed=s)[0] for s in SEEDS]


def _watch(w, rows, club, skill, n, familiarity=1.0, observer=None):
    age = K.ages(w, rows)
    for _ in range(n):
        K.observe(w, np.full(len(rows), club), np.full(len(rows), observer or 7000 + skill), rows,
                  K.bias_sd(skill, familiarity, age), np.ones(len(rows)))


def _rmse(w, rows, est):
    return float(np.sqrt(np.mean((est - w.tables["persons"].cols["ability"][rows]) ** 2)))


def test_every_extra_observation_and_skill_helps_and_no_report_is_perfect(worlds):
    res = {}
    for w in worlds:
        rows = _sample(w)
        res.setdefault("public", []).append(_rmse(w, rows, K.public(w, rows)[0]))
        for label, club, skill in (("poor", 900001, 6), ("good", 900002, 18)):
            done = 0
            for n in (1, 4, 12):
                _watch(w, rows, club, skill, n - done)
                done = n
                res.setdefault((label, n), []).append(_rmse(w, rows, K.estimate(w, club, rows)["mu"]))
    mean = {k: float(np.mean(v)) for k, v in res.items()}
    assert mean[("good", 1)] < mean["public"]                       # one report is never worse than public knowledge
    assert mean[("good", 12)] < mean[("good", 4)] < mean[("good", 1)]
    assert mean[("good", 12)] < mean[("poor", 12)]
    assert mean[("good", 12)] < 0.65 * mean["public"]
    assert mean[("good", 12)] > 4.0                                 # and nobody sees the truth


def test_ranges_are_calibrated_and_unbiased(worlds):
    for w in worlds:
        rows = _sample(w, seed=2)
        ca = w.tables["persons"].cols["ability"][rows]
        _watch(w, rows, 900003, 12, 4)
        for mu, sd in (K.public(w, rows), (K.estimate(w, 900003, rows)["mu"], K.estimate(w, 900003, rows)["sd"])):
            cover = float((np.abs(mu - ca) <= 1.2816 * sd).mean())
            assert 0.72 < cover < 0.93
            assert abs(float((mu - ca).mean())) < 4.0


def test_equal_observers_give_every_club_equally_good_knowledge(worlds):
    w = worlds[0]
    rows = _sample(w, seed=3)
    _watch(w, rows, 900004, 12, 6, observer=41)
    _watch(w, rows, 900005, 12, 6, observer=42)
    a, b = (K.estimate(w, c, rows) for c in (900004, 900005))
    assert np.allclose(a["sd"], b["sd"], rtol=0.02)
    assert abs(_rmse(w, rows, a["mu"]) - _rmse(w, rows, b["mu"])) < 1.0
    assert not np.allclose(a["mu"], b["mu"])                        # but not the same opinions


def test_knowledge_is_sparse_and_goes_out_of_date():
    w = generate_world("tiny", seed=5)[0]
    rows = _sample(w, n=40)
    _watch(w, rows, 900006, 14, 6)
    t = w.tables["know"]
    assert t.n == len(rows)                                         # one row per (club, player, observer)
    fresh = K.estimate(w, 900006, rows)["sd"]
    w.calendar.advance(2 * 365)
    stale = K.estimate(w, 900006, rows)["sd"]
    assert (stale > fresh).all()
    young = K.ages(w, rows) < 23
    old = (K.ages(w, rows) >= 26) & (K.ages(w, rows) < 31)
    if young.any() and old.any():
        assert (stale - fresh)[young].mean() > (stale - fresh)[old].mean()
    w.calendar.advance(2 * 365)
    K.forget(w)
    assert t.n == 0 and not K.studied(w, 900006)


def test_knowledge_survives_save_and_load(tmp_path):
    w = generate_world("tiny", seed=6)[0]
    Simulation(w).run_days(3)
    rows = _sample(w, n=30)
    _watch(w, rows, 900007, 10, 3)
    save_world(w, tmp_path / "s")
    w2 = load_world(tmp_path / "s")[0]
    assert w2.state_hash() == w.state_hash()
    a, b = K.estimate(w, 900007, rows), K.estimate(w2, 900007, rows)
    assert all(np.allclose(a[k], b[k]) for k in a)
    _watch(w, rows, 900007, 10, 1)
    _watch(w2, rows, 900007, 10, 1)
    assert w2.state_hash() == w.state_hash()


def test_no_number_of_observations_reveals_the_truth():
    w = generate_world("tiny", seed=7)[0]
    rows = _sample(w, n=100)
    _watch(w, rows, 900008, 20, 60, familiarity=0.75)
    err = K.estimate(w, 900008, rows)["mu"] - w.tables["persons"].cols["ability"][rows]
    assert np.abs(err).mean() > 3.0


def test_public_view_is_as_uncertain_as_it_says_for_every_seed_and_position(worlds):
    for w in worlds:
        pt = w.tables["persons"]
        rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
        mu, sd = K.public(w, rows)
        z = (mu - pt.cols["ability"][rows]) / sd
        for position in np.unique(pt.cols["position"][rows]):
            of = z[pt.cols["position"][rows] == position]
            assert 0.9 < of.std() < 1.25 and 0.70 < (np.abs(of) < 1.2816).mean() < 0.90


def test_potential_does_not_reach_the_public_or_a_club_that_has_not_studied_a_player():
    w = generate_world("small", seed=SEEDS[0])[0]
    pt = w.tables["persons"]
    rows = _sample(w)
    club = int(w.tables["clubs"].id[0])
    rows = rows[pt.cols["club_id"][rows] != club]
    everyone = np.arange(pt.n)

    def view():
        w._knowledge = None
        e = K.estimate(w, club, rows)
        return [K.public_rating(w, everyone), e["mu"], e["sd"], e["pot"], e["pot_sd"]]

    before = view()
    pt.cols["potential"][:pt.n] = np.random.default_rng(5).integers(10, 195, pt.n)
    for a, b in zip(before, view()):
        assert np.array_equal(a, b)


@pytest.mark.slow
def test_no_age_group_is_systematically_under_or_over_rated_as_a_world_ages():
    """v0.5: the prior is read from public data, so a full academy intake must not drag the adults down, and teenagers of a
    new world (no weaker than their squad there) must not be marked down for their age."""
    from worldcache import world_after
    for days in (0, 400):
        w = world_after(days)
        pt = w.tables["persons"]
        rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
        lean = K.public(w, rows)[0] - pt.cols["ability"][rows]
        age = K.ages(w, rows)
        for lo, hi in ((0, 19), (19, 21), (21, 24), (24, 31), (31, 60)):
            group = (age >= lo) & (age < hi)
            assert abs(float(lean[group].mean())) < 4.0, (days, lo)
