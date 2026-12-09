"""Day-precision game calendar. A day is an int: the proleptic Gregorian ordinal (``datetime.date.toordinal``)."""
from __future__ import annotations

import datetime as _dt

import numpy as np

_UNIX_EPOCH_ORDINAL = _dt.date(1970, 1, 1).toordinal()


def ymd_to_day(year: int, month: int, day: int) -> int:
    return _dt.date(year, month, day).toordinal()


def day_to_date(day: int) -> _dt.date:
    return _dt.date.fromordinal(int(day))


def format_day(day: int) -> str:
    return day_to_date(day).isoformat()


def days_to_datetime64(days: np.ndarray) -> np.ndarray:
    return (days.astype(np.int64) - _UNIX_EPOCH_ORDINAL).astype("datetime64[D]")


def age_years(birth_days: np.ndarray, today: int) -> np.ndarray:
    """Exact completed years on ``today`` for an array of birth days (vectorised)."""
    b = days_to_datetime64(birth_days)
    t = np.datetime64(int(today) - _UNIX_EPOCH_ORDINAL, "D")
    by = b.astype("datetime64[Y]").astype(np.int64) + 1970
    bm = b.astype("datetime64[M]").astype(np.int64) % 12 + 1
    bd = (b - b.astype("datetime64[M]").astype("datetime64[D]")).astype(np.int64) + 1
    ty = int(t.astype("datetime64[Y]").astype(np.int64)) + 1970
    tm = int(t.astype("datetime64[M]").astype(np.int64)) % 12 + 1
    td = int((t - t.astype("datetime64[M]").astype("datetime64[D]")).astype(np.int64)) + 1
    years = ty - by
    before_birthday = (tm < bm) | ((tm == bm) & (td < bd))
    return (years - before_birthday.astype(np.int64)).astype(np.int16)


class GameCalendar:
    def __init__(self, start_day: int):
        self.start_day = int(start_day)
        self.today = int(start_day)

    def advance(self, days: int = 1) -> int:
        if days < 0:
            raise ValueError("time cannot go backwards")
        self.today += int(days)
        return self.today

    @property
    def date(self) -> _dt.date:
        return day_to_date(self.today)

    def is_first_of_month(self) -> bool:
        return self.date.day == 1

    def to_dict(self) -> dict:
        return {"start_day": self.start_day, "today": self.today}

    @classmethod
    def from_dict(cls, d: dict) -> "GameCalendar":
        c = cls(d["start_day"])
        c.today = int(d["today"])
        return c


def parse_day(text: str) -> int:
    """'YYYY-MM-DD' -> day number (ValueError otherwise)."""
    y, m, d = (int(x) for x in str(text).strip().split("-"))
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise ValueError(text)
    return ymd_to_day(y, m, d)
