"""The engine-job codes through the API (S0058; `design/specs/engine-jobs.md` §11; ARCHITECTURE.md §6.1, §6.7).

No product route runs an engine job yet (the first ones come with BL-0151 and BL-0152), so a test-only route runs a
real scheduler (`app.platform.engine_jobs.scheduler.EngineJobs`) over the fake engine port and raises the job's
`Failed` error, as a product route will: the edge must answer each code with its class, status, plain message and
typed details, in the envelope the contract declares.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from jsonschema import Draft202012Validator

from app.api.boot import _coded_problem  # pyright: ignore[reportPrivateUsage]
from app.api.envelope import Envelope
from app.api.errors import error_body
from app.api.routes import declare
from app.platform.clock import FrozenClock
from app.platform.engine_jobs.opening import NotOpened, OpenTarget, submit_open
from app.platform.engine_jobs.queue import JobSpec, QueuePolicy
from app.platform.engine_jobs.save import (
    ChangeText,
    NotDone,
    SaveRequest,
    save_spec,
    save_work,
)
from app.platform.engine_jobs.save_text import paused_text
from app.platform.engine_jobs.scheduler import (
    Done,
    EngineJobs,
    Failed,
    JobContext,
    JobTicket,
    Work,
    WorkResult,
)
from app.platform.errors import (
    EngineStoppedDetails,
    EngineUnavailableDetails,
    ErrorCode,
    JobCancelledDetails,
    WritesPausedDetails,
    error,
    spec_for,
)
from app.workspaces.access import Unknown
from tests.api.support import Counted, body, client, make_app
from tests.host_paths import host
from tests.platform.fake_job_engine import CRASH_TO_BOUND, GATE_DIE, FakeEngine

DEADLINE = 20.0
W1 = "ws-1"
SAVE_ANSWER: dict[str, object] = {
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
REQUEST = SaveRequest(
    session="s1",
    workspace_key="k1",
    lineage="lin1",
    root=host("/L/main.bean"),
    changes=(ChangeText(host("/L/main.bean"), "0" * 64, "x"),),
    fingerprint="{}",
    app_local_data=Path(host("/app")),
    confine=None,
)


class Scenarios:
    """A booted scheduler over the fake engine, and the failure each scenario's job ends with."""

    def __init__(self) -> None:
        self.engine = FakeEngine()
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None, policy=QueuePolicy(max_queued=1))
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)

    def close(self) -> None:
        self.jobs.close()

    def run(self, name: str) -> Failed | NotDone | NotOpened:
        out = getattr(self, name)()
        if isinstance(out, Done):
            out = out.value
        assert isinstance(out, Failed | NotDone | NotOpened), out
        return out

    def _save(self, answer: dict[str, object]) -> object:
        """A save job (S0063) whose engine answers `answer`: its value is the error the route raises."""
        self.engine.scripted["save"] = [{**SAVE_ANSWER, **answer}]
        ticket = self.jobs.submit(save_spec(W1), save_work(REQUEST))
        assert isinstance(ticket, JobTicket)
        return self._outcome(ticket)

    def ledger_changed(self) -> object:
        return self._save({"outcome": "refused", "reason": "ledger_changed", "unchanged": True})

    def writes_paused(self) -> object:
        return self._save({"outcome": "refused", "reason": "unfinished_save", "unchanged": True})

    def ledger_changing(self) -> object:
        """An open (S0088) whose ledger moved in each of its 3 tries (engine-jobs §7)."""
        moved: dict[str, object] = {
            "outcome": "moved",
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
        self.engine.scripted["open"] = [moved, moved, moved]
        self.jobs.workspace_closed()  # a switch past its close: only its own jobs start (§3, BL-0154)
        self.jobs.exclusive_began()
        target = OpenTarget(
            workspace_key="k2", root=host("/L/main.bean"), lineage="lin2", app_local_data=Path(host("/app"))
        )
        ticket = submit_open(self.jobs, "ws-2", target, clock=FrozenClock(datetime(2026, 11, 8, tzinfo=UTC)))
        assert isinstance(ticket, JobTicket)
        return self._outcome(ticket)

    def not_saved(self) -> object:
        return self._save(
            {"outcome": "not_saved", "reason": "hard_linked", "path": host("/L/main.bean"), "unchanged": True}
        )

    def _submit(self, work: Work, kind: str = "preview") -> JobTicket:
        spec = JobSpec(kind=kind, workspace=W1, waited_for=True, confirmed=False, owner="user")  # type: ignore[arg-type]
        ticket = self.jobs.submit(spec, work)
        assert isinstance(ticket, JobTicket), ticket
        return ticket

    def _outcome(self, ticket: JobTicket) -> object:
        out = ticket.wait(DEADLINE)
        assert out is not None
        return out

    def queue_full(self) -> object:
        running = self._submit(lambda ctx: WorkResult(ctx.call("block", {})))
        threading_wait(lambda: any(op == "block" for _, op in self.engine.calls))
        self._submit(lambda ctx: WorkResult(ctx.call("ok", {})))
        spec = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
        out = self.jobs.submit(spec, lambda ctx: WorkResult(None))
        self.engine.release()
        self._outcome(running)
        return out

    def cancelled(self) -> object:
        def work(ctx: JobContext) -> WorkResult:
            return WorkResult(ctx.call("block", {}))

        ticket = self._submit(work)
        threading_wait(lambda: any(op == "block" for _, op in self.engine.calls))
        assert self.jobs.cancel(ticket.id) == "cancelled"
        return self._outcome(ticket)

    def stopped(self) -> object:
        return self._outcome(self._submit(lambda ctx: WorkResult(ctx.call("crash", {}))))

    def outcome_unknown(self) -> object:
        """@regression-guard (S0080: the scenario moved from a create to a save, which held on the base too). A save cut
        past its gate (S0063), and since S0080 a create cut past its commit point, read their outcome from disk; with no
        engine to read it, the outcome is not known."""
        self.engine.scripted["save"] = [GATE_DIE]
        self.engine.scripted["save_outcome"] = [CRASH_TO_BOUND]
        ticket = self.jobs.submit(save_spec(W1), save_work(REQUEST))
        assert isinstance(ticket, JobTicket)
        return self._outcome(ticket)

    def unavailable(self) -> object:
        self.engine.incompatible()
        self.engine.die()
        threading_wait(lambda: self.jobs.status().queue.slot == "none")
        return self._outcome(self._submit(lambda ctx: WorkResult(ctx.call("ok", {}))))


def threading_wait(cond: Callable[[], bool]) -> None:
    done = threading.Event()
    for _ in range(int(DEADLINE / 0.01)):
        if cond():
            return
        done.wait(0.01)
    assert cond()


@pytest.fixture
def scenarios() -> Iterator[Scenarios]:
    s = Scenarios()
    yield s
    s.close()


def job_router(scenarios: Scenarios) -> APIRouter:
    router = APIRouter(prefix="/api/test")

    @router.get("/job/{name}", openapi_extra=declare("app"))
    async def job(name: str) -> Envelope[Counted]:
        raise scenarios.run(name).error

    return router


def app_for(scenarios: Scenarios) -> FastAPI:
    app, _ = make_app(Unknown(), routers=(job_router(scenarios),))
    return app


def conforms(app: FastAPI, payload: dict[str, Any]) -> None:
    doc = app.openapi()
    Draft202012Validator({"$ref": "#/components/schemas/ErrorEnvelope", "components": doc["components"]}).validate(  # pyright: ignore[reportUnknownMemberType] (jsonschema's stubs)
        payload
    )


def answer(scenarios: Scenarios, name: str) -> tuple[int, dict[str, Any], FastAPI]:
    app = app_for(scenarios)
    r = client(app).get(f"/api/test/job/{name}")
    return r.status_code, body(r), app


@pytest.mark.error_code("ENGINE_QUEUE_FULL")
def test_a_full_queue_is_engine_queue_full_and_retryable(scenarios: Scenarios) -> None:
    """§11 "queue full": `msg:code.ENGINE_QUEUE_FULL` (Try again)."""
    status, payload, app = answer(scenarios, "queue_full")
    assert status == 503
    error = payload["error"]
    assert error["code"] == "ENGINE_QUEUE_FULL"
    assert error["class"] == "unavailable"
    assert error["retryable"] is True
    full = spec_for(ErrorCode.ENGINE_QUEUE_FULL)
    assert full is not None
    assert error["message"] == full.message == "Finzytrack is busy with other ledger work."
    assert full.next_step == "Please try again in a moment."
    conforms(app, payload)


@pytest.mark.error_code("JOB_CANCELLED")
def test_a_cancelled_job_is_job_cancelled_with_whether_the_work_ahead_could_be_stopped(scenarios: Scenarios) -> None:
    status, payload, app = answer(scenarios, "cancelled")
    assert status == 409
    error = payload["error"]
    assert error["code"] == "JOB_CANCELLED"
    assert error["class"] == "conflict"
    assert error["retryable"] is False
    assert error["details"] == {"cannot_stop_ahead": False}
    conforms(app, payload)


@pytest.mark.error_code("ENGINE_STOPPED")
def test_a_read_whose_engine_stopped_is_engine_stopped_crashed(scenarios: Scenarios) -> None:
    """§11 "a read job's engine stopped": "The ledger engine stopped while working on this. Your ledger files are
    safe." with Try again."""
    status, payload, app = answer(scenarios, "stopped")
    assert status == 503
    error = payload["error"]
    assert error["code"] == "ENGINE_STOPPED"
    assert error["retryable"] is True
    assert error["details"] == {"reason": "crashed"}
    stopped = spec_for(ErrorCode.ENGINE_STOPPED)
    assert stopped is not None
    assert stopped.message == "The ledger engine stopped while working on this."
    assert stopped.data_safe
    conforms(app, payload)


@pytest.mark.error_code("ENGINE_UNAVAILABLE")
def test_an_engine_that_cannot_run_is_engine_unavailable_with_its_reason(scenarios: Scenarios) -> None:
    status, payload, app = answer(scenarios, "unavailable")
    assert status == 503
    error = payload["error"]
    assert error["code"] == "ENGINE_UNAVAILABLE"
    assert error["details"] == {"reason": "incompatible"}
    # S0203 (G1 lens L2-F3, the read side): the answer carries the reason's own words, composed at the edge, so the
    # window shows them as they come and never words a reason itself; Try again cannot mend a damaged install.
    assert error["message"] == "This installation is damaged."
    assert error["next_step"] == "Please reinstall Finzytrack."
    assert error["retryable"] is False
    assert error["data_safe"] is True
    conforms(app, payload)


AGAIN = "Try again in a moment. If it happens again, copy the diagnostics and report a problem."
STOPPED_AGAIN = "Try again. If it happens again, copy the diagnostics and report a problem."
OPEN_STOPPED = (
    "Beancount itself may be unable to read something in the ledger, such as an amount it cannot compute or a plugin "
    "that stops the program. If bean-check also stops on the ledger, fix the ledger first."
)
"""S0210 (BL-0236, BL-0237): the open's own cause, on the open/switch problem only, never on the envelope."""
WORDS = [
    # (details, message on the envelope, cause on the open/switch problem, next step, retryable)
    (
        EngineUnavailableDetails(reason="stopped_often"),
        "The ledger engine stopped several times. Saving is off until it works again.",
        f"The ledger engine stopped several times. Saving is off until it works again. {OPEN_STOPPED}",
        AGAIN,
        True,
    ),
    (
        EngineUnavailableDetails(reason="cannot_start"),
        "The ledger engine could not start. You can still look at your ledgers; saving changes is off.",
        "The ledger engine could not start. You can still look at your ledgers; saving changes is off.",
        AGAIN,
        True,
    ),
    (
        EngineUnavailableDetails(reason="incompatible"),
        "This installation is damaged.",
        "This installation is damaged.",
        "Please reinstall Finzytrack.",
        False,
    ),
    (
        EngineUnavailableDetails(reason="closing"),
        "Finzytrack is closing.",
        "Finzytrack is closing.",
        "No action is needed.",
        False,
    ),
    (
        EngineUnavailableDetails(reason="app_folder_missing"),
        "Finzytrack's data folder was removed or replaced while Finzytrack was open.",
        "Finzytrack's data folder was removed or replaced while Finzytrack was open.",
        "Quit Finzytrack and open it again.",
        False,
    ),
    (
        EngineStoppedDetails(reason="crashed"),
        "The ledger engine stopped while working on this.",
        OPEN_STOPPED,
        STOPPED_AGAIN,
        True,
    ),
    (
        EngineStoppedDetails(reason="killed_by_system"),
        "The ledger engine was stopped by the system. This often happens when the computer is low on memory.",
        "The ledger engine was stopped by the system. This often happens when the computer is low on memory.",
        STOPPED_AGAIN,
        True,
    ),
]


@pytest.mark.parametrize(("details", "message", "cause", "next_step", "retryable"), WORDS, ids=lambda v: str(v)[:40])
def test_S0203_the_edge_words_an_engine_answer_by_its_reason(
    details: object, message: str, cause: str | None, next_step: str, retryable: bool
) -> None:
    """One rule for the envelope and the open/switch problem (S0203 round 1, V1): each engine reason's words, pinned
    here as literals, the open's own cause added on the problem for a crash and for `stopped_often` (S0210); `data_safe`
    is true for both codes, and the data-safe sentence is never in a text (the window adds it from `data_safe`); the
    cause never repeats the next step; Try again agrees on both."""
    code = ErrorCode.ENGINE_UNAVAILABLE if isinstance(details, EngineUnavailableDetails) else ErrorCode.ENGINE_STOPPED
    spec = spec_for(code)
    assert spec is not None
    envelope = error_body(spec, "r1", None, error(code, details))["error"]
    assert (envelope["message"], envelope["next_step"], envelope["retryable"], envelope["data_safe"]) == (
        message,
        next_step,
        retryable,
        True,
    )
    problem = _coded_problem(code, details)
    assert (problem.cause, problem.next_step, problem.retryable, problem.data_safe) == (
        cause,
        next_step,
        retryable,
        True,
    )
    for text in (envelope["message"], envelope["next_step"], problem.message, problem.cause or "", problem.next_step):
        assert "safe" not in text
    assert next_step not in (problem.cause or "")


def test_S0203_an_error_with_no_engine_reason_keeps_its_registry_words() -> None:
    spec = spec_for(ErrorCode.JOB_CANCELLED)
    assert spec is not None
    body_ = error_body(spec, "r1", None, error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False)))
    assert (body_["error"]["message"], body_["error"]["next_step"]) == (spec.message, spec.next_step)


