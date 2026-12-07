"""The open job, the sidecar's side (S0088; `design/specs/engine-jobs.md` §2's `open`, §4, §5.1, §5.3, §7, §11;
ADR-0059; BL-0152).

When a workspace opens (the switch, the boot and Reopen: BL-0154, M2), the open job publishes its mirror before any
save is offered: the save's gate refuses `mirror_stale` while no fresh generation is published
(`design/specs/mirror/publish.md` §7), which is the case on a fresh install, after the OS purged the cache, and after
an outside edit. `submit_open` queues it as the switch's own job (waited-for); its value is:

- **`Opened`**: the engine loaded the ledger and published its generation (`published`), or found the published one
  fresh (`fresh`): saves can pass the gate (publish.md §7). `drives` (S0212, BL-0166): the kinds of drive without the
  swap the ledger's folders are on, as the last try's answer told them, for the open's notice (§11); never logged.
- **`NotPrepared(why)`** (S0205; owner, 2026-12-01: "W1: refuse the open (Recommended)"; ADR-0015 amendment): the
  load's build could not be put in place (`inexact`: a sum the mirror would have to round; `replaced`: the entry at
  the new generation's name was not the file the build made; `incomplete`: a build that left a table out, none since
  S0086). The open is refused with its reason, never recorded `WARMING`; no try again: the same ledger builds the same
  way, and a racing program in the app's cache is refused first (IMP-0075).
- **`NotOpened(error)`**: `LEDGER_CHANGING` after `MAX_TRIES` tries in a row each found the ledger moved (§7, Try
  again); `WRITES_PAUSED {unfinished_save}` when this workspace has an `.open` journal (no try again: only recovery
  ends it, and recovery runs before any open, INV-32, so meeting one here is a race with another program or a bug);
  `INTERNAL` for an engine refusal or an answer that does not hold together.
- **`EncryptedFile(path)`**: the ledger includes an encrypted file, which v0.4.0 never reads (ADR-0059); the open's
  screen names it (BL-0154).
- **`NotLoadable(why, path, line)`**: Beancount's own load raised on the ledger (S0098, BL-0123): `number_failed`,
  its arithmetic failed on the transaction `line` names (a filled-in amount it cannot quantize, a total cost or a
  per-unit price left blank for a quantity of 0; S0210), or
  `beancount_failed` (a plugin's entry its checks cannot read, a plugin that fails while imported). bean-check fails on
  the same ledger. `path` and `line` (when known) name the place; the open's screen names them (BL-0154). No try
  again: the same ledger fails the same way.
- **`CacheOnShare(folder)`** (S0134, BL-0298; owner, 2026-11-19: "Ok. Option 1 for Bl-0298."): the app's cache folder
  for the mirror is on a network share, which the engine refuses before any effect (`design/specs/mirror/publish.md`
  §2); `folder` names the first folder of its path there, for the open's screen (`msg:open.cache_on_share`,
  `app.platform.engine_jobs.text.cache_on_share_text`; BL-0154). No try again: the same folder refuses the same way.

An engine death ends the job as any waited-for read's (§5.3: `ENGINE_STOPPED` with Try again, from the scheduler;
each try is counted, since a user waits for it); a Cancel ends it with nothing to undo (§4). Each try after the first
runs in a fresh engine (the last one ran user code, §5.1). The open writes only the workspace's mirror folder in the
app's cache (owner, 2026-11-08, "Only its own mirror"). The request carries the civil date and the instant from the
sidecar's clock (the engine reads none, INV-07) and the floor for the generation number: the user container's
highest number published or served this session for the workspace's key (`app.workspaces.containers.GenerationFloors`,
S0204, BL-0126; the open of a folder asks `floor_for` with the key it chose). The
result is logged, counts only (INV-23): never the encrypted file's path.

**The open of a folder** (S0184; `folder_open_work`, the boot's): the registry key is chosen from the folder's own
identity, which only the engine resolves (engine-jobs §6.3: `path_key` is "the identity of every fingerprint entry,
journal match and registry deduplication"; ADR-0017: one row per folder). The job's first call, `identify`, gives the
folder's canonical path and `path_key` (it reads names, writes nothing and runs no user code, so the open's first try
runs in the same engine); the caller's `key_for` gives the key for that `path_key` (the folder's row's, or a new key);
then the open's tries run with that key on the ledger root below the canonical folder. Its value is `FolderOpen`: the
open's value with the identity and the key, so the caller records the row with the very key the mirror and the journal
look-up used. An identify refused or not of its shape is `NotOpened(INTERNAL)` with no identity (logged
`unidentified`); an engine failure ends the job as for any read.

Before the open's first try (S0184 round 1), still writing nothing: the app's own folders (app-local-data, app-cache)
are identified too, and a folder that is one of them, is inside one or holds one is `HoldsAppFolder` (logged
`app_folder`; S0173 F4, S0176 BL-0330, by identity, so another spelling of the folder is caught, RT-F6); then the
caller's `vet` runs with the key (the boot's: a journal of that key or lineage that recover-all left blocking, which
the boot could not match before it knew the key for another spelling, RT-F2), and a refusal is `Vetoed` (logged
`blocked`). Neither runs the engine's `open`.

**Settling the trail** (S0259, BL-0423; owner, 2026-12-07: "Journal entry (Recommended)"): once the open's key is
known and passed `vet`, and before the engine's `open`, the caller's `settle` runs with the job's context and the key
(`app.workspaces.settling.TrailSettler`: the changes a crash left without an outcome are asked of their save's
journal entry, `save_outcome`, a call that runs no user code, so the open's first try still runs in a clean engine).
The open job runs after recover-all (INV-32) and before any job of the workspace, so no save races it. `settle` never
raises and refuses nothing itself; it runs once, before the first try. An engine failure while it asks loses the
job's engine, so that open ends with it (`ENGINE_STOPPED`, Try again, §5.3); the settler then skips that workspace
for the session (S0259 round 1, F1).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from app.domain.dates import civil_date
from app.domain.errors import DomainError
from app.platform.clock import Clock
from app.platform.engine import EngineFailure, EngineRefusal, FolderIdentity, LoadRefusal, OpenAnswer, OpenDrive
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.rebuild import identify, names_its_generation
from app.platform.engine_jobs.recovery import Blocking, NotRecovered
from app.platform.engine_jobs.scheduler import EngineJobs, Failed, JobContext, JobTicket, Work, WorkResult
from app.platform.engine_protocol import Violation, decode_open
from app.platform.errors import ErrorCode, WritesPausedDetails, error
from app.platform.observability.events import OPEN_LOADED, OPEN_NOT_LOADED

MAX_TRIES: Final = 3
"""§7: a moved fingerprint runs the job again, at most 3 times in a row."""
type Ready = Literal["published", "fresh"]
type NotPublished = Literal["inexact", "replaced", "incomplete"]


@dataclass(frozen=True, slots=True)
class OpenTarget:
    """The workspace to open: its registry key, the ledger's root, its lineage id and the app's machine-local folder
    (the engine looks for an `.open` journal under it; it publishes under the app cache folder it was started with),
    and the floor for the generation number (publish.md §3)."""

    workspace_key: str
    root: str
    lineage: str
    app_local_data: Path
    floor: int = 0


@dataclass(frozen=True, slots=True)
class Opened:
    """Beancount's own result for the disk (its counts; 0 when `fresh`), the tries it took, and what became of the
    mirror (`publish`: published, or found fresh); `number` and `ledger_version` name the current generation; `drives`
    the kinds of drive without the swap the ledger's folders are on (S0212; the notice, `save_text.drive_notices`)."""

    entries: int
    errors: int
    tries: int
    publish: Ready
    number: int | None = None
    ledger_version: str | None = None
    removed: int = 0
    remove_failed: int = 0
    drives: tuple[OpenDrive, ...] = ()


