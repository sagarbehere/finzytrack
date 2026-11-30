#!/usr/bin/env python3
"""The acceptance-suite harness launcher (S0030; review:27 §1(d); INV-24, BL-0024).

One run per Playwright worker (`frontend/e2e/harness/`), started with the backend venv's Python:

    backend/.venv/bin/python scripts/acceptance/launcher.py [--tz America/Los_Angeles | --tz Asia/Kolkata] [--keep]
                                                            [--plant-unfinished-save] [--second-workspace]

It creates a fresh temp root, generates a fresh demo workspace into it (`backend/scripts/gen_demo.py`, anchored at
the frozen local date, with its workspace manifest, S0175), starts an OpenAI-compatible LLM stub and the main sidecar (`python -m app.main`) on
OS-assigned loopback ports with the sidecar's folders inside the root and its clock frozen, waits until the
sidecar's own ledger engine (from `engine/.venv`, S0038) has started and the sidecar serves `/health` with its
handshake's version (S0048) and `/api/boot` says the demo workspace booted READY (S0175), then prints one line,
`FT_HARNESS_READY {json}`, and waits. When its stdin closes (the worker finished or died) or it gets SIGTERM, it
stops the processes it started and removes the root (`--keep` leaves the root for debugging).

The checks remove whole classes of risk (EP-30) rather than modelling paths:
- Data dirs: no folder is taken from outside. Every folder given to the sidecar was made by this run with `mkdir`
  as a direct child of its own `mkdtemp` root, is not a symlink and still has the identity it was made with; the
  root is never created in, or around, the repo, the live data folder or the legacy worktree (resolved,
  case-insensitively: `copies.refuse_dir`).
- Who may call (S0194, BL-0115): the run makes a fresh shell token (`secrets.token_urlsafe(32)`, as the shell does)
  and gives it to the sidecar only, in its environment (`FT_SHELL_TOKEN`, named by `--shell-token-env`), never in
  argv; its probes send it, and the ready line hands it to the worker, whose pages get it as the shell's window does
  (`window.__FT_SHELL__`, `frontend/e2e/harness/fixtures.ts`).
- Ports: the run never picks a port. The sidecar gets `--port 0`; only the port in its own child's handshake is
  used, and the owner's port (8001), privileged ports and nonsense are refused.
- Processes: only the `Popen` handles this run created are ever signalled. The engine is the sidecar's child: the
  sidecar closes it when stopped (SIGTERM), and it also ends on its own when the sidecar is gone.
- Engine: a run whose sidecar reports `engine.start_failed`, exits, or reports no engine verdict in time is
  refused; the verdict is read from the sidecar's structured log, `<app-local-data>/logs/finzytrack.jsonl`
  (ARCHITECTURE.md §6A.1; S0039). Its text fields are redacted there, so a refusal names the failure's kind only.
- An unfinished save (`--plant-unfinished-save`, S0184): before the sidecar starts, the engine's own durable order
  (`engine/tests/plant_unfinished_save.py`, run with the engine venv's interpreter, `cwd` `engine/`) writes one line
  into the demo's `main.beancount` with its journal in this run's app folder and leaves the record `.open`, as a crash
  right before a save's close does; the boot's recover-all then undoes it before the open. Only into folders this run
  made.
- A second workspace (`--second-workspace`, S0196): the demo's files are copied into a second folder this run made,
  with its own manifest and lineage; the sidecar boots it once and is stopped cleanly (its open records it in the
  registry), then the run's sidecar boots the demo, so the registry holds both and the switcher lists both. Its folder
  is `<root>/second`; the ready line is unchanged. Both sidecars write the one app-folder log, so each start reads
  only the lines written after it began. Refused together with `--plant-unfinished-save`: the second boot's
  recover-all would finish the planted save before the run starts.
Exit status: 0 after a clean stop, 2 when refused or when a step failed.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import queue
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import FrameType
from typing import Any
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
ENGINE_VENV = REPO / "engine" / ".venv"
# The harness's hang detector for the engine's first start, far above it (an engine starts in well under a second;
# the client itself has no time limit since S0057, engine-jobs §5.4).
ENGINE_TIMEOUT_S = 60.0
LOG_FILE = Path("logs") / "finzytrack.jsonl"  # the sidecar's structured log, under its --app-local-data
sys.path.insert(0, str(REPO / "scripts" / "oracle"))

import copies  # noqa: E402  (the shared copy guards, stdlib only)

OWNER_PORT = 8001  # the owner's running app (scripts/oracle/launch_legacy.py OWNER_PORT; a test keeps them equal)
LOOPBACK = "127.0.0.1"
TOKEN_VAR = "FT_SHELL_TOKEN"  # noqa: S105 (a variable name; ARCHITECTURE.md §5)
TOKEN_HEADER = "X-FT-Token"  # noqa: S105 (a header name; app.api.callers.TOKEN_HEADER, a test keeps them equal)
READY = "FT_HARNESS_READY "
ROOT_PREFIX = "ft-acceptance-"
DIR_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
HANDSHAKE = re.compile(r"FT_READY (\{[^\n]*\})\n?")

# Frozen local wall times per zone: each is on a month boundary where the local date differs from the UTC date,
# so any "UTC today" shows (INV-07). West of UTC is the default for every run; Kolkata is the after-midnight case.
PROFILES: dict[str, tuple[int, int, int, int, int]] = {
    "America/Los_Angeles": (2026, 3, 31, 21, 30),  # UTC is already 2026-04-01 04:30
    "Asia/Kolkata": (2026, 4, 1, 0, 30),  # UTC is still 2026-03-31 19:00
}
DEFAULT_TZ = "America/Los_Angeles"
STUB_MODEL = "stub-model"


class Refused(Exception):
    """A check refused, or a step of the run failed; nothing further is started."""


def profile(tz: str) -> tuple[datetime, date]:
    """The frozen instant and its local date for *tz*; a zone with no profile (UTC included) is refused."""
    if tz not in PROFILES:
        raise Refused(f"no frozen-clock profile for time zone {tz!r}; use one of {sorted(PROFILES)}")
    at = datetime(*PROFILES[tz], tzinfo=ZoneInfo(tz))
    return at, at.date()


class TempRoot:
    """This run's own folder: made with `mkdtemp`, never in or around a forbidden folder."""

    def __init__(self, parent: Path | None = None) -> None:
        base = Path(parent) if parent is not None else Path(tempfile.gettempdir())
        problem = copies.refuse_dir(base)
        if problem:
            raise Refused(f"temp folder: {problem}")
        raw = tempfile.mkdtemp(prefix=ROOT_PREFIX, dir=base)
        path = Path(raw).resolve()
        problem = copies.refuse_dir(path)
        if problem:
            os.rmdir(raw)
            raise Refused(f"temp root: {problem}")
        self.path = path
        self._id = self._identity(path)
        self._made: dict[str, tuple[int, int]] = {}

    @staticmethod
    def _identity(p: Path) -> tuple[int, int]:
        st = os.lstat(p)
        return st.st_dev, st.st_ino

    def _check_root(self) -> None:
        try:
            st = os.lstat(self.path)
        except OSError as e:
            raise Refused(f"the temp root {self.path} is gone: {e}") from e
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != self._id:
            raise Refused(f"the temp root {self.path} was replaced")

    def make_dir(self, name: str) -> Path:
        """A fresh folder *name* directly inside the root; *name* is one plain lower-case word."""
        if not DIR_NAME.fullmatch(name):
            raise Refused(f"{name!r} is not a plain folder name")
        self._check_root()
        p = self.path / name
        try:
            os.mkdir(p, 0o700)
        except FileExistsError as e:
            raise Refused(f"{p} already exists; every folder the harness hands out is fresh") from e
        self._made[str(p)] = self._identity(p)
        return p

    def check_own(self, p: Path) -> Path:
        """*p* itself if this run made it with make_dir and it is unchanged; else Refused."""
        self._check_root()
        made = self._made.get(str(p))
        if made is None:
            raise Refused(f"{p} was not made by this harness run")
        try:
            st = os.lstat(p)
        except OSError as e:
            raise Refused(f"{p}: {e}") from e
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != made:
            raise Refused(f"{p} was replaced after the harness made it")
        # No path or containment check beyond this: only make_dir records a path (always `root / name`), and the
        # root was checked when created and still has its identity (EP-30; S0030 self-mutation showed such checks
        # could never fire).
        return p

    def remove(self) -> None:
        self._check_root()
        shutil.rmtree(self.path)


