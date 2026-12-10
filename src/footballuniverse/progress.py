"""Progress of a long operation (create a world, load a save, start a career), reported by the code that does the work.

``stage(key)`` and ``step(done, total)`` are no-ops unless the current thread runs inside ``reporting``. They never read or write
the world and never draw random numbers, so a world built with a progress display is bit-identical to one built without it.
A cancelled operation raises ``Cancelled`` at the next report, which is why only operations that build a NEW object may be
cancellable."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

_local = threading.local()


class Cancelled(Exception):
    pass


class Progress:
    def __init__(self, cancellable: bool = False):
        self.cancellable = cancellable
        self.cancel_requested = False
        self.stages: list = []          # [{"key", "started", "seconds" (None while running), "done", "total"}]

    def enter(self, key: str) -> None:
        self.check()
        now = time.time()
        self.finish(now)
        self.stages.append({"key": key, "started": now, "seconds": None, "done": 0, "total": 0})

    def finish(self, now: float | None = None) -> None:
        if self.stages and self.stages[-1]["seconds"] is None:
            self.stages[-1]["seconds"] = round((now or time.time()) - self.stages[-1]["started"], 1)

    def check(self) -> None:
        if self.cancellable and self.cancel_requested:
            raise Cancelled()


@contextmanager
def reporting(p: Progress):
    old = getattr(_local, "p", None)
    _local.p = p
    try:
        yield p
    finally:
        p.finish()
        _local.p = old


def stage(key: str) -> None:
    p = getattr(_local, "p", None)
    if p is not None:
        p.enter(key)


def step(done: int, total: int) -> None:
    """Real position inside the current stage (e.g. files read of files to read)."""
    p = getattr(_local, "p", None)
    if p is not None and p.stages:
        p.check()
        p.stages[-1]["done"], p.stages[-1]["total"] = int(done), int(total)
