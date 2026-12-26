"""Meta-tests for S0229 (the escape of 2026-12-03): no test reaches a real repository through git's environment.

Inside a linked worktree git runs the pre-push hook with an absolute GIT_DIR; the hook passed it to the meta-tests,
and a test helper's `git -C <scratch> init` and `git config user.name` wrote into the shared repository (core.bare =
true, a [user] section). Each case here points GIT_DIR at a scratch "shared" repository (a main checkout and a linked
worktree, as in the escape) and asserts its git folder is byte-for-byte unchanged after a git-using test ran through
the same path the gates use. The scratch repositories live in a temporary folder; nothing touches this checkout's
repository.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "tests"))  # the helpers under test (test_mutants, test_guards)

# The variables this file's own scratch environments drop; independent of scripts/git_env.py, so the behaviour tests
# below also run (and fail) on a tree without it.
OWN_DROP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NO_REPLACE_OBJECTS", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
# What a git-using test does on a scratch repository of its own: test_mutants.make_repo's first steps, with the
# environment it inherits.
PROBE_TEST = '''import subprocess, tempfile, unittest


class Probe(unittest.TestCase):
    def test_git_on_a_scratch_repository_of_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            for args in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
                subprocess.run(["git", "-C", tmp, *args], capture_output=True)
'''


def snapshot(git_dir: Path) -> dict[str, bytes]:
    """Every file of a git folder, but the index (git status may refresh it), the logs and the gate's state."""
    out = {}
    for p in sorted(git_dir.rglob("*")):
        rel = p.relative_to(git_dir).as_posix()
        parts = rel.split("/")
        if p.is_file() and p.name != "index" and "logs" not in parts and "finzytrack" not in parts:
            out[rel] = p.read_bytes()
    return out


class SharedRepo(unittest.TestCase):
    """A scratch "shared" repository with one commit and a linked worktree; `self.gitdir` is the worktree's git folder,
    the absolute GIT_DIR git gives a hook run there."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        # BL-1509: no git here starts automatic maintenance in the background (its lock appeared in the snapshot).
        (self.base / "gitconfig").write_text("[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n")
        self.env = {k: v for k, v in os.environ.items() if k not in OWN_DROP}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(self.base / "gitconfig"),
                        GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@example.com", GIT_COMMITTER_NAME="a",
                        GIT_COMMITTER_EMAIL="a@example.com")
        self.shared = self.base / "shared"
        self.run_git(self.base, "init", "-q", "-b", "next", str(self.shared))
        (self.shared / "a.txt").write_text("a\n")
        self.run_git(self.shared, "add", "-A")
        self.run_git(self.shared, "commit", "-q", "-m", "first")
        self.run_git(self.shared, "worktree", "add", "-q", "-b", "lane", str(self.base / "lane"))
        self.common = self.shared / ".git"
        self.gitdir = Path(self.run_git(self.base / "lane", "rev-parse", "--absolute-git-dir").strip())
        self.assertTrue(self.gitdir.is_absolute() and self.gitdir.parent.name == "worktrees", self.gitdir)
        self.before = snapshot(self.common)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True,
                              text=True).stdout

    def assert_unchanged(self) -> None:
        after = snapshot(self.common)
        changed = sorted(k for k in set(self.before) | set(after) if self.before.get(k) != after.get(k))
        self.assertEqual(changed, [], "the shared repository's git folder changed")
        self.assertIn(b"bare = false", after["config"])


class TheRigStartsNoBackgroundMaintenance(SharedRepo):
    """BL-1509 (lane/import's row; third sighting: S0303 on ab8eacec, S1501 on 5ddefc03, lane/import 310e1e88): a
    commit in the rig started git's automatic maintenance detached, which could take `objects/maintenance.lock` in the
    shared repository around the `before` snapshot, so `assert_unchanged` saw a change the hook never made. The rig's
    global config turns automatic maintenance off, so no git these tests run starts it (git's own trace shows the
    spawn: `run_command: git maintenance run --auto`, or `gc --auto` on an older git)."""

    def test_a_commit_in_the_rig_starts_no_automatic_maintenance(self) -> None:  # must-not-pass: the spawn
        trace = self.base / "trace"
        (self.shared / "b.txt").write_text("b\n")
        self.run_git(self.shared, "add", "b.txt")
        subprocess.run(["git", "commit", "-q", "-m", "second"], cwd=self.shared, check=True, capture_output=True,
                       env={**self.env, "GIT_TRACE": str(trace)})
        spawned = [line for line in trace.read_text().splitlines()
                   if "run_command:" in line and ("maintenance run" in line or "gc --auto" in line)]
        self.assertEqual(spawned, [])

    def test_the_rigs_config_turns_automatic_maintenance_off(self) -> None:
        self.assertEqual(self.run_git(self.shared, "config", "--get", "maintenance.auto").strip(), "false")
        self.assertEqual(self.run_git(self.shared, "config", "--get", "gc.auto").strip(), "0")


class TheRunnerClearsGitsEnvironment(SharedRepo):
    """The meta-test runner, as every gate starts it, with the hook's absolute GIT_DIR in its environment."""

    def test_a_git_using_test_through_the_runner_leaves_the_shared_repository_unchanged(self) -> None:  # must-not-pass
        fixture = self.base / "fixture"
        fixture.mkdir()
        (fixture / "test_probe.py").write_text(PROBE_TEST)
        for name, value in (("GIT_DIR", str(self.gitdir)), ("GIT_COMMON_DIR", str(self.common))):
            with self.subTest(name):
                env = {**self.env, name: value}
                r = subprocess.run([sys.executable, str(SCRIPTS / "run_meta_tests.py"), "--start", str(fixture)],
                                   cwd=self.base, env=env, capture_output=True, text=True, timeout=300)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assert_unchanged()

    def test_the_oracle_runner_is_the_same_runner(self) -> None:  # @regression-guard (the hook's second runner)
        hook = (REPO / ".githooks/pre-push").read_text()
        self.assertIn("python scripts/run_meta_tests.py --start scripts/oracle/tests", hook)


class TheHelpersBuildTheirOwnEnvironment(SharedRepo):
    """The test helpers that run git on a scratch repository, called with the hook's GIT_DIR in the environment (as
    under `python3 -m unittest` started by hand from a hook)."""

    def test_make_repo_of_test_mutants(self) -> None:  # must-not-pass: the helper of the escape
        import test_mutants

        (self.base / "m").mkdir()
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.gitdir)}):
            repo = test_mutants.make_repo(self.base / "m", {"a.py": "x = 1\n"})
        self.assert_unchanged()
        self.assertTrue((repo / ".git").is_dir())

    def test_git_of_test_guards(self) -> None:  # must-not-pass
        import test_guards

        scratch = self.base / "g"
        scratch.mkdir()
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.gitdir)}):
            test_guards.git("init", "-q", cwd=scratch)
            test_guards.git("commit", "-q", "--allow-empty", "-m", "x", cwd=scratch)
        self.assert_unchanged()
        self.assertTrue((scratch / ".git").is_dir())


