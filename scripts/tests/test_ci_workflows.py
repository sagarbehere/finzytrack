"""The manual CI workflows (ADR-0060; S0036): job time limits are hang backstops, not budgets; the frontend-e2e job
does not download the Playwright browsers again when the Playwright version has not changed, and runs the Playwright
flows in shards on separate runners, each test once (S1050).

The workflows are read as text: the meta-tests run on the system Python, which has no YAML parser. The job blocks
are the lines between two job keys (two-space indent under `jobs:`), which is how every workflow here is written.
"""

from __future__ import annotations

import re
import sys
import unittest
from collections.abc import Collection
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_invariants import MILESTONES  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = [REPO / ".github" / "workflows" / n for n in ("ci.yml", "nightly.yml", "packaged.yml")]
# A backstop far above any normal run (owner rule, S0034: no fixed budget that growth outruns). The frontend job was
# cancelled at its old 15-minute limit in the manual CI run of 2026-10-26.
BACKSTOP_MIN = 60


def jobs(text: str) -> dict[str, str]:
    """Job name -> the text of its block."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line == "jobs:\n")
    out: dict[str, str] = {}
    name = ""
    for line in lines[start + 1:]:
        m = re.fullmatch(r"  ([\w-]+):\n", line)
        if m:
            name = m.group(1)
            out[name] = ""
        elif name:
            out[name] += line
    return out


def job_timeout(block: str) -> int | None:
    found = re.findall(r"^    timeout-minutes: (\d+)$", block, re.MULTILINE)
    return int(found[0]) if len(found) == 1 else None


PIN_LINE = r"^\s*(?:- )?uses: (\S+)(?:\s+#.*)?$"


class TimeoutTest(unittest.TestCase):
    def test_every_job_has_one_hang_backstop_far_above_a_normal_run(self) -> None:
        seen = 0
        for wf in WORKFLOWS:
            text = wf.read_text()
            self.assertRegex(text, r"(?m)^#.*timeout-minutes.*hang backstop", f"{wf.name}: say what the limit is")
            for name, block in jobs(text).items():
                with self.subTest(workflow=wf.name, job=name):
                    if re.search(r"^    uses: \./", block, re.MULTILINE):
                        continue  # a called workflow: its own jobs carry the limit (GitHub refuses one here)
                    seen += 1
                    minutes = job_timeout(block)
                    self.assertIsNotNone(minutes, "exactly one job-level timeout-minutes")
                    assert minutes is not None
                    self.assertGreaterEqual(minutes, BACKSTOP_MIN)
        self.assertGreaterEqual(seen, 8)  # ci.yml 6, nightly.yml 1, packaged.yml 1

    def test_the_parser_sees_a_short_or_missing_limit(self) -> None:  # @regression-guard
        # Must not pass: a job with a budget-like limit, or none, or two.
        self.assertEqual(job_timeout("    runs-on: x\n    timeout-minutes: 15\n"), 15)
        self.assertIsNone(job_timeout("    runs-on: x\n"))
        self.assertIsNone(job_timeout("    timeout-minutes: 60\n    timeout-minutes: 60\n"))
        # a step-level limit is not the job's
        self.assertIsNone(job_timeout("    steps:\n      - run: x\n        timeout-minutes: 90\n"))
        self.assertEqual(sorted(jobs("on: x\njobs:\n  a:\n    x: 1\n  b-c:\n    y: 2\n")), ["a", "b-c"])


def pytest_commands(block: str) -> list[str]:
    """Each `run:` of a job block that starts pytest, its folded lines joined (a `>-` block runs as one line)."""
    out: list[str] = []
    for step in re.split(r"(?m)^(?=      - )", block):
        m = re.search(r"(?ms)^        run: (?:>-\n)?(.*?)(?=^        \S|\Z)", step)
        if m and "pytest" in m.group(1):
            out.append(" ".join(m.group(1).split()))
    return out


def runs_workers(command: str) -> bool:
    return re.search(r"(?:^| )-n auto(?: |$)", command) is not None and "--dist loadgroup" in command


def runs_serial(command: str) -> bool:
    """No xdist worker option in any spelling (`-n 4`, `-nauto`, `--numprocesses=2`)."""
    return re.search(r"(?:^| )(?:-n|--numprocesses)", command) is None


def matrix_shards(block: str) -> dict[str, str]:
    """A job's `matrix.include` entries of the form `- shard: NAME` with `paths: ...` on the next line: name -> paths.
    A name given twice is kept twice under a numbered key, so `shard_problems` sees it."""
    out: dict[str, str] = {}
    for name, paths in re.findall(r"(?m)^          - shard: (\S+)\n            paths: (.+)$", block):
        key = name if name not in out else f"{name}#{len(out)}"
        out[key] = paths.strip()
    return out


def under(path: str, root: str) -> bool:
    """`path` is `root` or lies inside the folder `root` (paths relative to `backend/`, `/`-separated)."""
    return path == root or path.startswith(root + "/")


def is_test_module(path: str) -> bool:
    """pytest's default `python_files` (neither package sets its own): `test_*.py` or `*_test.py`."""
    name = path.rsplit("/", 1)[-1]
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def shard_problems(shards: dict[str, str], files: Collection[str]) -> list[str]:
    """Why the shards would not run each test file once. `files` is every `.py` file under the package's `tests`
    (relative to the package: `backend/` or `engine/`, as the job's working directory). A shard's paths are files or
    folders under tests/, then `--ignore=` paths, each inside one of that shard's own paths (S1053: a folder's
    slowest file may run in another shard, ignored where its folder runs). The one catch-all runs `tests` with
    `--ignore=` paths only, so a new folder or file no shard names runs there. Every path exists, and a file path is a
    test module (S1065: a helper named instead moves no test, as pytest collects nothing from it); every file runs in
    exactly one shard, as pytest picks it (a path given, no `--ignore=` around it); no shard name is given twice
    (`matrix_shards` keys a repeat as `name#n`), since the job's name says which shard failed."""
    problems: list[str] = []
    catch_alls = 0
    runs: dict[str, list[str]] = {f: [] for f in files}
    for name, paths in shards.items():
        words = [w.rstrip("/") for w in paths.split()]
        given = [w for w in words if not w.startswith("--ignore=")]
        ignored = [w.removeprefix("--ignore=") for w in words if w.startswith("--ignore=")]
        if given == ["tests"]:
            catch_alls += 1
        elif "tests" in given:
            problems.append(f"{name}: the catch-all takes only --ignore= after tests: {paths}")
        for w in given + ignored:
            if w != "tests" and (w.startswith("-") or not w.startswith("tests/")):
                problems.append(f"{name}: {w} is not a path under tests/")
            elif not any(under(f, w) for f in files):
                problems.append(f"{name}: {w} does not exist")
            elif w.endswith(".py") and not is_test_module(w):
                problems.append(f"{name}: {w} is not a test file (test_*.py or *_test.py)")
        for w in ignored:
            if not any(under(w, g) and w != g for g in given):
                problems.append(f"{name}: --ignore={w} lies inside none of the shard's own paths")
        for f in files:
            if any(under(f, g) for g in given) and not any(under(f, x) for x in ignored):
                runs[f].append(name)
    repeated = sorted({name.split("#")[0] for name in shards if "#" in name})
    if repeated:
        problems.append(f"shard names given twice (each job's name must say which shard failed): {repeated}")
    if catch_alls != 1:
        problems.append(f"{catch_alls} catch-all shards (exactly one runs `tests` with the others ignored)")
    none = sorted(f for f, by in runs.items() if not by)
    if none:
        problems.append(f"run by no shard: {none}")
    twice = sorted(f"{f} ({', '.join(by)})" for f, by in runs.items() if len(by) > 1)
    if twice:
        problems.append(f"run by two or more shards: {twice}")
    return problems


