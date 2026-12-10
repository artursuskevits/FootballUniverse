"""Long operations of the server (create a world, load a save, start a career) run in a background thread so that the browser
can always ask what is happening, also after a page reload. One operation at a time; the browser polls ``/api/ops``."""
from __future__ import annotations

import logging
import threading
import time

from .. import progress

log = logging.getLogger("footballuniverse.ops")

# the stages an operation of this kind is expected to pass, in order; the reporting code decides which ones really happen
PLANS = {
    "create:synthetic": ["associations", "clubs_competitions", "players", "calendars", "preseason"],
    "create:real": ["read_database", "associations", "base_players", "open_data", "snapshot_check", "clubs_players", "build_world", "calendars", "attributes", "preseason"],
    "create:hybrid": ["read_database", "associations", "clubs_competitions", "players", "calendars", "base_players", "open_data", "snapshot_check",
                      "clubs_players", "build_world", "calendars", "attributes", "preseason"],
    "load": ["read_save", "prepare_world"],
    "career": ["career_staff", "career_director", "career_squad", "career_finances", "career_workspace"],
}


class Busy(Exception):
    pass


class Operation:
    def __init__(self, oid: int, kind: str, plan: list, info: dict, cancellable: bool):
        self.id, self.kind, self.plan, self.info = oid, kind, plan, info
        self.state = "running"                      # running | done | failed | cancelled
        self.error = ""
        self.result: dict = {}
        self.started = time.time()
        self.ended = 0.0
        self.progress = progress.Progress(cancellable)

    def view(self) -> dict:
        now = self.ended or time.time()
        stages = [{"key": s["key"], "done": s["done"], "total": s["total"],
                   "seconds": s["seconds"] if s["seconds"] is not None else round(now - s["started"], 1),
                   "running": s["seconds"] is None and self.state == "running"} for s in list(self.progress.stages)]
        return {"id": self.id, "kind": self.kind, "state": self.state, "error": self.error, "info": self.info, "result": self.result,
                "plan": self.plan, "stages": stages, "elapsed": round(now - self.started, 1),
                "cancellable": self.progress.cancellable and self.state == "running", "cancel_requested": self.progress.cancel_requested}


class Operations:
    def __init__(self):
        self._lock = threading.Lock()
        self.current: Operation | None = None
        self._seq = 0
        self.thread: threading.Thread | None = None

    def running(self) -> bool:
        op = self.current
        return op is not None and op.state == "running"

    def view(self) -> dict | None:
        op = self.current
        return op.view() if op else None

    def start(self, kind: str, plan_key: str, info: dict, fn, cancellable: bool = False) -> Operation:
        """``fn()`` does the work and returns a small JSON-safe result. It must only publish its result at the very end, so a
        failed or cancelled operation leaves the loaded world as it was."""
        with self._lock:
            if self.running():
                raise Busy()
            self._seq += 1
            op = Operation(self._seq, kind, PLANS.get(plan_key, []), info, cancellable)
            self.current = op

        def run():
            state = "done"
            try:
                with progress.reporting(op.progress):
                    op.result = fn() or {}
            except progress.Cancelled:
                state = "cancelled"
            except BaseException as e:                       # shown to the user; never leaves the operation "running" for ever
                log.exception("operation %s failed", kind)
                state = "failed"
                op.error = str(e) or type(e).__name__
            op.ended = time.time()
            op.state = state

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        return op

    def cancel(self) -> bool:
        op = self.current
        if op and op.state == "running" and op.progress.cancellable:
            op.progress.cancel_requested = True
            return True
        return False

    def dismiss(self) -> None:
        with self._lock:
            if not self.running():
                self.current = None
