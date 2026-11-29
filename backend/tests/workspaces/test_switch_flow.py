"""The switch end to end in the sidecar (`app.boot.switching.Switcher`; S0188, BL-0102, BL-0154, BL-0103).

Spec: ADR-0063 decision 1 steps 2-6 and its amendments ("Back always recovers first"; "Retry too"); engine-jobs §3
("During a switch ... from the moment the current workspace has closed ... only its own jobs start (`recover_all`,
then the target's `open`). Other jobs, app-scoped ones included, wait behind them"), §4 (the switch's own job is its
requester's to cancel), §8.1 "Afterwards", §9.1 steps 1-6, §11 ("Switch cancelled." with Retry and Back); INV-28
("a switch in one tab must never retarget another tab's in-flight request"), INV-29 ("last opened and every registry
change happen only after `assess_workspace` returns READY/WARMING"), INV-31 ("at no moment do two workspaces accept
requests or run jobs"; a confirmed save of A finishes in A), INV-32 ("before any workspace opens (at each switch after
the current workspace has closed), every write journal of the instance is recovered"). BL-0154's obligations: S0187
F1's shape, the quiesce before the window, S0179 Q1; BL-0103's "a create ... requested while the switch's recovery
runs starts only after it". The scheduler is the product's, over the fake engine (`tests/platform/fake_job_engine.py`);
the record, the registry, the probe and the open's real work are the product's, on the test's own temp folders.
"""

from __future__ import annotations

import faulthandler
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.boot.core import AppConfigInvalid, Blocked, Ended, OpenFailed, Recovering, WorkspaceOpened, undone_notices
from app.boot.opening import BootOpener
from app.boot.sequence import Boot
from app.boot.switching import Switcher
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine import EngineEvent, EngineFailure, EngineRefusal
from app.platform.engine_jobs.opening import EncryptedFile, Opened
from app.platform.engine_jobs.queue import JobSpec, QueuePolicy
from app.platform.engine_jobs.recovery import NotRecovered, recover_all_work
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobContext, JobTicket, WorkResult
from app.platform.engine_jobs.text import SWITCH_FINISHING
from app.platform.errors import ErrorCode
from app.platform.observability.events import SWITCH_ENDED
from app.workspaces.access import NotOpen, Open, WorkspaceKey
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import REGISTRY_FILE, Place
from app.workspaces.open_record import Closing, RecoveryRunning, Serving, Shut, WorkspaceLoaded
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.registry import Changed, WorkspaceRegistry
from app.workspaces.switch import (
    Cancelled,
    Ending,
    Idle,
    NeedsUser,
    NotOpened,
    Opening,
    Quiescing,
    Stayed,
    actions,
)
from app.workspaces.switch import Opened as SwitchOpened
from app.workspaces.switch import (
    Recovering as SwitchRecovering,
)
from tests.api.support import RecordingLog
from tests.boot.test_boot_open import loaded, make_workspace, refused
from tests.platform.fake_job_engine import BLOCK, FakeEngine
from tests.platform.test_engine_scheduler import DEADLINE, LockWait, wait_until
from tests.platform.test_recover_all import listed, listing, tried

pytestmark = [pytest.mark.cap("CAP-WS-SWITCH"), pytest.mark.inv("INV-31")]

AT = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
LIN_A = "0192f3a4-5b6c-7d8e-9f00-aaaaaaaaaaaa"
LIN_B = "0192f3a4-5b6c-7d8e-9f00-bbbbbbbbbbbb"
KA = WorkspaceKey("aaaaaaaaaaaaaaaa")
KB = WorkspaceKey("bbbbbbbbbbbbbbbb")
UNKNOWN_KEY = WorkspaceKey("cccccccccccccccc")


