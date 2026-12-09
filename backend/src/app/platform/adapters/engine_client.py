"""The ledger-engine client: the `EnginePort` adapter that runs the engine as a child process (ADR-0054 decision 4;
ARCHITECTURE.md §2.0, §5, §7; `design/specs/engine-jobs.md` §5.1-§5.5 since S0057).

- **Supervision is a statechart** (S0040, amended by S0057). Every lifecycle decision is the pure table's
  (`app.platform.engine_supervision`): when to start the engine, the backoff before a restart, the bound after
  which it is `unavailable`, `incompatible`, `closed`, which ends are stops, and what is logged. This client is its
  shell: it observes the process, feeds each observation to `transition` as an event, and carries out the effects.
  `state` is the table's current state, a read that never waits for a call in flight. An exception that reaches a
  public call while a start, a backoff or a request is under way is fed in as `Interrupted` before it goes on, so the
  table always rests in a state the next call can use.
- **The status** (BL-0094; failure-modes E1, E4). `state` is the table's state as last published; `fresh_state()`
  makes it current for the status the user is shown (`/health`): with no call in flight it feeds the table an engine
  that died since the last request (`Exited`) and a `Look` at an `Unavailable` engine's window, starts nothing, and
  during a call answers the published state at once. A stop carries how an engine that ended by itself ended (its
  leader's exit, `EngineGroup.exit_status`): a call whose engine's output ended waits at most `EXIT_GRACE` for that
  exit, only to read it.
- **No time limits** (§5.4). A start, a handshake and a request wait until the engine answers, ends, or is ended by
  us. A slow job and a hung one look the same from outside; ending either is the user's decision.
- **Our ends** (§5.2, §5.3). `end(reason)` (`cancel`, `retire`, `quit_anyway`) records the reason, then signals the
  engine's group once, and never waits; it may come from any thread, also while a call waits for a start, a
  handshake, a backoff pause or a reply. The call then observes the end and the table calls it `Cancelled` (the call
  fails `cancelled`) or `Retired`, never a stop: a recorded reason wins over the exit status. A retire is for an idle
  engine (after the job's final reply); during a call it is a bug and raises.
- **The engine's process group** (§5.2). The engine is spawned as the leader of its own group (`start_new_session`).
  Each engine has a reaper thread that holds its leader unreaped once it exits, signals the group until it has no
  live member, then reaps it (`app.platform.adapters.engine_group`; restored in S0075, BL-0190); after that no signal
  goes to the group. Once drained, the end is reported to `on_engine_ended` (its spawn serial, pid, our reason, exit,
  peak memory). A new engine is spawned only after the previous one is drained (§5.1). On Windows the group is a Job
  Object made for the engine right after its spawn, nested in the shell's, with kill-on-close and no breakaway
  (`app.platform.adapters.windows_job`, S0129); the same drain runs over it.
- **`close()`** (§5.5, §9.3 step 4) records `close` and signals the group once; it takes no call lock (a call to a
  hung engine cannot hold it), and the call in flight fails `closed`. Then it **waits for the drain** of every engine
  that is ending (the one it signalled, one that had already exited or been ended, a previous one still draining),
  for at most `close_wait` (`CLOSE_WAIT`), so that at a quit the drain's later signals reach a member forked during
  the first one before the sidecar exits (BL-0194; owner, 2026-11-07: "Yes, make quit wait for the drain."). Within
  the same bound it waits for its close step, which the call in flight runs on its own thread once it sees the end:
  the sidecar exits right after `close()` and its daemon threads die with it, so `engine.closed` would be lost
  (S0078, BL-0176). An engine it did not signal (a job past its commit point, §4) is not waited for, nor its close.
  A drain still going at the bound is left to the reaper thread, which ends with the sidecar: a stuck process cannot
  hold the quit.
- **Spawn** (§5.1). `EngineCommand` names the interpreter and environment: `for_venv` in development and tests,
  `for_packaged` in the bundle (S0038), where one interpreter serves both processes with two separate
  site-packages (ADR-0056). Both run `python -s -S -B -P -c <bootstrap> <engine site>`: `-S` keeps the interpreter's
  own site-packages off the path and the bootstrap adds only the engine's site (ADR-0054 decision 5); never `-I`,
  which implies `-E` and so ignores `PYTHONHASHSEED`. The environment is the client's minus `FT_*` (the shell token,
  our settings) and every `PYTHON*` variable, plus `PYTHONHASHSEED=0` (a load of the same bytes gives the same
  result in every engine: string hashing decides the order of Python's sets, which Beancount and plugins may follow).
  The engine is told the client's pid (`--parent-pid`) and, when the command names one, the engine lock
  (`--engine-lock`, S0053). On Windows it opens no console window (`CREATE_NO_WINDOW`).
- **The bytecode directory** (§5.1). When the command names one (the composition root: `app_local_data/engine/
  bytecode/<build>/`), it is filled once in the background by `compileall` under `-X pycache_prefix` (the engine's
  interpreter library, site-packages and code), marked complete last, and then used read-only by every engine with
  `-X pycache_prefix`. The table discards it when an engine fails to start while using it, and starts once without.
- **Handshake.** Every start sends `handshake` first; another protocol version is `incompatible` and is never
  retried (until `reset`).
- **Requests** are serialized, one in flight. A writer thread owns the engine's stdin (S0042), so an engine that
  stops reading cannot hold the caller in a write: the caller only waits for the reply queue, and `end` ends that
  wait. A request is never resent.
- **A job's messages** (since protocol version 2). `call(..., on_event=...)` delivers the engine's progress, its `gate`,
  `committed` and the reply's `decision`, in order, on the calling thread. `proceed()` answers a pending gate (from
  any thread); with no gate pending it sends nothing and returns False, since a stray `proceed` would be read as a
  request. A second gate, `committed` before `proceed`, or a reply while the gate waits, is a protocol violation.
  **After `proceed`** (the commit point) a violation does not signal the engine: its input is closed and its output
  read to the end, then the stop is counted (§5.3).
- **Encoding** happens before anything is started or sent: params that are not JSON data raise `ValueError`; a
  request longer than the line limit is `EngineFailure("too_large")`, which leaves the engine untouched and is no
  stop (S0035 independent verifier F7). Neither reaches the table.
- **Log.** The table's `Log` effects go to the `log` sink (S0039): `engine.ready`, `engine.start_failed`,
  `engine.stopped`, `engine.unavailable`, `engine.ended`, `engine.bytecode`, `engine.closed`. A sink that raises
  loses that line and changes nothing else (S0041).
- **Stderr.** Each line the engine writes to stderr is kept in a bounded tail and handed to `on_stderr` if given
  (S0038). A callback that raises is dropped for the rest of that engine's run; the tail goes on. The engine's
  stderr thread reads to the end of the pipe on its own; nothing waits for it (BL-0482): a call can answer an
  engine's end before that engine's last line is in the tail or with `on_stderr`, which get it once it is read.
  Stated limits: `close()` waits for the drain, not for this thread, so a line the engine writes just before the
  sidecar itself exits may be lost; and a late line can reach `on_stderr` after the next engine's `engine.ready`,
  while `engine.stderr` carries no engine serial, so a log reader may take it for the next engine's (rare: the
  thread must stay unscheduled past the restart delay; S0274 verifier F1).
- **Bounded state** (INV-10, INV-11): one engine process with four threads (writer, reader, stderr, reaper), the
  previous engine until it is drained, one request in flight, the last `STDERR_LINES` stderr lines, one bytecode fill,
  one supervision state holding at most `max_crashes` stop times. The client is owned by the user container
  (`platform/state_registry.py`).
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import queue
import select
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Literal

from app.platform.adapters.app_folder import AppFolder, directory_flags
from app.platform.adapters.engine_group import EngineGroup, GroupOps, PosixGroupOps
from app.platform.adapters.windows_pending import NotOnWindowsError
from app.platform.engine import (
    Committed,
    EndReason,
    EngineEnd,
    EngineEvent,
    EngineFailure,
    EngineInfo,
    EngineRefusal,
    GateReached,
    Pong,
    Progress,
)
from app.platform.engine_protocol import (
    MAX_ID,
    MAX_LINE_BYTES,
    Accepted,
    Violation,
    decode_info,
    decode_pong,
    decode_reply,
    encode_proceed,
    encode_request,
    foreign_version,
)
from app.platform.engine_supervision import (
    RESTING,
    Answered,
    BackoffElapsed,
    Busy,
    Cancelled,
    Close,
    Closed,
    CloseInput,
    Crashed,
    DiscardBytecode,
    Effect,
    End,
    Ended,
    Exited,
    Fail,
    Handshake,
    HandshakeFailed,
    HandshakeForeign,
    HandshakeOk,
    Idle,
    Incompatible,
    Interrupted,
    Log,
    Look,
    Pause,
    Ready,
    Request,
    Reset,
    RestartPolicy,
    Retired,
    Send,
    Spawn,
    Spawned,
    SpawnFailed,
    SupervisionEvent,
    SupervisionState,
    Unavailable,
    Violated,
    ViolatedPastCommit,
    transition,
)
from app.platform.observability import Event, EventSink
from app.platform.observability.events import ENGINE_BYTECODE

STDERR_LINES = 200
# How long `close()` waits for the drain of the engines that are ending (BL-0194; engine-jobs §9.3 step 4): the display
# delay (`app.platform.engine_jobs.scheduler.DISPLAY_DELAY`, the same number, kept equal by a test), the moment after
# which the app treats a signalled process that has not ended as possibly stuck (§5.2's advice). A drain normally ends
# within a few milliseconds; one that has not ended by then is waiting for a process that may never end.
CLOSE_WAIT = 2.0
STDERR_LINE_BYTES = 64 * 1024
DROPPED_ENV_PREFIXES = ("FT_", "PYTHON")
HASH_SEED = "0"
# The packaged layout (ADR-0056; `shell/sidecar/build_sidecar.py` builds it): `<sidecar>/python` is the interpreter's
# prefix, and the engine's own site-packages sit beside it at `<sidecar>/engine/site-packages`.
ENGINE_SITE_PARTS = ("engine", "site-packages")
# The engine's flags (§5.1): no user site, no `site` import, no bytecode written, no unsafe path first. Never `-I`.
ENGINE_FLAGS = ("-s", "-S", "-B", "-P")
# The fill writes bytecode only through `compileall`'s explicit writes, after it entered its build folder: `-B` keeps
# the imports of its own start (`encodings`, `site`, a module a `.pth` imports) from writing bytecode, which under
# `-X pycache_prefix=.` from `/` would land beside each source, in the interpreter's install (S0102 round 2, verifier
# F3; `py_compile` writes under `-B`, probed); `-E`: no `PYTHON*` variable reaches its path, whatever environment it
# is given (the hash seed does not matter to it).
FILL_FLAGS = ("-s", "-S", "-B", "-E", "-P")
# The bootstrap: `-S` left the interpreter's own site-packages out; this adds the engine's site (the first argument
# after the code), processing its .pth files, and nothing else.
PATH_SETUP = "import site, sys; site.addsitedir(sys.argv.pop(1))"
ENGINE_RUN = "import runpy; runpy.run_module('ledger_engine', run_name='__main__', alter_sys=True)"
# The fill compiles every folder on the engine's path (the interpreter's library, the engine's site-packages and, in
# development, its source through the venv's .pth); a file that does not compile is left to its source.
FILL_IN_BUILD = "import os, sys; os.fchdir(int(sys.argv.pop(1)))"
"""The fill's first step (S0102 round 1, verifier F2, red team F2): the child's working folder is the build folder the
fill made, by the descriptor it inherits (`pass_fds`, its number the first argument after the site), never by name; its
`-X pycache_prefix=.` is then relative to that object. Before this step it runs in `/`, where `.` resolves to each
source's own folder: there `-B` (`FILL_FLAGS`) keeps it from writing anything (round 2, verifier F3)."""
BYTECODE_FILL = (
    "import os, sys; os.fchdir(int(sys.argv.pop(1))); import compileall; "  # `FILL_IN_BUILD` first
    "[compileall.compile_dir(p, quiet=2, workers=1) for p in list(sys.path) if os.path.isabs(p) and os.path.isdir(p)]"
)
"""`workers=1`: no worker processes, which would `chdir` to the working folder by its name when they start."""
BYTECODE_COMPLETE = ".complete"
CREATE_NO_WINDOW = 0x08000000  # Windows process creation flag: a console program opens no window
EXIT_GRACE = 0.5
"""BL-0094: how long a call whose engine's output ended (an end we did not cause) waits for the engine's own exit,
only to read how it ended (failure-modes E4). Not a time limit on a job (engine-jobs §5.4): the call has already
failed and the engine is stopped either way; past the grace the stop is told without its exit, and the table's `End`
signals an engine that closed its output but still runs. The exit follows the output's end within the same kernel
exit, normally in microseconds; the grace covers a loaded machine's thread wake-ups."""
EXIT_GRACE_STEP = 0.01


