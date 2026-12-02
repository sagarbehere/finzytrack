"""`GET /api/boot`: the boot's state, served from the first request on (ADR-0019: "`GET /api/boot` answers before the
app is ready"; ARCHITECTURE.md §4.2; L10-09, L10-13; S0173).

Spec: the answer is the envelope's `data` with `app` (`phase`, `version`), `workspace` (the workspace the boot was
asked to open, once assessed: its folder's name and path, its phase, and the problem when it cannot open) and `engine`
(the boot's engine problem, or null). A problem is the registry's entry for its code (message, data-safety statement,
next step, retryable; ARCHITECTURE.md §6.1, EP-27), a best-effort cause sentence naming the folder or file
(PROCESS.md §3: the outcome exact, the cause best effort) and the code's typed details. The route is app-scoped: no
workspace is named, and `meta.workspace_id` is null. The handler only reads the boot's published state (EP-25).
"""

from __future__ import annotations

import errno
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any, get_args

import pytest

from app.api.boot import boot_router
from app.api.health import health_router
from app.boot.core import (
    AppConfigInvalid,
    AppConfigUnreadable,
    AppProblem,
    Blocked,
    Ended,
    NewerAppState,
    NotRecorded,
    OpenFailed,
    Opening,
    Recovering,
    WorkspaceOpened,
    boot_end,
)
from app.boot.text import NO_RETRY_NEXT_STEP
from app.platform.engine import JournalFile
from app.platform.engine_jobs import save_text
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
)
from app.platform.engine_jobs.recovery import Blocking, Journal, NotRecovered, Report
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.scheduler import Done, Failed
from app.platform.engine_jobs.text import unavailable_words
from app.platform.errors import (
    AppConfigInvalidReason,
    EngineStoppedDetails,
    EngineUnavailableDetails,
    ErrorCode,
    JobCancelledDetails,
    LedgerUnavailableReason,
    WritesPausedDetails,
    error,
    spec_for,
)
from app.workspaces.access import Unknown
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Look, Newer, WorkspaceProbe
from app.workspaces.format.manifest import LineageId
from tests.api.support import VERSION, FakeContainer, FixedAccess, FixedBoot, body, client, create_app

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

FOLDER = Path("/books/Personal")
LINEAGE = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")


def boot_answer(state: object) -> dict[str, Any]:
    container = FakeContainer(FixedAccess(Unknown()), boot=FixedBoot(state))  # pyright: ignore[reportArgumentType]
    app = create_app(lambda: container, routers=(health_router(), boot_router()))
    response = client(app).get("/api/boot")
    assert response.status_code == 200, response.text
    answer = body(response)
    assert answer["meta"]["workspace_id"] is None  # app-scoped
    return answer["data"]


def problem_of(data: dict[str, Any], code: str) -> dict[str, Any]:
    """The workspace's problem: the registry's data-safety statement and retryable flag, and its message unless the
    boot words it itself (`RECOVERY_BLOCKED {not_listed}`, round 1 F2); `LEDGER_UNAVAILABLE`'s next step is its
    reason's (F8)."""
    workspace = data["workspace"]
    assert workspace["phase"] == code
    problem = workspace["problem"]
    spec = spec_for(code)
    assert spec is not None
    assert problem["code"] == code
    assert (problem["data_safe"], problem["retryable"]) == (spec.data_safe, spec.retryable)
    if problem["details"].get("reason") != "not_listed":
        assert problem["message"] == spec.message
    if code != "LEDGER_UNAVAILABLE":
        assert problem["next_step"] == spec.next_step
    return problem


def ended(workspace: object, engine: EngineUnavailableDetails | None = None) -> Ended:
    return Ended(str(FOLDER), workspace, engine)  # pyright: ignore[reportArgumentType]


def test_while_the_boots_recover_all_runs_the_answer_is_recovering() -> None:
    assert boot_answer(Recovering()) == {
        "app": {"phase": "RECOVERING", "version": VERSION, "problem": None},
        "workspace": None,
        "engine": None,
        "notices": [],
    }


def test_with_no_workspace_asked_for_the_answer_is_no_workspace() -> None:
    assert boot_answer(Ended(None, None, None)) == {
        "app": {"phase": "NO_WORKSPACE", "version": VERSION, "problem": None},
        "workspace": None,
        "engine": None,
        "notices": [],
    }