@dataclass(frozen=True)
class Dirs:
    home: Path
    app_local_data: Path
    app_cache: Path
    workspace: Path

    @classmethod
    def make(cls, root: TempRoot) -> Dirs:
        return cls(root.make_dir("home"), root.make_dir("app-local-data"), root.make_dir("app-cache"),
                   root.make_dir("workspace"))


def check_port(port: int) -> int:
    if type(port) is not int:
        raise Refused(f"{port!r} is not a port number")
    if port == OWNER_PORT:
        raise Refused(f"port {port} is the owner's running app; tests never use it (INV-24)")
    if not 1024 < port <= 65535:
        raise Refused(f"port {port} is not an unprivileged port")
    return port


def parse_handshake(line: str) -> tuple[int, str]:
    """(port, version) from the sidecar's `FT_READY {"port":…,"version":…}` line (ARCHITECTURE.md §5)."""
    m = HANDSHAKE.fullmatch(line)
    if m is None:
        raise Refused(f"not a handshake line: {line[:120]!r}")
    try:
        body = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        raise Refused(f"handshake is not JSON: {e}") from e
    if not isinstance(body, dict) or set(body) != {"port", "version"}:
        raise Refused(f"handshake must hold exactly port and version: {m.group(1)[:120]}")
    if not isinstance(body["version"], str) or not body["version"]:
        raise Refused("handshake version must be a non-empty string")
    return check_port(body["port"]), body["version"]


