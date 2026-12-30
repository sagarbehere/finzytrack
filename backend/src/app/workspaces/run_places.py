"""The places of the open workspace's dashboard runs (B-core B.7; S2512's Brief, "Runs at once"; INV-10; S2514, S2517).

At most `MAX_RUNS` at once: each has a process of its own for its SQL (`app.mirror.run_apart`), which may take 256 MiB
of SQLite's heap and keep a processor busy. A run takes its place before it starts anything and gives it back when it
has really ended, however it ends: told to stop is not stopped.

**A run that finds no place waits a moment**, since a window that drops a run and asks for another gets there while the
first still ends. While a run at work has been told to stop, its place is on its way back, and the wait goes on. The new
request can also arrive before the server knows that the first one's client has gone; nothing says so then, so every
run waits up to `WAIT_S`. After that it is refused (`NoPlace`). A run that waits holds a worker thread, and its own stop
ends its wait. **The wait is not a queue**: a run that arrives as a place comes back can take it before one that
waits."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable, Generator
from typing import Final

__all__ = ["MAX_RUNS", "WAIT_S", "NoPlace", "RunPlaces"]

MAX_RUNS: Final = 2
WAIT_S: Final = 2.0
"""Far more than a closed connection takes to be seen on this computer, and short for a person told to try again."""
TICK_S: Final = 0.05
"""How often a run that waits looks at the stops; a place given back wakes it at once."""


class NoPlace(Exception):
    """Every place is taken."""


class RunPlaces:
    """The places (the module's docstring), held by the workspace's container."""

    __slots__ = ("_changed", "_held", "_limit", "_wait_s")

    def __init__(self, limit: int = MAX_RUNS, wait_s: float = WAIT_S) -> None:
        self._limit = limit
        self._wait_s = wait_s
        self._changed = threading.Condition()
        self._held: list[Callable[[], bool]] = []
        """The stop of each run at work."""

    @contextlib.contextmanager
    def held(self, stopped: Callable[[], bool], until: float) -> Generator[None]:
        """One place for the block; `NoPlace` when none came in time, or by `until` (`time.monotonic`'s). `stopped` says
        whether the run was told to stop."""
        with self._changed:
            patience = time.monotonic() + self._wait_s
            while len(self._held) >= self._limit:
                now = time.monotonic()
                coming = any(told() for told in self._held)
                if stopped() or now >= until or (now >= patience and not coming):
                    raise NoPlace
                self._changed.wait(TICK_S)
            self._held.append(stopped)
        try:
            yield
        finally:
            with self._changed:
                self._held.remove(stopped)
                self._changed.notify_all()
