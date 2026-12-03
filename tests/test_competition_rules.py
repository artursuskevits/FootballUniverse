"""B completion: ranking criteria (head-to-head, mini-tables, reapplication), point schemes, byes, play-in, draw constraints,
named zones (separate decision paths)."""
import numpy as np
import pytest

from footballuniverse import formats, stages, tables
from footballuniverse.calendar import ymd_to_day
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.ids import Kind
from footballuniverse.persistence import new_world

from test_competition_engine import matches_of, run_season, world_with_league


def table_world(results, extra=None):
    """A bare world with one stage table built from ``results`` [(home, away, hg, ag)] over clubs named by letters."""
    w = new_world(1, ymd_to_day(2026, 7, 1))
    clubs = sorted({c for r in results for c in r[:2]})
    cid = {c: i + 1 for i, c in enumerate(clubs)}
    sd, mt = w.tables["standings"], w.tables["matches"]
    sd.append(w.ids.allocate_many(Kind.RECORD, len(clubs)), comp_id=7, season=2026, club_id=np.array([cid[c] for c in clubs]), stage=0)
    row = {c: i for i, c in enumerate(clubs)}
    for h, a, x, y in results:
        mt.append(w.ids.allocate_many(Kind.MATCH, 1), comp_id=7, season=2026, round=1, day=1, home=cid[h], away=cid[a], hg=x, ag=y,
                  status=1, hrow=row[h], arow=row[a], stage=0)
        for r, f, g in ((row[h], x, y), (row[a], y, x)):
            sd.cols["played"][r] += 1; sd.cols["gf"][r] += f; sd.cols["ga"][r] += g
            sd.cols["won"][r] += f > g; sd.cols["drawn"][r] += f == g; sd.cols["lost"][r] += f < g
            sd.cols["pts"][r] += 3 if f > g else 1 if f == g else 0
    name = {i + 1: c for i, c in enumerate(clubs)}
    return w, (lambda crit, reapply=False: [name[int(sd.cols["club_id"][r])] for r in tables.order(w, np.arange(len(clubs)), crit, 7, 2026, 0, reapply)])


def test_head_to_head_two_clubs():
    # A and B both 3 points; B has the better goal difference, A won the direct match
    w, rank = table_world([("A", "B", 1, 0), ("B", "C", 5, 0), ("C", "A", 1, 0)])
    by_gd = rank(["points", "goal_difference", "goals_for"])
    by_h2h = rank(["points", "h2h_points", "goal_difference"])
    assert by_gd.index("B") < by_gd.index("A")
    # all three have 3 points; mini-table: everyone 3 points, so h2h_points cannot split them and goal difference decides
    assert by_h2h == by_gd


def test_head_to_head_decides_between_two_tied():
    # A, B on 4 points; B better goal difference overall; A beat B
    w, rank = table_world([("A", "B", 1, 0), ("A", "C", 0, 0), ("B", "C", 6, 0), ("C", "B", 0, 0)])
    assert rank(["points", "goal_difference"])[:2] == ["B", "A"]
    assert rank(["points", "h2h_points", "goal_difference"])[:2] == ["A", "B"]


def test_three_club_mini_table_and_reapplication():
    # A, B, C tied on 6 points; mini-table all 3 pts, gd 0; goals for A2 C2 B1 -> B third, A/C still tied.
    # Without reapplication overall goal difference decides (A, thanks to a big win over D); with it the A-C match decides (C).
    res = [("A", "B", 1, 0), ("B", "C", 1, 0), ("C", "A", 2, 1),
           ("A", "D", 5, 0), ("D", "B", 0, 1), ("C", "D", 1, 0), ("D", "A", 1, 0), ("B", "D", 0, 1), ("D", "C", 1, 0)]
    w, rank = table_world(res)
    crit = ["points", "h2h_points", "h2h_goal_difference", "h2h_goals_for", "goal_difference", "goals_for"]
    # D has 9 points (first); A, B, C 6 each
    assert rank(crit) == ["D", "A", "C", "B"]
    assert rank(crit, reapply=True) == ["D", "C", "A", "B"]


def test_lots_is_deterministic_and_not_club_id():
    w, rank = table_world([("A", "B", 0, 0), ("C", "D", 0, 0), ("B", "A", 0, 0), ("D", "C", 0, 0)])
    a = rank(["points", "lots"])
    assert a == rank(["points", "lots"])
    assert sorted(a) == ["A", "B", "C", "D"]


def test_two_points_for_a_win():
    spec = {"key": "test:2pts", "origin": "test", "stages": [{"id": "league", "type": "league", "legs": 2, "points": [2, 1, 0]}]}
    w, cid, arow = world_with_league(8, spec)
    season = run_season(w, arow)
    sd = w.tables["standings"]
    r = np.nonzero((sd.col("comp_id") == cid) & (sd.col("season") == season))[0]
    assert (sd.col("pts")[r] == 2 * sd.col("won")[r] + sd.col("drawn")[r]).all()
    assert check_competition_consistency(w) == []


