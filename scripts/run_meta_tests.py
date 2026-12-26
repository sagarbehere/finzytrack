#!/usr/bin/env python3
"""Run the check-script meta-tests in parallel, one process per test class (S0034).

Runs the tests `python3 -m unittest discover -s scripts/tests` runs: it discovers them the same way (same start
folder, pattern and import path), runs each test class in a process of its own (a whole module when it has module
fixtures or `load_tests`), as many at once as there are CPUs (under the heavy-run gate, its slot's
worker count; S1002), and then checks that the processes together ran
exactly the discovered tests. Exit 0 only when every test ran
and passed; 1 on a failure, an error, an unexpected success, a module that could not be imported, a module process
that ended without its result or ran other tests than were discovered, no tests at all, or an entry the tests left in
the run's own temp folder (S0193, BL-0346: the run makes it inside the temp folder it was started in, points TMPDIR
at it for every process, names what was left and removes it at the end; uv's own lock file is not counted).
Before anything runs it clears git's repository-locating variables (`scripts/git_env.py`, S0229), so a test's git
reaches only the repository it names.

With `--junit PATH` it also writes a JUnit XML report (S0105, BL-0078): one testcase per test that ran, its classname
the path of the file that collected it (relative to the current folder when inside it), its name the test ID, and a
`skipped` element on a skipped test, an expected failure and a test its class or module fixture skipped. The pre-push
hook reads it with `check_invariants.py --ran`, which proves the enforcement tests ran.

Usage: python3 scripts/run_meta_tests.py [-v] [-j JOBS] [--start DIR] [--list] [--junit PATH]
  -v       print every module's output, not only the failing ones'
  -j       processes at once (default: the CPU count; under the heavy-run gate, its slot's worker count,
           FT_HEAVY_WORKERS, S1002)
  --start  the folder to discover in (default scripts/tests; the meta-tests point it at fixtures; the pre-push hook
           also runs scripts/oracle/tests through it)
  --list   print the discovered test IDs and exit
  --junit  write the JUnit report to PATH
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
START = REPO / "scripts/tests"


def _load_script(name: str):
    """scripts/<name>.py under a private module name: a test that imports `gate_timer` or `git_env` must fail here as
    it does under `python3 -m unittest`."""
    spec = importlib.util.spec_from_file_location(f"_run_meta_tests_{name}", REPO / f"scripts/{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gate_timer = _load_script("gate_timer")  # its git-directory state helpers: the units' last times order the next run
git_env = _load_script("git_env")  # S0229: git's repository-locating variables, cleared before any test runs
PATTERN = "test*.py"  # unittest discover's default
MODULE_WIDE = ("setUpModule", "tearDownModule", "load_tests")  # a module with one of these runs in one process
# unittest's placeholder for a class or module fixture that raised: "setUpClass (module.Class)", "setUpModule (module)"
FIXTURE_SKIP = re.compile(r"^(setUpClass|setUpModule) \((.+)\)$")
# S0193 (BL-0346): the run's own temp folder, and the one entry in it that is not a test's: uv's lock file.
RUN_PREFIX = "ft-meta-"
TEMP_VARIABLES = ("TMPDIR", "TEMP", "TMP") if sys.platform == "win32" else ("TMPDIR",)
UV_LOCK = re.compile(r"uv-[0-9a-f]+\.lock")


def as_unittest_main() -> None:
    """Import paths as `python3 -m unittest` has them: the current folder first, not this script's folder."""
    sys.path[0] = os.getcwd()


def flatten(suite: unittest.TestSuite | unittest.TestCase) -> Iterator[unittest.TestCase]:
    if isinstance(suite, unittest.TestSuite):
        for item in suite:
            yield from flatten(item)
    else:
        yield suite


def discover(start: Path, pattern: str = PATTERN) -> tuple[list[unittest.TestCase], list[str]]:
    """The tests `unittest discover -s <start> -p <pattern>` finds, and its import errors."""
    loader = unittest.TestLoader()
    tests = list(flatten(loader.discover(str(start), pattern=pattern)))
    return tests, list(loader.errors)


