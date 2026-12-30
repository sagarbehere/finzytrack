"""One engine's process group: our signal, the drain before the reap, and "no live member" per OS (S0057; listing
restored in S0075, ADR-0068 note of 2026-11-01; `design/specs/engine-jobs.md` §5.2; review 4 M5, review 5 M3).

Written from the spec:
- "Each engine leads its own process group ... Our end signals the whole group, so a plugin's child processes go too
  and cannot outlive their engine." (A `flock` lock, the engine lock included, is shared with every child that
  inherited its descriptor.)
- The drain: hold the exited leader unreaped (`waitid(P_PID, pid, WEXITED | WNOWAIT)`) so its group id cannot be
  reused; signal the group until it has **no live member**; then reap it. After the reap no signal is sent to that
  group: its id may already belong to another program.
- "No live member", per OS: macOS: no process but the held leader is listed in the group (libproc), a member whose
  status reads zombie not counted (BL-0158), an exiting member counted; Linux: no process in `/proc` has that group
  id in a state other than `Z`.
- One signal is not enough on macOS: a member forked while the group's SIGKILL is delivered is missed by it (S0073
  verifier r1 F1, red team r1 F1/F2; BL-0190).
- "A process that cannot be ended (stuck in the kernel ...) keeps the engine slot and its locks until it ends."
"""

from __future__ import annotations

import contextlib
import faulthandler
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Generator, Iterator
from pathlib import Path

import pytest

from app.platform.adapters.engine_group import (
    EngineGroup,
    PosixGroupOps,
    Reaped,
    is_exit_report,
    live_member_in_group_listing,
    live_member_in_proc,
    proc_stat_group,
    status_reads_zombie,
)
from tests.windows_pending import POSIX_SUPERVISION

if sys.platform == "win32":
    raise pytest.skip.Exception(POSIX_SUPERVISION, allow_module_level=True)

import fcntl
import signal

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX; Windows: test_engine_windows.py"),
    pytest.mark.needs_process_control,  # BL-0309: its children need a group kill or `ps` (tests/process_control.py)
]

DEADLINE = 20.0
HANG_GUARD = 15 * DEADLINE  # the test's own hang detector (below), far above its longest wait (a bytecode fill)


@pytest.fixture(autouse=True)
def hang_guard() -> Iterator[None]:
    """Since S0057 the client has no time limits (engine-jobs §5.4), so a check that misses what it should catch (a
    violation, an end) would leave its test waiting for ever. This guard is the test's, not the product's: after
    `HANG_GUARD` seconds it ends the test process with every thread's traceback, which names the hung test (with
    xdist, the worker's crash names it too)."""
    faulthandler.dump_traceback_later(HANG_GUARD, exit=True)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


PGID = 4242


# -- "No live member", per OS, as pure decisions --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("listing", "live"),
    [
        ([PGID], False),  # the leader held as a zombie, nothing else: the drain ends
        ([], False),
        ([PGID, PGID + 7], True),  # another member is still in the process table, alive, exiting or a zombie
        ([PGID + 7], True),
        (None, True),  # the listing failed: keep draining, never reap on a guess
    ],
)
def test_macos_only_the_held_leader_left_in_the_group_listing_means_no_live_member(
    listing: list[int] | None, live: bool
) -> None:
    """Found in S0057's push: macOS answers `killpg(pgid, 0)` with EPERM not only when the held zombie leader is the
    group's only member (review 5's spike) but also while a SIGKILLed member is still exiting with its files, and its
    `flock` locks, open (36 of 40 runs). So "no live member" on macOS is: no process but the held leader is listed in
    the group (libproc `proc_listpids(PROC_PGRP_ONLY)`): an exiting member, or a zombie its new parent has not reaped
    yet, is still there."""
    assert live_member_in_group_listing(listing, PGID, frozenset()) is live


@pytest.mark.parametrize(
    ("listing", "zombies", "live"),
    [
        ([PGID, PGID + 7], {PGID + 7}, False),  # a zombie member whose parent left the group (BL-0158): files closed
        ([PGID, PGID + 7, PGID + 8], {PGID + 7}, True),  # one zombie, one member still alive or exiting
        ([PGID, PGID + 8], {PGID + 7}, True),  # a zombie read for another pid does not hide a listed member
        (None, {PGID + 7}, True),  # the listing failed: still live
    ],
)
def test_macos_a_listed_member_whose_status_reads_zombie_is_not_live(
    listing: list[int] | None, zombies: set[int], live: bool
) -> None:
    """BL-0158: a member that is already a zombie (files closed, locks free) whose parent left the group and never
    reaps it stays listed in the group; it must not keep the drain going. Only a status read as zombie excludes a
    member: an exiting member (status not yet zombie) still counts."""
    assert live_member_in_group_listing(listing, PGID, frozenset(zombies)) is live


