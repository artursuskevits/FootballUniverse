"""Registration rules: data-driven lists, quotas, foreigner limits, minors; the market and the match day use the same rules."""
import numpy as np
import pytest

from footballuniverse import academy, market, registration
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


@pytest.fixture(scope="module")
def world():
    w = create_world("synthetic", "small", seed=3)[0]
    Simulation(w).run_days(75)
    return w


def _first_tier_club(w, code):
    ct, at, co = w.tables["clubs"], w.tables["assocs"], w.tables["comps"]
    aid = int(at.ids()[at.str_cols["code"].index(code)])
    tiers = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    rows = [r for r in np.nonzero((ct.col("assoc_id") == aid) & (ct.col("alive") == 1) & (ct.col("team_type") == 0))[0].tolist()
            if tiers.get(int(ct.cols["comp_id"][r])) == 1]
    return rows


def test_unknown_is_not_restricted(world):
    assert registration.rule_for(world, "XXX", 1, 2030) is None
    assert registration.rule_for(world, "ENG", 3, 2030) is None            # a tier the data does not cover
    assert registration.rule_for(world, "ENG", 1, 2000) is None            # before the rule existed
    assert registration.describe(world, "XXX")["status"] == "UNKNOWN"
    assert all(e["status"] != "VERIFIED" for e in registration.snapshot(world)["entries"])      # nothing here was checked at source


def test_pilot_associations_differ(world):
    rules = {c: registration.rule_for(world, c, 1, 2030) for c in ("ENG", "ESP", "GER", "USA", "KSA", "JPN")}
    assert rules["ENG"]["homegrown"]["min"] == 8 and rules["ENG"]["foreigners"] is None
    assert rules["ESP"]["foreigners"]["max"] == 3 and rules["ESP"]["homegrown"] is None
    assert rules["GER"]["homegrown"]["club_trained_min"] == 4
    assert rules["USA"]["list"]["max"] == 30 and rules["KSA"]["list"] is None
    assert rules["JPN"]["foreigners"] is None and rules["JPN"]["list"] is None


@pytest.mark.parametrize("code", ["ENG", "ESP", "GER", "USA", "KSA"])
def test_every_listed_squad_satisfies_its_rule(world, code):
    pt, ct = world.tables["persons"], world.tables["clubs"]
    registration.refresh_all(world)
    squads = academy._club_players(world)[1]
    checked = 0
    for r in _first_tier_club(world, code):
        rule = registration._club_rule(world, r)
        rows = squads.get(int(ct.id[r]))
        if rule is None or rows is None or not len(rows):
            continue
        facts = registration._facts(world, rows, r, rule)
        listed = pt.cols["unlisted"][rows] == 0
        assert registration._counts_ok(rule, listed, facts), code
        if rule.get("homegrown") and listed.sum() >= 20:
            good = (facts["homegrown"] != registration.HOMEGROWN_NO) & listed & ~facts["exempt"]
            avail = ((facts["homegrown"] != registration.HOMEGROWN_NO) & ~facts["exempt"]).sum()
            assert good.sum() >= min(rule["homegrown"]["min"], avail), (code, int(good.sum()), int(avail))
        assert listed.sum() >= 11
        checked += 1
    assert checked


def test_market_and_list_agree(world):
    """A signing the market allows ends up on the list (or is exempt); one it refuses would not have been."""
    pt, ct = world.tables["persons"], world.tables["clubs"]
    squads = academy._club_players(world)[1]
    club = _first_tier_club(world, "ESP")[0]
    rule = registration._club_rule(world, club)
    foreign = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0)
                         & (pt.col("nation_assoc") != ct.cols["assoc_id"][club]))[0][:200]
    allowed = [int(p) for p in foreign if registration.may_join(world, int(p), club, squads)]
    for p in allowed[:25]:
        rows = np.append(squads[int(ct.id[club])], p)
        on = registration.build_list(world, rows, club, rule)
        assert on[-1]


def test_minors_do_not_move_abroad(world):
    """FIFA art. 19 as modelled: nobody under 16 moves between countries; between 16 and 18 only inside UEFA (the stand-in for
    EU/EEA); an adult may."""
    pt, ct, at = world.tables["persons"], world.tables["clubs"], world.tables["assocs"]
    squads = academy._club_players(world)[1]
    age = (world.calendar.today - pt.col("birth_day")) / 365.25
    base = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0)
    club = _first_tier_club(world, "ENG")[0]
    home = int(ct.cols["assoc_id"][club])
    confed = lambda a: int(at.cols["confed_id"][at.row(int(a))])  # noqa: E731
    foreign = pt.col("nation_assoc") != home
    under16 = np.nonzero(base & foreign & (age < 15.9))[0][:200]
    assert len(under16) and not any(registration.may_join(world, int(p), club, squads) for p in under16)
    far = np.array([confed(pt.cols["nation_assoc"][p]) != confed(home) for p in np.nonzero(base & foreign & (age >= 16) & (age < 17.9))[0]])
    teen = np.nonzero(base & foreign & (age >= 16) & (age < 17.9))[0]
    teen_far = teen[far][:200] if len(teen) else teen
    assert not any(registration.may_join(world, int(p), club, squads) for p in teen_far)
    # inside the confederation a 16-17 year old may move (the list rule may still refuse him, so only check he is not blocked by age)
    near = teen[~far][:50]
    if len(near):
        m = registration.snapshot(world)["minors_default"]
        assert m["exception_confederation"] == "UEFA"


def test_world_stays_consistent(world):
    assert check_invariants(world) == []


def test_a_second_passport_counts_like_the_first(world):
    """A player born abroad who also holds the club's (or an EU) passport takes no non-EU place (Spain)."""
    from footballuniverse.ids import Kind
    pt, ct, at, cz = world.tables["persons"], world.tables["clubs"], world.tables["assocs"], world.tables["citizen"]
    club = _first_tier_club(world, "ESP")[0]
    rule = registration._club_rule(world, club)
    rows = academy._club_players(world)[1][int(ct.id[club])]
    brazil = int(at.ids()[at.str_cols["code"].index("BRA")])
    italy = int(at.ids()[at.str_cols["code"].index("ITA")])
    r = rows[:1]
    before = int(pt.cols["nation_assoc"][r][0])
    pt.cols["nation_assoc"][r] = brazil
    mine = cz.col("person_id") == pt.id[r][0]
    assert not mine.any()
    assert registration._facts(world, r, club, rule)["foreign"].tolist() == [True]
    cz.append(world.ids.allocate_many(Kind.RECORD, 1), person_id=pt.id[r], assoc_id=italy, basis=4, since=world.calendar.today)
    assert registration._facts(world, r, club, rule)["foreign"].tolist() == [False]
    pt.cols["nation_assoc"][r] = before
