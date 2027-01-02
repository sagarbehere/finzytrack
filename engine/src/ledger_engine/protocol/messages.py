"""The engine protocol's message models: the single source of `contracts/engine-protocol.schema.json` (ADR-0054
decision 2; EP-14, EP-16).

Framing: JSON Lines. Each request is one JSON object on one line of the engine's stdin; each reply is one JSON object on
one line of the engine's protocol channel (its original stdout). Lines are UTF-8 and at most `MAX_LINE_BYTES` long, the
newline excluded: a guard against a broken peer, far above any ledger file (256 MiB since S0120, ADR-0008 amendment of
2026-11-15). A preview's answer that would pass it is refused `engine.result_too_large` by the engine before it is sent
(`server.SIZE_GUARDED`). Every message carries `v` (the protocol version), the request `id` and the `op`; a reply adds
`ok` and then either `result` or `error {key, message}`, and may carry the engine's `decision {table, version, inputs,
output}` (engine-jobs §12). A refusal of a line the engine could not read that far has `id` and `op` null. `handshake`
must be the first request.

Version 2 (S0057; engine-jobs §5.4, §5.5 bullet 5, §6.1 steps 7 and 9): before its reply, a request may send job
messages with the same `id` and `op`: `event: progress` with a `phase` (any number), `event: gate` (at most once:
the engine reached its commit point and reads nothing but `proceed` until it gets it), and `event: committed` (only
after `proceed`: the save landed). The sidecar's `control: proceed` answers a gate; it is the only line the sidecar
sends that is not a request, and it gets no reply.

Version 3 (S0235; shared-layer §2.4 item 1): the `preview` answer says what the plan does: each file's `splices`,
each new error's `account` and `date`, the plan's `net_effect` and the transactions it adds (`entries`).

Version 4 (S0239; shared-layer §3.4): each new error of a failed balance assertion carries its numbers (`balance`:
the assertion's amount, the balance Beancount computed and the commodity), for the reconciled-balance guard.

Version 5 (S0262; shared-layer §3.3): an undo's (`data.undo`) `touched_later` refusal names the later changes
(`later`).

Version 6 (S0268; shared-layer §2.4 item 1, §3.3; BL-0401's engine half): the `preview` answer's `entries` lists the
transactions every plan removes (`change: removed`, with its values before) and changes (`change: changed`, with
`old`, the fields that differ and their values before) beside the ones it adds, exact or null.

Version 7 (S2000 fix round 3; owner, 2026-12-16: "Warn from Beancount's own pad entries (Recommended)"): the `preview`
answer's `pads` lists what the plan's pads fill, and what older pads fill of the checks it inserts, read from
Beancount's own padding transactions in the load of the plan (`ledger.core.pads`).

Only plain data crosses: no Beancount objects, pickles, callbacks or shared memory (ADR-0054 decision 2).
Adding an op adds its params and result models to `OPS`; changing a message's meaning bumps `PROTOCOL_VERSION`.
One thing no version may change: every message is a JSON object whose top-level `v` is its sender's protocol
version. A side that reads another `v` reads no further and treats the peer as incompatible (S0035 verifier F2).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, JsonValue, WithJsonSchema, model_validator

from ledger_engine.fs.pathmodel import HOST, POSIX

PROTOCOL_VERSION = 7
MAX_LINE_BYTES = 256 * 1024 * 1024
MAX_ID = 2**31 - 1  # exact in every JSON reader; the client wraps its counter below it
MAX_ECHO_CHARS = 128  # the longest `op` a refusal echoes (S0035 independent verifier F1)

type RefusalKey = Literal[
    "protocol.malformed",
    "protocol.version_mismatch",
    "protocol.unknown_op",
    "protocol.invalid_params",
    "protocol.handshake_required",
    "engine.internal",
    "engine.no_engine_lock",
    "engine.app_folder_missing",
    "engine.result_too_large",
    "engine.unsupported_platform",
]
REFUSAL_KEYS: frozenset[str] = frozenset(get_args(RefusalKey.__value__))

RequestId = Annotated[int, Field(ge=0, le=MAX_ID)]

type Phase = Literal[
    "reading",
    "checking_change",
    "saving",
    "updating_views",
]
"""What a job is doing (engine-jobs §5.4): the UI words them `msg:phase.*` (`design/generated/engine-job-texts.md`)."""
PHASES: frozenset[str] = frozenset(get_args(Phase.__value__))
DecisionScalar = str | int | bool | None


class Message(BaseModel):
    """Every message is strict (no coercion: `"1"` is not `1`), closed (no unknown keys) and immutable."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class NoParams(Message):
    """An op that takes no parameters."""


class HandshakeResult(Message):
    """What the engine is: the protocol it speaks and the versions that shape its answers."""

    protocol: int = Field(ge=1)
    engine_version: str
    beancount_version: str


class PingResult(Message):
    """The engine is up and reading requests."""

    status: Literal["ok"]


class RefusalBody(Message):
    key: RefusalKey
    message: str = Field(min_length=1)


class Decision(Message):
    """An engine decision, for the decision log (engine-jobs §12): the table and its version, its inputs and its
    output. Content-free: the inputs are flat scalars (counts, which check failed, hash equalities), never a path, a
    file name, an amount or a hash value; the engine is responsible for that, the shape keeps nesting out."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "examples": [
                {"table": "gate", "version": 1, "inputs": {"fingerprint_equal": True, "files": 3}, "output": "pass"}
            ]
        },
    )
    table: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1)
    inputs: dict[str, DecisionScalar]
    output: str = Field(min_length=1, max_length=64)


def _job_example(event: dict[str, Any]) -> ConfigDict:
    return ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        json_schema_extra={"examples": [{"v": PROTOCOL_VERSION, "id": 1, "op": "save", **event}]},
    )


class ProgressEvent(Message):
    """The job's phase changed (engine-jobs §5.4: shown, never judged)."""

    model_config = _job_example({"event": "progress", "phase": "reading"})
    v: Literal[7]
    id: RequestId
    op: str
    event: Literal["progress"]
    phase: Phase


class GateEvent(Message):
    """The job reached its commit point and waits for `proceed` (engine-jobs §4, §6.1 step 7)."""

    model_config = _job_example({"event": "gate"})
    v: Literal[7]
    id: RequestId
    op: str
    event: Literal["gate"]


class CommittedEvent(Message):
    """The save landed: its closed record is durable (engine-jobs §6.1 step 9)."""

    model_config = _job_example({"event": "committed"})
    v: Literal[7]
    id: RequestId
    op: str
    event: Literal["committed"]


class ProceedControl(Message):
    """The sidecar's answer to a gate: go past the commit point (engine-jobs §4)."""

    model_config = _job_example({"control": "proceed"})
    v: Literal[7]
    id: RequestId
    op: str
    control: Literal["proceed"]


# -- Recover-all (S0062; engine-jobs §8.1, §11; ADR-0063 decision 2) --------------------------------------------------

