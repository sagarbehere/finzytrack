"""The error code registry: the single source for codes (ARCHITECTURE.md §6.1, §6.5; EP-13, EP-27).

Each code declares its class, whether a retry can succeed, and three short parts in plain English for non-native
readers: what happened (`message`), whether the user's data is safe (`data_safe`: say so only when it is true, §6.5)
and what to do next (`next_step`); plus the type of its `details`, a frozen dataclass or none. The edge
(`app.api.errors`) turns the class into an HTTP status and exports the registry into the OpenAPI contract as a
union of per-code error shapes (§6.2), from which the frontend's types are generated.

The registry is built by `specs()` on each call, never held in a module-level container (INV-11; the state scan
accepts only immutable values). A code joins with the slice that first raises it, with a test through the API
tagged `@pytest.mark.error_code` (§6.7, `tests/api/test_error_registry.py`).
"""

from __future__ import annotations

import dataclasses
import re
import typing
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Final, Literal

from app.domain.errors import (
    Conflict,
    ContractRefused,
    DomainError,
    ErrorClass,
    Forbidden,
    Internal,
    Invalid,
    Issue,
    NotFound,
    Unavailable,
)
from app.platform.window_only import WindowOnly

type NotReadyPhase = Literal["WARMING"]
"""Why the open workspace cannot serve a request yet (ADR-0019: the open workspace's phases short of serving; a
workspace in a failed phase is never open, INV-29). Never `RECOVERING`: every unfinished save is recovered before
any workspace opens, and a failed in-session rollback pauses writes instead (ADR-0063 decision 2, ADR-0064; S0047)."""

CODE = re.compile(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)*")


class ErrorCode(StrEnum):
    VALIDATION_FAILED = "VALIDATION_FAILED"
    ROUTE_NOT_FOUND = "ROUTE_NOT_FOUND"
    WORKSPACE_UNKNOWN = "WORKSPACE_UNKNOWN"
    WORKSPACE_NOT_OPEN = "WORKSPACE_NOT_OPEN"
    WORKSPACE_NOT_READY = "WORKSPACE_NOT_READY"
    MIRROR_UNAVAILABLE = "MIRROR_UNAVAILABLE"
    MIRROR_NOT_UPDATED = "MIRROR_NOT_UPDATED"
    ENGINE_QUEUE_FULL = "ENGINE_QUEUE_FULL"
    JOB_CANCELLED = "JOB_CANCELLED"
    ENGINE_STOPPED = "ENGINE_STOPPED"
    ENGINE_UNAVAILABLE = "ENGINE_UNAVAILABLE"
    CHANGE_OUTCOME_UNKNOWN = "CHANGE_OUTCOME_UNKNOWN"
    LEDGER_EXTERNALLY_CHANGED = "LEDGER_EXTERNALLY_CHANGED"
    LEDGER_CHANGING = "LEDGER_CHANGING"
    WRITES_PAUSED = "WRITES_PAUSED"
    CHANGE_NOT_SAVED = "CHANGE_NOT_SAVED"
    ACK_REQUIRED = "ACK_REQUIRED"
    ACCOUNT_UNKNOWN = "ACCOUNT_UNKNOWN"
    EDIT_SENT_TO_ADD = "EDIT_SENT_TO_ADD"
    PAD_NOT_OFFERED = "PAD_NOT_OFFERED"
    EARLIER_PAD_FILLS_SECURITY = "EARLIER_PAD_FILLS_SECURITY"
    PAD_AMBIGUOUS = "PAD_AMBIGUOUS"
    PAD_FILLS_UNKNOWN = "PAD_FILLS_UNKNOWN"
    CHECK_DOES_NOT_AGREE = "CHECK_DOES_NOT_AGREE"
    ACK_UNEXPECTED = "ACK_UNEXPECTED"
    WRITE_REFUSED_UNINTENDED_CHANGE = "WRITE_REFUSED_UNINTENDED_CHANGE"
    WRITE_REFUSED_CHECK_FAILED = "WRITE_REFUSED_CHECK_FAILED"
    ENCRYPTED_FILE_NOT_EDITABLE = "ENCRYPTED_FILE_NOT_EDITABLE"
    LEDGER_FILE_TOO_LARGE = "LEDGER_FILE_TOO_LARGE"
    CHANGE_TOO_LARGE = "CHANGE_TOO_LARGE"
    UNDO_TOO_LARGE = "UNDO_TOO_LARGE"
    PLAN_EXPIRED = "PLAN_EXPIRED"
    PLAN_ALREADY_CONFIRMED = "PLAN_ALREADY_CONFIRMED"
    PLAN_UNKNOWN = "PLAN_UNKNOWN"
    PLAN_NOT_PROPOSED_BY_CALLER = "PLAN_NOT_PROPOSED_BY_CALLER"
    PREVIEW_STALE = "PREVIEW_STALE"
    TRAIL_UNAVAILABLE = "TRAIL_UNAVAILABLE"
    CHANGE_NOT_FOUND = "CHANGE_NOT_FOUND"
    TRAIL_UNREADABLE = "TRAIL_UNREADABLE"
    TRAIL_RECORD_UNREADABLE = "TRAIL_RECORD_UNREADABLE"
    TRAIL_RECORDS_DAMAGED = "TRAIL_RECORDS_DAMAGED"
    TRAIL_SET_ASIDE_FAILED = "TRAIL_SET_ASIDE_FAILED"
    CHANGE_NOT_APPLIED = "CHANGE_NOT_APPLIED"
    CHANGE_NOT_SETTLED = "CHANGE_NOT_SETTLED"
    CHANGE_RECORDED_BY_NEWER = "CHANGE_RECORDED_BY_NEWER"
    CHANGE_FOLLOWED_BY_NEWER = "CHANGE_FOLLOWED_BY_NEWER"
    CHANGE_IS_AN_UNDO = "CHANGE_IS_AN_UNDO"
    CHANGE_ALREADY_UNDONE = "CHANGE_ALREADY_UNDONE"
    CHANGE_TOUCHED_LATER = "CHANGE_TOUCHED_LATER"
    CHANGE_TOUCHED_LATER_UNDONE = "CHANGE_TOUCHED_LATER_UNDONE"
    CHANGE_CHANGED_OUTSIDE = "CHANGE_CHANGED_OUTSIDE"
    UNDO_ORDER_UNKNOWN = "UNDO_ORDER_UNKNOWN"
    UNPROMOTED_MUTATOR_ON_REAL_LEDGER = "UNPROMOTED_MUTATOR_ON_REAL_LEDGER"
    LEDGER_UNAVAILABLE = "LEDGER_UNAVAILABLE"
    WS_CONFIG_INVALID = "WS_CONFIG_INVALID"
    NEWER_WORKSPACE = "NEWER_WORKSPACE"
    RECOVERY_BLOCKED = "RECOVERY_BLOCKED"
    APP_CONFIG_INVALID = "APP_CONFIG_INVALID"
    NEWER_APP_STATE = "NEWER_APP_STATE"
    APP_CONFIG_UNREADABLE = "APP_CONFIG_UNREADABLE"
    WORKSPACE_NOT_OPENED = "WORKSPACE_NOT_OPENED"
    OPEN_UNDER_WAY = "OPEN_UNDER_WAY"
    SWITCH_BROKEN = "SWITCH_BROKEN"
    CONFIRMATION_CHANGED = "CONFIRMATION_CHANGED"
    CURSOR_STALE = "CURSOR_STALE"
    CURSOR_MISMATCH = "CURSOR_MISMATCH"
    QUERY_REFUSED = "QUERY_REFUSED"
    OPERATION_UNKNOWN = "OPERATION_UNKNOWN"
    CALLER_NOT_ALLOWED = "CALLER_NOT_ALLOWED"
    AGENT_ACCESS_OFF = "AGENT_ACCESS_OFF"
    AGENT_NO_KEY = "AGENT_NO_KEY"
    AGENT_READ_ONLY = "AGENT_READ_ONLY"
    AGENT_CHANGE_LIMIT = "AGENT_CHANGE_LIMIT"
    AGENT_SWITCH_NOT_SAVED = "AGENT_SWITCH_NOT_SAVED"
    AGENT_KEYS_UNAVAILABLE = "AGENT_KEYS_UNAVAILABLE"
    AGENT_KEYS_FULL = "AGENT_KEYS_FULL"
    AGENT_KEY_NAME_TAKEN = "AGENT_KEY_NAME_TAKEN"
    AGENT_KEY_UNKNOWN = "AGENT_KEY_UNKNOWN"
    AGENT_KEY_REVOKED = "AGENT_KEY_REVOKED"
    AGENT_KEY_NOT_REVOKED = "AGENT_KEY_NOT_REVOKED"
    AGENT_KEYS_NOT_SAVED = "AGENT_KEYS_NOT_SAVED"
    AGENT_KEY_BLOCKED = "AGENT_KEY_BLOCKED"
    AGENT_KEY_REVOKE_NOT_SAVED = "AGENT_KEY_REVOKE_NOT_SAVED"
    SESSION_UNKNOWN = "SESSION_UNKNOWN"
    SESSION_HELD = "SESSION_HELD"
    SESSION_UNREADABLE = "SESSION_UNREADABLE"
    REQUEST_ID_REUSED = "REQUEST_ID_REUSED"
    FILE_UNREADABLE = "FILE_UNREADABLE"
    IMPORT_SESSIONS_FULL = "IMPORT_SESSIONS_FULL"
    IMPORT_TOO_LARGE = "IMPORT_TOO_LARGE"
    ANCHOR_NEEDED = "ANCHOR_NEEDED"
    ANCHOR_WRONG_KIND = "ANCHOR_WRONG_KIND"
    ANCHOR_NOT_OPEN = "ANCHOR_NOT_OPEN"
    ANCHOR_WRONG_CURRENCY = "ANCHOR_WRONG_CURRENCY"
    CURRENCY_NEEDED = "CURRENCY_NEEDED"
    CURRENCY_UNKNOWN = "CURRENCY_UNKNOWN"
    RULE_NONE_FITS = "RULE_NONE_FITS"
    RULE_SEVERAL_FIT = "RULE_SEVERAL_FIT"
    RULE_UNKNOWN = "RULE_UNKNOWN"
    RULE_INVALID = "RULE_INVALID"
    COLUMNS_NOT_CONFIRMED = "COLUMNS_NOT_CONFIRMED"
    RULE_TRY_REPLACED = "RULE_TRY_REPLACED"
    RULE_TRY_CHANGED = "RULE_TRY_CHANGED"
    SOURCE_UNKNOWN = "SOURCE_UNKNOWN"
    SESSION_STALE = "SESSION_STALE"
    IMPORT_LINE_UNKNOWN = "IMPORT_LINE_UNKNOWN"
    SEVERAL_CATEGORIES = "SEVERAL_CATEGORIES"
    DRAFT_FIELD_READ_ONLY = "DRAFT_FIELD_READ_ONLY"
    SIGN_CONTRADICTS_BALANCE = "SIGN_CONTRADICTS_BALANCE"
    SOURCE_COMPLETE = "SOURCE_COMPLETE"
    DRAFT_UNKNOWN = "DRAFT_UNKNOWN"
    DRAFT_STALE = "DRAFT_STALE"
    DRAFTS_FULL = "DRAFTS_FULL"
    DRAFT_UNREADABLE = "DRAFT_UNREADABLE"
    DRAFT_NEWER = "DRAFT_NEWER"
    DRAFT_TOO_LARGE = "DRAFT_TOO_LARGE"
    DRAFT_HELD = "DRAFT_HELD"
    DRAFT_SAVED = "DRAFT_SAVED"
    DRAFT_UNSETTLED = "DRAFT_UNSETTLED"
    DRAFT_PROPOSED = "DRAFT_PROPOSED"
    TARGET_CHANGED = "TARGET_CHANGED"
    TARGET_AMBIGUOUS = "TARGET_AMBIGUOUS"
    TARGET_NOT_EDITABLE = "TARGET_NOT_EDITABLE"
    TRANSACTION_NOT_READ = "TRANSACTION_NOT_READ"
    IDENTITY_KEY = "IDENTITY_KEY"
    NOTHING_TO_CHANGE = "NOTHING_TO_CHANGE"
    SIGN_INS_UNAVAILABLE = "SIGN_INS_UNAVAILABLE"
    SIGN_IN_NOT_SAVED = "SIGN_IN_NOT_SAVED"
    SIGN_INS_FULL = "SIGN_INS_FULL"
    AI_NOT_SET_UP = "AI_NOT_SET_UP"
    AI_FAILED = "AI_FAILED"
    PROVIDER_URL_INSECURE = "PROVIDER_URL_INSECURE"
    HEADER_NAME_INVALID = "HEADER_NAME_INVALID"
    AI_HEADERS_FULL = "AI_HEADERS_FULL"
    AI_ADDRESS_QUESTION = "AI_ADDRESS_QUESTION"
    AI_SETTINGS_UNAVAILABLE = "AI_SETTINGS_UNAVAILABLE"
    AI_SETTINGS_NOT_SAVED = "AI_SETTINGS_NOT_SAVED"
    AI_KEYS_UNAVAILABLE = "AI_KEYS_UNAVAILABLE"
    AI_KEY_NOT_SAVED = "AI_KEY_NOT_SAVED"
    AI_KEY_NOT_MOVED = "AI_KEY_NOT_MOVED"
    SETTINGS_CHANGED = "SETTINGS_CHANGED"
    BUSY = "BUSY"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    RECIPE_TOO_LARGE = "RECIPE_TOO_LARGE"
    FORMAT_NEWER = "FORMAT_NEWER"
    CATALOG_SECTION_UNKNOWN = "CATALOG_SECTION_UNKNOWN"
    CATALOG_ENTRY_UNKNOWN = "CATALOG_ENTRY_UNKNOWN"
    DASHBOARD_UNKNOWN = "DASHBOARD_UNKNOWN"
    NOT_SHIPPED = "NOT_SHIPPED"
    TOO_MANY_DASHBOARDS = "TOO_MANY_DASHBOARDS"
    TOO_MANY_THEMES = "TOO_MANY_THEMES"
    RECIPE_INVALID = "RECIPE_INVALID"
    WIDGET_UNKNOWN = "WIDGET_UNKNOWN"
    ANSWER_TOO_LARGE = "ANSWER_TOO_LARGE"
    RUN_BUSY = "RUN_BUSY"
    INTERNAL = "INTERNAL"


@dataclass(frozen=True, slots=True)
class WorkspaceNotOpenDetails:
    """The workspace named is registered but not open (ADR-0063). `open_workspace`: the workspace a request may name
    now, or, while a switch runs, the one being opened; none when no workspace is open. `switching`: a switch is
    running."""

    open_workspace: str | None
    switching: bool


