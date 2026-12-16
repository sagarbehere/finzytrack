"""Meta-tests for scripts/heavy_gate.py (S1000, BL-0626): at most two heavy runs at once on the machine, each started
only when the load rule holds, a crashed holder's slot freed by liveness (never by a timer), and a child of a holder
sharing its slot. Every test uses its own slot folder (`FT_HEAVY_GATE_DIR`), never the shared one."""

from __future__ import annotations

import fcntl
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import heavy_gate as hg  # noqa: E402

PY = sys.executable
REPO = Path(__file__).resolve().parents[2]
GATE = str(REPO / "scripts/heavy_gate.py")
BACKSTOP_S = 60.0  # a hang backstop only: the waits below end on their condition (BL-0098)


def wait_until(condition, what: str) -> None:
    deadline = time.monotonic() + BACKSTOP_S
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} (still after the {BACKSTOP_S:.0f} s backstop; hung?)")
        time.sleep(0.05)


def running(pid: int) -> bool:
    """Exists and is not a zombie."""
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")


class Rig(unittest.TestCase):
    """A slot folder of the test's own, quiet readings, fast readings and no minute between starts."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.folder = self.base / "gate"
        self.readings = self.base / "readings"
        self.readings.write_text("1.0 80\n")
        self.env = {**os.environ, "FT_HEAVY_GATE_DIR": str(self.folder), "FT_HEAVY_GATE_READINGS": str(self.readings),
                    "FT_HEAVY_GATE_INTERVAL_S": "0.05", "FT_HEAVY_GATE_SPACING_S": "0"}
        self.env.pop("FT_HEAVY_SLOT", None)
        self.procs: list[subprocess.Popen[str]] = []

    def tearDown(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                p.wait()
            for f in (p.stdout, p.stderr):
                if f:
                    f.close()
        self.tmp.cleanup()

    def gate(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([PY, GATE, *args], env=env or self.env, capture_output=True, text=True, check=False,
                              timeout=BACKSTOP_S)

    def start(self, *args: str, env: dict[str, str] | None = None) -> subprocess.Popen[str]:
        """The gate in a session of its own, so a test can kill its whole group."""
        p = subprocess.Popen([PY, GATE, *args], env=env or self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, start_new_session=True)
        self.procs.append(p)
        return p

    def leases(self) -> list[dict]:
        return [json.loads(f.read_text()) for f in sorted(self.folder.glob("slot-*.json"))]

    def hold(self, label: str) -> tuple[subprocess.Popen[str], Path]:
        """A run that holds a slot until its stop file appears."""
        stop = self.base / f"stop-{label}"
        code = f"import os,time\nwhile not os.path.exists({str(stop)!r}): time.sleep(0.05)"
        p = self.start("run", "--label", label, "--", PY, "-c", code)
        wait_until(lambda: any(lease["label"] == label and len(lease["pids"]) == 2 for lease in self.leases()),
                   f"{label} holds a slot")
        return p, stop

    # A gate with a fake clock and readings, in process.
    def unit(self, readings, spacing=0.0, interval=30.0):
        test = self

        class Fake(hg.Gate):
            def __init__(self) -> None:
                self.now = 1000.0
                self.reads = 0
                self.buf = io.StringIO()
                super().__init__(test.folder, read=self.read, sleep=self.sleep, clock=lambda: self.now,
                                 interval=interval, spacing=spacing, out=self.buf)

            def read(self) -> hg.Reading:
                r = readings[min(self.reads, len(readings) - 1)]
                self.reads += 1
                return hg.Reading(float(r[0]), float(r[1]), None)

            def sleep(self, s: float) -> None:
                self.now += s

            def text(self) -> str:
                return self.buf.getvalue()

        return Fake()


class TwoHoldersAtMost(Rig):
    def test_a_third_run_waits_while_two_hold_the_gate(self) -> None:
        a, stop_a = self.hold("a")
        _b, _stop_b = self.hold("b")
        marker = self.base / "third-ran"
        r = self.gate("run", "--label", "c", "--max-wait", "0.5", "--", "touch", str(marker))
        self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
        self.assertFalse(marker.exists(), "the third run started while two held the gate")
        self.assertIn("both slots are held", r.stderr)
        self.assertIn("'a'", r.stderr)  # who holds them
        self.assertRegex(r.stderr, r"waited \d+m\d+s")
        # It starts as soon as one holder ends.
        c = self.start("run", "--label", "c", "--", "touch", str(marker))
        time.sleep(0.5)
        self.assertFalse(marker.exists())
        stop_a.touch()
        a.wait(timeout=BACKSTOP_S)
        self.assertEqual(c.wait(timeout=BACKSTOP_S), 0, c.stderr.read() if c.stderr else "")
        self.assertTrue(marker.exists())

    def test_two_concurrent_acquirers_never_both_get_the_last_slot(self) -> None:
        """One slot is held; two acquirers race for the other with the claim window widened (the time between seeing
        a free slot and writing the lease). Exactly one gets it, every time."""
        _a, _ = self.hold("a")
        env = {**self.env, "FT_HEAVY_GATE_CLAIM_DELAY_S": "0.3"}
        for attempt in range(3):
            with self.subTest(attempt=attempt):
                sleepers = [subprocess.Popen(["sleep", "30"]) for _ in range(2)]
                try:
                    racers = [self.start("acquire", "--pid", str(s.pid), "--label", f"r{i}", "--max-wait", "3",
                                         env=env) for i, s in enumerate(sleepers)]
                    codes = sorted(p.wait(timeout=BACKSTOP_S) for p in racers)
                    self.assertEqual(codes, [0, hg.EXIT_STILL_WAITING], [p.stderr.read() for p in racers if p.stderr])
                    self.assertEqual(len(self.leases()), 2)
                finally:
                    for s in sleepers:
                        s.kill()
                        s.wait()
                # The winner's sleeper is dead: the next claim reclaims its slot.
                self.assertEqual(self.gate("acquire", "--pid", str(os.getpid()), "--label", "next",
                                           "--max-wait", "10").returncode, 0)
                self.assertEqual(self.gate("release", "--pid", str(os.getpid())).returncode, 0)

    def test_many_runs_never_overlap_more_than_two(self) -> None:
        log = self.base / "log"
        code = ("import os,sys,time\n"
                "open(sys.argv[1],'a').write(f'+ {time.time()}\\n'); time.sleep(0.4)\n"
                "open(sys.argv[1],'a').write(f'- {time.time()}\\n')")
        runs = [self.start("run", "--label", f"m{i}", "--", PY, "-c", code, str(log)) for i in range(6)]
        for p in runs:
            self.assertEqual(p.wait(timeout=BACKSTOP_S), 0)
        events = sorted((float(t), 1 if s == "+" else -1) for s, t in (line.split() for line in
                                                                       log.read_text().splitlines()))
        depth = peak = 0
        for _, step in sorted(events, key=lambda e: (e[0], e[1])):
            depth += step
            peak = max(peak, depth)
        self.assertEqual(len(events), 12)
        self.assertLessEqual(peak, 2)
        self.assertEqual(self.leases(), [])


class TheLoadRule(Rig):
    def test_a_run_under_high_load_waits(self) -> None:
        marker = self.base / "ran"
        for reading, words in (("20 80", "load 20.0"), ("12 80", "load 12.0"), ("1 10", "free memory 10%"),
                               ("1 29", "free memory 29%"), ("x 80", "cannot read the load"),
                               ("1 x", "cannot read free memory")):
            with self.subTest(reading=reading):
                self.readings.write_text(reading + "\n")
                r = self.gate("run", "--label", "h", "--max-wait", "0.3", "--", "touch", str(marker))
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
                self.assertFalse(marker.exists())
                self.assertIn(words, r.stderr)
        self.readings.write_text("11.9 30\n")  # the bounds: load below 12, free memory at least 30%
        self.assertEqual(self.gate("run", "--label", "h", "--", "touch", str(marker)).returncode, 0)
        self.assertTrue(marker.exists())

    def test_one_quiet_reading_is_not_enough(self) -> None:
        """Two steady readings: a quiet reading between two loud ones does not start the run."""
        g = self.unit(readings=[(20, 80), (1, 80), (20, 80), (1, 80), (1, 80)])
        lease = g.acquire([os.getpid()], "u")
        self.assertIsNotNone(lease)
        self.assertEqual(g.reads, 5)
        g.release(lease)

    def test_the_load_command_waits_without_a_slot(self) -> None:
        self.readings.write_text("20 80\n")
        self.assertEqual(self.gate("load", "--max-wait", "0.3").returncode, hg.EXIT_STILL_WAITING)
        self.readings.write_text("1 80\n")
        r = self.gate("load")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.leases(), [])

    def test_a_minute_between_two_starts(self) -> None:
        g = self.unit(readings=[(1, 80)], spacing=60)
        first = g.acquire([os.getpid()], "first")
        self.assertIsNotNone(first)
        start = g.now
        second = g.acquire([os.getpid()], "second")
        self.assertIsNotNone(second)
        self.assertGreaterEqual(g.now - start, 60)
        self.assertIn("started", g.text())  # it said why it waited

    def test_a_clock_moved_back_delays_a_start_by_a_minute_at_most(self) -> None:
        """S1000 V6: a last start recorded in the future (the clock moved back) counts a minute from now; it does not
        block every start until the clock catches up."""
        g = self.unit(readings=[(1, 80)], spacing=60)
        self.folder.mkdir(parents=True)
        (self.folder / "last-start").write_text(repr(g.now + 3600))
        start = g.now
        lease = g.acquire([os.getpid()], "after", max_wait=600)
        self.assertIsNotNone(lease)
        self.assertGreaterEqual(g.now - start, 60)  # still a minute between starts
        self.assertLessEqual(g.now - start, 120)
        self.assertIn("clock moved back", g.text())

    def test_overrides_need_a_folder_of_their_own(self) -> None:
        """The tests' fast settings never reach the shared folder."""
        env = {"FT_HEAVY_GATE_INTERVAL_S": "0", "FT_HEAVY_GATE_SPACING_S": "0", "FT_HEAVY_GATE_READINGS": "/x",
               "FT_HEAVY_GATE_CLAIM_DELAY_S": "1"}
        cfg = hg.config(env)
        self.assertEqual((cfg.folder, cfg.interval, cfg.spacing, cfg.readings, cfg.claim_delay),
                         (hg.DEFAULT_FOLDER, 30.0, 60.0, None, 0.0))
        cfg = hg.config({**env, "FT_HEAVY_GATE_DIR": "/elsewhere"})
        self.assertEqual((cfg.interval, cfg.spacing, cfg.readings), (0.0, 0.0, Path("/x")))
        self.assertFalse(str(hg.DEFAULT_FOLDER).startswith(str(REPO)))

    def test_waiting_says_why_at_the_start_and_once_a_minute(self) -> None:
        g = self.unit(readings=[(20, 80)] * 200, interval=30)
        self.assertIsNone(g.acquire([os.getpid()], "w", max_wait=600))
        lines = [ln for ln in g.text().splitlines() if "waits" in ln]
        self.assertTrue(lines and "load 20.0" in lines[0] and "waited 0m00s" in lines[0], lines)
        self.assertTrue(8 <= len(lines) <= 12, lines)  # about once a minute over ten minutes, not every reading

