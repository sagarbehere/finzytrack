"""The boot opens its target (ADR-0019, ADR-0063 decisions 1 and 2; engine-jobs §3, §8.1 "Afterwards", §9.2; INV-28,
INV-29, INV-31, INV-32; S0184, BL-0154).

Spec, from the brief and the rules it implements:
- the order (§9.2): recover-all, the record holding its outcome, the block check by the target's registry key and
  lineage id (no ledger-set keys, INV-32 as reworded on 2026-11-29), the read-only assessment, the open job inside the
  boot's window (§3), the record READY, then "last opened" in the registry; the window ends with the boot;
- INV-29: "last opened and every registry change happen only after `assess_workspace` returns READY/WARMING": every
  other end of the boot, each phase of its open, leaves the registry's bytes (or their absence) unchanged;
- INV-32 both ways: a blocking journal of the target's own key or lineage stops the boot before any open job; another
  workspace's journal naming a file the target shares does not;
- INV-28: the gate never serves a key the registry does not know (a new folder the registry cannot record is not
  left open);
- the notice `msg:recovery.undone` once per workspace whose save recover-all undid, and only then.
The engine is faked at its protocol answers (the open job's real work runs on them); the registry, the record and the
probe are the product's, on the test's own temp folders (INV-24).
"""

from __future__ import annotations

import errno
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.boot.core import (
    UNKNOWN_WORKSPACE,
    AppConfigInvalid,
    Blocked,
    Ended,
    NotRecorded,
    OpenFailed,
    Opening,
    WorkspaceOpened,
    undone_notices,
)
from app.boot.opening import BootOpener, boot_target
from app.boot.sequence import Boot, _open_reason  # pyright: ignore[reportPrivateUsage]
from app.boot.text import UNKNOWN_WORKSPACE as TEXT_UNKNOWN_WORKSPACE
from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine import EngineFailure, EngineRefusal, JournalFile
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
    Opened,
)
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobContext, Outcome, Work
from app.platform.errors import (
    EngineStoppedDetails,
    EngineUnavailableDetails,
    ErrorCode,
    JobCancelledDetails,
    WritesPausedDetails,
    error,
)
from app.platform.observability.events import BOOT_ENDED, BOOT_NOT_RECORDED
from app.workspaces.access import NotOpen, Open, Unknown, WorkspaceKey
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import REGISTRY_FILE, Place, Row
from app.workspaces.open_record import OpenedLedger, RecoveryRan, Serving, Shut
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.registry import Changed, WorkspaceRegistry
from tests.api.support import RecordingLog
from tests.api.test_boot_route import boot_answer

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

AT = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 11, 29, 11, 0, tzinfo=UTC)
"""The boots' clock: later than the seeded row's "last opened", so a registry write always changes its bytes."""
LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
OTHER = "0192f3a4-5b6c-7d8e-9f00-000000000000"
KNOWN = WorkspaceKey("aaaaaaaaaaaaaaaa")
NEW = WorkspaceKey("bbbbbbbbbbbbbbbb")
CLEAN = Done(Report(listed=True))
OPEN_REASONS = frozenset(
    {
        "ledger_changing",
        "writes_paused",
        "internal",
        "engine_stopped",
        "engine_unavailable",
        "job_cancelled",
        "encrypted",
        "number_failed",
        "beancount_failed",
        "cache_on_share",
        "cloud_unavailable",
        "not_recorded",
        "app_folder",
        "not_prepared",  # S0205 (W1)
    }
)
"""`boot.ended`'s reasons for `NOT_OPENED` (the log's closed list; `test_boot.py` holds the event's list equal)."""


def loaded(publish: str = "published", drives: tuple[str, ...] = ()) -> dict[str, object]:
    ready = publish in ("published", "fresh")
    return {
        "outcome": "loaded",
        "entries": 3,
        "errors": 0,
        "publish": publish,
        "number": 1 if ready else None,
        "ledger_version": ("1/sha256:" + "0" * 64) if ready else None,
        "removed": 0,
        "remove_failed": 0,
        "refused": None,
        "refusal": None,
        "line": None,
        "drives": list(drives),
    }


def refused(refusal: str, path: str, line: int | None = None) -> dict[str, object]:
    return {**loaded(), "outcome": "refused", "publish": None, "number": None, "ledger_version": None} | {
        "refused": path,
        "refusal": refusal,
        "line": line,
    }


type Reply = Mapping[str, object] | EngineRefusal | EngineFailure


@dataclass
class FakeCtx:
    """The job's context for the open's real work: the engine's answers by op."""

    replies: dict[str, list[Reply]]
    calls: list[tuple[str, dict[str, object]]] = field(default_factory=lambda: [])
    job_id: int = 7

    def call(self, op: str, params: dict[str, object]) -> Reply:
        self.calls.append((op, params))
        if op == "identify" and [o for o, _ in self.calls].count("identify") > 1:
            path = str(params["path"])  # an app folder's (S0184 RT-F6): its own spelling, folded as the rig's key
            return {"canonical": path, "key": path.lower()}
        queue = self.replies[op]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def fresh_engine(self) -> EngineFailure | None:
        return None

    def log(self, event: object, /, **fields: object) -> None:
        pass


