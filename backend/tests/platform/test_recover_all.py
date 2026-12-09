"""Recover-all, the sidecar's side (`app.platform.engine_jobs.recovery`; `design/specs/engine-jobs.md` §4's
`recover_all` row, §8.1 and "Afterwards", §9.1 step 6, §9.2; ADR-0063 decision 2; INV-32; S0062).

Written from the spec's lines: "Every journal ends recovered or blocking; none is skipped"; "Cancel during a journal
ends the engine; that journal counts as blocking (reason `cancelled`), and recovery goes on with the next journal in a
new engine"; "An engine crash during a journal makes that journal blocking (reason `failed`) ... recovery goes on
with the next journal after the backoff"; "When the engine cannot run ... every journal not yet tried counts as
blocking (reason `not_tried`)"; Retry "runs `recover_all` again for every journal still `.open`"; "a blocking journal
blocks every open of its own workspace ... (matched by the registry key and lineage id the journal records, §6.5),
and every copy that would read a file it names (matched by `path_key`)"; "A journal whose file list cannot be
read blocks every open". First over a scripted job context (each step's answer chosen by the test), then through the
scheduler with the fake engine (the Cancel, the death and the bound as the table and the shell carry them out).
"""

from __future__ import annotations

import faulthandler
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.platform.engine import EngineFailure, EngineRefusal
from app.platform.engine_jobs.queue import Boot, EngineLockFailed, NoEngine, QueuePolicy, QueueState, transition
from app.platform.engine_jobs.recovery import (
    ENGINE_STOPPED,
    Blocking,
    DeleteCreated,
    DeleteKept,
    Journal,
    Keep,
    NotRecovered,
    Report,
    blocking_for,
    recover_all_spec,
    recover_all_work,
)
from app.platform.engine_jobs.recovery_text import blocked_screen, not_recovered_screen
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobContext, JobTicket, no_engine_reason
from app.platform.errors import EngineStoppedDetails, EngineUnavailableDetails, ErrorCode, JobCancelledDetails, error
from tests.host_paths import host
from tests.platform.fake_job_engine import BLOCK, CRASH, CRASH_TO_BOUND, FakeEngine
from tests.platform.test_engine_queue import run as run_queue
from tests.platform.test_engine_queue import submit, switch_job
from tests.platform.test_engine_scheduler import DEADLINE, LockWait, wait_until

pytestmark = [pytest.mark.inv("INV-32"), pytest.mark.cap("CAP-WS-RECOVER-FIRST")]

ALD = Path(host("/app-data"))
JD1 = host("/app-data/local/k1/journal")
JD2 = host("/app-data/local/k2/journal")


@pytest.fixture(autouse=True)
def hang_guard() -> Iterator[None]:
    faulthandler.dump_traceback_later(15 * DEADLINE, exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


def listed(
    name: str, jd: str = JD1, *, key: str = "k1", lineage: str = "lin1", files: tuple[str, ...] = (host("/L/a"),)
):
    return {
        "journal_dir": jd,
        "name": name,
        "readable": True,
        "workspace_key": key,
        "lineage": lineage,
        "files": [{"path": f, "path_key": f.lower(), "created": False} for f in files],
        "errno": None,
    }


def unreadable(name: str, jd: str = JD1) -> dict[str, Any]:
    return {
        "journal_dir": jd,
        "name": name,
        "readable": False,
        "workspace_key": None,
        "lineage": None,
        "files": [],
        "errno": None,
    }


def listing(
    *journals: dict[str, Any], unlisted: tuple[tuple[str, int | None], ...] = (), linked: bool = False
) -> dict[str, Any]:
    return {
        "journals": list(journals),
        "unlisted": [{"folder": f, "errno": e, "linked": linked} for f, e in unlisted],
        "parts_removed": 0,
    }


def tried(outcome: str, cause: str | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "cause": cause,
        "path": kw.get("path"),
        "entry": kw.get("entry"),
        "detail": kw.get("detail"),
        "errno": kw.get("errno"),
        "inspection": kw.get("inspection"),
    }


def acted(outcome: str = "done", reason: str | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "reason": reason, "path": None, "detail": None, "errno": None}


class Script:
    """A job context whose engine answers each call from a script: per op, a list of answers (a result mapping, an
    `EngineFailure`, an `EngineRefusal`); `fresh` answers each ask for a fresh engine (None: one came)."""

    def __init__(self, answers: Mapping[str, list[object]], fresh: list[EngineFailure | None] | None = None) -> None:
        self.answers = {op: list(a) for op, a in answers.items()}
        self.fresh = list(fresh or [])
        self.log: list[tuple[str, dict[str, object]]] = []

    def call(self, op: str, params: Mapping[str, object], **_: object) -> object:
        self.log.append((op, dict(params)))
        return self.answers[op].pop(0)

    def fresh_engine(self) -> EngineFailure | None:
        self.log.append(("fresh", {}))
        return self.fresh.pop(0) if self.fresh else None

    def listed(self) -> None:
        self.log.append(("listed", {}))

    def ops(self) -> list[str]:
        return [op for op, _ in self.log]


def run(script: Script, *actions: Any) -> Report:
    result = recover_all_work(ALD, actions)(script)  # type: ignore[arg-type] (the context's duck type)
    assert result.ran_user_code is False, "recover-all runs no user code: its engine may serve the next job"
    assert isinstance(result.value, Report)
    return result.value


def reasons(report: Report) -> dict[str, str]:
    return {b.journal.name: b.reason for b in report.blocking}


def every_journal_ends_once(report: Report, names: set[str]) -> None:
    """INV-32: every listed journal ends the run resolved, kept, or blocking, exactly once."""
    seen = [j.name for j in report.undone] + [j.name for j in report.kept] + [b.journal.name for b in report.blocking]
    assert sorted(seen) == sorted(names), seen


CRASHED = EngineFailure("crashed", "the engine's output ended")
CANCELLED = EngineFailure("cancelled", "ended by us")
UNAVAILABLE = EngineFailure("unavailable", "the engine stopped 3 times in 300 s")


# -- the work, step by step -------------------------------------------------------------------------------------------


def test_each_listed_journal_is_tried_after_the_listing_and_ends_with_its_try() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2", JD2, key="k2"), listed("s1-j3"))],
            "recover_try": [
                tried("resolved"),
                tried("stopped", "kept_copy", path=host("/L/a")),
                tried("failed", "io_error", path=host("/L/a"), entry=host("/L/.a.ft-s1-j3.tmp"), errno=5),
            ],
        }
    )
    report = run(s)
    assert s.ops() == ["recover_list", "listed", "recover_try", "recover_try", "recover_try"]
    assert all(p["app_local_data"] == str(ALD) for _, p in s.log if _ != "listed" and _ != "fresh")
    assert [p["name"] for op, p in s.log if op == "recover_try"] == ["s1-j1", "s1-j2", "s1-j3"]
    assert report.listed
    assert [j.name for j in report.undone] == ["s1-j1"]
    assert reasons(report) == {"s1-j2": "stopped", "s1-j3": "failed"}
    failed = next(b for b in report.blocking if b.journal.name == "s1-j3")
    assert (failed.cause, failed.path, failed.entry, failed.errno) == (
        "io_error",
        host("/L/a"),
        host("/L/.a.ft-s1-j3.tmp"),
        5,
    )
    every_journal_ends_once(report, {"s1-j1", "s1-j2", "s1-j3"})


