"""The shell of the open-workspace record (`app.workspaces.open_record`; ADR-0063; INV-28, INV-31, INV-32; S0179):
one per user container (`platform/state_registry.py`), the API's workspace gate (`WorkspaceAccess`).

It holds the record, runs its table under one lock and tells the listeners (the engine job scheduler and the plan
store, each with `workspace_opened(key)`, `workspace_closing()`, `workspace_stayed()` and `workspace_closed()`) what
the table announces:
- an open, and Stay (S0187), are told to the listeners **before** the record is published, so the queue admits the
  workspace's jobs by the time the gate serves its requests (a request in between is refused, never served
  elsewhere);
- a close, and the quiesce of a switch (S0187), are published **before** the listeners are told, so the gate stops
  serving the workspace first.
Each listener is called under the record's lock; neither listener calls back into the record, so the lock order is
always record first. **The thread is checked before anything is published** (S0187 verifier F2, S0188): `guard` (the
scheduler's `check_announcer`) raises on a thread no listener may be told from, before the table runs, so a wrong thread
leaves the record and every listener as they were. **`CurrentClosed` is never fed from the scheduler's thread** (S0179
verifier Q2): the switch waits for the queue's quiet (`EngineJobs.wait_quiet`) on its own thread and feeds it then; the
scheduler refuses an announcement made inside its own step.

**No open while the app has a problem** (S0183 verifier; INV-12, INV-29; S0184): built with `app_problem` True (the
workspace registry is one this app may not write, `app.boot.core.assess_app`), the shell refuses every
`WorkspaceLoaded` (`app_problem`) before the table sees it, so no route or boot step can record an open then.

`access` reads the published record without the lock and does no I/O (the gate runs on the event loop,
`app.api.workspace`). `{ws}` resolves only through the caller's `Registry` (INV-28): the composition root passes the
workspace registry (`app.workspaces.registry.WorkspaceRegistry`, S0182), read from memory.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from typing import Protocol

from app.platform.engine_jobs.scheduler import Outcome
from app.workspaces.access import Access
from app.workspaces.open_record import (
    Closing,
    Effect,
    Event,
    OpenRecord,
    RecoveryAccepted,
    RecoveryFinished,
    RecoveryStarted,
    Refused,
    Serving,
    Shut,
    ToldClosed,
    ToldClosing,
    ToldOpened,
    ToldStayed,
    WorkspaceLoaded,
    access,
    initial,
    transition,
)


class Registry(Protocol):
    def registered(self, key: str) -> bool: ...


class NoRegistry:
    """The registry of an instance with no registered workspace (tests; the product's is `WorkspaceRegistry`)."""

    __slots__ = ()  # stateless (INV-10)

    def registered(self, key: str) -> bool:
        return False


class Listener(Protocol):
    def workspace_opened(self, key: str, /) -> None: ...

    def workspace_closing(self) -> None: ...

    def workspace_stayed(self) -> None: ...

    def workspace_closed(self) -> None: ...


class OpenWorkspace:
    __slots__ = ("_app_problem", "_guard", "_listeners", "_lock", "_record", "_registry")

    def __init__(
        self,
        registry: Registry,
        listeners: Sequence[Listener],
        *,
        app_problem: bool = False,
        guard: Callable[[], object] | None = None,
    ) -> None:
        self._registry = registry
        self._listeners = tuple(listeners)
        self._app_problem = app_problem
        self._guard = guard
        self._record = initial()
        self._lock = threading.Lock()

    def record(self) -> OpenRecord:
        return self._record

    def access(self, key: str) -> Access:
        return access(self._record.phase, key, registered=self._registry.registered(key))

    def handle(self, event: Event) -> tuple[Effect, ...]:
        if self._app_problem and isinstance(event, WorkspaceLoaded):
            return (Refused("app_problem"),)
        if self._guard is not None:
            self._guard()  # F2: raises before anything is published or told
        with self._lock:
            step = transition(self._record, event)
            for effect in step.effects:
                for listener in self._listeners:
                    match effect:
                        case ToldOpened(key=key):
                            listener.workspace_opened(key)
                        case ToldStayed():
                            listener.workspace_stayed()
                        case _:
                            pass
            self._record = step.record
            for effect in step.effects:
                for listener in self._listeners:
                    match effect:
                        case ToldClosing():
                            listener.workspace_closing()
                        case ToldClosed():
                            listener.workspace_closed()
                        case _:
                            pass
            return step.effects

    def retell(self) -> None:
        """Tell every listener the published phase again (the switch's catch-all, S0188 round 1): a listener that
        raised left the record and the listeners apart (an announcement told some and not others, or a listener told
        before a publish that never came). Each listener's answer to a repeated announcement is the same as to the
        first: the queue sets the open workspace and its quiesce, and the plan store drops the plans of every workspace
        but the one open (`workspace_opened`) or every plan (`workspace_closed`)."""
        if self._guard is not None:
            self._guard()
        with self._lock:
            phase = self._record.phase
            for listener in self._listeners:
                match phase:
                    case Serving(key=key):
                        listener.workspace_opened(key)
                    case Closing():
                        listener.workspace_closing()
                    case Shut():
                        listener.workspace_closed()

    def begin_recovery(self) -> int | Refused:
        """The number of the recover-all run about to be submitted, or why none may run now."""
        for effect in self.handle(RecoveryStarted()):
            match effect:
                case RecoveryAccepted(run=run):
                    return run
                case Refused() as refused:
                    return refused
                case _:  # pragma: no cover (the table's only effects for this event)
                    pass
        msg = "RecoveryStarted ended with neither effect"  # pragma: no cover
        raise AssertionError(msg)  # pragma: no cover

    def finish_recovery(self, run: int, outcome: Outcome) -> tuple[Effect, ...]:
        return self.handle(RecoveryFinished(run, outcome))