@pytest.fixture(autouse=True)
def hang_guard() -> Iterator[None]:
    faulthandler.dump_traceback_later(15 * DEADLINE, exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


@dataclass
class Engine(FakeEngine):
    """The fake engine with the open's ops: `identify` answers the path as its own canonical path and key (folded);
    `recover_list` and `open` answer an empty listing and a published load when nothing is scripted."""

    @override
    def call(
        self,
        op: str,
        params: Mapping[str, object],
        *,
        on_event: Callable[[EngineEvent], None] | None = None,
        spawn: bool = True,
        counted: bool = True,
    ) -> Mapping[str, object] | EngineRefusal | EngineFailure:
        if op == "identify":
            with self._cond:
                eng = self._live
                if eng is None or eng.ended is not None:
                    return EngineFailure("crashed", "no engine is running")
                self.calls.append((eng.serial, op))
            path = str(params["path"])
            return {"canonical": path, "key": path.lower()}
        defaults: dict[str, object] = {"recover_list": listing(), "open": loaded()}
        if op in defaults and not self.scripted.get(op):
            self.scripted.setdefault(op, []).append(defaults[op])
        return super().call(op, params, on_event=on_event, spawn=spawn, counted=counted)

    def ops(self) -> list[str]:
        return [op for _, op in self.calls]


@dataclass
class TickingClock:
    """A clock that moves one minute at each look, so each open's "last opened" is later than the one before."""

    looks: int = 0

    def now(self) -> datetime:
        self.looks += 1
        return AT + timedelta(minutes=self.looks)


@dataclass
class FixedBoot:
    state_now: object

    def state(self) -> Any:
        return self.state_now


def blocking_work(op: str = "block") -> Callable[[JobContext], WorkResult]:
    def work(ctx: JobContext) -> WorkResult:
        ctx.call(op, {})
        return WorkResult("done", ran_user_code=False)

    return work


SAVE_A = JobSpec(kind="save", workspace=KA, waited_for=True, confirmed=True, owner="user")
CREATE = JobSpec(kind="create", workspace=None, waited_for=True, confirmed=True, owner="user")


@dataclass
class Rig:
    tmp: Path
    app: AppFolder
    a: Path
    b: Path
    engine: Engine
    policy: QueuePolicy = field(default_factory=QueuePolicy)
    log: RecordingLog = field(default_factory=RecordingLog)
    quiet_seen: Callable[[int], object] | None = None

    def registry_bytes(self) -> bytes:
        return (self.app.path / REGISTRY_FILE).read_bytes()

    def build(self, *, boot_state: object | None = None, app_problem: AppConfigInvalid | None = None) -> None:
        self.jobs = EngineJobs(
            self.engine,
            wait_engine_lock=LockWait(),
            policy=self.policy,
            log=self.log,
            recover_all=recover_all_work(self.app.path),
        )
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        self.registry = WorkspaceRegistry.load(self.app, clock=TickingClock())
        self.record = OpenWorkspace(self.registry, (self.jobs,), guard=self.jobs.check_announcer)
        self.opener = BootOpener(
            jobs=self.jobs,
            registry=self.registry,
            record=self.record,
            clock=FrozenClock(AT),
            app_local_data=self.app.path,
            app_cache=self.tmp / "app-cache",
            log=self.log,
        )
        self._boot_state = boot_state
        self.switcher = Switcher(
            jobs=self.jobs,
            record=self.record,
            registry=self.registry,
            opener=self.opener,
            boot=self,
            probe=probe_workspace,
            app_local_data=self.app.path,
            log=self.log,
            app_problem=app_problem,
            quiet_seen=self.quiet_seen,
        )

    def state(self) -> Any:  # the boot's status, as the switch reads it
        return self._boot_state if self._boot_state is not None else self.boot.state()

    def start(self, target: Path | None = None) -> Ended:
        """The boot: the record numbers its recover-all, the scheduler starts, A opens in the boot's window."""
        self.build()
        run = self.record.begin_recovery()
        assert isinstance(run, int)
        self.boot = Boot(
            target if target is not None else self.a,
            probe=probe_workspace,
            log=self.log,
            on_recovered=partial(self.record.finish_recovery, run),
            key=KA,
            rows=self.registry.rows(),
            opener=self.opener,
            window_ended=self.jobs.exclusive_ended,
        )
        self.boot.start(self.jobs.start(hold_window=True))
        end = self.boot.wait(DEADLINE)
        assert end is not None
        return end

    def switch(self, key: str, *, retry: bool = False) -> Ending:
        self.switcher.request(key, retry=retry)
        end = self.switcher.wait(DEADLINE)
        assert end is not None
        return end

    def phase(self) -> object:
        return self.switcher.state().phase


def seed(app: AppFolder, key: WorkspaceKey, folder: Path, lineage: str) -> None:
    reg = WorkspaceRegistry.load(app, clock=FrozenClock(datetime(2026, 11, 1, tzinfo=UTC)), new_key=lambda: key)
    place = Place(str(folder), str(folder).lower(), LineageId(lineage), None)
    assert isinstance(reg.record_open(Opened(3, 0, 1, "published"), place), Changed)


def make_rig(tmp_path: Path) -> Rig:
    tmp_path.mkdir(parents=True, exist_ok=True)
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    app = AppFolder.of(folder)
    a = make_workspace(tmp_path, "A", LIN_A)
    b = make_workspace(tmp_path, "B", LIN_B)
    seed(app, KA, a, LIN_A)
    seed(app, KB, b, LIN_B)
    return Rig(tmp_path, app, a, b, Engine())


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = make_rig(tmp_path)
    yield r
    if hasattr(r, "jobs"):
        r.jobs.close()


def opened_a(rig: Rig) -> None:
    end = rig.start()
    assert end.workspace == WorkspaceOpened(KA, "READY", recorded=True)
    assert rig.record.access(KA) == Open(KA)
    wait_until(lambda: not rig.jobs.status().queue.exclusive)


# -- the switch -------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-29")
@pytest.mark.inv("INV-32")
def test_a_switch_closes_a_recovers_every_journal_and_opens_b(rig: Rig) -> None:
    opened_a(rig)
    recover_lists = rig.engine.ops().count("recover_list")
    end = rig.switch(KB)
    assert isinstance(end.end, SwitchOpened)
    assert end.end == SwitchOpened(KB, "READY", recorded=True)
    assert end.target.key == KB
    assert end.previous is not None
    assert end.previous.key == KA
    assert rig.record.record().phase == Serving(KB, "READY")
    assert rig.record.access(KB) == Open(KB)
    assert rig.record.access(KA) == NotOpen(KB, switching=False)
    queue = rig.jobs.status().queue
    assert (queue.open_workspace, queue.exclusive, queue.closing) == (KB, False, False)
    assert rig.engine.ops().count("recover_list") == recover_lists + 1  # the switch's own recover-all
    assert rig.engine.ops()[-5:] == ["recover_list", "identify", "identify", "identify", "open"]  # recovery first
    last = rig.registry.last_opened()
    assert last is not None
    assert last.key == KB
    assert actions(end) == frozenset()
    assert ("switch.ended", {"outcome": "opened", "closed": "yes"}) in [(e.name, f) for e, f in rig.log.lines]


def test_at_no_moment_do_two_workspaces_serve(rig: Rig) -> None:
    opened_a(rig)
    seen: list[tuple[object, object]] = []
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            seen.append((rig.record.access(KA), rig.record.access(KB)))

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    rig.switch(KB)
    rig.switch(KA)
    stop.set()
    sampler.join(DEADLINE)
    assert seen
    assert not any(isinstance(a, Open) and isinstance(b, Open) for a, b in seen)
    assert any(isinstance(a, NotOpen) and a.switching for a, _ in seen)  # the sampler saw a switch under way


# -- before the close: the target that needs the user ----------------------------------------------------------------


def _missing(rig: Rig) -> None:
    (rig.b / "main.beancount").unlink()


def _damaged(rig: Rig) -> None:
    (rig.b / ".finzytrack" / "workspace.json").write_text("{not json")


def _newer(rig: Rig) -> None:
    (rig.b / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 9, "min_reader": 9, "lineage_id": "{LIN_B}", "ledger": {{"root": "main.beancount"}}}}'
    )


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("spoil", [_missing, _damaged, _newer], ids=["missing", "damaged", "newer"])
def test_a_target_that_needs_the_user_leaves_a_open_and_records_nothing(rig: Rig, spoil: Callable[[Rig], None]) -> None:
    opened_a(rig)
    spoil(rig)
    before, ops = rig.registry_bytes(), len(rig.engine.calls)
    end = rig.switch(KB)
    assert isinstance(end.end, NeedsUser)
    assert actions(end) == {"stay", "retry"}
    assert rig.record.access(KA) == Open(KA)
    assert rig.record.record().phase == Serving(KA, "READY")
    assert rig.registry_bytes() == before
    assert len(rig.engine.calls) == ops, "the engine was asked for something before the close"
    assert rig.jobs.status().queue.open_workspace == KA


