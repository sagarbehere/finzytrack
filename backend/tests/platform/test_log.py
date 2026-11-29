"""The log file (`app.platform.observability.log`; ARCHITECTURE.md §6A.1; ADR-0039; INV-27).

One JSON object per line at `<app_local_data>/logs/finzytrack.jsonl`, with §6A.1's common fields in a fixed order,
size-based rotation, and a startup check that refuses a log path outside the app-local-data folder or inside the
workspace.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.platform.clock import FrozenClock
from app.platform.observability import (
    EventLog,
    LogContext,
    LogRefusal,
    LogSettings,
    Roots,
    bound_context,
    log_file,
    new_session_id,
    valid_session_id,
)
from app.platform.observability.events import ENGINE_CLOSED, ENGINE_READY

AT = datetime(2026, 4, 1, 4, 30, 1, 234567, tzinfo=UTC)


def make(app: Path, settings: LogSettings | None = None) -> tuple[EventLog, Path]:
    path = log_file(app, None)
    assert isinstance(path, Path), path
    log = EventLog(
        path,
        context=LogContext(session_id="0f3c2a1b-session", app_version="0.4.0.dev0"),
        clock=FrozenClock(AT),
        roots=Roots(app, app.parent / "cache"),
        settings=settings or LogSettings(),
    )
    return log, path


@pytest.fixture
def app(tmp_path: Path) -> Path:
    out = tmp_path / "local"
    out.mkdir()
    return out


def test_the_log_is_one_json_line_per_event_with_the_common_fields_first(app: Path) -> None:
    log, path = make(app)
    log(ENGINE_READY, pid=4242, protocol=1, engine_version="0.4.0.dev0", beancount_version="3.2.0")
    with bound_context(correlation_id="req-1", ws="ws-1"):
        log(ENGINE_CLOSED)
    log.close()
    assert path == app / "logs" / "finzytrack.jsonl"
    ready, closed = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    assert list(ready.items()) == [
        ("ts", "2026-04-01T04:30:01.234Z"),
        ("level", "info"),
        ("event", "engine.ready"),
        ("session_id", "0f3c2a1b-session"),
        ("source", "backend"),
        ("feature", "platform"),
        ("app_version", "0.4.0.dev0"),
        ("pid", 4242),
        ("protocol", 1),
        ("engine_version", "0.4.0.dev0"),
        ("beancount_version", "3.2.0"),
    ]
    assert list(closed)[:6] == ["ts", "level", "event", "session_id", "correlation_id", "ws"]


def test_the_timestamp_is_utc_with_milliseconds_whatever_the_clocks_zone(app: Path) -> None:
    path = log_file(app, None)
    assert isinstance(path, Path)
    log = EventLog(
        path,
        context=LogContext(session_id="0f3c2a1b-session", app_version="v"),
        clock=FrozenClock(datetime(2026, 3, 31, 21, 30, 1, 5000, tzinfo=timezone(timedelta(hours=-7)))),
        roots=Roots(app, app),
    )
    log(ENGINE_CLOSED)
    log.close()
    assert json.loads(path.read_text())["ts"] == "2026-04-01T04:30:01.005Z"


def test_a_line_never_spans_two(app: Path) -> None:
    log, path = make(app)
    log(ENGINE_READY, engine_version="a\nb")
    log.close()
    assert len(path.read_text().splitlines()) == 1


def test_the_log_rotates_by_size_and_keeps_the_configured_number_of_files(app: Path) -> None:
    log, path = make(app, LogSettings(max_bytes=600, backups=2))
    for _ in range(60):
        log(ENGINE_CLOSED)
    log.close()
    files = sorted(p.name for p in path.parent.iterdir())
    assert files == ["finzytrack.jsonl", "finzytrack.jsonl.1", "finzytrack.jsonl.2"]
    for p in path.parent.iterdir():
        assert p.stat().st_size <= 600
        assert all(json.loads(line)["event"] == "engine.closed" for line in p.read_text().splitlines())


def test_the_rotation_defaults_are_10_mb_times_5() -> None:
    assert LogSettings() == LogSettings(max_bytes=10 * 1024 * 1024, backups=5)


def test_the_log_folder_is_created_inside_the_app_local_data_folder(app: Path) -> None:
    path = log_file(app, None)
    assert path == app / "logs" / "finzytrack.jsonl"
    assert (app / "logs").is_dir()


def test_a_logs_folder_that_leads_outside_the_app_local_data_folder_is_refused(tmp_path: Path, app: Path) -> None:
    outside = tmp_path / "synced"
    outside.mkdir()
    (app / "logs").symlink_to(outside, target_is_directory=True)
    out = log_file(app, None)
    assert isinstance(out, LogRefusal)
    assert "outside" in out.reason
    assert list(outside.iterdir()) == []


def test_a_log_file_that_links_outside_is_refused(tmp_path: Path, app: Path) -> None:
    (app / "logs").mkdir()
    target = tmp_path / "elsewhere.jsonl"
    target.write_text("")
    (app / "logs" / "finzytrack.jsonl").symlink_to(target)
    assert isinstance(log_file(app, None), LogRefusal)


def test_a_log_file_inside_the_workspace_is_refused(tmp_path: Path) -> None:
    """INV-27: the log is never inside a workspace folder (here the app folder was placed in it)."""
    ws = tmp_path / "ws"
    app = ws / "app-data"
    app.mkdir(parents=True)
    out = log_file(app, ws)
    assert isinstance(out, LogRefusal)
    assert "workspace" in out.reason


def test_a_log_folder_that_cannot_be_made_is_refused(app: Path) -> None:
    (app / "logs").write_text("a file, not a folder")
    assert isinstance(log_file(app, None), LogRefusal)


def test_a_sibling_workspace_is_fine(tmp_path: Path, app: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    assert log_file(app, ws) == app / "logs" / "finzytrack.jsonl"


NO_MODES = "POSIX mode bits, as a normal user"


def test_a_workspace_folder_that_is_not_there_cannot_hold_the_log(tmp_path: Path, app: Path) -> None:
    """S0173 (L10-13): a missing workspace is a boot state, not a start failure; a folder that is not there holds no
    log, so the start goes on, and nothing is created at the workspace's path."""
    ws = tmp_path / "moved" / "ws"
    assert log_file(app, ws) == app / "logs" / "finzytrack.jsonl"
    assert not (tmp_path / "moved").exists()


