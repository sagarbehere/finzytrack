"""Meta-tests for how the privacy scan runs detect-secrets (INV-23; S3004): in bounded batches, several at once, each
with its own hang limit, finding what one pass finds, and refusing (exit 2) when any batch cannot run.

Most classes put a fake `uv` first on PATH: a real process that reads the files it is given and behaves as a word in
them says (`HANG`, `GARBAGE`, ...), so one batch among many can fail while its neighbours pass. `SameAsOnePass` runs
the real tool. Planted values are assembled at runtime so this file stays clean for the scanner.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import random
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
import glob, json, os, signal, subprocess, sys, time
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
out = json.dumps({{"results": results}})
if "GARBAGE" in words:
    out = out[:-1]
if "EMPTY" in words:
    out = ""
if "SHAPE" in words:
    out = json.dumps({{"results": list(results)}})
if "ROWS" in words:
    out = json.dumps({{"results": {{names[0]: [{{"line_number": 1}}]}}}})
say(event="end")
print(out)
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


@unittest.skipIf(sys.platform == "win32", "the fake tool is a POSIX script; no hook runs there")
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
            self.assertEqual(before, ["run", "--project", str(ps.SECRETS_ENV), "--locked", "--quiet", "detect-secrets",
                                      "--cores", "1", "scan", "--no-verify",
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
                self.assertEqual([r["argv"][6:9] for r in self.rows("start")], [["detect-secrets", "--cores", "1"]] * 2)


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
        # The journal's measurement: at most 9 CPU seconds per million of load (`k: v` YAML lines), about 5 usually.
        for text in ("x" * 60_000_000, "\n" * 5_000_000, "key: value\n" * 2_000_000):
            load = ps.text_load(text)
            self.assertGreaterEqual(ps.batch_limit(load), 10 * 9 * load / 1e6)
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
        self.limits(BATCH_FILES=2, LIMIT_BASE_S=60 if word != "HANG" else 2, LIMIT_LOAD_S=0)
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
        self.limits(BATCH_FILES=2, LIMIT_BASE_S=60, LIMIT_LOAD_S=0)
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
        with mock.patch.object(ps.Path, "write_text", side_effect=OSError("disk full")), \
                self.assertRaisesRegex(ps.ToolError, "could not start: disk full"):
            ps.detect_secrets(one_word(3, 0, "plain"))
        self.assertNothingLeft()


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


def one_pass(texts: dict) -> tuple[dict, set[str]]:
    """What the scan did before S3004, written out here on its own: one run over every file, without a time limit.
    ({text: its hits}, the types found)."""
    names: dict[str, tuple] = {}
    for i, key in enumerate(texts):
        ext = ps.suffix(key[0] if isinstance(key, tuple) else key)
        names[f"blob{i:05d}.txt"] = (key, ".txt")
        if ext != ".txt":
            names[f"blob{i:05d}-t{ext}"] = (key, ext)
    with tempfile.TemporaryDirectory() as tmp:
        for name, (key, _) in names.items():
            (Path(tmp) / name).write_text(texts[key], encoding="utf-8", newline="")
        out = subprocess.run(
            ["uv", "run", "--project", str(SCRIPTS / "secrets-scan"), "--locked", "--quiet", "detect-secrets", "scan",
             "--no-verify", "--disable-filter", "detect_secrets.filters.heuristic.is_lock_file",
             "--disable-filter", "detect_secrets.filters.heuristic.is_non_text_file", "--", *names],
            cwd=tmp, capture_output=True, text=True, check=True, env={**os.environ, "PYTHONUTF8": "1"}).stdout
    hits: dict = {}
    for name, found in json.loads(out)["results"].items():
        key, ext = names[name]
        hits.setdefault(key, []).extend((r["line_number"], r["hashed_secret"], ext) for r in found)
    return hits, {r["type"] for found in json.loads(out)["results"].values() for r in found}


class SameAsOnePass(unittest.TestCase):
    """The real tool: batches of any size find exactly what one pass over the same texts finds."""

    def test_the_findings_are_equal_over_every_detector_and_file_type(self) -> None:
        texts = corpus()
        want, kinds = one_pass(texts)
        # Every detector but the public IP one, whose hits detect-secrets' own `is_not_alphanumeric_string` filter
        # always drops (an address has no letter).
        self.assertEqual(kinds, set(planted("x")) - {"Public IP (ipv4)"}, "a detector not reached, or a new one")
        reported = [str(f) for f in ps.entropy_findings(texts, want)]
        self.assertGreater(len(reported), 27 * len(SUFFIXES) // 2)
        for files, load in ((3, ps.BATCH_LOAD), (11, ps.BATCH_LOAD), (1000, 5_000), (ps.BATCH_FILES, ps.BATCH_LOAD)):
            with self.subTest(files=files, load=load), mock.patch.object(ps, "BATCH_FILES", files), \
                    mock.patch.object(ps, "BATCH_LOAD", load), mock.patch.object(ps, "ONE_RUN_LOAD", 0):
                got = ps.detect_secrets(texts)
                self.assertEqual({k: sorted(v) for k, v in got.items()}, {k: sorted(v) for k, v in want.items()})
                self.assertEqual([str(f) for f in ps.entropy_findings(texts, got)], reported)


if __name__ == "__main__":
    unittest.main()