type AgentKeysUnavailableWhy = Literal["damaged", "newer", "unreadable", "shared"]


@dataclass(frozen=True, slots=True)
class AgentKeysUnavailableDetails:
    """Why the list of AI app keys cannot be used (S0323, `app.platform.agent_keys`): `damaged` (not a list of ours),
    `newer` (made by a newer Finzytrack, INV-17), `unreadable` (the system refused the read; it may pass at the next
    start), `shared` (another user account may change the file: not the user's own, or its group or others may write
    it; S0323 round 1, RT-1). Every key is refused meanwhile (INV-22)."""

    why: AgentKeysUnavailableWhy


type SignInsUnavailableWhy = Literal["damaged", "newer", "unreadable", "shared"]


@dataclass(frozen=True, slots=True)
class SignInsUnavailableDetails:
    """Why the workspace's secrets file cannot be used (S1506, `app.platform.adapters.secrets_file`): `damaged` (not a
    file of ours: its content, a link, not a regular file), `newer` (made by a newer Finzytrack, INV-17), `unreadable`
    (the system refused the read), `shared` (another user account may change it). It is never rewritten meanwhile, and a
    rule that needs a password from it is disabled (INV-22, ADR-0021)."""

    why: SignInsUnavailableWhy


type AiFailWhy = Literal[
    "cannot_read_images",
    "cannot_use_tools",
    "address_refused",
    "key_refused",
    "rate_limited",
    "provider_error",
    "unreachable",
    "timed_out",
    "bad_answer",
    "too_many_steps",
    "bad_history",
    "tool_failed",
    "key_unreadable",
    "setup_failed",
]
"""`app.platform.llm.FailWhy`, the `Llm` port's failure kinds (a test holds the two equal)."""


@dataclass(frozen=True, slots=True)
class AiFailedDetails:
    """A call to the AI service failed (S1508; `app.platform.llm.LlmFailed`): `why` in one word, `words` the user's
    fixed words for it, never the service's own text (which may echo the key)."""

    why: AiFailWhy
    words: str


@dataclass(frozen=True, slots=True)
class AiAddressQuestionDetails:
    """The key or request headers are saved for another address (S1508; ADR-0021 amendment of 2026-12-19, T14):
    `host`, the address's host they would be kept for ("keep them for api.example.net?"); `saved_for`, the host they are
    saved for now; `can_keep`, whether Keep is offered: only when they are saved for that one host (round 1, RT3: Keep
    never moves a key the question did not name, so with two or more hosts only Remove is offered)."""

    host: str
    saved_for: str
    can_keep: bool


type AiFileUnavailableWhy = Literal["newer", "unreadable", "shared", "damaged"]


@dataclass(frozen=True, slots=True)
class AiFileUnavailableDetails:
    """Why the AI provider's settings file or its keys file cannot be used (S1508): `damaged` (keys only: not a file of
    ours), `newer` (made by a newer Finzytrack, INV-17), `unreadable` (the system refused the read), `shared`
    (another user account may change it). It is never rewritten meanwhile, and no AI call is made."""

    why: AiFileUnavailableWhy


@dataclass(frozen=True, slots=True)
class AgentReadOnlyDetails:
    """An AI app whose key may only read called a tool that is not a query (S1008, BL-0518 K2;
    `design/specs/verticals/S-K-ai-app-keys.md` §5): `name` the key's name (the user's), `may` its level now."""

    name: str
    may: Literal["read"]


@dataclass(frozen=True, slots=True)
class AgentChangeLimitDetails:
    """An AI app's change past its changes per hour (S1008, BL-0518 K2; `design/specs/verticals/S-K-ai-app-keys.md`
    §6): `name` the key's name (the user's), `per_hour` its limit now, `minutes` until it may make one more (1 to 60,
    rounded up)."""

    name: str
    per_hour: int
    minutes: int


@dataclass(frozen=True, slots=True)
class WorkspaceNotReadyDetails:
    """The workspace named is the open one, but it cannot serve yet (ADR-0018)."""

    phase: NotReadyPhase


type MirrorUnavailableReason = Literal["busy", "gone"]


@dataclass(frozen=True, slots=True)
class MirrorUnavailableDetails:
    """A read of the open workspace's mirror got nothing to answer (ADR-0015; S0204, BL-0126). A cause, told best effort
    (PROCESS.md §3): `busy`, it may work at once (SQLite out of its shared heap, the pinned generation removed by the
    cleanup, or the read was of an open of this workspace that has ended since); `gone`, no published mirror or a file
    that is not one (the OS purged the cache under the running app). Nothing queues a rebuild for either."""

    reason: MirrorUnavailableReason


type MirrorNotUpdatedReason = Literal[
    "number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable", "not_prepared"
]


@dataclass(frozen=True, slots=True)
class MirrorNotUpdatedDetails:
    """The focus check found the ledger changed and could not update the app's copy of it (S0205, BL-0215; engine-jobs
    §7, §11): Beancount's own load raised (`number_failed` with the transaction's `line`, `beancount_failed`; S0098),
    the cache folder is on a network share (S0134), a ledger file is only in the cloud (S0149), or the build could not
    be put in place (`not_prepared`: one generic cause, IMP-0078). `path`: the file or folder concerned, when one is.
    The previous generation stays the one every read is served from."""

    reason: MirrorNotUpdatedReason
    path: str | None
    line: int | None


@dataclass(frozen=True, slots=True)
class CursorStaleDetails:
    """A page's cursor is of another generation of the mirror (the ledger changed since that page was read; S0230,
    `app.ops.paging`). `restart_cursor` reads on from the same row, with the same filters and direction, in the
    generation now: rows added or removed since may be passed over or seen again."""

    restart_cursor: str


@dataclass(frozen=True, slots=True)
class DraftStaleDetails:
    """The draft's revision now (S1012, A-transactions B.2.2 `transactions.drafts.stage`): the call named an older one,
    so another call changed the draft since the caller read it."""

    revision: int


@dataclass(frozen=True, slots=True)
class DraftsFullDetails:
    """How many drafts the caller may keep in this workspace (S1012; shared-layer §2.8: the window one, an AI app
    one)."""

    bound: int


@dataclass(frozen=True, slots=True)
class ImportTooLargeDetails:
    """An import's byte bound (S1510 fix round 2; owner, 2026-12-27: "Same 64 MiB cap (Rec.)"), in bytes."""

    bound: int


@dataclass(frozen=True, slots=True)
class SessionStaleDetails:
    """The import's revision now (S1516, A-import B.2 `import.drafts.update`): the call named another one."""

    revision: int


@dataclass(frozen=True, slots=True)
class ImportLinesDetails:
    """The import's lines a refusal is about (S1516): the first 100 by `draft_id`, and how many there are."""

    draft_ids: tuple[str, ...]
    total: int


@dataclass(frozen=True, slots=True)
class DraftFieldReadOnlyDetails:
    """A line read from a statement, and what the call asked of it that only a line added by hand takes (S1526)."""

    draft_id: str
    field: Literal["date", "anchor_account", "amount", "currency", "remove"]


@dataclass(frozen=True, slots=True)
class SignContradictsBalanceDetails:
    """What contradicts the sign an AI app declared (S1518, A-import B.2 `import.stage_rows`): the opening or the
    closing balance, by what the statement calls it, or the rows, which lead from one to the other only turned round."""

    contradicted_by: Literal["opening", "closing", "rows"]


@dataclass(frozen=True, slots=True)
class DraftTooLargeDetails:
    """A draft's byte bound (S1012; owner, 2026-12-18: "Fixed 64 MB cap is fine, go ahead."), in bytes."""

    bound: int


@dataclass(frozen=True, slots=True)
class DraftDetails:
    """The draft a refusal is about (S1012): its id, so the window can discard it."""

    draft_id: str


@dataclass(frozen=True, slots=True)
class TargetRef:
    """A transaction as a change named it (A-transactions B.2.2, R2-T1): its id and content hash, ledger text."""

    id: str
    content_hash: str


@dataclass(frozen=True, slots=True)
class TargetsDetails:
    """The transactions a refusal is about (S1013, A-transactions TS6), each once, in the order the change named them:
    found by Finzytrack's own check before planning; empty when the engine found it while planning, which does not say
    which one (a stated limit, `app.transactions.propose`)."""

    targets: tuple[TargetRef, ...]


@dataclass(frozen=True, slots=True)
class TransactionDetails:
    """The one transaction a refused change is about (S1074 fix round 3, A-transactions B.2.2): its reference (as the
    mirror holds it), and its date, payee (None: no payee) and narration as the change's steps leave them (fix round 4,
    RT4-1: as the window draws the row), ledger text; so the window names it with no draft of its own at hand (after a
    reload too)."""

    target: TargetRef
    date: str
    payee: str | None
    narration: str


@dataclass(frozen=True, slots=True)
class RecipeProblem:
    """One issue of a dashboard that cannot run (S2514), in the fields of `dashboards.validate`'s issues: the words are
    `template` with `args` in its holes, never a sentence composed with the recipe's text (B-core B.3, [RR-F14])."""

    severity: Literal["error", "warning", "note"]
    code: str
    template: str
    args: dict[str, str | int]
    path: str
    widget: str | None
    step: str | None
    line: int | None
    column: int | None
    suggestion: str | None


@dataclass(frozen=True, slots=True)
class RecipeInvalidDetails:
    """Why the dashboard cannot run as a whole (S2514, `dashboards.run`): its issues, errors first, at most 1,000 and
    256 KiB of them, and how many it has."""

    issues: tuple[RecipeProblem, ...]
    issues_total: int


type QueryRefusedReason = Literal["not_allowed", "timed_out", "too_large", "invalid"]


@dataclass(frozen=True, slots=True)
class QueryRefusedDetails:
    """A query `query.sql` ran did not run to its end (S0228; ADR-0016, `app.mirror.query.QueryRefused`): outside the
    allowlist, stopped at its time limit, past a size limit, or a mistake in the query. `message` is plain text for
    the person or agent who wrote the query (SQLite's own words for a mistake); it never holds a value of the ledger
    beyond what the query itself named."""

    reason: QueryRefusedReason
    message: str


@dataclass(frozen=True, slots=True)
class JobCancelledDetails:
    """The job ended by a Cancel (engine-jobs §4, §11). `cannot_stop_ahead`: the user's own waiting request was
    cancelled, and the earlier ledger work it waited behind cannot be stopped from here (the UI adds §4's sentence
    and offers Quit anyway)."""

    cannot_stop_ahead: bool


@dataclass(frozen=True, slots=True)
class EngineStoppedDetails:
    """The engine stopped while it worked on this job (engine-jobs §5.3, §11). `killed_by_system` (failure-modes E4;
    BL-0094): a read job's engine ended by a SIGKILL we did not send, often the system for lack of memory
    (`app.platform.engine.ended_by_system`; a cause, told best effort); every other stop is `crashed`, and so is a
    save's (its words are about its outcome, read from disk)."""

    reason: Literal["crashed", "killed_by_system"]


type EngineUnavailableReason = Literal["stopped_often", "incompatible", "cannot_start", "closing", "app_folder_missing"]


@dataclass(frozen=True, slots=True)
class EngineUnavailableDetails:
    """No engine could be started for this job (engine-jobs §5.3, §11). `stopped_often`: the restart bound is
    reached (failure-modes E1); `incompatible`: the engine speaks another protocol, a damaged install (E6: reinstall);
    `cannot_start`: the wait for the engine lock failed (E6); `closing`: Finzytrack is closing; `app_folder_missing`:
    the app's data folder is missing or another folder since the start (S0102, BL-0244: quit and reopen)."""

    reason: EngineUnavailableReason


type PausedReason = Literal[
    "unfinished_save",  # this save's own journal was left open: Reopen recovers it
    "earlier_unfinished",  # an earlier save's journal is open, so this change was not written (S0100, BL-0183)
]


@dataclass(frozen=True, slots=True)
class WritesPausedDetails:
    """This workspace's saves are paused (engine-jobs §6.1 steps 1 and 4, §6.4, §6.6, §11; S0063). `unfinished_save`:
    this save's journal was left open (Reopen recovers it); `earlier_unfinished`: refused before anything was written,
    since an earlier save's journal is open (S0100, BL-0183). Nothing else pauses saving since S0068 (ADR-0067).
    `file`: the file the save was creating that the undo will ask about (its Reopen text then promises no undo: S0061
    red team r8 overflow 1), else None."""

    reason: PausedReason
    file: str | None


def paused_outcome(reason: str) -> SaveOutcome:
    """S1052: what a `WRITES_PAUSED` reason states about this save: refused before anything was written
    (`earlier_unfinished`), or its journal left open, so recovery decides (`unfinished_save`); a reason this build does
    not know fails closed."""
    return "not_saved" if reason == "earlier_unfinished" else "unknown"


type NotSavedReason = Literal[
    "hard_linked",  # a file has a second name on disk (ADR-0013 amendment of 2026-10-29)
    "locked",  # a file is locked (`uchg`)
    "not_a_file",  # a ledger path is a folder, a FIFO, a device
    "permission",  # the system would not allow the save: a mode, an ACL, unreadable extended attributes
    "io_error",  # the disk answered an error (a full disk, an I/O error)
    "in_use",  # another program holds the file (Windows: an editor, antivirus, OneDrive's upload; S0148, BL-0284)
    "cloud_unavailable",  # a ledger file only in the cloud that Windows could not download (S0149, BL-0283)
    "read_back",  # a written file did not read back as written (the save was rolled back)
    "name_not_utf8",  # a path is not valid UTF-8
    "linked_folder",  # a link stands in place of the workspace's own journal, backups or key folder (S0077, BL-0193)
    "no_drive_id",  # a drive Finzytrack cannot identify: a save there could never be undone (S0089, BL-0188; S0090)
    "no_folder_id",  # a folder with no creation time: a FAT or exFAT drive's top level, or a drive keeping none (S0089)
    "engine_stopped",  # the save's engine stopped, and the disk shows the change was not saved (§6.6)
    "case_twins",  # two files of the change whose names differ only in capital letters (S0100, BL-0162)
    "folder_appeared",  # a folder stood where the save makes one (S0100, BL-0187)
    "app_folder_missing",  # the app's own data folder is gone (S0100, BL-0163 (a))
    "outside_folder",  # a file of a test copy's save whose path is not under the copy's folder (S0117)
    "link_in_copy",  # a link met in a test copy: its save follows none (S0117 round 3; owner, 2026-11-14: "2")
    "copy_folder_moved",  # the test copy's folder is not the recorded one: a link at it or above it, another folder
    "copy_folder_missing",  # nothing at the test copy's recorded folder
    "unsafe_app_folder",  # the save's journal folder offers no exclusive rename (S0125 round 1; owner: "C1")
]


