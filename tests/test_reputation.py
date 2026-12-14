"""v0.5: standing in world football is earned and lost, with inertia and without a fixed hierarchy."""
import numpy as np
import pytest

from footballuniverse import academy, finance, reputation as R
from footballuniverse.state import ACTIVE, ROLE_PLAYER
from worldcache import world_after

pytestmark = pytest.mark.slow


@pytest.fixture
def world():
    w = world_after(40)
    finance.ensure_country_base(w)
    return w


def _weak_league(w):
    """(association id, club rows) of a middling country's top division."""
    ct, co = w.tables["clubs"], w.tables["comps"]
    tier = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    rows = np.array([r for r in R._clubs(w) if tier.get(int(ct.cols["comp_id"][r])) == 1])
    by: dict = {}
    for r in rows.tolist():
        by.setdefault(int(ct.cols["assoc_id"][r]), []).append(r)
    leagues = [(float(np.mean(ct.cols["reputation"][v])), a, np.array(v)) for a, v in by.items() if len(v) >= 4]
    leagues.sort(key=lambda x: (x[0], x[1]))
    _, aid, clubs = leagues[len(leagues) // 4]
    return aid, clubs


def _improve(w, clubs, by):
    pt, ct = w.tables["persons"], w.tables["clubs"]
    mine = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & np.isin(pt.col("club_id"), ct.ids()[clubs])
    pt.cols["ability"][:pt.n][mine] = np.clip(pt.col("ability")[mine] + by, 10, 195)
    w._knowledge = None


def _years(w, n):
    for _ in range(n):
        finance._countries_year(w)


def test_better_squads_raise_a_club_and_its_league_slowly(world):
    w = world
    ct, e = w.tables["clubs"], w.tables["economy"]
    aid, clubs = _weak_league(w)
    at = finance.country_of(w)[aid]
    others = [r for r in range(e.n) if r != at]
    start_rep, start_brand = ct.cols["reputation"][clubs].mean(), ct.cols["brand"][clubs].mean()
    start_league, start_others = float(e.cols["league_rep"][at]), float(e.col("league_rep")[others].mean())
    _improve(w, clubs, 35)
    _years(w, 1)
    one_rep, one_brand = ct.cols["reputation"][clubs].mean(), ct.cols["brand"][clubs].mean()
    assert one_rep > start_rep + 3                       # pull follows quickly
    assert one_brand - start_brand < (one_rep - start_rep) / 3     # a name does not
    _years(w, 7)
    assert ct.cols["reputation"][clubs].mean() > one_rep + 5
    assert e.cols["league_rep"][at] > start_league + 8    # the league as a whole moved up in the world ...
    assert abs(float(e.col("league_rep")[others].mean()) - start_others) < 5     # ... not at the price of its own clubs
    assert np.all(np.isfinite(e.col("league_rep"))) and np.all(np.isfinite(ct.col("brand")))
    assert ct.col("reputation").max() <= 100


def test_a_historic_name_outlives_a_bad_year_but_not_a_bad_decade(world):
    w = world
    ct = w.tables["clubs"]
    rows = R._clubs(w)
    giants = rows[np.argsort(-ct.cols["reputation"][rows].astype(int), kind="stable")][:10]
    brand = ct.cols["brand"][giants].mean()
    _improve(w, giants, -60)
    ct.cols["elo"][giants] -= 600.0                                      # and lose what such a squad would lose
    _years(w, 1)
    after_one = ct.cols["brand"][giants].mean()
    assert after_one > brand - 3
    _years(w, 11)
    # a fifth of what was lost on the pitch has gone from the name too (giants start near 92 since the top of the synthetic
    # scale is no longer cut off at 99, so the fall in points is smaller than it was)
    assert brand - ct.cols["brand"][giants].mean() > 6
    assert ct.cols["reputation"][giants].mean() < ct.cols["brand"][giants].mean() + 2


def test_the_level_anchor_follows_the_squad_without_inflating_the_world(world):
    w = world
    ct = w.tables["clubs"]
    _aid, clubs = _weak_league(w)
    rows = R._clubs(w)
    before = ct.cols["level_anchor"][rows].astype(float).mean()
    mine = ct.cols["level_anchor"][clubs].astype(float).mean()
    _improve(w, clubs, 35)
    _years(w, 5)
    assert ct.cols["level_anchor"][clubs].astype(float).mean() > mine + 15
    assert abs(ct.cols["level_anchor"][rows].astype(float).mean() - before) < 0.5


def test_an_upset_is_a_stronger_signal_than_an_expected_win(world):
    w = world
    ct, mt = w.tables["clubs"], w.tables["matches"]
    home, away = R._clubs(w)[:2]
    m = int(np.nonzero(mt.col("home") != 0)[0][0])
    mt.cols["home"][m], mt.cols["away"][m] = ct.id[home], ct.id[away]
    gains = []
    for strong_home in (True, False):
        ct.cols["elo"][home], ct.cols["elo"][away] = (1600.0, 1000.0) if strong_home else (1000.0, 1600.0)
        before = float(ct.cols["elo"][home])
        mt.cols["hg"][m], mt.cols["ag"][m] = 2, 0
        R.on_matches(w, np.array([m]))
        gains.append(float(ct.cols["elo"][home]) - before)
    assert 0 < gains[0] < gains[1]


def test_a_country_that_keeps_building_raises_better_youngsters(world):
    w = world
    e, at = w.tables["economy"], w.tables["assocs"]
    rng = np.random.default_rng(1)
    everyone = list(range(at.n))
    k = finance.country_of(w)[int(at.id[0])]
    gain = []
    for year in range(25):
        e.cols["infrastructure"][k] = e.cols["infra0"][k] + 0.6
        e.cols["coaching"][k] = e.cols["coaching0"][k] + 0.6
        academy._nations_year(w, everyone, rng)
        gain.append(float(at.cols["youth_index"][0]) - float(at.col("youth_index")[1:].mean()))
    assert np.mean(gain[10:]) > 5                       # a lasting change, not a one-off bonus
    assert np.std(at.col("cohort")) > 0.5               # and years differ from each other


def test_incomes_do_not_run_away(world):
    w = world
    e = w.tables["economy"]
    gdp = e.col("gdp").astype(float).copy()
    _years(w, 40)
    ratio = e.col("gdp") / gdp
    assert np.median(ratio) < 2.5 and ratio.max() < 8 and ratio.min() > 0.4
    assert 0.1 <= e.col("interest").min() and e.col("interest").max() <= 1.3


def test_a_route_fades_when_nothing_moves_along_it_any_more(world):
    from footballuniverse import knowledge
    from footballuniverse.ids import Kind
    w = world
    ct, tr = w.tables["clubs"], w.tables["transfers"]
    rows = R._clubs(w)
    buyer = rows[0]
    abroad = rows[ct.cols["assoc_id"][rows] != ct.cols["assoc_id"][buyer]]
    seller = abroad[0]
    far = int(ct.cols["assoc_id"][seller])

    def eyes():
        w._knowledge = None
        return knowledge.network(w, int(ct.id[buyer])).get(far, 0.0)

    before = eyes()
    n = 8
    tr.append(w.ids.allocate_many(Kind.RECORD, n), person_id=w.tables["persons"].id[:n], from_club=ct.id[seller],
              to_club=ct.id[buyer], fee=0, value=0, addon=0, day=w.calendar.today, kind=0, sellon=0, installments=0)
    open_route = eyes()
    assert open_route > before
    tr.cols["day"][tr.n - n:tr.n] = w.calendar.today - knowledge.ROUTE_DAYS - 1
    assert eyes() == before


def test_saving_and_loading_across_a_season_change_changes_nothing(tmp_path):
    from footballuniverse.persistence import load_world, save_world
    from footballuniverse.sim import Simulation
    a = world_after(360)                    # just before the first 1 July: standing, countries and investments move next
    save_world(a, tmp_path / "s")
    b = load_world(tmp_path / "s")
    b = b[0] if isinstance(b, tuple) else b
    Simulation(a).run_days(30)
    Simulation(b).run_days(30)
    assert a.tables["clubhist"].n > 0
    assert a.state_hash() == b.state_hash()
