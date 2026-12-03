"""Universal competition engine (subphases A and B): calendar feasibility, league size, multi-stage formats."""
import itertools
import json
from collections import Counter

import numpy as np
import pytest

from footballuniverse import formats, schedule, stages
from footballuniverse.calendar import day_to_date, ymd_to_day
from footballuniverse.calendars import season_start_day
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse import nations


# ------------------------------------------------------------------------------------------------ helpers
def world_with_league(n, spec=None, code="ENG", seed=5):
    """Tiny generated world whose ``code`` top league is given ``n`` clubs (taken from other associations' leagues)."""
    w, _ = generate_world("tiny", seed=seed)
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    arow = list(at.str_cols["code"]).index(code)
    aid = int(at.id[arow])
    cid = int(ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == 1)][0])
    own = cl.ids()[cl.col("comp_id") == cid]
    others = [c for c in cl.ids().tolist() if c not in set(own.tolist())]
    for c in others[: n - len(own)]:
        cl.cols["comp_id"][cl.row(c)] = cid
    w.version += 1
    if spec:
        stages.assign(w, cid, spec)
    return w, cid, arow


def matches_of(w, cid, season=None):
    mt = w.tables["matches"]
    m = mt.col("comp_id") == cid
    if season is not None:
        m &= mt.col("season") == season
    return np.nonzero(m)[0]


def run_season(w, arow, extra_days=0):
    """Run until the association's first season is closed (state back to 0 after having started)."""
    at = w.tables["assocs"]
    sim = Simulation(w)
    started = False
    for _ in range(800):
        sim.step_day()
        if at.cols["state"][arow] == 1:
            started = True
        if started and at.cols["state"][arow] == 0:
            break
    assert started and at.cols["state"][arow] == 0, "season did not close"
    sim.run_days(extra_days)
    return int(at.cols["season_year"][arow])


def pair_counts(w, rows):
    mt = w.tables["matches"]
    return Counter(frozenset((int(mt.cols["home"][r]), int(mt.cols["away"][r]))) for r in rows.tolist())


# ------------------------------------------------------------------------------------------------ A: calendar
def test_audit_legacy_scheduler_overran_with_22_clubs():
    """Measured cause of the old limit: one round per week + blackout weeks; 22 clubs already ran past the next start."""
    import importlib.util, pathlib
    p = pathlib.Path(__file__).parents[1] / "experiments" / "league_size_audit.py"
    spec = importlib.util.spec_from_file_location("lsa", p)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    s, last, nxt = m.legacy_last_day(22, 8)
    assert last >= nxt
    s, last, nxt = m.legacy_last_day(20, 8)
    assert last < nxt


@pytest.mark.parametrize("month", [2, 3, 7, 8])
@pytest.mark.parametrize("n", [20, 24, 26, 30, 36, 38])
def test_double_round_robin_fits_window_without_blackouts(month, n):
    """Fits exactly when the calendar has the capacity; otherwise rejected (38 clubs from March 2026, a World Cup year,
    need 74 slots and the window has 73)."""
    first, last = schedule.default_window(month)
    need = 2 * (n - 1 + (n & 1))
    if need > schedule.capacity(first, last, month):
        with pytest.raises(schedule.ScheduleInfeasible):
            schedule.plan_phases([need], first, last, month)
        return
    days = schedule.plan_phases([need], first, last, month)[0]
    assert len(days) == need
    assert days.min() >= first and days.max() <= last
    assert np.all(np.diff(days) >= 3)
    assert not any(nations.is_blackout(int(d)) for d in days)


def test_weekends_used_first_midweek_only_when_needed():
    first, last = schedule.default_window(8)
    small = schedule.plan_phases([18], first, last, 8)[0]
    assert all(day_to_date(int(d)).weekday() in (5, 6) for d in small)
    big = schedule.plan_phases([58], first, last, 8)[0]
    assert any(day_to_date(int(d)).weekday() == 2 for d in big)


def test_infeasible_format_is_rejected_not_overrun():
    first, last = schedule.default_window(8)
    cap = schedule.capacity(first, last, 8)
    with pytest.raises(schedule.ScheduleInfeasible):
        schedule.plan_phases([cap + 1], first, last, 8)
    assert schedule.max_double_round_robin(first, last, 8) >= 30          # derived from the calendar, not a constant


