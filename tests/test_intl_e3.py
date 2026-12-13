"""International club competitions, stage E3: CONMEBOL and Concacaf on the SAME generic engine as UEFA.

Covered: regulation data (statuses, sources, quotas), fixed quotas, title holders with the 'extra' rule, groups (pots,
association separation, round robin), cross-league phase (Leagues Cup), flows between competitions (Libertadores ->
Sudamericana, regional cups -> Champions Cup), compatible competitions (Recopa + Libertadores) versus exclusive groups
(one place per club), double qualification across allocation stages, rounds straight to penalties, confederation-own club
rankings (never UEFA coefficients outside UEFA), several consecutive editions of three confederations in one world,
save/load mid-qualification and mid-group-stage, determinism, prohibited pairs never drawn, date deviation metric.

Synthetic world (fast, every association present); the real world is covered by the stress test."""
import collections
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import coefficients, intl
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from worldcache import world_after

CONMEBOL = intl.load("intl_conmebol_v1.json")
CONCACAF = intl.load("intl_concacaf_v1.json")
STATUSES = {"VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC"}


def _world(seed=3):
    w, _ = generate_world("small", seed=seed)
    intl.setup(w, confeds=("UEFA", "CONMEBOL", "CONCACAF"))      # stage E3 scope; E4/E5 have their own tests
    return w


@pytest.fixture(scope="module")
def world():
    """Three confederations, July 2026 -> January 2028: CONMEBOL 2027 and Concacaf 2026 complete, UEFA 2026 complete,
    CONMEBOL 2028 allocated (Recopa 2028 drawn)."""
    return world_after(570, seed=3, confeds=("UEFA", "CONMEBOL", "CONCACAF"))


def _ed(w, key):
    return w.meta["intl"]["editions"][key]


def _rows(w, ed, rid):
    reg = intl.regulation(w, ed["confed"])
    return intl.round_matches(w, ed, reg, intl.round_def(reg, rid))


def _direct_counts(reg):
    direct = {r["id"]: [] for r in reg["rounds"]}
    n = 0
    for r in reg["rounds"]:
        for e in r.get("entry", []):
            k = int(e.get("count", 1)) if "assoc" in e else (1 if e.get("title_holder") else 0)
            if "previous_finalists" in e:
                k = len(reg["initial"].get("previous_finalists", {}).get(e["previous_finalists"], []))
            for _ in range(k):
                n += 1
                direct[r["id"]].append(n)
    return direct


# ------------------------------------------------------------------------------------------------------------- data
@pytest.mark.parametrize("reg", [CONMEBOL, CONCACAF], ids=["CONMEBOL", "CONCACAF"])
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
        assert intl.flows(reg, r["id"]) or r.get("final"), f"{r['id']}: no onward flow"
        spec = r["legs"] if r["type"] == "ties" else r["matchdays"]
        assert spec and all(spec)
        st = str(r.get("dates_status", "PARTIAL"))
        assert st.split(":")[0] in STATUSES
    for code, t in reg["initial"].get("title_holders", {}).items():
        assert t["transfermarkt"].isdigit() and t["status"] in STATUSES


def test_conmebol_quotas_and_sizes_follow_the_2026_regulation():
    direct = _direct_counts(CONMEBOL)
    per = collections.Counter()
    for r in CONMEBOL["rounds"]:
        for e in r.get("entry", []):
            if "assoc" in e:
                per[(r["comp"], e["assoc"])] += int(e.get("count", 1))
    assert per[("LIB", "BRA")] == 7 and per[("LIB", "ARG")] == 6
    assert all(per[("LIB", a)] == 4 for a in ("BOL", "CHI", "COL", "ECU", "PAR", "PER", "URU", "VEN"))
    assert sum(v for (c, _), v in per.items() if c == "LIB") + 2 == 47            # + the two title holders
    assert sum(v for (c, _), v in per.items() if c == "SUD") == 44
    size = intl.projected_sizes(CONMEBOL, direct)
    assert size["LIB-Q1"] == 6 and size["LIB-Q2"] == 16 and size["LIB-Q3"] == 8
    assert size["LIB-GS"] == 32 and size["SUD-GS"] == 32                         # 28 + 4 / 12 + 16 + 4 Libertadores Q3 losers
    assert size["LIB-R16"] == 16 and size["SUD-KPO"] == 16 and size["SUD-R16"] == 16 and size["REC-F"] == 2


