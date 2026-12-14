"""The stdio bridge Claude Desktop starts: `python -I -m app.mcp.bridge --app-local-data DIR [--key-file PATH]` (S0248,
BL-0392; `design/specs/shared-layer.md` §4.1, §4.2; the AI app's key since S0331).

A desktop MCP client speaks JSON-RPC over the stdin and stdout of a program it starts. This module is that program: it
carries each request line to the running Finzytrack's `POST /mcp` (`app.mcp.server`) and writes the answer back as one
line. It is standard library only and imports nothing of the app but `app.mcp.signing` (standard library too), so it
starts fast and holds no ledger code.

**Each line of stdin** (UTF-8 JSON, ended by `\\n`; a `\\r` before it and blank lines are ignored):
- a request (an object with an `id` that is a text or an integer) is posted on a thread of its own, at most
  `MAX_IN_FLIGHT` at once (more wait on stdin, INV-10), so a slow call never holds a quick one; its answer is written
  when it comes, with the request's own id, so answers may come out of order;
- a notification (no `id`) is dropped: the server answers none (§4.4), so it is never posted;
- a line that is not JSON is answered -32700, one that is not a request object (a batch, a text, an id that is a
  boolean, a real, null or a list) -32600, each with id null; a line over `MAX_LINE` bytes (the server's own body limit,
  `app.api.callers.MAX_BODY_BYTES`) is answered -32600 "Request too large" without being held whole, and the next line
  is read.

**Finding the app** (§4.2): the run file `mcp.json` in the app folder is read **for every request**, so an app that
quit is seen at once and a restart's new port and token are taken at the next request. It is trusted only when
(`read_run`): it is a regular file reached without a link, at most `MAX_RUN_FILE` bytes of a JSON object of format 1
with a `port` 1-65535, a `token` of the agent token's form and a `pid` over 0 that names a live process (`pid_alive`:
on POSIX one this user may signal; on Windows any live process this user may query, whose owner is not compared: a
reused pid is answered by the signed exchange below, not by this check); on POSIX the file is owned by this user
with no bit for group or others, in a folder owned by this user
that group and others cannot write (another local user could otherwise plant a run file naming their own program and
receive the user's questions; ADR-0040 keeps other users out). Anything else answers `NOT_RUNNING`: a tool error for
`tools/call`, a JSON-RPC error (-32000) for any other request. The bridge **never starts the app** (ADR-0062).

**Posting: the signed exchange** (S0248 round 1; the owner, 2026-12-06: "Signed exchange now (Recommended)";
`app.mcp.signing` holds the protocol): the token is never sent. On one connection to `POST /mcp` the bridge sends a
signed hello with a fresh nonce and an empty body; only when the peer answers with a challenge and a proof that it
holds the token does the bridge send the call: the request's bytes, signed with both nonces, and `X-FT-Client` (the
`clientInfo.name` the last `initialize` gave, when it is 1 to 100 printable ASCII characters, as the server takes it,
`app.api.mcp_route.claimed_client`; "as claimed", T6). No `Origin` (the gate refuses one). The answer is passed on only
when its signature (over both nonces and its bytes) holds, and it is a JSON object whose `id` is the request's own, of
the same type (an `id` of 1.0 or `true` is not 1). Outcomes:
- a peer that gives no proof, a wrong one, a refusal, nothing for `SILENCE` before the proof, or no proof by
  `HELLO_DEADLINE` (one deadline for the whole hello phase, the connect included; S0260), and an answer whose
  signature does not hold: `NOT_RUNNING` (the peer is not the app the run file names; nothing it sent reaches the
  agent). When the run file names another port or token by then (the app restarted between the read and the hello),
  the exchange is made once more with the new file;
- a refused or reset connect (the pid lives, its port does not answer: an app starting or stopping), a proved app that
  refuses the call, sends nothing for `SILENCE` (three missed heartbeats) or more than `MAX_ANSWER` bytes, and an answer
  with another id: -32603 "Finzytrack did not answer this request. Try again." (a tool error for a tool call).
What bounds a wait: the app answers the hello at once, without work, and streams a space every `HEARTBEAT` while it
works, so `SILENCE` bounds a silent peer, never the app's work (an apply that waits, a 54k load). The hello phase also
has one overall deadline, `HELLO_DEADLINE` (= `SILENCE`; S0260, BL-0425), held by the reading thread (each read waits
at most the time left), so a peer that accepts and never answers, or drips its answer a byte at a time, holds a slot
for `SILENCE` at most (twice, when the run file changed in between and the exchange is made once more); after the
proof only the per-read `SILENCE` stays (the call's send included), and the bridge never connects again for the call:
a peer that closes after its proof is "did not answer" (S0260 round 1). A raw line break in the answer is JSON
whitespace (strict JSON has none inside a text) and is removed, so every answer is one line.

**The AI app's key** (S0331, BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §4.1, §4.2; S0323's red team
RT-9): read once, at the start (`take_key`), from `--key-file PATH` when it is given, else from the environment
variable `FINZYTRACK_KEY` (the MCP spec: a stdio server takes its credentials from its environment; never from the
arguments, which other users can list). The variable is removed from the bridge's own environment at once, used or
not, so no process the bridge might ever start inherits it. The value, its surrounding whitespace removed, is sent
only when it is 1 to `MAX_KEY` characters of `A-Z a-z 0-9 - _` (the only characters a key has); anything else is no
key, and the app answers every tool call "no valid key". It is sent as `X-FT-Agent-Key` on the call only, after the
peer's proof (`app.mcp.signing`), never on a hello: a stranger on the port never sees it. **The key file** is judged
as the run file is (`read_key_file`): looked at first (a FIFO or a device is never opened), then opened without
waiting (`O_NONBLOCK`: a FIFO put at the name after the look never holds the bridge), and the file opened must be the
one looked at (its device and inode); judged on what was opened: a regular
file of at most `MAX_KEY_FILE` bytes, on POSIX owned by this user with no bit for group or others
(`kept_privately`: nobody else may read the key or change it). A link at the name is followed and its target judged
(dotfile managers link such files). A file that fails these is never read for a key: every request is answered by
the bridge itself with `KEY_FILE_SHARED` or `KEY_FILE_UNREADABLE` (a tool error for `tools/call`, -32000 otherwise),
and nothing is posted. Stated limits: the key file's folder is not judged (an account that may write it can swap in a
file of its own, which gains it nothing without the launch token); on macOS an ACL on the key file is not judged
(BL-0553); on Windows the owner and the bits are not checked, as for the run file.

**Numbers** (INV-06): the bridge forwards each request line's bytes and each answer's bytes as they came (only line
breaks, JSON whitespace, are removed from an answer); it parses them only to look at the id and the method, with
every number with a fraction read as a `Decimal`, never a float (a number no `Decimal` holds, such as
`1e99999999999999999999999999999`, makes the line a parse error, -32700).

**Silence** (INV-23): the bridge writes nothing to stderr (Claude Desktop keeps it in its logs): no token, no key,
no argument, no client name. A broken stdout (the client left) ends the bridge.

**End**: at the end of stdin the bridge waits for the requests in flight, then exits 0.

**Platforms**: stdin and stdout are used as binary streams (never Python's text layer, so Windows writes `\\n`, never
`\\r\\n`). The pid check is `kill(pid, 0)` on POSIX (a pid under 1 is never asked: it would name a group) and
`OpenProcess` with `GetExitCodeProcess` on Windows, where `os.kill` would end the process.

**Stated limits**: on Windows the run file's owner and access and the pid's owner are not checked (the app folder is in
the user's own profile, whose ACL keeps other users out; a link at the name is refused; the signed exchange refuses a
stranger on the port); on POSIX the folders above the app folder are
not checked; when Finzytrack was not running as Claude Desktop started, `initialize` and `tools/list` answered
`NOT_RUNNING`, and Claude Desktop lists no tools until it starts the bridge again.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import re
import socket
import stat
import sys
import threading
import time
from collections.abc import Buffer, MutableMapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol, cast, override

from app.mcp.signing import (
    CHALLENGE_HEADER,
    PROOF_HEADER,
    SILENCE,
    call_headers,
    check_proof,
    hello_headers,
    new_nonce,
    open_answer,
)

__all__ = [
    "KEY_ENV",
    "KEY_FILE_SHARED",
    "KEY_FILE_UNREADABLE",
    "MAX_IN_FLIGHT",
    "MAX_KEY",
    "MAX_KEY_FILE",
    "MAX_LINE",
    "NOT_RUNNING",
    "RUN_FILE",
    "RUN_FORMAT",
    "Bridge",
    "BridgeCommand",
    "DeadlineSocket",
    "KeyProblem",
    "Lines",
    "Run",
    "Sink",
    "desktop_config",
    "kept_privately",
    "main",
    "pid_alive",
    "post_signed",
    "read_key_file",
    "read_run",
    "take_key",
]

RUN_FILE: Final = "mcp.json"
"""The run file's name in the app folder (`app.main.write_run_file` writes it)."""
RUN_FORMAT: Final = 1
MAX_RUN_FILE: Final = 4096
MAX_LINE: Final = 1024 * 1024
"""The longest line carried: the server's body limit (`app.api.callers.MAX_BODY_BYTES`, a test holds them equal)."""
MAX_IN_FLIGHT: Final = 16
"""At most this many requests are carried at once; the server runs at most 4 agent tool calls (`BUSY` beyond)."""
MAX_CLIENT: Final = 100
MAX_HELLO: Final = 4096
"""The hello's answer has no body; more is not read."""
HELLO_DEADLINE: Final = SILENCE
"""The most seconds the hello phase may take in all (the connect, the hello, its answer and proof; S0260, BL-0425):
the app answers it at once, without work, so this bounds only a peer that drips its answer, as long as `SILENCE`
already bounds a silent one."""
MAX_ANSWER: Final = 256 * 1024 * 1024
"""The most bytes an answer may stream (an agent's largest measured answer is about 13 MB, shared-layer §4.2)."""
CLIENT_HEADER: Final = "X-FT-Client"

