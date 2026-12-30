"""The boot's end (ADR-0019, ADR-0063 decision 2, engine-jobs §8.1 "Afterwards" and §9.2; INV-29, INV-32; L10-04,
L10-13, L10.M-1; S0173).

Spec: the boot is `RECOVERING` until its own `recover_all` has ended (engine-jobs §9.2: the lock, `recover_all`, then
the open of the workspace asked for); only then is that workspace assessed, on the recovered files. With no workspace
asked for, the boot ends `NO_WORKSPACE`. A recover-all that never listed, a journal folder it could not list, an
unreadable record or a blocking journal of the target's own lineage block the target (`RECOVERY_BLOCKED`, fail closed,
§8.1), before any folder problem; otherwise the target's folder assessment stands. When the boot's recover-all met no
engine (the stop bound, a failed start or lock wait, an incompatible engine, the app folder gone), the boot reports
`ENGINE_UNAVAILABLE` with that reason (engine-jobs §11's "no engine" row); a Cancel, the app closing or any other end
is not an engine problem. The holder publishes `RECOVERING` until the recover-all answers, then the end, once.
"""

from __future__ import annotations

import errno
import threading
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePath
from typing import cast, get_args

import pytest

from app.boot.core import (
    AppConfigInvalid,
    AppConfigUnreadable,
    AppProblem,
    Blocked,
    Ended,
    NewerAppState,
    Recovering,
    app_phase,
    assess_app,
    boot_end,
    engine_problem,
)
from app.boot.sequence import Boot
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import Clock
from app.platform.engine import JournalFile, UnlistedFolder
from app.platform.engine_jobs.recovery import Blocking, Journal, NotRecovered, Report
from app.platform.engine_jobs.recovery import Reason as RecoveryReason
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import EngineUnavailableDetails, ErrorCode, JobCancelledDetails, error
from app.platform.errors.registry import (
    AppConfigInvalidReason,
    ConfigInvalidReason,
    EngineUnavailableReason,
    LedgerUnavailableReason,
    RecoveryBlockedReason,
)
from app.platform.observability.events import BOOT_ENDED, BOOT_REGISTRY_REFUSED
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.assess import LedgerUnavailable, Look, Openable, WorkspaceProbe
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import (
    InvalidReason,
    Registry,
    RegistryInvalid,
    RegistryNewer,
    Row,
    empty_registry,
)
from app.workspaces.open_record import Recovery, RecoveryRan, Refused, Shut, ToldOpened, WorkspaceLoaded
from app.workspaces.open_workspace import NoRegistry, OpenWorkspace
from app.workspaces.registry import Refused as RegistryRefused
from app.workspaces.registry import RegistryUnreadable, WorkspaceRegistry
from tests.api.support import RecordingLog
from tests.boot.boot_open_support import OPEN_REASONS

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
OTHER = "0192f3a4-5b6c-7d8e-9f00-000000000000"
TARGET = str(PurePath("/books/Personal"))
MANIFEST = (
    f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
).encode()
READY = WorkspaceProbe(Look("folder"), Look("file"), MANIFEST, Look("file"))
MISSING = WorkspaceProbe(Look("missing"))
CLEAN = Done(Report(listed=True))


def journal(*, lineage: str | None = OTHER, readable: bool = True) -> Journal:
    files = (JournalFile("/elsewhere/main.beancount", "k1", created=False),)
    return Journal("/app/local/k/journal", "j1.open", readable, "k", lineage if readable else None, files)


def blocked_by(*blocking: Blocking, unlisted: tuple[UnlistedFolder, ...] = ()) -> Outcome:
    return Done(Report(listed=True, blocking=blocking, unlisted=unlisted))


def unavailable(reason: str) -> Failed:
    return Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason)))  # pyright: ignore[reportArgumentType]


# -- the end, from each recover-all outcome --------------------------------------------------------------------------


def test_with_no_workspace_asked_for_the_boot_ends_no_workspace() -> None:
    end = boot_end(CLEAN, None, None)
    assert end == Ended(None, None, None)
    assert app_phase(end) == "NO_WORKSPACE"


def test_the_boot_is_recovering_until_its_recover_all_ends() -> None:
    assert app_phase(Recovering()) == "RECOVERING"


def test_a_target_assessed_after_a_clean_recovery_keeps_its_folder_assessment() -> None:
    end = boot_end(CLEAN, TARGET, MISSING)
    assert end.workspace == LedgerUnavailable("folder_missing", TARGET)
    assert app_phase(end) == "APP_READY"
    ready = boot_end(CLEAN, TARGET, READY)
    assert isinstance(ready.workspace, Openable)
    assert ready.engine is None