def test_a_cancel_during_a_journal_marks_it_cancelled_and_the_next_is_tried_in_a_fresh_engine() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"), listed("s1-j3"))],
            "recover_try": [tried("resolved"), CANCELLED, tried("resolved")],
        }
    )
    report = run(s)
    assert s.ops() == ["recover_list", "listed", "recover_try", "recover_try", "fresh", "recover_try"]
    assert reasons(report) == {"s1-j2": "cancelled"}
    assert [j.name for j in report.undone] == ["s1-j1", "s1-j3"]


def test_an_engine_death_during_a_journal_marks_it_failed_and_recovery_goes_on() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_try": [CRASHED, tried("resolved")],
        }
    )
    report = run(s)
    assert s.ops() == ["recover_list", "listed", "recover_try", "fresh", "recover_try"]
    [b] = report.blocking
    assert (b.journal.name, b.reason, b.cause) == ("s1-j1", "failed", ENGINE_STOPPED)


def test_when_no_engine_can_run_every_journal_not_yet_tried_is_not_tried() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"), listed("s1-j3"), listed("s1-j4"))],
            "recover_try": [tried("resolved"), CRASHED],
        },
        fresh=[UNAVAILABLE],
    )
    report = run(s)
    assert reasons(report) == {"s1-j2": "failed", "s1-j3": "not_tried", "s1-j4": "not_tried"}
    assert next(b for b in report.blocking if b.journal.name == "s1-j3").cause == "unavailable"
    every_journal_ends_once(report, {"s1-j1", "s1-j2", "s1-j3", "s1-j4"})


def test_a_death_before_the_listing_lists_again_in_a_fresh_engine() -> None:
    """Model `rc_spawn` then `rc_init`: nothing was in hand, so nothing is marked; the listing runs again."""
    s = Script({"recover_list": [CRASHED, listing(listed("s1-j1"))], "recover_try": [tried("resolved")]})
    report = run(s)
    assert s.ops() == ["recover_list", "fresh", "recover_list", "listed", "recover_try"]
    assert [j.name for j in report.undone] == ["s1-j1"]


@pytest.mark.parametrize(
    ("first", "why"),
    [
        (CANCELLED, "cancelled"),
        (EngineRefusal("engine.no_engine_lock", "This engine does not hold the engine lock."), "engine.no_engine_lock"),
        ({"journals": "not a list"}, "protocol_violation"),
    ],
)
def test_a_run_that_cannot_list_reports_nothing_listed(first: object, why: str) -> None:
    s = Script({"recover_list": [first]})
    report = run(s)
    assert not report.listed
    assert report.why_not_listed == why
    assert "listed" not in s.ops(), "the table was told of a listing that did not happen"


