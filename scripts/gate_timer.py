#!/usr/bin/env python3
"""Check times for the T0 gates: a hang detector set from each check's own history, and a time report (S0034).

A time limit on a check is a hang detector, not a budget: the suites grow, so a fixed number is exceeded one day
and then either switches the gate off or blocks it for no reason. So each check's limit comes from its own history
in this clone: once it has passed MIN_SAMPLES times, a run that takes over K times its usual time (the median of its
last N green runs), and at least FLOOR_S seconds, is stopped as hung and fails. A check with less history has no
limit here. Slowness alone never fails a check, and a check that did not finish never passes.

Time the heavy-run gate's watchdog held a check paused (S1033, `scripts/heavy_gate.py`; read from the slot the hook
holds, `FT_HEAVY_SLOT`) is not the check's: it is added to the limit, a check paused now is never stopped as hung, the
recorded green time leaves it out, and the pause and its end are said. A stop sends SIGCONT after SIGTERM, so a
paused check acts on it at once.

A check whose time grows with its input (the pushed range, the changed files, the new lock entries) is marked
`--size-dependent` by its caller and has no history limit: its history mixes input sizes, so a long push would be
stopped as hung (S0034 verifier round 2 F1). It is still timed and reported, and the caller's backstop still applies.

Usage (the pre-push hook's `run` function, and its time report at the end):
  python3 scripts/gate_timer.py run <hook> <label> [--size-dependent] <command...>
                                         run one check; exit 0 only when it ran and passed
  python3 scripts/gate_timer.py report <hook>   this hook run's check times against their usual

Every check starts without git's repository-locating variables (S0229, `scripts/git_env.py`): inside a linked worktree
git runs a hook with an absolute GIT_DIR, and a test's `git -C <scratch>` would then reach the real repository. Every
check of the pre-push hook and the Stop hook starts here, so this is where they are cleared; a check finds the
repository from its working folder (the pre-push hook's precondition, `check_push.py`, refuses a GIT_DIR that names
another repository than the one found there).

The history lives in the clone's git directory (`git rev-parse --git-path finzytrack`), never in the tree. Agents
can write it: a forged history can raise a limit (weaker hang detection) or lower it (a false failure), never make a
failing check pass. A deleted or unreadable history means no limit until the check has passed MIN_SAMPLES times.
"""

from __future__ import annotations

import json
import os
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