def test_an_opened_target_is_ready_with_no_problem() -> None:
    """S0205 (ADR-0015 amendment): an open is READY or refused; there is no WARMING phase."""
    data = boot_answer(ended(WorkspaceOpened("aaaaaaaaaaaaaaaa", recorded=True)))
    assert data["app"] == {"phase": "APP_READY", "version": VERSION, "problem": None}
    want: dict[str, object] = {
        "name": "Personal",
        "path": str(FOLDER),
        "key": "aaaaaaaaaaaaaaaa",
        "phase": "READY",
        "problem": None,
        "drive_notices": [],
    }
    assert data["workspace"] == want


@pytest.mark.parametrize("windows", [False, True])
def test_S0212_a_ready_boot_carries_the_drive_notices_in_the_owners_words(
    monkeypatch: pytest.MonkeyPatch, windows: bool
) -> None:
    """BL-0166 (owner, 2026-12-02: "Both notices (Recommended)"): the open's drives become §11's notices, keyed, in the
    words of `save_text`; on Windows a share shows the Windows notice, then the share's."""
    monkeypatch.setattr(save_text, "on_windows", lambda: windows)
    data = boot_answer(ended(WorkspaceOpened("aaaaaaaaaaaaaaaa", recorded=True, drives=("network_share",))))
    want: list[dict[str, str]] = (
        [
            {"key": "save.best_effort_windows", "text": save_text.BEST_EFFORT_WINDOWS},
            {"key": "save.best_effort_share", "text": save_text.BEST_EFFORT_SHARE},
        ]
        if windows
        else [{"key": "save.best_effort_drive", "text": save_text.BEST_EFFORT_DRIVE}]
    )
    assert data["workspace"]["drive_notices"] == want


def test_S0212_a_workspace_that_did_not_open_carries_no_drive_notice() -> None:
    for state in (
        Opening(str(FOLDER), ()),
        ended(OpenFailed(EncryptedFile("/w/B/x.gpg"))),
        ended(LedgerUnavailable("folder_missing", str(FOLDER))),
    ):
        assert boot_answer(state)["workspace"]["drive_notices"] == []


def test_while_the_target_opens_the_workspace_is_opening() -> None:
    notice = undone_notice("Personal")
    data = boot_answer(Opening(str(FOLDER), (notice,)))
    assert data["app"] == {"phase": "APP_READY", "version": VERSION, "problem": None}
    want: dict[str, object] = {
        "name": "Personal",
        "path": str(FOLDER),
        "key": None,
        "phase": "OPENING",
        "problem": None,
        "drive_notices": [],
    }
    assert data["workspace"] == want
    assert data["notices"] == [{"key": "recovery.undone", "text": "Finzytrack undid an interrupted save in Personal."}]


def test_the_notices_are_carried_whatever_the_end() -> None:
    notices = (undone_notice("Personal"), undone_notice("Shop"))
    for end in (
        Ended(None, None, None, notices=notices),
        Ended(str(FOLDER), Blocked(NotRecovered(None, None, "no_report")), None, notices=notices),
        Ended(str(FOLDER), OpenFailed(NotRecorded("full", None)), None, notices=notices),
    ):
        assert [n["text"] for n in boot_answer(end)["notices"]] == list(notices)


def not_opened(cause: object) -> dict[str, Any]:
    """The open's problem: its code's registry words, phase `NOT_OPENED`."""
    data = boot_answer(ended(OpenFailed(cause)))  # pyright: ignore[reportArgumentType]
    assert data["app"]["phase"] == "APP_READY"
    workspace = data["workspace"]
    assert workspace["phase"] == "NOT_OPENED"
    problem = workspace["problem"]
    spec = spec_for(problem["code"])
    assert spec is not None
    # ENGINE_UNAVAILABLE's Retry is its reason's (S0203 round 1, V1), pinned here as literals (S0203 round 2)
    details: dict[str, object] = problem["details"] or {}
    reason = details.get("reason")
    retryable = (
        spec.retryable if problem["code"] != "ENGINE_UNAVAILABLE" else reason in {"stopped_often", "cannot_start"}
    )
    assert (problem["message"], problem["data_safe"], problem["retryable"]) == (
        spec.message,
        spec.data_safe,
        retryable,
    )
    assert "not changed" not in (problem["cause"] or "")  # recover-all may have undone a save before the open
    return problem


