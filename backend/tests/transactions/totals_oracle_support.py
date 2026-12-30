"""Helpers other test modules use, moved out of `tests.transactions.test_totals_oracle` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from anyio import to_thread

from app import main
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.adapters.app_folder import AppFolder
from tests.ops.operations_real_engine_support import DEADLINE, ENGINE_VENV, TEST, no_log


@contextmanager
def running(books: Path, tmp_path: Path) -> Generator[main.UserContainer]:
    """The product's container with the real engine, `books` open as its workspace and its mirror published (S0324:
    shared with the balances oracle)."""
    data, cache = tmp_path / "local", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    folders = ["--app-local-data", str(data), "--app-cache", str(cache)]
    args = main.parse_args([*folders, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV)])
    container = main.build_user_container(args, AppFolder.of(args.app_local_data), no_log, "9.9.9-test")
    try:
        container.boot.start(container.jobs.start(hold_window=True))
        end = time.monotonic() + DEADLINE
        tick = threading.Event()
        while container.current_workspace().key is None and time.monotonic() < end:
            tick.wait(0.05)
        assert container.current_workspace().key is not None, container.boot.state()
        yield container
    finally:
        try:
            container.jobs.close()
        finally:
            container.engine.close()


def call(user: main.UserContainer, name: str, payload: dict[str, Any]) -> Any:
    key = user.current_workspace().key
    dispatcher = Dispatcher(REGISTRY, user, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call(name, key, payload, TEST)).envelope
