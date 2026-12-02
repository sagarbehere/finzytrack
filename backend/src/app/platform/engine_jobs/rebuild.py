"""The rebuild after a save, the sidecar's side (S0070; `design/specs/engine-jobs.md` §2's `rebuild`, §5.3, §6.1
step 10, §6.7, §7; ADR-0068 D1).

After every landed save, and after a save whose outcome was read from disk as saved (`save.submit_save` wires both),
the sidecar queues a background `rebuild`: Beancount's own load of the disk (the engine's `rebuild` op,
`ledger_engine.ledger.rebuild`), so the screens show Beancount's result and its errors right after "saved". Nobody
waits for it, it gates nothing, and it tells no one "saved" or "not saved": the save has already answered.

`run_rebuild` sends `rebuild` with the saved plan's fingerprint; a `moved` answer (the disk changed during the load, or
the load used files outside the set) tries again with the answer's fingerprint in a fresh engine (it ran user code,
§5.1), at most `MAX_TRIES` tries in a row; then `NotLoaded("changing")` (§7's `LEDGER_CHANGING`: the next save or
the focus check's rebuild shows the ledger once it is still). Each call is sent uncounted: an engine death in a rebuild
is no stop toward the bound that makes the engine unavailable, so a plugin that crashes in every load never switches
saving off (§5.3; step-back area review F2). The result is logged, counts only (INV-23).

**The publish** (S0087, BL-0113; `design/specs/mirror/publish.md` §4): the engine publishes a loaded result into the
workspace's mirror folder (`<app cache>/workspaces/<key>/mirror/`, under the cache folder the engine was started with,
`EngineCommand.app_cache`) and answers its generation's number and
`ledger_version`; a `fresh` answer means the published generation already describes the disk; `paused` means an
unfinished save's `.open` journal was seen at the re-check (no try again: only recovery ends it). The request carries
the civil date and the instant from the sidecar's clock (the engine reads none, INV-07) and the floor for the
generation number: the focus check sends the user container's highest number published or served this session
(`app.workspaces.containers.GenerationFloors`, S0205); the rebuild after a save still sends 0 until its first product
caller, M3's write routes, sends the floor too (TODO(BL-0268): the preview and save requests carry it).
TODO(BL-0211): the screens' "Checking…" text until the rebuild ends.

**The focus check's rebuild** (S0205, BL-0215; engine-jobs §2; the owner's "F2: on focus and ⌘R (Recommended)",
2026-12-01): `check_spec` and `check_work`, the same loop as a waited-for job of the user's: each try counted (only the
rebuild after a save is uncounted, §5.3); an engine death or a Cancel is answered by the scheduler as any waited-for
read's (`ENGINE_STOPPED`, `JOB_CANCELLED`); a refusal keeps its file and line for the answer (`NotLoaded.path`,
`line`); and a `fresh` answer keeps the engine, since it loaded nothing (§5.1: an engine is retired only after user
code), so a check with nothing changed costs one request to a running engine.

**Who queues it** (`rebuild_submitter`, one helper for every caller): a landed save, a save read from disk as saved,
and since S0118 (BL-0255) a save the gate refused `mirror_stale` and a preview answered `stale/not_fresh` with the
generation's stamp as its hint: a rebuild that ended without publishing (a crashed plugin, a ledger that kept
changing, an I/O refusal, a full queue) is then queued again by the next write, so `WORKSPACE_NOT_READY {WARMING}`'s
"wait a moment and try again" comes true once it has published. With no usable mirror (removed, a stamp that cannot
be read) the preview queues nothing and a reopen builds it (S0118 round 1, red team RT-F1; engine-jobs §2 "Limit
(no usable mirror)"). A queued one answers `AlreadyQueued` (the queued one loads the disk when it runs). A refused
submit (`ENGINE_QUEUE_FULL`; `WORKSPACE_NOT_OPEN` after a switch, INV-31; `ENGINE_UNAVAILABLE` while the app closes)
is logged `rebuild.not_queued`, content-free (INV-23); it is never raised and never changes the asking job's answer.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Final, Literal, cast

from app.domain.dates import civil_date
from app.platform.clock import Clock
from app.platform.engine import EngineFailure, EngineRefusal, FolderIdentity, Publish, RebuildAnswer
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.scheduler import EngineJobs, Failed, JobContext, Work, WorkResult
from app.platform.engine_protocol import Violation, decode_identify, decode_rebuild
from app.platform.observability.events import REBUILD_LOADED, REBUILD_NOT_LOADED, REBUILD_NOT_QUEUED

MAX_TRIES: Final = 3
"""§7: a moved fingerprint runs the load again, at most 3 times in a row."""


@dataclass(frozen=True, slots=True)
class RebuildTarget:
    """What a landed save leaves to rebuild: its workspace's registry key, the ledger's root, the plan's fingerprint
    (its canonical encoding, opaque here), the workspace's lineage id and the app's machine-local folder (the engine
    looks for an `.open` journal under it; it publishes under the app cache folder it was started with), and the
    floor for the generation number (publish.md §3)."""

    workspace_key: str
    root: str
    fingerprint: str
    lineage: str
    app_local_data: Path
    floor: int = 0


@dataclass(frozen=True, slots=True)
class Loaded:
    """Beancount's own result for the disk: its counts, the tries it took, and what became of it (`published`, or why
    not); `number` and `ledger_version` name the current generation when it was published or found fresh (counts are
    0 when fresh: nothing was loaded). `removed`, `remove_failed`: the last try's cleanup."""

    entries: int
    errors: int
    tries: int
    publish: Publish
    number: int | None = None
    ledger_version: str | None = None
    removed: int = 0
    remove_failed: int = 0