KEY_ENV: Final = "FINZYTRACK_KEY"
"""The environment variable that holds the AI app's key (S0331; removed from the bridge's environment once read)."""
MAX_KEY: Final = 128
"""The longest value sent as a key (a key is 70 characters)."""
MAX_KEY_FILE: Final = 4096
KEY_FILE_SHARED: Final = (
    "Finzytrack did not use the key file: another user account may read or change it. "
    "Make the file yours and readable only by you, then start this AI app again."
)
KEY_FILE_UNREADABLE: Final = (
    "Finzytrack could not read the key file given with --key-file. Check that it is a file of yours, "
    "then start this AI app again."
)
NOT_RUNNING: Final = "Finzytrack is not running. Open it and try again."
NO_ANSWER: Final = "Finzytrack did not answer this request. Try again."
AGENT_PATH: Final = "/mcp"

_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")
_KEY = re.compile(rf"[A-Za-z0-9_-]{{1,{MAX_KEY}}}")
_SERVER_ERROR: Final = -32000
_INTERNAL: Final = -32603
_PARSE: Final = -32700
_INVALID: Final = -32600


@dataclass(frozen=True, slots=True)
class Run:
    """The running app as its run file names it. Its `repr` never shows the token."""

    port: int
    token: str = field(repr=False)
    pid: int


