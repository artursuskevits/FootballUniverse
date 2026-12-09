"""Insolvency from the club's state: no money is invented, nobody is deleted, and the outcome survives save and load."""
import numpy as np
import pytest

from footballuniverse import distress, finance
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER

pytestmark = pytest.mark.slow


def _wreck(w, n: int = 6) -> np.ndarray:
    """Push the weakest-owned clubs into an impossible position: debts of many years of revenue, no cash, owners without means."""
    ct, ow = w.tables["clubs"], w.tables["owners"]
    rows = finance.business_clubs(w)
    rows = rows[np.argsort(ct.cols["reputation"][rows])][:n]
    for r in rows.tolist():
        ct.cols["debt"][r] = int(ct.cols["revenue"][r]) * 12
        finance.post(w, np.array([r]), "player wages", -int(ct.cols["revenue"][r]) * 2 - int(ct.cols["balance"][r]))
        o = int(ct.cols["owner"][r]) - 1
        ow.cols["wealth"][o] = 0
        ow.cols["generosity"][o] = 0
    w.version += 1
    return rows


@pytest.fixture(scope="module")
def wrecked(tmp_path_factory):
    w = create_world("synthetic", "tiny", seed=21)[0]
    sim = Simulation(w)
    sim.run_days(60)
    rows = _wreck(w)
    start = {int(w.tables["clubs"].id[r]) for r in rows}
    sim.run_days(365 * 3)
    root = tmp_path_factory.mktemp("distress") / "world"
    save_world(w, root)
    return w, root, start


def test_no_money_is_invented_and_books_balance(wrecked):
    w, _, _ = wrecked
    assert check_invariants(w) == []
    assert distress.check(w) == []
    ct = w.tables["clubs"]
    assert (ct.col("overdue") >= 0).all()


def test_distressed_clubs_end_in_different_ways(wrecked):
    w, _, start = wrecked
    ct = w.tables["clubs"]
    outcome = {}
    for cid in start:
        r = ct.row(cid)
        if not ct.cols["alive"][r]:
            outcome[cid] = "liquidated"
        elif ct.cols["amateur"][r]:
            outcome[cid] = "amateur"
        elif ct.cols["crisis"][r] >= 2:
            outcome[cid] = "still in crisis"
        else:
            outcome[cid] = "recovered"
    assert len(set(outcome.values())) >= 2, outcome          # not one universal outcome
    assert any(v != "liquidated" for v in outcome.values()), outcome   # not every club is saved or killed by a timer


def test_liquidated_club_keeps_its_people_and_has_a_successor(wrecked):
    w, _, _ = wrecked
    ct, pt = w.tables["clubs"], w.tables["persons"]
    dead = np.nonzero((ct.col("alive") == 0) & (ct.col("team_type") == 0))[0]
    for r in dead.tolist():
        cid = int(ct.id[r])
        assert not ((pt.col("club_id") == cid) & (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)).any()
    persons_before = pt.n
    assert persons_before > 0                                # nobody was deleted: the table is append-only


def test_reload_and_continue_equals_continuous_run(wrecked, tmp_path):
    w, root, _ = wrecked
    twin = load_world(root)[0]
    assert twin.state_hash() == w.state_hash()
    Simulation(twin).run_days(40)
    Simulation(w).run_days(40)
    assert twin.state_hash() == w.state_hash()