@dataclass(frozen=True, slots=True)
class NotPrepared:
    """The load's build could not be put in place (the module's docstring): the open is refused with its reason."""

    why: NotPublished


@dataclass(frozen=True, slots=True)
class NotOpened:
    """The open did not reach a result: a registry error with its own words (§11)."""

    error: DomainError


@dataclass(frozen=True, slots=True)
class EncryptedFile:
    """The ledger includes an encrypted file, never read (ADR-0059): `path` names it for the open's screen."""

    path: str


@dataclass(frozen=True, slots=True)
class NotLoadable:
    """Beancount's own load raised on the ledger (S0098): why, and the file and line (when known) for the open's
    screen."""

    why: LoadRefusal
    path: str
    line: int | None


@dataclass(frozen=True, slots=True)
class CacheOnShare:
    """The app's cache folder for the mirror is on a network share, refused before any effect (S0134): `folder`
    names the first folder of its path there, for the open's screen (never logged, INV-23)."""

    folder: str


@dataclass(frozen=True, slots=True)
class CloudOnly:
    """A ledger file is only in the cloud (OneDrive or another sync app) and Windows could not download it, nothing
    loaded (S0149, BL-0283): `path` names it, for the open's screen (`text.cloud_unavailable_text`; never logged,
    INV-23)."""

    path: str


