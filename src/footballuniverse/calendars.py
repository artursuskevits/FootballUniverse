"""National season calendars. Associations do NOT share a season: start months differ by region, the season is labelled by
its start year, and a season may cross the calendar year ("2026/27") or not ("2026")."""
from __future__ import annotations

import datetime as _dt

from .rng import stable_name_hash

# confederation -> (months to choose from, deterministic by association code)
_MONTHS = {
    "UEFA": (8, 8, 8, 8, 8, 9, 7),
    "CONMEBOL": (2, 2, 2, 4, 1),
    "CONCACAF": (1, 2, 2, 7, 8, 3),
    "CAF": (8, 8, 9, 9, 10, 2, 3),
    "AFC": (2, 3, 3, 8, 9, 10, 2),
    "OFC": (3, 4, 9, 10, 2),
}
# well-known exceptions by FIFA code (spring-summer leagues etc.); used as data, extendable
_OVERRIDES = {
    "NOR": 3, "SWE": 4, "FIN": 4, "ISL": 4, "IRL": 2, "NIR": 8, "FRO": 3, "LVA": 3, "LTU": 3, "EST": 3, "BLR": 3,
    "KAZ": 3, "RUS": 7, "JPN": 2, "KOR": 3, "CHN": 3, "AUS": 10, "NZL": 10, "IND": 9, "KSA": 8, "QAT": 8, "UAE": 9,
    "RSA": 8, "BRA": 4, "ARG": 2, "MEX": 7, "USA": 3, "CAN": 4, "BRU": 3,
}


def season_start_month(fifa_code: str, confed: str) -> int:
    if fifa_code in _OVERRIDES:
        return _OVERRIDES[fifa_code]
    opts = _MONTHS[confed]
    return opts[stable_name_hash(fifa_code) % len(opts)]


def start_offset_days(fifa_code: str) -> int:
    return stable_name_hash("off:" + fifa_code) % 14


def season_start_day(year: int, month: int, offset: int) -> int:
    """First Saturday on/after (1st of month + offset)."""
    d = _dt.date(year, month, 1) + _dt.timedelta(days=offset)
    d += _dt.timedelta(days=(5 - d.weekday()) % 7)
    return d.toordinal()


def next_start_on_or_after(day: int, month: int, offset: int) -> tuple:
    """Return (start_day, season_year) of the first season start >= ``day``."""
    y = _dt.date.fromordinal(day).year - 1
    while True:
        s = season_start_day(y, month, offset)
        if s >= day:
            return s, y
        y += 1


def has_winter_break(month: int) -> bool:
    return month in (7, 8, 9, 10)


def season_label(season_year: int, start_month: int, last_match_day: int | None = None) -> str:
    """'2026/27' when the season crosses the calendar year, else '2026'."""
    if last_match_day is not None:
        crosses = _dt.date.fromordinal(last_match_day).year > season_year
    else:
        crosses = has_winter_break(start_month)
    return f"{season_year}/{(season_year + 1) % 100:02d}" if crosses else str(season_year)
