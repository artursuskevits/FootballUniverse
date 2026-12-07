"""Football Browser API for international football, stage E7: hub, international club competition pages (participants with
qualification basis, rounds, tables, calendar, places per association, coefficients, winners history with real/simulated
labels, regulation statuses and sources), national-team tournaments, Nations Leagues, play-offs, rankings, the club's and the
national team's international record; no hidden attribute in any of them.

Synthetic world (small), six confederations + FIFA, July 2026 -> August 2027 (one season of every club competition, the
first Nations Leagues, AFCON and Gold Cup 2027)."""
import re

import pytest
from fastapi.testclient import TestClient

from footballuniverse import intl
from footballuniverse.api.app import create_app
from footballuniverse.db.generator import generate_world
from footballuniverse.sim import Simulation

HIDDEN = re.compile(r"'(ability|potential|ca|pa|hidden|professionalism|ambition|consistency)'")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    w, _ = generate_world("small", seed=3)
    intl.setup(w)
    Simulation(w).run_days(400)
    tmp = tmp_path_factory.mktemp("e7")
    app = create_app(tmp / "saves", static_dir=tmp / "nostatic")
    app.state.session.set_world(w, "e7")
    with TestClient(app) as c:
        yield c


def _get(c, url, **params):
    r = c.get(url, params=params)
    assert r.status_code == 200, (url, r.text[:300])
    j = r.json()
    assert not HIDDEN.search(str(j)), url
    return j


def test_hub_lists_every_confederation_and_its_competitions(client):
    h = _get(client, "/api/international")
    codes = [c["code"] for c in h["confederations"]]
    assert codes == ["UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC", "FIFA"]
    by = {c["code"]: c for c in h["confederations"]}
    assert {k["code"] for k in by["UEFA"]["club_competitions"]} == {"UCL", "UEL", "UECL"}
    assert {k["code"] for k in by["FIFA"]["club_competitions"]} == {"ICC", "CWC"}
    assert any(t.get("nl") == "UNL" for t in by["UEFA"]["national_team_competitions"])
    assert any(t["name"] == "FIFA World Cup" for t in by["FIFA"]["national_team_competitions"])
    assert by["UEFA"]["club_competitions"][0]["holder"]["id"]                  # the 2026/27 Champions League is decided
    assert h["ranking"]["top"][0]["pos"] == 1 and "ESTIMATED" in h["ranking"]["status"]


@pytest.mark.parametrize("confed,code", [("UEFA", "UCL"), ("CONMEBOL", "LIB"), ("CONCACAF", "CC"), ("AFC", "ACLE"), ("CAF", "CL"),
                                         ("OFC", "OCL"), ("FIFA", "ICC")])
def test_club_competition_page(client, confed, code):
    c = _get(client, f"/api/international/club/{confed}/{code}")
    assert c["name"] and c["seasons"] and c["regulation"]["sources"] and c["regulation"]["status"]
    assert c["rounds"] and all(r["dates"] for r in c["rounds"])
    for p in c["participants"]:
        assert p["basis"] or p["route"] == "vacant"                            # every berth says why
    assert all(h["source"] in ("simulated", "real (data)") for h in c["history"])
    played = [m for r in c["rounds"] for m in r["matches"] if m["played"]]
    assert all(m["source"] == "simulated" for m in played)
    if confed == "UEFA":
        assert c["coefficients"]["associations"] and c["places"]
        assert sum(p["places"] for p in c["places"]) == len(c["participants"])
        first = _get(client, f"/api/international/club/{confed}/{code}", season=c["seasons"][0]["season"])
        assert any(r["table"] for r in first["rounds"] if r["type"] == "league_phase")
    if confed == "AFC":
        assert {r["zone"] for r in c["rounds"] if r["zone"]} == {"W", "E"}
        assert "fixed" in c["coefficients"]["associations_status"]


def test_unknown_competition_and_unmodelled_confederation_are_reported(client):
    assert "error" in _get(client, "/api/international/club/UEFA/XYZ")
    assert "error" in _get(client, "/api/international/coefficients/ABC")


def test_coefficients_page(client):
    c = _get(client, "/api/international/coefficients/UEFA")
    assert c["associations"][0]["rank"] == 1 and c["associations_status"]


def test_club_international_record_links_back(client):
    c = _get(client, "/api/international/club/UEFA/UCL", season=2026)
    winner = c["history"][-1]["winner"]["id"] if c["history"][-1]["source"] == "simulated" else \
        next(h["winner"]["id"] for h in c["history"] if h["source"] == "simulated")
    rows = _get(client, f"/api/clubs/{winner}/international")["rows"]
    assert any(r["code"] == "UCL" and r["season"] == 2026 and r["winner"] for r in rows)
    assert all(r["basis"] for r in rows)


def test_national_team_tournaments_nations_league_and_ranking(client):
    h = _get(client, "/api/international")
    nt = [t for c in h["confederations"] for t in c["national_team_competitions"]]
    afcon = next(t for t in nt if t["name"] == "CAF Africa Cup of Nations")
    a = _get(client, f"/api/international/nt/{afcon['comp_id']}", season=2027)
    assert a["status"] == "PARTIAL" and a["start"] == "2027-06-19" and len(a["hosts"]) == 3
    assert a["groups"] and a["entrants"] and all(e["via"] for e in a["entrants"])
    assert a["qualifiers"] and a["source"]
    wc = next(t for t in nt if t["name"] == "FIFA World Cup")
    w = _get(client, f"/api/international/nt/{wc['comp_id']}")
    assert w["season"] == 2030 and w["phase"] == "planned" and len(w["automatic"]) >= 1
    n = _get(client, "/api/international/nations-league/UNL")
    assert n["season"] == 2026 and [x["league"] for x in n["leagues"]][:3] == ["A", "B", "C"] and n["source"]
    assert "error" in _get(client, "/api/international/nations-league/XYZ")
    r = _get(client, "/api/international/rankings", confed="CAF", size=10)
    assert r["rows"] and all(x["confed"] == "CAF" for x in r["rows"]) and r["as_of"]
    team = r["rows"][0]["team"]["id"]
    t = _get(client, f"/api/national-teams/{team}/international")
    assert t["ranking_history"] and isinstance(t["nations_league"], list)
