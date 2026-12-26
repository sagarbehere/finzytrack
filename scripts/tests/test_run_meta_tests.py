"""Meta-tests for scripts/run_meta_tests.py (S0034): the parallel runner runs exactly the tests `python3 -m unittest
discover -s scripts/tests` runs, and fails whenever unittest would, and more: a module process that ends without
its result, a module that runs other tests than were discovered, no tests at all. S0105 (BL-0078): with `--junit`, it
writes one JUnit testcase per test it ran, named by its file, with the skipped and expected failures marked
skipped, so the pre-push hook can prove the enforcement tests ran."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "scripts/run_meta_tests.py"
PY = sys.executable

# The IDs `python3 -m unittest discover -s <dir>` collects, read through unittest's own command line (the real
# TestProgram and its argument parsing, with `-c`'s import path, which is `-m`'s) and a runner that lists instead
# of running.
LIST_AS_UNITTEST = textwrap.dedent("""
    import sys, unittest
    class Lister:
        def run(self, test):
            def ids(t):
                if isinstance(t, unittest.TestSuite):
                    for x in t:
                        yield from ids(x)
                else:
                    yield t.id()
            print("\\n".join(ids(test)))
            return unittest.TestResult()
    unittest.main(module=None, argv=["python3 -m unittest", "discover", "-s", sys.argv[1]], testRunner=Lister(),
                  exit=False)
""")

PASSING = """
import unittest
class A(unittest.TestCase):
    def test_one(self): pass
    def test_two(self):
        for i in range(3):
            with self.subTest(i=i): pass
    @unittest.skip("not here")
    def test_skipped(self): pass
    @unittest.expectedFailure
    def test_known(self): self.fail()
class B(unittest.TestCase):
    def test_three(self): pass
