"""International club competitions, stage E5: the global body (FIFA Intercontinental Cup every year, Club World Cup every
four years) on the same generic engine, fed by the six confederations' SIMULATED champions.

Covered: data (statuses, cycle, quotas), qualification from actual simulated results (each entrant is the winner the world
produced; nothing invented: a winner neither simulated nor listed as a real pre-world result leaves the berth vacant,
UNKNOWN), the OFC fallback labelled as an approximation, the Club World Cup only in its cycle year with champions + ranking
pathway and at most two clubs per association (champions exempt), the host berth vacant while undecided, interaction with
the calendars (no match in a FIFA window, no club booked twice, rest days), history across editions, save/load in the
middle of the Club World Cup, real pre-world champions resolved by Transfermarkt id only.

Synthetic world, six confederations + FIFA, July 2026 -> mid-July 2029."""
import collections
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import intl, nations, qualification
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

FIFA = intl.load("intl_fifa_v1.json")
STATUSES = {"VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC", "ESTIMATED"}


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("small", seed=3)
    intl.setup(w)
    Simulation(w).run_days(1103)                  # -> 2029-07-08: Club World Cup semi-finals pending
    return w


def _ed(w, key):
    return w.meta["intl"]["editions"][key]


def test_global_body_data():
    assert FIFA["access"] == "global" and FIFA["sources"]
    for k, v in FIFA["status"].items():
        if not k.endswith("_note"):
            assert v in STATUSES, (k, v)
    gs = intl.round_def(FIFA, "CWC-GS")
    quotas = {e["label"]: e["quota"] for e in gs["entry"] if "quota" in e}
    assert quotas == {"UEFA": 12, "CONMEBOL": 6, "AFC": 4, "CAF": 4, "Concacaf": 4, "OFC": 1}
    assert sum(quotas.values()) + sum(1 for e in gs["entry"] if e.get("host")) == 32
    assert all(r.get("cycle") == [4, 1] for r in FIFA["rounds"] if r["comp"] == "CWC")
    assert intl.active(gs, 2029) and not intl.active(gs, 2028) and intl.active(gs, 2033)
    assert all(c.get("league_avoid") is False for c in FIFA["competitions"].values())


def test_intercontinental_cup_entrants_are_the_simulated_champions(world):
    w = world
    h = w.meta["intl"]["history"]
    win = lambda key, s: next(x[1] for x in h[key] if x[0] == s)          # noqa: E731
    for y in (2027, 2028):
        ed = _ed(w, f"FIFA:{y}")
        assert ed["finished"]
        rd = ed["rounds"]
        assert set(rd["ICC-R1"]["entrants"]) == {win("CAF:CL", y - 1), win("OFC:OCL", y)}
        assert win("AFC:ACLE", y - 1) in rd["ICC-R2"]["entrants"] and set(rd["ICC-R1"]["winners"]) <= set(rd["ICC-R2"]["entrants"])
        assert set(rd["ICC-DA"]["entrants"]) == {win("CONMEBOL:LIB", y), win("CONCACAF:CC", y - 1)}
        assert set(rd["ICC-CH"]["entrants"]) == set(rd["ICC-R2"]["winners"]) | set(rd["ICC-DA"]["winners"])
        assert set(rd["ICC-F"]["entrants"]) == {win("UEFA:UCL", y - 1)} | set(rd["ICC-CH"]["winners"])
        ofc = [e for e in ed["entries"] if e["round"] == "ICC-R1" and e["club"] == win("OFC:OCL", y)][0]
        assert ofc["basis"].startswith("APPROXIMATION") and ofc["route"] == "champion:OFC:OCL"
    assert [x[0] for x in h["FIFA:ICC"]] == [2027, 2028]
    # the ICC matches never fall in a FIFA window; the CWC rounds are inactive outside 2029
    assert all(_ed(w, f"FIFA:{y}")["rounds"]["CWC-GS"].get("inactive") for y in (2026, 2027, 2028))


def test_unknown_champions_are_never_invented(world):
    """The 2026 Intercontinental Cup needs real 2025-26 champions: listed by Transfermarkt id, not resolvable in a
    synthetic world -> every berth vacant, labelled; no match, no winner."""
    ed = _ed(world, "FIFA:2026")
    icc = [e for e in ed["entries"] if e["round"].startswith("ICC")]
    assert icc and all(e["club"] == 0 for e in icc)
    assert all("not resolvable" in e["basis"] or e["basis"].startswith(("UNKNOWN", "APPROXIMATION")) for e in icc)
    assert not any(x[0] == 2026 for x in world.meta["intl"]["history"].get("FIFA:ICC", []))
    club, basis = qualification.champion(world, "UEFA:UCL", 2031)
    assert club == 0 and basis.startswith("UNKNOWN")


