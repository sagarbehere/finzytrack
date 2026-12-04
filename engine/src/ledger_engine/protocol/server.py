"""The engine's protocol server: one request line in, one reply line out (ADR-0054 decisions 2 and 4).

    python -s -S -B -P -c <bootstrap> <site> [--parent-pid PID] [--engine-lock PATH --app-folder-id DEV:INO[:BORN]]
        [--test-ops]

(the main sidecar's bootstrap adds only the engine's site-packages, then runs this module; engine-jobs §5.1. Never
`-I`: it implies `-E`, which ignores `PYTHONHASHSEED`. Tests may run `python -I -m ledger_engine`.)

- **Channel.** At start the engine keeps private copies of its stdin and stdout for the protocol, points fd 1 at
  stderr and fd 0 at the null device. A `print` or a raw write to fd 1 from code running inside the engine (a
  user's Beancount plugin, later) lands on stderr and can never corrupt a reply; nothing inside can read requests.
  The private copies are not inherited by child processes.
- **Order.** Requests are handled one at a time, in order; each gets exactly one reply.
- **A job's messages** (S0057, protocol version 2 on; engine-jobs §4, §5.4, §6.1 steps 7 and 9, §12): a handler gets a
  `JobContext`: `progress(phase)` sends a progress message; `gate()` sends `gate` and reads the next line, which must
  be `proceed` for this request: on end of input it raises `InputEnded` (the read loop ends, and so the engine; it
  never proceeds), on any other line `GateRefused` (the request is refused `protocol.malformed`, nothing past the
  gate runs); `committed()` only after `proceed`; `decide(...)` sets the one `decision` its reply carries.
- **Refusals** carry a stable key and a plain message (`messages.RefusalKey`); the engine keeps serving after any
  refusal. A handler that raises, or returns a result that is not its op's, is `engine.internal`: the traceback
  goes to stderr, never into the reply. The engine never dies on input (S0035 independent verifier F1): a refusal
  echoes `op` only when it is valid Unicode and at most `MAX_ECHO_CHARS` long (else null), its message is made
  valid Unicode and cut to `MAX_MESSAGE_CHARS`, and the read loop answers anything that still escapes with a fixed
  `engine.internal` reply. A preview's answer longer than the line guard (`MAX_LINE_BYTES`) is never sent: it is
  refused `engine.result_too_large` (`SIZE_GUARDED`; S0120, ADR-0008 amendment of 2026-11-15: a file of about
  240 MiB or more, whose new text the answer carries).
- **Parent-death watchdog** (spike S1): the engine exits when its stdin reaches EOF (after finishing the request in
  hand), and on POSIX also when its parent is no longer `--parent-pid` (polled from the start, so a parent that
  died while the engine was starting is caught), even mid-request and with stdin still open. A parent that is pid 1
  (a main sidecar running as a container's first process) cannot be told apart from re-parenting, so then only
  stdin EOF applies (S0035 independent verifier F6). **Both end the engine's whole group** (S0057; engine-jobs §5.2):
  the sidecar spawns the engine as the leader of its own process group, so on POSIX the watchdog and the
  end-of-input exit send `killpg(0, SIGKILL)`, the engine included, and a plugin's child cannot outlive the engine
  holding the engine lock. An engine that does not lead its group (run by hand or by a test) only exits: it never
  signals a group that is not its own (`end_own_group`).
  On Windows the engine leads no group: the sidecar puts it in a Job Object of its own, nested in the shell's, with
  kill-on-close (S0129; `app.platform.adapters.windows_job`), so when the sidecar is gone Windows ends the engine and
  every process it started; the end-of-input exit then only ends the engine itself (with the sidecar alive, its
  drain ends the rest of the job).
- **The engine lock** (S0053; `design/specs/engine-jobs.md` §5.1; ADR-0064 amendment of 2026-10-28): started with
  `--engine-lock PATH` (the main sidecar always passes `app_local_data/locks/engine.lock`), the engine takes a
  whole-file `flock` on it right after its handshake reply and before it reads any other request, waiting, and holds
  it for its whole life (the descriptor is never closed; the OS releases it when the process and every process that
  inherited it have ended). So an engine of an earlier session (left by a crash, Quit anyway or a quit) keeps a new
  session's engines from doing any ledger work until it has ended, and the new session's recovery never runs beside
  it. Opened with `os.open`, so a forked child holds it too. On Windows `LockFileEx` over the whole file through the
  Windows adapter (S0128), which no child inherits.
- **The app folder of the start** (S0102, BL-0244; `ledger_engine.protocol.app_folder`): `--app-folder-id DEV:INO`
  (required with `--engine-lock`) is the app folder's identity when the sidecar made it durable. The lock's `locks/`
  is made through a descriptor on that folder only while it is that object; otherwise the engine takes no lock and
  ends (`EXIT_APP_FOLDER`). The ops that write or sync in the folder (`OpSpec.writes_app_folder`) run only while it
  still is: the save answers `not_saved {app_folder_missing}`, the others are refused `engine.app_folder_missing`.
- **The create's ops** (S0080; `ledger_engine.protocol.create`): `create` and `create_outcome`, and **the copy's**
  (S0081; `ledger_engine.protocol.copy`): `copy` and `copy_outcome`, answered only by an engine that holds the engine
  lock.
- **Recover-all's ops** (S0062; `ledger_engine.protocol.recovery`): `recover_list`, `recover_try` and `recover_act`
  are answered only by an engine that holds the engine lock (`engine.no_engine_lock` otherwise), so the listing,
  each try and the blocked screen's actions never run beside an engine of an earlier session.
- **No resident ledger (INV-10).** The engine holds no ledger between requests. The overlay load arrives with its
  slice (WS-WRITE, BL-0003); the main sidecar's engine job queue runs one job at a time (ADR-0064, BL-0109).
- `--test-ops` adds ops for the process tests (`test.stall`, `test.noise`, `test.fail`, `test.read_stdin`,
  `test.gate`, `test.child`, `test.interpreter`, `test.import_plugin`, `test.placeholder_mode`). They are not part of
  the protocol schema and the main sidecar never passes the flag outside tests.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import signal
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from importlib.metadata import version
from typing import IO, Any, Final, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from ledger_engine.fs import this_os
from ledger_engine.fs.pathmodel import host
from ledger_engine.fs.port import same_folder, same_identity
from ledger_engine.protocol import app_folder
from ledger_engine.protocol.app_folder import AppFolderChangedError, Identity, parse_identity
from ledger_engine.protocol.copy import COPY_HANDLERS, COPY_OUTCOME_HANDLERS
from ledger_engine.protocol.create import CREATE_HANDLERS, CREATE_OUTCOME_HANDLERS
from ledger_engine.protocol.identify import IDENTIFY_HANDLERS
from ledger_engine.protocol.messages import (
    MAX_ECHO_CHARS,
    MAX_ID,
    MAX_LINE_BYTES,
    OPS,
    PROTOCOL_VERSION,
    REPLY_MODELS,
    CommittedEvent,
    Decision,
    DecisionScalar,
    GateEvent,
    HandshakeResult,
    Message,
    NoParams,
    Phase,
    PingResult,
    ProceedControl,
    ProgressEvent,
    Refusal,
    RefusalBody,
    RefusalKey,
)
from ledger_engine.protocol.opening import OPEN_HANDLERS
from ledger_engine.protocol.preview import PREVIEW_HANDLERS
from ledger_engine.protocol.rebuild import REBUILD_HANDLERS
from ledger_engine.protocol.recovery import RECOVERY_HANDLERS, BadParamsError
from ledger_engine.protocol.save import APP_FOLDER_MISSING_HANDLERS, OUTCOME_HANDLERS, SAVE_HANDLERS

ENVELOPE = frozenset({"v", "id", "op", "params"})
PARENT_POLL_SECONDS = 0.25
EXIT_PARENT_GONE = 3
EXIT_APP_FOLDER = 4  # the app folder is not the one of the start: no lock taken, nothing written (S0102, BL-0244)
INIT_PID = 1
APP_FOLDER_MESSAGE = "The app's data folder is missing or was replaced since the engine started."
MAX_MESSAGE_CHARS = 1000


class JobChannel(Protocol):
    """Where a job's messages go and where its `proceed` comes from: the protocol channel."""

    def send(self, raw: bytes) -> None: ...

    def read_line(self) -> bytes: ...