PLAYIN = {"key": "test:playin", "origin": "test",
          "stages": [{"id": "regular", "type": "league", "legs": 2},
                     {"id": "playin", "type": "knockout", "entrants": {"from": "regular", "pos": [7, 10]}, "rounds": 1},
                     {"id": "playoffs", "type": "knockout", "entrants": {"parts": [{"from": "regular", "pos": [1, 6]}, {"winners_of": "playin"}]},
                      "seeding": "reseed"}],
          "outcome": {"order": [["regular", 1, 100]], "champion": "playoffs",
                      "zones": {"relegated": {"order": True, "from_bottom": [1, 2]}, "finalist": {"runner_up_of": "playoffs"}}}}


def test_play_in_then_playoffs_and_zones():
    w, cid, arow = world_with_league(12, PLAYIN)
    season = run_season(w, arow)
    mt, sd = w.tables["matches"], w.tables["standings"]
    rows = matches_of(w, cid, season)
    reg = [int(sd.cols["club_id"][r]) for r in stages.stage_rows(w, cid, season, 0).tolist()]
    pi = rows[mt.col("stage")[rows] == 1]
    assert len(np.unique(mt.col("tie")[pi])) == 2                                # 7v10, 8v9 only
    assert set(mt.col("home")[pi].tolist()) | set(mt.col("away")[pi].tolist()) == set(reg[6:10])
    po = rows[mt.col("stage")[rows] == 2]
    assert len(np.unique(mt.col("tie")[po])) == 4 + 2 + 1
    first = set(mt.col("home")[po].tolist()) | set(mt.col("away")[po].tolist())
    assert set(reg[:6]) <= first and not (set(reg[10:]) & first)
    z = stages.season_zones(w, cid, season)
    assert z["relegated"] == reg[-2:]
    assert len(z["finalist"]) == 1 and z["finalist"][0] != z["champion"][0]
    assert check_competition_consistency(w) == []


def test_byes_for_top_seeds():
    spec = {"key": "test:byes", "origin": "test",
            "stages": [{"id": "regular", "type": "league", "legs": 2},
                       {"id": "po", "type": "knockout", "entrants": {"from": "regular", "pos": [1, 6]}}],
            "outcome": {"order": [["regular", 1, 100]], "champion": "po"}}
    w, cid, arow = world_with_league(10, spec)
    season = run_season(w, arow)
    mt, sd = w.tables["matches"], w.tables["standings"]
    rows = matches_of(w, cid, season)
    reg = [int(sd.cols["club_id"][r]) for r in stages.stage_rows(w, cid, season, 0).tolist()]
    po = rows[mt.col("stage")[rows] == 1]
    rounds = sorted(set(mt.col("round")[po].tolist()))
    r1 = po[mt.col("round")[po] == rounds[0]]
    r1clubs = set(mt.col("home")[r1].tolist()) | set(mt.col("away")[r1].tolist())
    assert r1clubs == set(reg[2:6])                     # seeds 1 and 2 have byes; 3v6, 4v5
    assert len(rounds) == 3
    assert check_competition_consistency(w) == []


def test_avoid_same_group_draw():
    spec = {"key": "test:grp-ko", "origin": "test",
            "stages": [{"id": "groups", "type": "league", "legs": 2, "groups": 2},
                       {"id": "semis", "type": "knockout", "entrants": {"from": "groups", "pos": [1, 2], "per_group": True},
                        "seeding": "pots", "avoid_same_group": True}],
            "outcome": {"order": [["groups", 1, 100]], "champion": "semis"}}
    for seed in (3, 4, 5):
        w, cid, arow = world_with_league(12, spec, seed=seed)
        season = run_season(w, arow)
        mt, sd = w.tables["matches"], w.tables["standings"]
        grp = {int(sd.cols["club_id"][r]): int(sd.cols["grp"][r]) for r in stages.stage_rows(w, cid, season, 0).tolist()}
        rows = matches_of(w, cid, season)
        ko = rows[mt.col("stage")[rows] == 1]
        r1 = ko[mt.col("round")[ko] == mt.col("round")[ko].min()]
        for r in r1.tolist():
            assert grp[int(mt.cols["home"][r])] != grp[int(mt.cols["away"][r])]


def test_constrained_pairs_backtracks():
    ok = lambda a, b: (a, b) not in {(1, 4), (2, 3)}           # noqa: E731
    assert sorted(stages._constrained_pairs([1, 2], [3, 4], ok)) == [(1, 3), (2, 4)]
