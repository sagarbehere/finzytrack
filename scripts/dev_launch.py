#!/usr/bin/env python3
"""Run Finzytrack v0.4 from this checkout on a workspace, with one command (S0216, BL-0380; shared-layer.md §8 row 1).

Start v0.4 on a workspace folder (a folder with `.finzytrack/workspace.json`):

    python3 scripts/dev_launch.py --workspace ~/Books-v04

Make that workspace first from your ledger (a copy; your ledger and its folder are only read, never changed):

    python3 scripts/dev_launch.py --from-ledger ~/path/to/main.beancount --workspace ~/Books-v04

The folder after --workspace must be new or empty for --from-ledger. The copy has its own history: later changes
to your original ledger do not reach it. After the copy, v0.4 starts on it; next time use the first command.

Your browser opens the app. Press Ctrl-C in this window to stop it (press it twice to stop at once).

Good to know:
- v0.4 writes only to the workspace (the copy), never to your original ledger. To see v0.4's changes as diffs you can
  review and undo, put the workspace folder under git (`git init` in it). Git is a good idea but your choice: the
  launcher never requires or checks it.
- The new workspace must be outside your ledger's folder (that folder is only read).
- The launcher refuses only the owner's live data folder (INV-24): a workspace, a new copy or `--app-dir` there,
  inside it or around it.
- v0.4's own state (the list of workspaces, caches, logs) is kept in `--app-dir` (default `~/.finzytrack-dev`), never
  in v0.3's folders. Only one v0.4 may run on one `--app-dir`.
- It never stops, starts or calls the old Finzytrack app: every port is picked by the system.
- Needs, once: `uv sync --locked` in `backend/` and `engine/`, and `pnpm install` in `frontend/`. macOS and Linux only.

How it works: it starts the sidecar the way the acceptance harness does (`scripts/acceptance/launcher.py`: port 0, a
fresh shell token passed only in the sidecar's environment), then Vite on 127.0.0.1 with the dev-only plugin
`frontend/scripts/dev-launch.mjs`, which puts the token in the page as `window.__FT_SHELL__` and proxies `/api`,
`/health` and `/mcp` to the sidecar. The token is never in a URL, a command line or a log line (INV-23, ADR-0040).
Vite's port is picked by the system before the sidecar starts, so the sidecar is told the page's origin
(`--ui-origin`, S0253: the link in each saved change's answer); if another program takes that port first, Vite
does not start and the launcher stops (run it again).
`--from-ledger` runs the product's `copy` job through `backend/scripts/copy_in.py` first. Each child runs in a process
group of its own, so Ctrl-C reaches only the launcher, which stops Vite's group, then the sidecar (it closes its
engine); a second Ctrl-C ends the sidecar at once (an unfinished save is undone at its next start, INV-32).
Ctrl-C, SIGTERM and SIGHUP (a closed terminal window) all stop the children first; the launcher's own messages come
after, and a terminal that is gone never keeps them running.
Stated limits: a launcher that is killed with SIGKILL cannot stop its children (as the harness, BL-0073). A
hard-linked ledger file cannot be told from its other names, so only the folder of the name given (or of the
file a symbolic link points to) is kept out of the copy; on Linux a sibling folder whose name differs only in
case is refused too (the comparison ignores case; it errs on the safe side). Any program on
this machine that can reach 127.0.0.1, other user accounts included, can load the page and read the token in it, then
call the sidecar with it: acceptable on a single-user machine and for dev use only; the packaged app (BL-0095) does not
have this limit (owner, 2026-12-03: "For F1 (a) accept it as a stated limit. I'm the only one using my app"). The token is also in the sidecar's and Vite's process environments (a same-user program can read
those, ADR-0040's "Not covered").
Exit status: 0 after a clean stop, 1 when a child ended on its own, 2 when refused, 130 when stopped during a copy.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import IO, Any, TextIO

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "acceptance"))
sys.path.insert(0, str(REPO / "scripts" / "oracle"))

import copies  # noqa: E402  (the shared copy guards, stdlib only)
import launcher as harness  # noqa: E402  (the acceptance harness's handshake, probe and token helpers)

BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"
VITE = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
COPY_IN = BACKEND / "scripts" / "copy_in.py"
MANIFEST = Path(".finzytrack") / "workspace.json"
DEFAULT_APP_DIR = "~/.finzytrack-dev"
SIDECAR_TOKEN_VAR = harness.TOKEN_VAR  # the sidecar's (`--shell-token-env`), removed from its environment at start
VITE_TOKEN_VAR = "FT_DEV_SHELL_TOKEN"  # frontend/scripts/dev-launch.mjs TOKEN_VAR (a test keeps them equal)
VITE_PORT_VAR = "FT_DEV_SIDECAR_PORT"  # frontend/scripts/dev-launch.mjs PORT_VAR
VITE_UI_PORT_VAR = "FT_DEV_VITE_PORT"  # frontend/scripts/dev-launch.mjs UI_PORT_VAR (S0253)
VITE_READY = re.compile(r"FT_VITE_READY (\{[^\n]*\})\n?")
START_TIMEOUT_S = 120.0  # a hang detector for a start that normally takes seconds (the harness's own margin)
GRACE_S = 15.0  # Vite's group, after SIGTERM, before SIGKILL
PREFIX = "dev_launch: "

Refused = harness.Refused


@dataclass(frozen=True)
class Plan:
    workspace: Path
    from_ledger: Path | None
    app_local_data: Path
    app_cache: Path
    browser: bool


def _absolute(text: str) -> Path:
    """As the user meant it: `~` expanded, made absolute, `..` folded; links are left to the checks that resolve them."""
    return Path(os.path.abspath(os.path.expanduser(text)))


def parse(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="python3 scripts/dev_launch.py",
        description=(__doc__ or "").split("\n\nHow it works")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--workspace", required=True, metavar="FOLDER", help="the workspace folder to open (or to create)")
    ap.add_argument("--from-ledger", metavar="FILE", help="copy this ledger (its main file) into a new --workspace first")
    ap.add_argument("--app-dir", default=DEFAULT_APP_DIR, metavar="FOLDER",
                    help=f"where v0.4 keeps its own state (default {DEFAULT_APP_DIR})")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser; print the address only")
    return ap.parse_args(argv)


def make_plan(ns: argparse.Namespace) -> Plan:
    """Every check before any effect: nothing is started, made or copied when this refuses."""
    if os.name == "nt":
        raise Refused("the dev launcher runs on macOS and Linux only")
    workspace, app_dir = _absolute(ns.workspace), _absolute(ns.app_dir)
    for label, path in (("--workspace", workspace), ("--app-dir", app_dir)):  # INV-24: every folder it writes in
        problem = copies.refuse_live_data(path)
        if problem:
            raise Refused(f"{label}: {problem}")
    source = _absolute(ns.from_ledger) if ns.from_ledger is not None else None
    if source is not None:
        if not source.is_file():
            raise Refused(f"--from-ledger: {source} is not a file. Name your ledger's main .beancount file")
        books = Path(os.path.realpath(source)).parent  # the file's own folder, through any link to it
        if copies.within(workspace, books) or copies.within(books, workspace):
            raise Refused(f"--workspace: {workspace} is inside (or contains) {books}, your ledger's folder, which is "
                          "only read. Choose a folder outside it")
        if (workspace / MANIFEST).is_file():
            raise Refused(f"--workspace: {workspace} is already a workspace. To open it, run the command without "
                          "--from-ledger")
        if workspace.exists() and (not workspace.is_dir() or any(workspace.iterdir())):
            raise Refused(f"--workspace: {workspace} is not an empty folder. Name a new folder for the copy")
    elif not (workspace / MANIFEST).is_file():
        raise Refused(
            f"{workspace} is not a Finzytrack v0.4 workspace (it has no {MANIFEST.as_posix()}). To make one from your "
            "ledger, run: python3 scripts/dev_launch.py --from-ledger <your main.beancount> --workspace <a new folder>"
        )
    harness.require_backend_python()
    if shutil.which("node") is None or not VITE.is_file():
        raise Refused(f"{VITE} or node is missing; run `pnpm install` in frontend/ first")
    return Plan(workspace, source, app_dir / "app-local-data", app_dir / "app-cache", not ns.no_browser)


# --- The children's commands and environments: the token only in the two variables that carry it. ---


def _clean_env() -> dict[str, str]:
    """This process's environment without the variables that carry a token (none of ours inherits another's)."""
    return {k: v for k, v in os.environ.items() if k not in (SIDECAR_TOKEN_VAR, VITE_TOKEN_VAR, VITE_PORT_VAR)}


def copy_in_argv(plan: Plan) -> list[str]:
    assert plan.from_ledger is not None  # noqa: S101
    return [str(harness.backend_python()), "-I", "-B", str(COPY_IN), "--source", str(plan.from_ledger),
            "--target", str(plan.workspace), "--app-local-data", str(plan.app_local_data),
            "--app-cache", str(plan.app_cache), "--engine-venv", str(harness.ENGINE_VENV)]


def sidecar_argv(plan: Plan, page_port: int) -> list[str]:
    """The harness's command (port 0, the token's variable by name) on the owner's folders, with the real clock, and
    the page's origin, which the change links are made under (`--ui-origin`, S0253)."""
    return [str(harness.backend_python()), "-I", "-B", "-m", "app.main",
            "--app-local-data", str(plan.app_local_data), "--app-cache", str(plan.app_cache),
            "--workspace", str(plan.workspace), "--port", "0", "--engine-venv", str(harness.ENGINE_VENV),
            "--shell-token-env", SIDECAR_TOKEN_VAR, "--ui-origin", page_url(page_port).removesuffix("/")]


