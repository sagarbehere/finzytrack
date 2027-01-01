"""The event registry: every event the main sidecar logs, declared once (ARCHITECTURE.md §6A.3; EP-05, EP-15, EP-26).

An event declares its name, its level class (§6A.5), its feature, its source and its typed fields. A field's kind
says how its value may be written:

- the safe kinds `id`, `count`, `duration_ms`, `bytes`, `enum`, `safe_text` and `name` are written as themselves, but
  only when the value fits the kind (`app.platform.observability.redaction`); `enum` and `safe_text` list their values
  (`safe_text`: developer-written constants only); `name` is an outcome name another process sends (S0192: lower-case
  letters in words joined by `_`, so never a path, a file name, an amount, a hash value or an account);
- `debug_detail` is written only in debug mode, and redacted by its value's type otherwise.

A value that is not a declared field is never written. The registry is checked by `registry_problems` (EP-26's
event-registry schema test). `code` (a registry error code) joins the kinds with the error registry (BL-0093).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Protocol, get_args

type Level = Literal["debug", "info", "warning", "error"]
type Source = Literal["backend", "engine", "ui", "shell"]

COMMON = (
    "ts",
    "level",
    "event",
    "session_id",
    "correlation_id",
    "ws",
    "source",
    "feature",
    "app_version",
    "debug",
    "undeclared_fields",
)
"""§6A.1's fields of every line, in their order; an event's own fields follow, and none may share these names."""

EVENT_NAME = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
FIELD_NAME = re.compile(r"[a-z][a-z0-9_]*")
FEATURE_NAME = re.compile(r"[a-z][a-z0-9_]*")


class Kind(StrEnum):
    ID = "id"
    COUNT = "count"
    DURATION_MS = "duration_ms"
    BYTES = "bytes"
    ENUM = "enum"
    SAFE_TEXT = "safe_text"
    NAME = "name"
    DEBUG_DETAIL = "debug_detail"


CLOSED_KINDS = frozenset({Kind.ENUM, Kind.SAFE_TEXT})


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    kind: Kind
    values: frozenset[str] = field(default=frozenset())


@dataclass(frozen=True, slots=True)
class Event:
    name: str
    level: Level
    feature: str
    fields: tuple[Field, ...]
    source: Source = "backend"


class EventSink(Protocol):
    """Writes one registered event with its own fields (the log, or a test's recorder)."""

    def __call__(self, event: Event, /, **fields: object) -> None: ...


# -- The ledger engine's lifecycle (S0038; logged by its supervision table since S0040; ARCHITECTURE.md §2.0, §7) ---

ENGINE_READY = Event(
    "engine.ready",
    "info",
    "platform",
    (
        Field("pid", Kind.ID),
        Field("protocol", Kind.ID),
        Field("engine_version", Kind.ID),
        Field("beancount_version", Kind.ID),
    ),
)
ENGINE_START_FAILED = Event(
    "engine.start_failed",
    "error",
    "platform",
    (
        Field(
            "kind",
            Kind.ENUM,  # `app.platform.engine.FailureKind`, held equal by a test
            frozenset(
                {
                    "crashed",
                    "cancelled",
                    "protocol_violation",
                    "incompatible",
                    "start_failed",
                    "unavailable",
                    "closed",
                    "too_large",
                    "app_folder_missing",
                }
            ),
        ),
        Field("detail", Kind.DEBUG_DETAIL),  # free text: an OS error, the engine's refusal
    ),
)
ENGINE_STOPPED = Event(
    "engine.stopped",
    "warning",  # a degraded dependency (§6A.5): the next request restarts it
    "platform",
    (
        # The ways a running engine stops (`app.platform.engine_supervision`, S0040); a failed start is
        # `engine.start_failed`.
        Field("kind", Kind.ENUM, frozenset({"crashed", "protocol_violation"})),
        Field("detail", Kind.DEBUG_DETAIL),  # free text: how the output ended, a decoder's complaint
        # BL-0094 (failure-modes E4): how an engine that ended by itself ended, when it was read; counts, so they are
        # written in every mode (signal 9: often the system, for lack of memory)
        Field("exit_code", Kind.COUNT),
        Field("signal", Kind.COUNT),
    ),
)
ENGINE_UNAVAILABLE = Event(
    "engine.unavailable",
    "error",  # the engine of every write and BQL query is down until the restart window lets a stop go
    "platform",
    (Field("stops", Kind.COUNT),),
)
ENGINE_ENDED = Event(
    "engine.ended",
    "info",
    "platform",
    # Our own end of an engine (S0057; engine-jobs §5.2, §5.3): a Cancel, Quit anyway or a retire, never a stop.
    (Field("reason", Kind.ENUM, frozenset({"cancel", "retire", "quit_anyway"})),),
)
ENGINE_BYTECODE = Event(
    "engine.bytecode",
    "warning",  # only its trouble is logged: a fill that failed, a directory discarded after a failed start
    "platform",
    (
        Field("outcome", Kind.ENUM, frozenset({"fill_failed", "discarded"})),
        Field("detail", Kind.DEBUG_DETAIL),  # free text: the failed start's detail, the fill's exit
    ),
)
ENGINE_EXIT = Event(
    "engine.exit",
    "info",
    "platform",
    # Each engine's end report, logged by the job scheduler with its job (S0058; engine-jobs §5.2): content-free.
    (
        Field("engine", Kind.ID),  # the queue's engine number (the one its `Start` carried)
        Field(
            "job",
            Kind.ENUM,  # `app.platform.engine_jobs.queue.JobKind`, held equal by a test
            frozenset({"open", "rebuild", "preview", "save", "bql", "recover_all", "create", "copy"}),
        ),
        Field(
            "reason",
            Kind.ENUM,  # who ended it (`app.platform.engine.EngineEnd.reason`); `none`: it ended by itself
            frozenset({"cancel", "retire", "quit_anyway", "close", "stop", "input_closed", "none"}),
        ),
        Field("exit_code", Kind.COUNT),  # its exit status, if it exited
        Field("signal", Kind.COUNT),  # the signal that ended it, if one did
        Field("max_rss_kib", Kind.COUNT),  # its peak memory
    ),
)
ENGINE_STDERR = Event("engine.stderr", "info", "platform", (Field("line", Kind.DEBUG_DETAIL),), source="engine")
ENGINE_CLOSED = Event("engine.closed", "info", "platform", ())

# -- The rebuild after a save (S0070, ADR-0068 D1; engine-jobs spec §6.7, §7): logged by its work, content-free: the
# job, the workspace's registry key and counts, never a path, an account or an amount (INV-23)

REBUILD_LOADED = Event(
    "rebuild.loaded",
    "info",
    "platform",
    (
        Field("job", Kind.ID),  # the rebuild job's id in the queue
        Field("workspace_key", Kind.ID),  # the workspace's registry key (`local/<key>/`)
        Field("entries", Kind.COUNT),  # Beancount's entries (0 when `fresh`: nothing was loaded)
        Field("errors", Kind.COUNT),  # Beancount's errors
        Field("tries", Kind.COUNT),  # the loads it took (§7: at most 3)
        Field(
            "published",
            Kind.ENUM,  # S0087 (BL-0113): the mirror's publish, or why not (publish.md §4)
            frozenset({"published", "fresh", "inexact", "replaced", "incomplete"}),
        ),
        Field("number", Kind.COUNT),  # the current generation's number (publish.md §3); none when not published
        Field("removed", Kind.COUNT),  # entries the cleanup removed (publish.md §6)
        Field("remove_failed", Kind.COUNT),  # removals that failed: skipped, tried again by the next cleanup
    ),
)
REBUILD_NOT_LOADED = Event(
    "rebuild.not_loaded",
    "warning",
    "platform",
    (
        Field("job", Kind.ID),
        Field("workspace_key", Kind.ID),
        Field(
            "why",
            Kind.ENUM,  # `changing`: the disk moved in every try; the rest: why no try reached a result
            # paused: an `.open` journal; number_failed, beancount_failed: Beancount's own load raised (S0098);
            # cache_on_share: the cache folder is on a network share (S0134); cloud_unavailable: a ledger file only in
            # the cloud that Windows could not download (S0149)
            frozenset(
                {
                    "other_ledger",  # S0205: the focus check's stamp names no file, or another than the open's root
                    "changing",
                    "engine_failed",
                    "refused",
                    "violation",
                    "paused",
                    "number_failed",
                    "beancount_failed",
                    "cache_on_share",
                    "cloud_unavailable",
                }
            ),
        ),
    ),
)

REBUILD_NOT_QUEUED = Event(
    "rebuild.not_queued",
    "warning",
    "platform",
    (
        Field("job", Kind.ID),  # the job that asked for the rebuild (a save or a preview), not a rebuild's own id
        Field("workspace_key", Kind.ID),
        Field(
            "code",
            Kind.ENUM,  # the queue's refusal (S0118, BL-0255): a full queue, a switch since, the app closing
            frozenset({"ENGINE_QUEUE_FULL", "WORKSPACE_NOT_OPEN", "ENGINE_UNAVAILABLE"}),
        ),
    ),
)


OPEN_LOADED = Event(
    "open.loaded",
    "info",
    "platform",
    (
        Field("job", Kind.ID),  # the open job's id in the queue
        Field("workspace_key", Kind.ID),  # the workspace's registry key
        Field("entries", Kind.COUNT),  # Beancount's entries (0 when `fresh`: nothing was loaded)
        Field("errors", Kind.COUNT),  # Beancount's errors
        Field("tries", Kind.COUNT),  # the loads it took (engine-jobs §7: at most 3)
        Field(
            "published",
            Kind.ENUM,  # S0088 (BL-0152): the mirror's publish; since S0205 (W1) only these two open a workspace
            frozenset({"published", "fresh"}),
        ),
        Field("number", Kind.COUNT),  # the current generation's number when published or fresh
        Field("removed", Kind.COUNT),  # the cleanup's removals
        Field("remove_failed", Kind.COUNT),
    ),
)

OPEN_NOT_LOADED = Event(
    "open.not_loaded",
    "warning",
    "platform",
    (
        Field("job", Kind.ID),
        Field("workspace_key", Kind.ID),
        Field(
            "why",
            # `changing`: the disk moved in every try; `paused`: an `.open` journal; `encrypted`: ADR-0059;
            # `number_failed`, `beancount_failed`: Beancount's own load raised on the ledger (S0098);
            # `cache_on_share`: the cache folder is on a network share (S0134); `cloud_unavailable`: a ledger file only
            # in the cloud that Windows could not download (S0149)
            Kind.ENUM,
            frozenset(
                {
                    "changing",
                    "paused",
                    "encrypted",
                    "refused",
                    "violation",
                    "number_failed",
                    "beancount_failed",
                    "cache_on_share",
                    "cloud_unavailable",
                    "unidentified",  # S0184: the folder open's `identify` was refused or not of its shape
                    "app_folder",  # S0184 round 1: the folder is, holds or is inside an app folder (RT-F6)
                    "blocked",  # S0184 round 1: the boot's check with the key `identify` found refused it (RT-F2)
                    # S0205 (W1): the load's build could not be put in place; the open is refused, never WARMING
                    "inexact",
                    "replaced",
                    "incomplete",
                }
            ),
        ),
    ),
)

# -- The API edge (S0046; ARCHITECTURE.md §6.3) ------------------------------------------------------------------------

API_INTERNAL_ERROR = Event(
    "api.internal_error",
    "error",
    "api",
    (
        Field("exception_type", Kind.ID),  # the exception's class name
        Field("exception", Kind.DEBUG_DETAIL),  # its text and traceback: free text that can carry ledger data
    ),
)
"""A request ended in `INTERNAL`: an exception nothing expected, or a malformed `DomainError`. The line carries the
request's id as `correlation_id`, which the error envelope shows to the user (§6.6)."""

MCP_RUN_FILE_NOT_WRITTEN = Event(
    "mcp.run_file_not_written",
    "warning",
    "mcp",
    (Field("error", Kind.ID),),  # the system's errno name (`ENOSPC`), or `unknown`
)
"""The start could not write the MCP run file (`mcp.json`, S0232): agents cannot find the app this run; the window
works. Never its content (the agent token)."""

MCP_RUN_FILE_NOT_REMOVED = Event(
    "mcp.run_file_not_removed",
    "warning",
    "mcp",
    (Field("error", Kind.ID),),
)
"""The stop could not remove the MCP run file (S0232): the next start replaces it; a bridge meanwhile finds a dead
port."""

SQL_CHILD_FAILED = Event(
    "mirror.sql_child_failed",
    "warning",  # a check left some SQL unchecked, or a run a card without its figures: a note or an error says so
    "mirror",
    (
        # what the process of a recipe's SQL was for, a check or a run, and how it failed (`app.mirror.apart.Work` and
        # `ChildFailure`, held equal by a test; S2504 round 2, V2-F3; S2514); never the SQL, the user's text (INV-23)
        Field("work", Kind.ENUM, frozenset({"prepare", "run"})),
        Field("outcome", Kind.ENUM, frozenset({"start_failed", "not_ready", "ended", "out_of_step"})),
    ),
)
"""The process of a recipe's SQL could not start, ended before it was ready or without an answer, or answered out of
step (`app.mirror.apart`). One the sidecar ended (its time was up, its workspace closed, the app quits) is no
failure."""

RECIPE_PART_FAILED = Event(
    "recipes.part_failed",
    "error",
    "recipes",
    (
        # which work of a dashboard's failed (`app.recipes.usecases.contained.Part`, held equal by a test)
        Field("part", Kind.ENUM, frozenset({"check", "param", "step", "card", "answer", "file"})),
        Field("exception_type", Kind.ID),  # the exception's class name
        Field("exception", Kind.DEBUG_DETAIL),  # its text and traceback: free text that can carry ledger data
    ),
)
"""A bug of ours in one card, step, parameter or file of the dashboards (S2524): that part says something went wrong
inside Finzytrack, and the others go on."""

MIRROR_READ_UNAVAILABLE = Event(
    "mirror.read_unavailable",
    "warning",
    "mirror",
    (
        # why the open workspace's mirror read got nothing (`app.mirror.files.UnavailableReason`); never SQLite's
        # message or a path, which can carry ledger text (INV-23)
        # `no_usable_stamp` (S0205): the focus check found no stamp of this ledger to start its rebuild from
        Field(
            "reason",
            Kind.ENUM,
            frozenset({"cannot_open", "not_a_mirror", "out_of_memory", "not_published", "no_usable_stamp"}),
        ),
    ),
)
"""A workspace route's mirror read was answered `MIRROR_UNAVAILABLE` (S0204, BL-0126): nothing was read, nothing is
rebuilt for it (ADR-0015). The line carries the request's id as `correlation_id` and the workspace as `ws`."""

# -- The activity trail (S0238; design/specs/shared-layer.md §3.2) ----------------------------------------------------

TRAIL_NOT_WRITTEN = Event(
    "trail.not_written",
    "error",
    "platform",
    (
        Field("record", Kind.ENUM, frozenset({"pending", "outcome"})),  # which record could not be written
        Field("errno", Kind.NAME),  # the system's word, lower case (`enospc`): never a path or a change's text
    ),
)

TRAIL_TRIMMED = Event(
    "trail.trimmed",
    "info",
    "platform",
    (
        Field("changes", Kind.COUNT),  # the changes whose records the trim deleted (S0244, BL-0410)
        Field("parts", Kind.COUNT),  # the leftover temporary record files it removed
    ),
)
"""The first save of a session in a workspace trimmed its activity trail to the bound (S0244; shared-layer §3.2)."""

TRAIL_NOT_TRIMMED = Event(
    "trail.not_trimmed",
    "warning",
    "platform",
    (
        Field("why", Kind.ENUM, frozenset({"not_whole", "failed"})),  # a record it cannot read, or a file call failed
        Field("errno", Kind.NAME),  # the system's word when a call failed, lower case: never a path or a change's text
    ),
)
"""The trim did not run to its end; the save goes on (the trim is housekeeping and never refuses a save; S0244)."""

TRAIL_SETTLED = Event(
    "trail.settled",
    "info",
    "platform",
    (
        Field("applied", Kind.COUNT),  # changes a crash left without an outcome, settled `applied` (S0259, BL-0423)
        Field("not_applied", Kind.COUNT),  # settled `not_applied`
        Field("left", Kind.COUNT),  # asked of their save's journal entry and left `unknown`
    ),
)
"""The open settled the changes of its trail a crash left without an outcome, from each save's journal entry (S0259;
shared-layer §3.2); logged only when there was one to ask."""

TRAIL_NOT_SETTLED = Event(
    "trail.not_settled",
    "warning",
    "platform",
    (
        # a record it cannot read, the folder unreadable, the engine gone, a write failed, a bug of ours
        Field("why", Kind.ENUM, frozenset({"not_whole", "unreadable", "engine", "failed", "internal"})),
        Field("errno", Kind.NAME),  # the system's word when a write failed, lower case: never a path or a change's text
    ),
)
"""Settling at open stopped or skipped a change; what it did not settle stays `unknown` and the open goes on (S0259)."""

# -- The operations dispatcher (S0228; design/specs/shared-layer.md §2.1) ---------------------------------------------

OP_UNDECLARED_ERROR = Event(
    "op.undeclared_error",
    "error",
    "ops",
    (
        Field("op", Kind.ID),  # the operation's name (`area.verb`, from the registry)
        Field("code", Kind.ID),  # the registry code it raised and did not declare
    ),
)
"""An operation raised an error code it does not declare (shared-layer §2.1: production answers it `INTERNAL`; tests
and the strict dispatcher raise instead). The line carries the request's id as `correlation_id`."""

OP_NO_LEDGER_VERSION = Event(
    "op.no_ledger_version",
    "error",
    "ops",
    (Field("op", Kind.ID),),  # the operation's name (`area.verb`, from the registry)
)
"""A `ledger` operation answered without naming the generation its data came from (S0230, the architecture read's T10;
`app.ops.dispatcher`): production answers it `INTERNAL`; tests and the strict dispatcher raise instead. The line
carries the request's id as `correlation_id`."""

OP_NOT_AS_DECLARED = Event(
    "op.not_as_declared",
    "error",
    "ops",
    (
        Field("op", Kind.ID),  # the operation's name
        Field("place", Kind.ID),  # the fields that lead to the value, joined by `.` (`data.items.each.row`)
        Field("found", Kind.ID),  # the value's class, by name
        Field("declared", Kind.ID),  # the type declared there
    ),
)
"""An AI caller's answer or refusal held a value that is not exactly of its declared type (S1531;
`app.ops.window_only`): answered `INTERNAL`. Names of ours alone, never the value. The line carries the request's id as
`correlation_id`."""

# -- The engine job scheduler (S0058; ARCHITECTURE.md §6.3: the job runner is one of the three catch-all places) -----

JOB_INTERNAL_ERROR = Event(
    "jobs.internal_error",
    "error",
    "platform",
    (
        Field("job", Kind.ID),  # the job's id in the queue
        Field("exception_type", Kind.ID),  # the exception's class name
        Field("exception", Kind.DEBUG_DETAIL),  # its text and traceback: free text that can carry ledger data
    ),
)
"""A job's own code raised: the job ends `INTERNAL` and its engine is not reused."""

# -- The boot (S0173; ARCHITECTURE.md §6A.5: boot phases at info; the boot thread is a catch-all place, §6.3) ---------

APP_REFUSED_PHASES: frozenset[str] = frozenset({"APP_CONFIG_INVALID", "NEWER_APP_STATE", "APP_CONFIG_UNREADABLE"})
"""The app's own phases for a refused workspace registry (`app.boot.core.AppPhase`; S0183)."""
APP_REFUSED_REASONS: frozenset[str] = frozenset(
    {
        # APP_CONFIG_INVALID's (`app.platform.errors.AppConfigInvalidReason`)
        "not-utf8",
        "not-json",
        "duplicate-key",
        "not-an-object",
        "invalid",
        "duplicate-workspace",
        "too-large",
        "not-a-file",
        "unknown_fields",
        "newer",  # NEWER_APP_STATE
        "unreadable",  # APP_CONFIG_UNREADABLE
    }
)
"""Held equal to the registry's reason type by `tests/boot/test_boot.py`."""
BOOT_PHASES: frozenset[str] = frozenset(
    {
        "NO_WORKSPACE",
        "READY",
        "LEDGER_UNAVAILABLE",
        "WS_CONFIG_INVALID",
        "NEWER_WORKSPACE",
        "RECOVERY_BLOCKED",
        # the open's end (S0184; no WARMING since S0205, ADR-0015 amendment)
        "NOT_OPENED",
        # the app's own phases (S0183; `APP_REFUSED_PHASES`, held within by a test)
        "APP_CONFIG_INVALID",
        "NEWER_APP_STATE",
        "APP_CONFIG_UNREADABLE",
    }
)
BOOT_REASONS: frozenset[str] = frozenset(
    {
        # LEDGER_UNAVAILABLE's (`app.platform.errors.LedgerUnavailableReason`)
        "folder_missing",
        "not_a_folder",
        "not_a_workspace",
        "ledger_missing",
        "ledger_not_a_file",
        "ledger_elsewhere",
        "unreadable",
        # WS_CONFIG_INVALID's (`ConfigInvalidReason`)
        "not-utf8",
        "not-json",
        "duplicate-key",
        "not-an-object",
        "invalid",
        "not-a-file",
        "too-large",
        # RECOVERY_BLOCKED's (`RecoveryBlockedReason`)
        "stopped",
        "failed",
        "cancelled",
        "not_tried",
        "not_listed",
        # the app's own (S0183; `APP_REFUSED_REASONS`, held within by a test)
        "duplicate-workspace",
        "unknown_fields",
        "newer",
        # NOT_OPENED's (S0184; `app.boot.sequence._open_reason`, held equal by `tests/boot/test_boot_open.py`)
        "ledger_changing",
        "writes_paused",
        "internal",
        "engine_stopped",
        "engine_unavailable",
        "job_cancelled",
        "encrypted",
        "number_failed",
        "beancount_failed",
        "cache_on_share",
        "cloud_unavailable",
        "not_recorded",
        "app_folder",  # S0184 round 1 (RT-F6)
        "not_prepared",  # S0205 (W1): the open's build could not be put in place
    }
)
"""Held equal to the registry's reason types by `tests/boot/test_boot.py`."""
BOOT_ENDED = Event(
    "boot.ended",
    "info",
    "boot",
    (
        Field("phase", Kind.ENUM, BOOT_PHASES),  # the app's refused phase, else the target's phase, or NO_WORKSPACE
        Field("reason", Kind.ENUM, BOOT_REASONS),  # the problem's reason, when it has one (never a path)
        Field(
            "engine",  # the engine problem's reason (`EngineUnavailableReason`)
            Kind.ENUM,
            frozenset({"stopped_often", "incompatible", "cannot_start", "closing", "app_folder_missing"}),
        ),
    ),
)
"""The boot has ended: what `GET /api/boot` now answers, content-free (no folder or file name)."""
BOOT_INTERNAL_ERROR = Event(
    "boot.internal_error",
    "error",
    "boot",
    (
        Field("exception_type", Kind.ID),  # the exception's class name
        Field("exception", Kind.DEBUG_DETAIL),  # its text and traceback: free text that can carry a path
    ),
)
"""The boot's or a switch's probe of its target raised: the target is reported unavailable (`unreadable`), never left
recovering."""
BOOT_REGISTRY_REFUSED = Event(
    "boot.registry_refused",
    "warning",
    "boot",
    (
        Field("phase", Kind.ENUM, APP_REFUSED_PHASES),
        Field("reason", Kind.ENUM, APP_REFUSED_REASONS),  # never the file's path or content (INV-23)
    ),
)
"""The boot starts on a workspace registry this app may not write (S0183, BL-0341): no workspace opens until the user
restores, moves or fixes `workspaces.json` and opens Finzytrack again; told at the start, before recover-all ends."""
BOOT_NOT_RECORDED = Event(
    "boot.not_recorded",
    "warning",
    "boot",
    (
        Field(
            "reason",
            Kind.ENUM,  # the registry's refusal (`app.workspaces.registry.RefusedReason`), or how its write failed
            frozenset(
                {
                    "not_opened",
                    "newer",
                    "unknown_fields",
                    "damaged",
                    "unreadable",
                    "unknown_key",
                    "full",
                    "invalid_place",
                    "key_taken",
                    "write_failed",
                    "sync_failed",
                }
            ),
        ),
        Field("errno", Kind.COUNT),  # the system's error number, when it gave one
        Field("workspace", Kind.ENUM, frozenset({"opened", "closed"})),  # opened: its key was known; closed: new
    ),
)
"""The boot's open reached `Opened`, but the registry did not record "last opened" (S0184): a known workspace opens
anyway; a new folder is closed again and not opened (`app.boot.opening`). Never a path (INV-23)."""

SWITCH_ENDED = Event(
    "switch.ended",
    "info",
    "boot",
    (
        # how a switch ended (`app.workspaces.switch.End`): its screen, never a key, folder or file (INV-23)
        Field("outcome", Kind.ENUM, frozenset({"opened", "stayed", "needs_user", "cancelled", "not_opened"})),
        Field("closed", Kind.ENUM, frozenset({"yes", "no"})),  # whether the workspace open before it had closed
    ),
)
"""A switch has ended (S0188; `app.boot.switching`): what `GET /api/switch` now answers, content-free."""
SWITCH_INTERNAL_ERROR = Event(
    "switch.internal_error",
    "error",
    "boot",
    (
        Field("exception_type", Kind.ID),  # the exception's class name
        Field("exception", Kind.DEBUG_DETAIL),  # its text and traceback: free text that can carry a path
    ),
)
"""A switch's own thread raised (S0188): the switch ends on its failed screen (`INTERNAL`) or, before the close, keeps
the open workspace; never left under way."""

ACTION_REFUSALS: frozenset[str] = frozenset(
    {
        # the engine's (`ledger_engine.ledger.recover_all.Refused`) and the run's own (`recovery._Run`)
        "not_open",
        "unreadable",
        "not_in_record",
        "not_kept_name",
        "not_created",
        "absent",
        "not_a_file",
        "changed",
        "path_moved",
        "permission",
        "wrong_drive",
        "unknown_drive",
        "unlisted",
        "other",  # a reason this list does not name
    }
)
RECOVERY_ACTION = Event(
    "recovery.action",
    "info",
    "boot",
    (
        # ADR-0063: "The action is logged" (S0191): what the user confirmed and what it did, never a key or a path at
        # this level (INV-23); the files it names only in debug mode
        Field("action", Kind.ENUM, frozenset({"keep", "delete_kept", "delete_created"})),
        Field("outcome", Kind.ENUM, frozenset({"done", "refused", "not_done", "unknown"})),
        Field("reason", Kind.ENUM, ACTION_REFUSALS),
        Field("files", Kind.COUNT),  # the files the journal names (Keep releases them)
        Field("paths", Kind.DEBUG_DETAIL),  # those files, and the file a delete removes
    ),
)
"""A blocked screen's action ran in a switch's recover-all (S0191; `app.boot.switching`), logged once the run's
outcome reached the record."""

# -- The decision log (S0192; engine-jobs §12; ADR-0064, ADR-0068 D7): content-free lines of each step of the
# scheduler's table and of each engine decision, at the debug class (§6A.5). Written by
# `app.platform.engine_jobs.decision_log`; what may be written is decided here, field by field (INV-23). Booleans are
# written `yes`/`no`.

YES_NO: frozenset[str] = frozenset({"yes", "no"})
SCHED_JOB_KINDS: frozenset[str] = frozenset(
    {"open", "rebuild", "preview", "save", "bql", "recover_all", "create", "copy"}
)
SCHED_OWNERS: frozenset[str] = frozenset({"user", "app", "switch"})
SCHED_TABLES: frozenset[str] = frozenset(
    {
        "queue",  # the scheduler's table (`app.platform.engine_jobs.queue`)
        # the engine's decision tables (`app.platform.engine.Decision.table`)
        "engine.preview",
        "engine.recovery",
        "engine.save",
        "engine.open",
        "engine.create",
        "engine.copy",
        "engine.rebuild",
    }
)
SCHED_EVENTS: frozenset[str] = frozenset(
    {
        # the members of `app.platform.engine_jobs.queue.Event`, held equal by `tests/platform/test_decision_log.py`
        "Boot",
        "EngineLockFree",
        "EngineLockFailed",
        "EngineAvailability",
        "TryAgain",
        "Submit",
        "Cancel",
        "ClientGone",
        "Gate",
        "JobDone",
        "EngineDied",
        "EngineEnded",
        "EngineNeeded",
        "RecoveryListed",
        "RetireEngine",
        "AdviceTimer",
        "WorkspaceOpened",
        "WorkspaceClosed",
        "WorkspaceClosing",
        "WorkspaceStayed",
        "QuitStarted",
        "QuitAnyway",
        "ExclusiveBegan",
        "ExclusiveEnded",
        "Decision",  # an engine decision a reply carried (`app.platform.engine.Decision`)
    }
)
SCHED_EFFECTS: frozenset[str] = frozenset(
    {
        # the members of `app.platform.engine_jobs.queue.Effect`, held equal by `tests/platform/test_decision_log.py`
        "WaitEngineLock",
        "ResetEngine",
        "ArmAdviceTimer",
        "ShowAdvice",
        "HideAdvice",
        "Queued",
        "Refused",
        "AlreadyQueued",
        "Start",
        "Proceed",
        "EndEngine",
        "Cancelled",
        "TooLate",
        "EngineLost",
        "Finished",
        "Dropped",
        "QuitEnded",
        "NoEngine",
        "JournalCancelled",
        "EngineRefused",
    }
)
# An engine decision's inputs (the engine's seven tables at S0192), declared in `SCHED_INPUT` after `output`: an input
# not named here, one named like a field of the table's own included, is counted in `undeclared_fields`, never written
# (`decision_log.log_engine`).
SCHED_ENGINE_INPUTS: frozenset[str] = frozenset(
    {
        "reason",
        "unchanged",
        "trimmed",
        "trim_left",
        "trim_skipped",
        "record",
        "manifest",
        "left",
        "cause",
        "errors",
        "publish",
        "removed",
        "remove_failed",
        "refusal",
        "files",
        "new_errors",
        "step",
        "stale",
    }
)
SCHED_INPUT = Event(
    "sched.input",
    "debug",
    "platform",
    (
        Field("table", Kind.ENUM, SCHED_TABLES),
        Field("version", Kind.COUNT),  # the table's version (`queue.TABLE_VERSION`, `Decision.version`)
        Field("seq", Kind.COUNT),  # the scheduler's step number, shared by a step's input and decision lines
        Field("input", Kind.ENUM, SCHED_EVENTS),  # the event's type
        Field("job", Kind.ID),  # the job's id in the queue
        Field("kind", Kind.ENUM, SCHED_JOB_KINDS),
        Field("workspace", Kind.ID),  # the workspace's registry key (16 hex digits), never its folder
        Field("waited_for", Kind.ENUM, YES_NO),
        Field("confirmed", Kind.ENUM, YES_NO),
        Field("owner", Kind.ENUM, SCHED_OWNERS),
        Field("engine", Kind.COUNT),  # the queue's engine number
        Field("epoch", Kind.COUNT),
        Field("ran_user_code", Kind.ENUM, YES_NO),
        Field("available", Kind.ENUM, YES_NO),
        Field("app_folder", Kind.ENUM, YES_NO),
        # the quit's facts (`QuitAnyway.confirmed`)
        Field("saving", Kind.ENUM, YES_NO),
        Field("waiting", Kind.COUNT),
        Field("recovering", Kind.ENUM, YES_NO),
        Field("making", Kind.COUNT),
        Field("output", Kind.NAME),  # an engine decision's output
        Field("reason", Kind.NAME),
        Field("unchanged", Kind.ENUM, YES_NO),
        Field("trimmed", Kind.COUNT),  # the history trim's counts (engine.save, spec §15)
        Field("trim_left", Kind.COUNT),
        Field("trim_skipped", Kind.COUNT),
        Field("record", Kind.NAME),
        Field("manifest", Kind.NAME),
        Field("left", Kind.COUNT),
        Field("cause", Kind.NAME),
        Field("errors", Kind.COUNT),
        Field("publish", Kind.NAME),
        Field("removed", Kind.COUNT),
        Field("remove_failed", Kind.COUNT),
        Field("refusal", Kind.NAME),
        Field("files", Kind.COUNT),
        Field("new_errors", Kind.COUNT),
        Field("step", Kind.NAME),
        Field("stale", Kind.NAME),
    ),
)
"""Before each step of the scheduler's table (the event), and for each engine decision before the job acts on it."""
SCHED_DECISION = Event(
    "sched.decision",
    "debug",
    "platform",
    (
        Field("table", Kind.ENUM, SCHED_TABLES),
        Field("version", Kind.COUNT),  # the table's version (`queue.TABLE_VERSION`, `Decision.version`)
        Field("seq", Kind.COUNT),  # the scheduler's step number, shared by a step's input and decision lines
        Field("effects", Kind.COUNT),  # how many effects the step has (one line each; one line when none)
        Field("at", Kind.COUNT),  # this effect's place among them, from 0
        Field("effect", Kind.ENUM, SCHED_EFFECTS),  # the effect's type
        Field("job", Kind.ID),  # the job's id in the queue
        Field("kind", Kind.ENUM, SCHED_JOB_KINDS),
        Field("workspace", Kind.ID),  # the workspace's registry key (16 hex digits), never its folder
        Field("waited_for", Kind.ENUM, YES_NO),
        Field("confirmed", Kind.ENUM, YES_NO),
        Field("owner", Kind.ENUM, SCHED_OWNERS),
        Field("requester_present", Kind.ENUM, YES_NO),
        Field("engine", Kind.COUNT),  # the queue's engine number
        Field("epoch", Kind.COUNT),
        Field("reuse", Kind.ENUM, YES_NO),
        Field("reason", Kind.ENUM, frozenset({"cancel", "retire", "crashed", "quit_anyway"})),
        Field("code", Kind.ENUM, frozenset({"WORKSPACE_NOT_OPEN", "ENGINE_QUEUE_FULL", "ENGINE_UNAVAILABLE"})),
        Field("switching", Kind.ENUM, YES_NO),
        Field("why", Kind.ENUM, frozenset({"unavailable", "lock_failed", "app_folder"})),
        Field("cannot_stop_ahead", Kind.ENUM, YES_NO),
        Field("may_have_written", Kind.ENUM, YES_NO),
    ),
)
"""After each step of the scheduler's table: its effects, in order."""

# -- Lines the log writes for what is not a registered event -------------------------------------------------------

LIB_RECORD = Event(
    "lib.record",
    "warning",  # written at the record's own level
    "platform",
    (Field("logger", Kind.ID), Field("message", Kind.DEBUG_DETAIL), Field("exception", Kind.DEBUG_DETAIL)),
)
"""A record from another library's stdlib logger, or a `warnings` warning."""
UNCAUGHT = Event(
    "app.uncaught",
    "error",
    "platform",
    (Field("thread", Kind.ID), Field("exception", Kind.DEBUG_DETAIL)),
)
"""An exception nothing caught, on any thread."""
UNREGISTERED = Event("log.unregistered", "error", "platform", ())
"""An `Event` that is not in the registry was logged: neither its name nor its fields are written."""

EVENTS = (
    ENGINE_READY,
    ENGINE_START_FAILED,
    ENGINE_STOPPED,
    ENGINE_UNAVAILABLE,
    ENGINE_ENDED,
    ENGINE_BYTECODE,
    ENGINE_EXIT,
    ENGINE_STDERR,
    ENGINE_CLOSED,
    API_INTERNAL_ERROR,
    MCP_RUN_FILE_NOT_WRITTEN,
    MCP_RUN_FILE_NOT_REMOVED,
    MIRROR_READ_UNAVAILABLE,
    SQL_CHILD_FAILED,
    RECIPE_PART_FAILED,
    OP_UNDECLARED_ERROR,
    OP_NO_LEDGER_VERSION,
    OP_NOT_AS_DECLARED,
    TRAIL_NOT_WRITTEN,
    TRAIL_TRIMMED,
    TRAIL_NOT_TRIMMED,
    TRAIL_SETTLED,
    TRAIL_NOT_SETTLED,
    JOB_INTERNAL_ERROR,
    REBUILD_LOADED,
    REBUILD_NOT_LOADED,
    REBUILD_NOT_QUEUED,
    OPEN_LOADED,
    OPEN_NOT_LOADED,
    BOOT_ENDED,
    BOOT_INTERNAL_ERROR,
    BOOT_REGISTRY_REFUSED,
    BOOT_NOT_RECORDED,
    SWITCH_ENDED,
    SWITCH_INTERNAL_ERROR,
    RECOVERY_ACTION,
    SCHED_INPUT,
    SCHED_DECISION,
    LIB_RECORD,
    UNCAUGHT,
    UNREGISTERED,
)


def registry_problems(events: tuple[Event, ...]) -> list[str]:
    """Every way a registry can break §6A.3's rules, as messages; empty when it holds."""
    out: list[str] = []
    names: set[str] = set()
    for e in events:
        if e.name in names:
            out.append(f"{e.name}: listed twice")
        names.add(e.name)
        if not EVENT_NAME.fullmatch(e.name):
            out.append(f"{e.name!r}: the name must be dotted lower-case words")
        if e.level not in get_args(Level.__value__):
            out.append(f"{e.name}: unknown level {e.level!r}")
        if e.source not in get_args(Source.__value__):
            out.append(f"{e.name}: unknown source {e.source!r}")
        if not FEATURE_NAME.fullmatch(e.feature):
            out.append(f"{e.name}: the feature must be one lower-case word")
        seen: set[str] = set()
        for f in e.fields:
            out.extend(_field_problems(e, f, seen))
            seen.add(f.name)
    return out


def _field_problems(e: Event, f: Field, seen: set[str]) -> list[str]:
    out: list[str] = []
    where = f"{e.name}.{f.name}"
    if f.name in seen:
        out.append(f"{where}: declared twice")
    if f.name in COMMON:
        out.append(f"{where}: shadows a common field")
    if not FIELD_NAME.fullmatch(f.name):
        out.append(f"{where}: the field name must be a lower-case word")
    if not isinstance(f.kind, Kind):  # pyright: ignore[reportUnnecessaryIsInstance] (a registry is data)
        out.append(f"{where}: unknown kind {f.kind!r}")
    elif f.kind in CLOSED_KINDS:
        if not f.values or not all(isinstance(v, str) and v for v in f.values):  # pyright: ignore[reportUnnecessaryIsInstance]
            out.append(f"{where}: {f.kind} needs its values, each a non-empty str")
    elif f.values:
        out.append(f"{where}: only enum and safe_text take values")
    return out