class Children:
    """The processes this run started. Only these handles are ever signalled."""

    def __init__(self) -> None:
        self._procs: list[subprocess.Popen[Any]] = []

    def spawn(self, argv: list[str], **kwargs: Any) -> subprocess.Popen[Any]:
        proc = subprocess.Popen(argv, **kwargs)  # noqa: S603 (argv built by this module)
        self._procs.append(proc)
        return proc

    def stop(self, proc: subprocess.Popen[Any], grace: float = 10.0) -> None:
        if not isinstance(proc, subprocess.Popen) or not any(p is proc for p in self._procs):
            raise Refused(f"{proc!r} was not started by this harness run; it is never signalled")
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=grace)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except (OSError, ValueError):
                    pass  # a pump thread may still hold it; the process is gone either way

    def stop_all(self) -> None:
        for proc in reversed(self._procs):
            self.stop(proc)


def backend_python() -> Path:
    return BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def require_backend_python() -> None:
    if not backend_python().is_file():
        raise Refused(f"{backend_python()} is missing; run `uv sync --locked` in backend/ first")
    engine = ENGINE_VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not engine.is_file():
        raise Refused(f"{engine} is missing; run `uv sync --locked` in engine/ first")


def log_file(dirs: Dirs) -> Path:
    return dirs.app_local_data / LOG_FILE


def engine_state(log_text: str) -> tuple[str, int | str] | None:
    """The sidecar's first engine verdict in its log: ("ready", pid) or ("failed", reason); None while
    there is none. Only whole lines count (the last one may still be being written)."""
    for line in log_text.splitlines(keepends=True):
        if not line.endswith("\n"):
            break
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("event") == "engine.start_failed":
            return "failed", f"{event.get('kind')}: {event.get('detail')}"
        if event.get("event") == "engine.ready":
            pid = event.get("pid")
            if type(pid) is int and pid > 0:
                return "ready", pid
            return None
    return None


def log_size(log: Path) -> int:
    """The log's size now (0 when there is none): taken before a sidecar starts, so its wait reads only its own lines."""
    try:
        return log.stat().st_size
    except FileNotFoundError:
        return 0


