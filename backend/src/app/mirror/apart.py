"""A recipe's SQL in a process the sidecar can end (B-core B.3 stage 6, B.7; S2504; S2514 fix round 2, the owner's
choice of 2026-12-30).

**Why a process of its own.** SQLite looks at the clock only between two of its steps, and at nothing while it prepares
a statement; one step can take minutes, and its heap limit is the whole process's. So nothing asked of SQLite bounds
what a hostile statement costs the sidecar. Ending its process does: its time, its memory and its stack at once.

`Apart` is one such child: this interpreter (`python -I -B`), running `app.mirror.apart_child`. The caller asks one
request at a time and reads its answer lines on its own thread, so a child that floods its output waits for the reader.
Beside it one thread, the keeper, looks every `TICK_S` at the clock and at `SqlChildren.stopped`, and kills the child
once the time given to it (`limit`) is up, its workspace's open has ended or the app quits; the reader then finds the
end of the output, and `Apart.why` says which it was.

**Every child is ended and waited for** before `stop` returns, and **none outlives the sidecar**, in the two ways the
engine has (`design/specs/engine-jobs.md` §5.2): the end of its input ends it at once, whatever it does
(`apart_child._serve`), and on Windows it is in a Job Object of its own with kill-on-close
(`app.platform.adapters.windows_job`). It starts no process itself, so on POSIX the one kill is enough.

**What a child sends is not trusted**: `line` reads at most a length its caller states, and the callers read each line
strictly (`prepare_apart`, `run_apart`).
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final, Literal, Protocol, TypeIs

from app.platform.observability.events import SQL_CHILD_FAILED, EventSink

__all__ = ["DEFAULT_CHILDREN", "TICK_S", "Apart", "ChildFailure", "End", "SqlChildren", "Work", "is_text"]

BOOT: Final = "import sys; sys.path.insert(0, sys.argv.pop(1)); from app.mirror import apart_child; apart_child."
CREATE_NO_WINDOW: Final = 0x08000000  # Windows: a console program opens no window (as the engine's spawn)
TICK_S: Final = 0.05
"""How often the keeper looks: the most a kill is late."""
READY: Final = b'["ready"]\n'
DEFAULT_CHILDREN: Final = 4
"""The most children of checks alive at once in the user container (RT2-L2): each holds at most its 16 MiB SQLite heap
and about 25 MiB of Python; AI apps send at most 4 calls at once. A run's children are bounded by the runs
(`app.workspaces.run_places`)."""

type Work = Literal["prepare", "run"]
type ChildFailure = Literal["start_failed", "not_ready", "ended", "out_of_step"]
type End = Literal["timeout", "stopped", "ended", "too_long"]
"""Why there is no line: its time was up, it was stopped, it ended by itself, or the line was longer than allowed."""


class SqlChildren:
    """The user container's children (the module's docstring): the places of the checks' ones, when all of them are to
    stop, and the log their failures go to (V2-F3). Held by `app.main.UserContainer` (`app.platform.state_registry`).
    `until` gives one call its own view of them."""

    __slots__ = ("_closed", "_log", "_places", "_stopped", "limit")

    def __init__(self, limit: int = DEFAULT_CHILDREN, log: EventSink | None = None) -> None:
        if limit < 1:
            msg = f"limit must be at least 1, not {limit}"
            raise ValueError(msg)
        self.limit = limit
        self._places = threading.BoundedSemaphore(limit)
        self._closed = threading.Event()
        self._stopped: Callable[[], bool] = lambda: False
        self._log = log

    def until(self, stopped: Callable[[], bool]) -> SqlChildren:
        """The same places, log and close, for a call that also stops once `stopped` says so (its workspace's open has
        ended, `OpContext.stopped`; for a dashboard's run, or its client has left)."""
        view = copy.copy(self)
        view._stopped = stopped
        return view

    def close(self) -> None:
        """The app quits: every child is ended, and one started later too."""
        self._closed.set()

    def stopped(self) -> bool:
        return self._closed.is_set() or self._stopped()

    def take(self, timeout: float) -> bool:
        """A place for one child of a check, waiting at most `timeout` seconds; False when none came, or once
        stopped."""
        end = time.monotonic() + timeout
        while not self.stopped():
            left = end - time.monotonic()
            if self._places.acquire(timeout=min(max(left, 0.0), TICK_S)):
                return True
            if left <= 0:
                return False
        return False

    def give(self) -> None:
        self._places.release()

    def failed(self, work: Work, how: ChildFailure) -> None:
        if self._log is not None:
            self._log(SQL_CHILD_FAILED, work=work, outcome=how)


class _Job(Protocol):
    """A child's Job Object on Windows (`windows_job.EngineJob`)."""

    def terminate(self) -> None: ...

    def close(self) -> None: ...


class Apart:
    """One child process and its keeper (the module's docstring)."""

    __slots__ = ("_done", "_job", "_keeper", "_lock", "_monotonic", "_proc", "_stopped", "_until", "why")

    def __init__(
        self,
        proc: subprocess.Popen[bytes],
        job: _Job | None,
        stopped: Callable[[], bool],
        monotonic: Callable[[], float],
    ) -> None:
        self._proc = proc
        self._job = job
        self._stopped = stopped
        self._monotonic = monotonic
        self._until: float | None = None
        self.why: Literal["timeout", "stopped"] | None = None
        """Why the keeper ended it; None while it has not."""
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._keeper = threading.Thread(target=self._keep, name="sql-child-keeper", daemon=True)
        self._keeper.start()

    @classmethod
    def start(
        cls, work: Work, args: Sequence[str], children: SqlChildren, monotonic: Callable[[], float]
    ) -> Apart | None:
        """A child for `work` with its arguments `args`; None when none could start (logged)."""
        try:
            proc = subprocess.Popen(  # noqa: S603 (this interpreter and our own boot)
                child_argv(work, args),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except (OSError, ValueError):  # no interpreter to start (an empty or missing `sys.executable`)
            children.failed(work, "start_failed")
            return None
        try:
            job = _job_of(proc)
        except OSError:  # Windows refuses the job: a child that could outlive us is not used
            _end(proc, None)
            children.failed(work, "start_failed")
            return None
        return cls(proc, job, children.stopped, monotonic)

    def _keep(self) -> None:
        while not self._done.wait(TICK_S):
            with self._lock:
                if self._stopped():
                    self.why = "stopped"
                elif self._until is not None and self._monotonic() >= self._until:
                    self.why = "timeout"
                else:
                    continue
                _kill(self._proc, self._job)
                return

    def limit(self, until: float | None) -> None:
        """The time, on the caller's clock, at which the child is ended; None while nothing is asked of it."""
        with self._lock:
            self._until = until

    def ready(self, until: float) -> bool:
        """Whether the child says it is ready by `until`."""
        self.limit(until)
        found = self.line(len(READY))
        self.limit(None)
        return found == READY

    def ask(self, request: object) -> None:
        """Send one request. A child that has ended takes none: `line` then says why."""
        stdin = self._proc.stdin
        assert stdin is not None  # noqa: S101 (Popen with stdin=PIPE)
        with contextlib.suppress(OSError):
            stdin.write(json.dumps(request).encode("ascii") + b"\n")
            stdin.flush()

    def line(self, longest: int) -> bytes | End:
        """The child's next line, its newline included, of at most `longest` bytes; or why there is none."""
        stdout = self._proc.stdout
        assert stdout is not None  # noqa: S101 (Popen with stdout=PIPE)
        try:
            found = stdout.readline(longest)
        except OSError:
            found = b""
        if found.endswith(b"\n"):
            return found
        if self.why is not None:
            return self.why
        return "too_long" if len(found) == longest else "ended"

    def stop(self) -> None:
        """End the child, and wait for it and its keeper: nothing is left behind."""
        self._done.set()
        self._keeper.join()
        _end(self._proc, self._job)


def _job_of(proc: subprocess.Popen[bytes]) -> _Job | None:
    """On Windows, a Job Object around the child, made before its first request (`OSError` if Windows refuses it)."""
    if sys.platform == "win32":
        from app.platform.adapters.windows_job import EngineJob  # Windows only

        return EngineJob.around(proc)
    return None


def _kill(proc: subprocess.Popen[bytes], job: _Job | None) -> None:
    with contextlib.suppress(OSError):
        proc.kill()
    if job is not None:  # in development `sys.executable` is a launcher, whose child is the interpreter
        job.terminate()


def _end(proc: subprocess.Popen[bytes], job: _Job | None) -> None:
    _kill(proc, job)
    proc.wait()
    if job is not None:
        job.close()
    for pipe in (proc.stdin, proc.stdout):
        if pipe is not None:
            with contextlib.suppress(OSError):  # what was not written is lost with the child
                pipe.close()


def child_argv(work: Work, args: Sequence[str]) -> list[str]:
    """The child's command: this interpreter, isolated and writing no bytecode, with the folder that holds the `app`
    package first on its path (the child runs this very code)."""
    root = str(Path(__file__).resolve().parents[2])
    return [sys.executable, "-I", "-B", "-c", f"{BOOT}{work}()", root, *args]


def is_text(value: object) -> TypeIs[str]:
    """Whether a value a child sent is text SQLite can hold: UTF-8, which has no half of a surrogate pair."""
    if not isinstance(value, str):
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True
