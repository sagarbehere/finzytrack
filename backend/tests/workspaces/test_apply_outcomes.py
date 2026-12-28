"""Each code `changes.apply` answers, raised where its registry outcome claims (S1052, BL-1041; R-16; INV-22).

Spec (`app.platform.errors.registry`, `ErrorSpec.outcome`): `not_saved` and `stale` say nothing of the change was
written; `unknown` says it may have been. One case per code the operation declares, each raising the code through
`changes.apply`'s use case (`WorkspaceApplies.apply`, over the fake engine with a real scheduler: the rig of
`test_applies.py`) or, for the dispatcher's own codes, through the operation (`test_apply_operation.py`'s rig, whose
use case records every call), at the point the claim is about:

- `before`: refused before any save reached the engine (the engine's only writing op is `save`);
- `engine`: the engine's own save answered "not saved" by its rule (engine-jobs §11), the save having run;
- `dispatch`: refused by the dispatcher, the use case never called;
- `may_have_written`: an `unknown` code, raised where the save may have written (or, for `CHANGE_NOT_FOUND`, which no
  path of the use case answers to an apply, stated `unknown` with no raise site: "cannot tell" needs no proof).

For `not_saved` and `stale` the case also shows the change of the plan is never `applied` (memory or trail) and the
ledger file is byte for byte as before. Must not pass: a case whose code's outcome is not the oracle's, a `not_saved`
or `stale` code raised after a save ran with no "not saved" of the engine, and a declared code with no case (the
inventory test).
"""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Final

import pytest

import app.workspaces.applies as applies_module
from app.domain.errors import DomainError
from app.platform.callers import Caller
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.save import NotDone
from app.platform.engine_jobs.scheduler import JobTicket
from app.platform.errors import ErrorCode, error, outcome_of
from app.platform.plans import PlanId, PreviewHash
from app.workspaces.access import NotOpen, Unknown, WorkspaceKey
from app.workspaces.applies import Applied, no_mark
from app.workspaces.writes import Previewed
from tests.changes.test_apply_operation import HASH, ChangesRig, agent_apply
from tests.mcp.support import error_of
from tests.platform.fake_job_engine import CRASH, CRASH_TO_BOUND, GATE_DIE
from tests.platform.test_error_outcomes import ORACLE
from tests.workspaces.test_applies import (
    AGENT,
    APP_KEY,
    BINDING,
    GOOD,
    TORN,
    WINDOW,
    ApplyRig,
    limited,
    queue_blocked,
    scanning,
)
from tests.workspaces.test_writes import DEADLINE, KEY_A, SAVED, W1, threading_wait

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.op("changes.apply")]

type Where = str  # "before" | "engine" | "dispatch" | "may_have_written"

EARLIER: dict[int, set[str]] = {}
"""A case's changes saved before the refused apply (by the rig's id), which the claim is not about."""


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[ApplyRig]:
    r = ApplyRig(tmp_path)
    yield r
    r.jobs.close()


def refusal(out: object) -> DomainError:
    assert isinstance(out, DomainError), out
    return out


def on_thread(rig: ApplyRig, p: Previewed, act: Callable[[], None], applier: Caller = WINDOW) -> DomainError:
    """The window's apply on a thread while `act` runs once its save job is queued behind a blocker."""
    queue_blocked(rig)
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p, applier=applier)), daemon=True)
    worker.start()
    threading_wait(lambda: rig.plans.change_of(W1, p.plan_id) is not None)
    act()
    worker.join(DEADLINE)
    assert not worker.is_alive()
    return refusal(answers[0])


# -- the use case's cases: each returns the refusal ------------------------------------------------------------------


