"""The preview job, the sidecar's side (S0117; `design/specs/engine-jobs.md` §2's `preview`, §5.1, §7, §11; ADR-0008
steps 1-3 as amended by ADR-0067 and ADR-0068 D1; BL-0106).

The work of a `preview` job: the engine's `preview` op (S0116, `ledger_engine.ledger.preview`), which plans the change
a mutator's request asks for on the published mirror generation the request was resolved on, checks it with the
write-safety contract's steps 1-3 and writes nothing. Its answer becomes the job's value:

- **`Prepared`**: the write plan (its files with their texts, hashes and splices, its fingerprint, the new errors,
  Beancount's error count of the candidate), what it does (protocol v3, S0235: `net_effect`, `entries`) and the tries
  it took. The use case (`app.workspaces.writes`) checks it and keeps it
  in the `PlanStore`.
- **`NotPrepared(error)`**, a registry error:
  - the producer refused the request (step `plan`, `bad_request`; S0236): `VALIDATION_FAILED` with one issue at the
    request (`BAD_REQUEST_TEXT`, our words; the engine's detail is not passed on);
  - a posting shape the producers of postings (`txn.batch`, `txn.add`: the engine's `postings.shape_refusal`) refuse
    with its own reason (S1079, BL-1195): `VALIDATION_FAILED` with one issue at the request in that reason's words
    (`STATED`, ours: `negative_price`, `units_left_out`, `zero_under_total`), in place of the generic text; from any
    other mutator (none makes them) the reason stays the failed check an unknown `plan` reason is;
  - the contract refused (ARCHITECTURE §6.1's `ContractRefused`, all at 422): an encrypted file (`apply`'s
    `encrypted_file`, or an encrypted file the load met: ADR-0059) is `ENCRYPTED_FILE_NOT_EDITABLE {path}`; a text
    that is not the intended change (steps `apply`, `parse`, `diff`, `spans`) is
    `WRITE_REFUSED_UNINTENDED_CHANGE {step}`; a check that could not run (the producer's plan, the load, a fault or an
    undecidable result in any step: INV-22) is `WRITE_REFUSED_CHECK_FAILED {step}`;
  - `stale` (the published generation is not the plan's baseline: none, another one, or not fresh) is
    `WORKSPACE_NOT_READY {WARMING}`: the caller plans again once a fresh generation is published (BL-0106). A
    `not_fresh` answer whose generation has a stamp of this ledger carries it as a hint (or the plan's own
    fingerprint, when the plan's load read a file that stamp does not name: S1016), and the job queues the
    workspace's background rebuild with it (`rebuild.rebuild_submitter`; S0118, BL-0255), so "wait a moment and try
    again" comes true once that rebuild has published, even after one that ended without publishing; a refused
    submit is logged and changes nothing. Every other `stale` answer queues none (S0118 round 1, red team RT-F1):
    `unpublished` and a stamp that is not this ledger's or cannot be read leave no set that names the ledger's include
    patterns, so a reopen builds the mirror (engine-jobs §15); `other_generation` may be fresh, and the caller plans
    again on the current generation;
  - `paused` (an unfinished save's `.open` journal) is `WRITES_PAUSED {earlier_unfinished}`;
  - `moved` runs the job again in a fresh engine (the try ran the ledger's plugins, §5.1), at most `MAX_TRIES` tries
    in a row (§7), then `LEDGER_CHANGING`;
  - the engine's refusal of an answer longer than the protocol's line guard (`engine.result_too_large`, S0120: a
    file of about 240 MiB or more, whose new text the answer carries) is `LEDGER_FILE_TOO_LARGE`: nothing was
    written, and the engine did not stop (it is retired as after any preview);
  - an undo's refusals (S0267, W2c; protocol v5; only `data.undo` makes them): `touched_later` is
    `CHANGE_TOUCHED_LATER {later}` (the later changes the engine names, in the trail's order); `changed_outside` is
    `CHANGE_CHANGED_OUTSIDE {path}` (a break of the hash chain: an edit outside Finzytrack since), and so is
    `data.undo`'s `file_missing` (a file of the change no longer in the ledger: an outside edit too); `order_unknown`
    is `UNDO_ORDER_UNKNOWN {path}` (a tie, ADR-0074). **`data.undo`'s `bad_request` is `INTERNAL`**: its request is
    ours, built from the trail's records, never the caller's input, so `VALIDATION_FAILED`'s words would blame the
    caller (`txn.add` keeps `VALIDATION_FAILED`). An answer carries `later` exactly when it is a `touched_later`
    refusal (`_holds_together`), so "undo it first" never names nothing;
  - the target refusals of `txn.batch` (S1013, A-transactions TS6) and of `balance.edit` and `balance.delete` (S2006,
    A-accounts AC4b), the producers that find their targets by reference (`TARGETED`): `target_changed`,
    `target_ambiguous` and `target_not_editable` are `TARGET_CHANGED`, `TARGET_AMBIGUOUS` and `TARGET_NOT_EDITABLE`
    with no targets named (the engine's answer does not say which: `app.transactions.propose` names them when its own
    check finds them first), `identity_key` is `IDENTITY_KEY` and `nothing_to_change` is `NOTHING_TO_CHANGE`;
    `targets_unread` (rows that could not be read) stays `WRITE_REFUSED_CHECK_FAILED {plan}` (INV-22);
  - what the plan's pads fill, which only the balance checks' mutators ask for (`FILLS`; S1070, broad review BR-8):
    `errors`' `fills_unknown` (Beancount's padding cannot say which check a fill the plan needs is for) is
    `PAD_FILLS_UNKNOWN`; from any other mutator, which never asks, it stays `WRITE_REFUSED_CHECK_FAILED {errors}`;
  - any other engine refusal, an answer that cannot be decoded or does not hold together: `INTERNAL`, never a plan.
An engine death ends the job as any waited-for read's (§5.3: `ENGINE_STOPPED`, from the scheduler); a Cancel ends it
with nothing to undo (§4).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.domain.errors import DomainError, Issue
from app.platform.clock import Clock
from app.platform.engine import (
    EngineFailure,
    EngineRefusal,
    PreviewAnswer,
    PreviewDelta,
    PreviewEntry,
    PreviewError,
    PreviewFile,
    PreviewPad,
)
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.rebuild import QueueRebuild, RebuildTarget, rebuild_submitter
from app.platform.engine_jobs.scheduler import EngineJobs, Failed, JobContext, JobTicket, Work, WorkResult
from app.platform.engine_protocol import Violation, decode_preview
from app.platform.errors import (
    ChangeTouchedLaterDetails,
    ContractStepDetails,
    EncryptedFileDetails,
    ErrorCode,
    TargetsDetails,
    UndoFileDetails,
    WorkspaceNotReadyDetails,
    WritesPausedDetails,
    error,
)

MAX_TRIES: Final = 3
"""§7: a moved ledger runs the job again, at most 3 times in a row."""
TEXT_STEPS: Final[frozenset[str]] = frozenset({"apply", "parse", "diff", "spans"})
"""The steps that compare the text with the intended change (ADR-0008 steps 1, 2, 2b and the splice)."""
NOT_RUN: Final[frozenset[str]] = frozenset({"fault", "undecidable"})
"""Reasons that say a step did not run to a decision (INV-22): a check failed, whatever the step."""
ENCRYPTED: Final[frozenset[tuple[str, str]]] = frozenset({("apply", "encrypted_file"), ("load", "encrypted")})
BAD_REQUEST: Final = ("plan", "bad_request")
"""The producer refused the request itself (S0235: `txn_add`'s rules): the caller's input, never a check that could
not run (S0236: `VALIDATION_FAILED`, whose words say so, not `WRITE_REFUSED_CHECK_FAILED`'s "report a problem")."""
BAD_REQUEST_TEXT: Final = (
    "Beancount would not read this as the change asked for. Check the account and commodity names (no invisible "
    "characters), the amounts and the texts."
)
NEGATIVE_PRICE_TEXT: Final = "A price cannot be negative."
UNITS_LEFT_OUT_TEXT: Final = "A total price (@@) or a cost needs the units written."
ZERO_UNDER_TOTAL_TEXT: Final = "A total price or cost cannot be spread over zero units."
STATED: Final[tuple[tuple[tuple[str, str], str], ...]] = (
    (("plan", "negative_price"), NEGATIVE_PRICE_TEXT),
    (("plan", "units_left_out"), UNITS_LEFT_OUT_TEXT),
    (("plan", "zero_under_total"), ZERO_UNDER_TOTAL_TEXT),
)
"""S1079 (BL-1195): the posting shapes the engine refuses with their own reason before Beancount's read-back, each in
our words for a non-native reader (A-transactions B.2.2's `TRANSACTION_NOT_READ`)."""
STATED_TEXTS: Final = frozenset({NEGATIVE_PRICE_TEXT, UNITS_LEFT_OUT_TEXT, ZERO_UNDER_TOTAL_TEXT})
"""The words of a stated reason: `app.transactions.propose` keeps such an issue on the transaction it names, and
never the generic text, which states no reason."""
SHAPED: Final = frozenset({"txn.batch", "txn.add"})
"""The mutators whose producers build postings with the engine's one posting model (`postings`, `txn_build`)."""
UNDO: Final = "data.undo"
"""The undo's mutator (S0267): its `bad_request` and `file_missing` are mapped as its own (the module's docstring)."""
TOUCHED_LATER: Final = ("plan", "touched_later")
CHANGED_OUTSIDE: Final = ("plan", "changed_outside")
ORDER_UNKNOWN: Final = ("plan", "order_unknown")
FILE_MISSING: Final = ("plan", "file_missing")
BATCH: Final = "txn.batch"
TARGETED: Final = frozenset({BATCH, "balance.edit", "balance.delete"})
"""The producers that find their targets by reference and make the target refusals below (S1013; S2006)."""
TARGET_CODES: Final[tuple[tuple[tuple[str, str], ErrorCode], ...]] = (
    (("plan", "target_changed"), ErrorCode.TARGET_CHANGED),
    (("plan", "target_ambiguous"), ErrorCode.TARGET_AMBIGUOUS),
    (("plan", "target_not_editable"), ErrorCode.TARGET_NOT_EDITABLE),
)
"""The targeted producers' refusals of a target (S1013, S2006), told with no target named (the module's docstring)."""
PLAIN_CODES: Final[tuple[tuple[tuple[str, str], ErrorCode], ...]] = (
    (("plan", "identity_key"), ErrorCode.IDENTITY_KEY),
    (("plan", "nothing_to_change"), ErrorCode.NOTHING_TO_CHANGE),
)
"""`txn.batch`'s refusals of the request that carry no details (S1013)."""
FILLS: Final = frozenset({"balance.add", "balance.edit", "balance.delete"})
"""The mutators whose producers ask the engine for what the plan's pads fill (S1070: `Produced.watch`)."""
FILLS_UNKNOWN: Final = ("errors", "fills_unknown")
"""The engine's refusal of a fill such a producer needs and Beancount's padding does not tell (S1070)."""
HINTED: Final[frozenset[str]] = frozenset({"not_fresh"})
"""The `stale` reasons that may carry a hint and queue the rebuild (BL-0255, S0118 round 1): a generation of this
ledger that no longer describes the disk; it carries one only when its stamp is this ledger's and can be read."""


@dataclass(frozen=True, slots=True)
class PreviewTarget:
    """The workspace: its registry key, the ledger's root, its lineage id and the app's machine-local folder (the
    engine looks for an `.open` journal under it; it reads the mirror from the cache folder it was started with)."""

    workspace_key: str
    root: str
    lineage: str
    app_local_data: Path


@dataclass(frozen=True, slots=True)
class PreviewOrder:
    """What to preview: the generation the request was resolved on, the mutator (an intent-table id) and its own
    request (JSON)."""

    generation: int
    mutator: str
    request: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class Prepared:
    """The engine's write plan (its files, with their splices), its fingerprint, the new errors, Beancount's error
    count of the candidate, the tries it took, and what it does (protocol v3, S0235): every balance it moves and the
    transactions it adds (None: it does anything else)."""

    files: tuple[PreviewFile, ...]
    fingerprint: str
    new_errors: tuple[PreviewError, ...]
    errors: int
    tries: int
    net_effect: tuple[PreviewDelta, ...] = ()
    entries: tuple[PreviewEntry, ...] | None = None
    pads: tuple[PreviewPad, ...] = ()
    """Protocol v7 (S2000): what the plan's pads fill, and what older pads fill of the checks it inserts."""


@dataclass(frozen=True, slots=True)
class NotPrepared:
    error: DomainError


type PreviewValue = Prepared | NotPrepared


def preview_spec(workspace: str) -> JobSpec:
    """A preview the user waits for; it writes nothing (§2)."""
    return JobSpec(kind="preview", workspace=workspace, waited_for=True, confirmed=False, owner="user")


def params_of(target: PreviewTarget, order: PreviewOrder) -> dict[str, object]:
    return {
        "root": target.root,
        "app_local_data": str(target.app_local_data),
        "workspace_key": target.workspace_key,
        "lineage": target.lineage,
        "generation": order.generation,
        "mutator": order.mutator,
        "request": dict(order.request),
    }


def _holds_together(a: PreviewAnswer) -> bool:
    """Only a prepared plan has files, and it has a fingerprint; besides it, only a `stale` answer with a reason in
    `HINTED` may carry one (its hint, S0118 round 1), with or without; only a refusal names its step and reason, and
    every refusal names both; only a stale answer says why it is stale; a refusal lists no new error; only a prepared
    plan says what it does (protocol v3: `net_effect` empty and `entries` null otherwise); a failed assertion's numbers
    (protocol v4) come only on a `BalanceError` that names its account and date (S0239 round 1, verifier V1, INV-22:
    the guard would otherwise drop them and say "breaks nothing" of an answer that broke the protocol)."""
    prepared, refused, stale = a.outcome == "prepared", a.outcome == "refused", a.outcome == "stale"
    may_hint = stale and a.stale in HINTED
    if prepared != bool(a.files) or (prepared and a.fingerprint is None):
        return False
    if not (prepared or may_hint) and a.fingerprint is not None:
        return False
    if refused != (a.step is not None) or refused != (a.reason is not None):
        return False
    if stale != (a.stale is not None):
        return False
    if not prepared and (a.net_effect or a.entries is not None or a.pads):
        return False
    if bool(a.later) != ((a.step, a.reason) == TOUCHED_LATER):  # S0267: `later` only on, and always on, `touched_later`
        return False
    if any(
        e.balance is not None and (e.type != "BalanceError" or e.account is None or e.date is None)
        for e in a.new_errors
    ):
        return False
    return prepared or not a.new_errors


def _not_prepared(code: ErrorCode, details: object | None = None) -> NotPrepared:
    return NotPrepared(error(code, details))


def refusal_of(a: PreviewAnswer, mutator: str) -> NotPrepared:
    """A refused answer (`_holds_together`: its step and reason are set) of `mutator`'s request as the contract's code
    (the docstring)."""
    step, reason = a.step, a.reason
    assert step is not None  # noqa: S101 (`_holds_together`)
    assert reason is not None  # noqa: S101 (`_holds_together`)
    if (step, reason) == TOUCHED_LATER:
        return _not_prepared(ErrorCode.CHANGE_TOUCHED_LATER, ChangeTouchedLaterDetails(a.later))
    if (step, reason) == CHANGED_OUTSIDE or (mutator == UNDO and (step, reason) == FILE_MISSING):
        return _not_prepared(ErrorCode.CHANGE_CHANGED_OUTSIDE, UndoFileDetails(a.path))
    if (step, reason) == ORDER_UNKNOWN:
        return _not_prepared(ErrorCode.UNDO_ORDER_UNKNOWN, UndoFileDetails(a.path))
    if mutator == UNDO and (step, reason) == BAD_REQUEST:
        return _not_prepared(ErrorCode.INTERNAL)
    if mutator in TARGETED:
        for pair, code in TARGET_CODES:
            if (step, reason) == pair:
                return _not_prepared(code, TargetsDetails(()))
        for pair, code in PLAIN_CODES:
            if (step, reason) == pair:
                return _not_prepared(code)
    if mutator in FILLS and (step, reason) == FILLS_UNKNOWN:
        return _not_prepared(ErrorCode.PAD_FILLS_UNKNOWN)
    if (step, reason) in ENCRYPTED:
        return _not_prepared(ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE, EncryptedFileDetails(a.path))
    if (step, reason) == BAD_REQUEST:
        return NotPrepared(error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=BAD_REQUEST_TEXT),)))
    if mutator in SHAPED:
        for pair, words in STATED:
            if (step, reason) == pair:
                return NotPrepared(error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=words),)))
    if step in TEXT_STEPS and reason not in NOT_RUN:
        return _not_prepared(ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE, ContractStepDetails(step))
    return _not_prepared(ErrorCode.WRITE_REFUSED_CHECK_FAILED, ContractStepDetails(step))