ABS_PATH_PATTERN: Final = r"^(?:/|[A-Za-z]:[\\/]|[\\/]{2})"
"""The contract's absolute path (S0127): a POSIX path, or a Windows drive or UNC path (`\\\\?\\` included). Each
engine takes only its own OS's (`HOST_ABS_PATH_PATTERN`), so the POSIX engine's validation is exactly as before."""
# no look-around: pydantic's regex engine (Rust's) has none (`tests/fs/test_this_os.py` imports the engine as on win32)
HOST_ABS_PATH_PATTERN: Final = r"^/" if HOST is POSIX else r"^(?:[A-Za-z]:[\\/]|[\\/]{2}(?:[^.\\/]|[.][^\\/]))"
AbsPath = Annotated[
    str,
    Field(min_length=1, pattern=HOST_ABS_PATH_PATTERN),
    WithJsonSchema({"minLength": 1, "pattern": ABS_PATH_PATTERN, "type": "string"}),
]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
type EntryKind = Literal["file", "dir", "link", "other"]


class RecoverListParams(Message):
    """`app_local_data`: the app's machine-local folder; the journals are in its `local/<key>/journal/`."""

    app_local_data: AbsPath


class JournalFile(Message):
    """One file a journal names: its canonical path, its `path_key`, and whether the save was creating it."""

    path: AbsPath
    path_key: AbsPath
    created: bool


class ListedJournal(Message):
    """An `.open` record found by the listing. `readable` False: it names nothing it can be matched on (torn,
    foreign, newer, of another name, or a read error: `errno`), so it blocks every open (ADR-0063)."""

    journal_dir: AbsPath
    name: str = Field(min_length=1)
    readable: bool
    workspace_key: str | None
    lineage: str | None
    files: list[JournalFile]
    errno: int | None


class UnlistedFolder(Message):
    """A journal folder that could not be synced, opened or listed: it blocks every open. `linked`: a link stands in
    place of the key or journal folder (`folder` names the link) and it holds an `.open` record or could not be listed
    through (S0077)."""

    folder: AbsPath
    errno: int | None
    linked: bool


class RecoverListResult(Message):
    """§8.1: every `.open` journal after a `durable_sync` of each journal folder; `.part` records removed."""

    journals: list[ListedJournal]
    unlisted: list[UnlistedFolder]
    parts_removed: int = Field(ge=0)


class RecoverTryParams(Message):
    app_local_data: AbsPath
    journal_dir: AbsPath
    name: str = Field(min_length=1)


class EntrySeen(Message):
    """An entry as it stands: its kind, and for a regular file its SHA-256 and size."""

    kind: EntryKind
    sha256: Sha256 | None
    size: int | None = Field(ge=0)


class KeptCopySeen(Message):
    name: str = Field(min_length=1)
    path: AbsPath
    seen: EntrySeen


class InspectedFile(Message):
    """What stands at one file of a stopped journal now, and its kept copies (§11: Show both, Show it).
    `backup`: the path of a replaced file's backup when it is there and holds its old version, else null
    (`recover_all.Inspected`; S0090)."""

    path: AbsPath
    created: bool
    reachable: bool
    now: EntrySeen | None
    kept: list[KeptCopySeen]
    errno: int | None
    backup: AbsPath | None


class RecoverTryResult(Message):
    """One journal's try (§8.1 steps 2-4): `resolved`, `stopped` (blocking reason `stopped`) or `failed` (reason
    `failed`), with the cause, the file (`path`), the entry that failed or blocked when it is not the file, the
    blocking ACL entry (`detail`) and the error number; for `stopped`, what stands there now (`inspection`)."""

    outcome: Literal["resolved", "stopped", "failed"]
    cause: str | None
    path: AbsPath | None
    entry: AbsPath | None
    detail: str | None
    errno: int | None
    inspection: list[InspectedFile] | None


class RecoverActParams(Message):
    """A blocked-screen action on one `.open` journal (§8.1 "Afterwards", §11): `keep`; `delete_kept` (`file`, the
    kept copy's entry name `kept`, and the `sha256` the user was shown); `delete_created` (`file`, `sha256`)."""

    app_local_data: AbsPath
    journal_dir: AbsPath
    name: str = Field(min_length=1)
    action: Literal["keep", "delete_kept", "delete_created"]
    file: AbsPath | None = None
    kept: str | None = None
    sha256: Sha256 | None = None


class RecoverActResult(Message):
    """`done`; `refused` (nothing written: `reason`, `path`, `detail`); `failed` (an error the system answered)."""

    outcome: Literal["done", "refused", "failed"]
    reason: str | None
    path: AbsPath | None
    detail: str | None
    errno: int | None


# -- The save (S0063; engine-jobs §6.1, §6.6, §11) ---------------------------------------------------------------------

SessionId = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,64}$")]  # lower case only: never two that differ in case
JobName = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,64}$")]
Component = Annotated[
    str, Field(min_length=1, max_length=255, pattern=r"^[^/\x00]+$")
]  # one name; not . or .. (the handler)


class SaveChange(Message):
    """One file the save writes: its path as the ledger names it, the SHA-256 of its bytes in the plan (null: the save
    creates it), and its new text (a ledger file is UTF-8 text; whole files until the contract's edits, BL-0106)."""

    path: AbsPath
    pre: Sha256 | None
    post: str


class SaveConfine(Message):
    """The test copy's folder as its mark recorded it when the copy was made (S0117 round 2; owner, 2026-11-14: "3"):
    its real path, and its identity as the journal records a folder's (S0089): the drive's volume UUID, the file
    system's type name and the folder's creation time in nanoseconds. The writer refuses unless the folder at that
    path, with no link in it or above it, has that identity, and every file it writes lies inside it."""

    path: AbsPath
    volume: str = Field(min_length=36, max_length=36)
    fs_type: str = Field(min_length=1, max_length=64)
    born: int


class SaveParams(Message):
    """A confirmed plan (§2's `save`): who saves (`session`, `job`, the workspace's registry key and lineage id), the
    ledger's root, the changes, the plan's fingerprint (`ledger_set.encode`'s text) and the app's machine-local folder.
    The gate reads the published mirror in the app's cache folder the engine was started with (`--app-cache`;
    `design/specs/mirror/publish.md` §7; S0087): no request names it. `confine` (S0117 rounds 1 and 2; owner,
    2026-11-14: "Go with (2), fix it now", then "3"): the test copy's recorded folder (`SaveConfine`) that every file
    the save writes must lie in, checked by the writer after the gate, else `not_saved {outside_folder}` with nothing
    written; null for no confinement. Required, so a sender always says which."""

    session: SessionId
    job: JobName
    workspace_key: Component
    lineage: str = Field(min_length=1, max_length=128)
    root: AbsPath
    changes: list[SaveChange] = Field(min_length=1)
    fingerprint: str = Field(min_length=1)
    app_local_data: AbsPath
    confine: SaveConfine | None


type SaveOutcomeKind = Literal["saved", "refused", "not_saved", "unfinished"]


