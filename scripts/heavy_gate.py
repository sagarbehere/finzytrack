#!/usr/bin/env python3
"""The machine-wide gate for heavy local runs (S1000, BL-0626; PROCESS.md §8, the owner's load rule).

Every heavy run (a whole or parallel pytest suite, Playwright, the type check on every platform, the mutants runner,
the legacy app, a headless browser rendering a mock-up, and the pre-push hook's heavy part) goes through this gate, in
every checkout and lane, so the number of agents stops mattering:

    python3 scripts/heavy_gate.py run [--label TEXT] [--max-wait S] -- COMMAND ...   # hold a slot for COMMAND's life
    python3 scripts/heavy_gate.py acquire --pid PID [--label TEXT] [--max-wait S]    # the pre-push hook: a slot for PID
    python3 scripts/heavy_gate.py release --pid PID                                  # free PID's own slot
    python3 scripts/heavy_gate.py load [--max-wait S]                                # the load rule only, no slot
    python3 scripts/heavy_gate.py workers                                            # a slot's worker count
    python3 scripts/heavy_gate.py status                                             # who holds the slots

- **Two slots, machine-wide.** The slots are lease files in one folder outside every repository
  (`~/.cache/finzytrack/heavy-gate/`): `slot-1.json` and `slot-2.json`, each naming its holder's processes (PID and
  start time), its label and a token. A claim, a release and every lease change happen under an `fcntl.flock` on the
  folder's `mutex` file, which the kernel frees when its holder dies, so two acquirers never both take the last slot.
- **The load rule inside the gate.** A slot is taken only after two readings in a row, `interval` (30 s) apart, show a
  1-minute load below 12 and free memory of at least 30% (macOS `memory_pressure -Q`; Linux `/proc/meminfo`'s
  MemAvailable), and at least a minute after the last start (PROCESS.md: "leave a minute between two heavy suites";
  the 1-minute load needs that long to show a run that just started). An unreadable reading counts as too high.
- **A waiting run says why**, on stderr, when it starts waiting and about once a minute: the holders (label, PID,
  how long), the load, free memory or the minute between starts, and how long it has waited.
- **A dead holder's slot is freed by the next claimer**: a lease none of whose processes is alive (gone, a zombie, or
  a PID now used by a process with another start time) is removed. Never by a timer: a live holder keeps its slot
  however long it runs.
- **Release.** `run` releases when its command ends, on success or failure, when the command cannot start, on an
  exception, and on SIGTERM, SIGINT or SIGHUP (forwarded to the command, which keeps its process group so a terminal's
  or the Bash tool's kill reaches it). `acquire --pid` names a process that holds the slot until `release --pid` or
  until it dies; the pre-push hook passes its own shell (`$$`).
- **Re-entrancy.** A holder gives its command `FT_HEAVY_SLOT=<slot>:<token>`. A gate called with the token of a live
  lease shares that slot at once, without the load rule (which would count its own parent), and its release frees
  nothing; so a push run inside a gated command, or a gated tool inside the pre-push hook, never deadlocks.
- **A worker count per slot** (S1002, BL-1002): a holder's command gets `FT_HEAVY_WORKERS=<n>`, the slot's share of
  the cores (`workers()`: the CPU count divided by the slots, at least one), and the same number in each test runner's
  own variable: `PYTEST_XDIST_AUTO_NUM_WORKERS` (what pytest-xdist's `-n auto` and `-n logical` become) and
  `VITEST_MAX_WORKERS` (vitest applies it over its command line and config). Playwright's config and
  `run_meta_tests.py` read `FT_HEAVY_WORKERS`; the pre-push hook exports all three from `workers` after its `acquire`.
  So two held slots together start at most the machine's cores in test workers; without the gate nothing is set and
  each runner keeps its own default (CI is not gated). A count written on a command line (`pytest -n 12`,
  `playwright test --workers 12`) is the caller's and is used as given, except by vitest.
- **Git's repository-locating variables** (`scripts/git_env.py`, S0229) are cleared at the start, as every gate
  runner clears them: the pre-push hook calls the gate outside its check timer, and a gated command started from a
  linked worktree's hook must not write into another repository.
- **No time budget** (the owner's rule): the gate waits for as long as it takes. `--max-wait S` only ends the wait
  (exit 75, nothing started) for a caller that cannot wait longer, such as a tool call with its own limit.

Configuration for tests: `FT_HEAVY_GATE_DIR` names another slot folder; only then are `FT_HEAVY_GATE_READINGS` (a file
of `load free` lines, one per reading, the last repeated; `x` is unreadable), `FT_HEAVY_GATE_INTERVAL_S`,
`FT_HEAVY_GATE_SPACING_S`, `FT_HEAVY_GATE_CLAIM_DELAY_S` (a pause inside the claim, to widen a race) and
`FT_HEAVY_GATE_WORKERS` (the worker count) read, so a test's settings never reach the shared folder.

Stated limits: the gate is cooperative, not a security boundary (a run that skips it or names another folder is not
held; the guard hook refuses agents' bare heavy commands, `.claude/hooks/guards.py`). A slot is held while the gate's
process or its direct command lives (the command starts only once the lease names it); grandchildren whose parents
both died (stray test workers) are not tracked. Holders are told apart by PID and start time, read in UTC and the C
locale whatever the caller's TZ or locale.
Waiters are not queued: when a slot frees, whichever waiter reads next takes it. POSIX only (macOS and Linux);
Windows is not supported (no `fcntl`; no agent or hook runs there).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

if sys.platform == "win32":  # pragma: no cover
    raise SystemExit("heavy_gate: Windows is not supported (POSIX only; S1000)")
import fcntl  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import git_env  # noqa: E402

SLOTS = 2
MAX_LOAD = 12.0  # the 1-minute load must be below this
MIN_FREE = 30.0  # free memory, percent, must be at least this
STEADY = 2  # readings in a row
REPORT_EVERY_S = 60.0
EXIT_STILL_WAITING = 75  # EX_TEMPFAIL: --max-wait passed, nothing started
DEFAULT_FOLDER = Path.home() / ".cache" / "finzytrack" / "heavy-gate"
TOKEN_ENV = "FT_HEAVY_SLOT"
# S1002 (BL-1002): the slot's worker count, ours first, then each test runner's own variable for it
WORKERS_ENV = "FT_HEAVY_WORKERS"
WORKER_VARIABLES = (WORKERS_ENV, "PYTEST_XDIST_AUTO_NUM_WORKERS", "VITEST_MAX_WORKERS")


def workers(cpus: int | None) -> int:
    """A slot's share of the machine's cores, at least one: two held slots together start at most the cores."""
    return max(1, (cpus or 1) // SLOTS)


def worker_env(count: int) -> dict[str, str]:
    """What a holder's command gets: the count in every variable a runner reads it from."""
    return dict.fromkeys(WORKER_VARIABLES, str(count))