@pytest.mark.parametrize(
    ("entries", "live"),
    [
        ([], False),
        ([(PGID, "Z")], False),  # the leader held as a zombie, nothing else: the drain ends
        ([(PGID, "Z"), (PGID, "S")], True),  # a zombie leader and a live grandchild: the drain goes on
        ([(PGID, "Z"), (PGID, "D")], True),  # a member stuck in the kernel is live
        ([(PGID, "Z"), (PGID, "R"), (PGID + 1, "S")], True),
        ([(PGID + 1, "S"), (1, "R")], False),  # other groups do not count
        ([(PGID, "Z"), (PGID, "X")], True),  # any state but Z counts as live
    ],
)
def test_linux_only_non_zombie_members_of_the_group_are_live(entries: list[tuple[int, str]], live: bool) -> None:
    assert live_member_in_proc(entries, PGID) is live


@pytest.mark.parametrize(
    ("text", "group"),
    [
        ("123 (python3) S 1 4242 4242 0 -1 4194560", (4242, "S")),
        ("124 (a b) c) (d) Z 1 77 77 0", (77, "Z")),  # a command name with spaces and parentheses
    ],
)
def test_a_proc_stat_line_gives_the_group_and_the_state(text: str, group: tuple[int, str]) -> None:
    assert proc_stat_group(text) == group


# -- The drain over a fake group port ---------------------------------------------------------------------------------


class FakeOps:
    """Records every call in order; `live` says how many probes find a live member before none is left."""

    def __init__(self, live: int = 0, *, stuck: bool = False, reap: Callable[[], Reaped] | None = None) -> None:
        self.calls: list[str] = []
        self._live = live
        self._stuck = stuck
        self._reap = reap
        self.leader_exited_event = threading.Event()
        self.leader_exited_event.set()
        self.exit_code: int | None = 3

    def kill_group(self, pgid: int) -> None:
        self.calls.append(f"kill {pgid}")

    def wait_leader(self, pid: int) -> None:
        self.leader_exited_event.wait()
        self.calls.append(f"wait_leader {pid}")

    def leader_exited(self, pid: int) -> bool:
        return self.leader_exited_event.is_set() and "wait_leader" in " ".join(self.calls)

    def exit_status(self, pid: int) -> int | None:
        self.calls.append(f"exit_status {pid}")
        return self.exit_code

    def live_member(self, pgid: int) -> bool:
        self.calls.append(f"probe {pgid}")
        if self._stuck:
            return True
        if self._live > 0:
            self._live -= 1
            return True
        return False

    def reap(self, pid: int) -> Reaped:
        self.calls.append(f"reap {pid}")
        return self._reap() if self._reap else Reaped(returncode=-9, max_rss_kib=1024)

    def pause(self, seconds: float) -> None:
        assert seconds > 0
        self.calls.append("pause")
        if self._stuck and self.calls.count("pause") >= 50:
            raise StopDraining


class StopDraining(Exception):
    """Ends a drain that would go on for ever (a stuck member), so the test can look at what it did."""


def test_the_leader_is_held_before_the_group_is_drained_and_reaped_last() -> None:
    ops = FakeOps(live=2)
    group = EngineGroup(ops, PGID)
    reaped = group.drain()
    assert reaped == Reaped(returncode=-9, max_rss_kib=1024)
    assert ops.calls[0] == f"wait_leader {PGID}"
    assert ops.calls[-1] == f"reap {PGID}"
    probes = [c for c in ops.calls if c.startswith("probe")]
    assert len(probes) == 3  # two with a live member, then none
    last_probe = len(ops.calls) - 1 - ops.calls[::-1].index(f"probe {PGID}")
    assert all(not c.startswith("kill") for c in ops.calls[last_probe:]), "a signal after no live member was found"
    first_kill = ops.calls.index(f"kill {PGID}")
    assert first_kill > 0  # never before the leader was held
    assert group.exited.is_set()
    assert group.reaped


