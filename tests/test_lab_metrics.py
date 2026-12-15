"""The long-term lab must really read what the world recorded (the continental champions metric came out empty in v0.5)."""
import importlib.util
from pathlib import Path

import pytest

from worldcache import world_after

pytestmark = pytest.mark.slow


def _lab():
    spec = importlib.util.spec_from_file_location("v05_lab", Path(__file__).resolve().parents[1] / "experiments" / "v05_lab.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_continental_champions_are_collected_from_finished_tournaments():
    w = world_after(900)
    got = _lab().snapshot(w, 0, 0.0)["continental_champions"]
    history = w.meta["intl"]["history"]
    assert got and set(got) <= set(history)
    for key, row in got.items():
        titles = [r for r in history[key] if r[1]]
        assert row["titles"] == len(titles) and 1 <= row["distinct"] <= row["titles"] and 0 < row["top_share"] <= 1