@pytest.mark.error_code("WORKSPACE_NOT_OPENED")
@pytest.mark.parametrize(
    ("cause", "reason", "named"),
    [
        (EncryptedFile(str(FOLDER / "secret.beancount.gpg")), "encrypted", "secret.beancount.gpg"),
        (
            NotLoadable("number_failed", str(FOLDER / "main.beancount"), 12),
            "number_failed",
            "line 12 of main.beancount",
        ),
        (NotLoadable("beancount_failed", str(FOLDER / "main.beancount"), None), "beancount_failed", "main.beancount"),
        (CacheOnShare("/net/share"), "cache_on_share", "/net/share"),
        (CloudOnly(str(FOLDER / "main.beancount")), "cloud_unavailable", "main.beancount"),
        (NotRecorded("write_failed", errno.ENOSPC), "not_recorded", "list of workspaces"),
        (NotRecorded("full", None), "not_recorded", "list of workspaces"),
        (HoldsAppFolder(str(FOLDER)), "app_folder", str(FOLDER)),
    ],
)
def test_an_open_the_ledger_or_the_registry_refused_is_workspace_not_opened(
    cause: object, reason: str, named: str
) -> None:
    problem = not_opened(cause)
    assert problem["code"] == "WORKSPACE_NOT_OPENED"
    assert problem["details"]["reason"] == reason
    assert named in problem["cause"]
    if not (isinstance(cause, NotRecorded) and cause.reason != "write_failed"):  # RT-F5: its own next step
        assert "open finzytrack again" in problem["next_step"].lower()  # no Retry at boot yet (BL-0333)
    assert problem["retryable"] is False


@pytest.mark.parametrize("reason", ["full", "invalid_place", "key_taken"])
def test_RT_F5_a_registry_refusal_does_not_blame_write_permission_or_disk_space(reason: str) -> None:
    """IMP-0078: the cause is generic where it is not known; only a write that failed points at permission and
    space. The words claim nothing is unchanged (`not_opened`)."""
    problem = not_opened(NotRecorded(reason, None))
    assert problem["next_step"] == NO_RETRY_NEXT_STEP
    assert "disk" not in problem["next_step"]
    assert "may write" not in problem["next_step"]


def test_RT_F5_a_registry_write_that_failed_points_at_permission_and_space() -> None:
    problem = not_opened(NotRecorded("write_failed", errno.EACCES))
    assert "may write workspaces.json" in problem["next_step"]
    assert "disk has space" in problem["next_step"]


@pytest.mark.parametrize("why", ["inexact", "replaced", "incomplete"])
def test_S0205_an_open_whose_build_was_not_published_is_not_opened_with_generic_words(why: str) -> None:
    """Owner, 2026-12-01: "W1: refuse the open (Recommended)". IMP-0078: one generic cause text (the reasons are not
    told apart to the user, only in the log); the words claim nothing about what was or was not recorded or changed,
    and the next step is the boot's (no Retry yet, BL-0333)."""
    problem = not_opened(NotPrepared(why))  # type: ignore[arg-type]
    assert problem["details"] == {"reason": "not_prepared", "path": None, "line": None, "errno": None}
    assert problem["cause"] == "Finzytrack could not prepare this ledger for its screens."
    assert "open finzytrack again" in problem["next_step"].lower()
    for claim in ("recorded", "unchanged", "not changed", "saved", "safe"):
        assert claim not in (problem["cause"] + problem["next_step"]).lower()
    assert problem["retryable"] is False


def test_RT_F6_a_folder_holding_an_app_folder_names_it_and_claims_no_change() -> None:
    problem = not_opened(HoldsAppFolder(str(FOLDER)))
    assert problem["details"] == {"reason": "app_folder", "path": str(FOLDER), "line": None, "errno": None}
    assert "Finzytrack's own" in problem["cause"]


def test_a_registry_write_that_failed_says_what_the_system_answered() -> None:
    problem = not_opened(NotRecorded("write_failed", errno.ENOSPC))
    assert problem["details"] == {"reason": "not_recorded", "path": None, "line": None, "errno": errno.ENOSPC}
    assert "did not open it" in problem["cause"]


