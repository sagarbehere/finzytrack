"""The boot's state and its end (ADR-0019 `assess_app`; ADR-0063 decision 2; engine-jobs §8.1 "Afterwards", §9.2;
INV-29, INV-32; S0173). Pure.

The boot is `Recovering` until its own `recover_all` job has ended (§9.2: the lock, `recover_all`, then the open of
the workspace asked for). Then `boot_end` judges, from that job's outcome and a read-only probe of the target taken
after it (so on the recovered files):

1. the engine: a recover-all that met no engine (the stop bound, a failed start or lock wait, an incompatible engine,
   the app folder gone) is the boot's `ENGINE_UNAVAILABLE` with that reason (§11's "no engine" row); a Cancel, the
   app closing or any other end is not;
2. no target: `NO_WORKSPACE`;
3. the target is blocked (`RECOVERY_BLOCKED`) when `recovery.blocking_for` says so: a run that never listed or left
   no report, a journal folder it could not list, an unreadable record, or a blocking journal of the target's own
   lineage (fail closed, §8.1). This comes before any folder problem: no workspace opens until recovery has listed,
   and Retry runs recovery again. Without a registry (BL-0337) the target has no key, so a journal is matched by
   lineage; by the owner's policy of 2026-11-29 (BL-0257) a journal blocks its own workspace and copies of its files,
   not another workspace that shares a file, so the boot passes no ledger-set keys;
4. otherwise the folder's own assessment (`app.workspaces.format.assess`).

**The app's own state** (`assess_app`, ADR-0019; S0183, BL-0341): the workspace registry the composition root loaded
(`app.workspaces.registry.WorkspaceRegistry.state`). Only a registry this app may write lets the boot go on; every
other one is an app problem, and the boot then ends in its app phase with no workspace assessed (nothing could record
an open, INV-29), keeping the engine problem it met. The holder's refusals map one to one: damaged, or a file of this
app's format holding fields it does not know, is `APP_CONFIG_INVALID`; any newer format, one this app may read
included, is `NEWER_APP_STATE` (ADR-0019 refuses newer app state and rejects a read-only mode as standard); a read the
system refused is `APP_CONFIG_UNREADABLE` (no ADR names it; a phase of its own so its next step can be true). The
boot stays `RECOVERING` until its recover-all ends either way (ADR-0063: recovery before anything else).

**The open** (S0184, BL-0154): an `Openable` target is then opened (`app.boot.opening`; the boot is `Opening`
meanwhile), and the boot ends with `WorkspaceOpened` (`READY`; no `WARMING` since S0205, ADR-0015 amendment) or
`OpenFailed` (the open's own answer, among them an open whose mirror could not be published, `NotPrepared`, the job's
failure, a folder that is, holds or is inside one of the app's own folders by its identity, or a new folder the
registry could not record), or `Blocked` when the open job's check with the key `identify` found, or the
open-workspace record, refuses it as blocked. A blocking journal is matched by the target's registry key (when the
registry knows the folder) and its lineage (step 3), and again in the open job by the key `identify` found.
**The notices** (`undone_notices`): one `msg:recovery.undone` per workspace whose save the boot's recover-all undid
(its report's `undone`), never for a journal kept, blocking or absent, on every end after recover-all (an app problem
and no target included: S0184 round 1, V1); each names the workspace by the registry row of its key, else the
target's folder when the journal is the target's, else "an unknown workspace".

`app_phase` names ADR-0019's app phases the boot reaches today: `RECOVERING`, `APP_CONFIG_INVALID`,
`NEWER_APP_STATE`, `APP_CONFIG_UNREADABLE`, `NO_WORKSPACE`, `APP_READY` (`APP_UPGRADE_PENDING` arrives with the
migration framework, M3); while the target opens the app is `APP_READY` and the workspace `OPENING`.
**Deviation from EP-17** (S0173 journal): the boot is a sequence of steps with one outcome each and no user event, so
it is these functions and tagged unions, not a transition table; the table comes with the boot's first user event
(Retry, Cancel, Open another workspace; BL-0333).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

from app.domain.errors import DomainError
from app.platform.engine import OpenDrive
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
)
from app.platform.engine_jobs.recovery import Blocking, NotRecovered, Report, blocking_for
from app.platform.engine_jobs.recovery_text import APP_FOLDER_CAUSES, undone_notice
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import (
    AppConfigInvalidDetails,
    AppConfigInvalidReason,
    AppConfigUnreadableDetails,
    EngineUnavailableDetails,
    ErrorCode,
    NewerAppStateDetails,
    error,
)
from app.workspaces.format.assess import FolderAssessment, WorkspaceProbe, assess_workspace, read_bounded
from app.workspaces.format.manifest import Manifest
from app.workspaces.format.registry import FORMAT, Registry, RegistryInvalid, RegistryNewer, Row
from app.workspaces.registry import RegistryState, RegistryUnreadable

type AppPhase = Literal[
    "RECOVERING", "APP_CONFIG_INVALID", "NEWER_APP_STATE", "APP_CONFIG_UNREADABLE", "NO_WORKSPACE", "APP_READY"
]


@dataclass(frozen=True, slots=True)
class AppConfigInvalid:
    """`APP_CONFIG_INVALID`: the registry at `path` is damaged, or holds fields this app does not know."""

    path: str
    reason: AppConfigInvalidReason
    field: str | None


@dataclass(frozen=True, slots=True)
class NewerAppState:
    """`NEWER_APP_STATE`: the registry at `path` was written by a newer app (INV-17)."""

    path: str
    format: int
    min_reader: int


@dataclass(frozen=True, slots=True)
class AppConfigUnreadable:
    """`APP_CONFIG_UNREADABLE`: the system refused to read the registry at `path` (`errno`, when it gave one)."""

    path: str
    errno: int | None


type AppProblem = AppConfigInvalid | NewerAppState | AppConfigUnreadable


def assess_app(registry: RegistryState, path: str) -> AppProblem | None:
    """The app's problem with its workspace registry at `path`, or None when this app may write it (an absent file
    is the empty registry). The same cases as the holder's refusals (`WorkspaceRegistry._writable`)."""
    match registry:
        case Registry() as held if held.writable:
            return None
        case Registry(format=fmt, min_reader=min_reader) if fmt == FORMAT and min_reader == FORMAT:
            return AppConfigInvalid(path, "unknown_fields", None)
        case Registry(format=fmt, min_reader=min_reader) | RegistryNewer(format=fmt, min_reader=min_reader):
            return NewerAppState(path, fmt, min_reader)
        case RegistryInvalid(field=field, reason=reason):
            return AppConfigInvalid(path, reason, field)
        case RegistryUnreadable(errno=number):
            return AppConfigUnreadable(path, number)