def _load_git_env():
    """scripts/git_env.py beside this file, under a private module name (this file is also loaded by path)."""
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("_gate_timer_git_env", Path(__file__).with_name("git_env.py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


git_env = _load_git_env()


def _load_machine_clock():
    """scripts/machine_clock.py beside this file (S1033 fix round 2, V2-1): the clock the heavy-run gate's monitor
    writes pause spans on, the same in every interpreter on the machine."""
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("_gate_timer_machine_clock",
                                                  Path(__file__).with_name("machine_clock.py"))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


machine_clock = _load_machine_clock()

K = 8  # a check over K times its usual time is treated as hung (S0034 verifier F2: concurrent runs, see the journal)
N = 5  # usual time = the median of the last N green runs
MIN_SAMPLES = 3  # fewer green runs than this: no limit yet
FLOOR_S = 60.0  # a check is never stopped as hung before this many seconds
KEEP = 20  # green durations kept per check
GRACE_S = 5.0  # after SIGTERM, wait this long before SIGKILL
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
SIZE_DEPENDENT = "--size-dependent"  # the marker, right after the label: no history limit (the module docstring)


@dataclass(frozen=True)
class Outcome:
    status: str  # "passed" | "failed" | "hung" | "error"
    seconds: float
    output: str = ""
    message: str = ""
    paused: float = 0.0  # S1033: seconds of `seconds` the heavy-run gate's watchdog held the check paused

    @property
    def passed(self) -> bool:
        return self.status == "passed"


def state_dir(repo: Path) -> Path | None:
    """This clone's (or worktree's) state folder in its git directory, or None outside a git repository."""
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "finzytrack"], capture_output=True,
                           text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode or not r.stdout.strip():
        return None
    path = Path(r.stdout.strip())
    return path if path.is_absolute() else repo / path


def check_key(label: str) -> str:
    """A check's history key: its label with commit IDs blanked, so `pushed commits a..b` keeps one history."""
    return SHA.sub("<sha>", label)


def load_json(path: Path | None) -> dict:
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_json(path: Path | None, data: dict) -> None:
    """Write atomically. A failure to save loses only timing history, so it is ignored."""
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def greens(history: dict, key: str) -> list[float]:
    values = history.get(key)
    if not isinstance(values, list):
        return []
    return [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0]


def usual(history: dict, key: str) -> float | None:
    """The median of the last N green durations, or None with fewer than MIN_SAMPLES of them."""
    values = greens(history, key)[-N:]
    return statistics.median(values) if len(values) >= MIN_SAMPLES else None


def limit(history: dict, key: str) -> float | None:
    """The hang limit in seconds, or None while the check has too little history."""
    u = usual(history, key)
    return None if u is None else max(K * u, FLOOR_S)


def record(history: dict, key: str, seconds: float) -> dict:
    return {**history, key: (greens(history, key) + [round(seconds, 3)])[-KEEP:]}


class _Held:
    """Stop signals that land while a check is being started or stopped (BL-0098). `_interrupted` records them here
    instead of raising, so an interrupt cannot cut in after the check's process exists but before `run_check` holds
    it, nor between the stop's SIGTERM and its SIGKILL; each is raised once the check is held or stopped.

    The hold before a stop starts in the `except` body, as a plain store before `stop_group` is called: CPython runs
    a signal handler only at a call, a function's entry or a backward jump, so none can run between the exception
    and that store, and one that runs as `stop_group` is entered is held (S0043 verifier F2)."""

    signals: list[int] | None = None


def stop_group(proc: subprocess.Popen) -> None:
    """Stop the check and everything it started in its process group: SIGTERM, then SIGKILL. A stop signal that lands
    meanwhile waits until the stop is done, then raises KeyboardInterrupt. A hold its caller started is kept."""
    held = _Held.signals if _Held.signals is not None else []
    _Held.signals = held
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
                if sig == signal.SIGTERM:  # S1033: a check the heavy-run watchdog paused acts on it now
                    os.killpg(proc.pid, signal.SIGCONT)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                proc.wait(timeout=GRACE_S)
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        _Held.signals = None
    if held:
        raise KeyboardInterrupt(f"signal {held[0]}")


POLL_S = 2.0  # while a heavy-run slot is held: how often the wait looks for a pause


def _wait(proc: subprocess.Popen, timeout: float | None, pauses, say, got: list[float]) -> int:
    """`proc.wait(timeout)`, except that time the heavy-run gate's watchdog held the check paused does not count, a
    paused check is never stopped as hung, and a pause and its end are said (S1033). `pauses(t0)` gives the seconds
    paused since t0 (the machine-wide clock, `machine_clock.py`) and why it is paused now (None when it runs); `got`
    receives the paused seconds."""
    if pauses is None:
        return proc.wait(timeout=timeout)
    start = machine_clock.now()  # S1033 (V2-1): the pause total and the limit on the machine-wide clock
    shown: str | None = None
    while True:
        try:
            paused, why = pauses(start)
        except Exception:  # noqa: BLE001 (an unreadable lease: no pause known, the limit as before)
            paused, why = 0.0, None
        got[:] = [paused]
        if why is not None and shown is None:
            say(f"paused by the heavy-run gate: {why}; its hang limit does not count the pause")
        elif why is None and shown is not None:
            say("resumed")
        shown = why
        left = None if timeout is None else timeout + paused - (machine_clock.now() - start)
        if left is not None and left <= 0 and why is None:
            raise subprocess.TimeoutExpired(proc.args, timeout or 0)
        step = POLL_S if left is None or why is not None else min(POLL_S, left)
        try:
            return proc.wait(timeout=max(step, 0.01))
        except subprocess.TimeoutExpired:
            continue


def heavy_slot_pauses(env=None):
    """The pause reader for a check run under a heavy-run slot (`FT_HEAVY_SLOT`, the pre-push hook's), or None."""
    env = os.environ if env is None else env
    token = env.get("FT_HEAVY_SLOT")
    if not token:
        return None
    try:
        import importlib.util  # noqa: PLC0415

        spec = importlib.util.spec_from_file_location("_gate_timer_heavy_gate",
                                                      Path(__file__).with_name("heavy_gate.py"))
        assert spec and spec.loader
        module = sys.modules.get(spec.name) or importlib.util.module_from_spec(spec)
        if spec.name not in sys.modules:
            sys.modules[spec.name] = module  # its dataclasses look their module up there
            spec.loader.exec_module(module)
    except BaseException:  # noqa: BLE001 (no gate here, e.g. Windows: no pause is known, the limit as before)
        sys.modules.pop("_gate_timer_heavy_gate", None)
        return None
    checked = [time.monotonic()]

    def pauses(t0: float) -> tuple[float, str | None]:
        seconds, why = module.paused_since(token, t0, env)
        if why is not None and time.monotonic() - checked[0] >= module.ENSURE_S:  # a killed monitor: start another
            checked[0] = time.monotonic()
            module.ensure_monitor(env)
        return seconds, why

    return pauses


def run_check(cmd: list[str], cwd: Path, timeout: float | None, capture: bool, pauses=None,
              say=lambda _text: None) -> Outcome:
    """Run one check in its own process group, stopped after `timeout` seconds (not counting time the heavy-run
    gate's watchdog held it paused, with `pauses`; S1033). A check that could not start, exited non-zero, died from a
    signal or was stopped did not pass."""
    out = tempfile.TemporaryFile() if capture else None  # a file, not a pipe: a leftover grandchild cannot block
    start = time.monotonic()
    got: list[float] = [0.0]
    try:
        _Held.signals = held = []  # a stop signal from here until the check is held waits (BL-0098)
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT if capture else None, start_new_session=True,
                                    env=git_env.scrubbed())  # S0229: no check inherits a hook's GIT_DIR
        except BaseException as exc:
            _Held.signals = None
            if held:
                raise KeyboardInterrupt(f"signal {held[0]}") from exc
            if isinstance(exc, (OSError, ValueError, subprocess.SubprocessError)):
                return Outcome("error", time.monotonic() - start, message=f"could not start: {exc}")
            raise
        try:
            _Held.signals = None  # from here a stop signal raises inside this try, which stops the check
            if held:
                raise KeyboardInterrupt(f"signal {held[0]}")
            rc = _wait(proc, timeout, pauses, say, got)
        except subprocess.TimeoutExpired:
            if _Held.signals is None:  # hold before the stop starts (the class docstring)
                _Held.signals = []
            stop_group(proc)
            return Outcome("hung", time.monotonic() - start, _read(out), paused=got[0])
        except BaseException:
            if _Held.signals is None:  # hold before the stop starts (the class docstring)
                _Held.signals = []
            stop_group(proc)  # interrupted (Ctrl-C, SIGTERM): never leave the check running
            raise
        return Outcome("passed" if rc == 0 else "failed", time.monotonic() - start, _read(out), paused=got[0])
    finally:
        _Held.signals = None
        if out is not None:
            out.close()


