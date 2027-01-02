"""Meta-tests for scripts/heavy_gate.py (S1000, BL-0626; S1033): at most three heavy runs at once on the machine, each
started only when the load rule holds, a crashed holder's slot freed by liveness (never by a timer), a child of a holder
sharing its slot, and (S1033) the machine log and the watchdog that pauses the newest holder when memory runs short.
Every test uses its own slot folder (`FT_HEAVY_GATE_DIR`), never the shared one."""

from __future__ import annotations

import fcntl
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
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
        self.readings.write_text("0.5 80\n")  # S1080 fix round 1: idle (under one core of ungated load)
        self.env = {**os.environ, "FT_HEAVY_GATE_DIR": str(self.folder), "FT_HEAVY_GATE_READINGS": str(self.readings),
                    "FT_HEAVY_GATE_INTERVAL_S": "0.05", "FT_HEAVY_GATE_SPACING_S": "0",
                    "FT_HEAVY_GATE_MONITOR": "0",  # S1033: the monitor only in the tests that are about it
                    "FT_HEAVY_GATE_CPUS": "14",  # S1080: a fake core count (the owner's Mac), never the machine's
                    # S1080 fix round 1: a fixed count, so the tests of slots and pauses fill all three; the share's
                    # own tests take it out (`share_env`)
                    "FT_HEAVY_GATE_WORKERS": "4"}
        self.env.pop("FT_HEAVY_SLOT", None)
        self.procs: list[subprocess.Popen[str]] = []

    def tearDown(self) -> None:
        """S1056 (BL-1158): first the gates (so no holder starts another monitor), then whatever else writes into the
        slot folder (`stop_writers`), then the folder: renamed before it is removed, so a writer no one could name (a
        monitor past its marker's removal, or one a holder launched just before it was killed) cannot add a file while
        the tree is removed. Nothing writes by that path once it is renamed: the monitor never makes the folder
        (`mutex(create=False)`, and since S1056's fix round 1 also its last `resume_all`) and ends once it is gone."""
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
        self.stop_writers()
        if self.folder.is_dir():
            os.rename(self.folder, self.base / "gate.removed")
        self.tmp.cleanup()

    def stop_writers(self) -> None:
        """What else the rig started that writes into the slot folder: nothing here (no monitor; `TheMonitor`)."""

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

    def share_env(self) -> dict[str, str]:
        """The rig's environment with no fixed worker count (the share decides) and none of the runners' variables."""
        return {k: v for k, v in self.env.items() if k not in ("FT_HEAVY_GATE_WORKERS", "FT_HEAVY_WORKERS",
                                                                  "PYTEST_XDIST_AUTO_NUM_WORKERS",
                                                                  "VITEST_MAX_WORKERS")}

    def hold(self, label: str, env: dict[str, str] | None = None) -> tuple[subprocess.Popen[str], Path]:
        """A run that holds a slot until its stop file appears."""
        stop = self.base / f"stop-{len(self.procs)}"
        code = f"import os,time\nwhile not os.path.exists({str(stop)!r}): time.sleep(0.05)"
        p = self.start("run", "--label", label, "--", PY, "-c", code, env=env)
        wait_until(lambda: any(lease["label"] == label and len(lease["pids"]) == 2 for lease in self.leases()),
                   f"{label} holds a slot")
        return p, stop

    def fill(self, *labels: str) -> list[tuple[subprocess.Popen[str], Path]]:
        """Runs holding these slots, in this order."""
        return [self.hold(label) for label in labels]

    # A gate with a fake clock and readings, in process.
    def unit(self, readings, spacing=0.0, interval=30.0, cpus=14, fixed_workers: int | None = 4):
        """An in-process gate; a fixed count of 4 unless a test asks for the share itself (`fixed_workers=None`),
        so the tests of slots, spacing and pauses claim as many times as they need (S1080 fix round 1)."""
        test = self

        class Fake(hg.Gate):
            def __init__(self) -> None:
                self.now = 1000.0
                self.reads = 0
                self.buf = io.StringIO()
                super().__init__(test.folder, read=self.read, sleep=self.sleep, clock=lambda: self.now,
                                 interval=interval, spacing=spacing, out=self.buf, monotonic=lambda: self.now,
                                 cpus=cpus, fixed_workers=fixed_workers)

            def read(self) -> hg.Reading:
                r = readings[min(self.reads, len(readings) - 1)]
                self.reads += 1
                return hg.Reading(float(r[0]), float(r[1]), None)

            def sleep(self, s: float) -> None:
                self.now += s

            def text(self) -> str:
                return self.buf.getvalue()

        return Fake()


class ThreeHoldersAtMost(Rig):
    def test_the_gate_has_three_slots(self) -> None:
        """S1033 (owner, 2026-12-25: "maybe we go up to 3 heavy lanes instead of 2")."""
        self.assertEqual(hg.SLOTS, 3)

    def test_a_fourth_run_waits_while_three_hold_the_gate(self) -> None:
        (a, stop_a), _b, _c = self.fill("a", "b", "c")
        marker = self.base / "fourth-ran"
        r = self.gate("run", "--label", "d", "--max-wait", "0.5", "--", "touch", str(marker))
        self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
        self.assertFalse(marker.exists(), "the fourth run started while three held the gate")
        self.assertIn("all 3 slots are held", r.stderr)
        self.assertIn("'a'", r.stderr)  # who holds them
        self.assertRegex(r.stderr, r"waited \d+m\d+s")
        # It starts as soon as one holder ends.
        c = self.start("run", "--label", "d", "--", "touch", str(marker))
        time.sleep(0.5)
        self.assertFalse(marker.exists())
        stop_a.touch()
        a.wait(timeout=BACKSTOP_S)
        self.assertEqual(c.wait(timeout=BACKSTOP_S), 0, c.stderr.read() if c.stderr else "")
        self.assertTrue(marker.exists())

    def test_two_concurrent_acquirers_never_both_get_the_last_slot(self) -> None:
        """Two slots are held; two acquirers race for the last with the claim window widened (the time between seeing
        a free slot and writing the lease). Exactly one gets it, every time."""
        self.fill("a", "b")
        env = {**self.env, "FT_HEAVY_GATE_CLAIM_DELAY_S": "0.3"}
        for attempt in range(3):
            with self.subTest(attempt=attempt):
                sleepers = [subprocess.Popen(["sleep", "30"]) for _ in range(2)]
                try:
                    racers = [self.start("acquire", "--pid", str(s.pid), "--label", f"r{i}", "--max-wait", "3",
                                         env=env) for i, s in enumerate(sleepers)]
                    codes = sorted(p.wait(timeout=BACKSTOP_S) for p in racers)
                    self.assertEqual(codes, [0, hg.EXIT_STILL_WAITING], [p.stderr.read() for p in racers if p.stderr])
                    self.assertEqual(len(self.leases()), 3)
                finally:
                    for s in sleepers:
                        s.kill()
                        s.wait()
                # The winner's sleeper is dead: the next claim reclaims its slot.
                self.assertEqual(self.gate("acquire", "--pid", str(os.getpid()), "--label", "next",
                                           "--max-wait", "10").returncode, 0)
                self.assertEqual(self.gate("release", "--pid", str(os.getpid())).returncode, 0)

    def test_many_runs_never_overlap_more_than_three(self) -> None:
        """@regression-guard (S1033): the cap, now three; a gate with fewer slots passes it too, so the fourth-run test
        above is the one that fails on two slots."""
        log = self.base / "log"
        code = ("import os,sys,time\n"
                "open(sys.argv[1],'a').write(f'+ {time.time()}\\n'); time.sleep(0.4)\n"
                "open(sys.argv[1],'a').write(f'- {time.time()}\\n')")
        runs = [self.start("run", "--label", f"m{i}", "--", PY, "-c", code, str(log)) for i in range(8)]
        for p in runs:
            self.assertEqual(p.wait(timeout=BACKSTOP_S), 0)
        events = sorted((float(t), 1 if s == "+" else -1) for s, t in (line.split() for line in
                                                                       log.read_text().splitlines()))
        depth = peak = 0
        for _, step in sorted(events, key=lambda e: (e[0], e[1])):
            depth += step
            peak = max(peak, depth)
        self.assertEqual(len(events), 16)
        self.assertLessEqual(peak, 3)
        self.assertEqual(self.leases(), [])