@dataclass
class FakeJobs:
    """The scheduler, as the boot's open uses it: `submit` runs the job's real work on `FakeCtx`, or answers
    `outcome` / `refusal` as given; it records what the record held when the job was submitted."""

    ctx: FakeCtx
    outcome: Outcome | None = None
    refusal: Failed | None = None
    specs: list[JobSpec] = field(default_factory=lambda: [])
    seen_at_submit: list[object] = field(default_factory=lambda: [])
    record: OpenWorkspace | None = None
    windows_ended: int = 0

    def submit(self, spec: JobSpec, work: Work) -> object:
        self.specs.append(spec)
        if self.record is not None:
            self.seen_at_submit.append(self.record.record().phase)
        if self.refusal is not None:
            return self.refusal
        outcome = self.outcome or Done(work(cast("JobContext", self.ctx)).value)
        return _Ticket(outcome)

    def exclusive_ended(self) -> None:
        self.windows_ended += 1


@dataclass
class _Ticket:
    outcome: Outcome

    def wait(self, timeout: float | None = None) -> Outcome:
        return self.outcome


@dataclass
class Listener:
    told: list[str] = field(default_factory=lambda: [])
    ledgers: list[OpenedLedger] = field(default_factory=lambda: [])

    def workspace_opened(self, key: str, ledger: OpenedLedger, /) -> None:
        self.told.append(f"opened {key}")
        self.ledgers.append(ledger)

    def workspace_closed(self) -> None:
        self.told.append("closed")

    def workspace_closing(self) -> None:
        self.told.append("closing")

    def workspace_stayed(self) -> None:
        self.told.append("stayed")


def make_workspace(root: Path, name: str = "Books", lineage: str = LINEAGE) -> Path:
    folder = root / name
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{lineage}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_bytes(b"2026-01-01 open Assets:Cash\n")
    return folder


@dataclass
class Rig:
    """One boot over the product's registry, record and probe, with the engine faked."""

    tmp: Path
    app: AppFolder
    workspace: Path
    identity_key: str
    replies: dict[str, list[Reply]]
    replace: Callable[[AppFolder, str, bytes], None] = replace_app_file
    rows: tuple[Row, ...] = ()
    outcome: Outcome | None = None
    refusal: Failed | None = None
    log: RecordingLog = field(default_factory=RecordingLog)
    listener: Listener = field(default_factory=Listener)
    ctx_type: type[FakeCtx] = FakeCtx
    app_cache: Path | None = None

    def registry_bytes(self) -> bytes | None:
        path = self.app.path / REGISTRY_FILE
        return path.read_bytes() if path.exists() else None

    def run(
        self,
        recovery: Outcome = CLEAN,
        *,
        target: Path | str | None = "workspace",
        key: str | None = None,
        app: AppConfigInvalid | None = None,
    ) -> tuple[Ended, FakeJobs, OpenWorkspace, WorkspaceRegistry]:
        self.registry = registry = WorkspaceRegistry.load(
            self.app, clock=FrozenClock(LATER), new_key=iter([NEW, "cccccccccccccccc"]).__next__, replace=self.replace
        )
        record = OpenWorkspace(registry, (self.listener,), app_problem=app is not None)
        jobs = FakeJobs(self.ctx_type(self.replies), self.outcome, self.refusal, record=record)
        run = record.begin_recovery()
        assert isinstance(run, int)
        opener = BootOpener(
            jobs=cast("EngineJobs", jobs),
            registry=registry,
            record=record,
            clock=FrozenClock(AT),
            app_local_data=self.app.path,
            app_cache=self.app_cache or self.tmp / "app-cache",
            log=self.log,
        )
        boot = Boot(
            self.workspace if target == "workspace" else cast("Path | None", target),
            probe=probe_workspace,
            log=self.log,
            on_recovered=partial(record.finish_recovery, run),
            app=app,
            key=key,
            rows=registry.rows(),
            opener=opener,
            window_ended=jobs.exclusive_ended,
        )
        boot.start(recovery)
        end = boot.wait(10)
        assert end is not None
        return end, jobs, record, registry


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    workspace = make_workspace(tmp_path)
    key = str(workspace).lower()
    replies: dict[str, list[Reply]] = {"identify": [{"canonical": str(workspace), "key": key}], "open": [loaded()]}
    return Rig(tmp_path, AppFolder.of(folder), workspace, key, replies)


