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

from app.api.switch import switch_data
from app.boot.core import AppConfigInvalid, Blocked, Ended, OpenFailed, Recovering, WorkspaceOpened
from app.boot.opening import BootOpener
from app.boot.sequence import Boot
from app.boot.switching import Switcher, SwitchView
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine import EngineEvent, EngineFailure, EngineRefusal
from app.platform.engine_jobs.opening import EncryptedFile, Opened
from app.platform.engine_jobs.queue import JobSpec, QueuePolicy
from app.platform.engine_jobs.recovery import NotRecovered, recover_all_work
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.scheduler import Done, EngineJobs, JobContext, JobTicket, WorkResult
from app.platform.engine_jobs.text import SWITCH_BROKEN, SWITCH_FINISHING
from app.platform.errors import ErrorCode
from app.platform.observability import Event
from app.platform.observability.events import SWITCH_ENDED, SWITCH_INTERNAL_ERROR
from app.platform.plans import PlanStore
from app.workspaces.access import NotOpen, Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceSlot
from app.workspaces.format.assess import WorkspaceProbe
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import REGISTRY_FILE, Place
from app.workspaces.open_record import Closing, RecoveryRunning, Serving, Shut, WorkspaceLoaded
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.registry import Changed, WorkspaceRegistry
from app.workspaces.switch import (
    Broken,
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
    `recover_list` and `open` answer an empty listing and a published load when nothing is scripted. `open_params`:
    the params of every `open` asked for (S0204: its floor)."""

    open_params: list[dict[str, object]] = field(default_factory=lambda: [])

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
        if op == "open":
            self.open_params.append(dict(params))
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
        self.plans = PlanStore(FrozenClock(AT))
        # S0204: the open workspace's container and the floors, wired as the composition root wires them
        self.floors = GenerationFloors(self.registry)
        self.slot = WorkspaceSlot((self.tmp / "app-cache").resolve(), self.floors)
        self.record = OpenWorkspace(self.registry, (self.jobs, self.plans, self.slot), guard=self.jobs.check_announcer)
        self.opener = BootOpener(
            jobs=self.jobs,
            registry=self.registry,
            record=self.record,
            clock=FrozenClock(AT),
            app_local_data=self.app.path,
            app_cache=self.tmp / "app-cache",
            log=self.log,
            floors=self.floors,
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
        assert isinstance(end, Ending), end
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
    assert end.workspace == WorkspaceOpened(KA, recorded=True)
    assert rig.record.access(KA) == Open(KA)
    wait_until(lambda: not rig.jobs.status().queue.exclusive)


# -- the switch -------------------------------------------------------------------------------------------------------


def test_S0212_a_switch_end_carries_the_kinds_of_drive_the_open_found(rig: Rig) -> None:
    """BL-0166: a switched-to workspace's notice needs its drives: they pass the switch's end."""
    opened_a(rig)
    rig.engine.scripted["open"] = [loaded(drives=("network_share",))]
    end = rig.switch(KB)
    assert end.end == SwitchOpened(KB, recorded=True, drives=("network_share",))


@pytest.mark.inv("INV-29")
@pytest.mark.inv("INV-32")
def test_a_switch_closes_a_recovers_every_journal_and_opens_b(rig: Rig) -> None:
    opened_a(rig)
    recover_lists = rig.engine.ops().count("recover_list")
    end = rig.switch(KB)
    assert isinstance(end.end, SwitchOpened)
    assert end.end == SwitchOpened(KB, recorded=True)
    assert end.target.key == KB
    assert end.previous is not None
    assert end.previous.key == KA
    assert rig.record.record().phase == Serving(KB)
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


@pytest.mark.cap("CAP-DATA-MIRROR")
def test_each_open_sends_the_highest_generation_seen_for_its_key_this_session(rig: Rig) -> None:
    """S0204 (BL-0126; publish.md §3): the floor is the highest number published or served for the key in this
    session, and it survives a switch away and back, so A's `ledger_version` never goes back (even had the OS purged
    A's cache between)."""
    rig.engine.scripted = {"open": [{**loaded(), "number": 4, "ledger_version": "4/sha256:" + "0" * 64}]}
    opened_a(rig)
    assert rig.engine.open_params[-1]["floor"] == 0  # nothing seen yet
    assert rig.floors.floor(KA) == 4
    rig.switch(KB)
    assert rig.engine.open_params[-1]["floor"] == 0  # B's own floor
    assert rig.slot.workspace(KA) is None
    rig.switch(KA)
    assert rig.engine.open_params[-1]["floor"] == 4
    assert rig.slot.workspace(KA) is not None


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
    assert rig.record.record().phase == Serving(KA)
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
    assert isinstance(end, Ending), end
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
            rig.record.handle(WorkspaceLoaded(KB, LIN_B, "/L/main.beancount"))
            return WorkspaceOpened(KB, recorded=True)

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


# -- fail-stop (ARCHITECTURE.md §6.3; S0188 round 2, owner 2026-11-30: "Fail-stop (Recommended)") -------------------
#
# An unexpected exception inside the switch marks it broken at once, under its lock: from then on it refuses Stay,
# Cancel and every new switch, `GET /api/switch` says it did not finish, and it repairs nothing and claims no outcome.
# Each test below injects a raise where a review found one (round 1: V1, RT-F1, RT-F1b, RT-F2, RT-F3; round 2: R2-F1,
# R2-F2, the verifier's F1 and F2), and the walk injects one at every call the switch's thread makes.


class CountingLock:
    """The switch's lock, fair (first come, first served) and counting the threads waiting for it. Fair, because a
    real lock promises no order: a thread that lets it go and takes it again may come after a waiting Stay, and a
    test must meet that worst case (round 2's R2-F1), not the usual one."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._next = 0  # the next ticket
        self._serving = 0  # the ticket that may hold the lock
        self.waiting = 0

    def locked(self) -> bool:
        with self._cond:
            return self._next != self._serving

    def __enter__(self) -> None:
        with self._cond:
            ticket = self._next
            self._next += 1
            if ticket != self._serving:
                self.waiting += 1
                self._cond.wait_for(lambda: ticket == self._serving)
                self.waiting -= 1

    def __exit__(self, *exc: object) -> None:
        with self._cond:
            self._serving += 1
            self._cond.notify_all()


def counting_lock(rig: Rig) -> CountingLock:
    lock = CountingLock()
    rig.switcher._lock = lock  # type: ignore[assignment]
    return lock


class Racer:
    """The user's Stay or Cancel, pressed on its own thread at the instant of a raise: queued on the switch's lock when
    the switch's thread holds it (the race R2-F1 found), else run to its end before the raise."""

    def __init__(self, rig: Rig, lock: CountingLock, press: str) -> None:
        self.rig, self.lock, self.press = rig, lock, press
        self.answer: list[SwitchView] = []
        self.thread: threading.Thread | None = None

    def go(self) -> None:
        switcher = self.rig.switcher
        act = switcher.stay if self.press == "stay" else switcher.cancel
        self.thread = threading.Thread(target=lambda: self.answer.append(act()), name="api", daemon=True)
        held = self.lock.locked()
        self.thread.start()
        if held:
            wait_until(lambda: self.lock.waiting >= 1)
        else:
            self.thread.join(DEADLINE)
            assert not self.thread.is_alive()

    def view(self) -> SwitchView:
        assert self.thread is not None
        self.thread.join(DEADLINE)
        assert not self.thread.is_alive()
        assert len(self.answer) == 1
        return self.answer[0]


class Fault:
    """A one-shot raise at the `at`-th call of the wrapped methods made on the switch's thread (None: never): `after`
    the real call (its effect happened, then the raise) or before it; `racer` pressed at the raise. `calls` names
    every call it counted."""

    def __init__(self, at: int | None = None, *, after: bool = False, racer: Racer | None = None) -> None:
        self.at = at
        self.after = after
        self.racer = racer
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
                if self._fault.racer is not None:
                    self._fault.racer.go()
                msg = f"injected at {self._label}.{name}"
                raise RuntimeError(msg)
            return real(*args, **kwargs)

        return call


LISTENER_CALLS = {"workspace_opened", "workspace_closing", "workspace_stayed", "workspace_closed"}


def inject(rig: Rig, fault: Fault) -> None:
    """Every call the switch's thread makes into the record, its two listeners (the queue and the plan store, as the
    composition root wires them), the queue, the registry and the opener."""
    sw: Any = rig.switcher
    op: Any = rig.opener
    rig.record._listeners = (  # pyright: ignore[reportPrivateUsage]
        fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),
        fault.wrap(rig.plans, LISTENER_CALLS, "plans"),
    )
    sw._record = fault.wrap(rig.record, {"handle", "begin_recovery", "finish_recovery", "record"}, "record")
    sw._jobs = fault.wrap(
        rig.jobs, {"exclusive_began", "exclusive_ended", "submit", "wait_quiet", "status", "closed", "cancel"}, "jobs"
    )
    sw._registry = fault.wrap(rig.registry, {"rows", "registered"}, "rows")
    sw._opener = fault.wrap(rig.opener, {"open"}, "opener")
    op._record = fault.wrap(rig.record, {"handle"}, "opener.record")
    op._jobs = fault.wrap(rig.jobs, {"submit"}, "opener.jobs")
    op._registry = fault.wrap(rig.registry, {"record_open", "registered"}, "opener.registry")


