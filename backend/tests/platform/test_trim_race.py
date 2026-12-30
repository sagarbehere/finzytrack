"""A read racing the trim never reads a damaged change (S0244; the verifier's V1, its test adopted; shared-layer §3.2's
stated limit: a read racing the trim sees a change whole, its pending record alone, or nothing).

The trim unlinks the outcome first and the pending record second; a reader that read the outcome before the pending
record could see an outcome alone (damaged: the list would refuse). Each schedule lets the trim's two removals happen
at chosen points of the read: before it, between its reads of the two records, or after. Every folder is the test's
own (INV-24).

The race runs through the trail's form this OS uses (S0298, BL-0492; as `trail_faults.trail_logged`, S0283): on macOS
and Linux the trim's removals are held at `FileCalls.unlink` and the read stepped at the POSIX form's record read
(`trail_files._read`, which reads outside `FileCalls`); on Windows the removals are held at `WinCalls.remove` and the
read stepped at `WinCalls.open_read`, the real calls. `test_trim_race_windows_fake.py` runs the same tests over the
Windows form's model (`FakeWin`) off Windows, through the `windows_model` fixture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.platform.trim_race_support import (
    SCHEDULES,
    Model,
    a_read_racing_the_trim_never_reads_an_outcome_alone,
    a_scan_racing_the_trim_never_reads_an_outcome_alone,
)

pytestmark = pytest.mark.inv("INV-13")


@pytest.fixture
def windows_model() -> Model:
    """None: the form this OS uses. `test_trim_race_windows_fake.py` gives the Windows form's model instead."""
    return None


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_scan_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: Model, schedule: tuple[int, int, int, int]
) -> None:
    a_scan_racing_the_trim_never_reads_an_outcome_alone(tmp_path, monkeypatch, windows_model, schedule)


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_read_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: Model, schedule: tuple[int, int, int, int]
) -> None:
    """`changes.get`'s read (`TrailFiles.read`): the same order, the pending record before the outcome."""
    a_read_racing_the_trim_never_reads_an_outcome_alone(tmp_path, monkeypatch, windows_model, schedule)
