import numpy as np
import pytest

from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse import regulations
from footballuniverse.db import realdata
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

pytestmark = pytest.mark.skipif(not realdata.available(), reason="legacy dataset not present")


@pytest.fixture(scope="module")
def legacy():
    return realdata.load_legacy()


def test_legacy_merge_is_deduplicated_and_without_fillers(legacy):
    ids = [p.tm_id for p in legacy.players]
    assert len(ids) == len(set(ids)) > 20000
    assert legacy.report["fillers_skipped"] > 0                      # synthetic fillers never imported
    assert legacy.report["raw_rows"] > legacy.report["raw_unique_players"]   # raw cache contains repeats; they are not summed
    assert legacy.report["unique_players"] == len(ids)


def test_estimates_are_monotonic_and_bounded():
    a = [realdata.estimate_ability(v, 26, 70) for v in (1e5, 1e6, 1e7, 1e8)]
    assert a == sorted(a) and 15 <= a[0] and a[-1] <= 190
    assert realdata.estimate_potential(100, 18) > realdata.estimate_potential(100, 32) == 100


@pytest.fixture(scope="module")
def real_world():
    return create_world("real", seed=9)


def test_real_catalog_is_consistent_and_labelled(real_world):
    w, cat, rep = real_world
    assert cat.integrity_check() == []
    assert rep["persons_real"] > 20000 and rep["import"]["leagues"] >= 50
    origins = {r[0] for r in cat.conn.execute("SELECT DISTINCT origin FROM persons") if not r[0].startswith("wikipedia:")}
    # real players (TM snapshot; Wikipedia squads = origin "wikipedia:<revision id>") + labelled synthetic parts only:
    # managers, squad top-ups for incomplete scraped squads, registry-club squads, squads of clubs without real squad data
    assert origins == {realdata.SOURCE, "synthetic:manager", "synthetic:squad-topup", "synthetic:registry-squad", "synthetic:openfootball-club-squad", "synthetic:wikidata-club-squad"}
    n_wp = cat.scalar("SELECT COUNT(*) FROM persons WHERE origin LIKE 'wikipedia:%'")
    assert cat.scalar("SELECT COUNT(*) FROM external_refs WHERE provider='transfermarkt' AND entity_type='person'") == rep["persons_real"] - n_wp
    assert cat.scalar("SELECT COUNT(*) FROM citizenships") > rep["persons_real"] * 0.9
    ab = w.tables["persons"].col("ability")
    assert ab.min() >= 10 and ab.max() <= 200


def test_real_clubs_are_in_the_simulation_with_valid_squads(real_world):
    w, cat, rep = real_world
    cl, pt = w.tables["clubs"], w.tables["persons"]
    n_reg = sum(1 for c in rep["club_registry_coverage"] if c["status"] != "present_in_data")   # registry clubs absent from the dataset (Liechtenstein)
    # seasons already under way at world start need their youth sides at once: the engine opens those, everything else is imported
    imported = cl.col("founded_day") < w.calendar.today - 365
    assert (cl.col("origin") == 1).all() and int(imported.sum()) == rep["import"]["clubs"] + n_reg + (rep["openfootball"]["clubs"] if rep.get("openfootball") else 0) + (rep["wikidata"]["clubs"] if rep.get("wikidata") else 0)
    assert set(cl.col("team_type")[~imported].tolist()) <= {5} and cl.n > int(imported.sum())          # 5 = U19
    sim = Simulation(w)
    sim.run_days(380)
    assert check_invariants(w) == [] and check_competition_consistency(w) == []
    mt = w.tables["matches"]
    assert int((mt.col("status") == 1).sum()) > 5000