def pid_alive(pid: int) -> bool:
    """Whether `pid` names a live process: on POSIX one this user may signal; on Windows one this user may query, its
    owner not compared (the module's docstring; the signed exchange answers a reused pid)."""
    if pid < 1:
        return False
    if sys.platform == "win32":
        return _alive_on_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # another user's process: not the app this user started
        return False
    return True


def _alive_on_windows(pid: int) -> bool:  # pragma: no cover (Windows; its test runs on the Windows runner)
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:  # none, or not this user's to ask about
        return False
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


def read_run(folder: Path, *, uid: int | None = None) -> Run | None:
    """The running app the run file in `folder` names, or None when it names none this bridge may trust (the module's
    docstring). `uid`: whose files to trust (POSIX; this process's user by default)."""
    raw = _read_trusted(folder, uid)
    if raw is None:
        return None
    try:
        record: object = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError, ArithmeticError, RecursionError):
        return None
    if not isinstance(record, dict):
        return None
    fields = cast("dict[str, object]", record)
    fmt, port, token, pid = fields.get("format"), fields.get("port"), fields.get("token"), fields.get("pid")
    if type(fmt) is not int or fmt != RUN_FORMAT:
        return None
    if type(port) is not int or not 0 < port < 65536:
        return None
    if not isinstance(token, str) or _TOKEN.fullmatch(token) is None:
        return None
    if type(pid) is not int or not pid_alive(pid):
        return None
    return Run(port, token, pid)


