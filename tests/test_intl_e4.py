"""International club competitions, stage E4: AFC, CAF and OFC on the SAME generic engine.

Covered: regulation data (statuses, sources, connected rounds, every association of the confederation accounted for,
non-FIFA members kept and never given invented clubs), AFC zones (West/East league stages, play-offs and groups stay inside
the zone, play-off losers drop to the zone's ACL Two groups, ACL Two preliminary losers to the Challenge League), the
in-quota title-holder rule (and its zone), best runner-up across groups, CAF away goals (no extra time), the CAF Super Cup
fed by the previous edition's winners, the OFC qualifying group feeding the group stage, consecutive editions, one place per
club in an exclusive group, save/load in the middle of an edition, determinism.

Synthetic world (fast); the real world is covered by the stress test."""
import collections
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import coefficients, intl, qualification
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db import refdata
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from worldcache import world_after

AFC = intl.load("intl_afc_v1.json")
CAF = intl.load("intl_caf_v1.json")
OFC = intl.load("intl_ofc_v1.json")
STATUSES = {"VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC", "ESTIMATED"}
E4 = ("AFC", "CAF", "OFC")


def _world(seed=3, confeds=E4):
    w, _ = generate_world("small", seed=seed)
    intl.setup(w, confeds=confeds)
    return w


@pytest.fixture(scope="module")
def world():
    """AFC, CAF and OFC, July 2026 -> October 2028: AFC/CAF 2026 and 2027 and OFC 2027 and 2028 complete."""
    return world_after(830, seed=3, confeds=E4)


def _ed(w, key):
    return w.meta["intl"]["editions"][key]


def _zone(reg, w, club):
    return qualification.zone_of(reg, intl._assoc_of(w, [club])[club])


# ------------------------------------------------------------------------------------------------------------- data
@pytest.mark.parametrize("reg", [AFC, CAF, OFC], ids=["AFC", "CAF", "OFC"])
def test_regulation_data_has_sources_statuses_and_connected_rounds(reg):
    assert reg["sources"] and reg["checked_on"] and reg["access"] == "fixed"
    assert coefficients.ranking_type(reg) == "club_points"                 # never UEFA coefficients outside UEFA
    for k, v in reg["status"].items():
        if not k.endswith("_note"):
            assert v in STATUSES, (k, v)
    ids = {r["id"] for r in reg["rounds"]}
    for r in reg["rounds"]:
        assert r["comp"] in reg["competitions"]
        for _kind, t, _pk, _spec in intl.flows(reg, r["id"]):
            assert t in ids, (r["id"], t)
        assert intl.round_days(reg, r["id"], reg["dates_season"])
    # every association of the confederation is accounted for: a berth, an explicit "no berth" list, or a non-FIFA member
    members = {c for conf, c, _n in refdata.associations_full() if conf == reg["confed"]}
    with_berths = {e["assoc"] for r in reg["rounds"] for e in r.get("entry", []) if "assoc" in e}
    listed = set(reg.get("non_fifa_members", {}))
    for v in reg.get("associations_without_berths", {}).values():
        if isinstance(v, list):
            listed |= set(v)
        elif isinstance(v, dict):
            listed |= {c for x in v.values() if isinstance(x, list) for c in x}
    if reg["confed"] == "AFC":
        assert set(reg["zones"]["W"]) | set(reg["zones"]["E"]) >= members and not set(reg["zones"]["W"]) & set(reg["zones"]["E"])
    assert (with_berths - members) <= set(reg.get("non_fifa_members", {})), "a berth for an unknown association"
    if reg["confed"] != "AFC":          # AFC: associations without a 2026-27 slot are listed by the source as 0 slots
        assert members <= with_berths | listed, members - with_berths - listed


def test_fixed_quotas_match_the_applied_2026_27_access_lists():
    def count(reg, comp):
        n = 0
        for r in reg["rounds"]:
            if r["comp"] == comp:
                n += sum(int(e.get("count", 1)) for e in r.get("entry", []) if "assoc" in e)
        return n
    # Elite 36 = 14 + 14 league + 8 play-off (the holder counts in its association's quota); Two 11 + 13 + 6 preliminary
    # + Elite play-off losers + Challenge League winner; Challenge League 8 group + 18 preliminary + Two preliminary losers
    assert count(AFC, "ACLE") == 36 and count(AFC, "ACL2") == 30 and count(AFC, "ACGL") == 26
    assert count(CAF, "CL") == 61 and count(CAF, "CC") == 56          # incl. Zanzibar (non-FIFA member, berth vacant here)
    assert count(OFC, "OCL") == 11
    assert all(e["assoc"] in AFC["zones"][r["zone"]] for r in AFC["rounds"] for e in r.get("entry", []) if "assoc" in e)