def seed(rig: Rig, key: WorkspaceKey = KNOWN, folder_key: str | None = None, lineage: str = LINEAGE) -> None:
    """A registry that already knows the workspace's folder (an earlier open)."""
    reg = WorkspaceRegistry.load(rig.app, clock=FrozenClock(AT), new_key=lambda: key)
    place = Place(str(rig.workspace), folder_key or rig.identity_key, LineageId(lineage), None)
    assert isinstance(reg.record_open(Opened(3, 0, 1, "published"), place), Changed)


def journal(key: str | None, lineage: str | None, files: tuple[JournalFile, ...] = ()) -> Journal:
    return Journal("/app/local/k/journal", "s1-j1.open", True, key, lineage, files)


def blocked_by(j: Journal) -> Outcome:
    return Done(Report(listed=True, blocking=(Blocking(j, "stopped"),)))


# -- the open: READY, and "last opened" -------------------------------------------------------------------------------


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("publish", ["published", "fresh"])
def test_an_openable_target_opens_and_is_recorded_with_last_opened(rig: Rig, publish: str) -> None:
    rig.replies["open"] = [{**loaded(publish), "outcome": "fresh"} if publish == "fresh" else loaded(publish)]
    end, jobs, record, registry = rig.run()
    assert end.workspace == WorkspaceOpened(NEW, recorded=True)
    row = registry.resolve(NEW)
    assert row is not None
    assert (row.folder, row.folder_key, row.lineage_id, row.last_opened) == (
        str(rig.workspace),
        rig.identity_key,
        LINEAGE,
        LATER,
    )
    assert record.record().phase == Serving(NEW)
    assert record.access(NEW) == Open(NEW)
    assert rig.listener.told == [f"opened {NEW}"]
    assert [op for op, _ in jobs.ctx.calls] == ["identify", "identify", "identify", "open"]
    assert [p["path"] for _, p in jobs.ctx.calls[:3]] == [
        str(rig.workspace),
        str(rig.app.path),
        str(rig.tmp / "app-cache"),
    ]  # the folder, then the app's own folders (RT-F6)
    assert jobs.ctx.calls[3][1]["workspace_key"] == NEW  # the open ran with the key the registry then records
    assert jobs.ctx.calls[3][1]["root"] == str(rig.workspace / "main.beancount")


def test_S1509_the_opened_container_is_told_the_workspaces_canonical_folder(rig: Rig) -> None:
    """S1509 verifier F3: the workspace container reads `.finzytrack/rules/` under the folder the open identified (its
    canonical spelling), told with the open's root and lineage."""
    rig.replies["open"] = [loaded()]
    rig.run()
    assert [(x.root, x.folder) for x in rig.listener.ledgers] == [
        (str(rig.workspace / "main.beancount"), str(rig.workspace))
    ]


def test_S0212_the_opened_workspace_carries_the_kinds_of_drive_the_open_found(rig: Rig) -> None:
    """BL-0166: the open's drives reach the boot's end, for the notice; a regular disk carries none (above)."""
    rig.replies["open"] = [loaded(drives=("best_effort", "network_share"))]
    end, *_ = rig.run()
    assert end.workspace == WorkspaceOpened(NEW, recorded=True, drives=("best_effort", "network_share"))


def test_a_folder_the_registry_knows_keeps_its_key(rig: Rig) -> None:
    seed(rig)
    end, jobs, _, registry = rig.run()
    assert end.workspace == WorkspaceOpened(KNOWN, recorded=True)
    assert jobs.ctx.calls[3][1]["workspace_key"] == KNOWN
    assert [r.key for r in registry.rows()] == [KNOWN]


def test_the_open_job_is_the_boots_own_queued_after_recover_all_ended_and_the_window_ends_with_the_boot(
    rig: Rig,
) -> None:
    _, jobs, _, _ = rig.run()
    assert jobs.specs == [JobSpec(kind="open", workspace=None, waited_for=True, confirmed=False, owner="switch")]
    assert len(jobs.seen_at_submit) == 1
    phase = jobs.seen_at_submit[0]
    assert isinstance(phase, Shut)
    assert isinstance(phase.recovery, RecoveryRan)  # the record held recover-all's outcome before the open
    assert jobs.windows_ended == 1


# -- INV-29: a boot that does not open records nothing, at every phase ------------------------------------------------


def _engine_stopped() -> Failed:
    return Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails(reason="crashed")))


