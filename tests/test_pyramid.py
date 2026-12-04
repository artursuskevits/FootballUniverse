"""Subphase C: pyramids (several divisions per tier, regional groups, unequal flows, inter-division play-offs, eligibility,
reserve teams, closed leagues, suspension, rebalance) and club organisations with several teams."""
import numpy as np
import pytest

from footballuniverse import orgs, pyramid, stages
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world
from footballuniverse.ids import Kind
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

from test_competition_engine import run_season


def pyramid_world(divs, code="ENG", seed=5):
    """Tiny world whose ``code`` association gets the divisions ``divs`` = {name: (tier, size, region)} (region 0 = mixed:
    clubs alternate regions 1/2). The first tier-1 entry reuses the association's league. Returns (w, arow, {name: comp})."""
    w, _ = generate_world("tiny", seed=seed)
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    arow = list(at.str_cols["code"]).index(code)
    aid = int(at.id[arow])
    top = int(ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == 1)][0])
    donors = [int(c) for c in cl.ids()[(cl.col("comp_id") != top) & (cl.col("comp_id") != 0)].tolist()]
    comps, used = {}, 0
    for name, (tier, size, region) in divs.items():
        if tier == 1 and top not in comps.values():
            cid = top
        else:
            cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
            ct.append(np.array([cid]), assoc_id=aid, confed_id=int(at.cols["confed_id"][arow]), tier=tier, kind=0,
                      strength=float(at.cols["strength"][arow]), origin=0, name=[f"{code} {name}"])
        comps[name] = cid
        own = [int(c) for c in cl.ids()[cl.col("comp_id") == cid].tolist()]
        need = size - len(own)
        members = own + donors[used:used + need]
        used += need
        for i, c in enumerate(members):
            r = cl.row(c)
            cl.cols["comp_id"][r] = cid
            cl.cols["assoc_id"][r] = aid
            cl.cols["region"][r] = region if region else 1 + i % 2
    w.version += 1
    w.rt = None
    return w, arow, comps


def members(w, cid):
    cl = w.tables["clubs"]
    return set(int(c) for c in cl.ids()[(cl.col("comp_id") == cid) & (cl.col("alive") == 1)].tolist())


def events(w, etype):
    return [e.payload for e in w.events.pending() if e.type == etype]


def season_end_event(w, aid, season):
    return next(e for e in events(w, "SeasonEnded") if e["assoc_id"] == aid and e["season"] == season)


# ------------------------------------------------------------------------------------------------ regional flows
REGIONAL = {"key": "test:regional", "origin": "test", "status": "SYNTHETIC",
            "divisions": {"P": {"comp": None, "tier": 1}, "N": {"comp": None, "tier": 2, "regions": [1]},
                          "S": {"comp": None, "tier": 2, "regions": [2]}},
            "movements": [{"id": "down", "type": "direct", "from": "P", "to": ["N", "S"], "zone": {"order": True, "from_bottom": [1, 3]},
                           "assign": "region"},
                          {"id": "upN", "type": "direct", "from": "N", "to": "P", "zone": {"order": True, "pos": [1, 1]}},
                          {"id": "upS", "type": "direct", "from": "S", "to": "P", "zone": {"order": True, "pos": [1, 1]}}]}


def with_comps(spec, comps):
    import copy
    s = copy.deepcopy(spec)
    for k, d in s["divisions"].items():
        d["comp"] = comps[k]
    return s


def test_unequal_flows_and_regional_relegation():
    w, arow, comps = pyramid_world({"P": (1, 10, 0), "N": (2, 8, 1), "S": (2, 8, 2)})
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(REGIONAL, comps))
    before = {k: members(w, c) for k, c in comps.items()}
    season = run_season(w, arow)
    after = {k: members(w, c) for k, c in comps.items()}
    # three relegated, two promoted (one per regional division): the top flight shrinks to 9, total preserved
    assert len(after["P"]) == 9 and sum(map(len, after.values())) == 26
    sr, cl = w.tables["season_results"], w.tables["clubs"]
    down = before["P"] - after["P"]
    assert len(down) == 3
    for c in down:                                           # each relegated club goes to its OWN region's division
        reg = int(cl.cols["region"][cl.row(c)])
        assert c in after["N" if reg == 1 else "S"]
    up = after["P"] - before["P"]
    assert len(up) == 2 and len(up & before["N"]) == 1 and len(up & before["S"]) == 1
    ev = season_end_event(w, aid, season)
    assert {m["club"] for m in ev["moves"]} == down | up
    assert all(m["why"] for m in ev["moves"])
    assert check_competition_consistency(w) == [] and check_invariants(w) == []