def free_port() -> int:
    """A loopback port the system picks for the page (S0253): Vite must listen on a port the sidecar is told at its
    start. Stated limit: another program could take it between this close and Vite's listen; Vite then refuses to
    start (`strictPort`) and the launcher stops, naming Vite."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((harness.LOOPBACK, 0))
        return harness.check_port(s.getsockname()[1])


def sidecar_env(token: str) -> dict[str, str]:
    return {**_clean_env(), SIDECAR_TOKEN_VAR: token}


def vite_argv() -> list[str]:
    node = shutil.which("node")
    if node is None:
        raise Refused("node is missing")
    return [node, str(VITE)]


def vite_env(token: str, sidecar_port: int, page_port: int) -> dict[str, str]:
    return {**_clean_env(), VITE_TOKEN_VAR: token, VITE_PORT_VAR: str(sidecar_port), VITE_UI_PORT_VAR: str(page_port)}


def page_url(port: int) -> str:
    return f"http://{harness.LOOPBACK}:{harness.check_port(port)}/"


# --- Processes: each in a group of its own; only the handles this run made are ever signalled. ---


def spawn(argv: list[str], **kwargs: Any) -> subprocess.Popen[str]:
    return subprocess.Popen(argv, start_new_session=True, text=True, **kwargs)  # noqa: S603 (argv built here)


def stop_group(proc: subprocess.Popen[str], grace: float = GRACE_S) -> None:
    """SIGTERM to the group this run started (`proc` leads it), then SIGKILL after `grace`. The group is signalled
    only while its leader is alive and unreaped, so its id cannot have passed to another process."""
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def say(out: TextIO, text: str) -> None:
    """Write `text` to `out` if it can be written. A closed terminal (a dead tty, EIO) or a closed pipe never stops the
    launcher or its stop: the first failed write points this process's stdout and stderr at the null device, so later
    writes and the interpreter's last flush succeed (S0216 round 1, F2)."""
    try:
        out.write(text)
        out.flush()
    except (OSError, ValueError):
        _detach_terminal()