def test_a_run_with_no_engine_for_its_listing_reports_nothing_listed() -> None:
    s = Script({"recover_list": [CRASHED]}, fresh=[UNAVAILABLE])
    report = run(s)
    assert not report.listed
    assert report.why_not_listed == "unavailable"


def test_a_record_that_cannot_be_read_blocks_without_a_try() -> None:
    s = Script({"recover_list": [listing(unreadable("s9-j9"), listed("s1-j1"))], "recover_try": [tried("resolved")]})
    report = run(s)
    assert [p["name"] for op, p in s.log if op == "recover_try"] == ["s1-j1"]
    [b] = report.blocking
    assert (b.journal.name, b.reason, b.cause) == ("s9-j9", "stopped", "unreadable")


def test_a_try_reply_of_another_shape_marks_the_journal_failed_and_the_next_one_gets_a_fresh_engine() -> None:
    """Verifier r1 O6: an engine that broke the protocol is not trusted with the next journal (§5.3)."""
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_try": [{"outcome": "resolved"}, tried("resolved")],
        }
    )
    report = run(s)
    [b] = report.blocking
    assert (b.journal.name, b.reason, b.cause) == ("s1-j1", "failed", ENGINE_STOPPED)
    assert s.ops() == ["recover_list", "listed", "recover_try", "fresh", "recover_try"]
    assert [j.name for j in report.undone] == ["s1-j2"]


def test_an_action_reply_of_another_shape_gets_a_fresh_engine_for_the_next_step() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_act": [{"outcome": "done"}],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, Keep(JD1, "s1-j1"))
    assert reasons(report) == {"s1-j1": "failed"}
    assert s.ops() == ["recover_list", "listed", "recover_act", "fresh", "recover_try"]


@pytest.mark.parametrize(
    ("failure", "cause"),
    [
        (EngineFailure("start_failed", "the engine could not start"), "start_failed"),
        (UNAVAILABLE, "unavailable"),
        (EngineFailure("incompatible", "the engine speaks protocol 6"), "incompatible"),
    ],
)
def test_a_journal_not_tried_names_why_no_engine_came(failure: EngineFailure, cause: str) -> None:
    """Verifier r1 O1: a start that failed is `start_failed`, not `lock_failed`."""
    s = Script(
        {"recover_list": [listing(listed("s1-j1"), listed("s1-j2"))], "recover_try": [CRASHED]},
        fresh=[failure],
    )
    report = run(s)
    assert reasons(report) == {"s1-j1": "failed", "s1-j2": "not_tried"}
    assert next(b for b in report.blocking if b.journal.name == "s1-j2").cause == cause


@pytest.mark.parametrize("kind", ["start_failed", "unavailable", "incompatible"])
def test_a_listing_whose_engine_never_started_reports_nothing_listed_without_another_start(kind: str) -> None:
    """Verifier r1 V1: the job's first engine did not start, so its first call answers that failure. No engine came:
    the listing ends there (as when a fresh engine does not start), it is not a death to list again after."""
    s = Script({"recover_list": [EngineFailure(kind, "no engine")]})  # type: ignore[arg-type]
    report = run(s)
    assert not report.listed
    assert report.why_not_listed == kind
    assert s.ops() == ["recover_list"]


def test_keep_first_then_the_others_are_tried_and_the_kept_one_is_not() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_act": [acted()],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, Keep(JD1, "s1-j1"))
    assert s.ops() == ["recover_list", "listed", "recover_act", "recover_try"]
    act = next(p for op, p in s.log if op == "recover_act")
    assert act == {"app_local_data": str(ALD), "journal_dir": JD1, "name": "s1-j1", "action": "keep"}
    assert [j.name for j in report.kept] == ["s1-j1"]
    assert [j.name for j in report.undone] == ["s1-j2"]
    every_journal_ends_once(report, {"s1-j1", "s1-j2"})


def test_delete_the_kept_copy_then_the_journal_is_tried() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"))],
            "recover_act": [acted()],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, DeleteKept(JD1, "s1-j1", host("/L/a"), "a.kept-s1-j1", "0" * 64))
    act = next(p for op, p in s.log if op == "recover_act")
    assert act["action"] == "delete_kept"
    assert (act["file"], act["kept"], act["sha256"]) == (host("/L/a"), "a.kept-s1-j1", "0" * 64)
    assert [j.name for j in report.undone] == ["s1-j1"]
    assert [a.outcome.outcome for a in report.actions] == ["done"]


def test_an_action_on_a_journal_the_listing_did_not_find_open_is_not_sent() -> None:
    """The blocked screen showed a journal that has since resolved (or a Retry undid it first): its action is refused
    `not_open` without a call, so nothing acts on what the user did not see."""
    s = Script({"recover_list": [listing(listed("s1-j1"))], "recover_try": [tried("resolved")]})
    report = run(s, DeleteCreated(JD1, "s7-j7", host("/L/p"), "0" * 64))
    assert "recover_act" not in s.ops()
    assert [(a.outcome.outcome, a.outcome.reason) for a in report.actions] == [("refused", "not_open")]


