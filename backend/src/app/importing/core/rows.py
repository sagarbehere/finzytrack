"""A source's rows, each in its part of the file: the rule's header, the body or the rule's footer (A-import slice
I1; B.2 "The buckets"; S0290).

**The skip counts cut lines off before any row is read** (owner, 2026-12-11: "Count physical lines (Recommended)":
"skip_lines_start and skip_lines_end count physical lines, as their names say; those lines are cut off before the CSV
reader sees the file, so a broken quote in the header can never swallow a transaction"). A source gives the reader its
rows already cut (`OpenRows`, called with the rule's two counts): the first `skip_start` lines are `HEADER` rows, the
last `skip_end` are `FOOTER` rows (the header first when the file is shorter than both), and only the lines between
are read as the file's rows (`BODY`). What a line is belongs to the source: a CSV file's physical line
(`app.importing.core.csv_rows`), a sheet's row (`grid_rows`, for sources that hand over rows, and for the tests).

A cut row carries `text`, the line as the file has it (its line break dropped; a CSV source keeps its first 128 Ki
characters, `csv_rows`), when the source has one; `cells` is the line read alone as one row, or None when it cannot be
read as one (the reader then sets it aside with its text). A body row carries its cells and no text.

`faults` (S0296) are cells the source itself cannot vouch for, each `(column, reason)` in the table's own column
numbers: a spreadsheet formula with no saved result, or one the workbook says must be recalculated, and a number whose
format shows a sign its value lacks. The reader lists such a row at its first faulty column (`tabular`), never reads it.
A CSV source never sets them.

`quote_open` is one plain fact about the file (owner, 2026-12-11: "Boundary check (Recommended)"): on a header row,
whether the header read as CSV from its first line is still inside a quoted cell after this line. The reader lists
the row after a header that ends so (it may be the rest of a row the header cut) and runs the debit-sign survey with
and without that row, listing what either reading lists; the proposal does not use it (each cut line is read alone,
A-import IR12 r). Footer and body rows, and a sheet's rows, never set it.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.parse import Unreadable

__all__ = ["GridRow", "OpenRows", "Part", "SourceRow", "grid_rows"]

type Faults = tuple[tuple[int, Unreadable], ...]


class Part(StrEnum):
    HEADER = "header"
    BODY = "body"
    FOOTER = "footer"


@dataclass(frozen=True, slots=True)
class SourceRow:
    """One row of a source in its part (module docstring)."""

    part: Part
    cells: Sequence[str] | None
    text: str | None = None
    quote_open: bool = False
    faults: Faults = ()


@dataclass(frozen=True, slots=True)
class GridRow:
    """A grid row with the cells its source cannot vouch for (`SourceRow.faults`)."""

    cells: Sequence[str]
    faults: Faults = ()


type OpenRows = Callable[[int, int], Iterable[SourceRow]]
"""Opens the source again and gives its rows, cut by `(skip_start, skip_end)`; the same rows each time."""


def grid_rows(rows: Iterable[Sequence[str] | GridRow], skip_start: int, skip_end: int) -> Iterator[SourceRow]:
    """Rows that are already rows (a sheet's, a test's): the first `skip_start` are the header, the last `skip_end` the
    footer; holds back only the last `skip_end`."""
    held: deque[GridRow] = deque()
    for number, row in enumerate(rows, 1):
        grid = row if isinstance(row, GridRow) else GridRow(row)
        if number <= skip_start:
            yield SourceRow(Part.HEADER, grid.cells, faults=grid.faults)
            continue
        held.append(grid)
        if len(held) > skip_end:
            body = held.popleft()
            yield SourceRow(Part.BODY, body.cells, faults=body.faults)
    for grid in held:
        yield SourceRow(Part.FOOTER, grid.cells, faults=grid.faults)