def test_files(package: Path) -> list[str]:
    """Every `.py` file under `<package>/tests` (`backend` or `engine`), relative to the package and `/`-separated."""
    return sorted(f.relative_to(package).as_posix() for f in (package / "tests").rglob("*.py"))


class BackendJobsTest(unittest.TestCase):
    """The backend suite on Linux runs with xdist workers, as the pre-push hook runs it (S0172), in shards on separate
    runners (S2529). On Windows (S0293) it
    runs in serial shards on separate runners: serial on one runner it took 31 to 60 minutes and one run was cut at
    the job's hang backstop (lane/import at 38942c8c); 4 workers on one runner took as long as serial. The backstop is
    not raised (owner rule, S0034). Each Windows shard keeps the trail that names a slow test in a cut job."""

    def setUp(self) -> None:
        self.jobs = jobs((REPO / ".github/workflows/ci.yml").read_text())
        self.windows = self.jobs["backend-windows"]

    def test_the_linux_backend_suite_runs_with_workers_in_shards_on_separate_runners(self) -> None:
        # S2529: as one step of `backend` it was cut at the 60-minute backstop.
        self.assertEqual(pytest_commands(self.jobs["backend"]), [])
        linux, files = self.jobs["backend-tests"], test_files(REPO / "backend")
        self.assertEqual(linux_shard_problems(linux, files), [])
        self.assertIn("Add a shard when a shard nears 25 minutes", " ".join(linux.replace("#", " ").split()))
        tests = "        run: .venv/bin/pytest -q "
        cases = {
            "a shard dropped": ("          - shard: recipes\n            paths: tests/recipes tests/mcp\n", ""),
            "a folder run twice": ("            paths: tests/recipes tests/mcp\n", "            paths: tests/recipes tests/mcp tests/ops\n"),
            "workers off": (" -n auto ", " -n 0 "),
            "some tests only": (tests, tests + "-k foo "),
            "never run": (tests, "        run: true || .venv/bin/pytest -q "),
            "a step switched off": ("      - name: tests\n", "      - if: false\n        name: tests\n"),
            "the job switched off": ("    timeout-minutes: 60\n", "    timeout-minutes: 60\n    if: false\n"),
            "an error passed over": ("    timeout-minutes: 60\n", "    timeout-minutes: 60\n    continue-on-error: true\n"),
            "a shard excluded": ("        include:\n", "        exclude:\n          - shard: rest\n        include:\n"),
            "no engine environment": ("        run: uv sync --locked --directory ../engine\n", "        run: true\n"),
            "no history": ("          fetch-depth: 0\n", ""),
            "a refused process probe skips": ('          FT_REQUIRE_PROCESS_TESTS: "1"\n', '          FT_REQUIRE_PROCESS_TESTS: "0"\n'),
        }
        for label, (old, new) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(linux.count(old), 1, f"the plant does not apply: {old!r}")
                self.assertNotEqual(linux_shard_problems(linux.replace(old, new), files), [])

    def test_the_windows_backend_suite_runs_serially_in_shards_on_separate_runners(self) -> None:
        [command] = pytest_commands(self.windows)
        self.assertTrue(runs_serial(command), command)
        self.assertTrue(command.endswith(" ${{ matrix.paths }}"), command)
        self.assertGreaterEqual(len(matrix_shards(self.windows)), 2)
        self.assertIn("    name: backend-windows (${{ matrix.shard }})\n", self.windows)
        self.assertIn("      fail-fast: false\n", self.windows)  # one shard's failure never cancels the others

    def test_the_shards_run_each_test_folder_once(self) -> None:
        backend = REPO / "backend"
        problems = shard_problems(matrix_shards(self.windows), test_files(backend))
        self.assertEqual(problems, [])

    def test_the_windows_job_keeps_its_slow_test_trail(self) -> None:
        [command] = pytest_commands(self.windows)
        for flag in (" -v ", " -rs ", " --durations="):
            self.assertIn(flag, f" {command} ")

    def test_every_windows_shard_makes_its_volumes_and_runs_its_tests(self) -> None:
        # S1061 verifier F1: the same gap as engine-windows': a tests or volumes step gated to some shards, or an error
        # passed over, would leave tests unrun with the job green.
        self.assertEqual(windows_shard_step_problems(self.windows, None), [])
        tests_env = "        env:\n          TZ: PST8PDT\n"
        vols = "        run: |\n          $vols"
        cases = {
            "the tests in one shard only": (tests_env, "        if: matrix.shard == 'rest'\n" + tests_env),
            "the tests never run": (tests_env, "        if: false\n" + tests_env),
            "the tests go on past an error": (tests_env, "        continue-on-error: true\n" + tests_env),
            "the volumes in one shard only": (vols, "        if: matrix.shard == 'rest'\n" + vols),
            "TZ dropped": ("          TZ: PST8PDT\n", "          TZX: PST8PDT\n"),
        }
        for label, (old, new) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(self.windows.count(old), 1, f"the plant does not apply: {old!r}")
                self.assertNotEqual(windows_shard_step_problems(self.windows.replace(old, new), None), [])

    def test_the_windows_shards_say_when_to_add_one(self) -> None:
        # S1053: the job's comment carries the growth rule, as frontend-e2e's does (S1050), so the next shard is added
        # long before one nears the backstop, never the backstop raised.
        comment = " ".join(
            line.strip().lstrip("#").strip() for line in self.windows.splitlines() if line.strip().startswith("#")
        )
        self.assertIn("Add a shard when a shard nears 25 minutes", comment)

    def test_the_parser_sees_a_serial_command(self) -> None:  # @regression-guard
        # Must not pass: a serial command, workers switched off, or a folded command whose flags are on another line.
        self.assertFalse(runs_workers("python -m pytest -v tests"))
        self.assertFalse(runs_workers("python -m pytest -n 0 --dist loadgroup tests"))
        self.assertFalse(runs_workers("python -m pytest -n autox --dist loadgroup"))
        self.assertTrue(runs_workers("python -m pytest -n auto --dist loadgroup"))
        folded = "      - name: tests\n        env:\n          X: 1\n        run: >-\n          python -m pytest -v\n          -n auto --dist loadgroup tests\n"
        self.assertEqual(pytest_commands(folded), ["python -m pytest -v -n auto --dist loadgroup tests"])
        plain = "      - name: a\n        run: uv sync\n      - name: b\n        run: .venv/bin/pytest -q\n"
        self.assertEqual(pytest_commands(plain), [".venv/bin/pytest -q"])

    def test_a_windows_command_with_workers_is_not_serial(self) -> None:  # @regression-guard
        # Must not pass: workers in any spelling.
        for command in ("pytest -n auto tests", "pytest -n4 tests", "pytest -nauto", "pytest --numprocesses=2 x"):
            with self.subTest(command=command):
                self.assertFalse(runs_serial(command))
        self.assertTrue(runs_serial("pytest -v -rs --durations=25 --no-header tests"))

    def test_shards_that_lose_or_repeat_a_folder_are_refused(self) -> None:  # @regression-guard
        # Must not pass: a file run twice or by none (a folder or a file moved to another shard and not ignored where
        # its folder runs), no or two catch-alls, a missing path, a flag as a path, an ignore outside the shard's own
        # paths, a shard named twice.
        files = [
            "tests/test_top.py",
            "tests/x/test_a.py",
            "tests/y/test_b.py",
            "tests/z/test_c.py",
            "tests/z/test_d.py",
            "tests/z/d_support.py",
            "tests/z/e_test.py",
        ]

        def problems(**shards: str) -> list[str]:
            return shard_problems(shards, files)

        good = {
            "a": "tests/x tests/y",
            "b": "tests/z",
            "rest": "tests --ignore=tests/x --ignore=tests/y --ignore=tests/z",
        }
        self.assertEqual(problems(**good), [])
        moved = {**good, "b": "tests/z --ignore=tests/z/test_d.py", "c": "tests/z/test_d.py"}
        self.assertEqual(problems(**moved), [])  # a folder's slow file in a shard of its own (S1053)
        moved_suffix = {**good, "b": "tests/z --ignore=tests/z/e_test.py", "c": "tests/z/e_test.py"}
        self.assertEqual(problems(**moved_suffix), [])  # pytest's other test-module form, `*_test.py` (S1065 F2)
        cases = {
            "run twice": {**good, "rest": "tests --ignore=tests/x --ignore=tests/y"},
            "run by none": {**good, "rest": good["rest"] + " --ignore=tests/test_top.py"},
            "named twice": {**good, "b": "tests/z tests/x"},
            "a file moved, its folder still running it": {**good, "c": "tests/z/test_d.py"},
            "a file ignored and run nowhere": {**good, "b": "tests/z --ignore=tests/z/test_d.py"},
            "an ignore outside the shard's paths": {**moved, "a": "tests/x tests/y --ignore=tests/z/test_c.py"},
            "an ignore of the shard's own path": {**good, "b": "tests/z --ignore=tests/z"},
            "no catch-all": {"a": "tests/x", "b": "tests/z"},
            "two catch-alls": {**good, "rest2": good["rest"]},
            "missing path": {**good, "b": "tests/gone", "rest": good["rest"].replace("tests/z", "tests/gone")},
            "a missing ignore": {**good, "rest": good["rest"] + " --ignore=tests/gone"},
            "a flag as a path": {**good, "b": "tests/z -n auto"},
            "the catch-all with a path": {**good, "rest": good["rest"] + " tests/x"},
            "a shard name given twice": {"a": "tests/x", "a#1": "tests/y", "b": "tests/z", "rest": good["rest"]},
            # S1065: a file path names a test module; a helper named instead moves no test (pytest imports it and
            # collects nothing), so the slow test file it stands for stays where it was.
            "a helper named as a moved file": {
                **good,
                "b": "tests/z --ignore=tests/z/d_support.py",
                "c": "tests/z/d_support.py",
            },
        }
        for label, shards in cases.items():
            with self.subTest(case=label):
                self.assertNotEqual(problems(**shards), [])
        block = "          - shard: a\n            paths: tests/x\n          - shard: a\n            paths: tests/y\n"
        self.assertEqual(len(matrix_shards(block)), 2)  # a name given twice is not merged away

    def test_a_repeated_shard_name_in_the_workflow_is_refused(self) -> None:  # @regression-guard
        # S1053 verifier F2: end to end, from the workflow's text through `matrix_shards` to `shard_problems`, so the
        # refusal does not hang on one function's key format alone.
        files = ["tests/x/test_a.py", "tests/y/test_b.py", "tests/z/test_c.py"]
        block = (
            "          - shard: a\n            paths: tests/x\n"
            "          - shard: a\n            paths: tests/y\n"
            "          - shard: rest\n            paths: tests --ignore=tests/x --ignore=tests/y\n"
        )
        found = shard_problems(matrix_shards(block), files)
        self.assertTrue(any("given twice" in p for p in found), found)
        unique = block.replace("shard: a\n            paths: tests/y", "shard: b\n            paths: tests/y")
        self.assertEqual(shard_problems(matrix_shards(unique), files), [])


