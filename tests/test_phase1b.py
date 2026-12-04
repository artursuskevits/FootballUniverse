import json
from pathlib import Path

import numpy as np
import pytest

from footballuniverse.calendar import ymd_to_day
from footballuniverse.db import refdata
from footballuniverse.db.attributes import SeasonLine, estimate
from footballuniverse.db.catalog import Catalog
from footballuniverse.db.generator import generate_world
from footballuniverse.db.importers import (PackError, import_custom_pack, import_legacy_generated, insert_reference)
from footballuniverse.db.loader import world_from_catalog
from footballuniverse.db.matching import link_provider_ids, match_person
from footballuniverse.db.providers import (CapabilityUnavailable, FixtureTransport, NetworkDisabled, NetworkTransport,
                                           SofascoreProvider, TransfermarktProvider)
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, new_world, save_world
from footballuniverse.sim import Simulation

LEGACY = Path(r"C:\Users\DESKTOP 4\source\repos\FootballGame\data\generated")


def test_reference_counts_and_uniqueness():
    refdata.assert_reference_complete()
    a = refdata.associations()
    assert len(a) == 211
    assert {c for c, _, _ in a} == {c for c, _ in refdata.CONFEDERATIONS}
    codes = {c for _, c, _ in refdata.associations_full()}
    assert "NCL" in codes and ("OFC", "NCL", "New Caledonia") in refdata.associations_full()
    assert len({refdata.slug(n) for _, n, _ in a}) == 211


@pytest.mark.parametrize("scale", ["tiny", "small"])
def test_generator_covers_all_and_is_consistent(scale):
    w, cat = generate_world(scale, seed=3)
    c = cat.counts()
    assert c["confederations"] == 6 and c["associations"] == 211
    assert cat.integrity_check() == []
    assert check_invariants(w) == []
    # every association has a league with at least two clubs
    rows = cat.conn.execute("SELECT a.id FROM associations a WHERE (SELECT COUNT(*) FROM clubs WHERE assoc_id=a.id)<2").fetchall()
    assert rows == []
    kinds = {r[0] for r in cat.conn.execute("SELECT DISTINCT kind FROM competitions")}
    assert kinds == {"league", "cup", "continental", "international"}
    # all six confederations own a continental competition
    assert cat.scalar("SELECT COUNT(DISTINCT confed_id) FROM competitions WHERE kind='continental'") == 6
    # catalog and world share ids
    ids_cat = {r[0] for r in cat.conn.execute("SELECT id FROM persons")}
    assert ids_cat == set(w.tables["persons"].ids().tolist())


def test_generator_is_deterministic_and_seed_sensitive():
    a, _ = generate_world("tiny", seed=5)
    b, _ = generate_world("tiny", seed=5)
    c, _ = generate_world("tiny", seed=6)
    assert a.state_hash() == b.state_hash() != c.state_hash()


def test_generated_world_runs_saves_and_reloads(tmp_path):
    w, _ = generate_world("tiny", seed=2)
    Simulation(w).run_days(400)
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == w.state_hash()
    assert check_invariants(w2) == []


def test_generator_rejects_too_few_clubs():
    with pytest.raises(ValueError):
        generate_world("tiny", total_clubs=100)


def test_integrity_check_detects_problems():
    w, cat = generate_world("tiny", seed=1)
    cat.conn.execute("INSERT INTO clubs VALUES (?,?,?,?,?,?)", (999999999999, 123456, None, "Ghost", 1, "x"))
    cat.conn.execute("INSERT INTO external_refs VALUES ('sofascore','person','1',424242,'x',1.0)")
    cat.conn.commit()
    probs = " ".join(cat.integrity_check())
    assert "unknown association" in probs and "missing entity" in probs


# ---------------------------------------------------------------- providers
SOFA_FIXTURES = {
    "config/default-unique-tournaments/EN/football": {"uniqueTournaments": [
        {"id": 17, "name": "Premier League", "category": {"id": 1, "name": "England", "slug": "england"}}]},
    "unique-tournament/17/seasons": {"seasons": [{"id": 61627, "name": "Premier League 25/26", "year": "25/26"}]},
    "unique-tournament/17/season/61627/standings/total": {"standings": [{"rows": [
        {"team": {"id": 42, "name": "Arsenal"}, "matches": 38, "wins": 25, "draws": 8, "losses": 5,
         "scoresFor": 70, "scoresAgainst": 30, "points": 83}]}]},
    "unique-tournament/17/season/61627/rounds": {"rounds": [{"round": 1}]},
    "unique-tournament/17/season/61627/events/round/1": {"events": [
        {"id": 9, "startTimestamp": 1, "status": {"code": 100}, "homeTeam": {"id": 42}, "awayTeam": {"id": 43},
         "homeScore": {"current": 2}, "awayScore": {"current": 1}},
        {"id": 10, "status": {"code": 0}, "homeTeam": {"id": 1}, "awayTeam": {"id": 2}}]},
}


