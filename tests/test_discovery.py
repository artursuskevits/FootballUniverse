"""db/discovery.py: resumable discovery jobs on the FDS job queue. No real network."""
import pytest

from footballuniverse.db import discovery, net, wikidata


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FU_NET_STATE", str(tmp_path / "state.sqlite"))


def test_refusal_pauses_and_resume_continues_where_it_stopped(tmp_path, monkeypatch):
    d = tmp_path / "wd"
    d.mkdir()
    (d / "seasons_EST.json").write_text('{"rows": []}')            # cached: never requested again
    calls, refuse = [], {"on": True}

    def fake(iso, cache_dir=None, refresh=False, kind="seasons"):
        calls.append(iso)
        if iso == "FIN" and refuse["on"]:
            raise net.AccessRefused("HTTP 429")
        (d / f"seasons_{iso}.json").write_text('{"rows": []}')
        return {"rows": []}
    monkeypatch.setattr(wikidata, "fetch_country", fake)
    assert discovery.missing("seasons", d, ["EST", "FIN", "ALB"]) == ["ALB", "FIN"]
    r = discovery.run("seasons", ["ALB", "FIN", "LVA"], d, log=lambda s: None)
    assert r["status"] == "paused" and "AccessRefused" in r["error"] and calls == ["ALB", "FIN"]
    refuse["on"] = False
    r2 = discovery.run("seasons", ["LVA"], d, log=lambda s: None)           # same open job is resumed; ALB is not repeated
    assert r2["id"] == r["id"] and r2["status"] == "completed" and calls == ["ALB", "FIN", "FIN", "LVA"]


def test_transient_failure_marks_only_that_item(tmp_path, monkeypatch):
    def fake(iso, cache_dir=None, refresh=False, kind="seasons"):
        if iso == "BRA":
            raise RuntimeError("Wikidata query for BRA failed after 4 attempts")
        return {"rows": [1]}
    monkeypatch.setattr(wikidata, "fetch_country", fake)
    r = discovery.run("seasons", ["ARG", "BRA", "CHI"], tmp_path, log=lambda s: None)
    assert r["status"] == "completed_with_errors" and [f["key"] for f in r["failed"]] == ["BRA"] and r["done"] == 3


def test_source_not_enabled_downloads_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("FU_LIVE_ALLOWED", "")
    r = discovery.run("clubs", ["NOR"], tmp_path, log=lambda s: None)
    assert r["status"] == "paused" and "LiveNotAllowed" in r["error"] and not list(tmp_path.glob("*.json"))
