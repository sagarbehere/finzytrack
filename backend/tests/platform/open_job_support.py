"""Helpers other test modules use, moved out of `tests.platform.test_open_job` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.platform.clock import FrozenClock
from app.platform.engine_jobs.opening import (
    FolderTarget,
    OpenTarget,
    submit_open,
)
from app.platform.engine_jobs.scheduler import Done, EngineJobs, JobTicket
from app.platform.observability import Event as LogEvent
from tests.host_paths import host
from tests.platform.fake_job_engine import FakeEngine

DEADLINE = 20.0


W1 = "ws-1"


W2 = "ws-2"


MAIN = host("/L/main.bean")


ALD = Path(host("/app"))


LV = "1/sha256:" + "1" * 64


CLOCK = FrozenClock(datetime(2026, 11, 9, 3, 30, tzinfo=UTC))


TARGET = OpenTarget(workspace_key="k2", root=MAIN, lineage="lin2", app_local_data=ALD)


NOTHING: dict[str, object] = {
    "entries": 0,
    "errors": 0,
    "publish": None,
    "number": None,
    "ledger_version": None,
    "removed": 0,
    "remove_failed": 0,
    "refused": None,
    "refusal": None,
    "line": None,
    "drives": [],
}


def loaded(**kw: object) -> dict[str, object]:
    out: dict[str, object] = {**NOTHING, "outcome": "loaded", "entries": 7, "publish": "published", "number": 1}
    return {**out, "ledger_version": LV, **kw}


def outcome(name: str, **kw: object) -> dict[str, object]:
    return {**NOTHING, "outcome": name, **kw}


class Rig:
    def __init__(self, scripted: dict[str, list[object]]) -> None:
        self.engine = FakeEngine(scripted=scripted)
        self.logged: list[tuple[str, dict[str, object]]] = []
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None, log=self._sink)
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)
        # a switch from W1 past its close (§9.1 steps 4-6; BL-0154): only the switch's own jobs start (§3)
        self.jobs.workspace_closed()
        self.jobs.exclusive_began()

    def _sink(self, event: LogEvent, /, **fields: object) -> None:
        self.logged.append((event.name, fields))

    def lines(self) -> list[tuple[str, dict[str, object]]]:
        return [(n, f) for n, f in self.logged if n.startswith("open.")]

    def open(self, target: OpenTarget = TARGET) -> object:
        ticket = submit_open(self.jobs, W2, target, clock=CLOCK)
        assert isinstance(ticket, JobTicket), ticket
        out = ticket.wait(DEADLINE)
        assert out is not None, "the job never ended"
        return out

    def value(self) -> object:
        out = self.open()
        assert isinstance(out, Done), out
        return out.value

    def ops(self) -> list[str]:
        return [op for _, op in self.engine.calls]


FOLDER = host("/Books/Personal")


CACHE = Path(host("/cache"))


FOLDER_TARGET = FolderTarget(
    folder=FOLDER, root="ledger/main.bean", lineage="lin2", app_local_data=ALD, app_cache=CACHE
)


IDENTITY = {"canonical": host("/Books/Personal"), "key": host("/books/personal")}


APP_IDS = [{"canonical": str(ALD), "key": str(ALD)}, {"canonical": str(CACHE), "key": str(CACHE)}]
"""The app's own folders' identities, answered after the folder's (S0184 round 1, RT-F6)."""