# A stand-in for each check script the pre-push hook runs: it logs the locating variables it sees, then does what a
# git-using test does on a scratch repository of its own. The hook, check_push.py, git_env.py and the check timer are
# the real ones.
STAND_IN = """import os, subprocess, sys, tempfile
seen = sorted(k for k in os.environ if k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"))
with open(os.environ["FT_TEST_GATE_LOG"], "a") as f:
    f.write(os.path.basename(sys.argv[0]) + "\\t" + ",".join(seen) + "\\n")
with tempfile.TemporaryDirectory() as tmp:
    for a in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", tmp, *a], capture_output=True)
"""
REAL = ("check_push.py", "gate_timer.py", "git_env.py", "heavy_gate.py",  # the gate: S1000, in its own folder below
        "machine_clock.py")  # S1033: the gate's and the timer's clock


class TheHookClearsGitsEnvironment(SharedRepo):
    """The real pre-push hook's bytes, run in the linked worktree as git runs it there (an absolute GIT_DIR)."""

    def setUp(self) -> None:
        super().setUp()
        self.origin = self.base / "origin.git"
        self.run_git(self.base, "init", "-q", "--bare", "-b", "next", str(self.origin))
        self.run_git(self.shared, "remote", "add", "origin", str(self.origin))
        self.run_git(self.shared, "config", "finzytrack.allowPush", "true")
        self.lane = self.base / "lane"
        hook = (REPO / ".githooks/pre-push").read_bytes()
        self.scripts = sorted(set(re.findall(r"scripts/([a-z_]+\.py)", hook.decode("ascii"))) - set(REAL))
        self.assertIn("run_meta_tests.py", self.scripts)
        (self.lane / ".githooks").mkdir()
        (self.lane / ".githooks/pre-push").write_bytes(hook)
        (self.lane / "scripts").mkdir()
        (self.lane / ".gitignore").write_text("__pycache__/\n")
        for name in REAL:
            if (SCRIPTS / name).exists():
                (self.lane / "scripts" / name).write_bytes((SCRIPTS / name).read_bytes())
        for name in self.scripts:
            (self.lane / "scripts" / name).write_text(STAND_IN)
        self.run_git(self.lane, "add", "-A")
        self.run_git(self.lane, "commit", "-q", "-m", "the hook")
        self.run_git(self.lane, "push", "-q", "origin", "lane")
        (self.lane / "work.txt").write_text("work\n")
        self.run_git(self.lane, "add", "-A")
        self.run_git(self.lane, "commit", "-q", "-m", "S9: work")
        self.before = snapshot(self.common)
        self.log = self.base / "gate.log"
        self.log.write_text("")
        shim = self.base / "bin"  # the report folder inside the scratch folder (as in test_push_gate), and a uv that
        shim.mkdir()  # runs the oracle environment's commands with this Python
        (shim / "mktemp").write_text(f'#!/bin/sh\nexec /usr/bin/mktemp -d "{self.base}/reports.XXXXXX"\n')
        (shim / "uv").write_text(f'#!/bin/sh\nshift 5\nexec "{sys.executable}" "$@"\n')
        for name in ("mktemp", "uv"):
            (shim / name).chmod(0o755)
        (self.base / "readings").write_text("1 80\n")  # S1000: the heavy-run gate in a folder of its own, quiet
        self.hook_env = {**self.env, "FT_TEST_GATE_LOG": str(self.log), "PATH": f"{shim}:{self.env['PATH']}",
                         "FT_GATE_RUN": "s0229", "FT_HEAVY_GATE_DIR": str(self.base / "heavy-gate"),
                         "FT_HEAVY_GATE_READINGS": str(self.base / "readings"), "FT_HEAVY_GATE_INTERVAL_S": "0",
                         "FT_HEAVY_GATE_SPACING_S": "0"}

    def run_hook(self, cwd: Path, git_dir: Path) -> subprocess.CompletedProcess[str]:
        head = self.run_git(self.lane, "rev-parse", "HEAD").strip()
        remote = self.run_git(self.origin, "rev-parse", "lane").strip()
        return subprocess.run(["bash", ".githooks/pre-push", "origin", str(self.origin)], cwd=cwd,
                              env={**self.hook_env, "GIT_DIR": str(git_dir)},
                              input=f"refs/heads/lane {head} refs/heads/lane {remote}\n", capture_output=True,
                              text=True, timeout=600)

    def runs(self) -> list[list[str]]:
        return [line.split("\t") for line in self.log.read_text().splitlines()]

    def test_a_push_from_a_linked_worktree_leaves_the_shared_repository_unchanged(self) -> None:  # must-not-pass
        r = self.run_hook(self.lane, self.gitdir)
        self.assert_unchanged()
        ran = {name for name, _ in self.runs()}
        self.assertEqual(ran, set(self.scripts) - {"pyright_platforms.py"}, r.stderr)  # no package here: no pyright
        self.assertEqual([(name, seen) for name, seen in self.runs() if seen], [], "a check saw git's environment")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_git_dir_of_another_repository_is_refused_before_any_check(self) -> None:  # must-not-pass
        other = self.base / "other"
        self.run_git(self.base, "init", "-q", str(other))
        self.run_git(other, "config", "finzytrack.allowPush", "true")  # so the hook reaches its precondition
        before = snapshot(other / ".git")
        r = self.run_hook(self.lane, other / ".git")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("another git folder", r.stderr)
        self.assertEqual(self.runs(), [])
        self.assertEqual(snapshot(other / ".git"), before)

    def test_a_config_changed_during_the_checks_fails_the_push(self) -> None:  # must-not-pass (the last step)
        (self.lane / "scripts/check_invariants.py").write_text(
            STAND_IN + 'subprocess.run(["git", "config", "user.name", "t"], check=True)\n')
        self.run_git(self.lane, "commit", "-q", "-am", "S9: a check that writes the config")
        r = self.run_hook(self.lane, self.gitdir)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("git config", r.stderr)
        self.assertIn("FAILED: tree unchanged during the checks", r.stderr)


