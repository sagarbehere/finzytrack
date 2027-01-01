"""The periods of a series (`app.measures.periods`; S2522). Spec: B-core B.4 `every`, B-boards B.8 items 4 and 7; the
weeks are ISO 8601's (2026-01-01 is a Thursday, so 2026-W01 starts on Monday 2025-12-29)."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise

import pytest

from app.measures.periods import EVERY, Every, split

pytestmark = pytest.mark.cap("CAP-DASH-LEDGER-STEP")


@pytest.mark.parametrize(
    ("every", "first", "last", "want"),
    [
        ("year", "2025-12-31", "2026-01-01", ["2025 12-31 12-31", "2026 01-01 01-01"]),
        ("quarter", "2026-02-10", "2026-04-30", ["2026-Q1 02-10 03-31", "2026-Q2 04-01 04-30"]),
        ("quarter", "2026-09-30", "2026-10-01", ["2026-Q3 09-30 09-30", "2026-Q4 10-01 10-01"]),
        ("month", "2026-03-10", "2026-04-02", ["2026-03 03-10 03-31", "2026-04 04-01 04-02"]),
        ("month", "2028-02-01", "2028-02-29", ["2028-02 02-01 02-29"]),
        ("month", "2026-12-05", "2026-12-31", ["2026-12 12-05 12-31"]),
        ("week", "2025-12-28", "2026-01-05", ["2025-W52 12-28 12-28", "2026-W01 12-29 01-04", "2026-W02 01-05 01-05"]),
        ("day", "2026-02-28", "2026-03-01", ["2026-02-28 02-28 02-28", "2026-03-01 03-01 03-01"]),
    ],
)
def test_a_range_is_cut_into_its_periods(every: Every, first: str, last: str, want: list[str]) -> None:
    got = split(date.fromisoformat(first), date.fromisoformat(last), every)
    assert [f"{p.key} {p.first:%m-%d} {p.last:%m-%d}" for p in got] == want


def test_a_quarter_has_its_first_months_number() -> None:
    got = split(date(2026, 1, 15), date(2026, 12, 31), "quarter")
    assert [(p.year, p.month) for p in got] == [(2026, 1), (2026, 4), (2026, 7), (2026, 10)]


@pytest.mark.parametrize("every", EVERY)
def test_every_day_is_in_one_period_and_the_keys_grow(every: Every) -> None:
    first, last = date(2023, 11, 17), date(2026, 2, 3)
    periods = list(split(first, last, every))
    assert (periods[0].first, periods[-1].last) == (first, last)
    assert all(b.first - a.last == timedelta(days=1) for a, b in pairwise(periods))
    keys = [p.key for p in periods]
    assert keys == sorted(set(keys))


@pytest.mark.parametrize("every", EVERY)
def test_the_calendars_last_day_ends_a_series(every: Every) -> None:
    assert [p.last for p in split(date(9999, 12, 31), date.max, every)] == [date.max]


def test_a_range_turned_round_has_no_period() -> None:
    assert list(split(date(2026, 3, 2), date(2026, 3, 1), "day")) == []