def _read(out) -> str:
    if out is None:
        return ""
    try:
        out.seek(0)
        return out.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def timed(repo: Path, hook: str, label: str, cmd: list[str], capture: bool, deadline: float | None = None,
          log: bool = False, size_dependent: bool = False) -> Outcome:
    """Run a check under its hang limit and record its time when it passed. `deadline` (a time.monotonic() value)
    caps the limit, for a caller with its own backstop. `log` keeps this hook run's times for `report`.
    `size_dependent`: the check's time grows with its input, so it has no history limit (only `deadline`)."""
    folder = state_dir(repo)
    history_file = folder / f"times-{hook}.json" if folder else None
    history = load_json(history_file)
    key = check_key(label)
    u, lim = usual(history, key), None if size_dependent else limit(history, key)
    remaining = None if deadline is None else max(deadline - time.monotonic(), 0.0)
    by_backstop = remaining is not None and (lim is None or remaining < lim)
    outcome = run_check(cmd, repo, remaining if by_backstop else lim, capture, heavy_slot_pauses(),
                        lambda text: print(f"{hook}: {label}: {text}", file=sys.stderr, flush=True))
    if outcome.status == "hung":
        if by_backstop:
            message = f"{label}: did not finish before the backstop; hung?"
        else:
            message = (f"{label}: took over {K}x its usual {u:.1f} s (stopped after {lim:.0f} s); hung? If it is only "
                       f"slower now, delete {history_file} and run again")
        outcome = Outcome("hung", outcome.seconds, outcome.output, message, outcome.paused)
    if outcome.passed:  # S1033: a pause is not the check's time
        save_json(history_file, record(load_json(history_file), key, outcome.seconds - outcome.paused))
    if log and folder is not None:
        log_run(folder / f"last-run-{hook}.json", label, u, outcome, size_dependent)
    return outcome


def run_id() -> str:
    """This hook run: the hook's shell, the parent of every `run` it makes (passed on to the checks it starts)."""
    return os.environ.get("FT_GATE_RUN") or str(os.getppid())