def job_steps(block: str) -> list[str]:
    """A job block's steps, each the text from its `      - ` line to the next."""
    return [s for s in re.split(r"(?m)^(?=      - )", block) if s.startswith("      - ")]


LINUX_STEPS = (
    "          fetch-depth: 0\n",  # the demo pins are checked against their git history
    "        run: uv sync --locked\n",
    "        run: uv sync --locked --directory ../engine\n",  # the engine client tests spawn the real engine
    '          FT_REQUIRE_PROCESS_TESTS: "1"\n        run: .venv/bin/pytest -q --durations=25 -n auto --dist loadgroup'
    " ${{ matrix.paths }}\n",
)


def linux_shard_problems(block: str, files: Collection[str]) -> list[str]:
    """Why the `backend-tests` shards (S2529) would not run the suite as the one step did: each test file once, on
    runners of their own, each step in every shard and none passed over, with the history, both environments and the
    process probe that fails instead of skipping, by exactly this command."""
    problems = list(shard_problems(matrix_shards(block), files))
    for line in ("    name: backend-tests (${{ matrix.shard }})\n", "      fail-fast: false\n"):
        if line not in block:
            problems.append(f"missing: {line.strip()}")
    problems += [f"not allowed here: {k}" for k in re.findall(r"(?m)^\s*(?:- )?(if|continue-on-error|exclude):", block)]
    at = [block.find(line) for line in LINUX_STEPS]
    if -1 in at or at != sorted(at):
        problems.append(f"the steps are not these, in this order: {[s for s, i in zip(LINUX_STEPS, at) if i < 0]}")
    return problems


