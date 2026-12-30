"""The places of dashboard runs and which run supersedes which (B-core B.7; B-boards B.8 item 23, joint read M1; T16,
F6; S2517's Brief, items 1 to 8). No process and no clock here: each run ends when its test says so."""

from __future__ import annotations

import itertools
import threading
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from app.workspaces.run_places import MAX_RUNS, NoPlace, NotStarted, Place, RunPlaces, Shows, Superseded
from tests.mirror.apart_support import SOON, wait_until

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.inv("INV-10")]


def shows(run: int, *cards: str, view: str = "v", dashboard: str | None = "d", figures: bool = True) -> Shows:
    """A run of `view`'s; of the whole dashboard when no card is named."""
    return Shows(view, dashboard, run, frozenset(cards) or None, figures)


class Run:
    """One run on a thread of its own: `how` says where it is; it holds its place until `end`, stopped or not."""

    def __init__(self, places: RunPlaces, what: Shows | None = None, **more: Any) -> None:
        self.how = "asked"
        self.place: Place | None = None
        self.end = threading.Event()
        self.left = threading.Event()
        until = more.get("until", time.monotonic() + 600)
        self.places, self.what, self.until = places, what, until
        self.thread = threading.Thread(target=self._go, daemon=True)
        self.thread.start()

    def _go(self) -> None:
        try:
            with self.places.held(self.left.is_set, self.until, self.what) as place:
                self.place = place
                self.how = "runs"
                assert self.end.wait(SOON)
            self.how = "ended"
        except (NoPlace, NotStarted, Superseded) as why:
            self.how = type(why).__name__

    def is_(self, how: str) -> bool:
        return wait_until(lambda: self.how == how)

    @property
    def superseded(self) -> bool:
        assert self.place is not None
        return self.place.superseded


def waits(run: Run) -> bool:
    """It neither runs nor was refused: looked at for a while, so a wrong start has time to show."""
    run.thread.join(0.3)
    return run.how == "asked"


def finish(*runs: Run) -> None:
    for run in runs:
        run.end.set()
    for run in runs:
        run.thread.join(SOON)
        assert not run.thread.is_alive()


# -- the rule ----------------------------------------------------------------------------------------------------------

CARDS: tuple[tuple[str, ...], ...] = ((), ("a",), ("b",), ("a", "b"))


@pytest.mark.parametrize(("new", "old"), list(itertools.product(CARDS, CARDS)))
def test_a_run_covers_what_its_cards_hold(new: tuple[str, ...], old: tuple[str, ...]) -> None:
    """Written from the spec: a whole run covers every run, a partial one those whose cards are among its own."""
    wanted = new == () or (old != () and set(old) <= set(new))
    assert shows(2, *new).covers(shows(1, *old)) is wanted
    assert not shows(1, *new).covers(shows(2, *old))  # the older one never covers the newer
    assert not shows(1, *new).covers(shows(1, *old))  # and of two equal numbers neither does


@pytest.mark.parametrize(
    "other",
    [shows(1, view="w"), shows(1, dashboard="e"), shows(1, dashboard=None)],
    ids=["another view", "another dashboard", "a document and a stored one"],
)
def test_runs_of_different_things_cover_nothing_of_each_other(other: Shows) -> None:
    assert not shows(2).covers(other)
    assert shows(2, dashboard=None).covers(shows(1, dashboard=None))  # two documents of one view


def test_a_check_replaces_no_run_with_figures() -> None:
    assert not shows(2, figures=False).covers(shows(1))
    assert shows(2, figures=False).covers(shows(1, figures=False))
    assert shows(2).covers(shows(1, figures=False))


# -- the places --------------------------------------------------------------------------------------------------------


def test_a_newer_run_marks_the_one_it_covers_and_that_place_is_held_until_it_ended() -> None:
    """Must not pass: a place given back before its run stopped."""
    places = RunPlaces()
    first, other = Run(places, shows(1)), Run(places)
    assert first.is_("runs")
    assert other.is_("runs")
    new = Run(places, shows(2))
    assert wait_until(lambda: first.superseded)
    assert first.place is not None
    assert first.place.stopped()
    assert not other.superseded
    assert waits(new)  # two still work, whatever they were told
    first.end.set()
    assert new.is_("runs")
    finish(new, other)


