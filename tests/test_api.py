import json
import time

import pytest
from fastapi.testclient import TestClient

from footballuniverse.api.app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "saves", static_dir=tmp_path / "nostatic")
    with TestClient(app) as c:
        yield c


def advance(client, days, timeout=600):       # hang guard only; youth football and the market made seasons slower
    r = client.post("/api/time/advance", json={"days": days})
    assert r.status_code == 200, r.text
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get("/api/time/job").json()
        if j["state"] != "running":
            return j
        time.sleep(0.05)
    raise TimeoutError


def new_world(client, scale="small", seed=3):
    r = client.post("/api/world/new", json={"scale": scale, "seed": seed})
    assert r.status_code == 200, r.text


def test_no_world_is_reported(client):
    s = client.get("/api/status").json()
    assert s["loaded"] is False and "small" in s["scales"]
    assert client.get("/api/overview").status_code == 409


def test_full_navigation_confederation_to_player(client):
    new_world(client)
    ov = client.get("/api/overview").json()
    assert ov["counts"]["associations"] == 211 and ov["data_origin"] == "synthetic"
    confs = client.get("/api/confederations").json()
    assert len(confs) == 6 and sum(c["associations"] for c in confs) == 211
    uefa = next(c for c in confs if c["code"] == "UEFA")
    assocs = client.get("/api/associations", params={"confed": uefa["id"], "size": 100}).json()
    assert assocs["total"] == 55
    first = client.get(f"/api/associations/{assocs['rows'][0]['id']}").json()
    assert first["competitions"] and first["national_team"]["implemented"] is True      # national teams exist since Phase 1D
    # a small world gives leagues of a playable size to the strong associations only, so walk to the first one with a league
    profiles = (client.get(f"/api/associations/{r['id']}").json() for r in assocs["rows"])
    a = next(p for p in profiles if any(c["kind"] == "league" for c in p["competitions"]))
    league = next(c for c in a["competitions"] if c["kind"] == "league")
    advance(client, 400)
    comp = client.get(f"/api/competitions/{league['id']}").json()
    assert comp["simulated"] is True
    st = client.get(f"/api/competitions/{league['id']}/standings").json()
    clubs = client.get("/api/clubs", params={"comp": league["id"]}).json()
    assert len(st["rows"]) == clubs["total"] > 0
    club_id = st["rows"][0]["club_id"]
    cp = client.get(f"/api/clubs/{club_id}").json()
    assert cp["staff"] and cp["finance"]["implemented"] is True   # requirement changed: the economy block implements club finances
    squad = client.get(f"/api/clubs/{club_id}/squad").json()["rows"]
    assert len(squad) >= 14
    pid = squad[0]["id"]
    pp = client.get(f"/api/persons/{pid}").json()
    assert pp["club_id"] == club_id and pp["scouting"]["implemented"] is False
    assert client.get(f"/api/persons/{cp['staff'][0]['id']}").json()["kind"] == "staff"
    m = client.get(f"/api/competitions/{league['id']}/matches", params={"club": club_id}).json()
    assert m["total"] > 0 and any(r["played"] for r in m["rows"])


def test_hidden_attributes_never_leak(client):
    new_world(client)
    advance(client, 200)
    blob = []
    for url in ("/api/players?size=100", "/api/clubs", "/api/overview", "/api/staff"):
        blob.append(client.get(url).text)
    squad_club = client.get("/api/players?size=1").json()["rows"][0]["club_id"]
    blob.append(client.get(f"/api/clubs/{squad_club}/squad").text)
    pid = client.get("/api/players?size=1").json()["rows"][0]["id"]
    blob.append(client.get(f"/api/persons/{pid}").text)
    blob.append(client.get("/api/search?q=ba").text)
    text = " ".join(blob).lower()
    for forbidden in ("potential", '"ability"', "true_ability", "hidden"):
        assert forbidden not in text
    for bad_sort in ("ability", "potential", "hidden"):
        assert client.get("/api/players", params={"sort": bad_sort}).status_code == 400
    assert client.get("/api/players", params={"ability_min": 150}).json()["total"] == \
        client.get("/api/players").json()["total"]                       # unknown filter is ignored, never applied


def test_perceived_rating_is_not_true_ability(client):
    new_world(client)
    world = client.app.state.session.world
    import numpy as np
    from footballuniverse.api.queries import perceived_rating
    from footballuniverse import knowledge
    from footballuniverse.state import ACTIVE, ROLE_PLAYER
    pt = world.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    ab = pt.cols["ability"][rows]
    err = np.abs(perceived_rating(world, rows) - np.clip(np.rint(ab / 10.0), 1, 20))
    # The rating is a Bayesian estimate that states its own error, so it is held to that statement (v0.3 added bounded noise
    # to the truth, and a largest miss of 4 points was its construction). For a normal error the mean miss is 0.798 sd, the
    # 80% range holds 80% of the truth, and a 6 sd miss does not happen among tens of thousands of players. Margins allow for
    # rounding to whole points and for squads that are not exactly normal (measured over seeds: docs/V04_GAMEPLAY_QA_REPORT.md).
    mu, sd = knowledge.public(world, rows)
    z = (mu - ab) / sd
    expected = 0.798 * sd.mean() / 10.0
    assert 0.75 * expected < err.mean() < 1.35 * expected
    assert 0.70 < (np.abs(z) < 1.2816).mean() < 0.90
    assert np.abs(z).max() < 6.0


