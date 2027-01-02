"""A step's answer (B-core B.7 "Frames"; S2513, S2514, BC6a parts 2 and 3).

Every frame is columns and rows: a `row` frame has at most one row, a `scalar` one row and its value in the first
column. A cell is a text, a whole number, a decimal, a yes/no or nothing, never a float (INV-06), or a list of texts
in a `text_list` column, which only a `ledger` step makes (S2539); money is decimal text as the ledger or the query
wrote it, and its currency is the cell of `currency_column` in the same row. A column whose type nobody stated has the
type None.

**What may be added up** the step that made a column says (S2526; the owner, 2026-12-31: balances of different days,
"Never add them"): `adds` is `yes` or why not, and an amount that is what is held on one day names the column with that
day, `day_column`, as it names its currency's; after `appendTotal`, `total_column` names the one that says which rows
are totals. A function that takes an amount out of its row keeps these beside it.

A `pivot` frame (`app.recipes.core.pivots`) has its rows by columns in `pivot`, and the same as plain rows in `rows`.

`typed` makes a query's rows a frame. **Nothing is guessed** (S2512's Brief, items 3 to 6; S2514's 24 to 26):

- a column the step's `columns` types has each cell checked against that type and never converted to it, and one that
  does not fit is a located `SHAPE`. `money:<column>` and `units:<column>` take decimal text in plain notation, with a
  text in the named column of the same row; a REAL or a whole number is refused until BC7 reads it exactly. A `bool`
  takes SQLite's `1` and `0`, its only form of yes and no;
- **an amount is a balance only when its author marks it** (S2530; the owner, 2026-12-31: "A"): `["money:<column>",
  "day:<column>"]`, the second the column with the day it is held on, whose cells are days, one in each row with an
  amount. An amount with no mark is added over all rows, whatever its name or its values. A list, so that each entry
  names one column, to its end: no name needs an escape, and `money:<column>` alone means what it meant;
- a column it does not type says only what SQLite says of its cells: all numbers, `number`; all text, `text`; both, or
  no value at all, no type. Never money, a date or a yes/no from a name or a text's look;
- a type for a column the query does not give, two columns of one name, binary data and an infinity are `SHAPE`.

An issue names the column and the row, never the cell's value. Pure.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, cast

from app.domain.dates import is_date
from app.domain.money import is_amount
from app.measures.periods import StepFlow
from app.recipes.core.issues import Code, Issue, Parts, cut, issue

__all__ = [
    "NUMERIC",
    "TYPE_WORDS",
    "Adds",
    "Cell",
    "Column",
    "ColumnType",
    "Frame",
    "Pivot",
    "PivotColumn",
    "PivotLine",
    "Stated",
    "column_type",
    "typed",
]

type Cell = str | int | Decimal | bool | tuple[str, ...] | None
type ColumnType = Literal["money", "units", "number", "percent", "text", "text_list", "date", "bool", "account"]
type Adds = Literal["yes", "never", "totalled", "unstated", "repeated"]
"""Whether amounts of a column may be added: `never`, a sum of them means nothing (a year, a count of accounts);
`totalled`, some are totals of others already; `repeated`, one posting counts in several rows (one for each of its
tags); `unstated`, nobody said what they are."""
NUMERIC: Final = ("money", "units", "number", "percent")
"""The types whose cells compare as decimals."""
_AMOUNT_OF: Final = re.compile(r"(money|units):(.+)", re.DOTALL)
"""An amount's type, and the column that names its currency or commodity."""
PLAIN: Final = ("number", "percent", "text", "date", "bool", "account")
_DAY_OF: Final = re.compile(r"day:(.+)", re.DOTALL)
"""The column with the day of a balance."""
type Stated = str | Sequence[str]
"""What a step's `columns` says of a column: its type, or an amount's type and the column with its day."""
TYPE_WORDS: Final = (
    'a column type is "money:<currency column>", "units:<commodity column>", number, percent, text, date, bool or'
    " account; an amount is added over all rows, so write a balance with the column of its day,"
    ' ["money:<currency column>", "day:<day column>"], and balances of different days are never added'
)


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: ColumnType | None
    currency_column: str | None = None
    day_column: str | None = None
    """For an amount held on one day (a balance), the column with that day: rows of two days are never added."""
    adds: Adds = "yes"
    total_column: str | None = None
    """The column that says which rows are totals of others."""
    period: bool = False
    """Whether its cells say which period a row is of, as the step that made it states."""
    whole: bool = False
    """Whether a sum with an empty amount in it is empty too, as a cost's and a gain's is (the owner, 2027-01-01: "as
    recommended for both"): a part of them would read as the whole. Any other sum is of the amounts known."""
    flow: StepFlow | None = None
    """For the `flow` of a `ledger` step while all of it is here, what the step was asked for: what `ratio` divides.
    What a function gives has it only when the function is known to keep it (`app.recipes.core.functions.KEEPS`)."""

    @property
    def additive(self) -> bool:
        """Whether its cells may be added, those of one currency and one day."""
        return self.adds == "yes" and self.type in ("money", "units", "number")


