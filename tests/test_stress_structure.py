"""Seconds-long checks that the stress tests still expect what the regulations say. They add to the stress run, they do not
replace it."""
import json
import os
from pathlib import Path

import pytest

import stress_expectations as X
from footballuniverse import intl
from footballuniverse.db.generator import generate_world
from footballuniverse.sim import Simulation


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("small", seed=3)
    intl.setup(w)
    Simulation(w).run_days(2)
    return w


def test_confederations_and_competitions_are_the_expected_ones(world):
    assert set(world.meta["intl"]["confeds"]) == X.CONFEDS
    for confed, codes in X.COMPETITIONS.items():
        reg = intl.regulation(world, confed)
        assert codes <= set(reg["competitions"]), confed
        assert reg["version"] and reg["checked_on"]


def test_expected_seasons_start_where_the_regulations_start(world):
    """A real world plays from the first season its regulation data covers (preplay); the stress expectations must say so."""
    for confed in ("CONMEBOL", "CONCACAF"):
        first = intl.regulation(world, confed)["valid_seasons"][0]
        expected = sorted(int(k.split(":")[1]) for k in X.FINISHED_EDITIONS if k.startswith(confed))
        assert expected == list(range(first, first + X.STRESS_SEASONS)), (confed, first, expected)
    assert intl.regulation(world, "UEFA")["valid_seasons"][1] >= X.UEFA_SEASONS[0]
    assert len(X.UEFA_SEASONS) == X.STRESS_SEASONS


def test_pinned_full_snapshot_is_complete_when_it_is_asked_for():
    if os.environ.get("FU_STRESS_WORLD") != "full":
        pytest.skip("only for a full-world stress run (FU_STRESS_WORLD=full)")
    from footballuniverse.db import tm_world
    os.environ.pop("FU_NET_STATE", None)
    latest = tm_world.snapshot_dir() / "latest.json"
    assert latest.exists(), latest
    meta = json.loads(latest.read_text(encoding="utf-8"))
    raw = Path(meta["dir"])
    assert meta["files"]
    missing = [name for name in meta["files"] if not (raw / name).is_file()]
    assert not missing, (len(missing), missing[:5])
