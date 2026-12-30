"""The catalog functions that sum nothing (B-core B.1 `fn`, B.8; S2513, BC6a part 2).

`firstRow`, `firstValue`, `sortBy`, `limit`, `pluck` and `where` over one frame; the summing ones are BC8's, the
budget joins BC14's and BC15's (`app.recipes.core.plan.NOT_BUILT`). Their arguments were read by the catalog's models
after substitution (`app.recipes.usecases.arguments`); what those cannot know, the frame's columns, is judged here:

- **cells compare by their column's type**: money, units, numbers and percentages as decimals; everything else as it
  is written, so a text column sorts `10` before `9`. A column nobody typed cannot be compared (`BAD_ARG`), unless it
  is empty;
- an empty cell sorts first (last with `desc`), as in SQLite; equal rows keep their order;
- `where` keeps the rows that meet every condition given (v0.3 used one: `in`, else `notEquals`, else `equals`);
  `notEquals` keeps an empty cell, as v0.3 did;
- an amount taken out of its row (`firstValue`, `pluck`) keeps its currency column beside it.

Pure.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final, cast

from app.recipes.core.frames import NUMERIC, Cell, Column, Frame, is_amount
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.params import is_date

__all__ = ["RUNS", "apply"]

RUNS: Final = ("firstRow", "firstValue", "sortBy", "limit", "pluck", "where")
DEFAULT_LIMIT: Final = 10


class _BadArg(Exception):
    def __init__(self, key: Parts, rule: str) -> None:
        super().__init__(rule)
        self.key = key
        self.rule = rule


def apply(fn: str, frame: Frame, args: Mapping[str, object], at: Parts, add: Callable[[Issue], None]) -> Frame | None:
    """`fn` (one of `RUNS`) over `frame`, or None after an issue about one of its arguments (the step stands at
    `at`)."""
    try:
        return _apply(fn, frame, args)
    except _BadArg as bad:
        add(issue(Code.BAD_ARG, (*at, "args", *bad.key), rule=bad.rule))
        return None


def _apply(fn: str, frame: Frame, args: Mapping[str, object]) -> Frame:
    match fn:
        case "firstRow":
            return Frame("row", frame.columns, frame.rows[:1])
        case "firstValue":
            return _only(Frame("scalar", frame.columns, frame.rows[:1]), 0)
        case "limit":
            count = args.get("count")
            return Frame("rows", frame.columns, frame.rows[: count if isinstance(count, int) else DEFAULT_LIMIT])
        case "pluck":
            return _only(Frame("rows", frame.columns, frame.rows), _field(frame, args))
        case "sortBy":
            at = _comparable(frame, args)
            rows = sorted(
                frame.rows, key=lambda row: _key(frame.columns[at], row[at]), reverse=args.get("order") == "desc"
            )
            return Frame("rows", frame.columns, tuple(rows))
        case _:
            return _where(frame, args)


def _where(frame: Frame, args: Mapping[str, object]) -> Frame:
    given = [key for key in ("equals", "notEquals", "in") if key in args]
    if not given:
        return Frame("rows", frame.columns, frame.rows)
    at = _comparable(frame, args)
    column = frame.columns[at]
    listed = [_as_cell(column, v, ("in", i)) for i, v in enumerate(cast("list[object]", args.get("in") or []))]
    equals = _as_cell(column, args.get("equals"), ("equals",))
    differs = _as_cell(column, args.get("notEquals"), ("notEquals",))

    def keeps(row: tuple[Cell, ...]) -> bool:
        cell = _key(column, row[at])
        return (
            ("equals" not in given or cell == equals)
            and ("notEquals" not in given or cell != differs)
            and ("in" not in given or cell in listed)
        )

    return Frame("rows", frame.columns, tuple(row for row in frame.rows if keeps(row)))


type _Key = tuple[bool, Decimal | str]
"""A cell to compare: whether it holds something, and what."""


def _key(column: Column, cell: Cell) -> _Key:
    if cell is None:
        return False, ""
    if column.type in NUMERIC:
        return True, cell if isinstance(cell, Decimal) else Decimal(str(cell))
    return True, str(cell)


def _as_cell(column: Column, value: object, key: Parts) -> _Key:
    """An argument as a cell of `column`; an argument that is none of its type's values is refused."""
    if value is None:
        return False, ""
    if column.type in NUMERIC:
        # a text is a number only as an amount is written: `Decimal` also reads `1_000` and other scripts' digits
        if is_amount(value) if isinstance(value, str) else type(value) is int or _finite(value):
            return True, Decimal(str(value))
    elif column.type == "bool":
        if isinstance(value, bool):
            return True, str(value)
    elif isinstance(value, str) and (column.type != "date" or is_date(value)):
        return True, value
    raise _BadArg(key, f'"{column.name}" holds {column.type} values, and this is not one')


def _finite(value: object) -> bool:
    return isinstance(value, float) and math.isfinite(value)


def _field(frame: Frame, args: Mapping[str, object]) -> int:
    name = args.get("field")
    for at, column in enumerate(frame.columns):
        if column.name == name:
            return at
    raise _BadArg(("field",), f'the step it reads gives no column "{name}"')


def _comparable(frame: Frame, args: Mapping[str, object]) -> int:
    at = _field(frame, args)
    if frame.columns[at].type is None and any(row[at] is not None for row in frame.rows):
        name = frame.columns[at].name
        raise _BadArg(("field",), f'the step it reads does not say what "{name}" holds; add it to "columns"')
    return at


def _only(frame: Frame, at: int) -> Frame:
    """The column `at` alone, with its currency column when it has one."""
    if not frame.columns:
        return frame
    currency = frame.columns[at].currency_column
    keep = [at, *(i for i, c in enumerate(frame.columns) if currency is not None and c.name == currency and i != at)]
    return Frame(
        frame.shape, tuple(frame.columns[i] for i in keep), tuple(tuple(r[i] for i in keep) for r in frame.rows)
    )