def b_undone(rig: Rig) -> None:
    """The switch's recover-all undoes a save of B (a notice the screen must show)."""
    rig.engine.scripted["recover_list"] = [listing(listed("s1-j1", key=KB, lineage=LIN_B))]
    rig.engine.scripted["recover_try"] = [tried("resolved")]


def assert_broken(rig: Rig, notices: tuple[str, ...]) -> Broken:
    """The switch is broken and stays so: it claims no outcome, says it did not finish, shows only `notices`, and
    refuses Stay, Cancel and every new switch without changing anything."""
    phase = rig.switcher.state().phase
    assert isinstance(phase, Broken), phase
    assert phase.notices == notices
    record = rig.record.record()
    data = switch_data(rig.switcher.view())
    assert (data.phase, data.stay, data.job) == ("BROKEN", False, None)
    assert data.end is not None
    assert (data.end.outcome, data.end.message, data.end.workspace, data.end.actions) == (
        "BROKEN",
        SWITCH_BROKEN,
        None,
        [],
    )
    assert (
        SWITCH_BROKEN
        == "Something went wrong inside Finzytrack. The switch did not finish. Quit Finzytrack and open it again."
    )
    assert rig.switcher.stay().state.phase == phase
    assert rig.switcher.cancel().state.phase == phase
    for key in (KA, KB):
        with pytest.raises(DomainError) as refusal:
            rig.switcher.request(key)
        assert refusal.value.code == ErrorCode.SWITCH_BROKEN
    assert rig.switcher.state().phase == phase
    assert rig.record.record() == record, "a refused request changed the record"
    assert any(e == SWITCH_INTERNAL_ERROR for e, _ in rig.log.lines)
    return phase


