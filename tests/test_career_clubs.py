"""A career starts at a club, not at its youth or reserve side."""
import numpy as np
import pytest

from footballuniverse import director
from footballuniverse.api import queries
from worldcache import world_after

pytestmark = pytest.mark.slow


def test_youth_and_reserve_sides_are_not_offered_and_are_refused():
    w = world_after(420)
    ct = w.tables["clubs"]
    offered = queries.clubs(w, size=500, first=True)["rows"]
    types = dict(zip(ct.ids().tolist(), ct.col("team_type").tolist()))
    assert offered and all(types[r["id"]] == 0 for r in offered)
    side = int(ct.ids()[np.nonzero(ct.col("team_type") != 0)[0][0]])
    with pytest.raises(director.DirectorError):
        director.create(w, "Test Director", 40, "ENG", "scout", side)
    assert director.career(w) is None