def read_log(log: Path, start: int) -> str:
    """The log's text from byte `start` on ("" while there is none)."""
    try:
        with log.open("rb") as f:
            f.seek(start)
            return f.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def wait_for_engine(log: Path, proc: subprocess.Popen[Any], timeout: float = ENGINE_TIMEOUT_S, start: int = 0) -> int:
    """The pid of the sidecar's engine once it reported ready; Refused when it failed, the sidecar exited, or no
    verdict came within *timeout*. `start`: the log's size before this sidecar started (`log_size`); only the lines
    after it are this sidecar's (S0196: the second workspace's boot wrote the same log first, round 1 V1)."""
    end = time.monotonic() + timeout
    tick = threading.Event()
    while True:
        state = engine_state(read_log(log, start))
        if state is not None:
            kind, value = state
            if kind == "ready" and isinstance(value, int):
                return value
            raise Refused(f"the sidecar's engine did not start: {value}")
        if proc.poll() is not None:
            raise Refused(f"the sidecar exited (code {proc.returncode}) before its engine started")
        if time.monotonic() >= end:
            raise Refused(f"the sidecar's engine gave no verdict within {timeout:.0f} s")
        tick.wait(0.05)


def backend_argv(root: TempRoot, dirs: Dirs, frozen: datetime, workspace: Path | None = None) -> list[str]:
    """The sidecar's command: port 0, and only folders this run made (ARCHITECTURE.md §5 args). `workspace`: the boot's
    target, the demo unless given (S0196: the second workspace's first boot)."""
    return [str(backend_python()), "-I", "-B", "-m", "app.main",
            "--app-local-data", str(root.check_own(dirs.app_local_data)),
            "--app-cache", str(root.check_own(dirs.app_cache)),
            "--workspace", str(root.check_own(dirs.workspace if workspace is None else workspace)),
            "--port", "0", "--frozen-clock", frozen.isoformat(), "--engine-venv", str(ENGINE_VENV),
            "--shell-token-env", TOKEN_VAR]


def new_token() -> str:
    """A fresh shell token for this run: 32 random bytes, base64url without padding (43 characters), as the shell's."""
    return secrets.token_urlsafe(32)


def sidecar_env(env: dict[str, str], token: str) -> dict[str, str]:
    """The sidecar's environment: the run's small one plus the token (S0194); no other child gets the token."""
    return {**env, TOKEN_VAR: token}