def _read_trusted(folder: Path, uid: int | None) -> bytes | None:
    """The run file's bytes when it may be trusted by where and how it is kept, else None. The name is looked at
    without following a link (`lstat`), then opened for reading, and the file opened must be the one looked at (its
    device and inode), so a link put there between the two is never read through."""
    path = folder / RUN_FILE
    try:
        if sys.platform != "win32":
            me = os.getuid() if uid is None else uid
            held = os.stat(folder)
            if not kept_privately(held.st_mode, held.st_uid, me, folder=True):
                return None
        else:  # pragma: no cover (Windows)
            me = 0
        named = os.lstat(path)
        if not stat.S_ISREG(named.st_mode) or (sys.platform == "win32" and _reparse(path)):
            return None  # a link, a folder, a FIFO, a device, or (Windows) a reparse point
        with path.open("rb") as f:
            info = os.fstat(f.fileno())
            if (info.st_dev, info.st_ino) != (named.st_dev, named.st_ino):
                return None
            if sys.platform != "win32" and not kept_privately(info.st_mode, info.st_uid, me, folder=False):
                return None
            data = f.read(MAX_RUN_FILE + 1)
    except OSError:
        return None
    return None if len(data) > MAX_RUN_FILE else data


def kept_privately(mode: int, owner: int, me: int, *, folder: bool) -> bool:
    """POSIX: whether a run file (or its folder) is kept as only `me` may change it: owned by `me`; a file with no bit
    for group or others (nobody else may read the token), a folder that group and others cannot write (nobody else may
    put a file there)."""
    if owner != me:
        return False
    return not mode & (0o022 if folder else 0o077)


def _reparse(path: Path) -> bool:  # pragma: no cover (Windows)
    attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    return bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


@dataclass(frozen=True, slots=True)
class KeyProblem:
    """The key file was not used: every request is answered with `text`, nothing is posted."""

    text: str


def _key_of(raw: bytes | str | None) -> str | None:
    """The value to send as the key (the module's docstring), or None: no key."""
    if raw is None:
        return None
    try:
        text = raw.decode("ascii") if isinstance(raw, bytes) else raw
    except UnicodeDecodeError:
        return None
    text = text.strip()
    return text if _KEY.fullmatch(text) else None


def read_key_file(path: Path, *, uid: int | None = None) -> str | KeyProblem | None:
    """The key in the file at `path` (None: the file holds no key's form), or why the file is not used (the module's
    docstring). `uid`: whose files to trust (POSIX; this process's user by default)."""
    try:
        named = os.stat(path)  # a link followed: its target is judged (the module's docstring)
        if not stat.S_ISREG(named.st_mode):
            return KeyProblem(KEY_FILE_UNREADABLE)  # a folder, a FIFO, a device: never opened
        # opened without waiting (S0331 round 1, V-4): a FIFO put at the name after the look opens at once and is
        # refused below; on a regular file O_NONBLOCK changes nothing. Read only: nothing is created or changed
        opened = os.open(
            path, os.O_RDONLY | os.O_BINARY if sys.platform == "win32" else os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC
        )
        with os.fdopen(opened, "rb") as f:
            info = os.fstat(f.fileno())
            if (info.st_dev, info.st_ino) != (named.st_dev, named.st_ino) or not stat.S_ISREG(info.st_mode):
                return KeyProblem(KEY_FILE_UNREADABLE)  # another file put at the name between the look and the open
            if sys.platform != "win32":
                me = os.getuid() if uid is None else uid
                if not kept_privately(info.st_mode, info.st_uid, me, folder=False):
                    return KeyProblem(KEY_FILE_SHARED)
            data = f.read(MAX_KEY_FILE + 1)
    except OSError:
        return KeyProblem(KEY_FILE_UNREADABLE)
    size = len(data)
    if size > MAX_KEY_FILE:
        return KeyProblem(KEY_FILE_UNREADABLE)
    return _key_of(data)


def take_key(
    environ: MutableMapping[str, str], key_file: Path | None, *, uid: int | None = None
) -> str | KeyProblem | None:
    """The AI app's key for this bridge's life (the module's docstring): `--key-file` when given, else `KEY_ENV`;
    the variable is removed from `environ` either way."""
    given = environ.pop(KEY_ENV, None)
    if key_file is not None:
        return read_key_file(key_file, uid=uid)
    return _key_of(given)


def _claimed(name: object) -> str | None:
    if isinstance(name, str) and 0 < len(name) <= MAX_CLIENT and all(" " <= c <= "~" for c in name):
        return name
    return None