@pytest.mark.error_code("LEDGER_CHANGING")
@pytest.mark.error_code("WRITES_PAUSED")
@pytest.mark.error_code("INTERNAL")
@pytest.mark.error_code("ENGINE_STOPPED")
@pytest.mark.error_code("ENGINE_UNAVAILABLE")
@pytest.mark.error_code("JOB_CANCELLED")
@pytest.mark.parametrize(
    ("cause", "code"),
    [
        (NotOpened(error(ErrorCode.LEDGER_CHANGING)), "LEDGER_CHANGING"),
        (NotOpened(error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None))), "WRITES_PAUSED"),
        (NotOpened(error(ErrorCode.INTERNAL)), "INTERNAL"),
        (Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails("crashed"))), "ENGINE_STOPPED"),
        (Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails("killed_by_system"))), "ENGINE_STOPPED"),
        (Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("closing"))), "ENGINE_UNAVAILABLE"),
        (Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))), "JOB_CANCELLED"),
    ],
)
def test_an_open_that_ended_with_its_own_code_has_that_codes_words(cause: object, code: str) -> None:
    problem = not_opened(cause)
    assert problem["code"] == code


OPEN_STOPPED = (
    "Beancount itself may be unable to read something in the ledger, such as an amount it cannot compute or a plugin "
    "that stops the program. If bean-check also stops on the ledger, fix the ledger first."
)
"""S0210 (BL-0236, BL-0237; owner, 2026-12-02: "Keep, better message"): the open's own cause for an engine that died
while it opened the ledger, as the spec's literal."""


@pytest.mark.error_code("ENGINE_STOPPED")
def test_the_opens_engine_stopped_says_beancount_may_be_unable_to_read_the_ledger() -> None:
    """A C-parser death (`(10/0) USD`), a plugin's `sys.exit()`: the engine dies, bean-check stops the same way. The
    message, the next step and Try again stay the registry's; the cause says what may be wrong, best effort
    (IMP-0078)."""
    crashed = not_opened(Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails("crashed"))))
    assert crashed["cause"] == OPEN_STOPPED
    spec = spec_for("ENGINE_STOPPED")
    assert spec is not None
    assert (crashed["next_step"], crashed["retryable"]) == (spec.next_step, True)


@pytest.mark.error_code("ENGINE_STOPPED")
def test_an_engine_stopped_by_the_system_keeps_its_own_cause_at_the_open() -> None:
    """@regression-guard (S0210's must-not-pass: it holds on the base): E4, a SIGKILL is the system's (often memory),
    not Beancount's, so no Beancount sentence."""
    killed = not_opened(Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails("killed_by_system"))))
    assert killed["cause"] == (
        "The ledger engine was stopped by the system. This often happens when the computer is low on memory."
    )


@pytest.mark.error_code("ENGINE_UNAVAILABLE")
@pytest.mark.parametrize("reason", ["stopped_often", "cannot_start", "incompatible", "closing", "app_folder_missing"])
def test_only_stopped_often_at_the_open_gets_the_beancount_sentence(reason: str) -> None:
    """S0210: after three quick deaths the next try is refused `stopped_often` before any engine starts (engine-jobs
    §5.3); at the open the sentence follows its message, so the hint stays on the try where it is needed. The other
    reasons are not deaths of this open: their words are unchanged."""
    details = EngineUnavailableDetails(reason)  # pyright: ignore[reportArgumentType]
    problem = not_opened(Failed(error(ErrorCode.ENGINE_UNAVAILABLE, details)))
    words = unavailable_words(details)
    want = f"{words.message} {OPEN_STOPPED}" if reason == "stopped_often" else words.message
    assert problem["cause"] == want
    assert problem["next_step"] == words.next_step


@pytest.mark.error_code("LEDGER_UNAVAILABLE")
def test_a_missing_folder_is_ledger_unavailable_naming_it() -> None:
    problem = problem_of(boot_answer(ended(LedgerUnavailable("folder_missing", str(FOLDER)))), "LEDGER_UNAVAILABLE")
    assert problem["details"] == {"reason": "folder_missing", "path": str(FOLDER), "errno": None}
    assert str(FOLDER) in problem["cause"]