@pytest.mark.error_code("CHANGE_OUTCOME_UNKNOWN")
def test_a_save_cut_past_its_commit_point_is_change_outcome_unknown_and_not_retryable(scenarios: Scenarios) -> None:
    """§5.3 "a save's outcome is resolved from disk (§6.6)" (BL-0151); until then the answer says the outcome is not
    known, never that the files are safe, and offers no Retry (S0058 verifier F5)."""
    status, payload, app = answer(scenarios, "outcome_unknown")
    assert status == 503
    error = payload["error"]
    assert error["code"] == "CHANGE_OUTCOME_UNKNOWN"
    assert error["retryable"] is False
    assert error["data_safe"] is False
    conforms(app, payload)


@pytest.mark.error_code("LEDGER_EXTERNALLY_CHANGED")
def test_a_save_whose_ledger_moved_is_ledger_externally_changed(scenarios: Scenarios) -> None:
    """§11 "ledger moved since the preview, or during the save's load": a conflict to review, nothing written."""
    status, payload, app = answer(scenarios, "ledger_changed")
    assert status == 409
    error = payload["error"]
    assert (error["code"], error["class"], error["retryable"], error["data_safe"]) == (
        "LEDGER_EXTERNALLY_CHANGED",
        "conflict",
        False,
        True,
    )
    assert error["message"] == "Your ledger changed after this preview, so Finzytrack did not save your change."
    conforms(app, payload)


