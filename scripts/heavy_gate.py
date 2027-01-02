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
    python3 scripts/heavy_gate.py machine-log [--lines N]                            # the machine log's last lines
    python3 scripts/heavy_gate.py resume                                             # resume paused runs by hand

- **Three slots, machine-wide** (S1033; owner, 2026-12-25: "maybe we go up to 3 heavy lanes instead of 2"; two since
  S1000). The slots are lease files in one folder outside every repository (`~/.cache/finzytrack/heavy-gate/`):
  `slot-1.json` to `slot-3.json`, each naming its holder's processes (PID and start time), its label and a token. A
  claim, a release and every lease change happen under an `fcntl.flock` on the folder's `mutex` file, which the
  kernel frees when its holder dies, so two acquirers never both take the last slot.
- **The load rule inside the gate.** A slot is taken only after two readings in a row, `interval` (30 s) apart, show a
  1-minute load below 0.85 per core (S1080, BL-1183: `busy_limit`, 11.9 on the owner's 14 cores; it was 12 on any
  machine) and free memory of at least 30% (macOS `memory_pressure -Q`; Linux `/proc/meminfo`'s MemAvailable), and
  at least a minute after the last start (PROCESS.md: "leave a minute between two heavy suites";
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
- **A worker count per slot** (S1002, BL-1002; S1080, BL-1183, IMP-0152): a holder's command gets
  `FT_HEAVY_WORKERS=<n>`, decided when its slot is taken and written in its lease (`share`): the cores less the other
  holders' counts less the whole cores of the 1-minute load beyond them (work outside the gate), and never more than
  half the cores (owner, 2027-01-02: "At most half the cores"), so a run on an idle machine gets half and the counts
  together never pass the cores (owner, 2027-01-02: "Keep total <= cores"). With fewer than MIN_WORKERS (2) left the
  run waits, like a wait for a slot; a machine whose half is less than that needs only its half (1 on 1 to 3 cores).
  Stated limits (S1080 verifier round 2): while another checkout runs an older copy of this file, that copy ignores
  the counts in the leases and gives its run a fixed share, so the total can pass the cores (up to 18 on 14: 7 + 7 + 4) until
  every checkout has merged next; the 1-minute load lags a run that just ended by about a minute, and that lag counts
  as work outside the gate, so a claim right after another run's end gets fewer workers; a holder counts as using
  every worker it was given, so a holder in a quiet phase (a single-threaded check) hides that much work outside the
  gate. The cores are this process's affinity set on Linux (what a container or `taskset`
  allows), else the machine's count (`core_count`). The same number goes in each test runner's own variable: `PYTEST_XDIST_AUTO_NUM_WORKERS` (what pytest-xdist's `-n auto` and `-n logical` become) and
  `VITEST_MAX_WORKERS` (vitest applies it over its command line and config). Playwright's config and
  `run_meta_tests.py` read `FT_HEAVY_WORKERS`; the pre-push hook exports all three from `workers` after its `acquire`
  (with the slot's token exported, `workers` prints that lease's count; outside a slot, a third of the cores,
  `workers()`, which the privacy scan also uses there). Without the gate nothing is set and each runner keeps its own default (CI is not gated). A count written on a command line
  (`pytest -n 12`, `playwright test --workers 12`) is the caller's and is used as given, except by vitest.
- **Git's repository-locating variables** (`scripts/git_env.py`, S0229) are cleared at the start, as every gate
  runner clears them: the pre-push hook calls the gate outside its check timer, and a gated command started from a
  linked worktree's hook must not write into another repository.
- **No time budget** (the owner's rule): the gate waits for as long as it takes. `--max-wait S` only ends the wait
  (exit 75, nothing started) for a caller that cannot wait longer, such as a tool call with its own limit.

- **The machine log** (S1033: the next freeze must leave evidence; the 2026-12-07 freeze and the WindowServer deaths
  of 2026-12-10 and 12-14 left none that tied them to a cause). The first holder starts a **monitor** (`monitor`, in
  a session of its own, named in `monitor.json`; one at a time); it ends once no slot is held, and a holder that finds
  none running starts one again (a `run` gate every ENSURE_S, the check timer while its slot is paused). Every LOG_S
  (30 s) it appends to `machine.log` in the gate's folder: the 1-minute load, free memory, the kernel's memory
  pressure level, swap used, the compressor's memory, WindowServer's resident memory and CPU, the system's IOSurface
  count (`ioclasscount`, no sudo) and the holders' labels and PIDs; and a line for each pause and resume. Bounded:
  past LOG_MAX_BYTES it becomes `machine.log.1`. No ledger content; the home folder in a label is written `~`.
- **The watchdog** (in the monitor; S1033). The load rule was checked only when a slot is taken; now free memory is
  read every WATCH_S (10 s) while a slot is held. Below PAUSE_BELOW (15%) it **pauses** the newest running holder
  that is not the oldest (SIGSTOP to its work: a `run` lease's command and everything below it; an `acquire --pid`
  lease's processes below its holder in another process group, which are the pre-push hook's checks, so the hook's
  shell and check timer keep running), one holder a reading. Record first, act second (fix round 1): each of its two
  passes writes the [PID, start] pairs to the lease and to the pause ledger (`paused.json`) before it sends any
  SIGSTOP, so a failure or a kill midway never leaves a stopped process that no resume path knows; a pass that
  stops nothing takes its record back, so no run is told it is paused when it is not (fix round 2). Ledger entries
  in the wrong shape are skipped and logged, and a ledger that cannot be read whole never stops a resume. Its spans (a
  pause, the resume interval) are on the machine-wide clock (`machine_clock.py`: the kernel's uptime clock, the
  same in every process and interpreter, which `time.monotonic()` is not under Apple's Python 3.9); a wall clock
  moved back or ahead changes none. When every reading for `interval` (30 s) shows free memory at the admission
  level (30%) again, the oldest paused holder resumes (SIGCONT), one an interval. **The oldest live holder never
  pauses** and is resumed at once when the older ones end, so the runs always progress. While a holder is paused no
  new run starts.
  A pause frees no memory by itself: it stops the paused run from growing and from competing, so the older runs end
  and free theirs (the compressor may also take the stopped run's pages). A lease written by an older copy of this
  file (no `watch` field) is never paused, since its gate and check timer would not know a pause.
  Neighbours: a removed lease (a release, or a dead holder's slot freed) first resumes what its pause stopped; a
  ledger entry whose lease is gone or no longer paused (an older copy freed it without resuming, since an older copy
  knows no pause) is resumed by the monitor's next step and before it ends (`reconcile`); the monitor resumes
  everything when it ends (`resume` does so by hand); a `run` gate that gets SIGTERM, SIGINT or SIGHUP
  forwards it and resumes its command's processes, so a paused run ends at once; the check timer's stop sends SIGCONT
  after SIGTERM; the check timer does not count paused time against its hang limit nor in its recorded green times
  (`paused_since`); a waiting `run` and the check timer say when their run is paused and resumed.

Configuration for tests: `FT_HEAVY_GATE_DIR` names another slot folder; only then are `FT_HEAVY_GATE_READINGS` (a file
of `load free` lines, one per reading, the last repeated; `x` is unreadable), `FT_HEAVY_GATE_INTERVAL_S`,
`FT_HEAVY_GATE_SPACING_S`, `FT_HEAVY_GATE_CLAIM_DELAY_S` (a pause inside the claim, to widen a race),
`FT_HEAVY_GATE_WORKERS` (a fixed worker count), `FT_HEAVY_GATE_CPUS` (the core count; S1080), `FT_HEAVY_GATE_WATCH_S`, `FT_HEAVY_GATE_LOG_S`,
`FT_HEAVY_GATE_MONITOR` (`0`: no monitor) and `FT_HEAVY_GATE_ENSURE_S` read, so a test's settings never reach the
shared folder.

Stated limits: the gate is cooperative, not a security boundary (a run that skips it or names another folder is not
held; the guard hook refuses agents' bare heavy commands, `.claude/hooks/guards.py`). A slot is held while the gate's
process or its direct command lives (the command starts only once the lease names it); grandchildren whose parents
both died (stray test workers) are not tracked. Holders are told apart by PID and start time, read in UTC and the C
locale whatever the caller's TZ or locale.
Waiters are not queued: when a slot frees, whichever waiter reads next takes it. Copies of this file in other
checkouts may differ until each merges next: a copy with fewer slots looks only at its own slot files, so the machine
never holds more than the largest copy's count, and its leases are never paused (S1033). An older copy knows no
pause, though: its claim starts a run while one is paused, and it gives its command a fixed share whatever the others
hold; this copy counts a lease with no worker count (an older copy's) as a third of the cores, whatever that copy gave.
Both end when every lane has merged next. On Linux the 1-minute load also counts tasks waiting for the disk, so a
machine busy with disk work reads busier than its cores are (S1080: stated, not separated). An older copy that frees a dead pre-push holder's paused lease does not resume its checks (each runs in a
session of its own, so no kernel SIGHUP or SIGCONT reaches them when their timer dies); the ledger keeps the pause and
the monitor resumes it at its next step. With no monitor running (killed with SIGKILL and no holder of this copy left
to start another), such checks stay stopped until this copy's next claim starts a monitor or `resume` is run. The
watchdog stops only the work it finds when it pauses (two passes); a process that left its parent's tree (a double
fork) is not stopped. A monitor killed with SIGKILL leaves a pause in place until a holder starts another monitor
(within ENSURE_S while the paused run's gate or check timer waits) or `resume` is run; one ended by SIGTERM, SIGINT
or SIGHUP resumes all. A paused run that holds a lock another checkout's run needs (uv's cache, pnpm's store) can
stall the oldest run until memory recovers or `resume` is run.
POSIX only (macOS and Linux);
Windows is not supported (no `fcntl`; no agent or hook runs there).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

if sys.platform == "win32":  # pragma: no cover
    raise SystemExit("heavy_gate: Windows is not supported (POSIX only; S1000)")
import fcntl  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import git_env  # noqa: E402
import machine_clock  # noqa: E402

SLOTS = 3  # S1033 (owner, 2026-12-25): three heavy lanes; was two (S1000)
# S1080 (BL-1183, IMP-0152): the 1-minute load must be below this much per core (11.9 on 14 cores); was 12 on any
# machine (the broad review's BR-63)
LOAD_PER_CORE = 0.85
MIN_FREE = 30.0  # free memory, percent, must be at least this
STEADY = 2  # readings in a row
# S1033: the watchdog pauses the newest holder below this much free memory (the journal's measurement)
PAUSE_BELOW = 15.0
WATCH_S = 10.0  # the watchdog reads free memory this often while a slot is held
LOG_S = 30.0  # the machine log's line period
LOG_MAX_BYTES = 1_000_000  # then machine.log becomes machine.log.1 (the one older file kept): about 2 MB in all
POLL_S = 2.0  # how often a waiting gate looks at its own lease (a pause to report)
ENSURE_S = 30.0  # how often a holder checks that the monitor runs
REPORT_EVERY_S = 60.0
EXIT_STILL_WAITING = 75  # EX_TEMPFAIL: --max-wait passed, nothing started
DEFAULT_FOLDER = Path.home() / ".cache" / "finzytrack" / "heavy-gate"
TOKEN_ENV = "FT_HEAVY_SLOT"
# S1002 (BL-1002): the slot's worker count, ours first, then each test runner's own variable for it
WORKERS_ENV = "FT_HEAVY_WORKERS"
WORKER_VARIABLES = (WORKERS_ENV, "PYTEST_XDIST_AUTO_NUM_WORKERS", "VITEST_MAX_WORKERS")


def workers(cpus: int | None) -> int:
    """A slot's floor, a third of the cores, at least one: what a run gets at least, and the count outside a slot."""
    return max(1, (cpus or 1) // SLOTS)


MIN_WORKERS = 2  # S1080 fix round 1: with fewer cores left than this, a run waits


def share(cpus: int, others: list[int], load: float | None = None) -> int:
    """S1080 (BL-1183, IMP-0152; fix round 1, owner 2027-01-02: "Keep total <= cores"): a new run's worker count, the
    cores less the other holders' counts less the whole cores of the 1-minute load beyond them (work outside the gate);
    0 when nothing is left. So the holders' counts never add up past the cores. Fix round 2 (owner, 2027-01-02: "At
    most half the cores (Recommended)"): never more than half the cores (at least one), so one run on an idle machine
    leaves the other half to the next."""
    held = sum(others)
    ungated = math.floor(max(0.0, load - held)) if load is not None else 0
    return max(0, min(max(1, cpus // 2), max(1, cpus) - held - ungated))


def busy_limit(cpus: int) -> float:
    """S1080: the 1-minute load a start must stay below, LOAD_PER_CORE per core."""
    return LOAD_PER_CORE * max(1, cpus)


def core_count(affinity: Callable[[int], set[int]] | None = getattr(os, "sched_getaffinity", None),
               cpu_count: Callable[[], int | None] = os.cpu_count) -> int:
    """The cores this process may run on: on Linux its affinity set (what a container or `taskset` allows), else
    the machine's count; at least one."""
    if affinity is not None:
        try:
            if n := len(affinity(0)):
                return n
        except OSError:
            pass
    return max(1, cpu_count() or 1)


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
    worker_count: int | None = None  # a fixed count (tests only); None: `share`
    cpus: int = 0  # 0: `core_count()`
    watch: float = WATCH_S
    log_every: float = LOG_S
    monitor: bool = True
    ensure: float = ENSURE_S


def config(env: dict[str, str] | os._Environ[str]) -> Config:
    """The shared folder with the owner's settings, or a test's folder with its own."""
    if not env.get("FT_HEAVY_GATE_DIR"):
        return Config(DEFAULT_FOLDER, cpus=core_count())
    readings = env.get("FT_HEAVY_GATE_READINGS")
    count = env.get("FT_HEAVY_GATE_WORKERS")
    cpus = env.get("FT_HEAVY_GATE_CPUS")
    return Config(Path(env["FT_HEAVY_GATE_DIR"]), float(env.get("FT_HEAVY_GATE_INTERVAL_S", 30)),
                  float(env.get("FT_HEAVY_GATE_SPACING_S", 60)), Path(readings) if readings else None,
                  float(env.get("FT_HEAVY_GATE_CLAIM_DELAY_S", 0)),
                  max(1, int(count)) if count else None,
                  max(1, int(cpus)) if cpus else 0,
                  float(env.get("FT_HEAVY_GATE_WATCH_S", WATCH_S)), float(env.get("FT_HEAVY_GATE_LOG_S", LOG_S)),
                  env.get("FT_HEAVY_GATE_MONITOR", "1") != "0",
                  float(env.get("FT_HEAVY_GATE_ENSURE_S", ENSURE_S)))


@dataclass(frozen=True)
class Reading:
    load: float | None
    free: float | None
    error: str | None


def why_not(r: Reading, cpus: int) -> str | None:
    """Why this reading does not allow a start on a machine of `cpus` cores, or None when it does."""
    if r.load is None:
        return f"cannot read the load ({r.error})"
    if r.free is None:
        return f"cannot read free memory ({r.error})"
    if r.load >= (limit := busy_limit(cpus)):
        return f"load {r.load:.1f} (must be below {limit:.1f}, {LOAD_PER_CORE} per core on {cpus})"
    if r.free < MIN_FREE:
        return f"free memory {r.free:.0f}% (must be at least {MIN_FREE:.0f}%)"
    return None


def _pressure() -> str:
    return subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, check=False, env=FIXED_ENV).stdout


def _meminfo() -> str:
    return Path("/proc/meminfo").read_text()


def read_machine(platform: str = sys.platform, loadavg: Callable[[], tuple[float, float, float]] = os.getloadavg,
                 pressure: Callable[[], str] = _pressure, meminfo: Callable[[], str] = _meminfo) -> Reading:
    """The 1-minute load and free memory: macOS's `memory_pressure -Q`, Linux's MemAvailable (S1080: the readers are
    parameters, so both shapes are tested with fakes)."""
    try:
        load = loadavg()[0]
    except OSError as e:
        return Reading(None, None, str(e))
    try:
        if platform == "darwin":
            out = pressure()
            m = re.search(r"free percentage:\s*(\d+(?:\.\d+)?)%", out)
            if not m:
                return Reading(load, None, "memory_pressure -Q printed no free percentage")
            return Reading(load, float(m.group(1)), None)
        info = dict(line.split(":", 1) for line in meminfo().splitlines() if ":" in line)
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


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    pgid: int
    stat: str
    start: str  # as `identity` reads it
    command: str = ""


def process_table() -> dict[int, Proc]:
    """Every process: parent, process group, state, start time and command line (one `ps`, UTC and the C locale;
    the start time is five words there, the command line the rest)."""
    r = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "pgid=", "-o", "stat=", "-o", "lstart=",
                        "-o", "command="], capture_output=True, text=True, check=False, env=FIXED_ENV)
    table: dict[int, Proc] = {}
    for line in r.stdout.splitlines():
        parts = line.split(None, 9)
        if len(parts) >= 9 and parts[0].isdigit():
            table[int(parts[0])] = Proc(int(parts[0]), int(parts[1]), int(parts[2]), parts[3], " ".join(parts[4:9]),
                                        parts[9] if len(parts) > 9 else "")
    return table


def is_gate(p: Proc) -> bool:
    """A process running this gate (any copy): never stopped, since it may wait for the gate's lock, and macOS gives
    a waiting process the lock even while it is stopped, which would stop every gate and the watchdog with it."""
    return "heavy_gate.py" in p.command


def descendants(table: dict[int, Proc], roots: list[int]) -> list[int]:
    """The roots and every process below them, parents first."""
    children: dict[int, list[int]] = {}
    for p in table.values():
        children.setdefault(p.ppid, []).append(p.pid)
    seen: list[int] = []
    todo = [r for r in roots if r in table]
    while todo:
        pid = todo.pop(0)
        if pid in seen:
            continue
        seen.append(pid)
        todo += sorted(children.get(pid, []))
    return seen


def work_roots(data: dict, table: dict[int, Proc]) -> list[int]:
    """The processes a pause stops, with everything below them (S1033). A `run` lease names its command after the gate
    itself: the command. An `acquire --pid` lease (the pre-push hook's shell) names only its holder: the processes
    below it in another process group than the holder's, which are the hook's checks (`gate_timer.py` starts each in
    a session of its own); the hook's shell and its check timer keep running, so Ctrl-C and the timer still act."""
    pids = [int(p) for p, _ in data.get("pids", [])]
    live = [int(p) for p, start in data.get("pids", []) if int(p) in table and table[int(p)].start == start]
    kind = data.get("kind") or ("run" if len(pids) > 1 else "pid")
    if kind == "run":
        return [p for p in live if p != pids[0]]
    if not pids or pids[0] not in live:
        return []
    holder = table[pids[0]]
    children: dict[int, list[int]] = {}
    for p in table.values():
        children.setdefault(p.ppid, []).append(p.pid)
    roots: list[int] = []
    todo = list(children.get(holder.pid, []))
    while todo:
        pid = todo.pop(0)
        if table[pid].pgid != holder.pgid:
            roots.append(pid)
        else:
            todo += children.get(pid, [])
    return sorted(roots)


def pairs(value: object) -> tuple[list[tuple[int, str]], int]:
    """The well-formed [pid, start] pairs in a record read from a file, and how many entries were not one (S1033 fix
    round 2, V2-2): a damaged ledger or lease must not stop a resume."""
    good: list[tuple[int, str]] = []
    bad = 0
    for item in value if isinstance(value, list) else []:
        if (isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[0], int)
                and not isinstance(item[0], bool) and item[0] > 0 and isinstance(item[1], str)):
            good.append((item[0], item[1]))
        else:
            bad += 1
    return good, bad + (0 if isinstance(value, list) else 1)


def _signal_each(pids: object, sig: int, table: dict[int, Proc] | None = None) -> int:
    """Send `sig` to each well-formed [pid, start] that is still that process; how many got it."""
    table = process_table() if table is None else table
    sent = 0
    for pid, start in pairs(pids)[0]:
        p = table.get(int(pid))
        if p is None or p.start != start or p.stat.startswith("Z"):
            continue
        try:
            os.kill(int(pid), sig)
            sent += 1
        except (ProcessLookupError, PermissionError):
            pass
    return sent


def resume_tree(pid: int) -> None:
    """SIGCONT to every process below `pid` (a gate stopping its command: a paused command must see the signal)."""
    table = process_table()
    for p in descendants(table, [pid])[1:]:
        try:
            os.kill(p, signal.SIGCONT)
        except (ProcessLookupError, PermissionError):
            pass


def _run_text(*cmd: str) -> str:
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, check=False, env=FIXED_ENV,
                              timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def machine_extras() -> dict[str, str]:
    """The machine log's fields besides load and free memory (S1033), each "-" when it cannot be read: the kernel's
    memory pressure level (1 normal, 2 warn, 4 critical), swap used, memory held by the compressor, WindowServer's
    resident memory and CPU, and the system's IOSurface count (`ioclasscount`, no sudo). Read-only; macOS has them
    all, Linux swap only."""
    out = dict.fromkeys(("pressure", "swap", "compressed", "windowserver", "iosurfaces"), "-")
    if sys.platform != "darwin":
        try:
            info = {k: v.split()[0] for k, v in (ln.split(":", 1) for ln in
                                                Path("/proc/meminfo").read_text().splitlines() if ":" in ln)}
            out["swap"] = f"{(int(info['SwapTotal']) - int(info['SwapFree'])) // 1024}M"
        except (OSError, KeyError, ValueError):
            pass
        return out
    out["pressure"] = _run_text("sysctl", "-n", "kern.memorystatus_vm_pressure_level").strip() or "-"
    if m := re.search(r"used = ([\d.]+)M", _run_text("sysctl", "vm.swapusage")):
        out["swap"] = f"{float(m.group(1)):.0f}M"
    vm = _run_text("vm_stat")
    page, comp = re.search(r"page size of (\d+)", vm), re.search(r"occupied by compressor:\s+(\d+)", vm)
    if page and comp:
        out["compressed"] = f"{int(page.group(1)) * int(comp.group(1)) // 2**20}M"
    for line in _run_text("ps", "-A", "-o", "rss=", "-o", "%cpu=", "-o", "comm=").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[2].endswith("/WindowServer"):
            out["windowserver"] = f"{int(parts[0]) // 1024}M/{parts[1]}%"
    if m := re.search(r"IOSurface = (\d+)", _run_text("ioclasscount", "IOSurface")):
        out["iosurfaces"] = m.group(1)
    return out


def _quiet_label(label: object) -> str:
    """A label for the machine log: one line, at most 60 characters, the home folder written `~` (INV-23)."""
    text = " ".join(str(label).split())
    home = str(Path.home())
    return (text.replace(home, "~") if home not in ("", "/") else text)[:60]


@dataclass
class Lease:
    slot: int
    token: str
    label: str
    pids: list[list]
    since: float
    owned: bool = True
    workers: int = 1  # S1080: the worker count it was given at its claim (`share`)

    @property
    def env_token(self) -> str:
        return f"{self.slot}:{self.token}"


def _ago(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60}m{s % 60:02d}s"


def lease_workers(data: dict, cpus: int) -> int:
    """S1080: the worker count a lease records; a lease with none (an older copy of this file) or one in another shape
    counts as a slot's floor, what that copy gave its run."""
    count = data.get("workers")
    return count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else workers(cpus)


class Gate:
    def __init__(self, folder: Path, *, read: Callable[[], Reading] = read_machine,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time,
                 interval: float = 30.0, spacing: float = 60.0, claim_delay: float = 0.0,
                 out: IO[str] | None = None, start_monitor: Callable[[], None] | None = None,
                 monotonic: Callable[[], float] = machine_clock.now, cpus: int = 0,
                 fixed_workers: int | None = None) -> None:
        self.folder, self.read, self.sleep, self.clock = folder, read, sleep, clock
        # S1080 (BL-1183): the machine's cores (the busy limit and the share) and a test's fixed worker count
        self.cpus = cpus or core_count()
        self.fixed_workers = fixed_workers
        self.last_load: float | None = None  # the load of the reading that allowed the claim (`share`)
        # S1033 fix rounds 1 and 2 (F6, V2-1): the watchdog's spans (a pause, the resume interval) on the machine-wide
        # clock (`machine_clock.py`: the kernel's uptime clock, the same in every process and interpreter; not
        # `time.monotonic()`, which Apple's Python 3.9 keeps per process); a wall clock moved back or ahead changes no
        # pause
        self.monotonic = monotonic
        self.interval, self.spacing, self.claim_delay = interval, spacing, claim_delay
        self.out = out if out is not None else sys.stderr
        self.start_monitor = start_monitor  # S1033: None in a test's in-process gate (no monitor)

    def say(self, text: str) -> None:
        print(f"heavy-gate: {text}", file=self.out, flush=True)

    def slot_file(self, slot: int) -> Path:
        return self.folder / f"slot-{slot}.json"

    @contextmanager
    def mutex(self, create: bool = True) -> Iterator[None]:
        """The folder's lock. `create=False` (the monitor) never makes the folder: a removed folder ends the monitor."""
        if create:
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

    def _drop(self, slot: int, data: dict | None) -> None:
        """Remove a lease, first resuming what a pause stopped in it (S1033): nothing stays stopped once its lease is
        gone, whoever removes it (a release, or a claimer freeing a dead holder's slot)."""
        if data and isinstance(data.get("paused"), dict):
            _signal_each(data["paused"].get("pids", []), signal.SIGCONT)
            self._ledger_drop(f"{slot}:{data.get('token', '')}")
        self.slot_file(slot).unlink(missing_ok=True)

    # S1033 fix round 1 (F2, F3): the pause ledger, `paused.json`, beside the leases: each pause's [pid, start] pairs
    # by `slot:token`, written before any SIGSTOP. A lease removed without resuming its pause (an older copy of this
    # file freeing a dead holder's slot, or a write that failed) still leaves its pairs here, and `reconcile` resumes
    # them. Read and written under the mutex.
    def _ledger(self) -> dict[str, list]:
        try:
            data = json.loads((self.folder / "paused.json").read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _ledger_save(self, ledger: dict[str, list]) -> None:
        path = self.folder / "paused.json"
        if not ledger:
            path.unlink(missing_ok=True)
            return
        tmp = self.folder / f".paused.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(ledger))
        os.replace(tmp, path)

    def _ledger_drop(self, key: str) -> None:
        ledger = self._ledger()
        if ledger.pop(key, None) is not None:
            self._ledger_save(ledger)

    def reconcile_safely(self) -> list[str]:
        """`reconcile`, whose failure is an event, never an exception (V2-2): a damaged ledger must not stop
        `resume_all`'s lease resumes or the monitor's step."""
        try:
            return self.reconcile()
        except Exception as e:  # noqa: BLE001
            return [f"the pause ledger could not be read whole: {type(e).__name__}: {e}"]

    def reconcile(self) -> list[str]:
        """Resume every pause in the ledger whose lease is gone or no longer paused (under the mutex)."""
        events = []
        ledger = self._ledger()
        for key, pids in list(ledger.items()):
            slot, _, token = str(key).partition(":")
            data = self._load(int(slot)) if slot.isdigit() and 1 <= int(slot) <= SLOTS else None
            if data and data.get("token") == token and isinstance(data.get("paused"), dict):
                continue
            n = _signal_each(pids, signal.SIGCONT)
            bad = pairs(pids)[1]
            del ledger[key]
            events.append(f"RESUME slot {slot}: its lease is gone or no longer paused ({n} processes"
                          f"{f'; {bad} malformed entries skipped' if bad else ''})")
        if events:
            self._ledger_save(ledger)
        return events

    def _holders(self) -> dict[int, dict]:
        """The live leases, freeing the dead ones (under the mutex)."""
        held: dict[int, dict] = {}
        for slot in range(1, SLOTS + 1):
            data = self._load(slot)
            if data is None:
                continue
            if data.get("unreadable") or not alive(data.get("pids", [])):
                self._drop(slot, data)
                pids = ", ".join(str(p[0]) for p in data.get("pids", [])) or "?"
                self.say(f"freed slot {slot} of {data.get('label')!r}: its holder is gone (pid {pids})")
                continue
            held[slot] = data
        return held

    def _held_text(self, held: dict[int, dict]) -> str:
        now = self.clock()
        return "; ".join(f"slot {s} by {d.get('label')!r} (pid {d['pids'][0][0]}, {_ago(now - d.get('since', now))}, "
                         f"{lease_workers(d, self.cpus)} workers"
                         f"{', paused: ' + d['paused'].get('why', '') if isinstance(d.get('paused'), dict) else ''})"
                         for s, d in sorted(held.items()))

    def claim(self, pids: list[int], label: str, kind: str = "pid") -> tuple[Lease | None, str]:
        """One attempt, under the mutex: a lease, or None and why not."""
        with self.mutex():
            held = self._holders()
            free = [s for s in range(1, SLOTS + 1) if s not in held]
            if not free:
                return None, f"all {SLOTS} slots are held: {self._held_text(held)}"
            paused = [s for s, d in held.items() if isinstance(d.get("paused"), dict)]
            if paused:  # S1033: memory ran short; nothing new starts until the paused run resumes
                return None, (f"a heavy run is paused for memory ({self._held_text({s: held[s] for s in paused})}); "
                              f"no new start until it resumes")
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
            # S1080 (BL-1183, IMP-0152; fix round 1): the cores the other holders and the work outside the gate leave
            count = self.fixed_workers or share(self.cpus, [lease_workers(d, self.cpus) for d in held.values()],
                                                self.last_load)
            need = min(MIN_WORKERS, max(1, self.cpus // 2))  # never more than the cap: 1 on 1 to 3 cores
            if count < need:
                return None, (f"only {count} cores free ({self.cpus} cores, load {self.last_load or 0:.1f}; "
                              f"{self._held_text(held) or 'no holder'}); a run needs {need}")
            lease = Lease(free[0], secrets.token_hex(8), label, idents, self.clock(), workers=count)
            # `watch`: a lease this gate's watchdog may pause (S1033); an older copy's lease has none and is never
            # paused, since its gate and check timer would not know a pause
            self._write(lease.slot, {"label": label, "token": lease.token, "pids": idents, "since": lease.since,
                                     "kind": kind, "watch": 1, "pauses": [], "workers": count})
            last.write_text(repr(self.clock()))
        if self.start_monitor is not None:
            self.start_monitor()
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
            reason = why_not(reading, self.cpus)
            steady = 0 if reason else steady + 1
            if steady >= STEADY:
                if then is None:
                    return True, None
                self.last_load = reading.load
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

    def acquire(self, pids: list[int], label: str, max_wait: float | None = None, kind: str = "pid") -> Lease | None:
        ok, lease = self.wait_for_load(label, max_wait, lambda: self.claim(pids, label, kind))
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
        return Lease(int(m.group(1)), m.group(2), data["label"], data["pids"], data["since"], owned=False,
                     workers=lease_workers(data, self.cpus))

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
                self._drop(lease.slot, data)

    def release_pid(self, pid: int) -> int:
        """Free the slots whose first holder is this PID (its own, not one it shares); how many."""
        freed = 0
        with self.mutex():
            for slot in range(1, SLOTS + 1):
                data = self._load(slot)
                if data and data.get("pids") and int(data["pids"][0][0]) == pid:
                    self._drop(slot, data)
                    freed += 1
        return freed

    def lease_now(self, slot: int, token: str) -> dict | None:
        """The lease as it is now, read without the mutex (a waiting gate or check timer looking for a pause; the
        lease is replaced whole, so a read sees one version), or None when it is gone or another holder's."""
        data = self._load(slot)
        return data if data and data.get("token") == token else None

    # S1033: the watchdog. It runs in the monitor, under the mutex, once a reading.
    def _pause(self, slot: int, data: dict, why: str, table: dict[int, Proc]) -> int:
        """Stop the lease's work (`work_roots` and everything below), twice over so a process started meanwhile is
        caught. Record first, act second (fix round 1, F2): each pass writes its [pid, start] pairs to the ledger and
        the lease before it sends a SIGSTOP, so a failure (a write, the second pass's `ps` in a squeeze) or a kill
        between the two never leaves a stopped process that no resume path knows. How many processes it stopped."""
        key = f"{slot}:{data.get('token', '')}"
        record = {"since": self.clock(), "since_mono": self.monotonic(), "why": why, "pids": []}

        def one_pass(table: dict[int, Proc]) -> int:
            new = [[pid, table[pid].start] for pid in descendants(table, work_roots(data, table))
                   if pid != os.getpid() and not table[pid].stat.startswith("Z") and not is_gate(table[pid])
                   and [pid, table[pid].start] not in record["pids"]]
            if not new:
                return 0
            record["pids"] = [*record["pids"], *new]
            if "paused" not in data:
                data["pauses"] = [*data.get("pauses", []), [record["since_mono"], None]]
            data["paused"] = record
            ledger = self._ledger()
            ledger[key] = record["pids"]
            self._ledger_save(ledger)
            self._write(slot, data)
            stopped = 0
            for pid, _ in new:
                try:
                    os.kill(pid, signal.SIGSTOP)
                    stopped += 1
                except (ProcessLookupError, PermissionError):
                    pass
            if not stopped:  # V2-3: a pass that stopped nothing takes back what it recorded (no phantom pause)
                record["pids"] = [pp for pp in record["pids"] if pp not in new]
                ledger = self._ledger()
                if record["pids"]:
                    ledger[key] = record["pids"]
                else:
                    data.pop("paused", None)
                    data["pauses"] = data.get("pauses", [])[:-1]
                    ledger.pop(key, None)
                self._ledger_save(ledger)
                self._write(slot, data)
            return stopped

        first = one_pass(table)
        if not first:
            return 0
        return first + one_pass(process_table())

    def _resume(self, slot: int, data: dict) -> int:
        record = data.pop("paused", None)
        sent = _signal_each(record.get("pids", []) if isinstance(record, dict) else [], signal.SIGCONT)
        pauses = data.get("pauses", [])
        if pauses and pauses[-1][1] is None:
            pauses[-1][1] = self.monotonic()
        self._write(slot, data)
        self._ledger_drop(f"{slot}:{data.get('token', '')}")
        return sent

    def watch(self, held: dict[int, dict], reading: Reading,
              good_since: float | None) -> tuple[list[str], float | None]:
        """One watchdog step over the live leases: the events to log and when free memory was first back at the
        admission level (None when it is not). Below PAUSE_BELOW the newest running holder that is not the oldest is
        paused, one a reading; the oldest live holder always runs (resumed at once when an older one ended), so the
        runs always progress. Back at MIN_FREE for `interval` (every reading), the oldest paused holder resumes, one
        an interval. An unreadable reading changes nothing."""
        events: list[str] = []
        now = self.monotonic()
        order = sorted(held.items(), key=lambda kv: (float(kv[1].get("since", 0)), kv[0]))
        if not order:
            return events, None
        oldest_slot, oldest = order[0]
        if isinstance(oldest.get("paused"), dict):
            n = self._resume(oldest_slot, oldest)
            events.append(f"RESUME slot {oldest_slot} {_quiet_label(oldest.get('label'))!r}: it is the oldest heavy "
                          f"run now ({n} processes)")
        free = reading.free
        if free is None:
            return events, None
        if free < PAUSE_BELOW:
            table = process_table()
            for slot, data in reversed(order[1:]):
                if isinstance(data.get("paused"), dict) or not data.get("watch"):
                    continue
                why = f"free memory {free:.0f}% (below {PAUSE_BELOW:.0f}%)"
                if n := self._pause(slot, data, why, table):
                    events.append(f"PAUSE slot {slot} {_quiet_label(data.get('label'))!r} (pid {data['pids'][0][0]}): "
                                  f"{why}; {n} processes stopped")
                    break
            return events, None
        if free < MIN_FREE:
            return events, None
        good_since = now if good_since is None else good_since
        paused = [(s, d) for s, d in order if isinstance(d.get("paused"), dict)]
        if paused and now - good_since >= self.interval:
            slot, data = paused[0]
            took = now - float(data["paused"].get("since_mono", now))
            n = self._resume(slot, data)
            events.append(f"RESUME slot {slot} {_quiet_label(data.get('label'))!r}: free memory {free:.0f}% for "
                          f"{_ago(now - good_since)} (paused {_ago(took)}; {n} processes)")
            good_since = now  # the next one waits another interval
        return events, good_since

    def resume_all(self) -> list[str]:
        """Resume every paused holder now (the monitor ending, or `resume` by hand), and every pause in the ledger.
        It never makes the folder (S1056): a monitor ending after its folder was removed must not make it again, and
        with no folder nothing is held or paused."""
        events: list[str] = []
        with ExitStack() as stack:
            try:
                stack.enter_context(self.mutex(create=False))
            except FileNotFoundError:
                return events
            events += self.reconcile_safely()
            for slot, data in sorted(self._holders().items()):
                if isinstance(data.get("paused"), dict):
                    n = self._resume(slot, data)
                    events.append(f"RESUME slot {slot} {_quiet_label(data.get('label'))!r}: by hand or the monitor "
                                  f"ended ({n} processes)")
        return events

    def monitor_alive(self) -> bool:
        try:
            data = json.loads((self.folder / "monitor.json").read_text())
            return identity(int(data["pid"])) == data["start"]
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def status(self) -> str:
        with self.mutex():
            held = self._holders()
        lines = [f"{len(held)} of {SLOTS} heavy-run slots held ({self.folder})"]
        lines += [f"  {t}" for t in self._held_text(held).split("; ") if held]
        if held:
            lines.append(f"  machine log: {'written' if self.monitor_alive() else 'NOT written (no monitor)'} "
                         f"(heavy_gate.py machine-log)")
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


def _wait_command(gate: Gate, child: subprocess.Popen[bytes], lease: Lease, label: str, poll: float,
                  ensure: float = ENSURE_S) -> int:
    """Wait for the command, saying when the watchdog pauses and resumes it (S1033), and checking about every
    ENSURE_S that the monitor runs (a killed monitor is started again, and the new one resumes or keeps the pause)."""
    shown: str | None = None
    since = 0.0
    next_ensure = time.monotonic() + ensure
    while True:
        try:
            rc = child.wait(timeout=poll)
        except subprocess.TimeoutExpired:
            rc = None
        data = gate.lease_now(lease.slot, lease.token)
        record = data.get("paused") if data else None
        why = record.get("why", "?") if isinstance(record, dict) else None
        if why is not None and shown is None and rc is None:
            since = float(record.get("since_mono", machine_clock.now()))
            gate.say(f"{label} is paused for memory: {why}. It resumes when free memory is at least {MIN_FREE:.0f}% "
                     f"for {gate.interval:g} s; the oldest heavy run never pauses (heavy_gate.py status)")
        elif why is None and shown is not None:
            gate.say(f"{label} resumed after a pause of {_ago(machine_clock.now() - since)}")
        shown = why
        if rc is not None:  # read once more after the end, so a resume just before it is still said
            return rc
        if gate.start_monitor is not None and time.monotonic() >= next_ensure:
            gate.start_monitor()
            next_ensure = time.monotonic() + ensure


def _run(gate: Gate, label: str, max_wait: float | None, cmd: list[str], poll: float = POLL_S,
         ensure: float = ENSURE_S) -> int:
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
        resume_tree(os.getpid())  # S1033: a command the watchdog paused must see the signal now, not at its resume

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, on_signal)
    lease: Lease | None = None
    try:
        lease = gate.shared(os.environ.get(TOKEN_ENV))
        if lease is not None:
            gate.say(f"{label} shares slot {lease.slot} of {lease.label!r} (a child of its run)")
        else:
            lease = gate.acquire([os.getpid()], label, max_wait, kind="run")
            if lease is None:
                return EXIT_STILL_WAITING
        env = {**os.environ, TOKEN_ENV: lease.env_token, **worker_env(lease.workers)}  # S1002; S1080: the lease's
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
        else:
            rc = _wait_command(gate, child, lease, label, poll, ensure)
        return 128 - rc if rc < 0 else rc
    except Stop as s:
        return 128 + s.sig
    finally:
        if lease is not None:
            gate.release(lease)


# S1033: the monitor. The first holder starts it (`spawn_monitor`, after its claim), it ends once no slot is held, and
# while it runs it writes the machine log and is the watchdog. One at a time: `monitor.json` names it (PID and start
# time), written under the mutex; a second one started meanwhile sees the first and ends at once.
MONITOR_LAUNCHER = ("import subprocess, sys; subprocess.Popen(sys.argv[1:], start_new_session=True, cwd='/', "
                    "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)")


def spawn_monitor(gate: Gate, env: dict[str, str] | os._Environ[str] | None = None) -> None:
    """Start the monitor when none runs: through a launcher that ends at once, so the monitor is no child of the
    holder (it outlives it, in a session of its own)."""
    if gate.monitor_alive():
        return
    env = {k: v for k, v in (os.environ if env is None else env).items()
           if k != TOKEN_ENV and k not in WORKER_VARIABLES}
    try:
        subprocess.run([sys.executable, "-I", "-c", MONITOR_LAUNCHER, sys.executable, "-I",
                        str(Path(__file__).resolve()), "monitor"], env=env, check=False, timeout=30,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass  # no machine log and no watchdog for now; the next holder's check starts one


def paused_since(env_token: str, since: float, env: dict[str, str] | os._Environ[str] | None = None,
                 now: float | None = None) -> tuple[float, str | None]:
    """For the check timer (S1033): how long the slot this token names has been paused since `since` (the
    machine-wide clock, `machine_clock.py`; fix rounds 1 and 2), and why it is paused now (None when
    it runs). (0, None) when the token names no live lease."""
    m = re.fullmatch(r"(\d+):([0-9a-f]+)", env_token or "")
    if not m:
        return 0.0, None
    data = Gate(config(os.environ if env is None else env).folder).lease_now(int(m.group(1)), m.group(2))
    if not data:
        return 0.0, None
    now = machine_clock.now() if now is None else now
    total = 0.0
    for start, end in data.get("pauses", []):
        total += max(0.0, min(now if end is None else float(end), now) - max(float(start), since))
    record = data.get("paused")
    return total, (str(record.get("why", "?")) if isinstance(record, dict) else None)


def ensure_monitor(env: dict[str, str] | os._Environ[str] | None = None) -> None:
    """For the check timer (S1033): start a monitor when a paused slot has none (one was killed), so the pause still
    ends."""
    cfg = config(os.environ if env is None else env)
    if cfg.monitor:
        spawn_monitor(Gate(cfg.folder), env)


class MachineLog:
    """`machine.log` in the gate's folder, never in a repository: one line per LOG_S while a slot is held, and one per
    watchdog event. Bounded: past LOG_MAX_BYTES it becomes `machine.log.1` (one older file kept). It holds numbers,
    slot labels (the home folder written `~`) and PIDs, never ledger content."""

    def __init__(self, folder: Path) -> None:
        self.path, self.old = folder / "machine.log", folder / "machine.log.1"

    def write(self, text: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {text}\n"
        try:
            if self.path.exists() and self.path.stat().st_size > LOG_MAX_BYTES:
                os.replace(self.path, self.old)
            with open(self.path, "a") as fh:
                fh.write(line)
        except OSError:
            pass

    def sample(self, reading: Reading, held: dict[int, dict]) -> None:
        extras = machine_extras()
        load = "-" if reading.load is None else f"{reading.load:.1f}"
        free = "-" if reading.free is None else f"{reading.free:.0f}%"
        holders = ", ".join(f"{_quiet_label(d.get('label'))} pid {d['pids'][0][0] if d.get('pids') else '?'}"
                            f"{' PAUSED' if isinstance(d.get('paused'), dict) else ''}"
                            for _, d in sorted(held.items()))
        self.write(f"load={load} free={free} " + " ".join(f"{k}={v}" for k, v in extras.items())
                   + f" slots={len(held)}/{SLOTS} holders=[{holders}]")

    def tail(self, lines: int) -> str:
        text = ""
        for f in (self.old, self.path):
            try:
                text += f.read_text()
            except OSError:
                pass
        return "".join(text.splitlines(keepends=True)[-lines:]) if lines > 0 else ""


def monitor(gate: Gate, cfg: Config) -> int:
    me = os.getpid()
    marker = gate.folder / "monitor.json"
    try:
        with gate.mutex(create=False):
            if gate.monitor_alive():
                return 0
            marker.write_text(json.dumps({"pid": me, "start": identity(me)}))
    except OSError:
        return 0
    stop: list[int] = []
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda s, _f: stop.append(s))
    log = MachineLog(gate.folder)
    log.write(f"monitor starts (pid {me}; a line every {cfg.log_every:g} s while a slot is held; the watchdog reads "
              f"every {cfg.watch:g} s and pauses below {PAUSE_BELOW:.0f}% free memory)")
    next_watch = next_log = time.monotonic()
    good_since: float | None = None
    why_end = "a signal"
    try:
        while not stop:
            if not any(gate.folder.glob("slot-*.json")):
                with gate.mutex(create=False):
                    for event in gate.reconcile_safely():  # an older copy's free of a paused lease: resume it first
                        log.write(event)
                    if not gate._holders():  # unregistered under the same lock, so a claimer after it starts another
                        why_end = "no slot is held"
                        marker.unlink(missing_ok=True)
                        return 0
            now = time.monotonic()
            if now >= next_watch:
                next_watch = now + cfg.watch
                try:
                    reading = gate.read()
                    with gate.mutex(create=False):
                        held = gate._holders()
                        events = gate.reconcile_safely()
                        more, good_since = gate.watch(held, reading, good_since)
                        events += more
                    for event in events:
                        log.write(event)
                    if now >= next_log:
                        log.sample(reading, held)
                        next_log = now + cfg.log_every
                except Exception as e:  # noqa: BLE001 (one bad step must not end the watchdog; said in the log)
                    if not gate.folder.is_dir():
                        raise
                    log.write(f"monitor: this step failed: {type(e).__name__}: {e}")
            time.sleep(min(1.0, cfg.watch))
        return 0
    except OSError as e:  # the folder is gone (a test's), or unreadable
        why_end = "its folder is gone" if not gate.folder.is_dir() else f"an error: {type(e).__name__}: {e}"
        return 0
    finally:
        try:
            for event in gate.resume_all():  # makes no folder (S1056): one removed meanwhile stays removed
                log.write(event)
            with gate.mutex(create=False):
                if marker.exists() and json.loads(marker.read_text()).get("pid") == me:
                    marker.unlink()
            log.write(f"monitor ends ({why_end})")
        except (OSError, ValueError):
            pass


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
    sub.add_parser("machine-log").add_argument("--lines", type=int, default=20)
    sub.add_parser("resume")
    sub.add_parser("monitor")  # started by the gate itself (spawn_monitor), not by hand
    args = ap.parse_args(argv)
    git_env.scrub()  # S0229: nothing the gate starts (`ps`, a gated command) sees git's repository-locating variables
    cfg = config(os.environ)
    gate = Gate(cfg.folder, read=file_reader(cfg.readings) if cfg.readings else read_machine,
                interval=cfg.interval, spacing=cfg.spacing, claim_delay=cfg.claim_delay, cpus=cfg.cpus,
                fixed_workers=cfg.worker_count)
    if cfg.monitor:
        gate.start_monitor = lambda: spawn_monitor(gate)
    if args.what == "run":
        cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
        if not cmd:
            ap.error("run needs a command after --")
        return _run(gate, args.label or " ".join(cmd)[:60], args.max_wait, cmd, min(POLL_S, cfg.watch), cfg.ensure)
    if args.what == "monitor":
        return monitor(gate, cfg)
    if args.what == "machine-log":
        print(MachineLog(cfg.folder).tail(args.lines), end="")
        return 0
    if args.what == "resume":
        for event in gate.resume_all():
            MachineLog(cfg.folder).write(event)
            print(event)
        return 0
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
        # S1080: inside a slot (the pre-push hook exports its token), the lease's count; outside, a slot's floor
        lease = gate.shared(os.environ.get(TOKEN_ENV))
        print(lease.workers if lease is not None else cfg.worker_count or workers(gate.cpus))
        return 0
    if args.what == "load":
        ok, _ = gate.wait_for_load("the load rule", args.max_wait)
        return 0 if ok else EXIT_STILL_WAITING
    print(gate.status())
    return 0


if __name__ == "__main__":
    sys.exit(main())
