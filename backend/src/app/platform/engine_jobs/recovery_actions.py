"""The blocked screen's actions, offered and bound (S0191, BL-0103; `design/specs/engine-jobs.md` §8.1 "Afterwards",
§11's blocked-screen rows; ADR-0063 "The way out: Keep the files as they are now"; ADR-0012's amendment "Never remove
it"; ADR-0013's amendment of 2026-10-29). Pure.

**Offers** (`offers`): what the user may confirm for one blocking journal of a recover-all's report, each with the
action the engine is to run (`recovery.Keep`, `DeleteKept`, `DeleteCreated`), built from the report only:
- **Keep the files as they are now**, for every blocking journal (an unreadable record included: ADR-0063);
- **Delete the kept copy**, for a stop on a kept copy (`recovery_text.KEPT_COPY_CAUSES`), one per kept copy beside the
  file the try stopped on that is a regular file whose SHA-256 the engine read;
- **Delete it**, for a stop at a path the save was creating (`created_path_taken`), when a regular file whose SHA-256
  the engine read stands there.
No offer for a folder, a link or bytes nobody read: the engine refuses those too, and the user could not have seen
what a delete would remove.

**The binding** (`Offer.confirm`, `resolve`): the id is a digest of the action and of every fact of the blocking
journal its confirmation comes from (the journal's identity and record, its reason, cause, path, entry, detail, errno,
and the whole inspection with each file's and kept copy's SHA-256), never of the workspace's display name (the boot
and the switch name it differently; the text is a function of these facts and that name). At the press the caller
recomputes the offers of the latest report it holds and acts only on one with the same id (`resolve`): a confirmation
whose facts changed since it was shown names no offer, so nothing runs. The action is the report's, never the
request's: the request carries the id alone, no path and no hash.

**What the action did** (`acted_of`, `acted_text`; IMP-0078: the outcome exact): the engine's `done` is `DONE`; its
`refused` and the run's own refusals (no call made) are `REFUSED` with the reason; its `failed`, and a call the run lost
(a death, a Cancel, a protocol break), are `UNKNOWN` (the engine's `failed` can come after the step that acted: the
rename, the removal). Without the action's result: `NOT_DONE` only when the action provably never ran (the run ended
before its listing; the job cancelled, which a Cancel before the listing is; the queue refused it), `UNKNOWN`
otherwise (the scheduler's fallback after an internal error answers a job that may still run).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final, Literal

from app.platform.engine_jobs.recovery import (
    Action,
    Blocking,
    DeleteCreated,
    DeleteKept,
    Keep,
    Report,
    action_params,
)
from app.platform.engine_jobs.recovery_text import (
    ACTION_FAILED,
    CREATED,
    KEPT_COPY_CAUSES,
    delete_created_confirmation,
    delete_kept_confirmation,
    keep_confirmation,
)
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import ErrorCode

type OfferKind = Literal["keep", "delete_kept", "delete_created"]
type ActedOutcome = Literal["done", "refused", "not_done", "unknown"]

ID_VERSION: Final = "s0191/1"
"""Changes when what the id digests changes, so an id of an older form never matches."""

NEVER_RAN: Final = frozenset({ErrorCode.JOB_CANCELLED, ErrorCode.ENGINE_QUEUE_FULL})
"""A recover-all job that failed with one of these never ran its actions: queue full, it was never queued; cancelled,
the Cancel came before its listing (after it a Cancel ends only the engine and the job goes on, S0189 round 1)."""


@dataclass(frozen=True, slots=True)
class Offer:
    """One action the user may confirm: `action` as the engine is to run it, `removes` the full path a delete removes
    (None for Keep), `confirm` the id the press names; `files` the paths of the files the journal names (the log's)."""

    kind: OfferKind
    action: Action
    removes: str | None
    confirm: str
    files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Acted:
    """What the action of a press did (the module's docstring): `reason` a refusal's, `removes` a delete's path."""

    kind: OfferKind
    outcome: ActedOutcome
    reason: str | None
    removes: str | None


def _id(kind: OfferKind, action: Action, b: Blocking) -> str:
    facts = repr((ID_VERSION, kind, sorted(action_params(action).items()), b))
    return hashlib.sha256(facts.encode("utf-8")).hexdigest()


def _offer(kind: OfferKind, action: Action, removes: str | None, b: Blocking) -> Offer:
    return Offer(kind, action, removes, _id(kind, action, b), tuple(f.path for f in b.journal.files))


def offers(b: Blocking) -> tuple[Offer, ...]:
    """The offers for the blocking journal `b` (the module's docstring), Keep first."""
    j = b.journal
    out = [_offer("keep", Keep(j.journal_dir, j.name), None, b)]
    if b.reason != "stopped":
        return tuple(out)
    stopped_on = [i for i in b.inspection or () if b.path is None or i.path == b.path]
    if b.cause in KEPT_COPY_CAUSES:
        for i in stopped_on:
            for k in i.kept:
                if k.seen.kind == "file" and k.seen.sha256:
                    action = DeleteKept(j.journal_dir, j.name, i.path, k.name, k.seen.sha256)
                    out.append(_offer("delete_kept", action, k.path, b))
    elif b.cause == CREATED:
        for i in stopped_on:
            now = i.now
            if i.created and now is not None and now.kind == "file" and now.sha256:
                out.append(
                    _offer("delete_created", DeleteCreated(j.journal_dir, j.name, i.path, now.sha256), i.path, b)
                )
    return tuple(out)


def resolve(report: Report, confirm: str) -> Offer | None:
    """The offer of a blocking journal of `report` whose id is `confirm`, or None (nothing is to run)."""
    if not report.listed:
        return None
    for b in report.blocking:
        for o in offers(b):
            if o.confirm == confirm:
                return o
    return None


def offer_text(offer: Offer, b: Blocking, workspace: str) -> str:
    """The confirmation of `offer` for `b` (§11's `msg:recovery.keep…`, `delete_kept`, `delete_created`);
    `workspace` the display name of the journal's own workspace."""
    match offer.action:
        case Keep():
            return keep_confirmation(b, workspace)
        case DeleteKept(file=file):
            return delete_kept_confirmation(file, offer.removes or "")
        case DeleteCreated(file=file):
            return delete_created_confirmation(file)


def acted_of(outcome: Outcome, offer: Offer) -> Acted:
    """What the action of `offer` did in the recover-all job that ended with `outcome` (the module's docstring)."""
    kind, action, removes = offer.kind, offer.action, offer.removes
    match outcome:
        case Done(value=Report(listed=False)):
            return Acted(kind, "not_done", None, removes)
        case Done(value=Report(actions=results)):
            result = next((r for r in results if r.action == action), None)
            if result is None:
                return Acted(kind, "unknown", None, removes)
            match result.outcome.outcome:
                case "done":
                    return Acted(kind, "done", None, removes)
                case "refused":
                    return Acted(kind, "refused", result.outcome.reason, removes)
                case "failed":
                    return Acted(kind, "unknown", None, removes)
        case Failed(error=err) if err.code in NEVER_RAN:
            return Acted(kind, "not_done", None, removes)
        case _:
            return Acted(kind, "unknown", None, removes)


KEPT: Final = "Finzytrack kept the files as they are now. It will not try to undo this unfinished save again."
NOT_DONE: Final = "Finzytrack did not do this."
UNKNOWN: Final = ACTION_FAILED


def acted_text(a: Acted) -> str:
    """The outcome sentence (§11's `msg:recovery.action_kept`, `action_deleted`, `action_not_done`,
    `action_unknown`)."""
    match a.outcome:
        case "done":
            return KEPT if a.kind == "keep" else f"Finzytrack deleted {a.removes}."
        case "refused" | "not_done":
            return NOT_DONE
        case "unknown":
            return UNKNOWN