def test_participant_count_changes_next_season_and_league_still_fits():
    w, arow, comps = pyramid_world({"P": (1, 10, 0), "N": (2, 8, 1), "S": (2, 8, 2)})
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(REGIONAL, comps))
    season = run_season(w, arow)
    season2 = run_season(w, arow)
    assert season2 == season + 1
    sd = w.tables["standings"]
    n = int(((sd.col("comp_id") == comps["P"]) & (sd.col("season") == season2) & (sd.col("stage") == 0)).sum())
    assert n == 9                                            # 9-club league: one club rests each round, schedule still fits
    assert check_competition_consistency(w) == []


# ------------------------------------------------------------------------------------------------ inter-division play-off
PLAYOFF = {"key": "test:playoff", "origin": "test", "status": "SYNTHETIC",
           "divisions": {"P": {"comp": None, "tier": 1}, "C": {"comp": None, "tier": 2}},
           "movements": [{"id": "down", "type": "direct", "from": "P", "to": "C", "zone": {"order": True, "from_bottom": [1, 1]}},
                         {"id": "up", "type": "direct", "from": "C", "to": "P", "zone": {"order": True, "pos": [1, 1]}},
                         {"id": "po", "type": "playoff", "upper": "P", "lower": "C",
                          "participants": [{"division": "P", "zone": {"order": True, "from_bottom": [2, 2]}},
                                           {"division": "C", "zone": {"order": True, "pos": [2, 4]}}],
                          "format": {"origin": "test", "stages": [{"id": "po", "type": "knockout", "legs": 2}]}}]}


def playoff_world(seed=5):
    w, arow, comps = pyramid_world({"P": (1, 10, 0), "C": (2, 8, 0)}, seed=seed)
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(PLAYOFF, comps))
    spec = w.meta["pyramid_registry"]["test:playoff"]
    return w, arow, comps, spec["movements"][2]["comp"]


def test_promotion_relegation_playoff_between_divisions():
    w, arow, comps, pc = playoff_world()
    aid = int(w.tables["assocs"].id[arow])
    before = {k: members(w, c) for k, c in comps.items()}
    season = run_season(w, arow)
    mt, stt = w.tables["matches"], w.tables["stages"]
    po = np.nonzero((mt.col("comp_id") == pc) & (mt.col("season") == season))[0]
    assert len(po) == 2 * 2 + 1                                           # 4 clubs: two-legged semi-finals, single final (final_legs default 1)
    league_last = int(mt.col("day")[np.isin(mt.col("comp_id"), list(comps.values())) & (mt.col("season") == season)].max())
    assert int(mt.col("day")[po].min()) > league_last                     # entrants known only after both divisions ended
    snap = w.meta["season_formats"][f"{pc}:{season}"]
    upper = [c for c in snap["members"] if c in before["P"]]
    lower = [c for c in snap["members"] if c in before["C"]]
    assert len(upper) == 1 and len(lower) == 3
    winner = int(stt.cols["winner"][stages._stage_row(w, pc, season, 0)])
    after = {k: members(w, c) for k, c in comps.items()}
    assert winner in after["P"]
    if winner != upper[0]:
        assert upper[0] in after["C"]                                     # the top-flight participant lost: relegated
    assert len(after["P"]) == 10 and len(after["C"]) == 8
    assert check_competition_consistency(w) == []


def test_save_reload_mid_playoff_equals_continuous(tmp_path):
    w1, arow, comps, pc = playoff_world(seed=7)
    sim = Simulation(w1)
    mt = w1.tables["matches"]
    for _ in range(900):
        sim.step_day()
        played = (mt.col("comp_id") == pc) & (mt.col("status") == 1) if mt.n else np.zeros(0, bool)
        if played.sum() >= 2:
            break
    assert played.sum() >= 2, "play-off never started"
    save_world(w1, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w1).run_days(60)
    Simulation(w2).run_days(60)
    assert w1.state_hash() == w2.state_hash()


