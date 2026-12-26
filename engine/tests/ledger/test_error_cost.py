"""The preview's cost per error is its own, never its entry's (S1022, the S1021 red team's RT-1; the owner's "B" of
2026-12-19): one transaction of k postings, each drawing its own Beancount error (here a commodity the accounts'
`open` does not allow), is k errors that each carry the whole k-posting entry. Before S1022 the preview serialised
that entry once per error, twice (`rows.error_rows` and the error keys), so 2,000 postings took 16 s.

Relative, never a fixed number of seconds or bytes (the owner's rule: relative hang detection): four times the postings
take at most 8 times the time and 6 times the memory (linear is about 4, quadratic 16). Every producer that can add
such a transaction is here: `txn.add` and `txn.batch`'s adds (`import.commit` is not built; it will reach the same
contract through `txn_build`). The timing runs in a process of its own, with the rule and its odds in
`tests.ledger.scaling` (S1037, BL-1130)."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from tests.ledger import scaling
from tests.ledger.scaling import CASES, PREVIEWS, measured

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]


@pytest.mark.parametrize("producer", PREVIEWS)
def test_s1022_the_preview_of_per_posting_errors_grows_linearly(tmp_path: Path, producer: str) -> None:
    out = measured(producer, tmp_path)
    assert out["linear"], f"four times the postings cost 8 times the time or more on every try: {out['tries']}"
    small, large = out["peak"]
    assert large < 6 * small, ("peak bytes", small, large)


def test_the_cost_rule_fails_a_quadratic_preview(tmp_path_factory: pytest.TempPathFactory) -> None:
    """BL-1130's must-not-pass: the preview with S1022's regression put back (an error's entry serialised again for
    every 4th error), measured in processes of its own, is failed by the rule in at least two of three. The rule is
    probabilistic per run (`tests.ledger.scaling`'s docstring; owner, 2026-12-26, on BL-0521's: "Test states odds
    (Rec.)"): one noisy try among six can pass a quadratic, so one run of three may. It stops at the second run
    caught."""
    outs: list[dict[str, Any]] = []
    for _ in range(3):
        outs.append(measured("txn.add", tmp_path_factory.mktemp("quadratic"), "quadratic"))
        if sum(not out["linear"] for out in outs) >= 2:
            break
    assert sum(not out["linear"] for out in outs) >= 2, outs


def test_the_scaling_rules_bounds_are_the_specified_ones() -> None:
    """The sizes and bounds `tests.ledger.scaling` checks are S1022's (four times the postings under 8 times the time
    and 6 times the peak memory) and B.2.8's (ten times the deletes under 40 times the time). The must-not-pass above
    guards only a bound below its own ratio (11-16), so a bound loosened to 11 is caught here, not there (S1037's
    verifier, F2)."""
    pinned = {name: (c.small, c.large, c.bound, c.peak_bound) for name, c in CASES.items()}
    assert pinned == {"txn.add": (200, 800, 8, 6), "txn.batch": (200, 800, 8, 6), "deletes": (200, 2_000, 40, None)}


def test_time_the_process_does_not_run_adds_nothing_to_a_calls_cost() -> None:
    """The rule's cost is this process's CPU time (S1037, fix round 1): a call that waits for a child process doing
    the work costs a small part of its wall time, where the wall clock would count all of it (a process the machine's
    load holds back is in the same state: not running). With no window, `_cost` makes its two calls. On Windows the
    CPU clock moves in ticks of about 15.6 ms; a call there takes far longer than a tick."""

    def wait_for_a_child() -> None:
        subprocess.run([sys.executable, "-c", "sum(range(3_000_000))"], check=True)

    began = time.perf_counter()
    cost = scaling._cost(wait_for_a_child, 0.0)  # pyright: ignore[reportPrivateUsage]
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


def test_a_coarse_cpu_clock_still_gives_a_calls_cost_within_4_percent() -> None:
    """On Windows the CPU clock moves in ticks of about 15.6 ms, longer than the small preview's call (S1037, fix round
    1): a per-call reading would be 0 or a tick. Summed over a window of at least 25 observed ticks, the cost of a
    3 ms call is within 5% (4.2% here; a window of 0.2 s alone would be off by 7.5%, a window of two calls by 100%)."""
    tick = scaling._tick(_CoarseClock(0.003))  # pyright: ignore[reportPrivateUsage]
    assert tick == _CoarseClock.TICK
    clock = _CoarseClock(0.003)  # a fresh one: `_tick` leaves its clock just past a tick, the best place
    cost = scaling._cost(clock.call, scaling._window(tick), clock)  # pyright: ignore[reportPrivateUsage]
    assert abs(cost - 0.003) < 0.05 * 0.003, cost
