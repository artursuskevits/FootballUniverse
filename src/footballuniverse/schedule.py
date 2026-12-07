"""Season calendar planning for league competitions (subphase A of the Universal Competition Engine).

Why this module exists (audit 2026-12-03, ``experiments/league_size_audit.py``): the old scheduler put exactly ONE round per
week from the season start, skipping international-window weeks, and let the season run on for as long as that took. It had
no notion of the season window. A double round robin of 22+ clubs then ran past the next regular season start; the
association silently skipped a whole season (England and Spain in the real world: 2026/27 ended in September/October
2027, so 2027/28 was never played). "24 clubs" was never an exact limit: it was the importer's rough guess of that capacity.

Now the season is planned inside an explicit window, using weekend slots first and midweek slots only when needed,
and a format that cannot fit is rejected with ``ScheduleInfeasible``. Nothing is postponed indefinitely and nothing is
silently dropped.

* Window: from the season start to ``offseason_days`` before the association's next regular season start.
* Slots: the weekend day (Saturday, Sunday for odd tiers) of every week, plus the Wednesday of every week. A slot is never
  inside an international window/tournament block (``nations.is_blackout``) or, for autumn-start associations, the winter
  break. A Wednesday is at least 3 days away from both weekend days, so the minimum rest of 2 days is always kept.
* Rounds go to consecutive weekend slots from the start while weekends suffice (the old behaviour for leagues that fit).
  Otherwise every weekend slot is used and the missing rounds go to midweek slots spread evenly across the window.
* Several phases (regular season, then a split; Apertura then Clausura) are planned together at season start, so a later
  phase can never be squeezed out by an earlier one.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass

import numpy as np

from . import nations
from .calendars import has_winter_break, season_start_day


class ScheduleInfeasible(RuntimeError):
    """A competition format does not fit its season window. Raised instead of overrunning or dropping matches."""


@dataclass(frozen=True)
class CalendarPolicy:
    min_rest_days: int = 2             # a club never plays twice less than 2 days apart (checked in competition_checks)
    offseason_days: int = 14           # the last league slot is at least this many days before the next regular start
    winter_break: tuple = ((12, 22), (1, 11))  # inclusive (month, day) range, autumn-start associations only
    midweek: bool = True               # allow Wednesday rounds when the weekends are not enough
    # autumn-start (August-May) seasons end by this (month, day) of the next year, play-offs included: without it a long
    # division filled consecutive weekends into July (English Championship play-offs in late July, audit 2026-12-04).
    # SYNTHETIC policy until per-association season end dates are data.
    season_end: tuple = (5, 31)


POLICY = CalendarPolicy()


def season_window(season_year: int, start_month: int, offset: int, start_day: int, policy: CalendarPolicy = POLICY,
                  season_end: str | None = None) -> tuple:
    """(first day, last day) available to the league competitions of one season. ``season_end`` ("MM-DD" of the next year,
    from regulation data) overrides the policy's default end of an autumn-start season."""
    nxt = season_start_day(season_year + 1, start_month, offset)
    last = int(nxt - policy.offseason_days)
    end = tuple(int(x) for x in season_end.split("-")) if season_end else policy.season_end
    if has_winter_break(start_month) and end:
        last = min(last, _dt.date(season_year + 1, *end).toordinal())
    return int(start_day), last


def _in_winter_break(day: int, policy: CalendarPolicy) -> bool:
    d = _dt.date.fromordinal(int(day))
    (m1, d1), (m2, d2) = policy.winter_break
    md = (d.month, d.day)
    return md >= (m1, d1) or md <= (m2, d2)


def slots(first: int, last: int, start_month: int, tier: int = 1, policy: CalendarPolicy = POLICY, blocked=None) -> tuple:
    """(weekend slots, midweek slots) as sorted int arrays of days within [first, last]. ``blocked(day)``: days closed to the
    competition (default: the world-less union of every window/tournament block, ``nations.is_blackout``)."""
    winter = has_winter_break(start_month)
    blocked = blocked or nations.is_blackout
    base = first - (_dt.date.fromordinal(first).weekday() - 5) % 7          # the Saturday on or before ``first``
    wk, mw = [], []
    d = base
    while d <= last:
        for day, out in ((d + (tier % 2), wk), (d + 4, mw)):
            if first <= day <= last and not blocked(day) and not (winter and _in_winter_break(day, policy)):
                out.append(day)
        d += 7
    return np.array(wk, dtype=np.int64), np.array(mw if policy.midweek else [], dtype=np.int64)


