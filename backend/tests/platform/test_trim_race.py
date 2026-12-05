"""A read racing the trim never reads a damaged change (S0244; the verifier's V1, its test adopted; shared-layer §3.2's
stated limit: a read racing the trim sees a change whole, its pending record alone, or nothing).

The trim unlinks the outcome first and the pending record second; a reader that read the outcome before the pending
record could see an outcome alone (damaged: the list would refuse). Each schedule lets the trim's two unlinks happen at
chosen points of the read: before it, between its reads of the two records, or after. Every folder is the test's own
(INV-24).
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
from app.platform.adapters.trail_files import FileCalls, TrailFiles
from app.platform.trail import OutcomeRecord, ScannedChange, Unreadable, damaged
from tests.platform.test_trail import AT, pending
from tests.windows_pending import TRAIL_POSIX

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.skipif(sys.platform == "win32", reason=TRAIL_POSIX)]

KEY = "0123456789abcdef"
CID = "0193a8f0-0000-7abc-8def-000000000001"
SCHEDULES = [s for s in itertools.product(range(3), repeat=4) if sum(s) == 2]
"""How many of the trim's two unlinks run before the read, before the pending record's read, before the outcome's read
and after."""


def raced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schedule: tuple[int, ...], reader: Callable[[TrailFiles], object]
) -> object:
    """One change recorded, then `reader` run while a trim of it unlinks its records at the schedule's points."""
    app_dir = tmp_path / "app"
    app_dir.mkdir(mode=0o700)
    app = AppFolder.of(app_dir)
    t = TrailFiles(app)
    t.write_pending(KEY, pending(change_id=CID, seq=1, workspace=KEY))
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    go, done = threading.Semaphore(0), threading.Semaphore(0)
    real = FileCalls()

    def unlink(name: str, **kw: Any) -> None:
        go.acquire()
        try:
            real.unlink(name, **kw)
        finally:
            done.release()

    released = [0]

    def step(n: int) -> None:
        released[0] += n
        for _ in range(n):
            go.release()
            assert done.acquire(timeout=5)

    trimming = TrailFiles(app, dataclasses.replace(real, unlink=unlink))
    trimmer = threading.Thread(target=trimming.trim, args=(KEY, (CID,)), daemon=True)
    trimmer.start()
    points = iter(schedule)
    step(next(points))
    real_read = tf._read  # pyright: ignore[reportPrivateUsage] (the race needs the read's own steps)

    def read(folder: int, name: str) -> Any:
        step(next(points, 0))
        return real_read(folder, name)

    monkeypatch.setattr(tf, "_read", read)
    got = reader(TrailFiles(app))
    step(2 - released[0])
    trimmer.join(5)
    assert os.listdir(app_dir / "local" / KEY / "activity") == []
    return got


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_scan_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schedule: tuple[int, int, int, int]
) -> None:
    got = raced(tmp_path, monkeypatch, schedule, lambda t: t.scan(KEY, lambda c: c))
    assert not isinstance(got, Unreadable)
    assert isinstance(got, tuple)
    changes: tuple[object, ...] = got  # pyright: ignore[reportUnknownVariableType] (the reader's answer)
    for c in changes:
        assert isinstance(c, ScannedChange)
        assert not damaged(c), c


@pytest.mark.parametrize("schedule", SCHEDULES)
def test_a_read_racing_the_trim_never_reads_an_outcome_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schedule: tuple[int, int, int, int]
) -> None:
    """`changes.get`'s read (`TrailFiles.read`): the same order, the pending record before the outcome."""
    got = raced(tmp_path, monkeypatch, schedule, lambda t: t.read(KEY, CID))
    assert not isinstance(getattr(got, "pending", None), Unreadable)
    assert not (getattr(got, "pending", None) is None and getattr(got, "outcome", None) is not None), got