@dataclass(frozen=True, slots=True)
class ChangeNotSavedDetails:
    """A save that did not happen, and why (engine-jobs §6.1 step 8's refusals, §6.4, §6.6, §11; S0063). `path`: the
    file it is about (an I/O error's file); `folder` and `acl_entry`: for `permission`, the folder and the ACL entry
    (in `chmod`'s words, no subject) that stop it, for `linked_folder` the link in place of the save's own folder, for
    `folder_appeared` the folder that appeared, for `app_folder_missing` the app's folder, for `outside_folder` the test
    copy's folder the save is confined to (`path`: the file that led out of it, when known), for an `io_error` with no
    `path` the network share's folder whose sync refused it (S0148, BL-0306); `unchanged`: every file
    the save would write was hashed again and equals its bytes before the save (only then may the user read "Your
    ledger is unchanged"); `changed`: the first file that re-hash found not at those bytes (None when none was found,
    or when it could not read a file; S0100, BL-0163 (b)). The UI words each reason
    (`app.platform.engine_jobs.save_text.not_saved_text`)."""

    reason: NotSavedReason
    path: str | None
    folder: str | None
    acl_entry: str | None
    unchanged: bool
    changed: str | None


type ContractStep = Literal["plan", "apply", "parse", "diff", "spans", "load", "errors", "files"]
"""Where the write contract refused a change (S0117): the engine's preview steps (ADR-0008 steps 1-3:
`ledger_engine.ledger.contract`), and `files`, the confirm's own check that the plan writes only files of its ledger
set at the bytes the preview read (`app.workspaces.writes.plan_problems`)."""


@dataclass(frozen=True, slots=True)
class ContractStepDetails:
    """The step of the write contract that refused the change (S0117, BL-0106)."""

    step: ContractStep


@dataclass(frozen=True, slots=True)
class EncryptedFileDetails:
    """The encrypted file the change would edit (ADR-0059; S0117), when the refusal names one."""

    path: str | None


@dataclass(frozen=True, slots=True)
class AckRequiredDetails:
    """The new errors the preview listed, by key (ADR-0008's error identity, as the engine's SHA-256 of it), each once:
    the user's Save anyway acknowledges exactly these (ADR-0067; S0117)."""

    error_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccountUnknownDetails:
    """The accounts a change names that the ledger does not declare (INV-15; S0236, `transactions.add`), each once, in
    the order the request gave them, or the one name `accounts.get` was asked for that the ledger does not have
    (S0325). Compared exactly as written: no case folding, no Unicode normalizing."""

    accounts: tuple[str, ...]


type FileUnreadableWhy = Literal[
    "not_local", "not_absolute", "missing", "not_a_file", "link_out", "extension", "unreadable", "changed"
]


@dataclass(frozen=True, slots=True)
class FileUnreadableDetails:
    """Why a file named by its path was not read (shared-layer §4.3's one code; `app.platform.file_read`; S1500):
    `why` one word; `reason` the reader's own words when it read the file and refused it (`unreadable`), which quote
    nothing of the file."""

    why: FileUnreadableWhy
    reason: str | None


@dataclass(frozen=True, slots=True)
class AnchorWrongKindDetails:
    """The account given for a statement is not an Assets or Liabilities account (A-import F8; S1500)."""

    account: str
    account_kind: str | None


@dataclass(frozen=True, slots=True)
class AnchorNotOpenDetails:
    """The statement's account is not open on every line's date (CAP-IMP-ANCHOR-CHECK; S1500): the lines' first and
    last dates and the account's `open` and `close` dates (`close_date` None while open)."""

    account: str
    first: str
    last: str
    open_date: str | None
    close_date: str | None


@dataclass(frozen=True, slots=True)
class CurrencyNeededDetails:
    """No currency was given, the rule states none and the account's `open` lists not exactly one (S1509)."""

    account: str


@dataclass(frozen=True, slots=True)
class CurrencyUnknownDetails:
    """A currency on an account whose `open` lists none is a code neither the ledger states nor ISO 4217
    lists (S1520; owner, 2026-12-30): the account (null when the code is of a line or posting without one, or of a
    posting beside a line's own; S1526), and where the code was stated (the call, the parsing rule or the file). The
    code itself is not here: it may be any text."""

    account: str | None
    stated_in: Literal["request", "rule", "file"]


@dataclass(frozen=True, slots=True)
class RuleNoneFitsDetails:
    """No parsing rule's `match` fits the file (S1509; A-import Flow 1 step 2): `first_line`, the file's first line,
    is given to the window only (T15: an AI caller's details have no such key), to help the user make a rule."""

    first_line: Annotated[str | None, WindowOnly]


@dataclass(frozen=True, slots=True)
class RuleSeveralFitDetails:
    """More than one rule's `match` fits the file: their names, sorted (S1509); the caller names one (`rule`)."""

    rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuleUnknownDetails:
    """No rule file in the workspace's `.finzytrack/rules/` gives this name (S1509)."""

    rule: str


@dataclass(frozen=True, slots=True)
class RuleInvalidDetails:
    """The rule named cannot be used: `key` names the key at fault, `why` says what is wrong (S1509). Of a rule given
    as a text (S1537), `rule` is null when the text gives no name, and `key` is `rule_text` when it is no rule at
    all."""

    rule: str | None
    key: str
    why: str


@dataclass(frozen=True, slots=True)
class ColumnsNotConfirmedDetails:
    """The rule states no `column_count`, so it reads no line (A-import Flow 1 step 2b; S1509): `proposal` is the
    number of cells to confirm (null: the file has no row to propose from), `title_row` the title row's number when
    the proposal comes from it, and `titles` its cells, given to the window only (T15: an AI
    caller's details have no such key)."""

    rule: str
    proposal: int | None
    title_row: int | None
    titles: Annotated[tuple[str, ...], WindowOnly]


@dataclass(frozen=True, slots=True)
class AnchorWrongCurrencyDetails:
    """The statement's currency is not among those the account's `open` lists (Beancount refuses a posting in another;
    S1500 fix round 2, finance red team RF-4)."""

    account: str
    currency: str


@dataclass(frozen=True, slots=True)
class PadNotOfferedDetails:
    """Why a `pad` is not offered with a balance check (S2000, `reconcile.propose_check`; BL-0645; conventions §1): a
    pad could add a security's units with no cost. `holds_security`: the account or an account under it holds or allows
    a security; `checks_security`: the check names one (owner, 2026-12-16: "Refuse Pad for a security");
    `pads_security`: Beancount's own load of the plan shows the pad filling one, for a later check that fails today
    (owner, 2026-12-16: "Ask Beancount, then refuse/advise"; a pad fills the next failing check of every commodity on
    the account and the accounts under it)."""

    why: Literal["holds_security", "checks_security", "pads_security"]


@dataclass(frozen=True, slots=True)
class EarlierPadFillsSecurityDetails:
    """The older pad that would fill a new balance check with a security's units, with no cost (S2000 fix round 3,
    `reconcile.propose_check`; owner, 2026-12-16: "Refuse, same as a new pad (Recommended)"): its date, the account it
    pads (the checked account or one above it) and its source, and the security; the pad to change or remove first."""

    pad_date: str
    account: str
    source: str
    commodity: str


@dataclass(frozen=True, slots=True)
class PadAmbiguousDetails:
    """The date, account and source two pads share (S2006 fix round 2, `reconcile.propose_check_edit` and `_delete`;
    owner, 2026-12-30: "option 2"): Beancount's fills name a pad by these three only, so Finzytrack cannot tell which
    of the two fills a check once the change touches one of them (red team RT2-1, RT2-2; verifier V2-1)."""

    pad_date: str
    account: str
    source: str


@dataclass(frozen=True, slots=True)
class ChangeNotSettledDetails:
    """The change whose outcome is not known (S0267, `changes.propose_undo`): the change asked for, an undo of it, or
    a later change to its files (a save still running, or one a crash left unsettled)."""

    change_id: str


@dataclass(frozen=True, slots=True)
class ChangeAlreadyUndoneDetails:
    """The applied undo that undid the change asked for (S0267, `changes.propose_undo`)."""

    undone_by: str


@dataclass(frozen=True, slots=True)
class ChangeTouchedLaterDetails:
    """The later changes that edited the entries an undo would put back or remove, in the trail's order (S0267; the
    engine's `touched_later`, `PreviewAnswer.later`)."""

    later: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class UndoFileDetails:
    """The ledger file an undo cannot be planned in (S0267: the engine's `changed_outside`, `file_missing` or
    `order_unknown`), when the engine names one."""

    path: str | None


@dataclass(frozen=True, slots=True)
class UnpromotedDetails:
    """The mutator that is not promoted yet (ADR-0014): its changes are saved only in a test copy."""

    mutator: str


type LedgerUnavailableReason = Literal[
    "folder_missing",  # the workspace folder is not there (moved, renamed, deleted, a drive not connected)
    "not_a_folder",  # the path is a file or something else
    "not_a_workspace",  # a folder with no `.finzytrack/workspace.json`
    "ledger_missing",  # the manifest's ledger root file is not there
    "ledger_not_a_file",  # the ledger root is a folder or something else
    "ledger_elsewhere",  # the manifest says `external`: the path is only in the registry row (ADR-0017; BL-0102)
    "unreadable",  # the system refused to show the folder, the manifest or the ledger root (`errno`)
]
"""Why a workspace's ledger cannot be found (ADR-0019 `LEDGER_UNAVAILABLE`; S0173). Held equal to
`app.workspaces.format.assess.UnavailableReason` by a test."""


@dataclass(frozen=True, slots=True)
class LedgerUnavailableDetails:
    """The workspace cannot open because its ledger cannot be found (ADR-0019; never created, INV-29). `path`: the
    folder, or the file concerned (the ledger root, or the manifest when it could not be read); `errno`: the system's
    error number for `unreadable`, else None."""

    reason: LedgerUnavailableReason
    path: str
    errno: int | None


type ConfigInvalidReason = Literal[
    "not-utf8", "not-json", "duplicate-key", "not-an-object", "invalid", "not-a-file", "too-large"
]
"""Why `.finzytrack/workspace.json` cannot be read: `read_manifest`'s reasons, a manifest that is not a regular file,
or one longer than the probe reads (S0173). Held equal to `app.workspaces.format.assess.ConfigInvalidReason`."""


@dataclass(frozen=True, slots=True)
class WsConfigInvalidDetails:
    """The workspace's manifest cannot be read (ADR-0019 `WS_CONFIG_INVALID`). `path`: the manifest; `field`: the
    top-level field at fault, when there is one."""

    reason: ConfigInvalidReason
    path: str
    field: str | None


@dataclass(frozen=True, slots=True)
class NewerWorkspaceDetails:
    """The workspace was written for newer readers (ADR-0019 `NEWER_WORKSPACE`, INV-17): its manifest's format and the
    oldest format a reader must understand."""

    format: int
    min_reader: int


type RecoveryBlockedReason = Literal["stopped", "failed", "cancelled", "not_tried", "not_listed"]
"""Why an unfinished save blocks the open (engine-jobs §8.1, §11): a journal's reason, or `not_listed` when recover-all
could not list the journals (or one journal folder), which blocks every open."""


@dataclass(frozen=True, slots=True)
class RecoveryBlockedDetails:
    """An unfinished save that could not be undone blocks this workspace (ADR-0063 decision 2, INV-32; engine-jobs §11
    `RECOVERY_BLOCKED {path, workspace, reason}`). `path`: the file or folder concerned, when one is known;
    `workspace`: the registry key the journal records, when it is readable."""

    reason: RecoveryBlockedReason
    path: str | None
    workspace: str | None


type AppConfigInvalidReason = Literal[
    "not-utf8",
    "not-json",
    "duplicate-key",
    "not-an-object",
    "invalid",
    "duplicate-workspace",
    "too-large",
    "not-a-file",
    "unknown_fields",
]
"""Why the workspace registry `workspaces.json` is refused as damaged (ADR-0019 `APP_CONFIG_INVALID`; S0183):
`app.workspaces.format.registry.InvalidReason`, or `unknown_fields`, a file of this app's format holding a field this
app does not know (a rewrite would drop it; S0182 round 1, RT-F1). Held equal by a test."""


@dataclass(frozen=True, slots=True)
class AppConfigInvalidDetails:
    """The workspace registry cannot be used: damaged, or holding fields this app does not know (ADR-0019
    `APP_CONFIG_INVALID`; S0183). `path`: the file; `field`: the top-level field at fault, when there is one."""

    reason: AppConfigInvalidReason
    path: str
    field: str | None


@dataclass(frozen=True, slots=True)
class NewerAppStateDetails:
    """The workspace registry was written by a newer app (ADR-0019 `NEWER_APP_STATE`, INV-17; S0183): its format, the
    oldest format a reader must understand, and the file."""

    format: int
    min_reader: int
    path: str


@dataclass(frozen=True, slots=True)
class AppConfigUnreadableDetails:
    """The system refused to read the workspace registry (S0183): the file, and the system's error number when it gave
    one."""

    path: str
    errno: int | None


type WorkspaceNotOpenedReason = Literal[
    "encrypted",
    "number_failed",
    "beancount_failed",
    "cache_on_share",
    "cloud_unavailable",
    "not_recorded",
    "app_folder",
    "not_prepared",
]


@dataclass(frozen=True, slots=True)
class WorkspaceNotOpenedDetails:
    """The open of a workspace was refused (S0184; engine-jobs §7, §11): an encrypted ledger file (ADR-0059),
    Beancount's own load raised (`number_failed` with the transaction's `line`, `beancount_failed`; S0098), the cache
    folder on a network share (S0134), a ledger file only in the cloud (S0149), or the registry could not add the new
    folder (`not_recorded`, `errno` when the system answered), or the folder is, holds or is inside one of the app's
    own folders (`app_folder`, S0184 round 1). `path`: the file or folder concerned, when one is."""

    reason: WorkspaceNotOpenedReason
    path: str | None
    line: int | None
    errno: int | None


type SaveOutcome = Literal["not_saved", "stale", "unknown"]
"""What a refusal proves about the ledger save the request asked for (S1052, BL-1041; G2-broad-review R-16; INV-22):
`not_saved`, nothing of the change was written; `stale`, nothing was written and the plan no longer holds (a fresh
preview cures it); `unknown`, it may have been written (check the activity list before saving it again). Only
`changes.apply` asks for a ledger save, so on any other operation's error `not_saved` is true by itself and `unknown`
never false."""

SAVE_OUTCOMES: Final[tuple[SaveOutcome, ...]] = ("not_saved", "stale", "unknown")