@dataclass(frozen=True, slots=True)
class PivotColumn:
    key: Cell
    label: Cell
    """The key as it is shown (`formatColumn`)."""
    first_day: str | None
    last_day: str | None
    """The days its rows are of, when the step it was made from says them."""


@dataclass(frozen=True, slots=True)
class PivotLine:
    """One row of a pivot in one currency, or the line of the columns' totals of one currency (its key None)."""

    key: Cell
    currency: Cell
    cells: tuple[tuple[int, Cell], ...]
    """By the column's place, those there are: a cell with no row in it is not here, one not known is None."""
    total: Cell


@dataclass(frozen=True, slots=True)
class Pivot:
    columns: tuple[PivotColumn, ...]
    lines: tuple[PivotLine, ...]
    totals: tuple[PivotLine, ...]
    """The columns' totals and the grand total, a line for each currency; none when neither can be given."""
    row_totals: bool
    column_totals: bool
    """False when they would add what does not add up (balances of different days, percentages): then there are none."""


@dataclass(frozen=True, slots=True)
class Frame:
    shape: Literal["rows", "row", "scalar", "pivot"]
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]
    pivot: Pivot | None = None


def column_type(stated: Stated) -> tuple[ColumnType, str | None, str | None] | None:
    """What a step's `columns` says of one column: its type and, for an amount, the column that names its currency and,
    for a balance, the one with its day; None for what is no type."""
    if isinstance(stated, str):
        text, day = stated, None
    else:
        found = _DAY_OF.fullmatch(stated[1]) if len(stated) == 2 else None
        if found is None:
            return None
        text, day = stated[0], found.group(1)
    if (amount := _AMOUNT_OF.fullmatch(text)) is not None:
        return cast("ColumnType", amount.group(1)), amount.group(2), day
    return (cast("ColumnType", text), None, None) if text in PLAIN and day is None else None


class _Shape(Exception):
    """A column that does not hold what it should: which row, if one, and why, in our words."""

    def __init__(self, row: int | None, why: str) -> None:
        super().__init__(why if row is None else f"row {row} {why}")


def typed(
    names: Sequence[str],
    rows: Sequence[tuple[object, ...]],
    stated: Mapping[str, Stated],
    at: Parts,
    add: Callable[[Issue], None],
) -> Frame | None:
    """The frame of a query's `rows` under `names`, its columns typed as `stated` (the step's `columns`), or None after
    an issue for each wrong column (the step stands at `at`)."""
    wrong: list[Parts] = []

    def refuse(place: Parts, rule: str) -> None:
        wrong.append(place)
        add(issue(Code.SHAPE, (*at, *place), rule=rule))

    for name in dict.fromkeys(n for n in names if names.count(n) > 1):
        refuse(("sql",), f'the query gives two columns named "{name}"')
    for name in stated:
        if name not in names:
            refuse(("columns", name), "the query gives no column of that name")
    if wrong:
        return None
    columns: list[Column] = []
    cells: list[Sequence[Cell]] = []
    for i, name in enumerate(names):
        found = [row[i] for row in rows]
        try:
            column, read = _column(name, found, stated.get(name), names, rows)
        except _Shape as bad:
            refuse(("columns", name) if name in stated else ("sql",), f'"{cut(name, 40)}": {bad}')
            continue
        columns.append(column)
        cells.append(read)
    days = {column.day_column for column in columns}
    columns = [replace(column, period=True) if column.name in days else column for column in columns]
    return None if wrong else Frame("rows", tuple(columns), tuple(zip(*cells, strict=True)) if names else ())


