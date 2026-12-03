"""The agent switch's read side: `agents.json` in the app folder (S0232; `design/specs/shared-layer.md` §4.2).

Spec: §4.2 ("Agent access is off by default (the owner's answer, §10 B)"; "It is an app-level file `app/agents.json`
written with `replace_app_file`"; the owner: "Off until switched on (Recommended)"), INV-22 (a safety check fails
closed: whatever cannot be read as the switch turned on is off), INV-17 (a newer format is never taken for ours), and
`app_files.read_app_file` (never through a link, only a regular file). The writer is part 2's (BL-0392). Each "off"
sits beside the one file that is on (EP-29).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_access import AGENTS_FILE, MAX_BYTES, agents_allowed


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "local"
    path.mkdir()
    return path


def allowed(folder: Path) -> bool:
    return agents_allowed(AppFolder.of(folder))


def test_the_file_is_agents_json() -> None:
    assert AGENTS_FILE == "agents.json"


def test_no_file_is_off(folder: Path) -> None:
    assert allowed(folder) is False


def test_the_switch_turned_on_is_on(folder: Path) -> None:
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    assert allowed(folder) is True


@pytest.mark.parametrize(
    "text",
    [
        pytest.param('{"format": 1, "allowed": false}', id="turned off"),
        pytest.param("", id="empty"),
        pytest.param("{not json", id="not JSON"),
        pytest.param("[1]", id="a list"),
        pytest.param('{"allowed": true}', id="no format"),
        pytest.param('{"format": 2, "allowed": true}', id="a newer format"),
        pytest.param('{"format": 0, "allowed": true}', id="format 0"),
        pytest.param('{"format": true, "allowed": true}', id="a boolean format"),
        pytest.param('{"format": "1", "allowed": true}', id="a text format"),
        pytest.param('{"format": 1.0, "allowed": true}', id="a real format"),
        pytest.param('{"format": 1, "allowed": "true"}', id="a text for yes"),
        pytest.param('{"format": 1, "allowed": 1}', id="a number for yes"),
        pytest.param('{"format": 1}', id="no answer"),
        pytest.param('{"format": 1, "allowed": true, "allowed": false}', id="the last of two answers is no"),
        pytest.param('﻿{"format": 1, "allowed": true}', id="a byte order mark"),
    ],
)
def test_anything_but_the_switch_turned_on_is_off(folder: Path, text: str) -> None:
    (folder / AGENTS_FILE).write_text(text, encoding="utf-8")
    assert allowed(folder) is False


def test_an_unknown_extra_field_is_kept_compatible(folder: Path) -> None:
    """An additive field of the same format (a later build's note) does not turn the switch off."""
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true, "changed_at": "x"}')
    assert allowed(folder) is True


def test_a_file_over_the_limit_is_off(folder: Path) -> None:
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}' + " " * MAX_BYTES)
    assert allowed(folder) is False


def test_a_folder_at_the_name_is_off(folder: Path) -> None:
    (folder / AGENTS_FILE).mkdir()
    assert allowed(folder) is False


@pytest.mark.skipif(
    sys.platform == "win32", reason="a symbolic link needs a privilege there (tests/windows_pending.py)"
)
def test_a_link_to_a_switch_turned_on_is_off(folder: Path, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_text('{"format": 1, "allowed": true}')
    (folder / AGENTS_FILE).symlink_to(target)
    assert allowed(folder) is False


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="no mode bits there; root reads everything")
def test_an_unreadable_file_is_off(folder: Path) -> None:
    path = folder / AGENTS_FILE
    path.write_text('{"format": 1, "allowed": true}')
    path.chmod(0)
    try:
        assert allowed(folder) is False
    finally:
        path.chmod(0o600)


def test_an_app_folder_removed_since_the_start_is_off(folder: Path) -> None:
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    app = AppFolder.of(folder)
    (folder / AGENTS_FILE).unlink()
    folder.rmdir()
    folder.mkdir()
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')  # another folder at the same path
    assert agents_allowed(app) is False