class Lines(Protocol):
    """Where the requests come from: stdin's binary stream."""

    def readline(self, size: int = -1, /) -> bytes: ...


class Sink(Protocol):
    """Where the answers go: stdout's binary stream."""

    def write(self, data: bytes, /) -> object: ...

    def flush(self) -> object: ...


@dataclass(frozen=True, slots=True)
class _Request:
    id: int | str
    method: str
    body: bytes


class Bridge:
    """Carries the lines of one client's stdin to the app (the module's docstring)."""

    def __init__(self, folder: Path, out: Sink, key: str | KeyProblem | None = None) -> None:
        self.folder = folder
        self.out = out
        self.key = key  # S0331: the AI app's key (`take_key`), or why the key file was not used
        self.client: str | None = None
        self._writing = threading.Lock()
        self._slots = threading.BoundedSemaphore(MAX_IN_FLIGHT)
        self._broken = threading.Event()

    def serve(self, inp: Lines) -> int:
        """Reads `inp` to its end, then waits for the requests in flight; 0."""
        threads: list[threading.Thread] = []
        while not self._broken.is_set():
            line = inp.readline(MAX_LINE + 2)
            if not line:
                break
            if len(line.rstrip(b"\r\n")) > MAX_LINE:
                self._write(_error(None, _INVALID, "Request too large"))
                while line and not line.endswith(b"\n"):  # the rest of the line, read in pieces and dropped
                    line = inp.readline(MAX_LINE)
                continue
            request = self._request(line.rstrip(b"\r\n"))
            if request is None:
                continue
            self._slots.acquire()
            worker = threading.Thread(target=self._carry, args=(request,), daemon=True)
            worker.start()
            threads = [t for t in threads if t.is_alive()]
            threads.append(worker)
        for worker in threads:
            worker.join()
        return 0

    def _request(self, line: bytes) -> _Request | None:
        """The line's request, or None after answering it here (or nothing, for a notification or a blank line)."""
        if not line.strip():
            return None
        try:
            message: object = json.loads(line.decode("utf-8"), parse_float=Decimal)
        except (UnicodeDecodeError, ValueError, ArithmeticError, RecursionError):  # ArithmeticError: 1e99999999999…
            self._write(_error(None, _PARSE, "Parse error"))
            return None
        if not isinstance(message, dict):
            self._write(_error(None, _INVALID, "Invalid Request"))
            return None
        fields = cast("dict[str, object]", message)
        if "id" not in fields:
            return None  # a notification: never answered, so never posted
        an_id = fields["id"]
        if isinstance(an_id, bool) or not isinstance(an_id, (int, str)):
            self._write(_error(None, _INVALID, "Invalid Request"))
            return None
        method = fields.get("method")
        method = method if isinstance(method, str) else ""
        if method == "initialize":
            params = fields.get("params")
            info = cast("dict[str, object]", params).get("clientInfo") if isinstance(params, dict) else None
            self.client = _claimed(cast("dict[str, object]", info).get("name")) if isinstance(info, dict) else None
        return _Request(an_id, method, line)

    def _carry(self, request: _Request) -> None:
        try:
            self._write(self._answer(request))
        except Exception:  # noqa: BLE001 (a bug of ours: the request is still answered, with nothing of it shown)
            self._write(self._failure(request, NO_ANSWER, _INTERNAL))
        finally:
            self._slots.release()

    def _answer(self, request: _Request) -> bytes:
        key = self.key
        if isinstance(key, KeyProblem):  # S0331: the key file was not used; nothing is posted
            return self._failure(request, key.text, _SERVER_ERROR)
        run = read_run(self.folder)
        if run is None:
            return self._failure(request, NOT_RUNNING, _SERVER_ERROR)
        outcome = _exchange(run, request.body, self.client, key)
        if isinstance(outcome, _Unproved):
            again = read_run(self.folder)
            if again is not None and (again.port, again.token) != (run.port, run.token):
                outcome = _exchange(again, request.body, self.client, key)  # a restart between the read and the hello
        match outcome:
            case _Unproved() | _Forged():  # a peer without the token, or an answer it signed wrongly: never passed on
                return self._failure(request, NOT_RUNNING, _SERVER_ERROR)
            case _NoAnswer():
                return self._failure(request, NO_ANSWER, _INTERNAL)
            case bytes() as answer:
                if not _answers(answer, request.id):
                    return self._failure(request, NO_ANSWER, _INTERNAL)
                return answer.replace(b"\r", b"").replace(b"\n", b"")

    @staticmethod
    def _failure(request: _Request, text: str, code: int) -> bytes:
        """A tool error for a tool call (the agent shows it), a JSON-RPC error for any other request."""
        if request.method == "tools/call":
            result = {"content": [{"type": "text", "text": text}], "isError": True}
            return json.dumps({"jsonrpc": "2.0", "id": request.id, "result": result}).encode()
        return _error(request.id, code, text)

    def _write(self, line: bytes) -> None:
        with self._writing:
            if self._broken.is_set():
                return
            try:
                self.out.write(line + b"\n")
                self.out.flush()
            except (OSError, ValueError):  # the client left: nothing more can be answered
                self._broken.set()