def step_condition(step: str) -> str | None:
    """A step's `if:`, its trailing comment left out; None without one."""
    found = [re.sub(r"\s+#.*$", "", c).strip() for c in re.findall(r"(?m)^        if: (.+)$", step)]
    return found[0] if len(found) == 1 else None if not found else "several"


VOLUMES = ('letter="R"', 'letter="S"', 'letter="T"')  # FAT32, exFAT, ReFS: the letters the tests are given
SHARE = 'net use Z: "\\\\localhost\\ftshare"'
ENGINE_ENV = ("FT_TEST_VOLUMES", "FT_TEST_SHARE", "FT_TEST_SHARE_LOCAL")
FS_PROBE = "probe_windows_fs.py"
CLOUD_PROBE = "probe_windows_cloud.py serve"
# The engine's tests also run after a failed Cloud Files probe (a bug of the probe fails the job, the tests still run)
ENGINE_TESTS_IF = "success() || steps.cloud_probe.outcome == 'failure'"


def windows_shard_step_problems(block: str, tests_if: str | None) -> list[str]:
    """Why a Windows shard job would not run its tests with their volumes in every shard (S1061 verifier F1, for
    `engine-windows` and `backend-windows`): no step or the job may go on past an error (`continue-on-error`); one
    tests step, whose only `if:` is `tests_if` (none for `None`), with INV-07's `TZ: PST8PDT`; exactly one step makes
    the volumes R:, S:, T:, with no `if:`, before the tests."""
    problems: list[str] = []
    if re.search(r"(?m)^\s*continue-on-error:", block):
        problems.append("a step or the job goes on past an error (continue-on-error)")
    steps = job_steps(block)
    tests = [i for i, s in enumerate(steps) if "pytest" in s]
    if len(tests) != 1:
        problems.append(f"{len(tests)} tests steps (one)")
    tests_at = tests[0] if tests else len(steps)
    for i in tests:
        if step_condition(steps[i]) != tests_if:
            problems.append(f"the tests run only when {step_condition(steps[i])} (allowed: {tests_if})")
        if not re.search(r"(?m)^          TZ: PST8PDT$", steps[i]):
            problems.append("the tests step does not set TZ: PST8PDT (INV-07)")
    makers = [i for i, s in enumerate(steps) if all(v in s for v in VOLUMES)]
    if len(makers) != 1:
        problems.append(f"{len(makers)} steps make the volumes R:, S:, T: (one, in every shard)")
    for i in makers:
        if step_condition(steps[i]) is not None:
            problems.append(f"the volumes are made only when {step_condition(steps[i])}")
        if i > tests_at:
            problems.append("the volumes are made after the tests")
    return problems


def engine_windows_problems(block: str, files: Collection[str]) -> list[str]:
    """Why the `engine-windows` shards (S1061) would not each run their share of the engine suite as the one job did:
    the shards run each test file once (`shard_problems`), serially, with the slow-test trail; every shard, before its
    tests, makes the scratch volumes R:, S:, T: and the share mapped to Z:, and passes their environment
    (`FT_TEST_VOLUMES`, `FT_TEST_SHARE`, `FT_TEST_SHARE_LOCAL`), since the tests that need them are spread over the
    shards; the Cloud Files probe, which loads the cloud filter the cloud tests use, runs in every shard; the
    file-system probe (prints only, about 7 minutes) runs in exactly one named shard, never in a step that makes the
    volumes, so the other shards do not pay for it."""
    problems = list(shard_problems(matrix_shards(block), files))
    names = {name.split("#")[0] for name in matrix_shards(block)}
    if "    name: engine-windows (${{ matrix.shard }})\n" not in block:
        problems.append("the job is not named by its shard")
    if "      fail-fast: false\n" not in block:
        problems.append("one shard's failure would cancel the others (fail-fast)")
    commands = pytest_commands(block)
    if len(commands) != 1:
        problems.append(f"{len(commands)} pytest commands (one, over the shard's paths)")
    for command in commands:
        if not runs_serial(command):
            problems.append(f"the tests run with workers: {command}")
        if not command.endswith(" ${{ matrix.paths }}"):
            problems.append(f"the tests do not run the shard's paths: {command}")
        for flag in (" -v ", " -rs ", " --durations="):
            if flag not in f" {command} ":
                problems.append(f"the slow-test trail lacks {flag.strip()}: {command}")
    problems += windows_shard_step_problems(block, ENGINE_TESTS_IF)
    steps = job_steps(block)
    tests_at = next((i for i, s in enumerate(steps) if "pytest" in s), len(steps))
    makers = [i for i, s in enumerate(steps) if all(v in s for v in VOLUMES) and SHARE in s]
    if len(makers) != 1:
        problems.append(f"{len(makers)} steps make the volumes R:, S:, T: and the share Z: (one, in every shard)")
    for i in makers:
        step = steps[i]
        if FS_PROBE in step:
            problems.append("the file-system probe runs in the step every shard needs")
        for var in ENGINE_ENV:
            if f'"{var}=' not in step:
                problems.append(f"the step does not pass {var} to the tests")
    clouds = [i for i, s in enumerate(steps) if CLOUD_PROBE in s]
    if len(clouds) != 1 or step_condition(steps[clouds[0]]) is not None:
        problems.append("the Cloud Files probe does not run once in every shard")
    if any(i > tests_at for i in clouds):  # S1061 verifier F2: it loads the cloud filter the cloud tests use
        problems.append("the Cloud Files probe runs after the tests")
    probes = [s for s in steps if FS_PROBE in s]
    if len(probes) != 1:
        problems.append(f"the file-system probe runs in {len(probes)} steps (one)")
    if any(i < m for i, s in enumerate(steps) if FS_PROBE in s for m in makers):  # F2: it probes the volumes, share
        problems.append("the file-system probe runs before the volumes and the share are made")
    for step in probes:
        m = re.fullmatch(r"matrix\.shard == '([\w-]+)'", step_condition(step) or "")
        if not m or m.group(1) not in names:
            problems.append(f"the file-system probe does not run in exactly one named shard: {step_condition(step)}")
    return problems