def _column(
    name: str, found: Sequence[object], stated: Stated | None, names: Sequence[str], rows: Sequence[tuple[object, ...]]
) -> tuple[Column, Sequence[Cell]]:
    if stated is None:
        return Column(name, _said(found), adds="unstated"), [_untyped(n, cell) for n, cell in enumerate(found, start=1)]
    known = column_type(stated)
    if known is None:
        raise _Shape(None, TYPE_WORDS)
    kind, currency, day = known
    out = [None if cell is None else _cell(kind, n, cell) for n, cell in enumerate(found, start=1)]
    if currency is not None:
        if currency not in names:
            raise _Shape(None, f'the query gives no column "{currency}" to name its currency')
        at = names.index(currency)
        for n, (cell, row) in enumerate(zip(out, rows, strict=True), start=1):
            if cell is not None and not (isinstance(row[at], str) and row[at]):
                raise _Shape(n, f'has an amount and no currency in "{currency}"')
    if day is not None:
        _held_on(name, currency, day, names, out, rows)
    return Column(name, kind, currency, day), out


def _held_on(
    name: str,
    currency: str | None,
    day: str,
    names: Sequence[str],
    amounts: Sequence[Cell],
    rows: Sequence[tuple[object, ...]],
) -> None:
    """Refuses a balance's `day` column that is not one: every cell of it is a day or empty, and each amount has one."""
    said = cut(day, 24)
    if day not in names:
        raise _Shape(None, f'the query gives no column "{said}" to name its day')
    if day in (name, currency):
        raise _Shape(None, "its day stands in a column of its own")
    at = names.index(day)
    for n, (amount, row) in enumerate(zip(amounts, rows, strict=True), start=1):
        cell = row[at]
        if cell is None and amount is not None:
            raise _Shape(n, f'has an amount and no day in "{said}"')
        if cell is not None and not (isinstance(cell, str) and is_date(cell)):
            raise _Shape(n, f'has in "{said}" no day written YYYY-MM-DD')


def _said(found: Sequence[object]) -> ColumnType | None:
    """What SQLite says of an untyped column's cells (the module's docstring)."""
    kinds = {type(cell) for cell in found if cell is not None}
    if kinds == {str}:
        return "text"
    return "number" if kinds and kinds <= {int, float} else None  # not money: an untyped column


def _untyped(row: int, cell: object) -> Cell:
    if cell is None or isinstance(cell, str):
        return cell
    if isinstance(cell, bytes):
        raise _Shape(row, "is binary data")
    return _number(row, cell)


def _number(row: int, cell: object) -> Cell:
    """SQLite's whole number as it is, a REAL as the shortest decimal that is it (a number, never money)."""
    if isinstance(cell, int):
        return cell
    if not isinstance(cell, float) or not math.isfinite(cell):
        raise _Shape(row, "is not a finite number")
    return Decimal(repr(cell))  # exact: the shortest text of a number that is not money


def _cell(kind: ColumnType, row: int, cell: object) -> Cell:
    """`cell` when it is a value of `kind` (the module's docstring)."""
    match kind:
        case "money" | "units":
            if isinstance(cell, str) and is_amount(cell):
                return cell
            if isinstance(cell, int | float):
                raise _Shape(row, 'is a number, not an amount\'s decimal text; typed "number" it has no currency')
            raise _Shape(row, "is not an amount written as decimal text")
        case "number" | "percent":
            return _number(row, cell)
        case "bool":
            if type(cell) is int and cell in (0, 1):
                return cell == 1
            raise _Shape(row, "is neither 1 nor 0, SQLite's yes and no")
        case "date":
            if isinstance(cell, str) and is_date(cell):
                return cell
            raise _Shape(row, "is not a day written YYYY-MM-DD")
        case _:
            if isinstance(cell, str):
                return cell
            raise _Shape(row, "is not text")