class TheStopHookClearsGitsEnvironment(SharedRepo):
    """The Stop hook's checks start without git's locating variables (a stand-in meta-test runner records them)."""

    def test_its_checks_start_without_them(self) -> None:  # must-not-pass
        repo = self.base / "r"
        self.run_git(self.base, "init", "-q", str(repo))
        self.run_git(repo, "config", "core.hooksPath", ".githooks")
        (repo / ".claude/hooks").mkdir(parents=True)
        (repo / "scripts").mkdir()
        (repo / ".gitignore").write_text("__pycache__/\n")
        (repo / ".claude/hooks/stop_checks.py").write_bytes((REPO / ".claude/hooks/stop_checks.py").read_bytes())
        for name in ("gate_timer.py", "git_env.py", "machine_clock.py"):
            if (SCRIPTS / name).exists():
                (repo / "scripts" / name).write_bytes((SCRIPTS / name).read_bytes())
        seen = self.base / "seen"
        stand_in = ("import os, subprocess, sys, tempfile\n"
                    f"open({str(seen)!r}, 'a').write(sys.argv[0] + ' ' + ','.join(sorted(k for k in os.environ "
                    "if k in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR'))) + '\\n')\n"
                    "with tempfile.TemporaryDirectory() as tmp:\n"
                    "    for a in (['init', '-q'], ['config', 'user.name', 't']):\n"
                    "        subprocess.run(['git', '-C', tmp, *a], capture_output=True)\n")
        for name in ("run_meta_tests.py", "check_invariants.py", "check_capabilities.py"):
            (repo / "scripts" / name).write_text(stand_in)
        self.run_git(repo, "add", "-A")
        self.run_git(repo, "commit", "-q", "-m", "init")
        r = subprocess.run([sys.executable, str(repo / ".claude/hooks/stop_checks.py")], cwd=repo,
                           env={**self.env, "GIT_DIR": str(self.gitdir)}, input="{}", capture_output=True,
                           text=True, timeout=300)
        self.assert_unchanged()
        lines = seen.read_text().splitlines() if seen.exists() else []
        self.assertEqual(len(lines), 3, r.stderr)
        self.assertEqual([x for x in lines if not x.endswith(" ")], [])
        self.assertEqual(r.returncode, 0, r.stderr)