@dataclass(frozen=True)
class Config:
    folder: Path
    interval: float = 30.0
    spacing: float = 60.0
    readings: Path | None = None
    claim_delay: float = 0.0
    worker_count: int = workers(os.cpu_count())


def config(env: dict[str, str] | os._Environ[str]) -> Config:
    """The shared folder with the owner's settings, or a test's folder with its own."""
    if not env.get("FT_HEAVY_GATE_DIR"):
        return Config(DEFAULT_FOLDER)
    readings = env.get("FT_HEAVY_GATE_READINGS")
    count = env.get("FT_HEAVY_GATE_WORKERS")
    return Config(Path(env["FT_HEAVY_GATE_DIR"]), float(env.get("FT_HEAVY_GATE_INTERVAL_S", 30)),
                  float(env.get("FT_HEAVY_GATE_SPACING_S", 60)), Path(readings) if readings else None,
                  float(env.get("FT_HEAVY_GATE_CLAIM_DELAY_S", 0)),
                  max(1, int(count)) if count else workers(os.cpu_count()))


@dataclass(frozen=True)
class Reading:
    load: float | None
    free: float | None
    error: str | None


def why_not(r: Reading) -> str | None:
    """Why this reading does not allow a start, or None when it does."""
    if r.load is None:
        return f"cannot read the load ({r.error})"
    if r.free is None:
        return f"cannot read free memory ({r.error})"
    if r.load >= MAX_LOAD:
        return f"load {r.load:.1f} (must be below {MAX_LOAD:.0f})"
    if r.free < MIN_FREE:
        return f"free memory {r.free:.0f}% (must be at least {MIN_FREE:.0f}%)"
    return None


def read_machine() -> Reading:
    try:
        load = os.getloadavg()[0]
    except OSError as e:
        return Reading(None, None, str(e))
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, check=False,
                                 env=FIXED_ENV).stdout
            m = re.search(r"free percentage:\s*(\d+(?:\.\d+)?)%", out)
            if not m:
                return Reading(load, None, "memory_pressure -Q printed no free percentage")
            return Reading(load, float(m.group(1)), None)
        info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
        avail, total = (float(info[k].split()[0]) for k in ("MemAvailable", "MemTotal"))
        return Reading(load, 100.0 * avail / total, None)
    except (OSError, KeyError, ValueError) as e:
        return Reading(load, None, str(e))