def test_an_action_on_a_journal_in_a_folder_the_listing_could_not_read_is_not_sent_and_says_so() -> None:
    """Red team r1 R1-4: not "already resolved": the folder could not be listed, so nothing is known of it."""
    s = Script({"recover_list": [listing(listed("s1-j1"), unlisted=((JD2, 5),))], "recover_try": [tried("resolved")]})
    report = run(s, Keep(JD2, "s2-j2"))
    assert "recover_act" not in s.ops()
    assert [(a.outcome.outcome, a.outcome.reason) for a in report.actions] == [("refused", "unlisted")]


def test_a_refused_delete_leaves_the_journal_to_its_try() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"))],
            "recover_act": [acted("refused", "changed")],
            "recover_try": [tried("stopped", "kept_copy", path=host("/L/a"))],
        }
    )
    report = run(s, DeleteKept(JD1, "s1-j1", host("/L/a"), "a.kept-s1-j1", "0" * 64))
    assert reasons(report) == {"s1-j1": "stopped"}
    assert [(a.outcome.outcome, a.outcome.reason) for a in report.actions] == [("refused", "changed")]


@pytest.mark.parametrize(
    "answer",
    [
        acted("refused", "path_moved"),
        acted("refused", "permission"),
        {"outcome": "failed", "reason": None, "path": host("/app-data/local/k1/journal"), "detail": None, "errno": 5},
    ],
)
def test_S0191_must_not_pass_a_keep_that_did_not_happen_is_never_followed_by_a_try_of_its_journal(
    answer: dict[str, Any],
) -> None:
    """The user chose to keep the files as they are; a try in the same press could undo the save they kept (the
    brief: Keep's confirmation says "will not change these files"). The journal stays blocking (`failed`); the next
    journal is still tried."""
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_act": [answer],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, Keep(JD1, "s1-j1"))
    assert [p["name"] for op, p in s.log if op == "recover_try"] == ["s1-j2"]
    assert reasons(report) == {"s1-j1": "failed"}
    assert [j.name for j in report.undone] == ["s1-j2"]
    every_journal_ends_once(report, {"s1-j1", "s1-j2"})
    (b,) = report.blocking
    assert b.errno == answer["errno"]


@pytest.mark.parametrize(
    "lost",
    [CRASHED, CANCELLED, EngineRefusal("engine.internal", "boom", None)],
    ids=["engine_death", "cancel", "refusal"],
)
def test_S0191_must_not_pass_a_keep_whose_call_was_lost_is_told_as_a_keep_never_as_an_undo(lost: object) -> None:
    """Round 1 V3, RT-F1: the engine died, our Cancel cut the call, or the engine refused the op: the Keep may or may
    not have happened (the rename may be done). Its journal is not tried, and it blocks `failed` with `keep_not_done`
    (never `engine_stopped`, a lost step's words, `cancelled` "Press Retry to undo it", or a refusal's "Press
    Retry"), so its next screen never pushes the undo the user chose against."""
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_act": [lost],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, Keep(JD1, "s1-j1"))
    assert [p["name"] for op, p in s.log if op == "recover_try"] == ["s1-j2"]
    (b,) = report.blocking
    assert (b.journal.name, b.reason, b.cause) == ("s1-j1", "failed", "keep_not_done")
    assert [(a.outcome.outcome) for a in report.actions] == ["failed"]
    every_journal_ends_once(report, {"s1-j1", "s1-j2"})


@pytest.mark.parametrize(
    "action",
    [
        DeleteKept(JD1, "s1-j1", host("/L/a.bean"), "a.bean.kept-s1-j1", "b" * 64),
        DeleteCreated(JD1, "s1-j1", host("/L/p"), "0" * 64),
    ],
    ids=["delete_kept", "delete_created"],
)
def test_S0191_a_lost_delete_is_never_told_as_an_undo(action: DeleteKept | DeleteCreated) -> None:
    """Round 2 V2-1 (the verifier's repro): a delete whose call the engine's death cut settles `failed` with
    `engine_stopped`; its screen names no step the engine was not on ("while it was undoing it") and keeps Retry,
    the right next step after a lost delete (§8.1: a delete refused or failed leaves its journal to its try)."""
    s = Script(
        {"recover_list": [listing(listed("s1-j1"))], "recover_act": [CRASHED], "recover_try": [tried("resolved")]}
    )
    report = run(s, action)
    (b,) = report.blocking
    assert (b.reason, b.cause) == ("failed", ENGINE_STOPPED)
    message = blocked_screen(b, "Personal").message
    assert "undoing" not in message, message
    assert message.endswith(" The ledger engine stopped while it was working on it. Press Retry to try again."), message


def test_a_cancel_during_an_action_marks_its_journal_cancelled_and_goes_on() -> None:
    s = Script(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_act": [CANCELLED],
            "recover_try": [tried("resolved")],
        }
    )
    report = run(s, DeleteKept(JD1, "s1-j1", host("/L/a.bean"), "a.bean.kept-s1-j1", "b" * 64))
    assert reasons(report) == {"s1-j1": "cancelled"}
    assert [j.name for j in report.undone] == ["s1-j2"]
    assert s.ops() == ["recover_list", "listed", "recover_act", "fresh", "recover_try"]


