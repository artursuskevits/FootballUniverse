"""Owner objectives, discussions and the season review."""
import json

import numpy as np
import pytest

from footballuniverse import director as D, owner_goals as OG
from footballuniverse.db.modes import create_world
from footballuniverse.ids import Kind
from footballuniverse.sim import Simulation


def _career(position):
    w = create_world("synthetic", "small", 3)[0]
    Simulation(w).run_days(2)
    ct = w.tables["clubs"]
    top = np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    order = top[np.argsort(-ct.cols["reputation"][top])]
    D.create(w, "Goal Director", 41, "ENG", "scout", int(ct.id[order[int(position * (len(order) - 1))]]))
    return w


@pytest.fixture(scope="module")
def big():
    return _career(0.0)


def test_objectives_differ_with_the_club(big):
    small = _career(0.98)
    a, b = OG.objectives(big), OG.objectives(small)
    assert a and b
    assert [(o["kind"], o["target"]) for o in a] != [(o["kind"], o["target"]) for o in b]
    assert "avoid relegation" not in [o["kind"] for o in a]


def test_discussion_changes_expectations_or_costs_trust(big):
    w = big
    before = {o["kind"]: o["target"] for o in OG.objectives(w)}
    st = w.tables["staff"]
    from footballuniverse import staff
    s = staff.row_of(w, D.user_person_id(w))
    trust = int(st.cols["m_owner"][s])
    out = OG.discuss(w, "lower expectations")
    assert out["answer"] in ("agrees", "compromise", "refuses")
    if out["answer"] == "refuses":
        assert int(st.cols["m_owner"][s]) < trust
    else:
        assert {o["kind"]: o["target"] for o in OG.objectives(w)} != before
    with pytest.raises(D.DirectorError):
        OG.discuss(w, "lower expectations")
    with pytest.raises(D.DirectorError):
        OG.discuss(w, "buy me a yacht")


def test_season_review_splits_the_work_into_areas(big):
    w = big
    season = int(w.tables["assocs"].cols["season_year"][0])
    r = OG.season_review(w, season)
    assert set(r["areas"]) == set(OG.AREAS) and all(0 <= v <= 100 for v in r["areas"].values())
    assert r["goals"] and r["owner"] and r["tasks"]
    assert D.career(w)["reviews"][-1]["season"] == season
    assert any(m["title"] == "Season review is ready" for m in D.career(w)["inbox"])
    json.dumps(r)                                    # it travels to the browser and into the save


def test_objectives_and_review_survive_saving(big, tmp_path):
    from footballuniverse.persistence import load_world, save_world
    save_world(big, tmp_path / "s")
    again = load_world(tmp_path / "s")
    again = again[0] if isinstance(again, tuple) else again
    assert again.meta["career"]["objectives"] == json.loads(json.dumps(big.meta["career"]["objectives"]))
    assert again.meta["career"]["reviews"][-1]["overall"] == big.meta["career"]["reviews"][-1]["overall"]


def test_no_continental_target_where_there_is_no_continental_competition():
    w = _career(0.0)
    assert not w.meta.get("intl")
    assert "continental football" not in [o["kind"] for o in OG.objectives(w)]


def test_finishing_where_expected_is_not_a_total_failure_when_the_stretch_target_is_missed():
    def judged(place_below_expected):
        w = _career(0.0)
        c = D.career(w)
        crow = w.tables["clubs"].row(int(c["club_id"]))
        expected = OG._division(w, crow)[1]
        season = int(w.tables["assocs"].cols["season_year"][0])
        place = expected + place_below_expected
        c["objectives"] = [{"kind": "league position", "target": expected - 1, "weight": 3.0, "seasons_left": 1, "seasons": 1,
                            "club_id": int(c["club_id"]), "set": w.calendar.today, "done": False}]
        w.tables["season_results"].append(w.ids.allocate_many(Kind.RECORD, 1), club_id=int(c["club_id"]), season=season,
                                          comp_id=int(w.tables["clubs"].cols["comp_id"][crow]), pos=place)
        return OG.season_review(w, season)["overall"]

    assert judged(0) - judged(3) >= 20

