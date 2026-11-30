"""Calendar helpers. Month index 0 is June 2024; every instant is UTC epoch seconds."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, timedelta

FIRST_YEAR, FIRST_MONTH = 2024, 6
N_MONTHS = 29  # Jun 2024 .. Oct 2026 inclusive
ANCHOR = 16  # Oct 2025: the base month of the Oct 2026 headline
HEADLINE = 28  # Oct 2026
EXPORT_DATE = date(2026, 11, 1)


def ym(i: int) -> tuple[int, int]:
    total = FIRST_YEAR * 12 + (FIRST_MONTH - 1) + i
    return total // 12, total % 12 + 1


def label(i: int) -> str:
    y, m = ym(i)
    return f"{y:04d}-{m:02d}"


def index_of(label_: str) -> int:
    y, m = (int(p) for p in label_.split("-"))
    return (y * 12 + m - 1) - (FIRST_YEAR * 12 + FIRST_MONTH - 1)


def first_day(i: int) -> date:
    y, m = ym(i)
    return date(y, m, 1)


def last_day(i: int) -> date:
    y, m = ym(i)
    return date(y, m, calendar.monthrange(y, m)[1])


def days_in(i: int) -> int:
    return last_day(i).day


def epoch(d: date, seconds: int = 0) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) + seconds


def month_start(i: int) -> int:
    """First instant of month i."""
    return epoch(first_day(i))


def month_end(i: int) -> int:
    """Month-end instant: the last second of month i. Balances are measured here."""
    return month_start(i + 1) - 1


def day_instant(i: int, day: int, seconds: int = 0) -> int:
    y, m = ym(i)
    return epoch(date(y, m, day), seconds)


def month_of(ts: int) -> int:
    d = datetime.fromtimestamp(ts, tz=UTC)
    return (d.year * 12 + d.month - 1) - (FIRST_YEAR * 12 + FIRST_MONTH - 1)


def to_date(ts: int) -> date:
    return datetime.fromtimestamp(ts, tz=UTC).date()


def add_days(d: date, n: int) -> date:
    return d + timedelta(days=n)


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)