def assert_can_quit(rig: Rig) -> None:
    """The app still quits: the scheduler's close answers a job waiting behind whatever the switch left (its window)."""
    waiting = rig.jobs.submit(CREATE, lambda ctx: WorkResult("done", ran_user_code=False))
    rig.jobs.close()
    if isinstance(waiting, JobTicket):
        assert waiting.wait(DEADLINE) is not None, "the quit left a job unanswered"


def broken_switch(rig: Rig, key: str = KB) -> Broken:
    rig.switcher.request(key)
    end = rig.switcher.wait(DEADLINE)
    assert isinstance(end, Broken), end
    return end


def test_an_open_that_raises_breaks_the_switch_and_refuses_the_next(rig: Rig) -> None:
    opened_a(rig)

    @dataclass
    class Raising:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> WorkspaceOpened:
            msg = "boom"
            raise RuntimeError(msg)

    rig.switcher._opener = Raising()  # pyright: ignore[reportPrivateUsage]
    broken_switch(rig)
    assert_broken(rig, ())
    assert [f["exception_type"] for e, f in rig.log.lines if e == SWITCH_INTERNAL_ERROR] == ["RuntimeError"]
    assert_can_quit(rig)


def test_a_raise_while_judging_breaks_the_switch_after_its_run_ended_in_the_record(rig: Rig) -> None:
    opened_a(rig)
    registry = rig.registry

    @dataclass
    class Rows:
        looks: int = 0

        def rows(self) -> Any:
            self.looks += 1
            if self.looks == 3:  # the notices' look after the run ended, after the request's two
                msg = "boom"
                raise RuntimeError(msg)
            return registry.rows()

        def registered(self, key: str) -> bool:
            return registry.registered(key)

    rig.switcher._registry = Rows()  # pyright: ignore[reportPrivateUsage]
    broken_switch(rig)
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert type(phase.recovery).__name__ == "RecoveryRan", "the run's outcome reached the record before the raise"
    assert_broken(rig, ())  # the notices were not read: none shown (the run undid nothing here anyway)


def finish_raises(rig: Rig) -> None:
    """`finish_recovery` raises on the switch's thread every time (R2-F2: the record keeps the run in progress)."""
    record = rig.record

    class Rec:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def finish_recovery(self, run: int, outcome: Any) -> Any:
            if threading.current_thread().name == "switch":
                msg = "finish_recovery raises"
                raise RuntimeError(msg)
            return record.finish_recovery(run, outcome)

    rig.switcher._record = cast("OpenWorkspace", Rec())  # pyright: ignore[reportPrivateUsage]


def test_R2_F2_an_earlier_runs_undo_is_never_shown_as_this_switchs(rig: Rig) -> None:
    """Round 2 R2-F2: the boot's recover-all undid a save of B; the switch's own undoes nothing and its outcome never
    reaches the record. The switch showed the boot's undo as its own; now it shows no notice."""
    b_undone(rig)
    opened_a(rig)
    assert rig.record.record().recovered is not None
    finish_raises(rig)
    broken_switch(rig)
    assert_broken(rig, ())


