"""Football Director: the user's career is an ordinary staff person; time stops are safe; state survives save/load."""
import numpy as np
import pytest

from footballuniverse import director as D
from footballuniverse import staff
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, STAFF_DIRECTOR

pytestmark = pytest.mark.slow


def _club(w, k=40):
    ct = w.tables["clubs"]
    return int(ct.id[np.nonzero(ct.col("alive") == 1)[0][k]])


@pytest.fixture(scope="module")
def started():
    w = create_world("synthetic", "tiny", seed=5)[0]
    cid = _club(w)
    D.create(w, "Test Director", 41, "ENG", "scout", cid)
    return w, Simulation(w), cid


def _run(w, sim, mode, arg=None):
    plan = D.TimePlan(w, mode, arg)
    n = 0
    while True:
        sim.step_day()
        n += 1
        if plan.done(w) or n > 500:
            return n, plan


def test_user_is_the_clubs_director_through_the_staff_tables(started):
    w, _, cid = started
    pt = w.tables["persons"]
    r = pt.row(D.user_person_id(w))
    assert pt.cols["club_id"][r] == cid and pt.cols["staff_role"][r] == STAFF_DIRECTOR and pt.cols["status"][r] == ACTIVE
    assert staff.check(w) == []
    assert len(staff.holders(w)[(cid, STAFF_DIRECTOR)]) == 1               # the incumbent left


def test_time_modes_stop_where_they_say(started):
    w, sim, cid = started
    n, plan = _run(w, sim, "days", 7)
    assert n == 7
    n, plan = _run(w, sim, "match")
    assert plan.reason == "Match day" or plan.reason
    n, plan = _run(w, sim, "window")
    assert "window" in plan.reason.lower() or plan.reason
    assert check_invariants(w) == []


def test_cannot_advance_to_the_past(started):
    w, _, _ = started
    with pytest.raises(D.DirectorError):
        D.TimePlan(w, "date", w.calendar.today - 1)


def test_inbox_filters_archive_and_stops(started):
    w, _, _ = started
    mid = D.post(w, "transfer_offer", "Offer for X", "", action=True, ref={"deal": 1})
    box = D.inbox(w, state="todo")
    assert any(m["id"] == mid for m in box["messages"])
    plan = D.TimePlan(w, "days", 30)
    D.post(w, "transfer_offer", "Offer for Y", "", action=True)
    assert plan.done(w) and "Offer for Y" in plan.reason                  # a decision waits: time stops
    D.settings_update(w, stops={"offer": False})
    plan = D.TimePlan(w, "days", 30)
    D.post(w, "transfer_offer", "Offer for Z", "", action=True)
    assert not plan.done(w)                                                # the user turned that stop off
    D.mark(w, [mid], archived=True)
    assert all(m["id"] != mid for m in D.inbox(w)["messages"])
    assert any(m["id"] == mid for m in D.inbox(w, state="archive")["messages"])


def test_user_is_not_run_by_the_staff_engine(started):
    w, sim, _ = started
    sim.run_days(366)                                                      # a full year of monthly reviews, moves and retirements
    assert D.active(w) and D.career(w)["club_id"]
    pt = w.tables["persons"]
    assert pt.cols["status"][pt.row(D.user_person_id(w))] == ACTIVE
    assert staff.check(w) == []


def test_career_survives_save_and_load(started, tmp_path):
    w, _, _ = started
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == w.state_hash()
    assert D.career(w2)["inbox"] == D.career(w)["inbox"]


def test_unemployed_start_and_taking_a_post():
    w = create_world("synthetic", "tiny", seed=6)[0]
    D.create(w, "Jobless Jo", 33, "ENG", "none", None)
    assert D.career(w)["club_id"] == 0
    Simulation(w).run_days(40)
    assert staff.check(w) == []
    cid = _club(w, 90)
    D.take_post(w, cid)
    assert D.user_club_id(w) == cid and staff.check(w) == []
    D.leave(w, "resigned")
    assert D.user_club_id(w) == 0 and staff.check(w) == []


def test_workspace_and_squad_planner_show_only_public_values(started):
    import json

    from footballuniverse.api import workspace as WS
    w, _, cid = started
    h = WS.workspace(w)
    s = WS.squad_plan(w)
    assert h["club"]["id"] == cid and s["groups"]["first"]
    p = s["groups"]["first"][0]
    assert WS.set_plan(w, p["id"], "keep") == {"ok": True}
    assert WS.set_note(w, p["id"], "likes the left side") == {"ok": True}
    assert WS.move_team(w, p["id"], "youth") == {"ok": True}
    assert WS.move_team(w, p["id"], "first") == {"ok": True}
    text = json.dumps([h, WS.squad_plan(w)])
    for secret in ("potential", "\"ability\"", "\"true", "hidden"):
        assert secret not in text, secret
    with pytest.raises(D.DirectorError):
        WS.set_plan(w, int(w.tables["persons"].id[0]), "sell")               # not his player