@pytest.mark.inv("INV-32")
def test_a_target_the_last_recover_all_left_blocked_needs_the_user_and_retry_recovers_first(rig: Rig) -> None:
    rig.engine.scripted = {
        "recover_list": [listing(listed("s1-j1", key=KB, lineage=LIN_B))],
        "recover_try": [tried("stopped", "foreign_bytes")],
    }
    opened_a(rig)
    before = rig.registry_bytes()
    end = rig.switch(KB)
    assert isinstance(end.end, NeedsUser)
    assert isinstance(end.end.problem, Blocked)
    assert rig.record.access(KA) == Open(KA)
    assert rig.registry_bytes() == before
    # Retry: the close and recover-all again first; the journal is undone now, and B opens
    rig.engine.scripted["recover_list"] = [listing(listed("s1-j1", key=KB, lineage=LIN_B))]
    rig.engine.scripted["recover_try"] = [tried("resolved")]
    retried = rig.switch(KB, retry=True)
    assert isinstance(retried.end, SwitchOpened)
    assert retried.notices == (undone_notice("B"),)
    assert rig.record.access(KB) == Open(KB)


@pytest.mark.inv("INV-32")
def test_a_retry_whose_journal_still_blocks_ends_blocked_with_retry_and_back_and_back_reopens_a(rig: Rig) -> None:
    journal = listing(listed("s1-j1", key=KB, lineage=LIN_B))
    rig.engine.scripted = {"recover_list": [journal], "recover_try": [tried("stopped", "foreign_bytes")]}
    opened_a(rig)
    before = rig.registry_bytes()
    rig.engine.scripted = {
        "recover_list": [journal, journal],
        "recover_try": [tried("stopped", "foreign_bytes"), tried("stopped", "foreign_bytes")],
    }
    end = rig.switch(KB, retry=True)
    assert isinstance(end.end, NotOpened)
    assert isinstance(end.end.problem, Blocked)
    assert actions(end) == {"retry", "back"}
    assert isinstance(rig.record.record().phase, Shut)
    assert rig.record.access(KA) == NotOpen(None, switching=False)
    assert rig.registry_bytes() == before
    assert not rig.jobs.status().queue.exclusive  # the window ended with the switch
    lists = rig.engine.ops().count("recover_list")
    back = rig.switch(KA)  # Back: recover-all again, then A
    assert isinstance(back.end, SwitchOpened)
    assert rig.engine.ops().count("recover_list") == lists + 1
    assert rig.record.access(KA) == Open(KA)


# -- Stay -------------------------------------------------------------------------------------------------------------


def test_stay_while_a_confirmed_save_of_a_finishes_keeps_a_open_and_the_save_ends_done(rig: Rig) -> None:
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: (r := rig.jobs.status().queue.running) is not None and r.job.id == save.id)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    assert rig.switcher.view().closing_text == SWITCH_FINISHING
    assert isinstance(rig.record.record().phase, Closing)
    rig.switcher.stay()
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert end.end == Stayed()
    assert rig.record.access(KA) == Open(KA)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    assert rig.jobs.status().queue.open_workspace == KA


def test_a_confirmed_save_of_a_finishes_in_a_before_a_closes(rig: Rig) -> None:
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    assert isinstance(rig.record.record().phase, Closing)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert isinstance(end.end, SwitchOpened)


def test_a_quiet_seen_by_an_earlier_switch_never_closes_a_while_a_confirmed_save_runs(rig: Rig) -> None:
    """BL-0154's obligation (S0187 verifier F1): switch 1 sees quiet; Stay; a confirmed save starts and blocks; switch 2
    starts and is not quiet; switch 1's stale quiet is then fed: it closes nothing, the save ends `Done`, and only
    then does switch 2 close A."""
    order: list[str] = []
    held = threading.Event()
    hold = threading.Event()
    first: list[threading.Thread] = []

    def quiet_seen(serial: int) -> None:
        if serial == 1:
            first.append(threading.current_thread())
            held.set()
            assert hold.wait(DEADLINE)

    rig.quiet_seen = quiet_seen
    opened_a(rig)
    rig.switcher._quiet_seen = quiet_seen  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    assert held.wait(DEADLINE)  # switch 1 saw quiet
    rig.switcher.stay()
    assert rig.record.access(KA) == Open(KA)

    def work(ctx: JobContext) -> WorkResult:
        ctx.call("block", {})
        order.append("save done")
        return WorkResult("done", ran_user_code=False)

    save = rig.jobs.submit(SAVE_A, work)
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)  # switch 2
    wait_until(lambda: isinstance(rig.phase(), Quiescing) and rig.switcher.state().serials == 2)
    hold.set()
    first[0].join(DEADLINE)  # switch 1's thread fed its stale quiet and ended
    assert not first[0].is_alive()
    assert isinstance(rig.record.record().phase, Closing), "a stale quiet closed A while its save ran"
    assert rig.jobs.status().queue.running is not None
    order.append("released")
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert isinstance(end.end, SwitchOpened)
    assert order == ["released", "save done"]


# -- after the close: failures, Back, Retry, Cancel --------------------------------------------------------------------