def test_retry_runs_the_work_again_from_a_fresh_listing() -> None:
    """S0061 red team r1 L7: a try whose last sync failed left the record `.resolved`; Retry lists again (after the
    folder's sync, in the engine) and so neither tries nor reports it."""
    first = run(Script({"recover_list": [listing(listed("s1-j1"))], "recover_try": [tried("failed", "io_error")]}))
    assert reasons(first) == {"s1-j1": "failed"}
    again = Script({"recover_list": [listing()]})
    retry = run(again)
    assert again.ops() == ["recover_list", "listed"]
    assert retry.blocking == ()
    assert blocking_for(retry, workspace_key="k1", lineage="lin1", ledger_keys={"/l/a"}) == ()


# -- which journal blocks which open (§8.1 "Afterwards", ADR-0063) ---------------------------------------------------


def report_with(*blocking: Blocking, unlisted: tuple[tuple[str, int | None], ...] = (), linked: bool = False) -> Report:
    from app.platform.engine import UnlistedFolder

    return Report(listed=True, blocking=blocking, unlisted=tuple(UnlistedFolder(f, e, linked) for f, e in unlisted))


def journal(key: str | None = "k1", lineage: str | None = "lin1", keys: tuple[str, ...] = ("/l/prices",)) -> Journal:
    from app.platform.engine import JournalFile

    files = tuple(JournalFile(k, k, False) for k in keys)
    return Journal(JD1, "s1-j1", key is not None, key, lineage, files)


@pytest.mark.parametrize(
    ("key", "lineage", "ledger", "blocked"),
    [
        ("k1", None, set[str](), True),  # its own workspace, by registry key
        ("k9", "lin1", set[str](), True),  # its folder opened by Locate or "Open folder…": by lineage
        ("k2", "lin2", {"/l/prices"}, True),  # any caller giving one of its files is matched by `path_key`
        ("k2", "lin2", {"/l/other"}, False),  # a workspace that uses none of its files
        (None, None, {"/l/prices"}, True),  # a copy that would read one of its files
        (None, None, {"/l/other"}, False),
    ],
)
def test_a_blocking_journal_blocks_its_own_key_and_lineage_and_a_caller_naming_one_of_its_files(
    key: str | None, lineage: str | None, ledger: set[str], blocked: bool
) -> None:
    b = Blocking(journal(), "stopped", "foreign")
    out = blocking_for(report_with(b), workspace_key=key, lineage=lineage, ledger_keys=ledger)
    assert out == ((b,) if blocked else ())


def test_a_journal_whose_file_list_cannot_be_read_blocks_every_open() -> None:
    b = Blocking(journal(key=None, lineage=None, keys=()), "stopped", "unreadable")
    assert blocking_for(report_with(b), workspace_key="k7", lineage="lin7", ledger_keys={host("/x")}) == (b,)


def test_a_journal_folder_that_could_not_be_listed_blocks_every_open() -> None:
    out = blocking_for(report_with(unlisted=((JD2, 5),)), workspace_key="k7", lineage="lin7", ledger_keys={host("/x")})
    assert out == (NotRecovered(JD2, 5),)


def test_a_linked_journal_folder_blocks_every_open_and_says_it_is_a_link() -> None:
    """S0077 (BL-0193): the engine's `linked` reaches the screen's input."""
    out = blocking_for(
        report_with(unlisted=((JD2, None),), linked=True),
        workspace_key="k7",
        lineage="lin7",
        ledger_keys={host("/x")},
    )
    assert out == (NotRecovered(JD2, None, linked=True),)


def test_the_listings_linked_folder_reaches_the_report() -> None:
    s = Script({"recover_list": [listing(unlisted=((JD2, None),), linked=True)]})
    report = run(s)
    assert [(u.folder, u.errno, u.linked) for u in report.unlisted] == [(JD2, None, True)]


@pytest.mark.parametrize("report", [None, Report(listed=False, why_not_listed="unavailable")])
def test_a_recover_all_that_never_listed_blocks_every_open(report: Report | None) -> None:
    out = blocking_for(report, workspace_key="k7", lineage="lin7", ledger_keys=set())
    assert len(out) == 1
    assert isinstance(out[0], NotRecovered)


ENDED_WITHOUT_REPORT = [
    *(
        error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason))
        for reason in ("stopped_often", "incompatible", "cannot_start", "closing", "app_folder_missing")
    ),
    error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False)),
    error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails(reason="crashed")),
    error(ErrorCode.INTERNAL),
]


@pytest.mark.parametrize("ended", ENDED_WITHOUT_REPORT, ids=lambda e: f"{e.code}-{getattr(e.details, 'reason', '')}")
def test_S0159_an_ended_job_with_no_report_blocks_every_open_whatever_its_error(ended: DomainError) -> None:
    """Must not pass (BL-0248): a recover-all job that ended with an error and no report lets an open through. Fail
    closed (§8.1 "Afterwards"): exactly one `NotRecovered`, never a folder, for every `ENGINE_UNAVAILABLE` reason and
    any other error; only an `ENGINE_UNAVAILABLE` reason is carried, as `why`."""
    out = blocking_for(ended, workspace_key="k7", lineage="lin7", ledger_keys={host("/x")})
    assert len(out) == 1
    (n,) = out
    assert isinstance(n, NotRecovered)
    assert (n.folder, n.errno, n.linked) == (None, None, False)
    reason = getattr(ended.details, "reason", None) if ended.code == ErrorCode.ENGINE_UNAVAILABLE else None
    assert n.why == (reason or "no_report")


