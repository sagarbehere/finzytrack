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

import dataclasses
import itertools
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.platform.adapters import trail_files as tf
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import FileCalls, TrailFiles, WinCalls, real_win_calls
from app.platform.trail import OutcomeRecord, ScannedChange, Unreadable, damaged
from tests.platform.test_trail import AT, pending

pytestmark = pytest.mark.inv("INV-13")

KEY = "0123456789abcdef"
CID = "0193a8f0-0000-7abc-8def-000000000001"
SCHEDULES = [s for s in itertools.product(range(3), repeat=4) if sum(s) == 2]
"""How many of the trim's two removals run before the read, before the pending record's read, before the outcome's
read and after."""

type Model = Callable[[], WinCalls] | None


@pytest.fixture
def windows_model() -> Model:
    """None: the form this OS uses. `test_trim_race_windows_fake.py` gives the Windows form's model instead."""
    return None


def forms(
    app: AppFolder,
    monkeypatch: pytest.MonkeyPatch,
    windows_model: Model,
    removal: Callable[[Callable[[], None]], None],
    before_read: Callable[[], None],
) -> tuple[TrailFiles, TrailFiles]:
    """The trimming trail, whose every removal runs inside `removal`, and the reading trail, which calls `before_read`
    before each record it reads; both through this OS's form, or the model's when one is given (the module's
    docstring)."""
    new = windows_model
    if new is None and sys.platform == "win32":
        new = real_win_calls
    if new is not None:
        trim_calls, read_calls = new(), new()

        def remove(root: int, name: str) -> None:
            removal(lambda: trim_calls.remove(root, name))

        def open_read(root: int, name: str) -> int:
            before_read()
            return read_calls.open_read(root, name)

        return (
            TrailFiles(app, windows=dataclasses.replace(trim_calls, remove=remove)),
            TrailFiles(app, windows=dataclasses.replace(read_calls, open_read=open_read)),
        )
    real = FileCalls()

    def unlink(name: str, **kw: Any) -> None:
        removal(lambda: real.unlink(name, **kw))

    real_read = tf._read  # pyright: ignore[reportPrivateUsage] (the race needs the read's own steps)

    def read(folder: int, name: str) -> Any:
        before_read()
        return real_read(folder, name)

    monkeypatch.setattr(tf, "_read", read)
    return TrailFiles(app, dataclasses.replace(real, unlink=unlink)), TrailFiles(app)


def raced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    windows_model: Model,
    schedule: tuple[int, ...],
    reader: Callable[[TrailFiles], object],
    opens: int,
) -> object:
    """One change recorded, then `reader` run while a trim of it removes its records at the schedule's points. `opens`:
    the records the reader opens, each stepped through this OS's form, so every point of the schedule up to them is
    reached by a read (S0298 verifier V1: a read hook that never fired turned every schedule into "after the read")."""
    app_dir = tmp_path / "app"
    app_dir.mkdir(mode=0o700)
    app = AppFolder.of(app_dir)
    t = TrailFiles(app) if windows_model is None else TrailFiles(app, windows=windows_model())
    t.write_pending(KEY, pending(change_id=CID, seq=1, workspace=KEY))
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    go, done = threading.Semaphore(0), threading.Semaphore(0)

    def removal(call: Callable[[], None]) -> None:
        go.acquire()
        try:
            call()
        finally:
            done.release()

    released = [0]

    def step(n: int) -> None:
        released[0] += n
        for _ in range(n):
            go.release()
            assert done.acquire(timeout=5)

    points = iter(schedule)
    reads = [0]

    def before_read() -> None:
        reads[0] += 1
        step(next(points, 0))

    trimmed: list[object] = []  # what the trim answered or raised, seen by the test, never lost in its thread

    def trim() -> None:
        try:
            trimmed.append(trimming.trim(KEY, (CID,)))
        except Exception as e:  # noqa: BLE001 (kept, then asserted after the join)
            trimmed.append(e)

    trimming, reading = forms(app, monkeypatch, windows_model, removal, before_read)
    trimmer = threading.Thread(target=trim, daemon=True)
    trimmer.start()
    step(next(points))
    got = reader(reading)
    assert reads[0] == opens, "every record the reader opened was stepped through this OS's form"
    assert released[0] == schedule[0] + sum(schedule[1 : 1 + opens]), "every point up to the reads was reached"
    step(2 - released[0])
    trimmer.join(5)
    assert not trimmer.is_alive()
    assert trimmed == [(1, 0)], "the trim deleted the one change and raised nothing"
    assert os.listdir(app_dir / "local" / KEY / "activity") == []
    return got


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_scan_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: Model, schedule: tuple[int, int, int, int]
) -> None:
    listed = 2 - schedule[0]  # the records left when the scan lists the folder, each then read
    got = raced(tmp_path, monkeypatch, windows_model, schedule, lambda t: t.scan(KEY, lambda c: c), listed)
    assert not isinstance(got, Unreadable)
    assert isinstance(got, tuple)
    changes: tuple[object, ...] = got  # pyright: ignore[reportUnknownVariableType] (the reader's answer)
    for c in changes:
        assert isinstance(c, ScannedChange)
        assert not damaged(c), c


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_read_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows_model: Model, schedule: tuple[int, int, int, int]
) -> None:
    """`changes.get`'s read (`TrailFiles.read`): the same order, the pending record before the outcome."""
    got = raced(tmp_path, monkeypatch, windows_model, schedule, lambda t: t.read(KEY, CID), 2)  # both, by name
    assert not isinstance(getattr(got, "pending", None), Unreadable)
    assert not (getattr(got, "pending", None) is None and getattr(got, "outcome", None) is not None), got
