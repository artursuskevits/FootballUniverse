"""Development, training, ageing, academies, careers and the archive, in small controlled worlds."""
import numpy as np
import pytest

from footballuniverse import academy, archive, development, dna, matchday, matchrules, state
from footballuniverse.api.careers import academy_view, attribute_history
from footballuniverse.api.matchview import match_profile
from footballuniverse.calendar import ymd_to_day
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, RETIRED, ROLE_PLAYER


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("tiny", seed=11, squad=22)
    Simulation(w).run_until(ymd_to_day(2028, 9, 2))
    return w


def _cohort(age: float, months: int, potential: int = 160, ability: int = 90, minutes: int = 0, injured: bool = False,
            n: int = 400):
    """The first ``n`` players of a fresh world made identical in age and level, then developed month by month."""
    w, _ = generate_world("tiny", seed=4, squad=22)
    academy.ensure_clubs(w)
    pt = w.tables["persons"]
    rows = np.nonzero(pt.col("role") == ROLE_PLAYER)[0][:n]
    pt.cols["birth_day"][rows] = w.calendar.today - int(age * 365.25)
    pt.cols["ability"][rows], pt.cols["potential"][rows] = ability, potential
    development.ensure(w)
    start_values = dna.profiles(w, pt.id[rows])["values"]
    for _ in range(months):
        w.calendar.advance(32 - w.calendar.date.day)
        while w.calendar.date.day != 1:
            w.calendar.advance(1)
        pt.cols["min_month"][rows] = minutes
        pt.cols["min_month"][rows[::22]] = max(minutes, 90)      # the clubs play, whether or not he does
        pt.cols["lvl_month"][rows] = pt.cols["min_month"][rows] * ability
        pt.cols["birth_day"][rows] += 30                      # keep the cohort at its age
        if injured:
            pt.cols["inj_until"][rows] = w.calendar.today + 30
        development.sys_development(w)
    return w, rows, start_values


def test_attribute_count_matches_the_schema():
    assert state.N_ATTRS == len(dna.VISIBLE)


def test_young_players_grow_differently_and_not_all_reach_potential():
    w, rows, before = _cohort(18, 36, minutes=270)
    pt = w.tables["persons"]
    gain = pt.col("ability")[rows].astype(int) - 90
    assert gain.mean() > 15 and gain.std() > 8                 # not the same for everybody
    assert (pt.col("ability")[rows] < pt.col("potential")[rows] - 5).mean() > 0.3
    change = dna.profiles(w, pt.id[rows])["values"] - before
    assert np.std(change - change.mean(1, keepdims=True)) > 0.4      # equal start, different shapes


def test_playing_helps_and_injury_hinders():
    played = _cohort(19, 24, minutes=360)
    idle = _cohort(19, 24, minutes=0)
    hurt = _cohort(19, 24, minutes=0, injured=True)
    level = lambda c: float(c[0].tables["persons"].col("ability")[c[1]].mean())     # noqa: E731
    assert level(played) > level(idle) + 4 > level(hurt) + 6


def test_physical_qualities_age_before_mental_ones():
    w, rows, before = _cohort(33, 36, potential=130, ability=130, minutes=270)
    change = (dna.profiles(w, w.tables["persons"].id[rows])["values"] - before).mean(0)
    col = dna.VISIBLE.index
    assert change[col("pace")] < change[col("decisions")] - 0.8
    assert w.tables["persons"].col("ability")[rows].mean() < 128


def test_careers_and_intakes(world):
    w = world
    pt = w.tables["persons"]
    assert check_invariants(w) == []
    new = pt.col("academy") != 0
    assert new.sum() > 400
    assert pt.col("potential")[new].std() > 10 and len(np.unique(pt.col("position")[new])) == 4
    gone = np.nonzero((pt.col("status") == RETIRED) & (pt.col("retired_day") > 0) & (pt.col("released_day") == 0)
                      & (pt.col("role") != 1))[0]
    ages = (pt.col("retired_day")[gone] - pt.col("birth_day")[gone]) / 365.25
    assert len(gone) > 100 and ages.std() > 1.2 and 31 < ages.mean() < 37        # no single retirement age
    act = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0)
    sizes = np.unique(pt.col("club_id")[act], return_counts=True)[1]
    assert sizes.min() >= 16 and sizes.max() <= 40
    old = int(pt.id[gone[0]])
    assert pt.str_cols["name"][pt.row(old)]                                       # history stays


def test_history_and_academy_pages_hide_the_truth(world):
    w = world
    pt = w.tables["persons"]
    pid = int(pt.id[np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0][5]])
    h = attribute_history(w, pid)
    assert len(h) >= 3 and all(1 <= x["rating"] <= 20 for x in h)
    club = int(pt.col("academy")[pt.col("academy") != 0][0])
    a = academy_view(w, club)
    assert a["intakes"] and a["intakes"][0]["players"]
    for text in (str(h), str(a)):
        for word in ("ability", "potential", "professionalism", "attr_d", "momentum"):
            assert word not in text


def test_old_matches_move_to_the_archive_and_stay_readable(world):
    w = world
    assert any(c["kind"] == "lines" for c in w.archive)
    mt = w.tables["matches"]
    old = int(mt.ids()[np.nonzero((mt.col("status") == 1) & (mt.col("day") < w.calendar.today - 200))[0][0]])
    m = match_profile(w, old)
    assert len([p for p in m["players"] if p["started"]]) == 22 and m["note"] is None
    assert sum(p["goals"] for p in m["players"] if p["side"] == 0) == m["hg"]
    assert archive.size_bytes(w) > 0


