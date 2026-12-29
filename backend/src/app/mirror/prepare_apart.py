"""The statements of one check prepared in a child process of their own, bounded in time and memory (B-core B.3 stage
6; S2504 fix round 1: verifier F1, security red team RT-M1 and RT-M2).

**Why a process of its own.** SQLite bounds a statement only while it *runs*: while it is prepared (parsed, its CTEs
inlined, planned) its progress handler and `interrupt()` are consulted only in parts of the planner, never while CTEs
are inlined, and a text of under 1,000 bytes can need seconds and all of SQLite's heap to prepare (a chain of CTEs, each
reading the one before it twice, is inlined exponentially). SQLite's heap limit is process-wide, so in the main sidecar
such a statement takes the memory the app's own reads and the runner share (`QueryLimits`), and they fail while it
prepares. None of SQLite's per-connection limits stops the inlining (`SQLITE_LIMIT_VDBE_OP`, `EXPR_DEPTH` and
`COMPOUND_SELECT` were measured: the journal). So a check's statements are prepared on `SchemaOnly` in one child,
`python -I -B` (this interpreter), whose SQLite heap is its own:

- **memory**: the child's hard heap limit is `PrepareBudget.heap_bytes`; a statement that needs more is
  `Unchecked("too_costly")`. Measured, every statement of the test corpus and v0.3's 53 seed queries prepares in 4
  MiB, and every costly shape found reaches 16 MiB within about 30 ms;
- **time**: each statement has `statement_s`, counted from the child's answer to the statement before it; past it the
  statement is `too_costly`, the child is ended and a new one prepares the rest. All of them together have `check_s`
  from the call; a statement not reached by then is `Unchecked("not_checked")`;
- **a child that does not answer** (it cannot start, ends without an answer, or answers out of step) leaves the
  statement it was on, and every later one if it never became ready, `not_checked`, and logs
  `mirror.sql_check_child_failed` with how it failed (never the SQL). Nothing that was not judged is ever a pass;
- **children at once**: the user container's `SqlChildren` lets at most `DEFAULT_CHILDREN` (4) live at once, for every
  check of the process (RT2-L2); a check waits for a place within its own `check_s`, and the statements it never
  reaches are `not_checked`. A caller without the container's (a test, a tool) gets a place of its own.

Every child has ended (killed and waited for) when `prepare_apart` returns, and each ends by itself `LIFE_MARGIN_S`
after the check's time even if the main process dies first (its own timer). The protocol is JSON Lines on the child's
stdin and stdout: first `["ready"]`, then one answer per statement, in order, each beginning with the statement's
place in the check as the main process numbered it (`["7", "refused", "PRAGMA"]`); an answer of another place, a line
that is not a list of texts, or one longer than `MAX_LINE` (cut there, so without its newline) is out of step: that
statement is `not_checked` and that child is ended (V2-F1). The text goes as JSON with every character past ASCII
escaped, so a lone surrogate reaches `SchemaOnly.prepare`, which calls it a mistake. A pass answers with the names of
the statement's parameters; the statement a `Passed` holds is the main process's own copy, never the child's.

**The same limits as the run's** (`app.mirror.query.recipe_limits`; S2514), but for the heap: a statement too large for
them is `too_costly` here, never a surprise there.

**This is the one gate** a recipe's SQL passes before it may run (`schema_only`, "The gate").
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import BinaryIO, Final, Literal, cast

from app.mirror.query import UserSql, recipe_limits
from app.mirror.schema_only import Mistake, Passed, Prepared, Refused, SchemaOnly, Unchecked
from app.platform.observability.events import SQL_CHECK_CHILD_FAILED, EventSink

__all__ = ["CHILD_STACK", "DEFAULT_CHILDREN", "PrepareBudget", "SqlChildren", "Statement", "prepare_apart"]

type Statement = tuple[UserSql, Sequence[str]]
"""A step's SQL and the steps its `inputs` list."""