def packaged_engine_site(prefix: Path) -> Path:
    """The engine's site-packages in the bundle, from the bundled interpreter's prefix (`sys.prefix`)."""
    return prefix.parent.joinpath(*ENGINE_SITE_PARTS)


def venv_python(venv: Path) -> Path:
    """A virtual environment's interpreter: `Scripts/python.exe` on Windows, `bin/python` elsewhere."""
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def venv_site(venv: Path) -> Path:
    """A virtual environment's site-packages (the engine's, in development); a path that does not exist when there is
    none, so the start fails as a start, never by finding the engine elsewhere."""
    if os.name == "nt":
        return venv / "Lib" / "site-packages"
    found = sorted(venv.glob("lib/python*/site-packages"))
    return found[0] if len(found) == 1 else venv / "lib" / "site-packages"


def bootstrap_argv(python: Path, site: Path, code: str, flags: tuple[str, ...] = ENGINE_FLAGS) -> tuple[str, ...]:
    """`python` with `flags`, running `code` after the path setup has added `site` (and nothing else)."""
    return (str(python), *flags, "-c", f"{PATH_SETUP}; {code}", str(site))


def bytecode_build_dir(app_local_data: Path, python: Path, site: Path, version: str) -> Path:
    """`app_local_data/engine/bytecode/<build>/` (§5.1): one folder per interpreter, engine site and app version."""
    build = hashlib.sha256(f"{python}\0{site}\0{version}".encode()).hexdigest()[:16]
    return app_local_data / "engine" / "bytecode" / build


def creation_flags(os_name: str) -> int:
    """Process creation flags for the engine: no console window on Windows."""
    return CREATE_NO_WINDOW if os_name == "nt" else 0


def next_request_id(previous: int) -> int:
    """The id after `previous`: 1..MAX_ID, wrapping (one request is in flight, so ids never clash)."""
    return previous % MAX_ID + 1


def engine_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The engine's environment: the parent's, without `FT_*` and `PYTHON*` variables, with `PYTHONHASHSEED=0`."""
    kept = {k: v for k, v in environ.items() if not k.upper().startswith(DROPPED_ENV_PREFIXES)}
    return {**kept, "PYTHONHASHSEED": HASH_SEED}


@dataclass(frozen=True, slots=True)
class EngineBytecode:
    """The bytecode directory of one engine build (`<app folder>/engine/bytecode/<build>`), the command that fills it
    (§5.1), and the app folder it lives in, with its identity at the start (S0102, BL-0244: the fill and the discard
    write there only while it is that object; None: nothing is filled or removed)."""

    directory: Path
    fill_argv: tuple[str, ...]
    app_folder: AppFolder | None = None

    def ready(self) -> bool:
        """Filled completely: the fill marks it last."""
        return (self.directory / BYTECODE_COMPLETE).is_file()

    def parts(self) -> tuple[str, ...]:
        """The directory's names below the app folder (`engine`, `bytecode`, `<build>`)."""
        if self.app_folder is None or self.directory.parents[2] != self.app_folder.path:
            msg = "the bytecode directory is not <app folder>/engine/bytecode/<build>"
            raise ValueError(msg)
        return (self.directory.parents[1].name, self.directory.parent.name, self.directory.name)

    def discard(self) -> None:
        """Delete it, the mark first, so a half-deleted folder is never taken as filled; only in the app folder of the
        start, through descriptors on it (S0102): in a folder removed or replaced since, nothing is ours."""
        with contextlib.suppress(OSError, ValueError), _opened_chain(self, make=False) as build:
            if build is None:
                return
            with contextlib.suppress(FileNotFoundError):
                os.unlink(BYTECODE_COMPLETE, dir_fd=build.parent)
            shutil.rmtree(build.name, dir_fd=build.parent, ignore_errors=True)


