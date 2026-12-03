"""Global Transfermarkt discovery (db/tm_global.py): no league list, cache-first, refusal stops, ids attached by Wikidata item."""
import json

from footballuniverse.db import tm_global
from footballuniverse.db.catalog import Catalog
from footballuniverse.db.tm_api import CacheMiss, ImportQueue


def _cw():
    comps = [{"comp": "http://www.wikidata.org/entity/Q1", "compLabel": "Top League", "tm": "XX1", "iso": "AAA",
              "below": "http://www.wikidata.org/entity/Q2"},
             {"comp": "http://www.wikidata.org/entity/Q2", "compLabel": "Second League", "tm": "XX2", "iso": "AAA",
              "above": "http://www.wikidata.org/entity/Q1"},
             {"comp": "http://www.wikidata.org/entity/Q3", "compLabel": "Old League", "tm": "OLD", "iso": "AAA", "dissolved": "1990-01-01"},
             {"comp": "http://www.wikidata.org/entity/Q4", "compLabel": "Champions Cup", "tm": "CL"}]
    clubs = [{"club": f"http://www.wikidata.org/entity/Q10{i}", "tm": str(100 + i), "iso": "AAA" if i < 4 else "BBB"} for i in range(6)]
    clubs.append({"club": "http://www.wikidata.org/entity/Q999", "tm": "999"})          # no country: unassigned, never guessed
    return {"competitions": {"rows": comps}, "clubs": {"rows": clubs}}


def _cache(tmp_path):
    tm, alpha = tmp_path / "raw" / "transfermarkt", tmp_path / "raw" / "tmapi_alpha"
    tm.mkdir(parents=True)
    alpha.mkdir(parents=True)
    (tm / "competitions__XX1__clubs__season_id-2025.json").write_text(json.dumps({"clubs": [{"id": "100", "name": "A"}, {"id": "101", "name": "B"}, {"id": "200", "name": "No Wikidata"}]}))
    (tm / "clubs__100__players__season_id-2025.json").write_text(json.dumps({"players": [{"id": "1", "name": "P"}]}))
    (alpha / "club_104.json").write_text(json.dumps({"data": {"name": "E", "baseDetails": {"primaryCompetitionId": "YY1"}}}))
    (alpha / "club_104_squad.json").write_text("{}")
    return tmp_path


def test_plan_without_a_league_list():
    plan = tm_global.build_plan(_cw())
    a = plan["associations"]
    assert [c["tm"] for c in a["AAA"]["competitions"]] == ["XX1", "XX2"]          # defunct OLD left out
    assert [c["tier"] for c in a["AAA"]["competitions"]] == [1, 2]                # tiers from the Wikidata level chain
    assert len(a["AAA"]["clubs"]) == 4 and len(a["BBB"]["clubs"]) == 2
    assert plan["unassigned"] == {"competitions": 1, "clubs": 1}                  # international cup, club without country


def test_offline_discovery_from_both_caches(tmp_path):
    idx = tm_global.CacheIndex(_cache(tmp_path))
    assert idx.club_comp["104"] == "YY1" and idx.club_comp["200"] == "XX1"
    res = tm_global.discover(tm_global.build_plan(_cw()), idx)
    c = res["competitions"]
    assert c["XX1"]["members"] == "cache" and c["XX1"]["clubs"] == 3 and c["XX1"]["iso"] == "AAA"
    assert c["YY1"]["iso"] == "BBB" and c["YY1"]["members"] == "club profiles only"  # found through a club, not a list
    assert "XX2" in res["pending"]["competitions"] and "YY1" in res["pending"]["competitions"]
    assert set(res["pending"]["profiles"]) == {"102", "103", "105"}               # clubs whose league is unknown offline
    assert res["squads_cached"] == 2 and "200" in res["squads_missing"]           # club found only through the cache is kept
    assert res["stopped"] is None


class FakeService:
    """Stands in for the local Docker transfermarkt-api; records requests; can refuse."""

    def __init__(self, refuse_after=None):
        self.calls, self.refuse_after = [], refuse_after

    def get(self, path, params=None):
        self.calls.append(path)
        if self.refuse_after is not None and len(self.calls) > self.refuse_after:
            from footballuniverse.db.net import AccessRefused
            raise AccessRefused("HTTP 429")
        if path.endswith("/profile"):
            return {"league": {"id": "ZZ1" if path.split("/")[2] in ("102", "103") else "YY1"}}
        if path == "/competitions/ZZ1/clubs":
            return {"clubs": [{"id": "102"}, {"id": "103"}, {"id": "300"}]}
        raise CacheMiss(path)


def test_discovery_closure_through_service(tmp_path):
    idx = tm_global.CacheIndex(_cache(tmp_path))
    svc = FakeService()
    res = tm_global.discover(tm_global.build_plan(_cw()), idx, transport=svc)
    assert res["competitions"]["ZZ1"]["members"] == "service" and res["competitions"]["ZZ1"]["iso"] == "AAA"
    assert "300" in res["squads_missing"]                                          # new club found through its competition
    assert "/clubs/100/profile" not in svc.calls                                   # cached answers are never requested again
    assert res["pending"]["profiles"] == []


def test_refusal_stops_discovery(tmp_path):
    idx = tm_global.CacheIndex(_cache(tmp_path))
    svc = FakeService(refuse_after=1)
    res = tm_global.discover(tm_global.build_plan(_cw()), idx, transport=svc)
    assert res["stopped"].startswith("AccessRefused")
    assert len(svc.calls) == 2                                                     # no retry, no request after the refusal


