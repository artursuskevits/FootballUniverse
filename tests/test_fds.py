"""Football Data Service (services/football-data-service): adapters, policy, job queue/resume, dedupe, packs, API. No network, no Docker."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest

SVC = Path(__file__).resolve().parents[1] / "services" / "football-data-service"
sys.path.insert(0, str(SVC))

from fastapi.testclient import TestClient  # noqa: E402

from fds.adapters import OpenFootballAdapter, PackAdapter, WikidataAdapter, tier_chain  # noqa: E402
from fds.http import AccessRefused, Http, LiveNotAllowed  # noqa: E402
from fds.jobs import Runner  # noqa: E402
from fds.main import build_app  # noqa: E402
from fds.store import Store, core  # noqa: E402


def _b(club, league, **kw):
    r = {"league": f"http://x/{league}", "leagueLabel": league, "club": f"http://x/{club}", "clubLabel": kw.get("label", club)}
    for k in ("above", "below", "season", "start", "seasonLabel", "dissolved"):
        if k in kw:
            r[k] = kw[k] if k in ("start", "seasonLabel", "dissolved") else f"http://x/{kw[k]}"
    return {k: {"value": v} for k, v in r.items()}


def fake_wikidata(calls):
    def f(url, data, headers):
        calls.append(url)
        if "P1923" in __import__("urllib.parse").parse.unquote(url):        # season query
            rows = [_b(f"A{i}", "L1", below="L2", season="S1", start="2025-08-01T00:00:00Z", seasonLabel="2025-26 L1", label=f"Alpha {i}") for i in range(8)]
            rows += [_b("DEAD", "L1", below="L2", season="S1", start="2025-08-01T00:00:00Z", seasonLabel="2025-26 L1", dissolved="2024-01-01T00:00:00Z")]
            rows += [_b(f"A{i}", "L1", below="L2", season="S0", start="2023-08-01T00:00:00Z", seasonLabel="2023-24 L1") for i in range(3)]
            return json.dumps({"results": {"bindings": rows}})
        rows = [_b(f"B{i}", "L2", above="L1", label=f"Beta {i}") for i in range(7)]       # membership fallback (no season data for L2)
        return json.dumps({"results": {"bindings": rows}})
    return f


@pytest.fixture()
def svc(tmp_path):
    store = Store(str(tmp_path / "fds.sqlite"))
    calls = []
    http = Http(store, fetcher=fake_wikidata(calls), sleep=lambda s: None)
    ad = {"wikidata": WikidataAdapter(http)}
    return store, Runner(store, ad), http, calls


def test_wikidata_uses_one_season_never_a_union_and_skips_dissolved(svc):
    store, run, http, calls = svc
    jid = run.enqueue_discovery("wikidata", ["XYZ"])
    assert run.run_job(jid)["status"] == "completed"
    comps = {c[0].split(":")[1]: c for c in store.conn.execute("SELECT uid,tier,season,status FROM competitions")}
    assert comps["L1"][1] == 1 and comps["L2"][1] == 2                         # tier from the level chain (below-link gives L2 via L1)
    assert comps["L1"][3] == "season-participants" and comps["L2"][3] == "undated-membership"
    jid = run.enqueue_import("wikidata", [c[0] for c in store.conn.execute("SELECT uid FROM competitions")])
    run.run_job(jid)
    names = {r[0] for r in store.conn.execute("SELECT canonical_name FROM clubs")}
    assert "DEAD" not in names and len([n for n in names if n.startswith("Alpha")]) == 8 and len([n for n in names if n.startswith("Beta")]) == 7


def test_cache_first_so_a_repeat_discovery_makes_no_request_and_non_live_adapters_refuse(svc):
    store, run, http, calls = svc
    run.run_job(run.enqueue_discovery("wikidata", ["XYZ"]))
    n = len(calls)
    run.run_job(run.enqueue_discovery("wikidata", ["XYZ"]))
    assert len(calls) == n and n == 2                                         # season + membership query, then only the cache
    with pytest.raises(LiveNotAllowed):
        http.get("transfermarkt", "https://example.invalid/x")                 # not live-enabled: refuses, never crawls


def test_refusal_pauses_the_job_without_retrying_or_bypassing(tmp_path):
    store = Store(str(tmp_path / "s.sqlite"))
    seen = []

    def deny(url, data, headers):
        seen.append(url)
        raise HTTPError(url, 429, "Too Many Requests", {}, None)
    http = Http(store, fetcher=deny, sleep=lambda s: None)
    run = Runner(store, {"wikidata": WikidataAdapter(http)})
    j = run.run_job(run.enqueue_discovery("wikidata", ["AAA", "BBB"]))
    assert j["status"] == "paused" and "refused" in j["error"] and len(seen) == 1   # stopped at the first refusal, second country untouched
    with pytest.raises(AccessRefused):
        http.get("wikidata", "https://query.wikidata.org/sparql?x=1")           # cool-down: no immediate retry


class _Hdr(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)


def test_retry_after_is_honoured_shared_between_instances_and_survives_restart(tmp_path):
    from fds.http import retry_after_seconds
    path = str(tmp_path / "s.sqlite")
    calls = []

    def deny(url, data, headers):
        calls.append(url)
        raise HTTPError(url, 429, "Too Many Requests", _Hdr({"Retry-After": "7200"}), None)
    a = Http(Store(path), fetcher=deny, sleep=lambda s: None)
    with pytest.raises(AccessRefused, match="7200"):
        a.get("wikidata", "https://query.wikidata.org/sparql?q=1")
    st = Store(path).source_states()["wikidata"]                                 # a fresh Store = a restarted process
    assert st["cooling_down"] and 7100 < st["cooldown_seconds_left"] <= 7200 and "Retry-After 7200" in st["reason"]
    b = Http(Store(path), fetcher=lambda u, d, h: calls.append(u) or "{}", sleep=lambda s: None)   # another job/process
    with pytest.raises(AccessRefused, match="cooling down"):
        b.get("wikidata", "https://query.wikidata.org/sparql?q=2")
    assert len(calls) == 1                                                       # the second instance never touched the source
    assert retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0 and retry_after_seconds(None) is None


def test_min_interval_slots_are_shared_across_instances(tmp_path):
    path = str(tmp_path / "s.sqlite")
    s1, s2 = Store(path), Store(path)
    assert s1.acquire_slot("wikidata", 3.0)[1] == pytest.approx(0, abs=0.05)
    kind, wait = s2.acquire_slot("wikidata", 3.0)                                 # other process asks right after: must wait
    assert kind == "wait" and 2.8 < wait <= 3.0
    kind, wait = s1.acquire_slot("wikidata", 3.0)
    assert 5.8 < wait <= 6.0                                                     # slots queue up, never overlap


def test_jobs_resume_item_by_item_after_a_restart(tmp_path):
    db = str(tmp_path / "r.sqlite")
    store = Store(db)
    calls = []
    http = Http(store, fetcher=fake_wikidata(calls), sleep=lambda s: None)
    run = Runner(store, {"wikidata": WikidataAdapter(http)})
    jid = run.enqueue_discovery("wikidata", ["AAA", "BBB"])
    store.job_item_done(jid, "AAA")                                            # AAA finished before the crash
    store.job_set_status(jid, "running")
    store2 = Store(db)                                                         # "restart"
    run2 = Runner(store2, {"wikidata": WikidataAdapter(Http(store2, fetcher=fake_wikidata(calls), sleep=lambda s: None))})
    run2.resume_all()
    assert store2.job_get(jid)["status"] == "completed" and store2.job_get(jid)["done"] == 2
    assert all("AAA" not in c for c in calls)                                  # the finished item was not repeated


def test_dedupe_by_country_and_core_name_keeps_all_source_ids(tmp_path):
    s = Store(str(tmp_path / "d.sqlite"))
    a = s.add_club("wikidata", "Q1", "Wrexham AFC", "WAL", "u1", "2025", "d", "CC0")
    b = s.add_club("openfootball", "wrexham", "Wrexham", "WAL", "u2", "2025", "d", "CC0")
    c = s.add_club("wikidata", "Q9", "Wrexham", "ENG", "u3", "2025", "d", "CC0")        # same name, other country: never merged
    assert a == b and c != a and core("Wrexham AFC") == core("Wrexham")
    rep = s.report()
    assert rep["canonical_clubs"] == 2 and rep["clubs_seen_in_several_sources"] == 1


def test_openfootball_adapter_reads_local_season_files(tmp_path):
    d = tmp_path / "of" / "x"
    d.mkdir(parents=True)
    (d / "a.txt").write_text("= Alphaland | Premier League 2024/25\n\n▪ Matchday 1\n  Sat Aug 10\n    18:00  Alpha FC   v Beta United    2-1\n           Gamma Town  v Delta SC    0-0\n", encoding="utf-8")
    ad = OpenFootballAdapter(str(tmp_path / "of"))
    comps = ad.discover("Alphaland")
    assert len(comps) == 1 and comps[0]["season"] == "2024/25" and comps[0]["tier"] is None      # tier not given -> not invented
    assert {c["name"] for c in ad.fetch(comps[0])} == {"Alpha FC", "Beta United", "Gamma Town", "Delta SC"}


def test_pack_checksum_and_licence_are_enforced(tmp_path):
    clubs = [{"name": "Test FC", "country": "XYZ", "competition": "Top", "ext_id": "t1"}]
    good = {"manifest": {"name": "p1", "version": "1", "licence": "CC0-1.0", "created": "2026-12-03"}, "clubs": clubs, "sha256": PackAdapter.checksum(clubs)}
    (tmp_path / "p1.pack.json").write_text(json.dumps(good), encoding="utf-8")
    ad = PackAdapter(str(tmp_path))
    comps = ad.discover("XYZ")
    assert comps[0]["licence"] == "CC0-1.0" and [c["name"] for c in ad.fetch(comps[0])] == ["Test FC"]
    bad = dict(good, clubs=clubs + [{"name": "Injected", "country": "XYZ"}])
    (tmp_path / "p2.pack.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        ad.discover("XYZ")
    (tmp_path / "p2.pack.json").unlink()
    nolic = {"manifest": {"name": "p3"}, "clubs": clubs, "sha256": PackAdapter.checksum(clubs)}
    (tmp_path / "p3.pack.json").write_text(json.dumps(nolic), encoding="utf-8")
    with pytest.raises(ValueError, match="licence"):
        ad.discover("XYZ")


def test_tier_chain_propagates_both_ways_and_never_guesses():
    lg = {"A": {"above": None, "below": "B"}, "B": {"above": "A", "below": "C"}, "C": {"above": None, "below": None}, "Z": {"above": None, "below": None}}
    assert tier_chain(lg) == {"A": 1, "B": 2}                                  # C has no link on its own side here: unplaced, not guessed


def test_api_v2_end_to_end_and_legacy_routes_are_gated(tmp_path, monkeypatch):
    monkeypatch.delenv("FDS_LIVE_ALLOWED", raising=False)
    store = Store(str(tmp_path / "api.sqlite"))
    http = Http(store, fetcher=fake_wikidata([]), sleep=lambda s: None)
    app = build_app(data_dir=str(tmp_path), store=store, http=http, background=False)
    c = TestClient(app)
    src = c.get("/v2/sources").json()["sources"]
    live = {s["name"]: s["live_enabled"] for s in src}
    assert live["wikidata"] is True and live["transfermarkt"] is False and live["sofascore"] is False
    j = c.post("/v2/competitions/discover", json={"adapter": "wikidata", "countries": ["XYZ"]}).json()
    assert j["status"] == "completed"
    assert {x["name"] for x in c.get("/v2/competitions", params={"country": "XYZ"}).json()} == {"L1", "L2"}
    j2 = c.post("/v2/imports", json={"adapter": "wikidata"}).json()
    assert j2["status"] == "completed" and c.get("/v2/reports/coverage").json()["canonical_clubs"] == 15
    pack = c.get("/v2/export/clubs").json()
    assert pack["sha256"] == PackAdapter.checksum(pack["clubs"]) and len(pack["clubs"]) == 15
    r = c.get("/clubs/search/anything")                                         # legacy route: gated, explains why, no crawling
    assert r.status_code == 403 and "disabled" in r.json()["detail"]
    assert c.get("/v2/jobs/9999").status_code == 404
