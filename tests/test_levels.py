"""v0.5: levels of detail. One person, one id, never deleted; dormant is not retirement; time away is paid once, at the return."""
import numpy as np
import pytest

from footballuniverse import academy, invariants, labour, levels, reservoir
from footballuniverse.persistence import load_world, save_world
from footballuniverse.state import ACTIVE, DORMANT, RETIRED, ROLE_PLAYER
from worldcache import world_after

pytestmark = pytest.mark.slow


def _amateurs(w, n=30):
    """n players taken out of their clubs and long without work: registered amateurs."""
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0)
                      & (pt.col("loan_from") == 0))[0][:n]
    academy.release(w, rows, compensate=False)
    pt.cols["contract"][rows] = 0
    pt.cols["scope"][rows] = labour.AMATEUR
    pt.cols["released_day"][rows] = w.calendar.today - 900
    return rows


def test_dormancy_keeps_the_person_and_leaves_the_daily_systems(monkeypatch):
    from footballuniverse import development
    w = world_after(400, scale="tiny")
    pt = w.tables["persons"]
    rows = _amateurs(w)
    ids, n0 = pt.ids()[rows].copy(), pt.n
    assert len(levels.registered(w)) >= len(rows)
    monkeypatch.setattr(levels, "dormancy_chance", lambda *a, **k: np.ones(len(a[1])))
    monkeypatch.setattr(levels, "comeback_chance", lambda *a, **k: np.zeros(len(a[1])))
    levels.monthly(w)
    assert pt.n == n0                                            # nobody is deleted
    assert (pt.cols["status"][rows] == DORMANT).all() and (pt.ids()[rows] == ids).all()
    assert (pt.cols["dormant_since"][rows] == w.calendar.today).all()
    assert not np.isin(rows, development._players(w)).any()      # out of the daily/monthly systems that filter on ACTIVE
    assert not np.isin(rows, academy.free_agent_mask(w).nonzero()[0]).any() and not np.isin(rows, labour.free_rows(w)).any()
    assert (levels.level_of(w, rows) == levels.AWAY).all()
    assert not [p for p in invariants.check_invariants(w) if "dormant" in p]


def test_returning_pays_for_the_time_away_once_and_never_shows_the_truth(monkeypatch):
    w = world_after(400, scale="tiny")
    pt = w.tables["persons"]
    rows = _amateurs(w, 20)
    pt.cols["status"][rows] = DORMANT
    pt.cols["dormant_since"][rows] = w.calendar.today - 4 * 365
    before = pt.cols["ability"][rows].astype(int).copy()
    attr = pt.cols["attr_d"][rows].copy()
    levels.wake(w, rows, "own")
    after = pt.cols["ability"][rows].astype(int)
    assert (pt.cols["status"][rows] == ACTIVE).all() and (pt.cols["dormant_since"][rows] == 0).all()
    assert (after <= before).all() and (after >= 0.69 * before - 1).all() and (after < before).any()
    assert (pt.cols["attr_d"][rows] <= attr).all()                # the physical side loses, nothing is added
    assert (pt.cols["scope"][rows] == labour.AMATEUR).all() and (pt.cols["club_id"][rows] == 0).all()
    assert (pt.cols["released_day"][rows] == w.calendar.today).all() and (pt.cols["fatigue"][rows] == 0).all()
    levels.wake(w, rows, "own")                                   # waking an active person changes nothing
    assert (pt.cols["ability"][rows] == after).all()