type NotLoadedWhy = Literal[
    "other_ledger",  # S0205: the focus check's stamp names no file, or another file than the open's root
    "changing",
    "engine_failed",
    "refused",
    "violation",
    "paused",
    "number_failed",
    "beancount_failed",
    "cache_on_share",
    "cloud_unavailable",
]


@dataclass(frozen=True, slots=True)
class NotLoaded:
    """The rebuild did not reach a result: logged, nothing gated, nothing owed. `number_failed` and
    `beancount_failed`: Beancount's own load raised on the ledger (S0098); `cache_on_share`: the cache folder is on a
    network share, refused before any effect (S0134; the open names it to the user); `cloud_unavailable`: a ledger file
    only in the cloud that Windows could not download (S0149; the open and the save name it to the user). For those,
    `path` is the file or folder the engine named and `line` the transaction's line when known: the focus check's answer
    names them (S0205); they are never logged (INV-23)."""

    why: NotLoadedWhy
    path: str | None = None
    line: int | None = None


@dataclass(frozen=True, slots=True)
class Cancelled:
    """The job was cancelled (§4): nothing is owed."""


type RebuildResult = Loaded | NotLoaded | Cancelled


def rebuild_spec(workspace: str) -> JobSpec:
    """The background rebuild a landed save queues (§2, §6.1 step 10): nobody waits, unconfirmed; at most one queued
    per workspace (§3); another job's Cancel may end it (§4)."""
    return JobSpec(kind="rebuild", workspace=workspace, waited_for=False, confirmed=False, owner="app")


def _failed(failure: EngineFailure) -> RebuildResult:
    return Cancelled() if failure.kind == "cancelled" else NotLoaded("engine_failed")


def params_of(target: RebuildTarget, fingerprint: str, clock: Clock) -> dict[str, object]:
    """The `rebuild` request: the civil date where the app runs (INV-07) and the instant, from the sidecar's clock."""
    now = clock.now()
    return {
        "root": target.root,
        "fingerprint": fingerprint,
        "app_local_data": str(target.app_local_data),
        "workspace_key": target.workspace_key,
        "lineage": target.lineage,
        "floor": target.floor,
        "today": civil_date(now).isoformat(),
        "built_at": now.isoformat(),
    }


def names_its_generation(publish: Publish | None, number: int | None, ledger_version: str | None) -> bool:
    """A published or fresh generation is named by its number and its `ledger_version`, whose `N` is that number;
    anything else names none (S0088 round 1, verifier F5, red team F3: an answer that does not hold together is a
    violation, never logged or shown as a generation)."""
    if publish in ("published", "fresh"):
        return number is not None and ledger_version is not None and ledger_version.startswith(f"{number}/")
    return number is None and ledger_version is None