def unit_of(test: unittest.TestCase) -> str:
    """The process a test runs in: `module:Class`, or `module` for a module with module-wide fixtures."""
    module = type(test).__module__
    loaded = sys.modules.get(module)
    if loaded is None or any(hasattr(loaded, name) for name in MODULE_WIDE):
        return module
    return f"{module}:{type(test).__qualname__}"


def fixture_skipped(kind: str, name: str, test: unittest.TestCase) -> bool:
    """Whether the `kind` fixture of `name` that raised SkipTest skipped `test`: a setUpModule names the module, a
    setUpClass `module.Class`."""
    if kind == "setUpModule":
        return type(test).__module__ == name
    return f"{type(test).__module__}.{type(test).__qualname__}" == name


def worker(start: Path, unit: str, result_path: Path, verbose: bool) -> int:
    """Run one unit's tests (found by discovering its module's file name) and write what ran to `result_path`."""
    module, _, cls = unit.partition(":")
    tests, errors = discover(start, module.rsplit(".", 1)[-1] + ".py")
    mine = [t for t in tests if type(t).__module__ == module and (not cls or type(t).__qualname__ == cls)]
    ran: list[str] = []
    skipped: list[str] = []  # S0105: skipped, or skipped by its fixture
    expected: list[str] = []  # S0105: expected failures (marked skipped in the report too)

    class Recorder(unittest.TextTestResult):
        def startTest(self, test: unittest.TestCase) -> None:  # noqa: N802 (unittest's name)
            ran.append(test.id())
            super().startTest(test)

        def addExpectedFailure(self, test: unittest.TestCase, err) -> None:  # noqa: N802, ANN001 (unittest's)
            expected.append(test.id())
            super().addExpectedFailure(test, err)

        def addSkip(self, test: unittest.TestCase, reason: str) -> None:  # noqa: N802 (unittest's name)
            # A setUpClass or setUpModule that raises SkipTest skips its tests without starting them; unittest
            # passes them as skipped, so they count as run here, but only this unit's tests of that class or module
            # (S0034 verifier round 2 F6).
            fixture = FIXTURE_SKIP.match(getattr(test, "description", "")) \
                if isinstance(test, unittest.suite._ErrorHolder) else None  # noqa: SLF001 (unittest's holder)
            if fixture:
                kind, name = fixture.groups()
                ids = [t.id() for t in mine if fixture_skipped(kind, name, t)]
                ran.extend(ids)
                skipped.extend(ids)
            else:  # a skipped subTest counts against its test (S0105 round 1 F2: its id never matched one that ran)
                skipped.append(test.test_case.id() if isinstance(test, unittest.case._SubTest) else test.id())  # noqa: SLF001
            super().addSkip(test, reason)

    runner = unittest.TextTestRunner(stream=sys.stderr, verbosity=2 if verbose else 0, resultclass=Recorder)
    result = runner.run(unittest.TestSuite(mine))
    ok = result.wasSuccessful() and not errors
    result_path.write_text(json.dumps({
        "ran": ran, "skipped_ids": skipped + expected, "ok": ok, "failures": len(result.failures),
        "errors": len(result.errors) + len(errors),
        "skipped": len(set(skipped)), "unexpected_successes": len(result.unexpectedSuccesses),
    }))
    return 0 if ok else 1


def own_temp_folder() -> tuple[Path, dict[str, str | None]]:
    """S0193 (BL-0346): a temp folder of this run's own, inside the one it was started with; every unit process and
    every process a test starts inherits it through TMPDIR (TEMP and TMP on Windows). Returns it and the variables'
    values before."""
    run = Path(tempfile.mkdtemp(prefix=RUN_PREFIX))
    before = {name: os.environ.get(name) for name in TEMP_VARIABLES}
    for name in TEMP_VARIABLES:
        os.environ[name] = str(run)
    tempfile.tempdir = None  # `tempfile` caches the folder it found first
    return run, before


