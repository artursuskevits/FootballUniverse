"""v0.5: a new synthetic world does not start with a crowd of clubs at the very top of the reputation scale."""
import numpy as np

from footballuniverse.db.generator import starting_reputation
from footballuniverse.db.modes import create_world


def test_no_pile_up_at_the_top_and_the_order_is_kept():
    x = np.arange(1, 130)
    y = np.array([starting_reputation(float(v)) for v in x])
    assert (np.diff(y) > 0).all() and y.max() < 99 and (y[:80] == x[:80]).all()
    ct = create_world("synthetic", "small", 1)[0].tables["clubs"]
    rep = ct.col("reputation")[(ct.col("alive") == 1) & (ct.col("team_type") == 0)].astype(int)
    assert (rep >= 96).mean() < 0.004
    assert rep.max() >= 90                       # great clubs still exist from the start
