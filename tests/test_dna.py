"""Football DNA Engine, model dna-1: consistency with the simulated level, determinism, roles and diversity, source facts,
saves (including an older schema), and no hidden value in the public view. Synthetic world."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from footballuniverse import dna
from footballuniverse.api.app import create_app
from footballuniverse.db.generator import generate_world
from footballuniverse.persistence import load_world, save_world
from footballuniverse.state import ROLE_PLAYER


@pytest.fixture(scope="module")
def world():
    w, cat = generate_world("tiny", seed=5)
    return w, cat


def _players(w, n=1500):
    pt = w.tables["persons"]
    return pt.ids()[pt.col("role") == ROLE_PLAYER][:n]


def test_profiles_follow_the_simulated_level_and_stay_in_range(world):
    w, _ = world
    p = dna.profiles(w, _players(w))
    pt = w.tables["persons"]
    ca = np.array([pt.cols["ability"][pt.row(int(i))] for i in p["ids"]]) / 10.0
    mean = (p["values"] * p["weights"]).sum(1) / p["weights"].sum(1)
    assert p["values"].min() >= 1 and p["values"].max() <= 20 and p["hidden"].min() >= 1 and p["hidden"].max() <= 20
    assert np.abs(mean - np.clip(ca, 1, 20)).mean() < 0.15 and np.abs(mean - np.clip(ca, 1, 20)).max() < 1.0


def test_deterministic_by_id_and_seed_and_independent_of_batch(world):
    w, _ = world
    ids = _players(w, 50)
    a, b = dna.profiles(w, ids), dna.profiles(w, ids[::-1])
    assert np.allclose(a["values"], b["values"][::-1]) and (a["hidden"] == b["hidden"][::-1]).all()
    other, _c = generate_world("tiny", seed=6)
    assert not np.allclose(a["hidden"], dna.profiles(other, _players(other, 50))["hidden"])


def test_roles_shape_attributes_and_players_differ(world):
    w, _ = world
    p = dna.profiles(w, _players(w))
    v = p["values"]
    col = lambda a: v[:, dna.VISIBLE.index(a)]                      # noqa: E731
    role = np.array(dna.ROLES)[p["role"]]
    assert col("reflexes")[role == "GK"].mean() > col("reflexes")[role != "GK"].mean() + 6
    assert col("finishing")[role == "ST"].mean() > col("finishing")[role == "CB"].mean() + 4
    assert col("tackling")[role == "CB"].mean() > col("tackling")[role == "ST"].mean() + 4
    assert col("passing")[role == "CM"].std() > 1.0                  # not one template
    assert len({a[0][0] for a, r in zip(p["archetypes"], role) if r == "ST"}) >= 3


def test_source_facts_are_used_and_survive_a_save(world, tmp_path):
    w, _ = world
    pid = int(_players(w, 1)[0])
    w.tables["dna"].append(np.array([pid]), role=dna.role_from_detail("Centre-Forward"), height=199, foot=1, tier=3)
    p = dna.public_profile(w, pid, 0.0)
    assert (p["role"], p["height_cm"], p["foot"]) == ("ST", 199, "left") and p["data_tier"].startswith("C")
    save_world(w, tmp_path / "s")
    w2, _v = load_world(tmp_path / "s")
    assert w2.state_hash() == w.state_hash() and dna.public_profile(w2, pid, 0.0) == p


def test_attach_facts_skips_generated_people(world):
    w, cat = generate_world("tiny", seed=7)
    assert dna.attach_facts(w, cat) == 0 and w.tables["dna"].n == 0


def test_public_view_hides_true_values_and_the_api_shows_no_hidden_trait(world, tmp_path):
    w, _ = world
    ids = _players(w, 60)
    truth = dna.profiles(w, ids)["values"]
    exact = total = 0
    for i, pid in enumerate(ids.tolist()):
        shown = dna.public_profile(w, pid, 1.0)["attributes"]
        for block in shown.values():
            for a, x in block.items():
                total += 1
                exact += int(x == int(np.rint(truth[i, dna.VISIBLE.index(a)])))
    assert exact / total < 0.35
    app = create_app(tmp_path / "saves", static_dir=tmp_path / "nostatic")
    app.state.session.set_world(w, "dna")
    with TestClient(app) as c:
        j = c.get(f"/api/persons/{int(ids[5])}")
        assert j.status_code == 200
        body = j.json()
        assert body["profile"]["attributes"] and body["profile"]["model"] == dna.MODEL_VERSION
        text = j.text
        for word in dna.HIDDEN + ('"ability"', '"potential"'):
            assert word not in text, word
