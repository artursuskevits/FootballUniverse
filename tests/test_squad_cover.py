"""v0.5: a club nobody looks after can run out of players; the match is still played (found in a 30-season baseline)."""
import numpy as np
import pytest

from footballuniverse.sim import Simulation
from footballuniverse.invariants import check_invariants
from footballuniverse.state import ACTIVE, ROLE_PLAYER
from worldcache import world_after

pytestmark = pytest.mark.slow


def test_a_club_left_without_players_still_plays_its_match():
    w = world_after(40)
    mt, pt, ct = w.tables["matches"], w.tables["persons"], w.tables["clubs"]
    due = np.nonzero((mt.col("status") == 0) & (mt.col("day") > w.calendar.today + 1))[0]
    clubs = [int(c) for c in mt.col("home")[due] if ct.has(int(c))]
    club = clubs[0]
    day = int(mt.col("day")[due][mt.col("home")[due] == club].min())
    mine = (pt.col("club_id") == club) & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE)
    pt.cols["club_id"][:pt.n][mine] = 0
    ct.cols["comp_id"][ct.row(club)] = 0                  # outside every league: the monthly cover passes it by
    w.version += 1
    Simulation(w).run_days(day - w.calendar.today + 1)
    played = (mt.col("home") == club) & (mt.col("day") == day)
    assert (mt.col("status")[played] != 0).all()
    assert ((pt.col("club_id") == club) & (pt.col("status") == ACTIVE)).sum() >= 11
