"""Squad planning: outlook over seasons, transfer policy, registration view and training history."""
import json

import numpy as np
import pytest

from footballuniverse import director as D, planning as PL, registration
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


@pytest.fixture(scope="module")
def world():
    w = create_world("synthetic", "small", 3)[0]
    Simulation(w).run_days(2)
    ct = w.tables["clubs"]
    top = np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    D.create(w, "Plan Director", 41, "ENG", "scout", int(ct.id[top[np.argsort(-ct.cols["reputation"][top])][0]]))
    return w


def test_outlook_covers_coming_seasons_with_ranges_and_no_hidden_values(world):
    o = PL.outlook(world)
    assert len(o["seasons"]) == PL.HORIZON
    assert o["seasons"][0]["players"] >= o["seasons"][-1]["players"]          # contracts run out
    for p in o["players"][:10]:
        first, last = p["seasons"][0]["level"], p["seasons"][-1]["level"]
        assert first[0] <= first[1] and (last[1] - last[0]) >= (first[1] - first[0]) - 0.11      # further is vaguer
        assert p["seasons"][-1]["age"] == p["age"] + PL.HORIZON - 1
    blob = json.dumps(o)
    assert '"ability"' not in blob and '"potential"' not in blob


def test_policy_changes_what_is_preferred(world):
    pt = world.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0][:600]
    age = (world.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    assert not PL.policy_fit(world, rows).any()                               # balanced by default
    PL.set_policy(world, {"youth": 1})
    young = PL.policy_fit(world, rows)
    assert young[age < 21].mean() > young[age > 30].mean() + 0.4
    assert PL.max_age(world) == 23
    PL.set_policy(world, {"youth": 1, "win_now": 1})
    assert PL.policy(world) == {"youth": 0.5, "win_now": 0.5}
    with pytest.raises(D.DirectorError):
        PL.set_policy(world, {"galactico": 1})
    PL.set_policy(world, {})


def test_registration_view_says_what_is_known_and_what_is_not(world):
    pt = world.tables["persons"]
    cid = D.user_club_id(world)
    other = int(pt.id[np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid) & (pt.col("status") == ACTIVE))[0][0]])
    v = PL.registration_view(world, other)
    assert isinstance(v["can_register"], bool) and v["homegrown"]
    assert v["rule_status"] == "VERIFIED" or v["unknown"]
    assert v["can_register"] or v["problems"]


def test_training_history_makes_a_player_homegrown_not_his_passport(world):
    w = world
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cid = D.user_club_id(w)
    crow = ct.row(cid)
    aid = int(ct.cols["assoc_id"][crow])
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    r = int(np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == cid) & (age >= 15) & (age < 19))[0][0])
    at = w.tables["assocs"]
    pt.cols["nation_assoc"][r] = int(next(i for i in at.ids().tolist() if i != aid))          # a foreigner with no recorded academy
    pt.cols["academy"][r] = 0
    assert registration.homegrown_level(w, np.array([r]), crow)[0] == registration.HOMEGROWN_NO
    start = w.calendar.today
    pt.cols["birth_day"][r] = start - int(16.5 * 365.25)                  # young enough for three full years before 21
    try:
        registration.sync_periods(w)                                      # his period starts the day he is seen at the club
        w.calendar.today = start + registration.TRAINING_DAYS - 30
        assert registration.homegrown_level(w, np.array([r]), crow)[0] == registration.HOMEGROWN_NO      # a month short
        w.calendar.today = start + registration.TRAINING_DAYS
        assert registration.homegrown_level(w, np.array([r]), crow)[0] == registration.HOMEGROWN_CLUB
        assert registration.homegrown_basis(w, r, crow) == "recorded"
        # he leaves: the period is closed with its dates and what he did there stays his
        club = int(pt.cols["club_id"][r])
        pt.cols["club_id"][r] = 0
        registration.sync_periods(w)
        w.calendar.today += 400
        t = w.tables["regperiods"]
        mine = np.nonzero(t.col("person_id") == pt.id[r])[0]
        assert len(mine) == 1 and t.col("end")[mine[0]] == start + registration.TRAINING_DAYS and pt.cols["period"][r] == 0
        assert registration.homegrown_level(w, np.array([r]), crow)[0] == registration.HOMEGROWN_CLUB
        pt.cols["club_id"][r] = club
    finally:
        w.calendar.today = start