def _loaded(answer: RebuildAnswer, tries: int) -> Loaded | NotLoaded:
    publish = answer.publish
    if publish is None or (publish == "fresh") != (answer.outcome == "fresh"):
        return NotLoaded("violation")  # a loaded or fresh answer always says what became of it
    if not names_its_generation(publish, answer.number, answer.ledger_version):
        return NotLoaded("violation")
    return Loaded(
        answer.entries,
        answer.errors,
        tries,
        publish,
        answer.number,
        answer.ledger_version,
        answer.removed,
        answer.remove_failed,
    )


def _refusal_holds_together(answer: RebuildAnswer) -> bool:
    """A refusal, and only a refusal, says why and names its file (S0098); only a refusal of the ledger by Beancount
    names a line (not a cache folder on a share, S0134)."""
    refused = answer.outcome == "refused"
    if refused != (answer.refusal is not None) or refused != (answer.refused is not None):
        return False
    return answer.line is None or answer.refusal in ("number_failed", "beancount_failed")


def check_spec(workspace: str) -> JobSpec:
    """The focus check's rebuild (S0205; §2): waited-for, the user's, unconfirmed (it writes no ledger); never merged
    with another job (§2: the queue merges nothing waited-for)."""
    return JobSpec(kind="rebuild", workspace=workspace, waited_for=True, confirmed=False, owner="user")


def run_rebuild(ctx: JobContext, target: RebuildTarget, clock: Clock, *, counted: bool = False) -> RebuildResult:
    """The module's docstring: at most `MAX_TRIES` loads, each in a fresh engine; uncounted for the rebuild after a
    save, counted for the focus check's."""
    hint = target.fingerprint
    for tries in range(1, MAX_TRIES + 1):
        if tries > 1:
            fresh = ctx.fresh_engine()  # the last try ran user code (§5.1)
            if fresh is not None:
                return _failed(fresh)
        out = ctx.call("rebuild", params_of(target, hint, clock), counted=counted)
        if isinstance(out, EngineFailure):
            return _failed(out)
        if isinstance(out, EngineRefusal):
            return NotLoaded("refused")  # an encrypted file met, or an I/O error: logged
        answer = decode_rebuild(out)
        if isinstance(answer, Violation) or not _refusal_holds_together(answer):
            return NotLoaded("violation")
        if answer.outcome in ("loaded", "fresh"):
            return _loaded(answer, tries)
        if answer.outcome == "paused":
            return NotLoaded("paused")  # an unfinished save: no try again, only recovery ends it (§7)
        if answer.refusal is not None:  # Beancount's own load raised, or a cache on a share: the same in every try
            return NotLoaded(answer.refusal, answer.refused, answer.line)
        hint = answer.fingerprint
    return NotLoaded("changing")


def log_result(ctx: JobContext, target: RebuildTarget, result: RebuildResult) -> None:
    """Content-free (INV-23): the job, the workspace key and counts, never a path, an account or an amount."""
    where = {"job": ctx.job_id, "workspace_key": target.workspace_key}
    if isinstance(result, Loaded):
        ctx.log(
            REBUILD_LOADED,
            entries=result.entries,
            errors=result.errors,
            tries=result.tries,
            published=result.publish,
            number=result.number,
            removed=result.removed,
            remove_failed=result.remove_failed,
            **where,
        )
    elif isinstance(result, NotLoaded):
        ctx.log(REBUILD_NOT_LOADED, why=result.why, **where)


def rebuild_work(target: RebuildTarget, clock: Clock) -> Work:
    def work(ctx: JobContext) -> WorkResult:
        result = run_rebuild(ctx, target, clock)
        log_result(ctx, target, result)
        return WorkResult(None if isinstance(result, Cancelled) else result, ran_user_code=True)

    return work