@pytest.mark.error_code("LEDGER_UNAVAILABLE")
def test_a_missing_ledger_file_is_ledger_unavailable_naming_the_file() -> None:
    path = str(FOLDER / "main.beancount")
    problem = problem_of(boot_answer(ended(LedgerUnavailable("ledger_missing", path))), "LEDGER_UNAVAILABLE")
    assert problem["details"]["reason"] == "ledger_missing"
    assert "main.beancount" in problem["cause"]


@pytest.mark.error_code("LEDGER_UNAVAILABLE")
@pytest.mark.parametrize(
    "reason", ["not_a_folder", "not_a_workspace", "ledger_not_a_file", "ledger_elsewhere", "unreadable"]
)
def test_every_unavailable_reason_has_a_cause(reason: str) -> None:
    unavailable = LedgerUnavailable(reason, str(FOLDER), errno.EACCES if reason == "unreadable" else None)  # pyright: ignore[reportArgumentType]
    problem = problem_of(boot_answer(ended(unavailable)), "LEDGER_UNAVAILABLE")
    assert problem["details"]["reason"] == reason
    assert problem["cause"]
    assert problem["next_step"]


@pytest.mark.error_code("LEDGER_UNAVAILABLE")
def test_each_unavailable_reason_has_its_own_cause_and_the_outcome_is_the_same() -> None:
    """Round 1 (F7, F8): the message is the outcome only, the same for every reason; each reason's cause differs."""
    causes: dict[str, str] = {}
    messages: set[str] = set()
    for reason in get_args(LedgerUnavailableReason.__value__):
        problem = problem_of(
            boot_answer(ended(LedgerUnavailable(reason, str(FOLDER / "main.beancount")))), "LEDGER_UNAVAILABLE"
        )
        causes[reason] = problem["cause"]
        messages.add(problem["message"])
    assert len(set(causes.values())) == len(causes), causes
    assert messages == {"Finzytrack cannot open this workspace."}


@pytest.mark.error_code("WS_CONFIG_INVALID")
def test_an_unreadable_manifest_is_ws_config_invalid() -> None:
    path = str(FOLDER / ".finzytrack" / "workspace.json")
    problem = problem_of(boot_answer(ended(ConfigInvalid("not-json", path))), "WS_CONFIG_INVALID")
    assert problem["details"] == {"reason": "not-json", "path": path, "field": None}
    assert "workspace.json" in problem["cause"]


@pytest.mark.error_code("NEWER_WORKSPACE")
def test_a_newer_workspace_is_newer_workspace() -> None:
    problem = problem_of(boot_answer(ended(Newer(3, 2))), "NEWER_WORKSPACE")
    assert problem["details"] == {"format": 3, "min_reader": 2}


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_a_recover_all_that_never_listed_is_recovery_blocked_with_its_screen_text() -> None:
    problem = problem_of(boot_answer(ended(Blocked(NotRecovered(None, None, "no_report")))), "RECOVERY_BLOCKED")
    assert problem["details"] == {"reason": "not_listed", "path": None, "workspace": None}
    assert "unfinished saves" in problem["cause"]
    # round 1 (F2): nobody knows whether an unfinished change exists, so never "could not be undone"
    assert problem["message"] == "Finzytrack cannot open this workspace yet: it could not check for unfinished saves."
    assert "undone" not in problem["message"]


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_a_blocking_journal_is_recovery_blocked_naming_its_file() -> None:
    files = (JournalFile(str(FOLDER / "main.beancount"), "k1", created=False),)
    j = Journal("/app/local/k/journal", "j1.open", True, "k", LINEAGE, files)
    b = Blocking(j, "stopped", "kept_copy", path=str(FOLDER / "main.beancount"))
    problem = problem_of(boot_answer(ended(Blocked(b))), "RECOVERY_BLOCKED")
    assert problem["details"] == {"reason": "stopped", "path": str(FOLDER / "main.beancount"), "workspace": "k"}
    assert problem["cause"]
    assert "undone" in problem["message"]  # a journal was found: the registry's outcome holds