@pytest.mark.inv("INV-29")
def test_an_open_that_fails_after_the_close_offers_back_which_recovers_and_reopens_a(rig: Rig) -> None:
    opened_a(rig)
    before = rig.registry_bytes()
    rig.engine.scripted["open"] = [refused("encrypted", str(rig.b / "secret.beancount.gpg"))]
    end = rig.switch(KB)
    assert end.end == NotOpened(OpenFailed(EncryptedFile(str(rig.b / "secret.beancount.gpg"))))
    assert actions(end) == {"retry", "back"}
    assert rig.registry_bytes() == before
    assert isinstance(rig.record.record().phase, Shut)
    assert not rig.jobs.status().queue.exclusive
    lists = rig.engine.ops().count("recover_list")
    back = rig.switch(KA)
    assert isinstance(back.end, SwitchOpened)
    assert rig.engine.ops().count("recover_list") == lists + 1
    assert back.previous is None  # nothing was open when Back started
    assert rig.record.access(KA) == Open(KA)


def test_cancel_of_the_switchs_recover_all_queued_behind_a_create_ends_cancelled_with_retry_and_back(rig: Rig) -> None:
    opened_a(rig)
    create = rig.jobs.submit(CREATE, blocking_work())  # app-scoped: not A's, so the quiesce does not wait for it
    assert isinstance(create, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(p := rig.phase(), SwitchRecovering) and p.job is not None)
    view = rig.switcher.view()
    assert view.job is not None
    assert view.job.cancel, "the switch's queued job behind other work is the user's to cancel"
    rig.switcher.cancel()
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert end.end == Cancelled()
    assert actions(end) == {"retry", "back"}
    assert isinstance(rig.record.record().phase, Shut)
    assert create.outcome is None, "the work ahead goes on (§4)"
    rig.engine.release()
    assert create.wait(DEADLINE) == Done("done")


def test_cancel_behind_a_stuck_engine_ends_the_switch_cancelled(rig: Rig) -> None:
    """BL-0154: a switch's recover-all behind an engine that has not ended (an orphan stuck in the kernel): it waits,
    and is the user's to cancel."""
    rig.engine.stuck = True  # the boot's open retires its engine (it ran user code); that end is never reported
    opened_a(rig)
    assert rig.jobs.status().queue.slot == "ending"
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(p := rig.phase(), SwitchRecovering) and p.job is not None)
    wait_until(lambda: rig.jobs.status().queue.slot == "ending")
    view = rig.switcher.view()
    assert view.job is not None
    assert view.job.cancel
    rig.switcher.cancel()
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert end.end == Cancelled()
    rig.engine.release_ends()
    retried = rig.switch(KB)  # Retry, once the engine has ended: a second recover-all of the session
    assert isinstance(retried.end, SwitchOpened)


def test_cancel_of_the_running_open_ends_cancelled(rig: Rig) -> None:
    opened_a(rig)
    rig.engine.scripted["open"] = [BLOCK, loaded()]
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(p := rig.phase(), Opening) and p.job is not None)
    wait_until(lambda: "open" in rig.engine.ops()[-2:])
    rig.switcher.cancel()
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert end.end == Cancelled()
    assert isinstance(rig.record.record().phase, Shut)


@pytest.mark.inv("INV-32")
def test_reopen_closes_a_recovers_and_opens_a_again(rig: Rig) -> None:
    opened_a(rig)
    rig.engine.scripted["recover_list"] = [listing(listed("s1-j1", key=KA, lineage=LIN_A))]
    rig.engine.scripted["recover_try"] = [tried("resolved")]
    end = rig.switch(KA)
    assert isinstance(end.end, SwitchOpened)
    assert end.notices == (undone_notice("A"),)
    assert rig.record.access(KA) == Open(KA)


# -- refusals ---------------------------------------------------------------------------------------------------------


def test_a_second_switch_while_one_runs_is_refused(rig: Rig) -> None:
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    with pytest.raises(DomainError) as raised:
        rig.switcher.request(KA)
    assert raised.value.code == ErrorCode.OPEN_UNDER_WAY
    rig.engine.release()
    assert rig.switcher.wait(DEADLINE) is not None


def test_a_switch_while_the_boot_runs_is_refused(rig: Rig) -> None:
    rig.build(boot_state=Recovering())
    with pytest.raises(DomainError) as raised:
        rig.switcher.request(KB)
    assert raised.value.code == ErrorCode.OPEN_UNDER_WAY


def test_a_switch_on_a_refused_registry_is_refused_with_its_code(rig: Rig) -> None:
    rig.build(boot_state=Ended(None, None, None), app_problem=AppConfigInvalid("/x/workspaces.json", "not-json", None))
    with pytest.raises(DomainError) as raised:
        rig.switcher.request(KB)
    assert raised.value.code == ErrorCode.APP_CONFIG_INVALID


def test_a_switch_to_an_unknown_key_is_refused(rig: Rig) -> None:
    opened_a(rig)
    with pytest.raises(DomainError) as raised:
        rig.switcher.request(UNKNOWN_KEY)
    assert raised.value.code == ErrorCode.WORKSPACE_UNKNOWN


# -- the window: app-scoped work waits while the switch's recovery runs (BL-0103) -------------------------------------


@pytest.mark.inv("INV-32")
def test_a_create_asked_for_while_the_switchs_recovery_runs_starts_only_after_the_switch(rig: Rig) -> None:
    opened_a(rig)
    rig.engine.scripted["recover_list"] = [BLOCK, listing()]
    rig.switcher.request(KB)
    wait_until(lambda: "recover_list" in rig.engine.ops()[-1:])
    create = rig.jobs.submit(CREATE, blocking_work("ok"))
    assert isinstance(create, JobTicket)
    queue = rig.jobs.status().queue
    assert queue.exclusive
    assert any(j.id == create.id for j in queue.queued), "the create started inside the switch's window"
    rig.engine.release("recover_list")
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert isinstance(end.end, SwitchOpened)
    assert create.wait(DEADLINE) == Done("done")
    ops = rig.engine.ops()
    assert ops.index("ok") > ops.index("open", ops.index("recover_list", len(ops) - 8))  # after the switch's open


