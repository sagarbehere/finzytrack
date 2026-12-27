"""A collected test id longer than `MAX_ID` characters fails the run at collection, before any test runs (S1511).

pytest puts the id of the running test into the environment variable `PYTEST_CURRENT_TEST` (with " (setup)", " (call)"
or " (teardown)" after it), and Windows refuses a variable longer than 32,767 characters: such a test errors at setup
and teardown on the Windows runner only (`ValueError: the environment variable is longer than 32767 characters`),
and every line that names it costs seconds in the run's log. A long id comes from a long parameter value that pytest
writes into the id as it is (S1509's 140,000-character footer). The fix is a short id of what the value means:
`ids=[...]`, or `pytest.param(value, id="...")`.

`MAX_ID` (1,000) is far below the system's cap, so whatever pytest adds stays within it, and well above the longest
readable id of either suite (about 830 characters, `tests/content/test_demo_pins.py`).

Wired by `tests/conftest.py`: its `pytest_collection_modifyitems` calls `check`; under xdist the workers only mark
that they ran it and the controller checks the ids each worker collected (`pytest_xdist_node_collection_finished`),
so the run ends with one usage error (exit 4), never a worker crash.

`backend/tests/node_id_guard.py` and `engine/tests/node_id_guard.py` are the same file
(`scripts/tests/test_node_id_guard.py`); the backend's tests run the guard itself
(`backend/tests/test_node_id_guard.py`).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

MAX_ID = 1_000
CHECKED = pytest.StashKey[bool]()
"""Set on the config of every process whose collection went through `check` (the wiring tests read it)."""


def too_long(ids: Sequence[str]) -> str | None:
    """The usage error's text for the ids over `MAX_ID`, or None when every id fits."""
    long = [i for i in ids if len(i) > MAX_ID]
    if not long:
        return None
    lines = [f"  {i[:120]}... ({len(i):,} characters)" for i in long]
    return (
        f"{len(long)} test id(s) longer than {MAX_ID:,} characters (Windows refuses PYTEST_CURRENT_TEST over 32,767; "
        "tests/node_id_guard.py). Give the long parameters short ids (`ids=` or `pytest.param(..., id=...)`):\n"
        + "\n".join(lines)
    )


def check(config: pytest.Config, items: Sequence[pytest.Item]) -> None:
    """Called from the conftest's `pytest_collection_modifyitems`: raise a usage error for ids over `MAX_ID`, except
    in an xdist worker, whose controller checks what it collected."""
    config.stash[CHECKED] = True
    if hasattr(config, "workerinput"):
        return
    if message := too_long([item.nodeid for item in items]):
        raise pytest.UsageError(message)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    check(config, items)


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_node_collection_finished(node: Any, ids: Sequence[str]) -> None:  # `node`: xdist's WorkerController
    if message := too_long(ids):
        raise pytest.UsageError(message)