@dataclass(frozen=True, slots=True)
class _Build:
    """The build folder's parent (`bytecode/`) as a descriptor, and the build folder's name in it."""

    parent: int
    name: str


@contextlib.contextmanager
def _opened_chain(bytecode: EngineBytecode, *, make: bool) -> Generator[_Build | None]:
    """`engine/` and `bytecode/` opened (made when `make`) one by one through descriptors, from the app folder checked
    to be the object of the start (`AppFolder.open`, which raises `AppFolderChangedError` otherwise); never following a
    link. None when `make` is False and a folder of the chain is not there."""
    if sys.platform == "win32":
        raise NotOnWindowsError
    assert bytecode.app_folder is not None  # noqa: S101 (`parts` checked it)
    engine, codes, build = bytecode.parts()
    fds: list[int] = [bytecode.app_folder.open()]
    try:
        for name in (engine, codes):
            if make:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(name, dir_fd=fds[-1])
            try:
                fds.append(os.open(name, directory_flags() | os.O_NOFOLLOW, dir_fd=fds[-1]))
            except FileNotFoundError:
                if make:
                    raise
                yield None
                return
        yield _Build(fds[-1], build)
    finally:
        for fd in fds:
            os.close(fd)


@dataclass(frozen=True, slots=True)
class EngineCommand:
    """How to start the engine: the argv (without `--parent-pid`, which the client adds), the environment (None:
    inherit unchanged, for stand-in engines in tests), the engine lock every engine holds for its life (S0053;
    engine-jobs §5.1: the composition root names `app_local_data/locks/engine.lock`; None for the packaged
    self-check, which does no ledger work, and for stand-ins), the bytecode directory (None: none used), and the app's
    cache folder (S0087: the only place the mirror's publish writes; given at the start, `--app-cache`, never named
    by a request; None for the self-check and stand-ins)."""

    argv: tuple[str, ...]
    env: Mapping[str, str] | None
    engine_lock: Path | None = None
    bytecode: EngineBytecode | None = None
    app_cache: Path | None = None
    app_folder: AppFolder | None = None

    def __post_init__(self) -> None:
        """An engine that holds the lock is told the app folder's identity at the start (S0102, BL-0244): the lock
        lives in that folder and the engine refuses to write in another (`--app-folder-id`)."""
        if self.engine_lock is not None and (
            self.app_folder is None or self.engine_lock.parent.parent != self.app_folder.path
        ):
            msg = "an engine lock needs the app folder it lives in, with its identity"
            raise ValueError(msg)

    @classmethod
    def for_venv(
        cls,
        venv: Path,
        *,
        test_ops: bool = False,
        environ: Mapping[str, str] | None = None,
        engine_lock: Path | None = None,
        bytecode_dir: Path | None = None,
        app_folder: AppFolder | None = None,
    ) -> EngineCommand:
        """The engine installed in a virtual environment (development and tests), under the same bootstrap as the
        bundle's, with the venv's site-packages."""
        return cls._bootstrapped(
            venv_python(venv), venv_site(venv), test_ops, environ, engine_lock, bytecode_dir, app_folder
        )

    @classmethod
    def for_packaged(
        cls,
        python: Path,
        site: Path,
        *,
        test_ops: bool = False,
        environ: Mapping[str, str] | None = None,
        engine_lock: Path | None = None,
        bytecode_dir: Path | None = None,
        app_folder: AppFolder | None = None,
    ) -> EngineCommand:
        """The engine in the bundle: the shared interpreter `python` with only the engine's `site` (S0038)."""
        return cls._bootstrapped(python, site, test_ops, environ, engine_lock, bytecode_dir, app_folder)

    @classmethod
    def _bootstrapped(
        cls,
        python: Path,
        site: Path,
        test_ops: bool,
        environ: Mapping[str, str] | None,
        engine_lock: Path | None,
        bytecode_dir: Path | None,
        app_folder: AppFolder | None,
    ) -> EngineCommand:
        argv = (*bootstrap_argv(python, site, ENGINE_RUN), *(("--test-ops",) if test_ops else ()))
        bytecode = (
            None
            if bytecode_dir is None
            else EngineBytecode(bytecode_dir, bootstrap_argv(python, site, BYTECODE_FILL, FILL_FLAGS), app_folder)
        )
        env = engine_env(os.environ if environ is None else environ)
        return cls(argv=argv, env=env, engine_lock=engine_lock, bytecode=bytecode, app_folder=app_folder)

    def spawn_argv(self, parent_pid: int, pycache: Path | None = None) -> list[str]:
        """The argv the client spawns: the interpreter (reading bytecode from `pycache` when given), the command,
        the parent's pid for the engine's watchdog, and the engine lock."""
        prefix = ["-X", f"pycache_prefix={pycache}"] if pycache is not None else []
        lock = []
        if self.engine_lock is not None and self.app_folder is not None:
            lock = [
                "--engine-lock",
                str(self.engine_lock),
                "--app-folder-id",
                self.app_folder.id_text,
            ]
        cache = ["--app-cache", str(self.app_cache)] if self.app_cache is not None else []
        return [self.argv[0], *prefix, *self.argv[1:], "--parent-pid", str(parent_pid), *lock, *cache]


def _no_log(event: Event, /, **fields: object) -> None:
    """The sink when none is given (the packaged self-check, tests)."""


class WriteFailed:
    """The writer could not hand a request to the engine (its stdin is closed: the engine ended or closed it). The
    class itself is the marker in the reply queue (a type, so no module-level instance, INV-11)."""


type _Reply = bytes | type[WriteFailed] | None
"""A reply line, a failed write, or None at the end of the engine's output."""
type _Ours = EndReason | Literal["close"]
"""Why we ended an engine: recorded before its group is signalled (§5.2)."""


@dataclass(eq=False)
class _Running:
    proc: subprocess.Popen[bytes]
    serial: int
    group: EngineGroup
    replies: queue.Queue[_Reply] = field(default_factory=lambda: queue.Queue[_Reply]())
    requests: queue.Queue[bytes | None] = field(default_factory=lambda: queue.Queue[bytes | None]())
    stderr: deque[str] = field(default_factory=lambda: deque[str](maxlen=STDERR_LINES))
    threads: list[threading.Thread] = field(default_factory=lambda: list[threading.Thread]())
    drained: threading.Event = field(default_factory=threading.Event)
    wake: int | None = None  # POSIX: the write end the reaper uses to end the reply stream once the engine is reaped
    reason: _Ours | None = None
    cause: Literal["stop", "input_closed"] | None = None  # an end we caused without a reason of the caller's (§5.2)
    past_commit: bool = False
    in_flight: tuple[int, str] | None = None
    gate: Literal["none", "pending", "proceeded"] = "none"
    committed: bool = False


@dataclass(frozen=True, slots=True)
class _Lost:
    """No valid answer to a request that went out (an observation; the table decides what it means)."""

    kind: Literal["crashed", "protocol_violation"]
    detail: str


@dataclass(frozen=True, slots=True)
class _Foreign:
    """The handshake was answered in another protocol."""

    what: str


