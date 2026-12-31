"""Meta-tests for how the privacy scan runs detect-secrets (INV-23; S3004): in bounded batches, several at once, each
with its own hang limit, finding what one pass finds, and refusing (exit 2) when any batch cannot run.

Most classes put a fake `uv` first on PATH: a real process that reads the files it is given and behaves as a word in
them says (`HANG`, `GARBAGE`, ...), so one batch among many can fail while its neighbours pass. `SameAsOnePass` runs
the real tool. Planted values are assembled at runtime so this file stays clean for the scanner.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import io
import json
import multiprocessing
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import heavy_gate  # noqa: E402
import privacy_scan as ps  # noqa: E402

FAKE_UV = """#!{python}
import glob, hashlib, json, os, signal, subprocess, sys, time
names = sys.argv[sys.argv.index("--") + 1:]
def say(**row):
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(json.dumps(dict(row, pid=os.getpid())) + "\\n")
say(event="start", argv=sys.argv, utf8=os.environ.get("PYTHONUTF8"), folders=sum(map(os.path.isdir, glob.glob("../*"))))
texts = {{n: open(n, encoding="utf-8", newline="").read() for n in names}}
words = set(" ".join(texts.values()).split())
if "HANG" in words:
    say(event="child", child=subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"]).pid)
    time.sleep(90)
if "SLOW" in words:
    time.sleep(1)
if "MEET" in words:  # ends well only once another batch has run beside this one
    for _ in range(600):
        if open(os.environ["FAKE_LOG"]).read().count('"start"') > 1:
            break
        time.sleep(0.05)
    else:
        sys.exit("no batch beside this one")
if "EXIT" in words:
    sys.exit("boom " + " ".join(names) * 500)
if "ORPHAN" in words:  # the tool dies, a process it started lives on
    say(event="child", child=subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"]).pid)
    sys.exit(3)
if "KILLED" in words:
    os.kill(os.getpid(), signal.SIGKILL)
results = {{n: rows for n, t in texts.items() if (rows := [
    {{"line_number": i, "hashed_secret": line}} for i, line in enumerate(t.split("\\n"), 1) if line.startswith("hit")])}}
if "STRANGER" in words:
    results["blob99999.txt"] = []
if "NEIGHBOUR" in words:  # a file of the scan, but of another batch
    results["blob00000.txt"] = []
read = {{n: hashlib.sha256(open(n, "rb").read()).hexdigest() for n in names}}
if "LEFTOUT" in words:
    del read[names[-1]]
if "CHANGED" in words:
    read[names[-1]] = hashlib.sha256(b"other bytes").hexdigest()
if "READSTRANGER" in words:
    read["blob99999.txt"] = read[names[0]]
out = json.dumps({{"results": results, "read": read}})
if "NOREAD" in words:
    out = json.dumps({{"results": results}})
if "NORESULTS" in words:
    out = json.dumps({{"read": read}})
if "TRAILING" in words:
    out += " and more"
if "FLOOD" in words:
    print("x" * 3_000_000, flush=True)
    time.sleep(90)
if "NOISE" in words:
    print("x" * 3_000_000, file=sys.stderr, flush=True)
    time.sleep(90)
if "GARBAGE" in words:
    out = out[:-1]
if "EMPTY" in words:
    out = ""
if "SHAPE" in words:
    out = json.dumps({{"results": list(results), "read": read}})
if "ROWS" in words:
    out = json.dumps({{"results": {{names[0]: [{{"line_number": 1}}]}}, "read": read}})
say(event="end")
print(out)
if "LATE" in words:  # everything written, then what Python does when it cannot flush
    sys.exit(120)
"""
FAILURES = {
    "HANG": "no end after",
    "GARBAGE": "unreadable",
    "EMPTY": "unreadable",
    "SHAPE": "unreadable",
    "ROWS": "unreadable",
    "EXIT": "exit 1",
    "KILLED": "exit -9",
    "ORPHAN": "exit 3",
    "STRANGER": "unknown file",
    "NEIGHBOUR": "unknown file",
    "READSTRANGER": "unknown file",
    "LEFTOUT": "did not read 1 of its files as written",
    "CHANGED": "did not read 1 of its files as written",
    "NOREAD": "unreadable",
    "NORESULTS": "unreadable",
    "TRAILING": "unreadable",
    "LATE": "exit 120",
    "FLOOD": "of output",
    "NOISE": "of output",
}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def one_word(size: int, at: int, word: str) -> dict[str, str]:
    """`size` texts, `word` in the one at `at`."""
    return {f"f{i}.py": f"{word if i == at else 'plain'}\n" for i in range(size)}


class FakeTool(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "bin").mkdir()
        (self.base / "temp").mkdir()
        self.log = self.base / "log"
        self.log.write_text("")
        uv = self.base / "bin" / "uv"
        uv.write_text(FAKE_UV.format(python=sys.executable))
        uv.chmod(0o755)
        self.env = {"PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(self.log),
                    "FT_HEAVY_WORKERS": "4", "TMPDIR": str(self.base / "temp"),
                    "FT_PRIVACY_DENYLIST": str(self.base / "no-denylist")}
        for patch in (mock.patch.dict(os.environ, self.env),
                      mock.patch.object(tempfile, "tempdir", str(self.base / "temp"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.stop_leftovers)

    def limits(self, **values: float) -> None:
        for name, value in values.items():
            patch = mock.patch.object(ps, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def rows(self, event: str) -> list[dict]:
        return [r for r in map(json.loads, self.log.read_text().splitlines()) if r["event"] == event]

    def pids(self) -> list[int]:
        return [r["pid"] for r in self.rows("start")] + [r["child"] for r in self.rows("child")]

    def stop_leftovers(self) -> None:
        """Only processes this test's own fake tool named in its log."""
        for pid in self.pids():
            if alive(pid):
                os.kill(pid, signal.SIGKILL)

    def assertNothingLeft(self) -> None:
        deadline = time.monotonic() + 30  # an orphan is reaped by init, in its own time
        while (left := [p for p in self.pids() if alive(p)]) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(left, [], "still running")
        self.assertEqual(list((self.base / "temp").iterdir()), [], "temporary files left")


class EveryTextOnce(FakeTool):
    def test_every_text_is_scanned_under_both_names_and_its_hits_are_its_own(self) -> None:
        texts: dict = {}
        want: dict = {}
        for i in range(57):
            ext = (".py", ".txt", ".yaml", ".odd-suffix", "")[i % 5]
            key = f"d/f{i}{ext}" if i % 2 else (f"d/f{i}{ext}", f"{i:040x}")
            texts[key] = "plain\n" * (i % 7) + (f"hit {i}\n" if i % 3 else "")
            if i % 3:
                suffixes = {".txt", ps.suffix(ps._path(key))}
                want[key] = sorted((i % 7 + 1, f"hit {i}", s) for s in suffixes)
        for files in (1, 2, 5, 1000):
            with self.subTest(files=files):
                self.log.write_text("")
                self.limits(BATCH_FILES=files)
                got = ps.detect_secrets(texts)
                self.assertEqual({k: sorted(v) for k, v in got.items()}, want)
                named = [n for r in self.rows("start") for n in r["argv"][r["argv"].index("--") + 1:]]
                self.assertEqual(len(named), len(set(named)))
                self.assertEqual(len(named), sum(1 if ps.suffix(ps._path(k)) == ".txt" else 2 for k in texts))
        self.assertNothingLeft()

    def test_each_batch_runs_the_pinned_tool_with_the_same_rules(self) -> None:
        self.limits(BATCH_FILES=1)
        ps.detect_secrets(one_word(3, 0, "plain"))
        rows = self.rows("start")
        self.assertEqual(len(rows), 6)
        for r in rows:
            before = r["argv"][1:r["argv"].index("--")]
            self.assertEqual(before, ["run", "--project", str(ps.SECRETS_ENV), "--locked", "--quiet", "python",
                                      str(SCRIPTS / "secrets-scan" / "proven_scan.py"), "--cores", "1", "scan", "--no-verify",
                                      "--disable-filter", "detect_secrets.filters.heuristic.is_lock_file",
                                      "--disable-filter", "detect_secrets.filters.heuristic.is_non_text_file"])
            self.assertEqual(r["utf8"], "1")

    def test_a_batch_that_ended_leaves_the_disk_at_once(self) -> None:
        self.limits(BATCH_FILES=1)
        ps.detect_secrets({f"f{i}.txt": "plain\n" for i in range(12)})
        self.assertLessEqual(max(r["folders"] for r in self.rows("start")), 4)  # as many as run at once

    def test_no_texts_start_nothing(self) -> None:
        self.assertEqual(ps.detect_secrets({}), {})
        self.assertEqual(self.rows("start"), [])

    def test_a_scan_of_one_batch_runs_the_tool_as_before(self) -> None:
        # The pre-commit path: one run, with detect-secrets' own process count.
        half = "x" * (ps.ONE_RUN_LOAD // 2 - ps.LINE_LOAD - 1) + "\n"  # two files: exactly the most one run takes
        for texts in (one_word(5, 0, "plain"), {f"f{i}.txt": "plain\n" for i in range(ps.BATCH_FILES)}, {"a.py": half}):
            with self.subTest(files=len(texts)):
                self.log.write_text("")
                ps.detect_secrets(texts)
                (row,) = self.rows("start")
                self.assertNotIn("--cores", row["argv"])
        for texts in ({f"f{i}.txt": "plain\n" for i in range(ps.BATCH_FILES + 1)}, {"a.py": "x" + half}):
            with self.subTest(files=len(texts), more=True):
                self.log.write_text("")
                ps.detect_secrets(texts)
                self.assertEqual([r["argv"][8:10] for r in self.rows("start")], [["--cores", "1"]] * 2)


class Batches(unittest.TestCase):
    def test_bounded_by_count_and_by_load_and_nothing_lost(self) -> None:
        rng = random.Random(3004)
        for _ in range(200):
            loads = {f"n{i}": rng.choice((0, 1, 5, 40, 99, 100, 101, 900)) for i in range(rng.randrange(60))}
            groups = ps.batches(loads, max_files=7, max_load=100)
            self.assertEqual([n for g in groups for n in g], list(loads))
            for g in groups:
                self.assertTrue(g)
                self.assertLessEqual(len(g), 7)
                self.assertTrue(len(g) == 1 or sum(loads[n] for n in g) <= 100, g)

    def test_a_huge_text_is_a_batch_of_its_own(self) -> None:
        loads = {"a": 1, "huge": ps.BATCH_LOAD * 50, "b": 1, "c": 1}
        self.assertEqual(ps.batches(loads), [["a"], ["huge"], ["b", "c"]])

    def test_the_limit_leaves_room_for_the_slowest_text_measured(self) -> None:
        # S3004's worst shape (`k: v` YAML lines, 9 CPU seconds per million of load), twice that since S3005's readings.
        for text in ("x" * 60_000_000, "\n" * 5_000_000, "key: value\n" * 2_000_000):
            load = ps.text_load(text)
            self.assertGreaterEqual(ps.batch_limit(load), 10 * 18 * load / 1e6)
        self.assertGreaterEqual(ps.batch_limit(0), 300)  # the one-pass scan's limit, for the smallest batch

    def test_line_ends_count_as_load(self) -> None:
        for end in ("\n", "\r", "\r\n"):
            self.assertGreaterEqual(ps.text_load(end * 1000), 1000 * ps.LINE_LOAD)

    def test_the_command_line_fits_every_system(self) -> None:
        # Windows allows 32,767 characters; the rest of the command and uv's own paths need part of it.
        longest = {f"blob{10**7 + i}-t.{'x' * 12}": 0 for i in range(1000)}
        for group in ps.batches(longest):
            self.assertLess(sum(len(n) + 3 for n in group), 16_000)


class HowMany(FakeTool):
    def test_the_gates_worker_count_is_used(self) -> None:
        for given, want in (("1", 1), ("4", 4), ("11", 11)):
            with self.subTest(given=given), mock.patch.dict(os.environ, {"FT_HEAVY_WORKERS": given}):
                self.assertEqual(ps.batch_workers(), want)

    def test_outside_the_gate_it_is_the_share_the_gate_would_give(self) -> None:
        for given in ("", "0", "-2", "many", "\u00b2"):
            for cpus in (1, 2, 14, 16, None):
                with self.subTest(given=given, cpus=cpus), mock.patch.object(ps.os, "cpu_count", return_value=cpus), \
                        mock.patch.dict(os.environ, {"FT_HEAVY_WORKERS": given}):
                    os.environ.pop("CI", None)
                    self.assertEqual(ps.batch_workers(), heavy_gate.workers(cpus))

    def test_ci_uses_the_whole_machine(self) -> None:
        with mock.patch.dict(os.environ, {"CI": "true", "FT_HEAVY_WORKERS": ""}), \
                mock.patch.object(ps.os, "cpu_count", return_value=4):
            self.assertEqual(ps.batch_workers(), 4)

    def test_several_run_at_once_and_never_more_than_the_count(self) -> None:
        self.limits(BATCH_FILES=1)
        os.environ["FT_HEAVY_WORKERS"] = "3"
        ps.detect_secrets({f"f{i}.txt": "MEET SLOW\n" for i in range(9)})
        running = most = 0
        for row in map(json.loads, self.log.read_text().splitlines()):
            running += {"start": 1, "end": -1}[row["event"]]
            most = max(most, running)
        self.assertEqual(len(self.rows("end")), 9)
        self.assertGreater(most, 1)
        self.assertLessEqual(most, 3)


class OneBatchFails(FakeTool):
    """One batch among many cannot run: the whole scan is refused, briefly, and nothing stays behind."""

    def failing(self, word: str) -> str:
        self.limits(BATCH_FILES=2, LIMIT_BASE_S=60 if word != "HANG" else 2, LIMIT_LOAD_S=0, OUTPUT_MAX=1_000_000)
        with self.assertRaises(ps.ToolError) as caught:
            ps.detect_secrets(one_word(24, 13, word))
        return str(caught.exception)

    def test_each_failure_refuses_the_scan_and_names_the_batch_and_the_cause(self) -> None:
        for word, cause in FAILURES.items():
            with self.subTest(word=word):
                self.log.write_text("")
                message = self.failing(word)
                self.assertRegex(message, r"batch 14 of 24 \(2 files")
                self.assertIn(cause, message)
                self.assertIn("f13.py", message)
                self.assertLess(len(message), 1200)
                self.assertNothingLeft()

    def test_the_command_exits_2(self) -> None:
        self.limits(BATCH_FILES=2, LIMIT_BASE_S=60, LIMIT_LOAD_S=0, OUTPUT_MAX=1_000_000)
        paths = []
        for i in range(24):
            paths.append(str(self.base / f"f{i}.py"))
            Path(paths[-1]).write_text("plain\n")
        for word in (None, *FAILURES):
            with self.subTest(word=word):
                self.log.write_text("")
                Path(paths[13]).write_text(f"{word or 'plain'}\n")
                if word == "HANG":
                    self.limits(LIMIT_BASE_S=2)
                err = io.StringIO()
                with redirect_stderr(err):
                    self.assertEqual(ps.main([*paths, "--quiet"]), 2 if word else 0, err.getvalue())
                self.limits(LIMIT_BASE_S=60)
                self.assertLess(len(err.getvalue()), 1500)
                self.assertNothingLeft()

    def test_a_failure_in_the_first_or_the_last_batch_counts_too(self) -> None:
        self.limits(BATCH_FILES=1)
        for at in (0, 11):
            with self.subTest(at=at), self.assertRaises(ps.ToolError):
                ps.detect_secrets({k.replace(".py", ".txt"): v for k, v in one_word(12, at, "GARBAGE").items()})
        self.assertNothingLeft()

    def test_a_tool_that_cannot_start(self) -> None:
        self.limits(BATCH_FILES=2)
        os.environ["PATH"] = str(self.base / "temp")  # no uv there
        with self.assertRaisesRegex(ps.ToolError, r"batch 1 of 24 .*could not start"):
            ps.detect_secrets(one_word(24, 0, "plain"))
        self.assertNothingLeft()

    def test_a_later_batch_that_cannot_start(self) -> None:
        self.limits(BATCH_FILES=2)
        real, calls = subprocess.Popen, []

        def popen(*a, **kw):
            calls.append(a)
            if len(calls) == 3:
                raise OSError("no more processes")
            return real(*a, **kw)

        with mock.patch.object(ps.subprocess, "Popen", popen), self.assertRaisesRegex(ps.ToolError, "batch 3 of 24"):
            ps.detect_secrets(one_word(24, 0, "HANG"))
        self.assertNothingLeft()

    def test_a_disk_that_cannot_hold_a_batch(self) -> None:
        with mock.patch.object(ps.Path, "write_bytes", side_effect=OSError("disk full")), \
                self.assertRaisesRegex(ps.ToolError, "could not start: disk full"):
            ps.detect_secrets(one_word(3, 0, "plain"))
        self.assertNothingLeft()


    def test_a_text_that_cannot_be_written_whole(self) -> None:
        # A lone surrogate has no UTF-8 form; leaving it out would scan another text than the one pushed.
        with self.assertRaisesRegex(ps.ToolError, "could not start: .*surrogate"):
            ps.detect_secrets({"a.txt": "plain \ud800\n"})
        self.assertNothingLeft()

    def test_a_huge_text_is_scanned_like_any_other(self) -> None:
        huge = "x" * 25_000_000 + "\nhit\n"
        got = ps.detect_secrets({"a.txt": "hit\n", "huge.txt": huge, "z.txt": "hit\n"})
        self.assertEqual(got, {"a.txt": [(1, "hit", ".txt")], "huge.txt": [(2, "hit", ".txt")], "z.txt": [(1, "hit", ".txt")]})


class Limits(FakeTool):
    def test_time_the_scan_itself_was_paused_is_not_the_batchs(self) -> None:
        # The heavy gate's watchdog, or a suspended terminal, stops the scan and its batches together.
        self.limits(LIMIT_BASE_S=60, LIMIT_LOAD_S=0)
        real, calls = time.monotonic, []

        def jumping() -> float:
            calls.append(1)
            return real() + (100_000 if len(calls) > 5 else 0)

        with mock.patch.object(ps.time, "monotonic", jumping):
            self.assertEqual(ps.detect_secrets({"a.txt": "SLOW\nhit\n"}), {"a.txt": [(2, "hit", ".txt")]})
        self.assertGreater(len(calls), 5)


class Stopped(FakeTool):
    def test_a_stop_signal_ends_every_batch(self) -> None:
        paths = []
        for i in range(8):
            paths.append(str(self.base / f"f{i}.py"))
            Path(paths[-1]).write_text("HANG " + "x" * (ps.BATCH_LOAD // 2) + "\n")
        for sig, args in ((signal.SIGTERM, paths), (signal.SIGINT, paths), (signal.SIGHUP, paths),
                          (signal.SIGTERM, ["--message", paths[0]])):
            with self.subTest(sig=sig.name, args=args[0]):
                self.log.write_text("")
                proc = subprocess.Popen([sys.executable, str(SCRIPTS / "privacy_scan.py"), *args, "--quiet"],
                                        stderr=subprocess.PIPE, text=True, start_new_session=True)
                want = 4 if len(args) == 8 else 1
                deadline = time.monotonic() + 60
                while len(self.rows("child")) < want and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertEqual(len(self.rows("child")), want)
                proc.send_signal(sig)
                _, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 128 + sig, err)
                self.assertNotIn("Traceback", err)
                self.assertNothingLeft()

    def test_an_error_beside_the_batches_ends_them(self) -> None:
        def work() -> None:
            deadline = time.monotonic() + 60
            while not self.rows("child") and time.monotonic() < deadline:
                time.sleep(0.05)
            raise ValueError("own rules")

        with self.assertRaisesRegex(ValueError, "own rules"):
            ps.alongside_detect_secrets({"a.txt": "HANG\n"}, work)
        self.assertNothingLeft()

    def test_a_second_signal_at_any_point_of_the_first_ones_handler(self) -> None:
        """Two signals close together: the second one's handler may run between any two steps of the first one's.
        Whichever step that is, one Stopped comes out."""
        names = [n for n in ("SIGTERM", "SIGINT", "SIGHUP") if hasattr(signal, n)]
        for at in range(1, 12):
            old = {n: signal.getsignal(getattr(signal, n)) for n in names}
            try:
                ps.raise_on_stop_signals()
                handler = signal.getsignal(signal.SIGTERM)
            finally:
                for n, h in old.items():
                    signal.signal(getattr(signal, n), h)
            steps: list[int] = []

            def trace(frame, event, _arg):
                if frame.f_code is not handler.__code__:
                    return None
                frame.f_trace_opcodes = True
                if event == "opcode":
                    steps.append(1)
                    if len(steps) == at:
                        sys.settrace(None)
                        handler(signal.SIGINT, None)
                return trace

            with self.subTest(at=at), self.assertRaises(ps.Stopped):
                sys.settrace(trace)
                try:
                    handler(signal.SIGTERM, None)
                finally:
                    sys.settrace(None)
        self.assertGreaterEqual(len(steps), 1)

    def test_a_signal_just_before_the_wait_for_the_batches_is_not_held_until_their_end(self) -> None:
        """Python runs a signal's handler between two steps of the main thread, so one that lands as the thread goes
        to sleep waits for it to wake. An exception set from another thread is delivered the same way, never inside
        a sleep, and so shows any wait without an end: the batch here hangs for 90 s."""
        main = threading.main_thread().ident

        def interrupt() -> None:
            deadline = time.monotonic() + 60
            while not self.rows("child") and time.monotonic() < deadline:
                time.sleep(0.05)
            time.sleep(0.5)  # the main thread is in its wait by now
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(main), ctypes.py_object(KeyboardInterrupt))

        helper = threading.Thread(target=interrupt)
        helper.start()
        start = time.monotonic()
        with self.assertRaises(KeyboardInterrupt):
            ps.alongside_detect_secrets({"a.txt": "HANG\n"}, lambda: None)
        self.assertLess(time.monotonic() - start, 80)
        helper.join()
        self.assertNothingLeft()

    def test_no_mode_starts_a_batch_in_the_thread_that_gets_signals(self) -> None:
        # A signal raised while a process starts would lose it: the main thread never starts one.
        seen: list[object] = []

        def fake(texts: dict, stop: threading.Event) -> dict:
            seen.append(threading.current_thread())
            return {}

        with mock.patch.object(ps, "detect_secrets", fake):
            ps.run_message("commit message", "a subject\n", [])
            ps.run(["a.md"], lambda p: b"text\n", [])
        self.assertEqual(len(seen), 2)
        self.assertNotIn(threading.main_thread(), seen)

    def test_a_stop_before_the_first_batch_starts_nothing(self) -> None:
        stop = threading.Event()
        stop.set()
        with self.assertRaises(ps.ToolError):
            ps.detect_secrets({"a.txt": "plain\n"}, stop)
        self.assertEqual(self.rows("start"), [])


def raw(seed: str, chars: str, length: int) -> str:
    """`length` characters of `chars`, the same for the same seed."""
    rng = random.Random(seed)
    return "".join(rng.choice(chars) for _ in range(length))


LOWER, HEX = "abcdefghijklmnopqrstuvwxyz0123456789", "0123456789abcdef"
MIXED = LOWER + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def planted(seed: str) -> dict[str, str]:
    """{detect-secrets' name of the type: a line it finds}, one for each of its detectors."""

    def b64(value: object) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    word = "pass" + "word"
    return {
        "Artifactory Credentials": f'x: "AKC{raw(seed + "a", MIXED, 24)}"',
        "AWS Access Key": f'"AKIA{raw(seed + "b", MIXED.upper()[:36], 16)}"',
        "Azure Storage Account access key": f"AccountKey={raw(seed + 'c', MIXED, 86)}==",
        "Basic Auth Credentials": f"https://bob:{raw(seed + 'd', MIXED, 12)}@host.example/",
        "Cloudant Credentials": f'cloudant_{word} = "{raw(seed + "e", HEX, 64)}"',
        "Discord Bot Token": f"M{raw(seed + 'f', MIXED, 23)}.{raw(seed + 'g', MIXED, 6)}.{raw(seed + 'h', MIXED, 27)}",
        "GitHub Token": f"ghp_{raw(seed + 'i', MIXED, 36)}",
        "GitLab Token": f"glpat-{raw(seed + 'j', MIXED, 20)}",
        "Base64 High Entropy String": f'"{raw(seed + "k", MIXED + "+/", 64)}"',
        "Hex High Entropy String": f'"{raw(seed + "l", HEX, 40)}"',
        "IBM Cloud IAM Key": f'ibm_cloud_iam_key = "{raw(seed + "m", MIXED, 44)}"',
        "IBM COS HMAC Credentials": f'cos_secret_access_key = "{raw(seed + "n", HEX, 48)}"',
        "Public IP (ipv4)": f"host 93.184.{int(raw(seed + 'o', '12345678', 2))}.34",
        "JSON Web Token": f"{b64({'alg': 'HS256'})}.{b64({'sub': seed})}.{raw(seed + 'p', MIXED, 43)}",
        "Secret Keyword": f'{word} = "{raw(seed + "q", LOWER, 9)}"',
        "Mailchimp Access Key": f"{raw(seed + 'r', LOWER, 32)}-us12",
        "NPM tokens": f"//registry.example/:_auth{'Token'}=npm_{raw(seed + 's', MIXED, 30)}",
        "OpenAI Token": f"sk-{raw(seed + 't', MIXED, 20)}T3Blbk{'FJ'}{raw(seed + 'u', MIXED, 20)}",
        "Private Key": f"-----BEGIN RSA {'PRIVATE'} KEY-----",
        "PyPI Token": f"pypi-AgEIcHlwaS5vcmc{raw(seed + 'v', MIXED, 80)}",
        "SendGrid API Key": f"SG.{raw(seed + 'w', MIXED, 22)}.{raw(seed + 'x', MIXED, 43)}",
        "Slack Token": f"xoxb-{raw(seed + 'y', '123456789', 11)}-{raw(seed + 'z', LOWER, 24)}",
        "SoftLayer Credentials": f'softlayer_api_key = "{raw(seed + "0", LOWER, 64)}"',
        "Square OAuth Secret": f"sq0csp-{raw(seed + '1', MIXED, 43)}",
        "Stripe Access Key": f"sk_live_{raw(seed + '2', MIXED, 24)}",
        "Telegram Bot Token": f"{raw(seed + '3', '123456789', 9)}:{raw(seed + '4', MIXED, 35)}",
        "Twilio API Key": f"AC{raw(seed + '5', LOWER, 32)}",
    }


# Every file type detect-secrets tells apart (its keyword and entropy rules, its config and YAML readers, and the names
# and extensions its skipped filters would skip), and types of this repository.
SUFFIXES = (".py", ".cls", ".example", ".go", ".java", ".js", ".php", ".m", ".swift", ".tf", ".yaml", ".yml", ".eyaml",
            ".cs", ".c", ".cpp", ".ini", ".cfg", ".properties", ".toml", ".json", ".lock", ".css", ".svg", ".map",
            ".ts", ".vue", ".md", ".rs", ".sh", ".beancount", ".txt", "", ".odd-suffix")


def corpus() -> dict:
    """Planted texts: every detector's line in every file type, one detector a file, the same value in two files,
    marks and pins, odd line ends, unparsable YAML, clean and empty files, and range and message keys."""
    texts: dict = {}
    for ext in SUFFIXES:
        lines = list(planted(ext).values())
        texts[f"all{ext}"] = "\n\n".join(lines) + "\n"
        value = lines[8].strip('"')
        texts[(f"shapes{ext}", hashlib.sha1(ext.encode()).hexdigest())] = (
            f"key: |\n  {value}\nother: {value}\nb={value}\r\nname := {lines[14]}\n[section]\nk = {value}\n")
    for i, (kind, line) in enumerate(planted("one").items()):
        texts[f"one/{i}.conf"] = f"# {kind[:3]}\n{line}\n"
    same = planted("same")["Base64 High Entropy String"]
    texts |= {"same/a.py": f"x = {same}\n", "same/b.py": f"y = 1\nx = {same}\n",
              "marked.py": f"x = {same}  # privacy-scan: allow secret-entropy\n",
              "pragma.py": f"x = {same}  # pragma: allowlist secret\n",
              "pin.json": f'"sha256": "{raw("pin", HEX, 64)}"\n', "bad.yaml": f"bad: [\n  k: {same}\n",
              "sep.yaml": f"a: 1\u2028k: {same}\nb: caf\u00e9\n", "empty.py": "", "blank.md": "\n\n\n", "clean.md": "prose\n",
              "commit 0123456789ab message": f"S3004: subject\n\nkey = {same}\n"}
    return texts


def command(*files: str) -> list[str]:
    return ["uv", "run", "--project", str(SCRIPTS / "secrets-scan"), "--locked", "--quiet", "detect-secrets", "scan",
            "--no-verify", "--disable-filter", "detect_secrets.filters.heuristic.is_lock_file",
            "--disable-filter", "detect_secrets.filters.heuristic.is_non_text_file", "--", *files]


# Types a pool process of detect-secrets 1.5.0 skips although its filter is off (proven_scan.py); alone, it reads them.
SKIPPED_IN_A_POOL = (".css", ".svg", ".map", ".lock")


def one_pass(texts: dict, alone: bool = True) -> tuple[dict, set[str]]:
    """What the scan did before S3004, written out here on its own: one run over every file, without a time limit;
    and, unless `alone` is off, a run for each file that run skips. ({text: its hits}, the types found)."""
    names: dict[str, tuple] = {}
    for i, key in enumerate(texts):
        ext = ps.suffix(key[0] if isinstance(key, tuple) else key)
        names[f"blob{i:05d}.txt"] = (key, ".txt")
        if ext != ".txt":
            names[f"blob{i:05d}-t{ext}"] = (key, ext)
    with tempfile.TemporaryDirectory() as tmp:
        for name, (key, _) in names.items():
            (Path(tmp) / name).write_text(texts[key], encoding="utf-8", newline="")
        groups = [list(names)] + [[n] for n in names if alone and n.endswith(SKIPPED_IN_A_POOL)]
        results: dict = {}
        for group in groups:
            out = subprocess.run(command(*group), cwd=tmp, capture_output=True, text=True, check=True,
                                 env={**os.environ, "PYTHONUTF8": "1"}).stdout
            results |= json.loads(out)["results"]
    hits: dict = {}
    for name in sorted(results):
        key, ext = names[name]
        hits.setdefault(key, []).extend((r["line_number"], r["hashed_secret"], ext) for r in results[name])
    return hits, {r["type"] for found in results.values() for r in found}


class SameAsOnePass(unittest.TestCase):
    """The real tool: batches of any size find the same, and lose nothing one pass of the tool alone finds."""

    def test_the_findings_are_equal_over_every_detector_and_file_type(self) -> None:
        texts = corpus()
        want, kinds = one_pass(texts)
        # Every detector but the public IP one, whose hits detect-secrets' own `is_not_alphanumeric_string` filter
        # always drops (an address has no letter).
        self.assertEqual(kinds, set(planted("x")) - {"Public IP (ipv4)"}, "a detector not reached, or a new one")
        reported = sorted(str(f) for f in ps.entropy_findings(texts, want))
        before, _ = one_pass(texts, alone=False)
        self.assertEqual(sorted(str(f) for f in ps.entropy_findings(texts, before)), reported)
        self.assertGreater(len(reported), 27 * len(SUFFIXES) // 2)
        whole = {k: sorted(v) for k, v in ps.detect_secrets(texts).items()}  # one run: more than the tool alone (S3005)
        for key, hits in want.items():
            self.assertLessEqual(set(hits), set(whole[key]), key)
        found = sorted(str(f) for f in ps.entropy_findings(texts, whole))
        self.assertLessEqual(set(reported), set(found))
        for files, load in ((3, ps.BATCH_LOAD), (11, ps.BATCH_LOAD), (1000, 5_000), (ps.BATCH_FILES, ps.BATCH_LOAD)):
            with self.subTest(files=files, load=load), mock.patch.object(ps, "BATCH_FILES", files), \
                    mock.patch.object(ps, "BATCH_LOAD", load), mock.patch.object(ps, "ONE_RUN_LOAD", 0):
                got = ps.detect_secrets(texts)
                self.assertEqual({k: sorted(v) for k, v in got.items()}, whole)
                self.assertEqual(sorted(str(f) for f in ps.entropy_findings(texts, got)), found)


def bare(seed: str) -> str:
    return raw(seed, MIXED, 64)


MARK = "  # privacy-scan: allow secret-entropy"
INI = "[a]\nk = v\n"
# {what: (text, the line of the secret)}: what the tool alone does not find (BL-3010), and what only its own readings do.
MISSED = {
    "INI comment #": (f'{INI}# old "{bare("1")}"\n', 3),
    "INI comment ;": (f'{INI}; old "{bare("2")}"\n', 3),
    "INI section name": (f'{INI}["{bare("3")}"]\nz = 1\n', 3),
    "below a tabbed key": (f'[a]\nk\t= v\n\tw\nq = "{bare("4")}"\n', 4),
    "beside a pin": (f'sha256 = "{raw("5", HEX, 64)}"\nAUTH={bare("6")}\n', 2),
    "beside a mark": (f'x = "{bare("7")}"{MARK}\nAUTH={bare("8")}\n', 2),
    "beside prose": (f"some prose here\nAUTH={bare('9')}\n", 2),
    "beside prose, colon": (f"some prose here\nauth: {bare('10')}\n", 2),
    "in a comment, unquoted": (f"{INI}# AUTH={bare('11')}\n", 3),
    "before a comment": (f"some prose here\nAUTH={bare('12')} # note\n", 2),
    "two on a line, the second": (f"some prose here\nA={'a' * 16} B={bare('13')}\n", 2),
    "in braces": (f"some prose here\n{{auth: {bare('14')}}}\n", 2),
    "without a last line end": (f"some prose here\nAUTH={bare('27')}", 2),
    "after spaces and a tab": (f"some prose here\nAUTH = \t{bare('28')}\n", 2),
    "with every character": (f"some prose here\nAUTH=+/_-{bare('29')}-_/+==\n", 2),
    "beginning like another prefix": (f"some prose here\nAUTH=key-{bare('30')}\n", 2),
    **{f"before {end!r}": (f"some prose here\nset AUTH={bare(end)}{end} now\n", 2) for end in "`.:#!?%@*\\,;&|<>)]}\u2026"},
    "after CRLF lines": (f"some prose here\r\nAUTH={bare('15')}\r\n", 2),
    "beginning like a hash": (f"some prose here\nAUTH=sha{bare('23')}\n", 2),
    "alone": (f"AUTH={bare('16')}\n", 1),
    "an INI value": (f"{INI}q = {bare('17')}\n", 3),
    "a YAML scalar": (f"a: 1\nb: {bare('18')}\n", 2),
    "a YAML block": (f"a: |\n  {bare('19')}\n", 2),
}


class EveryLineChecked(unittest.TestCase):
    """S3005 (BL-3010), with the real tool: its detectors get every line of a file, and every reading of it."""

    def lines_found(self, texts: dict[str, str]) -> dict[str, set[int]]:
        found: dict[str, set[int]] = {name: set() for name in texts}
        for f in ps.entropy_findings(texts):
            found[f.path].add(f.line)
        return found

    def test_a_secret_is_found_wherever_its_line_is(self) -> None:
        names = [(what, f"{what}{ext}") for what in MISSED for ext in (".txt", ".toml", ".md", ".cfg", ".yaml")]
        texts = {name: MISSED[what][0] for what, name in names}
        want = {name: {MISSED[what][1]} for what, name in names}
        self.assertEqual(self.lines_found(texts), want)
        with mock.patch.object(ps, "BATCH_FILES", 7), mock.patch.object(ps, "ONE_RUN_LOAD", 0):
            self.assertEqual(self.lines_found(texts), want)

    def test_a_secret_alone_in_a_scan_is_found(self) -> None:
        for what in ("INI comment #", "beside a pin", "beside prose"):  # one of each cause; one file runs without a pool
            with self.subTest(what=what):
                text, line = MISSED[what]
                self.assertEqual(self.lines_found({"a.txt": text}), {"a.txt": {line}})

    def test_the_tools_own_readings_are_kept(self) -> None:
        # A value on a line of its own, which only the YAML reading puts in quotes, below a hit that is excused.
        # The key written twice makes the INI reader give up.
        text = f'a: "{bare("24")}"{MARK}\nb: 1\nb: 1\nc:\n  {bare("25")}\n'
        self.assertEqual(self.lines_found({"a.yaml": text}), {"a.yaml": {4}})  # the line of its key

    def test_a_mark_or_pin_excuses_the_value_on_its_own_line_only(self) -> None:
        # Verifier F1: the tool keeps one hit for a value in a file; the excused line's must not stand for the others.
        v, h = bare("31"), raw("32", HEX, 64)
        texts = {"comment.toml": (f'[s]\n# old: "{v}"{MARK}\nauth = "{v}"\n', {3}), "after.cfg": (f'[a]\nAUTH={v}\nx = "{v}"{MARK}\n', {2}),
                 "pin.cfg": (f'[a]\n# sha256 = "{h}"\napi_seed = {h}\n', {3}), "pin after.cfg": (f'[a]\nseed = {h}\nsha256 = "{h}"\n', {2}),
                 "a.yaml": (f'seed: {v}\nx: "{v}"{MARK}\n', {1}), "plain.py": (f'x = "{v}"{MARK}\ny = "{v}"\nz = "{v}"\n', {2, 3}),
                 "prose.md": (f"prose here\n`x={v}`{MARK}\n`x={v}`\n", {3})}
        self.assertEqual(self.lines_found({n: t for n, (t, _) in texts.items()}), {n: lines for n, (_, lines) in texts.items()})

    def test_every_detector_reads_an_ini_comment(self) -> None:
        # Our own rules do not count here: only detect-secrets' hits are looked at.
        texts = {kind: f"{INI}# {line}\n" for kind, line in planted("comment").items() if kind != "Public IP (ipv4)"}
        got = ps.detect_secrets(texts)
        self.assertEqual({kind for kind in texts if any(line == 3 for line, _, _ in got.get(kind, []))}, set(texts))

    def test_what_is_no_secret_stays_quiet(self) -> None:
        digest = base64.b64encode(hashlib.sha512(b"x").digest()).decode()
        texts = {"marked": f"some prose here\nAUTH={bare('20')}{MARK}\n",
                 "pinned": f'prose here\nsha256: "{raw("21", HEX, 64)}"\n',
                 "lock": f"a: 1\nresolution: {{integrity: sha512-{digest}}}\n",
                 "code": "prose here\nx = some_function_name(argument)\npassword = read_the_password()\n"
                         f"x = {bare('33')}(1)\nx = {bare('34')}[1]\nx = {bare('35')}.name\n",
                 "image": f"FROM python@sha256:{raw('36', HEX, 64)} AS base\nprose here\n",
                 "requirement": f"prose here\n    --hash=sha256:{raw('37', HEX, 64)} \\\n",
                 "hash in a string": f'prose here\nx = [{{ hash = "sha256:{raw("22", HEX, 64)}" }}]\n'}
        self.assertEqual(self.lines_found(texts), {name: set() for name in texts})


class EveryFileRead(unittest.TestCase):
    """V1 (S3004 fix round 1), with the real tool: detect-secrets says nothing, and exits 0, when it does not read a
    file. The scan passes only on the tool's own digest of every file it was given."""

    SECRET = f'token = "{raw("unread", MIXED + "+/", 64)}"\n'
    HARM = {"cannot be opened": "chmod 000 {}", "is gone": "rm -f {}", "is empty": "for f in {}; do : > $f; done",
            "is not UTF-8": "for f in {}; do printf '\\377' > $f; done",
            "has other text": "for f in {}; do echo 'x = 1' > $f; done"}

    def harmed(self, harm: str) -> None:
        """A `uv` first on PATH that harms the files the tool is about to read, then runs the real one."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        uv = Path(tmp.name) / "uv"
        uv.write_text(f'#!/bin/sh\n{harm}\nexec "{shutil.which("uv")}" "$@"\n')
        uv.chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{tmp.name}{os.pathsep}{os.environ['PATH']}"}))

    def test_a_file_the_tool_does_not_read_refuses_the_scan(self) -> None:
        shapes = {"alone": ({"a.txt": self.SECRET}, 200), "one run": ({"a.py": self.SECRET, "b.md": "x\n"}, 200),
                  "batches": ({"a.py": self.SECRET} | {f"b{i}.md": "x\n" for i in range(3)}, 2),
                  "batches of one": ({"a.py": self.SECRET, "b.md": "x\n"}, 1)}
        for why, harm in self.HARM.items():
            for shape, (texts, files) in shapes.items():
                for glob in ("blob00000*", "blob00000.txt", "blob00000-t*"):
                    if shape == "alone" and "-t" in glob:
                        continue
                    with self.subTest(why=why, shape=shape, glob=glob), mock.patch.dict(os.environ), \
                            mock.patch.object(ps, "BATCH_FILES", files):
                        self.harmed(f"if ls {glob} >/dev/null 2>&1; then {harm.format(glob)}; fi")
                        with self.assertRaisesRegex(ps.ToolError, "did not read [12] of its files as written: .'blob00000"):
                            ps.detect_secrets(texts)

    def test_the_command_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.py"
            path.write_text(self.SECRET)
            for harm, want in ((":", 1), ("chmod 000 blob00000*", 2), ("rm -f blob00000*", 2)):
                with self.subTest(harm=harm), mock.patch.dict(os.environ), redirect_stderr(io.StringIO()):
                    self.harmed(harm)
                    self.assertEqual(ps.main([str(path), "--quiet"]), want)

    def test_a_file_is_read_under_its_own_suffix_in_a_pool_too(self) -> None:
        got = ps.detect_secrets({f"a{ext}": self.SECRET for ext in SKIPPED_IN_A_POOL})
        for ext in SKIPPED_IN_A_POOL:
            self.assertEqual({suffix for _, _, suffix in got[f"a{ext}"]}, {".txt", ext})

    def run_as(self, before: str, *args: str, files: dict[str, str], workers: bool = False, method: str | None = None
               ) -> subprocess.CompletedProcess[str]:
        """`proven_scan.py` as the main module, after `before`, over `files`. With `workers`, `before` runs in every
        process of the run, the pool's too, as a `sitecustomize` (S1072): a pool that spawns its processes (macOS,
        Windows) runs the script again in each, never `before`, so a change made only in the main process would not
        reach the files the pool reads (Linux forks, and copies it). `method`: the pool's start method, set in the main
        process, so a test proves its case for each one this system has, not only its default."""
        script = str(SCRIPTS / "secrets-scan" / "proven_scan.py")
        start = f"multiprocessing.set_start_method({method!r}, force=True)\n" if method else ""
        code = f"import sys, multiprocessing, runpy\n{start}{'' if workers else before}\nsys.argv = sys.argv[1:]\n" \
               "runpy.run_path(sys.argv[0], run_name='__main__')"
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as site:
            env = {**os.environ, "PYTHONUTF8": "1"}
            if workers:
                (Path(site) / "sitecustomize.py").write_text(before + "\n")
                env["PYTHONPATH"] = os.pathsep.join([site, *filter(None, [env.get("PYTHONPATH")])])
            for name, text in files.items():
                (Path(tmp) / name).write_text(text, encoding="latin-1")  # so a letter past ASCII is no UTF-8
            if "blocked.txt" in files:
                (Path(tmp) / "blocked.txt").chmod(0)
            return subprocess.run(["uv", "run", "--project", str(SCRIPTS / "secrets-scan"), "--locked", "--quiet", "python",
                                   "-c", code, script, "--cores", "2", "scan", *args, "--", *files, "gone.txt"],
                                  cwd=tmp, capture_output=True, text=True, check=False, env=env)

    def test_the_proof_holds_however_a_pool_starts_its_processes(self) -> None:
        # macOS and Windows spawn them, Linux forks them; every way this system has is tried.
        files = {"a.py": self.SECRET, "b.svg": self.SECRET, "blocked.txt": self.SECRET, "c.md": "x\n"}
        want = {n: hashlib.sha256(t.encode()).hexdigest() for n, t in files.items() if n != "blocked.txt"}
        for method in multiprocessing.get_all_start_methods():
            with self.subTest(method=method):
                r = self.run_as(f"multiprocessing.set_start_method({method!r})", "--no-verify", "--disable-filter",
                                "detect_secrets.filters.heuristic.is_non_text_file", files=files)
                self.assertEqual(r.returncode, 0, r.stderr)
                out = json.loads(r.stdout)
                self.assertEqual(out["read"], want)
                self.assertEqual(set(out["results"]), {"a.py", "b.svg"})

    def test_a_tool_that_reads_another_way_proves_nothing(self) -> None:
        # As an update might: the wrapped places are not used, or not there. Then no file is in `read`, or it fails.
        other_way = ("from detect_secrets.core import scan\nold = scan.scan_file\n"
                     "def scan_file(name):\n    list(open(name))\n    return iter(())\nscan.scan_file = scan_file")
        for method in multiprocessing.get_all_start_methods():  # S1072: each way a pool starts its processes
            with self.subTest(method=method):
                r = self.run_as(other_way, "--no-verify", files={"a.py": self.SECRET, "b.py": "x\n"}, workers=True,
                                method=method)
                self.assertEqual((r.returncode, json.loads(r.stdout)["read"]), (0, {}), r.stderr)
        r = self.run_as("from detect_secrets.core import scan\ndel scan._get_lines_from_file", "--no-verify",
                        files={"a.py": self.SECRET})
        self.assertNotEqual(r.returncode, 0)

    def test_a_file_whose_text_the_tool_does_not_get_whole_is_not_read(self) -> None:
        # It opens both; the first cannot be decoded, the second fails on the way (1.5.0 swallows either).
        r = self.run_as("", "--no-verify", files={"a.py": "x\n", "latin.py": "caf\u00e9\n"})
        self.assertEqual((r.returncode, set(json.loads(r.stdout)["read"])), (0, {"a.py"}), r.stderr)
        fails = ("from detect_secrets.core import scan\nold = scan._get_lines_from_file\ndef lines(name):\n"
                 "    yield from old(name)\n    if name == 'b.py':\n        raise OSError('read error')\n"
                 "scan._get_lines_from_file = lines")
        for method in multiprocessing.get_all_start_methods():  # S1072: each way a pool starts its processes
            with self.subTest(method=method):
                r = self.run_as(fails, "--no-verify", files={"a.py": "x\n", "b.py": "x\n"}, workers=True, method=method)
                self.assertEqual((r.returncode, set(json.loads(r.stdout)["read"])), (0, {"a.py"}), r.stderr)

    def test_a_file_whose_detectors_fail_on_the_way_is_not_read(self) -> None:
        # In the first reading, and in the last (the quoted values): the tool swallows an OSError there too (S3005).
        for at, method in [(at, m) for at in ("plain", '"' + "v" * 16 + '"')
                           for m in multiprocessing.get_all_start_methods()]:  # S1072: each way a pool starts
            with self.subTest(at=at, method=method):
                fails = ("from detect_secrets.core import scan\nold = scan._process_line_based_plugins\n"
                         "def detectors(lines, filename):\n    yield from old(lines=lines, filename=filename)\n"
                         f"    if any(line.strip() == {at!r} for _, line in lines):\n        raise OSError('failed')\n"
                         "scan._process_line_based_plugins = detectors")
                r = self.run_as(fails, "--no-verify", files={"a.py": "x\n", "b.py": f"plain\nk={'v' * 16}\n"},
                                workers=True, method=method)
                self.assertEqual((r.returncode, set(json.loads(r.stdout)["read"])), (0, {"a.py"}), r.stderr)

    def test_the_digest_is_of_the_handle_the_tool_reads(self) -> None:
        # The file is replaced as soon as it is opened once: a second open, for the digest or for the lines, would
        # see the other text, and the digest would not be of what was scanned.
        swaps = ("import builtins, os\nreal = builtins.open\ndef once(name, *a, **k):\n    f = real(name, *a, **k)\n"
                 "    if name == 'a.py':\n        with real('new', 'w') as g:\n            g.write('x = 1')\n"
                 "        os.replace('new', 'a.py')\n    return f\nbuiltins.open = once")
        r = self.run_as(swaps, "--no-verify", files={"a.py": self.SECRET})
        out = json.loads(r.stdout)
        self.assertEqual(out["read"], {"a.py": hashlib.sha256(self.SECRET.encode()).hexdigest()}, r.stderr)
        self.assertEqual(set(out["results"]), {"a.py"})

    def test_it_refuses_to_run_with_verification_on(self) -> None:
        # Texts without any token: nothing could be sent even if it ran.
        for files in ({"a.py": "x\n"}, {}):
            r = self.run_as("", files={"b.py": "y\n", **files})
            self.assertEqual(r.returncode, 1)
            self.assertIn("run it with --no-verify", r.stderr)
            self.assertEqual(r.stdout, "")


if __name__ == "__main__":
    unittest.main()
