"""The second economy model: contracts and deals that run out, club years that follow the calendar of the country, an
audience that moves with the football, and saved worlds that keep the model they were played with."""
import numpy as np
import pytest

from footballuniverse import economy2, finance
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    w = create_world("synthetic", "tiny", seed=31)[0]
    sim = Simulation(w)
    sim.run_days(500)
    root = tmp_path_factory.mktemp("eco2") / "world"
    save_world(w, root)
    return w, root


def test_new_world_uses_the_second_model_and_its_books_balance(played):
    w, _ = played
    assert economy2.active(w)
    assert check_invariants(w) == []
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w)
    assert (ct.cols["revenue"][rows] >= 0).all()
    assert (ct.cols["following"][rows] >= 0).all()
    assert (ct.cols["transfer_budget"][rows] >= 0).all()


def test_sponsorship_is_made_of_contracts_with_a_term(played):
    w, _ = played
    sp = w.tables["sponsors"]
    assert sp.n > 0
    assert (sp.col("end") > sp.col("start")).all()
    running = sp.col("state") == 0
    pairs = list(zip(sp.col("club_id")[running].tolist(), sp.col("category")[running].tolist()))
    assert len(pairs) == len(set(pairs))                      # one running contract per club and category
    assert (sp.col("state") == 1).any()                       # some have run out and were signed again


def test_the_following_is_concentrated_and_follows_the_squad(played):
    w, _ = played
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w)
    quality = economy2.squad_quality(w, rows)
    following = ct.cols["following"][rows]
    best = np.argsort(-quality)
    assert following[best[:10]].mean() > 5 * following[best[len(best) // 2:]].mean()


def test_a_small_club_with_a_great_team_gains_an_audience():
    w = create_world("synthetic", "tiny", seed=32)[0]
    Simulation(w).run_days(2)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    rows = finance.business_clubs(w)
    small = int(rows[np.argmin(ct.cols["following"][rows])])
    big = int(rows[np.argmax(ct.cols["following"][rows])])
    a, b = int(ct.id[small]), int(ct.id[big])
    mine, theirs = np.nonzero(pt.col("club_id") == a)[0], np.nonzero(pt.col("club_id") == b)[0]
    pt.cols["club_id"][mine] = b                              # the two squads change places
    pt.cols["club_id"][theirs] = a
    w.version += 1
    before = float(ct.cols["following"][small]), float(ct.cols["following"][big])
    for _ in range(4):
        economy2.update_following(w, rows)
    assert ct.cols["following"][small] > before[0] * 3 + 1e5          # grows over several years, not overnight
    assert ct.cols["following"][big] < before[1]


def test_an_expired_broadcasting_deal_is_sold_again(played):
    w, _ = played
    deals = economy2.tv_deals(w)
    if not deals:
        pytest.skip("this synthetic world has no division with a configured pool")
    key = sorted(deals)[0]
    deals[key]["until"] = w.calendar.date.year
    economy2.renegotiate_tv(w, finance.business_clubs(w))
    assert deals[key]["status"] == "SIMULATED" and deals[key]["until"] == w.calendar.date.year + 3 and deals[key]["pool"] > 0


def test_club_years_follow_the_football_calendar():
    assert economy2.fiscal_month(1) == 1 and economy2.fiscal_month(3) == 1
    assert economy2.fiscal_month(7) == 7 and economy2.fiscal_month(8) == 7


def test_save_and_load_keep_the_model(played):
    w, root = played
    loaded = load_world(root)
    loaded = loaded[0] if isinstance(loaded, tuple) else loaded
    assert economy2.active(loaded)
    for table, column in (("clubs", "following"), ("clubs", "revenue"), ("sponsors", "value")):
        assert np.array_equal(w.tables[table].col(column), loaded.tables[table].col(column))


def test_a_world_saved_before_keeps_the_first_model():
    w = create_world("synthetic", "tiny", seed=33)[0]
    w.meta.pop("economy_model", None)                         # an older save: it has owners and books, but no model marker
    signed = w.tables["sponsors"].n
    Simulation(w).run_days(400)                               # across a year end
    assert not economy2.active(w) and "economy_model" not in w.meta
    assert w.tables["sponsors"].n == signed                   # the first model signs no sponsorship contracts
    assert check_invariants(w) == []