def _answers(answer: bytes, an_id: int | str) -> bool:
    """Whether `answer` is a JSON object that answers the request `an_id` (the same id, of the same type)."""
    try:
        parsed: object = json.loads(answer.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError, ArithmeticError, RecursionError):
        return False
    if not isinstance(parsed, dict):
        return False
    given = cast("dict[str, object]", parsed).get("id")
    return type(given) is type(an_id) and given == an_id


@dataclass(frozen=True, slots=True)
class _Unproved:
    """The peer did not prove it holds the token (no proof, a wrong one, a refusal, silence before the proof)."""


@dataclass(frozen=True, slots=True)
class _Forged:
    """The peer proved itself, then sent an answer whose signature does not hold."""


@dataclass(frozen=True, slots=True)
class _NoAnswer:
    """Nothing listens (refused or reset), or the proved app refused the call, went silent or sent too much."""


type _Outcome = bytes | _Unproved | _Forged | _NoAnswer


def _exchange(run: Run, body: bytes, client: str | None, key: str | None = None) -> _Outcome:
    """One signed exchange with the app the run file names (`app.mcp.signing`): the hello, then, only to a peer that
    proved it holds the token, the call (with the AI app's `key`, S0331); the answer's bytes when its signature
    holds. Every read waits at most `SILENCE` for the next byte, and the hello phase as a whole ends by
    `HELLO_DEADLINE` (S0260): the app answers the hello at once and sends a space every `HEARTBEAT` while it works, so
    these bound only a silent or dripping peer, never the work."""
    token = run.token.encode()
    nonce = new_nonce()
    conn = _Connection(run.port)
    try:
        try:
            conn.connect()
        except OSError:
            return _NoAnswer()  # refused or reset: the pid lives, its port does not answer (V-1): try again
        try:
            conn.request("POST", AGENT_PATH, body=b"", headers=hello_headers(token, nonce))
            hello = conn.getresponse()
            hello.read(MAX_HELLO)
            challenge = check_proof(token, nonce, hello.getheader(CHALLENGE_HEADER), hello.getheader(PROOF_HEADER))
        except (OSError, http.client.HTTPException):
            return _Unproved()
        if hello.status != 200 or challenge is None:
            return _Unproved()
        conn.proved()  # the peer is the app: from here on each read waits `SILENCE` at most, the work unbounded
        headers = {**call_headers(token, nonce, challenge, body, key), "Content-Type": "application/json"}
        if client is not None:
            headers[CLIENT_HEADER] = client
        try:
            conn.request("POST", AGENT_PATH, body=body, headers=headers)
            answer = conn.getresponse()
            if answer.status != 200:
                return _NoAnswer()
            streamed = _read_bounded(answer)
        except (OSError, http.client.HTTPException):
            return _NoAnswer()  # the proved app went silent for three heartbeats, or the connection broke
        if streamed is None:
            return _NoAnswer()
        opened = open_answer(token, nonce, challenge, streamed)
        return _Forged() if opened is None else opened
    finally:
        conn.close()


class _PastDeadline(TimeoutError):
    """The hello phase passed its deadline (an `OSError`, as any other timeout of a read)."""


class DeadlineSocket(socket.socket):
    """A socket whose every read waits at most `SILENCE`, and, until the peer has proved itself, no later than the
    hello's deadline: a peer that sends a byte now and then is cut off at the deadline however it paces them. The
    reading thread holds the deadline itself (no watchdog thread, no shutdown from another thread)."""

    deadline: float | None = None
    silence: float = SILENCE

    @override
    def recv_into(self, buffer: Buffer, nbytes: int = 0, flags: int = 0) -> int:
        self._wait_at_most()
        return super().recv_into(buffer, nbytes, flags)

    @override
    def recv(self, bufsize: int, flags: int = 0) -> bytes:
        self._wait_at_most()
        return super().recv(bufsize, flags)

    def _wait_at_most(self) -> None:
        if self.deadline is None:
            self.settimeout(self.silence)
            return
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise _PastDeadline
        self.settimeout(min(self.silence, left))