class TheLoadRule(Rig):
    def test_a_run_under_high_load_waits_on_the_fake_clock(self) -> None:  # S1080 fix round 1 (V1-5, EP-33)
        """The bounds, decided by fake readings and a fake clock (the subprocess test below checks the command's
        words; its constant readings can never start a run, so its --max-wait only ends the wait)."""
        for load, free, starts in ((20, 80, False), (12, 80, False), (11.9, 80, False), (11.8, 30, True),
                                   (1, 29, False), (1, 10, False)):
            with self.subTest(load=load, free=free):
                g = self.unit(readings=[(load, free)])
                lease = g.acquire([os.getpid()], "h", max_wait=600)
                self.assertEqual(lease is not None, starts, g.text())
                if lease is not None:
                    g.release(lease)

    def test_a_run_under_high_load_waits(self) -> None:
        marker = self.base / "ran"
        for reading, words in (("20 80", "load 20.0"), ("12 80", "load 12.0"), ("11.9 80", "load 11.9"),
                               ("1 10", "free memory 10%"), ("1 29", "free memory 29%"),
                               ("x 80", "cannot read the load"), ("1 x", "cannot read free memory")):
            with self.subTest(reading=reading):
                marker.unlink(missing_ok=True)
                self.readings.write_text(reading + "\n")
                r = self.gate("run", "--label", "h", "--max-wait", "0.3", "--", "touch", str(marker))
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
                self.assertFalse(marker.exists())
                self.assertIn(words, r.stderr)
        # S1080: the bounds: load below 0.85 per core (11.9 on the rig's 14), free memory at least 30%
        self.readings.write_text("11.8 30\n")
        self.assertEqual(self.gate("run", "--label", "h", "--", "touch", str(marker)).returncode, 0)
        self.assertTrue(marker.exists())

    def test_the_busy_limit_is_a_share_of_the_cores(self) -> None:
        """S1080 (BL-1183, IMP-0152; the broad review's BR-63): the load must be below 0.85 per core, read from the
        machine's core count, not below an absolute 12 (the Linux mini PC and the Mac have other core counts)."""
        self.assertEqual(getattr(hg, "LOAD_PER_CORE", None), 0.85)
        limit = getattr(hg, "busy_limit", lambda _cpus: None)
        for cpus, value in ((14, 11.9), (4, 3.4), (32, 27.2), (1, 0.85), (0, 0.85)):
            self.assertAlmostEqual(limit(cpus), value, msg=str(cpus))
        for cpus, load, ok in ((14, 11.8, True), (14, 11.9, False), (4, 3.3, True), (4, 3.4, False),
                               (32, 27.1, True), (32, 27.2, False)):
            with self.subTest(cpus=cpus, load=load):
                reason = hg.why_not(hg.Reading(load, 80.0, None), cpus)
                self.assertEqual(reason is None, ok, reason)
                if not ok:
                    self.assertIn(f"must be below {limit(cpus):.1f}", reason or "")
        # the gate itself (S1080 fix round 1, V1-5, EP-33): fake readings and a fake clock decide, never wall time
        for cpus, load, starts in ((4, 3.4, False), (4, 3.3, True), (32, 20.0, True), (14, 11.9, False)):
            with self.subTest(gate_cpus=cpus, load=load):
                g = self.unit(readings=[(load, 80)], cpus=cpus)
                lease = g.acquire([os.getpid()], "h", max_wait=600)
                self.assertEqual(lease is not None, starts, g.text())
                if lease is not None:
                    g.release(lease)
                else:
                    self.assertIn(f"must be below {limit(cpus):.1f}", g.text())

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
        (a, _), _b, _c = self.fill("a", "b", "c")
        os.killpg(a.pid, signal.SIGKILL)  # the gate and its command, killed outright: no release ran
        a.wait()
        self.assertEqual(len(self.leases()), 3)  # still on disk
        r = self.gate("run", "--label", "d", "--max-wait", "10", "--", "true")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("freed slot", r.stderr)

    def test_a_killed_gate_whose_command_still_runs_keeps_its_slot(self) -> None:
        (a, _), _b, _c = self.fill("a", "b", "c")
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
            self.fill("b", "x")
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
        others = [g.acquire([os.getpid()], "new", max_wait=120), g.acquire([os.getpid()], "newer", max_wait=120)]
        self.assertTrue(all(others))
        self.assertIsNone(g.acquire([os.getpid()], "fourth", max_wait=120))
        self.assertEqual(sorted(x["label"] for x in self.leases()), ["new", "newer", "old"])
        for x in (lease, *others):
            g.release(x)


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
        """The pre-push hook run inside a gated command, with every slot full: its acquire shares the slot at once,
        and its release leaves the parent's lease alone."""
        self.fill("b", "c")
        out = self.base / "nested"
        script = (f"tok=$({PY} {GATE} acquire --pid $$ --label hook --max-wait 0.3) || exit 9; "
                  f"echo \"$tok\" > {out}; {PY} {GATE} run --label inner --max-wait 0.3 -- true || exit 8; "
                  f"{PY} {GATE} release --pid $$ || exit 7; {PY} {GATE} status > {out}.status")
        r = self.gate("run", "--label", "a", "--", "bash", "-c", script)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("shares", r.stderr)
        self.assertIn("3 of 3", Path(f"{out}.status").read_text())  # the nested release freed nothing
        token = out.read_text().strip()
        self.assertRegex(token, r"^\d+:[0-9a-f]+$")
        self.assertEqual(sorted(lease["label"] for lease in self.leases()), ["b", "c"])  # a released at its end

    def test_a_stale_or_forged_token_does_not_share(self) -> None:
        self.fill("a", "b", "c")
        real = self.leases()[0]
        for token in ("1:deadbeef", "9:" + real["token"], "garbage", ""):
            with self.subTest(token=token):
                env = {**self.env, "FT_HEAVY_SLOT": token}
                r = self.gate("run", "--label", "c", "--max-wait", "0.3", "--", "true", env=env)
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)

    def test_a_token_of_a_dead_holder_does_not_share(self) -> None:
        (a, _), _b, _c = self.fill("a", "b", "c")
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
        self.fill("a", "b", "c")
        for extra in ({"TZ": "UTC"}, {"TZ": "Asia/Kolkata"}, {"LC_ALL": "en_GB.UTF-8"}, {"LC_ALL": "de_DE.UTF-8"},
                      {"LANG": "fr_FR.UTF-8", "LC_TIME": "ja_JP.UTF-8"}):
            with self.subTest(env=extra):
                env = {**self.env, **extra}
                r = self.gate("run", "--label", "c", "--max-wait", "0.5", "--", "true", env=env)
                self.assertEqual(r.returncode, hg.EXIT_STILL_WAITING, r.stderr)
                self.assertNotIn("freed slot", r.stderr)
                self.assertEqual(sorted(lease["label"] for lease in self.leases()), ["a", "b", "c"])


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
        self.assertIn("1 of 3", r.stdout)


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
        self.assertEqual(hg.SLOTS, 3)  # S1033: the held slots together still start at most the cores
        workers = getattr(hg, "workers", lambda _cpus: None)
        for cpus, count in ((14, 4), (15, 5), (16, 5), (6, 2), (4, 1), (3, 1), (2, 1), (1, 1), (0, 1), (None, 1)):
            self.assertEqual(workers(cpus), count, cpus)

    def test_a_gated_command_gets_the_slots_count_in_every_variable(self) -> None:
        env = {**self.env, "FT_HEAVY_GATE_WORKERS": "3"}
        # a caller's own values are replaced: the slot decides, not what the caller happened to export
        env.update(dict.fromkeys(VARIABLES, "40"))
        self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)),
                         dict.fromkeys(VARIABLES, "3"))

    def test_without_an_override_a_run_on_an_idle_machine_gets_half_the_cores(self) -> None:
        """S1080 (BL-1183): the cores the other runs leave, at most half (7 of the rig's 14) when no other run holds a
        slot; the
        `workers` command outside a slot still prints a slot's floor, a third (what the privacy scan uses there)."""
        env = self.share_env()
        # S1080 fix round 2 (V2-1; owner, 2027-01-02: "At most half the cores (Recommended)"): 7 of the rig's 14
        self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)),
                         dict.fromkeys(VARIABLES, "7"))
        r = self.gate("workers", env=env)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "4"), r.stderr)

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
        """A fixed count and a fake core count are read only with a test's own folder (S1080: the core count too)."""
        shared = hg.config({"FT_HEAVY_GATE_WORKERS": "1", "FT_HEAVY_GATE_CPUS": "3"})
        self.assertIsNone(getattr(shared, "worker_count", 0))
        self.assertEqual(getattr(shared, "cpus", None), hg.core_count())
        own = hg.config({"FT_HEAVY_GATE_DIR": "/x", "FT_HEAVY_GATE_WORKERS": "1", "FT_HEAVY_GATE_CPUS": "3"})
        self.assertEqual((getattr(own, "worker_count", None), getattr(own, "cpus", None)), (1, 3))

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


