"""The periods of a series (B-core B.4 `every`; B-boards B.8 items 4 and 7; S2522, BC12a).

`split` cuts a range of days into calendar years, quarters, months, weeks or days, in order and without a gap. A period
at an end of the range has only the range's days (`first`, `last`), so a link with its dates gives its own figure. A
week is ISO 8601's, Monday to Sunday, and belongs to the year its Thursday is in. Pure."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final, Literal

__all__ = ["EVERY", "Every", "Period", "split"]

type Every = Literal["day", "week", "month", "quarter", "year"]
EVERY: Final[tuple[Every, ...]] = ("day", "week", "month", "quarter", "year")


@dataclass(frozen=True, slots=True)
class Period:
    key: str
    """`2026`, `2026-Q1`, `2026-03`, `2026-W10` or `2026-03-05`: in one series, the text's order is the days'."""
    first: date
    last: date
    year: int
    month: int | None
    """A month's number, or the number of a quarter's first month; None in the other series."""


@dataclass(frozen=True, slots=True)
class StepFlow:
    """What a step's `flow` was asked for, never what its rows say: two flows with the same one count the same days in
    the same periods (S2537)."""

    first: date | None
    """None for a flow since the start."""
    last: date
    every: Every | None
    exclude: bool
    """Whether what is dated after today is left out."""
    period: str | None
    """The column that names the whole period of a row, in a series."""
    closed: bool
    """Whether closed accounts may have rows of their own (`include_closed`). Without them a step by account leaves
    their flow out, and in any other step it counts all the same; the mark does not say which of the two it is."""


def split(first: date, last: date, every: Every) -> Iterator[Period]:
    """The periods from `first` to `last`, both included."""
    start: date | None = first
    while start is not None and start <= last:
        key, year, month, end = _of(start, every)
        yield Period(key, start, min(end, last), year, month)
        start = end + timedelta(days=1) if end < last else None


def _of(day: date, every: Every) -> tuple[str, int, int | None, date]:
    """The key, year and month number of the period `day` is in, and its last day."""
    match every:
        case "day":
            return day.isoformat(), day.year, None, day
        case "week":
            year, week, weekday = day.isocalendar()
            end = date.max if (date.max - day).days < 7 - weekday else day + timedelta(days=7 - weekday)
            return f"{year:04}-W{week:02}", year, None, end
        case "month":
            return f"{day.year:04}-{day.month:02}", day.year, day.month, _month_end(day.year, day.month)
        case "quarter":
            quarter = (day.month + 2) // 3
            return f"{day.year:04}-Q{quarter}", day.year, quarter * 3 - 2, _month_end(day.year, quarter * 3)
        case "year":
            return f"{day.year:04}", day.year, None, date(day.year, 12, 31)


def _month_end(year: int, month: int) -> date:
    return date(year, 12, 31) if month == 12 else date(year, month + 1, 1) - timedelta(days=1)