class TheMutantsRunnerClearsGitsEnvironment(SharedRepo):
    """`mutants.py` lists the tree it is given and starts each run without git's locating variables."""

    def test_its_runs_start_without_them_and_it_reads_the_named_repository(self) -> None:  # must-not-pass
        import test_mutants

        repo = test_mutants.make_repo(self.base, {"check.py": "def accepts(x):\n    return x > 0\n",
                                                  "probe.py": PROBE_TEST.replace("class Probe", "class _P") +
                                                  "\nimport os, sys\n"
                                                  "open(sys.argv[1], 'a').write(os.environ.get('GIT_DIR', '') + "
                                                  "'|' + str(os.path.exists('kept.txt')) + '\\n')\n"
                                                  "unittest.main(argv=['x'], exit=False)\n",
                                                  ".gitignore": "kept.txt\n"})
        # tracked though ignored: copied only when the listing reads this repository's index (with another
        # repository's index it is an ignored untracked file, and not copied)
        (repo / "kept.txt").write_text("kept\n")
        test_mutants.git(repo, "add", "-f", "kept.txt")
        test_mutants.git(repo, "commit", "-q", "-m", "kept", "--no-verify")
        seen = self.base / "seen"
        plan = self.base / "plan.toml"
        plan.write_text(f'cmd = "python3 probe.py {seen}"\n[[mutant]]\nid = "m"\nfile = "check.py"\n'
                        'find = "return x > 0"\nreplace = "return True"\n')
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.gitdir)}):
            code, out = test_mutants.run_main(repo, plan)
        self.assertEqual(code, 1, out)  # the probe passes on every mutant: it survives, never an error (2)
        self.assertEqual(seen.read_text().splitlines(), ["|True", "|True"])
        self.assert_unchanged()