def test_hybrid_has_all_associations_and_no_synthetic_clone_of_a_real_club():
    w, cat, rep = create_world("hybrid", "small", seed=9)
    cl = w.tables["clubs"]
    # every association has clubs; Liechtenstein's come from the club registry (it has no league, not no clubs)
    assert len(set(cl.col("assoc_id").tolist())) == 211
    real = {(a, n) for a, n, o in zip(cl.col("assoc_id").tolist(), cl.str_cols["name"], cl.col("origin").tolist()) if o == 1}
    syn = {(a, n) for a, n, o in zip(cl.col("assoc_id").tolist(), cl.str_cols["name"], cl.col("origin").tolist()) if o == 0}
    assert not (real & syn)
    # real countries are not padded with synthetic clubs; the exception is an association whose only real clubs play in a
    # FOREIGN pyramid (cross-pyramid registration: Canadian/NZ clubs in MLS/A-League) - its domestic league is still synthetic
    from footballuniverse import regulations
    at = w.tables["assocs"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    foreign_only = {a for a in {a for a, _ in real} if code[a] in {x[0] for x in regulations.registered_cross_pyramid(regulations.load())}}
    assert ({a for a, _ in real} & {a for a, _ in syn}) <= foreign_only
    assert cat.integrity_check() == []


def test_real_world_save_reload_equals_continuous(tmp_path):
    a, _, _ = create_world("real", seed=5)
    Simulation(a).run_days(300)
    b, _, _ = create_world("real", seed=5)
    Simulation(b).run_days(120)
    save_world(b, tmp_path / "w")
    b2, _ = load_world(tmp_path / "w")
    Simulation(b2).run_days(180)
    assert b2.state_hash() == a.state_hash()


def test_individual_profiles_upgrade_birth_dates_and_add_second_citizenships():
    from footballuniverse.db.realdata import load_legacy
    leg = load_legacy()
    pr = leg.report["profiles"]
    if not pr["files"]:
        pytest.skip("no tmapi_alpha profiles")
    assert pr["matched"] == pr["files"] and pr["unmatched_ids"] == 0
    assert pr["birth_upgraded"] > 10000 and pr["second_nationality_added"] > 2000
    w, cat, rep = create_world("real", "small", seed=2)
    assert w.tables["citizen"].n >= pr["second_nationality_added"] * 0.8      # unresolved/duplicate ones may drop
    tm = {int(r[0]) for r in cat.conn.execute("SELECT internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='person'")}
    pt = w.tables["persons"]
    est = (pt.col("origin") == 2) & np.isin(pt.ids(), np.array(sorted(tm), dtype=np.int64))
    assert est.sum() < 1000                # among TM players estimated birth dates are now the exception (Wikipedia red links are counted apart)


def test_market_values_and_contracts_are_real_provider_data_not_legacy_engine_output():
    """The legacy generator rewrote market values (median 2.5x) and filled random contract years: they must not be imported as real."""
    if not realdata.available():
        pytest.skip("legacy dataset not available")
    leg = realdata.load_legacy()
    a = leg.report["provenance_audit"]
    assert a["market_value_real"] + a["market_value_unknown"] == a["players"] == len(leg.players)
    assert a["market_value_real"] > 0.8 * a["players"] and a["contract_real"] > 0.7 * a["players"]
    assert "wage" in " ".join(a["computed_by_legacy_engine_not_real"])
    assert all(p.mv_source for p in leg.players if p.market_value) and all(not p.mv_source for p in leg.players if not p.market_value)
    assert all(p.contract_source for p in leg.players if p.contract_end)          # never a random legacy year
    assert any(p.mv_computed and p.mv_computed != p.market_value for p in leg.players)   # the computed value is kept for audit only


def test_legacy_detailed_position_codes_map_to_the_four_groups():
    # the legacy engine stores CB / DM / ST ...; unmapped they reached the world as "no position" (19,747 real players, 2026-12-04)
    for code, group in (("CB", "DEF"), ("RB", "DEF"), ("DM", "MID"), ("CAM", "MID"), ("LM", "MID"), ("ST", "FWD"), ("LW", "FWD"), ("GK", "GK")):
        p = realdata._merge("1", {"name": "X", "position": code}, None, "club")
        assert p.position == group and p.position_detail == code
    assert realdata._merge("2", None, {"name": "Y", "position": "Centre-Back"}, "club").position == "DEF"
