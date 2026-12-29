"""Helpers other test modules use, moved out of `tests.platform.test_rebuild_job` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from app.platform.clock import FrozenClock
from app.platform.engine_jobs.queue import QueuePolicy
from app.platform.engine_jobs.rebuild import (
    RebuildTarget,
)
from app.platform.engine_jobs.save import (
    ChangeText,
    NotDone,
    Saved,
    SaveRequest,
    SaveValue,
    save_spec,
    save_work,
)
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket
from app.platform.observability import Event as LogEvent
from tests.host_paths import host
from tests.platform.fake_job_engine import FakeEngine

DEADLINE = 20.0


W1 = "ws-1"


MAIN = host("/L/main.bean")


ALD = Path(host("/app"))


# The stamps name this OS's path (S0247): the focus check compares the stamp's root with the open's (`MAIN`), and on
# Windows a POSIX root in the stamp named another file, so every check asked the engine to identify both.
FP = json.dumps(
    {"document_files": [], "documents": [], "files": [], "globs": [], "modules": [], "root": MAIN, "v": 2},
    separators=(",", ":"),
)


FP2 = json.dumps(
    {
        "document_files": [],
        "documents": [],
        "files": [[MAIN, ["absent"]]],
        "globs": [],
        "modules": [],
        "root": MAIN,
        "v": 2,
    },
    separators=(",", ":"),
)


LV = "1/sha256:" + "1" * 64


CLOCK = FrozenClock(datetime(2026, 11, 9, 3, 30, tzinfo=UTC))


TARGET = RebuildTarget("k1", MAIN, FP, lineage="lin1", app_local_data=ALD)


REQUEST = SaveRequest(
    session="a1b2",
    workspace_key="k1",
    lineage="lin1",
    root=MAIN,
    changes=(ChangeText(MAIN, "0" * 64, "post\n"),),
    fingerprint=FP,
    app_local_data=ALD,
    confine=None,
)


NOT_PUBLISHED: dict[str, object] = {
    "publish": None,
    "number": None,
    "ledger_version": None,
    "removed": 0,
    "remove_failed": 0,
    "refusal": None,
    "refused": None,
    "line": None,
}


def loaded(entries: int = 7, errors: int = 0, fingerprint: str = FP, **kw: object) -> dict[str, object]:
    out: dict[str, object] = {"outcome": "loaded", "fingerprint": fingerprint, "entries": entries, "errors": errors}
    return {**out, **NOT_PUBLISHED, "publish": "published", "number": 1, "ledger_version": LV, **kw}


def moved(fingerprint: str = FP2) -> dict[str, object]:
    return {"outcome": "moved", "fingerprint": fingerprint, "entries": 0, "errors": 0, **NOT_PUBLISHED}


class Rig:
    def __init__(self, scripted: dict[str, list[object]], policy: QueuePolicy | None = None) -> None:
        self.engine = FakeEngine(scripted=scripted)
        self.logged: list[tuple[str, dict[str, object]]] = []
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None, policy=policy, log=self._sink)
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)

    def _sink(self, event: LogEvent, /, **fields: object) -> None:
        self.logged.append((event.name, fields))

    def lines(self) -> list[tuple[str, dict[str, object]]]:
        return [(n, f) for n, f in self.logged if n.startswith("rebuild.")]

    def run(self, ticket: JobTicket | Failed) -> object:
        assert isinstance(ticket, JobTicket), ticket
        out = ticket.wait(DEADLINE)
        assert out is not None, "the job never ended"
        return out

    def save(self) -> SaveValue:
        out = self.run(self.jobs.submit(save_spec(W1), save_work(REQUEST)))
        assert isinstance(out, Done), out
        assert isinstance(out.value, Saved | NotDone), out.value
        return out.value

    def ops(self) -> list[str]:
        return [op for _, op in self.engine.calls]

    def serials(self) -> list[tuple[int, str]]:
        return list(self.engine.calls)

    def called(self, op: str) -> None:
        """Wait until the engine got `op` (the fake notifies its condition on every call; EP-28)."""
        cond = self.engine._cond  # pyright: ignore[reportPrivateUsage]
        with cond:
            assert cond.wait_for(lambda: op in self.ops(), DEADLINE), f"{op} was never called"

    def rebuild_queued(self) -> bool:
        q = self.jobs.status().queue
        return any(j.kind == "rebuild" for j in q.queued) or (q.running is not None and q.running.job.kind == "rebuild")
