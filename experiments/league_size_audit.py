"""Audit of the old 24-club league limit (subphase A). Measures, for the legacy one-round-per-week scheduler, how long a
double round robin of n clubs takes in a real association calendar and whether the season collides with the next season's
start. Usage: .venv\\Scripts\\python.exe experiments\\league_size_audit.py [out.json]"""
from __future__ import annotations

import datetime as dt
import json
import sys

from footballuniverse import nations
from footballuniverse.calendar import format_day
from footballuniverse.calendars import has_winter_break, next_start_on_or_after, season_start_day


def legacy_blackout(day: int) -> bool:
    """The tournament rule the audited scheduler ran with (before the real calendar of stage E6): windows plus fixed blocks.
    Frozen here so the audit keeps describing the old engine, not today's calendar data."""
    d = dt.date.fromordinal(int(day))
    y, md = d.year, (d.month, d.day)
    return (day in nations.window_days(y) or (y % 4 == 2 and (6, 8) <= md < (7, 14))
            or (y % 4 in (0, 3) and (6, 10) <= md < (7, 11)) or (y % 4 == 3 and (1, 8) <= md < (2, 10)))


def legacy_last_day(n: int, start_month: int, year: int = 2026, offset: int = 0) -> tuple:
    """Re-implementation of the pre-A scheduler loop of competitions.start_season (one round per 7 days, skip blackouts,
    winter break after half the rounds) for an otherwise empty calendar."""
    start = season_start_day(year, start_month, offset)
    rounds = 2 * (n - 1 + (n & 1))
    brk = 21 if has_winter_break(start_month) else 0
    prev = -10 ** 9
    for r in range(rounds):
        day = max(start + 7 * r + (brk if r >= rounds // 2 else 0), prev + 7)
        while legacy_blackout(day):
            day += 7
        prev = day
    nxt_regular = season_start_day(year + 1, start_month, offset)
    return start, prev, nxt_regular


def main(out=None) -> int:
    rows = []
    for month in (2, 3, 7, 8):
        for n in (18, 20, 22, 24, 25, 26, 28, 30, 38, 48):
            s, last, nxt = legacy_last_day(n, month)
            actual_next, yr = next_start_on_or_after(last + 1, month, 0)
            rows.append(dict(start_month=month, clubs=n, rounds=2 * (n - 1 + (n & 1)), first=format_day(s), last=format_day(last),
                             days=last - s, regular_next_start=format_day(nxt), fits=last < nxt,
                             next_start_used=format_day(actual_next), skipped_seasons=yr - 2027))
    for r in rows:
        print(f"m={r['start_month']:2d} n={r['clubs']:2d} rounds={r['rounds']:2d} {r['first']} -> {r['last']} "
              f"fits={r['fits']!s:5} next={r['next_start_used']} skipped={r['skipped_seasons']}")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
