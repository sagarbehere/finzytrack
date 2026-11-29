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

`app_phase` names ADR-0019's app phases the boot reaches today: `RECOVERING`, `NO_WORKSPACE`, `APP_READY`
(`APP_CONFIG_INVALID`, `NEWER_APP_STATE` and `APP_UPGRADE_PENDING` arrive with the app-level files, M3). The boot's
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
from app.platform.errors import EngineUnavailableDetails
from app.workspaces.format.assess import FolderAssessment, WorkspaceProbe, assess_workspace, read_bounded
from app.workspaces.format.manifest import Manifest

type AppPhase = Literal["RECOVERING", "NO_WORKSPACE", "APP_READY"]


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
    with no target), `engine` the boot's engine problem (None: none)."""

    target: str | None
    workspace: TargetEnd | None
    engine: EngineUnavailableDetails | None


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


def boot_end(recovery: Outcome, target: str | None, probe: WorkspaceProbe | None) -> Ended:
    engine = engine_problem(recovery)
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
        case Ended(target=None):
            return "NO_WORKSPACE"
        case Ended():
            return "APP_READY"
