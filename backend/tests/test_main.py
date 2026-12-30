"""The main sidecar entry (ARCHITECTURE.md §5, the shell interface): CLI args, loopback bind, `FT_READY` handshake,
the API served by uvicorn (S0048, BL-0105) and the stop path that always closes the engine (failure-modes M7).

The acceptance harness (S0030) starts this process with `--port 0` and data dirs inside its temp root, and reads
the port from the handshake line only. `--frozen-clock` is the test-only way to freeze the backend's clock.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import errno
import http.client
import json
import os
import queue
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast, override

import pytest
from fastapi import APIRouter, FastAPI

from app import main
from app.api import ApiContainer, create_app
from app.api.callers import TOKEN_HEADER, Callers
from app.api.envelope import Envelope
from app.api.health import health_router
from app.api.routes import declare
from app.boot.core import AppConfigInvalid, app_phase
from app.domain.dates import civil_date
from app.main import REGISTRY
from app.mcp.bridge import KEY_ENV, post_signed
from app.mcp.signing import (
    CHALLENGE_HEADER,
    PROOF_HEADER,
    call_headers,
    check_proof,
    hello_headers,
    new_nonce,
    open_answer,
)
from app.mirror.files import MirrorInfo, mirror_dir, pin
from app.mirror.reader import Reader
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.clock import SystemClock
from app.platform.adapters.engine_client import (
    EngineClient,
    EngineCommand,
    bytecode_build_dir,
    packaged_engine_site,
    venv_python,
    venv_site,
)
from app.platform.adapters.instance_lock import AlreadyRunning, take_instance_lock
from app.platform.agent_keys import AgentKeys, Created
from app.platform.clock import FrozenClock
from app.platform.engine_jobs.recovery import Report, blocking_for
from app.platform.engine_jobs.scheduler import Done, EngineJobs, JobTicket
from app.platform.observability import Event, EventLog, EventSink
from app.workspaces.access import NotOpen, Unknown
from tests.api.support import Counted, FakeContainer, FixedAccess, hand_routes_of
from tests.mirror.support import make_mirror
from tests.platform.instance_lock_support import HELD, Holder, end_on_windows
from tests.tree_state import tree_state
from tests.windows_pending import (
    CASE_FOLDED_ARGUMENTS,
    NO_DESCRIPTOR_LIMIT,
    NO_MODE_BITS,
    NO_SIGTERM,
    POSIX_SUPERVISION,
    SHELL_STAND_IN,
)

# BL-0309: its children need a group kill or `ps` (tests/process_control.py).
pytestmark = pytest.mark.needs_process_control


def lock_held(path: Path) -> bool:
    """Whether another process holds this `flock` (POSIX; a fresh open file description, never blocking)."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(POSIX_SUPERVISION)
    import fcntl  # POSIX only: the tests that call it skip elsewhere

    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def no_log(event: Event, /, **fields: object) -> None:
    """An `EventSink` that drops every event."""


@pytest.fixture
def dirs(tmp_path: Path) -> tuple[Path, Path]:
    data, cache = tmp_path / "local", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    return data, cache


VERSION = "9.9.9-test"


def _wire(args: main.Args, log: EventSink, version: str) -> main.UserContainer:
    """`main.build_user_container` with the app folder as the start makes it (S0102: with its identity)."""
    return main.build_user_container(args, AppFolder.of(args.app_local_data), log, version)


def _engine_command(args: main.Args, version: str) -> EngineCommand:
    return main.engine_command(args, AppFolder.of(args.app_local_data), version)


TOKEN_VAR = "FT_SHELL_TOKEN"  # noqa: S105 (a variable name; S0194: the shell's token, in the environment)
TOKEN = "test-shell-token-" + "1" * 24


def argv(data: Path, cache: Path, *extra: str) -> list[str]:
    return ["--app-local-data", str(data), "--app-cache", str(cache), "--shell-token-env", TOKEN_VAR, *extra]


def test_args_default_to_port_0_and_the_system_clock(dirs: tuple[Path, Path]) -> None:
    args = main.parse_args(argv(*dirs))
    assert args.port == 0
    assert args.workspace is None
    assert isinstance(_wire(args, no_log, VERSION).clock, SystemClock)


def test_frozen_clock_arg_wires_a_frozen_clock(dirs: tuple[Path, Path]) -> None:
    args = main.parse_args(argv(*dirs, "--frozen-clock", "2026-03-31T21:30:00-07:00"))
    clock = _wire(args, no_log, VERSION).clock
    assert isinstance(clock, FrozenClock)
    assert clock.now() == datetime(2026, 4, 1, 4, 30, tzinfo=UTC)
    assert clock.now().utcoffset() == timedelta(hours=-7)
    assert clock.now().tzinfo == timezone(timedelta(hours=-7))


@pytest.mark.parametrize(
    "extra",
    [
        ("--frozen-clock", "2026-03-31T21:30:00"),  # no offset: not an instant
        ("--frozen-clock", "yesterday"),
        ("--port", "-1"),
        ("--port", "65536"),
        ("--port", "http"),
    ],
)
def test_bad_args_are_refused(dirs: tuple[Path, Path], extra: tuple[str, str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main.parse_args(argv(*dirs, *extra))
    assert exc.value.code == 2


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("http://127.0.0.1:51234", "http://127.0.0.1:51234"),
        ("http://127.0.0.1:51234/", "http://127.0.0.1:51234"),
        ("http://localhost:5173", "http://localhost:5173"),
        ("https://[::1]:8443", "https://[::1]:8443"),
        ("http://127.0.0.1", "http://127.0.0.1"),
        ("http://127.0.0.1:65535", "http://127.0.0.1:65535"),
    ],
)
def test_the_ui_origin_is_a_loopback_origin_kept_without_its_slash(
    dirs: tuple[Path, Path], given: str, kept: str
) -> None:
    """S0253 (BL-0411; shared-layer §2.4 item 4): the origin the change links are made under, told at start."""
    assert main.parse_args(argv(*dirs, "--ui-origin", given)).ui_origin == kept


def test_without_a_ui_origin_there_is_none(dirs: tuple[Path, Path]) -> None:
    assert main.parse_args(argv(*dirs)).ui_origin is None


@pytest.mark.parametrize(
    "bad",
    [
        "http://example.com:51234",  # not this machine
        "http://127.0.0.2:51234",
        "http://127.0.0.1.example.com",
        "http://user@127.0.0.1:51234",  # user info
        "http://127.0.0.1:51234/app",  # a path
        "http://127.0.0.1:51234//",
        "http://127.0.0.1:51234?x=1",  # a query
        "http://127.0.0.1:51234#top",  # a fragment
        "HTTP://127.0.0.1:51234",  # upper case
        "http://LOCALHOST:51234",
        "ftp://127.0.0.1:51234",
        "javascript:alert(1)",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
        "http://127.0.0.1:051234",
        "http://127.0.0.1:",
        "127.0.0.1:51234",
        " http://127.0.0.1:51234",
        "http://127.0.0.1:51234\n",
        "",
    ],
)
def test_a_ui_origin_that_is_not_a_loopback_origin_is_refused(dirs: tuple[Path, Path], bad: str) -> None:
    """@regression-guard: passes on 1facfe4f, where `--ui-origin` is an unknown argument and refused alike; it pins the
    shapes the origin's check refuses (S0253): a link an agent hands the user never leaves this machine."""
    with pytest.raises(SystemExit) as exc:
        main.parse_args(argv(*dirs, "--ui-origin", bad))
    assert exc.value.code == 2