def test_max_queued_may_refuse_the_switchs_recover_all_and_the_switch_ends_with_retry_and_back(tmp_path: Path) -> None:
    """BL-0154's question, settled: `max_queued` refuses the switch's own job too (spec §3 makes no exemption). At the
    close only app-scoped work can be queued; the switch ends on its failed screen ("not checked"), nothing opens."""
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    app = AppFolder.of(folder)
    a, b = make_workspace(tmp_path, "A", LIN_A), make_workspace(tmp_path, "B", LIN_B)
    seed(app, KA, a, LIN_A)
    seed(app, KB, b, LIN_B)
    rig = Rig(tmp_path, app, a, b, Engine(), policy=QueuePolicy(max_queued=1))
    try:
        opened_a(rig)
        before = rig.registry_bytes()
        running = rig.jobs.submit(CREATE, blocking_work())
        assert isinstance(running, JobTicket)
        wait_until(lambda: rig.jobs.status().queue.running is not None)
        waiting = rig.jobs.submit(CREATE, blocking_work("ok"))
        assert isinstance(waiting, JobTicket)
        end = rig.switch(KB)
        assert isinstance(end.end, NotOpened)
        assert end.end.problem == Blocked(NotRecovered(None, None, "no_report"))
        assert actions(end) == {"retry", "back"}
        assert isinstance(rig.record.record().phase, Shut)
        assert rig.registry_bytes() == before
        rig.engine.release()
    finally:
        rig.jobs.close()


# -- S0179 Q1: an open the queue cannot take -------------------------------------------------------------------------


def test_an_open_after_the_scheduler_closed_is_not_left_recorded_open(rig: Rig) -> None:
    opened_a(rig)
    real = rig.opener

    @dataclass
    class ClosingOpener:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> WorkspaceOpened:
            rig.jobs.close()  # the app quits between the open job's end and the record's tell
            rig.record.handle(WorkspaceLoaded(KB, LIN_B, mirror_ready=True))
            return WorkspaceOpened(KB, "READY", recorded=True)

    rig.switcher._opener = ClosingOpener()  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    assert isinstance(rig.record.record().phase, Shut)
    assert rig.record.access(KB) == NotOpen(None, switching=False)
    assert real is not None


def test_the_ended_switch_is_logged_without_a_key_or_path(rig: Rig) -> None:
    opened_a(rig)
    _missing(rig)
    rig.switch(KB)
    lines = [(e, f) for e, f in rig.log.lines if e == SWITCH_ENDED]
    assert lines == [(SWITCH_ENDED, {"outcome": "needs_user", "closed": "no"})]


def test_the_idle_view_names_no_switch(rig: Rig) -> None:
    rig.build(boot_state=Ended(None, None, None))
    view = rig.switcher.view()
    assert view.state.phase == Idle(None)
    assert view.job is None
    assert view.closing_text is None


# -- the thread's catch-all (ARCHITECTURE.md §6.3) --------------------------------------------------------------------


def test_an_open_that_raises_ends_the_switch_failed_and_the_next_switch_works(rig: Rig) -> None:
    opened_a(rig)

    @dataclass
    class Raising:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> WorkspaceOpened:
            msg = "boom"
            raise RuntimeError(msg)

    real = rig.switcher._opener  # pyright: ignore[reportPrivateUsage]
    rig.switcher._opener = Raising()  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    assert not rig.jobs.status().queue.exclusive
    assert isinstance(rig.record.record().phase, Shut)
    assert [f["exception_type"] for e, f in rig.log.lines if e.name == "switch.internal_error"] == ["RuntimeError"]
    rig.switcher._opener = real  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)


def test_a_raise_while_judging_the_recovery_leaves_no_run_in_progress_and_the_next_switch_recovers(rig: Rig) -> None:
    opened_a(rig)
    registry = rig.registry

    @dataclass
    class Rows:
        looks: int = 0

        def rows(self) -> Any:
            self.looks += 1
            if self.looks == 3:  # the judgement's look, after the request's two
                msg = "boom"
                raise RuntimeError(msg)
            return registry.rows()

        def registered(self, key: str) -> bool:
            return registry.registered(key)

    rig.switcher._registry = Rows()  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert not isinstance(phase.recovery, type(None))
    assert type(phase.recovery).__name__ == "RecoveryRan", "a run left in progress would refuse every later recover-all"
    rig.switcher._registry = registry  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)


def test_a_raise_before_the_record_holds_the_recovery_ends_its_run_with_its_jobs_outcome(rig: Rig) -> None:
    """The catch-all after the close: the record's run must not stay in progress (every later recover-all would be
    refused). Since round 1 it ends with its job's own outcome, which the job had (so the record, its block check and
    the notices hold what recover-all really did); failed only when that outcome cannot be had (fail closed, INV-32)."""
    opened_a(rig)
    record = rig.record

    class Proxy:
        def __init__(self) -> None:
            self.raised = False

        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def finish_recovery(self, run: int, outcome: Any) -> Any:
            if not self.raised:
                self.raised = True
                msg = "boom"
                raise RuntimeError(msg)
            return record.finish_recovery(run, outcome)

    rig.switcher._record = cast("OpenWorkspace", Proxy())  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert type(phase.recovery).__name__ == "RecoveryRan"
    assert isinstance(phase.recovery.outcome, Done)  # type: ignore[union-attr]
    rig.switcher._record = record  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)


# -- the catch-all reads the record (round 1: V1, RT-F1, RT-F1b, RT-F2, RT-F3, RT-F4) ---------------------------------
#
# Each test injects a raise where the red team or the verifier found one, and asserts that the switch's end agrees with
# the record, the gate and the window afterwards, and that no later request is wedged. The walk below injects a raise
# at every call the switch's thread makes.


