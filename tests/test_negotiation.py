"""Negotiations: personality, promises, consent, real cost and the rules that were missing before v0.4."""
import numpy as np
import pytest

from footballuniverse import director as D, market, negotiation as N
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


@pytest.fixture(scope="module")
def world():
    w = create_world("synthetic", "small", 3)[0]
    Simulation(w).run_days(2)
    ct = w.tables["clubs"]
    top = np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    D.create(w, "Deal Director", 41, "ENG", "scout", int(ct.id[top[np.argsort(-ct.cols["reputation"][top])][5]]))
    return w


def _players(w, club_id):
    pt = w.tables["persons"]
    return np.nonzero((pt.col("club_id") == club_id) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]


def test_personality_is_stable_and_differs(world):
    a, b = N.personality(world, 101), N.personality(world, 202)
    assert a == N.personality(world, 101) and a != b
    assert all(0.0 <= v <= 1.0 for v in a.values())


def test_a_promise_counts_only_if_the_club_can_keep_it(world):
    w = world
    cid = D.user_club_id(w)
    crow = w.tables["clubs"].row(cid)
    pt = w.tables["persons"]
    mine = _players(w, cid)
    old = mine[np.argmax((w.calendar.today - pt.cols["birth_day"][mine]))]
    assert not N.credible(w, int(old), crow, "development plan")
    assert N.promise_bonus(w, int(old), crow, ["development plan"]) == 0.0
    assert N.promise_bonus(w, int(old), crow, ["future move", "future move"]) == N.promise_bonus(w, int(old), crow, ["future move"]) > 0


def test_broken_promise_is_recorded_and_remembered(world):
    w = world
    cid = D.user_club_id(w)
    pt, t = w.tables["persons"], w.tables["promises"]
    pid = int(pt.id[_players(w, cid)[0]])
    N.record(w, pid, cid, ["future move", "nonsense"])
    assert t.n == 1
    D.career(w).setdefault("refused_moves", {})[str(pid)] = w.calendar.today
    t.cols["due"][0] = w.calendar.today
    N.check_promises(w)
    assert int(t.cols["state"][0]) == N.BROKEN and N.broken_by(w, cid, pid) == 1
    assert any("promise" in m["title"] for m in D.career(w)["inbox"])
    assert N.view(w, cid)[0]["state"] == "broken"


def test_exchange_player_must_agree(world):
    w = world
    ct, pt = w.tables["clubs"], w.tables["persons"]
    cid = D.user_club_id(w)
    crow = ct.row(cid)
    top = int(_players(w, cid)[0])
    small = int(np.nonzero((ct.col("comp_id") != 0))[0][np.argmin(ct.cols["reputation"][np.nonzero(ct.col("comp_id") != 0)[0]])])
    stay = [N.swap_consents(w, int(r), small) for r in _players(w, cid)[:25]]
    assert not all(stay)                                        # somebody refuses a step far down
    assert any(N.swap_consents(w, int(r), crow) for r in _players(w, int(ct.id[small]))[:25])
    assert pt.n > top


def test_compensation_is_owed_for_young_non_professionals_only(world):
    pt = world.tables["persons"]
    age = (world.calendar.today - pt.col("birth_day")) / 365.25
    young, old = int(np.argmax((age < 21) & (age > 16))), int(np.argmax(age > 27))
    assert N.training_compensation(world, young, 1000.0) == 250.0
    assert N.training_compensation(world, old, 1000.0) == 0.0


def test_deal_cost_separates_guaranteed_from_conditional():
    c = N.deal_cost(900, installments=3, addon=100, wage=50, years=4, signing=20, option=500)
    assert c["schedule"] == [300, 300, 300] and c["guaranteed"] == 900 + 200 + 20 and c["conditional"] == 100 + 500
    assert N.deal_cost(900, option=500, obligation=True)["guaranteed"] == 1400


def test_clubs_plan_free_and_expiring_players_outside_their_window(world):
    w = world
    pt, ct, co, deals = (w.tables[k] for k in ("persons", "clubs", "contracts", "deals"))
    from footballuniverse import academy
    _, squads = academy._club_players(w)
    index = market.Index(w)
    before = deals.n
    rows = np.nonzero((ct.col("owner") > 0) & (ct.col("comp_id") != 0))[0]
    for r in rows.tolist():
        if int(ct.id[r]) != D.user_club_id(w):
            market.plan_club(w, index, int(r), squads, set(), later=True)
    new = range(before, deals.n)
    assert all(int(deals.cols["kind"][d]) in (market.FREE, market.PRE_CONTRACT) for d in new)


def test_a_club_told_no_does_not_come_back_at_once():
    """For the user's players only: the same bid every few days after a refusal was noise."""
    from footballuniverse.db.generator import generate_world
    from footballuniverse.ids import Kind
    w = generate_world("tiny", seed=1)[0]
    d = w.tables["deals"]
    d.append(w.ids.allocate_many(Kind.RECORD, 1), person_id=7, buyer=8, seller=9, stage=market.FAILED,
             reason=market.REASONS.index("player refused"), day=w.calendar.today)
    assert market._turned_down(w, 7, 8)
    assert not market._turned_down(w, 7, 10)
    w.calendar.advance(market.ASK_AGAIN_DAYS + 1)
    assert not market._turned_down(w, 7, 8)
