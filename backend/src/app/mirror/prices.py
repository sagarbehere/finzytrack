"""The mirror's prices as the domain's `PriceIndex`, and SQL's `price_asof` over it (S2527, BC11; B-core B.5; ADR-0016).

`price_index` reads `m_prices` by `id`, which is Beancount's entry order (`tests/mirror/test_prices_real_mirror.py`),
and hands every row to `app.domain.prices`, which makes every choice: nothing here compares two prices. The read has a
connection of its own, so it can be made while a user's statement runs on another.

`PriceAsof` is `price_asof(base, quote, date)` for one statement: what one `base` was worth in `quote` on `date`, as a
REAL (ADR-0016), or NULL when no price says it. A REAL holds about 15 digits; the app's own figures read the domain's
exact lookup, never this. It answers for the `today` the index was made with: SQL is never asked for the day.

- **The date is a text `YYYY-MM-DD`.** Anything else, a NULL too, is an error of the statement with its own words
  (`why`): as NULL it would read as "no price", and a total would lose the row with nothing said.
- **A NULL commodity or currency gives NULL**: a posting with no cost has no cost currency, so no price is asked for.
  A number or binary data there is an error.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Final, LiteralString

from app.domain.money import plain
from app.domain.prices import PriceIndex, WrittenPrice
from app.mirror.files import MirrorUnavailable, NotAMirrorError, app_read_outcome, open_mirror, require_table

__all__ = ["PRICE_ASOF", "PriceAsof", "price_index", "register_price_asof"]

PRICE_ASOF: Final = ("price_asof", 3)
"""Its name in SQL and how many values it takes."""
NO_DAY: Final = "price_asof was given no date (NULL): it takes a date as YYYY-MM-DD"
NOT_A_DAY: Final = "price_asof takes a date as YYYY-MM-DD, such as 2026-12-31, as its third value"
NOT_CODES: Final = "price_asof takes a commodity and a currency, as text, as its first two values"

LOOK_EVERY: Final = 10_000
"""The most prices read between two calls of `look`."""
_NOT_A_PRICE: Final = "prices has a row whose values are not of their columns' kinds"
PRICES_SQL: Final[LiteralString] = "SELECT date, base_currency, quote_number, quote_currency FROM m_prices ORDER BY id"


def price_index(
    path: str,
    today: date,
    late: Callable[[], bool] | None = None,
    steps: int = 0,
    look: Callable[[], None] | None = None,
    *,
    in_order: bool = False,
) -> PriceIndex | MirrorUnavailable:
    """The prices of the mirror file `path` as of `today`. Two ways to end the read early: `late` is asked every `steps`
    steps of SQLite, and once it says so the read ends with SQLite's own interrupt (`sqlite3.OperationalError`);
    `look`, which may raise, is called every `LOOK_EVERY` prices and as `PriceIndex` has it. SQLite out of its heap is
    a `MemoryError`."""
    mirror = open_mirror(path)
    if isinstance(mirror, MirrorUnavailable):
        if mirror.reason == "out_of_memory":  # the statement's own doing: it has the heap
            raise MemoryError
        return mirror
    con = mirror.con
    try:
        if late is not None:
            con.set_progress_handler(late, steps)
        require_table(con, "m_prices")
        return PriceIndex(_written(con.execute(PRICES_SQL), look), today, look, in_order=in_order)
    except NotAMirrorError as e:
        return MirrorUnavailable("not_a_mirror", str(e))
    except sqlite3.Error as e:
        if (outcome := app_read_outcome(e)) is not None:
            return outcome
        raise
    finally:
        con.close()


def _written(rows: sqlite3.Cursor, look: Callable[[], None] | None) -> Iterator[WrittenPrice]:
    days: dict[str, date] = {}  # one object a day, however many prices it has
    codes: dict[str, str] = {}
    for n, (day_text, base, number, quote) in enumerate(rows, start=1):
        if look is not None and n % LOOK_EVERY == 0:
            look()
        if not all(isinstance(value, str) for value in (day_text, base, number, quote)):
            raise NotAMirrorError(_NOT_A_PRICE)
        day = days.get(day_text)
        if day is None:
            day = _day(day_text)
            if day is None:
                raise NotAMirrorError(_NOT_A_PRICE)
            days[day_text] = day
        yield WrittenPrice(day, codes.setdefault(base, base), _number(number), codes.setdefault(quote, quote))


def _number(text: str) -> Decimal:
    """The number of the mirror's plain decimal text."""
    try:
        value = Decimal(text)  # exact: a text, whatever its length
    except InvalidOperation as e:
        raise NotAMirrorError(_NOT_A_PRICE) from e
    if not value.is_finite() or plain(value) != text:
        raise NotAMirrorError(_NOT_A_PRICE)
    return value


def _day(text: str) -> date | None:
    """The day `text` names as YYYY-MM-DD, the one form the mirror writes; None for any other text."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return None
    return day if day.isoformat() == text else None  # Python reads 20261231 and 2026-W53-4 too


def register_price_asof(con: sqlite3.Connection, function: Callable[..., float | None]) -> None:
    """`function` as `price_asof` on `con`. The same values give the same answer all through a statement."""
    name, arity = PRICE_ASOF
    con.create_function(name, arity, function, deterministic=True)


class PriceAsof:
    """`price_asof` for one statement (the module's docstring). `index` is asked at the first call that needs it.

    SQLite says only that a function raised, so what it was is kept: `why`, the words for a mistake of the statement's;
    `unavailable`, when the mirror's prices cannot be read; `fault`, anything else, for the caller to raise. SQLite out
    of memory is none of them: Python gives it to SQLite as such."""

    __slots__ = ("_index", "fault", "unavailable", "why")

    def __init__(self, index: Callable[[], PriceIndex | MirrorUnavailable]) -> None:
        self._index = index
        self.why: str | None = None
        self.unavailable: MirrorUnavailable | None = None
        self.fault: Exception | None = None

    def __call__(self, base: object, quote: object, day: object) -> float | None:
        try:
            return self._answer(base, quote, day)
        except MemoryError:
            raise
        except Exception as e:
            if self.why is None and self.unavailable is None:
                self.fault = e
            raise

    def _answer(self, base: object, quote: object, day: object) -> float | None:
        on = _day(day) if isinstance(day, str) else None
        if on is None:
            self.why = NO_DAY if day is None else NOT_A_DAY
            raise ValueError(self.why)
        if not isinstance(base, str | None) or not isinstance(quote, str | None):
            self.why = NOT_CODES
            raise TypeError(self.why)
        if base is None or quote is None:
            return None
        index = self._index()
        if isinstance(index, MirrorUnavailable):
            self.unavailable = index
            raise OSError(index.detail)
        found = index.price_on(base, quote, on)
        return None if found is None else float(found.number)  # not money: SQL's REAL (ADR-0016), no figure of the app
