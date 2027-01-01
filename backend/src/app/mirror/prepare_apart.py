"""The statements of one check prepared in a child process of their own, bounded in time and memory (B-core B.3 stage
6; S2504 fix round 1: verifier F1, security red team RT-M1 and RT-M2).

**Why apart.** While SQLite prepares a statement (parses it, inlines its CTEs, plans it) its progress handler and
`interrupt()` are consulted only in parts of the planner, never while CTEs are inlined, and a text of under 1,000 bytes
can need seconds and all of SQLite's heap to prepare (a chain of CTEs, each reading the one before it twice, is inlined
exponentially). In the main sidecar such a statement would take the memory the app's own reads and the runner share
(`QueryLimits`). None of SQLite's per-connection limits stops the inlining (`SQLITE_LIMIT_VDBE_OP`, `EXPR_DEPTH` and
`COMPOUND_SELECT` were measured: the journal). So a check's statements are prepared on `SchemaOnly` in one child
(`app.mirror.apart`), whose SQLite heap is its own:

- **memory**: the child's hard heap limit is `PrepareBudget.heap_bytes`; a statement that needs more is
  `Unchecked("needs_memory")`, at every check again, so the store keeps that answer; when the machine itself has too
  little memory it is `not_checked` (`apart_child`). Measured, every statement of the test corpus and v0.3's 53 seed
  queries prepares in 4 MiB, and every costly shape found reaches 16 MiB within about 30 ms. It is not the child a
  run's statements run in (`run_apart`): a process's heap limit is only ever lowered, and running needs far more;
- **time**: each statement has `statement_s`; past it the statement is `needs_time`, the child is ended and a new one
  prepares the rest. All of them together have `check_s` from the call; a statement not reached by then is
  `Unchecked("not_checked")`, and so is each once the check is stopped (its workspace closed, the app quits:
  `SqlChildren.stopped`);
- **a child that does not answer** (it cannot start, ends without an answer, or answers out of step) leaves the
  statement it was on, and every later one if it never became ready, `not_checked`, and logs
  `mirror.sql_child_failed` with how it failed (never the SQL). Nothing that was not judged is ever a pass;
- **children at once**: the user container's `SqlChildren` lets at most `DEFAULT_CHILDREN` (4) live at once, for every
  check of the process (RT2-L2); a check waits for a place within its own `check_s`, and the statements it never
  reaches are `not_checked`. A caller without the container's (a test, a tool) gets a place of its own.

Every child has ended when `prepare_apart` returns. The protocol is JSON Lines: one request, one answer, each beginning
with the statement's place in the check (`[7, "refused", "PRAGMA"]`); an answer of another place, a line that is not
one of ours, or one longer than `MAX_LINE` is out of step: that statement is `not_checked` and that child is ended
(V2-F1). A pass answers with the names of the statement's parameters; the statement a `Passed` holds is the main
process's own copy, never the child's.

**The same limits as the run's** (`QueryLimits`), but for the heap. **This is the one gate** a recipe's SQL passes
before it may run (`schema_only`, "The gate").
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from app.mirror.apart import Apart, SqlChildren, is_text
from app.mirror.query import UserSql
from app.mirror.schema_only import Mistake, Passed, Prepared, Refused, Unchecked, Why

__all__ = ["PrepareBudget", "Statement", "prepare_apart"]

type Statement = tuple[UserSql, Sequence[str]]
"""A step's SQL and the steps its `inputs` list."""

MAX_LINE: Final = 1024 * 1024
"""The longest answer line read. An answer echoes at most one statement's names: at most 100,000 bytes of text, which
JSON's escapes make at most about 600 KB (a name of control characters, six bytes each)."""


@dataclass(frozen=True, slots=True)
class PrepareBudget:
    """What one check's statements may cost (the module's docstring). Configuration values, as `QueryLimits`."""

    statement_s: float = 2.0
    check_s: float = 10.0
    heap_bytes: int = 16 * 1024 * 1024

    def __post_init__(self) -> None:
        for name in ("statement_s", "check_s", "heap_bytes"):
            value = getattr(self, name)
            if not value > 0:
                msg = f"{name} must be positive, not {value!r}"
                raise ValueError(msg)


def prepare_apart(
    statements: Sequence[Statement],
    children: SqlChildren | None = None,
    budget: PrepareBudget | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> list[Prepared]:
    """Each of `statements` prepared on `SchemaOnly` in a child process, in order (the module's docstring)."""
    children = children if children is not None else SqlChildren()
    budget = budget if budget is not None else PrepareBudget()
    out: list[Prepared] = []
    end = monotonic() + budget.check_s
    while len(out) < len(statements):
        if not children.take(end - monotonic()):
            break  # no place within the check's time, or stopped
        try:
            if not _one_child(statements, out, children, budget, end, monotonic):
                break
        finally:
            children.give()
        if monotonic() >= end:
            break
    out.extend(Unchecked("not_checked") for _ in range(len(statements) - len(out)))
    return out


def _one_child(
    statements: Sequence[Statement],
    out: list[Prepared],
    children: SqlChildren,
    budget: PrepareBudget,
    end: float,
    monotonic: Callable[[], float],
) -> bool:
    """One child prepares from `len(out)` on, appending to `out`; False when no later child would do better."""
    child = Apart.start("prepare", [str(budget.heap_bytes)], children, monotonic)
    if child is None:
        return False
    try:
        if not child.ready(end):
            if child.why is None:
                children.failed("prepare", "not_ready")
            return False
        while len(out) < len(statements) and child.why is None:
            sql, inputs = statements[len(out)]
            until = monotonic() + budget.statement_s
            child.limit(min(until, end))
            child.ask([len(out), sql, list(inputs)])
            line = child.line(MAX_LINE)
            child.limit(None)
            if isinstance(line, bytes):
                if (judged := _decode(line, len(out), sql)) is not None:
                    out.append(judged)
                    continue
                line = "too_long"  # of another place, or none of ours
            if line == "stopped":
                return False
            if line != "timeout":
                children.failed("prepare", "out_of_step" if line == "too_long" else "ended")
            out.append(Unchecked("needs_time" if line == "timeout" and until < end else "not_checked"))
            return True  # a new child prepares the rest, while the check has time
        return True
    finally:
        child.stop()


def _decode(line: bytes, at: int, sql: UserSql) -> Prepared | None:
    """Our own child's answer for `sql`, the statement at `at`; None for anything else."""
    try:
        wire: object = json.loads(line, parse_float=Decimal)  # texts and a place; a fraction is no answer
    except (ValueError, ArithmeticError, RecursionError):
        return None
    if not isinstance(wire, list) or not wire:
        return None
    place, *said = cast("list[object]", wire)
    if type(place) is not int or place != at or not all(map(is_text, said)):
        return None
    match said:
        case ["prepared", *params]:
            return Passed(sql, tuple(cast("list[str]", params)))
        case ["refused", str(what)]:
            return Refused(what)
        case ["mistake", str(reason)]:
            return Mistake(reason)
        case ["unchecked", "reads_step" | "needs_memory" | "not_checked" as why]:
            return Unchecked(cast("Why", why))
        case _:
            return None