class EngineWindowsJobTest(unittest.TestCase):
    """The engine suite on Windows (S1061): one serial job took 28 to 48 minutes against its 60-minute backstop, about
    7 of them the file-system probe; it runs in shards on separate runners, as `backend-windows` (S0293, S1053)."""

    def setUp(self) -> None:
        self.block = jobs((REPO / ".github/workflows/ci.yml").read_text())["engine-windows"]
        self.files = test_files(REPO / "engine")

    def test_the_engine_shards_run_each_test_once_with_what_their_tests_need(self) -> None:
        self.assertEqual(engine_windows_problems(self.block, self.files), [])
        self.assertGreaterEqual(len(matrix_shards(self.block)), 2)

    def test_the_engine_shards_say_when_to_add_one(self) -> None:
        comment = " ".join(
            line.strip().lstrip("#").strip() for line in self.block.splitlines() if line.strip().startswith("#")
        )
        self.assertIn("Add a shard when a shard nears 25 minutes", comment)

    def test_engine_shards_that_lose_a_test_or_what_it_needs_are_refused(self) -> None:  # @regression-guard
        # Must not pass: each planted change to the real job, one at a time.
        self.assertEqual(engine_windows_problems(self.block, self.files), [])
        shards = matrix_shards(self.block)
        first = next(iter(shards))
        probe_shard = re.search(r"if: matrix\.shard == '([\w-]+)'", self.block)
        assert probe_shard is not None
        cases = {
            "a folder run twice": (f"paths: {shards[first]}\n", f"paths: {shards[first]} tests/mirror\n"),
            "the catch-all ignoring a folder no shard names": ("paths: tests ", "paths: tests --ignore=tests/kernel "),
            "the volumes made in one shard only": (
                "        run: |\n          $vols", f"        if: matrix.shard == '{first}'\n        run: |\n          $vols"
            ),
            "a volume letter dropped": ('@{fs="refs"; letter="T"}', '@{fs="refs"; letter="U"}'),
            "the share left out": (SHARE, "# no share"),
            "the volumes' variable not passed": ('"FT_TEST_VOLUMES=', '"FT_TEST_VOLUMEZ='),
            "the probe in every shard": (probe_shard.group(0), "if: success()"),
            "the probe in a shard not in the matrix": (probe_shard.group(0), "if: matrix.shard == 'gone'"),
            "the cloud probe in one shard only": (
                "        id: cloud_probe\n", f"        id: cloud_probe\n        if: matrix.shard == '{first}'\n"
            ),
            "workers": ("-v -rs", "-n auto -v -rs"),
            "the trail dropped": (" --durations=25", ""),
            "fail-fast": ("      fail-fast: false\n", ""),
            "not named by shard": ("    name: engine-windows (${{ matrix.shard }})\n", ""),
            # S1061 verifier F1: the tests gated to some shards or never run, an error passed over, INV-07's TZ
            "the tests in one shard only": (f"if: {ENGINE_TESTS_IF}", "if: matrix.shard == 'rest'"),
            "the tests never run": (f"if: {ENGINE_TESTS_IF}", "if: false"),
            "the tests go on past an error": (
                f"if: {ENGINE_TESTS_IF}", f"if: {ENGINE_TESTS_IF}\n        continue-on-error: true"
            ),
            "the job goes on past an error": (
                "    runs-on: windows-2022\n", "    runs-on: windows-2022\n    continue-on-error: true\n"
            ),
            "TZ dropped": ("          TZ: PST8PDT\n", "          TZX: PST8PDT\n"),
        }
        for label, (old, new) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(self.block.count(old), 1, f"the plant does not apply: {old!r}")
                self.assertNotEqual(engine_windows_problems(self.block.replace(old, new), self.files), [])
        merged = re.sub(r"(?ms)^      - name: The file-system probe.*?(?=^      - )", "", self.block)
        last = '"FT_TEST_SHARE_LOCAL=$dir" | Out-File -FilePath $env:GITHUB_ENV -Append -Encoding utf8'
        merged = merged.replace(last, last + "\n          .venv\\Scripts\\python.exe scripts\\probe_windows_fs.py x")
        with self.subTest(case="the probe back in the volumes' step"):
            self.assertNotEqual(merged, self.block)
            self.assertNotEqual(engine_windows_problems(merged, self.files), [])
        # S1061 verifier F2: the steps' order. The file-system probe before the volumes and the share exist; the Cloud
        # Files probe (it loads the cloud filter) after the tests.
        probe = re.search(r"(?ms)^      - name: The file-system probe.*?(?=^      - )", self.block)
        maker = re.search(r"(?ms)^      - name: Scratch volumes and the network share.*?(?=^      - )", self.block)
        cloud = re.search(r"(?ms)^      - name: The Cloud Files probe.*?(?=^      - )", self.block)
        assert probe is not None and maker is not None and cloud is not None
        reordered = {
            "the probe before the volumes": self.block.replace(probe[0], "").replace(maker[0], probe[0] + maker[0]),
            "the Cloud Files probe after the tests": self.block.replace(cloud[0], "") + cloud[0],
        }
        for label, moved in reordered.items():
            with self.subTest(case=label):
                self.assertNotEqual(moved, self.block)
                self.assertNotEqual(engine_windows_problems(moved, self.files), [])


E2E_COMMAND = re.compile(r"(?m)^        run: pnpm -s e2e(.*)$")
SHARD_OPTION = " --shard=${{ matrix.shard }}/${{ strategy.job-total }}"
# Any line that starts the flows through pnpm, in any spelling (`pnpm e2e`, `pnpm run e2e`, `pnpm -C frontend e2e`)
PNPM_E2E = re.compile(r"(?m)^.*\bpnpm\b.*\be2e\b.*$")
# The `if:` conditions the e2e job may hold, each once: the browser cache's hit and miss, and the failure upload
E2E_CONDITIONS = sorted(["steps.pw-cache.outputs.cache-hit != 'true'", "steps.pw-cache.outputs.cache-hit == 'true'",
                         "failure()"])