@pytest.mark.error_code("WRITES_PAUSED")
def test_a_save_refused_for_an_unfinished_save_is_writes_paused_with_its_reason(scenarios: Scenarios) -> None:
    """S0068 (ADR-0067): only an unfinished save pauses saves; nothing after a save pauses them. A save refused at
    step 1 by an earlier save's journal reads `earlier_unfinished` since S0100 (BL-0183): this change was not
    written."""
    status, payload, app = answer(scenarios, "writes_paused")
    assert status == 409
    error = payload["error"]
    assert error["code"] == "WRITES_PAUSED"
    assert error["details"] == {"reason": "earlier_unfinished", "file": None}
    assert error["data_safe"] is False
    # step-back area review F3: the change may be on disk until Reopen undoes it, so the message never says it was
    # not saved (§11's own text, `save_text.paused_text`, never does)
    assert error["message"] == "Finzytrack could not finish saving a change, so saving is paused in this workspace."
    # S0068 verifier r1 F5: the next step holds for both causes of §11, so it never promises an undo alone (a file
    # the save was creating is asked about, `created_path_taken`)
    assert error["next_step"] == (
        "Reopen the workspace so Finzytrack can check your files. It undoes the unfinished change, "
        "or asks you about a file it was creating."
    )
    conforms(app, payload)