OPEN_FAILURES: list[tuple[str, dict[str, Any]]] = [
    ("changing", {"open": [{**loaded(), "outcome": "moved", "publish": None, "number": None, "ledger_version": None}]}),
    ("paused", {"open": [{**loaded(), "outcome": "paused", "publish": None, "number": None, "ledger_version": None}]}),
    ("encrypted", {"open": [refused("encrypted", "/x/secret.beancount.gpg")]}),
    ("number_failed", {"open": [refused("number_failed", "/x/main.beancount", 12)]}),
    ("beancount_failed", {"open": [refused("beancount_failed", "/x/main.beancount")]}),
    ("cache_on_share", {"open": [refused("cache_on_share", "/net/share")]}),
    ("cloud_unavailable", {"open": [refused("cloud_unavailable", "/x/main.beancount")]}),
    ("open refused", {"open": [EngineRefusal("engine.internal", "x")]}),
    ("identify refused", {"identify": [EngineRefusal("engine.internal", "x")]}),
    ("identify not of its shape", {"identify": [{"canonical": "relative"}]}),
]


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize(("why", "replies"), OPEN_FAILURES, ids=[w for w, _ in OPEN_FAILURES])
def test_an_open_that_does_not_reach_opened_records_nothing(rig: Rig, why: str, replies: dict[str, Any]) -> None:
    seed(rig)
    before = rig.registry_bytes()
    rig.replies.update(replies)
    end, _, record, _ = rig.run()
    assert isinstance(end.workspace, OpenFailed), why
    assert rig.registry_bytes() == before, why
    assert isinstance(record.record().phase, Shut), why
    assert rig.listener.told == [], why


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize(
    "failure",
    [
        _engine_stopped(),
        Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("stopped_often"))),
        Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))),
    ],
    ids=["engine_stopped", "engine_unavailable", "cancelled"],
)
def test_an_open_job_that_failed_records_nothing(rig: Rig, failure: Failed) -> None:
    rig.outcome = failure
    end, _, record, _ = rig.run()
    assert end.workspace == OpenFailed(failure)
    assert rig.registry_bytes() is None
    assert isinstance(record.record().phase, Shut)


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("why", ["inexact", "replaced", "incomplete"])
@pytest.mark.parametrize("known", [False, True], ids=["new_folder", "known_folder"])
def test_an_open_whose_build_was_not_published_is_refused_and_records_nothing(rig: Rig, why: str, known: bool) -> None:
    """S0205 (owner, 2026-12-01: "W1: refuse the open (Recommended)"; ADR-0015 amendment): the open used to be
    recorded `WARMING`, "last opened" written, every request then refused "still getting ready" until a Reopen. Now it
    is refused with its reason: the record stays shut, nothing is told, and the registry's bytes are unchanged."""
    if known:
        seed(rig)
    before = rig.registry_bytes()
    rig.replies["open"] = [loaded(why)]
    end, _, record, _ = rig.run()
    assert end.workspace == OpenFailed(NotPrepared(why))  # type: ignore[arg-type]
    assert rig.registry_bytes() == before
    assert isinstance(record.record().phase, Shut)
    assert rig.listener.told == []


@pytest.mark.inv("INV-29")
def test_an_open_the_queue_refused_records_nothing(rig: Rig) -> None:
    rig.refusal = Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("stopped_often")))
    end, _, _, _ = rig.run()
    assert end.workspace == OpenFailed(rig.refusal)
    assert rig.registry_bytes() is None


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("damage", ["missing", "not_a_workspace", "no_ledger", "bad_manifest", "newer"])
def test_a_target_that_is_not_openable_never_reaches_the_open_and_records_nothing(rig: Rig, damage: str) -> None:
    seed(rig)
    before = rig.registry_bytes()
    manifest = rig.workspace / ".finzytrack" / "workspace.json"
    match damage:
        case "missing":
            target: Path = rig.tmp / "Gone"
        case "not_a_workspace":
            manifest.unlink()
            target = rig.workspace
        case "no_ledger":
            (rig.workspace / "main.beancount").unlink()
            target = rig.workspace
        case "bad_manifest":
            manifest.write_text("{")
            target = rig.workspace
        case _:
            manifest.write_text('{"format": 9, "min_reader": 9}')
            target = rig.workspace
    end, jobs, _, _ = rig.run(target=target)
    assert end.workspace is not None
    assert not isinstance(end.workspace, WorkspaceOpened | OpenFailed)
    assert jobs.specs == []
    assert rig.registry_bytes() == before


@pytest.mark.inv("INV-29")
def test_with_an_app_problem_no_target_is_assessed_or_opened(rig: Rig) -> None:
    end, jobs, _, _ = rig.run(app=AppConfigInvalid("/app/workspaces.json", "not-json", None))
    assert end.workspace is None
    assert jobs.specs == []
    assert rig.registry_bytes() is None


def test_with_no_target_the_boot_ends_no_workspace_and_its_window_ends(rig: Rig) -> None:
    end, jobs, _, _ = rig.run(target=None)
    assert end.target is None
    assert jobs.specs == []
    assert jobs.windows_ended == 1


class Raising(FakeCtx):
    @override
    def call(self, op: str, params: dict[str, object]) -> Reply:
        raise RuntimeError(op)


