"""International club competitions in the real and hybrid worlds (stages E1-E3): the regulation is attached by world
creation, real title holders are resolved by Transfermarkt id (never by name), every entrant is unique, the calendar keeps
FIFA windows closed and the competitions run to their league phase with consistent state."""
import collections

import numpy as np
import pytest

from footballuniverse import intl, nations
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db import modes
from footballuniverse.invariants import check_invariants
from footballuniverse.sim import Simulation

pytestmark = pytest.mark.skipif("real" not in modes.available_modes(), reason="no real data available")


def _check(w, days):
    Simulation(w).run_days(days)
    ed = w.meta["intl"]["editions"]["UEFA:2026"]
    clubs = [e["club"] for e in ed["entries"] if e["club"]]
    assert len(clubs) == len(set(clubs)) > 150
    for rd in ed["rounds"].values():
        assert len(rd["entrants"]) == len(set(rd["entrants"]))
    lps = [c for k in ("UCL-LP", "UEL-LP", "UECL-LP") for c in ed["rounds"][k]["entrants"]]
    assert len(lps) == len(set(lps)) == 108
    mt = w.tables["matches"]
    comps = np.array([int(c) for c in w.meta["intl"]["comp_index"]])
    rows = np.nonzero(np.isin(mt.col("comp_id"), comps))[0]
    assert len(rows) and not any(nations.in_window(int(d)) for d in mt.col("day")[rows])
    moved = collections.Counter(e.type for e in w.events.pending() if e.type in ("IntlMatchMoved", "MinimumRestWaived"))
    assert moved["MinimumRestWaived"] == 0
    assert check_competition_consistency(w) == [] and check_invariants(w) == []
    return ed


@pytest.fixture(scope="module")
def real():
    w, _cat, rep = modes.create_world("real")
    return w, rep


def test_real_world_attaches_the_regulation_and_resolves_title_holders(real):
    w, rep = real
    assert set(rep["international"]) == set(intl.CONFED_DATA) == {"UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC", "FIFA"}
    assert set(rep["international"]["UEFA"]["title_holders"]) == {"UCL", "UEL", "UECL"}
    assert set(rep["international"]["CONMEBOL"]["title_holders"]) == {"LIB", "SUD", "REC"}
    assert set(rep["international"]["AFC"]["title_holders"]) == {"ACLE", "ACL2", "ACGL"}
    assert set(rep["international"]["CAF"]["title_holders"]) == {"CL", "CC"}
    # the global body's real champions before the world: resolved by Transfermarkt id or UNKNOWN (never by name)
    known = w.meta["intl"]["confeds"]["FIFA"]["known_champions"]
    assert set(known) == set(intl.load("intl_fifa_v1.json")["initial"]["champions"])
    for k, v in known.items():
        assert v["club"] == 0 and v["basis"] == "UNKNOWN" or "Transfermarkt id" in v["basis"], (k, v)
    for confed, r in rep["international"].items():
        for code, t in r["title_holders"].items():
            assert t["club"] == 0 and t["basis"] == "UNKNOWN" or "Transfermarkt id" in t["basis"], (confed, code, t)
    ct = w.tables["comps"]
    names = {ct.str_cols["name"][ct.row(int(c))] for c in w.meta["intl"]["comp_index"]}
    expected = {c["name"] for f in intl.CONFED_DATA.values() for c in intl.load(f)["competitions"].values()}
    assert names == expected and "UEFA Champions League" in names and "CONMEBOL Libertadores" in names


def test_real_world_runs_qualifying_into_three_full_league_phases(real):
    w, _ = real
    ed = _check(w, 150)
    eng = [e for e in ed["entries"] if e["assoc"] == "ENG" and e["club"]]
    assert len(eng) >= 7 and all("estimated_initial" in e["basis"] or e["route"] in ("eps",) or e["route"].startswith("title_holder")
                                 for e in eng)


def test_hybrid_world_mixes_real_and_synthetic_associations():
    w, _cat, rep = modes.create_world("hybrid", seed=4)
    assert "international" in rep
    _check(w, 150)
