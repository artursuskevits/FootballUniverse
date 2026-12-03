import sqlite3

import pytest
from fastapi.testclient import TestClient

from footballuniverse.api.app import create_app
from footballuniverse.db import history as H

RESULTS = """date,home_team,away_team,home_score,away_score,tournament,city,country,neutral
1872-11-30,Scotland,England,0,0,Friendly,Glasgow,Scotland,FALSE
2022-12-18,Argentina,France,3,3,FIFA World Cup,Lusail,Qatar,TRUE
2023-03-26,England,Ukraine,2,0,UEFA Euro qualification,London,England,FALSE
"""
SHOOT = "date,home_team,away_team,winner,first_shooter\n2022-12-18,Argentina,France,Argentina,France\n"
GOALS = "date,home_team,away_team,team,scorer,minute,own_goal,penalty\n2022-12-18,Argentina,France,Argentina,Lionel Messi,23,FALSE,TRUE\n"
FORMER = "current,former,start_date,end_date\nCzech Republic,Czechoslovakia,1920-01-01,1992-12-31\n"


@pytest.fixture()
def repo(tmp_path):
    r = tmp_path / "intl"
    r.mkdir()
    for n, t in (("results.csv", RESULTS), ("shootouts.csv", SHOOT), ("goalscorers.csv", GOALS), ("former_names.csv", FORMER)):
        (r / n).write_text(t, encoding="utf-8")
    return r


def test_build_is_idempotent_records_versions_and_licence(repo, tmp_path):
    db = tmp_path / "h.sqlite"
    a = H.build_international(db, repo)
    b = H.build_international(db, repo)
    assert a["counts"] == {"intl_results": 3, "intl_shootouts": 1, "intl_goals": 1} and b["files_imported"] == [] and b["counts"] == a["counts"]
    con = sqlite3.connect(db)
    rows = con.execute("SELECT file, sha256, licence FROM sources").fetchall()
    assert len(rows) == 4 and all(len(r[1]) == 64 and r[2] == "CC0-1.0" for r in rows)
    (repo / "results.csv").write_text(RESULTS + "2024-06-14,Germany,Scotland,5,1,UEFA Euro,Munich,Germany,FALSE\n", encoding="utf-8")
    c = H.build_international(db, repo)                                    # changed file -> re-imported, others untouched
    assert c["files_imported"] == ["results.csv"] and c["counts"]["intl_results"] == 4


def test_history_queries_and_api_are_separate_from_any_world(repo, tmp_path, monkeypatch):
    db = tmp_path / "h.sqlite"
    H.build_international(db, repo)
    h = H.History(db)
    assert h.summary()["international"]["matches"] == 3 and h.summary()["separate_from_simulation_history"] is True
    t = h.intl_team("Argentina")
    assert t["matches"] == 1 and t["draws"] == 1 and t["goals_for"] == 3 and t["wins"] == 0          # shootout win is not a win in 90 minutes
    assert h.intl_matches(team="England")["total"] == 2 and h.intl_matches(year_from=2020)["total"] == 2
    assert h.intl_team("Czech Republic")["former_names"][0]["former"] == "Czechoslovakia"
    monkeypatch.setenv("FU_HISTORY", str(db))
    c = TestClient(create_app(saves_dir=tmp_path / "saves", static_dir=tmp_path / "none"))            # no world loaded: history still works
    assert c.get("/api/history/summary").json()["available"] is True
    j = c.get("/api/history/international", params={"team": "Scotland"}).json()
    assert j["total"] == 1 and j["items"][0]["home"] == "Scotland" and j["licence"] == "CC0-1.0"
    assert c.get("/api/history/tournaments").json()[0]["n"] >= 1
    assert c.get("/api/history/international/team", params={"team": "Nowhere"}).json()["matches"] == 0     # unknown team: empty, not an error


def test_missing_history_says_how_to_build_it(tmp_path):
    s = H.History(tmp_path / "absent.sqlite").summary()
    assert s["available"] is False and "international_results" in s["how_to_build"]
    assert H.History(tmp_path / "absent.sqlite").intl_matches()["items"] == []