def e2e_shard_problems(block: str) -> list[str]:
    """Why the e2e job's matrix would not run each Playwright test once, or would hide a shard's failure (S1050): its
    matrix is the one key `shard`, a list exactly 1..N (no `include`, `exclude` or second key, so the job total is N);
    the one e2e command runs `--shard=${{ matrix.shard }}/${{ strategy.job-total }}` and nothing else; one shard's
    failure never cancels the others; no `continue-on-error` and no `if:` but the cache's two and the upload's plain
    `failure()`; each shard keeps its own failure report under its own artifact name. Playwright splits the tests of
    every project among N shards by itself, so 1..N of N runs each test once."""
    problems: list[str] = []
    lines = block.splitlines()
    at = [i for i, line in enumerate(lines) if line == "      matrix:"]
    if len(at) != 1:
        return [f"{len(at)} `matrix:` keys (exactly one)"]
    under = []
    for line in lines[at[0] + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" ")) <= 6:
            break
        under.append(line)
    if len(under) != 1 or not (m := re.fullmatch(r"        shard: \[([^\]]*)\]", under[0])):
        return [f"the matrix is not the one line `shard: [1, ..., N]`: {under}"]
    shards = [x.strip() for x in m.group(1).split(",")]
    numbered = all(re.fullmatch(r"[1-9]\d*", x) for x in shards)
    if not numbered or [int(x) for x in shards] != list(range(1, len(shards) + 1)):
        problems.append(f"the shards are not 1..N in order: {shards}")
    commands = E2E_COMMAND.findall(block)
    if len(commands) != 1 or len(PNPM_E2E.findall(block)) != 1:
        problems.append(f"{len(PNPM_E2E.findall(block))} lines start the flows (exactly one, `run: pnpm -s e2e ...`)")
    elif commands[0] != SHARD_OPTION:
        problems.append(f"the e2e command does not run shard i of the job total, and only that: {commands[0]!r}")
    if "      fail-fast: false\n" not in block:
        problems.append("fail-fast is not false (a failed shard would cancel the others)")
    if "continue-on-error" in block:
        problems.append("continue-on-error hides a shard's failure")
    conditions = sorted(c.strip() for c in re.findall(r"(?m)^\s+if: (.*)$", block))
    if conditions != E2E_CONDITIONS:
        problems.append(f"the job's conditions are not only the cache's and the upload's: {conditions}")
    upload = [st for st in re.split(r"(?m)^(?=      - )", block) if "uses: actions/upload-artifact@" in st]
    if len(upload) != 1 or "        if: failure()\n" not in upload[0]:
        problems.append("the failure report is not one upload on a plain `if: failure()`")
    if not re.search(r"(?m)^    name: \S.*\$\{\{ matrix\.shard \}\}", block):
        problems.append("the job's name does not carry its shard")
    if not re.search(r"(?m)^          name: playwright-failures-\$\{\{ matrix\.shard \}\}$", block):
        problems.append("the failure report's artifact name does not carry its shard")
    return problems


def whole_flow_problems(text: str) -> list[str]:
    """Why a workflow would run the flows outside the shards: a second line that starts them through pnpm in any
    spelling, or a direct `playwright test`, anywhere in the file."""
    problems: list[str] = []
    starts = PNPM_E2E.findall(text)
    if len(starts) != 1:
        problems.append(f"{len(starts)} lines start the flows through pnpm (exactly one): {starts}")
    if re.search(r"playwright\s+test", text):
        problems.append("a direct `playwright test`")
    return problems


