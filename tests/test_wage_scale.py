"""From the first day a club's pay scale fits its wage budget, so nobody asks multiples of what the squad earns."""
import numpy as np
import pytest

from footballuniverse import contracts
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

pytestmark = pytest.mark.slow


def test_the_pay_scale_exists_from_the_first_day_and_fits_the_budget():
    w = create_world("synthetic", "tiny", seed=5)[0]
    Simulation(w).step_day()
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0) & (pt.col("loan_from") == 0))[0]
    club = contracts.rows_of_clubs(w, pt.cols["club_id"][rows])
    priced = np.bincount(club, weights=contracts.market_wage(w, pt.cols["ability"][rows], club), minlength=ct.n)[:ct.n]
    budget = ct.col("wage_budget")
    own = (ct.col("owner") > 0) & (budget > 200_000) & (priced > 0)
    assert own.sum() > 20 and (ct.col("wage_unit")[own] > 0).all()
    assert np.median(priced[own] / budget[own]) < 1.25            # a whole squad at asking prices is about the budget