def test_R2_F2_an_undo_whose_outcome_never_reached_the_record_is_not_shown_a_stated_limit(rig: Rig) -> None:
    """Round 2 R2-F2's other half: the switch's recover-all undoes a save of B, but its outcome never reaches the
    record. No notice is shown (the module's stated limit: the switch never claims a run it cannot read from the
    record), and the record keeps the run in progress for the restart's boot."""
    opened_a(rig)
    b_undone(rig)
    finish_raises(rig)
    broken_switch(rig)
    assert_broken(rig, ())
    phase = rig.record.record().phase
    assert isinstance(phase, Shut)
    assert isinstance(phase.recovery, RecoveryRunning)


def test_V1_a_raise_after_the_record_accepted_the_open_breaks_and_never_claims_opened(rig: Rig) -> None:
    """Round 1 V1's point (a raise in "last opened" after the record accepted B): the switch says it did not finish;
    the gate answers from the record, which serves B."""
    opened_a(rig)
    opener: Any = rig.opener
    opener._registry = Faulty(rig.registry, {"record_open"}, Fault(0), "registry")
    broken_switch(rig)
    assert_broken(rig, ())
    assert rig.record.record().phase == Serving(KB)
    assert rig.record.access(KB) == Open(KB)
    assert_can_quit(rig)


def test_RT_F1_a_raise_after_a_closed_breaks_and_the_gate_refuses_a_as_switching(rig: Rig) -> None:
    """Round 1 RT-F1's point (a raise in `CloseAndRecover` after `CurrentClosed`): it ended `Stayed()` with A closed;
    now broken, and A's requests are refused `WORKSPACE_NOT_OPEN {switching: true}`."""
    opened_a(rig)
    fault = Fault()
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    fault.at = 1  # the quiesce's `workspace_closing` is call 0; the close's `workspace_closed` is call 1
    broken_switch(rig)
    assert fault.fired == "listener.workspace_closed"
    assert_broken(rig, ())
    assert rig.record.access(KA) == NotOpen(None, switching=True)
    assert_can_quit(rig)


def test_with_nothing_open_a_raise_in_the_close_breaks_and_never_claims_an_end(rig: Rig) -> None:
    """Round 1's "nothing open" cases (a raise at the window's start, or at the recover-all's submit): broken."""
    opened_a(rig)
    rig.engine.scripted["open"] = [refused("encrypted", str(rig.b / "x.gpg"))]
    assert isinstance(rig.switch(KB).end, NotOpened)  # A closed, B refused: nothing open
    switcher: Any = rig.switcher
    switcher._jobs = Faulty(rig.jobs, {"submit"}, Fault(0), "jobs")
    broken_switch(rig)
    assert_broken(rig, ())
    assert_can_quit(rig)


def test_a_raise_while_closing_again_an_open_the_queue_could_not_take_breaks(rig: Rig) -> None:
    """Round 1: S0179 Q1's "close it again" (the scheduler closed after the record accepted B) raises at its
    `CurrentClosed`: broken, and the gate refuses B (the record is closing it)."""
    opened_a(rig)
    record = rig.record

    @dataclass
    class ClosingOpener:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> WorkspaceOpened:
            rig.jobs.close()  # the app quits between the open job's end and the record's tell
            record.handle(WorkspaceLoaded(KB, LIN_B, "/L/main.beancount"))
            return WorkspaceOpened(KB, recorded=True)

    class Once:
        def __init__(self) -> None:
            self.raised = False

        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            closing_b = record.record().phase == Closing(KB)
            if type(event).__name__ == "CurrentClosed" and closing_b and not self.raised:
                self.raised = True
                msg = "boom closing B again"
                raise RuntimeError(msg)
            return record.handle(event)

    switcher: Any = rig.switcher
    once = Once()
    switcher._opener = ClosingOpener()
    switcher._record = once
    broken_switch(rig)
    assert once.raised
    assert_broken(rig, ())
    assert rig.record.access(KB) == NotOpen(None, switching=True)


def test_RT_F1b_a_raise_after_the_window_began_and_before_the_close_breaks_never_stayed(rig: Rig) -> None:
    """Round 1 RT-F1b's point (a raise between `exclusive_began` and `CurrentClosed`): broken, not "stayed"; the record
    still closes A, so the gate refuses A; a job waiting behind the window is answered at the quit."""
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
    broken_switch(rig)
    assert_broken(rig, ())
    assert rig.record.record().phase == Closing(KA)
    assert rig.record.access(KA) == NotOpen(None, switching=True)
    assert_can_quit(rig)


def test_RT_F2_a_raise_in_the_quiesce_announcement_breaks_never_stayed(rig: Rig) -> None:
    """Round 1 RT-F2's point (the record published `Closing` and its listener raised): broken; the gate refuses A."""
    opened_a(rig)
    fault = Fault(0)
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    broken_switch(rig)
    assert fault.fired == "listener.workspace_closing"
    assert_broken(rig, ())
    assert rig.record.access(KA) == NotOpen(None, switching=True)