def test_an_open_that_raises_ends_the_boot_internal_and_its_window(rig: Rig) -> None:
    rig.ctx_type = Raising
    end, jobs, record, _ = rig.run()
    assert isinstance(end.workspace, OpenFailed)
    assert jobs.windows_ended == 1
    assert rig.registry_bytes() is None
    assert isinstance(record.record().phase, Shut)


# -- INV-32 both ways -------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-32")
def test_a_blocking_journal_of_the_targets_own_key_stops_the_boot_before_any_open(rig: Rig) -> None:
    seed(rig)
    before = rig.registry_bytes()
    end, jobs, _, _ = rig.run(blocked_by(journal(KNOWN, OTHER)), key=KNOWN)
    assert isinstance(end.workspace, Blocked)
    assert jobs.specs == []
    assert rig.registry_bytes() == before


@pytest.mark.inv("INV-32")
def test_a_blocking_journal_of_the_targets_lineage_stops_the_boot_before_any_open(rig: Rig) -> None:
    end, jobs, _, _ = rig.run(blocked_by(journal("0000000000000000", LINEAGE)))
    assert isinstance(end.workspace, Blocked)
    assert jobs.specs == []
    assert rig.registry_bytes() is None


@pytest.mark.inv("INV-32")
def test_another_workspaces_journal_naming_a_file_the_target_shares_does_not_block_it(rig: Rig) -> None:
    """INV-32 as reworded (S0180): "a file shared with another workspace (not supported) is not blocked there"."""
    shared = JournalFile(str(rig.workspace / "main.beancount"), rig.identity_key + "/main.beancount", created=False)
    end, _, _, _ = rig.run(blocked_by(journal("0000000000000000", OTHER, (shared,))))
    assert isinstance(end.workspace, WorkspaceOpened)


@pytest.mark.inv("INV-32")
def test_a_journal_of_the_key_identify_found_is_refused_by_the_record_and_nothing_is_recorded(rig: Rig) -> None:
    """`--workspace` spelled otherwise than the registry's row: the boot's check knew no key, so the check with the
    key `identify` found refuses it (the open job's, round 1 RT-F2; the record's own check is the same, tested in
    `tests/workspaces/test_open_record_wiring.py`)."""
    seed(rig)
    before = rig.registry_bytes()
    end, _, record, _ = rig.run(blocked_by(journal(KNOWN, OTHER)), key=None)
    assert isinstance(end.workspace, Blocked)
    assert rig.registry_bytes() == before
    assert isinstance(record.record().phase, Shut)


# -- INV-28: a registry write that fails after an accepted open -------------------------------------------------------


def _failing(replaced: bool) -> Callable[[AppFolder, str, bytes], None]:
    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if replaced:
            replace_app_file(app, name, data)
        raise ReplaceFailedError(errno.EIO, replaced=replaced)

    return replace


@pytest.mark.inv("INV-28")
@pytest.mark.inv("INV-29")
def test_a_new_folder_the_registry_cannot_record_is_closed_again_and_not_served(rig: Rig) -> None:
    rig.replace = _failing(replaced=False)
    end, _, record, _ = rig.run()
    assert end.workspace == OpenFailed(NotRecorded("write_failed", errno.EIO))
    assert rig.registry_bytes() is None
    assert record.access(NEW) == Unknown()
    assert isinstance(record.record().phase, Shut)
    assert rig.listener.told == [f"opened {NEW}", "closing", "closed"]  # S0187: the queue quiesces, then closes
    assert (BOOT_NOT_RECORDED, {"reason": "write_failed", "workspace": "closed", "errno": errno.EIO}) in rig.log.lines


@pytest.mark.inv("INV-28")
def test_a_known_folder_whose_last_opened_cannot_be_written_still_opens(rig: Rig) -> None:
    seed(rig)
    before = rig.registry_bytes()
    rig.replace = _failing(replaced=False)
    end, _, record, _ = rig.run()
    assert end.workspace == WorkspaceOpened(KNOWN, recorded=False)
    assert rig.registry_bytes() == before
    assert record.access(KNOWN) == Open(KNOWN)


def test_a_write_whose_folder_sync_failed_is_held_and_opens(rig: Rig) -> None:
    rig.replace = _failing(replaced=True)
    end, _, record, registry = rig.run()
    assert end.workspace == WorkspaceOpened(NEW, recorded=True)
    assert registry.registered(NEW)
    assert record.access(NEW) == Open(NEW)


@pytest.mark.parametrize("known", [False, True])
def test_S0212_an_open_whose_registry_write_failed_still_carries_its_drives(rig: Rig, known: bool) -> None:
    """BL-0166: every way an open ends served keeps the notice's drives: a held write whose folder sync failed, and a
    known folder whose "last opened" could not be written."""
    if known:
        seed(rig)
    rig.replace = _failing(replaced=not known)
    rig.replies["open"] = [loaded(drives=("best_effort",))]
    end, *_ = rig.run()
    assert end.workspace == WorkspaceOpened(KNOWN if known else NEW, recorded=not known, drives=("best_effort",))