BOOT: Final = "import sys; sys.path.insert(0, sys.argv.pop(1)); from app.mirror.prepare_apart import child; child()"
CREATE_NO_WINDOW: Final = 0x08000000  # Windows: a console program opens no window (as the engine's spawn)
LIFE_MARGIN_S: Final = 5.0
READY: Final = ("ready",)
NO_ANSWER: Final = ("no answer",)
OUT_OF_STEP: Final = ("out of step",)
MAX_LINE: Final = 1024 * 1024
"""The longest answer line read. An answer echoes at most one statement's names: at most 100,000 bytes of text, which
JSON's ASCII escapes make at most about 600 KB (a name of control characters, six bytes each). A longer line is cut
here and is out of step (the module's docstring)."""
DEFAULT_CHILDREN: Final = 4
"""The most SQL-check children alive at once in the user container (RT2-L2): each holds at most its 16 MiB SQLite heap
and about 25 MiB of Python; AI apps send at most 4 calls at once."""

type ChildFailure = Literal["start_failed", "not_ready", "ended", "out_of_step"]
JOIN_S: Final = 5.0
CHILD_STACK: Final = 4 * 1024 * 1024
"""The stack the child prepares on (S2514): half of the thread's that will run the statement
(`app.mirror.query.THREAD_STACK`), so a statement that would use up that one ends the child first and is `not_checked`,
never a pass."""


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


class SqlChildren:
    """The user container's SQL-check children (the module's docstring): their places, and the log their failures go
    to (V2-F3). Held by `app.main.UserContainer` (`app.platform.state_registry`)."""

    __slots__ = ("_log", "_places", "limit")

    def __init__(self, limit: int = DEFAULT_CHILDREN, log: EventSink | None = None) -> None:
        if limit < 1:
            msg = f"limit must be at least 1, not {limit}"
            raise ValueError(msg)
        self.limit = limit
        self._places = threading.BoundedSemaphore(limit)
        self._log = log

    def take(self, timeout: float) -> bool:
        """A place for one child, waiting at most `timeout` seconds; False when none came."""
        return self._places.acquire(timeout=max(timeout, 0.0))

    def give(self) -> None:
        self._places.release()

    def failed(self, how: ChildFailure) -> None:
        if self._log is not None:
            self._log(SQL_CHECK_CHILD_FAILED, outcome=how)


type _Wire = tuple[str, ...]
_TIMEOUT: Final = "timeout"
_ENDED: Final = "ended"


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
            break  # no place within the check's time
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
    child = _Child.start(budget, statements, len(out))
    if child is None:
        children.failed("start_failed")
        return False
    try:
        if child.answer(end - monotonic()) != READY:
            children.failed("not_ready")
            return False
        while len(out) < len(statements):
            left = end - monotonic()
            answer = child.answer(min(budget.statement_s, left))
            if isinstance(answer, tuple):
                if answer[:1] == (str(len(out)),):
                    out.append(_decode(answer[1:], statements[len(out)][0]))
                    continue
                children.failed("out_of_step")
                out.append(Unchecked("not_checked"))
                return True  # a new child prepares the rest
            if answer == _ENDED:
                children.failed("ended")
            own_time = answer == _TIMEOUT and left > budget.statement_s
            out.append(Unchecked("too_costly" if own_time else "not_checked"))
            return True  # a new child prepares the rest, while the check has time
        return True
    finally:
        child.stop()


def _encode(prepared: Prepared) -> _Wire:
    match prepared:
        case Passed(params=params):
            return ("prepared", *params)
        case Refused(what=what):
            return ("refused", what)
        case Mistake(reason=reason):
            return ("mistake", reason)
        case Unchecked(why=why):
            return ("unchecked", why)


def _decode(wire: _Wire, sql: UserSql) -> Prepared:
    """Our own child's answer for `sql`; anything else is no answer (`not_checked`), never a pass."""
    match wire:
        case ("prepared", *params):
            return Passed(sql, tuple(params))
        case ("refused", str(what)):
            return Refused(what)
        case ("mistake", str(reason)):
            return Mistake(reason)
        case ("unchecked", "reads_step" | "too_costly" | "not_checked" as why):
            return Unchecked(why)
        case _:
            return Unchecked("not_checked")


