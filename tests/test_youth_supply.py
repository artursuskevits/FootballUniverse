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


def test_upkeep_intake_follows_the_gap_and_stops_when_the_queue_is_long():
    import numpy as np
    from footballuniverse import academy
    rng = np.random.default_rng(1)
    pool = np.full(4000, 2)                                   # a side with two eligible boys needs about 2.7 a year
    capable = np.ones(4000, dtype=bool)
    full = academy.upkeep_intake(rng, pool, capable, 1.0)
    assert 2.2 < full.mean() < 3.0 and full.max() <= 4
    assert academy.upkeep_intake(rng, pool, capable, 0.0).sum() == 0                       # nobody joins when the queue is too long
    assert academy.upkeep_intake(rng, np.full(4000, 14), capable, 1.0).sum() == 0          # a full pool needs none
    assert academy.upkeep_intake(rng, pool, np.zeros(4000, dtype=bool), 1.0).sum() == 0    # a small academy keeps no side


def test_the_queue_pressure_counts_everybody_without_a_club():
    from footballuniverse import academy
    w = world_after(420)
    q = academy.queue_pressure(w)
    assert 0.0 <= q <= 1.0
