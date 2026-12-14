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


def test_a_short_squad_takes_existing_players_before_new_ones_are_made():
    from footballuniverse import academy
    w = world_after(40)
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    r = next(i for i in np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0].tolist()
             if ((pt.col("club_id") == ct.id[i]) & (pt.col("role") == ROLE_PLAYER)).sum() >= 16)
    mine = np.nonzero((pt.col("club_id") == ct.id[r]) & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE))[0]
    out = mine[:6]
    pt.cols["club_id"][out] = 0                                  # six of them are let go and drift into amateur football
    pt.cols["released_day"][out] = w.calendar.today
    pt.cols["scope"][out] = 2
    pt.cols["nation_assoc"][out] = ct.cols["assoc_id"][r]
    before = pt.n
    a = int(ct.cols["assoc_id"][r])
    academy.fill_squad(w, r, at.row(a), mine[6:], len(mine))
    assert pt.n == before                                        # nobody new was invented
    assert (pt.col("club_id")[out] == ct.id[r]).sum() >= 4 and (pt.col("scope")[out][pt.col("club_id")[out] == ct.id[r]] <= 1).all()