class MachineShare(Rig):
    """S1080 (BL-1183, IMP-0152; fix rounds 1 and 2, owner 2027-01-02): a run gets at most half the cores, less the
    other holders' counts and the work outside the gate, the total at most the cores; no floor. The count is written
    in its lease, so a later claim reads it, and the `workers` command and a sharing child get the lease's own count."""

    SHOW = WorkerCount.SHOW

    def shown(self, r: subprocess.CompletedProcess[str]) -> str:
        self.assertEqual(r.returncode, 0, r.stderr)
        values = set(json.loads(r.stdout.strip().splitlines()[-1]).values())
        self.assertEqual(len(values), 1, values)
        return values.pop()

    def other(self, slot: int, workers: object = None) -> None:
        """A lease of another live holder (this test process), with this worker count, or none (an older copy)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {"label": f"other-{slot}", "token": f"{slot:08x}", "pids": [[os.getpid(), hg.identity(os.getpid())]],
                "since": 0, "kind": "pid", "watch": 1, "pauses": []}
        if workers is not None:
            data["workers"] = workers
        (self.folder / f"slot-{slot}.json").write_text(json.dumps(data))

    def run_count(self) -> str:
        env = self.share_env()
        return self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env))

    def test_the_share_is_what_the_others_and_ungated_work_leave(self) -> None:
        """S1080 fix round 1 (V1-1; owner, 2027-01-02: "Keep total <= cores (Recommended)"): the cores less the other
        holders' counts less the whole cores of load beyond them (work outside the gate); no floor. Fix round 2 (V2-1;
        owner, 2027-01-02: "At most half the cores (Recommended)"): never more than half the cores."""
        share = hg.share
        for cpus, others, load, count in ((14, [], 0.0, 7), (14, [], 0.9, 7), (15, [], 0.0, 7), (14, [], 11.5, 3),
                                          (14, [5], 0.5, 7), (14, [9], 0.5, 5), (14, [5], 9.5, 5),
                                          (14, [5, 6], 0.5, 3), (14, [14], 0.5, 0), (14, [7, 7], 0.5, 0),
                                          (14, [4, 4], 12.0, 2), (14, [], 14.0, 0), (4, [], 0.5, 2), (2, [], 0.0, 1),
                                          (1, [], 0.0, 1), (0, [], 0.0, 1), (14, [], None, 7)):
            self.assertEqual(share(cpus, others, load), count, (cpus, others, load))

    def test_the_counts_never_add_up_past_the_cores(self) -> None:  # must-not-pass (V1-1): the old rule's total
        import random

        rnd = random.Random(1080)
        for _ in range(500):
            cpus = rnd.randint(1, 32)
            held: list[int] = []
            for _ in range(hg.SLOTS):
                load = rnd.uniform(0, cpus * 1.2)
                count = hg.share(cpus, held, load)
                self.assertLessEqual(count, max(1, cpus // 2), (cpus, held, load))  # V2-1: at most half
                if count >= min(hg.MIN_WORKERS, cpus):
                    held.append(count)
            self.assertLessEqual(sum(held), cpus, (cpus, held))

    def test_load_from_ungated_work_shrinks_the_count(self) -> None:  # V1-1's repro: load 11.5 on 14 cores
        g = self.unit(readings=[(11.5, 60)], fixed_workers=None)
        first = g.acquire([os.getpid()], "first", max_wait=600)
        assert first is not None
        self.assertEqual(first.workers, 3)
        second, _ = g.claim([os.getpid()], "second")  # the same reading: 3 held, 8 more cores of other work
        assert second is not None
        self.assertEqual(second.workers, 3)
        self.assertLessEqual(sum(d["workers"] for d in self.leases()), 14)
        g.release(first)
        g.release(second)

    def test_the_command_line_reads_the_core_count_it_is_given(self) -> None:  # V2-7: kills M1
        """`FT_HEAVY_GATE_CPUS` (a test folder only) reaches the gate the command builds: on 6 cores a run gets 3."""
        for cpus, count in (("6", "3"), ("10", "5"), ("3", "1")):
            with self.subTest(cpus=cpus):
                env = {**self.share_env(), "FT_HEAVY_GATE_CPUS": cpus}
                self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)),
                                 count)

    def test_fewer_than_two_left_waits(self) -> None:  # must-not-pass: no run starts on a machine that is full
        self.other(1, 13)
        g = self.unit(readings=[(0.5, 80)], fixed_workers=None)
        self.assertIsNone(g.acquire([os.getpid()], "late", max_wait=600))
        self.assertIn("cores free", g.text())
        self.assertEqual(len(self.leases()), 1)

    def test_a_run_reads_the_other_holders_counts(self) -> None:
        for label, others, count in (("one other holds 9", {1: 9}, 5), ("two hold 11", {1: 5, 2: 6}, 3),
                                     ("older copies' leases, no count: a third each", {1: None, 2: None}, 6),
                                     ("counts in the wrong shape: a third each", {1: "x", 2: "x"}, 6),
                                     ("counts of zero or less: a third each", {1: 0, 2: -3}, 6)):
            with self.subTest(label):
                for f in self.folder.glob("slot-*.json"):
                    f.unlink()
                for slot, workers in others.items():
                    self.other(slot, workers)
                g = self.unit(readings=[(0.5, 80)], fixed_workers=None)
                lease = g.acquire([os.getpid()], "w", max_wait=600)
                assert lease is not None
                self.assertEqual(lease.workers, count)
                g.release(lease)

    def test_the_count_is_in_the_lease_and_the_next_claim_reads_it(self) -> None:
        p, stop = self.hold("first", env=self.share_env())
        try:
            self.assertEqual([lease.get("workers") for lease in self.leases()], [7])  # half of 14 (V2-1)
            g = self.unit(readings=[(0.5, 80)], fixed_workers=None)
            second = g.acquire([os.getpid()], "second", max_wait=600)  # the other half
            assert second is not None
            self.assertEqual(second.workers, 7)
            self.assertIsNone(g.acquire([os.getpid()], "third", max_wait=600))  # nothing left: it waits
            g.release(second)
        finally:
            stop.touch()
            p.wait(timeout=BACKSTOP_S)
        self.assertEqual(self.run_count(), "7")  # it ended: half the cores again

    def test_the_workers_command_and_a_sharing_child_get_the_leases_count(self) -> None:
        """The pre-push hook acquires, exports the token, then asks `workers` (S1002): the lease's count."""
        self.other(1, 9)
        env = self.share_env()
        script = (f"tok=$({PY} {GATE} acquire --pid $$ --label hook) || exit 9; export FT_HEAVY_SLOT=\"$tok\"; "
                  f"{PY} {GATE} workers; {PY} {GATE} run --label inner -- {PY} -c {shlex.quote(self.SHOW)}; "
                  f"{PY} {GATE} release --pid $$")
        r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=BACKSTOP_S)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().splitlines()
        self.assertEqual(lines[0], "5")
        self.assertEqual(set(json.loads(lines[-1]).values()), {"5"})

    def test_a_fixed_count_still_wins(self) -> None:  # the tests' own override (S1002)
        self.other(1, 5)
        env = {**{k: v for k, v in self.env.items() if k not in VARIABLES}, "FT_HEAVY_GATE_WORKERS": "2"}
        self.assertEqual(self.shown(self.gate("run", "--label", "w", "--", PY, "-c", self.SHOW, env=env)), "2")

    def test_status_shows_each_holders_count(self) -> None:
        p, stop = self.hold("suite", env=self.share_env())
        try:
            r = self.gate("status")
            self.assertIn("7 workers", r.stdout)
        finally:
            stop.touch()
            p.wait(timeout=BACKSTOP_S)


class OneCoreMachine(unittest.TestCase):  # V2-7 (the verifier's test): kills M4
    """A 1-core machine (a container, `taskset -c 0`) still starts a run, with 1 worker: a run needs
    min(MIN_WORKERS, half the cores), so MIN_WORKERS never deadlocks a machine whose half is smaller than it."""

    def test_a_one_core_machine_starts_a_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "g"
            folder.mkdir()
            now = [1000.0]
            g = hg.Gate(folder, read=lambda: hg.Reading(0.2, 80.0, None),
                        sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0],
                        monotonic=lambda: now[0], interval=30, spacing=0, cpus=1)
            lease = g.acquire([os.getpid()], "one", max_wait=600)
            self.assertIsNotNone(lease)
            assert lease is not None
            self.assertEqual(lease.workers, 1)
            g.release(lease)
            g2 = hg.Gate(folder, read=lambda: hg.Reading(0.2, 80.0, None),
                         sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0],
                         monotonic=lambda: now[0], interval=30, spacing=0, cpus=2)
            lease = g2.acquire([os.getpid()], "two", max_wait=600)  # 2 cores: half is 1, and 1 is enough there
            assert lease is not None
            self.assertEqual(lease.workers, 1)
            g2.release(lease)


class MachineReadings(unittest.TestCase):
    """S1080: the readings on both systems the gate runs on, from fakes (never the real machine's): macOS's
    `memory_pressure -Q` and Linux's `/proc/meminfo`, and the core count (Linux: the process's affinity set)."""

    def test_macos(self) -> None:
        read = getattr(hg, "read_machine")
        r = read(platform="darwin", loadavg=lambda: (3.5, 2.0, 1.0),
                 pressure=lambda: "The system has 1234 pages free.\nSystem-wide memory free percentage: 42%\n")
        self.assertEqual((r.load, r.free, r.error), (3.5, 42.0, None))
        r = read(platform="darwin", loadavg=lambda: (3.5, 2.0, 1.0), pressure=lambda: "nothing useful\n")
        self.assertEqual((r.load, r.free), (3.5, None))

    def test_linux(self) -> None:
        read = getattr(hg, "read_machine")
        meminfo = "MemTotal:       16000000 kB\nMemFree:  100 kB\nMemAvailable:    4000000 kB\n"
        r = read(platform="linux", loadavg=lambda: (20.5, 9.0, 4.0), meminfo=lambda: meminfo)
        self.assertEqual((r.load, r.free, r.error), (20.5, 25.0, None))
        r = read(platform="linux", loadavg=lambda: (1.0, 1.0, 1.0), meminfo=lambda: "MemTotal: 10 kB\n")
        self.assertEqual((r.load, r.free), (1.0, None))

    def test_an_unreadable_load(self) -> None:
        def broken() -> tuple[float, float, float]:
            raise OSError("no load")

        r = hg.read_machine(platform="linux", loadavg=broken, meminfo=lambda: "")
        self.assertEqual((r.load, r.free), (None, None))
        self.assertIsNotNone(hg.why_not(r, 14))

    def test_the_core_count(self) -> None:
        count = getattr(hg, "core_count")
        self.assertEqual(count(affinity=lambda _pid: {0, 1, 2}, cpu_count=lambda: 16), 3)  # Linux, a cgroup or taskset
        self.assertEqual(count(affinity=None, cpu_count=lambda: 14), 14)  # macOS has no affinity call
        self.assertEqual(count(affinity=None, cpu_count=lambda: None), 1)
        self.assertEqual(count(affinity=lambda _pid: set(), cpu_count=lambda: 8), 8)