def test_club_world_cup_2029_field(world):
    w = world
    ed = _ed(w, "FIFA:2029")
    h = w.meta["intl"]["history"]
    gs = ed["rounds"]["CWC-GS"]
    clubs = [e["club"] for e in ed["entries"] if e["club"] and e["round"] == "CWC-GS"]
    assert len(clubs) == len(set(clubs)) == len(gs["entrants"]) == 31            # host berth vacant
    host = [e for e in ed["entries"] if e["route"] == "host"]
    assert len(host) == 1 and host[0]["club"] == 0 and host[0]["basis"] == "UNKNOWN"
    by_conf = collections.Counter(e["route"].split(":")[1] for e in ed["entries"] if e["club"] and e["round"] == "CWC-GS")
    assert by_conf == {"UEFA": 12, "CONMEBOL": 6, "AFC": 4, "CAF": 4, "CONCACAF": 4, "OFC": 1}
    # every simulated champion of the window is in (one berth for a club winning twice)
    for key, (a, b) in {"UEFA:UCL": (2024, 2027), "CONMEBOL:LIB": (2025, 2028), "AFC:ACLE": (2024, 2027), "CAF:CL": (2024, 2027),
                        "CONCACAF:CC": (2024, 2027)}.items():
        for s, win, *_ in h[key]:
            if a <= s <= b:
                assert win in clubs, (key, s)
    # at most two clubs per association, champions exempt
    champ = {e["club"] for e in ed["entries"] if e["club"] and e["route"].startswith("champion:")}
    others = collections.Counter(e["assoc"] for e in ed["entries"] if e["club"] and e["round"] == "CWC-GS" and e["club"] not in champ)
    champs = collections.Counter(e["assoc"] for e in ed["entries"] if e["club"] in champ)
    for a, n in others.items():
        assert n <= max(0, 2 - champs[a]), (a, n, champs[a])
    ranked = [e for e in ed["entries"] if e["route"].startswith("ranking:")]
    assert ranked and all(e["basis"].startswith("ESTIMATED ranking pathway") for e in ranked)
    # format: 8 groups (one of three), round of 16 from the group places, neutral venues, June-July 2029
    assert sorted(len(g) for g in gs["groups"]) == [3] + [4] * 7
    assert len(ed["rounds"]["CWC-R16"]["ties"]) == 8
    mt = w.tables["matches"]
    reg = intl.regulation(w, "FIFA")
    rows = np.concatenate([intl.round_matches(w, ed, reg, intl.round_def(reg, r)) for r in ("CWC-GS", "CWC-R16", "CWC-QF")])
    assert len(rows) == 7 * 6 + 3 + 8 + 4 and (mt.col("neutral")[rows] == 1).all()
    assert not any(nations.in_window(int(d)) for d in mt.col("day")[rows])


def test_calendar_interaction_and_clean_checks(world):
    w = world
    mt = w.tables["matches"]
    comps = [int(c) for c, (conf, _x) in w.meta["intl"]["comp_index"].items() if conf == "FIFA"]
    rows = np.nonzero(np.isin(mt.col("comp_id"), comps))[0]
    assert len(rows) > 40
    assert not any(nations.in_window(int(d)) for d in mt.col("day")[rows])
    assert check_competition_consistency(w) == [] and check_invariants(w) == []
    ev = collections.Counter(e.type for e in w.events.pending())
    assert ev["MinimumRestWaived"] == 0
    dev = intl.date_deviation(w)
    assert dev["FIFA:synthetic"]["max_abs"] <= 14


def test_save_load_in_the_middle_of_the_club_world_cup(world):
    w = world
    ed = _ed(w, "FIFA:2029")
    assert ed["rounds"]["CWC-QF"]["state"] == intl.DONE and ed["rounds"]["CWC-F"]["state"] != intl.DONE
    tmp = Path(tempfile.mkdtemp(prefix="fu_e5_"))
    try:
        save_world(w, tmp / "s")
        w2, _v = load_world(tmp / "s")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(8)
        Simulation(w2).run_days(8)
        assert w2.state_hash() == w.state_hash()
        assert [x[0] for x in w.meta["intl"]["history"]["FIFA:CWC"]] == [2029]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_champion_lookup_prefers_simulated_then_real_data(world):
    w = world
    st = w.meta["intl"]
    s, win, *_ = st["history"]["UEFA:UCL"][0]
    assert qualification.champion(w, "UEFA:UCL", s) == (win, f"simulated: won the UEFA:UCL final of edition {s}")
    st["confeds"]["FIFA"].setdefault("known_champions", {})["UEFA:UCL:2019"] = {"club": int(win), "basis": "PARTIAL: test entry"}
    try:
        assert qualification.champion(w, "UEFA:UCL", 2019) == (win, "PARTIAL: test entry")
    finally:
        del st["confeds"]["FIFA"]["known_champions"]["UEFA:UCL:2019"]