def plan_not_proposed_by_caller(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose(binding=dataclasses.replace(BINDING, proposer=WINDOW))  # step 0: an AI app applies only its own
    return refusal(rig.apply(p, applier=AGENT))


def preview_stale(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.generation += 1  # the save job's check: the published generation is no longer the plan's
    return refusal(rig.apply(p))


def plan_unknown(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    return refusal(rig.apply(Previewed(PlanId("plan-x"), PreviewHash("0" * 64), (), (), 0)))


def plan_expired(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()

    def drop() -> None:
        rig.plans.workspace_closed()  # the plan is let go while its job waits: the job finds it gone
        rig.engine.release()

    return on_thread(rig, p, drop)


def ack_required(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    return refusal(rig.apply(rig.propose(rig.answer_v3(new_errors=(KEY_A,)))))


def ack_unexpected(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    return refusal(rig.apply(rig.propose(), acks=frozenset({KEY_A})))


def unpromoted(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.applies = dataclasses.replace(rig.applies, mark=no_mark)
    return refusal(rig.apply(p))


def check_failed(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    stored = rig.plans.take(W1, p.plan_id)
    assert stored is not None
    rig.plans.add(dataclasses.replace(stored, files=(dataclasses.replace(stored.files[0], text="; other\n"),)))
    return refusal(rig.apply(p))


def agent_change_limit(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    limited(rig, 1)
    first = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(first, applier=AGENT), Applied)
    rig.engine.calls.clear()
    EARLIER[id(rig)] = set(rig.trail.pending)  # the first change saved; the claim is about the second
    return refusal(rig.apply(rig.propose(), applier=AGENT))


def agent_read_only(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    limited(rig, 60, "read")  # step 2a: the key set to "Read only" since the dispatch
    return refusal(rig.apply(rig.propose(), applier=AGENT))


def agent_no_key(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    del rig.keys[APP_KEY]  # step 2a: the key revoked since the dispatch
    return refusal(rig.apply(rig.propose(), applier=AGENT))


def trail_unavailable(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.script_saved()
    rig.trail.fail.add("pending")
    return refusal(rig.apply(p))


def trail_record_unreadable(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    rig.applies = dataclasses.replace(rig.applies, trail=scanning(rig, TORN, GOOD))
    p = rig.propose()
    rig.script_saved()
    return refusal(rig.apply(p))


def workspace_not_open(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.jobs.workspace_closed()  # the queue refuses the save at its submit
    return refusal(rig.apply(p))


def engine_queue_full(rig: ApplyRig, m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()

    def full(*_a: object, **_k: object) -> applies_module.Failed:
        return applies_module.Failed(error(ErrorCode.ENGINE_QUEUE_FULL))  # the queue's refusal at its submit

    m.setattr(rig.jobs, "submit", full)
    return refusal(rig.apply(p))


def job_cancelled(rig: ApplyRig, m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    tickets: list[JobTicket] = []
    real = rig.jobs.submit

    def submit(spec: JobSpec, work: Any) -> Any:
        t = real(spec, work)
        if isinstance(t, JobTicket) and spec.kind == "save":
            tickets.append(t)
        return t

    m.setattr(rig.jobs, "submit", submit)

    def cancel() -> None:
        threading_wait(lambda: bool(tickets))
        assert rig.jobs.cancel(tickets[0].id) == "cancelled"
        rig.engine.release()

    return on_thread(rig, p, cancel)


def engine_unavailable(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    return on_thread(rig, p, rig.jobs.close)  # Finzytrack closing while the save waits: `{closing}`


def engine_stopped(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.engine.scripted["save"].append(CRASH)  # the engine dies before its gate; no engine reads the outcome
    rig.engine.scripted["save_outcome"] = [CRASH_TO_BOUND]
    return refusal(rig.apply(p))


def engine_says(answer: dict[str, object]) -> Callable[[ApplyRig, pytest.MonkeyPatch], DomainError]:
    def case(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
        p = rig.propose()
        rig.engine.scripted["save"].append({**SAVED, **answer})
        return refusal(rig.apply(p))

    return case


def change_outcome_unknown(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.engine.scripted["save"].append(GATE_DIE)  # the engine dies past its gate; no engine reads the outcome
    rig.engine.scripted["save_outcome"] = [CRASH_TO_BOUND]
    return refusal(rig.apply(p))


def internal(rig: ApplyRig, m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()

    def raising(*_a: Any, **_k: Any) -> Any:
        def work(_ctx: Any) -> Any:
            msg = "the save broke after its gate"
            raise RuntimeError(msg)

        return work

    m.setattr(applies_module, "save_work", raising)
    return refusal(rig.apply(p))


def journal_left_open(rig: ApplyRig, _m: pytest.MonkeyPatch) -> DomainError:
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error", "open_journal": True})
    return refusal(rig.apply(p))


UseCase = Callable[[ApplyRig, pytest.MonkeyPatch], DomainError]

CASES: Final[dict[str, tuple[Where, UseCase]]] = {
    "PLAN_NOT_PROPOSED_BY_CALLER": ("before", plan_not_proposed_by_caller),
    "PREVIEW_STALE": ("before", preview_stale),
    "PLAN_UNKNOWN": ("before", plan_unknown),
    "PLAN_EXPIRED": ("before", plan_expired),
    "ACK_REQUIRED": ("before", ack_required),
    "ACK_UNEXPECTED": ("before", ack_unexpected),
    "UNPROMOTED_MUTATOR_ON_REAL_LEDGER": ("before", unpromoted),
    "WRITE_REFUSED_CHECK_FAILED": ("before", check_failed),
    "AGENT_CHANGE_LIMIT": ("before", agent_change_limit),
    "TRAIL_UNAVAILABLE": ("before", trail_unavailable),
    "TRAIL_RECORD_UNREADABLE": ("before", trail_record_unreadable),
    "ENGINE_QUEUE_FULL": ("before", engine_queue_full),
    "JOB_CANCELLED": ("before", job_cancelled),
    "ENGINE_UNAVAILABLE": ("before", engine_unavailable),
    "ENGINE_STOPPED": ("engine", engine_stopped),
    "ENCRYPTED_FILE_NOT_EDITABLE": ("engine", engine_says({"outcome": "refused", "reason": "encrypted_file"})),
    "LEDGER_EXTERNALLY_CHANGED": ("engine", engine_says({"outcome": "refused", "reason": "ledger_changed"})),
    "WORKSPACE_NOT_READY": ("engine", engine_says({"outcome": "refused", "reason": "mirror_stale"})),
    "CHANGE_NOT_SAVED": ("engine", engine_says({"outcome": "not_saved", "reason": "io_error"})),
    "CHANGE_OUTCOME_UNKNOWN": ("may_have_written", change_outcome_unknown),
    "INTERNAL": ("may_have_written", internal),
}
"""The use case's cases, by code; the dispatcher's and the second sites of some codes are below."""

MORE: Final[dict[str, tuple[Where, UseCase]]] = {
    "WORKSPACE_NOT_OPEN": ("before", workspace_not_open),
    "AGENT_READ_ONLY": ("before", agent_read_only),
    "AGENT_NO_KEY": ("before", agent_no_key),
    "WRITES_PAUSED": ("engine", engine_says({"outcome": "refused", "reason": "unfinished_save"})),
}
"""Second sites (the use case's, beside the dispatcher's), and `WRITES_PAUSED {earlier_unfinished}`."""

UNKNOWN_MORE: Final[dict[str, tuple[Where, UseCase]]] = {"WRITES_PAUSED": ("may_have_written", journal_left_open)}
"""`WRITES_PAUSED {unfinished_save}`: this save's journal left open, `unknown`."""

DISPATCH: Final = ("VALIDATION_FAILED", "WORKSPACE_UNKNOWN", "WORKSPACE_NOT_OPEN", "MIRROR_UNAVAILABLE")
AGENT_DISPATCH: Final = ("AGENT_READ_ONLY", "AGENT_NO_KEY")
NO_SITE: Final = ("CHANGE_NOT_FOUND",)
"""Declared and stated `unknown`; no path of the use case answers it to an apply (`WorkspaceApplies._answer` turns a
change it cannot find into `not_applied`, `status` answers only it): "cannot tell" claims nothing to prove."""


def test_every_declared_code_has_a_case() -> None:
    """The inventory: the cases are the operation's declared codes (`ORACLE`, checked against the registry there)."""
    covered = set(CASES) | set(MORE) | set(UNKNOWN_MORE) | set(DISPATCH) | set(AGENT_DISPATCH) | set(NO_SITE)
    assert sorted(covered) == sorted(ORACLE)


def nothing_of_it_saved(rig: ApplyRig, where: Where) -> None:
    """The claim of `not_saved` and `stale`: no save reached the engine (`before`) or the one that did said it saved
    nothing (`engine`); the ledger file as it was; no change of the case `applied`, in memory or in the trail."""
    earlier = EARLIER.pop(id(rig), set[str]())
    assert rig.saves() == (1 if where == "engine" else 0)
    assert rig.main.read_text(encoding="utf-8") == rig.before
    outcomes = {c: o for c, o in rig.trail.outcomes.items() if c not in earlier}
    assert all(o.status == "not_applied" for o in outcomes.values()), outcomes
    for change_id in set(rig.trail.pending) - earlier:
        status = rig.applies.status(W1, change_id)
        assert not isinstance(status, DomainError)
        assert status.status == "not_applied", status


def check(rig: ApplyRig, code: str, where: Where, refused: DomainError) -> None:
    assert refused.code == code
    claimed = outcome_of(refused)
    if where == "may_have_written":
        assert claimed == "unknown"
        return
    assert claimed in ("not_saved", "stale")
    nothing_of_it_saved(rig, where)


@pytest.mark.parametrize("code", sorted(CASES))
def test_each_code_is_raised_where_its_outcome_claims(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    where, case = CASES[code]
    refused = case(rig, monkeypatch)
    assert outcome_of(refused) == ORACLE[code]
    check(rig, code, where, refused)


@pytest.mark.parametrize("code", sorted(MORE))
def test_a_codes_other_site_holds_its_outcome_too(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    where, case = MORE[code]
    refused = case(rig, monkeypatch)
    check(rig, code, where, refused)
    if code == "WRITES_PAUSED":
        assert outcome_of(refused) == "not_saved"  # `earlier_unfinished`: refused before anything was written


def test_writes_paused_for_this_saves_own_open_journal_is_unknown(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    where, case = UNKNOWN_MORE["WRITES_PAUSED"]
    refused = case(rig, monkeypatch)
    check(rig, "WRITES_PAUSED", where, refused)
    assert rig.saves() == 1


# -- the dispatcher's codes ----------------------------------------------------------------------------------------


@pytest.fixture
def op_rig(tmp_path: Path) -> ChangesRig:
    return ChangesRig(tmp_path)


def _window(op_rig: ChangesRig, code: str) -> dict[str, Any]:
    payload: dict[str, Any] = {"plan_id": "plan-1", "preview_hash": HASH}
    match code:
        case "VALIDATION_FAILED":
            payload = {"plan_id": "plan-1"}
        case "WORKSPACE_UNKNOWN":
            op_rig.container.workspaces.outcome = Unknown()
        case "WORKSPACE_NOT_OPEN":
            op_rig.container.workspaces.outcome = NotOpen(WorkspaceKey("000000000000000b"), switching=False)
        case "MIRROR_UNAVAILABLE":
            for generation in op_rig.folder.glob("gen-*"):
                generation.unlink()  # the run's read finds no mirror
        case _:
            raise AssertionError(code)
    r = op_rig.post(payload)
    assert r.status_code >= 400, r.text
    out: dict[str, Any] = r.json()["error"]
    return out


@pytest.mark.parametrize("code", DISPATCH)
def test_the_dispatchers_refusals_reach_no_save(op_rig: ChangesRig, code: str) -> None:
    """Refused before the run's apply (the dispatcher's steps 1 and 2, and the run's read first in `_apply`): the
    use case is never called, so nothing was saved, and the window is told so."""
    answered = _window(op_rig, code)
    assert (answered["code"], answered["outcome"]) == (code, ORACLE[code])
    assert op_rig.applies.applied == []


@pytest.mark.parametrize("code", AGENT_DISPATCH)
def test_the_dispatchers_key_refusals_reach_no_save(op_rig: ChangesRig, code: str) -> None:
    keys = op_rig.container.keys
    if code == "AGENT_READ_ONLY":
        keys.level = "read"
    else:
        keys.gone = "revoked"
    answered = error_of(agent_apply(op_rig, plan_id="plan-1", preview_hash=HASH))
    assert (answered["code"], answered["outcome"]) == (code, ORACLE[code])
    assert op_rig.applies.applied == []


def test_a_code_no_apply_path_answers_is_stated_unknown() -> None:
    from app.platform.errors import spec_for

    for code in NO_SITE:
        spec = spec_for(code)
        assert spec is not None
        assert spec.outcome == "unknown"


def test_a_change_the_engine_saved_is_never_told_with_a_not_saved_refusal(rig: ApplyRig) -> None:
    """The neighbour that must pass: a save the engine made answers `applied`, never a refusal."""
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied)
    assert out.status == "applied"


def test_a_not_done_whose_code_has_no_outcome_is_recorded_unknown() -> None:
    """`settled_of` reads the registry: a save's refusal of a code no save declares is never `not_applied`."""
    from app.workspaces.applies import settled_of

    assert settled_of(NotDone(error(ErrorCode.BUSY))) == ("unknown", None)