type OpenValue = Opened | NotPrepared | NotOpened | EncryptedFile | NotLoadable | CacheOnShare | CloudOnly


@dataclass(frozen=True, slots=True)
class HoldsAppFolder:
    """The folder to open is one of the app's own folders (app-local-data, app-cache), is inside one or holds one, by
    its identity (`path_key`), refused before the engine's `open` (S0173 F4, S0176 BL-0330; S0184 round 1, RT-F6):
    `folder` its canonical path, for the open's screen (never logged, INV-23)."""

    folder: str


@dataclass(frozen=True, slots=True)
class Vetoed:
    """The caller's check with the key `identify` found refused the open before the engine's `open` (S0184 round 1,
    RT-F2): `cause` the journal that blocks it, or why the recovery could not tell (INV-32)."""

    cause: Blocking | NotRecovered


type Vet = Callable[[str], Blocking | NotRecovered | None]
"""The caller's check before the engine's `open`, with the registry key the open would run with."""
type Settle = Callable[[JobContext, str], None]
"""The caller's settling of the workspace's trail before the engine's `open` (the module's docstring), with the key."""
type NotLoadedWhy = Literal[
    "changing",
    "paused",
    "encrypted",
    "refused",
    "violation",
    "number_failed",
    "beancount_failed",
    "cache_on_share",
    "cloud_unavailable",
    "unidentified",
    "app_folder",
    "blocked",
    "inexact",
    "replaced",
    "incomplete",
]


def open_spec(workspace: str) -> JobSpec:
    """The switch's, the boot's or a Reopen's own `open` (§2, §3): waited-for, unconfirmed (it writes no ledger)."""
    return JobSpec(kind="open", workspace=workspace, waited_for=True, confirmed=False, owner="switch")


def params_of(target: OpenTarget, clock: Clock) -> dict[str, object]:
    """The `open` request: the civil date where the app runs (INV-07) and the instant, from the sidecar's clock."""
    now = clock.now()
    return {
        "root": target.root,
        "app_local_data": str(target.app_local_data),
        "workspace_key": target.workspace_key,
        "lineage": target.lineage,
        "floor": target.floor,
        "today": civil_date(now).isoformat(),
        "built_at": now.isoformat(),
    }


def _holds_together(a: OpenAnswer) -> bool:
    """A loaded answer says what became of its build (never `fresh`); a fresh one says `fresh`; a published or fresh
    generation is named by its number and `ledger_version` (`names_its_generation`); only a refusal, and every
    refusal, names its file and why; only a refusal of the ledger by Beancount names a line; only a loaded or fresh
    answer tells kinds of drive (S0212)."""
    refused = a.outcome == "refused"
    if a.drives and a.outcome not in ("loaded", "fresh"):
        return False
    if refused != (a.refused is not None) or refused != (a.refusal is not None):
        return False
    if a.line is not None and a.refusal not in ("number_failed", "beancount_failed"):
        return False
    if not names_its_generation(a.publish, a.number, a.ledger_version):
        return False
    if a.outcome == "loaded":
        return a.publish is not None and a.publish != "fresh"
    if a.outcome == "fresh":
        return a.publish == "fresh"
    return a.publish is None


def _not_opened(code: ErrorCode, details: object | None = None) -> NotOpened:
    return NotOpened(error(code, details))


