"""Test processes must not reach the player's saved games."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_tests_get_their_own_saves_folder():
    assert Path(os.environ["FU_SAVES"]).resolve() != (ROOT / "saves").resolve()


def test_the_qa_server_refuses_the_players_folder():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "qa_server.py"), str(ROOT / "saves")], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 2 and "refused" in r.stdout
