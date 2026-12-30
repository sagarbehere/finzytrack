"""Helpers other test modules use, moved out of `tests.workspaces.test_switch_flow` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, override

import pytest

from app.boot.core import AppConfigInvalid, Ended, WorkspaceOpened
from app.boot.opening import BootOpener
from app.boot.sequence import Boot
from app.boot.switching import Switcher, SwitchView
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine import EngineEvent, EngineFailure, EngineRefusal
from app.platform.engine_jobs.opening import Opened
from app.platform.engine_jobs.queue import JobSpec, QueuePolicy
from app.platform.engine_jobs.recovery import recover_all_work
from app.platform.engine_jobs.scheduler import EngineJobs, JobContext, WorkResult
from app.platform.plans import PlanStore
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceSlot
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import REGISTRY_FILE, Place
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.registry import Changed, WorkspaceRegistry
from app.workspaces.switch import (
    Ending,
)
from tests.api.support import RecordingLog
from tests.boot.boot_open_support import loaded, make_workspace
from tests.platform.engine_scheduler_support import DEADLINE, LockWait, wait_until
from tests.platform.fake_job_engine import FakeEngine
from tests.platform.recover_all_support import listing

AT = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)


LIN_A = "0192f3a4-5b6c-7d8e-9f00-aaaaaaaaaaaa"


LIN_B = "0192f3a4-5b6c-7d8e-9f00-bbbbbbbbbbbb"


KA = WorkspaceKey("aaaaaaaaaaaaaaaa")


KB = WorkspaceKey("bbbbbbbbbbbbbbbb")


UNKNOWN_KEY = WorkspaceKey("cccccccccccccccc")


@dataclass
class Engine(FakeEngine):
    """The fake engine with the open's ops: `identify` answers the path as its own canonical path and key (folded);
    `recover_list` and `open` answer an empty listing and a published load when nothing is scripted. `open_params`:
    the params of every `open` asked for (S0204: its floor)."""

    open_params: list[dict[str, object]] = field(default_factory=lambda: [])

    @override
    def call(
        self,
        op: str,
        params: Mapping[str, object],
        *,
        on_event: Callable[[EngineEvent], None] | None = None,
        spawn: bool = True,
        counted: bool = True,
    ) -> Mapping[str, object] | EngineRefusal | EngineFailure:
        if op == "identify":
            with self._cond:
                eng = self._live
                if eng is None or eng.ended is not None:
                    return EngineFailure("crashed", "no engine is running")
                self.calls.append((eng.serial, op))
            path = str(params["path"])
            return {"canonical": path, "key": path.lower()}
        if op == "open":
            self.open_params.append(dict(params))
        defaults: dict[str, object] = {"recover_list": listing(), "open": loaded()}
        if op in defaults and not self.scripted.get(op):
            self.scripted.setdefault(op, []).append(defaults[op])
        return super().call(op, params, on_event=on_event, spawn=spawn, counted=counted)

    def ops(self) -> list[str]:
        return [op for _, op in self.calls]


@dataclass
class TickingClock:
    """A clock that moves one minute at each look, so each open's "last opened" is later than the one before."""

    looks: int = 0

    def now(self) -> datetime:
        self.looks += 1
        return AT + timedelta(minutes=self.looks)


def blocking_work(op: str = "block") -> Callable[[JobContext], WorkResult]:
    def work(ctx: JobContext) -> WorkResult:
        ctx.call(op, {})
        return WorkResult("done", ran_user_code=False)

    return work


SAVE_A = JobSpec(kind="save", workspace=KA, waited_for=True, confirmed=True, owner="user")


CREATE = JobSpec(kind="create", workspace=None, waited_for=True, confirmed=True, owner="user")


@dataclass
class Rig:
    tmp: Path
    app: AppFolder
    a: Path
    b: Path
    engine: Engine
    policy: QueuePolicy = field(default_factory=QueuePolicy)
    log: RecordingLog = field(default_factory=RecordingLog)
    quiet_seen: Callable[[int], object] | None = None

    def registry_bytes(self) -> bytes:
        return (self.app.path / REGISTRY_FILE).read_bytes()

    def build(self, *, boot_state: object | None = None, app_problem: AppConfigInvalid | None = None) -> None:
        self.jobs = EngineJobs(
            self.engine,
            wait_engine_lock=LockWait(),
            policy=self.policy,
            log=self.log,
            recover_all=recover_all_work(self.app.path),
        )
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        self.registry = WorkspaceRegistry.load(self.app, clock=TickingClock())
        self.plans = PlanStore(FrozenClock(AT))
        # S0204: the open workspace's container and the floors, wired as the composition root wires them
        self.floors = GenerationFloors(self.registry)
        self.slot = WorkspaceSlot((self.tmp / "app-cache").resolve(), self.floors)
        self.record = OpenWorkspace(self.registry, (self.jobs, self.plans, self.slot), guard=self.jobs.check_announcer)
        self.opener = BootOpener(
            jobs=self.jobs,
            registry=self.registry,
            record=self.record,
            clock=FrozenClock(AT),
            app_local_data=self.app.path,
            app_cache=self.tmp / "app-cache",
            log=self.log,
            floors=self.floors,
        )
        self._boot_state = boot_state
        self.switcher = Switcher(
            jobs=self.jobs,
            record=self.record,
            registry=self.registry,
            opener=self.opener,
            boot=self,
            probe=probe_workspace,
            app_local_data=self.app.path,
            log=self.log,
            app_problem=app_problem,
            quiet_seen=self.quiet_seen,
        )

    def state(self) -> Any:  # the boot's status, as the switch reads it
        return self._boot_state if self._boot_state is not None else self.boot.state()

    def start(self, target: Path | None = None) -> Ended:
        """The boot: the record numbers its recover-all, the scheduler starts, A opens in the boot's window."""
        self.build()
        run = self.record.begin_recovery()
        assert isinstance(run, int)
        self.boot = Boot(
            target if target is not None else self.a,
            probe=probe_workspace,
            log=self.log,
            on_recovered=partial(self.record.finish_recovery, run),
            key=KA,
            rows=self.registry.rows(),
            opener=self.opener,
            window_ended=self.jobs.exclusive_ended,
        )
        self.boot.start(self.jobs.start(hold_window=True))
        end = self.boot.wait(DEADLINE)
        assert end is not None
        return end

    def switch(self, key: str, *, retry: bool = False) -> Ending:
        self.switcher.request(key, retry=retry)
        end = self.switcher.wait(DEADLINE)
        assert isinstance(end, Ending), end
        return end

    def phase(self) -> object:
        return self.switcher.state().phase


