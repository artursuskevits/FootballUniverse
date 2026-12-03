"""Browser API for formats (B-D): table zones come from the regulation / applied movements (never a fixed top-2/bottom-2),
the real tie-break is reported, knockout stages and inter-division play-offs are visible, pyramids are exposed with their
status, and the engine default is labelled as such."""
import copy

import numpy as np

from footballuniverse import pyramid, realformats, stages
from footballuniverse.api import queries as Q

from test_api import advance, client, new_world  # noqa: F401  (fixture)
from test_competition_engine import run_season
from test_pyramid import pyramid_world


def eng_world():
    eng = next(a for a in realformats.load()["associations"] if a["code"] == "ENG")
    mv = copy.deepcopy(next(m for m in eng["pyramid"]["movements"] if m["id"] == "ch-po"))
    w, arow, comps = pyramid_world({"PL": (1, 10, 0), "CH": (2, 12, 0)})
    aid = int(w.tables["assocs"].id[arow])
    stages.assign(w, comps["CH"], {"key": "t:ch", "origin": "test", "stages": [{"id": "league", "type": "league", "legs": 2,
                                    "tiebreak": ["points", "goal_difference", "h2h_points", "lots"], "points": [3, 1, 0]}],
                                    "outcome": {"zones": {"promoted": {"order": True, "pos": [1, 2]}, "playoffs": {"order": True, "pos": [3, 8]}}}})
    pyramid.assign(w, aid, {"key": "t:eng", "origin": "test", "status": "PARTIAL",
                            "divisions": {"PL": {"comp": comps["PL"], "tier": 1}, "CH": {"comp": comps["CH"], "tier": 2}},
                            "movements": [{"id": "pl-down", "type": "direct", "from": "PL", "to": "CH", "zone": {"order": True, "from_bottom": [1, 3]}},
                                          {"id": "ch-up", "type": "direct", "from": "CH", "to": "PL", "zone": "promoted"}, mv]})
    return w, arow, aid, comps


def test_final_zones_are_the_movements_actually_applied():
    w, arow, aid, comps = eng_world()
    season = run_season(w, arow)
    sr = w.tables["season_results"]
    for cid in comps.values():
        st = Q.standings(w, cid, season)
        assert st["zones_state"] == "final"
        rows = np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == season))[0]
        moved = {int(sr.cols["club_id"][r]): int(sr.cols["move"][r]) for r in rows.tolist() if sr.cols["move"][r]}
        shown = {r["club_id"]: (1 if "moved_up" in r["zones"] else -1) for r in st["rows"] if {"moved_up", "moved_down"} & set(r["zones"])}
        assert shown == moved
    ch = Q.standings(w, comps["CH"], season)
    assert sum("moved_up" in r["zones"] for r in ch["rows"]) == 3          # 2 direct + the play-off winner
    assert ch["tiebreak"]["criteria"] == ["points", "goal_difference", "h2h_points", "lots"]
    assert "head-to-head points" in ch["rule"] and "not implemented" not in ch["rule"]


def test_projected_zones_mid_season_follow_regulation_and_pyramid():
    w, arow, aid, comps = eng_world()
    from footballuniverse.sim import Simulation
    Simulation(w).run_days(60)
    st = Q.standings(w, comps["PL"])
    assert st["zones_state"] == "projected"
    rel = [r["pos"] for r in st["rows"] if "relegation" in r["zones"]]
    assert rel == [8, 9, 10]                                               # bottom 3 of the pyramid movement, not a fixed 2
    ch = Q.standings(w, comps["CH"])
    assert [r["pos"] for r in ch["rows"] if "promoted" in r["zones"]] == [1, 2] and not any("promotion" in r["zones"] for r in ch["rows"])
    assert [r["pos"] for r in ch["rows"] if "playoffs" in r["zones"]] == [3, 4, 5, 6, 7, 8]


def test_playoff_competition_bracket_format_and_pyramid_view():
    w, arow, aid, comps = eng_world()
    season = run_season(w, arow)
    pc = w.meta["pyramid_registry"]["t:eng"]["movements"][2]["comp"]
    prof = Q.competition_profile(w, pc)
    assert prof["kind"] == "play-off" and prof["layout"] == "playoff" and prof["simulated"] and prof["format"]["status"] == "PARTIAL"
    kb = Q.stage_bracket(w, pc, season)
    assert [s["id"] for s in kb["stages"]] == ["eliminators", "semis"]
    names = [r["name"] for s in kb["stages"] for r in s["rounds"]]
    assert names == ["Eliminators", "Semi-finals", "Final"]
    final = kb["stages"][1]["rounds"][-1]["ties"][0]
    assert final["winner_id"] and len(kb["participants"]) == 6
    mt = w.tables["matches"]
    assert sum(len(t["legs"]) for s in kb["stages"] for r in s["rounds"] for t in r["ties"]) == \
        int(((mt.col("comp_id") == pc) & (mt.col("season") == season)).sum())
    pv = Q.pyramid_view(w, aid)
    assert [t["tier"] for t in pv["tiers"]] == [1, 2] and pv["status"] == "PARTIAL" and not pv["engine_default"]
    assert {m["type"] for m in pv["movements"]} == {"direct", "playoff"}


def test_engine_default_is_labelled_in_the_api(client):  # noqa: F811
    new_world(client, "tiny")
    w = client.app.state.session.world
    ct = w.tables["comps"]
    cid = int(ct.ids()[(ct.col("kind") == 0) & (ct.col("tier") == 1)][0])
    prof = client.get(f"/api/competitions/{cid}").json()
    assert prof["format"]["engine_default"] and prof["format"]["status"] == "SYNTHETIC"
    assert "not imported yet" not in prof["format_reliability"]
    aid = int(ct.cols["assoc_id"][ct.row(cid)])
    pv = client.get(f"/api/associations/{aid}/pyramid").json()
    assert pv["status"] == "SYNTHETIC" and pv["engine_default"]
    for _ in range(12):                                                    # until the league's season has started
        advance(client, 30)
        st = client.get(f"/api/competitions/{cid}/standings").json()
        if st.get("rows"):
            break
    assert "club id (engine placeholder" in st["rule"]
    assert client.get(f"/api/competitions/{cid}/knockout").json()["stages"] == []