def test_RT_F3_a_raise_while_judging_after_recover_all_undid_a_save_keeps_the_undone_notice(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 RT-F3: the run finished and the record holds it, so its undo is shown (never a false "unchanged")."""
    opened_a(rig)
    b_undone(rig)
    import app.boot.switching as switching

    def boom(*args: Any, **kwargs: Any) -> Any:
        msg = "boom in the judgement"
        raise RuntimeError(msg)

    monkeypatch.setattr(switching, "boot_end", boom)
    broken_switch(rig)
    assert_broken(rig, (undone_notice("B"),))


def test_RT_F3_a_raise_in_the_ends_switch_stopped_after_a_block_keeps_the_undone_notice(rig: Rig) -> None:
    """Round 1 RT-F3, `Finish`'s `SwitchStopped` raising after recover-all undid a save of A and left B blocked."""
    opened_a(rig)
    rig.engine.scripted["recover_list"] = [
        listing(listed("s1-j1", key=KA, lineage=LIN_A), listed("s1-j2", key=KB, lineage=LIN_B))
    ]
    rig.engine.scripted["recover_try"] = [tried("resolved"), tried("stopped", "foreign_bytes")]
    record = rig.record

    class Once:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            if type(event).__name__ == "SwitchStopped":
                msg = "boom in SwitchStopped"
                raise RuntimeError(msg)
            return record.handle(event)

    rig.switcher._record = cast("OpenWorkspace", Once())  # pyright: ignore[reportPrivateUsage]
    broken_switch(rig)
    assert_broken(rig, (undone_notice("A"),))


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
    assert rig.record.record().phase == Serving(KA)
    assert isinstance(rig.switcher.state().phase, Idle)
    rig.switcher._registry = registry  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KB).end, SwitchOpened)


@pytest.mark.parametrize(
    ("listener", "press"), [("workspace_closed", "stay"), ("workspace_closing", "stay"), ("workspace_closed", "cancel")]
)
def test_R2_F1_a_stay_or_cancel_queued_on_the_lock_as_the_close_raises_meets_broken_never_stayed(
    rig: Rig, listener: str, press: str
) -> None:
    """Round 2 R2-F1 (and its `workspace_closing` form, F1b; the verifier's F1): the close's (or the quiesce's)
    listener raises while the user's Stay waits on the switch's lock. Stay was taken from the stale phase and ended
    "stayed" with A closed, and the app refused every switch after; now the mark is set before the lock is let go, so
    the queued Stay (or Cancel) answers broken."""
    opened_a(rig)
    lock = counting_lock(rig)
    racer = Racer(rig, lock, press)
    fault = Fault(0 if listener == "workspace_closing" else 1, racer=racer)
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    broken_switch(rig)
    assert fault.fired == f"listener.{listener}"
    assert isinstance(racer.view().state.phase, Broken), "the queued press met a stale phase"
    assert_broken(rig, ())
    assert rig.record.access(KA) == NotOpen(None, switching=True)
    assert_can_quit(rig)


def test_verifier_F2_a_record_that_raises_at_every_read_breaks_the_switch_never_left_under_way(rig: Rig) -> None:
    """Round 2 verifier F2: a second raise in the catch-all's own record read killed the thread with the switch under
    way for ever. The catch-all now reads nothing before its mark."""
    opened_a(rig)
    record = rig.record

    class Always:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def record(self) -> Any:
            if threading.current_thread().name == "switch":
                msg = "boom"
                raise RuntimeError(msg)
            return record.record()

    rig.switcher._record = cast("OpenWorkspace", Always())  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    assert isinstance(rig.switcher.wait(DEADLINE), Broken), "the switch never ended"
    assert_broken(rig, ())


def test_a_raise_on_an_api_thread_inside_stay_breaks_the_switch_there(rig: Rig) -> None:
    """A raise inside Stay's own step (the record's Stay, on the API's thread) marks broken in that step; the switch's
    thread, still waiting for quiet, then stops at its next look."""
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())  # holds the quiesce open: the switch waits for quiet
    assert isinstance(save, JobTicket)
    wait_until(lambda: (r := rig.jobs.status().queue.running) is not None and r.job.id == save.id)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    record = rig.record

    class StayRaises:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            if type(event).__name__ == "Stay":
                msg = "boom in Stay"
                raise RuntimeError(msg)
            return record.handle(event)

    rig.switcher._record = cast("OpenWorkspace", StayRaises())  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switcher.stay().state.phase, Broken)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    assert isinstance(rig.switcher.wait(DEADLINE), Broken)
    assert_broken(rig, ())
    assert_can_quit(rig)