def log_run(path: Path, label: str, usual_s: float | None, outcome: Outcome, size_dependent: bool = False) -> None:
    """Append one check to this hook run's log; a log from another run (or over an hour old) is replaced."""
    log, now = load_json(path), time.time()
    at = log.get("at")
    fresh = isinstance(at, (int, float)) and now - at < 3600
    if log.get("run") != run_id() or not isinstance(log.get("checks"), list) or not fresh:
        log = {"run": run_id(), "checks": []}
    log["at"] = now
    log["checks"].append({"label": label, "seconds": round(outcome.seconds, 3), "usual": usual_s,
                          "status": outcome.status, "size_dependent": size_dependent,
                          "paused": round(outcome.paused, 3)})
    save_json(path, log)


def report(repo: Path, hook: str) -> str:
    """This hook run's check times, each against its usual time before the run, and the total."""
    folder = state_dir(repo)
    log = load_json(folder / f"last-run-{hook}.json" if folder else None)
    checks = log.get("checks") if log.get("run") == run_id() else None
    if not isinstance(checks, list) or not checks:
        return f"{hook}: no check times recorded for this run"
    lines = [f"{hook}: check times (usual = the median of the last {N} green runs in this clone)"]
    total = total_usual = 0.0
    any_usual = False
    for c in (c for c in checks if isinstance(c, dict)):
        seconds, u = float(c.get("seconds") or 0), c.get("usual")
        total += seconds
        if isinstance(u, (int, float)):
            total_usual += float(u)
            any_usual = True
        note = f"usual {u:.1f} s" if isinstance(u, (int, float)) else "no usual yet"
        if c.get("size_dependent") is True:
            note += "; no hang limit, its time grows with its input"
        if isinstance(c.get("paused"), (int, float)) and c["paused"] > 0:
            note += f"; {c['paused']:.0f} s of it paused for memory"
        status = "" if c.get("status") == "passed" else f"  {str(c.get('status')).upper()}"
        lines.append(f"  {seconds:7.1f} s  ({note}){status}  {c.get('label', '')}")
    note = f"usual {total_usual:.1f} s, over the checks with a usual time" if any_usual else "no usual yet"
    lines.append(f"  {total:7.1f} s  ({note})  total")
    return "\n".join(lines)


def _interrupted(signum: int, _frame) -> None:
    if _Held.signals is not None:
        _Held.signals.append(signum)
        return
    raise KeyboardInterrupt(f"signal {signum}")


def stop_checks_on_signals() -> None:
    """SIGTERM and SIGHUP (a killed or closed hook) and SIGINT (Ctrl-C) raise KeyboardInterrupt, so `run_check` stops
    the check's process group on the way out: the check runs in a session of its own and gets no signal itself. Used
    by `main` and by the Stop hook (S0034 verifier round 2 F4). A signal while a check starts or stops is held
    until that is done (`_Held`, BL-0098)."""
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, _interrupted)


def main(argv: list[str]) -> int:
    repo = Path.cwd()
    if len(argv) >= 4 and argv[0] == "run":
        hook, label, cmd = argv[1], argv[2], argv[3:]
        size_dependent = cmd[0] == SIZE_DEPENDENT
        if size_dependent:
            cmd = cmd[1:]
        if not cmd:
            print(f"{hook}: {label}: no command after {SIZE_DEPENDENT}", file=sys.stderr)
            return 2
        stop_checks_on_signals()
        try:
            os.environ["FT_GATE_RUN"] = run_id()  # the report, started through `run`, sees this hook run's ID
            outcome = timed(repo, hook, label, cmd, capture=False, log=True, size_dependent=size_dependent)
        except Exception as exc:  # noqa: BLE001 (a check that did not run is a failure, never a pass)
            print(f"{hook}: {label}: the check timer failed: {exc!r}", file=sys.stderr)
            return 1
        if outcome.message:
            print(f"{hook}: {outcome.message}", file=sys.stderr)
        return 0 if outcome.passed else 1
    if len(argv) == 2 and argv[0] == "report":
        try:
            print(report(repo, argv[1]), file=sys.stderr)
        except Exception as exc:  # noqa: BLE001 (the report is information; it never fails the hook)
            print(f"{argv[1]}: no check time report: {exc!r}", file=sys.stderr)
        return 0
    print(f"usage: gate_timer.py run <hook> <label> [{SIZE_DEPENDENT}] <command...> | report <hook>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
