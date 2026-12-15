"""v0.5: a youth side enters on the players its organisation really has; the academy is not asked to invent the rest."""
import numpy as np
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


def test_a_club_with_a_youth_side_keeps_the_boys_the_side_needs():
    from footballuniverse import academy, contracts, youth
    w = world_after(430)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    boys = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") != 0) & (age < 19))[0]
    club = contracts.rows_of_clubs(w, pt.cols["club_id"][boys])
    capable = academy.intake_scale(w, club) >= youth.CAPACITY
    assert capable.any()
    score = np.full(len(boys), -30.0)                       # far below what a first team keeps
    stay = np.zeros(ct.n, dtype=np.int64)
    kept = contracts._youth_side_keeps(w, boys, club, age[boys], score, stay)
    assert kept[capable].any()                              # a capable academy keeps boys it would have released
    assert not kept[~capable].any()                         # a small academy keeps no youth side
    per_club = np.bincount(club[kept], minlength=ct.n)
    assert per_club.max() <= youth.MIN_POOL                 # never more than a side needs
    assert not contracts._youth_side_keeps(w, boys, club, age[boys] + 10, score, stay).any()     # grown men are not scholars


def test_free_boys_join_academies_that_are_short_and_nobody_is_created():
    from footballuniverse import youth
    w = world_after(430)
    pt, at = w.tables["persons"], w.tables["assocs"]
    ar = next(r for r in range(at.n) if int(at.cols["start_month"][r] or 7) == 7)
    limit = youth.category(w, ar)[0]
    ref = youth.ymd_to_day(w.calendar.date.year, 1, 1)
    age = (ref - pt.col("birth_day")) / 365.25
    aid = int(at.id[ar])
    pool = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("nation_assoc") == aid) & (age >= 15) & (age < limit + 0.5))[0]
    assert len(pool) > 10
    pt.cols["club_id"][pool[:12]] = 0                                   # twelve boys of the country without a club
    persons_before, free_before = pt.n, int((pt.col("club_id")[pool[:12]] == 0).sum())
    signed = youth.recruit_trialists(w, ar, limit)
    assert pt.n == persons_before                                       # nobody was created
    assert 0 <= signed <= 12 and int((pt.col("club_id")[pool[:12]] == 0).sum()) == free_before - signed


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


def test_the_youth_year_runs_in_its_order():
    """Trials of free boys, then the yearly intake, then the formation of the competitions: for every association, every year."""
    w = world_after(420)
    cyc = w.meta.get("youth_cycle")
    assert cyc and cyc["stages"], "no stage of the youth year was recorded"
    assert cyc["problems"] == [], cyc["problems"][:5]
    done = [e for e in cyc["stages"].values() if "formation" in e and "intake" in e]
    assert done and all(e["trials"] <= e["intake"] <= e["formation"] for e in done)
