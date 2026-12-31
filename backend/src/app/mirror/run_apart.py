"""The statements of one dashboard's run, run in a child process of their own (B-core B.7; S2514 fix round 2, the
owner's choice of 2026-12-30: "In a separate process that Finzytrack can end").

`RunSql` runs each statement a run asks for with the one hardened runner (`app.mirror.query.QueryRunner`: the read-only
open, the authorizer, 256 MiB of SQLite heap, 250,000 bytes a value, no temp file) on the mirror file the run pinned,
in one child (`app.mirror.apart`) started at the first of them. A generation's file is never changed and its name never
used twice (`app.mirror.files`, "The pin"), so every statement reads the one ledger. **It takes a `Passed`**, a
statement the gate prepared whole and allowed (`prepare_apart`), never a text.

**Its bounds are the process's.** A statement past its time, or the run's, is ended with its process, whatever SQLite
is doing, and the next statement gets a new one; so is a run whose workspace closed or whose app quits. The app's own
reads and `query.sql` keep their heap: a run has its own. The prices its `price_asof` reads are held in Python beside
it (`app.mirror.query.QueryRunner`), made once in a process, within the statement that first asks for one.

**What an answer costs while it crosses.** The rows are counted as Python holds them, and a line of JSON can be much
larger: six bytes for a control character, and four bytes a character of the whole line once one character of it is
past U+FFFF. Measured (Linux x86-64), one row of 63 such texts of 250,000 bytes, within 64 MiB: 510 MB more in the
sidecar, 535 MB in the child; plain letters, 90 MB more. SQLite's heap and `printf`'s values stand beside it: one
statement that fills the heap, calls `printf` with 100 values and sends such a row took the child to 800 MB (714 MB
without `printf`), and two such runs at once the sidecar to 1,136 MB: the most measured, not a bound. **Stated
limit**: a child taken over could send one line of `longest_line` bytes (97 MB) of nested lists, which Python reads
into about 2.5 GB before any rule here sees it.

**What comes back is not trusted** (`_read`): `[place, "columns", [name, …]]`, then `[place, "rows", [[cell, …], …]]` as
often as needed, then `[place, "end", cap, count]`; or one `refused` or `unavailable`. Each line has a bounded length
and is read strictly: its place, its kind, as many cells as columns, only what SQLite holds (a whole number of 64 bits,
a REAL, valid text, nothing, or an empty list for binary data). The rows and their memory are counted again against
what was asked for, and the count at the end must be the rows that came. Anything else, and a child that did not start
or ended by itself, is `NoAnswer("failed")`, logged as `mirror.sql_child_failed`: an error of what reads the step, never
an empty answer or a part of one.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import TracebackType
from typing import Final, Literal, Self, cast, get_args

from app.mirror.apart import Apart, SqlChildren, is_text
from app.mirror.apart_child import BATCH_CHARS, BATCH_ROWS
from app.mirror.files import MirrorUnavailable, UnavailableReason
from app.mirror.query import INT64, SLOT, QueryLimits, QueryRefused, QueryRows, RefusalReason, SqlParam, SqlValue
from app.mirror.schema_only import Passed

__all__ = ["NoAnswer", "RunSql"]

ESCAPED: Final = 6
"""The most bytes JSON writes for one byte of text (a control character, `\\u0001`)."""
NUMBER: Final = 32
"""More than the characters of a number, a null or a bracket and its comma."""


@dataclass(frozen=True, slots=True)
class NoAnswer:
    """The statement gave nothing: its time was up, the run was stopped, or its process failed."""

    why: Literal["timeout", "stopped", "failed"]


type Answer = QueryRows | QueryRefused | MirrorUnavailable | NoAnswer


class _Malformed(Exception):
    """A line that is not one of ours."""


def longest_line() -> int:
    """No line of ours is longer: a batch is closed once its texts pass `BATCH_CHARS` characters, so it holds those and
    one row more, of the widest values the runner lets through."""
    limits = QueryLimits()
    texts = 4 * BATCH_CHARS + limits.max_columns * limits.max_value_bytes
    return ESCAPED * texts + BATCH_ROWS * limits.max_columns * NUMBER


class RunSql:
    """The process of one run's statements (the module's docstring); a `with` block, which ends it."""

    __slots__ = ("_asked", "_child", "_children", "_mirror", "_monotonic", "_today")

    def __init__(self, mirror: str, today: date, children: SqlChildren, monotonic: Callable[[], float]) -> None:
        """`today`, the run's one civil day: its process is started with it and never asks for the day itself."""
        self._mirror = mirror
        self._today = today
        self._children = children
        self._monotonic = monotonic
        self._child: Apart | None = None
        self._asked = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, tb: TracebackType | None) -> None:
        self._end()

    def _end(self) -> None:
        if self._child is not None:
            self._child.stop()
            self._child = None

    def query(
        self, passed: Passed, params: Mapping[str, SqlParam], *, rows: int, room: int, timeout_s: float, until: float
    ) -> Answer:
        """`passed` run with `params`: at most `rows` rows and `room` bytes of them in Python, within `timeout_s`
        seconds and never past `until`, on the caller's clock (a child's start counts against `until` alone)."""
        if self._child is not None and self._child.why is not None:  # its time passed after its last answer
            self._end()
        if self._children.stopped():
            return NoAnswer("stopped")
        if self._child is None and (failed := self._start(until)) is not None:
            return failed
        child = cast("Apart", self._child)
        self._asked += 1
        child.limit(min(self._monotonic() + timeout_s, until))
        child.ask([self._asked, passed.sql, dict(params), rows, room])
        found: Answer | None = NoAnswer("failed")
        whole = False
        try:
            found = _read(child, self._asked, rows, room)
            whole = True
        except _Malformed:
            self._children.failed("run", "out_of_step")
        finally:
            if not whole:  # what is left of its answer is never read as the next statement's (S2524)
                self._end()
        child.limit(None)
        if found is None:
            found = self._none(child, "ended")
        if isinstance(found, NoAnswer):
            self._end()
        return found

    def _start(self, until: float) -> NoAnswer | None:
        child = Apart.start("run", [self._mirror, self._today.isoformat()], self._children, self._monotonic)
        if child is None:
            return NoAnswer("failed")
        self._child = child
        if child.ready(until):
            return None
        failed = self._none(child, "not_ready")
        self._end()
        return failed

    def _none(self, child: Apart, how: Literal["ended", "not_ready"]) -> NoAnswer:
        if child.why is not None:
            return NoAnswer(child.why)
        self._children.failed("run", how)
        return NoAnswer("failed")


