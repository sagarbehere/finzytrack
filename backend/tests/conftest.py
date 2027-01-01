"""Shared pytest hooks for the backend tests."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests import node_id_guard, process_control, served_loop, steady_draws, temp_guard
from tests.integrity.planned import PlannedMissing

# S1063: the helpers test modules share live in `*_support.py` modules beside them (a test module never imports
# another: `scripts/tests/test_test_module_imports.py`); pytest rewrites their asserts as a test module's, so a failing
# check shows what differs.
pytest.register_assert_rewrite(
    *sorted(
        ".".join(p.relative_to(Path(__file__).parents[1]).with_suffix("").parts)
        for p in Path(__file__).parent.rglob("*_support.py")
    )
)

# S0193 (BL-0346): the run's own temp folder, removed at its end; a run that leaves an entry in it fails
# (`tests/temp_guard.py`).
pytest_configure = temp_guard.pytest_configure
pytest_sessionfinish = temp_guard.pytest_sessionfinish
pytest_unconfigure = temp_guard.pytest_unconfigure

# S1511: a test id over 1,000 characters fails the run at collection (Windows caps `PYTEST_CURRENT_TEST`;
# `tests/node_id_guard.py`); `pytest_collection_modifyitems` below calls its check.
pytest_xdist_node_collection_finished = node_id_guard.pytest_xdist_node_collection_finished

# S1534 (BL-1028): a property test's draws do not change with the modules the run imported (`tests/steady_draws.py`).
steady_draws.install()

# INV-07 (ADR-0023 Consequences): the suite runs in a time zone west of UTC, set before any test and inherited by
# every process a test starts, so a UTC "today" taken for the local one fails instead of passing by coincidence.
# `tests/test_runs_west_of_utc.py` fails if this is lost.
WEST_OF_UTC = "America/Los_Angeles"
if sys.platform == "win32":  # Windows reads `TZ` only as a process starts, in its own form (the engine's conftest)
    os.environ["TZ"] = "PST8PDT"
else:
    os.environ["TZ"] = WEST_OF_UTC
    time.tzset()


@pytest.fixture(autouse=True)
def _call_tails_end_with_their_test() -> Iterator[None]:
    """S1001 round 1 (F2): what the app left running after a test's call (`tests.served_loop.run_as_served`) ends
    before the test does; an exception it raised, or a tail still running at the bound, fails the test."""
    yield
    if problems := served_loop.drain():
        pytest.fail("; ".join(problems), pytrace=False)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """A `fixme` test (S0029) runs as a strict xfail that may fail only because its planned module is missing.

    Its body must fail until the capability lands, and only with `PlannedMissing` (tests/integrity/planned.py; S0032):
    any other failure (a buggy first implementation, a vacuous assertion error) fails the run, and a body that passes
    turns the run red through strict xfail, so the landing slice removes the marker and closes the backlog row.
    `scripts/check_invariants.py` checks that the marker names an open backlog row with the same milestone.
    """
    node_id_guard.check(config, items)  # S1511: no test id over 1,000 characters
    for item in items:
        marker = item.get_closest_marker("fixme")
        if marker is not None:
            meta = marker.kwargs
            reason = f"fixme {meta.get('id')} (due {meta.get('due')}): {meta.get('reason')}"
            item.add_marker(pytest.mark.xfail(strict=True, raises=PlannedMissing, reason=reason))
    # BL-0309 (S0147): the process tests, where the OS refuses process groups or `ps` (tests/process_control.py).
    process_control.apply(items, os.environ)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """The process probe's answer, once it was asked (BL-0309)."""
    line = process_control.summary()
    if line is not None:
        terminalreporter.write_line(line)