class Fault:
    """A one-shot raise at the `at`-th call of the wrapped methods made on the switch's thread (None: never): `after`
    the real call (its effect happened, then the raise) or before it. `calls` names every call it counted."""

    def __init__(self, at: int | None = None, *, after: bool = False) -> None:
        self.at = at
        self.after = after
        self.calls: list[str] = []
        self.fired: str | None = None
        self._lock = threading.Lock()

    def hit(self, label: str) -> bool:
        if threading.current_thread().name != "switch":
            return False
        with self._lock:
            n = len(self.calls)
            self.calls.append(label)
            if n == self.at:
                self.fired = label
                return True
        return False

    def wrap(self, obj: Any, names: set[str], label: str) -> Any:
        return Faulty(obj, names, self, label)


class Faulty:
    """`obj` with the methods `names` passed through `fault`."""

    def __init__(self, obj: Any, names: set[str], fault: Fault, label: str) -> None:
        self._obj, self._names, self._fault, self._label = obj, names, fault, label

    def __getattr__(self, name: str) -> Any:
        real = getattr(self._obj, name)
        if name not in self._names:
            return real

        def call(*args: Any, **kwargs: Any) -> Any:
            if self._fault.hit(f"{self._label}.{name}"):
                if self._fault.after:
                    real(*args, **kwargs)
                msg = f"injected at {self._label}.{name}"
                raise RuntimeError(msg)
            return real(*args, **kwargs)

        return call


LISTENER_CALLS = {"workspace_opened", "workspace_closing", "workspace_stayed", "workspace_closed"}


def inject(rig: Rig, fault: Fault) -> None:
    """Every call the switch's thread makes into the record, its listeners, the queue, the registry and the opener."""
    sw: Any = rig.switcher
    op: Any = rig.opener
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    sw._record = fault.wrap(rig.record, {"handle", "begin_recovery", "finish_recovery", "record"}, "record")
    sw._jobs = fault.wrap(
        rig.jobs, {"exclusive_began", "exclusive_ended", "submit", "wait_quiet", "status", "closed"}, "jobs"
    )
    sw._registry = fault.wrap(rig.registry, {"rows", "registered"}, "rows")
    sw._opener = fault.wrap(rig.opener, {"open"}, "opener")
    op._record = fault.wrap(rig.record, {"handle"}, "opener.record")
    op._jobs = fault.wrap(rig.jobs, {"submit"}, "opener.jobs")
    op._registry = fault.wrap(rig.registry, {"record_open", "registered"}, "opener.registry")


def last_opened_of(rig: Rig, key: str) -> datetime | None:
    return next((r.last_opened for r in rig.registry.rows() if r.key == key), None)


def assert_agrees(rig: Rig, end: Ending, *, runs_before: int, b_opened_before: datetime | None) -> None:
    """The switch's end agrees with the record, the gate, the queue and the window."""
    record = rig.record.record()
    queue = rig.jobs.status().queue
    assert isinstance(rig.switcher.state().phase, Idle)
    assert not queue.exclusive, "the switch's window is still held"
    assert not queue.closing, "the queue still quiesces"
    ran = record.runs > runs_before
    match end.end:
        case SwitchOpened(key=key, mirror=mirror, recorded=recorded):
            assert ran
            assert record.phase == Serving(key, mirror)
            assert rig.record.access(key) == Open(key)
            assert queue.open_workspace == key
            assert recorded == (last_opened_of(rig, key) != b_opened_before)
        case Stayed() | NeedsUser():
            assert not ran
            assert record.phase == Serving(KA, "READY")
            assert rig.record.access(KA) == Open(KA)
            assert queue.open_workspace == KA
        case Cancelled() | NotOpened():
            assert isinstance(record.phase, Shut)
            assert not record.phase.switching
            assert rig.record.access(KA) == NotOpen(None, switching=False)
            assert queue.open_workspace is None
            assert actions(end) == {"retry", "back"}
    if ran:
        if isinstance(record.phase, Shut):
            assert not isinstance(record.phase.recovery, RecoveryRunning), (
                "a run left in progress refuses every later one"
            )
        assert record.recovered is not None
        rows = rig.registry.rows()
        assert end.notices == undone_notices(record.recovered, rows, str(rig.b), KB, LIN_B)
    else:
        assert end.notices == ()


def assert_not_wedged(rig: Rig) -> None:
    """A later switch runs and opens (no window, record or queue state left behind)."""
    serving = rig.record.record().phase
    to = KB if serving == Serving(KA, "READY") else KA
    after = rig.switch(to)
    assert isinstance(after.end, SwitchOpened), after.end
    assert rig.record.access(to) == Open(to)


def b_undone(rig: Rig) -> None:
    """The switch's recover-all undoes a save of B (a notice the screen must show)."""
    rig.engine.scripted["recover_list"] = [listing(listed("s1-j1", key=KB, lineage=LIN_B))]
    rig.engine.scripted["recover_try"] = [tried("resolved")]


def faulted_switch(rig: Rig, fault: Fault, *, b_refused: bool = False) -> tuple[Ending, int, datetime | None]:
    opened_a(rig)
    b_undone(rig)
    if b_refused:  # the engine refuses B's open: the switch ends `NotOpened` through `Finish`'s `SwitchStopped`
        rig.engine.scripted["open"] = [refused("encrypted", str(rig.b / "x.gpg"))]
    runs_before = rig.record.record().runs
    b_before = last_opened_of(rig, KB)
    inject(rig, fault)
    end = rig.switch(KB)
    fault.at = None
    return end, runs_before, b_before


def test_V1_a_raise_after_the_record_accepted_the_open_ends_opened_as_the_record_serves(rig: Rig) -> None:
    """Round 1 V1: a raise in "last opened" after the record accepted B's open ended `NotOpened(INTERNAL)` while the
    record served B and the gate answered Open."""
    opened_a(rig)
    b_before = last_opened_of(rig, KB)
    runs = rig.record.record().runs
    opener: Any = rig.opener
    opener._registry = Faulty(rig.registry, {"record_open"}, Fault(0), "registry")
    end = rig.switch(KB)
    assert end.end == SwitchOpened(KB, "READY", recorded=False)
    assert rig.record.record().phase == Serving(KB, "READY")
    assert rig.record.access(KB) == Open(KB)
    assert_agrees(rig, end, runs_before=runs, b_opened_before=b_before)
    assert_not_wedged(rig)


