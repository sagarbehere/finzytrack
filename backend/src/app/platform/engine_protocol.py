"""The main side's codec for the engine protocol (ADR-0054 decision 2; EP-06: one parser per edge).

The protocol's source is the engine's message models; `contracts/engine-protocol.schema.json` is generated from
them. The main sidecar cannot import the engine, so this module decodes replies strictly by hand, and
`tests/platform/test_engine_protocol.py` holds it to the committed schema: same version, ops, refusal keys and line
limit, every schema example decodes, and a mutated reply is refused here exactly when the schema refuses it.

Pure: no I/O. `decode_reply` reads one line the engine sent while a request is in flight: `Accepted` or an
`EngineRefusal` (the reply, with the engine's `decision` if it carries one), one of the job's messages (`Progress`,
`GateReached`, `Committed`; version 2, S0057), or a `Violation` (not a valid message for this request; the client
then stops the engine). Whether a job message comes in a valid order (one gate; `committed` only after `proceed`) is
the client's to check: it knows what it sent. `encode_proceed` is the sidecar's answer to a gate.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, cast

from app.platform import windows_paths
from app.platform.engine import (
    OLD_FIELDS,
    PHASES,
    PREVIEW_CHANGES,
    ActOutcome,
    ActOutcomeKind,
    Committed,
    CreateAnswer,
    CreateFacts,
    CreateOutcomeKind,
    Decision,
    DecisionScalar,
    EngineInfo,
    EngineRefusal,
    EntryKind,
    EntrySeen,
    FolderIdentity,
    GateReached,
    InspectedFile,
    JournalFile,
    JournalListing,
    KeptCopySeen,
    ListedJournal,
    ManifestSeen,
    OpenAnswer,
    OpenDrive,
    OpenOutcome,
    OpenRefusal,
    OutcomeFacts,
    Phase,
    Pong,
    PreviewAnswer,
    PreviewBalance,
    PreviewChange,
    PreviewDelta,
    PreviewEntry,
    PreviewError,
    PreviewFile,
    PreviewOld,
    PreviewOutcome,
    PreviewPad,
    PreviewPosting,
    PreviewSplice,
    PreviewStale,
    PreviewStep,
    Progress,
    Publish,
    RebuildAnswer,
    RebuildOutcome,
    RebuildRefusal,
    RecordSeen,
    RefusalKey,
    SaveAnswer,
    SaveOutcomeKind,
    TryOutcome,
    TryOutcomeKind,
    UnlistedFolder,
)

PROTOCOL_VERSION = 7
MAX_LINE_BYTES = 256 * 1024 * 1024
"""The protocol's line guard (S0120, ADR-0008 amendment of 2026-11-15): against a broken engine, far above any ledger
file. A request over it is not sent (`too_large`); a reply over it is cut and is a violation; the engine refuses an
answer over it (`engine.result_too_large`) before sending it."""
MAX_ID = 2**31 - 1
OPS = (
    "handshake",
    "ping",
    "recover_list",
    "recover_try",
    "recover_act",
    "save",
    "save_outcome",
    "rebuild",
    "identify",
    "open",
    "preview",
    "create",
    "create_outcome",
    "copy",
    "copy_outcome",
)
# The members of `RefusalKey` (the contract test checks both against the schema).
REFUSAL_KEYS = frozenset(
    {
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
    }
)
OK_KEYS = frozenset({"v", "id", "op", "ok", "result"})
REFUSAL_REPLY_KEYS = frozenset({"v", "id", "op", "ok", "error"})
DECISION_KEY = "decision"  # optional on both kinds of reply
PROGRESS_KEYS = frozenset({"v", "id", "op", "event", "phase"})
EVENT_KEYS = frozenset({"v", "id", "op", "event"})  # gate, committed
DECISION_KEYS = frozenset({"table", "version", "inputs", "output"})
NAME_CHARS = 64  # the longest decision table name and output


@dataclass(frozen=True, slots=True)
class Accepted:
    """An accepted reply's `result` object, still plain data; the op's decoder types it."""

    result: Mapping[str, object]
    decision: Decision | None = None


@dataclass(frozen=True, slots=True)
class Violation:
    """Not a valid reply to the request in flight."""

    detail: str


ABS_PATHS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("recover_list", ("app_local_data",)),
    ("recover_try", ("app_local_data", "journal_dir")),
    ("recover_act", ("app_local_data", "journal_dir", "file")),
    ("save", ("root", "changes.*.path", "app_local_data", "confine.path")),
    ("save_outcome", ("app_local_data", "targets.*.path")),
    ("rebuild", ("root", "app_local_data")),
    ("identify", ("path",)),
    ("open", ("root", "app_local_data")),
    ("preview", ("root", "app_local_data")),
    ("create", ("target",)),
    ("create_outcome", ("target",)),
    ("copy", ("target", "source", "app_local_data", "legacy_locks.*")),
    ("copy_outcome", ("target", "source", "app_local_data", "legacy_locks.*")),
)
"""Where each op's params hold an absolute path (the schema's `AbsPath`; `*` is each item of a list; the contract test
holds the table to the schema): on Windows `encode_request` gives each the engine's normal form (S0146, BL-0087)."""


def encode_request(rid: int, op: str, params: Mapping[str, object], platform: str = sys.platform) -> bytes:
    """One request line. `params` must be JSON data (no NaN or infinity). On Windows every absolute path at its op's
    `ABS_PATHS` is put in the engine's normal form (`windows_paths.normal`: the drive letter upper case, the
    long-path prefix off), wherever it came from (a stored workspace, the registry, a request, config, a flag): the
    engine's contract refuses any other spelling (`path_not_normal`; owner, 2026-11-22). On macOS and Linux the
    params are sent as given."""
    if platform == "win32":
        params = _normalized(params, next((at for name, at in ABS_PATHS if name == op), ()))
    body = {"v": PROTOCOL_VERSION, "id": rid, "op": op, "params": dict(params)}
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode() + b"\n"


