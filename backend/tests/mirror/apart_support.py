"""Help for the tests of the processes a recipe's SQL is checked and run in (`app.mirror.apart`; S2514 fix round 2)."""

# ruff: noqa: S608 (fixed texts, joined here)

from __future__ import annotations

import base64
import contextlib
import os
import sqlite3
import subprocess
import sys
import threading
import time
import zlib
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Final, cast

import pytest

from app.mirror import apart
from app.mirror.apart import SqlChildren
from app.mirror.query import UserSql
from app.mirror.run_apart import Answer, RunSql
from app.mirror.schema_only import Passed
from app.platform.observability.events import SQL_CHILD_FAILED
from tests.api.support import RecordingLog

TODAY: Final = date(2026, 12, 31)
"""The runs' civil day."""

SOON: Final = 30.0
"""Seconds that are soon for a slow machine, and nothing beside what the statements below would take."""

ONE_STEP: Final = (
    "WITH a AS MATERIALIZED (SELECT replace(hex(zeroblob(120000)), '0', 'z') AS x),"
    " b AS MATERIALIZED (SELECT replace(hex(zeroblob(10000)), '0', 'b') || 'z' AS y) SELECT "
    + " + ".join(["length(trim(x, y))"] * 50)
    + " AS n FROM a, b"
)
"""Fifty calls in one row, each a single step of SQLite of many seconds (12 s here): it never looks at the clock."""


COMMAND_LINE: Final = 30_000
"""Characters a stand-in's script may have: Windows takes 32,767 for the whole command line, Linux far more."""


def passed(sql: str) -> Passed:
    """`sql` as the gate passes it; a test that asks what the run itself refuses forges a pass with this."""
    return Passed(UserSql(sql), ())


def ask(run: RunSql, sql: str, **more: Any) -> Answer:
    given: dict[str, Any] = {"rows": 10_000, "room": 64 << 20, "timeout_s": 600.0, "until": time.monotonic() + 600}
    return run.query(passed(sql), more.pop("params", {}), **{**given, **more})


def run_one(mirror: Path, sql: str, children: SqlChildren | None = None, **more: Any) -> Answer:
    with RunSql(str(mirror), TODAY, children or SqlChildren(), time.monotonic) as run:
        return ask(run, sql, **more)


def failures(log: RecordingLog) -> list[tuple[object, object]]:
    """What each failed child was for, and how it failed, in order."""
    assert all(event is SQL_CHILD_FAILED for event, _ in log.lines)
    return [(fields["work"], fields["outcome"]) for _, fields in log.lines]


def record_children(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """Every child started from now on."""
    started: list[subprocess.Popen[bytes]] = []
    real = subprocess.Popen

    def recorded(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        proc = cast("subprocess.Popen[bytes]", real(*args, **kwargs))
        started.append(proc)
        return proc

    monkeypatch.setattr(apart.subprocess, "Popen", recorded)
    return started


def boot(monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """Each child runs `script` in place of the product's side; the `app` package's folder is on its path."""
    whole = f"import sys; sys.path.insert(0, sys.argv.pop(1))\n{script}\n#"
    assert len(whole) < COMMAND_LINE, "Windows starts no process with a command line this long"
    monkeypatch.setattr(apart, "BOOT", whole)


def answering(monkeypatch: pytest.MonkeyPatch, *lines: bytes, more: str = "") -> None:
    """Each child says it is ready and answers its first request with these bytes, whatever they are; then it ends, or
    does `more`."""
    said = base64.b64encode(zlib.compress(b"".join(lines))).decode()  # short: it goes on the child's command line
    boot(
        monkeypatch,
        "out = sys.stdout.buffer; out.write(b'[\"ready\"]\\n'); out.flush(); sys.stdin.buffer.readline()\n"
        f"import base64, zlib; out.write(zlib.decompress(base64.b64decode({said!r}))); out.flush()\n{more}",
    )


def in_thread[T](work: Callable[[], T]) -> tuple[threading.Thread, list[T]]:
    got: list[T] = []
    thread = threading.Thread(target=lambda: got.append(work()), daemon=True)
    thread.start()
    return thread, got


def wait_until(true: Callable[[], bool], seconds: float = SOON) -> bool:
    end = time.monotonic() + seconds
    tick = threading.Event()
    while not true():
        if time.monotonic() > end:
            return False
        tick.wait(0.02)
    return True


def gone(pid: int) -> Callable[[], bool]:
    """Whether the process `pid`, alive now and not a child of this one, has ended."""
    if sys.platform == "win32":
        from tests.platform.windows_procs import Watched  # Windows only

        return Watched(pid).gone

    def ended() -> bool:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 0)
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, check=False).stdout  # noqa: S603, S607 (a fixed command)
            return state.strip()[:1] in (b"", b"Z")
        return True

    return ended


def values(n: int, one: str = "1") -> str:
    """`n` values of a call, each `one`."""
    return ", ".join([one] * n)


TOO_MANY_VALUES: Final = "printf and format take a format and at most 100 values in a dashboard"
MANY_VALUES: Final = (
    f"SELECT printf('%s', {values(101)}) AS x",
    f"SELECT format('%s', {values(101)}) AS x",
    f"SELECT \"PrintF\"('%s', {values(500, 'account')}) AS x FROM m_postings",
    f"SELECT printf('%s', [Format]('%s', {values(101)})) AS x",
    f"SELECT iif(0, printf('%s', {values(101)}), 1) AS x",
    f"SELECT account FROM m_postings ORDER BY printf('%s', {values(101, 'account')})",
    f"SELECT count(*) AS n FROM m_postings GROUP BY account HAVING printf('%s', {values(101)}) = '1'",
)
"""A `printf` or `format` of more values than a dashboard may give it, wherever it stands (S2514 fix round 3)."""


def make_long(mirror: Path, narration: str) -> None:
    """The first posting's narration made `narration`."""
    con = sqlite3.connect(mirror)
    con.execute("UPDATE m_postings SET transaction_narration = ? WHERE posting_id = 1", (narration,))
    con.commit()
    con.close()
