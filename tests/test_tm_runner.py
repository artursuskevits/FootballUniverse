"""Overnight importer (db/tm_runner.py): priorities, refusal handling, parser errors, single instance, checkpoints."""
import json
import os

import pytest

from footballuniverse.db import net, tm_runner
from footballuniverse.db.tm_api import TransientError


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("FU_NET_STATE", str(tmp_path / "fds" / "host_state.sqlite"))
    monkeypatch.setenv("FU_TM_LIVE_DIR", str(tmp_path / "live"))
    (tmp_path / "fds").mkdir()
    (tmp_path / "live").mkdir()
    net._stores.clear()
    yield tmp_path
    net._stores.clear()


class Svc:
    def __init__(self, fail=(), refuse_at=None):
        self.calls, self.fail, self.refuse_at = [], set(fail), refuse_at
        self.stats = {}

    def get(self, path, params=None):
        self.calls.append(path)
        if self.refuse_at is not None and len(self.calls) == self.refuse_at:
            raise net.AccessRefused("HTTP 429")
        if path in self.fail:
            raise TransientError(f"{path}: HTTP Error 500")
        return {}


def _runner(svc, adds, **kw):
    seq = iter(adds)

    def rediscover():
        added = {}
        for path, params, prio in next(seq, []):
            added[path] = r.q.add(path, params, priority=prio)
        return {"summary": {}, "added": added}

    r = tm_runner.Runner(live=True, transport=svc, sleep=lambda s: None, rediscover=rediscover, **kw)
    return r


def test_priority_order_and_exhaustion(state):
    svc = Svc()
    r = _runner(svc, [[("/clubs/1/players", {"season_id": 2025}, 2), ("/clubs/1/profile", None, 1), ("/competitions/X1/clubs", None, 0)]])
    st = r.run()
    assert svc.calls == ["/competitions/X1/clubs", "/clubs/1/profile", "/clubs/1/players"]
    assert st["ok"] == 3 and st["stopped"].startswith("queue exhausted")
    cp = json.loads(tm_runner.paths()["checkpoint"].read_text(encoding="utf-8"))
    assert cp["queue"] == {"done": 3} and cp["ok"] == 3
    r.run()
    assert len(svc.calls) == 3                                          # finished requests are never repeated


def test_parser_errors_are_not_refusals(state):
    svc = Svc(fail={"/clubs/2/profile"})
    r = _runner(svc, [[("/clubs/2/profile", None, 1), ("/clubs/3/profile", None, 1)]])
    st = r.run()
    assert st["refusals"] == 0 and st["failed"] == 1 and st["ok"] == 1
    assert svc.calls.count("/clubs/2/profile") == tm_runner.MAX_ATTEMPTS  # bounded retries, then failed


def test_refusal_waits_cooldown_then_continues(state, monkeypatch):
    svc = Svc(refuse_at=2)
    r = _runner(svc, [[(f"/clubs/{i}/profile", None, 1) for i in range(4)]])
    waited = []
    monkeypatch.setattr(r, "_wait_cooldown", lambda: waited.append(1) or True)
    st = r.run()
    assert st["refusals"] == 1 and waited == [1] and st["ok"] == 4      # the refused task stayed pending and was done later


def test_too_many_refusals_stop(state, monkeypatch):
    class Always(Svc):
        def get(self, path, params=None):
            self.calls.append(path)
            raise net.AccessRefused("HTTP 403")
    svc = Always()
    r = _runner(svc, [[("/clubs/1/profile", None, 1)]])
    monkeypatch.setattr(r, "_wait_cooldown", lambda: True)
    st = r.run()
    assert st["stopped"].startswith("source refusals") and len(svc.calls) == tm_runner.MAX_REFUSALS


def test_single_instance(state):
    assert tm_runner._acquire_lock()
    assert tm_runner.running_pid() == os.getpid()
    tm_runner.paths()["lock"].write_text(json.dumps({"pid": 999999}), encoding="utf-8")   # stale lock: dead pid
    assert tm_runner.running_pid() is None and tm_runner._acquire_lock()


def test_stop_file(state):
    svc = Svc()
    r = _runner(svc, [[(f"/clubs/{i}/profile", None, 1) for i in range(5)]])
    tm_runner.paths()["stop"].write_text("x")
    assert r.run()["stopped"] == "stop file" and svc.calls == []


def test_cli_refuses_live_without_switches(state, monkeypatch):
    monkeypatch.setenv("FU_LIVE_ALLOWED", "wikidata")
    assert tm_runner.main(["run", "--live", "--tos-acknowledged"]) == 3
    monkeypatch.setenv("FU_LIVE_ALLOWED", "wikidata,transfermarkt")
    assert tm_runner.main(["run", "--live"]) == 3
