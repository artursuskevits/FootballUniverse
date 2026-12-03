import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from footballuniverse.db import realdata
from footballuniverse.db.tm_api import (CacheMiss, CachedApiTransport, ImportQueue, LiveAccessDisabled, TransfermarktApiProvider,
                                        TransientError, cache_coverage, cache_name)

SQUAD = {"id": "1002", "players": [{"id": "10", "name": "A B", "position": "Goalkeeper", "dateOfBirth": "2000-03-04",
                                    "nationality": ["Estonia", "Russia"], "height": 190, "foot": "right", "marketValue": 500000,
                                    "contract": "2027-06-30"}]}


def test_cache_names_match_legacy_layout():
    assert cache_name("/clubs/1002/players", {"season_id": 2025}) == "clubs__1002__players__season_id-2025.json"
    assert cache_name("/competitions/GB1/clubs") == "competitions__GB1__clubs.json"


def test_offline_by_default_and_live_requires_acknowledgement(tmp_path):
    t = CachedApiTransport(tmp_path)
    with pytest.raises(CacheMiss):
        t.get("/clubs/1/players")
    t2 = CachedApiTransport(tmp_path, live=True)
    with pytest.raises(LiveAccessDisabled):
        t2.get("/clubs/1/players")


def test_provider_maps_cached_squad_to_canonical_records(tmp_path):
    (tmp_path / "clubs__1002__players.json").write_text(json.dumps(SQUAD), encoding="utf-8")
    t = CachedApiTransport(tmp_path)
    recs = TransfermarktApiProvider(t).squad_records("1002")
    assert len(recs) == 1 and recs[0].refs[0].external_id == "10" and recs[0].birth_day > 0
    assert recs[0].extra["citizenships"] == ["Estonia", "Russia"] and t.stats["cache_hits"] == 1
    assert recs[0].field_provenance["birth_day"].confidence > 0


class _H(BaseHTTPRequestHandler):
    hits = {}
    def do_GET(self):                                                   # a fake LOCAL service, not Transfermarkt
        n = _H.hits[self.path] = _H.hits.get(self.path, 0) + 1
        if "flaky" in self.path and n < 3:                              # transient server error: retried
            self.send_response(502); self.end_headers(); return
        if "refuse" in self.path:                                       # refusal: never retried, shared cool-down
            self.send_response(429); self.send_header("Retry-After", "120"); self.end_headers(); return
        body = json.dumps(SQUAD).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


@pytest.fixture(autouse=True)
def _own_limiter_state(tmp_path, monkeypatch):
    monkeypatch.setenv("FU_NET_STATE", str(tmp_path / "net_state.sqlite"))


@pytest.fixture()
def fake_service():
    _H.hits = {}
    srv = HTTPServer(("127.0.0.1", 0), _H)
    th = threading.Thread(target=srv.serve_forever, daemon=True); th.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_live_fetch_retries_caches_and_rate_limits(tmp_path, fake_service):
    sleeps = []
    t = CachedApiTransport(tmp_path / "c", base_url=fake_service, live=True, tos_acknowledged=True, min_interval=1.0,
                           backoff=1.0, sleep=sleeps.append, log_path=tmp_path / "log.txt")
    assert t.health()
    d = t.get("/clubs/flaky/players", {"season_id": 2025})
    assert d["id"] == "1002" and t.stats["retries"] == 2 and t.stats["live_requests"] == 3 and sleeps
    t.get("/clubs/flaky/players", {"season_id": 2025})                   # second call: cache, no request
    assert t.stats["live_requests"] == 3 and t.stats["cache_hits"] == 1
    assert "RETRY" in (tmp_path / "log.txt").read_text()


def test_refusal_is_not_retried_and_cools_down_every_process(tmp_path, fake_service):
    """Requirement (Global Data Service v3): 403/429/503 go through the shared limiter: no retry, shared persisted cool-down."""
    from footballuniverse.db import net
    sleeps = []
    t = CachedApiTransport(tmp_path / "c", base_url=fake_service, live=True, tos_acknowledged=True, min_interval=0, backoff=1.0, sleep=sleeps.append)
    with pytest.raises(net.AccessRefused):
        t.get("/clubs/refuse/players")
    assert _H.hits["/clubs/refuse/players"] == 1 and t.stats["retries"] == 0
    other = CachedApiTransport(tmp_path / "c2", base_url=fake_service, live=True, tos_acknowledged=True, min_interval=0, sleep=sleeps.append)
    with pytest.raises(net.AccessRefused, match="cooling down"):
        other.get("/clubs/1002/players")                                  # another client: blocked by the shared state, no request
    assert "/clubs/1002/players" not in _H.hits
    st = net.store().source_states()["transfermarkt"]
    assert st["cooling_down"] and 100 <= st["cooldown_seconds_left"] <= 120


def test_permanent_failure_raises_transient_after_retries(tmp_path):
    t = CachedApiTransport(tmp_path, base_url="http://127.0.0.1:9", live=True, tos_acknowledged=True, retries=1,
                           min_interval=0, backoff=0, sleep=lambda s: None)
    assert not t.health()
    with pytest.raises(TransientError):
        t.get("/clubs/1/players")


def test_queue_dedupes_resumes_and_leaves_uncached_pending(tmp_path):
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "clubs__1__players.json").write_text(json.dumps(SQUAD), encoding="utf-8")
    q = ImportQueue(tmp_path / "q.db")
    assert q.add("/clubs/1/players") and not q.add("/clubs/1/players") and q.add("/clubs/2/players")
    r = q.run(CachedApiTransport(tmp_path / "c"))
    assert r["done"] == 1 and r["skipped_not_cached"] == 1 and r["queue_pending"] == 1
    q2 = ImportQueue(tmp_path / "q.db")                                  # new process: state persisted
    assert q2.counts() == {"done": 1, "pending": 1}
    assert q2.run(CachedApiTransport(tmp_path / "c"))["done"] == 0       # nothing re-downloaded or redone


@pytest.mark.skipif(not realdata.available(), reason="legacy dataset not present")
def test_existing_legacy_cache_is_readable_and_deduplicated():
    cache = realdata.default_legacy_dir() / "raw" / "transfermarkt"
    cov = cache_coverage(cache)
    assert cov["unique_players"] < cov["player_rows"] and cov["unique_players"] > 10000
    first = next(f for f in sorted(cache.glob("clubs__*__players__season_id-2025.json"))       # live data may add empty squads
                 if json.loads(f.read_text(encoding="utf-8")).get("players"))
    club = first.stem.split("__")[1]
    recs = TransfermarktApiProvider(CachedApiTransport(cache)).squad_records(club, 2025)
    assert recs and all(r.refs and r.name for r in recs)
