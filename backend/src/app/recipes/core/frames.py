"""A step's answer (B-core B.7 "Frames"; S2513, BC6a part 2).

Every frame is columns and rows: a `row` frame has at most one row, a `scalar` one row and its value in the first
column. A cell is a text, a whole number, a decimal, a yes/no or nothing, never a float (INV-06); money is decimal text
as the ledger or the query wrote it, and its currency is the cell of `currency_column` in the same row. A column whose
type nobody stated has the type None. The run (S2514) makes the frames of its queries and checks each cell against its
column's type; the functions here read them as they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal

__all__ = ["NUMERIC", "Cell", "Column", "ColumnType", "Frame"]

type Cell = str | int | Decimal | bool | None
type ColumnType = Literal["money", "units", "number", "percent", "text", "date", "bool", "account"]
NUMERIC: Final = ("money", "units", "number", "percent")
"""The types whose cells compare as decimals."""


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