def test_R2_F3_a_raise_in_the_schedulers_step_after_it_queued_the_recover_all_is_a_failed_run_a_stated_limit(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """@regression-guard (round 2 R2-F3; passes on the base: it pins the corrected limit's wording). A raise inside the
    scheduler's own step after it queued the switch's recover-all is answered `Failed(ENGINE_UNAVAILABLE closing)` by
    `EngineJobs._ask` (no exception reaches the switch, so it is not broken): the switch takes its run as failed and
    ends "not opened" (blocked: the run not recovered) with Retry and Back, never "opened"; the queued recover-all may
    still run (its undo unreported, the stated limit in `app.boot.switching`)."""
    opened_a(rig)
    real = EngineJobs._settle_slot  # pyright: ignore[reportPrivateUsage]
    armed = {"on": True}

    def settle(self: Any) -> None:
        submitting = self._submitting
        if armed["on"] and submitting is not None and submitting[0].kind == "recover_all":
            armed["on"] = False
            msg = "raise in the step after Queued"
            raise RuntimeError(msg)
        real(self)

    monkeypatch.setattr(EngineJobs, "_settle_slot", settle)
    end = rig.switch(KB)
    assert not armed["on"]
    assert isinstance(end.end, NotOpened)
    assert isinstance(end.end.problem, Blocked)  # the run "not recovered" (closing): no open past it
    assert actions(end) == {"retry", "back"}


def test_a_raise_on_an_api_thread_inside_cancel_breaks_the_switch_there(rig: Rig) -> None:
    """A raise inside Cancel's own step (the scheduler's cancel, on the API's thread) marks broken in that step."""
    opened_a(rig)
    create = rig.jobs.submit(CREATE, blocking_work())  # the switch's recover-all queues behind it
    assert isinstance(create, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(p := rig.phase(), SwitchRecovering) and p.job is not None)
    jobs = rig.jobs

    class CancelRaises:
        def __getattr__(self, name: str) -> Any:
            return getattr(jobs, name)

        def cancel(self, job: int) -> Any:
            msg = "boom in cancel"
            raise RuntimeError(msg)

    rig.switcher._jobs = cast("EngineJobs", CancelRaises())  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switcher.cancel().state.phase, Broken)
    rig.engine.release()
    assert create.wait(DEADLINE) == Done("done")
    assert_broken(rig, ())
    rig.switcher._jobs = jobs  # pyright: ignore[reportPrivateUsage]
    assert_can_quit(rig)


def test_the_threads_catch_all_waits_for_a_step_in_progress_and_a_stay_that_came_first_stays_true(rig: Rig) -> None:
    """The catch-all decides under the lock: a Stay whose step is in progress (its record call under the lock) when the
    switch's thread raises outside the lock (in its wait for quiet) ends first; the catch-all queues on the lock, then
    finds the switch ended and only logs (round 3 V3, owner 2026-11-30: only the live switch is marked). Outside the
    lock its check could read the phase before the Stay published and mark after it, over a true "stayed"."""
    opened_a(rig)
    lock = counting_lock(rig)
    go, stay_may_go = threading.Event(), threading.Event()
    jobs, record = rig.jobs, rig.record

    class QuietRaises:
        def __getattr__(self, name: str) -> Any:
            return getattr(jobs, name)

        def wait_quiet(self, timeout: float | None = None) -> bool:
            assert go.wait(DEADLINE)
            msg = "boom in the wait for quiet"
            raise RuntimeError(msg)

    class StayWaits:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def handle(self, event: Any) -> Any:
            if type(event).__name__ == "Stay":
                assert stay_may_go.wait(DEADLINE)
            return record.handle(event)

    rig.switcher._jobs = cast("EngineJobs", QuietRaises())  # pyright: ignore[reportPrivateUsage]
    rig.switcher._record = cast("OpenWorkspace", StayWaits())  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    answer: list[SwitchView] = []
    stay = threading.Thread(target=lambda: answer.append(rig.switcher.stay()), name="api", daemon=True)
    stay.start()
    wait_until(lambda: lock.locked())  # Stay's step holds the lock, its record call waiting
    go.set()
    wait_until(lambda: lock.waiting >= 1)  # the catch-all waits for the Stay's step
    assert not any(e == SWITCH_INTERNAL_ERROR for e, _ in rig.log.lines)
    stay_may_go.set()
    stay.join(DEADLINE)
    assert answer
    wait_until(lambda: any(e == SWITCH_INTERNAL_ERROR for e, _ in rig.log.lines))
    rig.switcher._jobs = jobs  # pyright: ignore[reportPrivateUsage]
    rig.switcher._record = record  # pyright: ignore[reportPrivateUsage]
    for phase in (answer[0].state.phase, rig.switcher.state().phase):
        assert isinstance(phase, Idle)
        assert phase.last is not None
        assert phase.last.end == Stayed()
    assert rig.record.record().phase == Serving(KA)  # the Stay came first: truly stayed
    end = rig.switch(KB)  # nothing broken: the next switch runs
    assert isinstance(end.end, SwitchOpened)


