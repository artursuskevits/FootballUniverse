"""Subphase D: real pilot regulations as data with per-section statuses, applied to real worlds."""
import copy

import numpy as np
import pytest

from footballuniverse import formats, pyramid, realformats, stages
from footballuniverse.competition_checks import check_competition_consistency

from test_competition_engine import matches_of, run_season, world_with_league
from test_pyramid import members, pyramid_world

DATA = realformats.load()


def all_comps():
    return [(a, c) for a in DATA["associations"] for c in a["competitions"]]


def test_every_pilot_format_and_pyramid_is_accepted_by_the_engine():
    for a, c in all_comps():
        formats.normalise(c["format"])
        assert set(c["sections"]) == set(realformats.SECTIONS), c["name"]
        assert all(s in DATA["sources"] for s in c["sources"]), c["name"]
    for a in DATA["associations"]:
        if a.get("pyramid"):
            spec = copy.deepcopy(a["pyramid"])
            for i, d in enumerate(spec["divisions"].values(), 1):
                d["comp"] = i
                d.pop("participants", None)
            pyramid.normalise(spec)


def test_status_is_computed_never_whole_verified_when_a_section_is_not():
    secs = {k: "VERIFIED" for k in realformats.SECTIONS}
    assert realformats.status(secs) == "VERIFIED"
    assert realformats.status(dict(secs, qualification="UNKNOWN")) == "PARTIAL"
    assert realformats.status({k: "UNKNOWN" for k in realformats.SECTIONS}) == "UNKNOWN"
    with pytest.raises(ValueError):
        realformats.status(dict(secs, points="SURE"))
    # in the data: a VERIFIED section must rest on an official source that was actually read
    for a, c in all_comps():
        if "VERIFIED" in c["sections"].values():
            assert any(DATA["sources"][s]["official"] and DATA["sources"][s]["read"] for s in c["sources"]), c["name"]
    for a in DATA["associations"]:
        cal = a.get("calendar")
        if cal and cal["status"] == "VERIFIED":
            assert DATA["sources"][cal["source"]]["read"]


def test_japan_tiebreak_from_the_official_overview():
    j1 = next(c for a, c in all_comps() if c["name"] == "J1 League")
    assert j1["format"]["stages"][0]["tiebreak"] == ["points", "goal_difference", "goals_for", "h2h_points",
                                                      "h2h_goal_difference", "h2h_goals_for", "lots"]
    assert j1["sections"]["ranking"] == "VERIFIED" and realformats.status(j1["sections"]) == "PARTIAL"


def test_conference_groups_by_region_and_conference_brackets():
    mls = copy.deepcopy(next(c for a, c in all_comps() if c["name"] == "Major League Soccer")["format"])
    w, cid, arow = world_with_league(16, mls, code="USA")
    cl = w.tables["clubs"]
    ids = sorted(int(c) for c in cl.ids()[cl.col("comp_id") == cid].tolist())
    for i, c in enumerate(ids):
        cl.cols["region"][cl.row(c)] = 1 if i < 8 else 2
    season = run_season(w, arow)
    sd, mt = w.tables["standings"], w.tables["matches"]
    reg = stages.stage_rows(w, cid, season, 0)
    grp = {int(sd.cols["club_id"][r]): int(sd.cols["grp"][r]) for r in reg.tolist()}
    for c in ids:                                        # groups = conferences, never a snake draw
        assert grp[c] == grp[ids[0]] if c in ids[:8] else grp[c] == grp[ids[-1]]
    rows = matches_of(w, cid, season)
    for si in (1, 2):                                    # each bracket only contains its own conference
        k = rows[mt.col("stage")[rows] == si]
        clubs = set(mt.col("home")[k].tolist()) | set(mt.col("away")[k].tolist())
        assert len({int(cl.cols["region"][cl.row(c)]) for c in clubs}) == 1
    fin = rows[mt.col("stage")[rows] == 3]
    assert len(fin) == 1
    assert int(cl.cols["region"][cl.row(int(mt.cols["home"][fin[0]]))]) != int(cl.cols["region"][cl.row(int(mt.cols["away"][fin[0]]))])
    assert not [e for e in w.events.pending() if e.type == "GroupDrawFallback"]
    assert check_competition_consistency(w) == []


def test_unknown_regions_fall_back_to_a_labelled_draw():
    mls = copy.deepcopy(next(c for a, c in all_comps() if c["name"] == "Major League Soccer")["format"])
    w, cid, arow = world_with_league(16, mls, code="USA")
    run_season(w, arow)
    assert [e for e in w.events.pending() if e.type == "GroupDrawFallback"]


def test_championship_six_club_playoffs():
    eng = next(a for a in DATA["associations"] if a["code"] == "ENG")
    mv = copy.deepcopy(next(m for m in eng["pyramid"]["movements"] if m["id"] == "ch-po"))
    w, arow, comps = pyramid_world({"PL": (1, 10, 0), "CH": (2, 12, 0)})
    aid = int(w.tables["assocs"].id[arow])
    stages.assign(w, comps["CH"], {"key": "t:ch", "origin": "test", "stages": [{"id": "league", "type": "league", "legs": 2}],
                                    "outcome": {"zones": {"promoted": {"order": True, "pos": [1, 2]}, "playoffs": {"order": True, "pos": [3, 8]}}}})
    spec = {"key": "t:eng", "origin": "test", "divisions": {"PL": {"comp": comps["PL"], "tier": 1}, "CH": {"comp": comps["CH"], "tier": 2}},
            "movements": [{"id": "pl-down", "type": "direct", "from": "PL", "to": "CH", "zone": {"order": True, "from_bottom": [1, 3]}},
                          {"id": "ch-up", "type": "direct", "from": "CH", "to": "PL", "zone": "promoted"}, mv]}
    pyramid.assign(w, aid, spec)
    pc = w.meta["pyramid_registry"]["t:eng"]["movements"][2]["comp"]
    before = members(w, comps["CH"])
    season = run_season(w, arow)
    mt = w.tables["matches"]
    seeds = w.meta["season_formats"][f"{pc}:{season}"]["members"]
    assert len(seeds) == 6
    rows = np.nonzero((mt.col("comp_id") == pc) & (mt.col("season") == season))[0]
    elim = rows[mt.col("stage")[rows] == 0]
    pairs = {frozenset((int(mt.cols["home"][r]), int(mt.cols["away"][r]))) for r in elim.tolist()}
    assert pairs == {frozenset((seeds[2], seeds[5])), frozenset((seeds[3], seeds[4]))}      # 5v8, 6v7 single matches
    semis = rows[mt.col("stage")[rows] == 1]
    assert len(semis) == 2 * 2 + 1                                                           # two-legged semis, single final
    first = semis[mt.col("round")[semis] == mt.col("round")[semis].min()]
    assert {seeds[0], seeds[1]} <= set(mt.col("home")[first].tolist()) | set(mt.col("away")[first].tolist())
    after = members(w, comps["PL"])
    assert len(after) == 10 and len(after & before) == 3                                    # 2 direct + 1 play-off winner
    assert check_competition_consistency(w) == []
