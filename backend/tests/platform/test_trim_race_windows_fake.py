"""The trim's race tests (`test_trim_race.py`) run again over the Windows form's model of its calls on macOS and Linux
(S0298, BL-0492; as `test_trail_trim_windows_fake.py`, S0283 F1). On the Windows runner the same tests hold the trim at
the real `WinCalls.remove` and step the read at the real `WinCalls.open_read` in `test_trim_race.py` itself; here they
check, off Windows, that the race reaches the Windows form through those two calls. Every folder is the test's own
(INV-24).
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests.windows_pending import TRIM_RACE_WINDOWS_MODEL

if sys.platform == "win32":
    raise pytest.skip.Exception(TRIM_RACE_WINDOWS_MODEL, allow_module_level=True)

from app.platform.adapters.trail_files import WinCalls
from tests.platform import trim_race_support as race
from tests.platform.trail_windows_fake_support import FakeWin

pytestmark = pytest.mark.inv("INV-13")


@pytest.fixture
def windows_model(schedule: tuple[int, ...]) -> Iterator[Callable[[], WinCalls]]:
    """Each trail of a race runs the Windows form over a fresh `FakeWin`; the trim removed both records through the
    model's `remove`, the read opened a record through its `open_read` (when a record was left for it to list), and
    every handle ends closed."""
    fakes: list[FakeWin] = []

    def new() -> WinCalls:
        fake = FakeWin()
        fakes.append(fake)
        return fake.calls()

    yield new
    log = [line for fake in fakes for line in fake.log]
    assert sum(line.startswith("remove ") for line in log) == 2, log
    if schedule[0] < 2:  # both removed before the read: a scan lists nothing to open
        assert any(line.startswith("open_read ") for line in log), log
    for fake in fakes:
        assert fake.handles == set(), f"every handle is closed: {fake.log}"


# the race tests of `test_trim_race.py` (their bodies in `trim_race_support.py`), run here with `windows_model` above


@pytest.mark.parametrize("schedule", race.SCHEDULES)
def test_a_scan_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: race.Model, schedule: tuple[int, int, int, int]
) -> None:
    race.a_scan_racing_the_trim_never_reads_an_outcome_alone(tmp_path, monkeypatch, windows_model, schedule)


@pytest.mark.parametrize("schedule", race.SCHEDULES)
def test_a_read_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: race.Model, schedule: tuple[int, int, int, int]
) -> None:
    race.a_read_racing_the_trim_never_reads_an_outcome_alone(tmp_path, monkeypatch, windows_model, schedule)
