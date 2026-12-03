"""Global coverage matrix (db/coverage.py, /api/coverage): every association, confirmed absence vs gap, known-but-not-simulated."""
from fastapi.testclient import TestClient

from footballuniverse.api.app import create_app
from footballuniverse.db import coverage
from footballuniverse.db.generator import generate_world


def test_matrix_covers_every_association_and_separates_absence_from_gap():
    w, _ = generate_world("small", seed=2)
    w.meta["wikidata"] = {"countries": {"EST": {"retrieved": "2026-12-03", "divisions": 1, "clubs": 10}},
                          "unplaced_leagues": [("EST", "Esiliiga", 10, "league without a level chain"),
                                               ("EST", "Volleyball league", 8, "competition of another sport (multi-sport club membership); not football")]}
    m = coverage.matrix(w)
    rows = {r["code"]: r for r in m["rows"]}
    assert len(rows) == w.tables["assocs"].n == m["summary"]["associations"]
    assert rows["LIE"]["status"] == "no national league (confirmed)" and "no league found in the local sources" not in rows["LIE"]["gaps"]
    est = rows["EST"]
    assert est["known_not_simulated"] == [{"name": "Esiliiga", "clubs": 10, "reason": "league without a level chain"}]   # other sports are not leagues
    assert est["competitions_known"] == est["competitions_simulated"] + 1
    assert any(s.startswith("Wikidata (CC0, retrieved 2026-12-03") for s in est["sources"])
    # synthetic world: squads are synthetic and say so; tiers and statuses are consistent
    for r in m["rows"]:
        assert r["players_real"] == 0
        assert (r["status"] == "several tiers") == (r["pyramid_depth"] > 1)
    assert sum(m["summary"]["by_status"].values()) == len(rows)


def test_coverage_endpoint(tmp_path):
    with TestClient(create_app(tmp_path / "saves", static_dir=tmp_path / "nostatic")) as c:
        assert c.get("/api/coverage").status_code == 409                   # no world loaded
        assert c.post("/api/world/new", json={"scale": "small", "seed": 3}).status_code == 200
        j = c.get("/api/coverage").json()
        assert j["summary"]["associations"] == len(j["rows"]) == 211
        assert "ability" not in str(j) and "potential" not in str(j)         # hidden attributes never exposed
