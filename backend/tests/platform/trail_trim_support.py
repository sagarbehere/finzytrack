"""Helpers shared by test modules, moved out of `tests.platform.test_trail_trim` (S1063: a test module never imports
another; `scripts/tests/test_test_imports.py`)."""

from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles, marker_name, outcome_name, pending_name
from app.platform.trail import (
    OutcomeRecord,
    TrailUnavailableError,
    Unreadable,
)
from tests.platform.trail_faults import trail_logged
from tests.platform.trail_support import AT, pending

KEY = "0123456789abcdef"


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def recorded(app: AppFolder, *ns: int, outcome: bool = True, marker: bool = False) -> TrailFiles:
    trail = TrailFiles(app)
    for n in ns:
        trail.write_pending(KEY, pending(change_id=cid(n), seq=n))
        if outcome:
            trail.write_outcome(KEY, OutcomeRecord(cid(n), AT, "applied", None))
        if marker:
            (activity(app) / marker_name(cid(n))).write_bytes(b"")
    return trail


def names(app: AppFolder) -> set[str]:
    return set(os.listdir(activity(app)))


def outcomes_and_markers_go_then_the_folder_is_synced_then_the_pending_records(app: AppFolder) -> None:
    """F-B: two removals in one folder are ordered on disk only by a sync between them; without it a power loss
    could keep an outcome whose pending record is gone (damaged: the list refuses)."""
    recorded(app, 1, 2, marker=True)
    trail, calls = trail_logged(app)
    trail.trim(KEY, (cid(1), cid(2)))
    log = [c for c in calls if c.startswith(("remove", "sync"))]
    first = {f"remove {outcome_name(cid(n))}" for n in (1, 2)} | {f"remove {marker_name(cid(n))}" for n in (1, 2)}
    assert set(log[:4]) == first
    assert log[4] == "sync activity"
    assert set(log[5:7]) == {f"remove {pending_name(cid(1))}", f"remove {pending_name(cid(2))}"}
    assert log[7:] == ["sync activity"]


FAILS = [
    pytest.param(f"remove {outcome_name(cid(2))}", id="an outcome's removal"),
    pytest.param(f"remove {marker_name(cid(1))}", id="a marker's removal"),
    pytest.param("sync activity", id="the sync between"),
]
"""The calls `a_failure_before_the_pending_records_go_deletes_no_pending_record` fails, one per test."""


def a_failure_before_the_pending_records_go_deletes_no_pending_record(app: AppFolder, fail: str) -> None:
    recorded(app, 1, 2, marker=True)

    def no_space(step: str) -> None:
        if step == fail:
            raise OSError(errno.ENOSPC, "no space")

    trail, calls = trail_logged(app, before=no_space)
    with pytest.raises(TrailUnavailableError) as raised:
        trail.trim(KEY, (cid(1), cid(2)))
    assert raised.value.errno_name == "ENOSPC"
    assert fail in calls
    assert {pending_name(cid(1)), pending_name(cid(2))} <= names(app)
    assert not {f"remove {pending_name(cid(1))}", f"remove {pending_name(cid(2))}"} & set(calls)


class Crash(BaseException):
    """A stop at a chosen call (a power loss's software side)."""


def a_stop_while_the_pending_records_go_leaves_pending_records_alone_never_an_outcome(app: AppFolder) -> None:
    trail = recorded(app, 1, 2)

    def stop(step: str) -> None:
        if step == f"remove {pending_name(cid(2))}":
            raise Crash

    stopping, calls = trail_logged(app, before=stop)
    with pytest.raises(Crash):
        stopping.trim(KEY, (cid(1), cid(2)))
    assert f"remove {pending_name(cid(2))}" in calls
    got = trail.scan(KEY, lambda c: c)
    assert not isinstance(got, Unreadable)
    seen = {c.change_id: (c.pending, c.outcome) for c in got}
    assert set(seen) <= {cid(1), cid(2)}
    for p, o in seen.values():
        assert o is None  # never an outcome alone or beside a removed pending record
        assert p is not None


def with_nothing_to_delete_the_trim_writes_nothing(app: AppFolder) -> None:
    recorded(app, 1)
    trail, calls = trail_logged(app)
    assert trail.trim(KEY, ()) == (0, 0)
    assert "list activity" in calls  # the trim ran to its listing
    assert not [c for c in calls if c.startswith(("make", "create", "write", "link", "rename", "remove", "sync"))]


def a_listing_that_fails_refuses_and_deletes_nothing(app: AppFolder) -> None:
    recorded(app, 1)

    def listing_fails(step: str) -> None:
        if step == "list activity":
            raise OSError(errno.EIO, "io")

    trail, calls = trail_logged(app, before=listing_fails)
    with pytest.raises(TrailUnavailableError):
        trail.trim(KEY, (cid(1),))
    assert "list activity" in calls
    assert names(app) == {pending_name(cid(1)), outcome_name(cid(1))}