def _pump_requests(pipe: IO[bytes], requests: queue.Queue[bytes | None], replies: queue.Queue[_Reply]) -> None:
    """Each line to the engine's stdin, until None (close stdin: the engine finishes and exits) or a failed write
    (reported as `WriteFailed` beside the replies). The only user of stdin: the caller waits for the reply queue,
    never for this write, so an engine that does not read cannot hold the caller (S0042). The pipe is closed here,
    when the thread ends, because closing it from another thread would wait for a write in progress."""
    try:
        while (line := requests.get()) is not None:
            try:
                pipe.write(line)
                pipe.flush()
            except (OSError, ValueError):
                replies.put(WriteFailed)
                return
    finally:
        with contextlib.suppress(OSError, ValueError):
            pipe.close()


def _pump_lines(pipe: IO[bytes], replies: queue.Queue[_Reply]) -> None:
    """Reply lines into the queue; None at end of stream. A line longer than the limit is passed on cut (without
    its newline), so the decoder refuses it. The pipe is closed here, when the stream ends (see `_pump_requests`)."""
    with contextlib.closing(pipe):
        while True:
            line = pipe.readline(MAX_LINE_BYTES + 2)
            if not line:
                replies.put(None)
                return
            replies.put(line)


DRAIN_AFTER_REAP_BYTES = 4 * 1024 * 1024
"""After the engine is reaped, at most this much is still read from its output: all a dead engine can have left in
the pipe (a pipe's buffer is 16 KiB to 1 MiB), so a child that escaped the group and keeps writing cannot hold us."""


class _Lines:
    """Splits the output into reply lines as `readline(MAX_LINE_BYTES + 2)` would: a line longer than the limit is
    passed on cut, without its newline, so the decoder refuses it. Linear in the output: each byte is scanned once
    (S0057 verifier R2-F4)."""

    def __init__(self, replies: queue.Queue[_Reply]) -> None:
        self._replies = replies
        self._buf = bytearray()
        self._scanned = 0  # the bytes before this offset hold no newline

    def feed(self, chunk: bytes) -> None:
        self._buf += chunk
        limit = MAX_LINE_BYTES + 2
        start = 0
        while True:
            end = self._buf.find(b"\n", max(self._scanned, start), start + limit)
            if end >= 0:
                self._replies.put(bytes(self._buf[start : end + 1]))
                start = end + 1
            elif len(self._buf) - start >= limit:
                self._replies.put(bytes(self._buf[start : start + limit]))
                start += limit
            else:
                self._scanned = len(self._buf)
                break
            self._scanned = start
        del self._buf[:start]
        self._scanned -= start

    def end(self) -> None:
        if self._buf:
            self._replies.put(bytes(self._buf))  # a last line without its newline: the decoder calls it cut off
            self._buf = bytearray()
        self._replies.put(None)


def _pump_lines_until_reaped(pipe: IO[bytes], replies: queue.Queue[_Reply], wake: int) -> None:
    """POSIX: reply lines into the queue; None at the end of the stream, or once the engine is reaped (the reaper
    writes to `wake`): then what the dead engine left in the pipe is read first, so its last reply is never lost
    behind the end, and a child that left the group (`setsid`, §15) holding the output open cannot hold the call
    (S0057 verifier R1-F2). Raw reads on the descriptor; the buffered `pipe` object is never read."""
    if sys.platform == "win32":
        raise NotOnWindowsError
    fd = pipe.fileno()
    lines = _Lines(replies)
    both, out = select.poll(), select.poll()  # poll, not select: any descriptor number (R2-F5)
    for poller, fds in ((both, (fd, wake)), (out, (fd,))):
        for each in fds:
            poller.register(each, select.POLLIN)
    try:
        while True:
            ready = {each for each, _ in both.poll()}
            if wake in ready:  # the engine is reaped: read what it left, without waiting, then end the stream
                left = DRAIN_AFTER_REAP_BYTES
                while left > 0 and out.poll(0):
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    left -= len(chunk)
                    lines.feed(chunk)
                break
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            lines.feed(chunk)
    except (OSError, ValueError):
        pass
    finally:
        lines.end()
        with contextlib.suppress(OSError):
            os.close(wake)
        with contextlib.suppress(OSError, ValueError):
            pipe.close()


def _pump_stderr(pipe: IO[bytes], tail: deque[str], sink: Callable[[str], None] | None) -> None:
    with contextlib.closing(pipe):
        while True:
            line = pipe.readline(STDERR_LINE_BYTES)
            if not line:
                return
            text = line.decode("utf-8", errors="replace").rstrip("\n")
            if sys.platform == "win32":  # S0131: Windows' text mode ends the engine's lines with CRLF
                text = text.rstrip("\r")
            tail.append(text)
            if sink is not None:
                try:
                    sink(text)
                except Exception:  # noqa: BLE001 (a broken log sink must not stop the tail or the engine)
                    sink = None