def test_the_drain_reads_the_leaders_exit_before_its_first_signal() -> None:
    """BL-0094 (failure-modes E4): how the engine ended is the held leader's own exit, read once it has exited and
    before the drain signals the group, so the drain's own SIGKILL can never be taken for it; it is then known
    without reaping (`exit_status`), while the drain goes on."""
    ops = FakeOps(live=1)
    group = EngineGroup(ops, PGID)
    assert group.exit_status() is None, "an exit read before the leader has exited"
    group.drain()
    read = ops.calls.index(f"exit_status {PGID}")
    assert ops.calls.index(f"wait_leader {PGID}") < read < ops.calls.index(f"kill {PGID}")
    assert group.exit_status() == 3
    assert ops.calls.count(f"exit_status {PGID}") == 1, "the drain's reading is kept, never asked again after it"


def test_an_exit_read_before_the_reaper_sees_it_asks_the_os() -> None:
    """The client may look before the reaper thread has seen the exit (S0057's "noticed before its reaper sees it"):
    a leader that has exited is asked directly, without waiting and without reaping."""
    ops = FakeOps()
    ops.calls.append(f"wait_leader {PGID}")  # the OS says it has exited; the drain has not run
    group = EngineGroup(ops, PGID)
    assert group.exit_status() == 3
    assert f"reap {PGID}" not in ops.calls


def test_a_leader_that_exited_on_its_own_is_drained_too() -> None:
    """A crashed engine's plugin children are ended the same way (S0053 decision: the code is stricter than the
    model's `CrashEng`)."""
    ops = FakeOps(live=1)
    EngineGroup(ops, PGID).drain()
    assert f"kill {PGID}" in ops.calls


def test_no_signal_is_sent_after_the_reap() -> None:
    ops = FakeOps()
    group = EngineGroup(ops, PGID)
    assert group.signal() is True
    group.drain()
    before = list(ops.calls)
    assert group.signal() is False  # an end requested after the reap signals nothing
    assert ops.calls == before


def test_no_signal_is_sent_while_the_reap_is_under_way() -> None:
    """Once the drain found no live member it reaps; from that moment no signal goes out, even when the reap itself
    never returns (a fake reap that blocks)."""
    release = threading.Event()
    ops = FakeOps(reap=lambda: (release.wait(), Reaped(0, 0))[1])
    group = EngineGroup(ops, PGID)
    t = threading.Thread(target=group.drain, daemon=True)
    t.start()
    assert wait_until(lambda: f"reap {PGID}" in ops.calls)
    calls = list(ops.calls)
    assert group.signal() is False
    assert ops.calls == calls
    release.set()
    t.join(DEADLINE)


def test_a_member_that_never_ends_keeps_the_drain_going_and_the_leader_unreaped() -> None:
    ops = FakeOps(stuck=True)
    with pytest.raises(StopDraining):
        EngineGroup(ops, PGID).drain()
    assert f"reap {PGID}" not in ops.calls
    assert ops.calls.count(f"kill {PGID}") >= 50  # it keeps signalling while a member lives


def test_our_signal_before_the_leader_exited_reaches_the_group_once() -> None:
    ops = FakeOps()
    ops.leader_exited_event.clear()
    group = EngineGroup(ops, PGID)
    assert group.signal() is True
    assert ops.calls == [f"kill {PGID}"]
    assert not group.exited.is_set()


# -- On real processes ------------------------------------------------------------------------------------------------

LEADER = r"""
import fcntl, os, subprocess, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"], pass_fds=(fd,))
print(child.pid, flush=True)
time.sleep(3600)
"""


def wait_until(cond: Callable[[], bool], timeout: float = DEADLINE) -> bool:
    step = threading.Event()
    end = threading.Event()
    timer = threading.Timer(timeout, end.set)
    timer.start()
    try:
        while not end.is_set():
            if cond():
                return True
            step.wait(0.02)
        return cond()
    finally:
        timer.cancel()


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return True
    return False


def lock_free(path: Path) -> bool:
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    finally:
        os.close(fd)