def test_a_recover_all_that_never_listed_blocks_the_target_before_any_folder_problem() -> None:
    end = boot_end(Done(Report(listed=False, why_not_listed="cancelled")), TARGET, MISSING)
    assert end.workspace == Blocked(NotRecovered(None, None, "cancelled"))


def test_a_recover_all_that_failed_without_a_report_blocks_the_target() -> None:
    end = boot_end(Failed(error(ErrorCode.INTERNAL)), TARGET, READY)
    assert end.workspace == Blocked(NotRecovered(None, None, "no_report"))
    assert end.engine is None


def test_a_journal_folder_that_could_not_be_listed_blocks_the_target() -> None:
    folder = UnlistedFolder("/app/local/k/journal", 13)
    end = boot_end(blocked_by(unlisted=(folder,)), TARGET, READY)
    assert end.workspace == Blocked(NotRecovered("/app/local/k/journal", 13))


def test_an_unreadable_record_blocks_the_target() -> None:
    b = Blocking(journal(readable=False), "stopped", "unreadable")
    assert boot_end(blocked_by(b), TARGET, READY).workspace == Blocked(b)


def test_a_blocking_journal_of_the_targets_own_lineage_blocks_it() -> None:
    b = Blocking(journal(lineage=LINEAGE), "stopped", "kept_copy", path="/books/Personal/main.beancount")
    assert boot_end(blocked_by(b), TARGET, READY).workspace == Blocked(b)


def test_without_a_registry_key_the_target_is_matched_by_lineage_only() -> None:
    """A journal recorded under registry key `k` with another lineage does not match a target that has no key yet
    (no registry until BL-0102); matching by the ledger set's files is BL-0257's."""
    b = Blocking(journal(lineage=OTHER), "stopped", "kept_copy")
    assert isinstance(boot_end(blocked_by(b), TARGET, READY).workspace, Openable)


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (unavailable("stopped_often"), "stopped_often"),
        (unavailable("cannot_start"), "cannot_start"),
        (unavailable("incompatible"), "incompatible"),
        (unavailable("app_folder_missing"), "app_folder_missing"),
        (Done(Report(listed=False, why_not_listed="unavailable")), "stopped_often"),
        (Done(Report(listed=False, why_not_listed="start_failed")), "cannot_start"),
        (Done(Report(listed=False, why_not_listed="incompatible")), "incompatible"),
        (Done(Report(listed=False, why_not_listed="app_folder_missing")), "app_folder_missing"),
        (Done(Report(listed=False, why_not_listed="engine.app_folder_missing")), "app_folder_missing"),
    ],
)
def test_a_recover_all_that_met_no_engine_reports_engine_unavailable_with_its_reason(
    outcome: Outcome, reason: str
) -> None:
    assert engine_problem(outcome) == EngineUnavailableDetails(reason)  # pyright: ignore[reportArgumentType]
    end = boot_end(outcome, None, None)
    assert end.engine == EngineUnavailableDetails(reason)  # pyright: ignore[reportArgumentType]
    assert app_phase(end) == "NO_WORKSPACE"


@pytest.mark.parametrize(
    "outcome",
    [
        CLEAN,
        Done(Report(listed=False, why_not_listed="cancelled")),
        Done(Report(listed=False, why_not_listed="protocol_violation")),
        Done(Report(listed=False, why_not_listed="engine.unsupported_platform")),
        unavailable("closing"),
        Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))),
        Done("not a report"),
    ],
)
def test_other_ends_are_not_an_engine_problem(outcome: Outcome) -> None:
    assert engine_problem(outcome) is None


def test_a_job_value_that_is_not_a_report_blocks_the_target() -> None:
    assert boot_end(Done("not a report"), TARGET, READY).workspace == Blocked(NotRecovered(None, None, "no_report"))


# -- the holder -----------------------------------------------------------------------------------------------------


class Ticket:
    """A recover-all job's ticket, answered when the test says so."""

    def __init__(self) -> None:
        self._done = threading.Event()
        self._outcome: Outcome | None = None

    def answer(self, outcome: Outcome) -> None:
        self._outcome = outcome
        self._done.set()

    def wait(self, timeout: float | None = None) -> Outcome | None:
        self._done.wait(timeout)
        return self._outcome