def stopped(pid: int) -> bool:
    """Stopped by a signal (`ps` state T)."""
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return r.stdout.strip().startswith("T")


class Watchdog(Rig):
    """S1033: the watchdog, one step at a time (an in-process gate, a fake clock, real processes to stop)."""

    def setUp(self) -> None:
        super().setUp()
        self.g = self.unit(readings=[(1, 80)])
        self.work: dict[str, subprocess.Popen[bytes]] = {}
        self.leases_by_label: dict[str, hg.Lease] = {}

    def tearDown(self) -> None:
        for p in self.work.values():
            try:
                os.kill(p.pid, signal.SIGCONT)
                p.kill()
            except ProcessLookupError:
                pass
            p.wait()
        super().tearDown()

    def take(self, label: str) -> subprocess.Popen[bytes]:
        """A lease like `run`'s: the gate (this process) and its command (a sleeper of its own), started a second
        after the last."""
        sleeper = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.work[label] = sleeper
        self.g.now += 1
        lease, why = self.g.claim([os.getpid(), sleeper.pid], label, "run")
        self.assertIsNotNone(lease, why)
        assert lease is not None
        self.leases_by_label[label] = lease
        return sleeper

    def step(self, free: float | None, good_since: float | None = None) -> tuple[list[str], float | None]:
        with self.g.mutex():
            return self.g.watch(self.g._holders(), hg.Reading(1.0, free, None if free is not None else "x"),
                                good_since)

    def test_below_the_floor_the_newest_pauses_one_a_reading_and_the_oldest_never(self) -> None:
        a, b, c = (self.take(x) for x in "abc")
        events, _ = self.step(14)
        self.assertTrue(stopped(c.pid))
        self.assertFalse(stopped(b.pid) or stopped(a.pid))
        self.assertIn("PAUSE slot", events[0])
        self.assertIn("free memory 14% (below 15%)", events[0])
        self.step(14)
        self.assertTrue(stopped(b.pid))
        events, _ = self.step(5)
        self.assertEqual(events, [])
        self.assertFalse(stopped(a.pid), "the oldest holder was paused: nothing would progress")
        self.assertIn("paused", self.g.status())

    def test_at_the_floor_or_above_nothing_pauses(self) -> None:
        sleepers = [self.take(x) for x in "abc"]
        for free in (15, 29, 30, 80, None):
            with self.subTest(free=free):
                self.assertEqual(self.step(free)[0], [])
                self.assertFalse(any(stopped(p.pid) for p in sleepers))

    def test_resume_needs_an_interval_of_good_readings_and_takes_the_oldest_paused_first(self) -> None:
        _a, b, c = (self.take(x) for x in "abc")
        self.step(10)
        self.step(10)
        self.assertTrue(stopped(b.pid) and stopped(c.pid))
        events, good = self.step(30)  # back at the admission level: the interval starts
        self.assertEqual(events, [])
        self.g.now += 20
        events, good = self.step(80, good)
        self.assertEqual(events, [])
        self.assertTrue(stopped(b.pid))
        self.g.now += 9
        events, good = self.step(31, good)
        self.assertTrue(stopped(b.pid), "resumed before an interval of good readings")
        self.g.now += 1
        events, good = self.step(31, good)
        self.assertFalse(stopped(b.pid))
        self.assertTrue(stopped(c.pid), "two resumed at once")
        self.assertIn("RESUME slot", events[0])
        self.g.now += 20
        _, good = self.step(29, good)  # one reading below the admission level restarts the interval
        self.assertIsNone(good)
        self.g.now += 20
        _, good = self.step(40, good)
        self.g.now += 20
        self.step(40, good)
        self.assertTrue(stopped(c.pid))
        self.g.now += 10
        self.step(40, good)
        self.assertFalse(stopped(c.pid))

    def test_the_oldest_resumes_at_once_when_the_older_ones_ended(self) -> None:
        self.take("a")
        self.take("b")
        c = self.take("c")
        self.step(10)
        self.step(10)
        self.g.release(self.leases_by_label["a"])
        self.g.release(self.leases_by_label["b"])  # its release resumes its own stopped work
        self.assertFalse(stopped(self.work["b"].pid))
        self.assertTrue(stopped(c.pid))
        events, _ = self.step(20)  # still short of the admission level, but c is the oldest now
        self.assertFalse(stopped(c.pid))
        self.assertIn("oldest heavy run now", events[0])

    def test_a_claim_waits_while_a_holder_is_paused(self) -> None:
        self.take("a")
        self.take("b")
        self.step(10)
        lease, why = self.g.claim([os.getpid()], "d")
        self.assertIsNone(lease)
        self.assertIn("paused for memory", why)

    def test_a_lease_from_an_older_gate_is_never_paused(self) -> None:
        self.take("a")
        b = self.take("b")
        slot = self.leases_by_label["b"].slot
        data = json.loads((self.folder / f"slot-{slot}.json").read_text())
        for key in ("watch", "kind", "pauses"):
            data.pop(key)
        (self.folder / f"slot-{slot}.json").write_text(json.dumps(data))
        self.assertEqual(self.step(5)[0], [])
        self.assertFalse(stopped(b.pid))

    def test_a_pre_push_holders_checks_pause_and_its_shell_does_not(self) -> None:
        """An `acquire --pid` lease (the pre-push hook): its checks, each in a session of its own, are stopped; the
        holder and what runs in its own process group (the check timer) are not, so Ctrl-C and the timer still act."""
        self.take("a")
        code = ("import subprocess, sys, time\n"
                "check = subprocess.Popen(['sleep', '60'], start_new_session=True)\n"
                "timer = subprocess.Popen(['sleep', '60'])\n"
                "print(check.pid, timer.pid, flush=True)\n"
                "time.sleep(60)")
        hook = subprocess.Popen([PY, "-c", code], stdout=subprocess.PIPE, text=True)
        try:
            assert hook.stdout is not None
            check, timer = (int(x) for x in hook.stdout.readline().split())
            self.g.now += 1
            lease, why = self.g.claim([hook.pid], "pre-push-full", "pid")
            self.assertIsNotNone(lease, why)
            self.step(10)
            self.assertTrue(stopped(check))
            self.assertFalse(stopped(hook.pid) or stopped(timer))
            # The hook dies while paused (Ctrl-C, a closed terminal): its slot is freed and its check resumed
            hook.kill()
            hook.wait()
            os.kill(timer, signal.SIGKILL)
            wait_until(lambda: not running(timer), "the timer ended")
            with self.g.mutex():
                self.assertNotIn(lease.slot if lease else 0, self.g._holders())
            self.assertFalse(stopped(check), "a freed slot left its check stopped")
        finally:
            for pid in (locals().get("check"), locals().get("timer")):
                if pid:
                    try:
                        os.kill(pid, signal.SIGCONT)
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            if hook.stdout:
                hook.stdout.close()

    def test_a_gate_process_in_a_paused_run_is_not_stopped(self) -> None:
        """A gated tool inside the paused run (here `heavy_gate.py status`) waits for the gate's lock while the
        watchdog holds it. Stopped, it would get the lock on release while stopped (macOS hands a flock to a stopped
        waiter), and every gate and the watchdog would wait for it. It is never stopped; the run's other processes
        are."""
        self.take("a")
        held = open(self.folder / "mutex", "a")
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        code = ("import os, subprocess, sys, time\n"  # the gate's path only in the environment: this one is no gate
                "subprocess.Popen([sys.executable, os.environ['GATE_PATH'], 'status'])\n"
                "time.sleep(60)")
        work = subprocess.Popen([PY, "-c", code], env={**self.env, "GATE_PATH": GATE}, start_new_session=True)
        self.work["b"] = work
        try:
            wait_until(lambda: subprocess.run(["pgrep", "-P", str(work.pid)], capture_output=True,
                                              check=False).returncode == 0, "the gated tool started")
            tool = int(subprocess.run(["pgrep", "-P", str(work.pid)], capture_output=True, text=True,
                                      check=True).stdout.split()[0])
            self.addCleanup(lambda: [os.kill(tool, sig) for sig in (signal.SIGCONT, signal.SIGKILL)]
                            if running(tool) else None)
            me = [os.getpid(), hg.identity(os.getpid())]
            (self.folder / "slot-2.json").write_text(json.dumps(
                {"label": "b", "token": "ab", "pids": [me, [work.pid, hg.identity(work.pid)]], "since": self.g.now + 5,
                 "kind": "run", "watch": 1, "pauses": []}))
            held_leases = {s: json.loads((self.folder / f"slot-{s}.json").read_text()) for s in (1, 2)}
            events, _ = self.g.watch(held_leases, hg.Reading(1.0, 10.0, None), None)  # the lock is ours, as in watch
            self.assertIn("PAUSE slot 2", events[0])
            self.assertTrue(stopped(work.pid))
            self.assertFalse(stopped(tool), "a gate process was stopped")
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
            held.close()

        def free() -> bool:
            with open(self.folder / "mutex", "a") as fh:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                return True

        wait_until(lambda: not running(tool), "the gated tool finished")
        wait_until(free, "the gate's lock is free again")

    def test_a_failure_after_the_first_pass_leaves_its_processes_recorded(self) -> None:
        """Fix round 1, F2 (the verifier's R1): the second pass's `ps` fails (a fork refused in a squeeze) after the
        first pass's SIGSTOP. The first pass was recorded before it stopped anything, so every resume path finds it."""
        self.take("a")
        b = self.take("b")
        real, calls = hg.process_table, [0]

        def flaky() -> dict[int, hg.Proc]:
            calls[0] += 1
            if calls[0] == 2:
                raise BlockingIOError(35, "Resource temporarily unavailable")
            return real()

        with mock.patch.object(hg, "process_table", flaky), self.assertRaises(OSError):
            self.step(10)
        self.assertTrue(stopped(b.pid))
        lease = json.loads((self.folder / f"slot-{self.leases_by_label['b'].slot}.json").read_text())
        self.assertIn(b.pid, [p for p, _ in lease["paused"]["pids"]])
        self.g.resume_all()
        self.assertFalse(stopped(b.pid), "a stopped process no resume path knew")

    def test_a_failed_record_stops_nothing(self) -> None:
        """Record first, act second: when the record cannot be written, nothing is stopped."""
        self.take("a")
        b = self.take("b")
        with mock.patch.object(self.g, "_write", side_effect=OSError(28, "No space left on device")), \
                self.assertRaises(OSError):
            self.step(10)
        self.assertFalse(stopped(b.pid))

    def test_the_second_pass_stops_what_started_meanwhile(self) -> None:
        """Fix round 1, F5 (the verifier's m2): a process the run starts between the first pass and the second is
        stopped by the second."""
        self.take("a")
        b = self.take("b")
        late = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.work["late"] = late
        real, calls = hg.process_table, [0]

        def with_late_child() -> dict[int, hg.Proc]:
            calls[0] += 1
            table = real()
            if calls[0] < 2:
                table.pop(late.pid, None)  # not started yet at the first pass
            else:  # started meanwhile, below the paused command
                p = table[late.pid]
                table[late.pid] = hg.Proc(p.pid, b.pid, p.pgid, p.stat, p.start, p.command)
            return table

        with mock.patch.object(hg, "process_table", with_late_child):
            self.step(10)
        self.assertTrue(stopped(b.pid))
        self.assertTrue(stopped(late.pid), "the second pass did not stop a process started meanwhile")
        self.g.release(self.leases_by_label["b"])
        self.assertFalse(stopped(late.pid))

    def test_an_older_copys_free_of_a_paused_lease_is_resumed_from_the_ledger(self) -> None:
        """Fix round 1, F3: an older copy of the gate frees a dead holder's paused lease by deleting it, without
        resuming its checks (in sessions of their own, no kernel SIGCONT reaches them). The ledger keeps the pause,
        and `reconcile` (each watchdog step, and before the monitor ends) resumes it."""
        self.take("a")
        b = self.take("b")
        self.step(10)
        self.assertTrue(stopped(b.pid))
        (self.folder / f"slot-{self.leases_by_label['b'].slot}.json").unlink()  # the older copy's free
        self.assertTrue(stopped(b.pid))
        with self.g.mutex():
            events = self.g.reconcile()
        self.assertFalse(stopped(b.pid))
        self.assertIn("its lease is gone", events[0])
        self.assertFalse((self.folder / "paused.json").exists())

    def test_a_malformed_ledger_entry_does_not_stop_a_resume(self) -> None:
        """Fix round 2, V2-2 (the verifier's X3): a ledger entry of valid JSON in the wrong shape is skipped and
        said; `resume` still resumes the paused run and exits 0, and the monitor's reconcile does not raise."""
        self.take("a")
        b = self.take("b")
        self.step(10)
        self.assertTrue(stopped(b.pid))
        ledger = json.loads((self.folder / "paused.json").read_text())
        ledger.update({"7:dead": [4242], "2:x": "y", "1:y": [[1, 2], ["a", "b"], [True, "z"]]})
        (self.folder / "paused.json").write_text(json.dumps(ledger))
        with self.g.mutex():
            events = self.g.reconcile_safely()
        self.assertTrue(any("malformed entries skipped" in e for e in events), events)
        r = self.gate("resume")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(stopped(b.pid), "a malformed ledger entry kept the run stopped")

    def test_a_pass_that_stops_nothing_leaves_no_pause(self) -> None:
        """Fix round 2, V2-3 (the verifier's X2): every SIGSTOP of the pass fails (not allowed, or the processes ended
        meanwhile). Nothing is marked paused, nothing is in the ledger, and a claim is not refused for a pause."""
        self.take("a")
        b = self.take("b")
        real_kill = os.kill

        def refuse_stop(pid: int, sig: int) -> None:
            if sig == signal.SIGSTOP:
                raise PermissionError(1, "Operation not permitted")
            real_kill(pid, sig)

        with mock.patch.object(hg.os, "kill", refuse_stop):
            events, _ = self.step(10)
        self.assertEqual(events, [])
        self.assertFalse(stopped(b.pid))
        for lease in self.leases():
            self.assertNotIn("paused", lease)
            self.assertEqual(lease.get("pauses"), [])
        self.assertFalse((self.folder / "paused.json").exists())
        lease, why = self.g.claim([os.getpid()], "c")
        self.assertIsNotNone(lease, why)

    def test_a_wall_clock_moved_back_does_not_hold_a_pause(self) -> None:
        """Fix round 1, F6 (the verifier's R3): the resume interval is on the monotonic clock."""
        wall, mono = [1000.0], [500.0]
        g = hg.Gate(self.folder, clock=lambda: wall[0], monotonic=lambda: mono[0], interval=30.0, spacing=0.0,
                    out=io.StringIO())
        self.take("a")
        b = self.take("b")

        def step(free: float, good: float | None) -> tuple[list[str], float | None]:
            with g.mutex():
                return g.watch(g._holders(), hg.Reading(1.0, free, None), good)

        step(10, None)
        self.assertTrue(stopped(b.pid))
        _, good = step(80, None)
        wall[0] -= 3600  # the wall clock moves back an hour
        mono[0] += 30
        step(80, good)
        self.assertFalse(stopped(b.pid), "a wall clock moved back held the pause")

    def test_a_release_resumes_what_a_pause_stopped(self) -> None:
        self.take("a")
        b = self.take("b")
        self.step(10)
        self.assertTrue(stopped(b.pid))
        self.g.release(self.leases_by_label["b"])
        self.assertFalse(stopped(b.pid))

    def test_resume_by_hand(self) -> None:
        self.take("a")
        b = self.take("b")
        self.step(10)
        events = self.g.resume_all()
        self.assertFalse(stopped(b.pid))
        self.assertIn("RESUME slot", events[0])

    def test_the_pause_is_recorded_for_the_check_timer(self) -> None:
        self.take("a")
        self.take("b")
        lease = self.leases_by_label["b"]
        t0 = self.g.now
        self.step(10)
        env = {"FT_HEAVY_GATE_DIR": str(self.folder)}
        paused, why = hg.paused_since(lease.env_token, t0 - 5, env, now=self.g.now + 40)
        self.assertEqual((paused, why), (40.0, "free memory 10% (below 15%)"))
        self.g.now += 50
        self.g.resume_all()
        paused, why = hg.paused_since(lease.env_token, t0 - 5, env, now=self.g.now + 100)
        self.assertEqual((paused, why), (50.0, None))
        self.assertEqual(hg.paused_since(lease.env_token, t0 + 30, env, now=self.g.now + 100)[0], 20.0)
        self.assertEqual(hg.paused_since("1:deadbeef", 0, env), (0.0, None))