def file_reader(path: Path) -> Callable[[], Reading]:
    """A test's readings: one line per reading, the last repeated."""
    count = 0

    def read() -> Reading:
        nonlocal count
        lines = [ln.split() for ln in path.read_text().splitlines() if ln.strip()]
        load, free = lines[min(count, len(lines) - 1)]
        count += 1
        num = lambda v: None if v == "x" else float(v)  # noqa: E731
        return Reading(num(load), num(free), "unreadable (test)")

    return read


# What every program the gate reads runs under (S1000 V1): `ps` prints a start time in the caller's TZ and locale
# (en_US "Tue Dec 15", en_GB "Tue 15 Dec"), so a gate called under another one would read every live holder as gone.
FIXED_ENV = {"PATH": "/bin:/usr/bin:/usr/sbin:/sbin", "TZ": "UTC0", "LC_ALL": "C", "LANG": "C"}


def identity(pid: int) -> str | None:
    """The process's start time as `ps` prints it in UTC and the C locale, or None when it is gone or a zombie."""
    r = subprocess.run(["ps", "-o", "stat=", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                       check=False, env=FIXED_ENV)
    line = r.stdout.strip()
    if r.returncode != 0 or not line or line.startswith("Z"):
        return None
    return " ".join(line.split()[1:])


def alive(pids: list[list]) -> bool:
    return any(identity(int(pid)) == start for pid, start in pids)


@dataclass
class Lease:
    slot: int
    token: str
    label: str
    pids: list[list]
    since: float
    owned: bool = True

    @property
    def env_token(self) -> str:
        return f"{self.slot}:{self.token}"


def _ago(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60}m{s % 60:02d}s"


class Gate:
    def __init__(self, folder: Path, *, read: Callable[[], Reading] = read_machine,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time,
                 interval: float = 30.0, spacing: float = 60.0, claim_delay: float = 0.0,
                 out: IO[str] | None = None) -> None:
        self.folder, self.read, self.sleep, self.clock = folder, read, sleep, clock
        self.interval, self.spacing, self.claim_delay = interval, spacing, claim_delay
        self.out = out if out is not None else sys.stderr

    def say(self, text: str) -> None:
        print(f"heavy-gate: {text}", file=self.out, flush=True)

    def slot_file(self, slot: int) -> Path:
        return self.folder / f"slot-{slot}.json"

    @contextmanager
    def mutex(self) -> Iterator[None]:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.folder / "mutex", "a") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def _load(self, slot: int) -> dict | None:
        try:
            return json.loads(self.slot_file(slot).read_text())
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return {"label": "?", "token": "", "pids": [], "since": 0, "unreadable": True}

    def _write(self, slot: int, data: dict) -> None:
        tmp = self.folder / f".slot-{slot}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(data))
        os.replace(tmp, self.slot_file(slot))

    def _holders(self) -> dict[int, dict]:
        """The live leases, freeing the dead ones (under the mutex)."""
        held: dict[int, dict] = {}
        for slot in range(1, SLOTS + 1):
            data = self._load(slot)
            if data is None:
                continue
            if data.get("unreadable") or not alive(data.get("pids", [])):
                self.slot_file(slot).unlink(missing_ok=True)
                pids = ", ".join(str(p[0]) for p in data.get("pids", [])) or "?"
                self.say(f"freed slot {slot} of {data.get('label')!r}: its holder is gone (pid {pids})")
                continue
            held[slot] = data
        return held

    def _held_text(self, held: dict[int, dict]) -> str:
        now = self.clock()
        return "; ".join(f"slot {s} by {d.get('label')!r} (pid {d['pids'][0][0]}, {_ago(now - d.get('since', now))})"
                         for s, d in sorted(held.items()))

    def claim(self, pids: list[int], label: str) -> tuple[Lease | None, str]:
        """One attempt, under the mutex: a lease, or None and why not."""
        with self.mutex():
            held = self._holders()
            free = [s for s in range(1, SLOTS + 1) if s not in held]
            if not free:
                return None, f"both slots are held: {self._held_text(held)}"
            last = self.folder / "last-start"
            try:
                since_last = self.clock() - float(last.read_text())
            except (OSError, ValueError):
                since_last = float("inf")
            if since_last < 0:  # the clock moved back (V6): when the last run started is unknown; a minute from now
                last.write_text(repr(self.clock()))
                return None, "the clock moved back: a minute from now between starts, so the load shows the last run"
            if since_last < self.spacing:
                return None, (f"the last heavy run started {_ago(since_last)} ago (a minute between starts, so the "
                              f"load shows it)")
            if self.claim_delay:
                time.sleep(self.claim_delay)
            idents = [[p, identity(p)] for p in pids]
            if any(i is None for _, i in idents):
                raise SystemExit(f"heavy-gate: the holder process is not running: {pids}")
            lease = Lease(free[0], secrets.token_hex(8), label, idents, self.clock())
            self._write(lease.slot, {"label": label, "token": lease.token, "pids": idents, "since": lease.since})
            last.write_text(repr(self.clock()))
            return lease, ""

    def wait_for_load(self, label: str, max_wait: float | None = None,
                      then: Callable[[], tuple[Lease | None, str]] | None = None) -> tuple[bool, Lease | None]:
        """Read until STEADY readings in a row allow a start (and, with `then`, it succeeds); False when --max-wait
        passed first. Says why it waits at the start and about once a minute."""
        started = self.clock()
        steady = 0
        said_at: float | None = None
        said_what = ""
        while True:
            reading = self.read()
            reason = why_not(reading)
            steady = 0 if reason else steady + 1
            if steady >= STEADY:
                if then is None:
                    return True, None
                lease, reason = then()
                if lease is not None:
                    waited = self.clock() - started
                    self.say(f"{label} starts in slot {lease.slot} (waited {_ago(waited)}; load {reading.load:.1f}, "
                             f"free memory {reading.free:.0f}%)")
                    return True, lease
            elif not reason:
                reason = f"checking the load rule ({STEADY} readings {self.interval:g} s apart)"
            now = self.clock()
            kind = reason.split(" ")[0]
            if said_at is None or now - said_at >= REPORT_EVERY_S or kind != said_what:
                self.say(f"{label} waits (waited {_ago(now - started)}): {reason}")
                said_at, said_what = now, kind
            if max_wait is not None and now - started >= max_wait:
                self.say(f"{label}: still waiting after {_ago(now - started)}; nothing started (run it again)")
                return False, None
            self.sleep(self.interval)

    def acquire(self, pids: list[int], label: str, max_wait: float | None = None) -> Lease | None:
        ok, lease = self.wait_for_load(label, max_wait, lambda: self.claim(pids, label))
        return lease if ok else None

    def shared(self, env_token: str | None) -> Lease | None:
        """The live lease this token names, to share (re-entrancy), or None."""
        m = re.fullmatch(r"(\d+):([0-9a-f]+)", env_token or "")
        if not m or not 1 <= int(m.group(1)) <= SLOTS:
            return None
        with self.mutex():
            data = self._holders().get(int(m.group(1)))
        if data is None or not secrets.compare_digest(data.get("token", ""), m.group(2)):
            return None
        return Lease(int(m.group(1)), m.group(2), data["label"], data["pids"], data["since"], owned=False)

    def add_pid(self, lease: Lease, pid: int) -> bool:
        """Name this process in the lease too; False when the lease is gone or the process is."""
        with self.mutex():
            data = self._load(lease.slot)
            if data and data.get("token") == lease.token and (ident := identity(pid)):
                data["pids"].append([pid, ident])
                self._write(lease.slot, data)
                return True
        return False

    def release(self, lease: Lease) -> None:
        if not lease.owned:
            return
        with self.mutex():
            data = self._load(lease.slot)
            if data and data.get("token") == lease.token:
                self.slot_file(lease.slot).unlink(missing_ok=True)

    def release_pid(self, pid: int) -> int:
        """Free the slots whose first holder is this PID (its own, not one it shares); how many."""
        freed = 0
        with self.mutex():
            for slot in range(1, SLOTS + 1):
                data = self._load(slot)
                if data and data.get("pids") and int(data["pids"][0][0]) == pid:
                    self.slot_file(slot).unlink(missing_ok=True)
                    freed += 1
        return freed

    def status(self) -> str:
        with self.mutex():
            held = self._holders()
        lines = [f"{len(held)} of {SLOTS} heavy-run slots held ({self.folder})"]
        lines += [f"  {t}" for t in self._held_text(held).split("; ") if held]
        return "\n".join(lines)


