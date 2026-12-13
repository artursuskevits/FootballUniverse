"""Academy plans and history, personal news, open tasks and the director's career record."""
import json

import numpy as np
import pytest

from footballuniverse import director as D, living as LV
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation


@pytest.fixture(scope="module")
def world():
    w = create_world("synthetic", "small", 3)[0]
    Simulation(w).run_days(2)
    ct = w.tables["clubs"]
    top = np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    D.create(w, "Living Director", 41, "ENG", "scout", int(ct.id[top[np.argsort(-ct.cols["reputation"][top])][3]]))
    Simulation(w).run_days(75)
    return w


def test_academy_shows_ranges_readiness_and_no_hidden_values(world):
    a = LV.academy_overview(world)
    assert a["players"] and sum(a["groups"].values()) == len(a["players"])
    p = a["players"][0]
    assert p["level"][0] <= p["level"][1] and p["readiness"] and p["advice"]
    blob = json.dumps(a)
    assert '"ability"' not in blob


def test_development_plan_is_reviewed_when_due(world):
    pid = LV.academy_overview(world)["players"][0]["id"]
    LV.set_development_plan(world, pid, "rotation", 900, months=1)
    with pytest.raises(D.DirectorError):
        LV.set_development_plan(world, pid, "captain")
    D.career(world)["dev_plans"][str(pid)]["review_day"] = world.calendar.today
    LV.review_plans(world)
    assert any("development plan" in m["title"] for m in D.career(world)["inbox"])


def test_news_is_about_what_the_director_cares_about_and_can_be_turned_off(world):
    n = LV.personal_news(world)
    assert all(r["why"] for r in n["rows"])
    LV.set_news_level(world, "important")
    assert all(r["important"] for r in LV.personal_news(world)["rows"])
    LV.set_news_level(world, "off")
    assert LV.personal_news(world)["rows"] == []
    LV.set_news_level(world, "all")


def test_tasks_history_and_career_record(world):
    tasks = LV.tasks(world)
    assert all(t["count"] > 0 and t["link"].startswith("/director/") for t in tasks)
    h = LV.academy_history(world)
    assert h["graduates"] >= 0 and len(h["players"]) <= 60
    r = LV.career_record(world)
    assert len(r["spells"]) == 1 and r["spells"][0]["to"] is None
    D.leave(world, "resigned")
    after = LV.career_record(world)["spells"][0]
    assert after["left"] == "resigned" and after["to"]
