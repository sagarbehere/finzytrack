"""The child's side of a recipe's SQL (S2504, S2514 fix round 2): what runs in the process `app.mirror.apart` starts.

`prepare` prepares a check's statements on the schema-only database (`app.mirror.prepare_apart` reads its answers);
`run` runs a dashboard's on one mirror file (`app.mirror.run_apart`). Both answer one request at a time, in JSON Lines,
on a thread of `CHILD_STACK`, whatever stack this OS gives a main thread: SQLite's parser and planner recurse, and the
deepest statement under the runner's limits needs 3.1 MB (Linux x86-64, SQLite 3.53.1; `tests/mirror/test_stack.py`).

**The child never outlives the sidecar.** The main thread only reads the input, so its end (the sidecar closed it, or
is gone, however it went) ends this process at once, also in the middle of a statement: SQLite works without the
interpreter's lock. Every import stands at the top, done before that read begins: on Windows a DLL loaded while another
thread waits on the standard input can wait for it.

This module imports only what it runs: a run waits for it to start.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from queue import SimpleQueue
from typing import Any, Final

from app.mirror.files import MirrorUnavailable
from app.mirror.query import NO_MEMORY, QueryLimits, QueryRefused, QueryRows, QueryRunner, SqlValue, UserSql
from app.mirror.schema_only import Mistake, Passed, Prepared, Refused, SchemaOnly, Unchecked

__all__ = ["BATCH_CHARS", "BATCH_ROWS", "CHILD_STACK", "prepare", "run"]

CHILD_STACK: Final = 8 * 1024 * 1024
BATCH_ROWS: Final = 200
BATCH_CHARS: Final = 64 * 1024
"""A line of rows is closed at this many rows, or once its texts hold this many characters."""
ENDED: Final = 3
OWN_MEMORY: Final = "The query needs more memory than one query of a dashboard may use."
"""For `NO_MEMORY`, which says that queries share it: here the process's heap is the one statement's."""

type Requests = Iterator[list[Any]]


def _serve(work: Callable[[Requests], None]) -> None:
    """`work` over the sidecar's requests, until the input ends (the module's docstring)."""
    lines: SimpleQueue[bytes] = SimpleQueue()

    def requests() -> Requests:
        while True:
            yield json.loads(lines.get(), parse_float=Decimal)

    def answer() -> None:
        try:
            work(requests())
        finally:  # a fault of ours ends the process: the sidecar reads that as no answer
            os._exit(ENDED)

    threading.stack_size(CHILD_STACK)
    threading.Thread(target=answer, daemon=True).start()
    try:
        for line in sys.stdin.buffer:
            lines.put(line)
    finally:
        os._exit(ENDED)


def _send(*wire: object) -> None:
    out = sys.stdout.buffer
    out.write(json.dumps(wire, ensure_ascii=False, default=_blob).encode() + b"\n")
    out.flush()


def _blob(_: object) -> list[object]:
    """Binary data goes as an empty list: a dashboard shows none of it, only that it is there."""
    return []


# -- a check's statements ----------------------------------------------------------------------------------------------


def prepare() -> None:
    """`sys.argv[1]` is the heap limit; a request is `[place, sql, [input, …]]`."""
    _serve(_prepare)


def _prepare(requests: Requests) -> None:
    heap = int(sys.argv[1])
    with SchemaOnly(QueryLimits(max_sqlite_heap_bytes=heap)) as db:
        _send("ready")
        for at, sql, inputs in requests:
            _send(at, *_judged(_of_the_statement(db.prepare(UserSql(sql), inputs), heap)))


def _of_the_statement(prepared: Prepared, heap: int) -> Prepared:
    """A lack of memory is the statement's only when the machine has the heap to give: SQLite says the same of both."""
    if prepared == Unchecked("needs_memory"):
        try:
            bytearray(heap)
        except MemoryError:
            return Unchecked("not_checked")
    return prepared


def _judged(prepared: Prepared) -> tuple[str, ...]:
    match prepared:
        case Passed(params=params):
            return ("prepared", *params)
        case Refused(what=what):
            return ("refused", what)
        case Mistake(reason=reason):
            return ("mistake", reason)
        case Unchecked(why=why):
            return ("unchecked", why)


# -- a run's statements ------------------------------------------------------------------------------------------------


def run() -> None:
    """`sys.argv[1]` is the mirror file, `sys.argv[2]` the run's today (`price_asof`); a request is
    `[place, sql, {name: value}, rows, bytes]`."""
    _serve(_run)


def _run(requests: Requests) -> None:
    runner = QueryRunner(sys.argv[1], never_silent=True, today=date.fromisoformat(sys.argv[2]))
    _send("ready")
    for at, sql, params, rows, room in requests:
        try:
            answered = runner.run_user_sql(UserSql(sql), params, max_rows=rows, max_result_bytes=room)
        except UnicodeDecodeError as e:  # SQLite's own message, with a text of the statement's that is not UTF-8
            answered = QueryRefused("invalid", e.object.decode("utf-8", "replace"))
        match answered:
            case QueryRows() as got:
                _send(at, "columns", got.columns)
                for batch in _batches(got.rows):
                    _send(at, "rows", batch)
                _send(at, "end", got.truncated, len(got.rows))
            case QueryRefused(reason=reason, message=message):
                _send(at, "refused", reason, OWN_MEMORY if message == NO_MEMORY else message)
            case MirrorUnavailable(reason=reason, detail=detail):
                _send(at, "unavailable", reason, detail)


def _batches(rows: tuple[tuple[SqlValue, ...], ...]) -> Iterator[tuple[tuple[SqlValue, ...], ...]]:
    start = chars = 0
    for n, row in enumerate(rows, start=1):
        chars += sum(len(cell) for cell in row if isinstance(cell, str))
        if n - start == BATCH_ROWS or chars >= BATCH_CHARS or n == len(rows):
            yield rows[start:n]
            start, chars = n, 0
