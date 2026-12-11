"""Seasons already under way on the day a new world starts.

A world starts on one date, but associations play on different calendars: on 1 July a spring-autumn league (Estonia, Brazil,
Japan ...) is in the middle of its season. ``run`` plays the elapsed part of every such season before the first day, so that
the tables, statistics and fixtures are those of a season in progress.

Only football is played: no money moves (``finance.post`` is closed), nobody signs, develops, ages or retires, and the
calendar returns to the start date. Matches are simulated, except league matches for which the local OpenFootball data holds
the real fixture list and result (``realresults``); results dated on or after the start date are never read.

The record of what was done is ``world.meta["preseason"]``."""
from __future__ import annotations

from . import progress
from .calendar import format_day, ymd_to_day
from .calendars import season_start_day

FIRST_START = ymd_to_day(2026, 7, 1)          # not earlier: squads in the data are those of the 2025/26 - 2026 seasons
LAST_START = ymd_to_day(2027, 6, 30)
DEFAULT_START = ymd_to_day(2026, 7, 1)


def active(w) -> bool:
    """True while the elapsed part of a season is being played."""
    return "preplay" in w.meta


def in_progress(w) -> list:
    """``[(association row, first day of the season, season year)]`` for every season running on today's date."""
    from . import realresults, schedule
    at = w.tables["assocs"]
    today = w.calendar.today
    year = w.calendar.date.year
    ends = w.meta.get("season_end", {})
    out = []
    for r in range(at.n):
        month, offset = int(at.cols["start_month"][r]), int(at.cols["start_offset"][r])
        code = at.str_cols["code"][r]
        for y in (year, year - 1):
            start = season_start_day(y, month, offset)
            real = realresults.first_day(w, code, y)
            if real is not None:
                start = min(start, real)               # the real season opened earlier than the engine's usual date
            if start >= today:
                continue
            if today <= schedule.season_window(y, month, offset, start, season_end=ends.get(code))[1]:
                out.append((r, start, y))
            break
    return out


def run(w) -> dict:
    """Play the elapsed part of every season in progress. Call once, on a newly built world, before its first day."""
    if w.day_counter or active(w):
        raise RuntimeError("seasons in progress can only be set up before a world's first day")
    start = w.calendar.today
    targets = in_progress(w)
    report = {"start": format_day(start), "associations": len(targets), "simulated": 0, "real": 0, "from": None,
              "real_competitions": [], "unmatched_competitions": []}
    if not targets:
        w.meta["preseason"] = report
        return report
    progress.stage("preseason")
    _first_day_setup(w)
    from . import intl
    report["international_editions"] = intl.open_running_editions(w)
    at = w.tables["assocs"]
    for r, first, _ in targets:
        at.cols["next_start"][r] = first
    year = w.calendar.date.year if w.calendar.date.month > 1 else w.calendar.date.year - 1
    begin = min(min(first for _, first, _ in targets), ymd_to_day(year, 1, 1))     # international competitions open early in the year
    mt = w.tables["matches"]
    before = mt.n
    from .competitions import sys_competitions
    from .nations import sys_nations
    from .news import sys_news
    w.meta["preplay"] = {"until": start, "scores": {}, "real": [], "competitions": [], "unmatched": []}
    w.calendar.today = begin
    w.rt, w.version = None, w.version + 1
    try:
        while w.calendar.today < start:
            sys_nations(w)
            sys_competitions(w)
            sys_news(w)
            w.calendar.today += 1
            progress.step(w.calendar.today - begin, start - begin)
    finally:
        state = w.meta.pop("preplay")
        w.calendar.today = start
        w.rt, w.version = None, w.version + 1
    played = int((mt.col("status")[before:] == 1).sum())
    report.update({"from": format_day(begin), "real": len(state["real"]), "simulated": played - len(state["real"]),
                   "real_competitions": state["competitions"], "unmatched_competitions": state["unmatched"],
                   "real_matches": state["real"]})
    w.meta["preseason"] = report
    w.log_event("PreseasonPlayed", {"associations": len(targets), "simulated": report["simulated"], "real": report["real"]})
    return report


def _first_day_setup(w) -> None:
    """Squads, money, contracts and registration lists as the first day would create them, dated on the start date."""
    from . import academy, contracts, development, finance, registration
    academy.ensure_clubs(w)
    finance.ensure(w)
    development.ensure(w)
    if finance.enabled(w) and w.tables["economy"].n:
        contracts.cover(w)
        registration.refresh_all(w)
