"""The stdio bridge Claude Desktop starts: `python -I -m app.mcp.bridge --app-local-data DIR` (S0248, BL-0392;
`design/specs/shared-layer.md` §4.1, §4.2).

A desktop MCP client speaks JSON-RPC over the stdin and stdout of a program it starts. This module is that program: it
carries each request line to the running Finzytrack's `POST /mcp` (`app.mcp.server`) and writes the answer back as one
line. It is standard library only and imports nothing else of the app, so it starts fast and holds no ledger code.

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
with a `port` 1-65535, a `token` of the agent token's form and a `pid` over 0 that names a live process of this user
(`pid_alive`); on POSIX the file is owned by this user with no bit for group or others, in a folder owned by this user
that group and others cannot write (another local user could otherwise plant a run file naming their own program and
receive the user's questions; ADR-0040 keeps other users out). Anything else, or a refused connect, answers
`NOT_RUNNING`: a tool error for `tools/call`, a JSON-RPC error (-32000) for any other request. The bridge **never
starts the app** (ADR-0062).

**Posting**: `POST /mcp` on `127.0.0.1:<port>` with `X-FT-Token` (the agent token), `Host` as the gate expects it, no
`Origin` (the gate refuses one), and `X-FT-Client`: the `clientInfo.name` the last `initialize` gave, when it is 1 to
100 printable ASCII characters (as the server takes it, `app.api.mcp_route.claimed_client`; marked "as claimed", T6).
A refusal by the gate (403) after which the run file holds another port or token (the app restarted between the read
and the post) is posted once more with the new file. The answer is written only when it is a JSON object whose `id` is
the request's own, of the same type (an `id` of 1.0 or `true` is not 1); any other answer, status or failure is
-32603 "Finzytrack did not answer this request. Try again." with the request's id. A raw line break in the answer is
JSON whitespace (strict JSON has none inside a text) and is removed, so every answer is one line.

**Numbers** (INV-06): the bridge forwards each request line's bytes and each answer's bytes as they came (only line
breaks, JSON whitespace, are removed from an answer); it parses them only to look at the id and the method, with
every number with a fraction read as a `Decimal`, never a float.

**Silence** (INV-23): the bridge writes nothing to stderr (Claude Desktop keeps it in its logs): no token, no
argument, no client name. A broken stdout (the client left) ends the bridge.

**End**: at the end of stdin the bridge waits for the requests in flight, then exits 0.

**Platforms**: stdin and stdout are used as binary streams (never Python's text layer, so Windows writes `\\n`, never
`\\r\\n`). The pid check is `kill(pid, 0)` on POSIX (a pid under 1 is never asked: it would name a group) and
`OpenProcess` with `GetExitCodeProcess` on Windows, where `os.kill` would end the process.

**Stated limits**: on Windows the run file's owner and access are not checked (the app folder is in the user's own
profile, whose ACL keeps other users out; a link at the name is refused); on POSIX the folders above the app folder are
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
import stat
import sys
import threading
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol, cast

__all__ = [
    "MAX_IN_FLIGHT",
    "MAX_LINE",
    "NOT_RUNNING",
    "RUN_FILE",
    "RUN_FORMAT",
    "Bridge",
    "BridgeCommand",
    "Lines",
    "Run",
    "Sink",
    "desktop_config",
    "kept_privately",
    "main",
    "pid_alive",
    "read_run",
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
CONNECT_WAIT: Final = 10.0
"""How long a connect to the loopback port may take (a hang guard: a refused connect answers at once); the answer
itself has no limit (an apply waits, a 54k check loads)."""

NOT_RUNNING: Final = "Finzytrack is not running. Open it and try again."
NO_ANSWER: Final = "Finzytrack did not answer this request. Try again."
AGENT_PATH: Final = "/mcp"

_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")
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
    """Whether `pid` names a live process this user may signal (the module's docstring)."""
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
    except (UnicodeDecodeError, ValueError):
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

    def __init__(self, folder: Path, out: Sink) -> None:
        self.folder = folder
        self.out = out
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
        except (UnicodeDecodeError, ValueError, RecursionError):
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
        run = read_run(self.folder)
        if run is None:
            return self._failure(request, NOT_RUNNING, _SERVER_ERROR)
        posted = _post(run, request.body, self.client)
        if posted is not None and posted[0] == 403:
            again = read_run(self.folder)
            if again is not None and (again.port, again.token) != (run.port, run.token):
                posted = _post(again, request.body, self.client)
            else:
                return self._failure(request, NOT_RUNNING, _SERVER_ERROR)
        if posted is None:
            return self._failure(request, NOT_RUNNING, _SERVER_ERROR)
        status, answer = posted
        if status != 200 or not _answers(answer, request.id):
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
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False
    if not isinstance(parsed, dict):
        return False
    given = cast("dict[str, object]", parsed).get("id")
    return type(given) is type(an_id) and given == an_id


def _post(run: Run, body: bytes, client: str | None) -> tuple[int, bytes] | None:
    """The app's status and answer, or None when nothing listens at the port (refused or reset)."""
    conn = http.client.HTTPConnection("127.0.0.1", run.port, timeout=CONNECT_WAIT)
    try:
        try:
            conn.connect()
        except OSError:
            return None
        if conn.sock is not None:
            conn.sock.settimeout(None)  # the answer has no limit (an apply waits, a check loads)
        headers = {"X-FT-Token": run.token, "Content-Type": "application/json"}
        if client is not None:
            headers["X-FT-Client"] = client
        try:
            conn.request("POST", AGENT_PATH, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, response.read()
        except (ConnectionError, http.client.HTTPException):
            return None
    finally:
        conn.close()


def _error(an_id: int | str | None, code: int, message: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": an_id, "error": {"code": code, "message": message}}).encode()


# -- the command Claude Desktop runs --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BridgeCommand:
    """How Claude Desktop starts the bridge for this install: this interpreter and this app folder."""

    python: str
    app_local_data: str

    def desktop_config(self) -> str:
        return desktop_config(self.python, self.app_local_data)


def desktop_config(python: str, app_local_data: str) -> str:
    """Claude Desktop's config with the bridge as its `finzytrack` server, as JSON text (paths escaped)."""
    server = {"command": python, "args": ["-I", "-m", "app.mcp.bridge", "--app-local-data", app_local_data]}
    return json.dumps({"mcpServers": {"finzytrack": server}}, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.mcp.bridge", description="Finzytrack's bridge for MCP clients")
    parser.add_argument("--app-local-data", required=True, type=Path, help="Finzytrack's app folder")
    args = parser.parse_args(argv)
    with contextlib.suppress(KeyboardInterrupt):
        return Bridge(args.app_local_data, sys.stdout.buffer).serve(sys.stdin.buffer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
