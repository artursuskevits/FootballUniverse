"""v0.5: the world trend pages show recorded history only, and nothing hidden."""
import json

import pytest

from footballuniverse.api import world_views as WV
from worldcache import world_after

pytestmark = pytest.mark.slow


def test_dashboard_and_histories_come_from_recorded_seasons():
    w = world_after(800)
    d = WV.dashboard(w, "league_rep", 10)
    assert d["countries"]["leaders"] and len(d["countries"]["years"]) >= 2
    assert d["richest"] and d["exporters"] is not None
    year = d["population"][-1]
    assert year["professional"] > 0 and year["unattached_amateur"] <= year["amateur"]
    leader = d["countries"]["leaders"][0]
    h = WV.country_history(w, leader["id"])
    assert h["series"]["league_rep"][-1] == leader["now"]
    club = d["richest"][0]["id"]
    c = WV.club_history(w, club)
    assert c["years"] and c["years"][-1]["reputation"] >= 1
    text = json.dumps([d, h, c])
    for hidden in ("potential", "ability", "youth_index", "cohort", "level_anchor"):
        assert hidden not in text
    assert WV.dashboard(w, "no such measure", 1)["countries"]["metric"] == "league_rep"