def test_sofascore_adapter_offline():
    p = SofascoreProvider(FixtureTransport(SOFA_FIXTURES))
    comps = p.competitions()
    assert comps[0].refs[0].external_id == "17" and comps[0].provenance.source == "sofascore"
    assert p.seasons("17")[0]["season_ref"] == "61627"
    assert p.standings("17", "61627")[0]["points"] == 83
    res = p.results("17", "61627")
    assert len(res) == 1 and res[0]["home_goals"] == 2            # unfinished match ignored


def test_unverified_capabilities_are_refused_not_guessed():
    p = SofascoreProvider(FixtureTransport({}))
    for fn in (lambda: p.squad("1"), lambda: p.player("1"), lambda: p.season_stats("17", "1")):
        with pytest.raises(CapabilityUnavailable):
            fn()


def test_network_is_disabled_by_default():
    with pytest.raises(NetworkDisabled):
        SofascoreProvider(NetworkTransport(enabled=True, tos_acknowledged=True)).competitions()


def test_transfermarkt_adapter_offline():
    fx = {"player_7": {"data": {"id": "7", "name": "A B", "lifeDates": {"dateOfBirth": "2002-11-01"},
                                "nationalityDetails": {"nationalities": {"nationalityId": 216}}}},
          "club_5_squad": {"data": {"squad": [{"playerId": "7"}, {"playerId": "8"}]}}}
    p = TransfermarktProvider(FixtureTransport(fx), nationality_resolver=lambda n: "serbia" if n == 216 else "")
    rec = p.player("7")
    assert rec.birth_day == ymd_to_day(2002, 11, 1) and rec.nation_code == "serbia"
    assert rec.refs[0].provider == "transfermarkt" and "birth_day" in rec.field_provenance
    assert p.squad("5") == ["7", "8"]
    with pytest.raises(CapabilityUnavailable):
        p.competitions()


# ---------------------------------------------------------------- matching
def _cat_with_players():
    w, cat = generate_world("tiny", seed=1)
    r = cat.conn.execute("SELECT id, name, birth_day, nation_assoc_id FROM persons WHERE role='player' LIMIT 1").fetchone()
    return w, cat, r


def test_match_by_exact_key_and_two_providers_share_internal_id():
    w, cat, (pid, name, birth, nation) = _cat_with_players()
    r1 = match_person(cat, "transfermarkt", "tm1", name, birth, nation)
    assert r1.status == "created-link" and r1.internal_id == pid
    link_provider_ids(cat, "person", pid, "sofascore", "sf9", "manual")
    assert cat.resolve_ref("sofascore", "person", "sf9") == pid
    r2 = match_person(cat, "transfermarkt", "tm1", "anything", 0, None)
    assert r2.status == "linked" and r2.internal_id == pid
    with pytest.raises(ValueError):
        link_provider_ids(cat, "person", pid + 1, "sofascore", "sf9")


def test_never_merge_by_name_only():
    w, cat, (pid, name, birth, nation) = _cat_with_players()
    r = match_person(cat, "sofascore", "x", name, 0, None)                  # birth unknown, nation unknown
    assert r.internal_id is None and r.status in ("none", "candidates")
    assert cat.resolve_ref("sofascore", "person", "x") is None
    r = match_person(cat, "sofascore", "y", name, birth + 1, nation)       # different birth date
    assert r.internal_id is None and cat.resolve_ref("sofascore", "person", "y") is None
    r = match_person(cat, "sofascore", "z", name, birth, nation + 1)       # different nation
    assert r.internal_id is None


def test_existing_provider_id_blocks_second_candidate_link():
    w, cat, (pid, name, birth, nation) = _cat_with_players()
    cat.insert_refs([("transfermarkt", "person", "other", pid, "provider-id", 1.0)])
    r = match_person(cat, "transfermarkt", "newid", name, birth, nation)
    assert r.status != "created-link"        # that person already has a different TM id: a different real person