def test_S0159_a_boot_whose_lock_wait_finds_the_folder_gone_says_to_quit_and_reopen() -> None:
    """BL-0248: the boot's own engine-lock wait finds the app folder removed or replaced. The table ends the waiting
    recover-all `NoEngine(app_folder)`, the scheduler gives it `ENGINE_UNAVAILABLE {app_folder_missing}` with no
    report, and the blocked screen then says to quit and reopen (S0102's text), never Retry, which would meet the same
    folder. "Could not check" stays: the listing never ran."""
    state, _ = run_queue(QueueState(), Boot())
    state, (recover,) = submit(state, switch_job("recover_all"))
    step = transition(QueuePolicy(), state, EngineLockFailed(app_folder=True))
    assert step.effects == (NoEngine(recover, "app_folder"),)
    reason = no_engine_reason("app_folder", "stopped_often")
    ended = error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason))
    (n,) = blocking_for(ended, workspace_key="k7", lineage="lin7", ledger_keys=set())
    assert isinstance(n, NotRecovered)
    screen = not_recovered_screen(n)
    assert screen.message == (
        "Finzytrack could not check for unfinished saves. Its data folder was removed or replaced while Finzytrack "
        "was open. Quit Finzytrack and open it again."
    )
    assert screen.actions == ()


def test_an_undone_or_kept_journal_blocks_nothing() -> None:
    j = journal()
    report = Report(listed=True, undone=(j,), kept=(j,))
    assert blocking_for(report, workspace_key="k1", lineage="lin1", ledger_keys={"/l/prices"}) == ()


# -- through the scheduler (the table's Cancel per journal, a death, the bound; S0062) -------------------------------


class Rig:
    def __init__(self, scripted: dict[str, list[object]]) -> None:
        self.engine = FakeEngine(scripted=scripted)
        self.jobs = EngineJobs(self.engine, wait_engine_lock=LockWait(), recover_all=recover_all_work(ALD))
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended

    def boot(self) -> JobTicket:
        ticket = self.jobs.start()
        assert isinstance(ticket, JobTicket)
        return ticket


@pytest.fixture
def make() -> Iterator[Callable[[dict[str, list[object]]], Rig]]:
    rigs: list[Rig] = []

    def build(scripted: dict[str, list[object]]) -> Rig:
        rigs.append(Rig(scripted))
        return rigs[-1]

    yield build
    for r in rigs:
        r.jobs.close()


def report_of(ticket: JobTicket) -> Report:
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    assert isinstance(out.value, Report)
    return out.value


def test_the_boots_recover_all_runs_the_real_work(make: Callable[[dict[str, list[object]]], Rig]) -> None:
    rig = make({"recover_list": [listing(listed("s1-j1"))], "recover_try": [tried("resolved")]})
    report = report_of(rig.boot())
    assert [j.name for j in report.undone] == ["s1-j1"]
    assert [op for _, op, _ in rig.engine.params] == ["recover_list", "recover_try"]


def test_a_cancel_per_journal_through_the_table(make: Callable[[dict[str, list[object]]], Rig]) -> None:
    rig = make(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"))],
            "recover_try": [BLOCK, tried("resolved"), tried("resolved")],
        }
    )
    ticket = rig.boot()
    wait_until(lambda: len(rig.engine.params) == 2)  # the first journal's try is in flight
    wait_until(lambda: (r := rig.jobs.status().queue.running) is not None and r.listed)
    assert rig.jobs.cancel(ticket.id) == "cancelled"
    report = report_of(ticket)
    assert reasons(report) == {"s1-j1": "cancelled"}
    assert [j.name for j in report.undone] == ["s1-j2"]
    serials = [serial for serial, _, _ in rig.engine.params]
    assert serials == [1, 1, 2], "the next journal was not tried in a fresh engine"
    assert (1, "cancel") in rig.engine.ends


def test_a_cancel_between_two_calls_after_the_listing_marks_the_next_journal_cancelled_and_goes_on(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    """@regression-guard (S0188 round 1, V4): passes on the base's product code; it guards the corrected fake engine,
    which now answers a call on an engine we ended at rest `cancelled`, as the real client does (S0062 r1 O5, settled in
    S0188): a Cancel that lands after the listing while no call is in flight ends the job's engine; the next journal's
    call answers our end, so that journal is `cancelled` (not `failed`, as a death would say), and the run goes on with
    the one after in a fresh engine."""
    rig = make(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"), listed("s1-j3"))],
            "recover_try": [tried("resolved"), tried("resolved"), tried("resolved")],
        }
    )
    tries = 0
    ticket: list[JobTicket] = []
    real_call = rig.engine.call

    def call(op: str, params: Mapping[str, object], **kw: Any) -> Any:
        nonlocal tries
        if op == "recover_try":
            tries += 1
            if tries == 2:  # between the first journal's answer and the second's call
                wait_until(lambda: bool(ticket))  # the boot's ticket, handed over by the test's thread
                assert rig.jobs.cancel(ticket[0].id) == "cancelled"
                wait_until(lambda: any(reason == "cancel" for _, reason in rig.engine.ends))
        return real_call(op, params, **kw)

    rig.engine.call = call
    ticket.append(rig.boot())
    report = report_of(ticket[0])
    assert reasons(report) == {"s1-j2": "cancelled"}
    assert sorted(j.name for j in report.undone) == ["s1-j1", "s1-j3"]