def internal_error_logged(rig: Rig) -> bool:
    return any(e == SWITCH_INTERNAL_ERROR for e, _ in rig.log.lines)


@pytest.mark.parametrize("second", ["ended", "under_way"])
def test_V3_a_raise_on_the_thread_of_a_stayed_switch_never_marks_the_next_switch(rig: Rig, second: str) -> None:
    """Round 3 V3 (class a; owner 2026-11-30: "Mark only the live switch (Recommended)"): a switch that stayed leaves
    its thread finishing the assessment; a new switch to B runs; the first thread then raises, after the new switch
    opened B or while it is still opening B. It only logs: the new switch goes on or stays "opened", B serves, and a
    further switch is not refused SWITCH_BROKEN."""
    opened_a(rig)
    gate = threading.Event()
    first: list[int] = []
    record = rig.record

    def probe(path: Path) -> WorkspaceProbe:
        if not first:
            first.append(threading.get_ident())
            assert gate.wait(DEADLINE)
        return probe_workspace(path)

    class RaisesOnTheFirstThread:
        def __getattr__(self, name: str) -> Any:
            return getattr(record, name)

        def record(self) -> Any:
            if first and threading.get_ident() == first[0]:
                msg = "a bug on the stayed switch's own thread"
                raise RuntimeError(msg)
            return record.record()

    rig.switcher._probe = probe  # pyright: ignore[reportPrivateUsage]
    rig.switcher._record = cast("OpenWorkspace", RaisesOnTheFirstThread())  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    wait_until(lambda: bool(first))
    stayed = rig.switcher.stay().state.phase
    assert isinstance(stayed, Idle)
    assert stayed.last is not None
    assert stayed.last.end == Stayed()
    if second == "ended":
        end = rig.switch(KB)
        gate.set()  # the first switch's thread goes on and raises
        wait_until(partial(internal_error_logged, rig))
    else:
        rig.engine.scripted["open"] = [BLOCK, loaded()]
        rig.switcher.request(KB)
        wait_until(lambda: isinstance(p := rig.phase(), Opening) and p.job is not None)
        gate.set()
        wait_until(partial(internal_error_logged, rig))
        assert isinstance(rig.phase(), Opening), rig.phase()  # the live switch is not the raising thread's
        rig.engine.release("open")
        done = rig.switcher.wait(DEADLINE)
        assert isinstance(done, Ending), done
        end = done
    assert isinstance(end.end, SwitchOpened), end
    phase = rig.switcher.state().phase
    assert isinstance(phase, Idle), phase
    assert phase.last == end
    assert rig.record.record().phase == Serving(KB)
    assert switch_data(rig.switcher.view()).phase == "IDLE"
    rig.switcher._record = record  # pyright: ignore[reportPrivateUsage]
    assert isinstance(rig.switch(KA).end, SwitchOpened)  # not refused SWITCH_BROKEN


def test_R3_RT_F1_a_raise_in_the_ended_log_after_b_opened_keeps_opened(rig: Rig) -> None:
    """Red team run 3 F1 (injected): the `switch.ended` log runs after the table published the end; a raise there is
    a raise after the end, so it only logs (V3's rule) and "opened" stays."""
    opened_a(rig)
    log = rig.log

    def ended_raises(event: Event, /, **fields: object) -> None:
        if event == SWITCH_ENDED:
            msg = "boom in the ended log"
            raise RuntimeError(msg)
        log(event, **fields)

    rig.switcher._log = ended_raises  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    wait_until(partial(internal_error_logged, rig))
    phase = rig.switcher.state().phase
    assert isinstance(phase, Idle), phase
    assert phase.last is not None
    assert isinstance(phase.last.end, SwitchOpened)
    assert rig.record.record().phase == Serving(KB)