"""


def unittest_ids(start: Path) -> list[str]:
    r = subprocess.run([PY, "-c", LIST_AS_UNITTEST, str(start)], cwd=REPO, capture_output=True, text=True,
                       check=True, timeout=300)
    return sorted(line for line in r.stdout.splitlines() if line.strip())


def runner(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([PY, str(RUNNER), *args], cwd=REPO, capture_output=True, text=True, timeout=300)


class SameTestsAsUnittestDiscover(unittest.TestCase):
    def test_the_real_suite(self) -> None:
        """The runner discovers the IDs unittest discovers in scripts/tests (this test among them)."""
        listed = runner("--list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        ids = sorted(line for line in listed.stdout.splitlines() if line.strip())
        self.assertEqual(ids, unittest_ids(REPO / "scripts/tests"))
        self.assertIn(f"{Path(__file__).stem}.SameTestsAsUnittestDiscover.test_the_real_suite", ids)
        self.assertGreater(len(ids), 500)

    def test_the_hooks_and_ci_run_the_runner(self) -> None:
        self.assertIn('run "check-script meta-tests" python3 scripts/run_meta_tests.py --junit "$reports/scripts.xml"\n',
                      (REPO / ".githooks/pre-push").read_text())
        self.assertIn("run: python3 scripts/run_meta_tests.py -v\n", (REPO / ".github/workflows/ci.yml").read_text())
        self.assertIn('["python3", "scripts/run_meta_tests.py"]', (REPO / ".claude/hooks/stop_checks.py").read_text())


class Fixtures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.start = Path(self.tmp.name) / "tests"
        self.start.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, name: str, text: str) -> None:
        path = self.start / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))

    def verdicts(self) -> tuple[int, int]:
        """(unittest discover's exit code, the runner's exit code) on the fixture folder."""
        u = subprocess.run([PY, "-m", "unittest", "discover", "-s", str(self.start), "-q"], cwd=self.tmp.name,
                           capture_output=True, text=True, timeout=300)
        return u.returncode, runner("--start", str(self.start)).returncode

    def test_passing_modules_pass_and_run_every_test(self) -> None:
        self.put("test_fx_a.py", PASSING)
        self.put("test_fx_b.py", PASSING.replace("class B", "class C"))
        self.put("pkg/__init__.py", "")
        self.put("pkg/test_fx_c.py", PASSING)
        self.put("helper_fx.py", PASSING)  # not a test module: discover does not run it, nor does the runner
        self.assertEqual(self.verdicts(), (0, 0))
        r = runner("--start", str(self.start), "-v")
        listed = sorted(runner("--list", "--start", str(self.start)).stdout.split())
        self.assertEqual(listed, unittest_ids(self.start))
        self.assertEqual(len(listed), 15)
        self.assertIn("15 tests in 3 modules (6 processes", r.stderr)
        self.assertIn("skipped=3", r.stderr)

    def test_a_gated_run_takes_the_slots_worker_count_and_an_ungated_one_the_cpu_count(self) -> None:
        """S1002 (BL-1002): under the heavy-run gate (FT_HEAVY_WORKERS set) the default is the slot's count; without
        it, the CPU count; an explicit -j is the caller's."""
        self.put("test_fx_a.py", PASSING)
        self.put("test_fx_b.py", PASSING.replace("class B", "class C"))
        ungated = {k: v for k, v in os.environ.items() if k != "FT_HEAVY_WORKERS"}
        for env, extra, at_once in ((ungated, (), min(os.cpu_count() or 1, 4)),
                                    ({**ungated, "FT_HEAVY_WORKERS": "1"}, (), 1),
                                    ({**ungated, "FT_HEAVY_WORKERS": "3"}, (), 3),
                                    ({**ungated, "FT_HEAVY_WORKERS": "1"}, ("-j", "2"), 2)):
            with self.subTest(workers=env.get("FT_HEAVY_WORKERS"), extra=extra):
                r = subprocess.run([PY, str(RUNNER), "--start", str(self.start), *extra], cwd=REPO, env=env,
                                   capture_output=True, text=True, timeout=300)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(f"(4 processes, {at_once} at once)", r.stderr)

    def junit(self, *extra: str) -> tuple[subprocess.CompletedProcess[str], dict[tuple[str, str], bool]]:
        """The runner with --junit, run from the fixture's parent; {(classname, name): skipped} of its report."""
        out = Path(self.tmp.name) / "report.xml"
        r = subprocess.run([PY, str(RUNNER), "--start", str(self.start), "--junit", str(out), *extra],
                           cwd=self.tmp.name, capture_output=True, text=True, timeout=300)
        cases = {(c.get("classname", ""), c.get("name", "")): c.find("skipped") is not None
                 for c in ET.parse(out).getroot().iter("testcase")}
        return r, cases

    def test_the_junit_report_names_each_test_by_its_file_and_marks_skips(self) -> None:  # S0105, BL-0078
        self.put("test_fx_a.py", PASSING)
        self.put("pkg/__init__.py", "")
        self.put("pkg/test_fx_c.py", PASSING.replace("class A", "class Z"))
        self.put("base_fx.py", "import unittest\nclass Base(unittest.TestCase):\n    def test_inherited(self): pass\n")
        self.put("test_fx_sub.py", "import base_fx\nclass Sub(base_fx.Base):\n    pass\n")
        r, cases = self.junit()
        self.assertEqual(r.returncode, 0, r.stderr)
        a, c, sub = "tests/test_fx_a.py", "tests/pkg/test_fx_c.py", "tests/test_fx_sub.py"
        self.assertEqual(cases, {
            (a, "test_fx_a.A.test_one"): False, (a, "test_fx_a.A.test_two"): False,
            (a, "test_fx_a.A.test_skipped"): True, (a, "test_fx_a.A.test_known"): True,
            (a, "test_fx_a.B.test_three"): False,
            (c, "pkg.test_fx_c.Z.test_one"): False, (c, "pkg.test_fx_c.Z.test_two"): False,
            (c, "pkg.test_fx_c.Z.test_skipped"): True, (c, "pkg.test_fx_c.Z.test_known"): True,
            (c, "pkg.test_fx_c.B.test_three"): False,
            (sub, "test_fx_sub.Sub.test_inherited"): False,  # by the file that collected it, not where it is defined
        })

    def test_a_fixture_skip_is_reported_as_skipped(self) -> None:  # S0105, BL-0078
        self.put("test_fx_cls.py", """
            import unittest
            class A(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise unittest.SkipTest("tool not installed")
                def test_x(self): pass
            class B(unittest.TestCase):
                def test_y(self): pass
        """)
        r, cases = self.junit()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cases, {("tests/test_fx_cls.py", "test_fx_cls.A.test_x"): True,
                                 ("tests/test_fx_cls.py", "test_fx_cls.B.test_y"): False})

    def test_a_skipped_subtest_marks_its_test_skipped(self) -> None:  # S0105 round 1, F2
        self.put("test_fx_sub.py", """
            import unittest
            class A(unittest.TestCase):
                def test_inv(self):
                    for i in range(2):
                        with self.subTest(i=i):
                            getattr(self, "skip" + "Test")("indirect")
                            self.fail("never reached")
                def test_ok(self):
                    pass
        """)
        r, cases = self.junit()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cases, {("tests/test_fx_sub.py", "test_fx_sub.A.test_inv"): True,
                                 ("tests/test_fx_sub.py", "test_fx_sub.A.test_ok"): False})
        self.assertIn("skipped=1,", r.stderr)  # the summary counts tests, as the report does

    def test_a_failing_run_still_writes_its_report(self) -> None:  # S0105: the push fails on the run itself
        self.put("test_fx_a.py", "import unittest\nclass A(unittest.TestCase):\n    def test_x(self): self.fail()\n")
        r, cases = self.junit()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(list(cases), [("tests/test_fx_a.py", "test_fx_a.A.test_x")])

    def test_load_tests_is_honoured(self) -> None:
        self.put("test_fx_load.py", PASSING + textwrap.dedent("""
            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([A("test_one")])
        """))
        self.assertEqual(self.verdicts(), (0, 0))
        self.assertEqual(runner("--list", "--start", str(self.start)).stdout.split(), ["test_fx_load.A.test_one"])

    def test_every_kind_of_failure_fails(self) -> None:
        cases = {
            "a failing test": "import unittest\nclass A(unittest.TestCase):\n    def test_x(self): self.fail('no')\n",
            "an erroring test": "import unittest\nclass A(unittest.TestCase):\n    def test_x(self): 1/0\n",
            "a failing subtest": ("import unittest\nclass A(unittest.TestCase):\n    def test_x(self):\n"
                                  "        with self.subTest(1): self.fail()\n"),
            "an unexpected success": ("import unittest\nclass A(unittest.TestCase):\n    @unittest.expectedFailure\n"
                                      "    def test_x(self): pass\n"),
            "a setUpClass error": ("import unittest\nclass A(unittest.TestCase):\n    @classmethod\n"
                                   "    def setUpClass(cls): raise RuntimeError\n    def test_x(self): pass\n"),
            "a module that cannot be imported": "import no_such_module_fx\n",
            "a syntax error": "def (:\n",
            # `python3 -m unittest` puts the current folder on the import path, not scripts/; neither may the runner
            "a module only the runner's own folder would provide": "import gate_timer\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                for p in self.start.glob("*.py"):
                    p.unlink()
                self.put("test_fx_ok.py", PASSING)
                self.put("test_fx_bad.py", text)
                u, r = self.verdicts()
                self.assertNotEqual(u, 0, "the fixture should fail under unittest too")
                self.assertEqual(r, 1)

    def test_a_fixture_that_skips_its_tests_passes_as_under_unittest(self) -> None:  # S0034 verifier round 2 F6
        """A setUpClass or setUpModule raising SkipTest skips its tests without starting them; unittest passes."""
        cases = {
            "setUpClass": """
                import unittest
                class A(unittest.TestCase):
                    @classmethod
                    def setUpClass(cls):
                        raise unittest.SkipTest("tool not installed")
                    def test_x(self): pass
                class B(unittest.TestCase):
                    def test_y(self): pass
            """,
            "setUpModule": """
                import unittest
                def setUpModule():
                    raise unittest.SkipTest("tool not installed")
                class A(unittest.TestCase):
                    def test_x(self): pass
                class B(unittest.TestCase):
                    def test_y(self): pass
            """,
            "setUpClass in a module with module fixtures": """
                import unittest
                def setUpModule(): pass
                class A(unittest.TestCase):
                    @classmethod
                    def setUpClass(cls):
                        raise unittest.SkipTest("tool not installed")
                    def test_x(self): pass
                class B(unittest.TestCase):
                    def test_y(self): pass
            """,
        }
        for label, text in cases.items():
            with self.subTest(label):
                for p in self.start.glob("*.py"):
                    p.unlink()
                self.put("test_fx_cls.py", text)
                self.assertEqual(self.verdicts(), (0, 0))

    def test_a_skipping_fixture_does_not_excuse_other_tests(self) -> None:  # S0034 verifier round 2 F6
        """Only the tests the parent discovered for the skipped class are excused: drift still fails."""
        count = Path(self.tmp.name) / "count"
        self.put("test_fx_drift.py", textwrap.dedent(f"""
            import pathlib, unittest
            p = pathlib.Path({str(count)!r})
            n = int(p.read_text()) if p.exists() else 0
            p.write_text(str(n + 1))
            class A(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise unittest.SkipTest("tool not installed")
                def test_x(self): pass
            if n:
                A.test_extra = lambda self: None
        """))
        r = runner("--start", str(self.start))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not the 1 discovered", r.stderr)

    def test_no_tests_fails(self) -> None:
        self.put("test_fx_empty.py", "import unittest\n")
        self.assertNotEqual(runner("--start", str(self.start)).returncode, 0)
        self.assertNotEqual(runner("--start", str(self.start / "missing")).returncode, 0)

    def test_a_module_process_that_ends_early_fails(self) -> None:
        """A test that ends its process with status 0 hides the rest of its module (unittest itself would pass)."""
        self.put("test_fx_ok.py", PASSING)
        self.put("test_fx_exit.py", ("import os, unittest\nclass A(unittest.TestCase):\n"
                                     "    def test_x(self): os._exit(0)\n    def test_y(self): self.fail()\n"))
        r = runner("--start", str(self.start))
        self.assertEqual(r.returncode, 1)
        self.assertIn("without a result", r.stderr)

    def test_a_module_that_runs_other_tests_than_discovered_fails(self) -> None:
        """The module's tests depend on how often it was imported: the parent sees one, the module's process two."""
        count = Path(self.tmp.name) / "count"
        self.put("test_fx_drift.py", textwrap.dedent(f"""
            import pathlib, unittest
            p = pathlib.Path({str(count)!r})
            n = int(p.read_text()) if p.exists() else 0
            p.write_text(str(n + 1))
            class A(unittest.TestCase):
                def test_x(self): pass
            if n:
                A.test_extra = lambda self: None
        """))
        r = runner("--start", str(self.start))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not the 1 discovered", r.stderr)


class OwnTempFolder(unittest.TestCase):
    """S0193 (BL-0346): the run makes its temp folder inside the one it was started with, every test runs in it, a run
    that leaves an entry there fails and names it, and the folder is removed whether the run passed or not."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.start = Path(self.tmp.name) / "tests"
        self.start.mkdir()
        self.outer = Path(self.tmp.name) / "outer"
        self.outer.mkdir()

    def run_fixture(self, body: str) -> subprocess.CompletedProcess[str]:
        (self.start / "test_fx.py").write_text(textwrap.dedent(body))
        return subprocess.run([PY, str(RUNNER), "--start", str(self.start)], cwd=REPO, capture_output=True, text=True,
                              timeout=300, env={**os.environ, "TMPDIR": str(self.outer)})

    def test_a_clean_run_passes_in_its_own_folder_and_leaves_nothing(self) -> None:
        r = self.run_fixture(f"""
            import os, tempfile, unittest
            from pathlib import Path
            class A(unittest.TestCase):
                def test_x(self):
                    run = Path(os.environ["TMPDIR"])
                    self.assertTrue(run.name.startswith("ft-meta-"))
                    self.assertEqual(run.parent, Path({str(self.outer)!r}))
                    with tempfile.TemporaryDirectory() as folder:
                        self.assertEqual(Path(folder).parent, run)
                    open(run / "uv-0123abcd.lock", "w").close()  # uv's own lock file is not a test's
        """)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(self.outer), [])

    def test_must_not_pass_a_run_that_leaves_an_entry(self) -> None:
        r = self.run_fixture("""
            import os, stat, tempfile, unittest
            class A(unittest.TestCase):
                def test_folder(self):
                    tempfile.mkdtemp(prefix="left-folder-")
            class B(unittest.TestCase):
                def test_file(self):
                    tempfile.NamedTemporaryFile(prefix="left-file-", delete=False).close()
                def test_read_only(self):
                    folder = tempfile.mkdtemp(prefix="left-read-only-")
                    open(folder + "/x", "w").close()
                    os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
                def test_lock_like(self):
                    open(os.environ["TMPDIR"] + "/uv-x.lock.txt", "w").close()
        """)
        self.assertEqual(r.returncode, 1)
        self.assertIn("BL-0346: the tests left 4 entries in the run's temp folder", r.stderr)
        for prefix in ("left-file-", "left-folder-", "left-read-only-", "uv-x.lock.txt"):
            self.assertIn(prefix, r.stderr)
        self.assertIn("run_meta_tests: FAILED", r.stderr)
        self.assertEqual(os.listdir(self.outer), [])  # removed, the read-only folder too

    def test_a_failing_run_also_removes_its_folder(self) -> None:
        r = self.run_fixture("import unittest\nclass A(unittest.TestCase):\n    def test_x(self): self.fail()\n")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(os.listdir(self.outer), [])

    def test_the_removal_never_changes_a_file_outside_through_a_hard_link(self) -> None:  # verifier F3
        spec = importlib.util.spec_from_file_location("run_meta_tests_under_test", RUNNER)
        assert spec is not None and spec.loader is not None
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        kept = self.outer / "data.txt"
        kept.write_text("keep")
        os.chmod(kept, 0o444)
        self.addCleanup(os.chmod, kept, 0o644)
        mode = os.stat(kept).st_mode
        run = Path(self.tmp.name) / "run"
        (run / "read-only").mkdir(parents=True)
        os.link(kept, run / "hard")
        os.link(kept, run / "read-only" / "hard")
        os.symlink(self.outer, run / "link")
        os.chmod(run / "read-only", 0o500)
        runner.end_temp_folder(run, {})
        if sys.platform != "win32":  # Windows: a read-only file with a second link stays (its attribute is shared)
            self.assertFalse(run.exists())
        self.assertEqual(os.stat(kept).st_mode, mode)
        self.assertEqual(os.listdir(self.outer), ["data.txt"])


if __name__ == "__main__":
    unittest.main()