class TheMonitor(Rig):
    """S1033: the monitor (machine log and watchdog), started by the first holder and ended after the last."""

    def setUp(self) -> None:
        super().setUp()
        self.env.update({"FT_HEAVY_GATE_MONITOR": "1", "FT_HEAVY_GATE_WATCH_S": "0.1", "FT_HEAVY_GATE_LOG_S": "0.2"})

    def stop_writers(self) -> None:
        """S1056: the monitor its marker names, stopped and gone before the folder is removed (BL-1158; the old order
        removed the folder first, and the monitor wrote into it meanwhile). Only the process the marker names (its PID
        and start time), never a reused PID; one that ended on its own meanwhile is no error (BL-2517)."""
        try:
            marker = json.loads((self.folder / "monitor.json").read_text())
            mon, start = int(marker["pid"]), marker["start"]
        except (OSError, ValueError, KeyError, TypeError):
            return
        if hg.identity(mon) != start:
            return
        try:
            os.kill(mon, signal.SIGKILL)
        except ProcessLookupError:
            pass  # BL-2517: it ended between the check above and the signal
        wait_until(lambda: not running(mon), "the monitor ended")

    def set_readings(self, text: str) -> None:
        """Whole, never half written: the monitor reads the file on its own schedule."""
        tmp = self.base / "readings.tmp"
        tmp.write_text(text)
        os.replace(tmp, self.readings)

    def monitor_pid(self) -> int | None:
        try:
            return int(json.loads((self.folder / "monitor.json").read_text())["pid"])
        except (OSError, ValueError, KeyError):
            return None

    def log(self) -> str:
        return self.gate("machine-log", "--lines", "1000").stdout

    def test_it_starts_with_the_first_holder_logs_and_ends_after_the_last(self) -> None:
        home_label = f"{Path.home()}/somewhere suite"
        a, stop_a = self.hold(home_label)
        wait_until(lambda: self.monitor_pid() is not None, "the monitor started")
        mon = self.monitor_pid()
        assert mon is not None
        wait_until(lambda: "slots=1/3" in self.log(), "a machine log line")
        line = next(ln for ln in self.log().splitlines() if "slots=1/3" in ln)
        for field in ("load=", "free=", "pressure=", "swap=", "compressed=", "windowserver=", "iosurfaces=",
                      "holders=[~/somewhere suite pid"):
            self.assertIn(field, line)
        self.assertNotIn(str(Path.home()), self.log())  # INV-23: the home folder is written ~
        # A second monitor ends at once while the first runs
        r = self.gate("monitor")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.monitor_pid(), mon)
        stop_a.touch()
        a.wait(timeout=BACKSTOP_S)
        wait_until(lambda: not running(mon), "the monitor ended after the last holder")
        self.assertIsNone(self.monitor_pid())
        self.assertIn("monitor ends (no slot is held)", self.log())
        self.assertEqual(sorted(f.name for f in self.folder.iterdir() if f.name.startswith("machine")),
                         ["machine.log"])

    def test_a_paused_run_says_so_resumes_and_the_oldest_runs_on(self) -> None:
        a, stop_a = self.hold("a")
        b, stop_b = self.hold("b")
        lease_b = next(x for x in self.leases() if x["label"] == "b")
        cmd_a = next(x for x in self.leases() if x["label"] == "a")["pids"][1][0]
        cmd_b = lease_b["pids"][1][0]
        self.set_readings("1 10\n")
        wait_until(lambda: stopped(cmd_b), "the newest run was paused")
        self.assertFalse(stopped(cmd_a))
        wait_until(lambda: "PAUSE slot" in self.log(), "the pause is in the log")  # written after the lock
        self.set_readings("1 80\n")
        wait_until(lambda: not stopped(cmd_b), "the run resumed")
        wait_until(lambda: "RESUME slot" in self.log(), "the resume is in the log")
        stop_b.touch()
        stop_a.touch()
        self.assertEqual(b.wait(timeout=BACKSTOP_S), 0)
        a.wait(timeout=BACKSTOP_S)
        err = b.stderr.read() if b.stderr else ""
        self.assertIn("b is paused for memory: free memory 10% (below 15%)", err)
        self.assertIn("b resumed after a pause of", err)

    def test_a_signal_ends_a_paused_run_at_once(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                self.set_readings("1 80\n")
                a, stop_a = self.hold("a")
                b, _ = self.hold("b")
                cmd_b = next(x for x in self.leases() if x["label"] == "b")["pids"][1][0]
                self.set_readings("1 10\n")
                wait_until(lambda: stopped(cmd_b), "the newest run was paused")
                os.kill(b.pid, sig)
                self.assertNotEqual(b.wait(timeout=BACKSTOP_S), 0)
                wait_until(lambda: not running(cmd_b), "the paused command ended")
                self.assertEqual([x["label"] for x in self.leases()], ["a"])
                stop_a.touch()
                a.wait(timeout=BACKSTOP_S)

    def test_the_monitor_resumes_a_recorded_pause_whose_lease_is_gone(self) -> None:
        """Fix round 1, F3: a pause in the ledger whose lease is gone (an older copy freed it) is resumed by the
        monitor's next step."""
        a, stop_a = self.hold("a")
        orphan = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(lambda: (os.kill(orphan.pid, signal.SIGCONT), orphan.kill(), orphan.wait()))
        os.kill(orphan.pid, signal.SIGSTOP)
        wait_until(lambda: stopped(orphan.pid), "stopped")
        with open(self.folder / "mutex", "a") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            (self.folder / "paused.json").write_text(json.dumps({"3:0123abcd": [[orphan.pid,
                                                                                hg.identity(orphan.pid)]]}))
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        wait_until(lambda: not stopped(orphan.pid), "the monitor resumed the orphaned pause")
        wait_until(lambda: "its lease is gone" in self.log(), "the resume is in the log")
        stop_a.touch()
        a.wait(timeout=BACKSTOP_S)

    def test_a_malformed_ledger_entry_does_not_stop_the_watchdog(self) -> None:
        """Fix round 2, V2-2: with a malformed ledger entry beside a real pause, the monitor's step still resumes the
        paused run when memory is back."""
        a, stop_a = self.hold("a")
        b, stop_b = self.hold("b")
        cmd_b = next(x for x in self.leases() if x["label"] == "b")["pids"][1][0]
        self.set_readings("1 10\n")
        wait_until(lambda: stopped(cmd_b), "the newest run was paused")
        with open(self.folder / "mutex", "a") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            ledger = json.loads((self.folder / "paused.json").read_text())
            (self.folder / "paused.json").write_text(json.dumps({**ledger, "7:dead": [4242]}))
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        self.set_readings("1 80\n")
        wait_until(lambda: not stopped(cmd_b), "the watchdog resumed the run despite the malformed entry")
        wait_until(lambda: "malformed entries skipped" in self.log(), "the malformed entry is in the log")
        stop_a.touch()
        stop_b.touch()
        a.wait(timeout=BACKSTOP_S)
        b.wait(timeout=BACKSTOP_S)

    def test_a_monitor_killed_outright_is_replaced_and_the_pause_still_ends(self) -> None:
        """Fix round 1, F5 (the verifier's m3): a monitor killed with SIGKILL (no clean end) is started again by the
        paused run's gate, and the new one resumes the run when memory is back."""
        self.env["FT_HEAVY_GATE_ENSURE_S"] = "0.5"
        a, stop_a = self.hold("a")
        b, stop_b = self.hold("b")
        cmd_b = next(x for x in self.leases() if x["label"] == "b")["pids"][1][0]
        self.set_readings("1 10\n")
        wait_until(lambda: stopped(cmd_b), "the newest run was paused")
        first = self.monitor_pid()
        assert first is not None
        os.kill(first, signal.SIGKILL)
        wait_until(lambda: not running(first), "the monitor died")
        self.assertTrue(stopped(cmd_b))  # SIGKILL: no clean end resumed it
        wait_until(lambda: self.monitor_pid() not in (None, first) and running(self.monitor_pid() or 0),
                   "a new monitor started")
        self.set_readings("1 80\n")
        wait_until(lambda: not stopped(cmd_b), "the new monitor resumed the run")
        stop_a.touch()
        stop_b.touch()
        a.wait(timeout=BACKSTOP_S)
        b.wait(timeout=BACKSTOP_S)

    def test_a_killed_monitor_leaves_nothing_stopped(self) -> None:
        a, stop_a = self.hold("a")
        b, stop_b = self.hold("b")
        cmd_b = next(x for x in self.leases() if x["label"] == "b")["pids"][1][0]
        self.set_readings("1 10\n")
        wait_until(lambda: stopped(cmd_b), "the newest run was paused")
        mon = self.monitor_pid()
        assert mon is not None
        os.kill(mon, signal.SIGTERM)  # an agent stopping a stray process
        wait_until(lambda: not running(mon), "the monitor ended")
        self.assertFalse(stopped(cmd_b), "the monitor ended and left a run stopped")
        self.set_readings("1 80\n")
        stop_a.touch()
        stop_b.touch()
        a.wait(timeout=BACKSTOP_S)
        b.wait(timeout=BACKSTOP_S)


class TheMonitorRigsTeardown(unittest.TestCase):
    """S1056 (BL-1158; BL-2517): `TheMonitor`'s tearDown removes the slot folder only when nothing it started can
    still write into it. A stand-in monitor (a process of its own that adds a file to the folder in a loop and, unless
    it stays until signalled, ends once the folder is gone; it only writes into a folder that exists, never makes
    one) shows the order without a timing race: the folder's removal is wrapped to record, at the moment it starts,
    whether the stand-in could still write there. That the real monitor never makes a removed folder again (fix
    round 1, F1) is held by `test_the_real_monitor_ending_after_the_teardown_makes_no_folder` and
    `TheMonitorNeverMakesItsFolder`."""

    WRITER = ("import os, sys, time\nfolder, stays = sys.argv[1], sys.argv[2] == 'stays'\nn = 0\n"
              "while stays or os.path.isdir(folder):\n"
              "    n += 1\n"
              "    try:\n"
              "        open(os.path.join(folder, f'w-{n}'), 'w').close()\n"
              "    except OSError:\n"
              "        pass\n"
              "    time.sleep(0.001)\n")

    def rig(self, stays: bool = True) -> tuple[TheMonitor, subprocess.Popen[bytes], list[tuple[bool, bool]]]:
        """The rig, its stand-in monitor, and per removal: (the stand-in runs, the folder is where it writes). A
        stand-in that `stays` runs until it is signalled, so only the rig's stop can end it before the removal."""
        rig = TheMonitor("test_a_killed_monitor_leaves_nothing_stopped")
        rig.setUp()
        self.addCleanup(lambda: rig.tmp.cleanup() if Path(rig.tmp.name).exists() else None)
        rig.folder.mkdir(parents=True)
        writer = subprocess.Popen([PY, "-c", self.WRITER, str(rig.folder), "stays" if stays else "ends"],
                                  start_new_session=True)
        self.addCleanup(lambda: (writer.poll() is None and writer.kill(), writer.wait()))
        wait_until(lambda: (rig.folder / "w-1").exists(), "the stand-in writes into the folder")
        seen: list[tuple[bool, bool]] = []
        real = rig.tmp.cleanup

        def cleanup() -> None:
            seen.append((running(writer.pid), rig.folder.is_dir()))
            real()

        rig.tmp.cleanup = cleanup  # type: ignore[method-assign]
        return rig, writer, seen

    def name(self, rig: TheMonitor, writer: subprocess.Popen[bytes]) -> None:
        (rig.folder / "monitor.json").write_text(json.dumps({"pid": writer.pid, "start": hg.identity(writer.pid)}))

    def test_the_named_monitor_has_ended_before_the_folder_is_removed(self) -> None:
        rig, writer, seen = self.rig()
        self.name(rig, writer)
        rig.tearDown()
        self.assertEqual([runs for runs, _ in seen], [False], "the named monitor still ran when the folder went")
        self.assertFalse(Path(rig.tmp.name).exists())

    def test_a_monitor_no_marker_names_cannot_write_into_the_folder_being_removed(self) -> None:
        """The CI case (BL-1158): a monitor that has removed its marker (`monitor.json`) and not yet written its last
        log line, or one a holder launched just before it was killed, is named nowhere; it must not reach the folder
        while it is removed, and it ends by itself once the folder is gone."""
        rig, writer, seen = self.rig(stays=False)
        rig.tearDown()
        self.assertEqual([runs and reachable for runs, reachable in seen], [False])
        self.assertFalse(Path(rig.tmp.name).exists())
        writer.wait(timeout=BACKSTOP_S)  # it ends by itself: its folder is gone

    def test_a_monitor_that_ends_just_before_it_is_stopped_is_not_an_error(self) -> None:
        """BL-2517 (lane/dashboards' first sighting): the monitor ended between the check that it runs and the signal
        that stops it; the signal's ProcessLookupError is the outcome wanted, not an error."""
        rig, writer, seen = self.rig()
        self.name(rig, writer)
        real_kill = os.kill

        def ended_first(pid: int, sig: int) -> None:
            if pid == writer.pid:
                real_kill(pid, signal.SIGKILL)
                writer.wait(timeout=BACKSTOP_S)
                raise ProcessLookupError(3, "No such process")
            real_kill(pid, sig)

        with mock.patch.object(os, "kill", ended_first):
            rig.tearDown()
        self.assertEqual([runs for runs, _ in seen], [False])
        self.assertFalse(Path(rig.tmp.name).exists())

    def test_a_marker_naming_another_process_start_signals_nothing(self) -> None:
        """Fix round 1, F2: a marker whose PID is a live process with another start time (the PID reused) is not
        the monitor; the rig signals nothing (the stand-in ends by itself once its folder is gone, exit 0)."""
        rig, writer, _ = self.rig(stays=False)
        (rig.folder / "monitor.json").write_text(json.dumps({"pid": writer.pid, "start": "Thu Jan  1 00:00:00 1970"}))
        rig.tearDown()
        self.assertEqual(writer.wait(timeout=BACKSTOP_S), 0, "the rig signalled a process its marker does not name")

    def test_the_rig_waits_for_the_monitor_to_end_after_the_signal(self) -> None:
        """Fix round 1, F2: a SIGKILL is not the process's end; the rig removes the folder only once the monitor is
        gone. The signal is delivered late here (0.3 s after the call), as a busy machine may."""
        rig, writer, seen = self.rig()
        self.name(rig, writer)
        real_kill = os.kill

        def late(pid: int, sig: int) -> None:
            if pid != writer.pid:
                real_kill(pid, sig)
                return
            timer = threading.Timer(0.3, real_kill, (pid, sig))
            timer.start()
            self.addCleanup(timer.join)

        with mock.patch.object(os, "kill", late):
            rig.tearDown()
        self.assertEqual([runs for runs, _ in seen], [False], "the folder went while the monitor still ran")

    def test_the_real_monitor_ending_after_the_teardown_makes_no_folder(self) -> None:
        """Fix round 1, F1 (the verifier's repro): the real monitor, past its marker's removal and held just before
        its last `resume_all`, ends after the rig removed the folder; it must not make the folder (or the rig's temp
        folder above it) again."""
        side = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(side, ignore_errors=True))
        child_code = (f"import sys, time\nsys.path.insert(0, {str(REPO / 'scripts')!r})\nimport heavy_gate as hg\n"
                      "from pathlib import Path\nfolder, side = Path(sys.argv[1]), Path(sys.argv[2])\n"
                      "class G(hg.Gate):\n"
                      "    def resume_all(self):\n"
                      "        (side / 'ready').touch()\n"
                      "        while not (side / 'go').exists(): time.sleep(0.01)\n"
                      "        return super().resume_all()\n"
                      "g = G(folder, read=lambda: hg.Reading(1.0, 80.0, None))\n"
                      "sys.exit(hg.monitor(g, hg.Config(folder, interval=0.05, watch=0.05, log_every=0.05)))\n")
        rig = TheMonitor("test_a_killed_monitor_leaves_nothing_stopped")
        rig.setUp()
        self.addCleanup(lambda: shutil.rmtree(rig.tmp.name, ignore_errors=True))
        rig.folder.mkdir(parents=True)
        child = subprocess.Popen([PY, "-c", child_code, str(rig.folder), str(side)], start_new_session=True)
        self.addCleanup(lambda: (child.poll() is None and child.kill(), child.wait()))
        wait_until(lambda: (side / "ready").exists(), "the monitor reached its last resume_all")
        self.assertFalse((rig.folder / "monitor.json").exists())  # its marker is gone: no one can name it
        rig.tearDown()
        (side / "go").touch()
        self.assertEqual(child.wait(timeout=BACKSTOP_S), 0)
        self.assertFalse(Path(rig.tmp.name).exists(), "the ending monitor made the removed folder again")