# ------------------------------------------------------------------------------------------------------------- AFC
def test_afc_zones_keep_clubs_in_their_zone_until_the_finals(world):
    w = world
    for season in (2026, 2027):
        ed = _ed(w, f"AFC:{season}")
        assert ed["finished"]
        for r in AFC["rounds"]:
            z = r.get("zone")
            if not z:
                continue
            for c in ed["rounds"][r["id"]]["entrants"]:
                assert _zone(AFC, w, int(c)) == z, (season, r["id"], c)
        lp = ed["rounds"]["ACLE-LPW"]["entrants"] + ed["rounds"]["ACLE-LPE"]["entrants"]
        assert len(lp) == len(set(lp)) and len(lp) >= 24
        # play-off winners join their zone's league stage, losers its ACL Two groups
        for z in ("W", "E"):
            po = ed["rounds"][f"ACLE-PO{z}"]
            assert set(po["winners"]) <= set(ed["rounds"][f"ACLE-LP{z}"]["entrants"]) | set(ed["out"])
            assert set(po["losers"]) <= set(ed["rounds"][f"ACL2-G{z}"]["entrants"])
            assert set(ed["rounds"][f"ACL2-P{z}"]["losers"]) <= set(ed["rounds"][f"ACGL-G{z}"]["entrants"])
        # round of 16 per zone: 1v8, 2v7, 3v6, 4v5 by league-stage record, then centralised neutral single matches
        assert len(ed["rounds"]["ACLE-R16W"]["ties"]) == 4 and len(ed["rounds"]["ACLE-R16E"]["ties"]) == 4
        mt = w.tables["matches"]
        reg = intl.regulation(w, "AFC")
        for rid in ("ACLE-QF", "ACLE-SF", "ACLE-F"):
            rows = intl.round_matches(w, ed, reg, intl.round_def(reg, rid))
            assert len(rows) and (mt.col("neutral")[rows] == 1).all() and (mt.col("legs")[rows] == 1).all()
        # the ACL Two final is West v East
        f = ed["rounds"]["ACL2-F"]["entrants"]
        assert sorted(_zone(AFC, w, int(c)) for c in f) == ["E", "W"]


def test_afc_one_place_per_club_in_the_exclusive_group(world):
    for season in (2026, 2027):
        ed = _ed(world, f"AFC:{season}")
        clubs = [e["club"] for e in ed["entries"] if e["club"]]
        assert len(clubs) == len(set(clubs))
        # a club plays in at most one AFC competition per edition (flows only move it down, never into two at once)
        where = collections.defaultdict(set)
        for r in AFC["rounds"]:
            for c in ed["rounds"][r["id"]]["entrants"]:
                where[int(c)].add(r["comp"])
        for c, comps in where.items():
            assert comps in ({"ACLE"}, {"ACL2"}, {"ACGL"}, {"ACLE", "ACL2"}, {"ACL2", "ACGL"}), (c, comps)


def test_challenge_league_best_runner_up_reaches_the_west_quarter_finals(world):
    ed = _ed(world, "AFC:2026")
    g = ed["rounds"]["ACGL-GW"]
    qf = set(ed["rounds"]["ACGL-QFW"]["entrants"])
    winners = {s[0] for s in g["standing"]}
    seconds = [s[1] for s in g["standing"] if len(s) > 1]
    best = intl._ranked(ed, seconds)[0]
    assert qf == winners | {best} and len(qf) == 4