class InputEnded(Exception):
    """The engine's input ended while a job waited at its gate: the sidecar is gone or closed our input. The job
    never proceeds; the read loop ends, and with it the engine (its end-of-input exit)."""


class GateRefused(Exception):
    """The line read at the gate was not `proceed` for this request: the request is refused, nothing past the gate
    runs."""


class _NoChannel:
    """The channel of a request handled outside a read loop (`Engine.handle` called directly): no input, so a gate
    never proceeds."""

    def send(self, raw: bytes) -> None:
        pass

    def read_line(self) -> bytes:
        return b""


class JobContext:
    """One request's job messages (engine-jobs §4, §5.4, §6.1 steps 7 and 9, §12)."""

    def __init__(
        self,
        rid: int,
        op: str,
        channel: JobChannel,
        *,
        engine_lock: str | None = None,
        app_folder_id: Identity | None = None,
        app_cache: str | None = None,
    ) -> None:
        self._rid = rid
        self._op = op
        self._channel = channel
        self.engine_lock = engine_lock  # the engine lock this engine holds (recover-all's ops check their folder)
        self.app_folder_id = app_folder_id  # the app folder's identity at the start (S0102: the save's step 8)
        self.app_cache = app_cache  # the app's cache folder this engine was started with (S0087: the mirror's)
        self._gated = False
        self._proceeded = False
        self.decision: Decision | None = None

    def _send(self, message: BaseModel) -> None:
        self._channel.send(message.model_dump_json().encode() + b"\n")

    def progress(self, phase: Phase) -> None:
        self._send(ProgressEvent(v=PROTOCOL_VERSION, id=self._rid, op=self._op, event="progress", phase=phase))

    def gate(self) -> None:
        """Send `gate` and wait for `proceed` (§4: "The engine sends `gate` and waits"). Returns only on `proceed`
        for this request."""
        if self._gated:
            msg = "a second gate in one request"
            raise RuntimeError(msg)
        self._gated = True
        self._send(GateEvent(v=PROTOCOL_VERSION, id=self._rid, op=self._op, event="gate"))
        line = self._channel.read_line()
        if not line:
            raise InputEnded
        if not _is_proceed(line, self._rid, self._op):
            msg = "Expected proceed for this request at its commit point; nothing was done past it."
            raise GateRefused(msg)
        self._proceeded = True

    def committed(self) -> None:
        """The save landed (§6.1 step 9); only after `proceed`."""
        if not self._proceeded:
            msg = "committed before proceed"
            raise RuntimeError(msg)
        self._send(CommittedEvent(v=PROTOCOL_VERSION, id=self._rid, op=self._op, event="committed"))

    def decide(self, table: str, version: int, inputs: dict[str, DecisionScalar], output: str) -> None:
        """The decision this request's reply carries (§12); one per reply."""
        if self.decision is not None:
            msg = "one decision per reply"
            raise RuntimeError(msg)
        self.decision = Decision(table=table, version=version, inputs=inputs, output=output)