# -- the boot's target ------------------------------------------------------------------------------------------------


def test_the_boots_target_is_the_one_asked_for_else_the_last_opened_else_none(rig: Rig) -> None:
    reg = WorkspaceRegistry.load(rig.app, clock=FrozenClock(AT))
    assert boot_target(None, reg) == (None, None)
    asked = rig.tmp / "Asked"
    assert boot_target(asked, reg) == (asked, None)
    seed(rig)
    reg = WorkspaceRegistry.load(rig.app, clock=FrozenClock(AT))
    assert boot_target(None, reg) == (rig.workspace, KNOWN)
    assert boot_target(rig.workspace, reg) == (rig.workspace, KNOWN)
    assert boot_target(asked, reg) == (asked, None)


# -- the undone notice ------------------------------------------------------------------------------------------------


def _row(key: str, folder: str, lineage: str, name: str | None = None) -> Row:
    return Row(WorkspaceKey(key), folder, folder.lower(), LineageId(lineage), None, AT, name=name)


ROWS = (_row("1111111111111111", "/srv/Home Books", LINEAGE), _row("2222222222222222", "/srv/Shop", OTHER, "Shop"))


def _undone(*journals: Journal, kept: tuple[Journal, ...] = ()) -> Outcome:
    return Done(Report(listed=True, undone=journals, kept=kept))


def test_a_notice_names_each_workspace_whose_save_was_undone_once() -> None:
    out = undone_notices(
        _undone(
            journal("1111111111111111", None),
            journal("1111111111111111", LINEAGE),
            journal("2222222222222222", OTHER),
            journal("9999999999999999", OTHER),  # forgotten key: its lineage is the Shop's, but copies share one
            journal(None, "0192f3a4-5b6c-7d8e-9f00-111111111111"),  # the target's own lineage
            journal("8888888888888888", "0192f3a4-5b6c-7d8e-9f00-222222222222"),  # nobody's
        ),
        ROWS,
        "/books/Target",
        None,
        "0192f3a4-5b6c-7d8e-9f00-111111111111",
    )
    assert out == (
        undone_notice("Home Books"),
        undone_notice("Shop"),
        undone_notice(UNKNOWN_WORKSPACE),
        undone_notice("Target"),
        undone_notice(UNKNOWN_WORKSPACE),
    )
    assert out[0] == "Finzytrack undid an interrupted save in Home Books."


@pytest.mark.parametrize(
    "recovery",
    [
        CLEAN,
        _undone(kept=(journal("1111111111111111", LINEAGE),)),
        blocked_by(journal("1111111111111111", LINEAGE)),
        Done(Report(listed=False, why_not_listed="cancelled")),
        Failed(error(ErrorCode.INTERNAL)),
        Done("not a report"),
    ],
    ids=["clean", "kept", "blocking", "never listed", "failed", "not a report"],
)
def test_no_notice_when_nothing_was_undone(recovery: Outcome) -> None:
    assert undone_notices(recovery, ROWS, "/books/Target", None, LINEAGE) == ()


def test_the_unknown_workspaces_words_are_the_boot_texts() -> None:
    assert UNKNOWN_WORKSPACE == TEXT_UNKNOWN_WORKSPACE


def test_the_boot_carries_its_notices_whatever_its_end(rig: Rig) -> None:
    j = journal(None, LINEAGE)
    end, _, _, _ = rig.run(Done(Report(listed=True, undone=(j,))))
    assert isinstance(end.workspace, WorkspaceOpened)
    assert end.notices == (undone_notice("Books"),)
    blocked, _, _, _ = rig.run(Done(Report(listed=True, undone=(j,), blocking=(Blocking(j, "stopped"),))))
    assert isinstance(blocked.workspace, Blocked)
    assert blocked.notices == (undone_notice("Books"),)


def test_while_the_target_opens_the_boot_is_opening_with_its_notices(rig: Rig) -> None:
    seen: list[object] = []
    j = journal(None, LINEAGE)

    class Watching(FakeJobs):
        @override
        def submit(self, spec: JobSpec, work: Work) -> object:
            seen.append(boot_ref[0].state())
            return super().submit(spec, work)

    boot_ref: list[Boot] = []
    registry = WorkspaceRegistry.load(rig.app, clock=FrozenClock(AT), new_key=lambda: NEW)
    record = OpenWorkspace(registry, ())
    jobs = Watching(FakeCtx(rig.replies))
    run = record.begin_recovery()
    assert isinstance(run, int)
    opener = BootOpener(
        jobs=cast("EngineJobs", jobs),
        registry=registry,
        record=record,
        clock=FrozenClock(AT),
        app_local_data=rig.app.path,
        app_cache=rig.tmp / "app-cache",
        log=rig.log,
    )
    boot = Boot(
        rig.workspace,
        probe=probe_workspace,
        log=rig.log,
        on_recovered=partial(record.finish_recovery, run),
        opener=opener,
    )
    boot_ref.append(boot)
    boot.start(Done(Report(listed=True, undone=(j,))))
    assert boot.wait(10) is not None
    assert seen == [Opening(str(rig.workspace), (undone_notice("Books"),))]