def test_reload_continues_identically_across_a_summer(tmp_path):
    cont, _ = generate_world("tiny", seed=13)
    Simulation(cont).run_until(ymd_to_day(2027, 6, 10))
    save_world(cont, tmp_path / "w")
    loaded = load_world(tmp_path / "w")[0]
    assert loaded.state_hash() == cont.state_hash()
    Simulation(cont).run_days(60)
    Simulation(loaded).run_days(60)
    assert loaded.state_hash() == cont.state_hash()


def test_competition_substitution_rules_are_obeyed():
    w, _ = generate_world("tiny", seed=6)
    ct = w.tables["comps"]
    league = ct.ids()[ct.col("kind") == 0]
    for comp in league.tolist():
        matchrules.set_rules(w, comp, subs=2, extra_time_subs=0, bench=3)
    Simulation(w).run_days(90)
    mt, ms = w.tables["matches"], w.tables["mstats"]
    in_league = set(mt.ids()[np.isin(mt.col("comp_id"), league)].tolist())
    sel = np.array([m in in_league for m in ms.col("match_id").tolist()])
    assert sel.sum() > 20 and ms.col("h_subs")[sel].max() <= 2 and ms.col("a_subs")[sel].max() <= 2
    mp = w.tables["mplayers"]
    assert mp.col("slot")[np.isin(mp.col("comp_id"), league)].max() <= 13
    with pytest.raises(ValueError):
        matchrules.set_rules(w, int(league[0]), subs=20)


def test_position_learning_raises_suitability():
    natural = np.array([2, 2])
    out = matchday.suitability(natural, np.array([7, 0]), np.array([100, 0]))
    assert out[0, 6] > out[1, 6] and out[0, 6] <= 0.99 + 1e-9


def test_free_agents_stay_active_decline_and_can_be_signed():
    w, _ = generate_world("tiny", seed=15, squad=22)
    Simulation(w).run_days(5)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    club = int(ct.ids()[0])
    rows = np.nonzero((pt.col("club_id") == club) & (pt.col("role") == ROLE_PLAYER))[0][:6]
    pt.cols["birth_day"][rows] = w.calendar.today - int(26 * 365.25)
    pt.cols["ability"][rows] = pt.cols["potential"][rows] = 120
    pt.cols["nation_assoc"][rows] = ct.cols["assoc_id"][0]
    academy.release(w, rows)
    assert np.all(pt.col("status")[rows] == ACTIVE) and np.all(academy.free_agent_mask(w)[rows])
    assert check_invariants(w) == []
    pace = dna.VISIBLE.index("pace")
    before = dna.profiles(w, pt.id[rows])["values"][:, pace]
    for _ in range(14):
        w.calendar.advance(1)
        while w.calendar.date.day != 1:
            w.calendar.advance(1)
        development.sys_development(w)
    assert (dna.profiles(w, pt.id[rows])["values"][:, pace] - before).mean() < -0.2
    assert np.all(pt.col("status")[rows] == ACTIVE)                      # no club is no end of a career
    academy.sign_free_agents(w, np.array([ct.row(club)]))
    assert (pt.col("club_id")[rows] == club).any() and academy.free_agent_mask(w)[rows].sum() < len(rows)


def test_young_free_agents_rarely_give_up():
    w, _ = generate_world("tiny", seed=16, squad=22)
    pt = w.tables["persons"]
    rows = np.nonzero(pt.col("role") == ROLE_PLAYER)[0][:3000]
    academy.release(w, rows)
    w.calendar.advance(365)
    for age, limit in ((19, 0.03), (24, 0.35)):
        pt.cols["birth_day"][rows] = w.calendar.today - int(age * 365.25)
        hazard = academy._unemployment_hazard(w, rows, np.full(len(rows), float(age)))
        assert hazard.mean() < limit, (age, hazard.mean())
    old = academy._unemployment_hazard(w, rows, np.full(len(rows), 33.0))
    assert old.mean() > 0.25


def test_multi_year_free_agents_and_population():
    w, _ = generate_world("tiny", seed=17, squad=22)
    Simulation(w).run_until(ymd_to_day(2031, 8, 2))
    pt = w.tables["persons"]
    free = np.nonzero(academy.free_agent_mask(w))[0]
    active = int(((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)).sum())
    assert len(free) and len(free) < 0.3 * active
    assert ((w.calendar.today - pt.col("released_day")[free]) > 400).any()          # some are out for more than a season
    assert sum(1 for e in w.events.pending() if e.type == "FreeAgentsSigned") > 0
    gone = np.nonzero((pt.col("status") == RETIRED) & (pt.col("released_day") > 0))[0]
    age = (pt.col("retired_day")[gone] - pt.col("birth_day")[gone]) / 365.25
    assert len(gone) == 0 or (age < 22).mean() < 0.12
    assert check_invariants(w) == []


def test_reserve_teams_never_run_out_of_players():
    """A reserve team of the real world once had nobody to field after releases: sizes are kept per team."""
    from footballuniverse import orgs
    w, _ = generate_world("tiny", seed=19, squad=22)
    Simulation(w).run_days(3)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    first = int(ct.ids()[0])
    second = orgs.add_team(w, first, 1)
    for p in pt.ids()[(pt.col("club_id") == first) & (pt.col("role") == ROLE_PLAYER)][:4].tolist():
        orgs.move_player(w, p, second)
    Simulation(w).run_until(ymd_to_day(2028, 8, 2))
    for team in (first, second):
        assert ((pt.col("club_id") == team) & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE)).sum() >= 16