def test_S0195_the_opened_workspace_names_the_registry_key_the_open_recorded() -> None:
    """The open's own key (`WorkspaceOpened.key`, always a registry key) is the answer's, so the screens can name the
    open workspace in a press (Reopen, Back); the boot's key from before the open does not replace it."""
    data = boot_answer(replace(ended(WorkspaceOpened("bbbbbbbbbbbbbbbb", recorded=True)), key=None))
    assert data["workspace"]["key"] == "bbbbbbbbbbbbbbbb"


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_S0195_a_blocked_boot_names_the_key_its_offers_are_bound_to() -> None:
    """A press from the boot's blocked screen names its target by this key (`POST /api/workspaces/{key}/open`)."""
    files = (JournalFile(str(FOLDER / "main.beancount"), "k1", created=False),)
    j = Journal("/app/local/k/journal", "j1.open", True, "k", LINEAGE, files)
    b = Blocking(j, "stopped", "kept_copy", path=str(FOLDER / "main.beancount"))
    data = boot_answer(replace(ended(Blocked(b)), key="aaaaaaaaaaaaaaaa"))
    assert data["workspace"]["key"] == "aaaaaaaaaaaaaaaa"
    assert data["workspace"]["problem"]["offers"]  # bound to that key


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_S0195_a_folder_the_registry_does_not_know_has_no_key_and_no_offers() -> None:
    files = (JournalFile(str(FOLDER / "main.beancount"), "k1", created=False),)
    j = Journal("/app/local/k/journal", "j1.open", True, "k", LINEAGE, files)
    b = Blocking(j, "stopped", "kept_copy", path=str(FOLDER / "main.beancount"))
    data = boot_answer(ended(Blocked(b)))
    assert data["workspace"]["key"] is None
    assert data["workspace"]["problem"]["offers"] == []


@pytest.mark.error_code("LEDGER_UNAVAILABLE")
def test_S0195_a_problem_answer_names_the_boots_key() -> None:
    data = boot_answer(replace(ended(LedgerUnavailable("folder_missing", str(FOLDER))), key="aaaaaaaaaaaaaaaa"))
    assert data["workspace"]["key"] == "aaaaaaaaaaaaaaaa"


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_an_unreadable_record_never_names_the_target_as_its_workspace() -> None:
    """Round 1 (F5): a record that cannot be read names no workspace."""
    j = Journal("/app/local/x/journal", "j1.open", False, None, None, ())
    problem = problem_of(boot_answer(ended(Blocked(Blocking(j, "failed")))), "RECOVERY_BLOCKED")
    assert "Personal" not in problem["cause"]


@pytest.mark.error_code("ENGINE_UNAVAILABLE")
def test_a_boot_that_met_no_engine_reports_the_engine_problem() -> None:
    data = boot_answer(Ended(None, None, EngineUnavailableDetails("cannot_start")))
    engine = data["engine"]
    assert engine == {
        "code": "ENGINE_UNAVAILABLE",
        "message": "The ledger engine could not start.",
        "data_safe": False,
        "next_step": "Press Retry. If it keeps failing, reinstall Finzytrack.",
        "retryable": True,
        "cause": "Finzytrack checks for unfinished saves before it opens a workspace, and it needs the ledger engine "
        "for that. No workspace opens until the engine works.",
        "details": {"reason": "cannot_start"},
    }


@pytest.mark.error_code("ENGINE_UNAVAILABLE")
@pytest.mark.parametrize("reason", ["cannot_start", "stopped_often", "incompatible", "app_folder_missing"])
def test_the_boots_engine_problem_claims_nothing_the_boot_cannot_know(reason: str) -> None:
    """Round 1 (F3): at boot recover-all never ran, so no text says the files are safe or that ledgers can be read."""
    engine = boot_answer(Ended(None, None, EngineUnavailableDetails(reason)))["engine"]  # pyright: ignore[reportArgumentType]
    assert engine["data_safe"] is False
    words = " ".join((engine["message"], engine["cause"], engine["next_step"])).lower()
    assert "safe" not in words
    assert "look at your ledgers" not in words


def test_the_product_serves_the_boot_route() -> None:
    """The route is among the product's routers, app-scoped (the route-scope check runs when the app is built)."""
    container = FakeContainer(FixedAccess(Unknown()))
    response = client(create_app(lambda: container)).get("/api/boot")
    assert response.status_code == 200
    assert body(response)["data"]["app"]["phase"] == "RECOVERING"


