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

import threading
from functools import partial
from pathlib import Path, PurePath
from typing import get_args

import pytest

from app.boot.core import Blocked, Ended, Recovering, app_phase, boot_end, engine_problem
from app.boot.sequence import Boot
from app.domain.errors import DomainError
from app.platform.engine import JournalFile, UnlistedFolder
from app.platform.engine_jobs.recovery import Blocking, Journal, NotRecovered, Report
from app.platform.engine_jobs.recovery import Reason as RecoveryReason
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import EngineUnavailableDetails, ErrorCode, JobCancelledDetails, error
from app.platform.errors.registry import (
    ConfigInvalidReason,
    EngineUnavailableReason,
    LedgerUnavailableReason,
    RecoveryBlockedReason,
)
from app.platform.observability.events import BOOT_ENDED
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.assess import LedgerUnavailable, Look, Openable, WorkspaceProbe
from app.workspaces.open_record import Recovery, RecoveryRan, Refused, Shut, ToldOpened, WorkspaceLoaded
from app.workspaces.open_workspace import NoRegistry, OpenWorkspace
from tests.api.support import RecordingLog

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
    assert record.handle(WorkspaceLoaded(WorkspaceKey("k"), None, (), mirror_ready=True)) == (
        Refused("recovery_running"),
    )
    ticket.answer(CLEAN)
    assert boot.wait(5) is not None
    assert seen == [RecoveryRan(run, CLEAN)]  # handed over before the target was probed
    assert record.handle(WorkspaceLoaded(WorkspaceKey("k"), None, (), mirror_ready=True)) == (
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
    }
    fields = {f.name: f.values for f in BOOT_ENDED.fields}
    assert fields["reason"] == reasons
    assert fields["engine"] == set(get_args(EngineUnavailableReason.__value__))


def test_the_blocked_reasons_are_recoverys_plus_not_listed() -> None:
    """Round 1 (F7): a new journal reason in `recovery.Reason` would fail the boot answer's validation (INTERNAL for the
    session) unless the registry's details type gains it too."""
    assert set(get_args(RecoveryBlockedReason.__value__)) == {*get_args(RecoveryReason.__value__), "not_listed"}
