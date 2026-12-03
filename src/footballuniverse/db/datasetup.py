"""Reproducibility of the real-data base on a fresh checkout (the ``data/`` folder is git-ignored).

    python -m footballuniverse.db.datasetup status     # what is present / pinned / compatible
    python -m footballuniverse.db.datasetup fetch      # clone the open datasets at their PINNED commits + restore the Wikidata snapshot
    python -m footballuniverse.db.datasetup verify     # checksums of snapshots, commits of clones
    python -m footballuniverse.db.datasetup build      # build the real-history database
    python -m footballuniverse.db.datasetup pin        # (maintainer) refresh pins/checksums from the local state

Only openly licensed data is fetched or redistributed (all CC0 here). The Transfermarkt-derived real-player snapshot of the legacy
project is private/local and is NEVER fetched or published; without it the ``real`` mode still builds a world from the open data
(clubs and divisions with labelled synthetic squads) - see docs/REPRODUCIBILITY.md.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "data_sources" / "manifest.json"
DATA = ROOT / "data"


def _git(*a, cwd=None) -> str:
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, timeout=600)
    if p.returncode:
        raise RuntimeError(f"git {' '.join(a)}: {p.stderr.strip()[:200]}")
    return p.stdout.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _local(src: dict) -> Path:
    return ROOT / src["local"]


def status() -> list:
    out = []
    for s in load()["sources"]:
        row = {"id": s["id"], "licence": s["licence"], "redistributable": s["redistributable"], "state": "n/a", "detail": ""}
        if s["kind"] == "git":
            p = _local(s)
            if not (p / ".git").exists():
                row["state"], row["detail"] = "missing", "run: datasetup fetch"
            else:
                head = _git("rev-parse", "HEAD", cwd=p)
                row["state"] = "ok" if head == s["commit"] else "other-version"
                row["detail"] = f"local {head[:10]} / pinned {s['commit'][:10]}"
        elif s["kind"] == "snapshot":
            f = ROOT / s["file"]
            if not f.exists():
                row["state"], row["detail"] = "missing", "snapshot file absent"
            else:
                row["state"] = "ok" if sha256(f) == s["sha256"] else "checksum-mismatch"
                row["detail"] = f"{f.name} {sha256(f)[:12]}"
        elif s["kind"] == "revisions":
            f = ROOT / s["file"]
            if not f.exists():
                row["state"], row["detail"] = "missing", "revision list absent"
            else:
                row["state"] = "ok" if sha256(f) == s["sha256"] else "checksum-mismatch"
                n = len(json.loads(f.read_text(encoding="utf-8"))["squads"])
                have = len(list((ROOT / s["restore_to"] / "squads").glob("*.json"))) if (ROOT / s["restore_to"] / "squads").exists() else 0
                row["detail"] = f"{n} pinned revisions, {have} cached locally (rebuild: {s['rebuild']})"
        elif s["kind"] == "private-local":
            from . import realdata
            row["state"] = "present" if realdata.available() else "absent"
            row["detail"] = s["note"]
        out.append(row)
    return out


def fetch() -> list:
    log = []
    for s in load()["sources"]:
        if s["kind"] == "git":
            p = _local(s)
            if not (p / ".git").exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                _git("init", str(p))
                _git("remote", "add", "origin", s["url"], cwd=p)
            if _has_head(p) and _git("rev-parse", "HEAD", cwd=p) == s["commit"]:
                log.append((s["id"], "already at pinned commit"))
                continue
            _git("fetch", "--depth", "1", "origin", s["commit"], cwd=p)
            _git("checkout", "-q", "FETCH_HEAD", cwd=p)
            log.append((s["id"], f"checked out {s['commit'][:10]}"))
        elif s["kind"] == "snapshot":
            f = ROOT / s["file"]
            if not f.exists():
                log.append((s["id"], "snapshot file missing in the repository"))
                continue
            if sha256(f) != s["sha256"]:
                raise RuntimeError(f"{f}: checksum mismatch - refusing to unpack")
            dest = ROOT / s["restore_to"]
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    if n.endswith(".json") and "/" not in n and not (dest / n).exists():      # never overwrite local caches
                        z.extract(n, dest)
            log.append((s["id"], f"restored into {s['restore_to']}"))
        elif s["kind"] == "revisions":
            log.append((s["id"], f"not auto-fetched (network, rate-limited source); to rebuild the pinned revisions run: {s['rebuild']}"))
        else:
            log.append((s["id"], "not fetched (private/local)"))
    return log


def _has_head(p: Path) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=p, capture_output=True).returncode == 0


def verify() -> list:
    bad = [r for r in status() if r["state"] in ("checksum-mismatch", "other-version")]
    return bad


def compat() -> dict:
    """Compatibility of the local sources with the importers (parsers run on real files, not only on version numbers)."""
    from . import openfootball, wikidata
    res = {"openfootball": openfootball.available(), "wikidata_schema": wikidata.SCHEMA}
    d = wikidata.default_dir()
    res["wikidata_season_files"] = len(list(d.glob("seasons_*.json"))) if d.exists() else 0
    res["wikidata_membership_files"] = len(list(d.glob("clubs_*.json"))) if d.exists() else 0
    return res


def pin() -> dict:
    """Maintainer: record the commits of the local clones and the checksum of the Wikidata snapshot in the manifest."""
    m = load()
    for s in m["sources"]:
        if s["kind"] == "git" and (_local(s) / ".git").exists():
            s["commit"] = _git("rev-parse", "HEAD", cwd=_local(s))
        if s["kind"] == "snapshot":
            src = ROOT / s["restore_to"]
            f = ROOT / s["file"]
            f.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
                for p in sorted(src.glob("*.json")):
                    z.write(p, p.name)
            s["sha256"] = sha256(f)
            s["files"] = len(list(src.glob("*.json")))
        if s["kind"] == "revisions":
            from . import wikisquads
            f = ROOT / s["file"]
            f.write_text(json.dumps(wikisquads.revision_manifest(), indent=1, ensure_ascii=False) + chr(10), encoding="utf-8")
            s["sha256"] = sha256(f)
    MANIFEST.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return m


def main(argv=None) -> int:
    cmd = (argv or sys.argv[1:] or ["status"])[0]
    if cmd == "status":
        for r in status():
            print(f"{r['state']:<18}{r['id']:<28}{r['licence']:<12}{r['detail']}")
        print("compatibility:", json.dumps(compat()))
    elif cmd == "fetch":
        for i, msg in fetch():
            print(f"{i:<28}{msg}")
    elif cmd == "verify":
        bad = verify()
        print("OK" if not bad else json.dumps(bad, indent=1))
        return 1 if bad else 0
    elif cmd == "build":
        from . import history
        print(json.dumps(history.build_all(), indent=1))
    elif cmd == "pin":
        print("pinned", len(pin()["sources"]), "sources")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