def test_thirty_club_league_full_season_and_next_season_on_time():
    w, cid, arow = world_with_league(30)
    season = run_season(w, arow)
    rows = matches_of(w, cid, season)
    mt = w.tables["matches"]
    assert (mt.col("status")[rows] == 1).all()
    pc = pair_counts(w, rows)
    assert len(pc) == 30 * 29 // 2 and set(pc.values()) == {2}
    sd = w.tables["standings"]
    srows = np.nonzero((sd.col("comp_id") == cid) & (sd.col("season") == season))[0]
    assert len(srows) == 30 and set(sd.col("played")[srows].tolist()) == {58}
    at = w.tables["assocs"]
    regular = season_start_day(season + 1, int(at.cols["start_month"][arow]), int(at.cols["start_offset"][arow]))
    assert int(at.cols["next_start"][arow]) == regular                       # no skipped season
    assert int(mt.col("day")[rows].max()) < regular
    assert check_competition_consistency(w) == [] and check_invariants(w) == []
    sr = w.tables["season_results"]
    res = np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == season))[0]
    assert sorted(sr.col("pos")[res].tolist()) == list(range(1, 31))


# ------------------------------------------------------------------------------------------------ B: formats
def test_format_validation():
    # points must be [win, draw, loss] with win > draw >= loss (2/1/0 and 3/1/0 valid, 1/1/0 not)
    with pytest.raises(formats.FormatError):
        formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league", "points": [1, 1, 0]}]})
    formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league", "points": [2, 1, 0]}]})
    with pytest.raises(formats.FormatError):
        formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league"}, {"id": "a", "type": "league"}]})
    with pytest.raises(formats.FormatError):        # tiebreak must start with points and use known criteria
        formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league", "tiebreak": ["goal_difference"]}]})
    spec = formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league"},
                                                      {"id": "po", "type": "knockout", "entrants": {"from": "a", "pos": [1, 6]}}],
                              "outcome": {"order": [["a", 1, 100]], "champion": "po"}})
    assert formats.sizes(spec, 12)["po"] == 6                                # 6 entrants: 2 byes in a bracket of 8
    assert formats.ko_field(6) == (8, 3, 2)
    with pytest.raises(formats.FormatError):
        formats.normalise({"key": "x", "stages": [{"id": "k", "type": "knockout", "penalties": False}]})
    with pytest.raises(formats.FormatError):        # no head-to-head on a table without matches
        formats.normalise({"key": "x", "stages": [{"id": "a", "type": "league"}, {"id": "b", "type": "league", "entrants": {"from": "a", "pos": [1, 4]}},
                                                   {"id": "t", "type": "aggregate", "of": ["a", "b"], "tiebreak": ["points", "h2h_points"]}]})


@pytest.mark.parametrize("n,legs,groups,inter", [(10, 3, 1, 0), (25, 1, 1, 0), (16, 2, 2, 1), (17, 2, 3, 0), (29, 2, 2, 1), (12, 4, 1, 0)])
def test_league_schedule_pairs_and_rounds(n, legs, groups, inter):
    rounds, grp = formats.league_schedule(n, legs, groups, inter)
    for r in rounds:
        flat = r.ravel().tolist()
        assert len(flat) == len(set(flat))                                   # nobody plays twice in a round
    c = Counter(frozenset(p) for r in rounds for p in r.tolist())
    for i, j in itertools.combinations(range(n), 2):
        expect = legs if grp[i] == grp[j] else inter
        assert c.get(frozenset((i, j)), 0) == expect


SCOT = {"key": "test:split-12", "name": "Split league", "origin": "test",
        "stages": [{"id": "regular", "type": "league", "legs": 3},
                   {"id": "championship", "type": "league", "legs": 1, "entrants": {"from": "regular", "pos": [1, 6]},
                    "carry": {"mode": "full", "from": "regular"}},
                   {"id": "relegation", "type": "league", "legs": 1, "parallel_with": "championship",
                    "entrants": {"from": "regular", "pos": [7, 12]}, "carry": {"mode": "full", "from": "regular"}}],
        "outcome": {"order": [["championship", 1, 6], ["relegation", 1, 6]]}}


@pytest.fixture(scope="module")
def split_world():
    w, cid, arow = world_with_league(12, SCOT)
    season = run_season(w, arow)
    return w, cid, season


def test_split_league_groups_and_carry(split_world):
    w, cid, season = split_world
    sd = w.tables["standings"]
    reg = stages.stage_rows(w, cid, season, 0)
    top6 = set(sd.col("club_id")[reg[:6]].tolist())
    ch = stages.stage_rows(w, cid, season, 1)
    rl = stages.stage_rows(w, cid, season, 2)
    assert set(sd.col("club_id")[ch].tolist()) == top6 and len(rl) == 6
    assert set(sd.col("played")[np.concatenate([ch, rl])].tolist()) == {33 + 5}
    # carried record equals the regular-season record
    reg_pts = {int(sd.cols["club_id"][r]): int(sd.cols["pts"][r]) for r in reg.tolist()}
    for r in np.concatenate([ch, rl]).tolist():
        assert int(sd.cols["c_pts"][r]) == reg_pts[int(sd.cols["club_id"][r])]
    # final ranking: every championship-group club above every relegation-group club, even with fewer points
    sr = w.tables["season_results"]
    res = np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == season))[0]
    res = res[np.argsort(sr.col("pos")[res])]
    assert set(sr.col("club_id")[res[:6]].tolist()) == top6
    # parallel groups share calendar slots, both after the regular season
    mt = w.tables["matches"]
    rows = matches_of(w, cid, season)
    st = mt.col("stage")[rows]
    assert mt.col("day")[rows][st == 0].max() < mt.col("day")[rows][st > 0].min()
    assert set(mt.col("round")[rows][st == 1].tolist()) == set(mt.col("round")[rows][st == 2].tolist())
    assert check_competition_consistency(w) == []


