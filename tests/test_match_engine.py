"""Match Engine: attributes and tactics have logical effects over many matches; the books balance; substitutions, discipline,
injuries, determinism and save/load in a small world."""
import sys
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import matchday, matchengine as E, state, tactics as T
from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.matchskills import NAMES
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from match_engine_lab import play, squads  # noqa: E402

N = 3000


def _run(boost: dict | None = None, tactics=None):
    """Equal sides on neutral ground; ``boost`` raises home skills by the given points."""
    sq = squads(N, neutral=True, seed=2, tactics=tactics)
    for name, points in (boost or {}).items():
        k = NAMES.index(name)
        sq.skill[:, 0, :, k] = np.clip(sq.skill[:, 0, :, k] + points, 1, 20)
    return play(sq, seed=7)


def _team(r, name, side):
    return float(r["team"][:, side, E.TS[name]].mean())


@pytest.fixture(scope="module")
def base():
    return _run()


def test_table_columns_match_the_engine():
    assert state._TEAM_STATS == E.TEAM and state._PLAYER_STATS == E.STAT


def test_finishing_raises_conversion_more_than_volume(base):
    r = _run({"finishing": 4})
    assert _team(r, "goals", 0) > _team(base, "goals", 0) * 1.15
    assert _team(r, "goals", 0) / _team(r, "shots", 0) > _team(base, "goals", 0) / _team(base, "shots", 0) * 1.12  # mostly conversion
    assert _team(r, "shots", 0) < _team(base, "shots", 0) * 1.1


def test_goalkeeper_lowers_goals_conceded(base):
    r = _run({"shot_stopping": 4})
    assert _team(r, "goals", 1) < _team(base, "goals", 1) * 0.85


def test_buildup_raises_passing_accuracy_and_possession(base):
    r = _run({"buildup": 4})
    acc = lambda x: _team(x, "passes_ok", 0) / _team(x, "passes", 0)          # noqa: E731
    assert acc(r) > acc(base) + 0.02
    assert (r["team"][:, 0, E.TS["possession"]].mean()) > base["team"][:, 0, E.TS["possession"]].mean()


def test_pressing_hurts_the_opponents_passing(base):
    r = _run({"pressing": 4})
    acc = lambda x: _team(x, "passes_ok", 1) / _team(x, "passes", 1)          # noqa: E731
    assert acc(r) < acc(base) - 0.01


def test_defending_concedes_fewer_shots(base):
    r = _run({"tackling": 4, "marking": 4})
    assert _team(r, "shots", 1) < _team(base, "shots", 1) * 0.9


def test_discipline_lowers_cards(base):
    r = _run({"discipline": 5, "aggression": -5})
    assert _team(r, "yellow", 0) < _team(base, "yellow", 0) * 0.85


def test_no_tactic_beats_all_others():
    """Points per match of every preset against every preset (equal squads, neutral): none is best against each opponent."""
    presets = np.array([[0, 0, 0, 0, 0, 0, 0, 0], [.5, .6, 0, .7, .9, 0, 0, 0], [.2, -.4, .2, .3, .3, -.8, -.5, 0],
                        [0, .4, .3, 0, 0, .9, .3, .5], [-.7, -.2, -.5, -.8, -.7, .4, .9, 0], [1, .5, .5, .4, .3, 0, -.5, 0]], float)
    pts = np.zeros((6, 6))
    for i in range(6):
        for j in range(6):
            g = play(squads(N, neutral=True, seed=3, tactics=np.array([presets[i], presets[j]])), seed=11 + 7 * i + j)["team"][:, :, E.TS["goals"]]
            pts[i, j] = (3 * (g[:, 0] > g[:, 1]) + (g[:, 0] == g[:, 1])).mean()
    net = (pts - pts.T).mean(1)
    assert np.abs(net).max() < 0.30, net
    assert (pts.max(0) - pts.mean(0)).max() < 0.30


def test_individual_and_team_statistics_agree(base):
    s, t = base["stat"], base["team"]
    for name in ("goals", "shots", "sot", "passes", "passes_ok", "corners", "fouls", "yellow", "red", "offsides"):
        np.testing.assert_allclose(s[..., E.S[name]].sum(2), t[:, :, E.TS[name]], err_msg=name)
    np.testing.assert_allclose(s[..., E.S["xg"]].sum(2), t[:, :, E.TS["xg"]], rtol=1e-3)
    np.testing.assert_allclose(s[..., E.S["saves"]].sum(2) + t[:, ::-1, E.TS["goals"]], t[:, ::-1, E.TS["sot"]])
    assert np.all(s[..., E.S["assists"]].sum(2) <= t[:, :, E.TS["goals"]])