def child_env(root: TempRoot, dirs: Dirs, tz: str) -> dict[str, str]:
    """A small environment: nothing inherited but PATH, and HOME inside the root, so `~` never reaches the owner's."""
    env = {"PATH": os.environ.get("PATH", os.defpath), "TZ": tz, "HOME": str(root.check_own(dirs.home)),
           "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return env


def generate_demo(kids: Children, root: TempRoot, dirs: Dirs, today: date, env: dict[str, str]) -> None:
    """A fresh demo in the workspace folder. The generator writes into a staging folder (it renames its output into
    place); the files are then copied into the folder this run made, so the sidecar only ever sees that folder."""
    stage = root.make_dir("demo-build")
    out = stage / "out"
    proc = kids.spawn([str(backend_python()), "-I", "-B", str(BACKEND / "scripts/gen_demo.py"), "--size", "demo",
                       "--out", str(out), "--anchor", today.isoformat()],
                      cwd=BACKEND, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                      stderr=subprocess.PIPE, text=True)
    try:
        _, err = proc.communicate(timeout=120)
    except subprocess.TimeoutExpired as e:
        kids.stop(proc)
        raise Refused("the demo generator did not finish in 120 s") from e
    if proc.returncode != 0:
        raise Refused(f"the demo generator failed ({proc.returncode}): {err.strip()[:500]}")
    workspace = root.check_own(dirs.workspace)
    for src in sorted(out.rglob("*")):
        st = os.lstat(src)
        dest = workspace / src.relative_to(out)
        if stat.S_ISDIR(st.st_mode):
            dest.mkdir()
        elif stat.S_ISREG(st.st_mode):
            shutil.copyfile(src, dest)
        else:
            raise Refused(f"the demo output holds {src.relative_to(out)}, which is not a plain file or folder")
    shutil.rmtree(stage)


def copy_workspace(root: TempRoot, source: Path, dest: Path) -> None:
    """S0196: the demo's files copied into another folder this run made (plain files and folders only), before either
    has its manifest, so the second workspace holds the same ledger under its own lineage."""
    src, out = root.check_own(source), root.check_own(dest)
    for item in sorted(src.rglob("*")):
        st = os.lstat(item)
        target = out / item.relative_to(src)
        if stat.S_ISDIR(st.st_mode):
            target.mkdir()
        elif stat.S_ISREG(st.st_mode):
            shutil.copyfile(item, target)
        else:
            raise Refused(f"the demo holds {item.relative_to(src)}, which is not a plain file or folder")


def boot_once(kids: Children, root: TempRoot, dirs: Dirs, frozen: datetime, env: dict[str, str],
              workspace: Path) -> None:
    """S0196: the sidecar boots `workspace` once (its open records it in the registry), then stops cleanly, so the
    run's own sidecar starts with two registered workspaces: the switcher lists both and a switch can open the other.
    The same checks as the run's own start (handshake, engine verdict, health, a READY boot); the token is used only
    for this start."""
    token = new_token()
    start = log_size(log_file(dirs))
    with (root.path / "second-boot.log").open("wb") as log:
        proc = kids.spawn(backend_argv(root, dirs, frozen, workspace), cwd=root.path, env=sidecar_env(env, token),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, text=True)
    port, version = read_handshake(proc, timeout=30)
    wait_for_engine(log_file(dirs), proc, start=start)
    probe(port, version, token)
    probe_boot(port, token)
    kids.stop(proc)
    if proc.returncode != 0:
        raise Refused(f"the second workspace's boot did not stop cleanly ({proc.returncode})")


def write_manifest(root: TempRoot, dirs: Dirs, folder: Path | None = None) -> None:
    """The demo folder becomes a Finzytrack workspace (S0175): its manifest, `.finzytrack/workspace.json` in format 1
    (`app.workspaces.format.manifest`; the bytes `encode_manifest` writes), naming the demo's `main.beancount` and a new
    lineage id, so the run's sidecar boots it READY and the shell is active. Written once, into the folder this run
    made; the M3 demo (CAP-SETUP-DEMO) will make the same file through the `create` job. `folder`: another workspace
    folder this run made (S0196), the demo's unless given."""
    folder = root.check_own(dirs.workspace if folder is None else folder) / ".finzytrack"
    folder.mkdir()
    wire = {"format": 1, "min_reader": 1, "lineage_id": str(uuid.uuid4()), "ledger": {"root": "main.beancount"}}
    (folder / "workspace.json").write_text(json.dumps(wire, indent=2) + "\n", encoding="utf-8")


def read_handshake(proc: subprocess.Popen[str], timeout: float) -> tuple[int, str]:
    """The handshake from *proc*'s first stdout line; later output is drained so the child never blocks."""
    lines: queue.Queue[str] = queue.Queue()

    def pump() -> None:
        assert proc.stdout is not None
        first = True
        for line in proc.stdout:
            if first:
                lines.put(line)
                first = False
        if first:
            lines.put("")

    threading.Thread(target=pump, daemon=True).start()
    try:
        line = lines.get(timeout=timeout)
    except queue.Empty as e:
        raise Refused(f"no handshake from the sidecar within {timeout:.0f} s") from e
    if not line:
        raise Refused(f"the sidecar exited before its handshake (code {proc.wait()})")
    port = parse_handshake(line)
    if proc.poll() is not None:
        raise Refused("the sidecar exited right after its handshake")
    return port


META_FIELDS = frozenset({"request_id", "workspace_id", "ledger_version", "config_version"})


def _is_success_envelope(body: object) -> bool:
    """`{data, meta}` and nothing else, `meta` with its four fields: a non-empty `request_id`, the others text or
    null (ARCHITECTURE.md §4.1; `app.api.envelope`)."""
    if not isinstance(body, dict) or set(body) != {"data", "meta"}:
        return False
    meta = body["meta"]
    if not isinstance(meta, dict) or set(meta) != META_FIELDS:
        return False
    if not isinstance(meta["request_id"], str) or not meta["request_id"]:
        return False
    return all(meta[f] is None or isinstance(meta[f], str) for f in META_FIELDS - {"request_id"})


def probe(port: int, version: str, token: str) -> None:
    """The sidecar serves the API (S0048, BL-0105): `GET /health` answers 200 in the success envelope, `ok`, with the
    version its handshake gave. Anything else refuses the run."""
    conn = http.client.HTTPConnection(LOOPBACK, check_port(port), timeout=10)
    try:
        conn.request("GET", "/health", headers={TOKEN_HEADER: token})
        response = conn.getresponse()
        status, raw = response.status, response.read()
    except OSError as e:
        raise Refused(f"nothing answers on {LOOPBACK}:{port}: {e}") from e
    finally:
        conn.close()
    if status != 200:
        raise Refused(f"the sidecar's /health answered {status}, not 200")
    try:
        body = json.loads(raw)
    except ValueError as e:
        raise Refused("the sidecar's /health did not answer JSON") from e
    if not _is_success_envelope(body):
        raise Refused(f"the sidecar's /health answered {str(body)[:120]}, not the success envelope")
    data = body["data"]
    engine = data.get("engine") if isinstance(data, dict) else None
    # S0177 (BL-0094): `/health` also carries the engine's live status; the run's readiness is `probe_boot`'s
    if (
        not isinstance(engine, dict)
        or set(data) != {"status", "version", "engine"}
        or (data["status"], data["version"]) != ("ok", version)
    ):
        raise Refused(f"the sidecar's /health answered {str(data)[:120]}, not ok with version {version}")


PLANTED_KEY = "00000000000000aa"
"""The registry key the planted save's journal records: no row holds it, so recover-all names its workspace by the
lineage id, which is the demo's (S0184)."""


def engine_python() -> Path:
    """The engine venv's interpreter (`engine_client.venv_python`'s rule, without importing the sidecar)."""
    return ENGINE_VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def plant_unfinished_save(root: TempRoot, dirs: Dirs, env: dict[str, str]) -> None:
    """S0184: a save cut off right before its close, in the demo's `main.beancount` (the module docstring)."""
    workspace = root.check_own(dirs.workspace)
    manifest = json.loads((workspace / ".finzytrack" / "workspace.json").read_text(encoding="utf-8"))
    proc = subprocess.run(  # noqa: S603 (fixed argv: the engine venv's interpreter and a module of the engine's tests)
        [str(engine_python()), "-m", "tests.plant_unfinished_save",
         "--app-local-data", str(root.check_own(dirs.app_local_data)),
         "--ledger", str(workspace / "main.beancount"), "--key", PLANTED_KEY, "--lineage", manifest["lineage_id"]],
        cwd=REPO / "engine", env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
        check=False)
    if proc.returncode != 0:
        raise Refused(f"planting the unfinished save failed ({proc.returncode}): {proc.stderr.strip()[-300:]}")


def probe_boot(port: int, token: str, timeout: float = ENGINE_TIMEOUT_S) -> None:
    """S0175: the run's sidecar boots the demo workspace READY. `GET /api/boot` is asked again while the boot's recovery
    runs (`RECOVERING`) or its open (S0184: the workspace `OPENING`), with a hang limit far above both; once it has
    ended it must be `APP_READY`, the workspace `READY` and no engine problem. Anything else refuses the run, naming
    what the boot said."""
    deadline = time.monotonic() + timeout
    while True:
        conn = http.client.HTTPConnection(LOOPBACK, check_port(port), timeout=10)
        try:
            conn.request("GET", "/api/boot", headers={TOKEN_HEADER: token})
            response = conn.getresponse()
            status, raw = response.status, response.read()
        except OSError as e:
            raise Refused(f"nothing answers /api/boot on {LOOPBACK}:{port}: {e}") from e
        finally:
            conn.close()
        if status != 200:
            raise Refused(f"the sidecar's /api/boot answered {status}, not 200")
        try:
            body = json.loads(raw)
        except ValueError as e:
            raise Refused("the sidecar's /api/boot did not answer JSON") from e
        if not _is_success_envelope(body):
            raise Refused(f"the sidecar's /api/boot answered {str(body)[:120]}, not the success envelope")
        data = body["data"]
        if not isinstance(data, dict):
            raise Refused(f"the sidecar's /api/boot answered {str(data)[:120]}, not the boot's state")
        app = data.get("app")
        phase = app.get("phase") if isinstance(app, dict) else None
        workspace = data.get("workspace")
        ws_phase = workspace.get("phase") if isinstance(workspace, dict) else None
        if phase != "RECOVERING" and ws_phase != "OPENING":
            break
        if time.monotonic() > deadline:
            raise Refused(f"the sidecar's boot was still recovering or opening after {timeout} s")
        time.sleep(0.1)
    if phase != "APP_READY" or ws_phase != "READY" or data.get("engine") is not None:
        raise Refused(f"the demo workspace did not boot READY: app {phase}, workspace {ws_phase}, "
                      f"engine {str(data.get('engine'))[:80]}")


# --- The LLM stub: OpenAI-compatible, scripted, loopback only (ARCHITECTURE.md §2.3 `Llm` test double). ---

def _valid_rules(body: object) -> list[dict[str, Any]] | None:
    if not isinstance(body, dict) or set(body) != {"rules"} or not isinstance(body["rules"], list):
        return None
    rules: list[dict[str, Any]] = body["rules"]
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("match"), str):
            return None
        kinds = set(rule) - {"match"}
        if kinds == {"reply"} and isinstance(rule["reply"], str):
            continue
        if kinds == {"tool_calls"} and isinstance(rule["tool_calls"], list) and rule["tool_calls"] \
                and all(isinstance(c, dict) for c in rule["tool_calls"]):
            continue
        return None
    return rules