class SaveResult(Message):
    """How the save ended (§6.1, §11). `saved`: the closed record is durable (`published`: the mirror was published,
    never yet, BL-0113). `refused`: before the commit point, nothing written (`reason`: `unfinished_save`,
    `ledger_changed`, `mirror_stale`, `encrypted_file`). `not_saved`: the writer's `NotSaved` (`reason` its own:
    `hard_linked`, `locked`, `not_a_file`, `permission`, `changed`, `path_moved`, `read_back`, `io_error`, `in_use`
    (another program holds the file `path`: Windows, S0148), `cloud_unavailable` (the file `path` is only in the cloud
    and Windows could not download it: S0149),
    `name_not_utf8`, `linked_folder`, `no_drive_id`, `no_folder_id`, `case_twins`, `folder_appeared`,
    `app_folder_missing`, `outside_folder`, `link_in_copy`, `copy_folder_moved`, `copy_folder_missing`,
    `unsafe_app_folder`, `encrypted_file` (a file the file system encrypts: Windows' EFS, S0128);
    `open_journal`: writes are paused until
    recovery). `unfinished`: a file may have been replaced and the rollback stopped (`cause`, and `cause_path` its
    file: after `created_path_taken` the undo will ask about that file). `unchanged`: every file the save would write
    was hashed again and equals its pre bytes; `changed`: the first file that re-hash found not at them (None also when
    it could not read a file; S0100, BL-0163 (b)). `path`: the file it is about (the one an I/O error happened at);
    `entry`: the folder a `permission` refusal is about, the link a `linked_folder` refusal names, the folder that
    appeared (`folder_appeared`), the app's folder that is missing (`app_folder_missing`), the folder the save is
    confined to (`outside_folder`) or the network share's folder whose sync refused the save (`io_error` with no
    `path`: S0148, BL-0306); `detail`: the ACL entry
    that blocks it."""

    outcome: SaveOutcomeKind
    reason: str | None
    path: AbsPath | None
    entry: AbsPath | None
    detail: str | None
    unchanged: bool
    changed: AbsPath | None
    open_journal: bool
    cause: str | None
    cause_path: AbsPath | None
    published: bool


class SaveTarget(Message):
    path: AbsPath
    pre: Sha256 | None


class SaveOutcomeParams(Message):
    """§6.6: the save `session`-`job` of workspace `workspace_key`, whose engine ended without its final reply."""

    app_local_data: AbsPath
    workspace_key: Component
    session: SessionId
    job: JobName
    targets: list[SaveTarget] = Field(min_length=1)


type RecordSeen = Literal["none", "part", "open", "closed", "resolved", "kept", "unknown"]


class SaveOutcomeResult(Message):
    """The record's state after its folder's sync (`unknown`: it could not be read; `errno`), and with no record, a
    `.part` or `.resolved`, whether every target hashed again equals its pre bytes (`unchanged`; `path`: the first read
    and found not at them; a target that cannot be read makes `unchanged` false and is never named, so `unchanged` false
    with `path` null means "not checked")."""

    record: RecordSeen
    unchanged: bool | None
    path: AbsPath | None
    errno: int | None


IsoDate = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class RebuildParams(Message):
    """`rebuild` (S0070; engine-jobs §6.7, §7; ADR-0068 D1): Beancount's own load of the ledger rooted at `root`, the
    ledger set named by `fingerprint` (`ledger_set.encode`'s text: the saved plan's, or the last try's answer)
    observed before and after it, and its publish (S0087, BL-0113; `design/specs/mirror/publish.md` §4) into
    `<app cache>/workspaces/<workspace_key>/mirror/`, the app cache being the folder the engine was started with
    (`--app-cache`; no request names it): `app_local_data` and `lineage` name the `.open` journals looked
    for at the re-check, `floor` is the highest generation number the sidecar saw this session (§3), `today` the
    user's civil date (`meta.as_of`, INV-07) and `built_at` the instant."""

    root: AbsPath
    fingerprint: str = Field(min_length=1)
    app_local_data: AbsPath
    workspace_key: Component
    lineage: str = Field(min_length=1, max_length=128)
    floor: int = Field(ge=0, le=999_999_999_999)  # `mirror.publish.MAX_NUMBER`
    today: IsoDate
    built_at: str = Field(min_length=1, max_length=64)


type Publish = Literal["published", "fresh", "inexact", "replaced", "incomplete"]


type RebuildRefusal = Literal["number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"]
"""Why a rebuild was refused. Beancount's own load raised although it ran (S0098, `ledger.load_failure`):
`number_failed`, its decimal arithmetic raised while it worked on the transaction `line` names (a filled-in amount it
cannot quantize, a total cost or a blank per-unit price for a quantity of 0); `beancount_failed`, anything else of its
own load raised (a plugin's entry its checks cannot read, a plugin that fails while imported); bean-check fails on the
same ledger. Or `cache_on_share`: the mirror's cache folder is on a network share, refused before any effect, `refused`
naming that folder (`design/specs/mirror/publish.md` §2, S0134). Or `cloud_unavailable`: a ledger file's data is only in
the cloud (OneDrive or another sync app) and Windows could not download it, nothing loaded, `refused` naming that file
(S0149, BL-0283)."""

type OpenRefusal = Literal["encrypted", "number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"]
type OpenDrive = Literal["best_effort", "network_share"]
"""A kind of drive the open's notice tells (S0212, BL-0166; `ledger_engine.ledger.handles.DriveKind` without `swap`):
`best_effort`, a drive without the atomic swap (a USB stick, an old Mac disk, every Windows drive); `network_share`, a
network share (Windows only: `remote()` answers there)."""


class RebuildResult(Message):
    """`rebuild`'s answer: `loaded` (Beancount's result for the disk as observed; `entries` and `errors` its counts),
    `moved` (the disk changed during the load or before the swap, or the load used files outside the set:
    `fingerprint` is the set to try with next), `fresh` (the published generation already describes the disk: nothing
    loaded or built) or `paused` (an unfinished save's `.open` journal at the re-check: not published). `publish`:
    what became of a `loaded` result (`published`, or why not: `inexact`, `replaced`, `incomplete`), `fresh` for
    `fresh`, null otherwise. `number` and `ledger_version`: the current generation's when `publish` is `published` or
    `fresh`, else null. `removed`, `remove_failed`: the cleanup's counts. `refused` (S0098): Beancount's own load
    raised on the ledger, nothing published: `refusal` says why (`number_failed`, its arithmetic failed on the
    transaction `line` names; `beancount_failed`, any other failure; `cache_on_share`, the cache folder is on a network
    share, nothing done, S0134; `cloud_unavailable`, a ledger file only in the cloud that Windows could not download,
    nothing loaded, S0149), `refused` names the file (the folder) and `line` the line when known; all three are
    null otherwise. `errors` counts Beancount's errors, as bean-check does (the warnings on
    numbers it rounded are rows of `ledger_errors`, not errors). It runs the ledger's plugins, so the engine is retired
    after it."""

    outcome: Literal["loaded", "moved", "fresh", "paused", "refused"]
    fingerprint: str = Field(min_length=1)
    entries: int = Field(ge=0)
    errors: int = Field(ge=0)
    publish: Publish | None
    number: int | None = Field(ge=1, le=999_999_999_999)
    ledger_version: str | None = Field(pattern=r"^[1-9][0-9]*/sha256:[0-9a-f]{64}$")
    removed: int = Field(ge=0)
    remove_failed: int = Field(ge=0)
    refusal: RebuildRefusal | None
    refused: AbsPath | None
    line: int | None = Field(ge=1)


class IdentifyParams(Message):
    """`identify` (S0184; engine-jobs §6.3): the identities of the folder at `path`, for the registry (ADR-0017: one
    row per folder, deduplicated by its `path_key`). Read only: it resolves the path and writes nothing."""

    path: AbsPath