SEEDED = {"key": "test:stepladder", "origin": "test", "status": "SYNTHETIC",
          "divisions": {"P": {"comp": None, "tier": 1}, "C": {"comp": None, "tier": 2}},
          "movements": [{"id": "po", "type": "playoff", "upper": "P", "lower": "C",
                         "participants": [{"division": "P", "zone": {"order": True, "from_bottom": [1, 1]}},
                                          {"division": "C", "zone": {"order": True, "pos": [2, 4]}}],
                         # Scottish-style stepladder: lower 3v4 (seeds), then the winner v lower 2, then v the top-flight club
                         "format": {"origin": "test", "stages": [
                             {"id": "q", "type": "knockout", "entrants": {"parts": [{"seed": [3, 4]}]}},
                             {"id": "sf", "type": "knockout", "entrants": {"parts": [{"seed": [2, 2]}, {"winners_of": "q"}]}},
                             {"id": "f", "type": "knockout", "entrants": {"parts": [{"seed": [1, 1]}, {"winners_of": "sf"}]}}],
                             "outcome": {"order": [], "champion": "f"}}}]}


def test_stepladder_playoff_uses_participant_seeds():
    w, arow, comps = pyramid_world({"P": (1, 10, 0), "C": (2, 8, 0)})
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(SEEDED, comps))
    pc = w.meta["pyramid_registry"]["test:stepladder"]["movements"][0]["comp"]
    season = run_season(w, arow)
    mt = w.tables["matches"]
    snap = w.meta["season_formats"][f"{pc}:{season}"]
    seeds = snap["members"]
    rows = np.nonzero((mt.col("comp_id") == pc) & (mt.col("season") == season))[0]
    by_stage = {s: set(mt.col("home")[rows[mt.col("stage")[rows] == s]].tolist()) | set(mt.col("away")[rows[mt.col("stage")[rows] == s]].tolist())
                for s in (0, 1, 2)}
    assert by_stage[0] == {seeds[2], seeds[3]}
    assert seeds[1] in by_stage[1] and seeds[0] not in by_stage[1]
    assert seeds[0] in by_stage[2]
    assert check_competition_consistency(w) == []


# ------------------------------------------------------------------------------------------------ direct close() rules
def closed_world(spec_extra=None, divs=None):
    """World + pyramid with a snapshot for season 2026; returns (w, arow, comps, spec)."""
    divs = divs or {"P": (1, 6, 0), "C": (2, 6, 0), "D": (3, 6, 0)}
    w, arow, comps = pyramid_world(divs)
    aid = int(w.tables["assocs"].id[arow])
    spec = {"key": "test:close", "origin": "test", "status": "SYNTHETIC",
            "divisions": {k: {"comp": comps[k], "tier": divs[k][0]} for k in divs},
            "movements": [{"id": "d1", "type": "direct", "from": "P", "to": "C", "zone": {"order": True, "from_bottom": [1, 1]}},
                          {"id": "u2", "type": "direct", "from": "C", "to": "P", "zone": {"order": True, "pos": [1, 1]}},
                          {"id": "d2", "type": "direct", "from": "C", "to": "D", "zone": {"order": True, "from_bottom": [1, 1]}},
                          {"id": "u3", "type": "direct", "from": "D", "to": "C", "zone": {"order": True, "pos": [1, 1]}}]}
    spec.update(spec_extra or {})
    pyramid.assign(w, aid, spec)
    w.meta.setdefault("season_pyramids", {})[f"{aid}:2026"] = spec["key"]
    return w, arow, comps


def orders_of(w, comps):
    return {c: [(x, -1) for x in sorted(members(w, c))] for c in comps.values()}


def test_reserve_team_cannot_join_its_first_teams_division_and_place_passes_on():
    w, arow, comps = closed_world()
    orders = orders_of(w, comps)
    first = orders[comps["P"]][0][0]                         # a mid-table top-flight club stays up
    res = orgs.add_team(w, first, 2, comp_id=comps["C"])
    orders[comps["C"]].insert(0, (res, -1))                  # the B team wins the second tier
    nxt = orders[comps["C"]][1][0]
    moves, denied = pyramid.close(w, arow, 2026, orders)
    assert [d["club"] for d in denied] == [res]
    cl = w.tables["clubs"]
    assert int(cl.cols["comp_id"][cl.row(res)]) == comps["C"]
    assert int(cl.cols["comp_id"][cl.row(nxt)]) == comps["P"]          # promotion passes to the next eligible club
    assert any(m["club"] == nxt and "passed on" in m["why"] for m in moves)
    assert orgs.org_of(w, res) == first and orgs.teams_of(w, first) == [first, res]