def run_preview(
    ctx: JobContext, target: PreviewTarget, order: PreviewOrder, queue_rebuild: QueueRebuild | None = None
) -> PreviewValue | None:
    """The module's docstring. None when an engine failed or the job was cancelled (the scheduler answers then)."""
    for tries in range(1, MAX_TRIES + 1):
        if tries > 1 and ctx.fresh_engine() is not None:
            return None  # the last try ran user code (§5.1); no engine came, or the job was cancelled
        out = ctx.call("preview", params_of(target, order))
        if isinstance(out, EngineFailure):
            return None
        if isinstance(out, EngineRefusal):
            too_large = out.key == "engine.result_too_large"
            return _not_prepared(ErrorCode.LEDGER_FILE_TOO_LARGE if too_large else ErrorCode.INTERNAL)
        a = decode_preview(out)
        if isinstance(a, Violation) or not _holds_together(a):
            return _not_prepared(ErrorCode.INTERNAL)
        match a.outcome:
            case "prepared":
                assert a.fingerprint is not None  # noqa: S101 (`_holds_together`)
                return Prepared(a.files, a.fingerprint, a.new_errors, a.errors, tries, a.net_effect, a.entries, a.pads)
            case "refused":
                return refusal_of(a, order.mutator)
            case "stale":
                if a.fingerprint is not None and queue_rebuild is not None:  # `HINTED` (`_holds_together`)
                    t = target
                    queue_rebuild(
                        ctx, RebuildTarget(t.workspace_key, t.root, a.fingerprint, t.lineage, t.app_local_data)
                    )
                return _not_prepared(ErrorCode.WORKSPACE_NOT_READY, WorkspaceNotReadyDetails(phase="WARMING"))
            case "paused":
                return _not_prepared(ErrorCode.WRITES_PAUSED, WritesPausedDetails("earlier_unfinished", None))
            case "moved":
                continue
    return _not_prepared(ErrorCode.LEDGER_CHANGING)