def group_members(pgid: int) -> list[tuple[int, str]]:
    """Every process `ps` lists in the group `pgid`, with its state letters."""
    out = subprocess.run(["/bin/ps", "-A", "-o", "pid=,pgid=,stat="], capture_output=True, text=True, check=True).stdout
    members: list[tuple[int, str]] = []
    for line in out.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1] == str(pgid):
            members.append((int(fields[0]), fields[2]))
    return members


ENDED_STATES = ("Z", "X")  # a zombie, and (Linux) a zombie being reaped: each closed its files before it became one


def alive_members(pgid: int) -> list[tuple[int, str]]:
    """The members of `pgid` that may still run or hold a file: every state but zombie and dead (BL-1005)."""
    return [(pid, stat) for pid, stat in group_members(pgid) if not stat.startswith(ENDED_STATES)]


def test_alive_members_counts_neither_a_zombie_nor_a_dead_member(monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-1005: on Linux a zombie that its parent (init, for a member whose parent died with the group) is reaping
    reads `X` (dead) for a moment before it leaves `/proc`; it closed its files before it became a zombie. Both
    sightings of "1 members outlived the drain" on CI were such a member (`[(11840, 'X')]`, `[(12967, 'X')]`). A
    member in any other state (running, sleeping, in the kernel, stopped, exiting on macOS) still counts."""
    listing = "\n".join(
        [
            "  100   100 Ss",  # the leader, alive
            "  101   100 Z",  # a zombie
            "  102   100 X",  # a reaped zombie not yet gone (Linux)
            "  103   100 R+",
            "  104   100 D",
            "  105   100 T",
            "  106   100 SE",  # macOS: exiting, its files may still be open
            "  107   200 S",  # another group
            "",
        ]
    )

    def ps(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["/bin/ps"], 0, stdout=listing, stderr="")

    monkeypatch.setattr(subprocess, "run", ps)
    assert alive_members(100) == [(100, "Ss"), (103, "R+"), (104, "D"), (105, "T"), (106, "SE")]


SENTINEL = "import time; time.sleep(3600)"


@contextlib.contextmanager
def our_group(script: str, *args: str) -> Generator[tuple[subprocess.Popen[str], subprocess.Popen[bytes]]]:
    """A group this test starts (its leader runs `script`), and a sentinel member that the test starts in it and does
    not reap before the clean-up has ended (S0075 verifier r1 F2; "never signal a process you did not start"). A
    group id stays taken while any process, a zombie included, still has it, so while the sentinel is unreaped the id
    cannot pass to another program: the clean-up's group signals reach only this test's processes, also after the
    drain has reaped the leader and when no other member is left. The drain kills the sentinel with the rest; as a
    zombie whose parent (this test) is outside the group it does not count as a live member (BL-0158), so it does
    not change what the drain decides. The leader joins a new group in this test's session (`process_group=0`), not
    a new session as the engine does, since a process can join only a group of its own session; the drain does not
    look at sessions. Clean-up: signal the group until no member of it is alive, then reap the sentinel; nothing
    is signalled after that."""
    leader = subprocess.Popen(  # noqa: S603 (this interpreter with a fixed script)
        [sys.executable, "-I", "-c", script, *args],
        stdin=subprocess.PIPE,  # inherited by its children: one that left the group can be told to end by its EOF
        stdout=subprocess.PIPE,
        text=True,
        process_group=0,
    )
    sentinel: subprocess.Popen[bytes] | None = None
    try:
        sentinel = subprocess.Popen([sys.executable, "-I", "-c", SENTINEL], process_group=leader.pid)  # noqa: S603
        assert os.getpgid(sentinel.pid) == leader.pid
        yield leader, sentinel
    finally:
        if sentinel is None:  # it did not start: the leader, our child and unreaped (nothing drained it), keeps the id
            os.kill(leader.pid, signal.SIGKILL)
        # Until the reaps below an unreaped child of ours keeps the id: the sentinel, or the leader killed just above.
        # A leader not drained yet goes with the group signals below.

        def ended() -> bool:
            if not alive_members(leader.pid):
                return True
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(leader.pid, signal.SIGKILL)
            return False

        cleaned = wait_until(ended)
        if sentinel is not None:
            sentinel.wait()  # dead (the last group signal reached it): the reap, after which nothing is signalled
        if leader.returncode is None:
            leader.wait()
        assert leader.stdin is not None
        assert leader.stdout is not None
        leader.stdin.close()
        leader.stdout.close()
        assert cleaned, f"the group {leader.pid} still had live members at the clean-up's end"


def test_a_child_holding_a_lock_is_ended_with_the_leader_and_the_lock_is_free(tmp_path: Path) -> None:
    lock = tmp_path / "ledger.lock"
    with our_group(LEADER, str(lock)) as (leader, _):
        assert leader.stdout is not None
        child = int(leader.stdout.readline())
        assert os.getpgid(leader.pid) == leader.pid
        assert os.getpgid(child) == leader.pid
        assert not lock_free(lock)
        group = EngineGroup(PosixGroupOps(), leader.pid)
        assert group.signal() is True
        reaped = group.drain()
        leader.returncode = reaped.returncode  # reaped by the drain, as the client does
        assert reaped.returncode == -signal.SIGKILL
        assert gone(child) or wait_until(lambda: gone(child))
        assert lock_free(lock), "the lock outlived the drained group"


def test_a_group_whose_only_member_is_the_held_zombie_leader_has_no_live_member() -> None:
    """macOS: only the held leader left in the group's listing; Linux: no member in `/proc` but zombies. Either way
    the drain ends. (macOS still answers `killpg(pgid, 0)` with EPERM here, which the spec's §5.2 no longer relies
    on.)"""
    leader = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(3600)"], start_new_session=True)
    ops = PosixGroupOps()
    try:
        assert ops.live_member(leader.pid) is True
        os.kill(leader.pid, signal.SIGKILL)
        ops.wait_leader(leader.pid)  # held, unreaped
        assert ops.live_member(leader.pid) is False
        if sys.platform == "darwin":
            with pytest.raises(PermissionError):
                os.killpg(leader.pid, 0)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(leader.pid, signal.SIGKILL)  # a failed assert ends here at once, not in a reap of a live leader
        leader.returncode = ops.reap(leader.pid).returncode


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS status read; Linux reads `/proc`")
def test_macos_only_a_zombie_reads_as_zombie() -> None:
    """BL-0158: a member is excluded only when its status reads zombie (its files are closed); a running, sleeping or
    stopped process, or a pid that is gone, is not, so it keeps the drain going."""
    sleeper = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(3600)"])
    try:
        assert wait_until(lambda: not status_reads_zombie(sleeper.pid))
        assert status_reads_zombie(sleeper.pid) is False  # asleep
        os.kill(sleeper.pid, signal.SIGSTOP)
        assert status_reads_zombie(sleeper.pid) is False  # stopped
        os.kill(sleeper.pid, signal.SIGKILL)
        assert wait_until(lambda: status_reads_zombie(sleeper.pid)), "an exited, unreaped child is a zombie"
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(sleeper.pid, signal.SIGKILL)
        sleeper.wait()
    assert status_reads_zombie(sleeper.pid) is False  # reaped: gone
    assert status_reads_zombie(os.getpid()) is False  # running


def test_only_an_end_is_an_exit_report() -> None:
    assert all(is_exit_report(code) for code in (os.CLD_EXITED, os.CLD_KILLED, os.CLD_DUMPED))
    assert not any(is_exit_report(code) for code in (os.CLD_STOPPED, os.CLD_CONTINUED, os.CLD_TRAPPED))


def test_a_frozen_leader_is_not_taken_for_an_exited_one() -> None:
    """macOS answers `waitid(WEXITED | WNOWAIT)` for a stopped child too (found in S0057): a frozen engine (SIGSTOP)
    must not be drained and reaped as if it had ended."""
    leader = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(3600)"], start_new_session=True)
    ops = PosixGroupOps()
    waited = threading.Event()
    try:
        os.kill(leader.pid, signal.SIGSTOP)
        t = threading.Thread(target=lambda: (ops.wait_leader(leader.pid), waited.set()), daemon=True)
        t.start()
        assert not waited.wait(0.5), "a stopped leader was taken for an exited one"
        assert ops.leader_exited(leader.pid) is False
        assert ops.live_member(leader.pid) is True
        os.kill(leader.pid, signal.SIGKILL)
        assert waited.wait(DEADLINE)
    finally:
        os.kill(leader.pid, signal.SIGKILL)
        leader.returncode = ops.reap(leader.pid).returncode


@pytest.mark.parametrize(
    ("code", "returncode"),
    [("import sys; sys.exit(3)", 3), ("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", -9)],
)
def test_a_real_leaders_exit_is_its_own_after_the_drains_signals(code: str, returncode: int) -> None:
    """BL-0094: a leader that exited with a code keeps that code though the drain then signals its group with SIGKILL;
    one killed by SIGKILL says the signal. Read without reaping, and the reap agrees."""
    leader = subprocess.Popen([sys.executable, "-I", "-c", code], start_new_session=True)  # noqa: S603 (fixed argv)
    group = EngineGroup(PosixGroupOps(), leader.pid)
    reaped = group.drain()
    leader.returncode = reaped.returncode
    assert group.exit_status() == returncode
    assert reaped.returncode == returncode


def test_after_a_drain_no_member_holds_a_lock_any_more(tmp_path: Path) -> None:
    """§5.2: once the drain finds no live member, nothing of the group still holds the ledger lock its member
    inherited. The leader alone is killed first (a crash), so the child is ended by the drain itself; repeated,
    since the old macOS probe let the lock outlive the drain in most runs."""
    for i in range(20):
        lock = tmp_path / f"ledger-{i}.lock"
        with our_group(LEADER, str(lock)) as (leader, _):
            assert leader.stdout is not None
            leader.stdout.readline()
            os.kill(leader.pid, signal.SIGKILL)
            reaped = EngineGroup(PosixGroupOps(), leader.pid).drain()
            leader.returncode = reaped.returncode
            assert lock_free(lock), f"run {i}: the lock outlived the drain"


# -- Members that one signal misses, and a zombie the drain must not wait for (S0075; BL-0190, BL-0158) ---------------

RUNS = 10  # one signal missed a forking member in 9 of 10 and 26 of 30 runs (S0073 verifier r1): 10 runs fail it

FORKER = r"""
import os, sys, time
while True:  # a plugin helper that forks workers in a loop; each worker keeps every descriptor its parent had
    if os.fork() == 0:
        time.sleep(30)  # bounded, so a member that escaped a broken drain still ends by itself
        os._exit(0)
    try:
        while os.waitpid(-1, os.WNOHANG)[0]:
            pass
    except ChildProcessError:
        pass
"""

FORKING_LEADER = r"""
import fcntl, os, subprocess, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)  # close-on-exec, as the engine opens its lock
fcntl.flock(fd, fcntl.LOCK_EX)
inherit = sys.argv[2] == "lock"
subprocess.Popen([sys.executable, "-I", "-c", sys.argv[3]], pass_fds=(fd,) if inherit else ())
print("ready", flush=True)
time.sleep(3600)
"""


@pytest.mark.parametrize("inherit", ["lock", "no lock"])
def test_a_member_forking_in_a_loop_does_not_outlive_the_drain(tmp_path: Path, inherit: str) -> None:
    """BL-0190 (must not pass on the one-signal drain): on macOS one `killpg(SIGKILL)` misses a member forked while it
    is delivered. With the inherited engine lock such a survivor would hold it until a reboot; without it (a
    `subprocess` child, close-on-exec), it would run beside the next engine. After `drain()` no process of the group
    is alive (a zombie its parent reaps is not), and the lock is free at once."""
    for i in range(RUNS):
        lock = tmp_path / f"engine-{i}.lock"
        with our_group(FORKING_LEADER, str(lock), inherit, FORKER) as (leader, _):
            assert leader.stdout is not None
            assert leader.stdout.readline() == "ready\n"
            # the leader, the sentinel, the forker and at least two of its workers
            assert wait_until(lambda p=leader.pid: len(alive_members(p)) > 4), "the forker did not start forking"
            os.kill(leader.pid, signal.SIGKILL)  # the engine crashes by itself, mid-fork of its plugin's helper
            leader.returncode = EngineGroup(PosixGroupOps(), leader.pid).drain().returncode
            survivors = alive_members(leader.pid)
            held = not lock_free(lock)
            assert not survivors, f"run {i}: {len(survivors)} members outlived the drain"
            assert not held, f"run {i}: the lock outlived the drain"
        assert wait_until(lambda p=leader.pid: not group_members(p)), f"run {i}: the group was not cleaned up"


LOCK_LEADER = r"""
import fcntl, os, subprocess, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
child = subprocess.Popen(
    [sys.executable, "-I", "-c", *sys.argv[2:]], pass_fds=(fd,), stdout=subprocess.PIPE, text=True
)  # the member: holds the lock it inherited; its first line is passed on
print(child.stdout.readline().strip(), flush=True)
time.sleep(3600)
"""

LEAVER = r"""
import os, sys, time
grandchild = os.fork()
if grandchild == 0:
    time.sleep(3600)  # in the engine's group, holding the inherited lock
    os._exit(0)