def test_server_side_pagination_filters_sorting(client):
    new_world(client, "small")
    tot = client.get("/api/players", params={"size": 25}).json()
    assert len(tot["rows"]) == 25 and tot["total"] > 20000
    assert client.get("/api/players", params={"size": 1000}).json()["size"] == 100       # capped
    p2 = client.get("/api/players", params={"size": 25, "page": 2}).json()
    assert {r["id"] for r in tot["rows"]}.isdisjoint({r["id"] for r in p2["rows"]})
    names = [r["name"].lower() for r in tot["rows"]]
    assert names == sorted(names)
    old = client.get("/api/players", params={"sort": "age", "order": "desc", "size": 10}).json()["rows"]
    assert [r["age"] for r in old] == sorted((r["age"] for r in old), reverse=True)
    f = client.get("/api/players", params={"position": "GK", "age_min": 30, "age_max": 34, "size": 100}).json()
    assert f["total"] > 0 and all(r["position"] == "GK" and 30 <= r["age"] <= 34 for r in f["rows"])
    s = client.get("/api/players", params={"q": tot["rows"][0]["name"][:6], "size": 100}).json()
    assert s["total"] >= 1
    n = client.get("/api/players", params={"nation": tot["rows"][0]["nation_id"], "size": 100}).json()
    assert all(r["nation_id"] == tot["rows"][0]["nation_id"] for r in n["rows"])
    assert client.get("/api/players", params={"position": "XX"}).status_code == 400
    sr = client.get("/api/search", params={"q": "Cup"}).json()
    assert any(g["type"] == "competition" for g in sr["groups"])
    assert client.get("/api/search", params={"q": "a"}).json()["groups"] == []


def test_time_advance_progress_and_consistency(client):
    new_world(client, "tiny")
    d0 = client.get("/api/status").json()["date"]
    j = advance(client, 300)
    assert j["state"] == "done" and j["done"] == 300 and j["matches"] > 0
    assert client.get("/api/status").json()["date"] != d0
    h = client.get("/api/health").json()
    assert h["violations"] == []
    assert client.post("/api/time/advance", json={"days": 0}).status_code == 400
    assert client.post("/api/time/advance", json={"days": 9999}).status_code == 400


def test_save_load_roundtrip_through_api(client):
    new_world(client, "tiny", seed=5)
    advance(client, 250)
    h1 = client.get("/api/health").json()["state_hash"]
    assert client.post("/api/world/save", json={"name": "slot1"}).status_code == 200
    advance(client, 20)
    assert client.get("/api/health").json()["state_hash"] != h1
    r = client.post("/api/world/load", json={"name": "slot1"}).json()
    assert r["hash"] == h1 and client.get("/api/health").json()["state_hash"] == h1
    assert [s["name"] for s in client.get("/api/saves").json()["saves"]] == ["slot1"]
    assert client.post("/api/world/save", json={"name": "../evil"}).status_code == 400
    assert client.post("/api/world/load", json={"name": "missing"}).status_code == 422


def test_unimplemented_mechanics_are_labelled(client):
    new_world(client, "tiny")
    w = client.app.state.session.world
    ct = w.tables["comps"]
    cid = int(ct.ids()[ct.col("kind") == 3][0])                 # international competition before any edition was scheduled
    cp = client.get(f"/api/competitions/{cid}").json()
    assert cp["simulated"] is False and "Not played yet" in cp["note"]   # labelled, nothing invented
    assert client.get(f"/api/competitions/{cid}/standings").json()["rows"] == []


def test_cup_bracket_api_matches_match_history(client):
    new_world(client)
    advance(client, 400)
    assocs = client.get("/api/associations", params={"size": 211}).json()["rows"]
    found = 0
    for a in assocs:
        prof = client.get(f"/api/associations/{a['id']}").json()
        cup = next((c for c in prof["competitions"] if c["kind"] == "cup" and c["tier"] == 1), None)
        if not cup:
            continue
        b = client.get(f"/api/competitions/{cup['id']}/bracket").json()
        if not b["rounds"]:
            continue
        found += 1
        assert b["rounds"] and b["rounds"][-1]["name"] == "Final" or b["state"] == "in progress"
        for r in b["rounds"]:
            for t in r["ties"]:
                if t["winner_id"]:
                    assert t["winner_id"] in (t["a_id"], t["b_id"])
        text = json.dumps(b).lower()
        assert "ability" not in text and "potential" not in text
        if found >= 10:
            break
    assert found >= 5