@pytest.mark.error_code("RECOVERY_BLOCKED")
@pytest.mark.parametrize(
    ("reason", "retryable"),
    [("cannot_start", True), ("stopped_often", True), ("incompatible", False), ("app_folder_missing", False)],
)
def test_saves_not_checked_because_of_the_engine_follow_the_engines_retry(reason: str, retryable: bool) -> None:
    """Round 2 (R2-F1; owner, 2026-11-29: "Follow the engine (Recommended)"): the workspace problem takes the engine
    problem's Retry flag and next step, so one answer never offers Retry beside "Reinstall Finzytrack"."""
    outcome = Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason)))  # pyright: ignore[reportArgumentType]
    data = boot_answer(boot_end(outcome, str(FOLDER), WorkspaceProbe(Look("missing"))))
    problem, engine = data["workspace"]["problem"], data["engine"]
    assert problem["code"] == "RECOVERY_BLOCKED"
    assert problem["details"]["reason"] == "not_listed"
    assert (problem["retryable"], problem["next_step"]) == (engine["retryable"], engine["next_step"])
    assert engine["retryable"] is retryable
    if not retryable:
        assert "retry" not in (problem["next_step"] + problem["cause"]).lower()
    if reason == "app_folder_missing":  # round 3 (R3-F1): the screen's own cause is kept, never the generic one
        assert "Its data folder was removed or replaced while Finzytrack was open" in problem["cause"]


@pytest.mark.error_code("RECOVERY_BLOCKED")
def test_saves_not_checked_on_a_refused_platform_offer_no_retry() -> None:
    """Round 2: a run that never listed because the engine refused the platform has no engine problem, and its screen
    offers no Retry, so neither does the problem."""
    outcome = Done(Report(listed=False, why_not_listed="engine.unsupported_platform"))
    data = boot_answer(boot_end(outcome, str(FOLDER), WorkspaceProbe(Look("missing"))))
    problem = data["workspace"]["problem"]
    assert data["engine"] is None
    assert problem["retryable"] is False
    assert "retry" not in (problem["next_step"] + problem["cause"]).lower()


# -- the app-level state: a refused workspace registry (S0183, BL-0341) -----------------------------------------------

REGISTRY_PATH = str(PurePosixPath("/appdata/workspaces.json"))
APP_PROBLEMS: dict[str, AppProblem] = {
    "APP_CONFIG_INVALID": AppConfigInvalid(REGISTRY_PATH, "not-json", None),
    "NEWER_APP_STATE": NewerAppState(REGISTRY_PATH, 2, 2),
    "APP_CONFIG_UNREADABLE": AppConfigUnreadable(REGISTRY_PATH, errno.EACCES),
}


def app_problem_of(data: dict[str, Any], code: str) -> dict[str, Any]:
    """The app's problem: the registry's entry for its code, with no workspace assessed."""
    assert data["app"]["phase"] == code
    assert data["workspace"] is None
    problem = data["app"]["problem"]
    spec = spec_for(code)
    assert spec is not None
    assert problem["code"] == code
    assert (problem["message"], problem["data_safe"], problem["retryable"], problem["next_step"]) == (
        spec.message,
        spec.data_safe,
        spec.retryable,
        spec.next_step,
    )
    return problem


@pytest.mark.error_code("APP_CONFIG_INVALID")
def test_a_damaged_registry_is_app_config_invalid_naming_the_file() -> None:
    problem = app_problem_of(
        boot_answer(Ended(str(FOLDER), None, None, APP_PROBLEMS["APP_CONFIG_INVALID"])), "APP_CONFIG_INVALID"
    )
    assert problem["details"] == {"reason": "not-json", "path": REGISTRY_PATH, "field": None}
    assert REGISTRY_PATH in problem["cause"]
    assert "workspaces.json" in problem["next_step"]