def test_the_ui_origin_reaches_the_apply(dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []
    real = main.WorkspaceApplies

    def applies(*a: Any, **kw: Any) -> Any:
        seen.append(kw.get("ui_origin"))
        return real(*a, **kw)

    monkeypatch.setattr(main, "WorkspaceApplies", applies)
    _wire(main.parse_args(argv(*dirs, "--ui-origin", "http://127.0.0.1:51234")), no_log, VERSION)
    assert seen == ["http://127.0.0.1:51234"]


def test_missing_or_non_folder_roots_are_refused(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    a_file = tmp_path / "file"
    a_file.write_text("x")
    for data, cache in ((dirs[0], a_file), (Path("relative"), dirs[1])):  # S0100: a missing app folder is made at start
        with pytest.raises(SystemExit):
            main.parse_args(argv(data, cache))
    with pytest.raises(SystemExit):
        main.parse_args(["--app-cache", str(dirs[1])])  # --app-local-data is required


def test_a_workspace_that_is_not_there_is_accepted_made_absolute_and_not_created(
    tmp_path: Path, dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0173 (L10-13): a missing workspace folder is a boot state (`LEDGER_UNAVAILABLE`), not a start
    failure; the path is taken as given, made absolute against the working folder, and nothing is created."""
    missing = tmp_path / "moved" / "Personal"
    assert main.parse_args(argv(*dirs, "--workspace", str(missing))).workspace == missing
    monkeypatch.chdir(tmp_path)
    assert main.parse_args(argv(*dirs, "--workspace", "rel/Books")).workspace == tmp_path / "rel" / "Books"
    assert not (tmp_path / "moved").exists()
    assert not (tmp_path / "rel").exists()


def test_a_workspace_inside_the_apps_own_folders_is_refused_before_any_effect(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0173 round 1 (F4): `--workspace` naming a path inside the app-local-data or app-cache folder (or one of them)
    is refused at parse, before the start makes the log folder there; nothing is created at that path."""
    data, cache = dirs
    for workspace in (data / "logs", data, data / "a" / "b", cache / "workspaces" / "x", cache):
        with pytest.raises(SystemExit) as exc:
            main.parse_args(argv(*dirs, "--workspace", str(workspace)))
        assert exc.value.code == 2
    assert sorted(p.name for p in data.iterdir()) == []
    assert sorted(p.name for p in cache.iterdir()) == []
    if sys.platform != "win32":  # round 2 (R2-F3): a link into the app folder is followed (symlinks: a privilege there)
        link = tmp_path / "to-data"
        link.symlink_to(data, target_is_directory=True)
        with pytest.raises(SystemExit):
            main.parse_args(argv(*dirs, "--workspace", str(link / "ws")))
        assert sorted(p.name for p in data.iterdir()) == []
    beside = tmp_path / "local-books"  # a sibling whose name starts with the app folder's is not inside it
    assert main.parse_args(argv(*dirs, "--workspace", str(beside))).workspace == beside


@pytest.mark.cap("CAP-SHELL-OPEN")
def test_a_workspace_that_contains_the_apps_own_folders_is_refused_before_any_effect(tmp_path: Path) -> None:
    """S0176 (BL-0330; owner, 2026-11-29: "Refuse it (Recommended)"): a workspace folder that holds the app-local-data
    or the app-cache folder somewhere below it (the whole home folder chosen as a workspace) is refused at parse,
    before anything happens: the app folder is not made, nothing anywhere is created or changed."""
    home = tmp_path / "home"
    data = home / "Library" / "Application Support" / "com.example.app"  # not made yet: the start would make it
    cache = home / "Library" / "Caches" / "com.example.app"
    cache.mkdir(parents=True)
    (home / "Books").mkdir()
    refused = [home, home / "Library", data.parent, cache.parent, tmp_path, Path(tmp_path.anchor)]
    if sys.platform != "win32":  # a link to the home folder is followed (symlinks: a privilege on Windows)
        link = tmp_path / "to-home"
        link.symlink_to(home, target_is_directory=True)
        refused.append(link)
    before = tree_state(tmp_path)
    for workspace in refused:
        with pytest.raises(SystemExit) as exc:
            main.main(argv(data, cache, "--workspace", str(workspace)))
        assert exc.value.code == 2, workspace
    assert tree_state(tmp_path) == before
    assert not data.exists()
    for beside in (home / "Books", home / "Library" / "Caches" / "com.example.app-books", tmp_path / "home-books"):
        assert main.parse_args(argv(data, cache, "--workspace", str(beside))).workspace == beside


ALREADY_RUNNING_LINE = "app.main: refused: Finzytrack is already running.\n"


@pytest.mark.cap("CAP-SHELL-OPEN")
@pytest.mark.parametrize("used", [True, False], ids=["used", "fresh"])
def test_a_sidecar_whose_app_folder_is_held_exits_at_once_and_changes_nothing(
    dirs: tuple[Path, Path], *, used: bool
) -> None:
    """S0176 (BL-0100; ADR-0062 decision 3): while another process holds the app-instance lock, a sidecar on the same
    app folder exits with code 2 and "Finzytrack is already running." before its handshake, and touches nothing: no
    log line, no file, no folder, in the app folder or the cache folder. A used app folder (a log and an engine lock
    from an earlier session) and a fresh one (only the holder's lock: a log opened before the lock would make its
    folder and file here, though it writes no line)."""
    data, cache = dirs
    if used:
        (data / "logs").mkdir()
        (data / "logs" / "finzytrack.jsonl").write_text('{"event":"earlier"}\n', encoding="utf-8")
        (data / "locks").mkdir()
        (data / "locks" / "engine.lock").write_bytes(b"")
    holder = Holder(data)
    try:
        assert holder.said == "held"
        before = tree_state(data, held=HELD), tree_state(cache)
        done = subprocess.run(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
            [sys.executable, "-m", "app.main", *argv(data, cache), "--port", "0"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=DEADLINE,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
            check=False,
        )
        assert (done.returncode, done.stdout, done.stderr) == (2, "", ALREADY_RUNNING_LINE)
        assert (tree_state(data, held=HELD), tree_state(cache)) == before
    finally:
        holder.kill()


@pytest.mark.cap("CAP-SHELL-OPEN")
def test_a_second_sidecar_on_one_app_folder_exits_with_the_reason_and_the_first_serves_on(
    dirs: tuple[Path, Path],
) -> None:
    """S0176 (BL-0100): two real sidecars on one app folder: the second exits 2 with the reason and writes nothing
    to the first's log; the first still answers. Once the first has stopped, the next start runs."""
    first = Sidecar(dirs, "--session-id", "first-instance-0001")
    try:
        port = first.handshake()
        second = Sidecar(dirs, "--session-id", "second-instance-0002")
        assert second.proc.wait(DEADLINE) == 2
        assert second.stderr_after_exit() == ALREADY_RUNNING_LINE
        assert second.proc.stdout is not None
        assert second.proc.stdout.read() == ""
        assert health_status(port) == 200
        assert {e.get("session_id") for e in first.events()} == {"first-instance-0001"}
    finally:
        first.stop()
    third = Sidecar(dirs)
    try:
        assert health_status(third.handshake()) == 200
    finally:
        third.stop()


@pytest.mark.cap("CAP-SHELL-OPEN")
@pytest.mark.skipif(sys.platform == "win32", reason=POSIX_SUPERVISION)  # a folder link: a privilege on Windows
def test_the_instance_lock_is_held_until_the_process_ends(
    tmp_path: Path, dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0176 (BL-0100; ADR-0062: "holds it for its life"): `main` never lets go of the lock, also when it returns, so a
    process whose exit is held after `main` (work on a worker thread, a disk that does not answer) still holds it.
    Here a start that stops after taking it (its log folder leads outside the app folder) returns 2, and the lock is
    still held in this process."""
    data, cache = dirs
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (data / "logs").symlink_to(elsewhere, target_is_directory=True)
    monkeypatch.setenv(TOKEN_VAR, TOKEN)
    assert main.main(argv(data, cache)) == 2
    assert isinstance(take_instance_lock(AppFolder.of(data)), AlreadyRunning)


@pytest.mark.cap("CAP-SHELL-OPEN")
def test_a_killed_sidecar_does_not_block_the_next_start_on_its_app_folder(dirs: tuple[Path, Path]) -> None:
    """S0176 (BL-0100; ADR-0062: "the OS releases it when the process ends, a crash included"): a sidecar ended by
    SIGKILL (on Windows TerminateProcess) runs none of its own cleanup; the next sidecar on its app folder starts."""
    first = Sidecar(dirs)
    first.handshake()
    for pid in serving_pids(first.proc.pid) - {first.proc.pid}:  # S0293: the venv launcher's child on Windows
        end_on_windows(pid)()  # the process that serves, ended at once and waited for by its own handle
    first.proc.kill()
    first.proc.wait(DEADLINE)
    second = Sidecar(dirs)
    try:
        assert health_status(second.handshake()) == 200
    finally:
        second.stop()


def test_the_handshake_line_is_ft_ready_with_port_and_version() -> None:
    line = main.handshake_line(51234, "0.4.0.dev0")
    assert line.startswith("FT_READY ")
    assert "\n" not in line
    assert json.loads(line.removeprefix("FT_READY ")) == {"port": 51234, "version": "0.4.0.dev0"}


def test_the_server_binds_loopback_only_on_an_os_assigned_port_and_listens_before_the_handshake() -> None:
    sock = main.bind(0)
    try:
        host, port = main.bound_address(sock)
        assert host == "127.0.0.1"
        assert 0 < port <= 65535
        # Listening already: a client that connects right after `FT_READY`, before uvicorn's loop runs, is queued,
        # never refused (S0048).
        socket.create_connection((host, port), timeout=10).close()
    finally:
        sock.close()


def get(port: int, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, object]]:
    """One request to the sidecar under test, on its own loopback port (http.client sends `Host: 127.0.0.1:<port>`),
    with the shell token unless `headers` are given; the status and the JSON body."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path, headers={TOKEN_HEADER: TOKEN} if headers is None else headers)
        response = conn.getresponse()
        return response.status, cast("dict[str, object]", json.loads(response.read()))
    finally:
        conn.close()


def test_the_process_prints_the_handshake_and_serves_health(dirs: tuple[Path, Path]) -> None:
    """BL-0105: the sidecar serves `app.api.create_app`; `/health` answers in the envelope with the handshake's
    version and a fresh uuid7 request id per request (the composition root's `Ids`)."""
    proc = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
        [sys.executable, "-m", "app.main", *argv(*dirs), "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        assert line.startswith("FT_READY "), line
        handshake = json.loads(line.removeprefix("FT_READY "))
        port = handshake["port"]
        assert port != 0
        ids: list[str] = []
        for _ in range(2):
            status, answer = get(port, "/health")
            assert status == 200, answer
            data = cast("dict[str, object]", answer["data"])
            assert (data["status"], data["version"]) == ("ok", handshake["version"])
            assert set(cast("dict[str, object]", data["engine"])) == {"state", "stop", "exit_code", "signal"}
            meta = cast("dict[str, object]", answer["meta"])
            assert meta["workspace_id"] is None
            request_id = meta["request_id"]
            assert isinstance(request_id, str)
            assert uuid.UUID(request_id).version == 7
            ids.append(request_id)
        assert ids[0] != ids[1]
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_an_unknown_route_is_route_not_found_in_the_envelope_from_the_real_server(dirs: tuple[Path, Path]) -> None:
    sidecar = Sidecar(dirs)
    try:
        port = sidecar.handshake()
        status, answer = get(port, "/api/nothing-here")
        assert status == 404
        error = cast("dict[str, object]", answer["error"])
        assert error["code"] == "ROUTE_NOT_FOUND"
        # A workspace path no route matches is never gated (precedence: ROUTE_NOT_FOUND first, ARCHITECTURE §4.2).
        status, answer = get(port, "/api/w/demo/no-such-route")
        assert status == 404
        assert cast("dict[str, object]", answer["error"])["code"] == "ROUTE_NOT_FOUND"
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        (False, TOKEN),  # no --shell-token-env
        (True, None),  # the variable is not set
        (True, ""),
        (True, "A" * 31),  # too short
        (True, "A" * 129),  # too long
        (True, "A" * 40 + "+/="),  # not URL-safe
    ],
    ids=["no-flag", "unset", "empty", "short", "long", "other-characters"],
)
def test_S0194_the_start_refuses_without_a_valid_shell_token_and_writes_nothing(
    tmp_path: Path, flag: bool, value: str | None
) -> None:
    """S0194 (BL-0115; ADR-0040 amendment of 2026-11-30): a sidecar with no valid token would refuse every request, so
    it does not start: exit 2 before the handshake, one `app.main: refused:` line that never echoes the value, and no
    file or folder made (the app folder is not even created)."""
    data, cache = tmp_path / "local", tmp_path / "cache"
    cache.mkdir()
    args = argv(data, cache) if flag else ["--app-local-data", str(data), "--app-cache", str(cache)]
    env = {k: v for k, v in os.environ.items() if k != TOKEN_VAR}
    if value is not None:
        env[TOKEN_VAR] = value
    before = tree_state(tmp_path)
    done = subprocess.run(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
        [sys.executable, "-m", "app.main", *args, "--port", "0"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=DEADLINE,
        env={**env, "PYTHONDONTWRITEBYTECODE": "1"},
        check=False,
    )
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr.startswith("app.main: refused: "), done.stderr
    assert done.stderr.count("\n") == 1, done.stderr
    assert "shell token" in done.stderr
    if value:
        assert value not in done.stderr
    assert tree_state(tmp_path) == before


def test_S0194_the_token_is_taken_from_the_environment_and_removed_from_it() -> None:
    """No child of the sidecar inherits the token (the engine's environment also drops `FT_*`)."""
    environ = {TOKEN_VAR: TOKEN, "OTHER": "kept"}
    assert main.take_shell_token(TOKEN_VAR, environ) == TOKEN
    assert environ == {"OTHER": "kept"}
    assert main.take_shell_token(None, {TOKEN_VAR: TOKEN}) is None
    assert main.take_shell_token(TOKEN_VAR, {}) is None
    assert main.take_shell_token(TOKEN_VAR, {TOKEN_VAR: "short"}) is None


class _StopAfterToken(Exception):
    """Raised by the step right after the token is taken, so `main` ends there in process."""


@pytest.mark.parametrize("name", [TOKEN_VAR, "SIDECAR_SECRET_FOR_TEST"])
def test_S0194_main_removes_the_token_variable_from_its_own_environment(
    dirs: tuple[Path, Path], name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier round 1 F2: `main` itself takes the token out of `os.environ` (not out of a copy), whatever the
    variable is called: the engine's environment drops `FT_*`, but a name the shell chose otherwise would reach every
    child. In process, stopped at the step after the token (the version lookup)."""
    monkeypatch.setenv(name, TOKEN)

    def stop(_: str) -> str:
        raise _StopAfterToken

    monkeypatch.setattr(main, "version", stop)
    args = ["--app-local-data", str(dirs[0]), "--app-cache", str(dirs[1]), "--shell-token-env", name]
    with pytest.raises(_StopAfterToken):
        main.main(args)
    assert name not in os.environ


_MIB = 1024 * 1024


def _refused_then_cut_off(port: int, request: bytes, chunked: bool) -> tuple[bytes, int]:
    """Sends `request`'s headers, reads the whole answer, then keeps sending its body, 1 MiB at a time, up to 64 MiB;
    the answer and how many MiB the server took before it closed the connection (64: it drained them all). No timing:
    the server either closes or reads on (uvicorn's keep-alive timer restarts with every byte that arrives)."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as conn:
        conn.sendall(request)
        answer = b""
        while b"\r\n\r\n" not in answer:
            answer += conn.recv(65536)
        head, _, body = answer.partition(b"\r\n\r\n")
        declared = re.search(rb"(?im)^content-length: *(\d+)", head)
        assert declared is not None, head
        length = int(declared.group(1))
        while len(body) < length:
            body += conn.recv(65536)
        piece = (b"%x\r\n%s\r\n" % (_MIB, b"b" * _MIB)) if chunked else b"b" * _MIB
        for taken in range(64):
            try:
                conn.sendall(piece)
            except OSError:
                return head + b"\r\n\r\n" + body, taken
        return head + b"\r\n\r\n" + body, 64


def test_SEC_F1_the_real_sidecar_closes_the_connection_after_a_refusal(dirs: tuple[Path, Path]) -> None:
    """Security red team round 1 SEC-F1: after a refusal uvicorn kept the connection alive and drained whatever body
    followed (256 MiB from a refused caller). Each refusal says `connection: close`, so the server closes the
    connection right after its answer and reads no more of the body."""
    sidecar = Sidecar(dirs)
    try:
        port = sidecar.handshake()
        foreign = b"POST /api/app/quiesce HTTP/1.1\r\nHost: evil.example\r\nTransfer-Encoding: chunked\r\n\r\n"
        refused, taken = _refused_then_cut_off(port, foreign, chunked=True)
        assert refused.startswith(b"HTTP/1.1 403 "), refused[:80]
        assert b"CALLER_NOT_ALLOWED" in refused
        assert taken < 64, "the server drained a refused caller's body"
        large = (
            f"POST /api/app/quiesce HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{TOKEN_HEADER}: {TOKEN}\r\n"
            f"Content-Length: {128 * _MIB}\r\n\r\n"
        ).encode()
        too_large, taken = _refused_then_cut_off(port, large, chunked=False)
        assert too_large.startswith(b"HTTP/1.1 422 "), too_large[:80]
        assert b"REQUEST_TOO_LARGE" in too_large
        assert taken < 64, "the server drained a body over the limit"
        assert get(port, "/health")[0] == 200  # the sidecar serves on
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


def test_S0194_the_real_sidecar_answers_only_its_own_host_with_the_token_and_never_logs_it(
    dirs: tuple[Path, Path],
) -> None:
    sidecar = Sidecar(dirs)
    try:
        port = sidecar.handshake()
        assert get(port, "/health")[0] == 200
        for headers in ({}, {TOKEN_HEADER: "x" * 43}, {TOKEN_HEADER: TOKEN, "Host": f"evil.example:{port}"}):
            status, answer = get(port, "/health", headers)
            assert status == 403
            assert cast("dict[str, object]", answer["error"])["code"] == "CALLER_NOT_ALLOWED"
        assert get(port, "/health", {TOKEN_HEADER: TOKEN, "Host": f"localhost:{port}"})[0] == 200
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    assert TOKEN not in sidecar.log_path.read_text(encoding="utf-8")
    assert TOKEN not in sidecar.stderr_after_exit()


def boot_settled(port: int, timeout: float) -> dict[str, object]:
    """`GET /api/boot`'s data once the boot has ended (no longer RECOVERING, and its workspace no longer OPENING)."""
    end = time.monotonic() + timeout
    tick = threading.Event()
    while True:
        status, answer = get(port, "/api/boot")
        assert status == 200, answer
        data = cast("dict[str, object]", answer["data"])
        workspace = cast("dict[str, object] | None", data["workspace"])
        opening = workspace is not None and workspace["phase"] == "OPENING"  # S0184: the boot's open
        if (cast("dict[str, object]", data["app"])["phase"] != "RECOVERING" and not opening) or time.monotonic() >= end:
            return data
        tick.wait(0.05)


def test_the_sidecar_boots_on_a_missing_workspace_and_reports_it_unavailable(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0173 (L10-04, L10-09, L10-13): `--workspace` naming a folder that is not there no longer stops the sidecar.
    It answers `GET /api/boot` from its first request (RECOVERING while the boot's recover-all runs), then reports the
    folder `LEDGER_UNAVAILABLE` (`folder_missing`), and creates nothing at that path."""
    books = tmp_path / "books"
    books.mkdir()
    missing = books / "Personal"
    sidecar = Sidecar(dirs, "--workspace", str(missing), "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        data = boot_settled(port, DEADLINE)
        assert data["app"] == {"phase": "APP_READY", "version": version("finzytrack-backend"), "problem": None}, data
        workspace = cast("dict[str, object]", data["workspace"])
        assert workspace["phase"] == "LEDGER_UNAVAILABLE"
        problem = cast("dict[str, object]", workspace["problem"])
        assert cast("dict[str, object]", problem["details"])["reason"] == "folder_missing"
        assert data["engine"] is None
        assert sidecar.event("boot.ended")["phase"] == "LEDGER_UNAVAILABLE"
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    assert list(books.iterdir()) == []


LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
MAIN = b'option "operating_currency" "USD"\n2026-01-01 open Assets:Cash\n'


def a_workspace(root: Path) -> Path:
    """A workspace folder in the test's own temp folder: its manifest and one ledger file."""
    folder = root / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_bytes(MAIN)
    return folder


def plant_unfinished_save(app_local_data: Path, ledger: Path, key: str) -> None:
    """A save cut off right before its close, written by the engine's own durable order (`engine/tests/
    plant_unfinished_save.py`; the sidecar never imports the engine, so it runs as the engine's module)."""
    subprocess.run(  # noqa: S603 (fixed argv: the engine venv's interpreter, a module of the engine's tests)
        [
            str(venv_python(ENGINE_VENV)),
            "-m",
            "tests.plant_unfinished_save",
            "--app-local-data",
            str(app_local_data),
            "--ledger",
            str(ledger),
            "--key",
            key,
            "--lineage",
            LINEAGE,
        ],
        cwd=REPO / "engine",
        check=True,
        capture_output=True,
    )


@pytest.mark.inv("INV-30")
@pytest.mark.inv("INV-29")
@pytest.mark.cap("CAP-DATA-BOOT")
def test_the_sidecar_opens_its_workspace_records_it_and_never_writes_its_folder(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0184 (BL-0154): the real boot opens the workspace `--workspace` names (READY: the open published its mirror),
    records it in the registry with "last opened", and writes no byte of the workspace folder, at the first open and
    at a second start, which opens the registry's last opened workspace with no `--workspace` (INV-30: "Opening,
    switching and closing a workspace N times leaves the folder's bytes unchanged"; ADR-0019, engine-jobs §9.2)."""
    books = a_workspace(tmp_path)
    before = tree_state(books)
    data_dir = dirs[0]
    keys: list[str] = []
    for extra in (("--workspace", str(books)), ()):
        sidecar = Sidecar(dirs, *extra, "--engine-venv", str(ENGINE_VENV))
        try:
            data = boot_settled(sidecar.handshake(), DEADLINE)
            workspace = cast("dict[str, object]", data["workspace"])
            assert workspace["phase"] == "READY", data
            assert workspace["path"] == str(books)
            assert data["notices"] == []
            assert sidecar.event("boot.ended")["phase"] == "READY"
        finally:
            assert sidecar.stop() == 0 or not GRACEFUL_STOP
        registry = json.loads((data_dir / "workspaces.json").read_text(encoding="utf-8"))
        (row,) = registry["workspaces"]
        assert row["lineage_id"] == LINEAGE
        assert row["folder"] == os.path.realpath(books)
        keys.append(row["key"])
        assert tree_state(books) == before, "the open wrote into the workspace folder"
    assert keys[0] == keys[1], "the same folder kept its registry key"


ERRORED = MAIN + b'2026-01-02 * "Lunch"\n  Assets:Cash  -5 USD\n  Expenses:Food  5 USD\n'
"""`Expenses:Food` is never opened: Beancount's validation reports it on the transaction's line (3)."""


@pytest.mark.inv("INV-28")
@pytest.mark.inv("INV-05")
@pytest.mark.cap("CAP-DATA-MIRROR")
@pytest.mark.cap("CAP-NOTIFY-SERVER")
def test_BL_0258_the_route_reads_what_the_real_engine_published_in_the_folder_the_sidecar_names(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0204 (BL-0258, BL-0126): the real boot opens a workspace whose ledger has a known Beancount error; the engine
    publishes its mirror; `GET /api/w/{key}/ops/ledger.errors` answers that error through the sidecar's own reader
    (`app.mirror.files`: the pin, the header and `meta` checks), from the folder the sidecar names
    (`app.mirror.files.mirror_dir`), with the published generation's `ledger_version`. A key that is not open is
    refused. Nothing of the workspace folder is written."""
    books = a_workspace(tmp_path)
    (books / "main.beancount").write_bytes(ERRORED)
    before = tree_state(books)
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        data = boot_settled(port, DEADLINE)
        workspace = cast("dict[str, object]", data["workspace"])
        assert workspace["phase"] == "READY", data
        key = str(workspace["key"])
        status, answer = get(port, f"/api/w/{key}/ops/ledger.errors")
        assert status == 200, answer
        errors = cast("dict[str, object]", answer["data"])
        assert errors["total"] == 1
        (error,) = cast("list[dict[str, object]]", errors["errors"])
        assert "Expenses:Food" in str(error["message"])
        assert error["line_number"] == 3
        assert str(error["source_file"]).endswith("main.beancount")
        meta = cast("dict[str, object]", answer["meta"])
        assert meta["workspace_id"] == key
        folder = mirror_dir(dirs[1].resolve(), key)
        pinned = pin(folder)
        assert isinstance(pinned, str), pinned  # the engine published where the sidecar looks
        info = Reader(pinned).info()
        assert isinstance(info, MirrorInfo), info
        assert meta["ledger_version"] == info.ledger_version
        assert re.fullmatch(r"[1-9][0-9]*/sha256:[0-9a-f]{64}", str(meta["ledger_version"]))
        assert get(port, "/api/w/ffffffffffffffff/ops/ledger.errors")[0] == 404
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    assert tree_state(books) == before, "the open or the read wrote into the workspace folder"


@pytest.mark.inv("INV-28")
@pytest.mark.inv("INV-05")
@pytest.mark.cap("CAP-DATA-EXTERNAL-EDIT")
def test_S0205_the_focus_check_answers_the_version_and_an_outside_edit_publishes_a_newer_one(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0205 (BL-0215; owner, 2026-12-01: "F2: on focus and ⌘R (Recommended)"): through the real boot and the real
    engine, `GET /api/w/{key}/ops/workspace.version` with nothing changed answers the published generation's
    `ledger_version` (the engine's fresh shortcut, through the stamp the sidecar pinned and the root and lineage the
    open told the workspace container); after an edit of the ledger outside the app it answers a newer one, which the
    next read serves too. Nothing of the workspace folder is written by the checks."""
    books = a_workspace(tmp_path)
    ledger = books / "main.beancount"
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        data = boot_settled(port, DEADLINE)
        workspace = cast("dict[str, object]", data["workspace"])
        assert workspace["phase"] == "READY", data
        key = str(workspace["key"])
        status, answer = get(port, f"/api/w/{key}/ops/ledger.errors")
        assert status == 200, answer
        opened = str(cast("dict[str, object]", answer["meta"])["ledger_version"])
        status, answer = get(port, f"/api/w/{key}/ops/workspace.version")
        assert status == 200, answer
        assert cast("dict[str, object]", answer["data"]) == {"ledger_version": opened}
        ledger.write_bytes(ERRORED)  # an edit in an editor while the app is open
        before = tree_state(books)
        status, answer = get(port, f"/api/w/{key}/ops/workspace.version")
        assert status == 200, answer
        newer = str(cast("dict[str, object]", answer["data"])["ledger_version"])
        assert int(newer.split("/")[0]) > int(opened.split("/")[0])
        status, answer = get(port, f"/api/w/{key}/ops/ledger.errors")
        assert status == 200, answer
        assert cast("dict[str, object]", answer["meta"])["ledger_version"] == newer
        assert cast("dict[str, object]", answer["data"])["total"] == 1
        assert tree_state(books) == before, "the check wrote into the workspace folder"
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


def post(port: int, path: str, payload: object = None) -> tuple[int, dict[str, object]]:
    """One POST to the sidecar under test, with the shell token, its JSON body if one is given (else none)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        body = None if payload is None else json.dumps(payload)
        conn.request("POST", path, body=body, headers={TOKEN_HEADER: TOKEN, "content-type": "application/json"})
        response = conn.getresponse()
        return response.status, cast("dict[str, object]", json.loads(response.read()))
    finally:
        conn.close()


def switch_ended(port: int, timeout: float) -> dict[str, object]:
    """`GET /api/switch` once the switch has ended (its `end` set)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, answer = get(port, "/api/switch")
        data = cast("dict[str, object]", answer["data"])
        if data.get("phase") == "IDLE" and data.get("end") is not None:
            return data
        threading.Event().wait(0.05)
    msg = "the switch never ended"
    raise AssertionError(msg)


@pytest.mark.inv("INV-05")
@pytest.mark.cap("CAP-DATA-EXTERNAL-EDIT")
def test_S0205_after_a_reopen_on_a_purged_cache_the_version_never_goes_back(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0205 acceptance 6 (publish.md §3, the floor; ADR-0037: a version never goes back within a session), through the
    real boot, the real switch and the real engine: an outside edit makes the focus check publish generation 2; the
    OS purges the app's cache; a Reopen of the same workspace builds the mirror again, and its number starts above the
    highest this session saw, so the next focus check answers a number above 2."""
    books = a_workspace(tmp_path)
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        workspace = cast("dict[str, object]", boot_settled(port, DEADLINE)["workspace"])
        assert workspace["phase"] == "READY", workspace
        key = str(workspace["key"])
        (books / "main.beancount").write_bytes(ERRORED)  # an edit in an editor while the app is open
        status, answer = get(port, f"/api/w/{key}/ops/workspace.version")
        assert status == 200, answer
        seen = int(str(cast("dict[str, object]", answer["data"])["ledger_version"]).split("/")[0])
        assert seen >= 2
        shutil.rmtree(mirror_dir(dirs[1].resolve(), key))  # the OS purges the cache under the running app
        status, answer = post(port, f"/api/workspaces/{key}/open")  # Reopen: a switch to the open workspace
        assert status == 200, answer
        end = cast("dict[str, object]", switch_ended(port, DEADLINE)["end"])
        assert end["outcome"] == "OPENED", end
        status, answer = get(port, f"/api/w/{key}/ops/workspace.version")
        assert status == 200, answer
        after = int(str(cast("dict[str, object]", answer["data"])["ledger_version"]).split("/")[0])
        assert after > seen
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


@pytest.mark.inv("INV-01")
@pytest.mark.inv("INV-22")
@pytest.mark.inv("INV-32")
@pytest.mark.cap("CAP-WS-RECOVER-FIRST")
def test_an_interrupted_save_is_undone_before_the_open_and_the_notice_names_the_workspace(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0184: recover-all runs before the open (INV-32) and puts the ledger file back to its bytes before the cut-off
    save (ADR-0012's undo, through the real boot); the workspace then opens, and the boot's answer carries
    "Finzytrack undid an interrupted save in Books." (`msg:recovery.undone`)."""
    books = a_workspace(tmp_path)
    ledger = books / "main.beancount"
    plant_unfinished_save(dirs[0], ledger, "0123456789abcdef")
    assert ledger.read_bytes() != MAIN  # the cut-off save's bytes are on disk
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        data = boot_settled(sidecar.handshake(), DEADLINE)
        assert cast("dict[str, object]", data["workspace"])["phase"] == "READY", data
        assert data["notices"] == [{"key": "recovery.undone", "text": "Finzytrack undid an interrupted save in Books."}]
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    assert ledger.read_bytes() == MAIN, "the interrupted save was not undone"
    journal = dirs[0] / "local" / "0123456789abcdef" / "journal"
    assert not list(journal.glob("*.open")), "the journal is still open"


PLANTED_ADDED = b"; a change Finzytrack did not finish saving\n"
"""The line the engine's planting tool writes (`engine/tests/plant_unfinished_save.py`, its save named `s1-j7`)."""
SETTLED_ID = "0193a8f0-0000-7abc-8def-000000000001"


@pytest.mark.inv("INV-22")
@pytest.mark.inv("INV-32")
@pytest.mark.inv("INV-13")
@pytest.mark.cap("CAP-AI-PROPOSALS")
@pytest.mark.parametrize(
    ("how", "settled", "ledger_after"),
    [
        ("undone-by-recovery", ("not_applied", "CHANGE_NOT_SAVED"), MAIN),
        ("finished-before-the-crash", ("applied", None), MAIN + PLANTED_ADDED),
        ("never-started", ("not_applied", "CHANGE_NOT_SAVED"), MAIN),
        ("a-state-this-build-does-not-know", None, MAIN + PLANTED_ADDED),  # round 1, the red team's RT-1
        ("journal-folder-removed", None, MAIN + PLANTED_ADDED),  # round 1, the red team's RT-2
    ],
)
def test_S0259_a_change_a_crash_left_unknown_is_settled_by_its_saves_journal_entry_at_the_next_open(
    tmp_path: Path, dirs: tuple[Path, Path], how: str, settled: tuple[str, str | None] | None, ledger_after: bytes
) -> None:
    """BL-0423 (owner, 2026-12-07: "Journal entry (Recommended)"), through the real boot and the real engine: a change
    whose pending record has no outcome (the process stopped during its save) is settled at the next start, after
    recover-all, from its save's own journal entry: a save recovery undid is `not_applied`, one that had finished is
    `applied`, one that never reached its journal (the files at their bytes before) is `not_applied`. Round 1 (the
    red team's RT-1, RT-2): an entry in a state this build does not know, or a journal folder removed from outside,
    with the ledger holding the change, stays `unknown` (no outcome record), never "not saved"."""
    import hashlib

    from app.platform.trail import RecordedFile, decode_outcome, encode_pending
    from tests.platform.trail_support import pending

    books = a_workspace(tmp_path)
    ledger = books / "main.beancount"
    first = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        assert cast("dict[str, object]", boot_settled(first.handshake(), DEADLINE)["workspace"])["phase"] == "READY"
    finally:
        assert first.stop() == 0 or not GRACEFUL_STOP
    (row,) = json.loads((dirs[0] / "workspaces.json").read_text(encoding="utf-8"))["workspaces"]
    key = str(row["key"])
    journal = dirs[0] / "local" / key / "journal"
    if how != "never-started":
        plant_unfinished_save(dirs[0], ledger, key)  # `s1-j7.open`, the ledger at its bytes after
    if how in ("finished-before-the-crash", "journal-folder-removed"):
        (journal / "s1-j7.open").rename(journal / "s1-j7.closed")  # the save had finished
    if how == "journal-folder-removed":
        shutil.rmtree(journal)
    if how == "a-state-this-build-does-not-know":
        (journal / "s1-j7.open").rename(journal / "s1-j7.finished")
    record = pending(
        change_id=SETTLED_ID,
        workspace=key,
        lineage=LINEAGE,
        journal_tag="s1-j7",
        seq=1,
        files=(
            RecordedFile(
                str(ledger), hashlib.sha256(MAIN).hexdigest(), hashlib.sha256(MAIN + PLANTED_ADDED).hexdigest(), ()
            ),
        ),
    )
    activity = dirs[0] / "local" / key / "activity"
    activity.mkdir(parents=True)
    (activity / f"{SETTLED_ID}.pending.json").write_bytes(encode_pending(record))
    second = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
    try:
        data = boot_settled(second.handshake(), DEADLINE)
        assert cast("dict[str, object]", data["workspace"])["phase"] == "READY", data
        line = second.event("trail.settled")
    finally:
        assert second.stop() == 0 or not GRACEFUL_STOP
    written = activity / f"{SETTLED_ID}.outcome.json"
    if settled is None:
        assert not written.exists(), "a false outcome: the ledger holds the change"
        assert (line["applied"], line["not_applied"], line["left"]) == (0, 0, 1)
    else:
        out = decode_outcome(written.read_bytes(), SETTLED_ID)
        assert (getattr(out, "status", None), getattr(out, "code", None)) == settled
        applied = settled[0] == "applied"
        assert (line["applied"], line["not_applied"], line["left"]) == (int(applied), int(not applied), 0)
    assert ledger.read_bytes() == ledger_after


def _case_insensitive(folder: Path) -> bool:
    return (folder.parent / folder.name.swapcase()).exists()


@pytest.mark.inv("INV-30")
@pytest.mark.cap("CAP-DATA-BOOT")
def test_RT_F6_a_workspace_spelled_in_another_case_that_holds_the_cache_is_not_opened(
    tmp_path: Path,
) -> None:
    """S0176 (BL-0330) by the folder's identity: on a case-insensitive volume `BOOKS` is `Books`, which holds the app
    cache here, so the boot refuses it before the open (which would write the mirror into it); the parse's check
    compares spellings and lets it through. Nothing is written into the workspace folder, nothing recorded."""
    if sys.platform == "win32":
        pytest.skip(CASE_FOLDED_ARGUMENTS)
    books = a_workspace(tmp_path)
    if not _case_insensitive(books):
        pytest.skip("a case-insensitive volume only: elsewhere BOOKS is another folder")
    data = tmp_path / "local"
    data.mkdir()
    cache = books / "cache"
    cache.mkdir()
    before = tree_state(books)
    variant = str(books.parent / books.name.upper())
    sidecar = Sidecar((data, cache), "--workspace", variant, "--engine-venv", str(ENGINE_VENV))
    try:
        answer = boot_settled(sidecar.handshake(), DEADLINE)
        workspace = cast("dict[str, object]", answer["workspace"])
        assert workspace["phase"] == "NOT_OPENED", answer
        problem = cast("dict[str, object]", workspace["problem"])
        assert cast("dict[str, object]", problem["details"])["reason"] == "app_folder"
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    assert tree_state(books) == before, "the boot wrote into the workspace folder"
    assert not (data / "workspaces.json").exists()


def test_RT_F7_a_workspace_with_dot_dot_is_made_absolute_without_it(
    tmp_path: Path, dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine's `identify` refuses a path with `..` parts, so the boot would end INTERNAL: `--workspace ../Books`
    is made absolute against the working folder and normalised, as the user meant it."""
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")
    workspace = main.parse_args(argv(*dirs, "--workspace", "../Books")).workspace
    assert workspace is not None
    assert ".." not in workspace.parts
    assert workspace == Path(os.getcwd()).parent / "Books"


def test_every_sidecar_a_test_started_is_stopped_after_it(dirs: tuple[Path, Path]) -> None:
    """S0184 round 1 (orchestrator, item 10): a test that fails before its own `stop` (a second sidecar that never
    exits) leaves no sidecar running: the module's teardown stops every one still alive."""
    sidecar = Sidecar(dirs)
    sidecar.handshake()
    stop_every_sidecar()
    assert sidecar.proc.poll() is not None


# -- The engine at boot (S0038; BL-0083; ADR-0054 decision 4) ---------------------------------------------------

REPO = Path(__file__).resolve().parents[2]
ENGINE_VENV = REPO / "engine" / ".venv"
DEADLINE = 30.0
# S0113: a test of macOS-only names skips elsewhere with `raise pytest.skip.Exception(MACOS_ONLY)` before them; a
# `raise`, not a call to `pytest.skip`, so pyright checks the code after it for macOS only (`--pythonplatform`).
MACOS_ONLY = "macOS only: F_FULLFSYNC (Linux syncs with fsync; Windows: FlushFileBuffers, test_engine_windows.py)"
LINUX_SYNC = "Linux's sync (macOS: the F_FULLFSYNC tests)"
NO_PORT = "the app folder's sync by its descriptor: POSIX; Windows' form is windows_files (test_engine_windows.py)"


def test_engine_venv_selects_the_venv_engine(dirs: tuple[Path, Path]) -> None:
    args = main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV)))
    assert args.engine_venv == ENGINE_VENV
    lock = dirs[0] / "locks" / "engine.lock"
    python = ENGINE_VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    bytecode = bytecode_build_dir(dirs[0], python, venv_site(ENGINE_VENV), VERSION)
    expected = EngineCommand.for_venv(
        ENGINE_VENV, engine_lock=lock, bytecode_dir=bytecode, app_folder=AppFolder.of(dirs[0])
    )
    assert _engine_command(args, VERSION) == replace(expected, app_cache=dirs[1])  # S0087: the mirror's place


def test_without_engine_venv_the_engine_is_the_packaged_one_beside_this_interpreter(dirs: tuple[Path, Path]) -> None:
    args = main.parse_args(argv(*dirs))
    assert args.engine_venv is None
    lock = dirs[0] / "locks" / "engine.lock"
    site = packaged_engine_site(Path(sys.prefix))
    bytecode = bytecode_build_dir(dirs[0], Path(sys.executable), site, VERSION)
    expected = EngineCommand.for_packaged(
        Path(sys.executable), site, engine_lock=lock, bytecode_dir=bytecode, app_folder=AppFolder.of(dirs[0])
    )
    assert _engine_command(args, VERSION) == replace(expected, app_cache=dirs[1])  # S0087: the mirror's place


def test_a_relative_app_cache_reaches_the_engine_as_an_absolute_path(
    dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """BL-0212 V4 (S0087 final verifier): the engine refuses a relative `--app-cache`, so every engine start would
    exit; the composition root resolves it, as `open_log` does."""
    monkeypatch.chdir(dirs[1].parent)
    args = main.parse_args(argv(dirs[0], Path(dirs[1].name)))
    command = _engine_command(args, VERSION)
    assert command.app_cache == dirs[1].resolve()
    assert command.app_cache is not None
    assert command.app_cache.is_absolute()


def test_the_bytecode_directory_is_per_build_in_app_local_data(dirs: tuple[Path, Path]) -> None:
    """engine-jobs §5.1: "in app-local data (`app_local_data/engine/bytecode/<build>/`, never inside the packaged
    install)", which may be read-only; another app version is another build."""
    args = main.parse_args(argv(*dirs))
    command = _engine_command(args, VERSION)
    assert command.bytecode is not None
    assert command.bytecode.directory.parent == dirs[0] / "engine" / "bytecode"
    other = _engine_command(args, VERSION + ".1")
    assert other.bytecode is not None
    assert other.bytecode.directory != command.bytecode.directory


TEST_OPS = "--test-ops"
"""The engine's flag that registers the test-only ops (`test.gate` writes to any path; `protocol/server.py`)."""
TEST_OPS_HOME = "app/platform/adapters/engine_client.py"
"""The one product module that may name the flag: `EngineCommand._bootstrapped` adds it only when asked."""


COMMANDS = frozenset({"for_venv", "for_packaged", "EngineCommand"})
"""The constructors of an engine command: a `**` argument to one could carry `test_ops` (V-1)."""


def flag_requests(source: str) -> list[str]:
    """Each place a module's source could ask for the test ops: a call that passes `test_ops` by keyword, or a string
    that names the flag (BL-1051). Stated limit: a flag assembled at run time from pieces is not seen."""
    out: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            out += [f"line {node.lineno}: test_ops=" for k in node.keywords if k.arg == "test_ops"]
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name == "_bootstrapped":  # S1018 round 1 (V-1): it takes the flag by position
                out.append(f"line {node.lineno}: _bootstrapped(...)")
            elif name in COMMANDS and any(k.arg is None for k in node.keywords):  # V-1: `**options`
                out.append(f"line {node.lineno}: {name}(**...)")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "test-ops" in node.value:
            out.append(f"line {node.lineno}: {node.value!r}")
    return out


def test_BL1051_the_product_engine_commands_never_carry_test_ops(dirs: tuple[Path, Path]) -> None:
    """@regression-guard (BL-1051; broad review R-38, A-23; security): the product's engine command, venv or packaged,
    never registers the test-only ops: not in its argv, the argv it spawns, nor the bytecode fill's."""
    for extra in ((), ("--engine-venv", str(ENGINE_VENV))):
        command = _engine_command(main.parse_args(argv(*dirs, *extra)), VERSION)
        assert TEST_OPS not in command.argv
        assert TEST_OPS not in command.spawn_argv(os.getpid())
        assert command.bytecode is not None
        assert TEST_OPS not in command.bytecode.fill_argv
    # The self-check's engine is the packaged command with no options.
    assert TEST_OPS not in EngineCommand.for_packaged(Path(sys.executable), Path(sys.prefix)).argv


def test_BL1051_no_product_module_asks_for_the_test_ops() -> None:
    """@regression-guard (BL-1051): nothing in the shipped sidecar passes `test_ops` or names the flag, except the one
    place `EngineCommand` adds it when asked; so every product command is built with the default, False."""
    src = Path(main.__file__).resolve().parents[1]
    scanned = {p.relative_to(src).as_posix(): p for p in src.rglob("*.py")}
    assert TEST_OPS_HOME in scanned
    assert "app/main.py" in scanned  # the inventory reads the real tree
    found = {
        name: uses
        for name, path in scanned.items()
        if name != TEST_OPS_HOME and (uses := flag_requests(path.read_text(encoding="utf-8")))
    }
    assert found == {}
    home = flag_requests(scanned[TEST_OPS_HOME].read_text(encoding="utf-8"))
    assert len([u for u in home if "test-ops" in u]) == 1  # the flag, in one place (its own calls pass it on)


@pytest.mark.parametrize(
    "planted",
    [
        "EngineCommand.for_venv(venv, test_ops=True)\n",
        "EngineCommand.for_packaged(p, s, engine_lock=lock, test_ops=flag)\n",
        "replace(command, argv=(*command.argv, '--test-ops'))\n",
        "ARGS = ['--app-cache', '--test-ops']\n",
        # S1018 round 1 (V-1): by position, and by a mapping of options.
        "EngineCommand._bootstrapped(python, site, True, None, None, None, None)\n",
        "opts = {'test_ops': True}\nEngineCommand.for_venv(venv, **opts)\n",
        "command = EngineCommand(**fields)\n",
    ],
)
def test_BL1051_a_request_for_the_test_ops_is_seen(planted: str) -> None:
    assert flag_requests(planted) != []


def test_BL1051_the_default_command_is_not_flagged() -> None:
    assert flag_requests("EngineCommand.for_venv(venv, engine_lock=lock)\nx = '--app-cache'\n") == []


def test_engine_venv_must_be_a_folder(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    with pytest.raises(SystemExit):
        main.parse_args(argv(*dirs, "--engine-venv", str(tmp_path / "missing")))


def test_wire_builds_the_engine_client_without_starting_it(dirs: tuple[Path, Path]) -> None:
    wiring = _wire(main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV))), no_log, VERSION)
    try:
        assert isinstance(wiring.engine, EngineClient)
        assert wiring.engine.pid is None
        assert isinstance(wiring.jobs, EngineJobs)
        assert wiring.jobs.status().queue.running is None
    finally:
        wiring.jobs.close()
        wiring.engine.close()


@pytest.mark.inv("INV-28")
@pytest.mark.cap("CAP-WS-REGISTRY")
def test_the_gate_resolves_keys_in_the_registry_read_from_the_app_folder(dirs: tuple[Path, Path]) -> None:
    """S0182 (BL-0337): `{ws}` resolves only in the caller's registry, `workspaces.json` in the app folder; the
    wiring reads it and writes nothing there."""
    registry = Path(__file__).resolve().parents[2] / "corpora" / "app" / "registry" / "v1.json"
    (dirs[0] / "workspaces.json").write_bytes(registry.read_bytes())
    before = tree_state(dirs[0])
    wiring = _wire(main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV))), no_log, VERSION)
    try:
        assert wiring.registry.registered("000000000000000a")
        assert wiring.workspaces.access("000000000000000a") == NotOpen(None, switching=False)
        assert wiring.workspaces.access("ffffffffffffffff") == Unknown()
        assert tree_state(dirs[0]) == before
    finally:
        wiring.jobs.close()
        wiring.engine.close()


@pytest.mark.inv("INV-17")
@pytest.mark.cap("CAP-DATA-BOOT")
def test_a_damaged_registry_ends_the_real_boot_app_config_invalid_and_is_left_unchanged(
    dirs: tuple[Path, Path],
) -> None:
    """S0183 (BL-0341): the wiring hands the registry's state to the boot, which ends in its app phase, assesses no
    workspace, and changes nothing in the app folder (the file is never replaced, ADR-0019)."""
    (dirs[0] / "workspaces.json").write_bytes(b'{"format": 1, "min_reader": 1, "workspaces": [')
    before = tree_state(dirs[0])
    wiring = _wire(
        main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV), "--workspace", str(dirs[0].parent / "Books"))),
        no_log,
        VERSION,
    )
    try:
        wiring.boot.start(Done(Report(listed=True)))
        end = wiring.boot.wait(DEADLINE)
        assert end is not None
        assert end.workspace is None
        assert isinstance(end.app, AppConfigInvalid)
        assert end.app.reason == "not-json"
        assert Path(end.app.path).name == "workspaces.json"
        assert app_phase(end) == "APP_CONFIG_INVALID"
        assert tree_state(dirs[0]) == before
    finally:
        wiring.jobs.close()
        wiring.engine.close()


def test_the_boots_recover_all_starts_the_first_engine_through_the_scheduler(dirs: tuple[Path, Path]) -> None:
    """engine-jobs §5.1, §5.5: "The engine is spawned when a job needs one, not at boot; at start the first job is
    the boot's `recover_all`, so an engine still starts early". The scheduler waits for the engine lock first
    (§5.1) and the boot's window ends with its job (§3, §9.2)."""
    wiring = _wire(main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV))), no_log, VERSION)
    try:
        boot = wiring.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) == Done(Report(listed=True))  # no journal yet: nothing to recover (S0062)
        assert wiring.engine.pid is not None
        assert (dirs[0] / "locks" / "engine.lock").exists(), "the boot did not wait for the engine lock"
        wait_until(lambda: not wiring.jobs.status().queue.exclusive)
    finally:
        wiring.jobs.close()
        wiring.engine.close()