def left_behind(run: Path) -> list[str]:
    """The entries the tests left in the run's folder, sorted; uv's own lock file is uv's, not a test's."""
    return sorted(name for name in os.listdir(run) if not UV_LOCK.fullmatch(name))


def end_temp_folder(run: Path, before: dict[str, str | None]) -> None:
    """Put the variables back and remove the run's folder with everything in it, also what a test left read-only
    (links are removed, never followed)."""
    for name, value in before.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    tempfile.tempdir = None
    # Only folders are made writable: removing an entry needs write permission on its folder, never on the entry, and
    # a file's mode is its inode's, which a hard link shares with a file outside (S0193 round 1, F3). On Windows a
    # read-only file cannot be removed, so its attribute is cleared there, only on a file with one link.
    with contextlib.suppress(OSError):
        os.chmod(run, stat.S_IRWXU)
    for root, dirs, files in os.walk(run):  # top-down: a folder is made writable before it is listed
        for name in dirs:
            path = os.path.join(root, name)
            if not os.path.islink(path):
                with contextlib.suppress(OSError):
                    os.chmod(path, stat.S_IRWXU)
        if sys.platform == "win32":
            for name in files:
                path = os.path.join(root, name)
                with contextlib.suppress(OSError):
                    if os.lstat(path).st_nlink == 1 and not os.path.islink(path):
                        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(run, ignore_errors=True)


def run_unit(start: Path, unit: str, verbose: bool) -> tuple[dict | None, str, int, float]:
    began = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        result = Path(tmp) / "result.json"
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", unit, "--result", str(result),
               "--start", str(start)] + (["-v"] if verbose else [])
        proc = subprocess.run(cmd, cwd=os.getcwd(), stdin=subprocess.DEVNULL, capture_output=True, text=True)
        try:
            data = json.loads(result.read_text())
        except (OSError, ValueError):
            data = None
        seconds = time.monotonic() - began
        output = proc.stdout + proc.stderr
        if verbose:
            output = f"({seconds:.1f} s)\n{output}"
        return data, output, proc.returncode, seconds


