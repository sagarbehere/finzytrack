"""Helpers other test modules use, moved out of `tests.workspaces.test_writes` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.platform.engine_jobs.save import NotDone, Saved
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket
from app.platform.plans import PlanPolicy, PlanStore
from app.workspaces.writes import (
    CopyMark,
    Guard,
    Previewed,
    WriteServices,
    WriteTarget,
    submit_confirm,
    submit_preview,
)
from tests.platform.fake_job_engine import FakeEngine, Gated
from tests.platform.rebuild_job_support import loaded

DEADLINE = 20.0


W1 = "k1"


T0 = datetime(2026, 11, 14, 10, 0, tzinfo=UTC)


MUTATOR = "test.edits"


SAVED: dict[str, object] = {
    "outcome": "saved",
    "reason": None,
    "path": None,
    "entry": None,
    "detail": None,
    "unchanged": False,
    "changed": None,
    "open_journal": False,
    "cause": None,
    "cause_path": None,
    "published": False,
}


KEY_A, KEY_B = "a" * 64, "b" * 64


class MovingClock:
    def __init__(self) -> None:
        self.at = T0

    def now(self) -> datetime:
        return self.at


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self) -> str:
        self.n += 1
        return f"plan-{self.n}"


IDENTITY = ("0b3d5c1e-2f4a-4c6b-8d7e-9f0a1b2c3d4e", "apfs", 1_731_580_000_000_000_000)


def mark(folder: Path) -> CopyMark:
    """A test copy's mark as the copy job records it: the folder's real path and its identity (here a fixed one: the
    engine is faked, so only the sidecar's handling of the value is tested)."""
    return CopyMark(os.path.realpath(folder), *IDENTITY)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def fingerprint(root: str, files: dict[str, str]) -> str:
    """The engine's encoding (`ledger_engine.kernel.ledger_set.encode`, v2) of a set of files at these hashes."""
    value = {
        "v": 2,
        "root": root,
        "files": [[p, ["sha256", h]] for p, h in files.items()],
        "globs": [],
        "documents": [],
        "document_files": [],
        "modules": [],
    }
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class Rig:
    """A temp test copy with one ledger file, a booted scheduler over the fake engine, the services and a target."""

    def __init__(self, tmp: Path) -> None:
        self.folder = tmp / "copy"
        self.folder.mkdir()
        self.main = self.folder / "main.bean"
        self.before = "2026-01-01 open Assets:Cash\n"
        self.after = self.before + '2026-01-02 note Assets:Cash "s0117"\n'
        self.main.write_text(self.before)
        self.engine = FakeEngine(scripted={"preview": [], "save": [], "rebuild": []})
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None)
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)
        self.clock = MovingClock()
        self.plans = PlanStore(self.clock, PlanPolicy(ttl_seconds=15 * 60, max_plans=4))
        self.generation = 3
        self.services = WriteServices(
            jobs=self.jobs,
            plans=self.plans,
            clock=self.clock,
            ids=Ids(),
            session="s1",
            published_generation=lambda _t: self.generation,
        )
        self.target = WriteTarget(
            workspace=W1,
            root=str(self.main),
            lineage="lin1",
            app_local_data=tmp / "app",
            app_cache=tmp / "cache",
            copy=mark(self.folder),
        )

    def answer(self, new_errors: tuple[str, ...] = (), **kw: object) -> dict[str, object]:
        path = str(self.main)
        out: dict[str, object] = {
            "outcome": "prepared",
            "files": [
                {
                    "path": path,
                    "pre": sha(self.before),
                    "post": sha(self.after),
                    "text": self.after,
                    "pre_size": len(self.before.encode()),
                    "splices": [],
                }
            ],
            "fingerprint": fingerprint(path, {path: sha(self.before)}),
            "new_errors": [
                {
                    "key": k,
                    "type": "ValidationError",
                    "message": "m",
                    "path": path,
                    "line": 2,
                    "account": None,
                    "date": None,
                    "balance": None,
                }
                for k in new_errors
            ],
            "errors": len(new_errors),
            "step": None,
            "reason": None,
            "path": None,
            "detail": None,
            "line": None,
            "stale": None,
            "net_effect": [],
            "entries": None,
            "later": [],
            "pads": [],  # protocol v7 (S2000)
        }
        return {**out, **kw}

    def preview(
        self, answer: dict[str, object] | None = None, target: WriteTarget | None = None, guard: Guard | None = None
    ) -> Previewed:
        self.engine.scripted["preview"].append(answer if answer is not None else self.answer())
        ticket = submit_preview(
            self.services, target or self.target, self.generation, MUTATOR, {"edits": []}, guard=guard
        )
        assert isinstance(ticket, JobTicket), ticket
        out = ticket.wait(DEADLINE)
        assert isinstance(out, Done), out
        assert isinstance(out.value, Previewed), out.value
        return out.value

    def confirm(
        self,
        p: Previewed,
        *,
        acks: frozenset[str] = frozenset(),
        target: WriteTarget | None = None,
        preview_hash: str | None = None,
    ) -> Saved | NotDone | Failed:
        out = submit_confirm(
            self.services, target or self.target, p.plan_id, preview_hash or p.preview_hash, acknowledged=acks
        )
        if isinstance(out, NotDone | Failed):
            return out
        done = out.wait(DEADLINE)
        assert done is not None
        if isinstance(done, Failed):
            return done
        assert isinstance(done, Done), done
        assert isinstance(done.value, Saved | NotDone), done.value
        return done.value

    def saves(self) -> int:
        return [op for _, op in self.engine.calls].count("save")

    def script_saved(self) -> None:
        self.engine.scripted["save"].append(Gated(SAVED))
        self.engine.scripted["rebuild"].append(loaded())


def threading_pause() -> None:
    import threading

    threading.Event().wait(0.01)


def threading_wait(cond: Any) -> None:
    for _ in range(int(DEADLINE / 0.01)):
        if cond():
            return
        threading_pause()
    assert cond()