def _is_proceed(line: bytes, rid: int, op: str) -> bool:
    """The line is exactly `proceed` for this request (strict: no coercion, no other key, this version)."""
    try:
        control = ProceedControl.model_validate_json(line.rstrip(b"\n"), strict=True)
    except (ValueError, RecursionError):
        return False
    return control.id == rid and control.op == op


@dataclass(frozen=True, slots=True)
class Handler:
    """An op's handler. `writes_app_folder` (S0102, BL-0244): it runs only while the app folder is the one of the
    engine's start; otherwise `app_folder_missing` answers when given (the save's own outcome), else the request is
    refused `engine.app_folder_missing`."""

    params: type[Message]
    run: Callable[[Message, JobContext], Message]
    needs_engine_lock: bool = False
    writes_app_folder: bool = False
    app_folder_missing: Callable[[Message, JobContext], Message] | None = None


def _handshake(_: Message, __: JobContext) -> Message:
    return HandshakeResult(
        protocol=PROTOCOL_VERSION,
        engine_version=version("finzytrack-engine"),
        beancount_version=version("beancount"),  # package metadata only; Beancount is not imported here (INV-02)
    )


def _ping(_: Message, __: JobContext) -> Message:
    return PingResult(status="ok")


def _stall(_: Message, __: JobContext) -> Message:
    _log("test.stall: stalling until killed")
    threading.Event().wait()
    raise AssertionError("unreachable")


def _noise(_: Message, __: JobContext) -> Message:
    print("noise via print")  # noqa: T201 (the point of this test op)
    sys.stdout.flush()
    os.write(1, b"noise via fd 1\n")
    return PingResult(status="ok")


def _fail(_: Message, __: JobContext) -> Message:
    msg = "boom (test.fail)"
    raise RuntimeError(msg)


def _read_stdin(_: Message, __: JobContext) -> Message:
    """Code inside the engine reading fd 0 gets end of file, never the next request."""
    if os.read(0, 65536):
        msg = "fd 0 still carries the request stream"
        raise RuntimeError(msg)
    return PingResult(status="ok")


class PathParams(Message):
    path: str


class LockParams(Message):
    lock: str


class ChildResult(Message):
    pid: int


class FolderParams(Message):
    folder: str


class ValueResult(Message):
    value: int


class PlaceholderModeResult(Message):
    """The engine process's placeholder compatibility mode on Windows, None elsewhere (S0149, BL-0283)."""

    mode: int | None