@pytest.mark.error_code("APP_CONFIG_INVALID")
def test_a_registry_with_fields_this_app_does_not_know_has_its_own_cause() -> None:
    damaged = app_problem_of(
        boot_answer(Ended(None, None, None, APP_PROBLEMS["APP_CONFIG_INVALID"])), "APP_CONFIG_INVALID"
    )
    unknown = app_problem_of(
        boot_answer(Ended(None, None, None, AppConfigInvalid(REGISTRY_PATH, "unknown_fields", None))),
        "APP_CONFIG_INVALID",
    )
    assert unknown["details"]["reason"] == "unknown_fields"
    assert REGISTRY_PATH in unknown["cause"]
    assert unknown["cause"] != damaged["cause"]


@pytest.mark.error_code("NEWER_APP_STATE")
def test_a_newer_registry_is_newer_app_state() -> None:
    problem = app_problem_of(boot_answer(Ended(None, None, None, APP_PROBLEMS["NEWER_APP_STATE"])), "NEWER_APP_STATE")
    assert problem["details"] == {"format": 2, "min_reader": 2, "path": REGISTRY_PATH}
    assert REGISTRY_PATH in problem["cause"]
    assert "Update Finzytrack" in problem["next_step"]


@pytest.mark.error_code("APP_CONFIG_UNREADABLE")
def test_an_unreadable_registry_is_app_config_unreadable_with_the_systems_answer() -> None:
    problem = app_problem_of(
        boot_answer(Ended(None, None, None, APP_PROBLEMS["APP_CONFIG_UNREADABLE"])), "APP_CONFIG_UNREADABLE"
    )
    assert problem["details"] == {"errno": errno.EACCES, "path": REGISTRY_PATH}
    assert REGISTRY_PATH in problem["cause"]
    no_errno = app_problem_of(
        boot_answer(Ended(None, None, None, AppConfigUnreadable(REGISTRY_PATH, None))), "APP_CONFIG_UNREADABLE"
    )
    assert no_errno["cause"] != problem["cause"]
    assert REGISTRY_PATH in no_errno["cause"]


@pytest.mark.parametrize("code", sorted(APP_PROBLEMS))
def test_every_app_problem_agrees_with_what_the_boot_knows(code: str) -> None:
    """S0173's retro: the outcome, the Retry flag and the next step agree with what the boot knows. The registry is
    read once at start, so nothing in the running app can fix it: never retryable, and every next step ends by opening
    Finzytrack again. The file is never changed (S0182), and the screen says so; "safe" is said only of a newer file,
    where nothing could have been lost (a damaged or unreadable list may be lost)."""
    problem = app_problem_of(boot_answer(Ended(None, None, None, APP_PROBLEMS[code])), code)
    assert problem["retryable"] is False
    assert "retry" not in (problem["message"] + problem["cause"] + problem["next_step"]).lower()
    assert "open finzytrack again" in problem["next_step"].lower()  # no Retry at boot yet (BL-0333)
    assert problem["data_safe"] is (code == "NEWER_APP_STATE")
    words = problem["message"] + " " + problem["cause"]
    assert "safe" not in words.lower()
    if code != "APP_CONFIG_UNREADABLE":
        assert "does not change" in problem["cause"]  # INV-17, ADR-0019: never replaced; true by S0182's holder


def test_a_refused_registry_comes_with_the_boots_engine_problem() -> None:
    data = boot_answer(
        Ended(str(FOLDER), None, EngineUnavailableDetails("cannot_start"), APP_PROBLEMS["NEWER_APP_STATE"])
    )
    assert data["app"]["phase"] == "NEWER_APP_STATE"
    assert data["engine"]["code"] == "ENGINE_UNAVAILABLE"
    assert data["workspace"] is None


@pytest.mark.error_code("APP_CONFIG_INVALID")
@pytest.mark.parametrize("reason", get_args(AppConfigInvalidReason.__value__))
def test_V1_app_config_invalids_outcome_claims_no_cause(reason: str) -> None:
    """S0183 verifier V1: the outcome is the same for every reason and never says "damaged" (a file with unknown fields
    is intact, and something other than a file at the name is not a damaged file); each reason's cause says why."""
    problem = app_problem_of(
        boot_answer(Ended(None, None, None, AppConfigInvalid(REGISTRY_PATH, reason, None))),  # pyright: ignore[reportArgumentType]
        "APP_CONFIG_INVALID",
    )
    assert problem["message"] == "Finzytrack cannot open any workspace: it cannot use its list of workspaces."
    assert "damaged" not in problem["message"]