class TheMonitorNeverMakesItsFolder(unittest.TestCase):
    """Fix round 1, F1: the monitor's last step (`resume_all`) never makes a removed slot folder; with no folder
    nothing is held or paused, so there is nothing to resume."""

    def test_resume_all_on_a_removed_folder_makes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "gone" / "gate"
            self.assertEqual(hg.Gate(folder, out=io.StringIO()).resume_all(), [])
            self.assertFalse((Path(tmp) / "gone").exists())


class TheMonitorsEndReason(Rig):
    def test_a_failed_step_is_logged_and_the_monitor_goes_on(self) -> None:
        """Fix round 2: an OSError in a step, with the folder still there, is a log line, not the end; the end
        reason is the true one ("no slot is held"), not "its folder is gone"."""
        self.folder.mkdir(parents=True)
        holder = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (holder.kill(), holder.wait()))
        (self.folder / "slot-1.json").write_text(json.dumps(
            {"label": "a", "token": "ab", "pids": [[holder.pid, hg.identity(holder.pid)]], "since": 0, "kind": "pid",
             "watch": 1, "pauses": []}))
        calls = [0]

        def read() -> hg.Reading:
            calls[0] += 1
            if calls[0] == 1:
                raise OSError(5, "Input/output error")
            (self.folder / "slot-1.json").unlink(missing_ok=True)  # the holder is done
            return hg.Reading(1.0, 80.0, None)

        gate = hg.Gate(self.folder, read=read, out=io.StringIO())
        cfg = hg.Config(self.folder, interval=0.05, watch=0.05, log_every=0.05)
        handlers = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        try:
            self.assertEqual(hg.monitor(gate, cfg), 0)
        finally:
            for s, h in handlers.items():
                signal.signal(s, h)
        log = hg.MachineLog(self.folder).tail(50)
        self.assertIn("monitor: this step failed: OSError", log)
        self.assertIn("monitor ends (no slot is held)", log)
        self.assertNotIn("its folder is gone", log)