@pytest.mark.error_code("LEDGER_CHANGING")
def test_an_open_whose_ledger_keeps_changing_is_ledger_changing_and_retryable(scenarios: Scenarios) -> None:
    """§7, §11 "the ledger keeps changing": after 3 tries, `LEDGER_CHANGING` with Try again; nothing was written to
    the ledger; the words promise no update by itself and blame no one program (S0088 round 1, owner)."""
    status, payload, app = answer(scenarios, "ledger_changing")
    assert status == 503
    error = payload["error"]
    assert (error["code"], error["class"], error["retryable"], error["data_safe"]) == (
        "LEDGER_CHANGING",
        "unavailable",
        True,
        True,
    )
    assert error["details"] is None
    # owner, 2026-11-08, "Reword + state limit": "Your ledger kept changing while Finzytrack read it (another
    # program, or one of the ledger's own plugins). Wait until it stops, then try again."
    assert error["message"] == (
        "Your ledger kept changing while Finzytrack read it (another program, or one of the ledger's own plugins)."
    )
    assert error["next_step"] == "Wait until it stops, then try again."
    conforms(app, payload)


@pytest.mark.error_code("CHANGE_NOT_SAVED")
def test_a_save_the_writer_refused_is_change_not_saved_with_its_reason_and_file(scenarios: Scenarios) -> None:
    status, payload, app = answer(scenarios, "not_saved")
    assert status == 409
    error = payload["error"]
    assert error["code"] == "CHANGE_NOT_SAVED"
    assert error["details"] == {
        "reason": "hard_linked",
        "path": host("/L/main.bean"),
        "folder": None,
        "acl_entry": None,
        "unchanged": True,
        "changed": None,  # S0100 (BL-0163 (b)): the re-hash's changed file, apart from `path`
    }
    conforms(app, payload)


@pytest.mark.parametrize("file", [None, "new.bean"])
def test_writes_paused_never_tells_the_user_the_change_was_not_saved(file: str | None) -> None:
    """Step-back area review F3: every save outcome that maps to `WRITES_PAUSED` (an `.open` journal at step 1, a
    rollback that failed, an engine that died past its gate with its journal open, a kept copy that stopped the undo:
    `save.answer_of`, `save.save_outcome`) may have the change on disk until Reopen undoes it. The API's message and
    next step, and §11's text for the same details, never say it was not saved or that the ledger is unchanged."""
    spec = spec_for(ErrorCode.WRITES_PAUSED)
    assert spec is not None
    api = f"{spec.message} {spec.next_step}"
    told = paused_text(WritesPausedDetails("unfinished_save", file))
    for said in (api, told):
        assert "not save" not in said
        assert "unchanged" not in said
        assert "Reopen" in said
    assert told.startswith("Finzytrack could not finish")
    assert spec.message.startswith("Finzytrack could not finish")
