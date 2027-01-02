"""The columns a function's arguments name, and the amounts among them that may be added (B-core B.4 "Columns are
typed", B.8; S2513, S2526).

**A sum is of one currency and one day** (`Amounts`; S2526): amounts add up only in a column whose step says they do
(`Column.adds`), those of one currency each (the row's own `currency_column`), and never two balances of different days
(`day_column`; the owner, 2026-12-31: "Never add them"). An amount that is not known is left out of a sum and counted,
never taken for zero; with none known the sum is not known ("Total what is known, say so"). In a column that is `whole`
(a cost's, a gain's) one amount not known makes the sum not known (the owner, 2027-01-01: "as recommended for both").
Pure.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.domain.money import exact_sum, plain
from app.recipes.core.frames import NUMERIC, Cell, Column, Frame
from app.recipes.core.issues import Parts, cut

__all__ = [
    "Amounts",
    "BadArg",
    "Ident",
    "Key",
    "NotAdditive",
    "Row",
    "amounts",
    "beside",
    "comparable",
    "field_of",
    "group_field",
    "ident",
    "key_of",
    "short",
    "two_days",
]

type Row = tuple[Cell, ...]
type Key = tuple[bool, Decimal | str]
"""A cell to compare: whether it holds something, and what."""
type Ident = tuple[str, object]
"""A cell as a group's key: two cells are one key only when they are of one kind and equal."""


class _Refused(Exception):
    def __init__(self, key: Parts, why: str) -> None:
        super().__init__(why)
        self.key = key
        self.why = why


class BadArg(_Refused):
    """The argument at `key` does not fit the frame."""


class NotAdditive(_Refused):
    """What the argument at `key` asks to add does not add up."""


def short(name: str, limit: int = 40) -> str:
    """`name` for our sentence, which an issue cuts at 120 characters."""
    return cut(name, limit)


def field_of(frame: Frame, name: object, key: Parts) -> int:
    """The place of the column `name`, which the argument at `key` names."""
    for at, column in enumerate(frame.columns):
        if column.name == name:
            return at
    raise BadArg(key, f'the step it reads gives no column "{name}"')


def comparable(frame: Frame, name: object, key: Parts) -> int:
    """`field_of` for a column whose cells are to be compared: one that says what it holds, unless it is empty."""
    at = field_of(frame, name, key)
    if frame.columns[at].type is None and any(row[at] is not None for row in frame.rows):
        raise BadArg(key, f'the step it reads does not say what "{name}" holds; add it to "columns"')
    _no_list(frame.columns[at], key)
    return at


def _no_list(column: Column, key: Parts) -> None:
    if column.type == "text_list":
        raise BadArg(key, f'"{short(column.name)}" holds lists, which are not compared; name "account" instead')


def key_of(column: Column, cell: Cell) -> Key:
    if cell is None:
        return False, ""
    if column.type in NUMERIC:
        return True, cell if isinstance(cell, Decimal) else Decimal(str(cell))
    return True, str(cell)


def group_field(frame: Frame, name: object, key: Parts) -> int:
    """The place of a column whose cells make groups; an amount makes none, for 10 USD and 10 EUR are not one."""
    at = field_of(frame, name, key)
    if frame.columns[at].type in ("money", "units"):
        raise BadArg(key, f'"{short(str(name))}" holds amounts, and rows are never put together by an amount')
    _no_list(frame.columns[at], key)
    return at


def ident(cell: Cell) -> Ident:
    """`cell` as a key: 1 and 1.0 are one number, but 1, "1", yes, "" and nothing are five."""
    if isinstance(cell, bool):
        return "bool", cell
    return ("number", cell) if isinstance(cell, int | Decimal) else (type(cell).__name__, cell)