def stamp_root(fingerprint: str) -> str | None:
    """The ledger root a generation's stamp names (`ledger_set.encode`'s `root`), or None when it names none."""
    try:
        value: object = json.loads(fingerprint, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(value, dict):
        return None
    root = cast("dict[str, object]", value).get("root")
    return root if isinstance(root, str) else None


def identify(ctx: JobContext, path: str) -> FolderIdentity | EngineFailure | None:
    """The engine's identity of `path` (`identify`: its canonical path and `path_key`, engine-jobs §6.3; it reads names
    only and runs no user code); None when it was refused or not of its shape. The open's and the focus check's one
    helper (S0205 round 2, R2-4)."""
    out = ctx.call("identify", {"path": path})
    if isinstance(out, EngineFailure):
        return out
    found = None if isinstance(out, EngineRefusal) else decode_identify(out)
    return found if isinstance(found, FolderIdentity) else None


def _same_root(ctx: JobContext, a: str, b: str) -> bool | EngineFailure:
    """Whether two spellings of a ledger root are one file by the engine's identity (`path_key`, the one every
    fingerprint entry and journal match compares; engine-jobs §6.3): a folder renamed in case only on a
    case-insensitive volume (S0205 verifier Q1). A path `identify` refuses or cannot resolve is no match."""
    keys: list[str] = []
    for path in (a, b):
        found = identify(ctx, path)
        if isinstance(found, EngineFailure):
            return found
        if found is None:
            return False
        keys.append(found.key)
    return keys[0] == keys[1]


def check_work(target: RebuildTarget, clock: Clock, on_start: Callable[[], None] | None = None) -> Work:
    """The focus check's work (the module's docstring): the value is `Loaded` or `NotLoaded`; an engine that failed
    or a Cancel leave the answer to the scheduler (None). `on_start` is told when the job starts running, so a check
    asked for later never joins one that may have looked at the disk before it was asked (S0205 V1).

    The stamp is the hint, and the engine takes only a hint of the request's own root (`params.root`). The open's root
    and the stamp's may be two spellings of one file (a case-only rename on a case-insensitive volume, S0205 Q1): the
    job then rebuilds under the stamp's spelling. Two different files, or a stamp that names none, are `other_ledger`:
    nothing is rebuilt (engine-jobs §2 "Limit (no usable mirror)")."""

    def work(ctx: JobContext) -> WorkResult:
        if on_start is not None:
            on_start()
        hinted = stamp_root(target.fingerprint)
        if hinted is not None and hinted != target.root:
            same = _same_root(ctx, hinted, target.root)
            if isinstance(same, EngineFailure):
                return WorkResult(None)  # the scheduler answers the job
            hinted = hinted if same else None
        if hinted is None:
            log_result(ctx, target, NotLoaded("other_ledger"))
            return WorkResult(NotLoaded("other_ledger"), ran_user_code=False)
        result = run_rebuild(ctx, replace(target, root=hinted), clock, counted=True)
        if isinstance(result, Cancelled) or result == NotLoaded("engine_failed"):
            return WorkResult(None)  # the scheduler answers the job: `JOB_CANCELLED`, `ENGINE_STOPPED`, ...
        log_result(ctx, target, result)
        fresh = isinstance(result, Loaded) and result.publish == "fresh"  # nothing loaded: no user code ran (§5.1)
        return WorkResult(result, ran_user_code=not fresh)

    return work


type QueueRebuild = Callable[[JobContext, RebuildTarget], None]
"""Queue the background rebuild of what a job leaves stale (the module's docstring), from inside that job's work."""


def rebuild_submitter(jobs: EngineJobs, workspace: str, clock: Clock) -> QueueRebuild:
    """The one way a job queues the rebuild of its own workspace (`workspace`, the queue's key; INV-31): queued, or
    the queued one's ticket (`AlreadyQueued`), or a refusal logged and dropped (the module's docstring)."""

    def queue(ctx: JobContext, target: RebuildTarget) -> None:
        out = jobs.submit(rebuild_spec(workspace), rebuild_work(target, clock))
        if isinstance(out, Failed):
            ctx.log(REBUILD_NOT_QUEUED, job=ctx.job_id, workspace_key=target.workspace_key, code=str(out.error.code))

    return queue