def _read(child: Apart, at: int, cap: int, room: int) -> Answer | None:
    """The answer to the request `at`; None when the child ended first."""
    longest = longest_line()
    columns: tuple[str, ...] | None = None
    rows: list[tuple[SqlValue, ...]] = []
    size = 0
    while True:
        line = child.line(longest)
        if line == "too_long":
            raise _Malformed
        if not isinstance(line, bytes):
            return None
        match _wire(line, at):
            case ["columns", names] if columns is None:
                columns = tuple(map(_text, _list(names)))
                size = sys.getsizeof(columns) + sum(map(sys.getsizeof, columns))
            case ["rows", batch] if columns is not None and batch:
                for found in _list(batch):
                    row = _row(found, len(columns))
                    size += SLOT + sys.getsizeof(row) + sum(map(sys.getsizeof, row))
                    rows.append(row)
                    if len(rows) > cap or size > room:  # the runner stops at both: this is not its answer
                        raise _Malformed
            case ["end", None | "rows" | "bytes" as truncated, int(count)] if columns is not None:
                if type(count) is not int or count != len(rows):
                    raise _Malformed
                return QueryRows(columns, tuple(rows), cast('Literal["rows", "bytes"] | None', truncated))
            case ["refused", str(reason), str(message)] if columns is None and reason in get_args(
                RefusalReason.__value__
            ):
                return QueryRefused(cast("RefusalReason", reason), _text(message))
            case ["unavailable", str(reason), str(detail)] if columns is None and reason in get_args(
                UnavailableReason.__value__
            ):
                return MirrorUnavailable(cast("UnavailableReason", reason), _text(detail))
            case _:
                raise _Malformed


def _wire(line: bytes, at: int) -> list[object]:
    """What a line says, after its place."""
    try:
        wire: object = json.loads(line, parse_float=Decimal)
    except (ValueError, ArithmeticError, RecursionError) as e:
        raise _Malformed from e
    if not wire:
        raise _Malformed
    place, *said = _list(wire)
    if type(place) is not int or place != at:
        raise _Malformed
    return said


def _list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise _Malformed
    return cast("list[object]", value)


def _row(found: object, width: int) -> tuple[SqlValue, ...]:
    if len(cells := _list(found)) != width:
        raise _Malformed
    return tuple(map(_cell, cells))


def _cell(cell: object) -> SqlValue:
    """A value of SQLite's, as Python's `sqlite3` gives it."""
    if cell is None:
        return None
    kind = type(cell)
    if kind is str:
        return _text(cell)
    if kind is int and INT64[0] <= cast("int", cell) <= INT64[1]:
        return cast("int", cell)
    if kind is Decimal:
        return float(cast("Decimal", cell))  # not money: a REAL, which the frame never takes as an amount
    if isinstance(cell, float) and math.isinf(cell):  # JSON's reader makes an infinity itself; NaN is not SQLite's
        return cell
    if cell == []:
        return b""
    raise _Malformed


def _text(text: object) -> str:
    if not is_text(text):
        raise _Malformed
    return text
