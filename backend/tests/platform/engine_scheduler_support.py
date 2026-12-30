"""Helpers other test modules use, moved out of `tests.platform.test_engine_scheduler` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from app.platform.engine import (
    AppFolderChangedError,
)
from app.platform.engine_jobs.queue import (
    QueuePolicy,
)
from app.platform.engine_jobs.scheduler import (
    Done,
    EngineJobs,
    JobTicket,
    Outcome,
)
from app.platform.engine_supervision import RestartPolicy
from app.platform.observability import Event
from tests.platform.fake_job_engine import FakeEngine

DEADLINE = 20.0


DELAY = 2.0  # §5.4's display delay; on the tests' clock, which moves only when a test moves it


W1 = "ws-1"


class Log:
    def __init__(self) -> None:
        self.lines: list[tuple[Event, dict[str, object]]] = []
        self._lock = threading.Lock()

    def __call__(self, event: Event, /, **fields: object) -> None:
        with self._lock:
            self.lines.append((event, fields))

    def of(self, event: Event) -> list[dict[str, object]]:
        with self._lock:
            return [f for e, f in self.lines if e == event]


class LockWait:
    """The sidecar's wait for the engine lock (§5.1): held until `free()`, or raising until `fix()`."""

    def __init__(self) -> None:
        self.calls = 0
        self.failing = False
        self.app_folder_changed = False  # S0102: the app folder is not the one of the start
        self._open = threading.Event()
        self._open.set()

    def hold(self) -> None:
        self._open.clear()

    def free(self) -> None:
        self._open.set()

    def __call__(self) -> None:
        self.calls += 1
        if self.app_folder_changed:
            raise AppFolderChangedError(2, "the app folder is missing", "/app")
        if self.failing:
            msg = "a file where locks/ belongs"
            raise NotADirectoryError(msg)
        assert self._open.wait(DEADLINE), "the lock wait was never freed"


class Clock:
    """The scheduler's monotonic clock in these tests: it moves only when a test moves it, and `EngineJobs.tick()`
    makes the scheduler look at its timers then (owner's rule: wall time never decides a test; S0058 round 1)."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Rig:
    def __init__(
        self,
        *,
        policy: QueuePolicy | None = None,
        restart: RestartPolicy | None = None,
        engine: FakeEngine | None = None,
    ) -> None:
        self.engine = engine or FakeEngine()
        self.lock = LockWait()
        self.log = Log()
        self.clock = Clock()
        self.jobs = EngineJobs(
            self.engine,
            wait_engine_lock=self.lock,
            policy=policy or QueuePolicy(max_queued=8),
            restart=restart or RestartPolicy(),
            display_delay=DELAY,
            monotonic=self.clock,
            log=self.log,
        )
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended

    def boot(self) -> None:
        """The boot's own work (§9.2): the lock wait, the boot's recover-all (its first engine), the window's end;
        then W1 opens."""
        ticket = self.jobs.start()
        assert isinstance(ticket, JobTicket)
        assert outcome(ticket) == Done(None)
        wait_until(lambda: not self.jobs.status().queue.exclusive)
        self.jobs.workspace_opened(W1)

    def close(self) -> None:
        self.jobs.close()

    def later(self, seconds: float) -> None:
        """Time passes; the scheduler fires what is due before this returns."""
        self.clock.now += seconds
        self.jobs.tick()

    def advice_after_the_delay(self) -> bool:
        self.later(DELAY)
        return self.jobs.status().queue.advice


def wait_until(cond: Callable[[], bool], timeout: float = DEADLINE) -> None:
    end = time.monotonic() + timeout
    step = threading.Event()
    while time.monotonic() < end:
        if cond():
            return
        step.wait(0.01)
    assert cond(), "the condition never held"


def outcome(ticket: JobTicket) -> Outcome:
    out = ticket.wait(DEADLINE)
    assert out is not None, f"job {ticket.id} was never answered"
    return out