# The command starts only once its PID is in the lease (S1000 V2): `run` starts this starter, names its PID in the
# lease (the start time `ps` reports is the fork's, kept across exec), then writes one byte to its pipe, and the starter
# becomes the command. A gate that dies before the byte closes the pipe, and the starter ends without running anything.
STARTER = """\
import os, signal, sys
if signal.getsignal(signal.SIGINT) is signal.default_int_handler:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
fd = int(sys.argv[1])
go = os.read(fd, 1)
os.close(fd)
if not go:
    sys.exit(75)
try:
    os.execvp(sys.argv[2], sys.argv[2:])
except OSError as e:
    print(f"heavy-gate: cannot start {sys.argv[2]!r}: {e}", file=sys.stderr, flush=True)
    sys.exit(127)
"""


class Stop(Exception):
    def __init__(self, sig: int) -> None:
        self.sig = sig


def _run(gate: Gate, label: str, max_wait: float | None, cmd: list[str], count: int | None = None) -> int:
    child: subprocess.Popen[bytes] | None = None
    got: list[int] = []

    def on_signal(sig: int, _frame: object) -> None:
        got.append(sig)
        if child is None:
            raise Stop(sig)
        try:
            child.send_signal(sig)
        except ProcessLookupError:
            pass

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, on_signal)
    lease: Lease | None = None
    try:
        lease = gate.shared(os.environ.get(TOKEN_ENV))
        if lease is not None:
            gate.say(f"{label} shares slot {lease.slot} of {lease.label!r} (a child of its run)")
        else:
            lease = gate.acquire([os.getpid()], label, max_wait)
            if lease is None:
                return EXIT_STILL_WAITING
        env = {**os.environ, TOKEN_ENV: lease.env_token, **worker_env(count or workers(os.cpu_count()))}  # S1002
        held = True
        go_r, go_w = os.pipe()
        try:
            try:
                child = subprocess.Popen([sys.executable, "-I", "-c", STARTER, str(go_r), *cmd], env=env,
                                         pass_fds=(go_r,))
            except OSError as e:
                gate.say(f"{label}: cannot start {cmd[0]!r}: {e}")
                return 127
            finally:
                os.close(go_r)
            if lease.owned:
                held = gate.add_pid(lease, child.pid)
            if held:
                try:
                    os.write(go_w, b"1")
                except BrokenPipeError:  # the starter already ended (a forwarded signal)
                    pass
        finally:
            os.close(go_w)  # without the byte, the starter ends and runs nothing
        if not held:
            gate.say(f"{label}: stopped, or its slot was lost, before the command started; nothing started")
        rc = child.wait()
        return 128 - rc if rc < 0 else rc
    except Stop as s:
        return 128 + s.sig
    finally:
        if lease is not None:
            gate.release(lease)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="what", required=True)
    for name in ("run", "acquire"):
        p = sub.add_parser(name)
        p.add_argument("--label", default=None)
        p.add_argument("--max-wait", type=float, default=None)
        if name == "acquire":
            p.add_argument("--pid", type=int, required=True)
        else:
            p.add_argument("cmd", nargs=argparse.REMAINDER)
    sub.add_parser("release").add_argument("--pid", type=int, required=True)
    sub.add_parser("load").add_argument("--max-wait", type=float, default=None)
    sub.add_parser("workers")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    git_env.scrub()  # S0229: nothing the gate starts (`ps`, a gated command) sees git's repository-locating variables
    cfg = config(os.environ)
    gate = Gate(cfg.folder, read=file_reader(cfg.readings) if cfg.readings else read_machine,
                interval=cfg.interval, spacing=cfg.spacing, claim_delay=cfg.claim_delay)
    if args.what == "run":
        cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
        if not cmd:
            ap.error("run needs a command after --")
        return _run(gate, args.label or " ".join(cmd)[:60], args.max_wait, cmd, cfg.worker_count)
    if args.what == "acquire":
        label = args.label or f"pid {args.pid}"
        lease = gate.shared(os.environ.get(TOKEN_ENV))
        if lease is not None:
            gate.say(f"{label} shares slot {lease.slot} of {lease.label!r} (a child of its run)")
        elif (lease := gate.acquire([args.pid], label, args.max_wait)) is None:
            return EXIT_STILL_WAITING
        print(lease.env_token)
        return 0
    if args.what == "release":
        gate.release_pid(args.pid)
        return 0
    if args.what == "workers":
        print(cfg.worker_count)
        return 0
    if args.what == "load":
        ok, _ = gate.wait_for_load("the load rule", args.max_wait)
        return 0 if ok else EXIT_STILL_WAITING
    print(gate.status())
    return 0


if __name__ == "__main__":
    sys.exit(main())