@dataclass(frozen=True, slots=True)
class ErrorSpec:
    code: str
    error_class: ErrorClass
    retryable: bool
    message: str
    data_safe: bool
    next_step: str
    details: type | None
    see: str | None = None
    """S0333 (BL-0625; shared-layer §4.6 item 2): the MCP tool that is the plain remedy, which an AI app's error
    carries as `see` (the window's envelope does not); None: no one tool. A wrong-tool refusal's `next_step` names it
    (`tests/mcp/test_tool_guidance.py`)."""
    outcome: SaveOutcome | None = None
    """S1052 (BL-1041): what this code, answered by `changes.apply`, proves about the save it asked for, stated per
    code (`SaveOutcome`), never read from its words. Every code `changes.apply` declares has one, and only those
    (`app.ops.registry.registry_problems`, `tests/platform/test_error_outcomes.py`); each `not_saved` or `stale` is
    raised only where nothing of the change was written, a test per code showing it
    (`tests/workspaces/test_apply_outcomes.py`). A code whose outcome depends on the moment is `unknown`: it fails
    closed. `WRITES_PAUSED` is `unknown`, made `not_saved` by its reason (`outcome_of`, `paused_outcome`). Every error
    the server answers carries it (`outcome`; null for None), the window's envelope and an AI app's tool error
    alike."""