def test_a_run_of_one_card_cancels_no_run_of_the_dashboard() -> None:
    """Must not pass (joint read M1): the other cards' figures lost."""
    places = RunPlaces()
    whole = Run(places, shows(1))
    assert whole.is_("runs")
    card = Run(places, shows(2, "a"))
    assert card.is_("runs")
    assert not whole.superseded
    third = Run(places, shows(3, "b"))  # it covers neither
    assert third.is_("NoPlace")
    assert not whole.superseded
    assert not card.superseded
    finish(whole, card)


def test_a_refused_run_cancels_nothing_and_a_run_that_cancels_is_never_refused() -> None:
    """Every order of three newer runs over two at work: one that covers any of them has a place coming."""
    kinds = [shows(3), shows(3, "a"), shows(3, "b"), shows(3, view="w"), None]
    for asked in itertools.product(kinds, repeat=2):
        places = RunPlaces()
        old = [Run(places, shows(1, "a")), Run(places, shows(2, "b"))]
        assert all(one.is_("runs") for one in old)
        for what in asked:
            before = [one.superseded for one in old]
            new = Run(places, what)
            assert wait_until(lambda new=new, places=places: new.how != "asked" or bool(places.waiting))
            waited = new.how == "asked"
            changed = [one.superseded for one in old] != before
            assert waited or not changed, asked
            covers = what is not None and any(what.covers(shows(n, c)) for n, c in ((1, "a"), (2, "b")))
            if what is asked[0]:
                assert waited is covers, asked
            new.left.set()  # it goes again; its place in the queue with it
            assert wait_until(lambda new=new: new.how in ("NotStarted", "NoPlace"))
        finish(*old)


def test_at_most_as_many_wait_as_places_are_coming_back() -> None:
    places = RunPlaces()
    olds = [Run(places, shows(1, view=v)) for v in "vw"]
    assert all(one.is_("runs") for one in olds)
    news = [Run(places, shows(2, view=v)) for v in "vw"]
    assert wait_until(lambda: len(places.waiting) == 2)
    assert Run(places, shows(1, view="x")).is_("NoPlace")
    assert Run(places).is_("NoPlace")
    finish(*olds)
    assert all(one.is_("runs") for one in news)
    finish(*news)


def test_the_last_of_many_quick_ones_runs_and_those_between_never_start() -> None:
    places = RunPlaces()
    first, other = Run(places, shows(1)), Run(places)
    assert first.is_("runs")
    assert other.is_("runs")
    between: list[Run] = []
    for n in range(2, 12):
        between.append(Run(places, shows(n)))
        assert wait_until(lambda n=n: [w.shows and w.shows.run for w in places.waiting] == [n])
    last = between.pop()
    assert all(one.is_("Superseded") for one in between)
    assert {one.place for one in between} == {None}
    first.end.set()
    assert last.is_("runs")
    finish(last, other)


def test_a_run_that_arrives_after_a_newer_one_is_itself_the_superseded() -> None:
    """Must not pass: the order of arrival taken for the order they were asked in, and the newest run stopped."""
    places = RunPlaces()
    new = Run(places, shows(5))
    assert new.is_("runs")
    assert Run(places, shows(4)).is_("Superseded")
    assert Run(places, shows(4, "a")).is_("Superseded")
    assert not new.superseded
    finish(new)
    late = Run(places, shows(4))  # nothing is kept of a run that ended: this one harms nobody
    assert late.is_("runs")
    finish(late)


def test_both_at_once_leave_the_newer_one_whichever_came_first() -> None:
    for _ in range(50):
        places = RunPlaces()
        runs = [Run(places, shows(n)) for n in (2, 1)]
        for run in runs:
            assert wait_until(lambda run=run: run.how != "asked")
        new, old = runs
        assert new.is_("runs")
        assert not new.superseded
        assert old.how == "Superseded" or old.superseded
        old.end.set()
        finish(new, old)