class PlaywrightShardTest(unittest.TestCase):
    """S1050: the Playwright flows run in shards on separate runners. On one runner, with 2 workers, they took 35 to
    52 minutes of the frontend job's 38 to 60 (one run was cut at the 60-minute hang backstop, which is not raised:
    owner rule, S0034). The frontend job keeps the static checks and the unit tests."""

    def setUp(self) -> None:
        self.text = (REPO / ".github/workflows/ci.yml").read_text()
        self.jobs = jobs(self.text)

    def test_the_flows_run_once_each_in_shards(self) -> None:
        block = self.jobs["frontend-e2e"]
        self.assertEqual(e2e_shard_problems(block), [])
        self.assertNotRegex(block, r"(?m)^        shard: \[1\]$")  # more than one runner

    def test_no_other_job_runs_the_flows_whole(self) -> None:
        self.assertEqual(whole_flow_problems(self.text), [])

    def test_no_job_hides_its_result(self) -> None:
        self.assertNotIn("continue-on-error", self.text)

    def test_the_frontend_job_keeps_its_static_checks_and_unit_tests(self) -> None:
        block = self.jobs["frontend"]
        for command in ("pnpm -s typecheck", "pnpm -s lint", "pnpm -s format:check", "pnpm -s test", "pnpm -s knip"):
            with self.subTest(command=command):
                self.assertEqual(block.count(f"run: {command}\n"), 1)

    def test_the_parser_refuses_shards_that_lose_or_repeat_a_test(self) -> None:  # @regression-guard
        # Must not pass: a shard left out or given twice, a shard 0, a fixed total, a missing or fixed shard, an extra
        # option (one project), a second or multi-line e2e command, a second matrix key, `include` or `exclude`, a
        # matrix in block form, fail-fast on, `continue-on-error` on the job or a step, an `if:` that skips the job,
        # the flows or a cache step for some shard, an upload kept for one shard, one artifact name for every shard,
        # a job name without its shard.
        good = (
            "    name: frontend-e2e (${{ matrix.shard }})\n    strategy:\n      fail-fast: false\n      matrix:\n"
            "        shard: [1, 2, 3]\n    runs-on: x\n    steps:\n"
            "      - name: miss\n        if: steps.pw-cache.outputs.cache-hit != 'true'\n        run: a\n"
            "      - name: hit\n        if: steps.pw-cache.outputs.cache-hit == 'true'\n        run: b\n"
            "      - name: flows\n        run: pnpm -s e2e --shard=${{ matrix.shard }}/${{ strategy.job-total }}\n"
            "      - name: keep\n        if: failure()\n        uses: actions/upload-artifact@v4\n        with:\n"
            "          name: playwright-failures-${{ matrix.shard }}\n"
        )
        self.assertEqual(e2e_shard_problems(good), [])
        flows = "      - name: flows\n"
        command = "        run: pnpm -s e2e --shard=${{ matrix.shard }}/${{ strategy.job-total }}\n"
        cases = {
            "a shard left out": good.replace("[1, 2, 3]", "[1, 3]"),
            "a shard twice": good.replace("[1, 2, 3]", "[1, 2, 2, 3]"),
            "a shard 0": good.replace("[1, 2, 3]", "[0, 1, 2]"),
            "a fixed total": good.replace("${{ strategy.job-total }}", "3"),
            "no shard option": good.replace(" --shard=${{ matrix.shard }}/${{ strategy.job-total }}", ""),
            "a fixed shard": good.replace("${{ matrix.shard }}/", "1/"),
            "one project": good.replace("job-total }}\n", "job-total }} --project=chromium\n"),
            "two e2e commands": good + "        run: pnpm -s e2e\n",
            "a multi-line command": good.replace(command, "        run: |\n" + command.replace("run: ", "  ")),
            "no matrix": good.replace("      matrix:\n        shard: [1, 2, 3]\n", ""),
            "a second matrix key": good.replace("[1, 2, 3]\n", "[1, 2, 3]\n        node: [a, b]\n"),
            "exclude": good.replace("[1, 2, 3]\n", "[1, 2, 3]\n        exclude:\n          - shard: 3\n"),
            "include": good.replace("[1, 2, 3]\n", "[1, 2, 3]\n        include:\n          - shard: 1\n"),
            "a matrix in block form": good.replace("        shard: [1, 2, 3]\n", "        shard:\n          - 1\n"),
            "fail-fast on": good.replace("fail-fast: false", "fail-fast: true"),
            "the job continues on error": good.replace("    runs-on: x\n", "    runs-on: x\n    continue-on-error: true\n"),
            "the flows continue on error": good.replace(flows, flows + "        continue-on-error: true\n"),
            "the job skipped": good.replace("    runs-on: x\n", "    runs-on: x\n    if: false\n"),
            "the flows skipped for a shard": good.replace(flows, flows + "        if: matrix.shard != 3\n"),
            "a cache step skipped for a shard": good.replace("!= 'true'\n", "!= 'true' && matrix.shard != 2\n"),
            "the upload for one shard": good.replace("if: failure()\n", "if: failure() && matrix.shard == 1\n"),
            "the upload always": good.replace("if: failure()\n", "if: always()\n"),
            "one artifact name": good.replace("playwright-failures-${{ matrix.shard }}", "playwright-failures"),
            "a job name without its shard": good.replace(" (${{ matrix.shard }})", ""),
        }
        for label, block in cases.items():
            with self.subTest(case=label):
                self.assertNotEqual(block, good)
                self.assertNotEqual(e2e_shard_problems(block), [])

    def test_the_parser_refuses_the_flows_run_outside_the_shards(self) -> None:  # @regression-guard
        # Must not pass: another job starting the flows as `pnpm e2e`, `pnpm run e2e`, `pnpm -C frontend e2e`, or
        # `playwright test` directly.
        one = "      - name: flows\n        run: pnpm -s e2e --shard=${{ matrix.shard }}/${{ strategy.job-total }}\n"
        self.assertEqual(whole_flow_problems(one), [])
        for extra in ("pnpm e2e", "pnpm run e2e", "pnpm -s run e2e", "pnpm -C frontend e2e", "pnpm exec playwright test",
                      "npx playwright  test"):
            with self.subTest(extra=extra):
                self.assertNotEqual(whole_flow_problems(one + f"        run: {extra}\n"), [])


class PlaywrightCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.block = jobs((REPO / ".github/workflows/ci.yml").read_text())["frontend-e2e"]

    def step(self, needle: str) -> str:
        """The step (from its `- ` line to the next) that contains *needle*; exactly one."""
        steps = re.split(r"(?m)^(?=      - )", self.block)
        hits = [s for s in steps if needle in s]
        self.assertEqual(len(hits), 1, needle)
        return hits[0]

    def test_the_browsers_are_cached_by_the_exact_playwright_version(self) -> None:
        version = self.step("require('@playwright/test/package.json').version")
        self.assertIn("    id: pw\n", version)
        self.assertIn('>> "$GITHUB_OUTPUT"', version)
        # S0036 verifier F1: an empty version would key a cache no later version replaces; the step must fail
        self.assertIn('test -n "$version"', version)
        cache = self.step("uses: actions/cache@")
        self.assertIn("    id: pw-cache\n", cache)
        self.assertIn("path: ~/.cache/ms-playwright\n", cache)
        self.assertRegex(cache, r"key: playwright-\$\{\{ runner\.os \}\}-\$\{\{ steps\.pw\.outputs\.version \}\}-")
        self.assertNotIn("restore-keys", cache)  # another version's browsers are never restored
        order = [self.block.index(s) for s in ("pnpm install --frozen-lockfile", "id: pw\n", "id: pw-cache\n",
                                                "playwright install --with-deps", "pnpm -s e2e")]
        self.assertEqual(order, sorted(order))

    def test_a_hit_installs_only_the_system_packages_and_a_miss_everything(self) -> None:
        miss = self.step("playwright install --with-deps chromium webkit")
        self.assertIn("if: steps.pw-cache.outputs.cache-hit != 'true'", miss)
        hit = self.step("playwright install-deps chromium webkit")
        self.assertIn("if: steps.pw-cache.outputs.cache-hit == 'true'", hit)


class PackagedSmokeTest(unittest.TestCase):
    """Each OS of the packaged run proves the smoke test refuses a package without its engine (S0038; EP-29), as it
    already does for one without its interpreter: the engine runs from `sidecar/engine`, beside `sidecar/python`."""

    def setUp(self) -> None:
        block = jobs((REPO / ".github/workflows/packaged.yml").read_text())["package"]
        self.steps = {m.group(1): s for s in re.split(r"(?m)^(?=      - )", block)
                      if (m := re.search(r"name: (macOS|Windows|Linux) ", s))}

    def test_every_os_runs_the_smoke_test_once_more_without_the_engine(self) -> None:
        self.assertEqual(sorted(self.steps), ["Linux", "Windows", "macOS"])
        for os_name, step in self.steps.items():
            with self.subTest(os=os_name):
                self.assertRegex(step, r'mv "(?:[^"]*/sidecar/engine|\$engine_dir)" ')
                self.assertEqual(step.count('--expect-fail "the bundled engine'), 1)
                self.assertEqual(step.count('--expect-fail "cannot start the bundled interpreter"'), 1)
                # the engine-less run comes after the full run and before the interpreter is moved away
                full = re.search(r"smoke_packaged\.py \"\$\w+\"(?: \"\$\{known\[@\]\}\")?\n", step)
                assert full is not None
                engine_away = step.index('--expect-fail "the bundled engine')
                python_away = step.index("sidecar/python")
                self.assertLess(full.start(), engine_away)
                self.assertLess(engine_away, python_away)


