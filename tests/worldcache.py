"""Cache of deterministic synthetic test worlds: build and simulate once, give every test its own freshly loaded copy.

Only for tests that need a world in a state ("after N days") and do not test how that state is produced. Generator,
determinism, save/load and migration tests build and simulate directly and must not use this.

The key covers the whole package source and its data files (so any change to code or regulations makes a new state), the save
schema, Python and NumPy versions, and the parameters. Only synthetic worlds are cached: they read no local data.
A state is continued from the nearest earlier cached day of the same trajectory (save/load continuation is itself tested).
``FU_TEST_CACHE=off`` disables the cache.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import uuid
from functools import lru_cache
from pathlib import Path

import numpy as np

from footballuniverse import intl
from footballuniverse.db.generator import generate_world
from footballuniverse.events import EventStore
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".pytest_cache" / "worlds"
KEEP_KEYS = 3                                   # source versions whose states are kept


@lru_cache(maxsize=1)
def source_key() -> str:
    h = hashlib.sha256(f"{SCHEMA_VERSION}|{platform.python_version()}|{np.__version__}".encode())
    pkg = ROOT / "src" / "footballuniverse"
    for f in sorted(pkg.rglob("*")):
        if f.is_file() and f.suffix in (".py", ".json", ".txt"):
            h.update(f.relative_to(pkg).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


def _build(scale: str, seed: int, confeds):
    w, _cat = generate_world(scale, seed=seed)
    if confeds != "none":
        intl.setup(w, **({} if confeds is None else {"confeds": tuple(confeds)}))
    return w


def _prune() -> None:
    keys = sorted((p for p in CACHE.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in keys[KEEP_KEYS:]:
        shutil.rmtree(old, ignore_errors=True)


def _fresh(target: Path):
    """The cached state as a world that was never saved: its whole history is still pending, as after simulating it here.
    Without this, tests that look at what happened would find an empty list."""
    w = load_world(target)[0]
    store = EventStore(target / "events.db")
    history = store.query(limit=10**9)
    store.close()
    assert not history or history[-1].seq == w.events.last_seq
    w.events._pending, w.events.persisted_seq, w.log_home = history, 0, None
    return w


def world_after(days: int, *, scale: str = "small", seed: int = 3, confeds=None):
    """A private copy of the synthetic world ``(scale, seed, international setup)`` after ``days`` simulated days.
    ``confeds``: None = every confederation, a tuple = those only, "none" = no international competitions."""
    if os.environ.get("FU_TEST_CACHE", "").lower() == "off":
        w = _build(scale, seed, confeds)
        Simulation(w).run_days(days)
        return w
    params = json.dumps([scale, seed, confeds if isinstance(confeds, str) or confeds is None else list(confeds)])
    base = CACHE / source_key() / hashlib.sha256(params.encode()).hexdigest()[:12]
    target = base / f"d{days}"
    if target.is_dir():
        return _fresh(target)
    earlier = sorted((int(p.name[1:]) for p in base.glob("d*") if p.name[1:].isdigit() and int(p.name[1:]) < days), reverse=True)
    if earlier:
        w, done = _fresh(base / f"d{earlier[0]}"), earlier[0]
    else:
        w, done = _build(scale, seed, confeds), 0
    Simulation(w).run_days(days - done)
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / f"tmp-{uuid.uuid4().hex}"
    save_world(w, tmp)
    try:
        tmp.rename(target)                      # atomic; another worker may have been first
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
    _prune()
    return _fresh(target)