def specs() -> tuple[ErrorSpec, ...]:
    return (
        ErrorSpec(
            ErrorCode.VALIDATION_FAILED,
            ErrorClass.INVALID,
            retryable=False,
            message="Finzytrack could not accept this request because some values are not valid.",
            data_safe=True,
            next_step="Correct the values shown and try again.",
            details=None,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.ROUTE_NOT_FOUND,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="This address does not exist in this version of Finzytrack.",
            data_safe=True,
            next_step="Reload the window. If it happens again, report a problem.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.WORKSPACE_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="Finzytrack does not know this workspace.",
            data_safe=True,
            next_step="Open a workspace from the workspace list.",
            details=None,
            see="workspaces_current",
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.WORKSPACE_NOT_OPEN,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This workspace is not open. Finzytrack may have switched to another workspace in another window.",
            data_safe=True,
            next_step="Switch back to this workspace, or continue in the open one.",
            details=WorkspaceNotOpenDetails,
            see="workspaces_current",
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.WORKSPACE_NOT_READY,
            ErrorClass.CONFLICT,
            retryable=True,
            message="This workspace is still getting ready.",
            data_safe=True,
            # BL-0271: the save's gate answers it too, after the confirm took its plan, so the same confirm again is
            # PLAN_ALREADY_CONFIRMED; a save goes back to a new preview (one text for reads, the preview and the save)
            next_step="Wait a moment and try again. If you were saving a change, preview it again.",
            details=WorkspaceNotReadyDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.MIRROR_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=True,
            message="Finzytrack could not read this workspace's data just now.",
            data_safe=True,  # a read: a read-only connection, nothing written anywhere
            next_step="Try again. If it keeps happening, open the workspace again.",
            details=MirrorUnavailableDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.MIRROR_NOT_UPDATED,
            ErrorClass.CONFLICT,
            retryable=False,  # the same ledger fails the same way until it is changed (the cause says what to change)
            # S0205: the screens keep the copy they had; the words claim nothing about the ledger, a save or the copy
            message="Finzytrack could not show the latest version of your ledger.",
            data_safe=True,  # a read and a rebuild of the app's cache: no ledger byte is written (INV-05)
            # the registry's own words, only where no reason's words are (each reason has its own: S0205 verifier V2)
            next_step="If it keeps happening, copy the diagnostics and report a problem.",
            details=MirrorNotUpdatedDetails,
        ),
        ErrorSpec(
            ErrorCode.ENGINE_QUEUE_FULL,
            ErrorClass.UNAVAILABLE,
            retryable=True,
            message="Finzytrack is busy with other ledger work.",
            data_safe=True,
            next_step="Please try again in a moment.",
            details=None,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.JOB_CANCELLED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Your request is cancelled.",
            data_safe=False,  # a cancelled save says "unchanged" only after its files are hashed again (§11)
            next_step="Start it again when you need it.",
            details=JobCancelledDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.ENGINE_STOPPED,
            ErrorClass.UNAVAILABLE,
            retryable=True,
            message="The ledger engine stopped while working on this.",
            data_safe=True,  # nothing was written: a read job, or a save whose engine stopped before its commit point
            # with no engine left to read its outcome (§4; S0063); past the gate that is CHANGE_OUTCOME_UNKNOWN
            next_step="Try again. If it happens again, copy the diagnostics and report a problem.",
            details=EngineStoppedDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.ENGINE_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=True,
            message="The ledger engine is not working right now, so Finzytrack did not do this.",
            data_safe=True,  # nothing ran; the UI words each reason (`app.platform.engine_jobs.text.unavailable_text`)
            next_step="Try again in a moment. If it happens again, copy the diagnostics and report a problem.",
            details=EngineUnavailableDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.CHANGE_OUTCOME_UNKNOWN,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the change may have landed: a retry could make it twice
            # one text for a save, a create and a copy (S0165, G1 L2-F9): no word that names only one of them
            message="The ledger engine stopped before it finished, so Finzytrack does not know yet whether it was "
            "done.",
            data_safe=False,
            next_step="Check your files before you try again: trying again could do it twice.",
            details=None,  # only when no engine could read the outcome from disk (§6.6; S0063)
            outcome="unknown",
        ),
        ErrorSpec(
            ErrorCode.LEDGER_EXTERNALLY_CHANGED,
            ErrorClass.CONFLICT,
            retryable=False,  # the change must be reviewed against the ledger as it is now (ADR-0026: re-plan)
            message="Your ledger changed after this preview, so Finzytrack did not save your change.",
            data_safe=True,  # nothing of this change was written; the other change is the other program's
            next_step="Review it again.",
            details=None,
            outcome="stale",
        ),
        ErrorSpec(
            ErrorCode.LEDGER_CHANGING,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # engine-jobs §7, §11: Try again once the other program has stopped
            # owner, 2026-11-08 ("Reword + state limit"): it blames no one program, since a ledger's own plugin that
            # writes into its files or documents on every load gives it too (engine-jobs §15 "own plugin writes")
            message="Your ledger kept changing while Finzytrack read it (another program, or one of the ledger's own "
            "plugins).",
            data_safe=True,  # a read: nothing was written to the ledger (only the app's cache, never half a mirror)
            next_step="Wait until it stops, then try again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.WRITES_PAUSED,
            ErrorClass.CONFLICT,
            retryable=False,
            # never "did not save": the change may be on disk until Reopen undoes it (step-back area review F3)
            message="Finzytrack could not finish saving a change, so saving is paused in this workspace.",
            data_safe=False,  # an unfinished save may be half-applied until Reopen undoes it (§6.6)
            # both causes of §11 (S0068 verifier r1 F5): no undo is promised when `file` is set (`created_path_taken`)
            next_step=(
                "Reopen the workspace so Finzytrack can check your files. It undoes the unfinished change, "
                "or asks you about a file it was creating."
            ),
            details=WritesPausedDetails,
            outcome="unknown",
        ),
        ErrorSpec(
            ErrorCode.CHANGE_NOT_SAVED,
            ErrorClass.CONFLICT,
            retryable=False,  # most reasons need the user to change something first; the text says what
            message="Finzytrack did not save your change.",
            data_safe=False,  # "unchanged" is said only after a re-hash (`details.unchanged`, §11)
            next_step="Follow the steps shown, then try again.",
            details=ChangeNotSavedDetails,
            outcome="not_saved",
        ),
        # S0117 (BL-0106; ARCHITECTURE §6.1): the write contract. Every refusal below happens before the save writes
        # anything, so each says the change was not saved, and none says "unchanged": that is said only after a
        # re-hash (engine-jobs §11), and another program may have changed the ledger meanwhile.
        ErrorSpec(
            ErrorCode.ACK_REQUIRED,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the user decides: Save anyway or Cancel (ADR-0067)
            # S2000 round 2 (verifier W3): a plan may list only Finzytrack's advice, which adds no ledger error
            message="This change has new errors or advice to accept, so Finzytrack did not save it yet.",
            data_safe=True,  # nothing of this change was written
            # S0317 (verifier V1-F2): one text true for the window (its review's save) and an agent (its acknowledged
            # keys), never a window button's name: an agent relays it
            next_step=(
                "Check the new errors and advice listed. To save the change anyway, accept them and save it again."
            ),
            details=AckRequiredDetails,
            outcome="not_saved",
        ),
        # S0236 (INV-15; shared-layer §2.7): a propose that names an account the ledger does not declare is refused
        # before anything is planned; Finzytrack never creates an account the user has not approved. S0325: a read of
        # one account (`accounts.get`) that the ledger does not have answers it too, so the words fit both
        ErrorSpec(
            ErrorCode.ACCOUNT_UNKNOWN,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same accounts are unknown the next time
            message="Your ledger does not have this account. Nothing was changed.",
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step="Use one of your ledger's accounts, or open the new account first.",
            details=AccountUnknownDetails,
            see="accounts_list",
        ),
        ErrorSpec(
            ErrorCode.PAD_NOT_OFFERED,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the account, the check or the later checks are the same the next time
            # S2000 round 2 (verifier W1): one text true for every reason (`why`): the account may hold nothing
            message=(
                "Pad is not offered for this check: a pad could add units of shares, funds or metals with no cost."
                " Nothing was changed."
            ),
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Record the balance check without a pad, and record what happened as transactions.",
            details=PadNotOfferedDetails,
            # S2000: Investments' holdings reconciliation (its own tool) is not built yet
            see=None,
        ),
        ErrorSpec(
            ErrorCode.EARLIER_PAD_FILLS_SECURITY,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same pad fills it the next time too
            # S2000 fix round 3 (verifier X1): Beancount's older, still active pad fills the new check, no pad asked
            message=(
                "An earlier pad on this account would meet this check with units of shares, funds or metals, with no"
                " cost. Nothing was changed."
            ),
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Change or remove that pad first (the details name its date and source), then record the check.",
            details=EarlierPadFillsSecurityDetails,
            see=None,
        ),
        ErrorSpec(
            ErrorCode.PAD_AMBIGUOUS,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the two pads are the same the next time
            # S2006 fix round 2 (owner, 2026-12-30: "option 2"): the change touches a pad that another pad of the
            # account matches by date and source, before or after it; Beancount's fills cannot say which pad is which
            # verifier round 3, V3-4: true for both cases (a twin exists now; the change would make one)
            message=(
                "Two pads of this account have, or would have, the same date and source, so Finzytrack cannot tell"
                " them apart. Nothing was changed."
            ),
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step=(
                "Choose another day or source, or change the other pad first (the details name the date and source)."
            ),
            details=PadAmbiguousDetails,
            see=None,
        ),
        ErrorSpec(
            ErrorCode.PAD_FILLS_UNKNOWN,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the ledger says the same the next time
            # S1070 (broad review BR-8; owner triage 2026-12-31, "Yes"): Beancount's padding names its pad and check by
            # place, date, accounts and commodity only; two entries at one place (a `lineno:` or `filename:` metadata
            # line, a plugin's entries) or no check at that place leave what a pad fills unknown, so the change is not
            # guessed. Fix round 1 (verifier V6): words true of each of those cases
            message="Finzytrack cannot tell which balance check a pad fills here. Nothing was changed.",
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step=(
                "This happens when balance checks or pads carry lineno or filename metadata lines, or when a plugin"
                " adds or changes them. Remove those lines, then try again."
            ),
            details=None,
            see=None,
        ),
        ErrorSpec(
            ErrorCode.CHECK_DOES_NOT_AGREE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the ledger and the check are the same the next time
            # S2003 (ADR-0076 decision 5): an AI records a balance check only when the ledger already agrees; a failing
            # check ("Save anyway") is the window's. One text for every kind of failure (the generic-cause rule)
            message=(
                "Your ledger does not agree with this balance check, and an AI may record a check only when it does."
                " Nothing was changed."
            ),
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step=(
                "Find and fix the difference first, or record the check yourself in Finzytrack, where you can save it"
                " anyway."
            ),
            details=None,
            see=None,
        ),
        ErrorSpec(
            ErrorCode.EDIT_SENT_TO_ADD,
            ErrorClass.INVALID,
            retryable=False,
            message="This tool only adds a new transaction, and the request has fields that name an existing one.",
            data_safe=True,  # refused before the input was read: nothing was prepared or written
            # S0333 round 1 (verifier V1): the input cannot tell a new transaction copied from a listed one from an
            # edit, so the next step leaves both open and names every key the refusal reads (the guidance check)
            next_step="If this is a new transaction, send it again without id, transaction_id, content_hash, "
            "key_digest or target. To change an existing transaction, use transactions_propose_edit.",
            details=None,
            see="transactions_propose_edit",  # S1013 (BL-0627): the edit tool
        ),
        ErrorSpec(
            ErrorCode.ACK_UNEXPECTED,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,
            # S0117 round 1 (verifier V2): ACK_REQUIRED's words ("adds new errors") are false when none is listed
            message=(
                "This change has no new errors or advice to accept, but the request accepted some, so Finzytrack did"
                " not save it."
            ),
            data_safe=True,  # nothing of this change was written
            next_step="Preview the change again.",
            details=None,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same request makes the same text
            message="Finzytrack did not save this change, because the text it would write is not exactly the change "
            "you asked for.",
            data_safe=True,  # refused at the preview: nothing was written
            next_step="Copy the diagnostics and report a problem.",
            details=ContractStepDetails,
        ),
        ErrorSpec(
            ErrorCode.WRITE_REFUSED_CHECK_FAILED,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # a check that could not run on this ledger fails the same way again (INV-22)
            message="Finzytrack could not check this change, so it did not save it.",
            data_safe=True,  # refused before the save: nothing was written
            next_step="Copy the diagnostics and report a problem.",
            details=ContractStepDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,
            message="This change would edit an encrypted file. Finzytrack never changes encrypted files, so it did "
            "not save the change.",
            data_safe=True,  # refused at the preview, the confirm or the save's step 0, each before any write
            next_step="Make this change with the tools you use for that encrypted file.",
            details=EncryptedFileDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.LEDGER_FILE_TOO_LARGE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same file is as large the next time
            # S0120 (ADR-0008 amendment of 2026-11-15): the preview's answer, which carries the file's new text, would
            # pass the protocol's 256 MiB guard; the engine refused to send it
            message="A file this change edits is too large for Finzytrack to edit, so it did not save the change.",
            data_safe=True,  # refused at the preview: nothing was written
            next_step="Split the file into smaller files with Beancount's include directive, then try again.",
            details=None,  # the engine's refusal names no file
        ),
        ErrorSpec(
            ErrorCode.CHANGE_TOO_LARGE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same change is as large the next time
            # S1060 (BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1): the change's activity-list record, without its
            # list, would pass the record's bound less the apply's room; refused at the preview, no plan kept. No
            # outcome: only `changes.apply`'s codes carry one (S1052), and the apply's backstop is TRAIL_UNAVAILABLE
            message="Too large to save as one change, so it was not saved.",  # round 1, RT1-F2
            data_safe=True,  # refused at the preview: nothing was written
            next_step="Save it in parts: make several smaller changes.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.UNDO_TOO_LARGE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,  # the same undo is as large the next time
            # S1060 round 1 (RT1-F3, V1): CHANGE_TOO_LARGE for an undo's plan, whose next step must be true for an undo:
            # one undo is one change and cannot be made in parts. No outcome, as CHANGE_TOO_LARGE
            message="This change is too large to undo in one step, so it was not undone.",
            data_safe=True,  # refused at the preview: nothing was written
            next_step="Finzytrack cannot undo it in parts. Change the transactions back yourself, a few at a time.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.PLAN_EXPIRED,
            ErrorClass.NOT_FOUND,
            retryable=False,  # the preview is gone: a new one is needed
            # S0117 round 1 (red team RT-F2): "this time" is true however the plan went; a plan this session saw
            # confirmed is PLAN_ALREADY_CONFIRMED instead (`PlanStore.used`)
            message="This preview is no longer available, so Finzytrack did not save the change this time.",
            data_safe=True,  # this request wrote nothing
            next_step="Preview the change again.",  # S0117 round 3 (V-R3-5): never confirmed, so nothing saved it
            details=None,  # expired, let go, dropped by a switch, or another workspace's: one answer for all
            outcome="stale",
        ),
        ErrorSpec(
            ErrorCode.PLAN_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            # S0117 rounds 2 and 3 (red team RT2-F2, verifier V-R2-3, V-R3-5): an id this run does not know (a restart,
            # or long ago): an earlier confirm may have saved it; never invite a second write (BL-0268)
            message="Finzytrack does not know this preview, so it did not save the change this time.",
            data_safe=True,  # this request wrote nothing
            next_step="Check your ledger first: an earlier confirm may have saved this change.",
            details=None,
            # S1052 round 1 (V1, RT H-1): a re-send after a restart, or after the store forgot the plan, may follow an
            # apply that saved it. Since S1054 (BL-1153; owner, 2026-12-29: "Look up; miss = can't tell (Rec.)")
            # `changes.apply` answers such a plan from the trail when its record is found, so this code is a miss:
            # the trail keeps only its newest changes, so the change may still have been saved
            outcome="unknown",
        ),
        # S0286 (BL-0476; S0269 verifier F3; INV-13): an AI caller applies only a plan it proposed itself; the window
        # applies any (ADR-0033). Answered before the repeat, the confirm's checks and the claim
        ErrorSpec(
            ErrorCode.PLAN_NOT_PROPOSED_BY_CALLER,
            ErrorClass.FORBIDDEN,
            retryable=False,  # the same call is refused while the plan is held or remembered
            message="This plan was proposed by someone else. Only they can apply it.",
            data_safe=True,  # refused before anything ran: nothing was saved
            next_step="Propose the change yourself, then apply your own plan.",
            details=None,  # never says who proposed it
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.PLAN_ALREADY_CONFIRMED,
            ErrorClass.CONFLICT,
            retryable=False,  # a retry, a double click or a second tab: the first confirm's answer is the one to read
            # S0117 round 2 (red team RT2-F3): the plan is taken when its job starts, so the first confirm may have been
            # refused after that: "sent to be saved" is true either way
            message="This change was already sent to be saved.",
            data_safe=True,  # this request wrote nothing; the first confirm's own answer says what it did
            next_step="Check your ledger before you preview it again.",
            details=None,
            # S1052 round 1 (M-1): an earlier apply claimed the plan; its own answer says what it did
            outcome="unknown",
        ),
        ErrorSpec(
            ErrorCode.PREVIEW_STALE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This preview is out of date, so Finzytrack did not save the change.",
            data_safe=True,  # nothing of this change was written
            next_step="Preview the change again.",
            details=None,
            outcome="stale",
        ),
        # S0238 (shared-layer §2.4 item 4, T7, T8): the activity trail's pending record is written before the save; when
        # it cannot be, nothing is saved (every apply has its record, ADR-0073 decision 3)
        ErrorSpec(
            ErrorCode.TRAIL_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the plan was used: a new preview is needed
            message="Finzytrack could not record this change in its activity list, so it did not save it.",
            data_safe=True,  # refused before the save: nothing was written
            # S0240 round 3 (F3): generic (IMP-0078); free space is one cause among others (a place past the bound)
            next_step="Preview the change again. If it keeps happening, check that your disk has free space, or copy "
            "the diagnostics and report a problem.",
            details=None,
            outcome="not_saved",
        ),
        # S0238 round 1 (F2): a change id this session did not issue here and this workspace's trail has no record of
        # (another workspace's, an earlier run's whose records are gone, a folder from another machine): "no record"
        # proves "not saved" only for an id issued here, so it is told as not found, never "not applied"
        ErrorSpec(
            ErrorCode.CHANGE_NOT_FOUND,
            ErrorClass.NOT_FOUND,
            retryable=False,  # the same id is unknown the next time
            message="This workspace has no record of that change.",
            data_safe=True,  # a read: nothing was written
            next_step="Check the change's id and the workspace it was made in.",
            details=None,
            outcome="unknown",
        ),
        # S0240 (BL-0409; S0238 round 1's V1 for the list): a trail folder that is there but cannot be opened or
        # listed hides its changes, so the list is refused, never answered empty or shorter
        ErrorSpec(
            ErrorCode.TRAIL_UNREADABLE,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a descriptor or an I/O error just now may pass
            message="Finzytrack could not read its activity list.",
            data_safe=True,  # a read: nothing was written
            # S0240 round 4 (V4-6): generic; a lasting folder or permission problem is not mended by a restart
            next_step="Try again in a moment. If it keeps happening, copy the diagnostics and report a problem.",
            details=None,
        ),
        # S0240 round 3 (owner, 2026-12-05: "Atomic + way out now"): a change record in the trail is damaged; the list
        # stays refused until it is set aside (`changes.set_aside_damaged`), so waiting does not help
        ErrorSpec(
            ErrorCode.TRAIL_RECORDS_DAMAGED,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the record stays damaged until it is set aside
            message="Finzytrack cannot show its activity list: a change record in it is damaged.",
            data_safe=True,  # a read: nothing was written
            next_step="Set aside the damaged change records, then show the list again.",
            details=None,
        ),
        # S0240 round 3: the set-aside could not move every damaged change (a folder or a move failed); each one moved
        # stays moved and nothing is deleted
        ErrorSpec(
            ErrorCode.TRAIL_SET_ASIDE_FAILED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # an error just now may pass
            message="Finzytrack could not set aside every damaged change record.",
            data_safe=True,  # records are moved, never deleted
            next_step="Try again. If it keeps happening, restart Finzytrack and try again.",
            details=None,
        ),
        # S0240 round 2 (owner, 2026-12-05: "Fail closed (Recommended)"): a change is numbered from its whole trail;
        # when a pending record of it cannot be read the save job refuses before the pending record, so nothing is
        # saved (round 3: the way out is to set the damaged records aside)
        ErrorSpec(
            ErrorCode.TRAIL_RECORD_UNREADABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the plan was used: a new preview is needed
            message="Finzytrack could not read a change record in its activity list, so it did not save this change.",
            data_safe=True,  # refused before the pending record and the save: nothing was written
            next_step="Set aside the damaged change records, then preview the change again.",
            details=None,
            outcome="not_saved",
        ),
        # S0267 (S-W2 W2c, BL-0452; shared-layer §3.3; S-U2 Part A "Undo"): `changes.propose_undo`'s refusals. Each is
        # answered before anything is planned or written; the texts are S-U2's or the owner's (2026-12-08)
        ErrorSpec(
            ErrorCode.CHANGE_NOT_APPLIED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Nothing to undo: this change was not saved.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="Choose a change that was saved.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_NOT_SETTLED,
            ErrorClass.CONFLICT,
            # a save still running settles in seconds, so a retry may pass; a cut-off change that stays unknown or a
            # set-aside record never settles, so the next step says what to do then (S0267 round 1, V5)
            retryable=True,
            message="Finzytrack cannot tell yet whether this change, or a change after it, was saved.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="Try again in a moment. If it keeps happening, undo the change by hand.",
            details=ChangeNotSettledDetails,
            see="changes_get",
        ),
        ErrorSpec(
            ErrorCode.CHANGE_RECORDED_BY_NEWER,
            ErrorClass.CONFLICT,
            retryable=False,
            message="A newer version of Finzytrack recorded this change.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="Open it in the newer Finzytrack to undo it.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_FOLLOWED_BY_NEWER,
            ErrorClass.CONFLICT,
            # S0300 (BL-0465; owner, 2026-12-08, S0267 policy 4: "Specific reason now (Cleanest)"): a later record this
            # build cannot read may be an undo of the change, so only the newer build can tell; it never passes here
            retryable=False,
            message="A newer version of Finzytrack recorded a later change.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="Open it in the newer Finzytrack to undo it.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_IS_AN_UNDO,
            ErrorClass.CONFLICT,
            retryable=False,  # the owner's scope (2026-12-07): an undo is never undone
            message="An undo cannot be undone.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="To get the change back, apply it again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_ALREADY_UNDONE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Already undone.",
            data_safe=True,  # a refusal before planning: nothing was written
            next_step="Nothing more to do. To see the undo, open it in Activity.",
            details=ChangeAlreadyUndoneDetails,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_TOUCHED_LATER,
            ErrorClass.CONFLICT,
            retryable=False,
            message="A later change edited these transactions.",
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Undo it first.",
            details=ChangeTouchedLaterDetails,
            see="changes_propose_undo",
        ),
        # policy 6 (owner, 2026-12-08: "Honest refusal now (Cheapest, Recommended)"): a later change the engine names
        # cannot itself be undone (already undone, or an undo), so "undo it first" would be a dead end (BL-0467)
        ErrorSpec(
            ErrorCode.CHANGE_TOUCHED_LATER_UNDONE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="A later change edited these transactions and was undone since.",
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Undo this change by hand.",
            details=ChangeTouchedLaterDetails,
        ),
        ErrorSpec(
            ErrorCode.CHANGE_CHANGED_OUTSIDE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This file was changed outside Finzytrack since.",  # owner, 2026-12-08 (S0262)
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Undo it by hand.",
            details=UndoFileDetails,
        ),
        ErrorSpec(
            ErrorCode.UNDO_ORDER_UNKNOWN,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Finzytrack cannot tell the order these entries stood in.",  # owner, 2026-12-08 (ADR-0074)
            data_safe=True,  # refused before any plan was kept: nothing was written
            next_step="Undo it by hand.",
            details=UndoFileDetails,
        ),
        ErrorSpec(
            ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER,
            ErrorClass.FORBIDDEN,
            retryable=False,
            message="Finzytrack is still testing this kind of change, so it saves it only in a test copy of a "
            "workspace.",
            data_safe=True,  # refused before the save: nothing was written
            next_step="Make the change in a test copy of your workspace.",
            details=UnpromotedDetails,
            outcome="not_saved",
        ),
        # S0173: the open's failed phases (ADR-0019), first reported by the boot's `GET /api/boot` as its target's
        # problem; the open's route (BL-0102, BL-0154) raises them with the same details
        ErrorSpec(
            ErrorCode.LEDGER_UNAVAILABLE,
            ErrorClass.CONFLICT,
            retryable=True,  # a drive reconnected or a sync finished: Retry opens it
            # round 1 (F8): the outcome only; the reason's cause sentence and next step say why (`app.boot.text`)
            message="Finzytrack cannot open this workspace.",
            data_safe=False,  # the ledger may be missing: Finzytrack cannot say it is safe
            next_step="Read the details, then press Retry or choose the folder of your workspace.",
            details=LedgerUnavailableDetails,
        ),
        ErrorSpec(
            ErrorCode.WS_CONFIG_INVALID,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Finzytrack cannot open this workspace because its workspace file is damaged.",
            data_safe=True,  # nothing was written; the ledger files are not touched
            next_step="Put back the file .finzytrack/workspace.json from a backup, or open another workspace.",
            details=WsConfigInvalidDetails,
        ),
        ErrorSpec(
            ErrorCode.NEWER_WORKSPACE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This workspace was set up by a newer version of Finzytrack.",
            data_safe=True,  # nothing was read past the version check, nothing written (INV-17)
            next_step="Update Finzytrack to open it, or open another workspace.",
            details=NewerWorkspaceDetails,
        ),
        ErrorSpec(
            ErrorCode.RECOVERY_BLOCKED,
            ErrorClass.CONFLICT,
            retryable=True,  # Retry runs recover-all again (engine-jobs §9.1 step 6, §9.2)
            # round 1 (F2): said only where a journal was found; recover-all that never listed has its own outcome
            # (`app.boot.text.NOT_CHECKED`)
            message="Finzytrack cannot open this workspace yet: a change that was not finished could not be undone.",
            data_safe=False,  # a file may hold part of an unfinished save
            next_step="Read the details, then press Retry.",
            details=RecoveryBlockedDetails,
        ),
        # S0183 (BL-0341): the app's own phases (ADR-0019 `assess_app`), for the workspace registry `workspaces.json`.
        # It is read once at start, so nothing in the running app can fix it: never retryable, and the next step ends
        # by opening Finzytrack again. No workspace opens while it is refused; the file is never changed (S0182).
        ErrorSpec(
            ErrorCode.APP_CONFIG_INVALID,
            ErrorClass.CONFLICT,
            retryable=False,
            # verifier V1: the outcome only; the reason's cause says why (a file with unknown fields is not damaged)
            message="Finzytrack cannot open any workspace: it cannot use its list of workspaces.",
            data_safe=False,  # left false: the list's own state is not known (verifier V2)
            next_step="Put back workspaces.json from a backup, or move it to another folder to start with an empty "
            "list. Then open Finzytrack again.",
            details=AppConfigInvalidDetails,
        ),
        ErrorSpec(
            ErrorCode.NEWER_APP_STATE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Finzytrack cannot open any workspace: its list of workspaces is from a newer version.",
            data_safe=True,  # nothing was written (INV-17) and nothing is damaged
            next_step="Update Finzytrack. Or put back workspaces.json from a backup made by this version, then open "
            "Finzytrack again.",
            details=NewerAppStateDetails,
        ),
        ErrorSpec(
            ErrorCode.APP_CONFIG_UNREADABLE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Finzytrack cannot open any workspace: it could not read its list of workspaces.",
            data_safe=False,  # a disk error may have damaged it
            next_step="Check that Finzytrack may read workspaces.json and that the disk works. Then open Finzytrack "
            "again.",
            details=AppConfigUnreadableDetails,
        ),
        ErrorSpec(
            ErrorCode.WORKSPACE_NOT_OPENED,
            ErrorClass.CONFLICT,
            retryable=False,  # the same ledger, folder or registry refuses the same way (the cause says what to change)
            message="Finzytrack cannot open this workspace.",
            data_safe=True,  # the open writes no ledger byte (INV-30): only the app's cache, never half a mirror
            next_step="Follow the steps shown, then open Finzytrack again.",
            details=WorkspaceNotOpenedDetails,
        ),
        ErrorSpec(
            ErrorCode.OPEN_UNDER_WAY,
            ErrorClass.CONFLICT,
            retryable=True,  # once the start or the switch under way has ended (engine-jobs §9.1; S0188)
            message="Finzytrack is already opening a workspace.",
            data_safe=True,  # refused before anything: nothing was closed, recovered or written
            next_step="Wait until it has finished, then try again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.SWITCH_BROKEN,
            ErrorClass.CONFLICT,
            retryable=False,  # only a restart ends it (the switch's fail-stop; S0188 round 2, ADR-0063 2026-11-30)
            message="Something went wrong inside Finzytrack. The switch did not finish.",
            data_safe=True,  # this request was refused before anything: nothing was closed, recovered or written
            next_step="Quit Finzytrack and open it again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CONFIRMATION_CHANGED,
            ErrorClass.CONFLICT,
            retryable=False,  # the same confirmation stays out of date: the screen must be read again (S0191)
            message="What you confirmed has changed since you looked at it, so Finzytrack did not do it.",
            data_safe=True,  # refused before anything: nothing was closed, recovered, kept or deleted
            next_step="Look at the screen again, then choose again.",
            details=None,
        ),
        # S0194 (BL-0115; ADR-0040 amendment of 2026-11-30): the caller gate (`app.api.callers`), before any route
        ErrorSpec(
            ErrorCode.CALLER_NOT_ALLOWED,
            ErrorClass.FORBIDDEN,
            retryable=False,  # the same request is refused again: only the window's own requests pass
            message="This request did not come from the Finzytrack window, so Finzytrack refused it.",
            data_safe=True,  # refused before the container or the body was touched: nothing read, nothing run
            next_step="If you see this in Finzytrack, restart it.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.REQUEST_TOO_LARGE,
            ErrorClass.INVALID,
            retryable=False,
            message="This request is too large for Finzytrack.",
            data_safe=True,  # refused before any route ran
            next_step="Reload the window. If it happens again, report a problem.",
            details=None,
        ),
        # S2500 (B-core B.3, B.11): `dashboards.validate`'s refusals of the recipe as a whole
        ErrorSpec(
            ErrorCode.RECIPE_TOO_LARGE,
            ErrorClass.INVALID,
            retryable=False,
            message="This dashboard recipe is too large for Finzytrack to read.",
            data_safe=True,  # a check: nothing is read or written
            next_step="Make the recipe smaller, for example by splitting it into two dashboards.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.FORMAT_NEWER,
            ErrorClass.INVALID,
            retryable=False,
            message="This dashboard was saved by a newer version of Finzytrack.",
            data_safe=True,  # a check: nothing is read or written
            next_step="Update Finzytrack to run or edit it.",
            details=None,
        ),
        # S2502 (B-core B.11 `dashboards.catalog`): a section or an entry the catalog does not have
        ErrorSpec(
            ErrorCode.CATALOG_SECTION_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="The dashboard catalog has no section of that name.",
            data_safe=True,  # a read of our own catalog
            next_step="Ask for the catalog without a section to see its sections.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CATALOG_ENTRY_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="That section of the dashboard catalog has no entry of that name.",
            data_safe=True,  # a read of our own catalog
            next_step="Ask for the section without a name to see its entries.",
            details=None,
        ),
        # S2505 (B-core B.11, BC4): the store's reads (`dashboards.list`, `get`, `validate {id}`)
        ErrorSpec(
            ErrorCode.DASHBOARD_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="This workspace has no dashboard with that id.",
            data_safe=True,  # a read: nothing is written
            next_step="List the dashboards to see their ids.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.NOT_SHIPPED,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="Finzytrack ships no dashboard with that id.",
            data_safe=True,  # a read: nothing is written
            next_step="Ask for the dashboard without the shipped version, or list the dashboards.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.TOO_MANY_DASHBOARDS,
            ErrorClass.CONFLICT,
            retryable=False,
            message="The workspace's dashboards folder holds more than 256 files, more than Finzytrack reads.",
            data_safe=True,  # refused before any file was read: nothing is written
            next_step="Move some files out of the folder .finzytrack/dashboards in the workspace, then try again.",
            details=None,
        ),
        # S2513 (B-core B.9, BC18): `dashboard_themes.list`
        ErrorSpec(
            ErrorCode.TOO_MANY_THEMES,
            ErrorClass.CONFLICT,
            retryable=False,
            message="The workspace's dashboard-themes folder holds more than 256 files, more than Finzytrack reads.",
            data_safe=True,  # refused before any file was read: nothing is written
            next_step="Move some files out of the workspace's folder .finzytrack/dashboard-themes, then try again.",
            details=None,
        ),
        # S2514 (B-core B.7, B.11, BC6a): `dashboards.run`, a read (no outcome of a save, S1052)
        ErrorSpec(
            ErrorCode.RECIPE_INVALID,
            ErrorClass.INVALID,
            retryable=False,
            message="This dashboard cannot run: its recipe has a mistake.",
            data_safe=True,  # refused before any query ran
            next_step="Correct the mistakes in the details, then run it again.",
            details=RecipeInvalidDetails,
            see="dashboards_validate",  # B-core B.11 (S2520)
        ),
        ErrorSpec(
            ErrorCode.WIDGET_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="This dashboard has no card with that id.",
            data_safe=True,  # a read: nothing is written
            next_step="Read the dashboard to see its cards' ids.",
            details=None,
        ),
        ErrorSpec(  # S2520 V4: an AI app's `dashboards.run`; no mistake of the recipe's
            ErrorCode.ANSWER_TOO_LARGE,
            ErrorClass.INVALID,
            retryable=False,
            message="This dashboard's help texts and values are too long for one answer to an AI app.",
            data_safe=True,  # a read: nothing is written
            next_step="Ask for fewer cards at a time: name them in `widgets`.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.RUN_BUSY,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # once one of the runs under way has ended
            message="Finzytrack is already running two dashboards.",
            data_safe=True,  # refused before anything started
            next_step="Wait a moment, then try again.",
            details=None,
        ),
        # S0307 (A-import B.2, J-D1; shared-layer §2.8): no session of this caller has that id (never there, ended,
        # or another caller's: its existence is not told)
        ErrorSpec(
            ErrorCode.SESSION_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="There is no open import with that id. It may have been saved or discarded.",
            data_safe=True,  # nothing was changed
            # S0307 fix round 2 (owner, 2026-12-12): the user may discard an AI's import in the window; the AI says so
            next_step="Start the import again, or list your open imports and use one of them.",
            details=None,
        ),
        # S0307 (A-import B.2 `import.sessions.discard`): its plan was applied and the outcome is not known yet
        ErrorSpec(
            ErrorCode.SESSION_HELD,
            ErrorClass.CONFLICT,
            retryable=True,  # once the outcome is known
            message="This import cannot be changed or discarded while its save has no known outcome.",
            data_safe=True,  # nothing was changed
            next_step="Wait until Finzytrack knows whether the save happened, then try again.",
            details=None,
        ),
        # S0307 fix round 3 (RT2-3; owner, 2026-12-13): a stage's request id sent again with another request; the first
        # call's answer is that request's only, so the caller is told, never answered as if this one had applied
        ErrorSpec(
            ErrorCode.REQUEST_ID_REUSED,
            ErrorClass.INVALID,
            retryable=False,  # the same id never works for this request
            message="This request id was already used for another request, so Finzytrack did not run this one.",
            data_safe=True,  # nothing was changed
            next_step="Send this request again with a new request id.",
            details=None,
        ),
        # S1500 (shared-layer §4.3, B-J15; BL-0498 part 4): the one code of the read-by-path port
        ErrorSpec(
            ErrorCode.FILE_UNREADABLE,
            ErrorClass.INVALID,
            retryable=False,  # the same path is refused the same way until the file changes
            message="Finzytrack could not read this file.",
            data_safe=True,  # nothing was read into an import and nothing was written beside the file
            next_step=(
                "Check that the full path names a statement file (OFX, QFX, CSV, XLS or XLSX) you can open, then try "
                "again."
            ),
            details=FileUnreadableDetails,
        ),
        # S1500 (A-import B.2, shared-layer §2.8): the caller holds as many open imports as its bound allows
        ErrorSpec(
            ErrorCode.IMPORT_SESSIONS_FULL,
            ErrorClass.CONFLICT,
            retryable=False,  # until one of them is saved or discarded
            message="You have as many open imports as Finzytrack keeps for you.",
            data_safe=True,  # nothing was changed
            next_step="Finish or discard one of your open imports first.",
            details=None,
        ),
        # S1510 fix round 2 (owner, 2026-12-27: "Same 64 MiB cap (Rec.)"): a fixed byte bound per import
        ErrorSpec(
            ErrorCode.IMPORT_TOO_LARGE,
            ErrorClass.CONFLICT,
            retryable=False,  # until the import is saved or discarded
            # S1516: said of a file and of an edit alike
            message="This import has reached its size limit of 64 MB, so nothing was added or changed.",
            data_safe=True,  # nothing was changed
            next_step="Save or discard this import first, then go on in a new import.",
            details=ImportTooLargeDetails,
        ),
        # S1500 (A-import Flow 1 step 2; CAP-IMP-OFX-DETECT): no account was given and none holds the file's id
        ErrorSpec(
            ErrorCode.ANCHOR_NEEDED,
            ErrorClass.INVALID,
            retryable=False,
            message="Finzytrack cannot tell which account this statement is for.",
            data_safe=True,  # nothing was read into an import
            next_step="Name the statement's account (an Assets or Liabilities account) and read the file again.",
            details=None,
            see="accounts_list",
        ),
        # S1500 (A-import F8; CAP-IMP-ANCHOR-CHECK): a statement belongs to an account of the balance sheet
        ErrorSpec(
            ErrorCode.ANCHOR_WRONG_KIND,
            ErrorClass.INVALID,
            retryable=False,
            message="A statement or a line of an import is for an Assets or Liabilities account.",
            data_safe=True,  # nothing was read into an import
            next_step="Choose the bank, card or cash account it is for.",
            details=AnchorWrongKindDetails,
            see="accounts_list",
        ),
        # S1500 (CAP-IMP-ANCHOR-CHECK): Beancount refuses a posting outside the account's open and close dates
        ErrorSpec(
            ErrorCode.ANCHOR_NOT_OPEN,
            ErrorClass.INVALID,
            retryable=False,
            message="This account is not open on every date it is used on here.",
            data_safe=True,  # nothing was read into an import
            next_step="Choose another account, or change this account's open or close date first.",
            details=AnchorNotOpenDetails,
            see="accounts_list",
        ),
        # S1500 fix round 2 (RF-4): Beancount refuses a posting in a currency the account's `open` does not list
        ErrorSpec(
            ErrorCode.ANCHOR_WRONG_CURRENCY,
            ErrorClass.INVALID,
            retryable=False,
            message="This account does not take this currency.",
            data_safe=True,  # nothing was read into an import
            next_step=(
                "Check the code where it is stated, the parsing rule's default_currency included: a space around it or "
                "a small letter makes it another code. If it is right, choose another account, or "
                "add the currency to this account's open first."
            ),
            details=AnchorWrongCurrencyDetails,
            see="accounts_list",
        ),
        # S1509 (BL-1500): the statement's currency cannot be told
        ErrorSpec(
            ErrorCode.CURRENCY_NEEDED,
            ErrorClass.INVALID,
            retryable=False,
            message="The currency is not stated, and Finzytrack does not guess it.",
            data_safe=True,  # nothing was read into an import
            next_step=(
                "Name the currency and send it again. For a CSV, XLS or XLSX file you can add default_currency to its "
                "parsing rule instead."
            ),
            details=CurrencyNeededDetails,
        ),
        # S1520 (BL-1564; owner, 2026-12-30): the account's `open` lists no currency, so the books or ISO 4217 decide
        ErrorSpec(
            ErrorCode.CURRENCY_UNKNOWN,
            ErrorClass.INVALID,
            retryable=False,
            message=(
                "Your ledger does not have this currency code, and it is not one of the ISO 4217 codes Finzytrack "
                "knows."
            ),
            data_safe=True,  # nothing was read into an import
            next_step=(
                "Check the code where it is stated: it is compared exactly, so euros are EUR, never eur, with no space "
                "around it. A code of your own, such as reward points, must be in your ledger first: add a commodity "
                "line for it, or list it on an account's open. The list of your commodities does not show a code that "
                "only an account's open, an option or a custom line names, though it is taken."
            ),
            details=CurrencyUnknownDetails,
            see="commodities_list",
        ),
        # S1509 (A-import Flow 1 step 2, IC1): no parsing rule fits the file
        ErrorSpec(
            ErrorCode.RULE_NONE_FITS,
            ErrorClass.INVALID,
            retryable=False,  # until a rule fits or one is named
            message="No parsing rule fits this file.",
            data_safe=True,  # nothing was read into an import
            next_step="Name the parsing rule that reads this file, or make one, and read it again.",
            details=RuleNoneFitsDetails,
        ),
        # S1509 (A-import Flow 1 step 2): several rules fit; never a guess between them
        ErrorSpec(
            ErrorCode.RULE_SEVERAL_FIT,
            ErrorClass.INVALID,
            retryable=False,
            message="More than one parsing rule fits this file.",
            data_safe=True,  # nothing was read into an import
            next_step="Name the parsing rule to use and read the file again.",
            details=RuleSeveralFitDetails,
        ),
        # S1509: the rule named is in no rule file of the workspace
        ErrorSpec(
            ErrorCode.RULE_UNKNOWN,
            ErrorClass.INVALID,
            retryable=False,
            message="There is no parsing rule with this name.",
            data_safe=True,  # nothing was read into an import
            next_step="Check the rule's name (its name key) and try again.",
            details=RuleUnknownDetails,
            see="import_rules_list",
        ),
        # S1509: the rule named cannot be used as it is written
        ErrorSpec(
            ErrorCode.RULE_INVALID,
            ErrorClass.INVALID,
            retryable=False,  # until the rule file is fixed
            message="This parsing rule cannot be used as it is written.",
            data_safe=True,  # nothing was read into an import
            next_step="Fix the rule's key named in the details, then read the file again.",
            details=RuleInvalidDetails,
        ),
        # S1537 (A-import T7): one caller's tries run one at a time, the newest
        ErrorSpec(
            ErrorCode.RULE_TRY_REPLACED,
            ErrorClass.CONFLICT,
            retryable=False,  # sent again at once it would end the newer one
            message="This try was stopped because you started a newer one.",
            data_safe=True,  # a read
            next_step="Only your newest try runs. To try several files or rules, wait for each answer first.",
            details=None,
        ),
        # S1537: a page of a try is never joined to a page of another reading
        ErrorSpec(
            ErrorCode.RULE_TRY_CHANGED,
            ErrorClass.CONFLICT,
            retryable=False,  # the same page marker never fits again
            message="The file, the rule or the currency of its account is not the one this page marker was made for.",
            data_safe=True,  # a read
            next_step="Try the rule again from the first page, without a cursor, and drop the pages you have.",
            details=None,
        ),
        # S1509 (A-import Flow 1 step 2b): the rule does not yet state the export's number of columns
        ErrorSpec(
            ErrorCode.COLUMNS_NOT_CONFIRMED,
            ErrorClass.INVALID,
            retryable=False,  # until the rule states its column_count
            message="The parsing rule does not yet say how many columns this bank's file has.",
            data_safe=True,  # nothing was read into an import
            next_step="Check the proposed number of columns, add it to the rule as column_count, and read it again.",
            details=ColumnsNotConfirmedDetails,
        ),
        # S1500 fix round 1 (V-7): `import.drafts.list` names a source the import does not hold (a wrong id is told
        # apart from a source with no lines)
        ErrorSpec(
            ErrorCode.SOURCE_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="This import holds no file with that source id.",
            data_safe=True,  # a read
            next_step="Use a source_id from this import's files, or leave it out.",
            details=None,
        ),
        # S1516 (A-import B.2, T3): the import's owner changed it since this caller read it (a second tab, a lost
        # answer). No save answers these three, so none states an outcome (S1052)
        ErrorSpec(
            ErrorCode.SESSION_STALE,
            ErrorClass.CONFLICT,
            retryable=True,  # after reading the import again
            message="This import changed since you read it, so it was not changed now.",
            data_safe=True,  # nothing was changed
            next_step="Read the import again, then send your change with its new revision.",
            details=SessionStaleDetails,
            see="import_drafts_list",
        ),
        # S1516: a line named in a change is not in the import (`DRAFT_UNKNOWN` speaks of a draft of changes)
        ErrorSpec(
            ErrorCode.IMPORT_LINE_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="This import does not hold some of the lines you named, so nothing was changed.",
            data_safe=True,  # nothing was changed
            next_step="List the import's lines and use their ids.",
            details=ImportLinesDetails,
            see="import_drafts_list",
        ),
        # S1516 (E11): which posting is the category is not guessed
        ErrorSpec(
            ErrorCode.SEVERAL_CATEGORIES,
            ErrorClass.INVALID,
            retryable=False,
            message="Some of these lines are split over several categories, so nothing was changed.",
            data_safe=True,  # nothing was changed
            next_step="Send the change again without these lines, or name the posting of each with postings.",
            details=ImportLinesDetails,
        ),
        # S1526 (S1515, item 1): what a statement says of a line is never edited; the way out is said
        ErrorSpec(
            ErrorCode.DRAFT_FIELD_READ_ONLY,
            ErrorClass.INVALID,
            retryable=False,
            message=(
                "This line was read from a statement, so its date, account, amount and currency stay as they were "
                "read, and it cannot be removed. Nothing was changed."
            ),
            data_safe=True,  # nothing was changed
            next_step="If the line is wrong, leave it out and add one by hand.",
            details=DraftFieldReadOnlyDetails,
        ),
        # S1518 (T13, JA-9; owner, 2026-12-29: "Ask what the statement says (recommended)"): judged by what is stated,
        # never by the account's type. No save answers these two, so neither states an outcome (S1052)
        ErrorSpec(
            ErrorCode.SIGN_CONTRADICTS_BALANCE,
            ErrorClass.INVALID,
            retryable=False,
            message="The plus and minus of these rows do not fit the statement's balances, so nothing was added.",
            data_safe=True,  # nothing was staged
            next_step=(
                "Compare them with the statement. With sign as_ledger a balance you owe is negative, with flip it is "
                "positive, and the rows follow the same convention. If earlier batches had the wrong sign, discard "
                "the import and send the statement again."
            ),
            details=SignContradictsBalanceDetails,
        ),
        # S1518 (E4): a statement whose balances were checked over all its rows, or a file Finzytrack read
        ErrorSpec(
            ErrorCode.SOURCE_COMPLETE,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This statement is complete, so it takes no more rows and nothing was added.",
            data_safe=True,  # nothing was staged
            next_step="Leave out source_id to add the rows as a statement of their own.",
            details=None,
        ),
        # S1012 (A-transactions B.2.2, shared-layer §2.8): no draft of this caller has that id (never there, discarded,
        # released, or another caller's: its existence is not told)
        ErrorSpec(
            ErrorCode.DRAFT_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="There is no draft of changes with that id. It may have been saved or discarded.",
            data_safe=True,  # nothing was changed
            next_step="Start a new draft, or read your draft without an id to find it.",
            details=None,
        ),
        # S1012: the call named an older revision of the draft than the one on disk
        ErrorSpec(
            ErrorCode.DRAFT_STALE,
            ErrorClass.CONFLICT,
            retryable=True,  # after reading the draft again
            message="This draft changed since you read it, so it was not changed now.",
            data_safe=True,  # nothing was changed
            next_step="Read the draft again, then send your change with its new revision.",
            details=DraftStaleDetails,
        ),
        # S1012 (shared-layer §2.8): one draft per caller; another is never evicted
        ErrorSpec(
            ErrorCode.DRAFTS_FULL,
            ErrorClass.CONFLICT,
            retryable=False,  # until a draft is saved or discarded
            message="You already have a draft of changes in this workspace.",
            data_safe=True,  # nothing was changed
            next_step=(
                "Finish or discard your draft first: read it without an id to find it. A draft made in another "
                "conversation of the same AI app goes after 15 minutes with no call; try again then."
            ),
            details=DraftsFullDetails,
        ),
        # S1012 (owner, 2026-12-18: "Fixed 64 MB cap is fine, go ahead."): a fixed byte bound per draft
        ErrorSpec(
            ErrorCode.DRAFT_TOO_LARGE,
            ErrorClass.CONFLICT,
            retryable=False,  # until steps are saved or the draft is discarded
            message="This draft of changes has reached its size limit of 64 MB, so this change was not added.",
            data_safe=True,  # nothing was changed
            next_step=(
                "Save or discard the draft first. To change many transactions at once, use one step on all matching "
                "transactions instead of listing each one."
            ),
            details=DraftTooLargeDetails,
        ),
        # S1013 round 2 (owner's policy A, 2026-12-18: a proposed draft is final): a save of the draft's plan runs now
        ErrorSpec(
            ErrorCode.DRAFT_HELD,
            ErrorClass.CONFLICT,
            retryable=True,  # once the save has ended
            message="A save of the changes in this draft is running now, so Finzytrack did nothing now.",
            data_safe=True,  # nothing was changed or prepared
            next_step="Wait for the save to end, then try again.",
            details=DraftDetails,
            see="changes_get",
        ),
        # S1013 round 1 (V3): the draft's save landed in this run
        ErrorSpec(
            ErrorCode.DRAFT_SAVED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="The changes in this draft were already saved, so Finzytrack did not prepare them again.",
            data_safe=True,  # nothing was prepared or written
            next_step="Discard this draft: its changes are in your ledger.",
            details=DraftDetails,
            see="transactions_drafts_discard",
        ),
        # S1013 round 2 (owner's policy A): this run cannot tell whether the draft's save landed (an earlier run's)
        ErrorSpec(
            ErrorCode.DRAFT_UNSETTLED,
            ErrorClass.CONFLICT,
            # round 3 (V3-4): a later propose answers the same while this run cannot tell; once the save is settled
            # (a later open settles a save this run left unknown) it may answer DRAFT_SAVED or go ahead, but no retry
            # of this call changes what is known now, so it is not offered as "try again"
            retryable=False,
            message="Finzytrack cannot tell whether the changes in this draft were saved, so it did not prepare them "
            "again.",
            data_safe=True,  # nothing was prepared or written
            next_step="Look for them in Activity. If they are there, discard this draft. If not, and Activity shows no "
            "set-aside records, discard it and make the changes again.",
            details=DraftDetails,
            see="changes_list",
        ),
        # S1013 round 2 (owner's policy A): a proposed draft takes no stage
        ErrorSpec(
            ErrorCode.DRAFT_PROPOSED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This draft was already proposed for saving, so no change can be added to it or taken from it.",
            data_safe=True,  # nothing was changed
            next_step="Save or discard this draft first, then make further changes in a new one.",
            details=DraftDetails,
        ),
        # S1013 (R2-T1): a transaction the change names is not the one the caller read
        ErrorSpec(
            ErrorCode.TARGET_CHANGED,
            ErrorClass.CONFLICT,
            retryable=False,  # the same change names the same old transaction again
            message="A transaction or balance check this change names has changed or is gone since it was read, so "
            "Finzytrack did not prepare the change.",
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step="Read it again and make the change on what it holds now.",
            details=TargetsDetails,
            see="transactions_get",
        ),
        # S1013 (BL-0059): two written transactions answer one reference (S2006: or two balance checks)
        ErrorSpec(
            ErrorCode.TARGET_AMBIGUOUS,
            ErrorClass.CONFLICT,
            retryable=False,
            message="A transaction or balance check this change names matches more than one entry in your ledger, so "
            "Finzytrack did not prepare the change.",
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step="Make this change in your ledger file with another program.",
            details=TargetsDetails,
        ),
        # S1013 (S0330): a plugin's transaction, a file Finzytrack does not edit, a shape refused first
        ErrorSpec(
            ErrorCode.TARGET_NOT_EDITABLE,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,
            message="Finzytrack cannot make this change to a transaction or balance check this change names, so it did "
            "not prepare it.",
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step="Make this change in your ledger file with another program.",
            details=TargetsDetails,
        ),
        # S1074 fix round 3 (the owner's "2", 2027-01-01): the engine would not read one transaction of the change as
        # asked, and the propose found which by itself (`app.transactions.propose`): the save names it
        ErrorSpec(
            ErrorCode.TRANSACTION_NOT_READ,
            ErrorClass.INVALID,
            retryable=False,  # the same change is read the same way the next time
            message="Beancount would not read this transaction as the change asked for.",
            data_safe=True,  # refused while planning: nothing was written
            next_step="Nothing was saved. Check what you changed in it (the amounts, prices, costs and names), then "
            "save again.",
            details=TransactionDetails,  # a propose's refusal: no save was asked, so no outcome of a save
        ),
        # S1013 (INV-21 (c), B-J19): an identity key is set, removed, or removed with its posting
        ErrorSpec(
            ErrorCode.IDENTITY_KEY,
            ErrorClass.CONTRACT_REFUSED,
            retryable=False,
            message="This change would change a key that ties a transaction to an import, so Finzytrack did not "
            "prepare it.",
            data_safe=True,  # refused before any plan was made: nothing was written
            next_step="Leave import-key and the other import keys as they are.",
            details=None,
        ),
        # S1013: every transaction the change names already is as asked
        ErrorSpec(
            ErrorCode.NOTHING_TO_CHANGE,
            ErrorClass.INVALID,
            retryable=False,
            message="Your ledger already is as this change asks, so there is nothing to save.",
            data_safe=True,  # nothing was prepared or written
            next_step="Nothing to do.",
            details=None,
        ),
        # S1012 (INV-22): a draft's files do not read as they were written; refused whole, never half read
        ErrorSpec(
            ErrorCode.DRAFT_UNREADABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # it stays damaged until it is discarded
            message="This draft of changes could not be read.",
            data_safe=True,  # your ledger is not touched by a draft until it is saved
            next_step="Discard this draft. If it keeps happening, copy the diagnostics and report a problem.",
            details=DraftDetails,
        ),
        # S1012 (shared-layer §2.8, the format rule): written by a newer version; never called damaged
        ErrorSpec(
            ErrorCode.DRAFT_NEWER,
            ErrorClass.UNAVAILABLE,
            retryable=False,
            message="This draft of changes was saved by a newer version of the app.",
            data_safe=True,  # nothing was changed
            next_step="Open it with the newer version, or discard it here.",
            details=DraftDetails,
        ),
        # S0307 (INV-22): a session's files do not read as Finzytrack wrote them; refused whole, never half read
        ErrorSpec(
            ErrorCode.SESSION_UNREADABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # it stays damaged until it is discarded
            message="Finzytrack could not read this import's saved work.",
            data_safe=True,  # your ledger is not touched by an import until it is saved
            next_step="Discard this import and read the file again. If it keeps happening, copy the diagnostics and "
            "report a problem.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.CURSOR_STALE,
            ErrorClass.CONFLICT,
            retryable=True,
            message="The list changed since this page was read.",
            data_safe=True,  # a read
            next_step=(
                "Read on with the restart cursor in the details. Rows may have moved: start again to see them all."
            ),
            details=CursorStaleDetails,
        ),
        ErrorSpec(
            ErrorCode.CURSOR_MISMATCH,
            ErrorClass.INVALID,
            retryable=False,
            message="This page marker belongs to another list or other filters.",
            data_safe=True,  # a read
            next_step="Read the list again from its first page, with the same filters for every page.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.QUERY_REFUSED,
            ErrorClass.INVALID,
            retryable=False,
            message="Finzytrack could not run this query.",
            data_safe=True,  # a read-only, confined query (ADR-0016)
            next_step="Read the reason, change the query and run it again.",
            details=QueryRefusedDetails,
        ),
        ErrorSpec(
            ErrorCode.OPERATION_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="Finzytrack has no operation with this name.",
            data_safe=True,  # refused before anything ran
            next_step="Use a name from the list of operations.",
            details=None,
        ),
        # S0232 (shared-layer §2.4, §4.2; the architecture read's T7; T2): the caller policy for outside agents
        ErrorSpec(
            ErrorCode.AGENT_ACCESS_OFF,
            ErrorClass.FORBIDDEN,
            retryable=False,  # the same call is refused until the user turns access on
            message="Finzytrack does not allow AI agents to use it now.",
            data_safe=True,  # refused before anything was read or run
            next_step="Ask the user to open Finzytrack and turn on Allow AI agents in Settings, then try again.",
            details=None,
        ),
        # S0331 (BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §4.1 step 4): an AI app's call that carries
        # no key the list admits now (none, unknown, revoked or blocked); its words are the design's
        ErrorSpec(
            ErrorCode.AGENT_NO_KEY,
            ErrorClass.FORBIDDEN,
            retryable=False,  # the same call is refused until the app is connected with a valid key
            message="This AI app has no valid Finzytrack key.",
            data_safe=True,  # refused before anything was read or run
            next_step="In Finzytrack, open Settings, AI apps, and connect it again.",
            details=None,
            outcome="not_saved",
        ),
        # S1008 (BL-0518 K2; `design/specs/verticals/S-K-ai-app-keys.md` §5, §6): what a key allows. Fixed texts; the
        # key's name, level, limit and minutes are details (S0323 D11: never composed into the words)
        ErrorSpec(
            ErrorCode.AGENT_READ_ONLY,
            ErrorClass.FORBIDDEN,
            retryable=False,  # the same call is refused until the user lets the app make changes
            message="This AI app may only read your ledger.",
            data_safe=True,  # refused before the operation's input, gate or run
            next_step="To let it make changes, open Finzytrack's Settings, AI apps.",
            details=AgentReadOnlyDetails,
            outcome="not_saved",
        ),
        ErrorSpec(
            ErrorCode.AGENT_CHANGE_LIMIT,
            ErrorClass.FORBIDDEN,
            retryable=False,  # not before the minutes in the details have passed (design §6: "not retryable")
            message="This AI app has made as many changes in the last hour as its limit allows.",
            data_safe=True,  # refused before the plan's claim: nothing recorded, nothing saved
            next_step=(
                "Tell the user. It can make changes again after the minutes in the details. To raise the limit, "
                "open Finzytrack's Settings, AI apps."
            ),
            details=AgentChangeLimitDetails,
            outcome="not_saved",
        ),
        # S0248 (BL-0392): the window's "Allow AI agents" could not be saved; agents are off in memory either way
        ErrorSpec(
            ErrorCode.AGENT_SWITCH_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,
            message="Finzytrack could not save the Allow AI agents setting. AI agents are off for now.",
            data_safe=True,  # no ledger byte is touched; only the app's own setting file
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        # S0323 (BL-0518, K1a; `design/specs/verticals/S-K-ai-app-keys.md` §3): the window's AI app key operations
        # (routes until S1038)
        ErrorSpec(
            ErrorCode.AGENT_KEYS_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the file is damaged, newer, unreadable or shared until the user acts and restarts
            message="Finzytrack cannot use its list of AI app keys, so no AI app key works now.",
            data_safe=True,  # the list is never rewritten in this state; no ledger byte is touched
            next_step="Open Settings, AI apps, to see why.",
            details=AgentKeysUnavailableDetails,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEYS_FULL,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Finzytrack keeps at most 50 AI app keys, revoked ones included.",
            data_safe=True,  # refused before anything was written
            next_step="Remove a revoked key first.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_NAME_TAKEN,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Another AI app key already has this name.",
            data_safe=True,  # refused before anything was written
            next_step="Choose another name.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_UNKNOWN,
            ErrorClass.NOT_FOUND,
            retryable=False,
            message="Finzytrack has no AI app key with this id.",
            data_safe=True,  # refused before anything was written
            next_step="Read the list of AI apps again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_REVOKED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="This AI app key is revoked, so it cannot be changed.",
            data_safe=True,  # refused before anything was written
            next_step="To connect the app again, give it a new key.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_NOT_REVOKED,
            ErrorClass.CONFLICT,
            retryable=False,
            message="Only a revoked AI app key can be removed.",
            data_safe=True,  # refused before anything was written
            next_step="Revoke the key first.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEYS_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a write of the list that failed just now may pass
            message="Finzytrack could not save its list of AI app keys. Nothing changed.",
            data_safe=True,  # the write failed before its rename: the old list is on disk; no ledger byte is touched
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_BLOCKED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a write of the list that failed just now may pass
            message=(
                "Not saved: Finzytrack could not save the change to this AI app's key. The app is blocked until "
                "Finzytrack restarts. It may then connect again, as before the change."
            ),
            data_safe=True,  # the write failed before its rename: the old list is on disk; no ledger byte is touched
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AGENT_KEY_REVOKE_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            # S0323 round 1 (red team RT-4): a revoke's own words, so nobody reads a failed revoke as done
            retryable=True,  # a write of the list that failed just now may pass
            message=(
                "Not revoked: Finzytrack could not save the revoke. The app is blocked until Finzytrack restarts, "
                "but then its key works again."
            ),
            data_safe=True,  # the write failed before its rename: the old list is on disk; no ledger byte is touched
            next_step=(
                "Revoke the key again now. If it keeps failing, check that Finzytrack's app data folder can be written."
            ),
            details=None,
        ),
        # S1506 (A-email-import EM0; B.5 row "Secrets"): `secrets.set` and `secrets.clear`, the window's alone
        ErrorSpec(
            ErrorCode.SIGN_INS_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the file stays damaged, newer, unreadable or shared until the user acts
            message="Not saved: Finzytrack cannot use the passwords it keeps for this workspace on this computer.",
            data_safe=True,  # the file is never rewritten in this state; no ledger byte is touched
            next_step="Copy the diagnostics and report a problem.",
            details=SignInsUnavailableDetails,
        ),
        ErrorSpec(
            ErrorCode.SIGN_IN_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a write that failed just now may pass
            message="Not saved: Finzytrack could not save the password. Nothing changed.",
            data_safe=True,  # the write failed before its rename: the old file is on disk; no ledger byte is touched
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.SIGN_INS_FULL,
            ErrorClass.CONFLICT,
            retryable=False,  # S1506 round 1 (F-3): the file keeps at most 256 entries and 64 KiB
            message="Not saved: Finzytrack keeps no more passwords for this workspace on this computer.",
            data_safe=True,  # refused before anything was written
            next_step="Remove a password no rule uses any more, then try again.",
            details=None,
        ),
        # S1508 (L-assistant AI0a2; ADR-0021 amendment of 2026-12-19): the AI provider's settings and calls, the
        # window's alone
        ErrorSpec(
            ErrorCode.AI_NOT_SET_UP,
            ErrorClass.CONFLICT,
            retryable=False,  # until the window sets the provider up
            message="The AI Assistant is not set up.",
            data_safe=True,  # refused before anything was sent or written
            next_step="Choose a provider, its address and a model in Settings, AI Assistant.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AI_FAILED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # the service may answer on another try
            message="The AI service did not answer as expected. Nothing was changed.",
            data_safe=True,  # a provider call writes nothing; the caps are recorded only on a success
            next_step="Read the reason, check the provider's address, key and model, then try again.",
            details=AiFailedDetails,
        ),
        ErrorSpec(
            ErrorCode.PROVIDER_URL_INSECURE,
            ErrorClass.INVALID,
            retryable=False,
            message="Not saved: Finzytrack sends to an http address only on this computer.",
            data_safe=True,  # refused before anything was written or sent
            next_step="Use https, or http to 127.0.0.1 or localhost for a model on this computer.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.HEADER_NAME_INVALID,
            ErrorClass.INVALID,
            retryable=False,
            message="Not saved: this is not a request header Finzytrack can send.",
            data_safe=True,  # refused before anything was written
            next_step="Use a header name of letters, digits and dashes that Finzytrack does not set itself.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AI_HEADERS_FULL,
            ErrorClass.CONFLICT,
            retryable=False,  # at most 16 request headers per address
            message="Not saved: Finzytrack keeps at most 16 request headers.",
            data_safe=True,  # refused before anything was written
            next_step="Remove a request header you no longer need, then try again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AI_ADDRESS_QUESTION,
            ErrorClass.CONFLICT,
            retryable=False,  # until the window answers the question
            message="The key and request headers are saved for another address. Nothing was saved or sent.",
            data_safe=True,  # refused before anything was written or sent
            next_step="Choose whether to remove the key and request headers or keep them for the new address.",
            details=AiAddressQuestionDetails,
        ),
        ErrorSpec(
            ErrorCode.AI_SETTINGS_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the file stays newer, unreadable or shared until the user acts
            message="Not saved: Finzytrack cannot use the AI Assistant's settings file on this computer.",
            data_safe=True,  # the file is never rewritten in this state
            next_step="Copy the diagnostics and report a problem.",
            details=AiFileUnavailableDetails,
        ),
        ErrorSpec(
            ErrorCode.AI_SETTINGS_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a write that failed just now may pass
            message="Not saved: Finzytrack could not save the AI Assistant's settings. Nothing changed.",
            data_safe=True,  # the write failed before its rename: the old file is on disk
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AI_KEYS_UNAVAILABLE,
            ErrorClass.UNAVAILABLE,
            retryable=False,  # the file stays damaged, newer, unreadable or shared until the user acts
            message="Finzytrack cannot use the AI key it keeps on this computer. Nothing was saved or sent.",
            data_safe=True,  # the file is never rewritten in this state, and no AI call is made
            next_step="Copy the diagnostics and report a problem.",
            details=AiFileUnavailableDetails,
        ),
        ErrorSpec(
            ErrorCode.AI_KEY_NOT_SAVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # a write that failed just now may pass
            message="Not saved: Finzytrack could not save the key or request header. Nothing changed.",
            data_safe=True,  # the write failed before its rename: the old file is on disk
            next_step="Try again. If it keeps failing, check that Finzytrack's app data folder can be written.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.AI_KEY_NOT_MOVED,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # saving the address again with the same answer may pass
            message=(
                "The address is saved, but the key and request headers could not be changed. They stay with the old "
                "address and are not sent to the new one."
            ),
            data_safe=True,  # the keys file is as it was; the AI is not used until the question is answered
            next_step="Save the address again and answer the question about the key.",
            details=AiAddressQuestionDetails,
        ),
        # S1508 round 1 (F-5; L-assistant §B.5, T28): a section's save never overwrites another window's
        ErrorSpec(
            ErrorCode.SETTINGS_CHANGED,
            ErrorClass.CONFLICT,
            retryable=False,  # until the section is read again
            message="Not saved: changed elsewhere since you opened this section.",
            data_safe=True,  # refused before anything was written
            next_step="Revert to see the saved settings, then make your change again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.BUSY,
            ErrorClass.UNAVAILABLE,
            retryable=True,  # once one of the calls in flight, or the other AI preview, has ended
            # S0236 round 2 (SR2-L1): true for both causes, the in-flight bound and the one AI preview slot
            message="Finzytrack is busy with another AI agent's request.",
            data_safe=True,  # refused before anything started
            next_step="Wait a moment, then try again.",
            details=None,
        ),
        ErrorSpec(
            ErrorCode.INTERNAL,
            ErrorClass.INTERNAL,
            retryable=False,
            message="Something went wrong inside Finzytrack.",
            data_safe=False,  # the edge cannot know where it happened (§6.5)
            next_step="Copy the diagnostics and report a problem.",
            details=None,
            outcome="unknown",
        ),
    )


def spec_for(code: str) -> ErrorSpec | None:
    return next((s for s in specs() if s.code == code), None)


def _class_of(error_class: ErrorClass) -> type[DomainError]:
    match error_class:
        case ErrorClass.INVALID:
            return Invalid
        case ErrorClass.NOT_FOUND:
            return NotFound
        case ErrorClass.CONFLICT:
            return Conflict
        case ErrorClass.FORBIDDEN:
            return Forbidden
        case ErrorClass.CONTRACT_REFUSED:
            return ContractRefused
        case ErrorClass.UNAVAILABLE:
            return Unavailable
        case ErrorClass.INTERNAL:
            return Internal


def error(code: ErrorCode, details: object | None = None, issues: tuple[Issue, ...] = ()) -> DomainError:
    """The `DomainError` of a registry code, of the class the registry gives it, with details of its declared type.

    A mismatch is a programming error and raises `TypeError` here, at the raise site, not at the edge."""
    spec = spec_for(code)
    if spec is None:  # ErrorCode and the registry are held equal by a test
        raise TypeError(code)
    if not details_fit(spec, details):
        msg = f"{code}: details must be {spec.details.__name__ if spec.details else 'None'}"
        raise TypeError(msg)
    return _class_of(spec.error_class)(spec.code, details, issues)


def details_fit(spec: ErrorSpec, details: object | None) -> bool:
    if spec.details is None:
        return details is None
    return type(details) is spec.details


def outcome_of(err: DomainError) -> SaveOutcome | None:
    """What `err` proves about the save its request asked for (`ErrorSpec.outcome`): its code's outcome, refined only
    by `WRITES_PAUSED`'s reason (`paused_outcome`); None for a code with none, a code the registry does
    not know, or details of another type (a malformed refusal is answered `INTERNAL`, which says `unknown`)."""
    spec = spec_for(err.code)
    if spec is None or spec.outcome is None or not details_fit(spec, err.details):
        return None
    if isinstance(err.details, WritesPausedDetails) and spec.outcome == "unknown":
        return paused_outcome(err.details.reason)
    return spec.outcome


def outcomes_of(spec: ErrorSpec) -> tuple[SaveOutcome, ...]:
    """Every outcome an error of `spec`'s code may carry (the contract's per-code shape, `app.api.errors`): its own,
    and for `WRITES_PAUSED` each its reasons state; none for a code with none. Sorted."""
    if spec.outcome is None:
        return ()
    if spec.details is WritesPausedDetails and spec.outcome == "unknown":
        reasons: tuple[str, ...] = typing.get_args(PausedReason.__value__)
        found: set[SaveOutcome] = {paused_outcome(r) for r in reasons}
        found.add(spec.outcome)
        return tuple(o for o in SAVE_OUTCOMES if o in found)
    return (spec.outcome,)


def registry_problems(registry: tuple[ErrorSpec, ...]) -> list[str]:
    """Every way a registry can break §6.1 and §6.5, as messages; empty when it holds."""
    out: list[str] = []
    seen: set[str] = set()
    for s in registry:
        if s.code in seen:
            out.append(f"{s.code}: listed twice")
        seen.add(s.code)
        if not CODE.fullmatch(s.code):
            out.append(f"{s.code!r}: a code is upper-case words joined by underscores")
        if not isinstance(s.error_class, ErrorClass):  # pyright: ignore[reportUnnecessaryIsInstance] (a registry is data)
            out.append(f"{s.code}: unknown class {s.error_class!r}")
        for part in ("message", "next_step"):
            text: str = getattr(s, part)
            if not text.strip() or not text.rstrip().endswith("."):
                out.append(f"{s.code}: {part} must be a full sentence")
        if s.details is not None and not dataclasses.is_dataclass(s.details):
            out.append(f"{s.code}: details must be a dataclass type or None")
        if s.outcome is not None and s.outcome not in SAVE_OUTCOMES:
            out.append(f"{s.code}: outcome {s.outcome!r} is not not_saved, stale or unknown")
    return out