def _normalized(params: Mapping[str, object], at: tuple[str, ...]) -> Mapping[str, object]:
    out: object = params
    for where in at:
        out = _normal_at(out, where.split("."))
    return cast("Mapping[str, object]", out)


def _normal_at(value: object, steps: list[str]) -> object:
    """`value` with the text at `steps` normalized (a copy along the way, the caller's data untouched); anything that
    is not there, or not of the shape, is left for the engine to refuse."""
    if not steps:
        return windows_paths.normal(value) if isinstance(value, str) else value
    head, rest = steps[0], steps[1:]
    if head == "*":
        return [_normal_at(v, rest) for v in cast("list[object]", value)] if isinstance(value, list) else value
    if not isinstance(value, Mapping):
        return value
    m = cast("Mapping[str, object]", value)
    return {**m, head: _normal_at(m[head], rest)} if head in m else m


def encode_proceed(rid: int, op: str) -> bytes:
    """The sidecar's answer to the gate of request `rid` (engine-jobs §4)."""
    body = {"v": PROTOCOL_VERSION, "id": rid, "op": op, "control": "proceed"}
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"


def _refuse_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        msg = "duplicate key"
        raise ValueError(msg)
    return dict(pairs)


def _refuse_constant(name: str) -> Any:
    msg = f"{name} is not JSON"
    raise ValueError(msg)


def _is_id(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_ID


def _is_int(value: object) -> bool:
    return type(value) is int


def foreign_version(line: bytes) -> int | None:
    """The protocol version of a reply from an engine that speaks another one, else None.

    Every message carries `v`, the sender's protocol version, at its top level; that is the one part of the
    protocol no version may change (S0035 verifier F2). A reply whose `v` is an integer other than
    `PROTOCOL_VERSION` is read no further: its shape belongs to a protocol this side does not know.
    """
    try:
        data: object = json.loads(line.decode("utf-8"), parse_float=Decimal)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    v = cast("dict[str, object]", data).get("v")
    return v if type(v) is int and v != PROTOCOL_VERSION else None


def decode_reply(
    line: bytes, rid: int, op: str
) -> Accepted | EngineRefusal | Progress | GateReached | Committed | Violation:
    """Decode one line the engine sent while request `rid` for `op` is in flight."""
    if not line.endswith(b"\n"):
        return Violation("the reply line was cut off (no newline before the end of the stream)")
    if len(line) - 1 > MAX_LINE_BYTES:
        return Violation(f"the reply is longer than {MAX_LINE_BYTES} bytes")
    try:
        data: object = json.loads(
            line.decode("utf-8"),
            object_pairs_hook=_refuse_duplicates,
            parse_constant=_refuse_constant,
            parse_float=Decimal,
        )
    except ValueError:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return Violation("the reply is not one JSON value in UTF-8")
    except RecursionError:  # S0035 verifier F4(a)
        return Violation("the reply nests too deeply")
    if not isinstance(data, dict):
        return Violation("the reply is not a JSON object")
    reply = cast("dict[str, object]", data)
    if "event" in reply:
        return _event(reply, rid, op)
    ok = reply.get("ok")
    if type(ok) is not bool:
        return Violation("`ok` must be true or false")
    decision: Decision | None = None
    if DECISION_KEY in reply:
        found = _decision(reply.pop(DECISION_KEY))
        if isinstance(found, Violation):
            return found
        decision = found
    if frozenset(reply) != (OK_KEYS if ok else REFUSAL_REPLY_KEYS):
        return Violation(f"unexpected keys {sorted(reply)}")
    if not (_is_int(reply["v"]) and reply["v"] == PROTOCOL_VERSION):
        return Violation(f"`v` is not {PROTOCOL_VERSION}")
    if ok:
        if not (_is_id(reply["id"]) and reply["id"] == rid) or reply["op"] != op:
            return Violation("the reply answers another request")
        result = reply["result"]
        if not isinstance(result, dict):
            return Violation("`result` must be an object")
        return Accepted(cast("dict[str, object]", result), decision)
    refusal = _refusal(reply, rid, op)
    if isinstance(refusal, EngineRefusal) and decision is not None:
        return EngineRefusal(refusal.key, refusal.message, decision)
    return refusal


def _event(message: dict[str, object], rid: int, op: str) -> Progress | GateReached | Committed | Violation:
    """A job message (version 2): `progress` with a phase, `gate`, or `committed`, for this request."""
    event = message.get("event")
    if not isinstance(event, str) or event not in ("progress", "gate", "committed"):
        return Violation("`event` is not one of progress, gate, committed")
    if frozenset(message) != (PROGRESS_KEYS if event == "progress" else EVENT_KEYS):
        return Violation(f"unexpected keys {sorted(message)} in a {event} message")
    if not (_is_int(message["v"]) and message["v"] == PROTOCOL_VERSION):
        return Violation(f"`v` is not {PROTOCOL_VERSION}")
    if not (_is_id(message["id"]) and message["id"] == rid) or message["op"] != op:
        return Violation(f"the {event} message is for another request")
    if event == "gate":
        return GateReached()
    if event == "committed":
        return Committed()
    phase = message["phase"]
    if not isinstance(phase, str) or phase not in PHASES:
        return Violation("`phase` is not a known phase")
    return Progress(cast("Phase", phase))


def _decision(value: object) -> Decision | Violation | None:
    """The `decision` of a reply (§12), or None when it is null (the schema allows null: no decision)."""
    if value is None:
        return None
    if not isinstance(value, dict):
        return Violation("`decision` must be an object")
    body = cast("dict[str, object]", value)
    if frozenset(body) != DECISION_KEYS:
        return Violation(f"unexpected decision keys {sorted(body)}")
    table, version, inputs, output = body["table"], body["version"], body["inputs"], body["output"]
    if not (isinstance(table, str) and 1 <= len(table) <= NAME_CHARS):
        return Violation("the decision's `table` must be a short name")
    if not (_is_int(version) and cast("int", version) >= 1):
        return Violation("the decision's `version` must be a positive integer")
    if not (isinstance(output, str) and 1 <= len(output) <= NAME_CHARS):
        return Violation("the decision's `output` must be a short name")
    if not isinstance(inputs, dict):
        return Violation("the decision's `inputs` must be an object")
    flat = cast("dict[str, object]", inputs)
    if not all(v is None or isinstance(v, (str, bool)) or _is_int(v) for v in flat.values()):
        return Violation("the decision's `inputs` must be flat scalars")
    return Decision(table, cast("int", version), cast("dict[str, DecisionScalar]", flat), output)


def _refusal(reply: dict[str, object], rid: int, op: str) -> EngineRefusal | Violation:
    rid_ok = reply["id"] is None or (_is_id(reply["id"]) and reply["id"] == rid)
    op_ok = reply["op"] is None or reply["op"] == op
    if not (rid_ok and op_ok):
        return Violation("the refusal answers another request")
    error = reply["error"]
    if not isinstance(error, dict):
        return Violation("`error` must be an object")
    body = cast("dict[str, object]", error)
    key, message = body.get("key"), body.get("message")
    if set(body) != {"key", "message"} or key not in REFUSAL_KEYS or not isinstance(message, str) or not message:
        return Violation("`error` must have a known key and a message")
    return EngineRefusal(cast("RefusalKey", key), message)


def decode_info(result: Mapping[str, object]) -> EngineInfo | Violation:
    """The `handshake` result."""
    protocol, engine, beancount = result.get("protocol"), result.get("engine_version"), result.get("beancount_version")
    if set(result) != {"protocol", "engine_version", "beancount_version"}:
        return Violation(f"unexpected handshake keys {sorted(result)}")
    if not (
        _is_int(protocol) and cast("int", protocol) >= 1 and isinstance(engine, str) and isinstance(beancount, str)
    ):
        return Violation("the handshake result has the wrong types")
    return EngineInfo(protocol=cast("int", protocol), engine_version=engine, beancount_version=beancount)


def decode_pong(result: Mapping[str, object]) -> Pong | Violation:
    """The `ping` result."""
    if dict(result) != {"status": "ok"}:
        return Violation("the ping result is not {status: ok}")
    return Pong()


# -- Recover-all's results (S0062): strict, by hand, held to the schema by the contract test ----------------------

_SHA256 = re.compile(r"[0-9a-f]{64}")
_KINDS: frozenset[str] = frozenset({"file", "dir", "link", "other"})


class _Bad(Exception):
    """A result that is not of its op's shape (becomes a `Violation`)."""


def _keys(value: object, keys: frozenset[str], what: str) -> dict[str, object]:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != keys:
        msg = f"{what} must be an object with exactly {sorted(keys)}"
        raise _Bad(msg)
    return cast("dict[str, object]", value)


def _text(value: object, what: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str):
        msg = f"{what} must be a string"
        raise _Bad(msg)
    return value


def _name(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        msg = f"{what} must be a non-empty string"
        raise _Bad(msg)
    return value


_WINDOWS_ABSOLUTE: Final = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/]{2}(?:[^.\\/]|[.][^\\/]))")