def test_substitutions_and_sendings_off(base):
    r = base
    assert r["team"][:, :, E.TS["subs"]].max() <= 5
    assert np.all(r["started"].sum(2) == 11)
    came_on = r["used"] & ~r["started"]
    np.testing.assert_array_equal(came_on.sum(2), r["team"][:, :, E.TS["subs"]])
    minutes = r["stat"][..., E.S["minutes"]]
    assert np.all(minutes[~r["used"]] == 0) and minutes.max() <= 90
    assert np.all(minutes.sum(2) <= 11 * 90)
    sent = r["stat"][..., E.S["red"]] > 0
    assert sent.any() and np.all(minutes[sent] <= 90)
    assert np.all(r["stat"][..., E.S["red"]] <= 1) and np.all(r["stat"][..., E.S["yellow"]] <= 2)


def test_same_seed_same_match():
    a, b = play(squads(50, seed=4), seed=9), play(squads(50, seed=4), seed=9)
    np.testing.assert_array_equal(a["stat"], b["stat"])
    np.testing.assert_array_equal(a["team"], b["team"])


# ---------------------------------------------------------------------------------------------------------------- the world
@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("tiny", seed=5)
    Simulation(w).run_days(150)
    return w


def test_world_matches_leave_consistent_records(world):
    w = world
    assert check_invariants(w) == []
    ps, ms, mt = w.tables["pstats"], w.tables["mstats"], w.tables["matches"]
    played = int((mt.col("status") == 1).sum())
    assert played > 50 and ms.n == played
    assert int(ps.col("goals").sum()) == int(ms.col("h_goals").sum() + ms.col("a_goals").sum())
    assert int((ps.col("apps") - ps.col("starts")).sum()) > played
    assert int(ps.col("starts").sum()) <= 22 * played
    marks = ps.col("rating_sum") / np.maximum(ps.col("rated"), 1)
    assert 3.0 <= marks.min() and marks.max() <= 10.0 and 6.0 < marks.mean() < 7.4
    assert w.tables["mplayers"].n > 0 and w.tables["mevents"].n > 0


def test_injured_and_banned_players_do_not_play(world):
    w = world
    rt = runtime(w)
    rt.refresh()
    pt = w.tables["persons"]
    club = max(rt.grp, key=lambda c: len(rt.grp[c]))
    rows = np.asarray(rt.grp[club])
    assert len(rows) >= 16
    saved = {c: pt.cols[c][rows[:3]].copy() for c in ("inj_until", "ban", "ban_comp", "fatigue", "fit_day")}
    pt.cols["inj_until"][rows[0]] = w.calendar.today + 30
    pt.cols["ban"][rows[1]], pt.cols["ban_comp"][rows[1]] = 1, 77
    pick = matchday.select(rt, np.array([club]), np.array([77]))
    chosen = set(pick["rows"][0].tolist())
    assert int(rows[0]) not in chosen and int(rows[1]) not in chosen
    other = set(matchday.select(rt, np.array([club]), np.array([78]))["rows"][0].tolist())
    assert int(rows[0]) not in other
    for c, v in saved.items():
        pt.cols[c][rows[:3]] = v


def test_old_match_details_are_pruned_but_totals_stay(world):
    w = world
    before = w.tables["pstats"].col("apps").sum()
    matchday.prune(w)
    mp = w.tables["mplayers"]
    assert np.all(mp.col("day") >= w.calendar.today - matchday.DETAIL_DAYS)
    assert w.tables["pstats"].col("apps").sum() == before and w.tables["mstats"].n > 0


def test_reload_then_play_equals_playing_on(tmp_path):
    cont, _ = generate_world("tiny", seed=9)
    Simulation(cont).run_days(70)
    save_world(cont, tmp_path / "a")
    loaded = load_world(tmp_path / "a")[0]
    Simulation(cont).run_days(40)
    Simulation(loaded).run_days(40)
    assert cont.state_hash() == loaded.state_hash()


def test_knockout_ties_are_decided(world):
    mt = world.tables["matches"]
    last = (mt.col("status") == 1) & (mt.col("tie") != 0) & (mt.col("leg") == mt.col("legs")) & (mt.col("legs") == 1)
    level = last & (mt.col("hg") == mt.col("ag")) & (mt.col("replay") == 0)
    if level.any():
        assert np.all((mt.col("hpen")[level] != mt.col("apen")[level]) | (mt.col("et")[level] == 0))
    assert T.FORM_SLOTS.shape[1] == 11


def test_match_page_api_shows_no_hidden_fields(world):
    from footballuniverse.api.matchview import match_profile
    mp = world.tables["mplayers"]
    m = match_profile(world, int(mp.col("match_id")[-1]))
    assert m["stats"] and m["formations"] and len([p for p in m["players"] if p["started"]]) == 22
    assert sum(p["goals"] for p in m["players"] if p["side"] == 0) == m["hg"]
    for forbidden in ("ability", "potential", "fatigue", "injury_prone", "consistency", "professionalism"):
        assert forbidden not in str(m)
