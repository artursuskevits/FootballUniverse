"""Simulation driver: day-step with safe stop points, command draining, failure containment."""
from __future__ import annotations

from .state import World
from .systems import SYSTEMS


class WorldPoisoned(RuntimeError):
    pass


class Simulation:
    def __init__(self, world: World, systems=SYSTEMS):
        self.world = world
        self.systems = tuple(systems)

    def step_day(self) -> None:
        """Advance exactly one day. Day boundaries are the only safe stop points (saves allowed only there).
        If anything raises mid-day the world is flagged poisoned and must be reloaded from the last save."""
        w = self.world
        if w.poisoned:
            raise WorldPoisoned("world is poisoned by an earlier failure; reload from the last save")
        try:
            w._knowledge = None                 # derived public knowledge is rebuilt at first use of the day
            w.bus.drain(w)
            for s in self.systems:
                s(w)
            w.log_event("DayCompleted", {})
            w.calendar.advance(1)
            w.day_counter += 1
            w._knowledge = None                 # and again for whoever looks between two days (the user, a loaded save)
        except BaseException:
            w.poisoned = True
            raise

    def run_days(self, n: int, on_day=None) -> None:
        for _ in range(n):
            self.step_day()
            if on_day:
                on_day(self.world)

    def run_until(self, day: int, on_day=None) -> None:
        while self.world.calendar.today < day:
            self.step_day()
            if on_day:
                on_day(self.world)
