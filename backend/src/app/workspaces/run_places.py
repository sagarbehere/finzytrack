"""The places of the open workspace's dashboard runs (B-core B.7; S2512's Brief, "Runs at once"; INV-10; S2514).

At most `MAX_RUNS` at once: each has a process of its own for its SQL (`app.mirror.run_apart`), which may take 256 MiB
of SQLite's heap and keep a processor busy. A run takes its place before it starts anything and gives it back however it
ends; one that finds none is refused at once, never queued."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Generator
from typing import Final

__all__ = ["MAX_RUNS", "NoPlace", "RunPlaces"]

MAX_RUNS: Final = 2


class NoPlace(Exception):
    """Every place is taken."""


class RunPlaces:
    """The places (the module's docstring), held by the workspace's container."""

    __slots__ = ("_places",)

    def __init__(self, limit: int = MAX_RUNS) -> None:
        self._places = threading.BoundedSemaphore(limit)

    @contextlib.contextmanager
    def held(self) -> Generator[None]:
        """One place for the block; `NoPlace` when there is none."""
        if not self._places.acquire(blocking=False):
            raise NoPlace
        try:
            yield
        finally:
            self._places.release()