def _detach_terminal() -> None:
    try:
        null = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return
    for fd in (1, 2):
        try:
            os.dup2(null, fd)
        except OSError:
            pass
    os.close(null)


def stop_sidecar(proc: subprocess.Popen[str], out: TextIO) -> None:
    """SIGTERM, then wait as long as it takes: the sidecar ends its requests and closes its engine. A Ctrl-C while
    waiting ends it at once (SIGKILL); its engine then ends by itself, and the next start undoes an unfinished save."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.kill()
        proc.wait()
        say(out, PREFIX + "stopped the backend at once\n")


def stop_vite(proc: subprocess.Popen[str]) -> None:
    """`stop_group`, and at once (SIGKILL to its group) on a Ctrl-C while it waits."""
    try:
        stop_group(proc)
    except KeyboardInterrupt:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
_DEFER = {"on": False, "pending": False}
"""While a child is being started and recorded, a stop signal is only noted (`_on_stop_signal`), then raised once the
child is in the run's list. Not a signal mask: a child would inherit it and ignore SIGTERM."""


def _on_stop_signal(signum: int, frame: FrameType | None) -> None:
    if _DEFER["on"]:
        _DEFER["pending"] = True
        return
    raise KeyboardInterrupt


def spawn_into(kids: dict[str, subprocess.Popen[str]], name: str, argv: list[str], **kwargs: Any
               ) -> subprocess.Popen[str]:
    """`spawn`, with a stop signal held back until the child is in `kids`, so no signal can leave a child that the
    stop does not know about (S0216 round 2, F-R2-5)."""
    _DEFER["on"] = True
    try:
        proc = kids[name] = spawn(argv, **kwargs)
    finally:
        _DEFER["on"] = False
    if _DEFER["pending"]:
        _DEFER["pending"] = False
        raise KeyboardInterrupt
    return proc


