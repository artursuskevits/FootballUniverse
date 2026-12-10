"""Long operations of the server: real stages, status while running, cancel, errors, saves and determinism."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from footballuniverse import progress
from footballuniverse.api import app as app_module
from footballuniverse.api.app import create_app
from footballuniverse.db.modes import create_world


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(tmp_path / "saves"))


def wait(client, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        op = client.get("/api/ops").json()["op"]
        if op["state"] != "running":
            return op
        time.sleep(0.05)
    raise AssertionError("operation did not finish")


def test_create_reports_real_stages_and_builds_the_same_world(client):
    r = client.post("/api/ops/create", json={"mode": "synthetic", "scale": "tiny", "seed": 7})
    assert r.status_code == 200 and r.json()["kind"] == "create"
    op = wait(client)
    assert op["state"] == "done", op["error"]
    keys = [s["key"] for s in op["stages"]]
    assert keys == ["associations", "clubs_competitions", "players", "calendars", "preseason", "prepare_world"]
    assert not any(s["running"] for s in op["stages"])
    st = client.get("/api/status").json()
    assert st["loaded"] and st["name"] == "tiny-7"
    # progress reporting must not change what is generated
    plain = create_world("synthetic", "tiny", 7)[0]
    assert client.app.state.session.world.state_hash() == plain.state_hash()


def test_default_name_never_points_at_an_existing_save(client):
    client.post("/api/ops/create", json={"scale": "tiny", "seed": 7})
    wait(client)
    assert client.post("/api/world/save", json={"name": "tiny-7"}).status_code == 200
    client.post("/api/ops/create", json={"scale": "tiny", "seed": 7})
    assert wait(client)["result"]["name"] == "tiny-7-2"


def test_second_operation_is_refused_and_status_answers_while_running(client, monkeypatch):
    gate = threading.Event()
    real = app_module.create_world

    def slow(*a, **k):
        progress.stage("associations")
        assert gate.wait(30)
        return real(*a, **k)

    monkeypatch.setattr(app_module, "create_world", slow)
    assert client.post("/api/ops/create", json={"scale": "tiny"}).status_code == 200
    try:
        assert client.post("/api/ops/create", json={"scale": "tiny"}).status_code == 409
        assert client.post("/api/world/new", json={"scale": "tiny"}).status_code == 409
        st = client.get("/api/status").json()                       # a reloaded page learns what is going on
        assert st["op"]["state"] == "running" and st["op"]["kind"] == "create"
        assert st["op"]["stages"][-1]["key"] == "associations"
    finally:
        gate.set()
    assert wait(client)["state"] == "done"


def test_cancel_keeps_the_loaded_world(client, monkeypatch):
    client.post("/api/ops/create", json={"scale": "tiny", "seed": 1})
    wait(client)
    before = client.app.state.session.world
    gate = threading.Event()

    def slow(*a, **k):
        progress.stage("associations")
        assert gate.wait(30)
        progress.stage("players")                                   # the next report notices the cancel
        raise AssertionError("not cancelled")

    monkeypatch.setattr(app_module, "create_world", slow)
    client.post("/api/ops/create", json={"scale": "tiny", "seed": 2})
    assert client.post("/api/ops/cancel", json={}).json()["ok"]
    gate.set()
    assert wait(client)["state"] == "cancelled"
    assert client.app.state.session.world is before


def test_failure_is_reported_and_can_be_dismissed(client, monkeypatch):
    def broken(*a, **k):
        raise FileNotFoundError("no real data available")

    monkeypatch.setattr(app_module, "create_world", broken)
    client.post("/api/ops/create", json={"scale": "tiny"})
    op = wait(client)
    assert op["state"] == "failed" and "no real data" in op["error"]
    client.post("/api/ops/dismiss", json={})
    assert client.get("/api/ops").json()["op"] is None


def test_career_and_load_as_operations(client):
    client.post("/api/ops/create", json={"scale": "tiny", "seed": 3})
    wait(client)
    club = client.get("/api/clubs", params={"size": 1, "sort": "reputation", "order": "desc"}).json()["rows"][0]
    r = client.post("/api/ops/career", json={"name": "Test Director", "club_id": club["id"]})
    assert r.status_code == 200 and r.json()["info"]["club"] == club["name"]
    assert not r.json()["cancellable"]
    op = wait(client)
    assert op["state"] == "done", op["error"]
    assert [s["key"] for s in op["stages"]][-2:] == ["career_finances", "career_workspace"]
    assert client.get("/api/status").json()["career"]["club"]["id"] == club["id"]
    assert client.post("/api/world/save", json={"name": "s1"}).status_code == 200
    h = client.app.state.session.world.state_hash()
    client.post("/api/ops/load", json={"name": "s1"})
    op = wait(client)
    assert op["state"] == "done", op["error"]
    assert client.app.state.session.world.state_hash() == h


def test_load_of_a_missing_save_is_an_error_not_a_spinner(client):
    assert client.post("/api/ops/load", json={"name": "nothing"}).status_code == 404


def test_time_job_reports_its_target(client):
    client.post("/api/world/new", json={"scale": "tiny"})
    job = client.post("/api/time/advance", json={"days": 3}).json()
    assert job["from"] < job["target"]
    while client.get("/api/status").json()["job"]["state"] == "running":
        time.sleep(0.05)
    assert client.get("/api/status").json()["job"]["date"] == job["target"]