def test_reserve_team_is_forced_down_when_first_team_is_relegated_and_vacancy_filled():
    w, arow, comps = closed_world()
    orders = orders_of(w, comps)
    first = orders[comps["P"]][-1][0]                        # the top-flight club finishes last -> tier 2
    res = orgs.add_team(w, first, 1, comp_id=comps["C"])
    orders[comps["C"]].insert(2, (res, -1))                  # reserve team mid-table in tier 2
    moves, denied = pyramid.close(w, arow, 2026, orders)
    cl = w.tables["clubs"]
    assert int(cl.cols["comp_id"][cl.row(first)]) == comps["C"]
    assert int(cl.cols["comp_id"][cl.row(res)]) == comps["D"]
    assert any(m["club"] == res and m["why"].startswith("forced") for m in moves)
    d_best = [c for c, _ in orders[comps["D"]] if c != orders[comps["D"]][0][0]][0]
    assert int(cl.cols["comp_id"][cl.row(d_best)]) == comps["C"]     # vacated tier-2 place goes to the next club of tier 3
    sizes = {k: len(members(w, c)) for k, c in comps.items()}
    assert sizes == {"P": 6, "C": 7, "D": 6} or sum(sizes.values()) == 19


def test_licence_denies_promotion_without_touching_sporting_result():
    w, arow, comps = closed_world()
    orders = orders_of(w, comps)
    champ, second = orders[comps["C"]][0][0], orders[comps["C"]][1][0]
    w.meta["licences"] = {str(champ): {"max_tier": 2, "source": "test licence decision"}}
    moves, denied = pyramid.close(w, arow, 2026, orders)
    assert denied and denied[0]["club"] == champ and "licence" in denied[0]["reason"]
    cl = w.tables["clubs"]
    assert int(cl.cols["comp_id"][cl.row(second)]) == comps["P"]
    assert int(cl.cols["comp_id"][cl.row(champ)]) == comps["C"]


def test_closed_division_rejects_movements():
    with pytest.raises(pyramid.PyramidError):
        pyramid.normalise({"key": "x", "divisions": {"P": {"comp": 1, "tier": 1, "closed": True}, "C": {"comp": 2, "tier": 2}},
                           "movements": [{"id": "d", "type": "direct", "from": "P", "to": "C", "zone": {"order": True, "pos": [1, 1]}}]})


def test_closed_top_division_keeps_lower_tiers_moving():
    divs = {"P": (1, 6, 0), "C": (2, 6, 0), "D": (3, 6, 0)}
    w, arow, comps = pyramid_world(divs)
    aid = int(w.tables["assocs"].id[arow])
    spec = {"key": "test:closed-top", "origin": "test",
            "divisions": {"P": {"comp": comps["P"], "tier": 1, "closed": True}, "C": {"comp": comps["C"], "tier": 2},
                          "D": {"comp": comps["D"], "tier": 3}},
            "movements": [{"id": "d2", "type": "direct", "from": "C", "to": "D", "zone": {"order": True, "from_bottom": [1, 1]}},
                          {"id": "u3", "type": "direct", "from": "D", "to": "C", "zone": {"order": True, "pos": [1, 1]}}]}
    pyramid.assign(w, aid, spec)
    w.meta.setdefault("season_pyramids", {})[f"{aid}:2026"] = spec["key"]
    before = members(w, comps["P"])
    moves, _ = pyramid.close(w, arow, 2026, orders_of(w, comps))
    assert members(w, comps["P"]) == before and len(moves) == 2


def test_suspended_season_has_no_movement():
    w, arow, comps = closed_world({"suspended_seasons": [2026]})
    before = {k: members(w, c) for k, c in comps.items()}
    moves, denied = pyramid.close(w, arow, 2026, orders_of(w, comps))
    assert moves == [] and {k: members(w, c) for k, c in comps.items()} == before
    assert events(w, "MovementsSuspended")


def test_rebalance_regional_groups_by_region():
    divs = {"P": (1, 6, 0), "N": (2, 6, 0), "S": (2, 6, 0)}
    w, arow, comps = pyramid_world(divs)
    aid = int(w.tables["assocs"].id[arow])
    spec = {"key": "test:rebalance", "origin": "test",
            "divisions": {"P": {"comp": comps["P"], "tier": 1}, "N": {"comp": comps["N"], "tier": 2, "regions": [1]},
                          "S": {"comp": comps["S"], "tier": 2, "regions": [2]}},
            "rebalance": [{"divisions": ["N", "S"], "mode": "region"}]}
    pyramid.assign(w, aid, spec)
    w.meta.setdefault("season_pyramids", {})[f"{aid}:2026"] = spec["key"]
    pyramid.close(w, arow, 2026, orders_of(w, comps))
    cl = w.tables["clubs"]
    for c in members(w, comps["N"]):
        assert int(cl.cols["region"][cl.row(c)]) == 1
    for c in members(w, comps["S"]):
        assert int(cl.cols["region"][cl.row(c)]) == 2