class Reclaim(Rig):
    def test_a_crashed_holders_slot_is_reclaimed(self) -> None:
        a, _ = self.hold("a")
        _b, _ = self.hold("b")
        os.killpg(a.pid, signal.SIGKILL)  # the gate and its command, killed outright: no release ran
        a.wait()
        self.assertEqual(len(self.leases()), 2)  # still on disk
        r = self.gate("run", "--label", "c", "--max-wait", "10", "--", "true")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("freed slot", r.stderr)

    def test_a_killed_gate_whose_command_still_runs_keeps_its_slot(self) -> None:
        a, _ = self.hold("a")
        _b, _ = self.hold("b")
        child = [p for p in self.leases()[0]["pids"] if p[0] != a.pid][0][0]
        os.kill(a.pid, signal.SIGKILL)
        a.wait()
        self.assertTrue(running(child))
        self.assertEqual(self.gate("run", "--label", "c", "--max-wait", "0.5", "--", "true").returncode,
                         hg.EXIT_STILL_WAITING)
        os.kill(child, signal.SIGKILL)
        wait_until(lambda: not running(child), "the command ended")
        self.assertEqual(self.gate("run", "--label", "c", "--max-wait", "10", "--", "true").returncode, 0)

    def test_a_gate_killed_before_its_command_is_in_the_lease_runs_no_command(self) -> None:
        """S1000 V2: the gate dies (SIGKILL, the gate alone) after starting its command and before the command's PID
        is in the lease, the window held open by a concurrent claimer holding the mutex. The command must not run
        outside every lease: either it never starts, or a third run still waits."""
        pid_file = self.base / "a-command"
        self.folder.mkdir(parents=True)
        lease_file = self.folder / "slot-1.json"
        for _attempt in range(20):  # catch the gate between its claim and holding its command
            gate = self.start("run", "--label", "a", "--", "sh", "-c", f"echo $$ > {pid_file}; exec sleep 30")
            fh = open(self.folder / "mutex", "a")
            deadline = time.monotonic() + BACKSTOP_S
            while not lease_file.exists():
                self.assertLess(time.monotonic(), deadline, "a never claimed its slot")
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)  # a concurrent claimer holds the mutex
            if len(json.loads(lease_file.read_text())["pids"]) == 1:
                break
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)  # missed: the command is already held; again
            fh.close()
            os.killpg(gate.pid, signal.SIGKILL)
            gate.wait()
            lease_file.unlink()
            pid_file.unlink(missing_ok=True)
        else:
            self.fail("the window between the claim and holding the command was never caught")
        try:
            wait_until(lambda: subprocess.run(["pgrep", "-P", str(gate.pid)], capture_output=True,
                                              check=False).returncode == 0, "the gate started its command")
            time.sleep(0.5)  # long enough for an unheld command to start
            os.kill(gate.pid, signal.SIGKILL)  # the gate alone, as `kill -9 <gate pid>` would
            gate.wait()
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
        time.sleep(0.5)
        command = int(pid_file.read_text()) if pid_file.exists() else None
        try:
            _b, _ = self.hold("b")
            r = self.gate("run", "--label", "c", "--max-wait", "1", "--", "true")
            unheld = command is not None and running(command)
            self.assertFalse(unheld and r.returncode == 0, f"a third run started while a's command ran: {r.stderr}")
            self.assertEqual(r.returncode, 0, r.stderr)  # a's slot is free: its command never ran
            self.assertIsNone(command, "the command started although its gate died before holding it")
        finally:
            if command is not None and running(command):
                os.kill(command, signal.SIGKILL)

    def test_a_reused_pid_does_not_keep_a_slot(self) -> None:
        """A lease naming a live PID with another start time is a dead holder's (the PID was reused)."""
        me = os.getpid()
        ident = hg.identity(me)
        self.assertIsNotNone(ident)
        self.folder.mkdir(parents=True)
        for i, start in ((1, ident), (2, "Thu Jan  1 00:00:00 1970")):
            (self.folder / f"slot-{i}.json").write_text(json.dumps(
                {"label": f"l{i}", "token": f"t{i}", "pids": [[me, start]], "since": 0}))
        r = self.gate("run", "--label", "c", "--max-wait", "10", "--", "true")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([lease["label"] for lease in self.leases()], ["l1"])  # the live one is kept

    def test_an_ended_holder_not_yet_reaped_does_not_keep_a_slot(self) -> None:
        """A holder that ended but whose parent has not reaped it (a zombie) is gone: its slot is freed."""
        _a, _ = self.hold("a")
        z = subprocess.Popen(["sleep", "0.3"])
        try:
            ident = hg.identity(z.pid)
            self.assertIsNotNone(ident)
            state = lambda: subprocess.run(["ps", "-o", "stat=", "-p", str(z.pid)], capture_output=True,  # noqa: E731
                                           text=True, check=False).stdout.strip()
            wait_until(lambda: state().startswith("Z"), "the holder ended, unreaped")
            (self.folder / "slot-2.json").write_text(json.dumps(
                {"label": "zombie", "token": "t", "pids": [[z.pid, ident]], "since": 0}))
            r = self.gate("run", "--label", "c", "--max-wait", "10", "--", "true")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("freed slot 2 of 'zombie'", r.stderr)
        finally:
            z.wait()

    def test_a_held_slot_is_never_freed_by_time(self) -> None:
        g = self.unit(readings=[(1, 80)])
        lease = g.acquire([os.getpid()], "old")
        g.now += 10 * 24 * 3600  # ten days later, the holder still alive
        other = g.acquire([os.getpid()], "new")
        self.assertIsNotNone(other)
        self.assertIsNone(g.acquire([os.getpid()], "third", max_wait=120))
        self.assertEqual(sorted(x["label"] for x in self.leases()), ["new", "old"])
        g.release(lease)
        g.release(other)


