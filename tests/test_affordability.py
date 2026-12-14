"""Money-aware scouting (v0.5): wage demands leak nothing, the department looks first at players it can get, and no report
is lost."""
import numpy as np
import pytest

from footballuniverse import affordability as A
from footballuniverse import contracts, director as D, knowledge as K, scouting as SC
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def career():
    w = create_world("synthetic", "small", seed=7)[0]
    ct = w.tables["clubs"]
    rows = np.nonzero(ct.col("alive") == 1)[0]
    ranked = rows[np.argsort(ct.cols["revenue"][rows], kind="stable")]
    cid = None
    for r in ranked[len(ranked) // 3:].tolist():                      # a modest club that can still sign somebody
        have = A.money(w, int(ct.id[r]))
        if have["budget"] > 0 and have["wage_room"] > 0:
            cid = int(ct.id[r])
            break
    D.create(w, "Test Director", 41, "ENG", "scout", cid)
    return w, Simulation(w), cid


def _players(w, cid):
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid)
                      & (pt.col("club_id") != 0))[0]


def test_wage_demand_cannot_reveal_the_hidden_level(career, monkeypatch):
    w, _, cid = career
    pt = w.tables["persons"]
    rows = _players(w, cid)[:400]
    crow = np.full(len(rows), w.tables["clubs"].row(cid))
    public = K.public(w, rows)
    monkeypatch.setattr(K, "public", lambda _w, r: public)            # what everybody sees stays as it was ...
    before = contracts.demand(w, rows, crow)
    truth = pt.cols["ability"][rows].copy()
    potential = pt.cols["potential"][rows].copy()
    pt.cols["ability"][rows] = truth[::-1]                            # ... while the truth is shuffled underneath
    pt.cols["potential"][rows] = potential[::-1]
    try:
        assert np.array_equal(contracts.demand(w, rows, crow), before)
    finally:
        pt.cols["ability"][rows], pt.cols["potential"][rows] = truth, potential


def test_better_players_still_ask_for_more(career):
    w, _, cid = career
    rows = _players(w, cid)
    crow = np.full(len(rows), w.tables["clubs"].row(cid))
    wage = contracts.demand(w, rows, crow)
    ability = w.tables["persons"].cols["ability"][rows]
    order = np.argsort(ability, kind="stable")
    tenth = len(rows) // 10
    assert np.median(wage[order[-tenth:]]) > 2 * np.median(wage[order[:tenth]])


def test_statuses_follow_the_clubs_money(career):
    w, _, cid = career
    rows = _players(w, cid)
    deal = A.assess(w, cid, rows)
    have = A.money(w, cid)
    ok = deal["status"] == A.AFFORDABLE
    assert ok.any() and (deal["status"] == A.TOO_DEAR).any()
    assert (deal["fee"][ok] <= have["budget"]).all() and (deal["wage"][ok] <= have["wage_room"]).all()
    assert (deal["total"] >= deal["fee"]).all()


def _search(w, sim, cid, **filters):
    c = D.career(w)
    c["assign"] = []
    scout = SC.scouts(w)[0]["id"]
    SC.assign(w, "profile", scout, weeks=6, **filters)
    before = set(K.studied(w, cid))
    for _ in range(6):
        SC.weekly(w)
    seen = [p for p in K.studied(w, cid) if p not in before]
    pt = w.tables["persons"]
    return np.array([pt.row(p) for p in seen], dtype=np.int64)


def test_the_search_looks_at_players_within_reach_and_can_be_told_otherwise(career):
    w, sim, cid = career
    share = {}
    for mode in ("any", "prefer", "only"):
        rows = _search(w, sim, cid, budget=mode)
        assert len(rows) >= 6
        share[mode] = float(A.within_reach(w, cid, rows).mean())
    assert share["only"] == 1.0
    assert share["prefer"] >= 0.6
    assert share["prefer"] > share["any"]


def test_every_studied_player_stays_listed_with_search_sort_and_pages(career):
    w, sim, cid = career
    pt, t = w.tables["persons"], w.tables["know"]
    rows = _players(w, cid)[:150]
    K.observe(w, np.full(len(rows), cid), np.full(len(rows), 1), rows, np.full(len(rows), 6.0), np.ones(len(rows)))
    total = len(K.studied(w, cid))
    seen = []
    page = 1
    while True:
        out = SC.studied(w, sort="rating", size=40, page=page)
        seen += [r["id"] for r in out["rows"]]
        if page >= out["pages"]:
            break
        page += 1
    assert out["total"] == total == len(seen) == len(set(seen))
    name = pt.str_cols["name"][rows[0]]
    found = SC.studied(w, q=name)
    assert int(pt.id[rows[0]]) in [r["id"] for r in found["rows"]]
    assert all(r["status"] == "beyond our means" for r in SC.studied(w, status="beyond our means")["rows"])
    # four years later: the club's own old reports are still there, marked as out of date
    day = w.calendar.today
    t.cols["last_day"][:t.n] -= 4 * 365
    K.forget(w)
    old = SC.studied(w, stale="stale")
    assert old["total"] == total and old["rows"][0]["stale"]
    assert w.calendar.today == day


def test_a_club_with_no_money_is_told_so(career):
    w, _, cid = career
    ct = w.tables["clubs"]
    crow = ct.row(cid)
    saved = ct.cols["transfer_budget"][crow], ct.cols["wage_budget"][crow]
    ct.cols["transfer_budget"][crow] = ct.cols["wage_budget"][crow] = 0
    try:
        deal = A.assess(w, cid, _players(w, cid)[:200])
        assert (deal["status"] == A.TOO_DEAR).all()
    finally:
        ct.cols["transfer_budget"][crow], ct.cols["wage_budget"][crow] = saved
