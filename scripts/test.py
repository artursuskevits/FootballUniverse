"""Test runner for the daily cycle (strategy: docs/TESTING.md). Run from the repo root with the venv Python:

  .venv\\Scripts\\python scripts\\test.py smoke              ~15 fast tests across all areas (seconds)
  .venv\\Scripts\\python scripts\\test.py fast               unit tests: everything without integration / slow / stress
  .venv\\Scripts\\python scripts\\test.py changed [BASE] [--deep]
        files changed vs BASE (default HEAD; untracked included): every test file that imports a changed module (all its tests,
        slow ones included) + smoke. The regression set widens to the whole fast set when conftest/pyproject or a core module
        (CORE below) changed, or a changed module has no test importing it. --deep: also tests reaching a changed module
        through other modules (transitive; a core change then selects most of the suite).
  .venv\\Scripts\\python scripts\\test.py integration        integration tests that are not slow
  .venv\\Scripts\\python scripts\\test.py full               the whole suite except stress (end of a stage / architecture change)
  .venv\\Scripts\\python scripts\\test.py stress             multi-season and load checks (minutes; FU_STRESS_WORLD=full = 190k world)
  .venv\\Scripts\\python scripts\\test.py files tests/test_x.py ...   given test files / node ids

Real data: integration, full, gameplay and stress run in REAL mode by default: scripts/preflight.py checks the legacy dataset (and, for
the full stress world, the pinned snapshot) before anything starts and a test that would skip FAILS (FU_REQUIRE_REAL=1). Choose the
other mode on purpose with `--data open` (real-data tests then skip and the banner says so). Stress defaults to the full pinned
world; `--stress-world test` picks the small test world. Also: `--manifest FILE` (checksums of data/), `--expect-commit SHA`.
The user's own saves folder is compared before and after.

Extra pytest arguments go after `--`, e.g. `scripts\\test.py full -- -n 4 --dist loadfile` (needs pytest-xdist) or `-- -x`.
Nothing is skipped or weakened here: modes only select tests by marker or by import.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
PKG = "footballuniverse"
MODES = {
    "smoke": ["-m", "smoke"],
    "fast": ["-m", "not integration and not slow and not stress"],
    "integration": ["-m", "integration and not slow and not stress"],
    "full": ["-m", "not stress"],
    # the director's game: career, knowledge, scouting, market and club business
    "gameplay": ["-m", "not stress", "tests/test_director.py", "tests/test_knowledge.py", "tests/test_planning.py", "tests/test_negotiation.py", "tests/test_owner_goals.py", "tests/test_living.py", "tests/test_preplay.py",
                 "tests/test_windows.py", "tests/test_economy2.py"],
    "stress": ["-m", "stress"],
}
# a change here can affect any test: `changed` then runs the fast set plus the affected tests
GLOBAL = {"tests/conftest.py", "pyproject.toml"}
# the simulation core: everything runs through it, so a change widens the regression set to `fast`
CORE = {f"{PKG}.{m}" for m in ("state", "sim", "systems", "persistence", "calendar", "ids", "rng", "events", "commands",
                                "invariants", "competitions", "schedule", "nations", "tables", "stages", "formats")}


def _git(*a) -> list[str]:
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True)
    return [x.strip().replace("\\", "/") for x in r.stdout.splitlines() if x.strip()]


def changed_files(base: str) -> list[str]:
    return sorted(set(_git("diff", "--name-only", base)) | set(_git("ls-files", "--others", "--exclude-standard")))


def _module(path: str) -> str | None:
    p = Path(path)
    if p.suffix != ".py" or p.parts[:2] != ("src", PKG):
        return None
    parts = list(p.with_suffix("").parts[1:])
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports(text: str) -> set[str]:
    """Modules of the package a test file imports (absolute imports; `from pkg.a import b` counts for pkg.a and pkg.a.b)."""
    out = set()
    for m in re.finditer(rf"^\s*from\s+({PKG}[\w.]*)\s+import\s+([^\n(]+|\([^)]*\))", text, re.M):
        mod = m.group(1)
        out.add(mod)
        for name in re.split(r"[,\s()]+", m.group(2)):
            name = name.split(" as ")[0].strip()
            if name:
                out.add(f"{mod}.{name}")
    for m in re.finditer(rf"^\s*import\s+({PKG}[\w.]*)", text, re.M):
        out.add(m.group(1))
    return out


def _src_importers() -> dict[str, set[str]]:
    """module -> modules of the package that import it (relative and absolute), for the transitive closure."""
    rev: dict[str, set[str]] = {}
    for f in (ROOT / "src" / PKG).rglob("*.py"):
        mod = _module(str(f.relative_to(ROOT)))
        pkg = mod if f.name == "__init__.py" else mod.rsplit(".", 1)[0]
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"^\s*from\s+(\.+)([\w.]*)\s+import\s+([^\n(]+|\([^)]*\))", text, re.M):
            up = pkg.split(".")
            up = up[: len(up) - (len(m.group(1)) - 1)]
            base = ".".join(up + ([m.group(2)] if m.group(2) else []))
            targets = {base} | {f"{base}.{n.split(' as ')[0].strip()}" for n in re.split(r"[,\s()]+", m.group(3)) if n.strip()}
            for t in targets:
                rev.setdefault(t, set()).add(mod)
        for t in _imports(text):
            rev.setdefault(t, set()).add(mod)
    return rev


def affected_tests(files: list[str], deep: bool = False) -> tuple[list[str], bool]:
    """Test files that import a changed module directly (default), or also through other modules (deep: transitive closure;
    a change in the simulation core then selects most of the suite, which is correct but slow)."""
    rev = _src_importers() if deep else {}
    mods = {m for m in map(_module, files) if m}
    todo, closure = list(mods), set(mods)
    while todo:                                                  # everything that (transitively) imports a changed module
        for imp in rev.get(todo.pop(), ()):
            if imp not in closure:
                closure.add(imp)
                todo.append(imp)
    tests = {f for f in files if f.startswith("tests/test_") and f.endswith(".py") and (ROOT / f).exists()}
    covered = set()
    for t in TESTS.glob("test_*.py"):
        hit = _imports(t.read_text(encoding="utf-8")) & closure
        if hit:
            tests.add(f"tests/{t.name}")
            covered |= hit
    widen = bool(GLOBAL & set(files)) or bool(mods & CORE) or bool(mods - covered)
    return sorted(tests), widen


def _option(argv: list[str], name: str, default=None):
    """Remove `--name value` from argv and return the value."""
    if name in argv:
        i = argv.index(name)
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return default


REAL_BY_DEFAULT = {"integration", "full", "gameplay", "stress"}


def main(argv: list[str]) -> int:
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    argv = list(argv)
    mode = argv[0] if argv else "smoke"
    data = _option(argv, "--data", "real" if mode in REAL_BY_DEFAULT else "open")
    stress_world = _option(argv, "--stress-world", "full")
    manifest = _option(argv, "--manifest")
    expect = _option(argv, "--expect-commit")
    sys.path.insert(0, str(ROOT / "scripts"))
    import preflight
    sys.path.insert(0, str(ROOT / "src"))
    try:
        rep = preflight.run(data, stress_world if mode == "stress" else None, Path(manifest) if manifest else None, expect)
    except preflight.PreflightError as e:
        print("PREFLIGHT FAILED:", e)
        return 3
    print("preflight:", json.dumps(rep, ensure_ascii=False), flush=True)
    saves_before = preflight.user_saves_state()
    if data == "real":
        os.environ["FU_REQUIRE_REAL"] = "1"
        os.environ["FU_LEGACY_DATA"] = str(preflight.legacy_dir())
        if mode == "stress" and stress_world == "full":
            os.environ["FU_STRESS_WORLD"] = "full"
    else:
        os.environ["FU_REQUIRE_REAL"] = "0"
    rc = _dispatch(mode, argv, extra)
    if preflight.user_saves_state() != saves_before:
        print("PREFLIGHT: THE USER'S SAVES FOLDER CHANGED DURING THE RUN")
        return rc or 4
    return rc


def _dispatch(mode: str, argv: list[str], extra: list[str]) -> int:
    py = [sys.executable, "-m", "pytest"]
    if mode in MODES:
        cmd = py + MODES[mode]
        if mode in ("fast", "integration", "full", "stress"):              # every long run keeps its durations
            report = ROOT / "experiments" / "results" / f"durations_{mode}.txt"
            report.parent.mkdir(parents=True, exist_ok=True)
            extra = ["--durations=50", *extra]
            print(" ".join(cmd[2:] + extra), flush=True)
            with report.open("w", encoding="utf-8") as out:
                p = subprocess.Popen(cmd + extra, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace")
                for line in p.stdout:
                    print(line, end="", flush=True)
                    out.write(line)
            return p.wait()
    elif mode == "files":
        cmd = py + argv[1:]
    elif mode == "changed":
        deep = "--deep" in argv
        pos = [a for a in argv[1:] if a != "--deep"]
        files = changed_files(pos[0] if pos else "HEAD")
        tests, global_change = affected_tests(files, deep)
        print(f"changed: {len(files)} files -> {len(tests)} affected test files" + f"; regression set: {'fast' if global_change else 'smoke'}")
        for t in tests:
            print("  ", t)
        # 1) the affected test files completely (all size classes, slow included; stress only on demand)
        # 2) the regression set: smoke, or the whole fast set (core / conftest / pyproject / a module no test imports changed)
        runs = ([py + ["-m", "not stress"] + tests] if tests else []) + [py + MODES["fast" if global_change else "smoke"]]
        rc = 0
        for c in runs:
            print(" ".join(c[2:] + extra), flush=True)
            rc = subprocess.run(c + extra, cwd=ROOT).returncode or rc
        return rc
    else:
        print(__doc__)
        return 2
    print(" ".join(cmd[2:] + extra), flush=True)
    return subprocess.run(cmd + extra, cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