@dataclass(frozen=True, slots=True)
class Amounts:
    """A column whose amounts are added: its place, its currency's and its day's."""

    at: int
    column: Column
    key: Parts
    currency: int | None
    day: int | None

    @property
    def beside(self) -> tuple[int, ...]:
        """The columns that say what its amounts are of."""
        return tuple(at for at in (self.currency, self.day) if at is not None)

    def currency_of(self, row: Row) -> Cell:
        return None if self.currency is None else row[self.currency]

    def day_of(self, row: Row) -> Cell:
        return None if self.day is None else row[self.day]

    def sum(self, rows: Iterable[Row]) -> Cell:
        """The exact sum of the amounts known, rows of one currency given; None when none is known, or one of a column
        that is `whole` is not. Balances of two days are refused (`NotAdditive`)."""
        rows = list(rows)
        self.the_day(rows)
        return self.added([row[self.at] for row in rows])

    def days(self, rows: Iterable[Row]) -> set[Cell]:
        """The days its amounts in `rows` are of. A row with no day has no amount (`frames.typed`), so adds none."""
        return {day for row in rows if (day := self.day_of(row)) is not None}

    def the_day(self, rows: Iterable[Row]) -> Cell:
        """The one day a sum of `rows` is of, None when none is known; two are refused."""
        days = self.days(rows)
        if len(days) > 1:
            raise two_days(self.column.name, self.key)
        return next(iter(days), None)

    def added(self, cells: Iterable[Cell]) -> Cell:
        cells = list(cells)
        if self.column.whole and any(cell is None for cell in cells):
            return None
        known = [
            cell if isinstance(cell, str) else Decimal(str(cell))  # exact: an int or a Decimal, for no cell is a float
            for cell in cells
            if cell is not None
        ]
        if not known:
            return None
        total = exact_sum(known)
        return total if self.column.type == "number" else plain(total)

    def unknown(self, rows: Sequence[Row]) -> int:
        return sum(row[self.at] is None for row in rows)


def two_days(name: str, key: Parts) -> NotAdditive:
    return NotAdditive(key, f'"{short(name)}" is what is held on one day, and these rows are of different days')


def amounts(frame: Frame, name: object, key: Parts) -> Amounts:
    """The amounts of the column `name`; one of them that is no amount is `BadArg`, one that does not add up
    `NotAdditive`."""
    at = field_of(frame, name, key)
    column = frame.columns[at]
    said = short(column.name)
    if column.type is None or column.adds == "unstated":  # never "type it number": 47 USD and 500 INR would be 547
        how = 'in "columns": "money:<currency column>"; a "number" has no currency: all rows are added'
        raise BadArg(key, f'type "{short(column.name, 24)}" {how}')
    if column.type not in NUMERIC:
        raise BadArg(key, f'"{said}" holds {column.type} values, not amounts')
    currency, day = beside(frame, column, key)
    if column.adds == "totalled":
        raise NotAdditive(key, f'some rows of "{said}" are totals of others already')
    if column.adds == "repeated":
        raise NotAdditive(key, f'"{said}" counts a posting under each of its tags, so its rows add up to too much')
    if column.type == "percent":
        raise NotAdditive(key, f'"{said}" holds percentages')
    if column.adds == "never":
        raise NotAdditive(key, f'"{said}" holds numbers whose sum means nothing')
    return Amounts(at, column, key, currency, day)


def beside(frame: Frame, column: Column, key: Parts) -> tuple[int | None, int | None]:
    """The places of the columns with the currency and the day of the amounts of `column`. One that an earlier step
    dropped, and a currency that is an amount itself, are `BadArg`: without it, two currencies would be one sum."""
    places = {one.name: at for at, one in enumerate(frame.columns)}
    said = short(column.name, 24)

    def place(name: str | None) -> int | None:
        if name is not None and name not in places:
            rule = f'the step it reads gives no column "{short(name, 24)}", which names what "{said}" is of'
            raise BadArg(key, rule)
        return None if name is None else places[name]

    currency, day = place(column.currency_column), place(column.day_column)
    for what, at in (("currency", currency), ("day", day)):
        if at is not None and frame.columns[at].type in NUMERIC:
            raise BadArg(key, f'"{said}" has its {what} in "{short(frame.columns[at].name, 24)}", which holds numbers')
    return currency, day