def run_open(ctx: JobContext, target: OpenTarget, clock: Clock) -> tuple[OpenValue, NotLoadedWhy | None] | None:
    """The module's docstring: at most `MAX_TRIES` tries, each in a fresh engine after the first. None when an engine
    failed or the job was cancelled (the scheduler answers the job then); else the value and, when it is not
    `Opened`, why (for the log)."""
    for tries in range(1, MAX_TRIES + 1):
        if tries > 1 and ctx.fresh_engine() is not None:
            return None  # the last try ran user code (§5.1); no engine came, or the job was cancelled
        out = ctx.call("open", params_of(target, clock))
        if isinstance(out, EngineFailure):
            return None
        if isinstance(out, EngineRefusal):
            return _not_opened(ErrorCode.INTERNAL), "refused"
        a = decode_open(out)
        if isinstance(a, Violation) or not _holds_together(a):
            return _not_opened(ErrorCode.INTERNAL), "violation"
        match a.outcome:
            case "loaded" | "fresh":
                match a.publish:
                    case "published" | "fresh" as ready:
                        opened = Opened(
                            a.entries,
                            a.errors,
                            tries,
                            ready,
                            a.number,
                            a.ledger_version,
                            a.removed,
                            a.remove_failed,
                            a.drives,
                        )
                        return opened, None
                    case "inexact" | "replaced" | "incomplete" as why:  # S0205 (W1): refused, never WARMING
                        return NotPrepared(why), why
                    case None:  # pragma: no cover (`_holds_together`: a loaded or fresh answer says what became of it)
                        return _not_opened(ErrorCode.INTERNAL), "violation"
            case "paused":
                return _not_opened(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None)), "paused"
            case "refused":
                assert a.refused is not None  # noqa: S101 (`_holds_together`)
                if a.refusal == "number_failed" or a.refusal == "beancount_failed":
                    return NotLoadable(a.refusal, a.refused, a.line), a.refusal
                if a.refusal == "cache_on_share":
                    return CacheOnShare(a.refused), "cache_on_share"
                if a.refusal == "cloud_unavailable":  # S0149 (BL-0283): the same in every try until it can download
                    return CloudOnly(a.refused), "cloud_unavailable"
                return EncryptedFile(a.refused), "encrypted"
            case "moved":
                continue
    return _not_opened(ErrorCode.LEDGER_CHANGING), "changing"


def log_result(ctx: JobContext, target: OpenTarget, value: OpenValue, why: NotLoadedWhy | None) -> None:
    """Content-free (INV-23): the job, the workspace key and counts, never a path, an account or an amount."""
    where = {"job": ctx.job_id, "workspace_key": target.workspace_key}
    if isinstance(value, Opened):
        ctx.log(
            OPEN_LOADED,
            entries=value.entries,
            errors=value.errors,
            tries=value.tries,
            published=value.publish,
            number=value.number,
            removed=value.removed,
            remove_failed=value.remove_failed,
            **where,
        )
    elif why is not None:
        ctx.log(OPEN_NOT_LOADED, why=why, **where)


def open_work(target: OpenTarget, clock: Clock, settle: Settle | None = None) -> Work:
    def work(ctx: JobContext) -> WorkResult:
        if settle is not None:
            settle(ctx, target.workspace_key)
        out = run_open(ctx, target, clock)
        if out is None:
            return WorkResult(None)
        value, why = out
        log_result(ctx, target, value, why)
        return WorkResult(value, ran_user_code=True)

    return work


def submit_open(
    jobs: EngineJobs, workspace: str, target: OpenTarget, *, clock: Clock, settle: Settle | None = None
) -> JobTicket | Failed:
    """Queue the open of `workspace`: the switch's, the boot's or a Reopen's own job, which may name a workspace that is
    not open yet and starts only inside their window (§3: `EngineJobs.exclusive_began`, which the switch and the boot
    open, BL-0154)."""
    return jobs.submit(open_spec(workspace), open_work(target, clock, settle))


@dataclass(frozen=True, slots=True)
class FolderTarget:
    """A workspace folder to open (S0184): its path as the caller found it (the registry row's folder, or the one
    asked for), the ledger root the manifest names inside it (`/`-separated, relative), the manifest's lineage id and
    the app's machine-local and cache folders. The generation floor is asked for the key the job chooses
    (`FloorFor`)."""

    folder: str
    root: str
    lineage: str
    app_local_data: Path
    app_cache: Path


@dataclass(frozen=True, slots=True)
class FolderOpen:
    """The open of a folder's value: the open's own (`value`), or a refusal before it (`HoldsAppFolder`, `Vetoed`);
    the folder's identity (None when `identify` failed: then `value` is `NotOpened`) and the registry key the open ran
    with (None then too, and for `HoldsAppFolder`); `root`, the ledger root the open loaded (S0205: the record tells it
    to the workspace container, whose focus check rebuilds exactly that root; None when no open ran)."""

    value: OpenValue | HoldsAppFolder | Vetoed
    identity: FolderIdentity | None
    key: str | None
    root: str | None = None