class Release(Rig):
    def test_released_on_success_failure_and_a_command_that_cannot_start(self) -> None:
        for cmd, code in ((["true"], 0), (["false"], 1), ([PY, "-c", "raise SystemExit(3)"], 3),
                          ([str(self.base / "no-such-command")], 127)):
            with self.subTest(cmd=cmd):
                r = self.gate("run", "--label", "x", "--", *cmd)
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertEqual(self.leases(), [])

    def test_released_on_a_signal(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig):
                a, _ = self.hold("a")
                child = [p for p in self.leases()[0]["pids"] if p[0] != a.pid][0][0]
                os.kill(a.pid, sig)
                self.assertNotEqual(a.wait(timeout=BACKSTOP_S), 0)
                self.assertEqual(self.leases(), [])  # released, not merely reclaimable
                wait_until(lambda: not running(child), "the command was stopped with its gate")

    def test_a_signal_while_waiting_leaves_nothing_behind(self) -> None:
        self.readings.write_text("20 80\n")
        marker = self.base / "ran"
        p = self.start("run", "--label", "w", "--", "touch", str(marker))
        time.sleep(0.5)
        os.kill(p.pid, signal.SIGTERM)
        self.assertNotEqual(p.wait(timeout=BACKSTOP_S), 0)
        self.assertIn("w waits", p.stderr.read() if p.stderr else "")
        self.assertFalse(marker.exists())
        self.assertEqual(self.leases(), [])

    def test_a_signal_while_the_command_is_being_started_runs_no_command(self) -> None:
        """S1000 V2: a signal that lands while the command is being started (inside `Popen`, after the fork) ends the
        gate before it knows the child: the child must not go on to run the command outside every lease."""
        marker = self.base / "ran"
        g = self.unit(readings=[(1, 80)])
        real = subprocess.Popen
        started: list[subprocess.Popen[bytes]] = []

        def popen(args, *a, **k):  # the gate's command start: the fork happens, then the signal lands
            p = real(args, *a, **k)
            if str(marker) in " ".join(map(str, args)):
                started.append(p)
                raise hg.Stop(signal.SIGTERM)
            return p

        handlers = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        try:
            with mock.patch.object(hg.subprocess, "Popen", popen):
                rc = hg._run(g, "s", None, [PY, "-c", f"open({str(marker)!r}, 'w').close()"])
        finally:
            for s, h in handlers.items():
                signal.signal(s, h)
        self.assertEqual(rc, 128 + signal.SIGTERM)
        self.assertEqual(len(started), 1)
        started[0].wait(timeout=BACKSTOP_S)
        self.assertFalse(marker.exists(), "the command ran although the gate stopped before holding it")
        self.assertEqual(self.leases(), [])

    def test_a_command_whose_lease_is_gone_does_not_start(self) -> None:
        """S1000 V2: when the gate cannot name its command in the lease (the lease is gone), the command never runs:
        it would run outside every lease."""
        marker = self.base / "ran"
        g = self.unit(readings=[(1, 80)])
        handlers = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        try:
            with mock.patch.object(g, "add_pid", return_value=False):
                rc = hg._run(g, "s", None, [PY, "-c", f"open({str(marker)!r}, 'w').close()"])
        finally:
            for s, h in handlers.items():
                signal.signal(s, h)
        self.assertEqual(rc, hg.EXIT_STILL_WAITING)
        self.assertFalse(marker.exists())
        self.assertIn("nothing started", g.text())

    def test_a_release_after_the_slot_was_retaken_frees_nothing(self) -> None:
        """S1000 V4: a holder whose slot was freed and taken by another run (a misjudged reclaim) must not free the
        new holder's lease when it releases: the token decides, not the slot number."""
        g = self.unit(readings=[(1, 80)])
        mine = g.acquire([os.getpid()], "mine")
        assert mine is not None
        (self.folder / f"slot-{mine.slot}.json").write_text(json.dumps(
            {"label": "new", "token": "0123abcd", "pids": [[os.getpid(), hg.identity(os.getpid())]], "since": 0}))
        g.release(mine)
        self.assertEqual([lease["label"] for lease in self.leases()], ["new"])

    def test_release_frees_only_the_callers_own_slot(self) -> None:
        sleeper = subprocess.Popen(["sleep", "30"])
        try:
            self.assertEqual(self.gate("acquire", "--pid", str(sleeper.pid), "--label", "s").returncode, 0)
            self.assertEqual(self.gate("release", "--pid", str(os.getpid())).returncode, 0)
            self.assertEqual(len(self.leases()), 1)
            self.assertEqual(self.gate("release", "--pid", str(sleeper.pid)).returncode, 0)
            self.assertEqual(self.leases(), [])
        finally:
            sleeper.kill()
            sleeper.wait()