def test_the_boots_recover_all_lists_the_journals_in_its_engine(dirs: tuple[Path, Path]) -> None:
    """engine-jobs §8.1 (S0062), end to end through the composition root and a real engine: the boot's recover-all
    removes a `.part` record and reports an `.open` record it cannot read as blocking every open."""
    journal = dirs[0] / "local" / "k1" / "journal"
    journal.mkdir(parents=True)
    (journal / "s0-j1.part").write_bytes(b"torn")
    (journal / "s0-j2.open").write_bytes(b"torn {")
    wiring = _wire(main.parse_args(argv(*dirs, "--engine-venv", str(ENGINE_VENV))), no_log, VERSION)
    try:
        boot = wiring.jobs.start()
        assert isinstance(boot, JobTicket)
        out = boot.wait(DEADLINE)
        assert isinstance(out, Done), out
        report = out.value
        assert isinstance(report, Report)
        assert report.parts_removed == 1
        assert not (journal / "s0-j1.part").exists()
        [b] = report.blocking
        assert (b.journal.name, b.reason, b.cause, b.journal.readable) == ("s0-j2", "stopped", "unreadable", False)
        assert blocking_for(report, workspace_key="k9", lineage="lin9", ledger_keys=set()) == (b,)
        assert (journal / "s0-j2.open").read_bytes() == b"torn {", "recovery changed a record it cannot read"
    finally:
        wiring.jobs.close()
        wiring.engine.close()