def test_a_club_that_asks_wakes_a_dormant_person_instead_of_making_one():
    w = world_after(400, scale="tiny")
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = _amateurs(w, 12)
    pt.cols["status"][rows] = DORMANT
    pt.cols["dormant_since"][rows] = w.calendar.today - 365
    pt.cols["birth_day"][rows] = w.calendar.today - int(25 * 365.25)
    n0 = pt.n
    club = int(np.nonzero((ct.col("alive") == 1) & (ct.col("comp_id") != 0))[0][0])
    nations, count = np.unique(pt.cols["nation_assoc"][rows], return_counts=True)
    target = int(nations[np.argmax(count)])
    pt.cols["position"][rows] = 2
    mine = rows[pt.cols["nation_assoc"][rows] == target]
    at = w.tables["assocs"]
    ct.cols["assoc_id"][club] = target
    ct.cols["level_anchor"][club] = 400.0                         # the club is not picky
    back = academy._recall(w, club, at.row(target), 0, 3)
    assert len(back) and pt.n == n0
    assert np.isin(back, rows).any() or (pt.cols["club_id"][back] == ct.id[club]).all()
    got = back[np.isin(back, mine)]
    assert (pt.cols["status"][got] == ACTIVE).all() and (pt.cols["club_id"][got] == ct.id[club]).all()


def test_nobody_stays_dormant_for_ever_and_the_wish_to_return_follows_the_situation():
    w = world_after(400, scale="tiny")
    pt = w.tables["persons"]
    rows = _amateurs(w, 12)
    dom, floor = labour.floors(w)
    p0 = levels.comeback_chance(w, rows, dom, floor, {})
    country = {int(a): 60 for a in np.unique(pt.cols["nation_assoc"][rows])}
    assert (levels.comeback_chance(w, rows, dom, floor, country) > p0).all()      # a country short of players takes people back
    pt.cols["birth_day"][rows] = w.calendar.today - int(45 * 365.25)
    assert (levels.comeback_chance(w, rows, dom, floor, country) == 0).all()      # nobody returns at 45
    pt.cols["status"][rows] = DORMANT
    pt.cols["dormant_since"][rows] = w.calendar.today - 10 * 365
    gone = academy._retire(w, rows, pt.cols["ability"][rows].astype(float))
    assert len(gone) == len(rows) and (pt.cols["status"][rows] == RETIRED).all()   # the age rule retires dormant people too


def test_a_dormant_person_survives_saving_and_loading(tmp_path):
    w = world_after(400, scale="tiny")
    pt = w.tables["persons"]
    rows = _amateurs(w, 10)
    pt.cols["status"][rows] = DORMANT
    pt.cols["dormant_since"][rows] = w.calendar.today - 500
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == w.state_hash()
    assert (w2.tables["persons"].cols["status"][rows] == DORMANT).all()
    assert levels.census(w2) == levels.census(w) and levels.census(w)["dormant"] >= 10


def test_the_reservoir_depends_on_the_country_and_places_boys_by_need():
    w = world_after(400, scale="tiny")
    ct, at = w.tables["clubs"], w.tables["assocs"]
    firsts = np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("assoc_id") != 0))[0]
    a = int(ct.cols["assoc_id"][firsts[0]])
    mine = firsts[ct.cols["assoc_id"][firsts] == a]
    row_of = {int(at.id[r]): r for r in range(at.n)}
    base = participation = reservoir.participation(w, at.row(a), mine)
    assert 0.5 <= base["total"] <= 2.2
    keys = {"population", "culture", "popularity", "infrastructure", "coach_education"}
    assert keys <= set(base)
    # a stronger culture brings more boys for the same room; a bigger country slightly more
    ct0 = at.row(a)
    import footballuniverse.academy as ac
    real = ac.nation_traits
    ac.nation_traits = lambda w_, r: {**real(w_, r), "culture": real(w_, r)["culture"] + 4.0}
    try:
        assert reservoir.participation(w, ct0, mine)["total"] > base["total"] or base["total"] >= 2.2
    finally:
        ac.nation_traits = real
    scale = np.full(len(mine), 1.0)
    rng = np.random.default_rng(1)
    pools = {ct0: {int(ct.id[r]): (0 if i == 0 else 20) for i, r in enumerate(mine.tolist())}}
    needy = np.zeros(len(mine))
    for _ in range(300):
        got = reservoir.intake(w, mine, row_of, scale, {}, pools, rng, 0.45)
        assert all(0 <= v <= reservoir.MAX_PER_ACADEMY for v in got.values())
        needy += [got[int(r)] for r in mine.tolist()]
    if len(mine) > 2:
        assert needy[0] > needy[1:].mean()                         # the academy with an empty pool is likelier to get boys