for fd in range(3, 64):  # the lock goes with the grandchild only
    try:
        os.close(fd)
    except OSError:
        pass
os.setsid()  # leaves the engine's group and never reaps its child
print(os.getpid(), grandchild, flush=True)
sys.stdin.read()  # until the test closes the pipe: it then ends without a signal from the test (F2)
"""


def test_a_zombie_member_whose_parent_left_the_group_does_not_keep_the_drain_going(tmp_path: Path) -> None:
    """@regression-guard (S0075: it passes on the one-signal base, which lists no member; it must not pass on a
    listing without the zombie exclusion, as dfe3aee8's). BL-0158: a plugin child forks a grandchild, `setsid()`s and
    never reaps it. After the group SIGKILL the
    grandchild is a zombie in the group (files closed) whose parent lives outside it; the drain ends and the lock is
    free. Without the zombie exclusion the macOS drain would wait for as long as that parent lives."""
    lock = tmp_path / "engine.lock"
    with our_group(LOCK_LEADER, str(lock), LEAVER) as (leader, sentinel):
        assert leader.stdout is not None
        leaver, grandchild = (int(x) for x in leader.stdout.readline().split())
        drained = threading.Event()
        try:
            assert os.getpgid(leaver) != leader.pid
            assert os.getpgid(grandchild) == leader.pid
            os.kill(leader.pid, signal.SIGKILL)
            group = EngineGroup(PosixGroupOps(), leader.pid)

            def drain() -> None:
                leader.returncode = group.drain().returncode
                drained.set()

            threading.Thread(target=drain, daemon=True).start()
            assert drained.wait(DEADLINE), "a zombie member kept the drain going"
            members = [(pid, stat) for pid, stat in group_members(leader.pid) if pid != sentinel.pid]
            assert [pid for pid, _ in members] == [grandchild], members
            assert members[0][1].startswith("Z"), "the grandchild should be a zombie its parent never reaps"
            assert lock_free(lock), "the lock outlived the drain"
        finally:
            assert leader.stdin is not None
            leader.stdin.close()  # the leaver reads EOF and ends; its zombie child goes to launchd and is reaped
    assert wait_until(lambda: not group_members(leader.pid)), "the group was not cleaned up"


EXITING_RUNS = 3
BIG_MIB = 256  # its exit takes about 6 ms after SIGKILL here (64 MiB: 2 to 8 ms, 1 GiB: 20 to 27 ms), far longer
# than a drain round's signal and listing; small enough for a test machine, and xdist runs this test in one worker

BIG_MEMBER = r"""
import sys, time
memory = bytearray(int(sys.argv[1]) * 1024 * 1024)
for i in range(0, len(memory), 4096):  # touch every page, so that the exit has them to give back
    memory[i] = 1
print("ready", flush=True)
time.sleep(60)  # bounded, so a member that escaped a broken drain still ends by itself
"""


def test_an_exiting_member_still_holding_the_lock_keeps_the_drain_going(tmp_path: Path) -> None:
    """BL-0158's other half (S0075 verifier r1 F1; §5.2 "a member still exiting ... counts"): a member that is
    exiting but not a zombie yet may still hold its files, the inherited engine lock included; on macOS its status
    reads exiting (`P_WEXIT`) with `p_stat` still running until the kernel has closed them. The leader crashes, then
    `drain()`; the lock must be free at the reap. A member with a large address space takes milliseconds to exit,
    so a drain that excluded an exiting member as if it were a zombie would reap while the lock is held."""
    for i in range(EXITING_RUNS):
        lock = tmp_path / f"engine-{i}.lock"
        with our_group(LOCK_LEADER, str(lock), BIG_MEMBER, str(BIG_MIB)) as (leader, _):
            assert leader.stdout is not None
            assert leader.stdout.readline() == "ready\n"
            os.kill(leader.pid, signal.SIGKILL)
            leader.returncode = EngineGroup(PosixGroupOps(), leader.pid).drain().returncode
            assert lock_free(lock), f"run {i}: the drain reaped while an exiting member held the lock"