GRACEFUL_STOP = os.name == "posix"
"""Whether `Sidecar.stop` stops gracefully (exit 0, `engine.closed` logged): on Windows `terminate()` ends the sidecar
at once, with code 1 (no SIGTERM; its stop there is BL-0296), so a test asserts those only here and keeps the rest."""


_STARTED: list[subprocess.Popen[str]] = []
"""Every sidecar this module started (this worker's), for `stop_every_sidecar`."""


def stop_every_sidecar() -> None:
    """Stop each sidecar still running: SIGTERM, then a kill when it does not exit (S0184 round 1, item 10)."""
    while _STARTED:
        proc = _STARTED.pop()
        if proc.poll() is not None:
            continue
        proc.terminate()
        try:
            proc.wait(DEADLINE)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(DEADLINE)


@pytest.fixture(autouse=True)
def _no_sidecar_outlives_its_test() -> Iterator[None]:
    yield
    stop_every_sidecar()


LIMITED_START = (
    "import resource, runpy, sys\n"
    "limit = int(sys.argv.pop(1))\n"
    "resource.setrlimit(resource.RLIMIT_NOFILE, (limit, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))\n"
    "runpy.run_module('app.main', run_name='__main__', alter_sys=True)\n"
)
"""Runs `app.main` after setting its own soft limit of open files (POSIX; the hard limit kept): set in the child
itself, never through `preexec_fn`, which is unsafe in a parent with threads (S0299 verifier round 1)."""


class Sidecar:
    """`python -m app.main` as the shell runs it: its stdout handshake, its stderr, and its events read from the log
    file (ARCHITECTURE.md §6A.1; S0039)."""

    def __init__(self, dirs: tuple[Path, Path], *extra: str, descriptors: int | None = None) -> None:
        """`descriptors` (POSIX): the sidecar's soft limit of open files, as macOS gives a GUI app 256 (S0299)."""
        self.log_path = dirs[0] / "logs" / "finzytrack.jsonl"
        entry = ["-m", "app.main"] if descriptors is None else ["-c", LIMITED_START, str(descriptors)]
        self.proc = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
            [sys.executable, *entry, *argv(*dirs), "--port", "0", *extra],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
        )
        _STARTED.append(self.proc)
        self.raw: list[str] = []
        self._pumping = threading.Thread(target=self._pump, daemon=True)
        self._pumping.start()

    def _pump(self) -> None:
        assert self.proc.stderr is not None
        self.raw.extend(self.proc.stderr)

    def stderr_after_exit(self) -> str:
        """All the process wrote to stderr; call once it has exited."""
        self._pumping.join(DEADLINE)
        return "".join(self.raw)

    def events(self) -> list[dict[str, object]]:
        """The whole lines of the log file so far."""
        if not self.log_path.exists():
            return []
        out: list[dict[str, object]] = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines(keepends=True):
            if line.endswith("\n"):
                out.append(cast("dict[str, object]", json.loads(line)))
        return out

    def handshake(self) -> int:
        assert self.proc.stdout is not None
        line = self.proc.stdout.readline()
        assert line.startswith("FT_READY "), line + "".join(self.raw)
        return int(json.loads(line.removeprefix("FT_READY "))["port"])

    def event(self, name: str, timeout: float = DEADLINE) -> dict[str, object]:
        end = time.monotonic() + timeout
        tick = threading.Event()
        while time.monotonic() < end:
            for event in self.events():
                if event.get("event") == name:
                    return event
            tick.wait(0.05)
        pytest.fail(f"no {name} event within {timeout} s; log: {self.events()}; stderr: {''.join(self.raw)}")

    def stop(self) -> int:
        """SIGTERM, as the shell's exit and the harness stop it."""
        if self.proc.poll() is None:
            self.proc.terminate()
        return self.proc.wait(timeout=DEADLINE)


def health_status(port: int) -> int:
    """The status `/health` answers with (S0048: 200 whatever the engine's state; BL-0094 adds the engine to it)."""
    return get(port, "/health")[0]


def pid_alive(pid: int) -> bool:
    """The engine runs (signal 0 only probes; the pid is the one our own sidecar reported)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_the_sidecar_starts_a_real_engine_and_closes_it_on_sigterm(dirs: tuple[Path, Path]) -> None:
    sidecar = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        ready = sidecar.event("engine.ready")
        assert ready["level"] == "info"
        assert ready["source"] == "backend"
        assert ready["beancount_version"] == "3.2.3"
        assert ready["protocol"] == 7
        pid = ready["pid"]
        assert isinstance(pid, int)
        assert pid_alive(pid)
        assert health_status(port) == 200
    finally:
        code = sidecar.stop()
    # The sidecar closed and reaped its engine before it exited: no grace time (its watchdog and stdin EOF would end
    # an orphaned engine too, but only after the sidecar had gone; S0038 self-mutation B7).
    assert not pid_alive(pid), "the sidecar exited before closing its engine"
    closed = sidecar.event("engine.closed")
    assert closed["source"] == "backend"
    # One line each (S0040: the client's table logs the lifecycle; the composition root no longer logs it too).
    names = [e.get("event") for e in sidecar.events()]
    assert names.count("engine.ready") == 1
    assert names.count("engine.closed") == 1
    assert code == 0, "".join(sidecar.raw)


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX; Windows: test_engine_windows.py")
def test_an_earlier_sessions_engine_holding_the_engine_lock_keeps_the_first_engine_from_starting(
    dirs: tuple[Path, Path],
) -> None:
    """engine-jobs §5.1, §14 "Engine" (simplification B; ADR-0064 amendment of 2026-10-28): a process of an earlier
    session holding the engine lock keeps the new start's sidecar waiting before its first engine; the sidecar still
    answers; once that process ends, the engine starts and holds the lock itself."""
    lock = dirs[0] / "locks" / "engine.lock"
    lock.parent.mkdir()
    holder = subprocess.Popen(  # noqa: S603 (this interpreter running a fixed test helper)
        [sys.executable, "-I", str(Path(__file__).parent / "platform" / "lock_holder.py"), str(lock)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    sidecar = None
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == "held\n"
        sidecar = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
        port = sidecar.handshake()
        assert health_status(port) == 200
        tick = threading.Event()
        tick.wait(1.0)  # long enough for an engine that did not wait to log engine.ready (it takes ~0.1 s)
        assert "engine.ready" not in [e.get("event") for e in sidecar.events()], "an engine started beside the lock"
        assert holder.stdin is not None
        holder.stdin.close()  # the earlier engine ends
        holder.wait(DEADLINE)
        pid = sidecar.event("engine.ready")["pid"]
        assert isinstance(pid, int)
        assert pid_alive(pid)
        end = time.monotonic() + DEADLINE
        while not lock_held(lock) and time.monotonic() < end:
            tick.wait(0.05)
        assert lock_held(lock), "the product's engine does not hold the engine lock after its handshake"
    finally:
        if holder.poll() is None:
            holder.terminate()
            holder.wait(DEADLINE)
        if sidecar is not None:
            sidecar.stop()


@pytest.mark.skipif(os.name != "posix", reason=POSIX_SUPERVISION)
def test_a_sidecar_ended_hard_leaves_no_engine_behind(dirs: tuple[Path, Path]) -> None:
    """@regression-guard (S0041, failure-modes rows M1, M4, E5): a sidecar that crashes or is ended by the OS (SIGKILL:
    no handler, no `finally`, no close) cannot close its engine; the engine notices on its own (its parent watchdog,
    stdin EOF) and ends, so no orphan engine keeps running. The sidecar's log ends without `engine.closed`."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(POSIX_SUPERVISION)
    sidecar = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
    try:
        sidecar.handshake()
        pid = sidecar.event("engine.ready")["pid"]
        assert isinstance(pid, int)
        assert pid_alive(pid)
    finally:
        sidecar.proc.send_signal(signal.SIGKILL)
        sidecar.proc.wait(timeout=DEADLINE)
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while pid_alive(pid) and time.monotonic() < end:
        tick.wait(0.05)
    assert not pid_alive(pid), "the engine outlived its sidecar"
    assert "engine.closed" not in [e.get("event") for e in sidecar.events()]


def engine_status(port: int) -> dict[str, object]:
    status, answer = get(port, "/health")
    assert status == 200, answer
    return cast("dict[str, object]", cast("dict[str, object]", answer["data"])["engine"])