def test_the_holder_is_recovering_until_the_ticket_answers_then_publishes_the_end_once(tmp_path: Path) -> None:
    probed: list[Path] = []
    logged = RecordingLog()

    def probe(folder: Path) -> WorkspaceProbe:
        probed.append(folder)
        return MISSING

    boot = Boot(tmp_path / "Personal", probe=probe, log=logged)
    assert boot.state() == Recovering()
    ticket = Ticket()
    boot.start(ticket)
    assert boot.wait(0.05) is None  # not ended while recover-all runs
    assert boot.state() == Recovering()
    assert probed == []  # the target is assessed only after recover-all (INV-32)
    ticket.answer(CLEAN)
    end = boot.wait(5)
    assert end == Ended(
        str(tmp_path / "Personal"), LedgerUnavailable("folder_missing", str(tmp_path / "Personal")), None
    )
    assert boot.state() == end
    assert probed == [tmp_path / "Personal"]
    assert [(e.name, f) for e, f in logged.lines] == [
        ("boot.ended", {"phase": "LEDGER_UNAVAILABLE", "reason": "folder_missing"})
    ]


@pytest.mark.inv("INV-32")
def test_the_boot_hands_its_recover_all_to_the_open_record_before_it_ends(tmp_path: Path) -> None:
    """S0179: the open-workspace record accepts an open only after a recover-all it saw begin has ended; the boot's
    recover-all is that run (engine-jobs §9.2), handed over before the boot publishes its end."""
    record = OpenWorkspace(NoRegistry(), ())
    run = record.begin_recovery()
    assert isinstance(run, int)
    seen: list[Recovery] = []

    def probe(folder: Path) -> WorkspaceProbe:
        phase = record.record().phase
        assert isinstance(phase, Shut)
        seen.append(phase.recovery)
        return MISSING

    boot = Boot(
        tmp_path / "Personal", probe=probe, log=RecordingLog(), on_recovered=partial(record.finish_recovery, run)
    )
    ticket = Ticket()
    boot.start(ticket)
    assert boot.wait(0.05) is None
    assert record.handle(WorkspaceLoaded(WorkspaceKey("k"), None, "/L/main.beancount")) == (
        Refused("recovery_running"),
    )
    ticket.answer(CLEAN)
    assert boot.wait(5) is not None
    assert seen == [RecoveryRan(run, CLEAN)]  # handed over before the target was probed
    assert record.handle(WorkspaceLoaded(WorkspaceKey("k"), None, "/L/main.beancount")) == (
        ToldOpened(WorkspaceKey("k")),
    )


def test_the_holder_with_no_target_never_probes(tmp_path: Path) -> None:
    def probe(folder: Path) -> WorkspaceProbe:
        raise AssertionError(folder)

    boot = Boot(None, probe=probe, log=RecordingLog())
    boot.start(Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("closing"))))
    assert boot.wait(5) == Ended(None, None, None)


def test_a_probe_that_raises_ends_the_boot_unavailable_unreadable_and_logs_it(tmp_path: Path) -> None:
    """The probe is the boot thread's one catch-all (ARCHITECTURE §6.3): an unexpected error is a failed assessment,
    never a boot that stays RECOVERING for ever."""

    def probe(folder: Path) -> WorkspaceProbe:
        raise RuntimeError(str(folder))

    logged = RecordingLog()
    boot = Boot(tmp_path / "W", probe=probe, log=logged)
    boot.start(CLEAN)
    end = boot.wait(5)
    assert end is not None
    assert end.workspace == LedgerUnavailable("unreadable", str(tmp_path / "W"))
    assert "boot.internal_error" in [e.name for e, _ in logged.lines]


def test_the_holder_starts_once(tmp_path: Path) -> None:
    boot = Boot(None, probe=lambda f: MISSING, log=RecordingLog())
    boot.start(CLEAN)
    with pytest.raises(RuntimeError):
        boot.start(CLEAN)


def test_the_error_type_is_the_registry_one() -> None:
    """Guard on the test's own helper: the failures above are registry errors, as the scheduler's are."""
    assert isinstance(unavailable("closing").error, DomainError)


def test_the_boot_events_reasons_are_the_registrys() -> None:
    reasons = {
        *get_args(LedgerUnavailableReason.__value__),
        *get_args(ConfigInvalidReason.__value__),
        *get_args(RecoveryBlockedReason.__value__),
        *get_args(AppConfigInvalidReason.__value__),  # S0183: the app's own phases
        "newer",
        *OPEN_REASONS,  # S0184: the open's failures (`tests/boot/test_boot_open.py` holds them to the codes)
    }
    fields = {f.name: f.values for f in BOOT_ENDED.fields}
    assert fields["reason"] == reasons
    assert fields["engine"] == set(get_args(EngineUnavailableReason.__value__))