class Reentrancy(Rig):
    def test_a_child_of_a_holder_shares_its_slot(self) -> None:
        """The pre-push hook run inside a gated command, with both slots full: its acquire shares the slot at once,
        and its release leaves the parent's lease alone."""
        _b, _ = self.hold("b")
        out = self.base / "nested"
        script = (f"tok=$({PY} {GATE} acquire --pid $$ --label hook --max-wait 0.3) || exit 9; "
                  f"echo \"$tok\" > {out}; {PY} {GATE} run --label inner --max-wait 0.3 -- true || exit 8; "
                  f"{PY} {GATE} release --pid $$ || exit 7; {PY} {GATE} status > {out}.status")
        r = self.gate("run", "--label", "a", "--", "bash", "-c", script)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("shares", r.stderr)
        self.assertIn("2 of 2", Path(f"{out}.status").read_text())  # the nested release freed nothing
        token = out.read_text().strip()
        self.assertRegex(token, r"^\d+:[0-9a-f]+$")
        self.assertEqual([lease["label"] for lease in self.leases()], ["b"])  # a released at its own end

    def test_a_stale_or_forged_token_does_not_share(self) -> None:
        _a, _ = self.hold("a")
        _b, _ = self.hold("b")
        real = self.leases()[0]
        for token in ("1:deadbeef", "9:" + real["token"], "garbage", ""):
            with self.subTest(token=token):
                env = {**self.env, "FT_HEAVY_SLOT": token}
                r = self.gate("run", "--label", "c", "--max-wait", "0.3", "--", "true", env=env)
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)

    def test_a_token_of_a_dead_holder_does_not_share(self) -> None:
        a, _ = self.hold("a")
        _b, _ = self.hold("b")
        lease = next(x for x in self.leases() if x["label"] == "a")
        slot = next(int(f.stem.split("-")[1]) for f in self.folder.glob("slot-*.json")
                    if json.loads(f.read_text())["label"] == "a")
        os.killpg(a.pid, signal.SIGKILL)
        a.wait()
        env = {**self.env, "FT_HEAVY_SLOT": f"{slot}:{lease['token']}"}
        r = self.gate("run", "--label", "c", "--max-wait", "10", "--", "true", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("shares", r.stderr)  # it claimed the freed slot, it did not share a dead one


class IdentityIgnoresTheCallersEnvironment(Rig):
    def test_another_tz_or_locale_does_not_free_a_live_holder(self) -> None:
        """S1000 V1 (the verifier's test): a holder's identity (its start time) reads the same whatever TZ or locale
        the reader runs under, so a gate under another one does not free live holders and start a third run."""
        _a, _ = self.hold("a")
        _b, _ = self.hold("b")
        for extra in ({"TZ": "UTC"}, {"TZ": "Asia/Kolkata"}, {"LC_ALL": "en_GB.UTF-8"}, {"LC_ALL": "de_DE.UTF-8"},
                      {"LANG": "fr_FR.UTF-8", "LC_TIME": "ja_JP.UTF-8"}):
            with self.subTest(env=extra):
                env = {**self.env, **extra}
                r = self.gate("run", "--label", "c", "--max-wait", "0.5", "--", "true", env=env)
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
                self.assertNotIn("freed slot", r.stderr)
                self.assertEqual(sorted(lease["label"] for lease in self.leases()), ["a", "b"])


class GitsEnvironment(Rig):
    def test_a_gated_command_does_not_see_gits_repository_variables(self) -> None:
        """S0229: a gate runner clears them (the pre-push hook calls the gate outside its check timer)."""
        env = {**self.env, "GIT_DIR": str(self.base / "elsewhere.git"), "GIT_WORK_TREE": str(self.base)}
        r = self.gate("run", "--label", "g", "--", PY, "-c",
                      "import os; print(sorted(k for k in os.environ if k in ('GIT_DIR', 'GIT_WORK_TREE')))", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "[]")


class Status(Rig):
    def test_status_names_the_holders(self) -> None:
        _a, _ = self.hold("backend suite")
        r = self.gate("status")
        self.assertEqual(r.returncode, 0)
        self.assertIn("backend suite", r.stdout)
        self.assertIn("1 of 2", r.stdout)


# S1002: the gate's worker count, ours first, then pytest-xdist's (`-n auto`) and vitest's own variable
VARIABLES = ("FT_HEAVY_WORKERS", "PYTEST_XDIST_AUTO_NUM_WORKERS", "VITEST_MAX_WORKERS")


class WorkerCount(Rig):
    """S1002 (BL-1002): a held slot's command gets the slot's worker count, in our variable and in each runner's own;
    nothing outside the gate sets them, so an ungated run keeps its runner's default."""

    SHOW = "import json, os; print(json.dumps({k: os.environ.get(k) for k in %r}))" % (VARIABLES,)

    def shown(self, r: subprocess.CompletedProcess[str]) -> dict[str, str | None]:
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_the_variables_are_ours_and_each_runners_own(self) -> None:
        self.assertEqual(getattr(hg, "WORKER_VARIABLES", None), VARIABLES)

    def test_the_count_is_a_slots_share_of_the_cores_at_least_one(self) -> None:
        self.assertEqual(hg.SLOTS, 2)
        workers = getattr(hg, "workers", lambda _cpus: None)
        for cpus, count in ((14, 7), (15, 7), (16, 8), (4, 2), (3, 1), (2, 1), (1, 1), (0, 1), (None, 1)):
            self.assertEqual(workers(cpus), count, cpus)

    def test_a_gated_command_gets_the_slots_count_in_every_variable(self) -> None:
        env = {**self.env, "FT_HEAVY_GATE_WORKERS": "3"}
        # a caller's own values are replaced: the slot decides, not what the caller happened to export
        env.update(dict.fromkeys(VARIABLES, "40"))
        self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)),
                         dict.fromkeys(VARIABLES, "3"))

    def test_without_an_override_the_count_is_the_machines_share(self) -> None:
        env = {k: v for k, v in self.env.items() if k not in VARIABLES}
        self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)),
                         dict.fromkeys(VARIABLES, str(max(1, (os.cpu_count() or 1) // 2))))
        r = self.gate("workers", env=env)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, str(max(1, (os.cpu_count() or 1) // 2))), r.stderr)

    def test_a_child_sharing_a_slot_gets_the_same_count(self) -> None:
        env = {**self.env, "FT_HEAVY_GATE_WORKERS": "2"}
        inner = f"import subprocess, sys; sys.exit(subprocess.call([sys.executable, {GATE!r}, 'run', '--', " \
                f"sys.executable, '-c', {self.SHOW!r}]))"
        r = self.gate("run", "--label", "outer", "--", PY, "-c", inner, env=env)
        self.assertIn("shares slot", r.stderr)
        self.assertEqual(self.shown(r), dict.fromkeys(VARIABLES, "2"))

    def test_the_workers_command_prints_the_slots_count(self) -> None:
        r = self.gate("workers", env={**self.env, "FT_HEAVY_GATE_WORKERS": "5"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "5"), r.stderr)

    def test_a_count_override_needs_a_folder_of_its_own(self) -> None:
        self.assertEqual(getattr(hg.config({"FT_HEAVY_GATE_WORKERS": "1"}), "worker_count", None),
                         max(1, (os.cpu_count() or 1) // 2))
        self.assertEqual(getattr(hg.config({"FT_HEAVY_GATE_DIR": "/x", "FT_HEAVY_GATE_WORKERS": "1"}), "worker_count",
                                 None), 1)

    def test_a_gated_xdist_run_starts_the_slots_count_of_workers_and_an_ungated_one_its_default(self) -> None:
        """Real pytest-xdist (the backend's pinned one): `-n auto` under the gate starts exactly the slot's count;
        the same command ungated starts xdist's own default."""
        python = REPO / "backend/.venv/bin/python"
        suite = self.base / "suite"
        suite.mkdir()
        out = self.base / "seen"
        out.mkdir()
        (suite / "test_w.py").write_text(
            "import os, pathlib\n"
            + "".join(f"def test_{i}():\n    pathlib.Path(os.environ['SEEN'], os.environ['PYTEST_XDIST_WORKER'])"
                      f".write_text(os.environ['PYTEST_XDIST_WORKER_COUNT'])\n" for i in range(4)))
        cmd = [str(python), "-m", "pytest", "-q", "-n", "auto", "-p", "no:cacheprovider", "--rootdir", str(suite),
               "-c", os.devnull, "--basetemp", str(self.base / "pytest"), str(suite)]
        ungated = {k: v for k, v in self.env.items() if k not in VARIABLES}
        ungated["SEEN"] = str(out)

        def counts() -> set[str]:
            found = {f.read_text() for f in out.iterdir()}
            for f in out.iterdir():
                f.unlink()
            return found

        r = self.gate("run", "--label", "xdist", "--", *cmd, env={**ungated, "FT_HEAVY_GATE_WORKERS": "2"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(counts(), {"2"})
        default = subprocess.run(
            [str(python), "-c", "import types; from xdist.plugin import pytest_xdist_auto_num_workers as f; "
             "print(f(types.SimpleNamespace(option=types.SimpleNamespace(numprocesses='auto'))))"],
            env=ungated, capture_output=True, text=True, check=True).stdout.strip()
        r = subprocess.run(cmd, env=ungated, capture_output=True, text=True, check=False, timeout=BACKSTOP_S)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(counts(), {default})


class CINotGated(unittest.TestCase):
    def test_no_workflow_sets_a_worker_variable(self) -> None:
        """@regression-guard (S1002): CI is not gated (ADR-0060): its runners keep their own defaults, so no workflow
        names the gate's variables."""
        workflows = sorted((REPO / ".github/workflows").glob("*.y*ml"))
        self.assertTrue(workflows)
        for f in workflows:
            text = f.read_text()
            for name in (*VARIABLES, "FT_HEAVY_GATE_WORKERS"):
                self.assertNotIn(name, text, f.name)


class ThePrePushHook(unittest.TestCase):
    """The hook takes one slot for its heavy part: after the mode is read, before the first heavy check, outside
    `run` (whose hang detector would read a long wait as a hang), and releases it before its last line."""

    def test_the_slot_wraps_the_heavy_part(self) -> None:
        lines = (REPO / ".githooks/pre-push").read_text().splitlines()

        def at(pattern: str) -> int:
            hits = [i for i, s in enumerate(lines) if re.search(pattern, s)]
            self.assertEqual(len(hits), 1, pattern)
            return hits[0]

        mode = at(r'mode="\$\(printf')
        acquire = at(r"heavy_gate\.py acquire")
        heavy = at(r'if \[\[ "\$mode" != "mid-slice" \]\]')
        first_heavy = at(r'run "check-script meta-tests"')
        release = at(r"heavy_gate\.py release")
        last_test = at(r'run "enforcement tests ran"')
        self.assertTrue(mode < heavy < acquire < first_heavy < last_test < release, (mode, heavy, acquire, release))
        self.assertTrue(lines[acquire].strip().startswith("if ! slot="))
        self.assertEqual([s.strip() for s in lines[acquire + 2:acquire + 5]],
                         ["exit 1", "fi", 'export FT_HEAVY_SLOT="$slot"'])
        self.assertIn("--pid $$ ", lines[acquire])
        self.assertIn("--pid $$;", lines[release])
        # S1002 (BL-1002): right after the slot, the hook exports the slot's worker count in exactly the gate's
        # variables, before the first heavy check
        count = at(r"heavy_gate\.py workers")
        self.assertTrue(count > acquire + 4 and all(s.strip().startswith("#") for s in lines[acquire + 5:count]))
        self.assertEqual([s.strip() for s in lines[count:count + 4]], [
            'if ! workers="$(python3 scripts/heavy_gate.py workers)"; then',
            'echo "pre-push: refused: no heavy-run worker count (scripts/heavy_gate.py)" >&2', "exit 1", "fi"])
        export = lines[count + 4].strip()
        self.assertEqual(export, "export " + " ".join(f'{v}="$workers"' for v in VARIABLES))
        self.assertLess(count + 4, first_heavy)


if __name__ == "__main__":
    unittest.main()
