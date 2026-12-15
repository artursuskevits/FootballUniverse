"""Reliable world persistence.

Layout of a world directory::

    <root>/events.db                       SQLite append-only event log
    <root>/CURRENT                         name of the newest complete snapshot (atomically replaced)
    <root>/snapshots/<name>/arrays.npz     entity tables
    <root>/snapshots/<name>/meta.json      calendar, rng states, id counters, string columns, event chain head, state hash
    <root>/snapshots/<name>/MANIFEST.json  SHA-256 + size of every file in the snapshot

Save protocol: append pending events (committed) -> write snapshot into ``.tmp_<name>`` and fsync -> write manifest ->
rename dir -> atomically replace CURRENT. A crash at any point leaves the previous snapshot intact; ``load_world``
ignores temp dirs, verifies manifest/hashes/event chain and falls back to the previous snapshot on any corruption.
Events newer than the loaded snapshot are truncated (they describe a future the loaded state never reached).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import numpy as np

from . import archive
from .events import Event, EventStore, GENESIS_HASH
from .ids import IdAllocator
from .rng import RngStreams
from .state import SCHEMA_VERSION, World
from .systems import register_commands
from .calendar import GameCalendar


class SaveError(RuntimeError):
    pass


class SaveInjectedFailure(RuntimeError):
    """Raised by fault injection in tests to simulate a crash at a given save stage."""


# schema migrations: version N -> N+1, operating on the raw meta dict (arrays migrate in later phases)
def _v1_to_v2(meta: dict) -> dict:
    # v2 adds knockout columns/tables (tie, leg, legs, et, hpen, apen, neutral; cups, cup_byes): missing arrays load as zeros.
    # League matches of v1 saves have hrow/arow >= 0, so the zero defaults of the new columns are correct for them.
    return {**meta, "schema_version": 2}


def _v2_to_v3(meta: dict) -> dict:
    # v3 adds a per-competition format snapshot (cups.cfg...) and standings.grp; legacy rows have cfg=0 = default format
    return {**meta, "schema_version": 3}


def _v3_to_v4(meta: dict) -> dict:
    # v4 adds national-team tables and cups.f_allneu/f_wait; older worlds start national teams lazily
    return {**meta, "schema_version": 4}


def _v4_to_v5(meta: dict) -> dict:
    # v5 (universal competition engine) adds matches.stage/replay, standings.stage + carried record c_*, and the stages
    # table. Zero defaults are correct for v4 rows: every league was a single stage (stage 0) with nothing carried.
    return {**meta, "schema_version": 5}


def _v5_to_v6(meta: dict) -> dict:
    # v6 adds standings.pscheme (0 = 3/1/0, the only scheme of v5), the zones table, clubs.org_id/team_type/region (0 = an
    # independent first team, region unknown): zero defaults are exactly the v5 meaning
    return {**meta, "schema_version": 6}


def _v6_to_v7(meta: dict) -> dict:
    # v7 adds the dna table (source facts for the attribute model); an older world has none and every profile is modelled
    return {**meta, "schema_version": 7}


def _v7_to_v8(meta: dict) -> dict:
    # v8 adds the dna_obs table (historical statistics signals); an older world has none
    return {**meta, "schema_version": 8}


def _v8_to_v9(meta: dict) -> dict:
    # v9 adds the dna_src table (which statistics sources an observation came from); empty means Wyscout
    return {**meta, "schema_version": 9}


def _v9_to_v10(meta: dict) -> dict:
    # v10 adds match statistics, match records and player condition: all start empty / fresh
    return {**meta, "schema_version": 10}


def _v10_to_v11(meta: dict) -> dict:
    # v11 adds development, training and academy columns and the archive: zero = "not set yet", filled on the next day
    return {**meta, "schema_version": 11}


def _v11_to_v12(meta: dict) -> dict:
    # v12 adds youth entry teams (clubs.borrowed) and season-level history chunks: both start empty
    return {**meta, "schema_version": 12}


def _v12_to_v13(meta: dict) -> dict:
    # v13 adds the economy, owners, contracts, the transfer market and news: all start empty and are opened on the next day
    return {**meta, "schema_version": 13}


def _v14_to_v15(meta: dict) -> dict:
    # v15 adds the sponsorship table and two club columns of the second economy model; a saved world has no
    # ``economy_model`` in its meta and therefore goes on with the first one
    return {**meta, "schema_version": 15}


def _v15_to_v16(meta: dict) -> dict:
    # v16 adds the club knowledge table; it starts empty (old scouting reports are converted on the first day)
    return {**meta, "schema_version": 16}


def _v16_to_v17(meta: dict) -> dict:
    # v17 adds registration periods of young players (and a column pointing at the open one): tracking starts at the first
    # day after loading; the yearly training credits of older saves stay and count as estimates
    return {**meta, "schema_version": 17}


def _v17_to_v18(meta: dict) -> dict:
    # v18 adds the dormant life state and the day a person went dormant (a missing array loads as zeros: nobody is dormant)
    return {**meta, "schema_version": 18}


def _v13_to_v14(meta: dict) -> dict:
    # v14 adds insolvency columns on clubs, the labour scope of persons and the staff tables (missing arrays load as zeros)
    return {**meta, "schema_version": 14}


MIGRATIONS: dict = {17: _v17_to_v18, 15: _v15_to_v16, 16: _v16_to_v17, 14: _v14_to_v15, 13: _v13_to_v14, 12: _v12_to_v13, 11: _v11_to_v12, 10: _v10_to_v11, 1: _v1_to_v2, 2: _v2_to_v3, 3: _v3_to_v4, 4: _v4_to_v5, 5: _v5_to_v6, 6: _v6_to_v7, 7: _v7_to_v8, 8: _v8_to_v9, 9: _v9_to_v10}


def new_world(seed: int, start_day: int) -> World:
    w = World(seed, start_day)
    register_commands(w)
    return w


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fsync_file(p: Path) -> None:
    fd = os.open(str(p), os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_dir(p: Path) -> None:
    try:
        fd = os.open(str(p), os.O_RDONLY)
    except OSError:      # Windows cannot open directories; rename durability is best effort there
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


# ------------------------------------------------------------------------------------------------ single-writer lock
class WorldLocked(SaveError):
    """Another live process holds the write lock of this world directory."""


_HELD: dict = {}      # resolved root -> acquisition depth inside this process


def _pid_alive(pid: int) -> bool:
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259                           # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class WorldLock:
    """Exclusive writer lock (``<root>/LOCK`` created with O_EXCL, holds the pid). Re-entrant inside one process;
    a lock left behind by a dead process is taken over. Use as a context manager or via acquire()/release()."""

    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "LOCK"
        self._key = str(self.root.resolve())
        self._owner = False

    def acquire(self) -> "WorldLock":
        if _HELD.get(self._key):
            _HELD[self._key] += 1
            return self
        self.root.mkdir(parents=True, exist_ok=True)
        for _ in range(3):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    pid = int(self.path.read_text(encoding="utf-8").strip() or 0)
                except (ValueError, OSError):
                    pid = 0
                if pid and _pid_alive(pid):
                    raise WorldLocked(f"world is being written by process {pid}")
                try:
                    self.path.unlink()          # stale lock of a dead process
                except OSError:
                    pass
                continue
            with os.fdopen(fd, "w") as f:
                f.write(str(os.getpid()))
            _HELD[self._key] = 1
            self._owner = True
            return self
        raise WorldLocked("could not acquire world lock")

    def release(self) -> None:
        n = _HELD.get(self._key, 0)
        if n > 1:
            _HELD[self._key] = n - 1
        elif n == 1:
            _HELD.pop(self._key, None)
            try:
                self.path.unlink()
            except OSError:
                pass

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


def snapshot_name(w: World) -> str:
    return f"snap_{w.day_counter:09d}_{w.events.last_seq:012d}"


def list_snapshots(root: Path) -> list:
    d = Path(root) / "snapshots"
    if not d.is_dir():
        return []
    return sorted((p.name for p in d.iterdir() if p.is_dir() and p.name.startswith("snap_")), reverse=True)


def save_world(w: World, root, keep_last: int = 3, fail_at: str | None = None) -> str:
    """Write a complete snapshot under the single-writer lock. ``fail_at`` (tests only): arrays | manifest | rename | pointer."""
    with WorldLock(root):
        return _save_world_locked(w, root, keep_last, fail_at)


def _save_world_locked(w: World, root, keep_last: int, fail_at: str | None) -> str:
    root = Path(root)
    if w.poisoned:
        raise SaveError("refusing to save a poisoned world (a day failed midway)")
    root.mkdir(parents=True, exist_ok=True)
    (root / "snapshots").mkdir(exist_ok=True)
    name = snapshot_name(w)
    final, tmp = root / "snapshots" / name, root / "snapshots" / f".tmp_{name}"
    if tmp.exists():
        shutil.rmtree(tmp)

    store = EventStore(root / "events.db")
    try:
        have = store.max_seq()
        home = getattr(w, "log_home", None)
        if have < w.events.persisted_seq and home and Path(home) != root and (Path(home) / "events.db").is_file():
            # "save as" into another folder: that folder's log starts empty, so the already persisted history is copied first
            src = EventStore(Path(home) / "events.db")
            try:
                rows = src.conn.execute("SELECT seq,day,type,payload,hash FROM events WHERE seq>? AND seq<=? ORDER BY seq",
                                        (have, w.events.persisted_seq)).fetchall()
                store.append([Event(*r) for r in rows])
            finally:
                src.close()
        if store.max_seq() < w.events.persisted_seq:
            raise SaveError("the event log of this world is incomplete; save into the folder the world was loaded from")
        store.append(w.events.pending())
    finally:
        store.close()

    # archive chunks are immutable: written once beside the snapshots, listed by every snapshot that includes them
    if w.archive:
        (root / "archive").mkdir(exist_ok=True)
    for c in w.archive:
        target = root / "archive" / f"{c['sha']}.bin"
        if not target.is_file() or target.stat().st_size != c["size"]:
            part = target.with_suffix(".tmp")
            part.write_bytes(archive.blob(c))
            _fsync_file(part)
            os.replace(part, target)

    tmp.mkdir()
    arrays = {}
    strs = {}
    for tname in sorted(w.tables):
        t = w.tables[tname]
        arrays.update(t.arrays())
        for k, v in t.str_cols.items():
            strs[f"{tname}.{k}"] = v
    with open(tmp / "arrays.npz", "wb") as f:
        np.savez(f, **arrays)
    meta = {
        "schema_version": w.schema_version, "seed": w.seed, "day_counter": w.day_counter,
        "calendar": w.calendar.to_dict(), "ids": w.ids.to_dict(), "rng": w.rng.export_state(),
        "meta": w.meta, "strings": strs,
        "archive": [{k: c[k] for k in ("kind", "first", "last", "sha", "size")} for c in w.archive],
        "events": {"last_seq": w.events.last_seq, "last_hash": w.events.last_hash, "counts": w.events.counts},
        "state_hash": w.state_hash(),
    }
    with open(tmp / "meta.json", "w", encoding="utf-8") as f:
        # insertion order is KEPT (no sort_keys): the simulation iterates some meta dicts (e.g. the zones of a regulation in
        # record_zones) and a reloaded world must iterate them exactly like the continuous run (2026-12-04: sorted keys
        # swapped the 'relegated'/'barrage' rows of the Swiss Super League after a reload). state_hash sorts keys itself.
        json.dump(meta, f, ensure_ascii=False)
    for fn in ("arrays.npz", "meta.json"):
        _fsync_file(tmp / fn)
    if fail_at == "arrays":
        raise SaveInjectedFailure("arrays")

    manifest = {fn: {"sha256": _sha256_file(tmp / fn), "size": (tmp / fn).stat().st_size}
                for fn in ("arrays.npz", "meta.json")}
    with open(tmp / "MANIFEST.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, sort_keys=True)
    _fsync_file(tmp / "MANIFEST.json")
    if fail_at == "manifest":
        raise SaveInjectedFailure("manifest")

    if final.exists():
        shutil.rmtree(final)
    os.replace(tmp, final)
    _fsync_dir(root / "snapshots")
    if fail_at == "rename":
        raise SaveInjectedFailure("rename")

    cur_tmp = root / "CURRENT.tmp"
    with open(cur_tmp, "w", encoding="utf-8") as f:
        f.write(name)
        f.flush()
        os.fsync(f.fileno())
    if fail_at == "pointer":
        raise SaveInjectedFailure("pointer")
    os.replace(cur_tmp, root / "CURRENT")
    _fsync_dir(root)

    for c in w.archive:                       # on disk now: free the memory, read back on demand
        c["path"], c["blob"] = str(root / "archive" / f"{c['sha']}.bin"), None
    w.events.mark_persisted()
    w.log_home = str(root)
    for old in list_snapshots(root)[keep_last:]:
        shutil.rmtree(root / "snapshots" / old, ignore_errors=True)
    for stale in (root / "snapshots").glob(".tmp_*"):
        shutil.rmtree(stale, ignore_errors=True)
    return name


def _verify_snapshot(snap: Path) -> dict:
    mf = snap / "MANIFEST.json"
    if not mf.is_file():
        raise SaveError("missing manifest")
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    for fn, info in manifest.items():
        p = snap / fn
        if not p.is_file() or p.stat().st_size != info["size"] or _sha256_file(p) != info["sha256"]:
            raise SaveError(f"checksum mismatch: {fn}")
    return json.loads((snap / "meta.json").read_text(encoding="utf-8"))


def _restore(snap: Path, meta: dict, root: Path) -> World:
    sv = meta["schema_version"]
    migrated = sv < SCHEMA_VERSION
    if sv > SCHEMA_VERSION:
        raise SaveError(f"save schema {sv} is newer than this program ({SCHEMA_VERSION})")
    while sv < SCHEMA_VERSION:
        meta = MIGRATIONS[sv](meta)
        sv = meta["schema_version"]
    w = new_world(meta["seed"], meta["calendar"]["start_day"])
    w.calendar = GameCalendar.from_dict(meta["calendar"])
    w.ids = IdAllocator.from_dict(meta["ids"])
    w.rng = RngStreams(meta["seed"])
    w.rng.import_state(meta["rng"])
    w.meta = meta["meta"]
    w.day_counter = meta["day_counter"]
    with np.load(snap / "arrays.npz", allow_pickle=False) as arrs:
        for t in w.tables.values():
            t.load_arrays(arrs, meta["strings"])
    for c in meta.get("archive", []):
        path = root / "archive" / f"{c['sha']}.bin"
        # presence and size are checked here; the content is verified against its sha1 whenever it is read
        size = path.stat().st_size if path.is_file() else -1
        if size < 0 or size != c.get("size", size):
            raise SaveError(f"archive chunk damaged: {c['sha']}")
        w.archive.append({**c, "size": size, "path": str(path), "blob": None})
    ev = meta["events"]
    w.events.last_seq, w.events.last_hash = ev["last_seq"], ev["last_hash"]
    if migrated and w.meta.get("career"):
        from . import knowledge
        knowledge.convert_legacy(w)
        if w.meta["career"].get("club_id") and "objectives" not in w.meta["career"]:
            from . import owner_goals                         # a career from before objectives gets them now, not next season
            owner_goals.set_objectives(w)
    w.events.persisted_seq = ev["last_seq"]
    w.log_home = str(root)
    w.events.counts = dict(ev["counts"])
    if not migrated and w.state_hash() != meta["state_hash"]:
        # a migrated save cannot reproduce its old hash (schema version and new columns are part of the hash); its files
        # were already verified against the manifest checksums above
        raise SaveError("state hash mismatch after restore")
    return w


def load_world(root) -> tuple[World, str]:
    """Load the newest valid snapshot. Returns (world, snapshot name). Raises SaveError if none is usable."""
    root = Path(root)
    names = list_snapshots(root)
    cur = root / "CURRENT"
    if cur.is_file():
        want = cur.read_text(encoding="utf-8").strip()
        if want in names:
            names = [want] + [n for n in names if n != want]
    errors = []
    for name in names:
        snap = root / "snapshots" / name
        try:
            meta = _verify_snapshot(snap)
            store = EventStore(root / "events.db")
            try:
                last = meta["events"]["last_seq"]
                ok, info = store.verify_chain(last)
                if not ok:
                    raise SaveError(f"event log: {info}")
                if last and info != meta["events"]["last_hash"]:
                    raise SaveError("event chain head mismatch")
                world = _restore(snap, meta, root)
                store.truncate_after(last)
            finally:
                store.close()
            return world, name
        except (SaveError, OSError, ValueError, KeyError, json.JSONDecodeError) as e:
            errors.append(f"{name}: {e}")
    raise SaveError("no usable snapshot: " + "; ".join(errors) if errors else "no snapshots found")
