"""db/net.py: the core importers' only network path, over the FDS shared limiter. No real network is used."""
import io
import json
from urllib.error import HTTPError

import pytest

from footballuniverse.db import net, wikidata


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FU_NET_STATE", str(tmp_path / "state.sqlite"))
    monkeypatch.delenv("FU_LIVE_ALLOWED", raising=False)


def http_error(code, retry_after=None):
    hdrs = {"Retry-After": retry_after} if retry_after else {}
    return HTTPError("http://x", code, "refused", hdrs, io.BytesIO(b""))


def test_transfermarkt_and_sofascore_are_not_live_by_default():
    for src in ("transfermarkt", "sofascore"):
        with pytest.raises(net.LiveNotAllowed):
            net.fetch(src, "http://x", fetcher=lambda *a: "never")


def test_refusal_sets_shared_cooldown_and_is_never_retried(tmp_path):
    calls = []

    def refuse(url, data, headers, timeout):
        calls.append(url)
        raise http_error(429, "90")
    with pytest.raises(net.AccessRefused):
        net.fetch("wikidata", "http://x", fetcher=refuse, sleep=lambda s: None)
    with pytest.raises(net.AccessRefused, match="cooling down"):     # second request: refused locally, nothing sent
        net.fetch("wikidata", "http://x", fetcher=refuse, sleep=lambda s: None)
    assert len(calls) == 1
    from fds.store import Store                                          # another process opening the same file sees it
    st = Store(str(tmp_path / "state.sqlite")).source_states()["wikidata"]
    assert st["cooling_down"] and 60 <= st["cooldown_seconds_left"] <= 90


def test_cooldown_of_one_source_does_not_block_another():
    net.store().set_cooldown("wikidata", 3600, "test")
    assert net.fetch("wikipedia", "http://x", fetcher=lambda *a: "ok", sleep=lambda s: None) == "ok"


def test_slots_are_spaced_by_the_source_interval():
    waits = []
    for _ in range(3):
        net.fetch("wikidata", "http://x", fetcher=lambda *a: "ok", sleep=waits.append)
    assert len(waits) == 2 and waits[-1] > waits[0] > 2.5                # slots reserved 3 s apart (shared, persisted)


def test_captcha_page_is_a_refusal():
    with pytest.raises(net.AccessRefused, match="CAPTCHA"):
        net.fetch("wikipedia", "http://x", fetcher=lambda *a: "<html>Please solve this captcha</html>", sleep=lambda s: None)
    assert net.store().source_states()["wikipedia"]["cooldown_seconds_left"] > 80000


def test_wikidata_fetch_stops_on_refusal_and_caches_nothing(tmp_path, monkeypatch):
    calls = []

    def fake(source, url, **kw):
        calls.append(source)
        raise net.AccessRefused("HTTP 429")
    monkeypatch.setattr(net, "fetch", fake)
    with pytest.raises(net.AccessRefused):
        wikidata.fetch_country("EST", tmp_path / "wd")
    assert calls == ["wikidata"] and not list((tmp_path / "wd").glob("*.json"))


def test_wikidata_fetch_retries_transient_then_caches(tmp_path, monkeypatch):
    answers = [net.Transient("timeout"), json.dumps({"results": {"bindings": [{"club": {"value": "http://x/Q1"}}]}})]

    def fake(source, url, **kw):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(net, "fetch", fake)
    out = wikidata.fetch_country("EST", tmp_path / "wd")
    assert out["rows"] == [{"club": "http://x/Q1"}] and (tmp_path / "wd" / "seasons_EST.json").exists()
