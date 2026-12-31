"""Civil dates (INV-07; ADR-0023; EP-23): the one home of "today" on the main sidecar.

A date the user sees or the ledger holds is a civil date in the user's time zone, never the UTC date: at 21:30 on
31 March in Los Angeles it is already 04:30 on 1 April in UTC, and an entry dated by UTC would land on the wrong day.
"Today" is `civil_date(clock.now())`: the injected clock's instant (EP-10) in the zone the app runs in, which on the
desktop is the user's. A caller that reads the clock once for both a date and an instant passes the same `now` to
both. `scripts/check_money_dates.py` refuses `.date()` and `.astimezone()` without a zone everywhere else.

A spreadsheet's date cell is a wall date and time with no zone, never an instant: `wall_day` gives the day it names
(A-import slice I2, S0296), and refuses an instant, whose day depends on the zone (`civil_date`).

`MONTHS` holds the months' names, as the app shows them; `is_date` says whether a text is a day.
"""

from __future__ import annotations

from datetime import date, datetime, tzinfo
from typing import Final

MONTHS: Final = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip


def is_date(text: str) -> bool:
    """Whether `text` is a day of the calendar written `YYYY-MM-DD`."""
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def civil_date(instant: datetime, tz: tzinfo | None = None) -> date:
    """The civil date of `instant` in `tz`; without `tz`, in the zone the app runs in (the machine's; INV-07).

    A wall time without a UTC offset is refused: it is not an instant, and reading it in some zone would guess.
    """
    if instant.tzinfo is None or instant.utcoffset() is None:
        msg = f"a civil date needs an instant with a UTC offset, not {instant.isoformat()}"
        raise ValueError(msg)
    return instant.astimezone(tz).date()


def wall_day(value: date) -> date:
    """The day a date, or a date and time without a zone (a spreadsheet cell's wall time), names (module docstring)."""
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is not None:
        msg = f"a wall day needs a date and time without a zone, not {value.isoformat()}"
        raise ValueError(msg)
    return value.date()
