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

`app_phase` names ADR-0019's app phases the boot reaches today: `RECOVERING`, `APP_CONFIG_INVALID`,
`NEWER_APP_STATE`, `APP_CONFIG_UNREADABLE`, `NO_WORKSPACE`, `APP_READY` (`APP_UPGRADE_PENDING` arrives with the
migration framework, M3). The boot's
own open of an `Openable` target (the open job, the registry's "last opened", `WARMING`) is BL-0154's: the boot ends
at the assessment for now. **Deviation from EP-17** (S0173 journal): the boot is one event with two outcomes, so it is
this function and a tagged union, not a transition table; the table comes with the boot's second event (Retry, Cancel,
the open's end; BL-0154).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.platform.engine_jobs.recovery import Blocking, NotRecovered, Report, blocking_for
from app.platform.engine_jobs.recovery_text import APP_FOLDER_CAUSES
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import AppConfigInvalidReason, EngineUnavailableDetails
from app.workspaces.format.assess import FolderAssessment, WorkspaceProbe, assess_workspace, read_bounded
from app.workspaces.format.manifest import Manifest
from app.workspaces.format.registry import FORMAT, Registry, RegistryInvalid, RegistryNewer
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


@dataclass(frozen=True, slots=True)
class Recovering:
    """The boot's own recover-all is queued or running."""


@dataclass(frozen=True, slots=True)
class Blocked:
    """`RECOVERY_BLOCKED`: the first thing that blocks the target's open."""

    cause: Blocking | NotRecovered


type TargetEnd = FolderAssessment | Blocked


@dataclass(frozen=True, slots=True)
class Ended:
    """The boot has ended: `target` the folder it was asked to open (None: none), `workspace` its assessment (None
    with no target, or with an app problem), `engine` the boot's engine problem (None: none), `app` the app's own
    problem (None: none; S0183)."""

    target: str | None
    workspace: TargetEnd | None
    engine: EngineUnavailableDetails | None
    app: AppProblem | None = None


type BootState = Recovering | Ended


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


def _lineage(probe: WorkspaceProbe) -> str | None:
    if probe.manifest_bytes is None:
        return None
    read = read_bounded(probe.manifest_bytes)
    return read.lineage_id if isinstance(read, Manifest) else None


def boot_end(
    recovery: Outcome, target: str | None, probe: WorkspaceProbe | None, app: AppProblem | None = None
) -> Ended:
    engine = engine_problem(recovery)
    if app is not None:  # no workspace opens while the app's registry is refused: the target is not assessed
        return Ended(target, None, engine, app)
    if target is None or probe is None:
        return Ended(None, None, engine)
    report = recovery.value if isinstance(recovery, Done) and isinstance(recovery.value, Report) else None
    if report is None and isinstance(recovery, Failed):
        blockers = blocking_for(recovery.error, workspace_key=None, lineage=None, ledger_keys=())
    else:
        # TODO(BL-0337): the registry key (the owner's policy of 2026-11-29 needs no ledger-set keys here, BL-0257)
        blockers = blocking_for(report, workspace_key=None, lineage=_lineage(probe), ledger_keys=())
    if blockers:
        return Ended(target, Blocked(blockers[0]), engine)
    return Ended(target, assess_workspace(target, probe), engine)


def app_phase(state: BootState) -> AppPhase:
    match state:
        case Recovering():
            return "RECOVERING"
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