def test_in_quota_title_holder_takes_its_associations_last_berth_and_plays_in_its_zone():
    w = _world(5, confeds=("AFC",))
    reg = intl.regulation(w, "AFC")
    _, id_of = qualification._code_maps(w)
    cl = w.tables["clubs"]
    berths = collections.Counter(e["assoc"] for r in reg["rounds"] for e in r.get("entry", []) if "assoc" in e
                                 for _ in range(int(e.get("count", 1))))
    lp_e = collections.Counter(e["assoc"] for e in intl.round_def(reg, "ACLE-LPE")["entry"] if "assoc" in e)
    # an East holder low in its own table (an association with more clubs than AFC berths): it enters the EAST league
    # stage and its association keeps the same number of league-stage places in total (its last ACLE berth is withdrawn)
    pick = None
    for code in sorted(lp_e):
        order, _ = qualification.league_order(w, id_of[code], 2025, True)
        if len(order) > berths[code] + 1:
            pick = code, order
            break
    assert pick, "the test world needs one East association with more clubs than berths"
    code, order = pick
    holder = order[-1]
    al = qualification.allocate(w, "AFC", 2026, reg, {"ACLE": {"club": holder, "basis": "test"}}, True)
    lpe = al["direct"]["ACLE-LPE"]
    own = [c for c in lpe if intl._assoc_of(w, [c])[c] == code]
    assert holder in lpe and holder not in al["direct"]["ACLE-LPW"]
    assert len(own) == lp_e[code] == len(set(own))
    assert any(f"counts in {code}'s quota" in e["reason"] for e in al["entries"] if e["club"] == holder)
    total = [e for e in al["entries"] if e["club"] and e["assoc"] == code and intl.round_def(reg, e["round"])["comp"] == "ACLE"]
    assert len(total) == sum(1 for r in reg["rounds"] if r["comp"] == "ACLE" for e in r.get("entry", []) if e.get("assoc") == code)
    # a holder that qualifies through its league anyway takes no extra berth
    order_ksa, _ = qualification.league_order(w, id_of["KSA"], 2025, True)
    top = order_ksa[0]
    al2 = qualification.allocate(w, "AFC", 2026, reg, {"ACLE": {"club": top, "basis": "test"}}, True)
    ksa_lp = [c for c in al2["direct"]["ACLE-LPW"] if intl._assoc_of(w, [c])[c] == "KSA"]
    assert top in ksa_lp and len(ksa_lp) <= 4
    assert not any(e["route"] == "title_holder:ACLE" for e in al2["entries"])
    assert cl.has(int(holder))


# ------------------------------------------------------------------------------------------------------------- CAF
def test_caf_two_legged_ties_use_away_goals_and_never_extra_time(world):
    w = world
    mt = w.tables["matches"]
    comps = {int(c) for c, (conf, _code) in w.meta["intl"]["comp_index"].items() if conf == "CAF"}
    rows = np.nonzero(np.isin(mt.col("comp_id"), list(comps)) & (mt.col("status") == 1))[0]
    assert len(rows) > 300
    assert (mt.col("et")[rows] == 0).all()                           # CAF: no extra time anywhere
    ties = collections.defaultdict(list)
    for r in rows.tolist():
        if int(mt.cols["tie"][r]) and int(mt.cols["legs"][r]) == 2:
            ties[int(mt.cols["tie"][r])].append(r)
    decided_by_away = 0
    for tie, rs in ties.items():
        goals, away, pens = collections.Counter(), collections.Counter(), 0
        for r in rs:
            h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
            goals[h] += int(mt.cols["hg"][r]); goals[a] += int(mt.cols["ag"][r]); away[a] += int(mt.cols["ag"][r])
            pens += int(mt.cols["hpen"][r]) + int(mt.cols["apen"][r])
        if len(rs) == 2 and len(set(goals.values())) == 1:
            c1, c2 = list(goals)
            if away[c1] != away[c2]:
                assert pens == 0, "a tie decided on away goals went to penalties"
                decided_by_away += 1
            else:
                assert pens > 0, "a level tie (also on away goals) without a shoot-out"
    assert decided_by_away > 0


def test_caf_super_cup_is_the_previous_champions_and_the_league_winner_hosts(world):
    w = world
    h = w.meta["intl"]["history"]
    ed = _ed(w, "CAF:2027")
    sc = ed["rounds"]["SC-F"]
    cl26 = [x[1] for x in h["CAF:CL"] if x[0] == 2026][0]
    cc26 = [x[1] for x in h["CAF:CC"] if x[0] == 2026][0]
    assert set(sc["entrants"]) == {cl26, cc26}
    assert sc["ties"][0]["a"] == cl26                                 # hosted by the Champions League winner
    assert [x[0] for x in h["CAF:SC"]] == [2027]                     # 2026: holders unknown in a synthetic world -> no match