class _Filler:
    """The one background fill of the bytecode directory (§5.1); ended with the client."""

    def __init__(self, bytecode: EngineBytecode, env: Mapping[str, str] | None, ops: GroupOps, log: EventSink) -> None:
        self._bytecode = bytecode
        self._env = dict(env) if env is not None else None
        self._ops = ops
        self._log = log
        self._lock = threading.Lock()
        self._stopped = False
        self._group: EngineGroup | None = None

    def start(self) -> None:
        threading.Thread(target=self._run, name="engine-bytecode-fill", daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._group is not None:
                self._group.signal()

    def _run(self) -> None:
        """The fill (S0102, BL-0244): `engine/`, `bytecode/` and the build folder are made through descriptors, from
        the app folder checked to be the object of the start; the compiler child runs in the build folder, entered by
        the descriptor it inherits (`FILL_IN_BUILD`, round 1), with `-X pycache_prefix=.`, so every folder and file it
        makes is relative to that object (in a removed folder its
        `mkdir`s fail; it can never make the app folder again, as `os.makedirs` under an absolute prefix did: S0100
        round 2). `.complete` is written only when, after the child, the app folder and the build folder at their
        paths are still the objects made; otherwise nothing is marked or removed (what the fill made is gone with the
        old folder, or not ours to reach)."""
        if sys.platform == "win32":
            raise NotOnWindowsError
        bytecode = self._bytecode
        failure: str | None = None
        try:
            with _opened_chain(bytecode, make=True) as parent:
                assert parent is not None  # noqa: S101 (made)
                shutil.rmtree(parent.name, dir_fd=parent.parent, ignore_errors=True)  # a fill that did not finish
                os.mkdir(parent.name, dir_fd=parent.parent)
                build = os.open(parent.name, directory_flags() | os.O_NOFOLLOW, dir_fd=parent.parent)
            try:
                failure = self._fill(build)
            finally:
                os.close(build)
        except (OSError, ValueError) as e:
            failure = f"the fill failed: {type(e).__name__}: {e}"
        if failure is not None:
            with contextlib.suppress(Exception):
                self._log(ENGINE_BYTECODE, outcome="fill_failed", detail=failure)

    def _fill(self, build: int) -> str | None:
        """Run the compiler child in the build folder `build` and mark it complete; the failure's words, or None."""
        if sys.platform == "win32":
            raise NotOnWindowsError
        bytecode = self._bytecode
        argv = bytecode.fill_argv
        with self._lock:
            if self._stopped:
                return None
            proc = subprocess.Popen(  # noqa: S603 (argv from EngineCommand, built by the composition root)
                [argv[0], "-X", "pycache_prefix=.", *argv[1:], str(build)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._env,
                cwd="/",
                pass_fds=(build,),
                close_fds=True,
                start_new_session=os.name == "posix",
                creationflags=creation_flags(os.name),
            )
            group = EngineGroup(self._ops, proc.pid)  # POSIX only: no bytecode directory on Windows (S0129)
            self._group = group
        reaped = group.drain()
        proc.returncode = reaped.returncode
        if self._stopped:
            return None
        if reaped.returncode != 0:
            return f"the fill exited with code {reaped.returncode}"
        assert bytecode.app_folder is not None  # noqa: S101 (`_opened_chain` checked it)
        st = os.fstat(build)
        try:
            at_path = os.stat(bytecode.directory, follow_symlinks=False)
        except OSError:
            at_path = None
        if (
            not bytecode.app_folder.same_now()
            or at_path is None
            or (at_path.st_dev, at_path.st_ino)
            != (
                st.st_dev,
                st.st_ino,
            )
        ):
            return "the app folder was removed or replaced while the fill ran: nothing marked"
        os.close(os.open(BYTECODE_COMPLETE, os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC, 0o644, dir_fd=build))
        return None


class EngineClient:
    """`EnginePort` over a child process, supervised by the table in `app.platform.engine_supervision`.
    Thread-safe: calls are serialized; `end`, `proceed` and `close` never wait for a call."""

    def __init__(
        self,
        command: EngineCommand,
        policy: RestartPolicy | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        pause: Callable[[float], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        log: EventSink | None = None,
        group_ops: GroupOps | None = None,
        on_engine_ended: Callable[[EngineEnd], None] | None = None,
        on_engine_spawned: Callable[[int], None] | None = None,
        close_wait: float = CLOSE_WAIT,
    ) -> None:
        self._command = command
        self._close_wait = close_wait
        self._on_stderr = on_stderr
        self._log: EventSink = log or _no_log
        self._policy = policy or RestartPolicy()
        self._monotonic = monotonic
        self._pause = pause or self._wait_unless_ended
        self._ops: GroupOps = group_ops or PosixGroupOps()
        self._on_engine_ended = on_engine_ended
        self._on_engine_spawned = on_engine_spawned
        self._lock = threading.RLock()  # serializes the public calls
        self._signals = threading.Condition(threading.Lock())  # guards what `end`, `proceed` and `close` touch
        self._state: SupervisionState = Idle()
        self._run: _Running | None = None
        self._previous: _Running | None = None
        self._in_call = False
        self._pending: _Ours | None = None
        self._closing = False
        self._closed_logged = False  # the table's close step has carried out its effects (`engine.closed` written)
        self._needs_settle = False
        self._serial = 0
        self._next_id = 0
        self._last_stderr: deque[str] = deque[str]()
        self._filler: _Filler | None = None

    # -- the port ---------------------------------------------------------------------------------------------

    def start(self) -> EngineInfo | EngineFailure:
        with self._call():
            ready = self._ensure_running()
            return ready if isinstance(ready, EngineFailure) else ready[1]

    def ping(self) -> Pong | EngineRefusal | EngineFailure:
        with self._call():
            out = self._request("ping", {}, decode_pong, None)
            return Pong() if isinstance(out, Accepted) else out

    def call(
        self,
        op: str,
        params: Mapping[str, object],
        *,
        on_event: Callable[[EngineEvent], None] | None = None,
        spawn: bool = True,
        counted: bool = True,
    ) -> Mapping[str, object] | EngineRefusal | EngineFailure:
        """One request. `counted` False: an end of the engine during it is no stop toward the bound (`Send.counted`;
        the background rebuild after a save, engine-jobs §5.3)."""
        with self._call():
            out = self._request(op, params, None, on_event, spawn=spawn, counted=counted)
            return out.result if isinstance(out, Accepted) else out

    def proceed(self) -> bool:
        """`proceed` for the gate of the request in flight; False, and nothing sent, if no gate is pending."""
        with self._signals:
            run = self._run
            if run is None or run.reason is not None or run.gate != "pending" or run.in_flight is None:
                return False
            rid, op = run.in_flight
            run.gate = "proceeded"
            run.past_commit = True  # until this call ends: only Quit anyway ends this engine now (§4)
            run.requests.put(encode_proceed(rid, op))
            return True

    def end(self, reason: EndReason) -> None:
        """Record `reason` and signal the engine's group once (§5.2). Never waits and never raises, from any thread
        at any time (S0058 verifier F1). A retire meant for an idle engine that finds a call in flight ends that
        call's engine as our end, like a Cancel (no stop; the call fails `cancelled`); past the commit point only
        Quit anyway ends it (`_mark_ended`)."""
        with self._signals:
            self._mark_ended(reason)
            self._needs_settle = True
        self._settle_if_idle()

    def close(self) -> None:
        """Record `close` and signal the engine's group once, without waiting for a call; then wait for the drain of
        every engine that is ending (BL-0194) and for the close's own step, which a call in flight runs on its thread
        once it sees our end (`engine.closed` written; BL-0176), together for at most `close_wait` (§9.3 step 4). A
        close deferred past a job's commit point waits for neither while that engine runs: the job finishes and settles
        the close; once that engine has exited by itself, its drain and the close step are waited for as for any other
        (`_ending`'s rule). Never call it from a call's own `on_event`: that call settles the close only after `close()`
        returns, so it would wait the whole bound (a nested call is refused for the same reason, `_call`)."""
        with self._signals:
            current = self._run
            deferred = (  # as `_mark_ended` (past the commit point, not ended by us) and `_ending` (still running)
                current is not None
                and current.past_commit
                and current.reason is None
                and not (current.group.exited.is_set() or current.group.leader_exited())
            )
            self._closing = True
            self._mark_ended("close")
            self._needs_settle = True
            filler = self._filler
            ending = self._ending()
        if filler is not None:
            filler.stop()
        self._settle_if_idle()
        with self._signals:
            self._signals.wait_for(
                lambda: all(run.drained.is_set() for run in ending) and (deferred or self._closed_logged),
                timeout=self._close_wait,
            )

    def _ending(self) -> list[_Running]:
        """Under `_signals`: the engines whose drain a close waits for: the previous one, and the running one if we
        ended it or it has exited. Not one running a job past its commit point that the close left alone (§4)."""
        runs = [self._previous] if self._previous is not None else []
        run = self._run
        if run is not None and (run.reason is not None or run.group.exited.is_set() or run.group.leader_exited()):
            runs.append(run)
        return [run for run in runs if not run.drained.is_set()]

    # -- diagnostics ------------------------------------------------------------------------------------------

    def fresh_state(self) -> SupervisionState:
        """The table's state made current, for the status the user is shown (`/health`; BL-0094, failure-modes E1, E4):
        with no call in flight, an engine that died since the last request is fed in as the stop it is (`Exited`, with
        its exit), an end or close of ours not yet settled is settled, and an `Unavailable` engine whose window has
        let a stop go is looked at (`Look`), as the next call would do first; nothing is started. A call in flight
        holds the call lock: then the published state is returned at once (`Busy`, or a passing state), never
        waiting for it; that call observes any end itself. **Never `Ready` for a dead engine** (S0177 verifier F1):
        when the lock is held (another look, a call between its settle and its request) and the published state is
        `Ready`, the answer is what the table would make of that engine's exit if it has exited (`_projected`), and
        nothing is fed or carried out: the holder, or the next look, settles it."""
        if self._lock.acquire(blocking=False):
            try:
                if not self._in_call:
                    with self._signals:
                        self._needs_settle = False
                    self._settle()
                    if isinstance(self._state, Unavailable):
                        self._feed(Look(self._monotonic()))
            finally:
                self._lock.release()
            self._settle_if_idle()  # an end or close that came while this look held the lock (R1-F4)
        return self._projected()

    def _projected(self) -> SupervisionState:
        """The published state, or, when it is `Ready` and that engine has exited, the state the table's `Exited` would
        give (pure: `transition` alone; no effect carried out, nothing published). Asks the OS without waiting."""
        state, run = self._state, self._run
        if not isinstance(state, Ready) or run is None or run.proc.pid != state.pid:
            return state
        if not (run.group.exited.is_set() or run.group.leader_exited()):
            return state
        exited = Exited("the engine exited between requests", self._monotonic(), run.group.exit_status())
        return transition(self._policy, state, exited).state

    @property
    def state(self) -> SupervisionState:
        """The supervision table's current state (S0040), as last published; `fresh_state` makes it current first
        (BL-0094: what `/health` reports). A read never
        waits for the call lock: each transition publishes its new state as one reference, so a reader sees the last
        published state, a passing one (`Busy`, `Starting`, `Handshaking`, `Restarting`) included. `Ready` and `Busy`
        carry the pid and the handshake's facts, so one read of `state` is a consistent view (S0040 verifier F1)."""
        return self._state

    @property
    def pid(self) -> int | None:
        """The running engine's process id, if one is running (a read that never waits, like `state`)."""
        run = self._run
        return run.proc.pid if run is not None else None

    @property
    def serial(self) -> int | None:
        """The running engine's spawn number in this client (its `EngineEnd` carries the same), if one is running."""
        run = self._run
        return run.serial if run is not None else None

    @property
    def info(self) -> EngineInfo | None:
        state = self._state
        return state.info if isinstance(state, (Ready, Busy)) else None

    def stderr_tail(self) -> str:
        """The last lines the engine wrote to stderr: of the running engine, else of the last one that stopped (S0035
        independent verifier F4). A line is here once the engine's stderr thread has read it, which may be after the
        call that saw that engine end has answered (BL-0482); a reader waits for the line, not for the call."""
        run = self._run
        return "\n".join(list(run.stderr if run is not None else self._last_stderr))

    def reset(self) -> None:
        """Forget past stops and an incompatible verdict, so the next request starts the engine at once."""
        with self._call():
            self._drive(Reset())

    # -- our ends ---------------------------------------------------------------------------------------------

    def _mark_ended(self, reason: _Ours) -> None:
        """Under `_signals`: record the reason on the running engine and signal its group once; a call in flight
        that has no engine to signal (a start, a backoff) sees `_pending` and ends there. **Past the commit point**
        (`proceed` sent for the call in flight) only Quit anyway ends the engine (§4: "a writing job past its commit
        point: nothing: the job finishes"; INV-01): a Cancel or a close changes nothing, and the close is settled
        when the job has finished."""
        run = self._run
        if reason != "quit_anyway" and run is not None and run.past_commit:
            return
        if run is not None and run.reason is None and not (run.group.exited.is_set() or run.group.leader_exited()):
            run.reason = reason  # an engine that already ended by itself keeps that truth: it is no end of ours
            run.group.signal()
        if self._in_call and self._pending is None:
            self._pending = reason
        self._signals.notify_all()

    def _settle_if_idle(self) -> None:
        """With no call in flight, feed our end of the idle engine (and a close) to the table at once, so `state` is
        current. `end` and `close` set `_needs_settle` before they try the call lock; whoever holds the lock then
        runs this again after releasing it, so a request to settle is never lost between the two (S0057 verifier
        R1-F4). A call in flight settles at its own end."""
        while True:
            with self._signals:
                if not self._needs_settle:
                    return
            if not self._lock.acquire(blocking=False):
                return  # its holder settles once it has released the lock
            try:
                if self._in_call:
                    return  # the call in flight (this thread's, from its on_event) settles at its end
                with self._signals:
                    self._needs_settle = False
                self._settle()
            finally:
                self._lock.release()

    def _settle(self) -> None:
        """At rest: an engine we ended, or one that died by itself, is fed to the table; then a pending close."""
        run = self._run
        if run is not None and isinstance(self._state, Ready):
            if run.reason is not None:
                self._drive(self._ours(run.reason, run, at_rest=True))
            elif run.group.exited.is_set() or run.group.leader_exited():  # it died since the last request: a stop
                exited = Exited("the engine exited between requests", self._monotonic(), run.group.exit_status())
                self._drive(exited)
        if self._closing and not isinstance(self._state, Closed):
            with self._signals:
                run = self._run
                if run is not None and run.reason is None and not run.group.exited.is_set():
                    run.reason = "close"  # a close deferred past a commit point is still ours (R2-F1)
            self._drive(Close())

    def _ours(self, reason: _Ours, run: _Running | None = None, *, at_rest: bool = False) -> SupervisionEvent:
        """Our end as the table's event: a retire is `Retired` at rest (an idle engine); a call it ends observes it
        as our end of that call, `Cancelled` (S0058 verifier F1: the table has no `Retired` in a passing state)."""
        if reason == "close":
            return Close()
        if reason == "retire" and at_rest:
            return Retired()
        past = run is not None and run.past_commit
        return Cancelled("cancel" if reason == "retire" else reason, self._monotonic(), past_commit=past)

    def _wait_unless_ended(self, seconds: float) -> None:
        """The real backoff pause: it ends early when the waiting call is ended (`end`, `close`)."""
        with self._signals:
            self._signals.wait_for(lambda: self._pending is not None, timeout=seconds)

    # -- the shell around the table ---------------------------------------------------------------------------

    @contextlib.contextmanager
    def _call(self) -> Generator[None]:
        """A public call: it holds the lock, and an exception that leaves the table in a passing state (a start, a
        backoff or a request under way) is fed in as `Interrupted` before it goes on, so the next call finds the table
        at rest, wherever the exception landed (a signal's included). For a request that is out, the table stops the
        engine: its reply may still come and would be handed to the next request (S0035 verifier F4c)."""
        try:
            with self._lock:
                if self._in_call:
                    msg = "an engine call from inside a call's on_event"
                    raise RuntimeError(msg)
                with self._signals:
                    self._in_call = True
                    self._pending = None
                try:
                    self._settle()
                    yield
                except BaseException as e:
                    if not isinstance(self._state, RESTING):
                        self._feed(Interrupted(f"the client failed: {type(e).__name__}", self._monotonic()))
                    raise
                finally:
                    with self._signals:
                        self._in_call = False
                        self._pending = None
                        if self._run is not None:
                            self._run.past_commit = False  # the commit point is the request's; it ends with the call
                    self._settle()
        finally:
            self._settle_if_idle()  # an end or close that came while this call held the lock (R1-F4)

    def _drive(self, event: SupervisionEvent) -> EngineFailure | None:
        """Feed `event`, then carry out each follow-up (spawn, handshake, pause) and feed its outcome, until the table
        rests or fails the caller."""
        follow = self._feed(event)
        while not isinstance(follow, EngineFailure) and follow is not None:
            follow = self._feed(self._perform(follow))
        return follow

    def _feed(self, event: SupervisionEvent) -> EngineFailure | Spawn | Handshake | Pause | None:
        """One transition: its effects carried out in order; returns the caller's failure or the follow-up."""
        step = transition(self._policy, self._state, event)
        self._state = step.state  # published as one reference: `state` reads it without the lock
        out: EngineFailure | Spawn | Handshake | Pause | None = None
        for effect in step.effects:
            out = self._effect(effect) or out
        if isinstance(step.state, Closed) and not self._closed_logged:
            with self._signals:  # `close()` waits for this, whichever thread ran the step (BL-0176)
                self._closed_logged = True
                self._signals.notify_all()
        return out

    def _effect(self, effect: Effect) -> EngineFailure | Spawn | Handshake | Pause | None:
        match effect:
            case End():
                self._end_run()
            case CloseInput():
                run = self._run
                if run is not None:
                    run.cause = "input_closed"  # its end at the end of this input is ours (R1-F3)
                    run.requests.put(None)  # the writer closes stdin: the engine finishes the request in hand
            case DiscardBytecode():
                if self._command.bytecode is not None:
                    self._command.bytecode.discard()
                self._filler = None  # the next spawn that may use it fills it again
            case Log(event=event, fields=fields):
                # The log is diagnostics: a failing sink loses this line, never the supervision (S0041). Interrupts
                # (`BaseException`) still go on, to the `_call` guard.
                with contextlib.suppress(Exception):
                    self._log(event, **fields)
            case Fail(failure=failure):
                return failure
            case Spawn() | Handshake() | Pause():
                return effect
        return None

    def _end_run(self) -> None:
        """The table's `End`: signal the engine's group once (unless already signalled or reaped) and let it go; its
        reaper drains and reaps it. The next spawn waits for that drain."""
        with self._signals:
            run, self._run = self._run, None
            if run is None:
                return
            if run.reason is None:
                if run.cause is None and not (run.group.exited.is_set() or run.group.leader_exited()):
                    run.cause = "stop"  # the table ends a live engine after a failure: our kill, not the OS's
                run.group.signal()
            self._previous = run
        run.requests.put(None)  # an idle writer ends; one inside a write ends when the write fails
        self._last_stderr = run.stderr

    def _perform(self, effect: Spawn | Handshake | Pause) -> SupervisionEvent:
        match effect:
            case Spawn(bytecode=bytecode):
                return self._spawn(bytecode)
            case Handshake():
                return self._handshake()
            case Pause(seconds=seconds):
                self._pause(seconds)
                with self._signals:
                    pending = self._pending
                return BackoffElapsed() if pending is None else self._ours(pending)

    def _ensure_running(self) -> tuple[_Running, EngineInfo] | EngineFailure:
        self._settle()
        failure = self._drive(Request(self._monotonic()))
        if failure is not None:
            return failure
        state, run = self._state, self._run
        if not isinstance(state, Ready) or run is None:  # pragma: no cover (the table rests in Ready or fails)
            msg = f"the supervision table rested in {type(state).__name__} without a failure"
            raise RuntimeError(msg)
        return run, state.info

    def _request(
        self,
        op: str,
        params: Mapping[str, object],
        validate: Callable[[Mapping[str, object]], object] | None,
        on_event: Callable[[EngineEvent], None] | None,
        *,
        spawn: bool = True,
        counted: bool = True,
    ) -> Accepted | EngineRefusal | EngineFailure:
        """One request through the table: `Send`, then the answer or its absence. `validate` checks a result's
        shape (a `Violation` stops the engine like any invalid reply). Without `spawn` the request goes only to a
        ready engine (S0058)."""
        line = self._encode(op, params)
        if isinstance(line, EngineFailure):
            return line
        ready = self._ensure_running() if spawn else self._ready_only()
        if isinstance(ready, EngineFailure):
            return ready
        run, _ = ready
        self._feed(Send(counted))
        out = self._exchange(run, line, on_event)  # an exception from here on is fed in as `Interrupted` (`_call`)
        if isinstance(out, Accepted) and validate is not None:
            checked = validate(out.result)
            if isinstance(checked, Violation):
                out = _Lost("protocol_violation", f"{checked.detail}; the engine was stopped")
        if isinstance(out, _Lost):
            event = self._lost(run, out)
            failure = self._feed(event)
            if isinstance(event, ViolatedPastCommit):  # `Finishing`: the input is closed; read to the end
                self._discard_until_end(run)
                failure = self._feed(self._observed_end(run) or Ended("the engine's output ended", self._monotonic()))
            if not isinstance(failure, EngineFailure):  # pragma: no cover (every end in Busy fails the caller)
                msg = "the supervision table ended a request without failing it"
                raise RuntimeError(msg)  # noqa: TRY004 (a broken table, not a wrong argument)
            return failure
        self._feed(Answered())
        return out

    def _ready_only(self) -> tuple[_Running, EngineInfo] | EngineFailure:
        """The running engine, if it is ready; else a failure, and nothing is started (S0058: the scheduler's call
        inside a job, whose engine is the one the queue's `Start` gave it, engine-jobs §5.1, §5.3). An engine that
        died since the last request was settled by `_call` already (a stop, as at any next request)."""
        state, run = self._state, self._run
        if isinstance(state, Ready) and run is not None:
            return run, state.info
        if isinstance(state, Closed):
            return EngineFailure("closed", "the client was closed")
        if isinstance(state, Incompatible):
            return state.failure
        if isinstance(state, Idle):
            return EngineFailure("cancelled", "the job's engine was ended by us; no other engine is started for it")
        returncode = state.returncode if isinstance(state, (Crashed, Unavailable)) else None  # S0177 verifier F3
        detail = "the job's engine is no longer running; no other engine is started for it"
        return EngineFailure("crashed", detail, returncode)

    def _observed_end(self, run: _Running) -> SupervisionEvent | None:
        """Our end of this engine, if we recorded one: it wins over what the output did (§5.2)."""
        return None if run.reason is None else self._ours(run.reason, run)

    def _lost(self, run: _Running, out: _Lost) -> SupervisionEvent:
        ours = self._observed_end(run)
        if ours is not None:
            return ours
        if out.kind == "crashed":
            returncode = self._exit_after_end(run)
            ours = self._observed_end(run)  # an end of ours that came during the grace wins (§5.2)
            return ours if ours is not None else Ended(out.detail, self._monotonic(), returncode)
        if self._gate_of(run) == "proceeded":  # §5.3: past the commit point, never signal; close the input, wait
            return ViolatedPastCommit(out.detail)
        return Violated(out.detail, self._monotonic())

    @staticmethod
    def _exit_after_end(run: _Running) -> int | None:
        """How an engine whose output ended by itself ended (BL-0094): its leader's exit, waited for at most
        `EXIT_GRACE` (only to read it; see there); None if it has not exited by then or the OS would not say."""
        deadline = time.monotonic() + EXIT_GRACE
        while True:
            seen = run.group.exited.is_set()  # first: once set, the drain's reading is final
            returncode = run.group.exit_status()
            if returncode is not None or seen or time.monotonic() >= deadline:
                return returncode
            run.group.exited.wait(EXIT_GRACE_STEP)

    @staticmethod
    def _discard_until_end(run: _Running) -> None:
        """Read and discard the engine's output until it ends (§5.3: discarding keeps the pipe from filling and
        blocking the engine)."""
        while run.replies.get() is not None:
            pass

    def _encode(self, op: str, params: Mapping[str, object]) -> tuple[int, str, bytes] | EngineFailure:
        """The next request line, made before anything is started or sent (S0035 independent verifier F7)."""
        self._next_id = next_request_id(self._next_id)
        try:
            line = encode_request(self._next_id, op, params)
        except (TypeError, ValueError, RecursionError) as e:
            msg = f"the request is not JSON data ({type(e).__name__}); nothing was sent"
            raise ValueError(msg) from e
        if len(line) - 1 > MAX_LINE_BYTES:
            return EngineFailure("too_large", f"the request is longer than {MAX_LINE_BYTES} bytes; nothing was sent")
        return self._next_id, op, line

    def _exchange(
        self, run: _Running, request: tuple[int, str, bytes], on_event: Callable[[EngineEvent], None] | None
    ) -> Accepted | EngineRefusal | _Lost:
        """Write the request and read its job messages and its answer: an observation only; the table decides."""
        out = self._exchange_any(run, request, on_event, handshake=False)
        if isinstance(out, _Foreign):  # pragma: no cover (read only for our own handshake)
            return _Lost("protocol_violation", out.what)
        return out

    def _exchange_any(
        self,
        run: _Running,
        request: tuple[int, str, bytes],
        on_event: Callable[[EngineEvent], None] | None,
        *,
        handshake: bool,
    ) -> Accepted | EngineRefusal | _Lost | _Foreign:
        """`_exchange`; for our own handshake (`handshake`), a reply in another protocol is `_Foreign`. The request is
        handed to the writer thread and the caller waits for the reply queue only, with no time limit (§5.4)."""
        rid, op, line = request
        with self._signals:
            run.in_flight, run.gate, run.committed = (rid, op), "none", False
        run.requests.put(line)
        try:
            while True:
                raw = run.replies.get()
                if raw is None:
                    return _Lost("crashed", "the engine's output ended")
                if not isinstance(raw, bytes):  # WriteFailed: the request never reached the engine
                    return _Lost("crashed", "the engine's input closed")
                message = decode_reply(raw, rid, op)
                if isinstance(message, Violation):
                    foreign = foreign_version(raw) if handshake else None
                    if foreign is not None:  # another protocol: incompatible, never retried (S0035 verifier F2)
                        return _Foreign(f"the engine speaks protocol {foreign}")
                    return _Lost("protocol_violation", f"{message.detail}; the engine was stopped")
                if isinstance(message, (Progress, GateReached, Committed)):
                    wrong = "a job message during the handshake" if handshake else self._out_of_order(run, message)
                    if wrong is not None:
                        return _Lost("protocol_violation", f"{wrong}; the engine was stopped")
                    if on_event is not None:
                        on_event(message)
                    continue
                if self._gate_of(run) == "pending":
                    return _Lost("protocol_violation", "a reply while the gate waited for proceed")
                decision = message.decision
                if decision is not None and on_event is not None:
                    on_event(decision)
                return message
        finally:
            with self._signals:
                run.in_flight = None

    def _gate_of(self, run: _Running) -> Literal["none", "pending", "proceeded"]:
        """Where the request in flight stands at its gate (`proceed()` moves it from another thread)."""
        with self._signals:
            return run.gate

    def _out_of_order(self, run: _Running, message: Progress | GateReached | Committed) -> str | None:
        """A job message's place (§4, §6.1): one gate; `committed` once, only after `proceed`."""
        with self._signals:
            if isinstance(message, GateReached):
                if run.gate != "none":
                    return "a second gate in one request"
                run.gate = "pending"
            elif isinstance(message, Committed):
                if run.gate != "proceeded" or run.committed:
                    return "committed before proceed" if run.gate != "proceeded" else "committed twice"
                run.committed = True
        return None

    def _spawn(self, use_bytecode: bool) -> SupervisionEvent:
        """Start the engine once the previous one is drained (§5.1), unless the waiting call was ended meanwhile."""
        command = self._command
        with self._signals:
            previous = self._previous
            self._signals.wait_for(lambda: self._pending is not None or previous is None or previous.drained.is_set())
            if self._pending is not None:
                return self._ours(self._pending)
            self._previous = None
            pycache = self._bytecode_for_spawn(use_bytecode)
            argv = command.spawn_argv(os.getpid(), pycache)
            env = dict(command.env) if command.env is not None else None
            try:
                proc = subprocess.Popen(  # noqa: S603 (argv from EngineCommand, built by the composition root)
                    argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    close_fds=True,
                    start_new_session=os.name == "posix",
                    creationflags=creation_flags(os.name),
                )
            except OSError as e:
                return SpawnFailed(f"the engine could not be started: {e}", self._monotonic())
            try:
                group = self._group_of(proc)
            except OSError as e:  # Windows: no job for it; it is alone and has started nothing yet (S0129)
                with contextlib.suppress(OSError):
                    proc.kill()
                proc.wait()
                for pipe in (proc.stdin, proc.stdout, proc.stderr):
                    if pipe is not None:
                        pipe.close()
                return SpawnFailed(f"the engine could not be put in its job: {e}", self._monotonic())
            self._serial += 1
            run = _Running(proc, self._serial, group)
            self._run = run  # at once, so an interrupted start ends it (the table's `End`)
        if self._on_engine_spawned is not None:
            # Before the engine's threads start, so before its reaper can report its end (S0058). A receiver that
            # raises must not take the start down; an interrupt still reaches the `_call` guard.
            with contextlib.suppress(Exception):
                self._on_engine_spawned(run.serial)
        if proc.stdin is None or proc.stdout is None or proc.stderr is None:  # pragma: no cover (pipes were requested)
            return SpawnFailed("the engine has no pipes", self._monotonic())
        if os.name == "posix":
            wake_read, run.wake = os.pipe()
            replies = threading.Thread(
                target=_pump_lines_until_reaped,
                args=(proc.stdout, run.replies, wake_read),
                name="engine-replies",
                daemon=True,
            )
        else:
            # Windows (S0129): pipes cannot be polled, so the replies end at the end of the output. Only the engine
            # holds its write end (its protocol copy is not inherited, `claim_stdio`), and the drain ends every member
            # of its job (none can leave it), so that end comes at the drain at the latest.
            replies = threading.Thread(
                target=_pump_lines, args=(proc.stdout, run.replies), name="engine-replies", daemon=True
            )
        threads = (
            threading.Thread(target=self._reap, args=(run,), name="engine-reaper", daemon=True),
            threading.Thread(
                target=_pump_requests, args=(proc.stdin, run.requests, run.replies), name="engine-requests", daemon=True
            ),
            replies,
            threading.Thread(
                target=_pump_stderr, args=(proc.stderr, run.stderr, self._on_stderr), name="engine-stderr", daemon=True
            ),
        )
        for thread in threads:
            thread.start()
            run.threads.append(thread)
        return Spawned(proc.pid, bytecode=pycache is not None)

    def _group_of(self, proc: subprocess.Popen[bytes]) -> EngineGroup:
        """The engine's group (§5.2): on POSIX its process group, which it leads (`start_new_session`); on Windows a
        Job Object made for it now, before its first line is sent, so every process it starts is in it
        (`app.platform.adapters.windows_job`; S0129). `OSError` if Windows refuses the job."""
        if sys.platform == "win32":
            from app.platform.adapters.windows_job import EngineJob  # Windows only

            return EngineGroup(EngineJob.around(proc).ops, proc.pid)
        return EngineGroup(self._ops, proc.pid)

    def _bytecode_for_spawn(self, allowed: bool) -> Path | None:
        """The bytecode directory to start with, if allowed and complete; else None, and a fill begins (once)."""
        bytecode = self._command.bytecode
        if not allowed or bytecode is None or sys.platform == "win32":  # none on Windows yet (S0129, BL-0288)
            return None
        if bytecode.ready():
            return bytecode.directory
        if self._filler is None and not self._closing:
            self._filler = _Filler(bytecode, self._command.env, self._ops, self._log)
            self._filler.start()
        return None

    def _reap(self, run: _Running) -> None:
        """The engine's reaper thread: drain its group, reap it, then report its end (§5.2)."""
        reaped = run.group.drain()
        run.proc.returncode = reaped.returncode  # reaped here: `Popen` must never wait for it again
        if run.wake is not None:
            # Reaped and drained: nothing more can come from the engine. The reply pump reads what it left and ends
            # the stream, so a child that left the group holding the output cannot hold the call (R1-F2).
            with contextlib.suppress(OSError):
                os.write(run.wake, b"x")
            with contextlib.suppress(OSError):
                os.close(run.wake)
        with self._signals:
            run.drained.set()
            self._signals.notify_all()
        if self._on_engine_ended is not None:
            end = EngineEnd(run.serial, run.proc.pid, run.reason or run.cause, reaped.returncode, reaped.max_rss_kib)
            with contextlib.suppress(Exception):  # the report's receiver must not take the reaper down
                self._on_engine_ended(end)

    def _handshake(self) -> SupervisionEvent:
        run = self._run
        if run is None:  # pragma: no cover (the table sends a handshake only right after a spawn)
            return HandshakeFailed("handshake: no engine process", self._monotonic())
        request = self._encode("handshake", {})
        if isinstance(request, EngineFailure):  # pragma: no cover (a handshake is a few bytes)
            return HandshakeFailed(f"handshake: {request.detail}", self._monotonic())
        out = self._exchange_any(run, request, None, handshake=True)
        ours = self._observed_end(run)
        if ours is not None and not isinstance(out, (Accepted, EngineRefusal)):
            return ours
        if isinstance(out, _Foreign):
            return HandshakeForeign(out.what)
        if isinstance(out, _Lost):
            return HandshakeFailed(f"handshake: {out.kind}: {out.detail}", self._monotonic())
        if isinstance(out, EngineRefusal):
            if out.key == "protocol.version_mismatch":
                return HandshakeForeign(out.message)
            return HandshakeFailed(f"the engine refused the handshake: {out.key}", self._monotonic())
        info = decode_info(out.result)
        if isinstance(info, Violation):
            return HandshakeFailed(f"handshake: {info.detail}; the engine was stopped", self._monotonic())
        return HandshakeOk(info)


__all__ = [
    "BYTECODE_COMPLETE",
    "ENGINE_FLAGS",
    "EngineBytecode",
    "EngineClient",
    "EngineCommand",
    "bootstrap_argv",
    "bytecode_build_dir",
    "creation_flags",
    "engine_env",
    "next_request_id",
    "packaged_engine_site",
    "venv_site",
]
