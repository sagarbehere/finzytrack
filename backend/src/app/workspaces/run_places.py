"""The places of the open workspace's dashboard runs, and which run supersedes which (B-core B.7; B-boards B.8 item 23;
S2512's Brief, "Runs at once"; INV-10; S2514, S2517).

At most `MAX_RUNS` work at once: each has a process of its own for its SQL (`app.mirror.run_apart`), which may take 256
MiB of SQLite's heap and keep a processor busy. A run takes its place before it starts anything and gives it back when
it has really ended, however it ends: told to stop is not stopped.

**A newer run supersedes an older one only when it covers it** (`Shows.covers`): the same view, the same dashboard, a
higher number, and an answer that holds all the older one's would. So a run of one card never ends the dashboard's. All
of it is what the caller says; nothing is read from the time a run arrives, since two requests can overtake each other:
an older run that arrives beside a newer one that covers it is itself the superseded one. Nothing is kept of a run that
has ended.

**The one stop** is `Place.stopped`: superseded, or what the caller gave (its workspace's open ended, its client left).
The run hands it to whatever it waits for (`app.mirror.apart.SqlChildren.until`).

**A run that finds no place** is refused at once (`NoPlace`), unless places are on their way back: each run at work that
is told to stop gives one, and at most as many runs wait, in the order they came. So a run that supersedes another is
never refused, and a refused one has superseded nothing. A run that waits ends as one at work does: superseded, stopped,
or out of its time (`NotStarted`).
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Final

__all__ = ["MAX_RUNS", "NoPlace", "NotStarted", "Place", "RunPlaces", "Shows", "Superseded"]

MAX_RUNS: Final = 2
TICK_S: Final = 0.05
"""How often a run that waits looks at its own stop and time; a place given back wakes it at once."""


class NoPlace(Exception):
    """Every place is taken, and none that is coming back is free."""


class Superseded(Exception):
    """A newer run covers this one."""


class NotStarted(Exception):
    """The run was stopped, or its time was up, while it waited for a place."""


@dataclass(frozen=True, slots=True)
class Shows:
    """What a run's answer is for, as its caller says it."""

    view: str
    """One place on one screen, which shows one dashboard."""
    dashboard: str | None
    """The stored dashboard's id; None for a document sent with the call. Documents are not compared."""
    run: int
    """Which of the view's runs it is: the caller counts up."""
    cards: frozenset[str] | None
    """The cards it was asked for; None for the whole dashboard, whichever cards that is."""
    figures: bool
    """Whether its answer holds the cards' rows (False: `check_only`)."""

    def covers(self, older: Shows) -> bool:
        """Whether this run's answer takes the place of all of `older`'s (the module's docstring)."""
        return (
            (self.view, self.dashboard) == (older.view, older.dashboard)
            and self.run > older.run
            and (self.figures or not older.figures)
            and (self.cards is None or (older.cards is not None and older.cards <= self.cards))
        )


class Place:
    """One run's place, or its turn for one."""

    __slots__ = ("_stopped", "shows", "superseded")

    def __init__(self, stopped: Callable[[], bool], shows: Shows | None) -> None:
        self._stopped = stopped
        self.shows = shows
        self.superseded = False
        """Set once, by the newer run, under the places' lock."""

    def stopped(self) -> bool:
        """Whether this run is to end (the module's docstring)."""
        return self.superseded or self._stopped()

    def covers(self, older: Place) -> bool:
        return self.shows is not None and older.shows is not None and self.shows.covers(older.shows)


class RunPlaces:
    """The places (the module's docstring), held by the workspace's container."""

    __slots__ = ("_changed", "_held", "_limit", "_waiting")

    def __init__(self, limit: int = MAX_RUNS) -> None:
        self._limit = limit
        self._changed = threading.Condition()
        self._held: list[Place] = []
        self._waiting: list[Place] = []

    @property
    def waiting(self) -> tuple[Place, ...]:
        with self._changed:
            return tuple(self._waiting)

    @contextlib.contextmanager
    def held(
        self,
        stopped: Callable[[], bool],
        until: float,
        shows: Shows | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> Generator[Place]:
        """A place for the block: `NoPlace`, `Superseded` or `NotStarted` when there is none for this run (the module's
        docstring). `until`, on `monotonic`'s clock, is when the run's time is up."""
        place = Place(stopped, shows)
        self._take(place, until, monotonic)
        try:
            yield place
        finally:
            with self._changed:
                self._held.remove(place)
                self._changed.notify_all()

    def _take(self, place: Place, until: float, monotonic: Callable[[], float]) -> None:
        with self._changed:
            present = [*self._held, *self._waiting]
            if any(one.covers(place) for one in present):
                raise Superseded
            covered = [one for one in present if place.covers(one)]
            coming = self._limit - sum(1 for one in self._held if one not in covered and not one.stopped())
            ahead = sum(1 for one in self._waiting if one not in covered and not one.stopped())
            if ahead >= coming:
                raise NoPlace
            for one in covered:
                one.superseded = True
            self._waiting.append(place)
            self._changed.notify_all()
            try:
                while True:
                    if place.superseded:
                        raise Superseded
                    if place.stopped() or monotonic() >= until:
                        raise NotStarted
                    if len(self._held) < self._limit and self._waiting[0] is place:
                        break
                    self._changed.wait(TICK_S)
                self._held.append(place)
            finally:
                self._waiting.remove(place)
                self._changed.notify_all()