def test_a_missing_workspace_path_under_the_app_folder_is_still_judged_by_the_log_path(tmp_path: Path) -> None:
    """The guard still refuses a log inside a workspace that exists, also when its path was named through a missing
    leaf that resolves nowhere (only a path that is not there is passed over)."""
    ws = tmp_path / "ws"
    app = ws / "app-data"
    app.mkdir(parents=True)
    assert isinstance(log_file(app, ws), LogRefusal)
    assert log_file(app, ws / "not-there") == app.resolve() / "logs" / "finzytrack.jsonl"


def test_a_workspace_folder_that_cannot_be_examined_still_refuses(tmp_path: Path, app: Path) -> None:
    """Only "not there" is passed over; any other error judging the workspace refuses the start (fail closed)."""
    if sys.platform == "win32" or os.geteuid() == 0:
        raise pytest.skip.Exception(NO_MODES)
    locked = tmp_path / "locked"
    (locked / "ws").mkdir(parents=True)
    locked.chmod(0)
    try:
        assert isinstance(log_file(app, locked / "ws"), LogRefusal)
    finally:
        locked.chmod(0o700)


def test_session_ids() -> None:
    first, second = new_session_id(), new_session_id()
    assert first != second
    assert valid_session_id(first)
    assert re.fullmatch(r"[0-9a-f]{32}", first)
    for good in ("0f3c2a1b", "A1B2-C3D4-e5f6", "x" * 64):
        assert valid_session_id(good), good
    for bad in ("", "short", "x" * 65, "has space1", "a:b:c:d:e", "näive-id1", "abc/def/gh", "line\nbreak1"):
        assert not valid_session_id(bad), bad


# -- S0039 verifier round 1: the startup check judges folders by identity, and decides before it creates ---------


def case_insensitive(folder: Path) -> bool:
    probe = folder / "CaseProbe"
    probe.mkdir()
    try:
        return (folder / "caseprobe").exists()
    finally:
        probe.rmdir()


def test_a_workspace_named_in_another_case_is_still_the_workspace(tmp_path: Path) -> None:
    """F1: on a case-insensitive file system (APFS, NTFS) `LEDGER` and `Ledger` are one folder."""
    if not case_insensitive(tmp_path):
        pytest.skip("this file system tells the two names apart, so they are two folders")
    ws = tmp_path / "Ledger"
    app = ws / "appdata"
    app.mkdir(parents=True)
    assert isinstance(log_file(app, tmp_path / "LEDGER"), LogRefusal)


def test_a_workspace_reached_through_a_link_is_still_the_workspace(tmp_path: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    link = tmp_path / "ws-link"
    link.symlink_to(app, target_is_directory=True)
    assert isinstance(log_file(app, link), LogRefusal)


def test_a_logs_link_into_the_workspace_is_refused(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    app = tmp_path / "app"
    app.mkdir()
    (app / "logs").symlink_to(ws, target_is_directory=True)
    assert isinstance(log_file(app, ws), LogRefusal)
    assert list(ws.iterdir()) == []


def test_an_app_folder_named_in_another_case_is_still_inside(tmp_path: Path) -> None:
    """The outside check is by identity too: a `logs` link to the app folder's own subfolder, named in another case,
    is inside (refusing it would be safe, but the rule is about where the file is, not how it is spelled)."""
    if not case_insensitive(tmp_path):
        pytest.skip("this file system tells the two names apart")
    app = tmp_path / "App"
    (app / "real-logs").mkdir(parents=True)
    (app / "logs").symlink_to(tmp_path / "APP" / "real-logs", target_is_directory=True)
    assert log_file(app, None) == app.resolve() / "logs" / "finzytrack.jsonl"


def test_a_refused_start_creates_nothing(tmp_path: Path) -> None:
    """F2: refused because the app folder lies inside the workspace; no `logs` folder is left in the workspace."""
    ws = tmp_path / "ws"
    app = ws / "appdata"
    app.mkdir(parents=True)
    assert isinstance(log_file(app, ws), LogRefusal)
    assert not (app / "logs").exists()