def matrix_entries(block: str) -> list[tuple[str, str | None, str]]:
    """(os, known_failure or None when the key is absent, the comment lines above the entry) per `- os:` entry of a
    job's `matrix.include`."""
    lines = block.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "include:")
    out: list[tuple[str, str | None, str]] = []
    comment: list[str] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped.startswith("#"):
            comment.append(stripped)
        elif m := re.fullmatch(r"- os: ([\w.-]+)(?:\s+#.*)?", stripped):
            out.append((m.group(1), None, "\n".join(comment)))
            comment = []
        elif out and (m := re.fullmatch(r'known_failure: "([^"]*)"', stripped)):
            out[-1] = (out[-1][0], m.group(1), out[-1][2])
        elif stripped and not re.fullmatch(r"[\w-]+: .*", stripped):
            break
        elif stripped and not line.startswith("          "):
            break
    return out


def backlog_row(row_id: str) -> str | None:
    found = re.search(rf"(?m)^\| {row_id} \|.*$", (REPO / "design/backlog.md").read_text())
    return found.group(0) if found else None


class PackagedFixmeTest(unittest.TestCase):
    """S0114 (owner, 2026-11-13: "Narrow it (Recommended)"; S0112 verifier F2): a fixme OS of the packaged run is
    green only when its first smoke run fails with exactly its known failure; any other failure, in that run or in a
    later step, and an unexpected pass, fail the run. No job hides its result (`continue-on-error`), macOS is strict,
    and each known failure is the reason its open row names (ADR-0061 decision 4b; since its amendment of 2026-11-14
    the row is due the next milestone, not M11)."""

    def setUp(self) -> None:
        self.block = jobs((REPO / ".github/workflows/packaged.yml").read_text())["package"]
        self.steps = {m.group(1): s for s in re.split(r"(?m)^(?=      - )", self.block)
                      if (m := re.search(r"name: (macOS|Windows|Linux) ", s))}

    def test_no_job_hides_its_result(self) -> None:
        self.assertNotIn("continue-on-error", (REPO / ".github/workflows/packaged.yml").read_text())

    def test_macos_is_strict_and_every_known_failure_is_its_open_rows_reason(self) -> None:
        entries = matrix_entries(self.block)
        self.assertEqual(sorted(e[0].split("-")[0] for e in entries), ["macos", "ubuntu", "windows"])
        for os_name, known, comment in entries:
            with self.subTest(os=os_name):
                self.assertIsNotNone(known, "every OS states its known failure (empty: strict)")
                if os_name.startswith("macos"):
                    self.assertEqual(known, "")
                if not known:
                    continue
                rows = re.findall(r"BL-\d{4}", comment)
                self.assertEqual(len(rows), 1, "a known failure cites exactly one backlog row")
                row = backlog_row(rows[0])
                assert row is not None, rows[0]
                cells = [c.strip() for c in row.split("|")]
                # due the roadmap's next milestone or the one after it (a failure first found at that milestone's
                # exit), never a closed milestone nor a later one (ADR-0061 amendment of 2026-11-14; verifier F1)
                found = re.search(r"(?m)^Next: \*\*(M\w+)\*\*", (REPO / "design/specs/roadmap.md").read_text())
                assert found is not None, "roadmap §1 names the next milestone"
                allowed = MILESTONES[MILESTONES.index(found.group(1)):MILESTONES.index(found.group(1)) + 2]
                self.assertIn(cells[4], allowed, rows[0])
                self.assertEqual(cells[5], "open", rows[0])
                self.assertIn(f"fixme due {cells[4]}, {rows[0]}", comment, "the matrix comment names the row's milestone")
                # quoted whole in the row, so a shorter reason (one that also accepts other failures) is refused
                self.assertIn(f'"{known}"', row, "the known failure is the whole reason its row quotes")

    def test_each_oses_first_smoke_run_takes_the_known_failure_and_no_other_run_does(self) -> None:
        self.assertIn("      KNOWN_FAILURE: ${{ matrix.known_failure }}\n", self.block)
        self.assertNotIn("${{ matrix.known_failure }}", "".join(self.steps.values()))  # through env only
        self.assertEqual(sorted(self.steps), ["Linux", "Windows", "macOS"])
        for os_name, step in self.steps.items():
            with self.subTest(os=os_name):
                self.assertIn('known=()\n', step)
                self.assertIn('if [ -n "$KNOWN_FAILURE" ]; then known=(--expect-fail "$KNOWN_FAILURE"); fi\n', step)
                runs = re.findall(r"(?m)^.*smoke_packaged\.py .*$", step)
                self.assertGreaterEqual(len(runs), 3)
                self.assertRegex(runs[0], r'smoke_packaged\.py "\$\w+" "\$\{known\[@\]\}"$')
                for later in runs[1:]:
                    self.assertNotIn("known", later.lower())
                self.assertLess(step.index("known=()"), step.index(runs[0]))

    def test_the_matrix_parser_sees_a_missing_or_strict_entry(self) -> None:  # @regression-guard
        block = ("    strategy:\n      matrix:\n        include:\n          - os: macos-15  # x\n"
                 '            known_failure: ""\n          # fixme (BL-0001)\n          - os: ubuntu-22.04\n'
                 '            known_failure: "boom"\n          - os: windows-2022\n    runs-on: x\n')
        self.assertEqual(matrix_entries(block), [("macos-15", "", ""), ("ubuntu-22.04", "boom", "# fixme (BL-0001)"),
                                                 ("windows-2022", None, "")])


class ActionPinTest(unittest.TestCase):
    def test_a_trailing_comment_does_not_hide_a_uses_line(self) -> None:  # S0036 verifier F2
        text = "      - uses: actions/checkout@main  # x\n"
        self.assertEqual(re.findall(PIN_LINE, text, re.MULTILINE), ["actions/checkout@main"])

    def test_every_remote_action_is_pinned_to_a_major_version_tag(self) -> None:  # @regression-guard
        # The repo's convention (owner/name@vN); a branch name or no ref would follow whatever is pushed there.
        for wf in WORKFLOWS:
            for ref in re.findall(PIN_LINE, wf.read_text(), re.MULTILINE):
                with self.subTest(workflow=wf.name, uses=ref):
                    if ref.startswith("./"):
                        continue
                    self.assertRegex(ref, r"^[\w-]+/[\w-]+@v\d+$")


if __name__ == "__main__":
    unittest.main()
