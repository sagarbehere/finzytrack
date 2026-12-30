"""The places of dashboard runs (B-core B.7; T16, F6; S2514, S2517): never more than two at work, a place held until its
run has ended, and the short wait of a run that finds none. No process here: each run ends when its test says so."""

from __future__ import annotations

import threading
import time

import pytest

from app.workspaces.run_places import MAX_RUNS, WAIT_S, NoPlace, RunPlaces
from tests.mirror.apart_support import SOON, wait_until

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.inv("INV-10")]


class Run:
    """One run on a thread of its own: `how` says where it is; it holds its place until `end`, told to stop or not."""

    def __init__(self, places: RunPlaces, until: float | None = None) -> None:
        self.how = "asked"
        self.end, self.told, self.looked = threading.Event(), threading.Event(), threading.Event()
        self.places = places
        self.until = time.monotonic() + 600 if until is None else until
        self.thread = threading.Thread(target=self._go, daemon=True)
        self.thread.start()

    def _stopped(self) -> bool:
        self.looked.set()
        return self.told.is_set()

    def _go(self) -> None:
        try:
            with self.places.held(self._stopped, self.until):
                self.how = "runs"
                assert self.end.wait(SOON)
            self.how = "ended"
        except NoPlace:
            self.how = "refused"

    def is_(self, how: str) -> bool:
        return wait_until(lambda: self.how == how)

    def waits(self) -> bool:
        """It found no place, and is still there after a while in which a wrong end would show."""
        assert self.looked.wait(SOON)
        self.thread.join(0.3)
        return self.how == "asked"


def full(places: RunPlaces) -> list[Run]:
    runs = [Run(places) for _ in range(MAX_RUNS)]
    assert all(one.is_("runs") for one in runs)
    return runs


def finish(*runs: Run) -> None:
    for run in runs:
        run.end.set()
    for run in runs:
        run.thread.join(SOON)
        assert not run.thread.is_alive()


def test_the_wait_is_short_and_a_run_that_finds_no_place_in_it_is_refused() -> None:
    assert (MAX_RUNS, WAIT_S) == (2, 2.0)
    places = RunPlaces(wait_s=0.1)
    olds = full(places)
    assert Run(places).is_("refused")
    finish(*olds)
    finish(*full(places))


def test_a_place_that_comes_back_in_the_wait_is_taken() -> None:
    """Nobody said that the first run ends: its client's leaving is not known yet."""
    places = RunPlaces(wait_s=SOON)
    first, other = full(places)
    new = Run(places)
    assert new.waits()
    first.end.set()
    assert new.is_("runs")
    finish(new, other)


def test_a_run_told_to_stop_keeps_its_place_until_it_ended_and_the_next_one_waits_for_it() -> None:
    """Must not pass: a place given back before its run stopped; nor a new run refused past the short wait, while the
    one it follows still ends."""
    places = RunPlaces(wait_s=0.0)
    first, other = full(places)
    assert Run(places).is_("refused")
    first.told.set()
    new = Run(places)
    assert new.waits()
    first.end.set()
    assert new.is_("runs")
    assert Run(places).is_("refused")  # two work again, and neither was told to stop
    finish(new, other)


def test_a_run_gives_back_its_own_place_whichever_ends_first() -> None:
    """Must not pass: the later run's end taken for the first one's, whose stop is then forgotten."""
    places = RunPlaces(wait_s=0.0)
    first = Run(places)
    assert first.is_("runs")
    other = Run(places)
    assert other.is_("runs")
    finish(other)
    third = Run(places)
    assert third.is_("runs")
    first.told.set()
    new = Run(places)
    assert new.waits()  # the first one's place is still coming back
    finish(first)
    assert new.is_("runs")
    finish(third, new)


def test_a_run_that_waits_ends_with_its_own_stop_and_at_its_deadline() -> None:
    places = RunPlaces(wait_s=SOON)
    olds = full(places)
    new = Run(places)
    assert new.waits()
    new.told.set()
    assert new.is_("refused")
    olds[0].told.set()  # a place is coming back, but not for ever
    assert Run(places, until=time.monotonic()).is_("refused")
    finish(*olds)


def test_every_place_comes_back_whatever_ended_its_run() -> None:
    places = RunPlaces(wait_s=0.0)

    def breaks() -> None:
        with places.held(lambda: False, time.monotonic() + 600):
            raise RuntimeError

    for _ in range(3 * MAX_RUNS):
        with pytest.raises(RuntimeError):
            breaks()
    olds = full(places)
    assert Run(places).is_("refused")
    finish(*olds)


def test_no_more_than_the_places_ever_work_at_once() -> None:
    places, lock, pause = RunPlaces(wait_s=SOON), threading.Lock(), threading.Event()
    at_work, most, ran = 0, 0, 0

    def one() -> None:
        nonlocal at_work, most, ran
        for _ in range(5):
            with places.held(lambda: False, time.monotonic() + 600):
                with lock:
                    at_work += 1
                    most = max(most, at_work)
                pause.wait(0.002)
                with lock:
                    at_work -= 1
                    ran += 1

    threads = [threading.Thread(target=one) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(SOON)
    assert (most, ran) == (MAX_RUNS, 40)
