"""Helpers other test modules use, moved out of `tests.ops.test_operations_real_engine` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app import main
from app.content.demo import Size, anchor_from_iso, default_fragments, generate
from app.main import REGISTRY
from app.ops.dispatcher import Answered, Dispatcher
from app.platform.adapters.app_folder import AppFolder
from app.platform.callers import Caller
from app.platform.observability import Event, EventSink

REPO = Path(__file__).resolve().parents[3]


ENGINE_VENV = REPO / "engine" / ".venv"


DEADLINE = 60.0


LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"


TEST = Caller("window", client="tests")


def no_log(event: Event, /, **fields: object) -> None:
    """An `EventSink` that drops every event."""


def demo_workspace(root: Path) -> Path:
    folder = root / "Demo"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    demo = generate(anchor_from_iso("2026-11-01"), Size("demo"), default_fragments())
    for name, text in demo.files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


def started(
    tmp_path: Path, root_bytes: Callable[[bytes], bytes] | None = None, log: EventSink | None = None
) -> main.UserContainer:
    """The composition root's container booted on a demo copy (its root file's bytes changed by `root_bytes`), its
    events dropped or handed to `log` (S0317)."""
    data, cache = tmp_path / "local", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    books = demo_workspace(tmp_path)
    if root_bytes is not None:
        root = books / "main.beancount"
        root.write_bytes(root_bytes(root.read_bytes()))
    folders = ["--app-local-data", str(data), "--app-cache", str(cache)]
    args = main.parse_args([*folders, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV)])
    container = main.build_user_container(args, AppFolder.of(args.app_local_data), log or no_log, "9.9.9-test")
    container.boot.start(container.jobs.start(hold_window=True))
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while container.current_workspace().key is None and time.monotonic() < end:
        tick.wait(0.05)
    assert container.current_workspace().key is not None, container.boot.state()
    return container


def stopped(container: main.UserContainer) -> None:
    try:
        container.jobs.close()
    finally:
        container.engine.close()


@pytest.fixture
def user(tmp_path: Path) -> Iterator[main.UserContainer]:
    container = started(tmp_path)
    try:
        yield container
    finally:
        stopped(container)


def call(user: main.UserContainer, name: str, ws: str | None, payload: dict[str, Any]) -> Answered:
    dispatcher = Dispatcher(REGISTRY, user, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call(name, ws, payload, TEST))


def ledger_bytes(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file() and ".finzytrack" not in p.parts}


def newline_of(data: bytes) -> str:
    """The line ending a write keeps in a file (the engine's rule: its first line's; CRLF in a Windows checkout of the
    demo ledger, which git converts; S0247)."""
    return "\r\n" if data.split(b"\n", 1)[0].endswith(b"\r") else "\n"