def seed(app: AppFolder, key: WorkspaceKey, folder: Path, lineage: str) -> None:
    reg = WorkspaceRegistry.load(app, clock=FrozenClock(datetime(2026, 11, 1, tzinfo=UTC)), new_key=lambda: key)
    place = Place(str(folder), str(folder).lower(), LineageId(lineage), None)
    assert isinstance(reg.record_open(Opened(3, 0, 1, "published"), place), Changed)


def make_rig(tmp_path: Path) -> Rig:
    tmp_path.mkdir(parents=True, exist_ok=True)
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    app = AppFolder.of(folder)
    a = make_workspace(tmp_path, "A", LIN_A)
    b = make_workspace(tmp_path, "B", LIN_B)
    seed(app, KA, a, LIN_A)
    seed(app, KB, b, LIN_B)
    return Rig(tmp_path, app, a, b, Engine())


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = make_rig(tmp_path)
    yield r
    if hasattr(r, "jobs"):
        r.jobs.close()


def opened_a(rig: Rig) -> None:
    end = rig.start()
    assert end.workspace == WorkspaceOpened(KA, recorded=True)
    assert rig.record.access(KA) == Open(KA)
    wait_until(lambda: not rig.jobs.status().queue.exclusive)


class CountingLock:
    """The switch's lock, fair (first come, first served) and counting the threads waiting for it. Fair, because a
    real lock promises no order: a thread that lets it go and takes it again may come after a waiting Stay, and a
    test must meet that worst case (round 2's R2-F1), not the usual one."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._next = 0  # the next ticket
        self._serving = 0  # the ticket that may hold the lock
        self.waiting = 0

    def locked(self) -> bool:
        with self._cond:
            return self._next != self._serving

    def __enter__(self) -> None:
        with self._cond:
            ticket = self._next
            self._next += 1
            if ticket != self._serving:
                self.waiting += 1
                self._cond.wait_for(lambda: ticket == self._serving)
                self.waiting -= 1

    def __exit__(self, *exc: object) -> None:
        with self._cond:
            self._serving += 1
            self._cond.notify_all()


class Racer:
    """The user's Stay or Cancel, pressed on its own thread at the instant of a raise: queued on the switch's lock when
    the switch's thread holds it (the race R2-F1 found), else run to its end before the raise."""

    def __init__(self, rig: Rig, lock: CountingLock, press: str) -> None:
        self.rig, self.lock, self.press = rig, lock, press
        self.answer: list[SwitchView] = []
        self.thread: threading.Thread | None = None

    def go(self) -> None:
        switcher = self.rig.switcher
        act = switcher.stay if self.press == "stay" else switcher.cancel
        self.thread = threading.Thread(target=lambda: self.answer.append(act()), name="api", daemon=True)
        held = self.lock.locked()
        self.thread.start()
        if held:
            wait_until(lambda: self.lock.waiting >= 1)
        else:
            self.thread.join(DEADLINE)
            assert not self.thread.is_alive()

    def view(self) -> SwitchView:
        assert self.thread is not None
        self.thread.join(DEADLINE)
        assert not self.thread.is_alive()
        assert len(self.answer) == 1
        return self.answer[0]


class Fault:
    """A one-shot raise at the `at`-th call of the wrapped methods made on the switch's thread (None: never): `after`
    the real call (its effect happened, then the raise) or before it; `racer` pressed at the raise. `calls` names
    every call it counted."""

    def __init__(self, at: int | None = None, *, after: bool = False, racer: Racer | None = None) -> None:
        self.at = at
        self.after = after
        self.racer = racer
        self.calls: list[str] = []
        self.fired: str | None = None
        self._lock = threading.Lock()

    def hit(self, label: str) -> bool:
        if threading.current_thread().name != "switch":
            return False
        with self._lock:
            n = len(self.calls)
            self.calls.append(label)
            if n == self.at:
                self.fired = label
                return True
        return False

    def wrap(self, obj: Any, names: set[str], label: str) -> Any:
        return Faulty(obj, names, self, label)


class Faulty:
    """`obj` with the methods `names` passed through `fault`."""

    def __init__(self, obj: Any, names: set[str], fault: Fault, label: str) -> None:
        self._obj, self._names, self._fault, self._label = obj, names, fault, label

    def __getattr__(self, name: str) -> Any:
        real = getattr(self._obj, name)
        if name not in self._names:
            return real

        def call(*args: Any, **kwargs: Any) -> Any:
            if self._fault.hit(f"{self._label}.{name}"):
                if self._fault.after:
                    real(*args, **kwargs)
                if self._fault.racer is not None:
                    self._fault.racer.go()
                msg = f"injected at {self._label}.{name}"
                raise RuntimeError(msg)
            return real(*args, **kwargs)

        return call


LISTENER_CALLS = {"workspace_opened", "workspace_closing", "workspace_stayed", "workspace_closed"}