def test_half_points_carry():
    spec = {"key": "test:half", "origin": "test",
            "stages": [{"id": "regular", "type": "league", "legs": 2},
                       {"id": "po1", "type": "league", "legs": 2, "entrants": {"from": "regular", "pos": [1, 4]},
                        "carry": {"mode": "half_points", "from": "regular", "rounding": "up"}}],
            "outcome": {"order": [["po1", 1, 4], ["regular", 5, 100]]}}
    w, cid, arow = world_with_league(8, spec)
    season = run_season(w, arow)
    sd = w.tables["standings"]
    reg = {int(sd.cols["club_id"][r]): int(sd.cols["pts"][r]) for r in stages.stage_rows(w, cid, season, 0).tolist()}
    for r in stages.stage_rows(w, cid, season, 1).tolist():
        p = reg[int(sd.cols["club_id"][r])]
        assert int(sd.cols["c_pts"][r]) == (p + 1) // 2 and int(sd.cols["c_played"][r]) == 0
    assert check_competition_consistency(w) == []


APCL = {"key": "test:apertura-clausura-18", "origin": "test",
        "stages": [{"id": "apertura", "type": "league", "legs": 1},
                   {"id": "liguilla_a", "type": "knockout", "entrants": {"from": "apertura", "pos": [1, 8]}, "legs": 2,
                    "final_legs": 2, "seeding": "reseed"},
                   {"id": "clausura", "type": "league", "legs": 1, "entrants": {"from": "apertura", "pos": [1, 18]}},
                   {"id": "liguilla_c", "type": "knockout", "entrants": {"from": "clausura", "pos": [1, 8]}, "legs": 2,
                    "final_legs": 2, "seeding": "reseed"},
                   {"id": "annual", "type": "aggregate", "of": ["apertura", "clausura"]}],
        "outcome": {"order": [["annual", 1, 18]], "champion": "liguilla_c"}}


def test_apertura_clausura_playoffs_and_annual_table():
    w, cid, arow = world_with_league(18, APCL, code="MEX")
    season = run_season(w, arow)
    sd, stt, mt = w.tables["standings"], w.tables["stages"], w.tables["matches"]
    rows = matches_of(w, cid, season)
    for si in (1, 3):
        ko = rows[mt.col("stage")[rows] == si]
        assert len(np.unique(mt.col("tie")[ko])) == 4 + 2 + 1                # QF, SF, final, all two-legged
        r = np.nonzero((stt.col("comp_id") == cid) & (stt.col("season") == season) & (stt.col("stage") == si))[0][0]
        assert stt.cols["winner"][r] != 0
    ann = stages.stage_rows(w, cid, season, 4)
    assert len(ann) == 18 and set(sd.col("played")[ann].tolist()) == {34}
    champ = int(stt.cols["winner"][np.nonzero((stt.col("comp_id") == cid) & (stt.col("season") == season) & (stt.col("stage") == 3))[0][0]])
    sr = w.tables["season_results"]
    res = np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == season) & (sr.col("pos") == 1))[0]
    assert int(sr.cols["club_id"][res[0]]) == champ
    # stages run in order: apertura < liguilla_a < clausura < liguilla_c
    ends = [mt.col("day")[rows][mt.col("stage")[rows] == si] for si in range(4)]
    for a, b in zip(ends, ends[1:]):
        assert a.max() < b.min()
    assert check_competition_consistency(w) == [] and check_invariants(w) == []


def test_bracket_order():
    assert stages.bracket(8) == [1, 8, 4, 5, 2, 7, 3, 6]
    assert stages.bracket(2) == [1, 2]