@pytest.mark.skipif(os.name != "posix", reason=POSIX_SUPERVISION)
def test_health_never_says_ready_for_an_engine_that_died_while_idle(dirs: tuple[Path, Path]) -> None:
    """BL-0094, must-not-pass through the real sidecar (failure-modes E1 "Between requests", E4): the boot's engine
    waits idle after recover-all; killed by SIGKILL (as the system does for lack of memory), `/health` says it
    stopped, killed by the system, with its signal, and never `ready`; no engine is started by the look."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(POSIX_SUPERVISION)
    sidecar = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        boot_settled(port, DEADLINE)
        pid = sidecar.event("engine.ready")["pid"]
        assert isinstance(pid, int)
        assert pid_alive(pid), "the boot's engine did not stay idle: the test proves nothing then"
        assert engine_status(port) == {"state": "ready", "stop": None, "exit_code": None, "signal": None}
        os.kill(pid, signal.SIGKILL)
        end = time.monotonic() + DEADLINE
        tick = threading.Event()
        while pid_alive(pid) and time.monotonic() < end:  # until the sidecar's reaper has reaped it
            tick.wait(0.05)
        assert engine_status(port) == {"state": "stopped", "stop": "killed_by_system", "exit_code": None, "signal": 9}
        names = [e.get("event") for e in sidecar.events()]
        assert names.count("engine.ready") == 1, "a look started an engine"
        stopped = sidecar.event("engine.stopped")
        assert (stopped["kind"], stopped["signal"], stopped.get("exit_code")) == ("crashed", 9, None)
    finally:
        sidecar.stop()


def test_a_missing_engine_is_a_reported_state_and_the_sidecar_keeps_answering(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    empty = tmp_path / "no-engine"
    empty.mkdir()
    sidecar = Sidecar(dirs, "--engine-venv", str(empty))
    try:
        port = sidecar.handshake()
        failed = sidecar.event("engine.start_failed")
        assert failed["level"] == "error"
        assert failed["kind"] == "start_failed"
        assert sidecar.proc.poll() is None, "the sidecar crashed with its engine"
        assert health_status(port) == 200
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


@pytest.mark.skipif(os.name != "posix", reason=SHELL_STAND_IN)
def test_the_handshake_does_not_wait_for_the_engine(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    """The engine starts in parallel with the sidecar (ADR-0054 Consequences): a slow engine delays only itself."""
    slow = tmp_path / "slow-venv"
    (slow / "bin").mkdir(parents=True)
    script = slow / "bin" / "python"
    script.write_text(f'#!/bin/sh\necho "slow stand-in: waiting" >&2\nsleep 3\nexec "{ENGINE_VENV}/bin/python" "$@"\n')
    script.chmod(0o755)
    (slow / "lib").symlink_to(ENGINE_VENV / "lib")  # the engine runs under -S with the venv's own site (S0057)
    began = time.monotonic()
    sidecar = Sidecar(dirs, "--engine-venv", str(slow))
    try:
        sidecar.handshake()
        handshake_at = time.monotonic() - began
        stderr_line = sidecar.event("engine.stderr")
        assert stderr_line["source"] == "engine"
        # BL-0088: the engine's stderr is untrusted text, redacted outside debug mode.
        assert stderr_line["line"] == f"<untrusted len={len('slow stand-in: waiting')}>"
        assert "slow stand-in" not in sidecar.log_path.read_text(encoding="utf-8")
        sidecar.event("engine.ready")
        ready_at = time.monotonic() - began
        assert ready_at - handshake_at > 2.0, (handshake_at, ready_at)
    finally:
        sidecar.stop()


# -- The structured log (S0039; BL-0088; ARCHITECTURE.md §6A.1) -------------------------------------------------


def test_the_session_id_comes_from_the_shell_or_is_made_per_launch(dirs: tuple[Path, Path]) -> None:
    assert main.parse_args(argv(*dirs, "--session-id", "0f3c2a1b-from-shell")).session_id == "0f3c2a1b-from-shell"
    assert main.parse_args(argv(*dirs)).session_id is None


@pytest.mark.parametrize("bad", ["short", "has space here", "a" * 65, "Assets:Bank:Checking"])
def test_a_bad_session_id_is_refused(dirs: tuple[Path, Path], bad: str) -> None:
    with pytest.raises(SystemExit) as exc:
        main.parse_args(argv(*dirs, "--session-id", bad))
    assert exc.value.code == 2


def test_the_sidecars_events_go_to_the_log_file_with_its_session_and_never_to_stderr(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    empty = tmp_path / "no-engine"
    empty.mkdir()
    sidecar = Sidecar(dirs, "--engine-venv", str(empty), "--session-id", "0f3c2a1b-from-shell")
    try:
        sidecar.handshake()
        failed = sidecar.event("engine.start_failed")
        assert failed["session_id"] == "0f3c2a1b-from-shell"
        assert str(failed["detail"]).startswith("<text len=")  # free text, shown only in debug mode
        assert str(empty) not in sidecar.log_path.read_text(encoding="utf-8")
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    if GRACEFUL_STOP:
        closed = sidecar.event("engine.closed")
        assert closed["session_id"] == "0f3c2a1b-from-shell"
    assert '"event"' not in sidecar.stderr_after_exit(), "an event reached stderr"


def test_a_generated_session_id_is_the_same_on_every_line_of_a_launch(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    empty = tmp_path / "no-engine"
    empty.mkdir()
    sidecar = Sidecar(dirs, "--engine-venv", str(empty))
    try:
        sidecar.handshake()
        sidecar.event("engine.start_failed")
    finally:
        sidecar.stop()
    if GRACEFUL_STOP:
        sidecar.event("engine.closed")
    ids = {e["session_id"] for e in sidecar.events()}
    assert len(ids) == 1
    (only,) = ids
    assert isinstance(only, str)
    assert len(only) == 32


def test_the_sidecar_refuses_to_start_when_its_log_folder_leads_outside(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    outside = tmp_path / "synced"
    outside.mkdir()
    (dirs[0] / "logs").symlink_to(outside, target_is_directory=True)
    r = subprocess.run(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
        [sys.executable, "-m", "app.main", *argv(*dirs), "--port", "0"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=DEADLINE,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
        check=False,
    )
    assert r.returncode == 2, r.stderr
    assert "FT_READY" not in r.stdout
    assert "log" in r.stderr
    assert list(outside.iterdir()) == []


def test_an_exception_that_leaves_main_is_logged_as_its_type_and_never_printed(dirs: tuple[Path, Path]) -> None:
    """The port is taken, so the bind fails inside `main`: the traceback (which would quote source lines and the
    error's message) goes to the log as type and code locations only, and stderr stays empty."""
    taken = main.bind(0)
    try:
        port = main.bound_address(taken)[1]
        sidecar = Sidecar(dirs, "--port", str(port), "--engine-venv", str(dirs[0]))
        code = sidecar.proc.wait(timeout=DEADLINE)
    finally:
        taken.close()
    assert code == 1
    uncaught = sidecar.event("app.uncaught")
    assert uncaught["thread"] == "MainThread"
    exception = cast("dict[str, object]", uncaught["exception"])
    assert exception["type"] == "OSError"
    assert set(exception) == {"type", "at"}
    assert sidecar.stderr_after_exit() == ""


# -- The API's container (S0048, BL-0105; ARCHITECTURE.md §2.3) --------------------------------------------------


def test_the_api_container_has_the_version_uuid7_ids_no_workspaces_and_the_log(dirs: tuple[Path, Path]) -> None:
    wiring = _wire(main.parse_args(argv(*dirs)), no_log, VERSION)
    try:
        api = wiring
        assert api.app_version == VERSION
        first, second = api.ids.new_id(), api.ids.new_id()
        assert uuid.UUID(first).version == 7
        assert first != second
        # Until the registry exists (BL-0102) every key is unknown: `404 WORKSPACE_UNKNOWN`, never served.
        for key in ("demo", "", "../x", "Assets:Bank"):
            assert api.workspaces.access(key) == Unknown()
        assert api.log is no_log
    finally:
        wiring.engine.close()


# -- The stop path (S0048; failure-modes M7 and decision 6) -------------------------------------------------------


@dataclass
class FakeServer:
    """The two flags of uvicorn's `Server` that the stop request sets."""

    should_exit: bool = False
    force_exit: bool = False


def test_the_first_stop_ends_the_serve_and_a_later_one_ends_the_graceful_wait() -> None:
    stop, server = main.StopRequest(), FakeServer()
    stop.attach(server)
    assert not stop.requested
    stop(signal.SIGTERM, None)
    assert stop.requested
    assert (server.should_exit, server.force_exit) == (True, False)
    stop(signal.SIGINT, None)
    assert (server.should_exit, server.force_exit) == (True, True)


@pytest.mark.parametrize(("before", "expected"), [(1, (True, False)), (2, (True, True))])
def test_a_stop_before_the_server_exists_is_kept(before: int, expected: tuple[bool, bool]) -> None:
    stop, server = main.StopRequest(), FakeServer()
    for _ in range(before):
        stop(signal.SIGTERM, None)
    stop.attach(server)
    assert (server.should_exit, server.force_exit) == expected


def test_the_stop_handler_never_raises() -> None:
    """The stand-in's handler raised `SystemExit`, so a signal at the wrong line cut the stop path before the
    engine's close (decision 6). This one only records; with or without a server, any number of times."""
    for server in (None, FakeServer()):
        stop = main.StopRequest()
        if server is not None:
            stop.attach(server)
        for signum in (*main.stop_signals(), *main.stop_signals(), *main.stop_signals()):
            stop(signum, None)
        assert stop.requested


def test_the_stop_signals_are_sigterm_and_sigint() -> None:
    assert {signal.SIGTERM, signal.SIGINT} <= set(main.stop_signals())


@pytest.fixture
def saved_handlers() -> Iterator[None]:
    saved = {signum: signal.getsignal(signum) for signum in main.stop_signals()}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


class NoRequestExpected(AssertionError):
    """A request reached a server that these tests never send one to."""


def _unused_container() -> ApiContainer:
    raise NoRequestExpected


@pytest.mark.usefixtures("saved_handlers")
def test_while_uvicorn_serves_the_stop_handlers_are_the_composition_roots() -> None:
    """uvicorn's `Server.serve` puts its own handlers in while it serves and, when it ends, puts the old ones back and
    raises each caught signal again. The composition root owns the stop for the whole process instead, so one
    handler decides and a caught signal is never raised again behind it (BL-0105: uvicorn's own signal handling
    checked against M7). Runs in the main thread, where uvicorn would install its handlers."""
    seen: list[dict[int, object]] = []

    class OneTick(main.ApiServer):
        @override
        async def on_tick(self, counter: int) -> bool:
            seen.append({signum: signal.getsignal(signum) for signum in main.stop_signals()})
            return True

    stop = main.StopRequest()
    main.install_stop_handler(stop)
    sock = main.bind(0)
    server = OneTick(main.server_config(create_app(_unused_container, callers=Callers.nobody(), ops=REGISTRY), sock))
    stop.attach(server)
    server.run(sockets=[sock])
    assert seen == [dict.fromkeys(main.stop_signals(), stop)]
    assert {signum: signal.getsignal(signum) for signum in main.stop_signals()} == dict.fromkeys(
        main.stop_signals(), stop
    )
    assert not stop.requested


def test_the_server_config_turns_off_what_the_sidecar_does_itself() -> None:
    sock = main.bind(0)
    try:
        config = main.server_config(create_app(_unused_container, callers=Callers.nobody(), ops=REGISTRY), sock)
        assert (config.host, config.port) == main.bound_address(sock)
    finally:
        sock.close()
    assert config.lifespan == "off"  # the composition root starts and stops the engine, on every path
    assert config.log_config is None  # library records go to the structured log (ARCHITECTURE.md §6A.1)
    assert config.access_log is False  # request logging arrives with the logging slice (§6A.5)
    assert config.proxy_headers is False  # nothing proxies a loopback app; never trust a forwarded address
    assert config.server_header is False
    assert config.ws == "none"


def wait_until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while not condition():
        assert time.monotonic() < end, "the condition never held"
        tick.wait(0.01)


def test_the_first_stop_waits_for_a_request_in_flight_and_a_second_ends_it() -> None:
    """A request whose handler never returns: the first stop waits for it (a quit waits for work in flight); the
    second ends it, so the serve returns and the way to `engine.close()` is open. Without that, asyncio's
    `Server.wait_closed` waits for the open connection for ever, whatever uvicorn's `force_exit` says (S0048: seen
    with uvicorn 0.54.0 on Python 3.13). The server runs on a thread here; its stop request is called directly."""
    hung = APIRouter(prefix="/api/test")
    reached = threading.Event()

    @hung.get("/hang", openapi_extra=declare("app"))
    async def hang() -> Envelope[Counted]:
        reached.set()
        await asyncio.Event().wait()
        raise NoRequestExpected

    container = FakeContainer(FixedAccess(Unknown()))
    sock = main.bind(0)
    port = main.bound_address(sock)[1]
    callers = Callers.loopback(port, TOKEN)
    routers = [health_router(), hung]
    app = create_app(
        lambda: container, routers=routers, callers=callers, ops=REGISTRY, hand_routes=hand_routes_of(routers)
    )
    server = main.ApiServer(main.server_config(app, sock))
    stop = main.StopRequest()
    stop.attach(server)
    serving = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    serving.start()
    wait_until(lambda: server.started)
    client = socket.create_connection(("127.0.0.1", port), timeout=DEADLINE)
    try:
        client.sendall(
            f"GET /api/test/hang HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{TOKEN_HEADER}: {TOKEN}\r\n\r\n".encode()
        )
        assert reached.wait(DEADLINE)
        stop(signal.SIGTERM, None)
        serving.join(0.5)
        assert serving.is_alive(), "the first stop did not wait for the request in flight"
        client.settimeout(0.2)
        with pytest.raises(TimeoutError):  # still open, waiting for its answer (b"" would mean closed)
            client.recv(1)
        stop(signal.SIGTERM, None)
        serving.join(DEADLINE)
        assert not serving.is_alive(), "a second stop left the serve waiting for the request"
    finally:
        client.close()
        if serving.is_alive():
            server.force_exit = server.should_exit = True


# A child that serves one extra route whose sync work runs on an anyio worker thread (ARCHITECTURE.md §2, the
# execution rule for sync use cases) and blocks until its stdin closes; it touches the flag file once the work runs.
SYNC_WORK = """
import sys
from pathlib import Path

import anyio
from fastapi import APIRouter

from app import main
from app.api import create_app
from app.api.envelope import Envelope
from app.api.health import health_router
from app.api.routes import declare
from tests.api.support import Counted, hand_routes_of

FLAG = Path(sys.argv[1])
work = APIRouter(prefix="/api/test")

def blocking() -> None:
    FLAG.touch()
    sys.stdin.read()  # until the test closes our stdin

@work.get("/sync", openapi_extra=declare("app"))
async def sync() -> Envelope[Counted]:
    await anyio.to_thread.run_sync(blocking)
    raise AssertionError

main.create_app = lambda container, **kw: create_app(
    container, routers=[health_router(), work], hand_routes=hand_routes_of([health_router(), work]), **kw
)
raise SystemExit(main.main(sys.argv[2:]))
"""


def child_path() -> str:
    """The child's import path: what this run has (a mutant run puts its own `src` first), then `backend/`, so the
    child can import `tests.api.support`."""
    inherited = os.environ.get("PYTHONPATH")
    backend = str(Path(__file__).resolve().parents[1])
    return os.pathsep.join([inherited, backend]) if inherited else backend


class SyncWorkSidecar(Sidecar):
    def __init__(self, dirs: tuple[Path, Path], flag: Path, script: str = SYNC_WORK) -> None:
        self.log_path = dirs[0] / "logs" / "finzytrack.jsonl"
        self.proc = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
            [
                sys.executable,
                "-c",
                script,
                str(flag),
                *argv(*dirs),
                "--port",
                "0",
                "--engine-venv",
                str(ENGINE_VENV),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN, "PYTHONPATH": child_path()},
        )
        self.raw = []
        self._pumping = threading.Thread(target=self._pump, daemon=True)
        self._pumping.start()


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_a_second_stop_closes_the_engine_while_sync_work_is_in_flight(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    """S0048 verifier F1: work on a worker thread cannot be ended from outside it. The second stop still ends the serve,
    so `engine.close()` runs while the work is in flight; the process ends once the work returns (the thread is not
    a daemon), which is the quit design's to change (engine-jobs §9.3, BL-0109). SIGTERM then SIGINT: two different
    signals are never merged into one, as two pending SIGTERMs can be."""
    flag = tmp_path / "working"
    sidecar = SyncWorkSidecar(dirs, flag)
    assert sidecar.proc.stdin is not None
    client: socket.socket | None = None
    try:
        port = sidecar.handshake()
        sidecar.event("engine.ready")
        client = socket.create_connection((main.LOOPBACK, port), timeout=DEADLINE)
        client.sendall(
            f"GET /api/test/sync HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{TOKEN_HEADER}: {TOKEN}\r\n\r\n".encode()
        )
        wait_until(flag.exists)
        sidecar.proc.send_signal(signal.SIGTERM)
        sidecar.proc.send_signal(signal.SIGINT)
        sidecar.event("engine.closed")  # while the sync work is still blocked on our stdin
    finally:
        sidecar.proc.stdin.close()  # the work returns
        if client is not None:
            client.close()
        try:
            code = sidecar.proc.wait(timeout=DEADLINE)
        except subprocess.TimeoutExpired:
            sidecar.proc.kill()  # our own child: never leave it running when the test fails
            sidecar.proc.wait()
            raise
    assert code == 0, sidecar.stderr_after_exit()
    engine_gone(sidecar)


# The same child, its work a dashboard's statement in the user container's children (S2514 fix round 2, RT2-H1).
STATEMENT_WORK = SYNC_WORK.replace(
    "    FLAG.touch()\n    sys.stdin.read()  # until the test closes our stdin\n",
    "    from tests.mirror.apart_support import ONE_STEP, run_one\n"
    "    FLAG.touch()\n    run_one(FLAG.with_name('m.db'), ONE_STEP, USER[0].sql_children)\n",
).replace(
    "main.create_app = lambda container, **kw: create_app(",
    "USER = []\nmain.create_app = lambda container, **kw: USER.append(container()) or create_app(",
)


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_one_stop_ends_a_dashboards_statement_in_flight(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    """RT2-H1: quitting took 90 s. The statement is one row of ten minutes; the first stop ends its process, so the
    request in flight ends, and the sidecar with it."""
    make_mirror(tmp_path / "m.db")
    flag = tmp_path / "working"
    sidecar = SyncWorkSidecar(dirs, flag, STATEMENT_WORK)
    try:
        port = sidecar.handshake()
        with socket.create_connection((main.LOOPBACK, port), timeout=DEADLINE) as client:
            client.sendall(
                f"GET /api/test/sync HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{TOKEN_HEADER}: {TOKEN}\r\n\r\n".encode()
            )
            wait_until(flag.exists)
            with pytest.raises(subprocess.TimeoutExpired):  # it is at work
                sidecar.proc.wait(timeout=1)
            sidecar.proc.send_signal(signal.SIGTERM)
            assert sidecar.proc.wait(timeout=DEADLINE) == 0, sidecar.stderr_after_exit()
    finally:
        sidecar.proc.kill()  # our own child: never leave it running when the test fails
        sidecar.proc.wait()
    engine_gone(sidecar)


# The same child with the focus check's join (S0205 round 2, R2-1): its blocking work is a joined check, run as
# `workspace.version` (`app.status.operations`, through `app.ops.dispatcher`) runs one (`CheckJoin.check` with the
# API edge's `run_in_threadpool`).
CHECK_WORK = """
import sys
from pathlib import Path

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from app import main
from app.api import create_app
from app.api.envelope import Envelope
from app.api.health import health_router
from app.api.routes import declare
from app.workspaces.containers import CheckJoin
from tests.api.support import Counted, hand_routes_of

FLAG = Path(sys.argv[1])
work = APIRouter(prefix="/api/test")
join = CheckJoin()

def blocking(_on_start) -> None:
    FLAG.touch()
    sys.stdin.read()  # stands for the check's ticket.wait(): until the test closes our stdin

@work.get("/check", openapi_extra=declare("app"))
async def check() -> Envelope[Counted]:
    await join.check(blocking, run_in_threadpool)
    raise AssertionError

main.create_app = lambda container, **kw: create_app(
    container, routers=[health_router(), work], hand_routes=hand_routes_of([health_router(), work]), **kw
)
raise SystemExit(main.main(sys.argv[2:]))
"""


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_R2_1_a_second_stop_closes_the_engine_at_once_while_a_focus_check_waits(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """S0205 verifier round 2, R2-1 (its repro): a joined focus check waiting for its job holds no thread the event
    loop's end joins (asyncio's default executor would, up to 300 s), so a second stop closes the engine at once, as
    for any sync work (`test_a_second_stop_closes_the_engine_while_sync_work_is_in_flight`)."""
    flag = tmp_path / "working"
    sidecar = SyncWorkSidecar(dirs, flag, CHECK_WORK)
    assert sidecar.proc.stdin is not None
    client: socket.socket | None = None
    try:
        port = sidecar.handshake()
        sidecar.event("engine.ready")
        client = socket.create_connection((main.LOOPBACK, port), timeout=DEADLINE)
        client.sendall(
            f"GET /api/test/check HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{TOKEN_HEADER}: {TOKEN}\r\n\r\n".encode()
        )
        wait_until(flag.exists)
        sidecar.proc.send_signal(signal.SIGTERM)
        sidecar.proc.send_signal(signal.SIGINT)
        sidecar.event("engine.closed")  # while the check still waits on our stdin
    finally:
        sidecar.proc.stdin.close()  # the check returns
        if client is not None:
            client.close()
        try:
            code = sidecar.proc.wait(timeout=DEADLINE)
        except subprocess.TimeoutExpired:
            sidecar.proc.kill()  # our own child: never leave it running when the test fails
            sidecar.proc.wait()
            raise
    assert code == 0, sidecar.stderr_after_exit()
    engine_gone(sidecar)


def engine_gone(sidecar: Sidecar) -> None:
    """The run's engine, if it started, is no longer running; `engine.closed` is logged exactly once."""
    names = [e.get("event") for e in sidecar.events()]
    assert names.count("engine.closed") == 1, names
    for event in sidecar.events():
        if event.get("event") == "engine.ready":
            pid = event["pid"]
            assert isinstance(pid, int)
            assert not pid_alive(pid), "the sidecar exited before closing its engine"


class EngineStartAsked(Exception):
    """Ends `main` at the engine's start in the test below: no engine, no server."""


@pytest.mark.usefixtures("saved_handlers")
def test_the_stop_handler_is_in_place_before_the_engine_can_start(
    dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure-modes M7, ARCHITECTURE.md §2.0: a stop that comes once the engine may be starting reaches its close. The
    storm tests only storm once a handler is installed, so they cannot see where it is installed (S0048 verifier F2:
    installing it after the engine's start passed them). The engine starts only through `EngineJobs.start`
    (`wire` builds and never starts it, as tested above; since S0058 the scheduler's start, whose boot job starts
    the first engine), so the handlers are read at that call."""
    seen: dict[int, object] = {}

    def start(self: EngineJobs, *, hold_window: bool = False) -> None:
        seen.update({s: signal.getsignal(s) for s in main.stop_signals()})
        raise EngineStartAsked

    monkeypatch.setattr(EngineJobs, "start", start)
    logs: list[EventLog] = []

    def capture_process(self: EventLog) -> Callable[[], None]:  # keep pytest's own hooks; close the log after
        logs.append(self)
        return lambda: None

    monkeypatch.setattr(EventLog, "capture_process", capture_process)
    monkeypatch.setenv(TOKEN_VAR, TOKEN)
    try:
        with pytest.raises(EngineStartAsked):
            main.main(argv(*dirs))
    finally:
        for log in logs:
            log.close()
    handlers = set(map(id, seen.values()))
    assert len(handlers) == 1, seen  # one handler for every stop signal
    assert all(isinstance(h, main.StopRequest) for h in seen.values()), seen


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_sigint_stops_the_sidecar_like_sigterm(dirs: tuple[Path, Path]) -> None:
    sidecar = Sidecar(dirs, "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        sidecar.event("engine.ready")
        assert health_status(port) == 200
    finally:
        sidecar.proc.send_signal(signal.SIGINT)
        code = sidecar.proc.wait(timeout=DEADLINE)
    assert code == 0, sidecar.stderr_after_exit()
    engine_gone(sidecar)


# The storm: a child runs `app.main` with a line tracer on its main thread. Once a stop handler is installed (the
# SIGTERM handler is neither the default nor "ignore"), it sends itself one SIGTERM at each line of `app.main` it
# reaches, the first time it reaches it, so a signal lands at every line of the stop path; the interpreter handles it
# at the next point it checks, inside that line. S0038's window was the line `signal.signal(SIGTERM, SIG_IGN)`
# itself: `signal.signal` runs the pending handler before it changes the handler, so `SystemExit` left before the
# close. In mode `after` the storm starts only once the flag file exists, which the test makes just before it sends
# its own SIGTERM, so the stop after serving is stormed and the start is not.
STORM = """
import json, os, signal, sys
from pathlib import Path
from app import main

TARGET, MODE, FLAG = main.__file__, sys.argv[1], Path(sys.argv[2])
hit, raised = set(), []

def storming():
    handler = signal.getsignal(signal.SIGTERM)
    if handler in (signal.SIG_DFL, signal.SIG_IGN, None):
        return False
    return MODE == "start" or FLAG.exists()

def local(frame, event, arg):
    where = (frame.f_code, frame.f_lineno)
    if event == "line" and where not in hit and storming():
        hit.add(where)
        try:
            os.kill(os.getpid(), signal.SIGTERM)  # handled right here, at the call's end
        except BaseException as e:  # the handler raised into the start or stop path at this line
            raised.append(f"{frame.f_code.co_name}:{frame.f_lineno}:{type(e).__name__}")
            raise
    return local

def tracer(frame, event, arg):
    return local if frame.f_code.co_filename == TARGET else None

sys.settrace(tracer)
try:
    code = main.main(sys.argv[3:])
finally:
    sys.settrace(None)
    print("STORM " + json.dumps({"lines": len(hit), "raised": raised}), flush=True)
raise SystemExit(code)
"""


class StormedSidecar(Sidecar):
    def __init__(self, dirs: tuple[Path, Path], mode: str, flag: Path) -> None:
        self.log_path = dirs[0] / "logs" / "finzytrack.jsonl"
        self.proc = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
            [
                sys.executable,
                "-c",
                STORM,
                mode,
                str(flag),
                *argv(*dirs),
                "--port",
                "0",
                "--engine-venv",
                str(ENGINE_VENV),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
        )
        self.raw = []
        self._pumping = threading.Thread(target=self._pump, daemon=True)
        self._pumping.start()

    def storm(self) -> tuple[int, list[str]]:
        """How many lines of `app.main` the storm hit, and where a handled signal raised; after the child exited."""
        assert self.proc.stdout is not None
        tail = self.proc.stdout.read()
        found = re.search(r"^STORM (.*)$", tail, re.MULTILINE)
        assert found is not None, tail + self.stderr_after_exit()
        report = cast("dict[str, object]", json.loads(found.group(1)))
        lines, raised = report["lines"], report["raised"]
        assert isinstance(lines, int)
        assert isinstance(raised, list)
        return lines, [str(r) for r in cast("list[object]", raised)]


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_a_signal_at_any_line_of_the_start_never_skips_the_engines_close(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    sidecar = StormedSidecar(dirs, "start", tmp_path / "unused")
    code = sidecar.proc.wait(timeout=DEADLINE)
    assert code == 0, sidecar.stderr_after_exit()
    lines, raised = sidecar.storm()
    assert raised == [], "a stop signal raised into the start or stop path"
    assert lines > 5  # the storm reached the start and the stop path
    engine_gone(sidecar)


@pytest.mark.skipif(os.name != "posix", reason=NO_SIGTERM)
def test_a_signal_at_any_line_of_the_stop_after_serving_never_skips_the_engines_close(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    flag = tmp_path / "storm"
    sidecar = StormedSidecar(dirs, "after", flag)
    try:
        sidecar.handshake()
        sidecar.event("engine.ready")
    finally:
        flag.touch()
        sidecar.proc.send_signal(signal.SIGTERM)
        code = sidecar.proc.wait(timeout=DEADLINE)
    assert code == 0, sidecar.stderr_after_exit()
    lines, raised = sidecar.storm()
    assert raised == [], "a stop signal raised into the stop path"
    assert lines > 2
    engine_gone(sidecar)


# -- S0100: the app folder is made at start, its parent synced (BL-0163 (a)) ------------------------------------------
# Owner, 2026-11-10, in session: "Sidecar makes it once (Recommended)": "The sidecar creates the app folder at start and
# syncs its parent once; if that fails, the app says so at start."


def _start(data: Path, cache: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (fixed argv: this interpreter running the entry under test)
        [sys.executable, "-m", "app.main", *argv(data, cache), "--port", "0"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=DEADLINE,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", TOKEN_VAR: TOKEN},
        check=False,
    )


def test_S0100_a_missing_app_folder_is_made_at_start_and_its_parent_synced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if sys.platform not in ("darwin", "linux"):
        raise pytest.skip.Exception(NO_PORT)
    from app.platform.adapters import app_folder

    synced: list[str] = []
    real = app_folder.full_sync

    def spy(fd: int) -> None:
        synced.append(_fd_path(fd))
        real(fd)

    monkeypatch.setattr(app_folder, "full_sync", spy)
    data = tmp_path / "app"
    assert isinstance(app_folder.prepare(data), AppFolder)
    assert data.is_dir()
    assert oct(data.stat().st_mode & 0o777) == oct(0o700)
    assert synced == [str(tmp_path.resolve())]
    synced.clear()
    assert isinstance(app_folder.prepare(data), AppFolder), "a folder already there: its parent is synced again"
    assert synced == [str(tmp_path.resolve())]


def _fd_path(fd: int) -> str:
    if sys.platform == "linux":
        return os.readlink(f"/proc/self/fd/{fd}")
    if sys.platform != "darwin":
        raise pytest.skip.Exception(NO_PORT)
    import fcntl

    return os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))


def test_S0100_the_app_folders_parents_are_never_made(tmp_path: Path) -> None:
    from app.platform.adapters import app_folder

    data = tmp_path / "missing" / "app"
    refusal = app_folder.prepare(data)
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert not (tmp_path / "missing").exists()
    assert refusal.text == (
        f"Finzytrack cannot start: it could not set up its data folder {data} ({os.strerror(2)}). Check that your "
        f"user account may write in {data.parent}, then open Finzytrack again."
    )


def test_S0100_a_file_at_the_app_folders_path_is_refused(tmp_path: Path) -> None:
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.write_text("x")
    refusal = app_folder.prepare(data)
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert refusal.errno == errno.ENOTDIR


@pytest.mark.parametrize("mode", [0o770, 0o720, 0o757, 0o702, 0o777, 0o773])
def test_S0323_r2_the_users_app_folder_others_may_write_in_is_made_private_and_taken(tmp_path: Path, mode: int) -> None:
    """S0323 round 2, V2-1 (owner, 2026-12-13: "Yes, option b"): the user's own folder that group or others may write
    in is made private, keeping every other bit (who may read or search it), and the start goes on; nothing in it is
    changed. Round 1 refused it (must not pass: a refusal, or a mode still open)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir()
    (data / "kept.txt").write_bytes(b"ours")
    data.chmod(mode)
    try:
        assert isinstance(app_folder.prepare(data), AppFolder)
        assert data.stat().st_mode & 0o777 == mode & ~0o022
        assert (data / "kept.txt").read_bytes() == b"ours"
    finally:
        data.chmod(0o700)


def test_S0323_r2_a_folder_the_linux_shell_made_under_umask_002_is_made_private_and_taken(tmp_path: Path) -> None:
    """V2-1's case: on Linux the shell's webview makes the app folder with `create_dir_all` (0777 less the umask)
    before the sidecar starts, and writes its own files in it; under the user-private-group umask 002 that is 0775.
    The start makes it 0755 (a folder in it too) and goes on; the bridge then trusts the folder (its rule is stricter
    than the start's on no folder)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.mcp.bridge import kept_privately
    from app.platform.adapters import app_folder

    data = tmp_path / "share" / "com.finzytrack.desktop"
    old = os.umask(0o002)
    try:
        os.makedirs(data)
        (data / "webkitgtk" / "cache").mkdir(parents=True)
        (data / "webkitgtk" / "cache" / "entry").write_bytes(b"x")
        outside = tmp_path / "outside"
        outside.mkdir()
        (data / "webkitgtk" / "link").symlink_to(outside)
    finally:
        os.umask(old)
    outside.chmod(0o777)
    assert data.stat().st_mode & 0o777 == 0o775
    assert isinstance(app_folder.prepare(data), AppFolder)
    assert data.stat().st_mode & 0o777 == 0o755
    assert (data / "webkitgtk").stat().st_mode & 0o777 == 0o755
    assert (data / "webkitgtk" / "cache").stat().st_mode & 0o777 == 0o755
    assert (data / "webkitgtk" / "cache" / "entry").stat().st_mode & 0o777 == 0o664, "files are not judged"
    assert outside.stat().st_mode & 0o777 == 0o777, "a link is never followed"
    outside.chmod(0o755)
    held = data.stat()
    assert kept_privately(held.st_mode, held.st_uid, os.getuid(), folder=True)
    assert isinstance(app_folder.prepare(data), AppFolder), "every later start: nothing left to change"


def test_S0323_r2_an_entry_of_another_account_in_a_folder_that_was_open_refuses_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the folder was open, another account may have put an entry in it (a key list, the agents' switch, a
    bytecode file): the start refuses, with the text that says the folder or something in it is another account's.
    A test cannot `chown`: the entry is told as another account's through `os.lstat`."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    (data / "logs").mkdir(parents=True)
    planted = data / "logs" / "planted"
    planted.write_bytes(b"x")
    data.chmod(0o777)
    real = os.lstat
    me = os.geteuid()

    def lstat(path: str | os.PathLike[str], **kw: Any) -> os.stat_result:
        got = real(path, **kw)
        if Path(path) == planted:
            fields = list(got)
            fields[4] = me + 1  # st_uid
            return os.stat_result(fields)
        return got

    monkeypatch.setattr(os, "lstat", lstat)
    refusal = app_folder.prepare(data)
    assert refusal == app_folder.AppFolderRefusal(str(data), None, "not_ours", "logs/planted")
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert refusal.text == (  # V4-2: the entry named, relative to the folder, with advice that fits an entry
        f'Finzytrack cannot start: "logs/planted" in its data folder {data} belongs to another user account on this '
        "computer. If you put it there yourself, make your user account its owner; if not, remove it. Then open "
        "Finzytrack again."
    )
    assert data.stat().st_mode & 0o777 == 0o755, "the folder itself was made private before the walk"
    second = app_folder.prepare(data)  # V3-1: the next start, the folder left as the first one left it
    assert second == app_folder.AppFolderRefusal(str(data), None, "not_ours", "logs/planted"), "every start"
    monkeypatch.setattr(os, "lstat", real)
    assert isinstance(app_folder.prepare(data), AppFolder), "must pass: the same folder, every entry the user's"


def test_S0323_r2_a_folder_that_could_not_be_made_private_refuses_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The change of mode failed (the system's answer said) or did not hold (a drive whose modes are fixed): the start
    is refused with the text that says so, never taken as private."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir()
    data.chmod(0o777)

    def refused(path: object, mode: int, **kw: Any) -> None:
        raise PermissionError(errno.EPERM, "Operation not permitted")

    def ignored(path: object, mode: int, **kw: Any) -> None:
        return None

    try:
        monkeypatch.setattr(os, "chmod", refused)
        refusal = app_folder.prepare(data)
        assert refusal == app_folder.AppFolderRefusal(str(data), errno.EPERM, "not_private")
        assert isinstance(refusal, app_folder.AppFolderRefusal)
        assert refusal.text == (
            f"Finzytrack cannot start: other user accounts on this computer may change its data folder {data}, and "
            f"Finzytrack could not stop that ({os.strerror(errno.EPERM)}). Make sure only your user account may "
            "write in it, then open Finzytrack again."
        )
        monkeypatch.setattr(os, "chmod", ignored)
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), None, "not_private")
    finally:
        monkeypatch.undo()
        assert data.stat().st_mode & 0o777 == 0o777
        data.chmod(0o700)


@pytest.mark.parametrize("mode", [0o700, 0o750, 0o755, 0o711, 0o500])
def test_S0323_an_app_folder_only_the_user_may_write_in_is_taken(tmp_path: Path, mode: int) -> None:
    """Must pass beside the refusal: who may read or search the folder is not judged (each file of ours is 0600)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir()
    data.chmod(mode)
    try:
        assert isinstance(app_folder.prepare(data), AppFolder)
    finally:
        data.chmod(0o700)


def test_S0323_a_folder_finzytrack_made_is_taken_at_every_start_whatever_the_umask(tmp_path: Path) -> None:
    """The start never refuses a folder it made itself (0700, the user's own): a umask can only take bits away."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    old = os.umask(0)
    try:
        assert isinstance(app_folder.prepare(data), AppFolder)
        assert isinstance(app_folder.prepare(data), AppFolder)
    finally:
        os.umask(old)
    assert data.stat().st_mode & 0o777 == 0o700


def test_S0323_an_app_folder_of_another_user_account_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test cannot `chown`: the folder is ours, and Finzytrack is told it runs as another account."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir(mode=0o700)
    me = os.geteuid()
    data.chmod(0o777)
    monkeypatch.setattr(os, "geteuid", lambda: me + 1)
    try:
        refusal = app_folder.prepare(data)
        assert refusal == app_folder.AppFolderRefusal(str(data), None, "not_ours")
        assert isinstance(refusal, app_folder.AppFolderRefusal)
        assert refusal.text == (  # V4-2: the folder itself named, with the same advice
            f"Finzytrack cannot start: its data folder {data} belongs to another user account on this computer. If "
            "you put it there yourself, make your user account its owner; if not, remove it. Then open Finzytrack "
            "again."
        )
        assert data.stat().st_mode & 0o777 == 0o777, "another account's folder is never changed"
    finally:
        monkeypatch.undo()
        data.chmod(0o700)


@pytest.mark.parametrize(
    ("owner", "mode", "folder"),
    [(o, m, f) for o in (501, 502) for m in (0o700, 0o755, 0o720, 0o702, 0o600, 0o644, 0o622) for f in (True, False)],
)
def test_S0323_the_app_folders_rule_is_the_bridges_folder_rule(owner: int, mode: int, folder: bool) -> None:
    """One rule (`app_folder.others_may_change`) for the app folder at start and the key file; the bridge, which may
    import nothing of the app's platform, keeps its own copy for the run file's folder (`kept_privately`): the two
    agree on folders, and on files the bridge's is only stricter (a file of the token must not be readable)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.mcp.bridge import kept_privately
    from app.platform.adapters import app_folder

    me = os.geteuid()
    who = me if owner == 501 else me + 1
    ours = not app_folder.others_may_change(who, mode)
    bridges = kept_privately(mode, who, me, folder=folder)
    if folder:
        assert ours is bridges
    else:
        assert not (bridges and not ours)


def test_S0323_r2_a_folder_inside_that_could_not_be_made_private_or_looked_at_refuses_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The walk under a folder that was open: a folder in it whose change did not hold, or one that cannot be listed,
    refuses the start (never taken as looked at)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    inner = data / "logs"
    inner.mkdir(parents=True)
    inner.chmod(0o777)
    data.chmod(0o777)
    real = os.chmod

    def ignored_inside(path: str | os.PathLike[str], mode: int, **kw: Any) -> None:
        if Path(path) != inner:
            real(path, mode, **kw)

    try:
        monkeypatch.setattr(os, "chmod", ignored_inside)
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), None, "not_private", "logs")
        assert data.stat().st_mode & 0o777 == 0o755
        # V3-1/V3-3: the next start, the folder left as the first one left it: the folder inside is still open
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), None, "not_private", "logs")
        monkeypatch.undo()
        inner.chmod(0o000)
        data.chmod(0o777)
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), errno.EACCES, "unchecked", "logs")
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), errno.EACCES, "unchecked", "logs")
    finally:
        monkeypatch.undo()
        inner.chmod(0o700)
        data.chmod(0o700)


