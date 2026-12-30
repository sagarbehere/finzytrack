"""A step's answer (B-core B.7 "Frames"; S2513, S2514, BC6a parts 2 and 3).

Every frame is columns and rows: a `row` frame has at most one row, a `scalar` one row and its value in the first
column. A cell is a text, a whole number, a decimal, a yes/no or nothing, never a float (INV-06); money is decimal text
as the ledger or the query wrote it, and its currency is the cell of `currency_column` in the same row. A column whose
type nobody stated has the type None.

`typed` makes a query's rows a frame. **Nothing is guessed** (S2512's Brief, items 3 to 6; S2514's 24 to 26):

- a column the step's `columns` types has each cell checked against that type and never converted to it, and one that
  does not fit is a located `SHAPE`. `money:<column>` and `units:<column>` take decimal text in plain notation, with a
  text in the named column of the same row; a REAL or a whole number is refused until BC7 reads it exactly. A `bool`
  takes SQLite's `1` and `0`, its only form of yes and no;
- a column it does not type says only what SQLite says of its cells: all numbers, `number`; all text, `text`; both, or
  no value at all, no type. Never money, a date or a yes/no from a name or a text's look;
- a type for a column the query does not give, two columns of one name, binary data and an infinity are `SHAPE`.

An issue names the column and the row, never the cell's value. Pure.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, cast

from app.recipes.core.issues import Code, Issue, Parts, cut, issue
from app.recipes.core.params import is_date

__all__ = ["NUMERIC", "TYPE_WORDS", "Cell", "Column", "ColumnType", "Frame", "column_type", "is_amount", "typed"]

type Cell = str | int | Decimal | bool | None
type ColumnType = Literal["money", "units", "number", "percent", "text", "date", "bool", "account"]
NUMERIC: Final = ("money", "units", "number", "percent")
"""The types whose cells compare as decimals."""
_AMOUNT_OF: Final = re.compile(r"(money|units):(.+)", re.DOTALL)
"""An amount's type, and the column that names its currency or commodity."""
MAX_AMOUNT: Final = 128
"""The characters of an amount: twice the 64 digits an amount a user writes may have, for a sum of them."""
PLAIN: Final = ("number", "percent", "text", "date", "bool", "account")
TYPE_WORDS: Final = (
    'a column type is "money:<currency column>", "units:<commodity column>", number, percent, text, date, bool or'
    " account"
)


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: ColumnType | None
    currency_column: str | None = None


@dataclass(frozen=True, slots=True)
class Frame:
    shape: Literal["rows", "row", "scalar"]
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]


def column_type(text: str) -> tuple[ColumnType, str | None] | None:
    """What a step's `columns` says of one column: its type and, for an amount, the column that names its currency;
    None for a text that is no type."""
    if (amount := _AMOUNT_OF.fullmatch(text)) is not None:
        return cast("ColumnType", amount.group(1)), amount.group(2)
    return (cast("ColumnType", text), None) if text in PLAIN else None


def is_amount(text: str) -> bool:
    """Whether `text` is a number in the wire's plain notation (`app.domain.money`), as the ledger's amounts are. Judged
    on the text: a number made of `1E+1000000000` would be written out as a billion digits (S2514 RT-H1)."""
    if len(text) > MAX_AMOUNT:
        return False
    whole, point, part = text.removeprefix("-").partition(".")
    return all(digits.isascii() and digits.isdigit() for digits in ((whole, part) if point else (whole,)))


class _Shape(Exception):
    """A column that does not hold what it should: which row, if one, and why, in our words."""

    def __init__(self, row: int | None, why: str) -> None:
        super().__init__(why if row is None else f"row {row} {why}")


def typed(
    names: Sequence[str],
    rows: Sequence[tuple[object, ...]],
    stated: Mapping[str, str],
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
    return None if wrong else Frame("rows", tuple(columns), tuple(zip(*cells, strict=True)) if names else ())


def _column(
    name: str, found: Sequence[object], stated: str | None, names: Sequence[str], rows: Sequence[tuple[object, ...]]
) -> tuple[Column, Sequence[Cell]]:
    if stated is None:
        return Column(name, _said(found)), [_untyped(n, cell) for n, cell in enumerate(found, start=1)]
    known = column_type(stated)
    if known is None:
        raise _Shape(None, TYPE_WORDS)
    kind, currency = known
    out = [None if cell is None else _cell(kind, n, cell) for n, cell in enumerate(found, start=1)]
    if currency is not None:
        if currency not in names:
            raise _Shape(None, f'the query gives no column "{currency}" to name its currency')
        at = names.index(currency)
        for n, (cell, row) in enumerate(zip(out, rows, strict=True), start=1):
            if cell is not None and not (isinstance(row[at], str) and row[at]):
                raise _Shape(n, f'has an amount and no currency in "{currency}"')
    return Column(name, kind, currency), out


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