def test_R4_F1_a_raise_inside_the_lock_on_a_stayed_switchs_thread_never_marks_the_live_switch(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 4 F1 (kills the mutant "`_feed` ignoring the thread's serial"): the first switch stayed while its thread
    was assessing; switch 2 is opening B. The first thread's next step under the lock (its stale `TargetReady` feed)
    raises inside `_critical`. Owner's rule (mark only the live switch): it only logs; switch 2 is not marked."""
    opened_a(rig)
    gate = threading.Event()
    first: list[int] = []

    def probe(path: Path) -> WorkspaceProbe:
        if not first:
            first.append(threading.get_ident())
            assert gate.wait(DEADLINE)
        return probe_workspace(path)

    rig.switcher._probe = probe  # pyright: ignore[reportPrivateUsage]
    rig.switcher.request(KB)
    wait_until(lambda: bool(first))
    assert isinstance(rig.switcher.stay().state.phase, Idle)
    rig.engine.scripted["open"] = [BLOCK, loaded()]
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(p := rig.phase(), Opening) and p.job is not None)
    import app.boot.switching as switching

    real = switching.transition

    def raising(state: Any, event: Any) -> Any:
        if threading.get_ident() == first[0] and type(event).__name__ == "TargetReady":
            msg = "a bug in a step of the stayed switch's thread"
            raise RuntimeError(msg)
        return real(state, event)

    monkeypatch.setattr(switching, "transition", raising)
    gate.set()
    wait_until(partial(internal_error_logged, rig))
    monkeypatch.setattr(switching, "transition", real)
    assert isinstance(rig.phase(), Opening), rig.phase()  # the live switch is not the raising thread's
    rig.engine.release("open")
    done = rig.switcher.wait(DEADLINE)
    assert isinstance(done, Ending), done
    assert isinstance(done.end, SwitchOpened), done


@pytest.mark.parametrize("b_refused", [False, True], ids=["b_opens", "b_refused"])
def test_a_raise_at_every_call_of_the_switch_breaks_it_refuses_everything_and_the_app_still_quits(
    tmp_path: Path, b_refused: bool
) -> None:
    """The walk (round 1's, in fail-stop form). A clean switch A -> B (its recover-all undoes a save of B; B opens, or
    the engine refuses it) counts the calls its thread makes into the record, the record's two listeners, the queue,
    the registry and the opener; then, for each call, a fresh sidecar raises once there, before the call and after
    it, while the user presses Stay or Cancel at that instant (queued on the switch's lock when the switch's thread
    holds it; each point meets both presses across the two parameters). Every case: a press that ended the switch
    first is only a Stay before anything changed (A serving), and it stays "stayed" (round 3 V3: only the live switch
    is marked); else the switch ends broken, never with an outcome, the notices are B's undo exactly when the switch's
    run had finished, reached the record and its notices were read, and Stay, Cancel and every new switch are refused;
    the app still quits, answering a job that waits."""
    clean = make_rig(tmp_path / "clean")
    count = Fault()
    try:
        opened_a(clean)
        b_undone(clean)
        if b_refused:
            clean.engine.scripted["open"] = [refused("encrypted", str(clean.b / "x.gpg"))]
        inject(clean, count)
        end = clean.switch(KB)
        assert isinstance(end.end, NotOpened if b_refused else SwitchOpened)
        assert end.notices == (undone_notice("B"),)
    finally:
        clean.jobs.close()
    calls = list(count.calls)
    assert len(calls) >= 15, calls
    finished = calls.index("record.finish_recovery")
    read = calls.index("rows.rows", finished)  # the notices' read: from the next call on, the notices are held
    walked: list[str] = []
    for at, label in enumerate(calls):
        for after in (False, True):
            press = ("stay", "cancel")[(at + after + b_refused) % 2]
            case = make_rig(tmp_path / f"c{at}{'a' if after else 'b'}")
            try:
                opened_a(case)
                b_undone(case)
                if b_refused:
                    case.engine.scripted["open"] = [refused("encrypted", str(case.b / "x.gpg"))]
                racer = Racer(case, counting_lock(case), press)
                fault = Fault(at, after=after, racer=racer)
                inject(case, fault)
                case.switcher.request(KB)
                wait_until(partial(internal_error_logged, case))  # logged after the switch's thread decided the mark
                ended = case.switcher.state().phase
                fault.at = None
                try:
                    assert fault.fired == label, (fault.fired, label)
                    answer = racer.view().state.phase
                    if isinstance(answer, Idle):  # the press came first and ended the switch: only a Stay
                        assert press == "stay"  # before anything changed, with A serving
                        assert answer.last is not None
                        assert answer.last.end == Stayed()
                        assert case.record.record().phase == Serving(KA), "stayed while A was not serving"
                        assert case.switcher.state().phase == answer, "a raise after the end marked it"
                        assert_can_quit(case)
                    else:  # broken, or refused while under way (it claims nothing)
                        assert isinstance(ended, Broken), ended
                        assert_broken(case, (undone_notice("B"),) if at > read else ())
                        assert_can_quit(case)
                except AssertionError as exc:
                    msg = f"raise {'after' if after else 'before'} call {at} ({label}), {press}: {ended!r}"
                    raise AssertionError(msg) from exc
                walked.append(label)
            finally:
                case.jobs.close()
    ends = {"record.handle"} if b_refused else {"listener.workspace_opened", "opener.registry.record_open"}
    assert {
        "listener.workspace_closing",
        "plans.workspace_closing",
        "listener.workspace_closed",
        "jobs.exclusive_began",
        "jobs.submit",
        "opener.open",
    } | ends <= set(walked)
