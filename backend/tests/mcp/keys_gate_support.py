"""Helpers other test modules use, moved out of `tests.mcp.test_keys_gate` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import errno
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.ops.op import NoInput, query
from app.ops.registry import Registry
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import AgentKeys, Created, KeyEntry, read_keys
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent


class Out(BaseModel, frozen=True):
    n: int


@dataclass
class Clock:
    """The store's clock, moved by the test."""

    at: datetime

    def now(self) -> datetime:
        return self.at


class Runs:
    """One app operation, `test.quick`, that records each run."""

    def __init__(self) -> None:
        self.ran = 0
        self.callers: list[Any] = []

    def quick(self, ctx: Any, inp: NoInput) -> Out:
        self.ran += 1
        self.callers.append(ctx.caller)
        return Out(n=1)

    def registry(self) -> Registry:
        return Registry(
            (query(name="test.quick", version=1, scope="app", summary="s", input=NoInput, output=Out, errors=(),
                   run=self.quick),)
        )  # fmt: skip


@dataclass
class Rig:
    keys: AgentKeys
    key: str
    key_id: str
    runs: Runs
    container: FakeContainer
    folder: Path
    clock: Clock
    writes: list[bytes]
    finished: list[bytes]

    def agent(self, key: str | None, client: str | None = "Tallyfox Desktop") -> Agent:
        app = create_app(lambda: self.container, routers=(), ops=self.runs.registry())
        return Agent(app, key=key, client=client)

    def listed(self) -> tuple[KeyEntry, ...]:
        state = self.keys.state()
        assert isinstance(state, tuple), state
        return state

    def stored(self) -> KeyEntry:
        """The key as the file holds it, read through the keys store's own read and only while no write is under way:
        a read that meets a replace is refused on Windows (`PermissionError`, BL-1522), so a test that reads the file
        must first wait for the write it expects (`after_writes`)."""
        assert len(self.writes) == len(self.finished), "the keys file is read while a write is under way (BL-1522)"
        state = read_keys(AppFolder.of(self.folder))
        assert isinstance(state, tuple), state
        (entry,) = state
        return entry

    def after_writes(self, count: int) -> KeyEntry:
        """The key as stored once `count` writes (the create's included) have finished, tried and done or failed."""
        assert settled(lambda: len(self.finished) >= count), f"{len(self.finished)} of {count} writes finished"
        return self.stored()


def rig(tmp_path: Path, *, agents: bool = True, fails: bool = False, hold: threading.Event | None = None) -> Rig:
    folder = tmp_path / "local"
    folder.mkdir(mode=0o700)
    clock = Clock(datetime(2026, 12, 14, 18, 0, tzinfo=UTC))
    writes: list[bytes] = []
    finished: list[bytes] = []
    failing = [fails]

    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if hold is not None and writes:  # the create's write passes; a later one waits for the test
            assert hold.wait(30)
        writes.append(data)
        try:
            if failing[0] and len(writes) > 1:
                raise ReplaceFailedError(errno.EIO, replaced=False)
            replace_app_file(app, name, data)
        finally:
            finished.append(data)  # the write's finish notice: the file may be read now (BL-1522)

    keys = AgentKeys.load(AppFolder.of(folder), clock, replace)
    made = keys.create("Tallyfox", "change")
    assert isinstance(made, Created), made
    runs = Runs()
    container = FakeContainer(FixedAccess(Unknown()), agents=agents, keys=keys)
    return Rig(keys, made.key, made.entry.id, runs, container, folder, clock, writes, finished)


SETTLE_BOUND = 30.0  # seconds: a hang bound on work the call does not wait for, never a time budget


def settled(predicate: Any) -> bool:
    """A hang bound on a write the call did not wait for, not a time budget."""
    tick = threading.Event()
    for _ in range(round(SETTLE_BOUND / 0.05)):
        if predicate():
            return True
        tick.wait(0.05)
    return False