def capacity(first: int, last: int, start_month: int, tier: int = 1, policy: CalendarPolicy = POLICY, blocked=None) -> int:
    wk, mw = slots(first, last, start_month, tier, policy, blocked)
    return len(wk) + len(mw)


def choose(n_rounds: int, weekend: np.ndarray, midweek: np.ndarray, what: str = "competition") -> np.ndarray:
    """Pick ``n_rounds`` sorted days: consecutive weekends from the start if they suffice, otherwise every weekend plus
    evenly spread midweek slots. Raises ScheduleInfeasible if even that is not enough."""
    if n_rounds <= 0:
        return np.zeros(0, dtype=np.int64)
    if len(weekend) >= n_rounds:
        return weekend[:n_rounds].copy()
    need = n_rounds - len(weekend)
    if need > len(midweek):
        raise ScheduleInfeasible(f"{what}: {n_rounds} rounds do not fit the season window "
                                 f"({len(weekend)} weekend + {len(midweek)} midweek slots available)")
    pick = np.unique(np.round(np.linspace(0, len(midweek) - 1, need)).astype(np.int64)) if need > 1 else np.array([len(midweek) // 2])
    if len(pick) < need:                                   # rounding collisions (need close to len(midweek)): fill in order
        rest = np.setdiff1d(np.arange(len(midweek)), pick)[: need - len(pick)]
        pick = np.sort(np.concatenate([pick, rest]))
    return np.sort(np.concatenate([weekend, midweek[pick]]))


def plan_phases(rounds_per_phase: list, first: int, last: int, start_month: int, tier: int = 1, usable=None,
                what: str = "competition", policy: CalendarPolicy = POLICY, blocked=None) -> list:
    """Days for every phase, in order: ``[array(days of phase 1), array(days of phase 2), ...]``. ``usable(day)`` may
    reject slots (e.g. clubs already busy in another competition); rejected slots are simply not offered."""
    wk, mw = slots(first, last, start_month, tier, policy, blocked)
    if usable is not None:
        wk = np.array([d for d in wk.tolist() if usable(d)], dtype=np.int64)
        mw = np.array([d for d in mw.tolist() if usable(d)], dtype=np.int64)
    days = choose(int(sum(rounds_per_phase)), wk, mw, what)
    out, k = [], 0
    for r in rounds_per_phase:
        out.append(days[k:k + r])
        k += r
    return out


def max_double_round_robin(first: int, last: int, start_month: int, tier: int = 1, policy: CalendarPolicy = POLICY,
                           blocked=None) -> int:
    """Largest club count whose double round robin fits the window (derived from the calendar, not a constant)."""
    cap = capacity(first, last, start_month, tier, policy, blocked)
    n = 2
    while 2 * (n + 1 - 1 + ((n + 1) & 1)) <= cap:
        n += 1
    return n


def default_window(start_month: int, year: int = 2026, offset: int = 0, policy: CalendarPolicy = POLICY) -> tuple:
    s = season_start_day(year, start_month, offset)
    return season_window(year, start_month, offset, s, policy)


CUP_SPARE_SLOTS = 3     # slots a league table must leave free: a table that fills every weekend and midweek leaves the domestic
                        # cup no day with rest (full world 2026-12-07: a 29-club French table, 58 rounds in 59 slots)


def association_fits(fifa_code: str, confed_code: str, rounds: int, from_day: int) -> bool:
    """Does a format needing ``rounds`` calendar slots fit the first season of this association on/after ``from_day``
    (same calendar rules as the world: start month/offset per association)? Used by importers before creating a division."""
    from .calendars import next_start_on_or_after, season_start_month, start_offset_days
    m, off = season_start_month(fifa_code, confed_code), start_offset_days(fifa_code)
    start, year = next_start_on_or_after(int(from_day), m, off)
    first, last = season_window(year, m, off, start)
    return rounds <= capacity(first, last, m, blocked=nations.blackout_for(confed_code)) - CUP_SPARE_SLOTS