def kill_group(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def kill_now(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def stop_all(kids: dict[str, subprocess.Popen[str]], out: TextIO) -> None:
    """Vite's group, then the sidecar, until both are reaped. Further signals never cut it short: an interrupt that
    lands anywhere in it makes what is left immediate (SIGKILL) and the stop goes on (S0216 round 2, F-R2-5)."""
    urgent = False
    while True:
        try:
            if "vite" in kids:
                (kill_group if urgent else stop_vite)(kids["vite"])
            if "sidecar" in kids:
                if urgent:
                    kill_now(kids["sidecar"])
                else:
                    stop_sidecar(kids["sidecar"], out)
            return
        except KeyboardInterrupt:
            urgent = True


class Pump:
    """A child's output, read to its end on a thread of its own so the child never blocks on a full pipe: with
    `ready`, the first line it matches gives a port and is not passed on; every other line is passed on to `out` with
    `say`, so a closed terminal never ends the pump (S0216 round 1, F2)."""

    def __init__(self, proc: subprocess.Popen[str], stream: IO[str] | None, out: TextIO,
                 ready: re.Pattern[str] | None = None) -> None:
        self._ready: queue.Queue[int | None] = queue.Queue()
        self._proc, self._stream, self._out, self._match = proc, stream, out, ready
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        if self._stream is None:
            self._ready.put(None)
            return
        for line in self._stream:
            m = self._match.fullmatch(line) if self._match is not None else None
            if m is not None:
                port = json.loads(m.group(1)).get("port")
                self._ready.put(port if type(port) is int else None)
            else:
                say(self._out, line)
        self._ready.put(None)

    def port(self, timeout: float) -> int:
        try:
            port = self._ready.get(timeout=timeout)
        except queue.Empty as e:
            raise Refused(f"Vite did not start within {timeout:.0f} s") from e
        if port is None:
            raise Refused(f"Vite stopped before it listened (code {self._proc.poll()})")
        return harness.check_port(port)


def watch(children: dict[str, subprocess.Popen[str]], tick: float = 0.5) -> str:
    """Until a child ends on its own: its name. A Ctrl-C (KeyboardInterrupt) passes through."""
    pause = threading.Event()
    while True:
        for name, proc in children.items():
            if proc.poll() is not None:
                return name
        pause.wait(tick)  # interruptible by a signal on the main thread


def run_copy_in(plan: Plan, out: TextIO) -> int:
    """The copy job to its end: a Ctrl-C does not cut it (a cut copy would leave a half-made folder); it only keeps
    the app from starting after it. Its one line of output is read here and passed on with `say`."""
    say(out, PREFIX + f"copying {plan.from_ledger} into {plan.workspace}; this can take a minute\n")
    proc = spawn(copy_in_argv(plan), cwd=BACKEND, env=_clean_env(), stdin=subprocess.DEVNULL,
                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    Pump(proc, proc.stdout, out)
    stopped = False
    while True:
        try:
            code = proc.wait()
            break
        except KeyboardInterrupt:
            stopped = True
            say(out, PREFIX + "the copy goes on to its end, then the launcher stops\n")
    if code != 0:
        return 2
    return 130 if stopped else 0


def run(plan: Plan, out: TextIO = sys.stdout, open_browser: Any = webbrowser.open) -> int:
    if plan.from_ledger is not None:
        plan.app_local_data.parent.mkdir(parents=True, exist_ok=True)
        plan.app_cache.mkdir(parents=True, exist_ok=True)
        code = run_copy_in(plan, out)
        if code != 0:
            return code
    plan.app_local_data.parent.mkdir(parents=True, exist_ok=True)  # the sidecar makes the folder itself (S0100)
    plan.app_cache.mkdir(parents=True, exist_ok=True)
    token = harness.new_token()
    page_port = free_port()
    kids: dict[str, subprocess.Popen[str]] = {}
    note = PREFIX + "stopped\n"
    code = 0
    try:
        try:
            sidecar = spawn_into(kids, "sidecar", sidecar_argv(plan, page_port), cwd=BACKEND, env=sidecar_env(token),
                                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            Pump(sidecar, sidecar.stderr, out)
            port, version = harness.read_handshake(sidecar, timeout=START_TIMEOUT_S)
            harness.probe(port, version, token)
            vite = spawn_into(kids, "vite", vite_argv(), cwd=FRONTEND, env=vite_env(token, port, page_port),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            vite_port = Pump(vite, vite.stdout, out, VITE_READY).port(START_TIMEOUT_S)
            if vite_port != page_port:  # `strictPort` makes this a bug of ours: links would name another page
                raise Refused(f"Vite listens on port {vite_port}, not on {page_port} as the backend was told")
            harness.probe(vite_port, version, token)  # the same answer through Vite's proxy
            url = page_url(vite_port)
            say(out, f"{PREFIX}Finzytrack v0.4 is running at {url} (backend on port {port}). Press Ctrl-C to stop.\n")
            if plan.browser:
                open_browser(url)
            ended = watch({"the backend": sidecar, "Vite": vite})
            note, code = f"{PREFIX}{ended} stopped by itself; stopped the rest\n", 1
        except KeyboardInterrupt:  # Ctrl-C, SIGTERM or SIGHUP (a closed terminal): stop, then say so
            pass
    finally:
        # The children first, whatever happens to our output (S0216 round 1, F2); a further signal here only makes
        # the stop immediate
        stop_all(kids, out)
    say(out, note)
    return code


def main(argv: list[str] | None = None) -> int:
    ns = parse(argv)
    try:
        plan = make_plan(ns)
    except Refused as e:
        say(sys.stderr, f"{PREFIX}refused: {e}\n")
        return 2
    for sig in STOP_SIGNALS:  # SIGTERM and SIGHUP as Ctrl-C: a stop that stops the children
        signal.signal(sig, _on_stop_signal)
    try:
        return run(plan)
    except Refused as e:
        say(sys.stderr, f"{PREFIX}refused: {e}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
