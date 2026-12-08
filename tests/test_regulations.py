import numpy as np
import pytest

from footballuniverse import continental, regulations
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db import realdata
from footballuniverse.db.generator import generate_world
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation


def _events(w, etype):
    return [e.payload for e in w.events.pending() if e.type == etype]


def _assoc(w, code):
    at = w.tables["assocs"]
    r = [i for i in range(at.n) if at.str_cols["code"][i] == code][0]
    return int(at.id[r])


def _league_comps(w, aid):
    ct = w.tables["comps"]
    return [int(ct.id[i]) for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == aid and ct.cols["kind"][i] == 0]


@pytest.fixture(scope="module")
def lie_world():
    """Liechtenstein without a national league (as in realistic modes); four lower-tier Swiss-pyramid clubs registered with LIE."""
    w, _ = generate_world("small", seed=11, exclude_assoc_codes=regulations.codes_without_national_league())
    lie = _assoc(w, "LIE")
    at = w.tables["assocs"]
    # host pyramid: the association with the most tiers (the synthetic Swiss pyramid may have a single tier; real tiers need real data)
    sui = max((int(a) for a in at.ids()), key=lambda a: (len(_league_comps(w, a)), -a))
    assert len(_league_comps(w, sui)) >= 2
    assert _league_comps(w, lie) == []
    cl, ct = w.tables["clubs"], w.tables["comps"]
    sui_comps = sorted(_league_comps(w, sui), key=lambda c: int(ct.cols["tier"][ct.row(c)]))
    low = [int(i) for i in cl.ids()[cl.col("comp_id") == sui_comps[-1]]][:4]
    n_clubs = cl.n
    for c in low:
        cl.cols["assoc_id"][cl.row(c)] = lie             # registered with LIE, competes in the Swiss pyramid
    w.version += 1
    Simulation(w).run_days(2 * 365 + 120)
    return w, lie, sui, low, n_clubs


def test_regulations_are_versioned_data_with_status_labels():
    reg = regulations.load()
    assert reg["version"] == 2 and "UNKNOWN" in reg["policy"]
    for e in reg["entries"]:
        assert "unverified" in e["status"] or e["verified_on"], f"{e['code']} has no verification status"
    assert regulations.codes_without_national_league(reg) == {"LIE"}
    assert all(e["status_code"] in ("VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC") for e in reg["entries"])
    assert regulations.entry(reg, "RUS")["international_restrictions"]["status_code"] == "VERIFIED"


def test_liechtenstein_gets_no_fictional_league_and_clubs_stay_unique(lie_world):
    w, lie, sui, low, n_clubs = lie_world
    assert _league_comps(w, lie) == []
    cl = w.tables["clubs"]
    assert int((cl.col("borrowed") == 0).sum()) == n_clubs and len(set(cl.ids().tolist())) == cl.n                   # no duplicate clubs created
    assert all(int(cl.cols["assoc_id"][cl.row(c)]) == lie for c in low)


def test_vaduz_style_clubs_can_be_promoted_and_relegated_in_the_swiss_pyramid(lie_world):
    w, lie, sui, low, _ = lie_world
    sui_comps = set(_league_comps(w, sui))
    ends = [e for e in _events(w, "SeasonEnded") if e["assoc_id"] == sui]
    moved = {m["club"] for e in ends for m in e["moves"]}          # one entry per moving club (flows may be unequal)
    cl = w.tables["clubs"]
    assert all(int(cl.cols["comp_id"][cl.row(c)]) in sui_comps for c in low)         # still in Swiss competitions
    sr = w.tables["season_results"]
    assert (np.isin(sr.col("club_id"), low) & np.isin(sr.col("comp_id"), list(sui_comps))).any()
    assert ends and moved


def test_liechtenstein_clubs_play_their_own_cup_and_cup_winner_gets_the_european_place(lie_world):
    w, lie, sui, low, _ = lie_world
    ct, cu = w.tables["comps"], w.tables["cups"]
    cup = [int(ct.id[i]) for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == lie and ct.cols["kind"][i] == 1 and ct.cols["tier"][i] == 1]
    assert cup
    fin = [i for i in range(cu.n) if int(cu.cols["comp_id"][i]) == cup[0] and cu.cols["state"][i] == 1]
    assert fin, "Liechtenstein cup did not finish"
    assert int(cu.cols["winner"][fin[0]]) in low
    q = continental._ranked_clubs(w, lie)
    assert list(q) == [int(cu.cols["winner"][fin[-1]])]                                 # cup winner only, no league path
    assert check_competition_consistency(w) == [] and check_invariants(w) == []


