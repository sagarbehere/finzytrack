"""The agent switch's read side: `agents.json` in the app folder (S0232; `design/specs/shared-layer.md` §4.2).

Spec: §4.2 ("Agent access is off by default (the owner's answer, §10 B)"; "It is an app-level file `app/agents.json`
written with `replace_app_file`"; the owner: "Off until switched on (Recommended)"), INV-22 (a safety check fails
closed: whatever cannot be read as the switch turned on is off), INV-17 (a newer format is never taken for ours), and
`app_files.read_app_file` (never through a link, only a regular file). The writer (S0248, BL-0392): a failed write
leaves agents off (INV-22: the switch in force is never on unless the file says so). Each "off"
sits beside the one file that is on (EP-29).
"""

from __future__ import annotations

import errno
import json
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_access import AGENTS_FILE, MAX_BYTES, AgentSwitch, agents_allowed
from tests.clock_tick import wait_past_a_tick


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
    wait_past_a_tick()
    folder.mkdir()
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')  # another folder at the same path
    assert agents_allowed(app) is False


# -- the switch's writer (S0248, BL-0392; shared-layer §4.2: "written with `replace_app_file`") -----------------------


def replace_fails(replaced: bool) -> Callable[[AppFolder, str, bytes], None]:
    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if replaced:
            replace_app_file(app, name, data)
        raise ReplaceFailedError(errno.EIO, replaced=replaced)

    return replace


@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
def test_the_switch_is_off_by_default_and_turning_it_on_writes_the_file_then_reads_on(folder: Path) -> None:
    switch = AgentSwitch.load(AppFolder.of(folder))
    assert switch.allowed() is False
    assert not (folder / AGENTS_FILE).exists()  # reading writes nothing
    assert switch.turn(on=True) is True
    assert switch.allowed() is True
    assert json.loads((folder / AGENTS_FILE).read_bytes()) == {"format": 1, "allowed": True}
    if sys.platform != "win32":
        assert (folder / AGENTS_FILE).stat().st_mode & 0o777 == 0o600
    assert allowed(folder) is True  # what the next start reads


@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
def test_turning_it_off_writes_off_and_reads_off(folder: Path) -> None:
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    switch = AgentSwitch.load(AppFolder.of(folder))
    assert switch.allowed() is True
    assert switch.turn(on=False) is True
    assert switch.allowed() is False
    assert json.loads((folder / AGENTS_FILE).read_bytes()) == {"format": 1, "allowed": False}
    assert allowed(folder) is False


@pytest.mark.parametrize("replaced", [False, True], ids=["nothing replaced", "replaced, not synced"])
def test_a_failed_write_to_turn_it_on_leaves_it_off(folder: Path, replaced: bool) -> None:
    switch = AgentSwitch.load(AppFolder.of(folder), replace=replace_fails(replaced))
    assert switch.turn(on=True) is False
    assert switch.allowed() is False


@pytest.mark.parametrize("replaced", [False, True], ids=["nothing replaced", "replaced, not synced"])
def test_a_failed_write_to_turn_it_off_turns_it_off_anyway(folder: Path, replaced: bool) -> None:
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    switch = AgentSwitch.load(AppFolder.of(folder), replace=replace_fails(replaced))
    assert switch.allowed() is True
    assert switch.turn(on=False) is False
    assert switch.allowed() is False


def test_turning_it_on_twice_writes_the_same_switch(folder: Path) -> None:
    switch = AgentSwitch.load(AppFolder.of(folder))
    assert switch.turn(on=True) is True
    assert switch.turn(on=True) is True
    assert switch.allowed() is True
    assert allowed(folder) is True


def test_presses_from_many_threads_end_with_the_file_and_the_memory_agreeing(folder: Path) -> None:
    switch = AgentSwitch.load(AppFolder.of(folder))
    threads = [threading.Thread(target=switch.turn, kwargs={"on": i % 2 == 0}) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert allowed(folder) is switch.allowed()


def test_a_failed_write_while_it_is_on_turns_it_off_too(folder: Path) -> None:
    """Turning on again while on, and the write fails: off, as every failed write (the brief, INV-22)."""
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    switch = AgentSwitch.load(AppFolder.of(folder), replace=replace_fails(replaced=False))
    assert switch.turn(on=True) is False
    assert switch.allowed() is False


def test_agents_are_not_on_while_the_file_is_still_being_written(folder: Path) -> None:
    """On only once the file says so: an agent call during the write is refused."""
    seen: list[bool] = []
    switch: AgentSwitch | None = None

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        assert switch is not None
        seen.append(switch.allowed())
        replace_app_file(app, name, data)

    switch = AgentSwitch.load(AppFolder.of(folder), replace=replace)
    assert switch.turn(on=True) is True
    assert seen == [False]
    assert switch.allowed() is True


def test_turning_off_is_in_force_before_the_file_is_written(folder: Path) -> None:
    """The verifier's V-2 (S0248 round 1): an agent call during the off write is refused already."""
    (folder / AGENTS_FILE).write_text('{"format": 1, "allowed": true}')
    seen: list[bool] = []
    switch: AgentSwitch | None = None

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        assert switch is not None
        seen.append(switch.allowed())
        replace_app_file(app, name, data)

    switch = AgentSwitch.load(AppFolder.of(folder), replace=replace)
    assert switch.allowed() is True
    assert switch.turn(on=False) is True
    assert seen == [False]


def test_s0317_turning_agents_off_tells_the_composition_root_and_turning_on_does_not(folder: Path) -> None:
    """S0317 (security red team RT-4): the switch-off is told (the composition root drops the agents' plans,
    `PlanStore.drop_agent_plans`), even when its write fails (agents are off anyway); turning on tells nothing."""
    told: list[str] = []
    switch = AgentSwitch.load(AppFolder.of(folder), turned_off=lambda: told.append("off"))
    assert switch.turn(on=True) is True
    assert told == []
    assert switch.turn(on=False) is True
    assert told == ["off"]
    failing = AgentSwitch.load(AppFolder.of(folder), replace=replace_fails(False), turned_off=lambda: told.append("x"))
    assert failing.turn(on=False) is False
    assert told == ["off", "x"]