def test_hybrid_and_real_modes_if_real_data_present(client):
    from footballuniverse.db import realdata
    if not realdata.available():
        pytest.skip("legacy dataset not present")
    s = client.get("/api/status").json()
    assert {"synthetic", "hybrid", "real"} <= set(s["modes"])
    assert client.post("/api/world/new", json={"mode": "bogus", "scale": "tiny"}).status_code == 400
    r = client.post("/api/world/new", json={"mode": "real", "seed": 2})
    assert r.status_code == 200, r.text
    ov = client.get("/api/overview").json()
    assert ov["data_origin"] == "real" and ov["real_data"]["real_persons"] > 20000
    advance(client, 300, timeout=600)       # a real-world season with every match played: ~1 min alone
    club = client.get("/api/clubs", params={"q": "Manchester City"}).json()["rows"][0]
    assert client.get(f"/api/clubs/{club['id']}").json()["origin"] == "real"
    first = client.get(f"/api/clubs/{club['id']}/squad").json()["rows"][0]
    prof = client.get(f"/api/persons/{first['id']}").json()
    assert prof["origin"].startswith("real") and "estimate" in prof["origin_note"]
    text = json.dumps(prof).lower() + json.dumps(first).lower()
    assert "potential" not in text and '"ability"' not in text
    assert client.get("/api/health").json()["violations"] == []


def test_continental_groups_and_bracket_api(client):
    new_world(client)
    advance(client, 300)
    advance(client, 200)
    w = client.app.state.session.world
    ct, cu = w.tables["comps"], w.tables["cups"]
    cids = [int(c) for c in cu.cols["comp_id"][:cu.n]]
    cont = [c for c in cids if int(ct.cols["kind"][ct.row(c)]) == 2]
    assert cont
    cid = cont[0]
    prof = client.get(f"/api/competitions/{cid}").json()
    assert prof["simulated"] is True and prof["has_groups"] is True and "SYNTHETIC" in prof["format_note"]
    g = client.get(f"/api/competitions/{cid}/groups").json()
    assert g["groups"] and all(len(x["rows"]) == 4 for x in g["groups"])
    assert "synthetic" in g["format_origin"]
    b = client.get(f"/api/competitions/{cid}/bracket").json()
    text = json.dumps([g, b]).lower()
    assert "ability" not in text and "potential" not in text


def test_national_team_api_rankings_profile_and_no_hidden_fields(client):
    new_world(client)
    advance(client, 300)
    r = client.get("/api/national-teams", params={"size": 300}).json()
    assert r["total"] == 211 and r["rows"][0]["rank"] == 1 and r["rows"][0]["elo"] >= r["rows"][-1]["elo"]
    top = r["rows"][0]
    p = client.get(f"/api/national-teams/{top['team_id']}").json()
    assert p["coach"]["name"] and p["name"] == top["name"] and p["record"]["games"] >= 1
    assert p["recent_matches"] and p["squad"] is not None
    if p["squad"]:
        pid = p["squad"][0]["id"]
        pp = client.get(f"/api/persons/{pid}").json()
        assert pp["citizenships"] and pp["international"]["caps"] >= 0
    text = str(p).lower()
    assert "'ability'" not in text and "'potential'" not in text
    assert client.get("/api/national-teams/12345").status_code == 404
    a = client.get(f"/api/associations/{top['assoc_id']}").json()
    assert a["national_team"]["team_id"] == top["team_id"]
    fr = client.get("/api/search", params={"q": "Friendlies"}).json()
    cid = fr["groups"][0]["items"][0]["id"]
    cp = client.get(f"/api/competitions/{cid}").json()
    assert cp["simulated"] and cp["layout"] == "matches"


def test_scout_task_with_the_filters_of_the_form(client):
    """The form sends age, position and rating inside ``filters``; three of them are also plain arguments."""
    new_world(client)
    w = client.app.state.session.world
    ct = w.tables["clubs"]
    club = next(int(c) for c, t, alive in zip(ct.ids(), ct.col("team_type"), ct.col("alive")) if t == 0 and alive)
    r = client.post("/api/career/new", json={"name": "Tester", "age": 40, "nation": "ENG", "experience": "scout", "club_id": club})
    assert r.status_code == 200, r.text
    scout = client.get("/api/director/scouting").json()["scouts"][0]["id"]
    r = client.post("/api/director/scouting/assign", json={"kind": "profile", "scout": scout, "target": 0, "weeks": 4,
                                                          "filters": {"pos": "DEF", "age_max": 23, "rating_min": 5}})
    assert r.status_code == 200, r.text