def test_a_cancel_before_the_listing_ends_the_boot_on_its_cancelled_screen(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    rig = make({"recover_list": [BLOCK, listing()]})
    ticket = rig.boot()
    wait_until(lambda: len(rig.engine.params) == 1)
    assert rig.jobs.cancel(ticket.id) == "cancelled"
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Failed)
    assert out.error.code == ErrorCode.JOB_CANCELLED


def test_an_engine_death_per_journal_through_the_table(make: Callable[[dict[str, list[object]]], Rig]) -> None:
    rig = make({"recover_list": [listing(listed("s1-j1"), listed("s1-j2"))], "recover_try": [CRASH, tried("resolved")]})
    report = report_of(rig.boot())
    assert reasons(report) == {"s1-j1": "failed"}
    assert [j.name for j in report.undone] == ["s1-j2"]
    assert [serial for serial, op, _ in rig.engine.params if op == "recover_try"] == [1, 2]


def test_the_stop_bound_through_the_table_marks_the_rest_not_tried(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    rig = make(
        {
            "recover_list": [listing(listed("s1-j1"), listed("s1-j2"), listed("s1-j3"))],
            "recover_try": [CRASH],
        }
    )
    rig.engine.before_start = lambda: rig.engine.unavailable((1.0, 2.0, 3.0)) if rig.engine.starts >= 1 else None
    report = report_of(rig.boot())
    assert reasons(report) == {"s1-j1": "failed", "s1-j2": "not_tried", "s1-j3": "not_tried"}


def test_the_bound_known_before_the_next_engine_refuses_it_and_the_report_still_comes(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    """The stop that reaches the bound is the journal's own death: the table is told the engine is unavailable before
    the job asks for its next engine, refuses it (`EngineRefused`) and lets the work report."""
    rig = make(
        {"recover_list": [listing(listed("s1-j1"), listed("s1-j2"))], "recover_try": [CRASH_TO_BOUND]},
    )
    report = report_of(rig.boot())
    assert reasons(report) == {"s1-j1": "failed", "s1-j2": "not_tried"}
    assert next(b for b in report.blocking if b.journal.name == "s1-j2").cause == "unavailable"
    assert rig.engine.starts == 1, "an engine was started while the engine was unavailable"


def test_the_spec_of_a_recover_all_job_is_the_switchs_own() -> None:
    spec = recover_all_spec()
    assert (spec.kind, spec.workspace, spec.waited_for, spec.owner) == ("recover_all", None, True, "switch")


def test_a_retry_through_the_scheduler_in_a_switchs_window(make: Callable[[dict[str, list[object]]], Rig]) -> None:
    """§9.1 step 6, §9.2: Retry is recover-all again, then the open; here its job in a window (the switch's
    machinery that opens the window is BL-0154)."""
    rig = make({"recover_list": [listing(listed("s1-j1")), listing()], "recover_try": [tried("failed", "io_error")]})
    assert reasons(report_of(rig.boot())) == {"s1-j1": "failed"}
    wait_until(lambda: not rig.jobs.status().queue.exclusive)
    rig.jobs.exclusive_began()
    ticket = rig.jobs.submit(recover_all_spec(), recover_all_work(ALD))
    assert isinstance(ticket, JobTicket)
    retry = report_of(ticket)
    assert retry.listed
    assert retry.blocking == ()


def test_the_scripts_context_is_the_jobs(make: Callable[[dict[str, list[object]]], Rig]) -> None:
    """The scripted context above has the job context's methods (a guard on the duck type)."""
    for name in ("call", "fresh_engine", "listed"):
        assert callable(getattr(JobContext, name))


# -- an engine that cannot start (verifier r1 V1: the job must still end, with its report) --------------------------


@pytest.mark.parametrize("kind", ["incompatible", "start_failed", "unavailable"])
@pytest.mark.parametrize("real_work", [True, False])
def test_a_boot_whose_first_engine_cannot_start_still_ends(kind: str, real_work: bool) -> None:
    """§8.1 "When the engine cannot run", §5.3, §9.2: the boot's recover-all whose first engine does not start ends
    (base e39cee44 ended it `ENGINE_UNAVAILABLE`/`ENGINE_STOPPED`; at 7220052e it never ended and the boot's window
    stayed exclusive). With the product's work it ends with its report, which has listed nothing and so blocks every
    open; with the queue's own stand-in it ends with no report, which blocks every open too."""
    engine = FakeEngine(scripted={"recover_list": [listing()]})
    engine.start_failure = EngineFailure(kind, "no engine")  # type: ignore[arg-type]
    jobs = EngineJobs(engine, wait_engine_lock=LockWait(), recover_all=recover_all_work(ALD) if real_work else None)
    engine.spawned = jobs.engine_spawned
    engine.ended = jobs.engine_ended
    try:
        ticket = jobs.start()
        assert isinstance(ticket, JobTicket)
        out = ticket.wait(DEADLINE)
        assert isinstance(out, Done), out
        if real_work:
            assert isinstance(out.value, Report)
            assert (out.value.listed, out.value.why_not_listed) == (False, kind)
        else:
            assert out.value is None
        report = out.value if isinstance(out.value, Report) else None
        assert blocking_for(report, workspace_key="k1", lineage="lin1", ledger_keys={"/l/a"}) != ()
        assert engine.starts == 1, "a start that failed was tried again by the listing"
        assert engine.params == [], "a recovery op reached an engine"
        wait_until(lambda: not jobs.status().queue.exclusive)
        assert jobs.status().queue.running is None
    finally:
        jobs.close()


def test_an_incompatible_engine_at_boot_shows_the_unavailable_state_and_the_boot_ends(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    rig = make({})
    rig.engine.incompatible()
    out = report_of(rig.boot())
    assert (out.listed, out.why_not_listed) == (False, "incompatible")
    wait_until(lambda: rig.jobs.status().queue.unavailable)


@pytest.mark.parametrize("kind", ["start_failed", "incompatible"])
def test_a_later_start_that_fails_marks_the_rest_not_tried_and_the_report_comes(
    make: Callable[[dict[str, list[object]]], Rig], kind: str
) -> None:
    """The same path serves Retry and the next journal: a fresh engine that does not start ends the run with its
    report; the journal in hand is `failed`, the rest `not_tried`, named by why no engine came (verifier r1 O1)."""
    rig = make({"recover_list": [listing(listed("s1-j1"), listed("s1-j2"), listed("s1-j3"))], "recover_try": [CRASH]})
    failure = EngineFailure(kind, "no engine")  # type: ignore[arg-type]

    def second_start_fails() -> None:
        if rig.engine.starts >= 1:
            rig.engine.start_failure = failure

    rig.engine.before_start = second_start_fails
    report = report_of(rig.boot())
    assert reasons(report) == {"s1-j1": "failed", "s1-j2": "not_tried", "s1-j3": "not_tried"}
    assert {b.cause for b in report.blocking if b.reason == "not_tried"} == {kind}
    every_journal_ends_once(report, {"s1-j1", "s1-j2", "s1-j3"})
    wait_until(lambda: not rig.jobs.status().queue.exclusive)


def test_a_start_that_fails_after_a_death_before_the_listing_ends_with_nothing_listed(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    rig = make({"recover_list": [CRASH]})
    rig.engine.before_start = lambda: (
        setattr(rig.engine, "start_failure", EngineFailure("start_failed", "no engine")) if rig.engine.starts else None
    )
    report = report_of(rig.boot())
    assert (report.listed, report.why_not_listed) == (False, "start_failed")


def test_a_retry_after_a_boot_whose_engine_could_not_start_lists_once_the_engine_starts(
    make: Callable[[dict[str, list[object]]], Rig],
) -> None:
    """§9.1 step 6: Retry is recover-all again; once the engine starts, it lists and tries."""
    rig = make({"recover_list": [listing(listed("s1-j1"))], "recover_try": [tried("resolved")]})
    rig.engine.start_failure = EngineFailure("start_failed", "no engine")
    assert report_of(rig.boot()).listed is False
    wait_until(lambda: not rig.jobs.status().queue.exclusive)
    rig.jobs.exclusive_began()
    failing = rig.jobs.submit(recover_all_spec(), recover_all_work(ALD))
    assert isinstance(failing, JobTicket)
    assert report_of(failing).why_not_listed == "start_failed"
    wait_until(lambda: rig.jobs.status().queue.running is None)
    rig.engine.available()
    ticket = rig.jobs.submit(recover_all_spec(), recover_all_work(ALD))
    assert isinstance(ticket, JobTicket)
    retry = report_of(ticket)
    assert [j.name for j in retry.undone] == ["s1-j1"]


def test_S0102_r1_a_journal_not_tried_because_the_app_folder_changed_says_quit_and_reopen() -> None:
    """BL-0248 (S0102 round 1): the fresh engine after a death is refused because the app folder was removed or
    replaced: the journals not yet tried name that cause, and their screen says to quit and reopen, not Retry."""
    from app.platform.engine_jobs.recovery_text import blocked_screen

    s = Script(
        {"recover_list": [listing(listed("s1-j1"), listed("s1-j2"))], "recover_try": [CRASHED]},
        fresh=[EngineFailure("app_folder_missing", "no engine for the job's next part (app_folder)")],
    )
    report = run(s)
    blocked = next(b for b in report.blocking if b.journal.name == "s1-j2")
    assert (blocked.reason, blocked.cause) == ("not_tried", "app_folder_missing")
    message = blocked_screen(blocked, "Books").message
    assert "Quit Finzytrack and open it again" in message
    assert "Retry" not in message