# -- the log ----------------------------------------------------------------------------------------------------------


def test_the_open_reasons_are_the_logs_and_every_failure_has_one() -> None:
    failures = [
        NotOpened(error(ErrorCode.LEDGER_CHANGING)),
        NotOpened(error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None))),
        NotOpened(error(ErrorCode.INTERNAL)),
        _engine_stopped(),
        Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("stopped_often"))),
        Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))),
        EncryptedFile("/x"),
        NotLoadable("number_failed", "/x", 1),
        NotLoadable("beancount_failed", "/x", None),
        NotPrepared("inexact"),
        CacheOnShare("/x"),
        CloudOnly("/x"),
        NotRecorded("write_failed", None),
        HoldsAppFolder("/x"),
    ]
    assert {_open_reason(f) for f in failures} == OPEN_REASONS


def test_the_boot_logs_its_open_without_a_path(rig: Rig) -> None:
    rig.replies["open"] = [refused("encrypted", str(rig.workspace / "secret.gpg"))]
    rig.run()
    ended = [f for e, f in rig.log.lines if e is BOOT_ENDED]
    assert ended[-1] == {"phase": "NOT_OPENED", "reason": "encrypted"}
    assert str(rig.workspace) not in repr(rig.log.lines)
    rig.replies["open"] = [loaded("incomplete")]
    rig.run()
    assert [f for e, f in rig.log.lines if e is BOOT_ENDED][-1] == {"phase": "NOT_OPENED", "reason": "not_prepared"}


def test_a_new_folders_row_is_absent_until_the_open_was_accepted(rig: Rig) -> None:
    """The order record-then-registry: a key drawn for the open is not in the registry before the record accepted
    it (so a refused open never leaves a row), and the gate does not serve it before then either."""
    rig.replies["open"] = [{**loaded(), "outcome": "paused", "publish": None, "number": None, "ledger_version": None}]
    end, _, record, registry = rig.run()
    assert isinstance(end.workspace, OpenFailed)
    assert not registry.registered(NEW)
    assert record.access(NEW) == Unknown()
    assert record.access(NEW) != NotOpen(NEW, switching=False)


# -- S0184 fix round 1 ------------------------------------------------------------------------------------------------

UNDONE_ELSEWHERE = Done(Report(listed=True, undone=(journal("dddddddddddddddd", OTHER),)))


def test_V1_a_save_undone_on_a_boot_with_no_target_is_told(rig: Rig) -> None:
    """§8.1 "Afterwards" and §9.2 (the notices ride on every end): a boot with nothing to open still tells the user
    that recover-all undid a save, in the boot's answer too."""
    end, jobs, _, _ = rig.run(UNDONE_ELSEWHERE, target=None)
    assert end.workspace is None
    assert jobs.specs == []
    assert end.notices == (undone_notice(UNKNOWN_WORKSPACE),)
    assert [n["text"] for n in boot_answer(end)["notices"]] == [undone_notice(UNKNOWN_WORKSPACE)]


def test_V1_a_save_undone_on_a_boot_with_an_app_problem_is_told_by_what_is_known(rig: Rig) -> None:
    """With the registry refused, no workspace opens and the registry may be unreadable: a journal of the target's
    key is named after the target, any other one "an unknown workspace"."""
    recovery = Done(Report(listed=True, undone=(journal(KNOWN, LINEAGE), journal("dddddddddddddddd", OTHER))))
    end, jobs, _, _ = rig.run(recovery, key=KNOWN, app=AppConfigInvalid("/app/workspaces.json", "not-json", None))
    assert end.app is not None
    assert end.workspace is None
    assert jobs.specs == []
    assert end.notices == (undone_notice("Books"), undone_notice(UNKNOWN_WORKSPACE))
    data = boot_answer(end)
    assert data["app"]["phase"] == "APP_CONFIG_INVALID"
    assert [n["text"] for n in data["notices"]] == list(end.notices)


def test_V2_two_workspaces_of_one_name_each_get_their_notice() -> None:
    """One notice per workspace whose save was undone, even when two workspaces show the same name; a workspace
    with two undone journals still gets one."""
    rows = (_row("1111111111111111", "/a/Books", LINEAGE), _row("2222222222222222", "/b/Books", OTHER))
    out = undone_notices(
        _undone(
            journal("1111111111111111", LINEAGE),
            journal("2222222222222222", OTHER),
            journal("1111111111111111", LINEAGE),
        ),
        rows,
        None,
        None,
        None,
    )
    assert out == (undone_notice("Books"), undone_notice("Books"))