class _Child:
    """One child process, a thread that writes the statements to it and one that reads its answers."""

    __slots__ = ("_answers", "_proc", "_threads")

    def __init__(self, proc: subprocess.Popen[bytes], statements: Sequence[Statement], first: int) -> None:
        self._proc = proc
        self._answers: queue.Queue[_Wire | None] = queue.Queue()
        self._threads = (
            threading.Thread(target=self._write, args=(statements, first), daemon=True),
            threading.Thread(target=self._read, daemon=True),
        )
        for thread in self._threads:
            thread.start()

    @classmethod
    def start(cls, budget: PrepareBudget, statements: Sequence[Statement], first: int) -> _Child | None:
        """A child for `statements[first:]`, or None when none could start."""
        try:
            proc = subprocess.Popen(  # noqa: S603 (this interpreter and our own boot)
                child_argv(budget.heap_bytes, budget.check_s + LIFE_MARGIN_S),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except (OSError, ValueError):  # no interpreter to start (an empty or missing `sys.executable`)
            return None
        return cls(proc, statements, first)

    def _write(self, statements: Sequence[Statement], first: int) -> None:
        stdin = self._proc.stdin
        assert stdin is not None  # noqa: S101 (Popen with stdin=PIPE)
        with contextlib.suppress(OSError):  # the child ended: its answers say what it did
            for at in range(first, len(statements)):
                sql, inputs = statements[at]
                stdin.write(json.dumps([str(at), sql, list(inputs)]).encode("ascii") + b"\n")
            stdin.close()

    def _read(self) -> None:
        stdout = self._proc.stdout
        assert stdout is not None  # noqa: S101 (Popen with stdout=PIPE)
        with contextlib.suppress(OSError, ValueError):
            for line in iter(lambda: stdout.readline(MAX_LINE), b""):
                if not line.endswith(b"\n"):  # cut at MAX_LINE: nothing after it can be trusted to be in step
                    self._answers.put(OUT_OF_STEP)
                    break
                self._answers.put(_line(line))
        self._answers.put(None)

    def answer(self, timeout: float) -> _Wire | Literal["timeout", "ended"]:
        """The child's next answer, `_TIMEOUT` if none came within `timeout` seconds, `_ENDED` if it ended first."""
        try:
            got = self._answers.get(timeout=max(timeout, 0.0))
        except queue.Empty:
            return _TIMEOUT
        return _ENDED if got is None else got

    def stop(self) -> None:
        """End the child, wait for it and its two threads: nothing is left behind."""
        with contextlib.suppress(OSError):
            self._proc.kill()
        self._proc.wait()
        for thread in self._threads:
            thread.join(JOIN_S)
        for pipe in (self._proc.stdin, self._proc.stdout):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()


def _line(line: bytes) -> _Wire:
    """One answer line as its texts; a line that is not a list of texts is `NO_ANSWER`, which `_decode` reads as
    `not_checked`."""
    try:
        value: object = json.loads(line, parse_float=Decimal)  # texts only; a number is no answer
    except ValueError:
        return NO_ANSWER
    if isinstance(value, list) and all(isinstance(v, str) for v in cast("list[object]", value)):
        return tuple(cast("list[str]", value))
    return NO_ANSWER


def child_argv(heap_bytes: int, life_s: float) -> list[str]:
    """The child's command: this interpreter, isolated and writing no bytecode, with the folder that holds the `app`
    package first on its path (the child runs this very code), its heap limit and its life."""
    root = str(Path(__file__).resolve().parents[2])
    return [sys.executable, "-I", "-B", "-c", BOOT, root, str(heap_bytes), str(life_s)]


def child() -> None:
    """The child's side (run by `BOOT`), on a thread of `CHILD_STACK` whatever this OS gives a main thread."""
    threading.stack_size(CHILD_STACK)
    work = threading.Thread(target=_child_work)
    work.start()
    work.join()


def _child_work() -> None:
    """`sys.argv` is the heap limit and the child's life in seconds."""
    heap, life = int(sys.argv[1]), float(sys.argv[2])  # not money: the child's life in seconds
    timer = threading.Timer(life, os._exit, (3,))  # ends this process even mid-prepare
    timer.daemon = True
    timer.start()
    out = sys.stdout.buffer
    with SchemaOnly(replace(recipe_limits(), max_sqlite_heap_bytes=heap)) as db:
        _send(out, READY)
        for at, sql, inputs in _requests():
            _send(out, (at, *_encode(db.prepare(UserSql(sql), inputs))))


def _requests() -> Iterator[tuple[str, str, list[str]]]:
    """The main process's statements: `[place, sql, [input, …]]` a line."""
    for line in sys.stdin.buffer:
        at, sql, inputs = cast("tuple[str, str, list[str]]", json.loads(line, parse_float=Decimal))
        yield at, sql, inputs


def _send(out: BinaryIO, wire: _Wire) -> None:
    out.write(json.dumps(wire).encode("ascii") + b"\n")
    out.flush()