def test_concacaf_quotas_and_sizes_follow_the_2026_regulation():
    size = intl.projected_sizes(CONCACAF, _direct_counts(CONCACAF))
    assert size["CAC-GS"] == 20 and size["CARIB-GS"] == 10 and size["LC-P1"] == 36
    assert size["LC-QF"] == 8 and size["CAC-QF"] == 8
    assert size["CC-R1"] == 22 and size["CC-R16"] == 16                         # 27 clubs: 5 byes + 11 round-one winners


def test_no_extra_time_only_where_the_regulation_says_so():
    assert intl.round_def(CONMEBOL, "LIB-R16")["extra_time"] is False
    assert intl.round_def(CONMEBOL, "LIB-F").get("extra_time", True) is True
    assert intl.round_def(CONMEBOL, "REC-F").get("extra_time", True) is True
    assert all(r.get("extra_time", True) for r in CONCACAF["rounds"])


# ---------------------------------------------------------------------------------------------------- simulated world
def test_three_confederations_complete_their_editions_and_keep_history(world):
    eds = world.meta["intl"]["editions"]
    for key in ("UEFA:2026", "CONMEBOL:2027", "CONCACAF:2026"):
        assert eds[key]["finished"], key
    h = world.meta["intl"]["history"]
    for key in ("CONMEBOL:LIB", "CONMEBOL:SUD", "CONCACAF:CC", "CONCACAF:CAC", "CONCACAF:CARIB", "CONCACAF:LC", "CONCACAF:SHIELD"):
        assert h[key] and h[key][0][1] and h[key][0][2], key
    assert not check_competition_consistency(world)
    assert not check_invariants(world)


def test_straight_to_penalties_rounds_have_no_extra_time(world):
    mt = world.tables["matches"]
    ed = _ed(world, "CONMEBOL:2027")
    pens = 0
    for rid in ("LIB-Q1", "LIB-Q2", "LIB-Q3", "LIB-R16", "LIB-QF", "LIB-SF", "SUD-Q1", "SUD-KPO", "SUD-R16", "SUD-QF", "SUD-SF"):
        idx = _rows(world, ed, rid)
        assert len(idx)
        assert not mt.col("et")[idx].any(), rid
        pens += int(((mt.col("hpen")[idx] + mt.col("apen")[idx]) > 0).sum())
    assert pens > 0                                    # level ties were decided by penalties without extra time


def test_libertadores_groups_and_flows_to_the_sudamericana(world):
    ed = _ed(world, "CONMEBOL:2027")
    gs = ed["rounds"]["LIB-GS"]
    assert len(gs["groups"]) == 8 and all(3 <= len(g) <= 4 for g in gs["groups"])
    relaxed = any(e.type == "IntlDrawConstraintRelaxed" and e.payload.get("round") == "LIB-GS" for e in world.events.pending())
    code = intl._assoc_of(world, gs["entrants"])
    for g in gs["groups"]:
        assert relaxed or len({code[c] for c in g}) == len(g)              # one club per association unless logged
    mt = world.tables["matches"]
    idx = _rows(world, ed, "LIB-GS")
    pairs = collections.Counter(frozenset((int(mt.cols["home"][i]), int(mt.cols["away"][i]))) for i in idx.tolist())
    for g in gs["groups"]:
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                assert pairs[frozenset((a, b))] == 2                        # double round robin
    st = gs["standing"]
    r16 = ed["rounds"]["LIB-R16"]
    assert set(r16["seeds"]) == {g[0] for g in st} and set(r16["in"]) == {g[1] for g in st if len(g) > 1}
    for t in r16["ties"]:
        assert t["b"] in set(r16["seeds"])                                  # the group winner hosts the second leg
    assert set(ed["rounds"]["SUD-KPO"]["in"]) == {g[2] for g in st if len(g) > 2}
    assert set(ed["rounds"]["LIB-Q3"]["losers"]) <= set(ed["rounds"]["SUD-GS"]["entrants"])