def test_RT_F1_a_raise_after_a_closed_ends_not_opened_frees_the_window_and_a_later_switch_runs(rig: Rig) -> None:
    """Round 1 RT-F1: a raise in `CloseAndRecover` after `CurrentClosed` ended `Stayed()` while A was closed, the
    window held and every later request refused `OPEN_UNDER_WAY`."""
    opened_a(rig)
    runs = rig.record.record().runs
    fault = Fault()
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    fault.at = 1  # the quiesce's `workspace_closing` is call 0; the close's `workspace_closed` is call 1
    end = rig.switch(KB)
    assert fault.fired == "listener.workspace_closed"
    assert isinstance(end.end, NotOpened)
    assert actions(end) == {"retry", "back"}
    assert_agrees(rig, end, runs_before=runs, b_opened_before=None)
    assert_not_wedged(rig)


def test_RT_F1_with_nothing_open_a_raise_after_recover_all_was_numbered_ends_not_opened_and_frees_the_window(
    rig: Rig,
) -> None:
    """Round 1 RT-F1, "same with nothing open in `_ready`": the run begun, then a raise before its job was queued."""
    opened_a(rig)
    rig.engine.scripted["open"] = [refused("encrypted", str(rig.b / "x.gpg"))]
    assert isinstance(rig.switch(KB).end, NotOpened)  # A closed, B refused: nothing open
    runs = rig.record.record().runs
    switcher: Any = rig.switcher
    switcher._jobs = Faulty(rig.jobs, {"submit"}, Fault(0), "jobs")
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    record = rig.record.record()
    assert record.runs == runs + 1
    assert isinstance(record.phase, Shut)
    assert not record.phase.switching
    assert type(record.phase.recovery).__name__ == "RecoveryRan", "a run left in progress refuses every later one"
    assert not rig.jobs.status().queue.exclusive
    rig.switcher._jobs = rig.jobs  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)


def test_with_nothing_open_a_raise_before_the_run_ends_not_opened_with_retry_not_stayed(rig: Rig) -> None:
    """Round 1: with nothing open, a raise before the switch's recover-all began ends "not opened" with Retry: the user
    asked for B and B did not open ("stayed" would show nothing, as if the request had not been made)."""
    opened_a(rig)
    rig.engine.scripted["open"] = [refused("encrypted", str(rig.b / "x.gpg"))]
    assert isinstance(rig.switch(KB).end, NotOpened)  # A closed, B refused: nothing open
    runs = rig.record.record().runs
    switcher: Any = rig.switcher
    switcher._jobs = Faulty(rig.jobs, {"exclusive_began"}, Fault(0), "jobs")
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    assert isinstance(end.end.problem, OpenFailed)
    assert isinstance(end.end.problem.cause, Failed)
    assert end.end.problem.cause.error.code == ErrorCode.INTERNAL
    assert actions(end) == {"retry"}
    record = rig.record.record()
    assert record.runs == runs
    assert isinstance(record.phase, Shut)
    assert not record.phase.switching
    assert not rig.jobs.status().queue.exclusive
    switcher._jobs = rig.jobs
    assert isinstance(rig.switch(KA).end, SwitchOpened)


def test_a_raise_while_closing_again_an_open_the_queue_could_not_take_ends_not_opened(rig: Rig) -> None:
    """Round 1: S0179 Q1's "close it again" (the scheduler closed after the record accepted B) raises at its
    `CurrentClosed`; the record is left `Closing(B)` after the switch's own recover-all, so the catch-all closes it
    (never Stay, which would serve B while the queue holds nothing)."""
    opened_a(rig)
    record = rig.record

    @dataclass
    class ClosingOpener:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> WorkspaceOpened:
            rig.jobs.close()  # the app quits between the open job's end and the record's tell
            record.handle(WorkspaceLoaded(KB, LIN_B, mirror_ready=True))
            return WorkspaceOpened(KB, "READY", recorded=True)

    class Once:
        def __init__(self) -> None:
            self.raised = False

        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            closing_b = record.record().phase == Closing(KB, "READY")
            if type(event).__name__ == "CurrentClosed" and closing_b and not self.raised:
                self.raised = True
                msg = "boom closing B again"
                raise RuntimeError(msg)
            return record.handle(event)

    switcher: Any = rig.switcher
    once = Once()
    switcher._opener = ClosingOpener()
    switcher._record = once
    end = rig.switch(KB)
    assert once.raised
    assert isinstance(end.end, NotOpened)
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert not phase.switching
    assert rig.record.access(KB) == NotOpen(None, switching=False)


def test_RT_F1b_a_raise_after_the_window_began_and_before_the_close_ends_stayed_with_a_serving_and_its_save_runs(
    rig: Rig,
) -> None:
    """Round 1 RT-F1b: a raise between `exclusive_began` and `CurrentClosed` ended `Stayed()` with the window held, so
    an admitted confirmed save of A never started."""
    opened_a(rig)
    real = rig.record._guard  # pyright: ignore[reportPrivateUsage]
    armed = threading.Event()

    def guard() -> None:
        if armed.is_set():
            armed.clear()
            msg = "boom at CurrentClosed"
            raise RuntimeError(msg)
        assert real is not None
        real()

    def seen(serial: int) -> None:
        armed.set()  # the next record event is the close's `CurrentClosed`, after `exclusive_began`

    rig.switcher._quiet_seen = seen  # pyright: ignore[reportPrivateUsage]
    rig.record._guard = guard  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert end.end == Stayed()
    assert rig.record.record().phase == Serving(KA, "READY")
    queue = rig.jobs.status().queue
    assert (queue.exclusive, queue.closing, queue.open_workspace) == (False, False, KA)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: (r := rig.jobs.status().queue.running) is not None and r.job.id == save.id)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    rig.switcher._quiet_seen = None  # pyright: ignore[reportPrivateUsage]
    rig.record._guard = real  # pyright: ignore[reportPrivateUsage]
    assert_not_wedged(rig)