def _last_user_text(messages: object) -> str:
    if not isinstance(messages, list):
        return ""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user":
            content = m.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


class _StubServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, created: int) -> None:
        super().__init__((LOOPBACK, 0), _StubHandler)
        self.created = created
        self.lock = threading.Lock()
        self.rules: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []
        self.unscripted: list[dict[str, Any]] = []


class _StubHandler(BaseHTTPRequestHandler):
    server: _StubServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (the base class's name)
        pass

    def _send(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status: int, message: str, kind: str) -> None:
        self._send(status, {"error": {"message": message, "type": kind}})

    def _body(self) -> object:
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"null")
        except json.JSONDecodeError:
            return None

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        s = self.server
        if self.path == "/v1/models":
            self._send(200, {"object": "list", "data": [{"id": STUB_MODEL, "object": "model", "created": s.created,
                                                         "owned_by": "finzytrack-harness"}]})
        elif self.path == "/__harness/calls":
            with s.lock:
                self._send(200, {"calls": list(s.calls), "unscripted": list(s.unscripted)})
        else:
            self._error(404, f"{self.path} is not served by the LLM stub", "not_found")

    def do_PUT(self) -> None:  # noqa: N802
        s = self.server
        if self.path != "/__harness/script":
            self._error(404, f"{self.path} is not served by the LLM stub", "not_found")
            return
        rules = _valid_rules(self._body())
        if rules is None:
            self._error(400, 'a script is {"rules": [{"match": str, "reply": str} | {"match": str, '
                             '"tool_calls": [ ... ]}]}', "harness_bad_script")
            return
        with s.lock:
            s.rules, s.calls, s.unscripted = rules, [], []
        self._send(200, {"rules": len(rules)})

    def do_POST(self) -> None:  # noqa: N802
        s = self.server
        if self.path != "/v1/chat/completions":
            self._error(404, f"{self.path} is not served by the LLM stub", "not_found")
            return
        body = self._body()
        req: dict[str, Any] = body if isinstance(body, dict) else {}
        text = _last_user_text(req.get("messages"))
        call = {"model": req.get("model"), "user": text}
        with s.lock:
            s.calls.append(call)
            rule = next((r for r in s.rules if r["match"] in text), None)
            if rule is None:
                s.unscripted.append(call)
        if req.get("stream"):
            self._error(400, "streaming replies are not scripted yet (BL-0072)", "harness_unsupported")
            return
        if rule is None:
            self._error(500, f"no scripted reply for {text[:200]!r}", "harness_unscripted")
            return
        if "tool_calls" in rule:
            message: dict[str, Any] = {"role": "assistant", "content": None, "tool_calls": rule["tool_calls"]}
            finish = "tool_calls"
        else:
            message, finish = {"role": "assistant", "content": rule["reply"]}, "stop"
        self._send(200, {"id": f"stub-{len(s.calls)}", "object": "chat.completion", "created": s.created,
                         "model": req.get("model") or STUB_MODEL,
                         "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                         "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})