def test_engine_default_is_labelled_and_invents_nothing_for_parallel_divisions():
    w, arow, comps = pyramid_world({"P": (1, 10, 0), "N": (2, 8, 1), "S": (2, 8, 2)})
    aid = int(w.tables["assocs"].id[arow])
    spec = pyramid.default_spec(w, aid)
    assert spec["status"] == "SYNTHETIC" and spec["key"] == pyramid.DEFAULT_KEY
    assert spec["movements"] == []                                     # regional tier: movement unknown, none invented


def test_internal_player_move_keeps_person_id():
    w, _ = generate_world("tiny", seed=3)
    cl, pt = w.tables["clubs"], w.tables["persons"]
    club = int(cl.ids()[cl.col("comp_id") != 0][0])
    b = orgs.add_team(w, club, 2)
    p = int(pt.ids()[pt.col("club_id") == club][0])
    n = pt.n
    orgs.move_player(w, p, b)
    assert pt.n == n and int(pt.cols["club_id"][pt.row(p)]) == b
    other = int(cl.ids()[(cl.col("comp_id") != 0) & (cl.ids() != club)][0])
    with pytest.raises(ValueError):
        orgs.move_player(w, p, other)


# ------------------------------------------------------------------------------------------------ calendar feasibility
def test_long_second_tier_leaves_room_for_its_playoff():
    """Regression: a 24-club second tier (46 rounds) used the window to its end, so the play-off had no slot at all.
    Divisions with play-offs now finish early enough (pyramid.league_windows)."""
    w, arow, comps = pyramid_world({"P": (1, 20, 0), "C": (2, 24, 0)})
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(PLAYOFF, comps))
    pc = w.meta["pyramid_registry"]["test:playoff"]["movements"][2]["comp"]
    season = run_season(w, arow)
    mt = w.tables["matches"]
    po = np.nonzero((mt.col("comp_id") == pc) & (mt.col("season") == season))[0]
    lg = np.isin(mt.col("comp_id"), list(comps.values())) & (mt.col("season") == season)
    assert len(po) == 5 and int(mt.col("day")[po].min()) > int(mt.col("day")[lg].max())
    assert check_competition_consistency(w) == []


def test_league_at_capacity_plus_playoff_is_rejected_explicitly():
    from footballuniverse import schedule
    s = schedule.season_start_day(2026, 8, 0)
    first, last = schedule.season_window(2026, 8, 0, s)
    # capacity on the world's own calendar (FIFA windows + the tournaments it holds for this confederation)
    w0, _ = generate_world("tiny", seed=5)
    Simulation(w0).run_days(1)
    at0 = w0.tables["assocs"]
    conf = int(at0.cols["confed_id"][list(at0.str_cols["code"]).index("ENG")])
    n = schedule.max_double_round_robin(first, last, 8, 1, blocked=runtime(w0).blocker(confeds=[conf]))
    w, arow, comps = pyramid_world({"P": (1, n, 0), "C": (2, 8, 0)})
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(PLAYOFF, comps))
    with pytest.raises(schedule.ScheduleInfeasible):
        Simulation(w).run_days(200)


def test_saturated_calendar_waives_rest_but_never_double_books():
    from footballuniverse import nations
    from footballuniverse.competitions import runtime
    w, _ = generate_world("tiny", seed=1)
    rt = runtime(w)
    a, b = 11, 12
    d0 = w.calendar.today + 30
    for d in range(d0 - 2, d0 + 90):             # a on days = 0 mod 3, b on days = 1 mod 3: no day has rest on both sides
        if d % 3 == 0:
            rt.busy.setdefault(d, set()).add(a)
        elif d % 3 == 1:
            rt.busy.setdefault(d, set()).add(b)
    d = rt.free_day([a, b], d0)
    assert d % 3 == 2 and not nations.is_blackout(d)
    assert w.meta["rest_waivers"] == [[d, [a, b]]]
    assert [e.payload["day"] for e in w.events.pending() if e.type == "MinimumRestWaived"] == [d]