def test_caf_title_holder_counts_in_quota_and_non_fifa_members_stay_vacant(world):
    ed = _ed(world, "CAF:2027")
    # the Champions League holder (also the Super Cup entrant, same route): it plays the CL either through its own title-holder
    # berth (CL-R2, counted in its association's quota) or through its league place, annotated, with no extra berth
    holder = [e for e in ed["entries"] if e["route"] == "title_holder:CL" and e["round"] == "SC-F"][0]["club"]
    assert holder
    cl = [e for e in ed["entries"] if e["club"] == holder and intl.round_def(CAF, e["round"])["comp"] == "CL"]
    assert len(cl) == 1
    th = cl
    if cl[0]["route"] == "title_holder:CL":
        assert cl[0]["round"] == "CL-R2"
    else:
        assert "title holder (counts in the quota: no extra berth)" in cl[0]["reason"]
    a = th[0]["assoc"]
    same = [e for e in ed["entries"] if e["club"] and e["assoc"] == a and intl.round_def(CAF, e["round"])["comp"] == "CL"]
    assert len(same) <= 2                                             # at most two clubs per association
    zan = [e for e in ed["entries"] if e["assoc"] == "ZAN"]
    assert len(zan) == 2 and all(not e["club"] and e["basis"] == "UNKNOWN" for e in zan)
    first = _ed(world, "CAF:2026")
    assert all(e["assoc"] not in CAF["associations_without_berths"]["CL"] for e in first["entries"]
               if e["club"] and intl.round_def(CAF, e["round"])["comp"] == "CL")


# ------------------------------------------------------------------------------------------------------------- OFC
def test_ofc_qualifying_winner_joins_the_group_stage_and_title_holder_has_no_berth(world):
    w = world
    for s in (2027, 2028):
        ed = _ed(w, f"OFC:{s}")
        assert ed["finished"]
        q = ed["rounds"]["OCL-Q"]
        assert len(q["standing"]) == 1 and q["standing"][0][0] in ed["rounds"]["OCL-GS"]["entrants"]
        assert sorted(intl._assoc_of(w, q["entrants"]).values()) == ["ASA", "COK", "SAM", "TGA"]
        assert not any(e["route"].startswith("title_holder") for e in ed["entries"])
    assert [x[0] for x in w.meta["intl"]["history"]["OFC:OCL"]] == [2027, 2028]


# ------------------------------------------------------------------------------------------------------- whole world
def test_consecutive_editions_and_clean_checks(world):
    w = world
    h = w.meta["intl"]["history"]
    for key in ("AFC:ACLE", "AFC:ACL2", "AFC:ACGL", "CAF:CL", "CAF:CC"):
        assert [x[0] for x in h[key]] == [2026, 2027], key
    # the next edition's title holders are the simulated winners: a special berth, or its league berth (in-quota rule)
    for comp in ("ACLE", "ACL2", "ACGL"):
        win = h[f"AFC:{comp}"][0][1]
        assert win in [e["club"] for e in _ed(w, "AFC:2027")["entries"]], comp
    assert check_competition_consistency(w) == [] and check_invariants(w) == []
    ev = collections.Counter(e.type for e in w.events.pending())
    assert ev["MinimumRestWaived"] == 0
    dev = intl.date_deviation(w)
    assert {"AFC:official", "CAF:official", "OFC:synthetic"} <= set(dev)


@pytest.mark.parametrize("days", [45, 160])
def test_save_load_mid_edition_resumes_identically(days):
    """45 days: AFC play-offs drawn, CAF first round pending; 160: league stages and CAF groups running."""
    w = _world(7)
    Simulation(w).run_days(days)
    tmp = Path(tempfile.mkdtemp(prefix="fu_e4_"))
    try:
        save_world(w, tmp / "s")
        w2, _v = load_world(tmp / "s")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(30)
        Simulation(w2).run_days(30)
        assert w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_draws_are_deterministic():
    a, b = _world(11), _world(11)
    Simulation(a).run_days(120)
    Simulation(b).run_days(120)
    for key in ("AFC:2026", "CAF:2026"):
        ra, rb = _ed(a, key)["rounds"], _ed(b, key)["rounds"]
        for rid in ra:
            assert ra[rid]["entrants"] == rb[rid]["entrants"] and ra[rid]["ties"] == rb[rid]["ties"], (key, rid)
    assert a.state_hash() == b.state_hash()