def test_the_blocked_reasons_are_recoverys_plus_not_listed() -> None:
    """Round 1 (F7): a new journal reason in `recovery.Reason` would fail the boot answer's validation (INTERNAL for the
    session) unless the registry's details type gains it too."""
    assert set(get_args(RecoveryBlockedReason.__value__)) == {*get_args(RecoveryReason.__value__), "not_listed"}


# -- the app-level state: the workspace registry (S0183, BL-0341; ADR-0019 `assess_app`, INV-17) ----------------------

REGISTRY_PATH = str(PurePath("/appdata/workspaces.json"))
ROW = Row(
    WorkspaceKey("0123456789abcdef"),
    TARGET,
    "fk",
    LineageId(LINEAGE),
    None,
    datetime(2026, 11, 29, tzinfo=UTC),
)


@pytest.mark.parametrize(
    "registry",
    [empty_registry(), Registry(1, 1, (ROW,))],
    ids=["missing-or-empty", "this-apps-format"],
)
def test_a_registry_this_app_may_write_is_no_app_problem(registry: Registry) -> None:
    assert assess_app(registry, REGISTRY_PATH) is None


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize(
    ("registry", "problem"),
    [
        (RegistryInvalid(None, "not-json"), AppConfigInvalid(REGISTRY_PATH, "not-json", None)),
        (RegistryInvalid("workspaces", "invalid"), AppConfigInvalid(REGISTRY_PATH, "invalid", "workspaces")),
        (RegistryInvalid(None, "not-a-file"), AppConfigInvalid(REGISTRY_PATH, "not-a-file", None)),
        (Registry(1, 1, (ROW,), unknown_fields=True), AppConfigInvalid(REGISTRY_PATH, "unknown_fields", None)),
        (RegistryNewer(3, 2), NewerAppState(REGISTRY_PATH, 3, 2)),
        # a newer registry this app may read is refused too: ADR-0019 refuses newer app state, no read-only mode
        (Registry(2, 1, (ROW,)), NewerAppState(REGISTRY_PATH, 2, 1)),
        (Registry(2, 1, (ROW,), unknown_fields=True), NewerAppState(REGISTRY_PATH, 2, 1)),
        (RegistryUnreadable(errno.EACCES), AppConfigUnreadable(REGISTRY_PATH, errno.EACCES)),
        (RegistryUnreadable(None), AppConfigUnreadable(REGISTRY_PATH, None)),
    ],
    ids=[
        "not-json",
        "bad-field",
        "not-a-file",
        "unknown-fields",
        "newer-unreadable",
        "newer-readable",
        "newer-readable-unknown-fields",
        "unreadable",
        "unreadable-no-errno",
    ],
)
def test_every_registry_this_app_may_not_write_is_an_app_problem(registry: object, problem: object) -> None:
    """Must-not-pass: a registry the holder would refuse to change is never APP_READY (S0182's `_writable`)."""
    assert assess_app(registry, REGISTRY_PATH) == problem  # pyright: ignore[reportArgumentType]


def test_assess_app_refuses_exactly_what_the_holder_refuses_to_change() -> None:
    """The boot and the holder agree: every state the holder's `_writable` refuses is an app problem, and every state it
    writes is none, so the boot open never meets a registry it cannot record (BL-0154)."""
    states = [
        empty_registry(),
        Registry(1, 1, (ROW,)),
        Registry(1, 1, (ROW,), unknown_fields=True),
        Registry(2, 1, (ROW,)),
        RegistryNewer(2, 2),
        RegistryInvalid(None, "too-large"),
        RegistryUnreadable(errno.EIO),
    ]
    for state in states:
        holder = WorkspaceRegistry(cast("AppFolder", object()), state, clock=cast("Clock", object()))
        refused = holder.forget("ffffffffffffffff")  # not a row: a writable registry answers `unknown_key`
        assert isinstance(refused, RegistryRefused), state
        writable = refused.reason == "unknown_key"
        assert (assess_app(state, REGISTRY_PATH) is None) == writable, state


@pytest.mark.parametrize(
    ("problem", "phase"),
    [
        (AppConfigInvalid(REGISTRY_PATH, "not-json", None), "APP_CONFIG_INVALID"),
        (NewerAppState(REGISTRY_PATH, 2, 2), "NEWER_APP_STATE"),
        (AppConfigUnreadable(REGISTRY_PATH, errno.EIO), "APP_CONFIG_UNREADABLE"),
    ],
)
def test_a_refused_registry_ends_the_boot_in_its_app_phase_with_no_workspace_assessed(
    problem: AppProblem, phase: str
) -> None:
    """No workspace opens while the registry is refused (INV-29: nothing can be recorded), so the target is not
    assessed; the engine problem the boot met is kept."""
    end = boot_end(CLEAN, TARGET, READY, problem)
    assert end == Ended(TARGET, None, None, problem)
    assert app_phase(end) == phase
    with_engine = boot_end(unavailable("cannot_start"), TARGET, READY, problem)
    assert with_engine == Ended(TARGET, None, EngineUnavailableDetails("cannot_start"), problem)
    assert app_phase(with_engine) == phase
    assert app_phase(boot_end(CLEAN, None, None, problem)) == phase  # no target asked for: still refused