class TheMachineLogFile(unittest.TestCase):
    def test_it_is_bounded_to_two_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(hg, "LOG_MAX_BYTES", 2000):
            log = hg.MachineLog(Path(tmp))
            for i in range(500):
                log.write(f"line {i} " + "x" * 40)
            names = sorted(f.name for f in Path(tmp).iterdir())
            self.assertEqual(names, ["machine.log", "machine.log.1"])
            self.assertLessEqual(sum(f.stat().st_size for f in Path(tmp).iterdir()), 2 * 2000 + 200)
            self.assertIn("line 499", log.tail(3))
            self.assertFalse(str(hg.DEFAULT_FOLDER).startswith(str(REPO)))


class TheCheckTimer(unittest.TestCase):
    """S1033: the pre-push hook's check timer (`gate_timer.py`) under a paused slot."""

    @classmethod
    def setUpClass(cls) -> None:
        import importlib.util  # noqa: PLC0415

        spec = importlib.util.spec_from_file_location("gate_timer_s1033", REPO / "scripts/gate_timer.py")
        assert spec and spec.loader
        cls.gt = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.gt
        spec.loader.exec_module(cls.gt)

    def test_a_paused_check_is_not_stopped_as_hung_and_its_pause_is_not_its_time(self) -> None:
        gt = self.gt
        said: list[str] = []
        start = time.monotonic()
        paused = lambda t0: (time.monotonic() - start, "free memory 10% (below 15%)")  # noqa: E731
        with mock.patch.object(gt, "POLL_S", 0.05):
            out = gt.run_check(["sleep", "1"], REPO, 0.3, True, paused, said.append)
        self.assertEqual(out.status, "passed")
        self.assertGreater(out.paused, 0.5)
        self.assertIn("paused by the heavy-run gate: free memory 10% (below 15%)", said[0])
        # must-not-pass: the same check, not paused, is stopped as hung
        with mock.patch.object(gt, "POLL_S", 0.05):
            out = gt.run_check(["sleep", "1"], REPO, 0.3, True, lambda t0: (0.0, None), said.append)
        self.assertEqual(out.status, "hung")

    def test_a_pause_that_ended_extends_the_limit_by_its_length_only(self) -> None:
        gt = self.gt
        with mock.patch.object(gt, "POLL_S", 0.05):
            out = gt.run_check(["sleep", "1"], REPO, 0.3, True, lambda t0: (0.4, None))
            self.assertEqual(out.status, "hung")  # 0.3 + 0.4 < 1
            out = gt.run_check(["sleep", "0.5"], REPO, 0.3, True, lambda t0: (0.4, None))
            self.assertEqual(out.status, "passed")

    def test_the_pause_is_read_from_the_slots_lease(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            now = hg.machine_clock.now()  # fix rounds 1 and 2: pauses are on the machine-wide clock
            (folder / "slot-2.json").write_text(json.dumps(
                {"label": "pre-push-full", "token": "abcd", "pids": [], "since": now - 100, "kind": "pid",
                 "watch": 1, "pauses": [[now - 50, None]], "paused": {"since": now - 50, "why": "low", "pids": []}}))
            env = {"FT_HEAVY_SLOT": "2:abcd", "FT_HEAVY_GATE_DIR": tmp}
            pauses = self.gt.heavy_slot_pauses(env)
            assert pauses is not None
            seconds, why = pauses(now - 200)
            self.assertAlmostEqual(seconds, 50, delta=2)
            self.assertEqual(why, "low")
            self.assertIsNone(self.gt.heavy_slot_pauses({"FT_HEAVY_GATE_DIR": tmp}))

    def test_a_check_under_a_paused_slot_runs_past_its_limit(self) -> None:
        """End to end through the slot's lease: the paused time since the check started (on the monotonic clock,
        the clock of its limit; F6) is added to its limit. The lease holds an open span and no `paused` record, so
        only the arithmetic keeps the check running, not "paused now"."""
        with tempfile.TemporaryDirectory() as tmp:
            now = hg.machine_clock.now()
            (Path(tmp) / "slot-1.json").write_text(json.dumps(
                {"label": "pre-push-full", "token": "abcd", "pids": [], "since": 0, "kind": "pid", "watch": 1,
                 "pauses": [[now, None]]}))
            pauses = self.gt.heavy_slot_pauses({"FT_HEAVY_SLOT": "1:abcd", "FT_HEAVY_GATE_DIR": tmp})
            with mock.patch.object(self.gt, "POLL_S", 0.05):
                out = self.gt.run_check(["sleep", "1"], REPO, 0.3, True, pauses)
            self.assertEqual(out.status, "passed")

    def test_the_machine_clock_reads_alike_in_two_interpreters(self) -> None:
        """Fix round 2, V2-1 (the verifier's X1): the clock the monitor writes spans on and the check timer reads
        them on is the same in Apple's /usr/bin/python3 (whose `time.monotonic()` starts near zero in each process)
        and this interpreter."""
        other = Path("/usr/bin/python3")
        if not other.exists():
            self.skipTest("no /usr/bin/python3 on this machine (a second interpreter to compare with)")
        clock = str(REPO / "scripts/machine_clock.py")
        a = float(subprocess.run([str(other), clock], capture_output=True, text=True, check=True).stdout)
        b = float(subprocess.run([PY, clock], capture_output=True, text=True, check=True).stdout)
        self.assertLess(abs(a - b), 1.0, (a, b))
        self.assertGreater(a, 1.0)  # seconds since boot, not since the process started

    def test_an_ended_pause_written_by_another_process_extends_the_limit(self) -> None:
        """Fix round 2, V2-4: the realistic case. While the check runs, another process (the monitor; here under
        /usr/bin/python3 where it exists) opens a pause span and closes it 1.6 s later. The check (2 s) runs past
        its limit (1 s) by less than the pause, so it passes; without the pause it is stopped as hung."""
        writer = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else PY
        with tempfile.TemporaryDirectory() as tmp:
            lease = Path(tmp) / "slot-1.json"
            base = {"label": "pre-push-full", "token": "abcd", "pids": [], "since": 0, "kind": "pid", "watch": 1}
            lease.write_text(json.dumps({**base, "pauses": []}))
            code = ("import json, os, sys, time\n"
                    f"sys.path.insert(0, {str(REPO / 'scripts')!r})\n"
                    "import machine_clock\n"
                    f"base = {base!r}\n"
                    "def put(pauses):\n"
                    f"    tmp = {str(lease)!r} + '.tmp'\n"
                    "    open(tmp, 'w').write(json.dumps(dict(base, pauses=pauses)))\n"
                    f"    os.replace(tmp, {str(lease)!r})\n"
                    "time.sleep(0.2)\n"
                    "start = machine_clock.now()\n"
                    "put([[start, None]])\n"
                    "time.sleep(1.6)\n"
                    "put([[start, machine_clock.now()]])\n")
            monitor = subprocess.Popen([writer, "-c", code])
            try:
                pauses = self.gt.heavy_slot_pauses({"FT_HEAVY_SLOT": "1:abcd", "FT_HEAVY_GATE_DIR": tmp})
                with mock.patch.object(self.gt, "POLL_S", 0.05):
                    out = self.gt.run_check(["sleep", "2"], REPO, 1.0, True, pauses)
            finally:
                monitor.wait(timeout=BACKSTOP_S)
            self.assertEqual(out.status, "passed")
            self.assertGreater(out.paused, 1.4)

    def test_the_recorded_time_leaves_the_pause_out(self) -> None:
        gt = self.gt
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(gt, "state_dir", lambda _repo: Path(tmp)), \
                mock.patch.object(gt, "run_check", lambda *a, **k: gt.Outcome("passed", 10.0, paused=7.0)):
            gt.timed(REPO, "pre-push", "check", ["true"], capture=True)
            self.assertEqual(json.loads((Path(tmp) / "times-pre-push.json").read_text())["check"], [3.0])

    def test_stopping_a_paused_check_sends_it_the_stop_at_once(self) -> None:
        """Ctrl-C or SIGTERM to the hook while its check is paused: the check gets SIGTERM and SIGCONT, so its own
        SIGTERM handler runs (a stopped process runs no handler, and would be killed by SIGKILL, GRACE_S later)."""
        code = ("import signal, sys, time\nsignal.signal(signal.SIGTERM, lambda *_: sys.exit(7))\n"
                "print(1, flush=True)\ntime.sleep(60)")
        proc = subprocess.Popen([PY, "-c", code], start_new_session=True, stdout=subprocess.PIPE, text=True)
        assert proc.stdout is not None
        proc.stdout.readline()  # its handler is in place
        os.killpg(proc.pid, signal.SIGSTOP)
        wait_until(lambda: stopped(proc.pid), "stopped")
        started = time.monotonic()
        self.gt.stop_group(proc)
        proc.stdout.close()
        self.assertEqual(proc.returncode, 7)  # its handler ran: it got the SIGTERM, not the SIGKILL
        self.assertLess(time.monotonic() - started, self.gt.GRACE_S)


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
