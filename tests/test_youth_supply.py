"""v0.5: a youth side enters on the players its organisation really has; the academy is not asked to invent the rest."""
import pytest

from footballuniverse import orgs, youth
from worldcache import world_after

pytestmark = pytest.mark.slow


def test_a_side_enters_only_with_a_real_pool_or_in_a_joint_team():
    w = world_after(420)
    at = w.tables["assocs"]
    seeded = set(w.meta.get("academies_seeded", []))        # the one-off seeding of a new organisation is an initial condition
    seen = 0
    for ar in range(at.n):
        limit, _ = youth.category(w, ar)
        pools = youth._pools(w, ar, limit)
        teams, partners = youth._entrants(w, ar, limit)
        for t in teams:
            seen += 1
            if t in partners:
                assert sum(pools.get(int(o), 0) for o in partners[t]) >= youth.MIN_POOL
            else:
                org = orgs.org_of(w, t)
                assert pools.get(org, 0) >= youth.MIN_POOL or org not in seeded, (ar, t)
    assert seen > 0


def test_fewest_is_a_last_resort_and_counted():
    w = world_after(420)
    flow = w.meta.get("flow", {})
    made = sum(v.get("created_youth_fewest", 0) for v in flow.values())
    played = sum(v.get("youth_sides_below_11", 0) for v in flow.values())
    assert made <= max(played, 1)                     # never more than one person is made for a short side on a match day