class _Connection(http.client.HTTPConnection):
    """`POST /mcp` on the loopback port; its socket is a `DeadlineSocket` held to the hello's deadline, which starts as
    it connects, until `proved`. It never connects again by itself (`auto_open`): a peer that closes after the hello
    gets no call on a fresh connection, whose deadline would be live again (S0260 round 1); the call is "did not
    answer" (the app keeps the connection open after its hello)."""

    auto_open = 0

    def __init__(self, port: int) -> None:
        super().__init__("127.0.0.1", port, timeout=SILENCE)

    @override
    def connect(self) -> None:
        deadline = time.monotonic() + HELLO_DEADLINE
        raw = socket.create_connection((self.host, self.port), min(SILENCE, HELLO_DEADLINE))
        sock = DeadlineSocket(raw.family, raw.type, raw.proto, fileno=raw.detach())
        sock.silence, sock.deadline = SILENCE, deadline
        sock.settimeout(min(SILENCE, HELLO_DEADLINE))  # the hello's send too (a socket made from a handle has none)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # as `HTTPConnection.connect` sets it
        self.sock = sock

    def proved(self) -> None:
        """The peer proved it holds the token: the deadline is lifted, each read still waits `SILENCE` at most."""
        if isinstance(self.sock, DeadlineSocket):
            self.sock.deadline = None
            self.sock.settimeout(SILENCE)  # the call's send waits `SILENCE`, not what the hello's last read had left


def post_signed(port: int, token: str, body: bytes, client: str | None = None, key: str | None = None) -> bytes | None:
    """One signed exchange with the app on `port` (the measurement scripts' and the tests' client), with the AI app's
    `key` (S0331): its answer whose signature held, or None."""
    outcome = _exchange(Run(port, token, 0), body, client, key)
    return outcome if isinstance(outcome, bytes) else None


def _read_bounded(response: http.client.HTTPResponse) -> bytes | None:
    """The whole streamed answer, at most `MAX_ANSWER` bytes; None past it."""
    parts: list[bytes] = []
    size = 0
    while True:
        part = response.read(65536)
        if not part:
            return b"".join(parts)
        size += len(part)
        if size > MAX_ANSWER:
            return None
        parts.append(part)


def _error(an_id: int | str | None, code: int, message: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": an_id, "error": {"code": code, "message": message}}).encode()


# -- the command Claude Desktop runs --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BridgeCommand:
    """How Claude Desktop starts the bridge for this install: this interpreter and this app folder."""

    python: str
    app_local_data: str

    def desktop_config(self, key: str | None = None) -> str:
        return desktop_config(self.python, self.app_local_data, key)


def desktop_config(python: str, app_local_data: str, key: str | None = None) -> str:
    """Claude Desktop's config with the bridge as its `finzytrack` server, as JSON text (paths escaped); with an AI
    app's key (S0323, BL-0518), the key in the server's `env` as `FINZYTRACK_KEY`, never in `args` (which other users
    can list; `design/specs/verticals/S-K-ai-app-keys.md` §4.1). Shown once, when the key is made."""
    server: dict[str, object] = {
        "command": python,
        "args": ["-I", "-m", "app.mcp.bridge", "--app-local-data", app_local_data],
    }
    if key is not None:
        server["env"] = {"FINZYTRACK_KEY": key}
    return json.dumps({"mcpServers": {"finzytrack": server}}, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.mcp.bridge", description="Finzytrack's bridge for MCP clients")
    parser.add_argument("--app-local-data", required=True, type=Path, help="Finzytrack's app folder")
    parser.add_argument("--key-file", type=Path, help="a file only you may read, holding this AI app's key")
    args = parser.parse_args(argv)
    key = take_key(os.environ, args.key_file)  # S0331: FINZYTRACK_KEY leaves the environment here
    with contextlib.suppress(KeyboardInterrupt):
        return Bridge(args.app_local_data, sys.stdout.buffer, key).serve(sys.stdin.buffer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
