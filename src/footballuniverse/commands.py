"""Command bus. User actions and AI decisions go through the same path; handlers mutate state and emit events.

Commands are queued and executed only at safe stop points (day boundaries), in a deterministic order.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


class CommandError(Exception):
    """A command was rejected by validation; the world is unchanged."""


@dataclass
class Command:
    type: str
    payload: dict = field(default_factory=dict)
    issuer: str = "system"   # "user", "ai:<id>", "system"


Handler = Callable[[Any, Command], Any]


class CommandBus:
    def __init__(self):
        self._handlers: dict[str, Handler] = {}
        self._queue: list[Command] = []
        self.rejected: list[tuple[Command, str]] = []

    def register(self, ctype: str, handler: Handler) -> None:
        if ctype in self._handlers:
            raise ValueError(f"handler already registered: {ctype}")
        self._handlers[ctype] = handler

    def submit(self, cmd: Command) -> None:
        if cmd.type not in self._handlers:
            raise CommandError(f"unknown command: {cmd.type}")
        self._queue.append(cmd)

    def pending(self) -> int:
        return len(self._queue)

    def drain(self, world) -> list[Any]:
        """Execute queued commands in submission order. A rejected command leaves the world unchanged."""
        results = []
        queue, self._queue = self._queue, []
        for cmd in queue:
            try:
                results.append(self._handlers[cmd.type](world, cmd))
            except CommandError as e:
                self.rejected.append((cmd, str(e)))
                world.log_event("CommandRejected", {"type": cmd.type, "issuer": cmd.issuer, "reason": str(e)})
                results.append(None)
        if queue:
            world.version += 1
        return results