def test_RT_F3_a_forgotten_workspaces_save_is_not_named_after_a_copy_sharing_its_lineage() -> None:
    """Copies share a lineage id, so a journal whose key has no row is never named after a row by its lineage, nor
    after a registered target of that lineage: the copy's save was not undone."""
    rows = (_row("eeeeeeeeeeeeeeee", "/srv/Books-copy", LINEAGE),)
    undone = _undone(journal("ffffffffffffffff", LINEAGE))
    assert undone_notices(undone, rows, None, None, None) == (undone_notice(UNKNOWN_WORKSPACE),)
    assert undone_notices(undone, rows, "/srv/Books-copy", "eeeeeeeeeeeeeeee", LINEAGE) == (
        undone_notice(UNKNOWN_WORKSPACE),
    )


@pytest.mark.inv("INV-32")
def test_RT_F2_a_journal_of_the_key_identify_found_stops_the_open_before_the_engine_opens(rig: Rig) -> None:
    """`--workspace` spelled otherwise than its row: the boot's check before the job knew no key, so the job checks
    again with the key `identify` found, before the engine's `open`: nothing is opened, told or recorded."""
    seed(rig)
    before = rig.registry_bytes()
    end, jobs, record, _ = rig.run(blocked_by(journal(KNOWN, OTHER)), key=None)
    assert isinstance(end.workspace, Blocked)
    assert isinstance(end.workspace.cause, Blocking)
    assert end.workspace.cause.journal.workspace_key == KNOWN
    assert "open" not in [op for op, _ in jobs.ctx.calls]
    assert rig.listener.told == []
    assert rig.registry_bytes() == before
    assert isinstance(record.record().phase, Shut)


def _as_workspace(folder: Path) -> Path:
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_bytes(b"2026-01-01 open Assets:Cash\n")
    return folder


@pytest.mark.inv("INV-30")
@pytest.mark.parametrize(
    "where", ["holds the cache", "is in the cache", "holds the local data", "is in the local data"]
)
def test_RT_F6_a_folder_that_holds_or_is_in_an_app_folder_is_refused_before_the_open(rig: Rig, where: str) -> None:
    """S0173 F4, S0176 (BL-0330), for every boot target and by the folder's identity (`path_key`), not its spelling:
    the boot's open refuses a folder that is one of the app's own folders, holds one or is inside one, before the
    engine's `open` (which would write the mirror into the workspace's folder tree), with nothing recorded."""
    match where:
        case "holds the cache":
            rig.app_cache = rig.workspace / "cache"
        case "is in the cache":
            rig.app_cache = rig.tmp / "cache"
            rig.workspace = make_workspace(rig.app_cache)
        case "holds the local data":
            rig.workspace = _as_workspace(rig.tmp)
        case _:
            rig.workspace = make_workspace(rig.app.path, "Inner")
    # its canonical spelling differs in case from the app folder's path: only the keys (folded) show it holds one
    canonical = str(rig.workspace.parent / rig.workspace.name.swapcase())
    rig.replies["identify"] = [{"canonical": canonical, "key": str(rig.workspace).lower()}]
    end, jobs, record, _ = rig.run()
    assert end.workspace == OpenFailed(HoldsAppFolder(canonical))
    assert "open" not in [op for op, _ in jobs.ctx.calls]
    assert rig.registry_bytes() is None
    assert isinstance(record.record().phase, Shut)
    assert rig.listener.told == []
    assert [f for e, f in rig.log.lines if e is BOOT_ENDED][-1] == {"phase": "NOT_OPENED", "reason": "app_folder"}


def test_RT_F6_a_sibling_whose_name_starts_the_same_is_no_app_folder(rig: Rig) -> None:
    """The comparison is by whole path parts: `Books-cache` beside `Books` is neither inside nor around it."""
    rig.app_cache = rig.tmp / "Books-cache"
    end, _, _, _ = rig.run()
    assert isinstance(end.workspace, WorkspaceOpened)


def test_V3_the_window_ends_when_the_boot_raises_outside_the_open(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """§3: the boot's window ends with the boot on every path, a raise outside the opener's catch-all included."""
    ended, raised = threading.Event(), threading.Event()

    def caught(_: threading.ExceptHookArgs) -> None:  # the raise is this test's, caught here
        raised.set()

    monkeypatch.setattr(threading, "excepthook", caught)

    def boom(_: Outcome) -> None:
        raise RuntimeError("on_recovered")

    boot = Boot(rig.workspace, probe=probe_workspace, log=rig.log, on_recovered=boom, window_ended=ended.set)
    boot.start(CLEAN)
    assert raised.wait(10), "the boot thread did not raise"
    assert ended.is_set(), "the boot's window was never ended"