def _seen_as_another_accounts(monkeypatch: pytest.MonkeyPatch, *planted: Path) -> None:
    """A test cannot `chown`: `os.lstat` tells these entries as another account's (the walk's one seam)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    real = os.lstat
    me = os.geteuid()

    def lstat(path: str | os.PathLike[str], **kw: Any) -> os.stat_result:
        got = real(path, **kw)
        if Path(path) in planted:
            fields = list(got)
            fields[4] = me + 1  # st_uid
            return os.stat_result(fields)
        return got

    monkeypatch.setattr(os, "lstat", lstat)


@pytest.mark.parametrize("where", ["workspaces.json", "logs/planted", "a/b/c/deep", "link"])
def test_S0323_r3_an_entry_of_another_account_refuses_every_start_in_a_private_folder_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """V3-1 (owner, 2026-12-14: "As recommended for all 5 open questions": the walk at every start): a folder that is
    already private, or was made private by an earlier start, is still looked at; another account's entry anywhere
    in it (a link judged by its own owner, never followed) refuses every start, and the start changes nothing."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    (data / "logs").mkdir(parents=True)
    (data / "a" / "b" / "c").mkdir(parents=True)
    planted = data / where
    if where == "link":
        planted.symlink_to(tmp_path)
    else:
        planted.write_bytes(b"{}")
    data.chmod(0o700)
    _seen_as_another_accounts(monkeypatch, planted)
    for _ in range(2):
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), None, "not_ours", where)
        assert data.stat().st_mode & 0o777 == 0o700
    monkeypatch.undo()
    assert isinstance(app_folder.prepare(data), AppFolder), "must pass: the same folder, every entry the user's"


def test_S0323_r3_a_folder_inside_that_others_may_write_in_is_made_private_at_every_start(tmp_path: Path) -> None:
    """The walk runs at every start, so a folder inside left open (by the shell's webview, BL-0095, after an earlier
    start) is made private even when the app folder itself already is; nothing else is changed."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    inner = data / "webkitgtk" / "cache"
    inner.mkdir(parents=True)
    (inner / "entry").write_bytes(b"x")
    (inner / "entry").chmod(0o666)
    data.chmod(0o700)
    inner.chmod(0o777)
    assert isinstance(app_folder.prepare(data), AppFolder)
    assert data.stat().st_mode & 0o777 == 0o700
    assert inner.stat().st_mode & 0o777 == 0o755
    assert (inner / "entry").stat().st_mode & 0o777 == 0o666, "files are not judged"


def test_S0323_r3_a_folder_inside_that_cannot_be_looked_at_refuses_every_start_with_its_own_text(
    tmp_path: Path,
) -> None:
    """Fail closed (INV-22): a folder of the user's inside the app folder that cannot be listed hides who owns what
    is in it, so the start refuses, at every start, with a text that says what failed (V3-2's lesson: never "other
    accounts may change it" when that is not what happened). Must pass once it can be listed again."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    inner = data / "logs"
    inner.mkdir(parents=True)
    data.chmod(0o700)
    inner.chmod(0o000)
    try:
        for _ in range(2):
            refusal = app_folder.prepare(data)
            assert refusal == app_folder.AppFolderRefusal(str(data), errno.EACCES, "unchecked", "logs")
            assert isinstance(refusal, app_folder.AppFolderRefusal)
            assert refusal.text == (  # V4-4: the folder named, the advice fits a folder not opened and a long path
                f'Finzytrack cannot start: it could not look inside "logs" in its data folder {data} '
                f"({os.strerror(errno.EACCES)}), so it cannot check who owns what is in it. Make sure your user "
                "account may open that folder; if its path is too long, move or remove it. Then open Finzytrack again."
            )
    finally:
        inner.chmod(0o700)
    assert isinstance(app_folder.prepare(data), AppFolder)


def _failing(monkeypatch: pytest.MonkeyPatch, name: str, at: Path, code: int, also_listed: str | None = None) -> None:
    """`os.<name>` fails with `code` at `at` (an entry gone or changed between two calls of the walk), and, with
    `also_listed`, `os.listdir` of `at.parent` names it though it is not there."""
    real = getattr(os, name)

    def failing(path: str | os.PathLike[str], *a: Any, **kw: Any) -> Any:
        if Path(path) == at:
            raise OSError(code, os.strerror(code), str(path))
        return real(path, *a, **kw)

    monkeypatch.setattr(os, name, failing)
    if also_listed is not None:
        listdir = os.listdir

        def listed(path: str | os.PathLike[str]) -> list[str]:
            got = listdir(path)
            return [*got, also_listed] if Path(path) == at.parent else got

        monkeypatch.setattr(os, "listdir", listed)


@pytest.mark.parametrize("top_open", [False, True])
@pytest.mark.parametrize(
    ("call", "target", "code", "listed"),
    [
        ("lstat", "logs/ghost", errno.ENOENT, "ghost"),  # listed, then removed before its lstat
        ("listdir", "logs", errno.ENOENT, None),  # a folder removed between its lstat and its listing
        ("listdir", "logs", errno.ENOTDIR, None),  # a folder replaced by a file of the user's
        ("chmod", "cache", errno.ENOENT, None),  # an open folder removed before it was made private
    ],
)
def test_S0323_r3_an_entry_that_vanishes_during_the_walk_is_gone_never_a_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    top_open: bool,
    call: str,
    target: str,
    code: int,
    listed: str | None,
) -> None:
    """V3-2: the user's own processes write in the app folder while the sidecar starts (the Linux webview; another
    instance of ours, since the start runs before the instance lock). Only the user may change the folder once it is
    private, and every folder is made private before it is listed, so what vanished was the user's: it counts as
    gone. Must not pass: the same calls failing with EACCES refuse (`unchecked`, or `not_private` for the change of
    mode)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    (data / "logs").mkdir(parents=True)
    (data / "cache").mkdir()
    (data / "cache").chmod(0o775)
    data.chmod(0o777 if top_open else 0o700)
    try:
        _failing(monkeypatch, call, data / target, code, listed)
        assert isinstance(app_folder.prepare(data), AppFolder)
        monkeypatch.undo()
        (data / "cache").chmod(0o775)
        _failing(monkeypatch, call, data / target, errno.EACCES, listed)
        why = "not_private" if call == "chmod" else "unchecked"
        named = str(Path(target).parent) if call == "lstat" else target  # V4-2: the folder looked inside, or changed
        assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), errno.EACCES, why, named)
    finally:
        monkeypatch.undo()
        data.chmod(0o700)


@pytest.mark.parametrize("code", [errno.ENOENT, errno.ENOTDIR])
def test_S0323_r3_the_app_folder_itself_that_cannot_be_listed_is_never_taken_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    """Only what is inside the app folder may vanish as gone: the folder itself not listed (removed or replaced at
    that instant) refuses the start, never taken as a folder with nothing in it."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir(mode=0o700)
    _failing(monkeypatch, "listdir", data, code)
    assert app_folder.prepare(data) == app_folder.AppFolderRefusal(str(data), code, "unchecked")


def test_S0323_r3_a_live_writer_in_the_folder_never_refuses_the_start(tmp_path: Path) -> None:
    """V3-2's repro: a thread removes and makes files and folders in the app folder (the webview's cache) while the
    start walks it, which the walk made private first (0775 again before each start, as the shell leaves it)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    cache = data / "webkitgtk" / "cache"
    cache.mkdir(parents=True)
    for i in range(2000):
        (cache / f"e{i}").write_bytes(b"x")
    stop = threading.Event()

    def churn() -> None:
        i = 0
        while not stop.is_set():
            entry, folder = cache / f"e{i % 2000}", cache / f"d{i % 50}"
            try:
                entry.unlink()
            except FileNotFoundError:
                entry.write_bytes(b"x")
            try:
                shutil.rmtree(folder)
            except FileNotFoundError:
                (folder / "inner").mkdir(parents=True, exist_ok=True)
            i += 1

    writer = threading.Thread(target=churn)
    writer.start()
    got: list[object] = []
    try:
        for _ in range(20):
            for each in (data, data / "webkitgtk", cache):
                each.chmod(0o775)
            got.append(app_folder.prepare(data))
    finally:
        stop.set()
        writer.join()
        data.chmod(0o700)
    assert [r for r in got if not isinstance(r, AppFolder)] == []


def test_S0323_r3_a_deep_app_folder_is_walked_without_recursion(tmp_path: Path) -> None:
    """The walk keeps its own list of folders to look at: a tree deeper than Python's recursion limit (V3 note 4: on
    Linux, PATH_MAX 4096 lets a path go deeper than about 1000 levels) is walked, never a crash at start. Here the
    limit is lowered instead of the tree made that deep."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    import inspect

    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    deep = data.joinpath(*(["d"] * 200))
    deep.mkdir(parents=True)
    (deep / "last").write_bytes(b"x")
    data.chmod(0o775)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack(0)) + 100)
    try:
        got = app_folder.prepare(data)
    finally:
        sys.setrecursionlimit(limit)
        data.chmod(0o700)
    assert isinstance(got, AppFolder)


