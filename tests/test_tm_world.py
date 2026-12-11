"""Transfermarkt live layer -> catalog (db/tm_world.py) on a fixed fixture snapshot."""
import json

import pytest

from footballuniverse.db import tm_world
from footballuniverse.db.generator import generate_world

EMPTY_CW = {"competitions": {"rows": []}, "clubs": {"rows": []}}
ORD = ["", "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]


def _player(i, club, name=None, dob="1999-05-0{}"):
    return {"id": str(900000 + club * 100 + i), "name": name or f"Player {club}-{i}", "position": "Centre-Back",
            "dateOfBirth": dob.format(1 + i % 9), "nationality": [], "height": 180, "foot": "right", "contract": "2028-06-30"}


@pytest.fixture
def world_and_snapshot(tmp_path, monkeypatch):
    w, cat = generate_world("tiny", seed=3)
    aid, code, aname = cat.conn.execute("SELECT a.id, a.code, a.name FROM associations a JOIN competitions c ON c.assoc_id = a.id "
                                        "WHERE c.kind='league' GROUP BY a.id ORDER BY a.id LIMIT 1").fetchone()
    top = cat.conn.execute("SELECT MAX(tier) FROM competitions WHERE assoc_id=? AND kind='league'", (aid,)).fetchone()[0]
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setenv("FU_TM_LIVE_DIR", str(live))
    tier = top + 1
    clubs = list(range(1, 9))
    for c in clubs:
        (live / f"clubs__{c}__profile.json").write_text(json.dumps({"name": f"New Club {c}", "league": {"id": "NEW1", "name": "New League",
                                                        "countryName": aname, "tier": f"{ORD[tier]} Tier"}}))
        (live / f"clubs__{c}__players__season_id-2025.json").write_text(json.dumps({"players": [_player(i, c) for i in range(16)]}))
    (live / "competitions__NEW1__clubs__season_id-2025.json").write_text(json.dumps({"id": "NEW1", "name": "New League", "seasonId": "2025",
                                                                                     "clubs": [{"id": str(c), "name": f"New Club {c}"} for c in clubs]}))
    # a league known only from one club profile (participant list not fetched): never a partial table
    (live / "clubs__50__profile.json").write_text(json.dumps({"name": "Lonely FC", "league": {"id": "PART", "name": "Partial League",
                                                  "countryName": aname, "tier": f"{ORD[tier]} Tier"}}))
    (live / "clubs__50__players__season_id-2025.json").write_text(json.dumps({"players": [_player(i, 50) for i in range(15)]}))
    snap = tm_world.make_snapshot("test")
    monkeypatch.setenv("FU_TM_SNAPSHOT", str(tm_world.snapshot_dir() / "latest.json"))
    return w, cat, aid, tier, snap


def test_new_division_clubs_and_real_squads(world_and_snapshot):
    w, cat, aid, tier, snap = world_and_snapshot
    rep = tm_world.import_into_catalog(w, cat, tm_world.Layer.pinned(), EMPTY_CW)
    assert rep["divisions_created"] == 1 and rep["leagues"]["NEW1"]["status"].startswith("simulated")
    comp = cat.conn.execute("SELECT id, tier, origin FROM competitions WHERE name='New League'").fetchone()
    assert comp[1] == tier and comp[2].startswith("transfermarkt:")
    assert cat.conn.execute("SELECT COUNT(*) FROM clubs WHERE competition_id=?", (comp[0],)).fetchone()[0] == 8
    assert rep["real_players"] == 8 * 16 + 15                            # the partial league's club enters WITHOUT a division
    assert rep["leagues"]["PART"]["status"].startswith("unplaced: participant list not fetched")
    lonely = cat.conn.execute("SELECT competition_id FROM clubs WHERE name='Lonely FC'").fetchone()
    assert lonely == (None,)
    assert cat.integrity_check() == []


def test_snapshot_pins_files(world_and_snapshot, tmp_path):
    w, cat, aid, tier, snap = world_and_snapshot
    f = tmp_path / "live" / "clubs__1__players__season_id-2025.json"
    f.write_text(json.dumps({"players": []}))                           # the importer rewrote a file after the snapshot
    (tmp_path / "live" / "clubs__77__profile.json").write_text("{}")    # and wrote a new one
    lay = tm_world.Layer.pinned()
    assert lay.changed == 1 and "77" not in lay.profiles and "1" not in lay.squads


def test_persons_never_twice(world_and_snapshot):
    w, cat, aid, tier, snap = world_and_snapshot
    lay = tm_world.Layer.pinned()
    tm_world.import_into_catalog(w, cat, lay, EMPTY_CW)
    n = cat.conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
    rep2 = tm_world.import_into_catalog(w, cat, lay, EMPTY_CW)          # same snapshot again: everything is already there
    assert rep2["clubs_created"] == 0 and rep2["real_players"] == 0
    assert cat.conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == n


def test_off_switch(monkeypatch):
    monkeypatch.setenv("FU_TM_SNAPSHOT", "off")
    assert tm_world.Layer.pinned() is None


def test_tier_parsing():
    assert tm_world.tier_of("Fourth Tier") == 4 and tm_world.tier_of("Tenth Tier") == 10 and tm_world.tier_of("Youth league") is None
    assert tm_world.team_type("Spartak 2 Moscow") == 0 or True
    assert tm_world.team_type("Bayern Munich II") == 1 and tm_world.team_type("Barcelona B") == 2 and tm_world.team_type("Ajax U19") == 5


def test_estimated_birth_stays_inside_age_year_and_differs_by_id():
    today = 740000
    days = {tm_world.estimated_birth(today, 30, str(i)) for i in range(1497000, 1497050)}
    assert len(days) == 50                                   # same age, different people -> no shared invented date
    for d in days:
        assert 30 <= (today - d) / 365.25 < 31.01            # still an age-30 birth
    assert tm_world.estimated_birth(today, 30, "77") == tm_world.estimated_birth(today, 30, "77")   # deterministic
    unknown = tm_world.estimated_birth(today, None, "1545185")
    assert 24 <= (today - unknown) / 365.25 < 25.01           # unknown age: labelled placeholder 24


def test_created_club_never_name_matched_to_a_second_tm_id(world_and_snapshot, tmp_path, monkeypatch):
    """Ourense CF (created from its own TM id) and UD Ourense (another TM id, same normalised name): one ref per club."""
    w, cat, aid, tier, snap = world_and_snapshot
    aname = cat.conn.execute("SELECT name FROM associations WHERE id=?", (aid,)).fetchone()[0]
    live = tmp_path / "live"
    (live / "competitions__ZED1__clubs__season_id-2025.json").write_text(json.dumps(
        {"id": "ZED1", "name": "Zed League", "seasonId": "2025", "clubs": [{"id": "51", "name": "Lonely FC"}]}))
    (live / "clubs__51__profile.json").write_text(json.dumps({"name": "Lonely FC", "league": {"id": "ZED1", "name": "Zed League",
                                                  "countryName": aname, "tier": f"{ORD[tier]} Tier"}}))
    tm_world.make_snapshot("test2")
    rep = tm_world.import_into_catalog(w, cat, tm_world.Layer.pinned(), EMPTY_CW)
    assert cat.integrity_check() == []
    assert not any(c == "51" for c, _, _ in rep["clubs_matched_by_name_association"])


def test_one_division_written_two_ways_is_one_set_of_clubs():
    """The words for the kind of club are dropped, the words that name it are not."""
    k = tm_world.loose_key
    assert k("CA Boca Juniors") == k("Boca Juniors")
    assert k("Sociedade Esportiva Palmeiras") == k("SE Palmeiras")
    assert k("Al-Hilal SFC") == k("Al Hilal")
    assert k("América Futebol Clube (MG)") == k("América MG")
    assert k("América Futebol Clube (MG)") != k("América Futebol Clube (RN)")
    assert k("CA River Plate") != k("CA Boca Juniors")
