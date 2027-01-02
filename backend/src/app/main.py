"""The composition root and main sidecar entry (ARCHITECTURE.md §2.2 `main.py`, §5 the shell interface).

    python -m app.main --app-local-data DIR --app-cache DIR --shell-token-env NAME [--port N] [--workspace PATH]
                       [--frozen-clock ISO] [--engine-venv DIR] [--session-id ID] [--ui-origin ORIGIN]

It binds a free loopback port (`--port 0`), listening, and prints one handshake line,
`FT_READY {"port":…,"version":…}`, on stdout; a connection made right after it is queued until the server runs.
`--frozen-clock` (an instant with its UTC offset) is test-only: the acceptance harness freezes the backend's clock
through it (S0030; review:27 §1(d)), since the CLI is the one channel between a parent and the sidecar.
`--ui-origin` (S0253, BL-0411; shared-layer §2.4 item 4) is the window's origin, which `changes.apply`'s `link` is made
under: `http` or `https`, a loopback host (`127.0.0.1`, `localhost`, `[::1]`) and an optional port, nothing more
(`_ui_origin`), so a link handed to an agent never names another machine; without it the link is null. The dev
launcher passes it (`scripts/dev_launch.py`).

**Who may call** (S0194, BL-0115; ADR-0040 amendment of 2026-11-30): `--shell-token-env NAME` names the environment
variable that holds the shell's token. It is read first, before anything is written, and removed from this process's
environment (no child inherits it); a missing flag, an unset variable or a value that is not 32 to 128 characters of
`A-Z a-z 0-9 - _` exits with code 2 and `app.main: refused: <text>` on stderr, which never echoes the value. The API
then admits only requests that name `127.0.0.1:<port>` or `localhost:<port>` in their `Host` and carry the token
(`app.api.callers`). The token is never on the command line (another local user's process list shows it), never in a
URL and never logged.

**The boot** (S0173, L10-04; `app.boot.sequence` gives the whole order): the app folder, the log, the services that
need no setup decision, the scheduler's start with the boot's `recover_all`, then the boot's own thread, which waits
for that job, assesses the workspace `--workspace` names (else the registry's last opened one, S0184), read-only (a
missing one is `LEDGER_UNAVAILABLE`, never created, and never stops the start), and opens it when it may
(`app.boot.opening`: the open job, the record, "last opened"); `GET /api/boot` answers from the handshake on.
**The switch** (S0188; `app.boot.switching.Switcher`, behind `app.api.switch`'s routes): built here with the record,
the scheduler, the registry and the boot's opener, so a switch opens its target by the boot's own path.

The API (`app.api.create_app`, S0046) is served by uvicorn on that socket (S0048, BL-0105), with the container the
composition root builds (`UserContainer`, L1-07, S0204: the version, uuid7 ids, the open-workspace record as the
workspace gate (S0179), which resolves keys in the workspace registry read from the app folder at the start (S0182,
BL-0337), the open workspace's container, which serves the workspace routes (S0204), and the structured log). uvicorn's
own logging setup, access log, lifespan, proxy headers, websockets and server header are off: library records reach the
structured log, the composition root starts and stops the engine itself, and nothing proxies a loopback app. Its h11
protocol is `CappedH11` (S0299, BL-0449): at most `ServePolicy.max_waiting` connections whose request head has not
arrived are kept, the oldest closed first, so a local program without the token cannot hold the sidecar's descriptors.
Nor can it write to the log (S0308, BL-0514): the protocol writes its warnings about a peer's bytes at debug
(`PeerLog`), and a request whose body uvicorn refuses with its own 400 counts as disconnected, so the gate's answer is
dropped instead of raising.

Ledger work runs through the engine job scheduler (`app.platform.engine_jobs.scheduler.EngineJobs`, S0058;
engine-jobs §3-§5): one queue and one engine, spawned when a job needs one. Its start, before the bind, waits for the
engine lock on a thread of its own and queues the boot's `recover_all`, whose engine is the session's first (§5.1,
§5.5), so the engine still starts in parallel with the bind and the handshake; its outcome is the job's and an event,
never a crash, and the sidecar answers either way. The engine is the packaged one beside this interpreter
(`<prefix>/../engine/site-packages`, ADR-0056) unless `--engine-venv` (development and tests) names a virtual
environment that has it. Events go to the structured log,
`<app-local-data>/logs/finzytrack.jsonl` (`app.platform.observability`; ARCHITECTURE.md §6A), the engine's own
stderr lines among them, redacted; other libraries' records, warnings and uncaught exceptions too. Every line carries
the launch's `--session-id` (the shell's), or one made here. A log path that leads outside the app-local-data folder
or into the workspace is refused: the process exits with code 2 before the handshake.

**One Finzytrack per app folder** (S0176, BL-0100; ADR-0062 decision 3): right after the app folder is made, the
sidecar takes the app-instance lock there without waiting (`app.platform.adapters.instance_lock`) and holds it until
it exits; a second sidecar on the same folder exits with code 2 and `app.main: refused: Finzytrack is already
running.` on stderr, before its log, its handshake or anything else (it writes nothing). Any other failure of the lock
exits 2 with `msg:start.instance_lock`. A `--workspace` inside the app-local-data or app-cache folder, or containing
one of them, is refused at parse (S0173 F4, S0176 BL-0330).

**The app-local-data folder** (S0100, BL-0163 (a)) is made here if it is missing (never its parents) and its parent
synced at every start, before the log is opened in it (`app.platform.adapters.app_folder`): the save and recovery
write and sync only inside it. A failure exits with code 2 before the handshake, with `msg:start.app_folder` on
stderr. Its identity then (`AppFolder`, S0102, BL-0244) goes to the lock wait, every engine (`--app-folder-id`) and
the bytecode fill: none writes in a folder removed or replaced since.

**The quit** (S0189; engine-jobs §9.3): `POST /api/app/quiesce` and Quit anyway run over the scheduler while the
server still serves (`app.platform.engine_jobs.quit.Quit`, behind `app.api.quit`); the shell's stop signal comes after
them. **The stop** (failure-modes M7). SIGTERM and SIGINT (and SIGBREAK on Windows) have one handler for the process's
life, `StopRequest`, installed before the engine can start. It only records: the first signal ends the serve, which
waits for the requests in flight; a later one closes their connections, so the serve ends (`ApiServer`). It never
raises, so no signal at any line can cut the way from the server's end to `engine.close()`, which every path (a stop,
a server that fails, a refused bind) reaches through one `finally`. Work on a worker thread cannot be ended from
outside: the engine is closed, and the process exits once that work returns (the shell's Quit now, BL-0095).
uvicorn's own handlers are kept out (`ApiServer`): while it serves it would replace the process's handlers, then put
them back and raise each caught signal again.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import errno
import json
import os
import re
import secrets
import signal
import socket
import sys
from collections.abc import Callable, Generator, MutableMapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from importlib.metadata import version
from pathlib import Path
from types import FrameType
from typing import Final, Protocol, cast, override

import uvicorn
from fastapi import FastAPI
from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle
from uvicorn.server import ServerState
from uvicorn.server import logger as uvicorn_log

from app.accounts import check_edits, checks, reconcile
from app.accounts import operations as accounts
from app.agents import operations as agents
from app.ai import operations as ai_ops
from app.api import create_app
from app.api.callers import CALLER_KEY, Callers, valid_token
from app.boot.core import assess_app
from app.boot.listing import WorkspaceLister
from app.boot.opening import BootOpener, boot_target
from app.boot.sequence import Boot, current_workspace
from app.boot.switching import Switcher
from app.changes import operations as changes
from app.commodities import operations as commodities
from app.domain.text import UntrustedText
from app.importing import operations as importing
from app.importing import rule_operations as import_rules
from app.investments import layouts
from app.investments import operations as investments
from app.mcp import guide
from app.mcp.bridge import RUN_FILE as BRIDGE_RUN_FILE
from app.mcp.bridge import RUN_FORMAT, BridgeCommand
from app.metadata import operations as metadata
from app.mirror.apart import SqlChildren
from app.ops.registry import Registry
from app.platform.adapters.app_files import ReplaceFailedError, remove_app_file, replace_app_file
from app.platform.adapters.app_folder import AppFolder, AppFolderRefusal
from app.platform.adapters.app_folder import prepare as prepare_app_folder
from app.platform.adapters.clock import SystemClock
from app.platform.adapters.engine_client import (
    EngineClient,
    EngineCommand,
    bytecode_build_dir,
    packaged_engine_site,
    venv_python,
    venv_site,
)
from app.platform.adapters.engine_lock import engine_lock_path, wait_engine_lock
from app.platform.adapters.ids import Uuid7Ids
from app.platform.adapters.instance_lock import InstanceLock, take_instance_lock
from app.platform.adapters.llm_lazy import LazyLlm
from app.platform.adapters.secrets_file import SecretStore
from app.platform.adapters.trail_files import TrailFiles
from app.platform.agent_access import AgentSwitch
from app.platform.agent_keys import AgentKeys, May
from app.platform.ai_provider import AiProvider
from app.platform.change_limit import ChangesPerHour
from app.platform.clock import Clock, FrozenClock
from app.platform.engine import EngineEnd
from app.platform.engine_jobs.quit import Quit
from app.platform.engine_jobs.recovery import recover_all_work
from app.platform.engine_jobs.scheduler import EngineJobs
from app.platform.engine_supervision import RestartPolicy
from app.platform.ids import Ids
from app.platform.observability import (
    EventLog,
    EventSink,
    LogContext,
    LogRefusal,
    PeerLog,
    Roots,
    log_file,
    new_session_id,
    valid_session_id,
)
from app.platform.observability.events import ENGINE_STDERR, MCP_RUN_FILE_NOT_REMOVED, MCP_RUN_FILE_NOT_WRITTEN
from app.platform.plans import PlanStore
from app.query import operations as query
from app.recipes import operations as dashboards
from app.recipes import run_operation as dashboard_runs
from app.secrets import operations as secrets_ops
from app.status import operations as status
from app.transactions import draft_operations as drafts
from app.transactions import operations as transactions
from app.transactions import propose
from app.workspaces.access import Current
from app.workspaces.answers import StageAnswers
from app.workspaces.applies import ChangeMemory, WorkspaceApplies
from app.workspaces.containers import Checks, GenerationFloors, WorkspaceContainer, WorkspaceSlot
from app.workspaces.format.registry import REGISTRY_FILE
from app.workspaces.open_record import Refused
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.queues import SessionQueues
from app.workspaces.registry import WorkspaceRegistry
from app.workspaces.settling import TrailSettler
from app.workspaces.writes import WorkspacePreviews, WriteServices

LOOPBACK = "127.0.0.1"
DISTRIBUTION = "finzytrack-backend"


@dataclass(frozen=True, slots=True)
class Args:
    app_local_data: Path
    app_cache: Path
    port: int
    workspace: Path | None
    frozen_clock: datetime | None
    engine_venv: Path | None
    session_id: str | None
    shell_token_env: str | None = None  # the variable's name, never the token (S0194)
    ui_origin: str | None = None  # the window's origin, without its slash (S0253; `_ui_origin`)


@dataclass(frozen=True, slots=True)
class UserContainer:
    """The composition root's one container per user (L1-07, S0204; ARCHITECTURE.md §2.3, §2.5; INV-11): every
    long-lived service hangs off it, and it is the API's container (`app.api.ApiContainer`), one for every request on
    the desktop. The open workspace's container hangs off it too, through `slot` (`app.workspaces.containers`), which
    the open-workspace record keeps in step: at most one, released at the close (ADR-0063). It lives here, in the
    composition root, since it holds the boot's and the switch's shells (`app.boot`, a layer above `app.workspaces`)."""

    app_version: str
    ids: Ids
    log: EventSink
    clock: Clock
    engine: EngineClient  # `/health`'s live engine status (BL-0094)
    jobs: EngineJobs
    plans: PlanStore
    changes: ChangeMemory  # this session's applies in flight (S0238), held by the open's apply service too
    registry: WorkspaceRegistry
    workspaces: OpenWorkspace  # the open-workspace record, the API's workspace gate (S0179)
    floors: GenerationFloors  # the highest generation number seen per workspace this session (BL-0126)
    slot: WorkspaceSlot  # the open workspace's container (S0204)
    queues: SessionQueues  # the staged sessions' queue map, every open's (S0307 fix round 1, RT-2), given to the slot
    answers: StageAnswers  # the stages' answer book, every open's (S0307 fix round 1, F9), given to the slot
    boot: Boot
    switch: Switcher  # the switch's shell (S0188)
    quit: Quit  # the quit's actions over the scheduler (S0189)
    listing: WorkspaceLister  # the switcher's list (S0196)
    agent_switch: AgentSwitch  # "Allow AI agents": read at the start (S0232), turned by the window (S0248)
    agent_keys: AgentKeys  # the AI app keys: read at the start, changed by the window (S0323, BL-0518)
    change_limit: ChangesPerHour  # S1008 (K2): each AI app's changes in the last hour, held by every open's apply too
    secrets: SecretStore  # S1506 (EM0): the secrets, every open's scope through the slot; Forget's removal (WS9)
    ai: AiProvider  # S1508 (AI0a2): the AI provider's settings, key and headers; its `Llm` loads at the first call
    bridge: BridgeCommand  # how Claude Desktop starts the bridge for this install (S0248)
    sql_children: SqlChildren  # the processes a recipe's SQL is checked and run in (S2504 round 2, S2514)

    def agents_allowed(self) -> bool:
        """Whether the user allows outside agents now (S0232; the dispatcher's caller policy): in memory, no wait."""
        return self.agent_switch.allowed()

    def agent_key_may(self, key_id: str, /) -> May | None:
        """The level of the key when the AI app keys admit it now, else None (S1006, BL-0552; S1008: the level in
        force; the dispatcher's caller policy): in memory."""
        entry = self.agent_keys.in_force(key_id)
        return None if entry is None else entry.may

    def workspace(self, key: str, /) -> WorkspaceContainer | None:
        return self.slot.workspace(key)

    def ai_provider(self) -> AiProvider | None:
        """The app's AI provider (S1508; the `ai.provider.*` operations)."""
        return self.ai

    def current_workspace(self) -> Current:
        """The open workspace, an open under way during the boot's own open included (BL-0385, S0230)."""
        return current_workspace(self.boot, self.workspaces)


REGISTRY = Registry(
    status.OPERATIONS
    + query.OPERATIONS
    + accounts.OPERATIONS
    + commodities.OPERATIONS
    + transactions.OPERATIONS
    + drafts.OPERATIONS
    + propose.OPERATIONS
    + changes.OPERATIONS
    + importing.OPERATIONS
    + import_rules.OPERATIONS
    + secrets_ops.OPERATIONS
    + ai_ops.OPERATIONS
    + metadata.OPERATIONS
    + investments.OPERATIONS
    + layouts.OPERATIONS
    + reconcile.OPERATIONS
    + checks.OPERATIONS
    + check_edits.OPERATIONS
    + guide.OPERATIONS
    + agents.OPERATIONS
    + dashboards.OPERATIONS
    + dashboard_runs.OPERATIONS
)
"""Every operation the product serves (S0228; shared-layer §2.2): one explicit tuple of each slice's declarations,
checked once at import (`app.ops.registry`). A slice adds its `OPERATIONS` here."""


def _folder(text: str) -> Path:
    path = Path(text)
    if not path.is_dir():
        msg = f"{text} is not an existing folder"
        raise argparse.ArgumentTypeError(msg)
    return path


def _app_folder(text: str) -> Path:
    """The app's machine-local folder: absolute; made at start if it is missing (`app_folder.prepare`, S0100)."""
    path = Path(text)
    if not path.is_absolute():
        msg = f"{text} is not an absolute path"
        raise argparse.ArgumentTypeError(msg)
    return path


def _port(text: str) -> int:
    try:
        port = int(text)
    except ValueError:
        port = -1
    if not 0 <= port <= 65535:
        msg = f"{text!r} is not a port (0 to 65535; 0 lets the OS choose)"
        raise argparse.ArgumentTypeError(msg)
    return port


def _workspace(text: str) -> Path:
    """The workspace the boot is asked to open, taken as given and made absolute against the working folder, its `..`
    parts folded away as the user meant them (the engine's `identify` refuses them; S0184 round 1, RT-F7): it may be
    missing, which the boot reports (`LEDGER_UNAVAILABLE`, L10-13, S0173); nothing is created."""
    return Path(os.path.abspath(text))


def _within(path: Path, folder: Path) -> bool:
    """Whether `path` is `folder` or inside it, both resolved as far as they exist (links followed, nothing created).
    S0173 round 1 (F4): a workspace inside the app's own folders is refused before any effect, since the start writes
    there (the log folder, the mirror) and would create the folder the user named. S0176 (BL-0330; owner, 2026-11-29:
    "Refuse it (Recommended)"): so is a workspace that contains one of them (the home folder chosen as a workspace),
    since the app's logs, journals and mirror would then sit inside the workspace's folder tree. Limit (round 2,
    R2-F3): the paths are compared as spelled after `realpath`, so a spelling in another case on a case-insensitive
    drive (existing parts included, e.g. `appdata/ws` for `AppData`) and a second name of the same folder that is not
    a link (the firmlinks macOS keeps for the data volume) are not seen here. Since the boot opens its target (S0184),
    the boot's open checks the same both ways by the folders' identity (`path_key`) for every target, the registry's
    included (`app.platform.engine_jobs.opening`, `HoldsAppFolder`; round 1, RT-F6); this check stays as the early one,
    before the app folder is made."""
    real_path, real_folder = os.path.realpath(path), os.path.realpath(folder)
    try:
        return os.path.commonpath([real_path, real_folder]) == real_folder
    except ValueError:  # Windows: two drives
        return False


def _instant(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        at = None
    if at is None or at.utcoffset() is None:
        msg = f"{text!r} is not an ISO instant with a UTC offset"
        raise argparse.ArgumentTypeError(msg)
    return at


UI_ORIGIN: Final = re.compile(r"(https?)://(127\.0\.0\.1|localhost|\[::1\])(?::([1-9][0-9]{0,4}))?/?")


def _ui_origin(text: str) -> str:
    """The window's origin (S0253): exactly `http` or `https`, a loopback host, an optional port 1-65535 with no
    leading zero and an optional `/`; lower case; no user info, path, query or fragment. Kept without the slash."""
    m = UI_ORIGIN.fullmatch(text)
    if m is None or (m.group(3) is not None and int(m.group(3)) > 65535):
        msg = f"{text!r} is not the window's origin on this machine (http://127.0.0.1:<port>)"
        raise argparse.ArgumentTypeError(msg)
    return text.removesuffix("/")


def _session_id(text: str) -> str:
    if not valid_session_id(text):
        msg = f"{text!r} is not a session id (8 to 64 letters, digits or hyphens)"
        raise argparse.ArgumentTypeError(msg)
    return text


def parse_args(argv: list[str] | None) -> Args:
    parser = argparse.ArgumentParser(prog="app.main", description="Finzytrack main sidecar")
    parser.add_argument("--app-local-data", required=True, type=_app_folder)
    parser.add_argument("--app-cache", required=True, type=_folder)
    parser.add_argument("--port", type=_port, default=0)
    parser.add_argument("--workspace", type=_workspace)
    parser.add_argument("--frozen-clock", type=_instant, help="test only: freeze the clock at this instant")
    parser.add_argument(
        "--engine-venv", type=_folder, help="development and tests: run the engine from this virtual environment"
    )
    parser.add_argument("--session-id", type=_session_id, help="this launch's id, from the shell (made here if absent)")
    parser.add_argument(
        "--shell-token-env",
        metavar="NAME",
        help="the environment variable holding the shell's token (required to serve)",
    )
    parser.add_argument(
        "--ui-origin", type=_ui_origin, help="the window's origin, for the links to changes (http://127.0.0.1:<port>)"
    )
    ns = parser.parse_args(argv)
    if ns.workspace is not None:
        for flag, folder in (("--app-local-data", ns.app_local_data), ("--app-cache", ns.app_cache)):
            if _within(ns.workspace, folder):
                parser.error(f"--workspace {ns.workspace} is inside the app's own folder ({flag}); choose another one")
            if _within(folder, ns.workspace):
                parser.error(f"--workspace {ns.workspace} contains the app's own folder ({flag}); choose another one")
    return Args(
        ns.app_local_data,
        ns.app_cache,
        ns.port,
        ns.workspace,
        ns.frozen_clock,
        ns.engine_venv,
        ns.session_id,
        ns.shell_token_env,
        ns.ui_origin,
    )


def engine_command(args: Args, folder: AppFolder, app_version: str) -> EngineCommand:
    """The venv engine when one is named, else the packaged engine beside this interpreter (ADR-0056 layout); every
    engine holds the engine lock in this app-local-data folder (engine-jobs §5.1, S0053) and reads the bytecode of
    its build from `app_local_data/engine/bytecode/<build>/` (§5.1, S0057), and publishes the mirror only under the
    app cache folder it is started with (S0087). `folder` is the app folder as the start made it, with its identity
    (S0102, BL-0244): the engine and the fill write in it only while it is that object."""
    lock = engine_lock_path(folder.path)
    if args.engine_venv is not None:
        bytecode = bytecode_build_dir(
            folder.path, venv_python(args.engine_venv), venv_site(args.engine_venv), app_version
        )
        command = EngineCommand.for_venv(args.engine_venv, engine_lock=lock, bytecode_dir=bytecode, app_folder=folder)
    else:
        python, site = Path(sys.executable), packaged_engine_site(Path(sys.prefix))
        bytecode = bytecode_build_dir(folder.path, python, site, app_version)
        command = EngineCommand.for_packaged(python, site, engine_lock=lock, bytecode_dir=bytecode, app_folder=folder)
    return replace(command, app_cache=args.app_cache.resolve())  # the mirror's only place (S0087; BL-0212 V4)


def build_user_container(args: Args, folder: AppFolder, log: EventSink, app_version: str) -> UserContainer:
    """Build, never start: the scheduler starts in `main` (S0038, S0058)."""

    def engine_stderr(line: str) -> None:
        log(ENGINE_STDERR, line=UntrustedText(line))  # the engine's stderr can carry ledger text (BL-0088)

    restart = RestartPolicy()

    # The client reports each engine it spawns and each end to the scheduler (S0058); it spawns only inside the
    # scheduler's jobs, so `jobs` is bound before the first report.
    def spawned(serial: int) -> None:
        jobs.engine_spawned(serial)

    def ended(end: EngineEnd) -> None:
        jobs.engine_ended(end)

    engine = EngineClient(
        engine_command(args, folder, app_version),
        restart,
        on_stderr=engine_stderr,
        log=log,  # the client logs the engine's lifecycle
        on_engine_spawned=spawned,
        on_engine_ended=ended,
    )
    jobs = EngineJobs(
        engine,
        wait_engine_lock=lambda: wait_engine_lock(folder),
        restart=restart,
        log=log,
        recover_all=recover_all_work(args.app_local_data.resolve()),  # §8.1: the boot's recover-all, in an engine
    )
    clock = FrozenClock(args.frozen_clock) if args.frozen_clock else SystemClock()
    # The write contract's plans (S0117); the routes that use them come with the first mutator. The open-workspace
    # record tells them and the queue every open and close (ADR-0063 decision 1 step 3; S0179).
    plans = PlanStore(clock)
    # The registry, read once from the app folder (never written by the read; S0182): the gate resolves `{ws}` in it
    # (INV-28). One this app may not write (damaged, newer, unreadable) refuses every change and stops the boot in an
    # app phase of its own, with no workspace opened (`assess_app`; S0183, BL-0341).
    registry = WorkspaceRegistry.load(folder, clock=clock)
    app_problem = assess_app(registry.state(), str(folder.path / REGISTRY_FILE))
    # S0183's verifier (S0184): no open is recorded while the registry is refused, whatever asks for it
    # The scheduler's thread check runs before the record publishes anything (S0187 verifier F2, S0188)
    # The open workspace's container (S0204): the record tells the slot each open and close, as it tells the queue and
    # the plan store, so a workspace is served only while its container exists (ADR-0063)
    floors = GenerationFloors(registry)
    # S0205: each open's container runs the focus check through the queue (the operation `workspace.version`)
    checks = Checks(jobs, clock, args.app_local_data.resolve())
    # S0236: each open's container plans a propose through the write contract's preview (`app.workspaces.writes`)
    ids = Uuid7Ids()
    services = WriteServices(jobs, plans, clock, ids, args.session_id or new_session_id())
    previews = WorkspacePreviews(services, args.app_local_data.resolve(), args.app_cache.resolve())
    # S0238: each open's container applies a kept plan with its record in the activity trail (`app.workspaces.
    # applies`); no workspace carries a test-copy mark before M3 (`no_mark`): only promoted mutators save (S0281, S2001)
    changes = ChangeMemory()
    trail = TrailFiles(folder)
    agent_keys = AgentKeys.load(folder, clock)  # S0323: the only store of this app folder's keys
    # S1008 (K2): each AI app's changes per hour, counted by every open's apply against the key's limit in force
    change_limit = ChangesPerHour(agent_keys.in_force)
    applies = WorkspaceApplies(
        services,
        trail,
        changes,
        args.app_local_data.resolve(),
        args.app_cache.resolve(),
        ui_origin=args.ui_origin,
        limit=change_limit,
    )
    queues, answers = SessionQueues(), StageAnswers()  # S0307 fix round 1: one of each for every open (RT-2, F9)
    secret_store = SecretStore(folder)  # S1506 (EM0): the only store of this app folder's secrets
    slot = WorkspaceSlot(  # the engine publishes under it
        args.app_cache.resolve(),
        floors,
        checks,
        previews,
        applies,
        queues=queues,
        answers=answers,
        secrets=secret_store,
    )
    workspaces = OpenWorkspace(
        registry, (jobs, plans, slot), app_problem=app_problem is not None, guard=jobs.check_announcer
    )
    run = workspaces.begin_recovery()  # the boot's recover-all, numbered before the scheduler queues it (INV-32)
    if isinstance(run, Refused):  # pragma: no cover (a new record is shut and has run nothing)
        msg = f"the boot's recover-all was refused: {run.reason}"
        raise RuntimeError(msg)  # noqa: TRY004 (a broken invariant, not a wrong argument type)
    # The boot's target (S0184; ADR-0019, engine-jobs §9.2): `--workspace`, else the workspace opened last
    target, key = boot_target(args.workspace, registry)
    opener = BootOpener(
        jobs=jobs,
        registry=registry,
        record=workspaces,
        clock=clock,
        app_local_data=args.app_local_data.resolve(),
        app_cache=args.app_cache.resolve(),
        log=log,
        floors=floors,
        # S0259 (BL-0423): each open settles the changes a crash left `unknown`, after recover-all, from their journal
        settle=TrailSettler(trail, changes, clock, args.app_local_data.resolve()),
    )
    boot = Boot(
        target,
        probe=probe_workspace,
        log=log,
        on_recovered=partial(workspaces.finish_recovery, run),
        app=app_problem,
        key=key,
        rows=registry.rows(),
        opener=opener,
        window_ended=jobs.exclusive_ended,  # the boot's window is held until the boot ends (`main`: hold_window)
    )
    # The switch (S0188): its routes start it; it opens its target by the boot's open path (EP-23)
    switch = Switcher(
        jobs=jobs,
        record=workspaces,
        registry=registry,
        opener=opener,
        boot=boot,
        probe=probe_workspace,
        app_local_data=args.app_local_data.resolve(),
        log=log,
        app_problem=app_problem,
    )
    return UserContainer(
        app_version=app_version,
        ids=ids,
        log=log,
        clock=clock,
        engine=engine,
        jobs=jobs,
        plans=plans,
        changes=changes,
        registry=registry,
        workspaces=workspaces,
        floors=floors,
        slot=slot,
        queues=queues,
        answers=answers,
        boot=boot,
        switch=switch,
        quit=Quit(jobs),
        listing=WorkspaceLister(registry, workspaces, app_problem),
        agent_switch=AgentSwitch.load(folder, turned_off=plans.drop_agent_plans),  # S0317: off drops agents' plans
        agent_keys=agent_keys,
        change_limit=change_limit,
        secrets=secret_store,
        # S1508 (AI0a2): the provider; `LazyLlm` loads the AI libraries at the first AI call, never at start
        ai=AiProvider(folder, secret_store.app(), LazyLlm()),
        bridge=BridgeCommand(sys.executable, os.path.abspath(folder.path)),
        sql_children=SqlChildren(log=log),
    )


TOKEN_REFUSAL = "the shell token is missing or not valid (see --shell-token-env)"  # noqa: S105 (a message)


def take_shell_token(name: str | None, environ: MutableMapping[str, str]) -> str | None:
    """The shell's token from the variable `name`, removed from `environ` (no child inherits it); None when there is
    no name, no variable or no valid token (`app.api.callers.valid_token`)."""
    if name is None:
        return None
    token = environ.pop(name, None)
    return token if token is not None and valid_token(token) else None


# -- the MCP run file (S0232; shared-layer §4.2) ---------------------------------------------------------------------

RUN_FILE: Final = BRIDGE_RUN_FILE
"""How the MCP bridge finds the running app: `{"format": 1, "port", "token", "pid", "started_at"}` in the app folder,
mode 0600 (`replace_app_file`), written once the port is bound and before the handshake, removed at the stop. A run
that ended hard leaves it; the next start replaces it, and the bridge checks `pid` and how the file is kept (S0248,
`app.mcp.bridge.read_run`). The token in it is the
agent token, admitted only on `POST /mcp` (`app.api.callers`); it is never logged and never in argv (INV-23). Only
this process writes it (one Finzytrack per app folder, ADR-0062)."""


@dataclass(frozen=True, slots=True)
class RunFile:
    port: int
    token: str = field(repr=False)
    pid: int
    started_at: str

    def data(self) -> bytes:
        record = {
            "format": RUN_FORMAT,
            "port": self.port,
            "token": self.token,
            "pid": self.pid,
            "started_at": self.started_at,
        }
        return json.dumps(record).encode()


def new_agent_token() -> str:
    """32 random bytes in base64url (43 characters), as the shell's token (`app.api.callers.valid_token`)."""
    return secrets.token_urlsafe(32)


def write_run_file(folder: AppFolder, run: RunFile, log: EventSink) -> None:
    """The run file, replaced whole; a failure is logged by its errno only and the start goes on (the window works,
    agents cannot find this run)."""
    try:
        replace_app_file(folder, RUN_FILE, run.data())
    except ReplaceFailedError as e:
        log(MCP_RUN_FILE_NOT_WRITTEN, error=_errno_name(e.errno))


def remove_run_file(folder: AppFolder, log: EventSink) -> None:
    try:
        remove_app_file(folder, RUN_FILE)
    except OSError as e:
        log(MCP_RUN_FILE_NOT_REMOVED, error=_errno_name(e.errno))


def _errno_name(number: int | None) -> str:
    return errno.errorcode.get(number, "unknown") if number is not None else "unknown"


def handshake_line(port: int, ver: str) -> str:
    return "FT_READY " + json.dumps({"port": port, "version": ver}, separators=(",", ":"))


def open_log(args: Args, app_version: str) -> EventLog | LogRefusal:
    """The structured log, before anything logs. Its timestamps are real time, even under `--frozen-clock`."""
    path = log_file(args.app_local_data, args.workspace)
    if isinstance(path, LogRefusal):
        return path
    context = LogContext(session_id=args.session_id or new_session_id(), app_version=app_version)
    roots = Roots(args.app_local_data.resolve(), args.app_cache.resolve())
    try:
        return EventLog(path, context=context, clock=SystemClock(), roots=roots)
    except OSError:
        return LogRefusal("the log file cannot be opened")


def bind(port: int) -> socket.socket:
    """The loopback socket, bound and listening (`SO_REUSEADDR` on POSIX only, as the standard library decides: on
    Windows it would let another program take a port in use)."""
    return socket.create_server((LOOPBACK, port))


def bound_address(sock: socket.socket) -> tuple[str, int]:
    host, port = sock.getsockname()[:2]
    return str(host), int(port)


def stop_signals() -> tuple[signal.Signals, ...]:
    """The signals that stop the sidecar: the shell's quit and the harness's stop (SIGTERM), Ctrl-C (SIGINT) and, on
    Windows, Ctrl-Break: the ones uvicorn would handle itself."""
    if sys.platform == "win32":
        return (signal.SIGTERM, signal.SIGINT, signal.SIGBREAK)
    return (signal.SIGTERM, signal.SIGINT)


class Stoppable(Protocol):
    """The two flags of uvicorn's `Server` that end its serve: `should_exit` ends the loop and starts the graceful
    shutdown (it waits for requests in flight), `force_exit` ends that wait."""

    should_exit: bool
    force_exit: bool


class StopRequest:
    """The one handler of the stop signals for the process's life (failure-modes M7). It only records, and never
    raises: a signal handled at any line of the start or the stop cannot cut the way to `engine.close()` (S0038's
    handler raised `SystemExit`, so a signal at the line that switched it off skipped the close). The first request
    ends the serve, which waits for the requests in flight; any later one also closes their connections (`ApiServer`). A
    request made before the server exists is kept and applied when it is attached. Python runs signal handlers on
    the main thread only, between two of its steps, and `attach` runs there too, so the two never interleave inside
    a step."""

    def __init__(self) -> None:
        self._count = 0
        self._server: Stoppable | None = None

    @property
    def requested(self) -> bool:
        return self._count > 0

    def __call__(self, signum: int, frame: FrameType | None) -> None:
        self._count += 1
        self._apply()

    def attach(self, server: Stoppable) -> None:
        self._server = server
        self._apply()

    def _apply(self) -> None:
        server = self._server
        if server is None or self._count == 0:
            return
        server.should_exit = True
        if self._count > 1:
            # The quit's quiesce and Quit anyway come before the stop, through the API (`POST /api/app/quiesce`,
            # engine-jobs §9.3; S0189); a signal stays the stop itself (failure-modes M7, S7)
            server.force_exit = True


def install_stop_handler(stop: StopRequest) -> None:
    for signum in stop_signals():
        signal.signal(signum, stop)


class ApiServer(uvicorn.Server):
    """uvicorn's server, with three changes for the stop (failure-modes M7):

    - no signal handling of its own: the composition root's `StopRequest` keeps the signals. uvicorn's
      `capture_signals` would replace the handlers while it serves, then put the old ones back and raise each caught
      signal again (`tests/test_main.py` checks that the handlers stay the composition root's);
    - once `force_exit` is set (a second stop), the connections of the requests still in flight are closed.
      uvicorn's `force_exit` only stops its own waiting, and asyncio's `Server.wait_closed` then waits for every open
      connection, so a handler that never returned would hold the serve for ever, short of `engine.close()`. The check
      repeats every 0.1 s, uvicorn's own shutdown tick;
    - `stopping` is called as the shutdown starts, before it waits for the requests in flight: it ends the processes a
      recipe's SQL runs in (S2514 fix round 2), which such a request may wait for.

    And one for the cap on waiting connections (S0299): once serving, the listen queue is `LISTEN_QUEUE` again
    (`ServePolicy.accept_batch`)."""

    def __init__(self, config: uvicorn.Config, stopping: Callable[[], None] = lambda: None) -> None:
        super().__init__(config)
        self._stopping = stopping

    @override
    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None]:
        yield

    @override
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if sys.platform != "win32":
            for sock in sockets or ():
                sock.listen(LISTEN_QUEUE)  # the accept batch asyncio took from `backlog` stays as it is

    @override
    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self._stopping()
        ending = asyncio.ensure_future(super().shutdown(sockets=sockets))
        while not ending.done():
            if self.force_exit:
                self._end_requests_in_flight()
            await asyncio.wait({ending}, timeout=0.1)
        await ending  # its own exception, if any

    def _end_requests_in_flight(self) -> None:
        """Close every open connection: `wait_closed` waits for them, nothing else. A handler's task still running is
        cancelled with the loop's other tasks when `asyncio.run` ends; work it handed to a worker thread runs on, and
        the interpreter waits for that thread before the process exits (after `engine.close()`)."""
        # TODO(BL-0095): the shell's Quit now (engine-jobs §9.3) ends a sidecar whose exit such work holds.
        for connection in list(self.server_state.connections):
            connection.transport.close()


@dataclass(frozen=True, slots=True)
class ServePolicy:
    """How many connections the server keeps for callers whose request has not arrived (S0299, BL-0449; INV-10:
    desktop defaults, injected like `QueuePolicy`).

    - `max_waiting`: the waiting connections kept (`CappedH11`); one more closes the oldest. The window keeps at most
      about 6 connections open between its requests and the bridge one per request, so 64 is never reached without
      a stranger.
    - `accept_batch`: uvicorn's `backlog`, which asyncio uses as the most sockets it accepts at one readiness of the
      listening socket before their `connection_made` runs (`_accept_connection`; uvicorn's default, 2048, could take
      every descriptor in one step). asyncio also makes it the listen queue; `ApiServer` gives the queue back its
      `LISTEN_QUEUE` once serving (S0299 fix round 2: macOS resets a connect past a full queue, so 16 reset the
      bridge's up to 16 requests at once plus the window's whenever the loop was busy; queued connections hold no
      descriptor of ours). With 16, strangers hold at most the cap plus
      a few batches in transit (about 64 + 4 x 16 = 128), under the 256 open files macOS gives a GUI app; and a fresh
      connection has 64 / 16 = 4 loop passes for its head to arrive before 64 newer ones could make it the oldest,
      while the loop keeps up. Stated limit (ADR-0040 note of 2026-12-12): under a connect flood from a few local
      processes the cap does close fresh connections accepted but not read yet (and macOS resets fresh connects in its
      listen queue whatever the cap), so the window's requests and the agents' hellos can fail until the flood stops.
      POSIX only: on Windows the Proactor accepts one socket at a time, so `backlog` there is only the listen queue,
      which stays `LISTEN_QUEUE`."""

    max_waiting: int = 64
    accept_batch: int = 16

    def __post_init__(self) -> None:
        if self.max_waiting < 1 or self.accept_batch < 1:
            msg = f"max_waiting and accept_batch must be at least 1, not {self.max_waiting!r}, {self.accept_batch!r}"
            raise ValueError(msg)


LISTEN_QUEUE: Final = 2048
"""The listen queue: uvicorn's default `backlog`, which the OS caps at its own maximum (`kern.ipc.somaxconn`, 128, on
macOS; `net.core.somaxconn` on Linux). On POSIX `ApiServer.startup` sets it after asyncio set the queue to the accept
batch; on Windows it is the `backlog` itself (`ServePolicy.accept_batch`)."""


class Waiting:
    """The connections whose next request head has not fully arrived, in the order their waiting began, at most
    `limit`: one more closes the oldest (S0299). A connection enters once per wait (its accept, or its response on a
    kept-alive connection) and keeps its place whatever bytes it sends; it leaves when its head arrives or it closes.
    Closing the oldest, never refusing the newest: a holder of `limit` connections loses them to every newcomer
    instead of keeping every newcomer out. Nothing is logged (a stranger could fill the log; the caller gate's rule).
    Held by the server's config (`ServeConfig`), so it lives exactly as long as the server; it runs on the event loop
    only, so it takes no lock."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._order: dict[CappedH11, None] = {}  # insertion order is arrival order

    def __len__(self) -> int:
        return len(self._order)

    def enter(self, connection: CappedH11) -> None:
        if connection in self._order:
            return  # a byte received keeps its place
        self._order[connection] = None
        while len(self._order) > self._limit:
            oldest = next(iter(self._order))
            del self._order[oldest]
            oldest.transport.close()  # its `connection_lost` follows; uvicorn's books are kept by the transport

    def leave(self, connection: CappedH11) -> None:
        self._order.pop(connection, None)


class ServeConfig(uvicorn.Config):
    """uvicorn's config with the server's `Waiting` set and its protocols' `PeerLog`, which every connection's
    protocol reaches through it.

    The `PeerLog` (S0308, BL-0514) wraps `uvicorn.error`, the logger uvicorn's server and protocols write to. The h11
    protocol's warnings are all about the peer's bytes, never a fault of ours: a head that is not HTTP ("Invalid HTTP
    request received.") and a head asking for an upgrade ("Unsupported upgrade request." and the websocket-library
    line); through it they are written at debug. `uvicorn.error` itself is left as it is, so the server's own errors
    (its bind, its shutdown) log."""

    def __init__(self, app: FastAPI, policy: ServePolicy, **options: object) -> None:
        super().__init__(app, **options)  # pyright: ignore[reportArgumentType] (uvicorn's own keyword options)
        self.waiting = Waiting(policy.max_waiting)
        self.peer_log = PeerLog(uvicorn_log)  # S0308: one per server, outside logging's registry


class CappedH11(H11Protocol):
    """uvicorn's h11 protocol with the waiting cap (S0299, BL-0449; ADR-0040). uvicorn closes a connection that waits
    only after a response (its keep-alive timer), and any byte received disarms that timer; h11 has no timer of its
    own. So without this a connection that sends nothing, or a byte now and then, was kept for ever, and a local
    program without the token could hold every descriptor (macOS gives a GUI app 256), after which accept failed and
    the window's and the bridge's connections were reset. A connection is waiting while it is open and has no request
    in progress (`cycle` is None or its response is complete: uvicorn's own test for an idle connection in
    `shutdown`); the caller gate sees a request only once its head has arrived, so this is the one place that can
    bound the strangers. No clock: a slow client is never cut while fewer than `max_waiting` others wait.

    **A caller the gate admitted is never counted** (S0299 red team RT-1): once a response went to a request whose
    scope holds `CALLER_KEY` (the gate writes it for the window, an agent's call and, since S0299, an agent's proved
    hello), the kept-alive connection is that caller's: the bridge sends its hello and its call on one connection and
    never reconnects, so strangers arriving past the cap must not close it in between. uvicorn's keep-alive close (5 s)
    still ends it when idle. It is keyed on the admission, not on the gate closing every stranger's connection, so it
    stays right when token-less bundle files are answered (BL-0095, BL-0324): an idle kept-alive connection after such
    an answer stays counted. A token-less answer the client never reads is a request in progress, which the cap never
    counts (S0299 verifier round 2, R2-4): the bundle rows must bound those themselves. Stated limit: a token holder
    that keeps a connection open with a byte now and then is neither counted nor timed (uvicorn cancels its keep-alive
    timer on any byte; ADR-0040 "Not covered": a program running as the user)."""

    def __init__(
        self,
        config: uvicorn.Config,
        server_state: ServerState,
        app_state: dict[str, object],
        _loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        super().__init__(config, server_state, app_state, _loop)
        if not isinstance(config, ServeConfig):
            msg = "CappedH11 is served only through server_config"
            raise TypeError(msg)
        self._waiting = config.waiting
        self.logger = config.peer_log  # S0308: the peer's bad bytes are logged at debug; errors unchanged

    @override
    def send_400_response(self, msg: str) -> None:
        """uvicorn's answer to bytes h11 cannot parse, which closes the connection (S0308, BL-0514). A request whose
        head had arrived is in progress: its task (the caller gate's refusal, or a route) is already scheduled and
        would answer on a connection whose HTTP state has ended, which raised in the app and was logged as an error
        with its exception, a line a program without the token could write at will. So the request counts as gone
        from here, as uvicorn's `connection_lost` marks it a moment later: its answer is dropped, and a `receive`
        waiting for its body says `http.disconnect` once `connection_lost` wakes it (the close below brings it)."""
        cycle = cast("RequestResponseCycle | None", self.cycle)
        if cycle is not None and not cycle.response_complete:
            cycle.disconnected = True
        super().send_400_response(msg)

    def _track(self) -> None:
        cycle = cast("RequestResponseCycle | None", self.cycle)
        if self.transport.is_closing():
            self._waiting.leave(self)
        elif cycle is None:
            self._waiting.enter(self)  # accepted, no head yet
        elif not cycle.response_complete:
            self._waiting.leave(self)  # its head has arrived: a request is in progress
        elif cycle.scope.get(CALLER_KEY) is None:
            self._waiting.enter(self)  # answered without the gate admitting it: waits from its response
        else:
            self._waiting.leave(self)  # the gate admitted its caller: kept for it (S0299 RT-1)

    @override
    def connection_made(self, transport: asyncio.Transport) -> None:
        super().connection_made(transport)
        self._track()

    @override
    def handle_events(self) -> None:
        super().handle_events()
        self._track()

    @override
    def on_response_complete(self) -> None:
        super().on_response_complete()
        self._track()

    @override
    def connection_lost(self, exc: Exception | None) -> None:
        self._waiting.leave(self)
        super().connection_lost(exc)


def server_config(app: FastAPI, sock: socket.socket, policy: ServePolicy | None = None) -> ServeConfig:
    """uvicorn on our socket; what the sidecar does itself is off. No time limit on the graceful shutdown: it waits
    for requests in flight, and a second stop signal closes their connections (`ApiServer`; no fixed budget, PROCESS.md
    §6). The h11 protocol is `CappedH11`, with `policy`'s cap on waiting connections and its accept batch (S0299)."""
    policy = policy or ServePolicy()
    host, port = bound_address(sock)
    return ServeConfig(
        app,
        policy,
        host=host,
        port=port,
        loop="asyncio",
        http=CappedH11,
        ws="none",
        lifespan="off",
        interface="asgi3",
        log_config=None,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        backlog=LISTEN_QUEUE if sys.platform == "win32" else policy.accept_batch,
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    # S0236: one session id for the log and the saves' records (`WriteServices.session`, engine-jobs §6.5)
    args = replace(args, session_id=args.session_id or new_session_id())
    # S0194 (BL-0115): first, before anything is written: without the token every request would be refused
    token = take_shell_token(args.shell_token_env, os.environ)
    if token is None:
        # TODO(BL-0095): the shell shows this text in its start failure screen
        sys.stderr.write(f"app.main: refused: {TOKEN_REFUSAL}\n")
        return 2
    app_version = version(DISTRIBUTION)
    # S0100 (BL-0163 (a); owner, 2026-11-10: "Sidecar makes it once (Recommended)"): the app folder made if missing and
    # its parent synced, before anything is written in it; the save and recovery never write above it
    folder = prepare_app_folder(args.app_local_data)  # S0102: with its identity, which every writer of ours checks
    if isinstance(folder, AppFolderRefusal):
        # TODO(BL-0095): the shell shows this text in its start failure screen
        sys.stderr.write(f"app.main: refused: {folder.text}\n")
        return 2
    # S0176 (BL-0100, ADR-0062 decision 3): one Finzytrack per app folder; a second one stops here, having written
    # nothing (the folder above exists, and its parent's sync changes no byte). Never released: the process's end
    # lets go of it, so a sidecar whose exit is held by work on a worker thread still holds it ("still closing").
    instance = take_instance_lock(folder)
    if not isinstance(instance, InstanceLock):
        # TODO(BL-0095): the shell shows this text ("already running", or "still closing" when it found no window)
        sys.stderr.write(f"app.main: refused: {instance.text}\n")
        return 2
    log = open_log(args, app_version)
    if isinstance(log, LogRefusal):
        sys.stderr.write(f"app.main: refused: {log.reason}\n")
        return 2
    # Kept until the process ends: an exception that leaves `main` is logged by the log's hook, never printed. The
    # handler is closed by logging's own shutdown at exit; every line is already flushed.
    log.capture_process()
    stop = StopRequest()
    install_stop_handler(stop)  # before the engine can start, so every later stop reaches the close below
    user = build_user_container(args, folder, log, app_version)  # nothing reads the clock before the boot
    try:
        # never waits: the lock wait and the boot's recover-all run on their own threads (S0058); the boot's own
        # thread then assesses the workspace asked for, on the recovered files (S0173; app.boot.sequence)
        user.boot.start(user.jobs.start(hold_window=True))  # the boot ends its window (S0184)
        with bind(args.port) as sock:
            port = bound_address(sock)[1]
            agent_token = new_agent_token()  # S0232: the MCP bridge's, fresh at each start, separate from the shell's
            callers = Callers.loopback(port, token, agent_token)  # this port's two names and the two tokens
            config = server_config(create_app(lambda: user, callers=callers, ops=REGISTRY), sock)
            config.load()  # a configuration uvicorn refuses fails here, before the handshake
            server = ApiServer(config, stopping=user.sql_children.close)
            stop.attach(server)
            write_run_file(folder, RunFile(port, agent_token, os.getpid(), user.clock.now().isoformat()), log)
            try:
                sys.stdout.write(handshake_line(port, app_version) + "\n")
                sys.stdout.flush()
                server.run(sockets=[sock])
            finally:
                remove_run_file(folder, log)
    finally:
        # Signals the engine's group once without waiting for a call in flight, then waits for its drain and its logged
        # close at most the display delay (engine-jobs §5.5, §9.3 step 4; S0057, S0076, S0078). The quiesce of §9.3
        # runs before the stop, through the API (S0189): the shell signals once `GET /api/app/quiesce` says `DONE`.
        try:
            user.jobs.close()  # answers the waiting jobs; never waits for one
        finally:
            user.engine.close()  # logs engine.closed
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