def app_problem_error(problem: AppProblem) -> DomainError:
    """The app's problem as the error a user-initiated open is refused with (S0183's verifier; INV-12, INV-29; the
    switch's route, S0188): the same code and details `GET /api/boot` shows."""
    match problem:
        case AppConfigInvalid(path=path, reason=reason, field=field):
            return error(ErrorCode.APP_CONFIG_INVALID, AppConfigInvalidDetails(reason, path, field))
        case NewerAppState(path=path, format=fmt, min_reader=min_reader):
            return error(ErrorCode.NEWER_APP_STATE, NewerAppStateDetails(fmt, min_reader, path))
        case AppConfigUnreadable(path=path, errno=number):
            return error(ErrorCode.APP_CONFIG_UNREADABLE, AppConfigUnreadableDetails(path, number))


@dataclass(frozen=True, slots=True)
class Recovering:
    """The boot's own recover-all is queued or running."""


@dataclass(frozen=True, slots=True)
class Blocked:
    """`RECOVERY_BLOCKED`: the first thing that blocks the target's open."""

    cause: Blocking | NotRecovered


@dataclass(frozen=True, slots=True)
class WorkspaceOpened:
    """The target is open and served (S0184; always READY since S0205): `key` its registry key, `recorded` whether
    "last opened" was written (False: the registry could not write it, and the key was already known); `drives` the
    kinds of drive without the swap its ledger's folders are on (S0212, BL-0166: the open's notice)."""

    key: str
    recorded: bool
    drives: tuple[OpenDrive, ...] = ()


@dataclass(frozen=True, slots=True)
class NotRecorded:
    """The open reached `Opened`, but the registry could not add the new folder (`reason`: its refusal, or
    `write_failed` with the system's `errno`): the open-workspace record closed it again, so nothing serves a key the
    registry does not know (INV-28)."""

    reason: str
    errno: int | None


type OpenFailure = (
    NotOpened
    | NotPrepared
    | EncryptedFile
    | NotLoadable
    | CacheOnShare
    | CloudOnly
    | HoldsAppFolder
    | Failed
    | NotRecorded
)


@dataclass(frozen=True, slots=True)
class OpenFailed:
    """The target was assessed openable, but did not open: the open's answer, the job's failure, `HoldsAppFolder`
    (refused before the open, S0184 round 1) or `NotRecorded`."""

    cause: OpenFailure


type TargetEnd = FolderAssessment | Blocked | WorkspaceOpened | OpenFailed


@dataclass(frozen=True, slots=True)
class Ended:
    """The boot has ended: `target` the folder it was asked to open (None: none), `workspace` its assessment or its
    open's end (None with no target, or with an app problem), `engine` the boot's engine problem (None: none), `app`
    the app's own problem (None: none; S0183), `notices` the undone notices (S0184), `key` the target's registry key
    when the registry knows its folder (S0191 round 1: a blocked screen's offers are bound to it)."""

    target: str | None
    workspace: TargetEnd | None
    engine: EngineUnavailableDetails | None
    app: AppProblem | None = None
    notices: tuple[str, ...] = ()
    key: str | None = None


@dataclass(frozen=True, slots=True)
class Opening:
    """The target was assessed openable and its open job is queued or running (S0184)."""

    target: str
    notices: tuple[str, ...] = ()


type BootState = Recovering | Opening | Ended