class IdentifyResult(Message):
    """`identify`'s answer: `canonical`, the path with every link resolved and each existing component in the volume's
    stored spelling (to open the folder and show it), and `key`, its `path_key` (to compare it; §6.3). Both are
    `ledger.paths.identify`'s."""

    canonical: AbsPath
    key: AbsPath


class OpenParams(Message):
    """`open` (S0088; engine-jobs §2, §7; BL-0152): the overlay load of the ledger rooted at `root` and its publish
    (`design/specs/mirror/publish.md` §4) into `<app cache>/workspaces/<workspace_key>/mirror/`, the app cache being
    the folder the engine was started with (`--app-cache`; no request names it). No fingerprint: the load finds the
    ledger set itself. `app_local_data` and `lineage` name the `.open` journals looked for; `floor`, `today` and
    `built_at` as for `rebuild`."""

    root: AbsPath
    app_local_data: AbsPath
    workspace_key: Component
    lineage: str = Field(min_length=1, max_length=128)
    floor: int = Field(ge=0, le=999_999_999_999)  # `mirror.publish.MAX_NUMBER`
    today: IsoDate
    built_at: str = Field(min_length=1, max_length=64)


class OpenResult(Message):
    """`open`'s answer: `loaded` (Beancount's result for the disk the load parsed; `entries` and `errors` its counts),
    `moved` (the disk changed before the swap: nothing published; the sidecar runs the job again), `fresh` (the
    published generation already describes the disk: nothing loaded), `paused` (an unfinished save's `.open` journal:
    nothing published) or `refused` (nothing loaded: `refusal` says why, `refused` names the file and `line` the line
    when known: `encrypted`, an encrypted file, ADR-0059; `number_failed` and `beancount_failed`, Beancount's own load
    raised on the ledger, S0098; `cache_on_share`, the cache folder is on a network share, nothing done, `refused`
    naming that folder, S0134; `cloud_unavailable`, a ledger file only in the cloud that Windows could not download,
    S0149; all three null otherwise). `publish`: what became of a
    `loaded` result (`published`, or why not), `fresh` for `fresh`, null otherwise. `number` and `ledger_version`: the
    current generation's when `publish` is `published` or `fresh`, else null. `removed`, `remove_failed`: the
    cleanup's counts. `drives` (S0212, BL-0166): for `loaded` and `fresh`, the kinds of drive without the swap the
    folders of the ledger's files are on, sorted, each once (empty on a regular disk); empty for every other outcome.
    Kinds only, never a path (INV-23). It runs the ledger's plugins, so the engine is retired after it."""

    outcome: Literal["loaded", "moved", "fresh", "paused", "refused"]
    entries: int = Field(ge=0)
    errors: int = Field(ge=0)
    publish: Publish | None
    number: int | None = Field(ge=1, le=999_999_999_999)
    ledger_version: str | None = Field(pattern=r"^[1-9][0-9]*/sha256:[0-9a-f]{64}$")
    removed: int = Field(ge=0)
    remove_failed: int = Field(ge=0)
    refused: AbsPath | None
    refusal: OpenRefusal | None
    line: int | None = Field(ge=1)
    drives: list[OpenDrive] = Field(max_length=2, json_schema_extra={"uniqueItems": True})


# -- The preview (S0116; engine-jobs §2, §7; ARCHITECTURE.md §9.2 steps 2 and 3; ADR-0008) -----------------------------

type PreviewStep = Literal["plan", "apply", "parse", "diff", "spans", "load", "errors"]
"""Where a preview was refused (`ledger.contract.Step`): `plan` the edit producer; `apply` the splice
(`source_edit.apply_edits`); `parse`, `diff`, `spans` the contract's steps 1, 2 and 2b; `load` and `errors` step 3."""

type PreviewStale = Literal["unpublished", "other_generation", "not_fresh"]


class ImportAnchor(Message):
    """The posting of a draft that is the statement line: `amount` as it is to be written, in the ledger's sign; `keys`
    the elements of its `import-key` (ADR-0026), in the order they are written."""

    account: str
    amount: str
    currency: str
    keys: list[str] = Field(min_length=1)


class ImportPosting(Message):
    """Another posting of a draft. A null part says the draft is not complete: refused `draft_incomplete`."""

    account: str | None
    amount: str | None
    currency: str | None


class ImportDraft(Message):
    """One transaction to add. It has no field for metadata: the engine writes `import-key`, and `txn-date` and `memo`
    when they are given (`txn_date` only when it is not `date`)."""

    date: str
    txn_date: str | None
    flag: Literal["*", "!"]
    payee: str | None
    narration: str
    memo: str | None
    tags: list[str]
    links: list[str]
    anchor: ImportAnchor
    others: list[ImportPosting]


class ImportCommitRequest(Message):
    """`import.commit`'s request (S1538; `ledger.core.import_commit` states what it refuses): one transaction per
    draft, all in one plan. No count of drafts (the owner, A-import T6)."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "examples": [
                {
                    "drafts": [
                        {
                            "date": "2026-11-03",
                            "txn_date": "2026-11-01",
                            "flag": "*",
                            "payee": "SWIGGY",
                            "narration": "dinner",
                            "memo": "UPI/SWIGGY/8841",
                            "tags": ["food"],
                            "links": [],
                            "anchor": {
                                "account": "Assets:Bank:Checking",
                                "amount": "-450.00",
                                "currency": "INR",
                                "keys": ["v1:h:0123456789abcdef", "v1:upi:8841"],
                            },
                            "others": [{"account": "Expenses:Food", "amount": "450.00", "currency": "INR"}],
                        }
                    ]
                }
            ]
        },
    )
    drafts: list[ImportDraft] = Field(min_length=1)


MUTATOR_REQUESTS: Final[dict[str, type[Message]]] = {"import.commit": ImportCommitRequest}
"""The mutators whose request has its model here; `PreviewParams`' schema names it, and `protocol.preview` reads the
request by it. The others' are still their producers' own (BL-1173)."""


class PreviewParams(Message):
    """`preview` (S0116): plan the change `request` asks of the mutator `mutator` on the published mirror generation
    numbered `generation` (the one the plan was made on) of the ledger rooted at `root`, and check it with the
    write-safety contract's steps before any write (`ledger.contract.prepare`). The mirror is read from the cache
    folder the engine was started with (`--app-cache`; no request names it), under `workspace_key`; `app_local_data`
    and `lineage` name the `.open` journals looked for. `request` is the mutator's own (its producer reads it); a
    mutator with no producer is refused `unknown_mutator` (S0235: `txn.add` is the first registered). A mutator of
    `MUTATOR_REQUESTS` takes its model and nothing else (`protocol.invalid_params`)."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"mutator": {"const": mutator}}},
                    "then": {"properties": {"request": {"$ref": f"#/$defs/{model.__name__}"}}},
                }
                for mutator, model in MUTATOR_REQUESTS.items()
            ]
        },
    )

    root: AbsPath
    app_local_data: AbsPath
    workspace_key: Component
    lineage: str = Field(min_length=1, max_length=128)
    generation: int = Field(ge=1, le=999_999_999_999)  # `mirror.publish.MAX_NUMBER`
    mutator: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")  # an intent-table id (`account.create`)
    request: dict[str, JsonValue]