def test_a_run_whose_client_left_gives_way_and_one_that_waits_and_leaves_is_gone() -> None:
    places = RunPlaces()
    first, other = Run(places), Run(places)
    assert first.is_("runs")
    assert other.is_("runs")
    first.left.set()
    second = Run(places)  # the page opened again: no view says so, and its place is still coming
    assert waits(second)
    second.left.set()
    assert second.is_("NotStarted")
    assert places.waiting == ()
    third = Run(places)
    assert waits(third)
    first.end.set()
    assert third.is_("runs")
    finish(third, other)


def test_a_run_that_leaves_while_it_waits_keeps_no_turn_from_the_next() -> None:
    """Before it has woken to go: the next one sees that it is told to stop, and counts it no more."""
    places = RunPlaces()
    first, other = Run(places, shows(1)), Run(places)
    assert first.is_("runs")
    assert other.is_("runs")
    leaves = threading.Event()

    def seen_by_others() -> bool:
        return leaves.is_set() and threading.current_thread() is not waiter

    def wait() -> None:
        with places.held(seen_by_others, time.monotonic() + 600, shows(2)):
            pass

    waiter = threading.Thread(target=wait, daemon=True)
    waiter.start()
    assert wait_until(lambda: len(places.waiting) == 1)
    assert Run(places).is_("NoPlace")
    leaves.set()
    next_one = Run(places)
    assert wait_until(lambda: len(places.waiting) == 2)
    finish(first, other)
    waiter.join(SOON)
    assert next_one.is_("runs")
    finish(next_one)


def test_a_place_that_comes_back_is_the_first_waiters() -> None:
    """A run that arrives in that moment does not take it: the lock is held here while the place comes back."""
    places = RunPlaces()
    olds = [Run(places, shows(1, view=v)) for v in "vw"]
    assert all(one.is_("runs") for one in olds)
    first = Run(places, shows(2, view="v"))
    assert wait_until(lambda: len(places.waiting) == 1)
    for one in olds:
        one.left.set()  # two places are coming back
    clock = iter([0.0])
    with places._changed:  # pyright: ignore[reportPrivateUsage]
        given_back = places._held.pop(0)  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(NotStarted), places.held(lambda: False, 1.0, None, lambda: next(clock, 2.0)):
            pass
        places._held.append(given_back)  # pyright: ignore[reportPrivateUsage]
    finish(*olds)
    assert first.is_("runs")
    finish(first)


def test_a_wait_ends_at_the_runs_deadline() -> None:
    places = RunPlaces()
    olds = [Run(places, shows(1)), Run(places)]
    assert all(one.is_("runs") for one in olds)
    assert Run(places, shows(2), until=time.monotonic()).is_("NotStarted")
    assert places.waiting == ()
    finish(*olds)


def test_every_place_comes_back_whatever_ended_its_run() -> None:
    places = RunPlaces()

    def breaks() -> None:
        with places.held(lambda: False, time.monotonic() + 600):
            raise RuntimeError

    for _ in range(3 * MAX_RUNS):
        with pytest.raises(RuntimeError):
            breaks()
    runs = [Run(places) for _ in range(MAX_RUNS)]
    assert all(one.is_("runs") for one in runs)
    assert Run(places).is_("NoPlace")
    finish(*runs)


def test_no_more_than_the_places_ever_work_at_once() -> None:
    """Forty runs of three views from eight threads, each longer than a turn."""
    places, lock, pause = RunPlaces(), threading.Lock(), threading.Event()
    at_work, most, outcomes = 0, 0, Counter[str]()
    numbers = itertools.count(1)

    def one() -> None:
        nonlocal at_work, most
        for _ in range(5):
            n = next(numbers)
            try:
                with places.held(lambda: False, time.monotonic() + 600, shows(n, view="uvw"[n % 3])):
                    with lock:
                        at_work += 1
                        most = max(most, at_work)
                    pause.wait(0.002)
                    with lock:
                        at_work -= 1
                how = "ran"
            except (NoPlace, Superseded) as why:
                how = type(why).__name__
            with lock:
                outcomes[how] += 1

    threads = [threading.Thread(target=one) for _ in range(8)]
    work: Callable[[], bool] = lambda: not any(t.is_alive() for t in threads)  # noqa: E731
    for t in threads:
        t.start()
    assert wait_until(work)
    assert most <= MAX_RUNS
    assert outcomes.total() == 40
    assert outcomes["ran"] >= 1
    assert places.waiting == ()