type KeyFor = Callable[[str], str]
"""The registry key for a folder's `path_key`: its row's, or a new one (`WorkspaceRegistry.key_for`)."""
type FloorFor = Callable[[str], int]
"""The generation floor for a registry key (`app.workspaces.containers.GenerationFloors.floor`; publish.md §3)."""


def _root_below(canonical: str, root: str) -> str:
    """The ledger root, joined to the canonical folder as this system joins a path."""
    return str(Path(canonical).joinpath(*root.split("/")))


def _within(inner: str, outer: str) -> bool:
    """Whether the `path_key` `inner` is `outer` or below it, by whole parts (the keys are folded already, so this
    compares identities, not spellings)."""
    try:
        return os.path.commonpath([inner, outer]) == outer
    except ValueError:  # Windows: two drives
        return False


def run_folder_open(
    ctx: JobContext,
    target: FolderTarget,
    key_for: KeyFor,
    clock: Clock,
    vet: Vet | None = None,
    floor_for: FloorFor | None = None,
    settle: Settle | None = None,
) -> FolderOpen | None:
    """The module's "open of a folder": `identify`, the app's folders apart, the key, `vet`, `settle`, then
    `run_open`. None when an engine failed or the job was cancelled (the scheduler answers the job then)."""
    identity = identify(ctx, target.folder)
    if isinstance(identity, EngineFailure):
        return None
    if identity is None:
        ctx.log(OPEN_NOT_LOADED, why="unidentified", job=ctx.job_id)
        return FolderOpen(_not_opened(ErrorCode.INTERNAL), None, None)
    for own in (target.app_local_data, target.app_cache):
        theirs = identify(ctx, str(own))
        if isinstance(theirs, EngineFailure):
            return None
        if theirs is None:
            ctx.log(OPEN_NOT_LOADED, why="unidentified", job=ctx.job_id)
            return FolderOpen(_not_opened(ErrorCode.INTERNAL), None, None)
        if _within(theirs.key, identity.key) or _within(identity.key, theirs.key):
            ctx.log(OPEN_NOT_LOADED, why="app_folder", job=ctx.job_id)
            return FolderOpen(HoldsAppFolder(identity.canonical), identity, None)
    key = key_for(identity.key)
    blocker = None if vet is None else vet(key)
    if blocker is not None:
        ctx.log(OPEN_NOT_LOADED, why="blocked", job=ctx.job_id, workspace_key=key)
        return FolderOpen(Vetoed(blocker), identity, key)
    if settle is not None:
        settle(ctx, key)
    floor = 0 if floor_for is None else floor_for(key)
    root = _root_below(identity.canonical, target.root)
    open_target = OpenTarget(key, root, target.lineage, target.app_local_data, floor=floor)
    opened = run_open(ctx, open_target, clock)
    if opened is None:
        return None
    value, why = opened
    log_result(ctx, open_target, value, why)
    return FolderOpen(value, identity, key, root)


def folder_open_work(
    target: FolderTarget,
    key_for: KeyFor,
    clock: Clock,
    vet: Vet | None = None,
    floor_for: FloorFor | None = None,
    settle: Settle | None = None,
) -> Work:
    def work(ctx: JobContext) -> WorkResult:
        out = run_folder_open(ctx, target, key_for, clock, vet, floor_for, settle)
        ran = out is not None and out.key is not None and not isinstance(out.value, Vetoed)  # the open itself ran
        return WorkResult(out, ran_user_code=ran)

    return work


def submit_folder_open(
    jobs: EngineJobs,
    target: FolderTarget,
    key_for: KeyFor,
    *,
    clock: Clock,
    vet: Vet | None = None,
    floor_for: FloorFor | None = None,
    settle: Settle | None = None,
) -> JobTicket | Failed:
    """Queue the open of a folder: the boot's own job (owner `switch`, no workspace yet: its key is chosen inside the
    job), which starts only inside the boot's window (§3). `floor_for` None sends the floor 0 (tests); `settle` None
    settles nothing (tests)."""
    spec = JobSpec(kind="open", workspace=None, waited_for=True, confirmed=False, owner="switch")
    return jobs.submit(spec, folder_open_work(target, key_for, clock, vet, floor_for, settle))