class PreviewSplice(Message):
    """One change made to a file (version 3; `source_edit.Splice`): characters `start` to `end` of the old text held
    `old`; the new text holds `new` from character `at`. Characters are code points of the decoded UTF-8 text."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    old: str
    new: str
    at: int = Field(ge=0)


class PreviewFile(Message):
    """A file the plan writes: its path, the SHA-256 of its bytes now (`pre`) and of its new text (`post`), the new
    text (UTF-8, as `save`'s `post`), the size of its bytes now (`pre_size`; S0120: the sidecar's large-file tip
    reads it with the new text's size), and the splices made in it, in their order in the file (version 3)."""

    path: AbsPath
    pre: Sha256
    post: Sha256
    text: str
    pre_size: int = Field(ge=0)
    splices: list[PreviewSplice]


Number = Annotated[str, Field(pattern=r"^-?[0-9]+(\.[0-9]+)?$")]
"""A number in the mirror's plain notation (`values.number`: no exponent, no grouping)."""


class PreviewBalance(Message):
    """A failed balance assertion's numbers (version 4, S0239; `ledger.contract.BalanceOff`): the assertion's own
    amount, the balance Beancount computed for it (the account and its children at the start of its day) and their
    commodity. Example: `{expected: "-14.50", actual: "-19.50", commodity: "USD"}`, off by -5.00 USD. `actual` is
    null when Beancount's 28 digits may have rounded the numbers (S0239 round 1): never a rounded balance."""

    expected: Number
    actual: Number | None
    commodity: str = Field(min_length=1)


class PreviewError(Message):
    """A new error the change brings (ADR-0067: listed, never a refusal): its key's SHA-256 (type, entry and message
    without locations; `ledger.core.entry_keys`), Beancount's type name and message, where Beancount puts it, and
    (version 3) the account and date of the entry it names, each null when that entry has none (a transaction has
    no one account); (version 4) `balance`, the numbers of a failed balance assertion, else null: what the
    reconciled-balance guard reads (shared-layer §3.4)."""

    key: Sha256
    type: str = Field(min_length=1, max_length=128)
    message: str
    path: AbsPath | None
    line: int | None = Field(ge=1)
    account: str | None = Field(min_length=1)
    date: IsoDate | None
    balance: PreviewBalance | None


class PreviewDelta(Message):
    """How much one account's balance in one commodity changes if the plan is saved (version 3; `core.effect`):
    `delta` is never zero."""

    account: str = Field(min_length=1)
    commodity: str = Field(min_length=1)
    delta: Number


class PreviewPad(Message):
    """A padding transaction of the plan's load whose pad or whose check the plan inserted (version 7;
    `ledger.core.pads`): the pad's date, account and source, the amount (plain notation, signed as added to the
    pad's account) and commodity, the check's account and date, and which of the pad and the check are the plan's."""

    pad_date: IsoDate
    account: str = Field(min_length=1)
    source: str = Field(min_length=1)
    amount: Number
    commodity: str = Field(min_length=1)
    check_account: str = Field(min_length=1)
    check_date: IsoDate
    new_pad: bool
    new_check: bool


class PreviewPosting(Message):
    """A posting of a listed transaction, as the load booked it: `amount` and `commodity` its units', both null when
    it has none (version 3)."""

    account: str = Field(min_length=1)
    amount: Number | None
    commodity: str | None = Field(min_length=1)


OldField = Literal["date", "flag", "payee", "narration", "tags", "links", "postings"]
OLD_FIELDS: Final[tuple[str, ...]] = get_args(OldField)
_NEVER_NULL: Final = ("date", "flag", "narration", "tags", "links", "postings")


def _old_rules(schema: dict[str, Any]) -> None:
    """`PreviewOld`'s rules the field types cannot say, in the schema itself (so the sidecar's codec refuses exactly
    what the schema refuses): a field `changed` does not name is null; one it names, other than `payee`, is not."""
    rules: list[dict[str, Any]] = []
    for f in OLD_FIELDS:
        named = {"properties": {"changed": {"contains": {"const": f}}}}
        rules.append({"if": {"not": named}, "then": {"properties": {f: {"type": "null"}}}})
        if f in _NEVER_NULL:
            rules.append({"if": named, "then": {"properties": {f: {"not": {"type": "null"}}}}})
    schema["allOf"] = rules


class PreviewOld(Message):
    """A changed entry's values before (version 6, S0268; `core.effect.Old`): `changed` names the fields that differ,
    each once (the engine names them in this order: `date`, `flag`, `payee`, `narration`, `tags`, `links`,
    `postings`); only those hold their value before and the others are null (a payee that was none: `changed` names
    `payee` and `payee` is null).
    Example: a dinner moved from `Expenses:Food` to `Expenses:Dining` is `{changed: ["postings"], postings: [...the
    Expenses:Food leg...], every other field null}`."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, json_schema_extra=_old_rules)

    changed: list[OldField] = Field(min_length=1, max_length=len(OLD_FIELDS), json_schema_extra={"uniqueItems": True})
    date: IsoDate | None
    flag: str | None = Field(min_length=1, max_length=1)
    payee: str | None
    narration: str | None
    tags: list[str] | None
    links: list[str] | None
    postings: list[PreviewPosting] | None

    @model_validator(mode="after")
    def _together(self) -> Self:
        if len(set(self.changed)) != len(self.changed):
            msg = "changed names each field once"
            raise ValueError(msg)
        for f in OLD_FIELDS:
            value = getattr(self, f)
            if (f not in self.changed and value is not None) or (
                f in self.changed and f in _NEVER_NULL and value is None
            ):
                msg = f"old.{f} does not agree with changed"
                raise ValueError(msg)
        return self


class _EntryFields(Message):
    key_digest: Sha256
    content_hash: Sha256 | None
    date: IsoDate
    flag: str = Field(min_length=1, max_length=1)
    payee: str | None
    narration: str
    tags: list[str]
    links: list[str]
    postings: list[PreviewPosting]


class PreviewEntry(_EntryFields):
    """A transaction the plan adds or removes (version 3: added; version 6, S0268: removed; `core.effect.entries`):
    `key_digest` the digest of its parsed key (the mirror's `transaction_key_digest`; a removed entry's key before),
    `content_hash` the mirror's content hash (null when no one loaded transaction stands at its place: a plugin
    removed or copied it), and its fields as the mirror shows them (a removed entry's as the baseline generation
    booked it). `old` is null."""

    change: Literal["added", "removed"]
    old: None


class PreviewChangedEntry(_EntryFields):
    """A transaction the plan changes (version 6, S0268): its fields after, as `PreviewEntry`'s, and `old`, the fields
    that differ with their values before."""

    change: Literal["changed"]
    old: PreviewOld


AnyPreviewEntry = Annotated[PreviewEntry | PreviewChangedEntry, Field(discriminator="change")]


ChangeId = Annotated[str, Field(pattern=r"^[0-9a-z][0-9a-z-]{0,63}$")]
"""A change of the activity trail, by its id (the trail's shape; the request's `ledger.core.undo.ID`)."""


class PreviewResult(Message):
    """`preview`'s answer. `prepared`: `files` (the write plan's texts and hashes), `fingerprint` (the plan's,
    `ledger_set.encode`'s text, which the save's gate checks), `new_errors` (empty when the change brings none) and
    `errors` (Beancount's errors in the candidate, as bean-check counts them). `refused`: `step` and `reason` say
    where and why (`fault`: the step raised; `undecidable`: no result it could read), `path` the file when there is
    one, `detail` more, without ledger content (led by what the load refused when it is no path: a plugin's name),
    `line` the line when known (a load Beancount failed on). `moved`: the disk changed during the job (run it again
    in a fresh engine). `paused`: an unfinished save's `.open` journal. `stale`: the published generation cannot be
    the plan's baseline (`unpublished`: none, or not complete; `other_generation`: not the plan's; `not_fresh`: not
    this ledger's, another engine build's, or the disk changed since it was built); with `not_fresh` and a stamp of
    this ledger, `fingerprint` is that stamp, the hint for the rebuild the sidecar queues (S0118, BL-0255), or, when
    the plan's own load read a ledger file that stamp does not name, the plan's fingerprint (S1016), and it is null
    otherwise. It runs the ledger's plugins, so the engine is retired after it; it writes nothing. A new error's
    `line` is null when Beancount gives none (it puts some at line 0 or -1). Version 3, `prepared` only (empty and
    null otherwise): `net_effect`, the change of every balance the plan moves (`core.effect.net_effect`), and
    `entries`, the transactions it adds, or null when it does anything else (exact or absent). Version 5: `later`, an
    undo's `touched_later` refusal only (else empty): the later changes that touched what the undo would put back, in
    the trail's order (`ledger.core.undo`). Version 6 (S0268): `entries` lists the transactions the plan adds, removes
    and changes, by file then line, or is null, never a partial list, when the plan touches an entry that is not a
    transaction, changes one only where no listed field shows it, removes one and adds one that show the same, or the
    baseline's rows of its removed and changed entries cannot be read (`core.effect.entries`), or when the list as
    sent passes 32 MiB (`protocol.preview.MAX_LIST_BYTES`). Version 7 (S2000): `pads`, `prepared` only (empty
    otherwise): what the plan's pads fill, and what older pads fill of the checks it inserts (`ledger.core.pads`)."""

    outcome: Literal["prepared", "refused", "moved", "paused", "stale"]
    files: list[PreviewFile]
    fingerprint: str | None = Field(min_length=1)
    new_errors: list[PreviewError]
    errors: int = Field(ge=0)
    step: PreviewStep | None
    reason: str | None = Field(min_length=1, max_length=64)
    path: AbsPath | None
    detail: str | None
    line: int | None = Field(ge=1)
    stale: PreviewStale | None
    net_effect: list[PreviewDelta]
    entries: list[AnyPreviewEntry] | None
    later: list[ChangeId]
    pads: list[PreviewPad]


# -- The create (S0080; engine-jobs §1, §4, §8.2) ---------------------------------------------------------------------

RelPath = Annotated[str, Field(min_length=1, max_length=1024, pattern=r"^[^/\x00]")]  # relative; checked by the job


class CreateFile(Message):
    """One file of a new workspace: its path relative to the folder it is written in, and its text (UTF-8)."""

    path: RelPath
    text: str


class CreateParams(Message):
    """A confirmed create (§8.2): the job's name (`.finzytrack.ft-<job>`), the target folder, the workspace's files,
    which of them is the ledger's root, and the files of `.finzytrack/` (the manifest first among them). The same
    params name the create whose outcome `create_outcome` reads."""

    job: JobName
    target: AbsPath
    files: list[CreateFile] = Field(min_length=1)
    root: RelPath
    manifest: list[CreateFile] = Field(min_length=1)


class CreateResult(Message):
    """How the create ended (§8.2, §11). `created`: `.finzytrack/` holds the plan's bytes and is durable. `not_created`:
    no `.finzytrack/` of ours stands there; `reason`: `not_empty`, `not_a_folder`, `no_parent`, `permission`, `taken`,
    `read_back`, `load_failed`, `load_errors`, `load_outside`, `manifest_taken`, `path_moved`, `io_error`. `folder`:
    the target as requested; `path`: the entry it is about; `detail`: the ACL entry, or how many load errors;
    `errno`: the system's answer. `left`: what the job left in the folder after removing what it made, by path
    relative to it, because it could not be sure each is only its own (empty: nothing of its own left; null: the
    folder could not be cleaned up or listed, so the user is asked to check it)."""

    outcome: Literal["created", "not_created"]
    reason: str | None
    folder: AbsPath
    path: AbsPath | None
    detail: str | None
    errno: int | None
    left: list[RelPath] | None


class CreateOutcomeResult(Message):
    """§1 "resolved from disk": `.finzytrack` after the target's sync holds the plan's bytes (`ours`), something else
    (`foreign`), nothing (`absent`), or could not be read (`unknown`; `errno`); and `left`, the entries at the job's
    names, whatever they hold (who made a name is not known after a death, so nothing is removed; null: not listed)."""

    manifest: Literal["ours", "foreign", "absent", "unknown"]
    left: list[RelPath] | None
    errno: int | None


# -- The copy (S0081; engine-jobs §1, §4, §8.1, §8.2) -------------------------------------------------------------


class CopyParams(Message):
    """A confirmed copy (§8.2): the job's name (`.finzytrack.ft-<job>`), the target folder, the source ledger's root (as
    the user named it), the files of `.finzytrack/` (the manifest, with the copy's new lineage id), the app's local data
    folder (its `local/<key>/journal/` folders are read for `.open` journals) and the legacy write-lock files to try
    (ADR-0062). Its answers are the create's (`CreateResult`, `CreateOutcomeResult`), with the copy's own reasons:
    `legacy_saving`, `recovery_blocked`, `source_missing`, `source_unreadable`, `cloud_unavailable` (a source ledger
    file only in the cloud that Windows could not download: S0149), `source_failed`, `number_failed` and
    `beancount_failed` (Beancount's own load raised on the source: `path`, `detail` the line when known; S0098),
    `encrypted`,
    `source_changed`, `cannot_rewrite`, `cannot_place`, `load_differs`, `plugin_modules` (and `load_failed`,
    `load_outside`). The same
    params name the copy whose outcome `copy_outcome` reads."""

    job: JobName
    target: AbsPath
    source: AbsPath
    manifest: list[CreateFile] = Field(min_length=1)
    app_local_data: AbsPath
    legacy_locks: list[AbsPath]


@dataclass(frozen=True, slots=True)
class OpSpec:
    """One op: its params and result models, the example result its reply carries in the schema, the example params
    of its request, and whether it needs the engine lock (engine-jobs §5.1: every op that reads or writes ledger or
    journal files runs only in an engine that holds it; S0062), and whether it writes or syncs in the app folder (S0102,
    BL-0244: it runs only while the folder is the one of the engine's start, `--app-folder-id`)."""

    params: type[Message]
    result: type[Message]
    example_result: dict[str, Any]
    example_params: dict[str, Any] | None = None
    needs_engine_lock: bool = False
    writes_app_folder: bool = False


_ALD = "/app-data/com.finzytrack.desktop"
_JD = f"{_ALD}/local/k1/journal"
_FP = '{"document_files":[],"documents":[],"files":[],"globs":[],"modules":[],"root":"/ledgers/L/main.bean","v":2}'
_SEEN = {"kind": "file", "sha256": "0" * 64, "size": 21}
_CREATE = {
    "job": "j7",
    "target": "/ledgers/Books",
    "files": [{"path": "main.beancount", "text": "2026-01-01 open Assets:Cash\n"}],
    "root": "main.beancount",
    "manifest": [{"path": "workspace.json", "text": "{}\n"}],
}

_COPY = {
    "job": "j8",
    "target": "/ledgers/Books copy",
    "source": "/ledgers/Books/main.beancount",
    "manifest": [{"path": "workspace.json", "text": "{}\n"}],
    "app_local_data": _ALD,
    "legacy_locks": [],
}


OPS: dict[str, OpSpec] = {
    "handshake": OpSpec(
        NoParams, HandshakeResult, {"protocol": 3, "engine_version": "0.4.0", "beancount_version": "3.2.3"}
    ),
    "ping": OpSpec(NoParams, PingResult, {"status": "ok"}),
    "recover_list": OpSpec(
        RecoverListParams,
        RecoverListResult,
        {
            "journals": [
                {
                    "journal_dir": _JD,
                    "name": "s1-j7",
                    "readable": True,
                    "workspace_key": "k1",
                    "lineage": "lin1",
                    "files": [{"path": "/ledgers/L/main.bean", "path_key": "/ledgers/l/main.bean", "created": False}],
                    "errno": None,
                }
            ],
            "unlisted": [{"folder": f"{_ALD}/local/k2/journal", "errno": None, "linked": True}],
            "parts_removed": 0,
        },
        {"app_local_data": _ALD},
        needs_engine_lock=True,
        writes_app_folder=True,
    ),
    "recover_try": OpSpec(
        RecoverTryParams,
        RecoverTryResult,
        {
            "outcome": "stopped",
            "cause": "kept_copy",
            "path": "/ledgers/L/main.bean",
            "entry": None,
            "detail": None,
            "errno": None,
            "inspection": [
                {
                    "path": "/ledgers/L/main.bean",
                    "created": False,
                    "reachable": True,
                    "now": _SEEN,
                    "kept": [
                        {
                            "name": "main.bean.kept-s1-j7",
                            "path": "/ledgers/L/main.bean.kept-s1-j7",
                            "seen": _SEEN,
                        }
                    ],
                    "errno": None,
                    "backup": "/app/local/k1/backups/s1-j7/0-main.bean",
                }
            ],
        },
        {"app_local_data": _ALD, "journal_dir": _JD, "name": "s1-j7"},
        needs_engine_lock=True,
        writes_app_folder=True,
    ),
    "recover_act": OpSpec(
        RecoverActParams,
        RecoverActResult,
        {"outcome": "done", "reason": None, "path": None, "detail": None, "errno": None},
        {"app_local_data": _ALD, "journal_dir": _JD, "name": "s1-j7", "action": "keep"},
        needs_engine_lock=True,
        writes_app_folder=True,
    ),
    "save": OpSpec(
        SaveParams,
        SaveResult,
        {
            "outcome": "saved",
            "reason": None,
            "path": None,
            "entry": None,
            "detail": None,
            "unchanged": False,
            "changed": None,
            "open_journal": False,
            "cause": None,
            "cause_path": None,
            "published": False,
        },
        {
            "session": "s1",
            "job": "j7",
            "workspace_key": "k1",
            "lineage": "lin1",
            "root": "/ledgers/L/main.bean",
            "changes": [{"path": "/ledgers/L/main.bean", "pre": "0" * 64, "post": "2026-01-01 open Assets:Cash\n"}],
            "fingerprint": _FP,
            "app_local_data": _ALD,
            "confine": {
                "path": "/ledgers/L",
                "volume": "0b3d5c1e-2f4a-4c6b-8d7e-9f0a1b2c3d4e",
                "fs_type": "apfs",
                "born": 1_731_580_000_000_000_000,
            },
        },
        needs_engine_lock=True,
        writes_app_folder=True,
    ),
    "save_outcome": OpSpec(
        SaveOutcomeParams,
        SaveOutcomeResult,
        {"record": "closed", "unchanged": None, "path": None, "errno": None},
        {
            "app_local_data": _ALD,
            "workspace_key": "k1",
            "session": "s1",
            "job": "j7",
            "targets": [{"path": "/ledgers/L/main.bean", "pre": "0" * 64}],
        },
        needs_engine_lock=True,
        writes_app_folder=True,  # it syncs the journal folder and reads its records (S0102 round 1, verifier F1)
    ),
    "rebuild": OpSpec(
        RebuildParams,
        RebuildResult,
        {
            "outcome": "loaded",
            "fingerprint": _FP,
            "entries": 3,
            "errors": 0,
            "publish": "published",
            "number": 2,
            "ledger_version": "2/sha256:" + "0" * 64,
            "removed": 1,
            "remove_failed": 0,
            "refusal": None,
            "refused": None,
            "line": None,
        },
        {
            "root": "/ledgers/L/main.bean",
            "fingerprint": _FP,
            "app_local_data": _ALD,
            "workspace_key": "k1",
            "lineage": "lin1",
            "floor": 0,
            "today": "2026-11-08",
            "built_at": "2026-11-08T10:00:00+05:30",
        },
        needs_engine_lock=True,
    ),
    "identify": OpSpec(
        IdentifyParams,
        IdentifyResult,
        {"canonical": "/ledgers/Books", "key": "/ledgers/books"},
        {"path": "/ledgers/books"},
        needs_engine_lock=True,
    ),
    "open": OpSpec(
        OpenParams,
        OpenResult,
        {
            "outcome": "loaded",
            "entries": 3,
            "errors": 0,
            "publish": "published",
            "number": 2,
            "ledger_version": "2/sha256:" + "0" * 64,
            "removed": 1,
            "remove_failed": 0,
            "refused": None,
            "refusal": None,
            "line": None,
            "drives": ["best_effort"],
        },
        {
            "root": "/ledgers/L/main.bean",
            "app_local_data": _ALD,
            "workspace_key": "k1",
            "lineage": "lin1",
            "floor": 0,
            "today": "2026-11-08",
            "built_at": "2026-11-08T10:00:00+05:30",
        },
        needs_engine_lock=True,
    ),
    "preview": OpSpec(
        PreviewParams,
        PreviewResult,
        {
            "outcome": "prepared",
            "files": [
                {
                    "path": "/ledgers/L/main.bean",
                    "pre": "0" * 64,
                    "post": "1" * 64,
                    "text": '2026-01-01 open Assets:Cash\n\n2026-01-03 * "Dinner"\n  Expenses:Food  4.50 USD\n'
                    "  Assets:Cash\n",
                    "pre_size": 28,
                    "splices": [
                        {
                            "start": 28,
                            "end": 28,
                            "old": "",
                            "new": '\n2026-01-03 * "Dinner"\n  Expenses:Food  4.50 USD\n  Assets:Cash\n',
                            "at": 28,
                        }
                    ],
                }
            ],
            "fingerprint": _FP,
            "new_errors": [
                {
                    "key": "2" * 64,
                    "type": "BalanceError",
                    "message": "Balance failed for 'Assets:Cash': expected 5 USD != accumulated 0 USD (5 too little)",
                    "path": "/ledgers/L/main.bean",
                    "line": 3,
                    "account": "Assets:Cash",
                    "date": "2026-01-04",
                    "balance": {"expected": "5", "actual": "0", "commodity": "USD"},
                }
            ],
            "errors": 1,
            "step": None,
            "reason": None,
            "path": None,
            "detail": None,
            "line": None,
            "stale": None,
            "net_effect": [
                {"account": "Assets:Cash", "commodity": "USD", "delta": "-4.50"},
                {"account": "Expenses:Food", "commodity": "USD", "delta": "4.50"},
            ],
            "entries": [
                {
                    "change": "added",
                    "key_digest": "3" * 64,
                    "content_hash": "4" * 64,
                    "date": "2026-01-03",
                    "flag": "*",
                    "payee": None,
                    "narration": "Dinner",
                    "tags": [],
                    "links": [],
                    "postings": [
                        {"account": "Expenses:Food", "amount": "4.50", "commodity": "USD"},
                        {"account": "Assets:Cash", "amount": "-4.50", "commodity": "USD"},
                    ],
                    "old": None,
                },
                {
                    "change": "removed",
                    "key_digest": "5" * 64,
                    "content_hash": "6" * 64,
                    "date": "2026-01-02",
                    "flag": "*",
                    "payee": "Shop",
                    "narration": "Lunch",
                    "tags": ["trip"],
                    "links": [],
                    "postings": [
                        {"account": "Expenses:Food", "amount": "10.50", "commodity": "USD"},
                        {"account": "Assets:Cash", "amount": "-10.50", "commodity": "USD"},
                    ],
                    "old": None,
                },
                {
                    "change": "changed",
                    "key_digest": "7" * 64,
                    "content_hash": None,
                    "date": "2026-01-04",
                    "flag": "*",
                    "payee": None,
                    "narration": "Taxi",
                    "tags": [],
                    "links": [],
                    "postings": [
                        {"account": "Expenses:Travel", "amount": "8", "commodity": "USD"},
                        {"account": "Assets:Cash", "amount": None, "commodity": None},
                    ],
                    "old": {
                        "changed": ["payee", "postings"],
                        "date": None,
                        "flag": None,
                        "payee": "Cab",
                        "narration": None,
                        "tags": None,
                        "links": None,
                        "postings": [
                            {"account": "Expenses:Food", "amount": "8", "commodity": "USD"},
                            {"account": "Assets:Cash", "amount": None, "commodity": None},
                        ],
                    },
                },
            ],
            "later": [],
            "pads": [
                {
                    "pad_date": "2026-01-02",
                    "account": "Assets:Cash",
                    "source": "Equity:Opening",
                    "amount": "5",
                    "commodity": "USD",
                    "check_account": "Assets:Cash",
                    "check_date": "2026-01-04",
                    "new_pad": True,
                    "new_check": False,
                }
            ],
        },
        {
            "root": "/ledgers/L/main.bean",
            "app_local_data": _ALD,
            "workspace_key": "k1",
            "lineage": "lin1",
            "generation": 2,
            "mutator": "txn.add",
            "request": {
                "date": "2026-01-03",
                "flag": "*",
                "payee": None,
                "narration": "Dinner",
                "tags": [],
                "links": [],
                "postings": [
                    {"account": "Expenses:Food", "amount": "4.50", "commodity": "USD"},
                    {"account": "Assets:Cash", "amount": None, "commodity": None},
                ],
            },
        },
        needs_engine_lock=True,
    ),
    "create": OpSpec(
        CreateParams,
        CreateResult,
        {
            "outcome": "not_created",
            "reason": "taken",
            "folder": "/ledgers/Books",
            "path": "/ledgers/Books/main.beancount",
            "detail": None,
            "errno": None,
            "left": ["prices"],
        },
        _CREATE,
        needs_engine_lock=True,
    ),
    "create_outcome": OpSpec(
        CreateParams,
        CreateOutcomeResult,
        {"manifest": "absent", "left": ["main.beancount"], "errno": None},
        _CREATE,
        needs_engine_lock=True,
    ),
    "copy": OpSpec(
        CopyParams,
        CreateResult,
        {
            "outcome": "not_created",
            "reason": "source_changed",
            "folder": "/ledgers/Books copy",
            "path": "/ledgers/Books/main.beancount",
            "detail": None,
            "errno": None,
            "left": [],
        },
        _COPY,
        needs_engine_lock=True,
    ),
    "copy_outcome": OpSpec(
        CopyParams,
        CreateOutcomeResult,
        {"manifest": "absent", "left": ["main.beancount"], "errno": None},
        _COPY,
        needs_engine_lock=True,
    ),
}


def _model(name: str, doc: str, fields: dict[str, Any], example: dict[str, Any]) -> type[Message]:
    """A message model built from field annotations, one per op, so the schema names each op's messages. A
    `decision` field is optional (absent when the reply carries none)."""
    namespace: dict[str, Any] = {
        **({"decision": None} if "decision" in fields else {}),
        "__annotations__": fields,
        "__doc__": doc,
        "__module__": __name__,
        "__qualname__": name,
        "model_config": ConfigDict(strict=True, extra="forbid", frozen=True, json_schema_extra={"examples": [example]}),
    }
    return type(name, (Message,), namespace)


def model_stem(op: str) -> str:
    """The name the schema gives an op's messages: `recover_list` -> `RecoverList` (`RecoverListRequest`, ...)."""
    return "".join(part.capitalize() for part in op.split("_"))


def _request_model(op: str, spec: OpSpec) -> type[Message]:
    fields = {"v": Literal[7], "id": RequestId, "op": Literal[op], "params": spec.params}
    params = spec.example_params or {}
    example: dict[str, Any] = {"v": PROTOCOL_VERSION, "id": 1, "op": op, "params": params}
    return _model(f"{model_stem(op)}Request", f"The `{op}` request.", fields, example)


def _reply_model(op: str, spec: OpSpec) -> type[Message]:
    fields = {
        "v": Literal[7],
        "id": RequestId,
        "op": Literal[op],
        "ok": Literal[True],
        "result": spec.result,
        "decision": Decision | None,
    }
    example: dict[str, Any] = {"v": PROTOCOL_VERSION, "id": 1, "op": op, "ok": True, "result": spec.example_result}
    return _model(f"{model_stem(op)}Reply", f"The accepted reply to `{op}`.", fields, example)


class Refusal(Message):
    """A refused request, or a line that was not a request. `id` and `op` are those of the request when it could
    be read that far, else null; `op` is null too when it cannot be echoed exactly (not valid Unicode, or longer
    than 128 characters)."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "examples": [
                {
                    "v": PROTOCOL_VERSION,
                    "id": 1,
                    "op": "ping",
                    "ok": False,
                    "error": {"key": "protocol.handshake_required", "message": "Send handshake first."},
                },
                {
                    "v": PROTOCOL_VERSION,
                    "id": None,
                    "op": None,
                    "ok": False,
                    "error": {"key": "protocol.malformed", "message": "The line is not JSON."},
                },
            ]
        },
    )
    v: Literal[7]
    id: RequestId | None
    op: str | None
    ok: Literal[False]
    error: RefusalBody
    decision: Decision | None = None


REQUEST_MODELS: dict[str, type[Message]] = {op: _request_model(op, spec) for op, spec in OPS.items()}
REPLY_MODELS: dict[str, type[Message]] = {op: _reply_model(op, spec) for op, spec in OPS.items()}
JOB_MESSAGES: tuple[type[Message], ...] = (ProgressEvent, GateEvent, CommittedEvent, ProceedControl)