# ---------------------------------------------------------------- attributes
def test_attribute_estimates_follow_requirements():
    star = [SeasonLine(3000, 20, 8, 7.4, 90)]
    same_weak = [SeasonLine(3000, 20, 8, 7.4, 30)]
    few = [SeasonLine(180, 2, 1, 7.4, 90)]
    none = []
    a, b, c, d = (estimate(x, "FWD", 25) for x in (star, same_weak, few, none))
    assert a.overall > b.overall                      # competition strength matters
    assert a.reliability > c.reliability > d.reliability == 0.0
    assert abs(c.overall - estimate([], "FWD", 25).overall) < abs(a.overall - estimate([], "FWD", 25).overall) + 3
    for e in (a, b, c, d):
        assert 1 <= e.overall <= 20 and 1 <= e.attack <= 20
    assert estimate(star, "FWD", 17).overall < estimate(star, "FWD", 25).overall   # age prior
    assert estimate(star, "GK", 25).attack <= estimate(star, "FWD", 25).attack


def test_attribute_multiple_clubs_same_season_weighted_by_minutes():
    lines = [SeasonLine(1500, 3, 2, 6.9, 80, "A"), SeasonLine(1500, 10, 4, 7.2, 40, "B")]
    e = estimate(lines, "MID", 24)
    assert 1 <= e.overall <= 20 and e.reliability > 0.6


# ---------------------------------------------------------------- legacy + custom packs
@pytest.mark.skipif(not LEGACY.exists(), reason="legacy data not on this machine (git-ignored)")
def test_legacy_import_and_world_from_catalog():
    w = new_world(1, ymd_to_day(2026, 7, 1))
    cat = Catalog(":memory:")
    insert_reference(w, cat)
    rep = import_legacy_generated(w, cat, LEGACY)
    assert rep.added["clubs"] > 500 and rep.added["persons"] > 10_000
    assert cat.integrity_check() == []
    assert cat.scalar("SELECT COUNT(*) FROM external_refs WHERE provider='transfermarkt'") > 10_000
    assert cat.scalar("SELECT COUNT(*) FROM provenance WHERE source='legacy:transfermarkt-derived' AND license='unverified'") > 0
    w2 = world_from_catalog(cat, seed=1)
    assert check_invariants(w2) == []
    Simulation(w2).run_days(100)
    assert check_invariants(w2) == []


PACK = {"pack": {"name": "mini", "version": "1", "license": "CC0"},
        "clubs": [{"association": "Norway", "name": "Fjord FC", "reputation": 55}],
        "players": [{"name": "Ola Nord", "birth": "2001-05-04", "nation": "Norway", "association": "Norway",
                     "club": "Fjord FC", "position": "MID"}]}


def test_custom_pack_import_and_world():
    w = new_world(1, ymd_to_day(2026, 7, 1))
    cat = Catalog(":memory:")
    insert_reference(w, cat)
    rep = import_custom_pack(w, cat, PACK)
    assert rep.added["persons"] == 1 and cat.integrity_check() == []
    assert cat.scalar("SELECT COUNT(*) FROM provenance WHERE source='custom:mini' AND license='CC0'") == 2
    w2 = world_from_catalog(cat)
    assert w2.tables["persons"].n == 1 and check_invariants(w2) == []


def test_custom_pack_is_all_or_nothing():
    w = new_world(1, ymd_to_day(2026, 7, 1))
    cat = Catalog(":memory:")
    insert_reference(w, cat)
    bad = json.loads(json.dumps(PACK))
    bad["players"].append({"name": "X", "birth": "2001-13-40", "nation": "Atlantis", "association": "Norway", "club": "Nope"})
    with pytest.raises(PackError):
        import_custom_pack(w, cat, bad)
    assert cat.counts()["clubs"] == 0 and cat.counts()["persons"] == 0


def test_catalog_version_guard(tmp_path):
    import sqlite3
    p = tmp_path / "c.db"
    c = sqlite3.connect(p)
    c.execute("PRAGMA user_version=99")
    c.commit(); c.close()
    from footballuniverse.db.catalog import CatalogError
    with pytest.raises(CatalogError):
        Catalog(p)


def test_generated_tables_never_exceed_what_the_season_window_can_schedule():
    # 2026-12-04: 'large' made 51-club tables (and hybrid 'medium' a 72-club one) -> ScheduleInfeasible on the first season
    from collections import Counter
    from footballuniverse.db.generator import MAX_TABLE, generate_world as gen
    w, _ = gen("large", seed=1)
    cl, ct = w.tables["clubs"], w.tables["comps"]
    sizes = Counter(cl.col("comp_id").tolist())
    assert max(sizes.values()) <= MAX_TABLE
    w, _ = gen("medium", seed=1, exclude_assoc_codes={c for c in w.tables["assocs"].str_cols["code"]} - {"ATG", "SMR", "GIB"})
    assert max(Counter(w.tables["clubs"].col("comp_id").tolist()).values()) <= MAX_TABLE