def test_one_place_per_exclusive_group_but_compatible_competitions_allowed(world):
    ed = _ed(world, "CONMEBOL:2028")
    seen = collections.Counter(e["club"] for e in ed["entries"] if e["club"] and not e["round"].startswith("REC"))
    assert seen and max(seen.values()) == 1                               # Libertadores + Sudamericana: one place
    lib27 = world.meta["intl"]["history"]["CONMEBOL:LIB"][0][1]
    sud27 = world.meta["intl"]["history"]["CONMEBOL:SUD"][0][1]
    rec = ed["rounds"]["REC-F"]
    assert set(rec["entrants"]) == {lib27, sud27}                         # Recopa 2028 = the 2027 champions
    th = {e["route"]: e for e in ed["entries"] if e["route"].startswith("title_holder") and e["round"] == "LIB-GS"}
    assert th["title_holder:LIB"]["club"] == lib27 and th["title_holder:SUD"]["club"] == sud27
    assert rec["ties"][0]["b"] == lib27                                   # the Libertadores winner hosts the second leg


def test_concacaf_regional_paths_feed_the_champions_cup_without_double_places(world):
    ed = _ed(world, "CONCACAF:2026")
    h = world.meta["intl"]["history"]
    r16 = ed["rounds"]["CC-R16"]
    for comp in ("CAC", "CARIB", "LC"):
        champ = [x for x in h[f"CONCACAF:{comp}"] if x[0] == 2026][0][1]
        assert champ in r16["in"] or champ in r16["direct"], comp
    cc = ed["rounds"]["CC-R1"]["entrants"] + [c for c in r16["entrants"] if c not in ed["rounds"]["CC-R1"]["winners"]]
    assert len(cc) == len(set(cc))                                        # nobody holds two Champions Cup places
    dec = [e for e in ed["entries"] if e["round"].startswith("CC-")]
    # clubs that came from ANOTHER competition (regional cups, Leagues Cup); round-one winners moving on are not
    flow = set(ed["rounds"]["CC-R1"]["in"]) | (set(r16["in"]) - set(ed["rounds"]["CC-R1"]["winners"]))
    assert flow
    assert not ({e["club"] for e in dec if e["club"]} & flow)             # a club through a regional cup frees its domestic berth
    assert {"summer", "december"} <= set(ed["alloc_done"])


def test_leagues_cup_is_cross_league(world):
    ed = _ed(world, "CONCACAF:2026")
    rd = ed["rounds"]["LC-P1"]
    a, b = (set(x) for x in rd["groups"])
    assert len(a) == len(b) > 0
    mt = world.tables["matches"]
    games = collections.Counter()
    for i in _rows(world, ed, "LC-P1").tolist():
        h, aw = int(mt.cols["home"][i]), int(mt.cols["away"][i])
        assert (h in a) != (aw in a)                                       # never two clubs of the same league
        games[h] += 1; games[aw] += 1
    assert set(games.values()) == {min(3, len(a))}


def test_previous_finalists_give_their_association_an_extra_berth(world):
    ed = _ed(world, "CONCACAF:2026")
    n = collections.Counter(e["assoc"] for e in ed["entries"] if e["round"] == "CAC-GS")
    assert n["CRC"] == 4 and n["GUA"] == 4 and n["SLV"] == 3 and n["BLZ"] == 1


def test_seeding_uses_the_confederation_own_ranking(world):
    ed = _ed(world, "CONMEBOL:2028")
    clubs = [e["club"] for e in ed["entries"] if e["club"]]
    own = coefficients.club_points_ranking(world, "CONMEBOL", 2027, clubs)
    assert {str(c): v for c, v in own.items()} == {k: v for k, v in ed["seed_coef"].items() if int(k) in own}
    lib27 = world.meta["intl"]["history"]["CONMEBOL:LIB"][0][1]
    assert own[lib27] > 0


def test_date_deviation_is_measured_separately_for_official_and_synthetic_dates(world):
    dev = intl.date_deviation(world)
    assert {"UEFA:official", "CONMEBOL:synthetic", "CONCACAF:synthetic"} <= set(dev)
    for k, v in dev.items():
        assert v["matches"] > 0 and 0 <= v["mean_abs_days"] <= v["max_abs"] + 1e-9
        assert v["on_date"] / v["matches"] > 0.95, (k, v)


