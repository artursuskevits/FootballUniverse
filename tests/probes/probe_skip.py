"""Run only by tests/test_real_guard.py (never collected by name): a test that skips."""
import pytest


def test_skips_for_missing_data():
    pytest.skip("legacy dataset not present")