class LlmStub:
    """An OpenAI-compatible chat server with scripted replies. A call with no matching rule fails (500) and is
    recorded, so a test that reaches the model unscripted fails loudly. Timestamps come from the frozen clock."""

    def __init__(self, frozen: datetime) -> None:
        self._server = _StubServer(int(frozen.timestamp()))
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def host(self) -> str:
        return str(self._server.server_address[0])

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        if self._thread.is_alive():
            self._server.shutdown()
            self._thread.join(timeout=10)
        self._server.server_close()


def _stop_on_signal(signum: int, frame: FrameType | None) -> None:
    raise SystemExit(0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tz", default=DEFAULT_TZ, help=f"one of {sorted(PROFILES)}")
    ap.add_argument("--keep", action="store_true", help="leave the temp root in place (debugging)")
    ap.add_argument("--plant-unfinished-save", action="store_true",
                    help="leave an interrupted save in the demo for the boot to undo (S0184)")
    ap.add_argument("--second-workspace", action="store_true",
                    help="register a second workspace, a copy of the demo, before the run's sidecar starts (S0196)")
    args = ap.parse_args(argv)
    if args.plant_unfinished_save and args.second_workspace:  # round 1, Q1
        print("harness: refused: --plant-unfinished-save and --second-workspace cannot be used together: the second "
              "workspace's boot finishes the planted save before the run starts", file=sys.stderr)
        return 2
    kids, stub, root = Children(), None, None
    for sig in (signal.SIGTERM, *([signal.SIGHUP] if hasattr(signal, "SIGHUP") else [])):
        signal.signal(sig, _stop_on_signal)
    try:
        frozen, today = profile(args.tz)
        require_backend_python()
        root = TempRoot()
        dirs = Dirs.make(root)
        env = child_env(root, dirs, args.tz)
        generate_demo(kids, root, dirs, today, env)
        second = root.make_dir("second") if args.second_workspace else None
        if second is not None:
            copy_workspace(root, dirs.workspace, second)
            write_manifest(root, dirs, second)
        write_manifest(root, dirs)
        if args.plant_unfinished_save:
            plant_unfinished_save(root, dirs, env)
        if second is not None:
            boot_once(kids, root, dirs, frozen, env, second)
        stub = LlmStub(frozen)
        stub.start()
        check_port(stub.port)
        token = new_token()
        start = log_size(log_file(dirs))  # after the second workspace's boot, whose lines are not this sidecar's
        with (root.path / "sidecar.log").open("wb") as log:
            proc = kids.spawn(backend_argv(root, dirs, frozen), cwd=root.path, env=sidecar_env(env, token),
                              stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=log, text=True)
        port, version = read_handshake(proc, timeout=30)
        wait_for_engine(log_file(dirs), proc, start=start)
        probe(port, version, token)
        probe_boot(port, token)
        print(READY + json.dumps({
            "backend": f"http://{LOOPBACK}:{port}", "llm": f"http://{LOOPBACK}:{stub.port}/v1",
            "root": str(root.path), "workspace": str(dirs.workspace), "tz": args.tz,
            "frozenAt": frozen.isoformat(), "today": today.isoformat(), "version": version, "token": token,
        }), flush=True)
        sys.stdin.read()  # until the worker closes our stdin, or dies
        return 0
    except Refused as e:
        print(f"harness: refused: {e}", file=sys.stderr)
        return 2
    finally:
        kids.stop_all()
        if stub is not None:
            stub.stop()
        if root is not None:
            if args.keep:
                print(f"harness: kept {root.path}", file=sys.stderr)
            else:
                root.remove()


if __name__ == "__main__":
    sys.exit(main())