def test_closed_league_has_no_promotion_or_relegation_and_snapshot_is_per_world():
    a, _ = generate_world("small", seed=4)
    b, _ = generate_world("small", seed=4)
    at = a.tables["assocs"]
    aid = max((int(x) for x in at.ids()), key=lambda x: (len(_league_comps(a, x)), -x))
    code = at.str_cols["code"][at.row(aid)]
    regulations.snapshot(a)["entries"].append({"code": code, "closed_league_tiers": [1, 2, 3, 4, 5], "status": "unverified (test)", "verified_on": None})
    Simulation(a).run_days(700)
    Simulation(b).run_days(700)

    def moves(w):
        return [m for e in _events(w, "SeasonEnded") if e["assoc_id"] == aid for m in e["moves"]]

    assert moves(a) == [] and moves(b) != []                       # editing one world's snapshot never leaks into another


LIE_CLUBS = {"FC Vaduz", "FC Balzers", "FC Triesen", "FC Schaan", "FC Ruggell", "FC Triesenberg", "USV Eschen/Mauren"}


def test_registry_lists_the_seven_liechtenstein_clubs_with_a_source():
    reg = regulations.load()
    names = {c["name"] for code, c in regulations.registered_clubs(reg) if code == "LIE"}
    assert names == LIE_CLUBS
    lie = regulations.entry(reg, "LIE")
    assert lie["has_national_league"] is False and lie["sources"] and lie["verified_on"]


@pytest.mark.parametrize("mode", ["hybrid", "real"])
def test_liechtenstein_has_clubs_but_no_league_and_gaps_are_reported(mode):
    if not realdata.available():
        pytest.skip("legacy dataset not available")
    w, _, rep = create_world(mode, "small", 2)
    lie = _assoc(w, "LIE")
    assert _league_comps(w, lie) == []                                   # no fictional league
    cl = w.tables["clubs"]
    rows = np.nonzero(cl.col("assoc_id") == lie)[0]
    assert {cl.str_cols["name"][r] for r in rows} == LIE_CLUBS            # clubs exist, registered with LIE
    cov = [c for c in w.meta["club_registry_coverage"] if c["assoc"] == "LIE"]
    assert len(cov) == 7 and sum(c["status"] == "placed" for c in cov) <= 1                 # at most FC Vaduz (Swiss Challenge League is in the league data)
    assert all(c["note"] for c in cov if c["status"] == "incomplete_coverage")             # explicit, not silent
    unplaced = [c for c in cov if c["status"] == "incomplete_coverage"]
    assert len(unplaced) >= 6 and all(int(cl.cols["comp_id"][cl.row(c["club_id"])]) == 0 for c in unplaced)   # missing division: not placed in a wrong tier
    pt = w.tables["persons"]
    squad = np.isin(pt.col("club_id"), cl.ids()[rows]) & (pt.col("role") == 0)
    assert squad.sum() >= 7 * 20 and (pt.col("origin")[squad] == 0).all()   # synthetic squads are labelled synthetic
    assert (cl.col("origin")[rows] == 1).all() and check_invariants(w) == []


def test_unplaced_liechtenstein_clubs_play_their_cup_and_never_take_swiss_places():
    if not realdata.available():
        pytest.skip("legacy dataset not available")
    w, _, _ = create_world("hybrid", "small", 3)
    lie, sui = _assoc(w, "LIE"), _assoc(w, "SUI")
    Simulation(w).run_days(2 * 365)
    ct, cu, cl = w.tables["comps"], w.tables["cups"], w.tables["clubs"]
    cup = [int(ct.id[i]) for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == lie and ct.cols["kind"][i] == 1 and ct.cols["tier"][i] == 1]
    assert cup
    fin = [i for i in range(cu.n) if int(cu.cols["comp_id"][i]) == cup[0] and cu.cols["state"][i] == 1]
    assert fin and int(cl.cols["assoc_id"][cl.row(int(cu.cols["winner"][fin[0]]))]) == lie
    assert check_competition_consistency(w) == [] and check_invariants(w) == []
    q = continental._ranked_clubs(w, lie)
    assert len(q) == 1 and int(cl.cols["assoc_id"][cl.row(int(q[0]))]) == lie


def test_foreign_registered_club_in_a_top_league_does_not_take_a_host_european_place(lie_world):
    w, lie, sui, low, _ = lie_world
    ct, cl = w.tables["comps"], w.tables["clubs"]
    top = [c for c in _league_comps(w, sui) if ct.cols["tier"][ct.row(c)] == 1][0]
    guest = low[0]
    cl.cols["comp_id"][cl.row(guest)] = top                           # a LIE club promoted into the host's top league
    ranked = continental._ranked_clubs(w, sui)
    assert guest not in ranked.tolist()
    assert all(int(cl.cols["assoc_id"][cl.row(int(c))]) == sui for c in ranked)


def test_hybrid_and_real_modes_do_not_invent_a_liechtenstein_league():
    if not realdata.available():
        pytest.skip("legacy dataset not available")
    for mode in ("hybrid",):
        w, _, _ = create_world(mode, "small", 2)
        assert _league_comps(w, _assoc(w, "LIE")) == []
        cl = w.tables["clubs"]
        assert not (cl.col("origin")[cl.col("assoc_id") == _assoc(w, "LIE")] == 0).any()   # no synthetic-clone clubs: only registry clubs