# ------------------------------------------------------------------------------------------------------ persistence
@pytest.mark.parametrize("days", [40, 222, 300])
def test_save_load_mid_qualification_and_mid_group_stage_resumes_identically(days):
    """40: Concacaf group stages + UEFA qualifying; 222: Libertadores qualifying + Champions Cup round one; 300: Libertadores
    and Sudamericana group stages."""
    w = _world(5)
    Simulation(w).run_days(days)
    tmp = Path(tempfile.mkdtemp(prefix="fu_intl3_"))
    try:
        save_world(w, tmp / "s")
        w2, _ = load_world(tmp / "s")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(40)
        Simulation(w2).run_days(40)
        assert w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_three_confederation_draws_are_deterministic():
    a, b = _world(7), _world(7)
    Simulation(a).run_days(230)
    Simulation(b).run_days(230)
    for key in ("CONMEBOL:2027", "CONCACAF:2026"):
        assert _ed(a, key)["rounds"] == _ed(b, key)["rounds"]
    assert a.state_hash() == b.state_hash()


# ------------------------------------------------------------------------------------------------------------- units
def test_round_robin_schedule():
    for n in (4, 5, 6):
        for double in (False, True):
            mds = intl.round_robin(list(range(n)), double)
            pairs = collections.Counter(frozenset(p) for md in mds for p in md)
            assert len(pairs) == n * (n - 1) // 2 and set(pairs.values()) == {2 if double else 1}
            for md in mds:
                cl = [c for p in md for c in p]
                assert len(cl) == len(set(cl))


@pytest.fixture()
def pairing(monkeypatch):
    """A world for rng and events; clubs 1..n with associations given by the test (``set_codes``)."""
    w, _ = generate_world("small", seed=11)
    intl.setup(w, confeds=("UEFA",))
    codes: dict = {}
    monkeypatch.setattr(intl, "_assoc_of", lambda _w, clubs: {int(c): codes[int(c)] for c in clubs})
    return w, codes


ED = {"confed": "UEFA", "season": 2026}


def test_prohibited_pairs_are_never_drawn_and_an_unavoidable_one_fails_loudly(pairing):
    w, codes = pairing
    codes.update({1: "ARM", 2: "ARM", 3: "ENG", 4: "AZE", 5: "AZE", 6: "ESP"})
    reg = {"prohibited_pairs": [["ARM", "AZE"]]}
    r = {"id": "T", "country_protection": True}
    for _ in range(50):
        pairs, _same = intl._pairs_protected(w, ED, reg, r, [1, 2, 3], [4, 5, 6])
        assert sorted(c for p in pairs for c in p) == [1, 2, 3, 4, 5, 6]
        assert not any({codes[a], codes[b]} == {"ARM", "AZE"} for a, b in pairs)
    relax = [e.payload["relaxed"] for e in w.events.pending() if e.type == "IntlDrawConstraintRelaxed"]
    assert relax                                       # country protection had to give way, and that is logged
    with pytest.raises(intl.DrawFailed):               # only ARM v AZE is possible: the draw fails, it is never played
        intl._pairs_protected(w, ED, reg, r, [1], [4])
    for _ in range(20):
        ties = intl._ties_seeds_vs_rest(w, {**ED, "seed_coef": {}}, reg, {"id": "R", "legs": [["01-01"], ["01-08"]],
                                        "country_protection": False}, {"seeds": [1, 3], "direct": [], "in": [4, 6]})
        assert not intl._prohibited_ties(w, reg, ties)
    bad = {frozenset(("ARM", "AZE"))}
    for _ in range(20):
        groups = intl._assign_groups(w, ED, {}, [[1, 4], [2, 5]], 2, codes, 99, bad)
        assert groups is not None
        for g in groups:
            assert {codes[c] for c in g} != {"ARM", "AZE"}
    assert intl._assign_groups(w, ED, {}, [[1], [4]], 1, codes, 99, bad) is None


def test_country_protection_is_kept_when_a_valid_draw_exists(pairing):
    w, codes = pairing
    codes.update({1: "ENG", 2: "ENG", 3: "ESP", 4: "ESP", 5: "ENG", 6: "ENG", 7: "ESP", 8: "ESP"})
    for _ in range(30):
        pairs, same = intl._pairs_protected(w, ED, {"prohibited_pairs": []}, {"id": "T"}, [1, 2, 3, 4], [5, 6, 7, 8])
        assert same == 0 and len(pairs) == 4 and all(codes[a] != codes[b] for a, b in pairs)
    assert not any(e.type == "IntlDrawConstraintRelaxed" for e in w.events.pending())