def test_RT_F2_a_raise_in_the_quiesce_announcement_ends_stayed_with_a_serving_again(rig: Rig) -> None:
    """Round 1 RT-F2: the record publishes `Closing` before it tells the queue; a raise there ended `Stayed()` while the
    record stayed `Closing(A)` for ever."""
    opened_a(rig)
    fault = Fault(0)
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert fault.fired == "listener.workspace_closing"
    assert end.end == Stayed()
    assert rig.record.record().phase == Serving(KA, "READY")
    assert rig.record.access(KA) == Open(KA)
    assert not rig.jobs.status().queue.closing
    assert_not_wedged(rig)


def test_RT_F3_a_raise_while_judging_after_recover_all_undid_a_save_keeps_the_undone_notice(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 RT-F3: the catch-all ended with no notices, a false "unchanged" for B's undone save."""
    opened_a(rig)
    b_undone(rig)
    import app.boot.switching as switching

    def boom(*args: Any, **kwargs: Any) -> Any:
        msg = "boom in the judgement"
        raise RuntimeError(msg)

    monkeypatch.setattr(switching, "boot_end", boom)
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    assert end.notices == (undone_notice("B"),)
    monkeypatch.undo()
    assert_not_wedged(rig)


def test_RT_F3_a_raise_in_the_ends_switch_stopped_after_a_block_keeps_the_undone_notice(rig: Rig) -> None:
    """Round 1 RT-F3, "same if `Finish`'s `SwitchStopped` raises after a normal end": recover-all undid a save of A
    and left B's journal blocking, so the switch ends at the judgement; then the record's `SwitchStopped` raises."""
    opened_a(rig)
    rig.engine.scripted["recover_list"] = [
        listing(listed("s1-j1", key=KA, lineage=LIN_A), listed("s1-j2", key=KB, lineage=LIN_B))
    ]
    rig.engine.scripted["recover_try"] = [tried("resolved"), tried("stopped", "foreign_bytes")]
    record = rig.record

    class Once:
        def __init__(self) -> None:
            self.raised = False

        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            if type(event).__name__ == "SwitchStopped" and not self.raised:
                self.raised = True
                msg = "boom in SwitchStopped"
                raise RuntimeError(msg)
            return record.handle(event)

    rig.switcher._record = cast("OpenWorkspace", Once())  # pyright: ignore[reportPrivateUsage]
    end = rig.switch(KB)
    assert isinstance(end.end, NotOpened)
    assert end.notices == (undone_notice("A"),)
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert not phase.switching
    assert not rig.jobs.status().queue.exclusive
    rig.switcher._record = record  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)


def test_RT_F4_a_switch_from_an_open_workspace_with_no_registry_row_is_refused_before_anything(rig: Rig) -> None:
    """Round 1 RT-F4: the open workspace with no row was taken for "nothing open", and the record stayed `Closing`."""
    opened_a(rig)
    registry = rig.registry

    class Rows:
        def rows(self) -> Any:
            return tuple(r for r in registry.rows() if r.key != KA)

        def registered(self, key: str) -> bool:
            return registry.registered(key)

    rig.switcher._registry = Rows()  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(DomainError) as refusal:
        rig.switcher.request(KB)
    assert refusal.value.code == ErrorCode.INTERNAL
    assert rig.record.record().phase == Serving(KA, "READY")
    assert isinstance(rig.switcher.state().phase, Idle)
    rig.switcher._registry = registry  # pyright: ignore[reportPrivateUsage]
    assert_not_wedged(rig)


@pytest.mark.parametrize("b_refused", [False, True], ids=["b_opens", "b_refused"])
def test_a_raise_at_every_call_of_the_switch_ends_it_in_agreement_with_the_record_and_wedges_nothing(
    tmp_path: Path, b_refused: bool
) -> None:
    """Round 1: the walk. A clean switch A -> B (its recover-all undoes a save of B; B opens, or the engine refuses it)
    counts the calls its thread makes into the record, the record's listener, the queue, the registry and the opener;
    then, for each call, a fresh sidecar raises once there, before the call and after it. Every end agrees with the
    record, the gate, the queue and the window (`assert_agrees`), and a later switch opens. Limit: a `submit` that
    raises after it queued its job is not walked: the switch never learns of that job (a limit stated in
    `app.boot.switching`)."""
    clean = make_rig(tmp_path / "clean")
    count = Fault()
    try:
        end, runs, b_before = faulted_switch(clean, count, b_refused=b_refused)
        assert isinstance(end.end, NotOpened if b_refused else SwitchOpened)
        assert end.notices == (undone_notice("B"),)
        assert_agrees(clean, end, runs_before=runs, b_opened_before=b_before)
    finally:
        clean.jobs.close()
    calls = list(count.calls)
    assert len(calls) >= 15, calls
    walked: list[str] = []
    for at, label in enumerate(calls):
        for after in (False, True):
            if after and label.endswith(".submit"):
                continue
            case = make_rig(tmp_path / f"c{at}{'a' if after else 'b'}")
            fault = Fault(at, after=after)
            try:
                end, runs, b_before = faulted_switch(case, fault, b_refused=b_refused)
                assert fault.fired == label, (fault.fired, label)
                try:
                    assert_agrees(case, end, runs_before=runs, b_opened_before=b_before)
                    case.engine.scripted.pop("open", None)  # an open the fault came before: B opens now
                    assert_not_wedged(case)
                except AssertionError as exc:
                    msg = f"raise {'after' if after else 'before'} call {at} ({label}): {end.end!r}"
                    raise AssertionError(msg) from exc
                walked.append(label)
            finally:
                case.jobs.close()
    ends = {"record.handle"} if b_refused else {"listener.workspace_opened", "opener.registry.record_open"}
    assert {
        "listener.workspace_closing",
        "listener.workspace_closed",
        "jobs.exclusive_began",
        "opener.open",
    } | ends <= set(walked)
