"""Long-running Transfermarkt importer (independent of any Claude Code session).

    python -m footballuniverse.db.tm_runner start      # detached process (Windows: new process group), refuses a second instance
    python -m footballuniverse.db.tm_runner run        # in the foreground (what `start` launches)
    python -m footballuniverse.db.tm_runner status     # checkpoint + is it alive
    python -m footballuniverse.db.tm_runner stop       # asks it to stop after the current request (stop file)

Live access only when the owner enabled it: FU_LIVE_ALLOWED contains "transfermarkt" (``start`` sets it for the child only
when ``--live --tos-acknowledged`` are given). See docs/TRANSFERMARKT_ACCESS.md.

Guarantees:
* one instance (lock file with PID, liveness checked through the OS, stale lock replaced);
* persistent queue (tm_api.ImportQueue), each task marked after its request; answers written atomically (tmp + replace);
* never repeats a finished request; priority order: competitions (0) -> club profiles (1) -> squads (2);
* every REDISCOVER_EVERY finished tasks discovery is re-run on all caches and new competitions / clubs are queued;
* refusal (403/429/503/CAPTCHA): shared cool-down honoured (Retry-After); the runner waits it out (bounded) and continues;
  after MAX_REFUSALS refusals it stops for good. No retry around a refusal, no other host;
* local parser errors (HTTP 500 from the container) and network errors are NOT refusals: one retry, then the task is failed
  after MAX_ATTEMPTS; many consecutive errors = service down -> wait, bounded, then stop;
* disk check (stop below MIN_FREE_GB), checkpoint JSON every CHECKPOINT_EVERY tasks (machine readable), journal file.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

from . import net, tm_global
from .tm_api import CachedApiTransport, ImportQueue, TransientError

MIN_INTERVAL = 3.0
REDISCOVER_EVERY = 300
CHECKPOINT_EVERY = 25
MAX_ATTEMPTS = 2
MIN_FREE_GB = 3.0
MAX_REFUSALS = 4
MAX_COOLDOWN_WAIT = 3 * 3600
MAX_CONSECUTIVE_ERRORS = 40


def _state() -> Path:
    return net.state_path().parent


def paths() -> dict:
    s = _state()
    return {"lock": s / "tm_runner.lock", "stop": s / "tm_runner.stop", "checkpoint": s / "tm_checkpoint.json",
            "journal": s / "tm_runner.log", "queue": s / "tm_import_queue.sqlite", "requests": s / "tm_import.log",
            "out": s / "tm_runner.out", "live_cache": tm_global.live_dir()}


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":                                     # os.kill(pid, 0) would TERMINATE the process on Windows
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259               # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def running_pid() -> int | None:
    f = paths()["lock"]
    try:
        pid = int(json.loads(f.read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError):
        return None
    return pid if pid_alive(pid) else None


def _atomic_json(f: Path, data) -> None:
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(f)


class Runner:
    def __init__(self, live: bool, transport=None, sleep=time.sleep, clock=time.time, rediscover=None):
        self.p = paths()
        self.live = live
        self.q = ImportQueue(self.p["queue"])
        self.t = transport or CachedApiTransport(self.p["live_cache"], live=live, tos_acknowledged=live, min_interval=MIN_INTERVAL,
                                                 retries=1, log_path=self.p["requests"])
        self.sleep, self.clock = sleep, clock
        self.rediscover_fn = rediscover or self._rediscover
        self.stats = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "pid": os.getpid(), "live": live, "processed": 0, "ok": 0,
                      "failed": 0, "parser_or_network_errors": 0, "refusals": 0, "last_ok": None, "last_error": None,
                      "rediscoveries": 0, "added": {}, "discovery": None, "stopped": None}
        self.consecutive_errors = 0

    # ------------------------------------------------------------------ journal / checkpoint
    def log(self, msg: str) -> None:
        with self.p["journal"].open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")

    def checkpoint(self) -> None:
        live = self.p["live_cache"]
        files = list(live.glob("*.json")) if live.is_dir() else []
        du = shutil.disk_usage(str(_state()))
        _atomic_json(self.p["checkpoint"], {
            **self.stats, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "queue": self.q.counts(),
            "queue_by_priority": self.q.counts_by_priority(), "priority_meaning": {"0": "competition lists, country-name competition searches + squads of world clubs with synthetic squads", "1": "profiles, associations without real players", "2": "other profiles", "3": "other squads"},
            "live_cache_files": len(files), "live_cache_mb": round(sum(f.stat().st_size for f in files) / 2 ** 20, 1),
            "disk_free_gb": round(du.free / 2 ** 30, 1), "transport": getattr(self.t, "stats", {}), "paths": {k: str(v) for k, v in self.p.items()},
            "resume": "python -m footballuniverse.db.tm_runner start --live --tos-acknowledged"})

    # ------------------------------------------------------------------ discovery
    def _rediscover(self) -> dict:
        plan = tm_global.build_plan(tm_global.load_crosswalk())
        index = tm_global.CacheIndex(tm_global._legacy_dir(), self.p["live_cache"])
        res = tm_global.discover(plan, index)
        added = tm_global.enqueue(res, self.q, targets=tm_global.load_targets(), plan=plan, searched=index.searched, search_next=index.search_next)
        return {"summary": tm_global.discovery_summary(res), "added": added}

    def rediscover(self) -> dict:
        r = self.rediscover_fn()
        self.stats["rediscoveries"] += 1
        self.stats["discovery"] = r["summary"]
        for k, v in r["added"].items():
            self.stats["added"][k] = self.stats["added"].get(k, 0) + v
        self.log(f"REDISCOVER added={r['added']} summary={r['summary']}")
        return r["added"]

    # ------------------------------------------------------------------ main loop
    def _stop_requested(self) -> bool:
        return self.p["stop"].exists()

    def _wait_cooldown(self) -> bool:
        """Honour the shared cool-down (Retry-After) of the source; bounded. False = give up."""
        st = net.store().source_states().get("transfermarkt") or {}
        wait = float(min(MAX_COOLDOWN_WAIT, st.get("cooldown_seconds_left", MAX_COOLDOWN_WAIT)))
        self.log(f"COOLDOWN wait {int(wait)} s (refusal {self.stats['refusals']}/{MAX_REFUSALS})")
        end = self.clock() + wait
        while self.clock() < end:
            if self._stop_requested():
                return False
            self.checkpoint()
            self.sleep(min(60.0, max(1.0, end - self.clock())))
        return True

    def run(self, max_tasks: int | None = None) -> dict:
        self.log(f"START live={self.live} pid={os.getpid()}")
        self.rediscover()
        since_rediscover = 0
        idle_rounds = 0
        while True:
            if self._stop_requested():
                self.stats["stopped"] = "stop file"
                break
            if shutil.disk_usage(str(_state())).free / 2 ** 30 < MIN_FREE_GB:
                self.stats["stopped"] = f"disk free below {MIN_FREE_GB} GB"
                break
            if max_tasks is not None and self.stats["processed"] >= max_tasks:
                self.stats["stopped"] = "max_tasks"
                break
            batch = self.q.next_batch(20)
            if not batch:
                added = self.rediscover()
                since_rediscover = 0
                if not any(added.values()):
                    idle_rounds += 1
                    if idle_rounds >= 2:
                        self.stats["stopped"] = "queue exhausted (nothing new discovered)"
                        break
                continue
            idle_rounds = 0
            refused = False
            for key, path, params, attempts in batch:
                if self._stop_requested():
                    break
                params = json.loads(params) or None
                self.stats["processed"] += 1
                try:
                    self.t.get(path, params)
                    self.q.mark(key, "done")
                    self.stats["ok"] += 1
                    self.stats["last_ok"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                    self.consecutive_errors = 0
                except net.AccessRefused as e:          # the source refused: the task stays pending, wait out the cool-down
                    self.stats["refusals"] += 1
                    self.stats["last_error"] = f"REFUSED {path}: {e}"[:300]
                    self.log(self.stats["last_error"])
                    refused = True
                    break
                except urllib.error.HTTPError as e:     # 404 etc.: permanent for this path, no retry
                    self.q.mark(key, "failed", f"HTTP {e.code}", attempt=True)
                    self.stats["failed"] += 1
                    self.stats["last_error"] = f"failed {path}: HTTP {e.code}"
                    self.consecutive_errors = 0
                except (TransientError, urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as e:
                    st = "failed" if attempts + 1 >= MAX_ATTEMPTS else "retry"
                    self.q.mark(key, st, f"{type(e).__name__}: {e}", attempt=True)
                    self.stats["parser_or_network_errors"] += 1
                    self.stats["failed"] += st == "failed"
                    self.stats["last_error"] = f"{st} {path}: {e}"[:300]
                    self.consecutive_errors += 1
                    if self.consecutive_errors % 10 == 0:
                        self.log(f"ERRORS {self.consecutive_errors} consecutive; last {self.stats['last_error']}")
                        self.sleep(60.0)                # service probably down: bounded pause, not a tight loop
                    if self.consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        break
                except Exception as e:                  # a bad answer must not kill the night: record, continue
                    self.q.mark(key, "failed", f"{type(e).__name__}: {e}", attempt=True)
                    self.stats["failed"] += 1
                    self.stats["last_error"] = f"failed {path}: {type(e).__name__}: {e}"[:300]
                    self.log(self.stats["last_error"])
                since_rediscover += 1
                if self.stats["processed"] % CHECKPOINT_EVERY == 0:
                    self.checkpoint()
            if self.consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                self.stats["stopped"] = f"{MAX_CONSECUTIVE_ERRORS} consecutive errors (service down?)"
                break
            if refused:
                if self.stats["refusals"] >= MAX_REFUSALS or not self._wait_cooldown():
                    self.stats["stopped"] = f"source refusals: {self.stats['refusals']}"
                    break
            if since_rediscover >= REDISCOVER_EVERY:
                self.rediscover()
                since_rediscover = 0
        self.checkpoint()
        self.log(f"STOP {self.stats['stopped']} processed={self.stats['processed']} ok={self.stats['ok']}")
        return self.stats


def _acquire_lock() -> bool:
    f = paths()["lock"]
    f.parent.mkdir(parents=True, exist_ok=True)
    pid = running_pid()
    if pid and pid != os.getpid():
        return False
    _atomic_json(f, {"pid": os.getpid(), "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return True


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else "status"
    p = paths()
    if cmd == "status":
        cp = json.loads(p["checkpoint"].read_text(encoding="utf-8")) if p["checkpoint"].exists() else None
        print(json.dumps({"running_pid": running_pid(), "checkpoint": cp}, indent=1))
        return 0
    if cmd == "retry-failed":
        # after a fix of the local parser: failed tasks whose error matches (default: HTTP 500 of the container) go back to
        # pending. Never used for refusals (those are not "failed": they stay pending and wait out the cool-down).
        pat = a[1] if len(a) > 1 and not a[1].startswith("--") else "HTTP Error 500"
        q = ImportQueue(p["queue"])
        n = q.db.execute("UPDATE tasks SET status='pending', attempts=0 WHERE status IN ('failed','retry') AND error LIKE ?", (f"%{pat}%",)).rowcount
        q.db.commit()
        print(json.dumps({"reset": n, "pattern": pat, "queue": q.counts()}))
        return 0
    if cmd == "stop":
        p["stop"].write_text(time.strftime("%Y-%m-%dT%H:%M:%S"), encoding="utf-8")
        print("stop requested")
        return 0
    live = "--live" in a and "--tos-acknowledged" in a
    if cmd == "start":
        if running_pid():
            print(f"already running: pid {running_pid()}")
            return 1
        env = dict(os.environ)
        if live:
            allowed = net.live_allowed() | {"transfermarkt"}
            env["FU_LIVE_ALLOWED"] = ",".join(sorted(allowed))
        p["stop"].unlink(missing_ok=True)
        flags = (0x00000200 | 0x00000008) if os.name == "nt" else 0    # CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
        out = p["out"].open("a", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, "-m", "footballuniverse.db.tm_runner", "run", *a[1:]], env=env, stdout=out,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True,
                                start_new_session=os.name != "nt")
        print(json.dumps({"started_pid": proc.pid, **{k: str(v) for k, v in p.items()}}, indent=1))
        return 0
    if cmd == "run":
        if ("--live" in a and not live) or (live and "transfermarkt" not in net.live_allowed()):
            print("live run refused: FU_LIVE_ALLOWED does not contain transfermarkt")
            return 3
        if not _acquire_lock():
            print(f"another importer is running (pid {running_pid()})")
            return 1
        try:
            st = Runner(live).run()
        finally:
            try:
                if json.loads(p["lock"].read_text(encoding="utf-8")).get("pid") == os.getpid():
                    p["lock"].unlink()
            except (OSError, ValueError):
                pass
        print(json.dumps(st, default=str))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
