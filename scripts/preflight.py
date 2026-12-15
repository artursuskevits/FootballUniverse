"""Checks made before a test run that is supposed to use the real data (docs/TESTING.md, "Real data and preflight").

A run that needs real data must never turn into a run on a small world because something was missing, and a skipped test
must not pass for a checked one. Two modes, chosen on purpose:

  real  FU_LEGACY_DATA (or ..\\FootballGame\\data) holds the legacy dataset and the pinned Transfermarkt snapshot is complete.
        Anything missing is an error here, and tests that would skip fail in the run (tests/conftest.py, FU_REQUIRE_REAL=1).
  open  open data and the synthetic worlds only. Real-data tests are EXPECTED to skip; the banner says so.

Usage:  .venv\\Scripts\\python scripts\\preflight.py [--data real|open] [--stress-world full|test] [--manifest FILE]
                                                    [--expect-commit SHA] [--write-manifest FILE]
The manifest is a list of `sha256 *./relative/path` lines for the pinned data folder (the format of `sha256sum`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_FULL_CLUBS = 9000            # the pinned full snapshot builds 9,026 clubs and 196,029 real persons (2026-12-14)
MIN_FULL_REAL_PERSONS = 190000


class PreflightError(Exception):
    pass


def _git(*a) -> str:
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def code_version() -> dict:
    dirty = [ln for ln in _git("status", "--porcelain", "--", "src", "tests", "scripts", "pyproject.toml").splitlines()]
    return {"commit": _git("rev-parse", "HEAD") or "unknown (not a git checkout)", "dirty_files": len(dirty), "dirty": dirty[:10]}


def legacy_dir() -> Path:
    from footballuniverse.db import realdata
    return realdata.default_legacy_dir()


def legacy_available() -> bool:
    from footballuniverse.db import realdata
    return realdata.available()


def snapshot_info(verify_hashes: bool = True) -> dict:
    """The pinned snapshot the full stress world is built from: file, creation time, listed files present (and their hashes)."""
    from footballuniverse.db import tm_world
    f = Path(os.environ["FU_TM_SNAPSHOT"]) if os.environ.get("FU_TM_SNAPSHOT", "").lower() not in ("", "off", "0", "none") \
        else tm_world.snapshot_dir() / "latest.json"
    if not f.is_file():
        raise PreflightError(f"pinned snapshot not found: {f}")
    meta = json.loads(f.read_text(encoding="utf-8"))
    raw = Path(meta["dir"])
    missing, wrong = [], []
    for name, digest in meta["files"].items():
        p = raw / name
        if not p.is_file():
            missing.append(name)
        elif verify_hashes and hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            wrong.append(name)
    if missing or wrong:
        raise PreflightError(f"snapshot {f}: {len(missing)} files missing {missing[:3]}, {len(wrong)} with another hash {wrong[:3]}")
    return {"file": str(f), "created": meta["created"], "files": len(meta["files"]), "raw_dir": str(raw), "hashes_checked": verify_hashes}


def read_manifest(path: Path) -> dict[str, str]:
    out = {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            digest, name = ln.split(None, 1)
            out[name.strip().lstrip("*").removeprefix("./").replace("\\", "/")] = digest
    return out


def manifest_lines(folder: Path) -> list[str]:
    return [f"{hashlib.sha256(p.read_bytes()).hexdigest()} *./{p.relative_to(folder).as_posix()}"
            for p in sorted(folder.rglob("*")) if p.is_file()]


def check_manifest(folder: Path, manifest: Path) -> dict:
    want = read_manifest(manifest)
    have = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    missing = sorted(set(want) - set(have))
    extra = sorted(set(have) - set(want))
    wrong = [n for n in want if n in have and hashlib.sha256(have[n].read_bytes()).hexdigest() != want[n]]
    if missing or wrong or extra:
        raise PreflightError(f"data differs from {manifest}: {len(missing)} missing {missing[:3]}, {len(wrong)} changed {wrong[:3]}, "
                             f"{len(extra)} new {extra[:3]}")
    return {"manifest": str(manifest), "files": len(want)}


def user_saves_state() -> dict:
    """What is in the user's own saves folder (name, size, mtime): compared after the run to prove nothing touched it."""
    d = ROOT / "saves"
    if not d.exists():
        return {}
    return {p.relative_to(d).as_posix(): (p.stat().st_size, int(p.stat().st_mtime)) for p in d.rglob("*") if p.is_file()}


def run(data: str, stress_world: str | None, manifest: Path | None = None, expect_commit: str | None = None,
        verify_hashes: bool = True) -> dict:
    if data not in ("real", "open"):
        raise PreflightError(f"--data must be real or open, not {data!r}")
    rep: dict = {"data_mode": data, "code": code_version()}
    if expect_commit and not rep["code"]["commit"].startswith(expect_commit):
        raise PreflightError(f"code is {rep['code']['commit'][:10]}, expected {expect_commit}")
    saves = os.environ.get("FU_SAVES")
    if saves and Path(saves).resolve() == (ROOT / "saves").resolve():
        raise PreflightError("FU_SAVES points at the user's saves folder; tests must use their own")
    rep["saves"] = "tests use a fresh temporary folder (tests/conftest.py); the user's saves folder is compared after the run"
    if data == "open":
        rep["note"] = "OPEN MODE (chosen): tests that need the real data are expected to skip"
        return rep
    if not legacy_available():
        raise PreflightError(f"real data requested but the legacy dataset is not at {legacy_dir()} (set FU_LEGACY_DATA)")
    rep["legacy"] = str(legacy_dir())
    pinned = ROOT / "data"
    if manifest:
        rep["manifest"] = check_manifest(pinned, manifest)
    if stress_world == "full":
        rep["snapshot"] = snapshot_info(verify_hashes)
        rep["expects"] = f">= {MIN_FULL_CLUBS} clubs and >= {MIN_FULL_REAL_PERSONS} real persons (checked when the world is built)"
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="real", choices=["real", "open"])
    ap.add_argument("--stress-world", default="full", choices=["full", "test"])
    ap.add_argument("--manifest")
    ap.add_argument("--write-manifest")
    ap.add_argument("--expect-commit")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    if a.write_manifest:
        Path(a.write_manifest).write_text("\n".join(manifest_lines(ROOT / "data")) + "\n", encoding="utf-8")
        print("manifest written:", a.write_manifest)
        return 0
    try:
        rep = run(a.data, a.stress_world, Path(a.manifest) if a.manifest else None, a.expect_commit)
    except PreflightError as e:
        print("PREFLIGHT FAILED:", e)
        return 3
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