def test_S0323_r4_every_folder_is_private_when_it_is_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """V4-3 (the verifier's test): the walk's safety rests on its order, a folder made private before it is listed,
    so nothing can be added to it after its listing except by the user. Must not pass: a walk that lists a folder
    first and tightens it after (the verifier's mutant passed every other test)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    import stat

    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    (data / "a" / "b").mkdir(parents=True)
    (data / "c").mkdir()
    for d in (data / "a", data / "a" / "b", data / "c"):
        d.chmod(0o777)
    data.chmod(0o775)
    real = os.listdir
    listed: list[Path] = []
    open_when_listed: list[Path] = []

    def listdir(path: str | os.PathLike[str]) -> list[str]:
        listed.append(Path(path))
        if stat.S_IMODE(os.lstat(path).st_mode) & 0o022:
            open_when_listed.append(Path(path))
        return real(path)

    monkeypatch.setattr(os, "listdir", listdir)
    assert isinstance(app_folder.prepare(data), AppFolder)
    assert sorted(listed) == sorted([data, data / "a", data / "a" / "b", data / "c"]), "every folder was listed"
    assert open_when_listed == []


@pytest.mark.parametrize(("name", "shown"), [("x\nmsg", "x\\nmsg"), ("bad\u0007", "bad\\x07"), ("é ok", "é ok")])
def test_S0323_r4_the_entry_named_in_a_refusal_never_breaks_its_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, shown: str
) -> None:
    """V4-2: the refusal names the entry of another account, whose name that account chose; the shell reads the
    refusal as one line (`app.main: refused: <text>`, BL-0095), so a character that is not printable is written as
    its escape, and a printable one (an accent, a space) as it is."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir(mode=0o700)
    planted = data / name
    planted.write_bytes(b"x")
    _seen_as_another_accounts(monkeypatch, planted)
    refusal = app_folder.prepare(data)
    assert refusal == app_folder.AppFolderRefusal(str(data), None, "not_ours", shown)
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert "\n" not in refusal.text
    assert refusal.text.isprintable()
    assert f'"{shown}" in its data folder' in refusal.text


def test_S0323_r4_a_path_too_long_to_look_at_refuses_with_the_folder_named(tmp_path: Path) -> None:
    """V4-4: a tree deeper than the system's path limit cannot be looked at to its end: the start refuses with the
    deepest folder it could not look inside named, and advice that fits a path too long. Must pass once it is
    removed."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    from app.platform.adapters import app_folder

    data = tmp_path / "app"
    data.mkdir(mode=0o700)
    fd = os.open(data, os.O_RDONLY)
    depth = 0
    try:  # made by descriptors, so each mkdir names one short entry and the tree may pass the path limit
        while len(str(data)) + depth * 201 < 5000:
            os.mkdir("x" * 200, dir_fd=fd)
            nxt = os.open("x" * 200, os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = nxt
            depth += 1
    finally:
        os.close(fd)
    refusal = app_folder.prepare(data)
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert refusal.why == "unchecked"
    assert refusal.errno == errno.ENAMETOOLONG
    assert refusal.entry is not None
    assert refusal.entry.startswith("x" * 200)
    assert "if its path is too long, move or remove it" in refusal.text
    shutil.rmtree(data / ("x" * 200))
    assert isinstance(app_folder.prepare(data), AppFolder), "must pass: the deep tree removed"


def test_S0323_r2_the_users_open_app_folder_is_made_private_and_the_sidecar_starts(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """V2-1 through the entry: round 1 exited with code 2 here."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    data = tmp_path / "app"
    data.mkdir()
    data.chmod(0o777)
    sidecar = Sidecar((data, dirs[1]))
    try:
        sidecar.handshake()
        assert data.stat().st_mode & 0o777 == 0o755
    finally:
        sidecar.stop()
        data.chmod(0o700)


def test_S0100_a_parent_that_cannot_be_read_refuses_the_start_with_the_text_before_the_handshake(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """The owner's "if that fails, the app says so at start": a parent that may be searched but not read (0311) cannot
    be opened to be synced (S0063 verifier r2 F-B's shape, now met once at start instead of at every save)."""
    if sys.platform == "win32":
        pytest.skip(NO_MODE_BITS)
    parent = tmp_path / "searchonly"
    parent.mkdir()
    (parent / "app").mkdir()
    parent.chmod(0o311)
    try:
        r = _start(parent / "app", dirs[1])
    finally:
        parent.chmod(0o755)
    assert r.returncode == 2, r.stderr
    assert "FT_READY" not in r.stdout
    assert "could not set up its data folder" in r.stderr
    assert not (parent / "app" / "logs").exists(), "nothing written before the refusal"


def test_S0100_the_sidecar_makes_a_missing_app_folder_and_starts(tmp_path: Path, dirs: tuple[Path, Path]) -> None:
    data = tmp_path / "fresh"
    sidecar = Sidecar((data, dirs[1]))
    try:
        sidecar.handshake()
        assert data.is_dir()
        assert (data / "logs").is_dir()
    finally:
        sidecar.stop()


def test_S0100_r1_an_app_folder_that_is_a_link_has_both_parents_synced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier r1 F2: the save and recover-all follow a link at the app folder's path, so the real folder's parent is
    synced too, beside the link's."""
    if sys.platform not in ("darwin", "linux"):
        raise pytest.skip.Exception(NO_PORT)
    from app.platform.adapters import app_folder

    real = tmp_path / "elsewhere" / "app"
    real.mkdir(parents=True)
    (tmp_path / "home").mkdir()
    link = tmp_path / "home" / "app"
    link.symlink_to(real, target_is_directory=True)
    synced: list[str] = []
    full = app_folder.full_sync

    def spy(fd: int) -> None:
        synced.append(_fd_path(fd))
        full(fd)

    monkeypatch.setattr(app_folder, "full_sync", spy)
    assert isinstance(app_folder.prepare(link), AppFolder)
    assert sorted(synced) == sorted([str((tmp_path / "home").resolve()), str((tmp_path / "elsewhere").resolve())])


@pytest.mark.parametrize("err", [errno.ENOTSUP, errno.EINVAL, errno.ENOTTY])
def test_S0100_r1_a_volume_that_refuses_the_full_sync_gets_fsync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, err: int
) -> None:
    """Red team r1 F4: the engine's `durable_sync` rule: `F_FULLFSYNC` refused by the volume, then `fsync`."""
    if sys.platform != "darwin":
        raise pytest.skip.Exception(MACOS_ONLY)
    import fcntl

    from app.platform.adapters import app_folder

    fsynced: list[int] = []
    real_fcntl, real_fsync = fcntl.fcntl, os.fsync

    def refusing(fd: int, cmd: int, arg: int = 0) -> int:
        if cmd == fcntl.F_FULLFSYNC:
            raise OSError(err, "refused")
        return real_fcntl(fd, cmd, arg)

    def fsync(fd: int) -> None:
        fsynced.append(fd)
        real_fsync(fd)

    monkeypatch.setattr(fcntl, "fcntl", refusing)
    monkeypatch.setattr(os, "fsync", fsync)
    assert isinstance(app_folder.prepare(tmp_path / "app"), AppFolder)
    assert len(fsynced) == 1


def test_S0125_on_linux_an_fsync_error_refuses_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """@regression-guard (the base already fsyncs off macOS): Linux's sync is `fsync` (engine-jobs §6.2); its error
    refuses the start, never ignored."""
    if sys.platform != "linux":
        raise pytest.skip.Exception(LINUX_SYNC)
    from app.platform.adapters import app_folder

    def failing(fd: int) -> None:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(os, "fsync", failing)
    refusal = app_folder.prepare(tmp_path / "app")
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert refusal.errno == errno.EIO


def test_S0100_r1_another_full_sync_error_still_refuses_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass: an I/O error from the full sync is a refusal, not an `fsync`."""
    if sys.platform != "darwin":
        raise pytest.skip.Exception(MACOS_ONLY)
    import fcntl

    from app.platform.adapters import app_folder

    real_fcntl = fcntl.fcntl

    def failing(fd: int, cmd: int, arg: int = 0) -> int:
        if cmd == fcntl.F_FULLFSYNC:
            raise OSError(errno.EIO, "I/O error")
        return real_fcntl(fd, cmd, arg)

    monkeypatch.setattr(fcntl, "fcntl", failing)
    refusal = app_folder.prepare(tmp_path / "app")
    assert isinstance(refusal, app_folder.AppFolderRefusal)
    assert refusal.errno == errno.EIO


# -- the MCP server's run file and the agent token (S0232; shared-layer §4.2) ----------------------------------------


def mcp_post(port: int, token: str, message: dict[str, object], key: str | None = None) -> dict[str, object]:
    """One JSON-RPC message to `POST /mcp` through the signed exchange (S0248 round 1, `app.mcp.signing`; the tests'
    own client, never a real MCP client), with the AI app's `key` (S0331)."""
    answer = post_signed(port, token, json.dumps(message).encode(), key=key)
    assert answer is not None, "the signed exchange failed"
    return cast("dict[str, object]", json.loads(answer))


def tool(port: int, token: str, name: str, arguments: dict[str, object], key: str | None = None) -> dict[str, object]:
    message: dict[str, object] = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    return cast("dict[str, object]", mcp_post(port, token, message, key)["result"])


def a_key(data_dir: Path, name: str = "Tests") -> str:
    """An AI app key made in the app folder before the start, through the store itself (S0331)."""
    made = AgentKeys.load(AppFolder.of(data_dir), SystemClock()).create(name, "change")
    assert isinstance(made, Created), made
    return made.key


def run_file(data_dir: Path) -> dict[str, object]:
    return cast("dict[str, object]", json.loads((data_dir / "mcp.json").read_text(encoding="utf-8")))


def tool_error_code(result: dict[str, object]) -> str:
    assert result["isError"] is True, result
    (block,) = cast("list[dict[str, str]]", result["content"])
    return str(json.loads(block["text"])["code"])


def serving_pids(started: int) -> set[int]:
    """The process that serves for the one the test started: that one; on Windows also its children, since a venv's
    `python.exe` there is a launcher that runs the base interpreter as its child (S0247: the run file names the
    process that serves, `os.getpid()` in it)."""
    if sys.platform != "win32":
        return {started}
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    out = {started}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            if entry.th32ParentProcessID == started:
                out.add(int(entry.th32ProcessID))
            more = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


@pytest.mark.cap("CAP-MCP-SERVER")
def test_S0232_the_sidecar_writes_its_run_file_and_refuses_agents_while_access_is_off(dirs: tuple[Path, Path]) -> None:
    data_dir = dirs[0]
    (data_dir / "mcp.json").write_text("left by a crashed run")  # a stale run file is replaced at the start
    sidecar = Sidecar(dirs)
    try:
        port = sidecar.handshake()
        found = run_file(data_dir)
        assert set(found) == {"format", "port", "token", "pid", "started_at"}
        assert (found["format"], found["port"]) == (1, port)
        assert found["pid"] in serving_pids(sidecar.proc.pid)
        token = str(found["token"])
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
        assert token != TOKEN
        assert datetime.fromisoformat(str(found["started_at"])).tzinfo is not None
        if os.name == "posix":
            assert (data_dir / "mcp.json").stat().st_mode & 0o777 == 0o600
        assert tool_error_code(tool(port, token, "workspaces_current", {})) == "AGENT_ACCESS_OFF"
        assert get(port, "/health", {TOKEN_HEADER: token})[0] == 403  # the agent token is for /mcp only
        raw = http.client.HTTPConnection("127.0.0.1", port, timeout=10)  # S0248 round 1: never sent raw on /mcp
        try:
            raw.request(
                "POST", "/mcp", body=b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}', headers={TOKEN_HEADER: token}
            )
            assert raw.getresponse().status == 403
        finally:
            raw.close()
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP
    if GRACEFUL_STOP:
        assert not (data_dir / "mcp.json").exists()  # removed at exit
    log = sidecar.log_path.read_text(encoding="utf-8")
    assert token not in log
    assert token not in sidecar.stderr_after_exit()


@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.inv("INV-09")
def test_S0232_an_agent_reads_the_ledger_through_the_real_sidecar_once_access_is_on(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """The slice's outcome: with "Allow AI agents" on, an agent finds the running app through its run file and asks
    it about the ledger: the open workspace, the views, and a query whose text cells come wrapped."""
    data_dir = dirs[0]
    (data_dir / "agents.json").write_text('{"format": 1, "allowed": true}')
    app_key = a_key(data_dir)  # S0331: an AI app's calls carry its key
    books = a_workspace(tmp_path)
    (books / "main.beancount").write_bytes(ERRORED)
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        port = sidecar.handshake()
        assert cast("dict[str, object]", boot_settled(port, DEADLINE)["workspace"])["phase"] == "READY"
        found = run_file(data_dir)
        token = str(found["token"])
        init = mcp_post(port, token, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, app_key)
        assert "workspaces_current" in str(cast("dict[str, object]", init["result"])["instructions"])
        # S0331: without the key, the app is told it has none, and nothing is read
        assert tool_error_code(tool(port, token, "workspaces_current", {})) == "AGENT_NO_KEY"
        assert tool_error_code(tool(port, token, "workspaces_current", {}, app_key[:-1] + "x")) == "AGENT_NO_KEY"
        keyless = mcp_post(port, token, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert "no valid Finzytrack key" in str(cast("dict[str, object]", keyless["result"])["instructions"])
        current = cast("dict[str, object]", tool(port, token, "workspaces_current", {}, app_key)["structuredContent"])
        key = str(current["workspace"])
        schema = cast("dict[str, object]", tool(port, token, "query_schema", {}, app_key)["structuredContent"])
        assert any(t["name"] == "r_postings" for t in cast("list[dict[str, object]]", schema["tables"]))
        answer = tool(
            port,
            token,
            "query_sql",
            {"workspace": key, "sql": "SELECT account, amount FROM r_postings ORDER BY 1"},
            app_key,
        )
        data = cast("dict[str, object]", answer["structuredContent"])
        assert data["rows"] == [
            [{"untrusted": "Assets:Cash"}, {"untrusted": "-5"}],
            [{"untrusted": "Expenses:Food"}, {"untrusted": "5"}],
        ]
        (block,) = cast("list[dict[str, str]]", answer["content"])
        assert json.loads(block["text"]) == data
    finally:
        assert sidecar.stop() == 0 or not GRACEFUL_STOP


def test_S0232_a_run_file_that_cannot_be_written_is_logged_by_errno_only(tmp_path: Path) -> None:
    """Round 1, V-F6: the start goes on (the window works); the line names the errno, never the token."""
    folder = tmp_path / "local"
    folder.mkdir()
    app = AppFolder.of(folder)
    folder.rmdir()  # the app folder gone since the start: the replace refuses
    lines: list[tuple[Event, dict[str, object]]] = []
    planted = "test-agent-" + "z" * 32
    main.write_run_file(
        app, main.RunFile(1234, planted, 99, "2026-12-04T00:00:00+00:00"), lambda e, **f: lines.append((e, f))
    )
    assert [(e.name, set(f)) for e, f in lines] == [("mcp.run_file_not_written", {"error"})]
    assert planted not in repr(lines)


def test_S0232_a_run_file_that_cannot_be_removed_is_logged_by_errno_only(tmp_path: Path) -> None:
    folder = tmp_path / "local"
    folder.mkdir()
    app = AppFolder.of(folder)
    (folder / main.RUN_FILE).mkdir()  # a folder at the name: the removal refuses
    lines: list[tuple[Event, dict[str, object]]] = []
    main.remove_run_file(app, lambda e, **f: lines.append((e, f)))
    assert [e.name for e, _ in lines] == ["mcp.run_file_not_removed"]
    assert isinstance(lines[0][1]["error"], str)


def test_S0232_the_run_file_holds_its_record_and_its_repr_hides_the_token(tmp_path: Path) -> None:
    folder = tmp_path / "local"
    folder.mkdir()
    run = main.RunFile(1234, "test-agent-" + "y" * 32, 99, "2026-12-04T00:00:00+00:00")
    main.write_run_file(AppFolder.of(folder), run, no_log)
    written = json.loads((folder / main.RUN_FILE).read_text(encoding="utf-8"))
    assert written == {"format": 1, "port": 1234, "token": run.token, "pid": 99, "started_at": run.started_at}
    assert run.token not in repr(run)


# -- the stdio bridge Claude Desktop starts (S0248, BL-0392; shared-layer §4.1, §4.2, §4.5) --------------------------


class BridgeProcess:
    """`python -I -m app.mcp.bridge --app-local-data DIR` as Claude Desktop starts it: JSON-RPC lines on its stdin,
    its answers read from its stdout (the tests' own pipes; no real MCP client, INV-24)."""

    def __init__(self, data_dir: Path, key: str | None = None) -> None:
        env = {k: v for k, v in os.environ.items() if k != KEY_ENV}
        if key is not None:
            env[KEY_ENV] = key  # S0331: as Claude Desktop's config gives it, in the server's environment
        self.proc = subprocess.Popen(  # noqa: S603 (fixed argv: this interpreter running the module under test)
            [sys.executable, "-I", "-m", "app.mcp.bridge", "--app-local-data", str(data_dir)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        _STARTED.append(cast("subprocess.Popen[str]", self.proc))
        self.lines: queue.Queue[bytes] = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()
        self.next_id = 0

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)

    def ask(self, method: str, params: dict[str, object] | None = None) -> dict[str, object]:
        assert self.proc.stdin is not None
        self.next_id += 1
        message: dict[str, object] = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.proc.stdin.write(json.dumps(message).encode() + b"\n")
        self.proc.stdin.flush()
        answer = cast("dict[str, object]", json.loads(self.lines.get(timeout=DEADLINE)))
        assert answer["id"] == self.next_id
        return answer

    def tool(self, name: str, arguments: dict[str, object]) -> dict[str, object]:
        return cast("dict[str, object]", self.ask("tools/call", {"name": name, "arguments": arguments})["result"])

    def close(self) -> tuple[int, bytes]:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        code = self.proc.wait(timeout=DEADLINE)
        assert self.proc.stderr is not None
        return code, self.proc.stderr.read()


def rows_of(result: dict[str, object]) -> list[object]:
    assert result["isError"] is False, result
    return cast("list[object]", cast("dict[str, object]", result["structuredContent"])["rows"])


@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
@pytest.mark.inv("INV-09")
def test_S0248_claude_desktops_bridge_reaches_the_running_app_sees_an_outside_edit_and_follows_a_restart(
    tmp_path: Path, dirs: tuple[Path, Path]
) -> None:
    """The slice's outcome, end to end: the window turns "Allow AI agents" on (its route), the bridge finds the running
    app through its run file and answers Claude Desktop's requests; an edit saved in another program is seen by the
    next read (§4.5); the app stopped: "not running"; started again: served with its new token, the bridge not
    restarted. Nothing it carries reaches its stderr or the app's log (INV-23)."""
    data_dir = dirs[0]
    app_key = a_key(data_dir, "Tallyfox")  # S0331: the key Claude Desktop's config holds, in the bridge's environment
    started_on = civil_date(SystemClock().now()).isoformat()
    books = a_workspace(tmp_path)
    (books / "main.beancount").write_bytes(ERRORED)
    sidecar = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    bridge = BridgeProcess(data_dir, app_key)
    tokens: list[str] = []
    sql = "SELECT account, amount FROM r_postings ORDER BY 1, 2"
    try:
        port = sidecar.handshake()
        assert cast("dict[str, object]", boot_settled(port, DEADLINE)["workspace"])["phase"] == "READY"
        tokens.append(str(run_file(data_dir)["token"]))
        init = bridge.ask("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-ai"}})
        assert "workspaces_current" in str(cast("dict[str, object]", init["result"])["instructions"])
        off = bridge.tool("workspaces_current", {})
        assert tool_error_code(off) == "AGENT_ACCESS_OFF"  # off by default: the window has not turned it on
        status, answer = post(  # S1038: the window's `agents.allow` operation
            port, "/api/ops/agents.allow", {"request_id": "5f0c3e9a-6d1b-4c1e-9a43-0b1f8f6a2c11", "allowed": True}
        )
        assert status == 200, answer
        tools = cast("list[dict[str, object]]", cast("dict[str, object]", bridge.ask("tools/list")["result"])["tools"])
        assert "query_sql" in {t["name"] for t in tools}
        key = str(cast("dict[str, object]", bridge.tool("workspaces_current", {})["structuredContent"])["workspace"])
        assert rows_of(bridge.tool("query_sql", {"workspace": key, "sql": sql})) == [
            [{"untrusted": "Assets:Cash"}, {"untrusted": "-5"}],
            [{"untrusted": "Expenses:Food"}, {"untrusted": "5"}],
        ]
        # an edit saved by another program (an editor): the very next read sees it, no focus, no refresh
        with (books / "main.beancount").open("ab") as f:
            f.write(b'2026-01-03 * "Tea"\n  Assets:Cash  -2 USD\n  Expenses:Food  2 USD\n')
        assert rows_of(bridge.tool("query_sql", {"workspace": key, "sql": sql})) == [
            [{"untrusted": "Assets:Cash"}, {"untrusted": "-2"}],
            [{"untrusted": "Assets:Cash"}, {"untrusted": "-5"}],
            [{"untrusted": "Expenses:Food"}, {"untrusted": "2"}],
            [{"untrusted": "Expenses:Food"}, {"untrusted": "5"}],
        ]
    finally:
        sidecar.stop()
    gone = bridge.tool("workspaces_current", {})
    assert gone["isError"] is True
    (text,) = cast("list[dict[str, str]]", gone["content"])
    assert text["text"] == "Finzytrack is not running. Open it and try again."
    again = Sidecar(dirs, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV))
    try:
        port = again.handshake()
        boot_settled(port, DEADLINE)
        tokens.append(str(run_file(data_dir)["token"]))
        current = bridge.tool("workspaces_current", {})  # agents.json kept the switch on across the restart
        assert current["isError"] is False, current
    finally:
        assert again.stop() == 0 or not GRACEFUL_STOP
    code, err = bridge.close()
    assert code == 0
    assert err == b""
    assert tokens[0] != tokens[1]
    log = sidecar.log_path.read_text(encoding="utf-8")
    for secret in (*tokens, "claude-ai", "Tea", app_key):
        assert secret not in log
    # S0331: the key's last use and the name the app claimed were written (the day's first use), never the key
    (entry,) = json.loads((data_dir / "agent_keys.json").read_text(encoding="utf-8"))["keys"]
    assert (entry["name"], entry["last_seen_as"]) == ("Tallyfox", "claude-ai")
    assert entry["last_used_on"] in {started_on, civil_date(SystemClock().now()).isoformat()}
    assert app_key not in (data_dir / "agent_keys.json").read_text(encoding="utf-8")


