"""A run that is meant to use the real data cannot pass by skipping, and its preflight refuses a missing dataset or snapshot."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preflight  # noqa: E402


def _run_probe(require: str):
    env = {**os.environ, "FU_REQUIRE_REAL": require}
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "tests/probes/probe_skip.py"],
                          cwd=ROOT, env=env, capture_output=True, text=True)


def test_a_skip_fails_when_real_data_is_required():
    r = _run_probe("1")
    assert r.returncode != 0 and "requires the real data" in r.stdout


def test_a_skip_stays_a_skip_in_the_chosen_open_mode():
    r = _run_probe("0")
    assert r.returncode in (0, 5) and "skipped" in r.stdout


def test_open_mode_says_so_and_needs_no_data(monkeypatch):
    rep = preflight.run("open", None)
    assert "OPEN MODE" in rep["note"] and "legacy" not in rep


def test_real_mode_without_the_legacy_dataset_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setenv("FU_LEGACY_DATA", str(tmp_path))
    with pytest.raises(preflight.PreflightError, match="legacy dataset"):
        preflight.run("real", None)


def test_the_full_stress_world_needs_its_snapshot(monkeypatch, tmp_path):
    from footballuniverse.db import realdata
    monkeypatch.setattr(preflight, "legacy_available", lambda: True)
    monkeypatch.setattr(preflight, "legacy_dir", lambda: tmp_path)
    monkeypatch.setenv("FU_TM_SNAPSHOT", str(tmp_path / "none.json"))
    with pytest.raises(preflight.PreflightError, match="snapshot not found"):
        preflight.run("real", "full")
    assert realdata  # imported to make the dependency explicit


def test_the_user_saves_folder_is_never_the_test_folder(monkeypatch):
    monkeypatch.setenv("FU_SAVES", str(ROOT / "saves"))
    with pytest.raises(preflight.PreflightError, match="saves"):
        preflight.run("open", None)


def test_manifest_detects_a_changed_file(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.txt").write_text("one")
    m = tmp_path / "m.sha256"
    m.write_text("\n".join(preflight.manifest_lines(data)) + "\n")
    assert preflight.check_manifest(data, m)["files"] == 1
    (data / "a.txt").write_text("two")
    with pytest.raises(preflight.PreflightError, match="changed"):
        preflight.check_manifest(data, m)