class InterpreterResult(BaseModel):
    """What the engine's interpreter runs with (S0057; engine-jobs §5.1)."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    hash_abc: int
    hash_seed: str | None
    no_site: int
    no_user_site: int
    safe_path: bool
    isolated: int
    ignore_environment: int
    dont_write_bytecode: bool
    pycache_prefix: str | None


def _gate(params: Message, ctx: JobContext) -> Message:
    """A stand-in for a save: its first durable write (the file at `path`) only after `proceed`."""
    assert isinstance(params, PathParams)  # noqa: S101 (the handler's own params model)
    ctx.progress("checking_change")
    ctx.gate()
    with open(params.path, "w", encoding="utf-8") as fh:
        fh.write("post")
    ctx.committed()
    ctx.progress("updating_views")
    ctx.decide("test.gate", 1, {"wrote": True}, "committed")
    return PingResult(status="ok")


def _child(params: Message, _: JobContext) -> Message:
    """A stand-in for a plugin's child process holding a lock: the engine takes a `flock` on `lock` and starts
    a child that inherits the descriptor (so it holds the lock too) and sleeps."""
    assert isinstance(params, LockParams)  # noqa: S101 (the handler's own params model)
    if sys.platform == "win32":
        return _child_windows(params.lock)
    import fcntl  # POSIX only (test op)

    fd = os.open(params.lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(3600)"],
        pass_fds=(fd,),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return ChildResult(pid=child.pid)


CHILD_HOLDING_A_LOCK_WINDOWS: Final = (
    "import msvcrt, os, sys, time; fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT | os.O_BINARY); "
    "msvcrt.locking(fd, msvcrt.LK_NBLCK, 1); print('held', flush=True); time.sleep(3600)"
)
"""Windows has no lock a child inherits (a `LockFileEx` lock is its taker's), so the child takes its own on the file's
first byte (S0129)."""


def _child_windows(lock: str) -> Message:
    """`test.child` on Windows: the child opens `lock`, locks it and sleeps; answered once it holds the lock."""
    child = subprocess.Popen(  # noqa: S603 (this interpreter with a fixed script: a test op)
        [sys.executable, "-c", CHILD_HOLDING_A_LOCK_WINDOWS, lock],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert child.stdout is not None  # noqa: S101 (a pipe was asked for)
    if child.stdout.readline() != "held\n":
        raise OSError(errno.EIO, "the child could not lock the file")
    return ChildResult(pid=child.pid)


def _import_plugin(params: Message, _: JobContext) -> Message:
    """A stand-in for a user's plugin: `ft_test_plugin` imported from a user's folder (S0057 verifier R1-F5). A
    fixed name in a plain import statement, as a ledger's plugin import is by name only in the gateway."""
    assert isinstance(params, FolderParams)  # noqa: S101 (the handler's own params model)
    sys.path.insert(0, params.folder)
    try:
        import ft_test_plugin  # pyright: ignore[reportMissingImports]
    finally:
        sys.path.remove(params.folder)
    return ValueResult(value=int(ft_test_plugin.VALUE))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]


def _interpreter(_: Message, __: JobContext) -> Message:
    flags = sys.flags
    return InterpreterResult(  # pyright: ignore[reportReturnType] (a test op's result is any model)
        hash_abc=hash("abc"),
        hash_seed=os.environ.get("PYTHONHASHSEED"),
        no_site=flags.no_site,
        no_user_site=flags.no_user_site,
        safe_path=flags.safe_path,
        isolated=flags.isolated,
        ignore_environment=flags.ignore_environment,
        dont_write_bytecode=sys.dont_write_bytecode,
        pycache_prefix=sys.pycache_prefix,
    )


def _placeholder_mode(_: Message, __: JobContext) -> Message:
    return PlaceholderModeResult(mode=this_os.placeholder_mode())


def _handler(op: str, run: Callable[[Message, JobContext], Message]) -> Handler:
    spec = OPS[op]
    missing = APP_FOLDER_MISSING_HANDLERS.get(op)
    return Handler(spec.params, run, spec.needs_engine_lock, spec.writes_app_folder, missing)


PRODUCTION: dict[str, Handler] = {
    "handshake": Handler(NoParams, _handshake),
    "ping": Handler(NoParams, _ping),
    **{op: _handler(op, run) for op, run in RECOVERY_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in OUTCOME_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in SAVE_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in REBUILD_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in OPEN_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in IDENTIFY_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in PREVIEW_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in CREATE_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in CREATE_OUTCOME_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in COPY_HANDLERS.items()},
    **{op: _handler(op, run) for op, run in COPY_OUTCOME_HANDLERS.items()},
}
TEST_OPS: dict[str, Handler] = {
    "test.stall": Handler(NoParams, _stall),
    "test.noise": Handler(NoParams, _noise),
    "test.fail": Handler(NoParams, _fail),
    "test.read_stdin": Handler(NoParams, _read_stdin),
    "test.gate": Handler(PathParams, _gate),
    "test.child": Handler(LockParams, _child),
    "test.interpreter": Handler(NoParams, _interpreter),
    "test.import_plugin": Handler(FolderParams, _import_plugin),
    "test.placeholder_mode": Handler(NoParams, _placeholder_mode),
}
assert set(PRODUCTION) == set(OPS), "every op of the protocol has a handler"  # noqa: S101 (import-time invariant)
assert all(PRODUCTION[op].needs_engine_lock == OPS[op].needs_engine_lock for op in OPS)  # noqa: S101
assert all(PRODUCTION[op].writes_app_folder == OPS[op].writes_app_folder for op in OPS)  # noqa: S101
assert all(OPS[op].needs_engine_lock for op in OPS if OPS[op].writes_app_folder)  # noqa: S101
assert set(APP_FOLDER_MISSING_HANDLERS) <= {op for op in OPS if OPS[op].writes_app_folder}  # noqa: S101