type AfterPrepared = Callable[[Prepared], object]


def preview_work(
    target: PreviewTarget,
    order: PreviewOrder,
    then: AfterPrepared | None = None,
    *,
    queue_rebuild: QueueRebuild | None = None,
) -> Work:
    """The work of a preview job. `then` turns a `Prepared` value into the job's value (the use case keeps the plan);
    if it raises, the job ends `INTERNAL` (the scheduler's rule) and nothing is kept. `queue_rebuild` is told what to
    rebuild after a `stale` answer with a hint (BL-0255)."""

    def work(ctx: JobContext) -> WorkResult:
        value = run_preview(ctx, target, order, queue_rebuild)
        if value is None:
            return WorkResult(None)
        if isinstance(value, Prepared) and then is not None:
            return WorkResult(then(value), ran_user_code=True)
        return WorkResult(value, ran_user_code=True)

    return work


def submit_preview(
    jobs: EngineJobs, target: PreviewTarget, order: PreviewOrder, then: AfterPrepared | None = None, *, clock: Clock
) -> JobTicket | Failed:
    """Queue a preview whose `stale` answer with a hint queues the workspace's rebuild (BL-0255)."""
    queue = rebuild_submitter(jobs, target.workspace_key, clock)
    return jobs.submit(preview_spec(target.workspace_key), preview_work(target, order, then, queue_rebuild=queue))