class EveryGateRunnerClearsThem(unittest.TestCase):
    """The inventory, by behaviour: every file that starts a test runner (a line, outside comments, that names one)
    is a gate runner that clears the variables, or is named here with why it is not a gate."""

    MARKS = re.compile(r'scripts/run_meta_tests\.py|"-m", "pytest"|-m pytest|bin/pytest|vitest run|cargo_bin test|'
                       r'cargo test|"--worker"|shell=True')
    GLOBS = (".githooks/*", ".claude/hooks/*.py", "scripts/*.py", "scripts/oracle/*.py", "scripts/acceptance/*.py",
             "backend/scripts/*.py", "engine/scripts/*.py", "frontend/scripts/*.mjs")
    # How each clears them: the pre-push hook starts every check through its `run` function, the check timer, which
    # starts each without them (the hook's pinned shape rules allow a check call only on a `run` line or in the
    # precondition gate, test_hook_pins); the others in their own code.
    RUNNERS = {".githooks/pre-push": "timer", ".claude/hooks/stop_checks.py": "scrub", "scripts/run_meta_tests.py":
               "scrub", "scripts/mutants.py": "scrubbed"}
    NOT_GATES = {
        "scripts/check_invariants.py": "names each runner as data (which hook line runs a test folder); starts none",
        "scripts/oracle/legacy_api_tests.py": "the T-local oracle tool the owner runs by hand on legacy copies",
    }

    def found(self) -> set[str]:
        out = set()
        for pattern in self.GLOBS:
            for path in REPO.glob(pattern):
                if not path.is_file():
                    continue
                code = [ln for ln in path.read_text(errors="replace").splitlines() if not ln.lstrip().startswith("#")]
                if any(self.MARKS.search(ln) for ln in code):
                    out.add(path.relative_to(REPO).as_posix())
        return out

    def test_the_inventory_is_complete(self) -> None:  # @regression-guard (a new runner needs a decision)
        self.assertEqual(self.found(), set(self.RUNNERS) | set(self.NOT_GATES))

    def test_each_runner_clears_them_before_it_starts_anything(self) -> None:
        for rel, how in self.RUNNERS.items():
            with self.subTest(rel):
                text = (REPO / rel).read_text()
                if how == "timer":
                    self.assertIn('run() { local label="$1"; shift; if ! python3 scripts/gate_timer.py run pre-push '
                                  '"$label" "$@";', text)
                    timer = (SCRIPTS / "gate_timer.py").read_text()
                    popen = timer[timer.index("def run_check("):timer.index("def _read(")]
                    self.assertIn("env=git_env.scrubbed())", popen)
                    self.assertEqual(popen.count("subprocess.Popen("), 1)
                else:
                    self.assertIn(f"git_env.{how}(", text)

    def test_the_commit_hooks_start_no_test(self) -> None:  # @regression-guard (they keep GIT_INDEX_FILE)
        for name in ("pre-commit", "pre-merge-commit", "commit-msg"):
            with self.subTest(name):
                self.assertNotIn(f".githooks/{name}", self.found())


class TheList(unittest.TestCase):
    """`git_env.LOCATING` covers git's own list of the variables local to a repository."""

    def test_it_covers_the_installed_gits_list(self) -> None:
        import git_env

        with tempfile.TemporaryDirectory() as tmp:
            local = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True,
                                   check=True, cwd=tmp).stdout.split()
        self.assertIn("GIT_DIR", local)
        self.assertEqual(sorted(set(local) - set(git_env.LOCATING) - set(git_env.KEPT)), [])
        self.assertNotIn("GIT_NO_REPLACE_OBJECTS", git_env.LOCATING)  # the push gate keeps it exported
        self.assertNotIn("GIT_CEILING_DIRECTORIES", git_env.LOCATING)  # it only narrows git's search

    def test_scrubbed_and_isolated(self) -> None:
        import git_env

        env = {name: "x" for name in git_env.LOCATING} | {"GIT_NO_REPLACE_OBJECTS": "1", "PATH": "/bin",
                                                         "GIT_CEILING_DIRECTORIES": "/c"}
        self.assertEqual(git_env.scrubbed(env), {"GIT_NO_REPLACE_OBJECTS": "1", "PATH": "/bin",
                                                 "GIT_CEILING_DIRECTORIES": "/c"})
        with tempfile.TemporaryDirectory() as tmp:
            iso = git_env.isolated(Path(tmp) / "gc", env)
            self.assertEqual(iso, {"PATH": "/bin", "GIT_CEILING_DIRECTORIES": "/c", "GIT_CONFIG_NOSYSTEM": "1",
                                   "GIT_CONFIG_GLOBAL": str(Path(tmp) / "gc")})
            self.assertEqual((Path(tmp) / "gc").read_text(), "")
        target = dict(env)
        git_env.scrub(target)
        self.assertEqual(target, git_env.scrubbed(env))
        names = subprocess.run([sys.executable, str(SCRIPTS / "git_env.py"), "--names"], capture_output=True,
                               text=True, check=True).stdout.split()
        self.assertEqual(names, list(git_env.LOCATING))


if __name__ == "__main__":
    unittest.main()
