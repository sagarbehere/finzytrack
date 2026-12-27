"""`tests.cpu_time`, the cost the backend's scaling tests compare (S1043; the engine's twin is S1037's)."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from tests import cpu_time


def _wait_for_a_child() -> None:
    subprocess.run([sys.executable, "-c", "sum(range(3_000_000))"], check=True)


@pytest.mark.parametrize("clock", [time.process_time, time.thread_time], ids=["process", "thread"])
def test_time_the_process_does_not_run_adds_nothing_to_a_calls_cost(clock: cpu_time.Clock) -> None:
    """A call that waits for a child process doing the work costs a small part of its wall time, where the wall clock
    would count all of it (a process the machine's load holds back is in the same state: not running). With no
    window, `cost` makes its two calls. On Windows the CPU clock moves in ticks of about 15.6 ms; a call there takes
    far longer than a tick."""
    began = time.perf_counter()
    cost = cpu_time.cost(_wait_for_a_child, 0.0, clock)
    wall = (time.perf_counter() - began) / 2
    assert cost < wall / 2, (cost, wall)


def test_the_default_clock_is_cpu_time() -> None:
    began = time.perf_counter()
    cost = cpu_time.cost(_wait_for_a_child, 0.0)
    wall = (time.perf_counter() - began) / 2
    assert cost < wall / 2, (cost, wall)


class _CoarseClock:
    """A CPU clock that moves in Windows' 15.625 ms ticks: each call of the measured work spends `work` seconds, each
    reading a microsecond (the loop around it), and a reading shows only the whole ticks spent. It starts just short
    of a tick, the worst place for a window's first reading."""

    TICK = 0.015625

    def __init__(self, work: float) -> None:
        self.spent, self.work = self.TICK - 0.0001, work

    def __call__(self) -> float:
        self.spent += 1e-6
        return (self.spent // self.TICK) * self.TICK

    def call(self) -> None:
        self.spent += self.work


def test_a_coarse_cpu_clock_still_gives_a_calls_cost_within_5_percent() -> None:
    """On Windows the CPU clock moves in ticks of about 15.6 ms, longer than many calls the scaling tests time: a
    per-call reading would be 0 or a tick. Summed over a window of at least 25 observed ticks, the cost of a 3 ms
    call is within 5% (a window of 0.2 s alone would be off by 7.5%, a window of two calls by 100%)."""
    step = cpu_time.tick(_CoarseClock(0.003))
    assert step == _CoarseClock.TICK
    assert cpu_time.window(step) == 25 * _CoarseClock.TICK
    clock = _CoarseClock(0.003)  # a fresh one: `tick` leaves its clock just past a tick, the best place
    cost = cpu_time.cost(clock.call, cpu_time.window(step), clock)
    assert abs(cost - 0.003) < 0.05 * 0.003, cost


def test_a_fine_clocks_window_is_a_fifth_of_a_second() -> None:
    assert cpu_time.window(1e-6) == 0.2


class _FineClock:
    """A CPU clock with no step: a reading costs nothing and shows the time spent exactly (S1043 verifier, F1)."""

    def __init__(self, work: float) -> None:
        self.spent, self.work = 0.0, work

    def __call__(self) -> float:
        return self.spent

    def call(self) -> None:
        self.spent += self.work


def test_a_calls_cost_is_the_window_spent_divided_by_the_calls() -> None:
    """Exactly the clock's spend divided by the calls: a 30 ms call fits about 7 times in a 0.2 s window, where an
    off-by-one in the count is 12%."""
    clock = _FineClock(0.03)
    assert abs(cpu_time.cost(clock.call, 0.2, clock) - 0.03) < 1e-9