def test_replays_decide_level_single_matches():
    spec = {"key": "test:replay", "origin": "test",
            "stages": [{"id": "regular", "type": "league", "legs": 2},
                       {"id": "po", "type": "knockout", "entrants": {"from": "regular", "pos": [1, 8]}, "legs": 1,
                        "replay": True, "neutral_final": True}],
            "outcome": {"order": [["regular", 1, 100]], "champion": "po"}}
    found = False
    for seed in range(5, 15):
        w, cid, arow = world_with_league(10, spec, seed=seed)
        season = run_season(w, arow)
        mt = w.tables["matches"]
        rows = matches_of(w, cid, season)
        ko = rows[mt.col("stage")[rows] == 1]
        first = ko[mt.col("replay")[ko] == 0]
        level = first[mt.col("hg")[first] == mt.col("ag")[first]]
        assert (mt.col("et")[first] == 0).all() and (mt.col("hpen")[first] == 0).all()   # no ET/penalties before a replay
        rep = ko[mt.col("replay")[ko] == 1]
        assert len(rep) == len(level)
        assert check_competition_consistency(w) == []
        if len(rep):
            found = True
            break
    assert found, "no replay happened in 10 seeds"


def test_save_reload_mid_split_equals_continuous(tmp_path):
    w1, cid, arow = world_with_league(12, SCOT, seed=9)
    sim = Simulation(w1)
    stt = w1.tables["stages"]
    # run until the split phase is running
    for _ in range(800):
        sim.step_day()
        r = np.nonzero((stt.col("comp_id") == cid) & (stt.col("stage") == 1))[0]
        if len(r) and stt.cols["state"][r[0]] == 1:
            break
    save_world(w1, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w1).run_days(60)
    Simulation(w2).run_days(60)
    assert w1.state_hash() == w2.state_hash()


def test_save_reload_mid_knockout_equals_continuous(tmp_path):
    w1, cid, arow = world_with_league(18, APCL, code="MEX", seed=4)
    sim = Simulation(w1)
    stt = w1.tables["stages"]
    for _ in range(800):
        sim.step_day()
        r = np.nonzero((stt.col("comp_id") == cid) & (stt.col("stage") == 1))[0]
        if len(r) and stt.cols["cur_round"][r[0]] == 2:
            break
    save_world(w1, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w1).run_days(120)
    Simulation(w2).run_days(120)
    assert w1.state_hash() == w2.state_hash()


def test_determinism_same_seed_same_hash():
    a, _, arow = world_with_league(12, SCOT, seed=11)
    b, _, _ = world_with_league(12, SCOT, seed=11)
    Simulation(a).run_days(200); Simulation(b).run_days(200)
    assert a.state_hash() == b.state_hash()


def test_format_change_applies_from_next_season_only():
    w, cid, arow = world_with_league(12, SCOT)
    at = w.tables["assocs"]
    sim = Simulation(w)
    while at.cols["state"][arow] == 0:
        sim.step_day()
    season = int(at.cols["season_year"][arow])
    stages.assign(w, cid, {"key": "test:plain", "origin": "test", "stages": [{"id": "league", "type": "league", "legs": 2}]})
    assert stages.season_spec(w, cid, season)["key"] == SCOT["key"]
    while at.cols["state"][arow] == 1:
        sim.step_day()
    while at.cols["state"][arow] == 0:
        sim.step_day()
    assert stages.season_spec(w, cid, season + 1)["key"] == "test:plain"


def test_v4_save_migrates(tmp_path):
    w, _ = generate_world("tiny", seed=2)
    Simulation(w).run_days(40)
    save_world(w, tmp_path / "w")
    snap = sorted((tmp_path / "w" / "snapshots").iterdir())[-1]
    meta = json.loads((snap / "meta.json").read_text(encoding="utf-8"))
    meta["schema_version"] = 4
    (snap / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    # meta.json is covered by the manifest: refresh its checksum the way an old program version would have written it
    import hashlib
    mf = json.loads((snap / "MANIFEST.json").read_text(encoding="utf-8"))
    data = (snap / "meta.json").read_bytes()
    mf["meta.json"] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    (snap / "MANIFEST.json").write_text(json.dumps(mf), encoding="utf-8")
    w2, _ = load_world(tmp_path / "w")
    from footballuniverse.state import SCHEMA_VERSION
    assert w2.schema_version == SCHEMA_VERSION
    Simulation(w2).run_days(30)
    assert check_competition_consistency(w2) == []


def test_api_standings_are_stage_aware(split_world):
    from footballuniverse.api import queries as Q
    w, cid, season = split_world
    st = Q.standings(w, cid, season)
    assert [s["id"] for s in st["stages"]] == ["regular", "championship", "relegation"]
    assert st["stage"]["id"] == "relegation" and len(st["rows"]) == 6
    assert all(r["carried_played"] == 33 for r in st["rows"])
    reg = Q.standings(w, cid, season, stage=0)
    assert len(reg["rows"]) == 12 and reg["format"]["key"] == SCOT["key"]
    with pytest.raises(KeyError):
        Q.standings(w, cid, season, stage=7)