def is_absolute(value: str, platform: str = sys.platform) -> bool:
    """Whether `value` is an absolute path of the OS `platform` names, as the engine there sends it (S0127): `/...` on
    macOS and Linux; on Windows a drive (`C:\\...`) or UNC (`\\\\server\\share...`, `\\\\?\\...`) path, never a
    device path (`\\\\.\\`). The engine's own rule is its path model (`ledger_engine.fs.pathmodel`); the contract
    states both spellings."""
    if platform != "win32":
        return value.startswith("/")
    return _WINDOWS_ABSOLUTE.match(value) is not None


def _path(value: object, what: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not is_absolute(value):
        msg = f"{what} must be an absolute path"
        raise _Bad(msg)
    return value


def _int(value: object, what: str, *, nullable: bool = False, low: int | None = None) -> int | None:
    if value is None and nullable:
        return None
    if not _is_int(value) or (low is not None and cast("int", value) < low):
        msg = f"{what} must be an integer" + ("" if low is None else f" of at least {low}")
        raise _Bad(msg)
    return cast("int", value)


def _bool(value: object, what: str) -> bool:
    if type(value) is not bool:
        msg = f"{what} must be true or false"
        raise _Bad(msg)
    return value


def _list(value: object, what: str) -> list[object]:
    if not isinstance(value, list):
        msg = f"{what} must be a list"
        raise _Bad(msg)
    return cast("list[object]", value)


def _choice(value: object, allowed: frozenset[str], what: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        msg = f"{what} must be one of {sorted(allowed)}"
        raise _Bad(msg)
    return value


def _decoded[T](decode: Callable[[Mapping[str, object]], T], result: Mapping[str, object]) -> T | Violation:
    try:
        return decode(result)
    except _Bad as e:
        return Violation(str(e))


def _journal_file(value: object) -> JournalFile:
    o = _keys(value, frozenset({"path", "path_key", "created"}), "a journal file")
    return JournalFile(
        cast("str", _path(o["path"], "path")),
        cast("str", _path(o["path_key"], "path_key")),
        _bool(o["created"], "created"),
    )


_LISTED = frozenset({"journal_dir", "name", "readable", "workspace_key", "lineage", "files", "errno"})


def _listed(value: object) -> ListedJournal:
    o = _keys(value, _LISTED, "a listed journal")
    return ListedJournal(
        journal_dir=cast("str", _path(o["journal_dir"], "journal_dir")),
        name=_name(o["name"], "name"),
        readable=_bool(o["readable"], "readable"),
        workspace_key=_text(o["workspace_key"], "workspace_key", nullable=True),
        lineage=_text(o["lineage"], "lineage", nullable=True),
        files=tuple(_journal_file(f) for f in _list(o["files"], "files")),
        errno=_int(o["errno"], "errno", nullable=True),
    )


def _unlisted(value: object) -> UnlistedFolder:
    o = _keys(value, frozenset({"folder", "errno", "linked"}), "an unlisted folder")
    return UnlistedFolder(
        cast("str", _path(o["folder"], "folder")),
        _int(o["errno"], "errno", nullable=True),
        _bool(o["linked"], "linked"),
    )


def _listing(result: Mapping[str, object]) -> JournalListing:
    o = _keys(dict(result), frozenset({"journals", "unlisted", "parts_removed"}), "the recover_list result")
    return JournalListing(
        journals=tuple(_listed(j) for j in _list(o["journals"], "journals")),
        unlisted=tuple(_unlisted(u) for u in _list(o["unlisted"], "unlisted")),
        parts_removed=cast("int", _int(o["parts_removed"], "parts_removed", low=0)),
    )


def decode_recover_list(result: Mapping[str, object]) -> JournalListing | Violation:
    """The `recover_list` result."""
    return _decoded(_listing, result)


def _seen(value: object) -> EntrySeen:
    o = _keys(value, frozenset({"kind", "sha256", "size"}), "an entry seen")
    sha = _text(o["sha256"], "sha256", nullable=True)
    if sha is not None and not _SHA256.fullmatch(sha):
        msg = "sha256 must be 64 lowercase hex digits"
        raise _Bad(msg)
    kind = cast("EntryKind", _choice(o["kind"], _KINDS, "kind"))
    return EntrySeen(kind, sha, _int(o["size"], "size", nullable=True, low=0))


def _kept(value: object) -> KeptCopySeen:
    o = _keys(value, frozenset({"name", "path", "seen"}), "a kept copy")
    return KeptCopySeen(_name(o["name"], "name"), cast("str", _path(o["path"], "path")), _seen(o["seen"]))


_INSPECTED = frozenset({"path", "created", "reachable", "now", "kept", "errno", "backup"})


def _inspected(value: object) -> InspectedFile:
    o = _keys(value, _INSPECTED, "an inspected file")
    return InspectedFile(
        path=cast("str", _path(o["path"], "path")),
        created=_bool(o["created"], "created"),
        reachable=_bool(o["reachable"], "reachable"),
        now=None if o["now"] is None else _seen(o["now"]),
        kept=tuple(_kept(k) for k in _list(o["kept"], "kept")),
        errno=_int(o["errno"], "errno", nullable=True),
        backup=_path(o["backup"], "backup", nullable=True),
    )


_TRY = frozenset({"outcome", "cause", "path", "entry", "detail", "errno", "inspection"})
_TRY_OUTCOMES: frozenset[str] = frozenset({"resolved", "stopped", "failed"})


def _try(result: Mapping[str, object]) -> TryOutcome:
    o = _keys(dict(result), _TRY, "the recover_try result")
    inspection = o["inspection"]
    outcome = cast("TryOutcomeKind", _choice(o["outcome"], _TRY_OUTCOMES, "outcome"))
    return TryOutcome(
        outcome=outcome,
        cause=_text(o["cause"], "cause", nullable=True),
        path=_path(o["path"], "path", nullable=True),
        entry=_path(o["entry"], "entry", nullable=True),
        detail=_text(o["detail"], "detail", nullable=True),
        errno=_int(o["errno"], "errno", nullable=True),
        inspection=None if inspection is None else tuple(_inspected(i) for i in _list(inspection, "inspection")),
    )


def decode_recover_try(result: Mapping[str, object]) -> TryOutcome | Violation:
    """The `recover_try` result."""
    return _decoded(_try, result)


_ACT = frozenset({"outcome", "reason", "path", "detail", "errno"})
_ACT_OUTCOMES: frozenset[str] = frozenset({"done", "refused", "failed"})


def _act(result: Mapping[str, object]) -> ActOutcome:
    o = _keys(dict(result), _ACT, "the recover_act result")
    outcome = cast("ActOutcomeKind", _choice(o["outcome"], _ACT_OUTCOMES, "outcome"))
    return ActOutcome(
        outcome=outcome,
        reason=_text(o["reason"], "reason", nullable=True),
        path=_path(o["path"], "path", nullable=True),
        detail=_text(o["detail"], "detail", nullable=True),
        errno=_int(o["errno"], "errno", nullable=True),
    )


def decode_recover_act(result: Mapping[str, object]) -> ActOutcome | Violation:
    """The `recover_act` result."""
    return _decoded(_act, result)


_SAVE = frozenset(
    {
        "outcome",
        "reason",
        "path",
        "entry",
        "detail",
        "unchanged",
        "changed",
        "open_journal",
        "cause",
        "cause_path",
        "published",
    }
)
_SAVE_OUTCOMES: frozenset[str] = frozenset({"saved", "refused", "not_saved", "unfinished"})


def _save(result: Mapping[str, object]) -> SaveAnswer:
    o = _keys(dict(result), _SAVE, "the save result")
    return SaveAnswer(
        outcome=cast("SaveOutcomeKind", _choice(o["outcome"], _SAVE_OUTCOMES, "outcome")),
        reason=_text(o["reason"], "reason", nullable=True),
        path=_path(o["path"], "path", nullable=True),
        entry=_path(o["entry"], "entry", nullable=True),
        detail=_text(o["detail"], "detail", nullable=True),
        unchanged=_bool(o["unchanged"], "unchanged"),
        open_journal=_bool(o["open_journal"], "open_journal"),
        cause=_text(o["cause"], "cause", nullable=True),
        cause_path=_path(o["cause_path"], "cause_path", nullable=True),
        published=_bool(o["published"], "published"),
        changed=_path(o["changed"], "changed", nullable=True),
    )


def decode_save(result: Mapping[str, object]) -> SaveAnswer | Violation:
    """The `save` result."""
    return _decoded(_save, result)


_REBUILD = frozenset(
    {
        "outcome",
        "fingerprint",
        "entries",
        "errors",
        "publish",
        "number",
        "ledger_version",
        "removed",
        "remove_failed",
        "refusal",
        "refused",
        "line",
    }
)
REBUILD_OUTCOMES: frozenset[str] = frozenset({"loaded", "moved", "fresh", "paused", "refused"})
REBUILD_REFUSALS: frozenset[str] = frozenset(
    {"number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"}
)
OPEN_REFUSALS: frozenset[str] = frozenset(
    {"encrypted", "number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"}
)
PUBLISH: frozenset[str] = frozenset({"published", "fresh", "inexact", "replaced", "incomplete"})
_LEDGER_VERSION = re.compile(r"[1-9][0-9]*/sha256:[0-9a-f]{64}")


MAX_NUMBER = 999_999_999_999  # the engine's `mirror.publish.MAX_NUMBER`, as the schema bounds it


def _number(value: object) -> int | None:
    number = _int(value, "number", nullable=True, low=1)
    if number is not None and number > MAX_NUMBER:
        msg = f"number must be at most {MAX_NUMBER}"
        raise _Bad(msg)
    return number


def _rebuild(result: Mapping[str, object]) -> RebuildAnswer:
    """S0087: the publish's fields are each checked as the schema checks them; nothing gates on them (they are
    logged), so how they go together is the engine's (`ledger_engine.protocol.rebuild`)."""
    o = _keys(dict(result), _REBUILD, "the rebuild result")
    version = _text(o["ledger_version"], "ledger_version", nullable=True)
    if version is not None and _LEDGER_VERSION.fullmatch(version) is None:
        msg = "ledger_version must be <number>/sha256:<digest>"
        raise _Bad(msg)
    return RebuildAnswer(
        outcome=cast("RebuildOutcome", _choice(o["outcome"], REBUILD_OUTCOMES, "outcome")),
        fingerprint=_name(o["fingerprint"], "fingerprint"),
        entries=cast("int", _int(o["entries"], "entries", low=0)),
        errors=cast("int", _int(o["errors"], "errors", low=0)),
        publish=None if o["publish"] is None else cast("Publish", _choice(o["publish"], PUBLISH, "publish")),
        number=_number(o["number"]),
        ledger_version=version,
        removed=cast("int", _int(o["removed"], "removed", low=0)),
        remove_failed=cast("int", _int(o["remove_failed"], "remove_failed", low=0)),
        refusal=None
        if o["refusal"] is None
        else cast("RebuildRefusal", _choice(o["refusal"], REBUILD_REFUSALS, "refusal")),
        refused=_path(o["refused"], "refused", nullable=True),
        line=_int(o["line"], "line", nullable=True, low=1),
    )


def decode_rebuild(result: Mapping[str, object]) -> RebuildAnswer | Violation:
    """The `rebuild` result (S0070)."""
    return _decoded(_rebuild, result)


_OPEN = frozenset(
    {
        "outcome",
        "entries",
        "errors",
        "publish",
        "number",
        "ledger_version",
        "removed",
        "remove_failed",
        "refused",
        "refusal",
        "line",
        "drives",
    }
)
OPEN_OUTCOMES: frozenset[str] = frozenset({"loaded", "moved", "fresh", "paused", "refused"})
OPEN_DRIVES: frozenset[str] = frozenset({"best_effort", "network_share"})


def _drives(value: object) -> tuple[OpenDrive, ...]:
    """S0212: the open's kinds of drive, each a word the engine has, each once (the schema's `uniqueItems`)."""
    if not isinstance(value, list):
        msg = "drives must be an array"
        raise _Bad(msg)
    kinds = [_choice(v, OPEN_DRIVES, "a drive") for v in cast("list[object]", value)]
    if len(set(kinds)) != len(kinds):
        msg = "drives must name each kind once"
        raise _Bad(msg)
    return tuple(cast("list[OpenDrive]", kinds))


def _open(result: Mapping[str, object]) -> OpenAnswer:
    """S0088: each field checked as the schema checks it; how they go together is the job's
    (`app.platform.engine_jobs.opening`), which treats an answer that does not hold together as a violation."""
    o = _keys(dict(result), _OPEN, "the open result")
    version = _text(o["ledger_version"], "ledger_version", nullable=True)
    if version is not None and _LEDGER_VERSION.fullmatch(version) is None:
        msg = "ledger_version must be <number>/sha256:<digest>"
        raise _Bad(msg)
    return OpenAnswer(
        outcome=cast("OpenOutcome", _choice(o["outcome"], OPEN_OUTCOMES, "outcome")),
        entries=cast("int", _int(o["entries"], "entries", low=0)),
        errors=cast("int", _int(o["errors"], "errors", low=0)),
        publish=None if o["publish"] is None else cast("Publish", _choice(o["publish"], PUBLISH, "publish")),
        number=_number(o["number"]),
        ledger_version=version,
        removed=cast("int", _int(o["removed"], "removed", low=0)),
        remove_failed=cast("int", _int(o["remove_failed"], "remove_failed", low=0)),
        refused=_path(o["refused"], "refused", nullable=True),
        refusal=None if o["refusal"] is None else cast("OpenRefusal", _choice(o["refusal"], OPEN_REFUSALS, "refusal")),
        line=_int(o["line"], "line", nullable=True, low=1),
        drives=_drives(o["drives"]),
    )


def decode_open(result: Mapping[str, object]) -> OpenAnswer | Violation:
    """The `open` result (S0088)."""
    return _decoded(_open, result)


def _identify(result: Mapping[str, object]) -> FolderIdentity:
    o = _keys(dict(result), frozenset({"canonical", "key"}), "the identify result")
    return FolderIdentity(
        canonical=cast("str", _path(o["canonical"], "canonical")), key=cast("str", _path(o["key"], "key"))
    )


def decode_identify(result: Mapping[str, object]) -> FolderIdentity | Violation:
    """The `identify` result (S0184): a folder's canonical path and its `path_key` (engine-jobs §6.3)."""
    return _decoded(_identify, result)


_PREVIEW = frozenset(
    {
        "outcome",
        "files",
        "fingerprint",
        "new_errors",
        "errors",
        "step",
        "reason",
        "path",
        "detail",
        "line",
        "stale",
        "net_effect",
        "entries",
        "later",
        "pads",
    }
)
CHANGE_ID = re.compile(r"[0-9a-z][0-9a-z-]{0,63}")
"""A trail change id's shape, as the engine's schema writes `later` (protocol v5, S0262)."""
PREVIEW_OUTCOMES: frozenset[str] = frozenset({"prepared", "refused", "moved", "paused", "stale"})
PREVIEW_STEPS: frozenset[str] = frozenset({"plan", "apply", "parse", "diff", "spans", "load", "errors"})
PREVIEW_STALE: frozenset[str] = frozenset({"unpublished", "other_generation", "not_fresh"})
REASON_CHARS = 64


def _sha(value: object, what: str) -> str:
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        msg = f"{what} must be a SHA-256 in lower-case hex"
        raise _Bad(msg)
    return value


def _digits(text: str) -> bool:
    return text != "" and text.isascii() and text.isdigit()


def _plain_number(value: object, what: str, *, nullable: bool = False) -> str | None:
    """The schema's `Number`: `-`, digits, then `.` and digits or nothing (the mirror's plain notation; protocol v3).
    The same notation's other checks: the engine's schema pattern (`ledger_engine.protocol.messages.Number`) and
    `text_rules.plain_number`; the sidecar's input form is `app.ops.fields` (S0235 round 1, V-F8)."""
    if value is None and nullable:
        return None
    body = value.removeprefix("-") if isinstance(value, str) else ""
    whole, point, fraction = body.partition(".")
    if not (_digits(whole) and (not point or _digits(fraction))):
        msg = f"{what} must be a number in plain notation"
        raise _Bad(msg)
    return cast("str", value)


def _iso_date(value: object, what: str, *, nullable: bool = False) -> str | None:
    """The schema's `IsoDate`: `NNNN-NN-NN`, digits only (its pattern; protocol v3)."""
    if value is None and nullable:
        return None
    parts = value.split("-") if isinstance(value, str) else []
    if [len(p) for p in parts] != [4, 2, 2] or not all(_digits(p) for p in parts):
        msg = f"{what} must be YYYY-MM-DD"
        raise _Bad(msg)
    return cast("str", value)


def _splice(value: object) -> PreviewSplice:
    o = _keys(value, frozenset({"start", "end", "old", "new", "at"}), "a splice")
    return PreviewSplice(
        start=cast("int", _int(o["start"], "start", low=0)),
        end=cast("int", _int(o["end"], "end", low=0)),
        old=cast("str", _text(o["old"], "old")),
        new=cast("str", _text(o["new"], "new")),
        at=cast("int", _int(o["at"], "at", low=0)),
    )


def _preview_file(value: object) -> PreviewFile:
    o = _keys(value, frozenset({"path", "pre", "post", "text", "pre_size", "splices"}), "a preview file")
    return PreviewFile(
        path=cast("str", _path(o["path"], "path")),
        pre=_sha(o["pre"], "pre"),
        post=_sha(o["post"], "post"),
        text=cast("str", _text(o["text"], "text")),
        pre_size=cast("int", _int(o["pre_size"], "pre_size", low=0)),
        splices=tuple(_splice(x) for x in _list(o["splices"], "splices")),
    )


def _delta(value: object) -> PreviewDelta:
    o = _keys(value, frozenset({"account", "commodity", "delta"}), "a net effect")
    return PreviewDelta(
        account=_name(o["account"], "account"),
        commodity=_name(o["commodity"], "commodity"),
        delta=cast("str", _plain_number(o["delta"], "delta")),
    )


_PAD_KEYS: frozenset[str] = frozenset(
    {"pad_date", "account", "source", "amount", "commodity", "check_account", "check_date", "new_pad", "new_check"}
)


def _pad(value: object) -> PreviewPad:
    """Protocol v7 (S2000): one fill of the plan's pads (`PreviewPad`), each field as the schema checks it."""
    o = _keys(value, _PAD_KEYS, "a pad's fill")
    return PreviewPad(
        pad_date=cast("str", _iso_date(o["pad_date"], "pad_date")),
        account=_name(o["account"], "account"),
        source=_name(o["source"], "source"),
        amount=cast("str", _plain_number(o["amount"], "amount")),
        commodity=_name(o["commodity"], "commodity"),
        check_account=_name(o["check_account"], "check_account"),
        check_date=cast("str", _iso_date(o["check_date"], "check_date")),
        new_pad=_bool(o["new_pad"], "new_pad"),
        new_check=_bool(o["new_check"], "new_check"),
    )


def _posting(value: object) -> PreviewPosting:
    o = _keys(value, frozenset({"account", "amount", "commodity"}), "a posting")
    commodity = o["commodity"]
    return PreviewPosting(
        account=_name(o["account"], "account"),
        amount=_plain_number(o["amount"], "amount", nullable=True),
        commodity=None if commodity is None else _name(commodity, "commodity"),
    )


_ENTRY = frozenset(
    {"change", "key_digest", "content_hash", "date", "flag", "payee", "narration", "tags", "links", "postings", "old"}
)


def _texts(value: object, what: str) -> tuple[str, ...]:
    return tuple(cast("str", _text(x, what)) for x in _list(value, what))


_NEVER_NULL: Final = frozenset({"date", "flag", "narration", "tags", "links", "postings"})


def _flag(value: object, what: str) -> str:
    flag = _name(value, what)
    if len(flag) > 1:
        msg = f"{what} must be one character"
        raise _Bad(msg)
    return flag


def _old(value: object) -> PreviewOld:
    """Protocol v6 (S0268): a changed entry's values before, held to the schema's rules: `changed` names known
    fields, at least one, each once; a field it does not name is null, one it names (other than `payee`) is not. The
    names are kept in `OLD_FIELDS`' order."""
    o = _keys(value, frozenset({"changed", *OLD_FIELDS}), "old")
    named = [_choice(x, frozenset(OLD_FIELDS), "old.changed") for x in _list(o["changed"], "old.changed")]
    if not named or len(set(named)) != len(named):
        msg = "old.changed must name at least one field, each once"
        raise _Bad(msg)
    for f in OLD_FIELDS:
        if (f not in named and o[f] is not None) or (f in named and f in _NEVER_NULL and o[f] is None):
            msg = f"old.{f} does not agree with old.changed"
            raise _Bad(msg)
    return PreviewOld(
        changed=tuple(f for f in OLD_FIELDS if f in named),
        date=_iso_date(o["date"], "old.date", nullable=True),
        flag=None if o["flag"] is None else _flag(o["flag"], "old.flag"),
        payee=_text(o["payee"], "old.payee", nullable=True),
        narration=_text(o["narration"], "old.narration", nullable=True),
        tags=None if o["tags"] is None else _texts(o["tags"], "old.tags"),
        links=None if o["links"] is None else _texts(o["links"], "old.links"),
        postings=None if o["postings"] is None else tuple(_posting(x) for x in _list(o["postings"], "old.postings")),
    )


def _entry(value: object) -> PreviewEntry:
    """Protocol v6 (S0268): `change` is added, removed or changed, and `old` is present exactly for a changed entry, so
    no consumer can read a removal as an addition."""
    o = _keys(value, _ENTRY, "an entry")
    change = cast("PreviewChange", _choice(o["change"], PREVIEW_CHANGES, "change"))
    if change == "changed" and o["old"] is None:
        msg = "a changed entry carries old"
        raise _Bad(msg)
    if change != "changed" and o["old"] is not None:
        msg = "old must be null for an added or removed entry"
        raise _Bad(msg)
    old = None if o["old"] is None else _old(o["old"])
    content_hash = o["content_hash"]
    return PreviewEntry(
        key_digest=_sha(o["key_digest"], "key_digest"),
        content_hash=None if content_hash is None else _sha(content_hash, "content_hash"),
        date=cast("str", _iso_date(o["date"], "date")),
        flag=_flag(o["flag"], "flag"),
        payee=_text(o["payee"], "payee", nullable=True),
        narration=cast("str", _text(o["narration"], "narration")),
        tags=_texts(o["tags"], "tags"),
        links=_texts(o["links"], "links"),
        postings=tuple(_posting(x) for x in _list(o["postings"], "postings")),
        change=change,
        old=old,
    )


def _balance(value: object) -> PreviewBalance:
    o = _keys(value, frozenset({"expected", "actual", "commodity"}), "a balance")
    return PreviewBalance(
        expected=cast("str", _plain_number(o["expected"], "expected")),
        actual=_plain_number(o["actual"], "actual", nullable=True),
        commodity=_name(o["commodity"], "commodity"),
    )


def _preview_error(value: object) -> PreviewError:
    o = _keys(value, frozenset({"key", "type", "message", "path", "line", "account", "date", "balance"}), "a new error")
    kind = _name(o["type"], "type")
    if len(kind) > 128:
        msg = "type must be at most 128 characters"
        raise _Bad(msg)
    account = None if o["account"] is None else _name(o["account"], "account")
    date = _iso_date(o["date"], "date", nullable=True)
    balance = None if o["balance"] is None else _balance(o["balance"])  # with its error: `preview._holds_together`
    return PreviewError(
        key=_sha(o["key"], "key"),
        type=kind,
        message=cast("str", _text(o["message"], "message")),
        path=_path(o["path"], "path", nullable=True),
        line=_int(o["line"], "line", nullable=True, low=1),
        account=account,
        date=date,
        balance=balance,
    )


def _preview(result: Mapping[str, object]) -> PreviewAnswer:
    """S0116: each field checked as the schema checks it; how they go together is the preview job's (S0117,
    `app.platform.engine_jobs.preview._holds_together`)."""
    o = _keys(dict(result), _PREVIEW, "the preview result")
    fingerprint = _text(o["fingerprint"], "fingerprint", nullable=True)
    if fingerprint == "":
        msg = "fingerprint must not be empty"
        raise _Bad(msg)
    reason = _text(o["reason"], "reason", nullable=True)
    if reason is not None and not 1 <= len(reason) <= REASON_CHARS:
        msg = f"reason must be 1 to {REASON_CHARS} characters"
        raise _Bad(msg)
    step, stale = o["step"], o["stale"]
    return PreviewAnswer(
        outcome=cast("PreviewOutcome", _choice(o["outcome"], PREVIEW_OUTCOMES, "outcome")),
        files=tuple(_preview_file(f) for f in _list(o["files"], "files")),
        fingerprint=fingerprint,
        new_errors=tuple(_preview_error(e) for e in _list(o["new_errors"], "new_errors")),
        errors=cast("int", _int(o["errors"], "errors", low=0)),
        step=None if step is None else cast("PreviewStep", _choice(step, PREVIEW_STEPS, "step")),
        reason=reason,
        path=_path(o["path"], "path", nullable=True),
        detail=_text(o["detail"], "detail", nullable=True),
        line=_int(o["line"], "line", nullable=True, low=1),
        stale=None if stale is None else cast("PreviewStale", _choice(stale, PREVIEW_STALE, "stale")),
        net_effect=tuple(_delta(x) for x in _list(o["net_effect"], "net_effect")),
        entries=None if o["entries"] is None else tuple(_entry(x) for x in _list(o["entries"], "entries")),
        later=_later(o["later"]),
        pads=tuple(_pad(x) for x in _list(o["pads"], "pads")),
    )


def _later(value: object) -> tuple[str, ...]:
    """Protocol v5 (S0262): the later changes an undo's `touched_later` refusal names, each a trail change id."""
    out: list[str] = []
    for item in _list(value, "later"):
        if not isinstance(item, str) or CHANGE_ID.fullmatch(item) is None:
            msg = "later must hold change ids"
            raise _Bad(msg)
        out.append(item)
    return tuple(out)


def decode_preview(result: Mapping[str, object]) -> PreviewAnswer | Violation:
    """The `preview` result (S0116)."""
    return _decoded(_preview, result)


_CREATE = frozenset({"outcome", "reason", "folder", "path", "detail", "errno", "left"})


def _left(value: object) -> tuple[str, ...] | None:
    """`left`: null, or a list of relative paths (the schema's `RelPath`: 1 to 1024 characters, the first neither `/`
    nor NUL)."""
    if value is None:
        return None
    out: list[str] = []
    for item in _list(value, "left"):
        if not isinstance(item, str) or not item or item[0] in "/\x00" or len(item) > 1024:
            msg = "left must hold relative paths"
            raise _Bad(msg)
        out.append(item)
    return tuple(out)


_CREATE_OUTCOMES: frozenset[str] = frozenset({"created", "not_created"})


def _create(result: Mapping[str, object]) -> CreateAnswer:
    o = _keys(dict(result), _CREATE, "the create result")
    return CreateAnswer(
        outcome=cast("CreateOutcomeKind", _choice(o["outcome"], _CREATE_OUTCOMES, "outcome")),
        reason=_text(o["reason"], "reason", nullable=True),
        folder=cast("str", _path(o["folder"], "folder")),
        path=_path(o["path"], "path", nullable=True),
        detail=_text(o["detail"], "detail", nullable=True),
        errno=_int(o["errno"], "errno", nullable=True),
        left=_left(o["left"]),
    )


def decode_create(result: Mapping[str, object]) -> CreateAnswer | Violation:
    """The `create` result (S0080)."""
    return _decoded(_create, result)


_CREATE_FACTS = frozenset({"manifest", "left", "errno"})
_MANIFESTS: frozenset[str] = frozenset({"ours", "foreign", "absent", "unknown"})


def _create_facts(result: Mapping[str, object]) -> CreateFacts:
    o = _keys(dict(result), _CREATE_FACTS, "the create_outcome result")
    return CreateFacts(
        manifest=cast("ManifestSeen", _choice(o["manifest"], _MANIFESTS, "manifest")),
        left=_left(o["left"]),
        errno=_int(o["errno"], "errno", nullable=True),
    )


def decode_create_outcome(result: Mapping[str, object]) -> CreateFacts | Violation:
    """The `create_outcome` result (S0080)."""
    return _decoded(_create_facts, result)


_FACTS = frozenset({"record", "unchanged", "path", "errno"})
_RECORDS: frozenset[str] = frozenset({"none", "part", "open", "closed", "resolved", "kept", "unknown"})


def _facts(result: Mapping[str, object]) -> OutcomeFacts:
    o = _keys(dict(result), _FACTS, "the save_outcome result")
    unchanged = o["unchanged"]
    return OutcomeFacts(
        record=cast("RecordSeen", _choice(o["record"], _RECORDS, "record")),
        unchanged=None if unchanged is None else _bool(unchanged, "unchanged"),
        path=_path(o["path"], "path", nullable=True),
        errno=_int(o["errno"], "errno", nullable=True),
    )


def decode_save_outcome(result: Mapping[str, object]) -> OutcomeFacts | Violation:
    """The `save_outcome` result."""
    return _decoded(_facts, result)