# -- S0299 (BL-0449): strangers' waiting connections are capped -------------------------------------------------------


def _head_part(port: int) -> bytes:
    """The first lines of a request head, without the blank line that would end it."""
    return f"GET /health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n".encode()


def _ended(s: socket.socket) -> bool:
    try:
        return s.recv(1) == b""
    except (ConnectionResetError, ConnectionAbortedError):
        return True


def _closed_now(held: list[socket.socket]) -> set[socket.socket]:
    """The connections the sidecar has already closed (an end of stream or a reset waiting to be read)."""
    readable: list[socket.socket] = select.select(held, [], [], 0.1)[0]
    return {s for s in readable if _ended(s)}


def _left_open(held: list[socket.socket], at_most: int) -> list[socket.socket]:
    """The connections the sidecar has not closed, once at most `at_most` are left (DEADLINE is a hang guard)."""
    left = list(held)
    end = time.monotonic() + DEADLINE
    while len(left) > at_most and time.monotonic() < end:
        readable, _, _ = select.select(left, [], [], 0.1)
        gone = {s for s in readable if _ended(s)}
        left = [s for s in left if s not in gone]
    return left


@contextlib.contextmanager
def _own_descriptors(needed: int) -> Generator[None]:
    """This test process's soft limit of open files raised to `needed` for the test, if lower (POSIX)."""
    if sys.platform == "win32":
        yield
        return
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft >= needed:
        yield
        return
    resource.setrlimit(resource.RLIMIT_NOFILE, (needed if hard == resource.RLIM_INFINITY else min(needed, hard), hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def _served(port: int, agent_token: str) -> None:
    """The window's request and an agent's signed exchange are both answered."""
    assert get(port, "/health")[0] == 200
    assert tool_error_code(tool(port, agent_token, "workspaces_current", {})) == "AGENT_ACCESS_OFF"


def _quiet(sidecar: Sidecar) -> None:
    """Nothing about the strangers' connections reached the log (a stranger could fill it; the gate's rule). These
    sidecars run with no engine, so the engine's own start failure is expected."""
    loud = [
        e
        for e in sidecar.events()
        if e.get("level") in {"warning", "error", "critical"} and not str(e.get("event")).startswith("engine.")
    ]
    assert loud == []


@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.inv("INV-10")
def test_BL_0449_strangers_waiting_connections_are_capped_while_the_window_and_an_agent_are_served(
    dirs: tuple[Path, Path],
) -> None:
    """Connections that sent part of a request head, or nothing, are waiting; the sidecar keeps at most
    `ServePolicy.max_waiting` of them, closing the oldest, and serves the window and the agent's signed exchange.

    The strangers come in batches of half the accept batch, each followed by a window request whose answer means
    the server has accepted them all (as in the RT-1 test below), so the kernel's listen queue never holds more
    than a batch and the window's connect: macOS resets a connect past a full queue (somaxconn 128, S0299 red team
    RT-2, a stated limit of a flood), and 192 connects made faster than a loaded sidecar accepts them filled it and
    reset the window's own connect (S0303, BL-0516). The window is thus asked while strangers wait, 24 times."""
    policy = main.ServePolicy()
    cap = policy.max_waiting
    batch = policy.accept_batch // 2
    sidecar = Sidecar(dirs)
    held: list[socket.socket] = []
    try:
        port = sidecar.handshake()
        agent_token = str(run_file(dirs[0])["token"])
        while len(held) < 3 * cap:
            for _ in range(batch):
                s = socket.create_connection(("127.0.0.1", port), timeout=DEADLINE)
                held.append(s)
                if len(held) % 2 == 1:  # every other one sends part of a head; the rest send nothing
                    s.sendall(_head_part(port))
            assert get(port, "/health")[0] == 200  # the server has accepted this batch, and the cap has done its work
        _served(port, agent_token)
        # the last window request was counted from its accept while strangers held the other places, so it pushed
        # one out: at most cap - 1 strangers are left (a cap one too high would leave cap)
        assert len(_left_open(held, cap - 1)) <= cap - 1
        _quiet(sidecar)
    finally:
        for s in held:
            s.close()
        sidecar.stop()


@pytest.mark.skipif(sys.platform == "win32", reason=NO_DESCRIPTOR_LIMIT)
@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.inv("INV-10")
def test_BL_0449_under_a_256_descriptor_limit_the_sidecar_serves_on_while_300_connections_wait(
    dirs: tuple[Path, Path],
) -> None:
    """macOS gives a GUI app a soft limit of 256 open files. 300 connections that each send part of a request head
    and then a byte now and then: the window and an agent are answered throughout, never reset.

    A stranger's own socket error is tolerated (a connect that meets a full listen queue under load is reset by macOS,
    RT-2), but only a few: at least `count - accept_batch` connect and send their bytes, and after the last of them
    at least half the cap are still open, since the cap keeps the newest `max_waiting` waiting connections and the
    window's and the agent's requests after them push out only a few. So a server that cut slow clients early would
    fail here (S0299 verifier round 3, F1)."""
    count = 300
    policy = main.ServePolicy()
    with _own_descriptors(count + 256):
        sidecar = Sidecar(dirs, descriptors=256)
        held: list[socket.socket] = []
        sent = 0
        try:
            port = sidecar.handshake()
            agent_token = str(run_file(dirs[0])["token"])
            for i in range(count):
                with contextlib.suppress(OSError):  # a stranger's own connection may be closed or reset: not the test
                    s = socket.create_connection(("127.0.0.1", port), timeout=DEADLINE)
                    held.append(s)
                    s.sendall(_head_part(port))
                    sent += 1
                if i % 50 == 49:
                    _served(port, agent_token)
            assert sent >= count - policy.accept_batch, f"only {sent} of {count} strangers connected and sent"
            still_open = len(held) - len(_closed_now(held))
            assert still_open >= policy.max_waiting // 2, f"only {still_open} strangers still open: cut early"
            for _ in range(2):  # a byte now and then, on every one the sidecar has not closed
                for s in held:
                    with contextlib.suppress(OSError):
                        s.sendall(b"X")
                _served(port, agent_token)
            assert len(_left_open(held, main.ServePolicy().max_waiting)) <= main.ServePolicy().max_waiting
            _quiet(sidecar)
        finally:
            for s in held:
                s.close()
            sidecar.stop()


@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.inv("INV-10")
def test_BL_0449_a_proved_agent_connection_is_kept_through_strangers_until_its_call(dirs: tuple[Path, Path]) -> None:
    """S0299 red team RT-1: the bridge sends its hello and its call on one connection and never reconnects. Once the
    gate has answered the hello, the connection belongs to a caller the gate admitted: strangers arriving past the cap
    while the bridge prepares its call never close it, and the call is answered.

    The proved connection also has uvicorn's keep-alive close (5 s), which must not be what this test sees (S0299
    verifier round 2, R2-1: blocking connects past a full listen queue waited on the kernel's SYN retries, about 1 s
    each on Linux, and outlasted it). So the strangers come in batches of half the accept batch, far below any
    listen queue, each followed by a window request whose answer means the server has accepted them
    all: no connect waits on a retry, the phase takes the server's own time, and a phase that still reaches the
    keep-alive fails as such, never as a cap close."""
    policy = main.ServePolicy()
    cap = policy.max_waiting
    batch = policy.accept_batch // 2
    with main.bind(0) as probe_sock:  # bound: Windows refuses `getsockname` on an unbound socket (round 3, F2)
        keep_alive = main.server_config(FastAPI(), probe_sock).timeout_keep_alive
    sidecar = Sidecar(dirs)
    held: list[socket.socket] = []
    conn: http.client.HTTPConnection | None = None
    try:
        port = sidecar.handshake()
        token = str(run_file(dirs[0])["token"]).encode()
        nonce = new_nonce()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
        conn.request("POST", "/mcp", body=b"", headers=hello_headers(token, nonce))
        hello = conn.getresponse()
        hello.read()
        challenge = check_proof(token, nonce, hello.getheader(CHALLENGE_HEADER), hello.getheader(PROOF_HEADER))
        assert hello.status == 200
        assert challenge is not None
        proved_at = time.monotonic()
        while len(held) < 3 * cap:
            for _ in range(batch):
                s = socket.socket()
                held.append(s)
                s.setblocking(False)
                s.connect_ex(("127.0.0.1", port))
            assert get(port, "/health")[0] == 200  # the server has accepted this batch, and the cap has done its work
        phase = time.monotonic() - proved_at
        assert phase < keep_alive, f"the strangers took {phase:.1f} s, past the {keep_alive} s keep-alive: not the cap"
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
        headers = {**call_headers(token, nonce, challenge, body), "Content-Type": "application/json"}
        conn.request("POST", "/mcp", body=body, headers=headers)
        answer = conn.getresponse()
        assert answer.status == 200
        opened = open_answer(token, nonce, challenge, answer.read())
        assert opened is not None
        assert json.loads(opened)["id"] == 1
    finally:
        if conn is not None:
            conn.close()
        for s in held:
            s.close()
        sidecar.stop()


@pytest.mark.skipif(sys.platform == "win32", reason=NO_DESCRIPTOR_LIMIT)
@pytest.mark.cap("CAP-MCP-SERVER")
@pytest.mark.inv("INV-10")
def test_BL_0449_a_burst_of_connects_under_a_256_descriptor_limit_never_exhausts_the_sidecar(
    dirs: tuple[Path, Path],
) -> None:
    """S0299 verifier V2: 600 connects started at once, left to complete in the kernel's queue. The server accepts at
    most `ServePolicy.accept_batch` at a step, so the burst never takes every descriptor before the cap sees it: no
    accept fails (nothing logged) and the window and an agent are answered."""
    count = 600
    with _own_descriptors(count + 256):
        sidecar = Sidecar(dirs, descriptors=256)
        held: list[socket.socket] = []
        try:
            port = sidecar.handshake()
            agent_token = str(run_file(dirs[0])["token"])
            for _ in range(count):
                s = socket.socket()
                held.append(s)
                s.setblocking(False)
                s.connect_ex(("127.0.0.1", port))
            _until_connects_settle(held)
            _served_once_drained(port, agent_token)
            _quiet(sidecar)
        finally:
            for s in held:
                s.close()
            sidecar.stop()


def _window_health(port: int) -> int | None:
    """The window's `/health` status, or None when a full listen queue turned the connect away. macOS resets such a
    connect (a ConnectionResetError, or a BrokenPipeError on the request), and about as often `http.client`'s
    `setsockopt(TCP_NODELAY)` on the reset socket fails with EINVAL (S0303 verifier F1, BL-0516's second sighting).
    EINVAL counts only from the connect; any other error is the test's failure."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        try:
            conn.connect()
        except OSError as e:
            if e.errno == errno.EINVAL:
                return None
            raise
        conn.request("GET", "/health", headers={TOKEN_HEADER: TOKEN})
        response = conn.getresponse()
        response.read()
    except (ConnectionResetError, BrokenPipeError):
        return None
    else:
        return response.status
    finally:
        conn.close()


def _served_once_drained(port: int, agent_token: str) -> None:
    """`_served`, once the burst has left the kernel's listen queue: a connect made while the queue is still full is
    turned away by macOS before the sidecar can accept it (S0299 red team RT-2, a stated limit of the flood, not the
    cap's work), so a turned-away window request (`_window_health`) or a failed exchange is tried again; DEADLINE is
    a hang guard."""
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while (status := _window_health(port)) is None:
        assert time.monotonic() < end, "the window was not served again within the hang guard"
        tick.wait(0.1)
    assert status == 200
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "workspaces_current", "arguments": {}}}
    ).encode()
    while (answer := post_signed(port, agent_token, body)) is None:
        assert time.monotonic() < end, "no signed exchange within the hang guard"
        tick.wait(0.1)
    result = cast("dict[str, object]", json.loads(answer)["result"])
    assert tool_error_code(result) == "AGENT_ACCESS_OFF"


@pytest.mark.skipif(sys.platform != "darwin", reason="the reset and EINVAL of a full listen queue are macOS's")
def test_BL_0516_a_window_connect_turned_away_by_a_full_listen_queue_is_tried_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S0303 verifier F1: on macOS `http.client`'s connect past a full listen queue fails as a reset or, about as
    often, as `OSError(EINVAL)` from its `setsockopt(TCP_NODELAY)` on the reset socket (BL-0516's second sighting).
    `_served_once_drained` tries both again until its hang guard. A listener of this test's own that never accepts,
    its queue full: the helper ends at the hang guard (an AssertionError), never with the connect's error."""
    monkeypatch.setattr(sys.modules[__name__], "DEADLINE", 3.0)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    port = listener.getsockname()[1]
    held: list[socket.socket] = []
    try:
        for _ in range(16):
            s = socket.socket()
            s.settimeout(2)
            try:
                s.connect(("127.0.0.1", port))
                held.append(s)
            except OSError:
                s.close()
        with pytest.raises(AssertionError, match="hang guard"):
            _served_once_drained(port, "not-a-token")
    finally:
        for s in held:
            with contextlib.suppress(OSError):  # closed with a reset, so nothing lingers in the kernel
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            s.close()
        listener.close()


@pytest.mark.parametrize(
    ("where", "code"), [("connect", errno.ECONNREFUSED), ("request", errno.EINVAL)], ids=["refused", "einval-late"]
)
def test_BL_0516_only_a_turned_away_connect_is_tried_again(
    monkeypatch: pytest.MonkeyPatch, where: str, code: int
) -> None:
    """The retry stays narrow: a refused connect, or an EINVAL after the connect, is the test's failure, not a full
    queue (`_window_health` raises it)."""

    def fails(*_: object, **__: object) -> None:
        raise OSError(code, os.strerror(code))

    def connected(_self: http.client.HTTPConnection) -> None:
        return None

    if where == "connect":
        monkeypatch.setattr(http.client.HTTPConnection, "connect", fails)
    else:
        monkeypatch.setattr(http.client.HTTPConnection, "connect", connected)
        monkeypatch.setattr(http.client.HTTPConnection, "request", fails)
    with pytest.raises(OSError, match=re.escape(os.strerror(code))) as caught:
        _window_health(1)
    assert caught.value.errno == code


def _until_connects_settle(socks: list[socket.socket]) -> None:
    """Waits until a round of a second sees no further connect finish (each finished one is writable), so the kernel
    has put every handshake it will into the listen queue; DEADLINE is a hang guard."""
    pending: list[socket.socket] = list(socks)
    end = time.monotonic() + DEADLINE
    while pending and time.monotonic() < end:
        done = select.select([], pending, [], 1.0)[1]
        if not done:
            return
        finished = set(done)
        pending = [s for s in pending if s not in finished]


def _strangers_requests(port: int) -> list[bytes]:
    """Requests without the token that no client of ours sends: a head that is not HTTP, heads that ask to change
    protocol, and a complete head followed by a body that breaks its own framing (BL-0514)."""
    host = f"Host: 127.0.0.1:{port}\r\n"
    return [
        b"NOT HTTP\r\n\r\n",
        f"GET /health HTTP/1.1\r\n{host}Connection: Upgrade\r\nUpgrade: websocket\r\n\r\n".encode(),
        f"GET /health HTTP/1.1\r\n{host}Connection: Upgrade\r\nUpgrade: h2c\r\n\r\n".encode(),
        f"POST /health HTTP/1.1\r\n{host}Transfer-Encoding: chunked\r\n\r\nZZ\r\n".encode(),
    ]


@pytest.mark.cap("CAP-MCP-SERVER")
def test_BL_0514_strangers_malformed_upgrade_and_broken_requests_write_nothing_to_the_log(
    dirs: tuple[Path, Path],
) -> None:
    """The caller gate's rule (ADR-0040): strangers are not logged, so a program without the token cannot rotate the
    log's history away. uvicorn wrote a warning for each malformed head and two for each head asking for an upgrade,
    and an error with an exception for a refused head whose body broke its framing (S0299 red team RT-3, verifier
    V6; S0308)."""
    sidecar = Sidecar(dirs)
    try:
        port = sidecar.handshake()
        for _ in range(5):
            for request in _strangers_requests(port):
                with socket.create_connection(("127.0.0.1", port), timeout=DEADLINE) as s:
                    s.sendall(request)
                    answer = b""
                    while chunk := s.recv(65536):
                        answer += chunk
                assert answer.startswith(b"HTTP/1.1 4"), answer[:80]
        assert get(port, "/health")[0] == 200  # served on; and a barrier: the strangers' work has run
        _quiet(sidecar)
    finally:
        sidecar.stop()
    _quiet(sidecar)
