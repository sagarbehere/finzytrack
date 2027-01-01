"""The catalog functions over one frame (B-core B.1 `fn`, B.8; S2513, BC6a part 2).

Here `firstRow`, `firstValue`, `sortBy`, `limit`, `pluck` and `where`, which sum nothing; `groupBy`, `appendTotal` and
`runningSum` are `app.recipes.core.sums`', `pivot` is `app.recipes.core.pivots`' (S2526, BC8); the budget joins are
BC14's and BC15's (`app.recipes.core.plan.NOT_BUILT`). Their arguments were read by the catalog's models after
substitution (`app.recipes.usecases.arguments`); what those cannot know, the frame's columns, is judged here:

- **cells compare by their column's type**: money, units, numbers and percentages as decimals; everything else as it
  is written, so a text column sorts `10` before `9`. A column nobody typed cannot be compared (`BAD_ARG`), unless it
  is empty;
- an empty cell sorts first (last with `desc`), as in SQLite; equal rows keep their order;
- `where` keeps the rows that meet every condition given (v0.3 used one: `in`, else `notEquals`, else `equals`);
  `notEquals` keeps an empty cell, as v0.3 did;
- an amount taken out of its row (`firstValue`, `pluck`) keeps beside it its currency's column, its day's and, after
  `appendTotal`, `isTotal`, in this order: a chart that reads columns by place finds the first two where v0.3 had them.

Pure.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final, cast

from app.domain.dates import is_date
from app.domain.money import is_amount
from app.recipes.core.fields import BadArg, Key, NotAdditive, comparable, field_of, key_of
from app.recipes.core.frames import NUMERIC, Cell, Column, Frame
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.pivots import pivot
from app.recipes.core.sums import append_total, group_by, running_sum

__all__ = ["RUNS", "SUMS", "apply"]

RUNS: Final = (
    "firstRow", "firstValue", "sortBy", "limit", "pluck", "where", "groupBy", "appendTotal", "runningSum", "pivot",
)  # fmt: skip
SUMS: Final = ("groupBy", "appendTotal", "runningSum", "pivot")
"""Those that make cells of their own."""
DEFAULT_LIMIT: Final = 10


def apply(fn: str, frame: Frame, args: Mapping[str, object], at: Parts, add: Callable[[Issue], None]) -> Frame | None:
    """`fn` (one of `RUNS`) over `frame`, or None after an issue about one of its arguments (the step stands at
    `at`). With a frame it may add a note of what the figures count (`UNKNOWN_LEFT_OUT`)."""
    unknown = 0
    try:
        match fn:
            case "groupBy":
                made, unknown = group_by(frame, args)
            case "appendTotal":
                made, unknown = append_total(frame, args)
            case "runningSum":
                made, unknown = running_sum(frame, args)
            case "pivot":
                made, unknown = pivot(frame, args)
            case _:
                made = _apply(fn, frame, args)
    except BadArg as bad:
        add(issue(Code.BAD_ARG, (*at, "args", *bad.key), rule=bad.why))
        return None
    except NotAdditive as bad:
        add(issue(Code.NOT_ADDITIVE, (*at, "args", *bad.key), why=bad.why))
        return None
    if unknown:
        add(issue(Code.UNKNOWN_LEFT_OUT, at, count=unknown))
    return made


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
            return _only(Frame("rows", frame.columns, frame.rows), field_of(frame, args.get("field"), ("field",)))
        case "sortBy":
            at = comparable(frame, args.get("field"), ("field",))
            rows = sorted(
                frame.rows, key=lambda row: key_of(frame.columns[at], row[at]), reverse=args.get("order") == "desc"
            )
            return Frame("rows", frame.columns, tuple(rows))
        case _:
            return _where(frame, args)


def _where(frame: Frame, args: Mapping[str, object]) -> Frame:
    given = [key for key in ("equals", "notEquals", "in") if key in args]
    if not given:
        return Frame("rows", frame.columns, frame.rows)
    at = comparable(frame, args.get("field"), ("field",))
    column = frame.columns[at]
    listed = [_as_cell(column, v, ("in", i)) for i, v in enumerate(cast("list[object]", args.get("in") or []))]
    equals = _as_cell(column, args.get("equals"), ("equals",))
    differs = _as_cell(column, args.get("notEquals"), ("notEquals",))

    def keeps(row: tuple[Cell, ...]) -> bool:
        cell = key_of(column, row[at])
        return (
            ("equals" not in given or cell == equals)
            and ("notEquals" not in given or cell != differs)
            and ("in" not in given or cell in listed)
        )

    return Frame("rows", frame.columns, tuple(row for row in frame.rows if keeps(row)))


def _as_cell(column: Column, value: object, key: Parts) -> Key:
    """An argument as a cell of `column`; an argument that is none of its type's values is refused."""
    if value is None:
        return False, ""
    if column.type is None:  # `comparable`: nobody stated it and no row has a value, so nothing equals this one
        return True, str(value)
    if column.type in NUMERIC:
        # a text is a number only as an amount is written: `Decimal` also reads `1_000` and other scripts' digits
        if is_amount(value) if isinstance(value, str) else type(value) is int or _finite(value):
            return True, Decimal(str(value))
    elif column.type == "bool":
        if isinstance(value, bool):
            return True, str(value)
    elif isinstance(value, str) and (column.type != "date" or is_date(value)):
        return True, value
    raise BadArg(key, f'"{column.name}" holds {column.type} values, and this is not one')


def _finite(value: object) -> bool:
    return isinstance(value, float) and math.isfinite(value)


def _only(frame: Frame, at: int) -> Frame:
    """The column `at`, then those that say what its cells are of: a currency, a day, whether a row is a total."""
    if not frame.columns:
        return frame
    column = frame.columns[at]
    beside = (column.currency_column, column.day_column, column.total_column)
    keep = [at, *(i for name in beside for i, c in enumerate(frame.columns) if c.name == name and i != at)]
    return Frame(
        frame.shape, tuple(frame.columns[i] for i in keep), tuple(tuple(r[i] for i in keep) for r in frame.rows)
    )