def test_the_holder_on_a_refused_registry_never_probes_and_logs_the_reason_without_a_path(tmp_path: Path) -> None:
    def probe(folder: Path) -> WorkspaceProbe:
        raise AssertionError(folder)

    logged = RecordingLog()
    problem = AppConfigInvalid(str(tmp_path / "workspaces.json"), "not-json", None)
    boot = Boot(tmp_path / "Personal", probe=probe, log=logged, app=problem)
    ticket = Ticket()
    boot.start(ticket)
    assert boot.wait(0.05) is None
    assert boot.state() == Recovering()  # recovery first (ADR-0063), refused registry or not
    # told at once, before recover-all ends: the reason only, never a path (INV-23)
    assert [(e.name, f) for e, f in logged.lines] == [
        ("boot.registry_refused", {"phase": "APP_CONFIG_INVALID", "reason": "not-json"})
    ]
    ticket.answer(CLEAN)
    assert boot.wait(5) == Ended(str(tmp_path / "Personal"), None, None, problem)
    assert [(e.name, f) for e, f in logged.lines][1:] == [
        ("boot.ended", {"phase": "APP_CONFIG_INVALID", "reason": "not-json"})
    ]
    assert str(tmp_path) not in repr(logged.lines)


@pytest.mark.parametrize(
    ("problem", "fields"),
    [
        (NewerAppState("/x/workspaces.json", 2, 2), {"phase": "NEWER_APP_STATE", "reason": "newer"}),
        (
            AppConfigUnreadable("/x/workspaces.json", errno.EACCES),
            {"phase": "APP_CONFIG_UNREADABLE", "reason": "unreadable"},
        ),
        (
            AppConfigInvalid("/x/workspaces.json", "unknown_fields", None),
            {"phase": "APP_CONFIG_INVALID", "reason": "unknown_fields"},
        ),
    ],
)
def test_each_refusal_is_logged_with_its_phase_and_reason(problem: AppProblem, fields: dict[str, str]) -> None:
    logged = RecordingLog()
    boot = Boot(None, probe=lambda f: MISSING, log=logged, app=problem)
    boot.start(CLEAN)
    assert boot.wait(5) is not None
    assert [(e.name, f) for e, f in logged.lines] == [("boot.registry_refused", fields), ("boot.ended", fields)]


def test_the_registry_events_values_are_the_registrys() -> None:
    """The log line's reasons are the details type's (a new registry reason would otherwise be dropped by redaction)."""
    fields = {f.name: f.values for f in BOOT_REGISTRY_REFUSED.fields}
    assert fields["phase"] == {"APP_CONFIG_INVALID", "NEWER_APP_STATE", "APP_CONFIG_UNREADABLE"}
    assert fields["reason"] == {*get_args(AppConfigInvalidReason.__value__), "newer", "unreadable"}
    ended_fields = {f.name: f.values for f in BOOT_ENDED.fields}
    assert fields["phase"] <= ended_fields["phase"]
    assert fields["reason"] <= ended_fields["reason"]


def test_the_app_config_reasons_are_the_registry_formats_plus_unknown_fields() -> None:
    assert set(get_args(AppConfigInvalidReason.__value__)) == {*get_args(InvalidReason.__value__), "unknown_fields"}


def test_the_boot_publishes_its_end_only_after_its_window_has_ended() -> None:
    """S0188: a switch asked for once the boot shows `Ended` opens its own window; were the boot's end published
    first, the boot's `exclusive_ended` could close the switch's window under its own jobs, which would then never
    start (a switch's jobs start only inside a window)."""
    seen: list[object] = []
    holder: list[Boot] = []

    def window_ended() -> None:
        seen.append(holder[0].state())

    boot = Boot(None, probe=lambda _: WorkspaceProbe(Look("missing")), log=RecordingLog(), window_ended=window_ended)
    holder.append(boot)
    boot.start(Done(Report(listed=True)))
    assert boot.wait(5) is not None
    assert len(seen) == 1
    assert not isinstance(seen[0], Ended), "the end was published before the boot's window ended"