def test_file(test: unittest.TestCase) -> str:
    """The file of the module that collected `test`, relative to the current folder when inside it."""
    module = sys.modules.get(type(test).__module__)
    path = Path(getattr(module, "__file__", "") or "").resolve()
    try:
        return path.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def write_junit(path: Path, ran: list[tuple[str, str, bool]]) -> None:
    """A JUnit XML report: one testcase per (file, test ID, skipped) that ran."""
    suite = ET.Element("testsuite", name="run_meta_tests", tests=str(len(ran)),
                       skipped=str(sum(1 for _, _, s in ran if s)))
    for file, test_id, was_skipped in ran:
        case = ET.SubElement(suite, "testcase", classname=file, name=test_id)
        if was_skipped:
            ET.SubElement(case, "skipped")
    root = ET.Element("testsuites")
    root.append(suite)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _seconds(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else float("inf")


def default_jobs() -> int:
    """The heavy-run gate's worker count for its slot when set (S1002, BL-1002; scripts/heavy_gate.py), else the CPU
    count."""
    gated = os.environ.get("FT_HEAVY_WORKERS", "")
    return int(gated) if gated.isdigit() and int(gated) > 0 else os.cpu_count() or 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("-j", "--jobs", type=int, default=default_jobs())
    p.add_argument("--start", type=Path, default=START)
    p.add_argument("--list", action="store_true")
    p.add_argument("--junit", type=Path)
    p.add_argument("--worker", help=argparse.SUPPRESS)
    p.add_argument("--result", type=Path, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    # S0229 (the escape of 2026-12-03): no test inherits a GIT_DIR (a linked worktree's hook sets an absolute one) or
    # another variable that points git at a repository; a test's `git -C <scratch>` then means its scratch repository.
    git_env.scrub()
    as_unittest_main()
    if args.worker:
        return worker(args.start, args.worker, args.result, args.verbose)
    run, before = own_temp_folder()
    try:
        return run_all(args, run)
    finally:
        end_temp_folder(run, before)


def run_all(args: argparse.Namespace, run: Path) -> int:
    began = time.monotonic()
    tests, errors = discover(args.start)
    if args.list:
        print("\n".join(t.id() for t in tests))
        return 0
    groups: dict[str, list[str]] = {}
    files: dict[str, str] = {}
    for t in tests:
        if type(t).__module__ != "unittest.loader":  # unittest's _FailedTest: the import errors below
            groups.setdefault(unit_of(t), []).append(t.id())
            files[t.id()] = test_file(t)
    problems = [f"could not import a test module:\n{e}" for e in errors]
    if not tests:
        problems.append(f"no tests found in {args.start}")
    # The longest units first, so none starts last (a unit with no time yet counts as longest): the order only
    # changes the wall time, never what runs. Times are kept for the real suite only, in the git directory.
    times_file = None
    if args.start.resolve() == START.resolve():
        folder = gate_timer.state_dir(REPO)
        times_file = folder / "meta-test-units.json" if folder else None
    last = gate_timer.load_json(times_file)
    order = sorted(groups, key=lambda u: (-_seconds(last.get(u)), -len(groups[u]), u))
    jobs = max(1, min(args.jobs, len(order) or 1))
    with ThreadPoolExecutor(jobs) as pool:
        results = dict(zip(order, pool.map(lambda u: run_unit(args.start, u, args.verbose), order), strict=True))
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "unexpected_successes": 0}
    modules = {u.partition(":")[0] for u in order}
    reported: list[tuple[str, str, bool]] = []
    for unit in order:
        data, output, code, took = results[unit]
        last[unit] = round(took, 2)
        if args.verbose and output.strip():
            print(f"--- {unit}\n{output.rstrip()}", file=sys.stderr)
        if not isinstance(data, dict):
            problems.append(f"{unit}: its process ended (exit {code}) without a result:\n{output[-4000:]}")
            continue
        ran = data.get("ran") if isinstance(data.get("ran"), list) else []
        skips = set(data.get("skipped_ids") or [])
        reported += [(files.get(i, ""), i, i in skips) for i in ran]
        counts["tests"] += len(ran)
        for k in ("failures", "errors", "skipped", "unexpected_successes"):
            counts[k] += int(data.get(k) or 0)
        expected = groups[unit]
        if sorted(ran) != sorted(expected):
            problems.append(f"{unit}: ran {len(ran)} tests, not the {len(expected)} discovered "
                            f"(missing {sorted(set(expected) - set(ran))[:5]}, "
                            f"extra {sorted(set(ran) - set(expected))[:5]})")
        if data.get("ok") is not True or code != 0:
            problems.append(f"{unit}: FAILED (exit {code})\n{output.rstrip()[-8000:]}")
    gate_timer.save_json(times_file, {u: last[u] for u in order})
    if args.junit:
        write_junit(args.junit, reported)
    left = left_behind(run)
    if left:
        shown = ", ".join(left[:20]) + (f" and {len(left) - 20} more" if len(left) > 20 else "")
        problems.append(f"BL-0346: the tests left {len(left)} entries in the run's temp folder (removed now): {shown}")
    seconds = time.monotonic() - began
    summary = (f"{counts['tests']} tests in {len(modules)} modules ({len(order)} processes, {jobs} at once), "
               f"{seconds:.1f} s (failures={counts['failures']}, errors={counts['errors']}, "
               f"skipped={counts['skipped']}, unexpected successes={counts['unexpected_successes']})")
    if problems:
        print("\n\n".join(problems), file=sys.stderr)
        print(f"run_meta_tests: FAILED: {summary}", file=sys.stderr)
        return 1
    print(f"run_meta_tests: OK: {summary}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