def test_enqueue_resumable(tmp_path):
    res = tm_global.discover(tm_global.build_plan(_cw()), tm_global.CacheIndex(_cache(tmp_path)))
    q = ImportQueue(tmp_path / "q.sqlite")
    first = tm_global.enqueue(res, q)
    assert first["profiles"] == 3 and first["competitions"] == 2
    assert not any(tm_global.enqueue(res, ImportQueue(tmp_path / "q.sqlite")).values())       # reopened queue: nothing added twice


def test_attach_ids_by_wikidata_item_only():
    cat = Catalog(":memory:")
    cat.insert_refs([("wikidata", "club", "Q100", 1, "t", 1.0), ("wikidata", "club", "Q101", 2, "t", 1.0),
                     ("wikidata", "club", "Q102", 3, "t", 1.0), ("wikidata", "club", "Q777", 4, "t", 1.0),
                     ("transfermarkt", "club", "101", 9, "legacy", 1.0),             # the same real club imported twice
                     ("transfermarkt", "club", "555", 3, "legacy", 1.0)])            # club already has another TM id
    rep = tm_global.attach_ids(cat, _cw())
    assert rep["linked"] == 1 and rep["wikidata_clubs_without_tm_id"] == 1 and rep["club_has_other_tm_id"] == 1
    assert rep["same_tm_id_on_two_clubs"] == 1 and rep["duplicate_candidates"][0]["other_club"] == 9
    assert cat.resolve_ref("transfermarkt", "club", "100") == 1


def test_queue_stops_on_refusal(tmp_path):
    from footballuniverse.db.net import AccessRefused

    class Refusing:
        calls = 0

        def get(self, path, params=None):
            Refusing.calls += 1
            raise AccessRefused("HTTP 429")

    q = ImportQueue(tmp_path / "q.sqlite")
    for i in range(5):
        q.add(f"/clubs/{i}/profile")
    out = q.run(Refusing())
    assert Refusing.calls == 1 and "stopped" in out and out["queue_pending"] == 5


def test_cli_live_needs_owner_switches(monkeypatch, capsys):
    monkeypatch.setenv("FU_LIVE_ALLOWED", "wikidata,wikipedia")
    assert tm_global.main(["run", "--live", "--tos-acknowledged"]) == 3
    monkeypatch.setenv("FU_LIVE_ALLOWED", "wikidata,transfermarkt")
    assert tm_global.main(["run", "--live"]) == 3
    assert "refused" in capsys.readouterr().out


def test_country_search_seeds_competitions_and_is_asked_once(tmp_path):
    """Associations without real players: one /competitions/search/{country} each; its national competitions become seeds."""
    root = _cache(tmp_path)
    targets = {"squads": set(), "codes_with_real_players": {"AAA"}, "search_names": {"KEN": "Kenya", "CIV": "Côte d'Ivoire"}}
    q = ImportQueue(tmp_path / "q.sqlite")
    idx = tm_global.CacheIndex(root)
    res = tm_global.discover(tm_global.build_plan(_cw()), idx)
    added = tm_global.enqueue(res, q, targets=targets, searched=idx.searched)
    assert added["searches"] == 2 + len(tm_global.GENERIC_LEAGUE_TERMS)          # 2 countries + generic league words
    from footballuniverse.db.tm_api import cache_name
    path = tm_global.search_path("Kenya")
    (root / "raw" / "transfermarkt" / cache_name(path)).write_text(json.dumps({"results": [
        {"id": "KPL", "name": "Kenyan Premier League", "country": "Kenya"},
        {"id": "AFCN", "name": "Africa Cup of Nations", "country": None}]}))        # international: no country, not a seed
    idx = tm_global.CacheIndex(root)
    res = tm_global.discover(tm_global.build_plan(_cw()), idx)
    assert "KPL" in res["competitions"] and "AFCN" not in res["competitions"]
    assert "KPL" in res["pending"]["competitions"]                                 # next: its participant list
    again = tm_global.enqueue(res, ImportQueue(tmp_path / "q2.sqlite"), targets=targets, searched=idx.searched)
    assert again["searches"] == 1 + len(tm_global.GENERIC_LEAGUE_TERMS)  # Kenya answered: only Côte d'Ivoire + generic words left


def test_generic_league_searches_follow_result_pages(tmp_path):
    root = _cache(tmp_path)
    targets = {"squads": set(), "codes_with_real_players": set(), "search_names": {"KEN": "Kenya"}}
    from footballuniverse.db.tm_api import cache_name
    path = tm_global.search_path("Premier League")
    (root / "raw" / "transfermarkt" / cache_name(path)).write_text(json.dumps({"query": "Premier League", "pageNumber": 1, "lastPageNumber": 3,
        "results": [{"id": "KPL", "name": "Kenyan Premier League", "country": "Kenya"},
                    {"id": "KCUP", "name": "Kenyan FA Cup", "country": "Kenya"}]}))             # a cup: never a league seed
    idx = tm_global.CacheIndex(root)
    assert "KPL" in idx.search_hits and "KCUP" not in idx.search_hits
    assert idx.search_next == {(path, 2)}
    res = tm_global.discover(tm_global.build_plan(_cw()), idx)
    q = ImportQueue(tmp_path / "q.sqlite")
    added = tm_global.enqueue(res, q, targets=targets, searched=idx.searched, search_next=idx.search_next)
    assert added["searches"] == 1 + len(tm_global.GENERIC_LEAGUE_TERMS) - 1 + 1   # Kenya + other terms + page 2