def _no_engine_reason(why: str) -> Literal["stopped_often", "cannot_start", "incompatible"] | None:
    """A listing that never ran, by the failure kind it met (`recovery.Report.why_not_listed`), as §11's reason."""
    match why:
        case "unavailable":
            return "stopped_often"  # the restart bound (failure-modes E1)
        case "start_failed":
            return "cannot_start"  # the engine did not start or finish its handshake (E6)
        case "incompatible":
            return "incompatible"  # another protocol: a damaged install (E6)
        case _:
            return None


def engine_problem(recovery: Outcome) -> EngineUnavailableDetails | None:
    match recovery:
        case Failed(error=err):
            details = err.details
            if isinstance(details, EngineUnavailableDetails) and details.reason != "closing":
                return details
            return None
        case Done(value=Report(listed=False, why_not_listed=why)) if why is not None:
            if why in APP_FOLDER_CAUSES:
                return EngineUnavailableDetails("app_folder_missing")
            reason = _no_engine_reason(why)
            return EngineUnavailableDetails(reason) if reason is not None else None
        case Done():
            return None


def target_lineage(probe: WorkspaceProbe) -> str | None:
    """The lineage id of the target's manifest, when the probe read one."""
    return _lineage(probe)


def _lineage(probe: WorkspaceProbe) -> str | None:
    if probe.manifest_bytes is None:
        return None
    read = read_bounded(probe.manifest_bytes)
    return read.lineage_id if isinstance(read, Manifest) else None


def boot_end(
    recovery: Outcome,
    target: str | None,
    probe: WorkspaceProbe | None,
    app: AppProblem | None = None,
    key: str | None = None,
) -> Ended:
    """The boot's judgement before any open: `key` is the target's registry key when the registry knows its folder."""
    engine = engine_problem(recovery)
    if app is not None:  # no workspace opens while the app's registry is refused: the target is not assessed
        return Ended(target, None, engine, app)
    if target is None or probe is None:
        return Ended(None, None, engine)
    report = recovery.value if isinstance(recovery, Done) and isinstance(recovery.value, Report) else None
    if report is None and isinstance(recovery, Failed):
        blockers = blocking_for(recovery.error, workspace_key=None, lineage=None, ledger_keys=())
    else:  # the save's own workspace by key and lineage, not a sharer (INV-32, BL-0257): no ledger-set keys
        blockers = blocking_for(report, workspace_key=key, lineage=_lineage(probe), ledger_keys=())
    if blockers:
        return Ended(target, Blocked(blockers[0]), engine, key=key)
    return Ended(target, assess_workspace(target, probe), engine, key=key)


def display_name(row: Row) -> str:
    """A workspace's name for the user: its own name, else its folder's last part."""
    return row.name or PurePath(row.folder).name or row.folder


UNKNOWN_WORKSPACE = "an unknown workspace"
"""A journal's workspace that neither the registry nor the boot's target names (`app.boot.text.UNKNOWN_WORKSPACE`'s
words; held equal by a test)."""


def undone_notices(
    recovery: Outcome,
    rows: tuple[Row, ...],
    target: str | None,
    target_key: str | None,
    target_lineage: str | None,
) -> tuple[str, ...]:
    """`msg:recovery.undone` once per workspace whose save the recover-all undid (§8.1 "Afterwards"), in the report's
    order: only the report's `undone` journals (never one kept, blocking, or of a run with no report).

    One notice per workspace (its journal's key, else its lineage), even when two workspaces show the same name
    (round 1, V2). The name: the registry row of the journal's key; else the target's folder when the journal is the
    target's (its key; or, for a target the registry does not know, its lineage); else "an unknown workspace". Never a
    row found by lineage alone: copies share a lineage, so a forgotten workspace's journal would name a copy whose save
    was not undone (round 1, RT-F3). Limit: a target the registry does not know (only `--workspace`: the harness and
    development) is named for a journal of its lineage, a copy's included."""
    if not (isinstance(recovery, Done) and isinstance(recovery.value, Report)):
        return ()
    seen: set[tuple[str, str | None]] = set()
    names: list[str] = []
    for j in recovery.value.undone:
        workspace = ("key", j.workspace_key) if j.workspace_key is not None else ("lineage", j.lineage)
        if workspace in seen:
            continue
        seen.add(workspace)
        row = next((r for r in rows if j.workspace_key is not None and r.key == j.workspace_key), None)
        if row is not None:
            name = display_name(row)
        elif target is not None and (
            (target_key is not None and j.workspace_key == target_key)
            or (target_key is None and target_lineage is not None and j.lineage == target_lineage)
        ):
            name = PurePath(target).name or target
        else:
            name = UNKNOWN_WORKSPACE
        names.append(undone_notice(name))
    return tuple(names)


def app_phase(state: BootState) -> AppPhase:
    match state:
        case Recovering():
            return "RECOVERING"
        case Opening():
            return "APP_READY"
        case Ended(app=AppConfigInvalid()):
            return "APP_CONFIG_INVALID"
        case Ended(app=NewerAppState()):
            return "NEWER_APP_STATE"
        case Ended(app=AppConfigUnreadable()):
            return "APP_CONFIG_UNREADABLE"
        case Ended(target=None):
            return "NO_WORKSPACE"
        case Ended():
            return "APP_READY"