def _log(text: str) -> None:
    sys.stderr.write(f"ledger-engine: {text}\n")
    sys.stderr.flush()


def _refuse_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        msg = "duplicate key"
        raise ValueError(msg)
    return dict(pairs)


def _refuse_constant(name: str) -> Any:
    msg = f"{name} is not JSON"
    raise ValueError(msg)


def _valid_id(value: object) -> bool:
    return type(value) is int and 0 <= value <= MAX_ID


class Engine:
    """The request handler. Its state: whether the handshake happened, and whether this engine holds the engine
    lock and which (`took_engine_lock`, called once `hold_engine_lock` returned; recover-all's ops act only in the
    app folder that lock lives under, red team r1 R1-2). An op that reads or writes ledger or journal
    files (`OpSpec.needs_engine_lock`: recover-all's) is refused `engine.no_engine_lock` by an engine that does not
    hold it (S0062; engine-jobs §5.1): so no such work ever runs beside an engine of an earlier session, which may
    have answered its handshake and not yet taken its `flock` when the sidecar waited (BL-0151's gap)."""

    def __init__(
        self,
        *,
        test_ops: bool = False,
        engine_lock_held: str | None = None,
        app_folder_id: Identity | None = None,
        app_cache: str | None = None,
    ) -> None:
        self._handlers = {**PRODUCTION, **(TEST_OPS if test_ops else {})}
        self._ready = False
        self._locked = engine_lock_held  # the path of the engine lock this engine holds
        self._app_folder = app_folder_id  # the app folder's identity at the start (S0102, BL-0244)
        self._app_cache = app_cache  # S0087: the mirror's folders live under it; no request names another

    def took_engine_lock(self, path: str, app_folder_id: Identity) -> None:
        self._locked = path
        self._app_folder = app_folder_id

    @property
    def ready(self) -> bool:
        """Whether the handshake happened."""
        return self._ready

    def handle(self, line: bytes, channel: JobChannel | None = None) -> bytes:
        """The reply to one request line. A job's messages go to `channel` before it; without a channel a gate never
        proceeds. Raises `InputEnded` when the input ends at a gate."""
        return self._reply(line, channel or _NoChannel()) + b"\n"

    def _reply(self, line: bytes, channel: JobChannel) -> bytes:
        content = line[:-1] if line.endswith(b"\n") else line
        if len(content) > MAX_LINE_BYTES:
            return _refusal(None, None, "protocol.malformed", f"The line is longer than {MAX_LINE_BYTES} bytes.")
        try:
            obj = json.loads(
                content.decode("utf-8"),
                object_pairs_hook=_refuse_duplicates,
                parse_constant=_refuse_constant,
                parse_float=Decimal,
            )
        except UnicodeDecodeError:
            return _refusal(None, None, "protocol.malformed", "The line is not UTF-8.")
        except ValueError:
            return _refusal(None, None, "protocol.malformed", "The line is not one JSON value.")
        except RecursionError:  # S0035 verifier F3: nesting that exhausts the parser is malformed, not a crash
            return _refusal(None, None, "protocol.malformed", "The line nests too deeply.")
        if not isinstance(obj, dict):
            return _refusal(None, None, "protocol.malformed", "A request is a JSON object.")
        request: dict[str, Any] = obj  # pyright: ignore[reportUnknownVariableType] (json.loads output)
        rid = request.get("id") if _valid_id(request.get("id")) else None
        op = request.get("op") if rid is not None and isinstance(request.get("op"), str) else None
        v = request.get("v")
        if not (type(v) is int and v == PROTOCOL_VERSION):
            return _refusal(
                rid, op, "protocol.version_mismatch", f"This engine speaks protocol {PROTOCOL_VERSION} only."
            )
        if rid is None:
            return _refusal(None, None, "protocol.malformed", f"`id` must be an integer from 0 to {MAX_ID}.")
        if frozenset(request) != ENVELOPE:
            return _refusal(rid, op, "protocol.malformed", "A request has exactly the keys v, id, op and params.")
        if op is None:
            return _refusal(rid, None, "protocol.malformed", "`op` must be a string.")
        if not isinstance(request["params"], dict):
            return _refusal(rid, op, "protocol.malformed", "`params` must be an object.")
        handler = self._handlers.get(op)
        if handler is None:
            return _refusal(rid, op, "protocol.unknown_op", "This engine has no such operation.")
        if not self._ready and op != "handshake":
            return _refusal(rid, op, "protocol.handshake_required", "Send handshake first.")
        try:
            params = handler.params.model_validate(request["params"])
        except ValidationError as e:
            where = "; ".join(f"params.{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
            return _refusal(rid, op, "protocol.invalid_params", where or "Invalid params.")
        if handler.needs_engine_lock and self._locked is None:
            return _refusal(rid, op, "engine.no_engine_lock", "This engine does not hold the engine lock.")
        if handler.needs_engine_lock and not this_os.supported():  # BL-0261: the platform, never a missing folder
            return _refusal(rid, op, "engine.unsupported_platform", unsupported_message())
        run = handler.run
        if handler.writes_app_folder and app_folder.changed(self._locked, self._app_folder):
            if handler.app_folder_missing is None:
                return _refusal(rid, op, "engine.app_folder_missing", APP_FOLDER_MESSAGE)
            run = handler.app_folder_missing
        ctx = JobContext(
            rid, op, channel, engine_lock=self._locked, app_folder_id=self._app_folder, app_cache=self._app_cache
        )
        try:
            reply = _accepted(rid, op, run(params, ctx), ctx.decision)
        except InputEnded:
            raise  # not a failure of the request: the read loop ends, and the job never proceeds
        except GateRefused as e:
            return _refusal(rid, op, "protocol.malformed", str(e))
        except BadParamsError as e:
            return _refusal(rid, op, "protocol.invalid_params", str(e))
        except Exception:  # noqa: BLE001 (the engine's request boundary, EP-13: logged, then a typed refusal)
            _log(f"internal error in {op}:\n{traceback.format_exc()}")
            return _refusal(rid, op, "engine.internal", INTERNAL_MESSAGE)
        if op in SIZE_GUARDED and len(reply) > MAX_LINE_BYTES:  # S0120: built once, then measured, never cut
            return _refusal(rid, op, "engine.result_too_large", f"The answer is longer than {MAX_LINE_BYTES} bytes.")
        if op == "handshake":
            self._ready = True
        return reply


INTERNAL_MESSAGE = "The engine failed on this request; details are in its log."


def unsupported_message() -> str:
    """`engine.unsupported_platform`'s message: the platform named (`sys.platform`), and the ones with a port."""
    refused = this_os.mode_refusal()
    if refused is not None:  # S0149 (BL-0283): Windows refused the placeholder mode the engine reads cloud files in
        return f"Windows did not let the engine read cloud files (OneDrive, other sync apps) as plain files: {refused}."
    return (
        f"This engine has no file-system port for {sys.platform}; it reads and writes ledgers on macOS, Linux and "
        "Windows."
    )


SIZE_GUARDED: Final = frozenset({"preview"})
"""The ops whose answer the engine refuses `engine.result_too_large` when it would pass the line guard (S0120; ADR-0008
amendment of 2026-11-15): the preview, whose answer carries each planned file's new text. A guard on every other
answer stays with the first op that returns rows (BL-0082, M7; owner, 2026-11-12: a writing op's answer is never
turned into a refusal)."""


def _accepted(rid: int, op: str, result: BaseModel, decision: Decision | None) -> bytes:
    """The accepted reply, validated against the op's reply model (a wrong result raises here, inside the request
    boundary). The `decision` key is present only when the job made one."""
    model = REPLY_MODELS.get(op)
    if model is None:  # a test op: not in the schema, same envelope
        reply_obj: dict[str, Any] = {
            "v": PROTOCOL_VERSION,
            "id": rid,
            "op": op,
            "ok": True,
            "result": result.model_dump(mode="json"),
        }
        if decision is not None:
            reply_obj["decision"] = decision.model_dump(mode="json")
        return json.dumps(reply_obj, separators=(",", ":")).encode()
    reply = {"v": PROTOCOL_VERSION, "id": rid, "op": op, "ok": True, "result": result, "decision": decision}
    validated = model.model_validate(reply)
    return validated.model_dump_json(exclude={"decision"} if decision is None else None).encode()


def _echo(op: str | None) -> str | None:
    """The op as it can be echoed exactly, else None: an altered echo would read as a reply to another request."""
    if op is None or len(op) > MAX_ECHO_CHARS:
        return None
    try:
        op.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate, sent as a \ud800 escape
        return None
    return op


def _text(message: str) -> str:
    """A message that can always be encoded: lone surrogates replaced, cut to `MAX_MESSAGE_CHARS`."""
    return message[:MAX_MESSAGE_CHARS].encode("utf-8", "replace").decode("utf-8")


def _refusal(rid: int | None, op: str | None, key: RefusalKey, message: str) -> bytes:
    body = RefusalBody(key=key, message=_text(message))
    refusal = Refusal(v=PROTOCOL_VERSION, id=rid, op=_echo(op), ok=False, error=body)
    return refusal.model_dump_json(exclude={"decision"}).encode()


# The read loop's last resort: fixed bytes, so answering cannot fail too.
LAST_RESORT = _refusal(None, None, "engine.internal", INTERNAL_MESSAGE) + b"\n"


def claim_stdio() -> tuple[IO[bytes], IO[bytes]]:
    """Keep private copies of stdin and stdout for the protocol; point fd 1 at stderr and fd 0 at the null device."""
    channel_in = os.fdopen(os.dup(0), "rb")
    channel_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    sys.stdout.flush()
    sys.stdout = sys.stderr  # Python-level prints too (fd 1 already points there), unbuffered by line
    return channel_in, channel_out


def _discard_rest_of_line(channel: IO[bytes]) -> None:
    while True:
        chunk = channel.readline(1024 * 1024)
        if not chunk or chunk.endswith(b"\n"):
            return


def hold_engine_lock(path: str, identity: Identity) -> None:
    """Take the engine lock `<app folder>/locks/engine.lock`, waiting, and keep it for the life of the process (§5.1):
    the descriptor is never closed. Creates the `locks/` folder if it is missing, as the sidecar's wait does, so the
    engine never depends on the sidecar having waited first; never the app's folder above it, which the sidecar made at
    start (S0100, BL-0163 (a): nothing of ours writes in or above the app folder's parent). The app folder is opened
    first and must still be the object of the start (`identity`, S0102, BL-0244); `locks/` and the lock file are made
    through that descriptor, so a folder removed or put in its place since gets nothing (`AppFolderChangedError`)."""
    folder = app_folder.folder_of_lock(path)
    if sys.platform == "win32":  # S0128: `LockFileEx` through the Windows adapter, every name opened by handle
        _hold_engine_lock_windows(path, folder, identity)
        return
    import fcntl  # POSIX only

    try:
        dfd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError as e:  # gone, not a folder, or not ours to judge (fail closed: S0102 round 1, red team F6)
        raise AppFolderChangedError(e.errno, "the app folder is missing or cannot be read", folder) from None
    try:
        if not same_identity(this_os.folder_identity(dfd), identity):  # with its creation time on Linux: BL-0262
            raise AppFolderChangedError(errno.ESTALE, "the app folder was replaced", folder)
        locks = os.path.basename(os.path.dirname(os.path.abspath(path)))
        with contextlib.suppress(FileExistsError):
            os.mkdir(locks, dir_fd=dfd)
        fd = os.open(f"{locks}/{os.path.basename(path)}", os.O_RDWR | os.O_CREAT, 0o600, dir_fd=dfd)
    finally:
        os.close(dfd)
    fcntl.flock(fd, fcntl.LOCK_EX)


def _hold_engine_lock_windows(path: str, folder: str, identity: Identity) -> None:
    """`hold_engine_lock` on Windows (S0128): the app folder opened by the Windows adapter and checked against the
    start's identity (`port.same_folder`: the volume serial and file ID, `--app-folder-id DEV:INO:BORN`), then
    `locks/` and the lock file made or opened through its handle, never through a link, and `LockFileEx` over the whole
    file, waiting (`this_os.take_engine_lock`)."""
    try:
        app = this_os.engine_lock_folder(folder)
    except OSError as e:  # gone, not a folder, or not ours to judge (fail closed, as on POSIX)
        raise AppFolderChangedError(e.errno, "the app folder is missing or cannot be read", folder) from None
    with app:
        try:
            same = same_folder(app, identity)
        except OSError as e:
            raise AppFolderChangedError(e.errno, "the app folder cannot be read", folder) from None
        if not same:
            raise AppFolderChangedError(errno.ESTALE, "the app folder was replaced", folder)
        locks = os.path.basename(os.path.dirname(os.path.abspath(path)))
        this_os.take_engine_lock(app, locks, os.path.basename(path))


class _Channel:
    """The protocol channel as a job sees it: a job message is written and flushed at once; a line read at a gate is
    read like a request line (an over-long one cut and the rest discarded)."""

    def __init__(self, channel_in: IO[bytes], channel_out: IO[bytes]) -> None:
        self._in = channel_in
        self._out = channel_out

    def send(self, raw: bytes) -> None:
        self._out.write(raw)
        self._out.flush()

    def read_line(self) -> bytes:
        return _read_line(self._in)


def _read_line(channel_in: IO[bytes]) -> bytes:
    line = channel_in.readline(MAX_LINE_BYTES + 2)  # a full line has at most MAX_LINE_BYTES + 1 bytes
    if len(line) > MAX_LINE_BYTES + 1 and not line.endswith(b"\n"):  # over-long and cut: skip to its end
        _discard_rest_of_line(channel_in)
    return line


def serve(
    channel_in: IO[bytes], channel_out: IO[bytes], engine: Engine, after_handshake: Callable[[], None] | None = None
) -> None:
    """Answer requests until stdin reaches EOF (also at a job's gate) or the reader goes away. `after_handshake` runs
    once, right after the reply that completed the handshake is written and before the next request is read (the
    engine lock)."""
    pending = after_handshake
    channel = _Channel(channel_in, channel_out)
    while True:
        line = _read_line(channel_in)
        if not line:
            return
        try:
            reply = engine.handle(line, channel)
        except InputEnded:
            return  # the input ended at a gate: the job never proceeds
        except OSError:  # a job message could not be written: the reader is gone
            return
        except Exception:  # noqa: BLE001 (the read loop's last resort, EP-13: every line gets one reply)
            _log(f"internal error outside the request boundary:\n{traceback.format_exc()}")
            reply = LAST_RESORT
        try:
            channel_out.write(reply)
            channel_out.flush()
        except OSError:  # the reader is gone (EPIPE): nobody is left to answer
            return
        if pending is not None and engine.ready:
            pending, run_once = None, pending
            run_once()


def leads_own_group() -> bool:
    """POSIX: this process leads its process group (the sidecar spawns it with `start_new_session`)."""
    return os.name == "posix" and os.getpgrp() == os.getpid()


def end_own_group(code: int) -> None:
    """End the engine: its whole process group when it leads one (engine-jobs §5.2: `killpg(0, SIGKILL)`, the engine
    included, so a plugin's child cannot outlive it holding the engine lock), else only itself. Never returns. One
    signal: with the sidecar alive its drain follows (`app.platform.adapters.engine_group`); with the sidecar gone
    nothing does, and on macOS a child forked in that instant can survive (engine-jobs §15, BL-0194)."""
    sys.stderr.flush()
    if sys.platform != "win32" and leads_own_group():  # Windows: the sidecar's job ends the rest (S0129)
        os.killpg(0, signal.SIGKILL)
    os._exit(code)


def watch_parent(parent: int, exit_now: Callable[[int], None] = end_own_group) -> threading.Thread:
    """POSIX: end the process when its parent is not `parent` (the parent died and the engine was re-parented).
    The first check runs at once: a parent that died while the engine was starting is caught too."""

    def run() -> None:
        tick = threading.Event()
        while True:
            if os.getppid() != parent:
                _log("the parent process is gone; exiting")
                exit_now(EXIT_PARENT_GONE)
                return
            tick.wait(PARENT_POLL_SECONDS)

    thread = threading.Thread(target=run, name="parent-watchdog", daemon=True)
    thread.start()
    return thread


def watches_parent(parent: int) -> bool:
    """POSIX only, and not for pid 1: a child of pid 1 cannot tell its parent's death from re-parenting."""
    return os.name == "posix" and parent != INIT_PID


def _pid(text: str) -> int:
    value = int(text)
    if value < INIT_PID:
        msg = f"{text} is not a parent process id"
        raise argparse.ArgumentTypeError(msg)
    return value


def _identity(text: str) -> Identity:
    try:
        return parse_identity(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _absolute(text: str) -> str:
    if not host().is_absolute(text):
        msg = f"{text} is not an absolute path"
        raise argparse.ArgumentTypeError(msg)
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledger_engine", description="Finzytrack ledger engine (ADR-0054)")
    parser.add_argument(
        "--parent-pid",
        type=_pid,
        help="the spawning process; the engine exits when it is no longer its parent (default: the parent at start)",
    )
    parser.add_argument(
        "--engine-lock", help="hold this lock file from the handshake on, for the engine's life (engine-jobs §5.1)"
    )
    parser.add_argument(
        "--app-cache",
        type=_absolute,
        help="the app's cache folder: the only place the mirror's publish writes (S0087; publish.md §2)",
    )
    parser.add_argument(
        "--app-folder-id",
        type=_identity,
        help="DEV:INO of the app folder at the sidecar's start; required with --engine-lock (S0102, BL-0244)",
    )
    parser.add_argument("--test-ops", action="store_true", help="test only: add the test.* ops")
    args = parser.parse_args(argv)
    if args.engine_lock is not None and args.app_folder_id is None:
        parser.error("--engine-lock needs --app-folder-id")
    parent = args.parent_pid if args.parent_pid is not None else os.getppid()
    channel_in, channel_out = claim_stdio()
    if watches_parent(parent):
        watch_parent(parent)
    else:
        _log(f"the parent is pid {parent}; the engine ends on stdin EOF only")
    if not this_os.pin_placeholder_mode():  # S0149 (BL-0283): before any file operation; refused, never another mode
        _log(
            f"the placeholder mode could not be pinned ({this_os.pin_refused()}); "
            "ledger, journal and mirror ops are refused"
        )
    lock: str | None = args.engine_lock
    identity: Identity | None = args.app_folder_id
    engine = Engine(test_ops=args.test_ops, app_cache=args.app_cache)

    def hold() -> None:
        assert lock is not None  # noqa: S101 (only passed with a lock)
        assert identity is not None  # noqa: S101 (required with a lock: checked above)
        try:
            hold_engine_lock(lock, identity)
        except AppFolderChangedError as e:
            _log(f"the app folder is not the one of the start ({e.strerror}); no lock taken, ending")
            end_own_group(EXIT_APP_FOLDER)
        engine.took_engine_lock(lock, identity)

    serve(channel_in, channel_out, engine, after_handshake=None if lock is None else hold)
    if leads_own_group():  # the end-of-input exit ends the whole group (engine-jobs §5.2)
        end_own_group(0)
    return 0
