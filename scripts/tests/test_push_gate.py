"""Meta-tests for the push gate (S0031, the M0 gate red team H1, H2, M3, M4): `scripts/check_push.py`, the
`--range` modes of `scripts/check_staged.py` and `scripts/privacy_scan.py`, and the hook files that call them.

Every case runs in a scratch git repository (a bare origin and a clone) under a temporary folder, with the user's
git configuration switched off; nothing is pushed anywhere. The red team's probes are the must-not-pass cases:
A (a commit whose file is restored in the working tree), J (partial staging), B (a ledger and a secret that
skipped pre-commit; the secret removed again in the next commit), the other-branch push.
"""

from __future__ import annotations

import io
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import tokenize
import unittest
import unittest.mock
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
import git_env  # noqa: E402
ZERO = "0" * 40


def j(*parts: str) -> str:
    return "".join(parts)


class Scratch(unittest.TestCase):
    """A bare origin with one commit on `next`, and a clone of it checked out on `next`."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "gitconfig").write_text("")
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(base / "gitconfig"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@example.com"}
        # the pre-push hook exports GIT_NO_REPLACE_OBJECTS; the scratch repos start from git's defaults
        for k in (*git_env.LOCATING, *git_env.KEPT):  # S0229: every variable that points git at a repository
            self.env.pop(k, None)
        self.origin = base / "origin.git"
        self.clone = base / "clone"
        self.git_in(base, "init", "-q", "--bare", "-b", "next", str(self.origin))
        self.git_in(base, "clone", "-q", str(self.origin), str(self.clone))
        self.git("checkout", "-q", "-b", "next")
        self.write(".gitignore", "data\nignore/\n*.log\n__pycache__/\n.venv/\nnode_modules/\nbuild/\n")
        self.write("README.md", "hello\n")
        self.commit("first")
        self.git("push", "-q", "origin", "next")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def git_in(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout

    def git(self, *args: str) -> str:
        return self.git_in(self.clone, *args)

    def write(self, rel: str, text: str | bytes) -> None:
        p = self.clone / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text)

    def commit(self, msg: str, *paths: str) -> str:
        self.git("add", "-A", *paths)
        self.git("commit", "-q", "-m", msg)
        return self.head()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def remote_next(self) -> str:
        return self.git_in(self.origin, "rev-parse", "next").strip()

    def script(self, name: str, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPTS / name), *args], cwd=self.clone, env=self.env,
                              input=stdin, capture_output=True, text=True)

    def push_line(self, local_sha: str | None = None, remote_sha: str | None = None, ref: str = "refs/heads/next") -> str:
        local_sha = local_sha or self.head()
        remote_sha = self.remote_next() if remote_sha is None else remote_sha
        return f"{ref} {local_sha} {ref} {remote_sha}\n"

    def check_push(self, stdin: str | None = None, *extra: str) -> subprocess.CompletedProcess[str]:
        return self.script("check_push.py", "origin", *extra, stdin=self.push_line() if stdin is None else stdin)


class PushedCommitsAreTheTree(Scratch):
    """H1: the checks read the working tree, so the push is refused unless the tree is what is pushed."""

    def test_a_clean_tree_at_head_passes_and_names_the_range(self) -> None:
        base = self.remote_next()
        self.write("a.txt", "a\n")
        tip = self.commit("second")
        r = self.check_push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), [f"{base}..{tip}"])

    def test_probe_a_a_committed_change_restored_in_the_working_tree(self) -> None:
        self.write("src.py", "x = 1\n")
        self.commit("clean")
        self.write("src.py", "x = 1\n_CACHE: dict[str, int] = {}\n")
        self.commit("violation")
        self.write("src.py", "x = 1\n")  # the working tree is clean again; the violation is in the pushed commit
        r = self.check_push()
        self.assertEqual(r.returncode, 1)
        self.assertIn("differs from HEAD", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_probe_j_partial_staging(self) -> None:
        self.write("m.ts", "export const zero = '0'\n")
        self.commit("honest")
        self.write("m.ts", "import { apiBase } from './api'\nexport const zero = apiBase\n")
        self.git("add", "m.ts")
        self.write("m.ts", "export const zero = '0'\n")
        self.git("commit", "-q", "-m", "staged violation, clean working copy")
        self.assertEqual(self.check_push().returncode, 1)

    def test_an_untracked_file_whatever_the_status_config(self) -> None:
        self.write("forgot.py", "x = 1\n")
        self.assertEqual(self.check_push().returncode, 1)
        self.git("config", "status.showUntrackedFiles", "no")
        self.assertEqual(self.check_push().returncode, 1)

    def test_a_staged_but_uncommitted_change(self) -> None:
        self.write("README.md", "changed\n")
        self.git("add", "README.md")
        self.assertEqual(self.check_push().returncode, 1)

    def test_index_flags_that_hide_a_change(self) -> None:
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", flag, "README.md")
                self.write("README.md", "hidden change\n")
                self.assertEqual(self.git("status", "--porcelain"), "")  # git status itself is fooled
                r = self.check_push()
                self.assertEqual(r.returncode, 1)
                self.assertIn("hide changes", r.stderr)
                self.git("update-index", flag.replace("--", "--no-"), "README.md")
                self.git("checkout", "--", "README.md")

    def test_pushing_a_ref_that_is_not_head(self) -> None:
        self.write("a.txt", "a\n")
        older = self.commit("second")
        self.write("b.txt", "b\n")
        self.commit("third")
        r = self.check_push(self.push_line(local_sha=older))
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not HEAD", r.stderr)
        # another branch checked out while next is pushed (the red team's other-branch case)
        self.git("checkout", "-q", "-b", "other", older)
        self.write("c.txt", "c\n")
        self.commit("on other")
        nxt = self.git("rev-parse", "next").strip()
        self.assertEqual(self.check_push(self.push_line(local_sha=nxt)).returncode, 1)

    def test_a_sha_that_is_not_a_commit_here_and_malformed_input(self) -> None:
        self.assertEqual(self.check_push(self.push_line(local_sha="1" * 40)).returncode, 1)
        self.assertEqual(self.check_push("refs/heads/next HEAD refs/heads/next abc\n").returncode, 1)

    def test_an_annotated_tag_at_head_is_peeled(self) -> None:
        self.git("tag", "-a", "-m", "t", "v9")
        tag = self.git("rev-parse", "v9").strip()
        self.assertNotEqual(tag, self.head())
        r = self.check_push(f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [f"{self.head()}..{self.head()}", f"tag {tag}"])

    def test_a_deletion_pushes_nothing_to_check(self) -> None:
        r = self.check_push(f"(delete) {ZERO} refs/heads/old {self.remote_next()}\n")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)


class ReplacementsAndMovingTrees(Scratch):
    """S0031 verifier F2, F3: what git shows must be what is pushed, from the first check to the last."""

    def bad_and_decoy(self) -> tuple[str, str, str]:
        base = self.head()
        self.write("main.beancount", "2020-01-01 open Assets:Cash\n")
        bad = self.commit("bad")
        self.git("reset", "-q", "--hard", base)
        self.write("README.md", "decoy\n")
        good = self.commit("decoy")
        self.git("reset", "-q", "--hard", base)
        return base, bad, good

    def test_a_replacement_object_is_refused_and_does_not_hide_the_pushed_blobs(self) -> None:
        base, bad, good = self.bad_and_decoy()
        self.git("update-ref", "refs/heads/next", bad)
        self.git("replace", bad, good)
        self.git("reset", "-q", "--hard", "next")
        self.assertFalse((self.clone / "main.beancount").exists())  # the checkout shows the decoy
        r = self.check_push(self.push_line(local_sha=bad, remote_sha=base))
        self.assertEqual(r.returncode, 1)
        self.assertIn("replacement objects", r.stderr)
        self.assertEqual(self.script("check_staged.py", "--range", f"{base}..{bad}").returncode, 1)  # reads the real blob

    def test_a_grafts_file_is_refused(self) -> None:
        (self.clone / ".git/info").mkdir(exist_ok=True)
        (self.clone / ".git/info/grafts").write_text(self.head() + "\n")
        r = self.check_push()
        self.assertEqual(r.returncode, 1)
        self.assertIn("grafts", r.stderr)

    def test_still_refuses_a_moved_head_or_a_changed_tree(self) -> None:
        head = self.head()
        self.assertEqual(self.script("check_push.py", "--still", head).returncode, 0)
        self.write("README.md", "changed during the checks\n")
        r = self.script("check_push.py", "--still", head)
        self.assertEqual(r.returncode, 1)
        self.assertIn("changed while the checks ran", r.stderr)
        self.git("checkout", "--", "README.md")
        self.write("a.txt", "a\n")
        self.commit("moved")
        self.assertIn("HEAD moved", self.script("check_push.py", "--still", head).stderr)
        self.assertEqual(self.script("check_push.py", "--still", "").returncode, 1)

    def test_still_refuses_a_git_config_changed_during_the_checks(self) -> None:  # S0229 (must-not-pass)
        head = self.head()
        digest = self.script("check_push.py", "--config-digest")
        self.assertEqual(digest.returncode, 0, digest.stderr)
        start = digest.stdout.strip()
        self.assertRegex(start, r"^[0-9a-f]{64}$")
        self.assertEqual(self.script("check_push.py", "--still", head, "--config", start).returncode, 0)
        config = self.clone / ".git/config"
        original = config.read_bytes()
        for label, change in (("a [user] section", lambda: self.git("config", "user.name", "t")),
                              ("core.bare", lambda: self.git("config", "core.bare", "true")),
                              ("a worktree's own config", lambda: (self.clone / ".git/config.worktree").write_text(
                                  "[core]\n\tbare = true\n"))):
            with self.subTest(label):
                change()
                try:
                    r = self.script("check_push.py", "--still", head, "--config", start)
                finally:
                    config.write_bytes(original)
                    (self.clone / ".git/config.worktree").unlink(missing_ok=True)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("git config", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.script("check_push.py", "--still", head, "--config", start).returncode, 0)
        for extra in (("--config",), ("--recrod", "full"), ("--config", start, "x")):  # never a silent pass
            with self.subTest(extra=extra):
                self.assertEqual(self.script("check_push.py", "--still", head, *extra).returncode, 1)


class Messages(Scratch):
    """S0031 verifier F4: commit and tag messages are published, so the privacy scan reads them."""

    def token(self) -> str:
        return j("gh", "p_", "a1B2c3D4e5F6g7H8i9", "J0k1L2m3N4o5P6q7R8")

    def test_a_commit_message_in_the_range(self) -> None:
        base = self.remote_next()
        self.write("a.txt", "a\n")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", f"deploy token {self.token()}")
        self.write("b.txt", "b\n")
        self.commit("a later honest commit")
        p = self.script("privacy_scan.py", "--range", f"{base}..{self.head()}", "--quiet")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("message", p.stderr)
        self.assertNotIn(self.token(), p.stderr)

    def test_a_commit_message_finding_of_the_scans_own_rules(self) -> None:  # @regression-guard (S0105 part B mutant)
        base = self.remote_next()
        self.write("a.txt", "a\n")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "notes moved to " + j("/Us", "ers/alice/notes.txt"))
        p = self.script("privacy_scan.py", "--range", f"{base}..{self.head()}", "--quiet")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("message", p.stderr)
        self.assertIn("home-path", p.stderr)

    def test_a_pushed_annotated_tag_and_its_message(self) -> None:
        self.git("tag", "-a", "-m", f"release note: {self.token()}", "v9")
        tag = self.git("rev-parse", "v9").strip()
        r = self.check_push(f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n")
        self.assertIn(f"tag {tag}", r.stdout.splitlines())
        p = self.script("privacy_scan.py", "--tag-message", tag, "--quiet")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.git("tag", "-a", "-m", "a clean note", "v10")
        self.assertEqual(self.script("privacy_scan.py", "--tag-message", self.git("rev-parse", "v10").strip(),
                                     "--quiet").returncode, 0)
        self.assertNotIn("tag ", self.check_push().stdout)  # a branch push names no tag

    def test_ordinary_slice_subjects_pass_and_values_after_the_slug_do_not(self) -> None:  # S0031 verifier R2-3
        import base64
        import hashlib

        msg = self.clone / "MSG"
        subjects = ["S0016-detect-secrets: round-6 verifier F1-F2 (a docstring fix)",
                    "S0040-password-lock: the app asks for the password at start",
                    "S0041-secret-store: keys in the OS keychain (ADR-0071)",
                    "S0042: rename the secret: field in settings to keychain_ref",
                    "S0043-api-key: the LLM key is read from the keychain",
                    "S0044-token-refresh: refresh tokens rotate daily",
                    "S0045-import: OFX parser handles <BANKACCTFROM>",
                    "S0031-gate-hardening: verifier round 1 F1-F10 (more skip forms refused)"]
        subjects += subprocess.run(["git", "-C", str(REPO), "log", "--format=%s", "--grep=^S0016-"], capture_output=True,
                                   text=True).stdout.splitlines()
        for subject in subjects:
            with self.subTest(subject=subject):
                msg.write_text(f"{subject}\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n")
                r = self.script("privacy_scan.py", "--message", str(msg), "--quiet")
                self.assertEqual(r.returncode, 0, r.stderr)
        value = base64.b64encode(hashlib.sha256(b"a subject test value").digest()).decode()
        for subject in (f"S0016-detect-secrets: {self.token()}", f'S0050-x: x = "{value}"',
                        f'S0016-detect-secrets: "{value}"'):
            with self.subTest(subject=subject[:24]):
                msg.write_text(subject + "\n")
                self.assertEqual(self.script("privacy_scan.py", "--message", str(msg), "--quiet").returncode, 1)

    def test_a_tag_of_a_tag_names_every_tag_object(self) -> None:  # S0031 verifier R2-6
        self.git("tag", "-a", "-m", f"inner note {self.token()}", "inner")
        inner = self.git("rev-parse", "inner").strip()
        self.git("tag", "-a", "-m", "outer clean note", "outer", inner)
        outer = self.git("rev-parse", "outer").strip()
        r = self.check_push(f"refs/tags/outer {outer} refs/tags/outer {ZERO}\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([ln for ln in r.stdout.splitlines() if ln.startswith("tag ")], [f"tag {outer}", f"tag {inner}"])

    def test_the_history_baseline_excuses_only_its_exact_blob_path_and_rule(self) -> None:  # S0031 verifier R2-4
        sys.path.insert(0, str(SCRIPTS))
        import privacy_scan

        base = self.remote_next()
        self.write("known.md", f"see {j('~', 'jdoe/')}\n")
        self.write("other.md", f"see {j('~', 'jdoe/')}\n")
        tip = self.commit("a known finding")
        sha = self.git("rev-parse", f"{tip}:known.md").strip()
        old_cwd, old = os.getcwd(), privacy_scan.HISTORY_BASELINE
        try:
            os.chdir(self.clone)
            with unittest.mock.patch.dict(os.environ, self.env, clear=True):
                spec = f"{base}..{tip}"
                privacy_scan.HISTORY_BASELINE = frozenset({("known.md", sha, "home-path")})
                found = {(f.path.split(" ")[0], f.rule) for f in privacy_scan.run_range(spec, [])[0]}
                self.assertEqual(found, {("other.md", "home-path")})  # the same blob at another path is not excused
                privacy_scan.HISTORY_BASELINE = frozenset({("known.md", sha, "email")})
                found = {(f.path.split(" ")[0], f.rule) for f in privacy_scan.run_range(spec, [])[0]}
                self.assertIn(("known.md", "home-path"), found)  # another rule is not excused
                privacy_scan.HISTORY_BASELINE = frozenset({("commit", tip, "home-path")})
                self.assertEqual(len(privacy_scan.run_range(spec, [])[0]), 2)  # a commit row does not excuse blobs
        finally:
            privacy_scan.HISTORY_BASELINE = old
            os.chdir(old_cwd)

    def test_the_commit_message_file_above_the_scissors(self) -> None:
        msg = self.clone / "MSG"
        msg.write_text(f"subject\n\nbody with {self.token()}\n")
        self.assertEqual(self.script("privacy_scan.py", "--message", str(msg), "--quiet").returncode, 1)
        msg.write_text("subject\n# ------------------------ >8 ------------------------\n"
                       f"diff below the scissors {self.token()}\n")
        self.assertEqual(self.script("privacy_scan.py", "--message", str(msg), "--quiet").returncode, 0)


class IgnoredCodeIsRefused(Scratch):
    """H1: an ignored file is invisible to `git status` but can still be loaded by the checks (a conftest.py)."""

    def test_ignored_code_outside_the_trusted_folders(self) -> None:
        for rel in ("ignore/conftest.py", "data/x/helper.py", "backend/tests/data/conftest.py", "scripts/tests/node_modules/__init__.py", "a/__pycache__/evil.py", "x/__pycache__/sub/y.pyc"):
            with self.subTest(rel=rel):
                self.write(rel, "import pytest\n")
                r = self.check_push()
                self.assertEqual(r.returncode, 1, rel)
                self.assertIn("ignored source or config", r.stderr)
                (self.clone / rel).unlink()

    def test_an_ignored_code_file_outside_an_ignored_folder(self) -> None:
        self.write("backend/tests/test_a.py", "def test_a():\n    pass\n")
        self.commit("a tracked test, so its folder is not collapsed in git status")
        (self.clone / ".git/info/exclude").write_text("conftest.py\nlocal.toml\n")
        for rel in ("backend/tests/conftest.py", "local.toml"):
            with self.subTest(rel=rel):
                self.write(rel, "x = 1\n")
                self.assertIn(f"!! {rel}", self.git("status", "--porcelain", "--ignored"))
                r = self.check_push()
                self.assertEqual(r.returncode, 1, rel)
                self.assertIn("ignored source or config", r.stderr)
                (self.clone / rel).unlink()

    def test_ignored_tool_configuration_is_refused(self) -> None:  # S0031 verifier probe I
        self.write("backend/tests/test_a.py", "def test_a():\n    pass\n")
        self.write("frontend/src/a.ts", "export const a = 1\n")
        self.commit("tracked files, so their folders are listed")
        (self.clone / ".git/info/exclude").write_text(".prettierignore\npyrightconfig.json\n.eslintrc.cjs\n")
        for rel in ("frontend/.prettierignore", "backend/pyrightconfig.json", "frontend/.eslintrc.cjs"):
            with self.subTest(rel=rel):
                self.write(rel, "*\n")
                self.assertEqual(self.check_push().returncode, 1, rel)
                (self.clone / rel).unlink()

    def test_claude_state_passes_but_not_its_hooks_folder(self) -> None:  # S0031 verifier F7
        (self.clone / ".git/info/exclude").write_text(".claude/worktrees/\n.claude/hooks/local.py\nmutants/\nhtmlcov/\n")
        self.write(".claude/settings.json", "{}\n")
        self.write(".claude/hooks/guard.py", "x = 1\n")
        self.write("backend/tests/test_a.py", "def test_a():\n    pass\n")
        self.commit("tracked claude files")
        for rel in (".claude/worktrees/agent-1/backend/tests/conftest.py", "backend/mutants/src/app/clock.py",
                    "backend/htmlcov/coverage_html.js", "htmlcov/x.js"):
            self.write(rel, "x = 1\n")
        r = self.check_push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.write(".claude/hooks/local.py", "x = 1\n")
        self.assertEqual(self.check_push().returncode, 1)

    def test_ignored_editor_and_mutation_report_output_passes(self) -> None:  # S0031 verifier R2-5
        self.write("frontend/src/a.ts", "export const a = 1\n")
        self.commit("a tracked frontend file")
        (self.clone / ".git/info/exclude").write_text(".vscode/\n.idea/\nreports/\n")
        for rel in (".vscode/settings.json", ".idea/misc.xml", "frontend/reports/stryker/mutation.json",
                    "frontend/reports/stryker/index.js"):
            self.write(rel, "{}\n")
        r = self.check_push()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ignored_caches_dependencies_and_logs_pass(self) -> None:
        for rel in ("run.log", "data/statement.txt", "a/__pycache__/m.cpython-313.pyc", "backend/.venv/lib/x.py",
                    "frontend/node_modules/pkg/index.js", "build/out/app.js", "data/.venv/lib/y.py"):
            self.write(rel, "x\n")
        r = self.check_push()
        self.assertEqual(r.returncode, 0, r.stderr)


class Ranges(Scratch):
    def test_a_new_remote_branch_is_scanned_from_the_remote_next(self) -> None:
        base = self.remote_next()
        self.write("a.txt", "a\n")
        tip = self.commit("second")
        line = self.push_line(remote_sha=ZERO, ref="refs/heads/feature")
        self.assertEqual(self.check_push(line).stdout.split(), [f"{base}..{tip}"])
        # a remote-tracking ref moved in this clone does not shrink the range: the remote's own next is read
        self.git("update-ref", "refs/remotes/origin/next", tip)
        self.assertEqual(self.check_push(line).stdout.split(), [f"{base}..{tip}"])

    def test_no_remote_next_means_the_whole_history(self) -> None:
        self.git_in(self.origin, "update-ref", "-d", "refs/heads/next")
        self.assertEqual(self.check_push(self.push_line(remote_sha=ZERO)).stdout.split(), [self.head()])

    def test_the_remote_next_is_read_at_the_push_url(self) -> None:  # S0031 verifier F5
        base = self.remote_next()
        self.write("a.txt", "a\n")
        tip = self.commit("second")
        other = Path(self.tmp.name) / "fetchside.git"
        self.git_in(Path(self.tmp.name), "clone", "-q", "--bare", str(self.clone), str(other))
        self.git_in(other, "update-ref", "refs/heads/next", tip)  # the fetch side already "has" the tip
        self.git("remote", "set-url", "origin", str(other))
        line = self.push_line(remote_sha=ZERO, ref="refs/heads/feature")
        self.assertEqual(self.check_push(line).stdout.split(), [tip + ".." + tip])  # fetch URL: nothing to scan
        self.assertEqual(self.check_push(line, str(self.origin)).stdout.split(), [f"{base}..{tip}"])

    def test_without_a_remote_next_the_floor_is_the_base(self) -> None:  # S0031 verifier F6
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        floor = self.head()
        self.write("a.txt", "a\n")
        tip = self.commit("second")
        self.git_in(self.origin, "update-ref", "-d", "refs/heads/next")
        old_cwd, old_floor = os.getcwd(), check_push.FLOOR
        try:
            os.chdir(self.clone)
            with unittest.mock.patch.dict(os.environ, self.env, clear=True):
                check_push.FLOOR = floor
                refs, _ = check_push.parse_refs(self.push_line(remote_sha=ZERO))
                self.assertEqual(check_push.ranges_for(refs, "origin"), [f"{floor}..{tip}"])
                check_push.FLOOR = "3" * 40  # not in this history: the whole history
                self.assertEqual(check_push.ranges_for(refs, "origin"), [tip])
        finally:
            check_push.FLOOR = old_floor
            os.chdir(old_cwd)

    def test_a_remote_sha_this_clone_lacks_falls_back_to_the_remote_next_merge_base(self) -> None:
        base = self.remote_next()
        self.write("a.txt", "a\n")
        tip = self.commit("second")
        r = self.check_push(self.push_line(remote_sha="2" * 40))
        self.assertEqual(r.stdout.split(), [f"{base}..{tip}"], r.stderr)


class RangeScans(Scratch):
    """H2: every blob of the pushed range, also those that skipped pre-commit or are gone at the tip."""

    def staged(self, spec: str) -> subprocess.CompletedProcess[str]:
        return self.script("check_staged.py", "--range", spec)

    def test_probe_b_a_ledger_and_a_secret_added_then_removed(self) -> None:
        base = self.remote_next()
        self.write("notes/main.beancount", '2020-01-01 open Assets:Bank:Checking INR\n')
        self.commit("B1: a ledger outside corpora/fixtures")
        token = j("gh", "p_", "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8")
        self.write("notes/creds.txt", f'token = "{token}"\n')
        self.commit("B2a: a secret")
        self.git("rm", "-q", "notes/creds.txt")
        self.commit("B2b: secret removed")
        spec = f"{base}..{self.head()}"
        r = self.staged(spec)
        self.assertEqual(r.returncode, 1)
        self.assertIn("notes/main.beancount", r.stderr)
        p = self.script("privacy_scan.py", "--range", spec, "--quiet")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("notes/creds.txt (blob", p.stderr)
        self.assertNotIn(token, p.stderr)  # redacted

    def test_two_versions_of_one_path_are_both_checked(self) -> None:
        base = self.remote_next()
        rows = "".join(f"2026-01-{d:02d},Coffee shop,-4.50,1234.56\n" for d in range(1, 8))
        self.write("notes.txt", rows)
        self.commit("statement")
        self.write("notes.txt", "fine now\n")
        self.commit("overwritten")
        self.assertEqual(self.staged(f"{base}..{self.head()}").returncode, 1)
        self.assertEqual(self.script("check_staged.py", "--paths", "notes.txt").returncode, 0)  # the tip is fine

    def test_a_rename_onto_a_refused_name_and_a_symlink_out(self) -> None:
        self.write("notes.txt", "2020-01-01 open Assets:Cash\n")
        base = self.commit("an innocent name")
        self.git("mv", "notes.txt", "main.beancount")
        self.commit("same blob, refused name")
        self.assertEqual(self.staged(f"{base}..{self.head()}").returncode, 1)
        base = self.head()
        os.symlink("/etc/hosts", self.clone / "link")
        self.commit("symlink out")
        self.assertEqual(self.staged(f"{base}..{self.head()}").returncode, 1)

    def test_a_merge_brings_its_branch_blobs_and_its_own_resolution(self) -> None:
        base = self.head()
        self.git("checkout", "-q", "-b", "side")
        self.write("side.beancount", "x\n")
        self.commit("side ledger")
        self.git("checkout", "-q", "next")
        self.write("other.txt", "o\n")
        self.commit("main line")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        r = self.staged(f"{base}..{self.head()}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("side.beancount", r.stderr)

    def test_a_merge_that_adds_a_file_only_in_its_resolution(self) -> None:
        base = self.head()
        self.git("checkout", "-q", "-b", "side")
        self.write("s.txt", "s\n")
        self.commit("side")
        self.git("checkout", "-q", "next")
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.write("evil.beancount", "x\n")  # an "evil merge": in no parent, only in the merge commit
        self.git("add", "evil.beancount")
        self.git("commit", "-q", "-m", "merge with an extra file")
        r = self.staged(f"{base}..{self.head()}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("evil.beancount", r.stderr)

    def test_the_secret_entropy_rule_reads_the_range(self) -> None:
        import base64
        import hashlib

        base = self.remote_next()
        value = base64.b64encode(hashlib.sha256(b"a range test value").digest()).decode()
        self.write("conf.py", f'x = "{value}"\n')  # no credential word: only detect-secrets' entropy rule sees it
        self.commit("entropy")
        self.write("later.md", "an innocent later file\n")
        self.commit("later")
        self.git("rm", "-q", "conf.py")
        self.commit("gone")
        p = self.script("privacy_scan.py", "--range", f"{base}..{self.head()}", "--quiet")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("conf.py (blob", p.stderr)
        self.assertIn("secret-entropy", p.stderr)

    def test_a_clean_range_passes_and_specs_are_shas_only(self) -> None:
        base = self.remote_next()
        self.write("docs.md", "hello\n")
        self.commit("docs")
        self.assertEqual(self.staged(f"{base}..{self.head()}").returncode, 0)
        self.assertEqual(self.script("privacy_scan.py", "--range", f"{base}..{self.head()}", "--quiet").returncode, 0)
        for bad in ("HEAD", "next", f"{base}...{self.head()}", f"{ZERO}..{self.head()}", "", "abc"):
            with self.subTest(bad=bad):
                self.assertEqual(self.staged(bad).returncode, 2)
                self.assertEqual(self.script("privacy_scan.py", "--range", bad, "--quiet").returncode, 2)

    def test_a_file_turned_into_a_symlink_out(self) -> None:  # S0031 verifier F9: diff status T
        base = self.head()
        (self.clone / "README.md").unlink()
        os.symlink("/etc/hosts", self.clone / "README.md")
        self.commit("typechange")
        self.assertIn("T", self.git("diff-tree", "-r", "--no-renames", base, self.head()).split())
        r = self.staged(f"{base}..{self.head()}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("symlink", r.stderr)

    def test_the_whole_history_spec(self) -> None:
        self.write("main.beancount", "x\n")
        self.commit("ledger")
        self.git("rm", "-q", "main.beancount")
        self.commit("gone")
        self.assertEqual(self.staged(self.head()).returncode, 1)


# S0141 (BL-0308): a push whose HEAD commit carries the trailer `Gate: mid-slice` runs only the checks that protect
# what leaves the machine; anything else runs the whole gate. The mark is read from one place only: the trailer
# block of the pushed HEAD commit's message.
MARK = "Gate: mid-slice"
TRAILERS = "Co-Authored-By: t <t@example.com>\nClaude-Session: https://example.com/s"


class PushModes(Scratch):
    """`check_push.py --mode`: prints `mid-slice` for exactly one shape, `full` for every other."""

    def commit_message(self, message: str, path: str = "a.txt") -> str:
        p = self.clone / path
        p.write_text(p.read_text() + "x\n" if p.exists() else "x\n")
        msg = self.clone.parent / "msg.txt"
        msg.write_bytes(message.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "--cleanup=verbatim", "-F", str(msg))
        return self.head()

    def mode(self, stdin: str | None = None, env: dict[str, str] | None = None) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--mode"], cwd=self.clone,
                           env={**self.env, **(env or {})}, input=self.push_line() if stdin is None else stdin,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_exact_trailer_is_mid_slice(self) -> None:
        for label, message in (
                ("alone", f"S9: work\n\nbody\n\n{MARK}\n"),
                ("among the trailers", f"S9: work\n\nbody\n\n{MARK}\n{TRAILERS}\n"),
                ("after the trailers", f"S9: work\n\n{TRAILERS}\n{MARK}\n"),
                ("no body", f"S9: work\n\n{MARK}\n"),
                ("no final newline", f"S9: work\n\n{TRAILERS}\n{MARK}")):
            with self.subTest(label):
                self.commit_message(message)
                self.assertEqual(self.mode(), "mid-slice\n")

    def test_no_mark_or_a_malformed_one_is_full(self) -> None:  # must-not-pass: the default is the whole gate
        for label, message in (
                ("no trailer", f"S9: work\n\nbody\n\n{TRAILERS}\n"),
                ("no message body", "S9: work\n"),
                ("another value", f"S9: work\n\n{TRAILERS}\nGate: full\n"),
                ("a near value", f"S9: work\n\n{TRAILERS}\nGate: midslice\n"),
                ("value case", f"S9: work\n\n{TRAILERS}\nGate: Mid-slice\n"),
                ("key case", f"S9: work\n\n{TRAILERS}\ngate: mid-slice\n"),
                ("no space", f"S9: work\n\n{TRAILERS}\nGate:mid-slice\n"),
                ("two spaces", f"S9: work\n\n{TRAILERS}\nGate:  mid-slice\n"),
                ("a trailing space", f"S9: work\n\n{TRAILERS}\nGate: mid-slice \n"),
                ("a carriage return", f"S9: work\n\n{TRAILERS}\r\nGate: mid-slice\r\n"),
                ("a space before the colon", f"S9: work\n\n{TRAILERS}\nGate : mid-slice\n"),
                ("an indented line", f"S9: work\n\n{TRAILERS}\n {MARK}\n"),
                ("two Gate lines", f"S9: work\n\n{MARK}\n{TRAILERS}\nGate: full\n"),
                ("the mark twice", f"S9: work\n\n{MARK}\n{MARK}\n"),
                ("a value after the mark", f"S9: work\n\n{TRAILERS}\n{MARK} lands\n"),
                ("only in the subject", f"{MARK}\n\nbody\n\n{TRAILERS}\n"),
                ("the subject alone", f"{MARK}\n"),
                ("in a body paragraph", f"S9: work\n\n{MARK}\n\nbody\n\n{TRAILERS}\n"),
                ("in a last paragraph with prose", f"S9: work\n\nbody\n\nsome prose here\n{MARK}\n{TRAILERS}\n"),
                ("in the body's last line", f"S9: work\n\nthe body ends\n{MARK}\n"),
                ("a lookalike dash", f"S9: work\n\n{TRAILERS}\nGate: mid\u2011slice\n"),
                # S0141 verifier V-1, V-2: a second Gate line in another case; a prose line holding ": "
                ("a lowercase second Gate line", f"S9: work\n\n{TRAILERS}\n{MARK}\ngate: full\n"),
                ("a prose line with a colon", f"S9: work\n\nthis lands the slice: S9\n{MARK}\n{TRAILERS}\n")):
            with self.subTest(label):
                self.commit_message(message)
                self.assertEqual(self.mode(), "full\n")

    def test_a_mark_on_an_earlier_commit_of_the_range_is_full(self) -> None:
        self.commit_message(f"S9: work\n\n{MARK}\n")
        self.commit_message(f"S9: lands\n\n{TRAILERS}\n")
        self.assertEqual(self.mode(), "full\n")

    def test_an_environment_variable_is_not_a_mark(self) -> None:
        self.commit_message(f"S9: lands\n\n{TRAILERS}\n")
        for name in ("Gate", "GATE", "FT_GATE", "FT_PUSH_GATE", "FT_GATE_MODE", "FINZYTRACK_GATE"):
            with self.subTest(name):
                self.assertEqual(self.mode(env={name: "mid-slice"}), "full\n")

    def test_a_tag_push_is_full_even_at_a_marked_head(self) -> None:
        tip = self.commit_message(f"S9: work\n\n{MARK}\n")
        self.git("tag", "-a", "-m", f"t\n\n{MARK}", "v9")
        tag = self.git("rev-parse", "v9").strip()
        self.assertEqual(self.mode(f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n"), "full\n")
        both = self.push_line() + f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n"
        self.assertEqual(self.mode(both), "full\n")
        self.git("tag", "v10")  # a lightweight tag at the marked commit
        self.assertEqual(self.mode(f"refs/heads/next {tip} refs/tags/v10 {ZERO}\n"), "full\n")

    def test_a_push_that_is_not_one_marked_head_is_full(self) -> None:
        older = self.commit_message(f"S9: work\n\n{MARK}\n")
        self.commit_message(f"S9: more\n\n{MARK}\n")
        for label, stdin in (
                ("a ref that is not HEAD", self.push_line(local_sha=older)),
                ("a deletion only", f"(delete) {ZERO} refs/heads/old {self.remote_next()}\n"),
                ("nothing pushed", ""),
                ("malformed input", "refs/heads/next HEAD refs/heads/next abc\n"),
                ("a good line and a malformed one", self.push_line() + "junk\n"),
                ("a sha that is not here", self.push_line(local_sha="1" * 40)),
                ("a marked push and a deletion", self.push_line() + f"(delete) {ZERO} refs/heads/old {older}\n")):
            with self.subTest(label):
                self.assertEqual(self.mode(stdin), "full\n")
        # the marked HEAD itself, pushed as one branch, is mid-slice
        self.assertEqual(self.mode(), "mid-slice\n")

    def test_a_message_that_is_not_utf8_is_full(self) -> None:  # S0141 mutant default-unreadable-message-mid
        parent = self.commit_message("S9: base\n")
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        raw = (f"tree {tree}\nparent {parent}\nauthor t <t@example.com> 1 +0000\ncommitter t <t@example.com> 1 +0000"
               f"\n\nS9: caf\xe9\n\n{MARK}\n").encode("latin-1")  # written as is: git commit would re-encode it
        sha = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"], cwd=self.clone, env=self.env,
                             input=raw, capture_output=True, check=True).stdout.decode().strip()
        self.git("reset", "-q", "--hard", sha)
        self.assertEqual(self.mode(), "full\n")

    def test_a_failure_inside_the_mode_step_is_full(self) -> None:  # S0141 mutant default-exception-mid
        self.commit_message(f"S9: work\n\n{MARK}\n")
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--mode"], cwd=self.clone, env=self.env,
                           input=self.push_line().encode() + b"\xff\n", capture_output=True)
        self.assertEqual((r.returncode, r.stdout), (0, b"full\n"), r.stderr)
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        with unittest.mock.patch.object(check_push, "push_mode", side_effect=RuntimeError("x")), \
                unittest.mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                unittest.mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(check_push.print_mode("anything"), 0)
        self.assertEqual(out.getvalue(), "full\n")

    def test_outside_a_repository_it_is_full(self) -> None:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--mode"], cwd=self.clone.parent,
                           env=self.env, input=f"refs/heads/next {'1' * 40} refs/heads/next {ZERO}\n",
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "full\n"), r.stderr)


# S0172 (BL-0317; owner, 2026-11-28, IMP-0081): a full push whose changes since the last commit that passed a full or
# docs gate in this clone touch only document paths runs the doc checks and not the package checks. The comparison's
# base is the clone's green record (`<git-path finzytrack>/green-push`), never the remote's tip: a mid-slice push puts
# code there that only the light gate checked.
GREEN = "green-push"


class DocsMode(Scratch):
    """`check_push.py --mode` prints `docs` only for document changes since a recorded green commit."""

    def setUp(self) -> None:
        super().setUp()
        self.write("backend/src/app.py", "x = 1\n")
        self.write("design/specs/area.md", "# area\n")
        self.green = self.commit("S9: lands")
        self.git("push", "-q", "origin", "next")
        self.record(self.green)

    def state(self) -> Path:
        return self.clone / ".git" / "finzytrack"

    def record(self, sha: str) -> None:
        self.state().mkdir(parents=True, exist_ok=True)
        (self.state() / GREEN).write_text(sha + "\n")

    def mode(self, stdin: str | None = None) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--mode"], cwd=self.clone, env=self.env,
                           input=self.push_line() if stdin is None else stdin, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def change(self, *paths: str, message: str = f"S9: notes\n\n{TRAILERS}\n") -> str:
        for path in paths:
            p = self.clone / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text((p.read_text() if p.exists() else "") + "more\n")
        msg = self.clone.parent / "msg.txt"
        msg.write_text(message)
        self.git("add", "-A")
        self.git("commit", "-q", "--cleanup=verbatim", "-F", str(msg))
        return self.head()

    def test_document_changes_since_the_green_commit_are_docs(self) -> None:
        for label, paths in (("a spec", ("design/specs/area.md",)),
                             ("a new journal and a decision", ("design/journal/S9.md", "design/decisions/ADR-9.md")),
                             ("the capability map's source", ("design/capabilities.toml",)),
                             ("the intent table (read only by checks the docs mode runs)",
                              ("design/specs/write-path/intent-table.toml",)),
                             ("the closed list of root documents", ("README.md", "CLAUDE.md", "SECURITY.md"))):
            with self.subTest(label):
                self.change(*paths)
                self.assertEqual(self.mode(), "docs\n")

    def test_several_pushes_of_documents_stay_docs_against_the_record(self) -> None:
        self.change("design/specs/area.md")
        self.git("push", "-q", "origin", "next")
        self.change("design/journal/S9.md")
        self.assertEqual(self.mode(), "docs\n")

    def test_nothing_changed_since_the_record_is_docs(self) -> None:
        self.assertEqual(self.mode(), "docs\n")

    def test_a_code_or_package_read_path_is_full(self) -> None:  # must-not-pass: the package suites read these
        for label, paths in (("code", ("backend/src/app.py",)),
                             ("a document and code", ("design/specs/area.md", "engine/src/x.py")),
                             ("the backlog (backend test_tla_mapping.py)", ("design/backlog.md",)),
                             ("the invariants (the run proof after the package suites)", ("design/INVARIANTS.md",)),
                             ("the engine-jobs spec (backend tests)", ("design/specs/engine-jobs.md",)),
                             ("its generated texts (backend tests)", ("design/generated/engine-job-texts.md",)),
                             ("the mirror surface (engine test_surface.py)", ("design/specs/mirror/surface.toml",)),
                             ("a folder the demo test says must not exist", ("design/demo/x.md",)),
                             ("Markdown under frontend (prettier)", ("frontend/CLAUDE.md",)),
                             # S0172 round 1 (F1): engine tests walk every file of the corpus case folders
                             ("Markdown in a corpus case folder",
                              ("corpora/ledgers/parity/documents/docs/Assets/Bank/Checking/2024-02-01.notes.md",)),
                             ("Markdown beside the formal models", ("formal/tla/engine-jobs/MAPPING.md",)),
                             ("Markdown in a package", ("engine/CLAUDE.md",)),
                             ("Markdown for the agents", (".claude/agents/x.md",)),
                             ("a root document not on the list", ("NOTES.md",)),
                             ("a hook", (".githooks/notes.md.sh",)),
                             ("a lock file", ("engine/uv.lock",)),
                             ("a workflow", (".github/workflows/ci.yml",))):
            with self.subTest(label):
                self.git("reset", "-q", "--hard", self.green)
                self.change(*paths)
                self.assertEqual(self.mode(), "full\n")

    def test_a_case_variant_of_a_package_read_is_full(self) -> None:  # one file to a case-insensitive disk
        self.change("Design/Backlog.md")
        self.assertEqual(self.mode(), "full\n")
        self.git("reset", "-q", "--hard", self.green)
        self.change("FRONTEND/notes.md")
        self.assertEqual(self.mode(), "full\n")

    def test_code_pushed_mid_slice_after_the_record_is_full(self) -> None:  # must-not-pass: the landing push
        self.change("backend/src/app.py", message=f"S9: hand-off\n\n{MARK}\n")
        self.git("push", "-q", "origin", "next")
        self.change("design/journal/S9.md", message=f"S9: lands\n\n{TRAILERS}\n")
        self.assertEqual(self.mode(), "full\n")

    def test_a_deleted_or_renamed_code_file_is_full(self) -> None:
        self.git("mv", "backend/src/app.py", "design/app.md")
        self.git("commit", "-q", "-m", "S9: move")
        self.assertEqual(self.mode(), "full\n")

    def test_a_symlink_or_mode_change_to_a_link_is_full(self) -> None:
        (self.clone / "design" / "link.md").symlink_to("../backend/src/app.py")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "S9: link")
        self.assertEqual(self.mode(), "full\n")

    def test_an_executable_document_is_docs(self) -> None:  # a regular file still; the mode bit runs nothing
        (self.clone / "design" / "specs" / "area.md").chmod(0o755)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "S9: mode")
        self.assertEqual(self.mode(), "docs\n")

    def test_without_a_usable_record_it_is_full(self) -> None:  # must-not-pass: fails closed
        self.change("design/specs/area.md")
        for label, content in (("no record", None), ("empty", ""), ("not a sha", "HEAD\n"),
                               ("a short sha", self.green[:12] + "\n"), ("two lines", f"{self.green}\n{self.green}\n"),
                               ("a sha that is not here", "1" * 40 + "\n")):
            with self.subTest(label):
                (self.state() / GREEN).unlink(missing_ok=True)
                if content is not None:
                    (self.state() / GREEN).write_text(content)
                self.assertEqual(self.mode(), "full\n")

    def test_a_record_that_is_not_an_ancestor_is_full(self) -> None:
        self.git("checkout", "-q", "-b", "side", self.green)
        side = self.change("backend/src/app.py")
        self.git("checkout", "-q", "next")
        self.change("design/specs/area.md")
        self.record(side)
        self.assertEqual(self.mode(), "full\n")
        # S0172 mutant no-ancestor-check: a side commit that differs from HEAD only in documents is still not below it
        self.git("checkout", "-q", "-b", "side2", self.green)
        side2 = self.change("design/journal/S8.md")
        self.git("checkout", "-q", "next")
        self.record(side2)
        self.assertEqual(self.mode(), "full\n")

    def test_a_tag_push_or_a_deletion_is_full(self) -> None:
        self.change("design/specs/area.md")
        self.git("tag", "-a", "-m", "t", "v9")
        tag = self.git("rev-parse", "v9").strip()
        self.assertEqual(self.mode(self.push_line() + f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n"), "full\n")
        self.assertEqual(self.mode(self.push_line() + f"(delete) {ZERO} refs/heads/old {self.green}\n"), "full\n")

    def test_the_mid_slice_mark_still_wins(self) -> None:  # the lighter gate, as before
        self.change("design/specs/area.md", message=f"S9: notes\n\n{MARK}\n")
        self.assertEqual(self.mode(), "mid-slice\n")


ALL_PARTS = "engine backend frontend shell\n"


class PartsSelection(DocsMode):
    """S1080 (BL-1183, IMP-0152): `check_push.py --parts` names the parts whose suites a full push runs: those that
    read a path changed since this clone's green record, and the parts above them (screen <- contract <- server <-
    engine: frontend builds on backend and engine, backend on engine; shell on nothing). Anything unclear names every
    part. The oracle is IMP-0152's chain and the reviewed table of who reads what, not the code."""

    def parts(self, stdin: str | None = None) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--parts"], cwd=self.clone, env=self.env,
                           input=self.push_line() if stdin is None else stdin, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_each_change_selects_its_part_and_the_parts_above_it(self) -> None:
        for label, paths, want in (
                ("a screen file", ("frontend/src/App.vue",), "frontend"),
                ("a frontend test", ("frontend/tests/unit/x.test.ts",), "frontend"),
                ("a server file", ("backend/src/app/x.py",), "backend frontend"),
                ("a server lock file", ("backend/uv.lock",), "backend frontend"),
                ("an engine file", ("engine/src/ledger_engine/x.py",), "engine backend frontend"),
                ("the engine's lock file (the backend's tests start it)", ("engine/uv.lock",),
                 "engine backend frontend"),
                ("the shell", ("shell/src-tauri/src/main.rs",), "shell"),
                ("the shell and the screen", ("shell/src-tauri/src/main.rs", "frontend/src/App.vue"),
                 "frontend shell"),
                ("a contract (read by the three suites)", ("contracts/openapi.json",), "engine backend frontend"),
                ("a corpus file", ("corpora/vectors/x.json",), "engine backend frontend"),
                ("a formal model's trace", ("formal/tla/x/MAPPING.md",), "engine backend frontend"),
                ("a design file a package test reads", ("design/backlog.md",), "engine backend frontend"),
                ("the frontend's answer fixtures (the backend's tests compare them)",
                 ("frontend/tests/unit/fixtures/boot-answers.json",), "backend frontend"),
                ("the backend file an engine test reads",
                 ("backend/src/app/platform/observability/redaction.py",), "engine backend frontend"),
                ("the oracle's copies module (the engine's pyright reads it)", ("scripts/oracle/copies.py",),
                 "engine backend frontend shell"),
                ("a gate script", ("scripts/heavy_gate.py",), "engine backend frontend shell"),
                ("a git hook", (".githooks/pre-push",), "engine backend frontend shell"),
                ("a root file", (".gitignore",), "engine backend frontend shell"),
                ("a folder the table does not know", ("newfolder/x.py",), "engine backend frontend shell"),
                ("a case variant of the engine", ("ENGINE/x.py",), "engine backend frontend"),
                ("a document and the screen", ("design/specs/area.md", "frontend/src/App.vue"), "frontend"),
                ("only documents", ("design/specs/area.md", "README.md"), "none"),
                ("the agents' files", (".claude/agents/x.md",), "none"),
                ("a workflow (CI and the meta-tests read it)", (".github/workflows/ci.yml",), "none"),
                ("a meta-test", ("scripts/tests/test_x.py",), "none"),
                ("an oracle test", ("scripts/oracle/tests/test_x.py",), "none")):
            with self.subTest(label):
                self.git("reset", "-q", "--hard", self.green)
                self.change(*paths)
                self.assertEqual(self.parts(), want + "\n")

    def test_several_commits_since_the_record_add_up(self) -> None:
        self.change("frontend/src/App.vue")
        self.git("push", "-q", "origin", "next")
        self.change("backend/src/app.py")
        self.assertEqual(self.parts(), "backend frontend\n")

    def test_a_rename_across_parts_reaches_both(self) -> None:  # @regression-guard (S1080 fix round 1, V1-6)
        (self.clone / "frontend" / "src").mkdir(parents=True, exist_ok=True)
        self.git("mv", "backend/src/app.py", "frontend/src/app.py")
        self.git("commit", "-q", "-m", "S9: move")
        self.assertEqual(self.parts(), "backend frontend\n")
        self.git("reset", "-q", "--hard", self.green)
        (self.clone / "shell").mkdir(exist_ok=True)
        self.git("mv", "backend/src/app.py", "shell/app.py")
        self.git("commit", "-q", "-m", "S9: move")
        self.assertEqual(self.parts(), "backend frontend shell\n")

    def test_a_deleted_file_reaches_its_part(self) -> None:
        self.git("rm", "-q", "backend/src/app.py")
        self.git("commit", "-q", "-m", "S9: remove")
        self.assertEqual(self.parts(), "backend frontend\n")

    def test_every_unclear_case_selects_every_part(self) -> None:  # must-not-pass: fails closed
        self.change("frontend/src/App.vue")
        for label, content in (("no record", None), ("empty", ""), ("not a sha", "HEAD\n"),
                               ("a sha that is not here", "1" * 40 + "\n")):
            with self.subTest(label):
                (self.state() / GREEN).unlink(missing_ok=True)
                if content is not None:
                    (self.state() / GREEN).write_text(content)
                self.assertEqual(self.parts(), ALL_PARTS)
        self.record(self.green)
        with self.subTest("a tag push"):
            self.git("tag", "-a", "-m", "t", "v9")
            tag = self.git("rev-parse", "v9").strip()
            self.assertEqual(self.parts(self.push_line() + f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n"), ALL_PARTS)
        with self.subTest("a deletion"):
            self.assertEqual(self.parts(self.push_line() + f"(delete) {ZERO} refs/heads/old {self.green}\n"),
                             ALL_PARTS)
        with self.subTest("a ref that is not HEAD"):
            self.assertEqual(self.parts(self.push_line(local_sha=self.green)), ALL_PARTS)
        with self.subTest("input that is not a push"):
            self.assertEqual(self.parts("garbage\n"), ALL_PARTS)
        with self.subTest("a link"):
            (self.clone / "frontend" / "link.ts").symlink_to("../backend/src/app.py")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "S9: link")
            self.assertEqual(self.parts(), ALL_PARTS)

    def test_a_record_not_below_head_selects_every_part(self) -> None:
        self.git("checkout", "-q", "-b", "side", self.green)
        side = self.change("design/journal/S8.md")
        self.git("checkout", "-q", "next")
        self.change("frontend/src/App.vue")
        self.record(side)
        self.assertEqual(self.parts(), ALL_PARTS)

    def test_a_failure_inside_the_step_selects_every_part(self) -> None:  # must-not-pass
        self.change("frontend/src/App.vue")
        import check_push

        with unittest.mock.patch.object(check_push, "push_parts", side_effect=RuntimeError("x")), \
                unittest.mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                unittest.mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(check_push.print_parts(self.push_line()), 0)
        self.assertEqual(out.getvalue(), ALL_PARTS)


class GreenRecord(Scratch):
    """`check_push.py --still HEAD --record MODE`: the record is written only after a clean, complete, green run."""

    def setUp(self) -> None:
        super().setUp()
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        self.cp = check_push
        self.write("a.txt", "a\n")
        self.tip = self.commit("S9: lands")
        self.state = self.clone / ".git" / "finzytrack"
        self.state.mkdir(parents=True, exist_ok=True)

    def log(self, checks: list[tuple[str, str]], run: str = "r1") -> None:
        import json
        import time

        (self.state / "last-run-pre-push.json").write_text(json.dumps(
            {"run": run, "at": time.time(), "checks": [{"label": label, "status": status, "seconds": 1.0,
                                                         "usual": None, "size_dependent": False}
                                                        for label, status in checks]}))

    def still(self, *extra: str, run: str = "r1") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--still", self.tip, *extra],
                              cwd=self.clone, env={**self.env, "FT_GATE_RUN": run}, capture_output=True, text=True)

    def recorded(self) -> str | None:
        p = self.state / GREEN
        return p.read_text() if p.exists() else None

    def green_run(self, mode: str) -> list[tuple[str, str]]:
        return [(label, "passed") for label in ("staged-file guard (pushed commits a..b)", *self.cp.RECORD_NEEDS[mode],
                                                "check times")]

    def test_a_complete_green_run_records_head(self) -> None:
        for mode in ("full", "docs"):
            with self.subTest(mode):
                (self.state / GREEN).unlink(missing_ok=True)
                self.log(self.green_run(mode))
                r = self.still("--record", mode)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.recorded(), self.tip + "\n")

    def test_no_record_unless_everything_holds(self) -> None:  # must-not-pass
        full = self.green_run("full")
        failed = [(label, "failed" if label == "engine tests" else status) for label, status in full]
        hung = [(label, "hung" if label == "backend tests" else status) for label, status in full]
        cases = {
            "a failed check": (failed, ("--record", "full"), "r1"),
            "a hung check": (hung, ("--record", "full"), "r1"),
            "a required check missing": ([c for c in full if c[0] != "frontend unit tests"], ("--record", "full"),
                                         "r1"),
            "a docs run recorded as full": (self.green_run("docs"), ("--record", "full"), "r1"),
            "the log of another run": (full, ("--record", "full"), "r2"),
            "an empty log": ([], ("--record", "full"), "r1"),
            "the mid-slice mode": (full, ("--record", "mid-slice"), "r1"),
            "a near mode": (full, ("--record", " full"), "r1"),
            "no mode": (full, (), "r1"),
        }
        for label, (checks, extra, run) in cases.items():
            with self.subTest(label):
                (self.state / GREEN).unlink(missing_ok=True)
                self.log(checks, run="r1")
                r = self.still(*extra, run=run)
                self.assertEqual(r.returncode, 0, r.stderr)  # the tree check itself passed
                self.assertIsNone(self.recorded())

    def test_a_tree_that_changed_is_refused_and_not_recorded(self) -> None:  # must-not-pass
        self.log(self.green_run("full"))
        self.write("a.txt", "changed\n")
        r = self.still("--record", "full")
        self.assertEqual(r.returncode, 1)
        self.assertIsNone(self.recorded())

    def test_head_that_moved_is_refused_and_not_recorded(self) -> None:
        self.log(self.green_run("full"))
        self.write("b.txt", "b\n")
        self.commit("S9: more")
        r = self.still("--record", "full")
        self.assertEqual(r.returncode, 1)
        self.assertIsNone(self.recorded())

    def test_an_old_record_is_replaced_only_by_a_green_run(self) -> None:
        (self.state / GREEN).write_text("1" * 40 + "\n")
        self.log([(label, "failed" if label == "engine tests" else s) for label, s in self.green_run("full")])
        self.still("--record", "full")
        self.assertEqual(self.recorded(), "1" * 40 + "\n")


    def test_a_run_of_the_selected_parts_records_head(self) -> None:  # S1080 (BL-1183)
        """With a green record below HEAD, the full mode's record needs the checks that always run and those of the
        parts the changes since that record select; the step reads the selection itself, never the hook's word."""
        base = self.tip
        (self.state / GREEN).write_text(base + "\n")
        self.write("frontend/src/App.vue", "x\n")
        self.tip = self.commit("S9: screen")
        always = [label for label in self.cp.RECORD_NEEDS["full"]
                  if not any(label in checks for checks in self.cp.PART_CHECKS.values())]
        frontend = list(self.cp.PART_CHECKS["frontend"])
        self.log([(label, "passed") for label in always + frontend])
        self.assertEqual(self.still("--record", "full").returncode, 0)
        self.assertEqual(self.recorded(), self.tip + "\n")
        for label, checks in (("the frontend's tests missing", always + frontend[:-1]),
                              ("only the always-run checks", always)):
            with self.subTest(label):  # must-not-pass
                (self.state / GREEN).write_text(base + "\n")
                self.log([(c, "passed") for c in checks])
                self.still("--record", "full")
                self.assertEqual(self.recorded(), base + "\n")
        with self.subTest("a server change needs the backend's checks too"):  # must-not-pass
            self.write("backend/src/app.py", "x\n")
            self.tip = self.commit("S9: server")
            (self.state / GREEN).write_text(base + "\n")
            self.log([(label, "passed") for label in always + frontend])
            self.still("--record", "full")
            self.assertEqual(self.recorded(), base + "\n")
        (self.state / GREEN).write_text(base + "\n")  # more than the selection ran (the engine's too): it records
        self.log([(label, "passed") for label in always + frontend + list(self.cp.PART_CHECKS["backend"])
                  + list(self.cp.PART_CHECKS["engine"])])
        self.assertEqual(self.still("--record", "full").returncode, 0)
        self.assertEqual(self.recorded(), self.tip + "\n")

SCANNED = "scanned-tree"
WHOLE_TREE = ["staged-file guard (all tracked files)", "privacy scan (all tracked files)"]


class ScannerKeyed(Scratch):
    """A scratch clone with the scanners' files committed and the owner's denylist in the scratch folder."""

    def setUp(self) -> None:
        super().setUp()
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        self.cp = check_push
        for path in check_push.SCANNER_FILES:
            self.write(path, f"{path}\n")
        self.denylist = Path(self.tmp.name) / "denylist.txt"
        self.denylist.write_text("# none\n")
        self.env["FT_PRIVACY_DENYLIST"] = str(self.denylist)
        self.base = self.commit("S9: lands")
        self.state = self.clone / ".git" / "finzytrack"
        self.state.mkdir(parents=True, exist_ok=True)

    def key(self) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--scan-key"], cwd=self.clone,
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"^[0-9a-f]{64}\n$")
        return r.stdout.strip()

    def record(self, sha: str, key: str) -> None:
        (self.state / SCANNED).write_text(f"{sha} {key}\n")

    def whole_tree(self, mode: str, key: str) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--whole-tree", mode, key],
                           cwd=self.clone, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout


class WholeTreePass(ScannerKeyed):
    """`check_push.py --whole-tree MODE KEY` (BL-1023; owner, 2026-12-18, OQ-6 B (1)): `skip` only in the mid-slice
    and docs modes, with this clone's record of a passing whole-tree pass at HEAD or below and the same scanner key;
    `run` for everything else."""

    def test_a_light_mode_with_a_matching_record_skips(self) -> None:
        key = self.key()
        self.record(self.base, key)
        self.write("work.txt", "more\n")
        self.commit("S9: work")
        for mode in ("mid-slice", "docs"):
            with self.subTest(mode):
                self.assertEqual(self.whole_tree(mode, key), "skip\n")
        self.record(self.head(), key)  # the record at HEAD itself
        self.assertEqual(self.whole_tree("mid-slice", key), "skip\n")

    def test_the_full_mode_always_runs(self) -> None:  # must-not-pass
        key = self.key()
        self.record(self.base, key)
        self.assertEqual(self.whole_tree("full", key), "run\n")

    def test_anything_unclear_runs(self) -> None:  # must-not-pass: fails closed
        key = self.key()
        self.git("checkout", "-q", "-b", "other")
        self.write("other.txt", "o\n")
        elsewhere = self.commit("S9: elsewhere")
        self.git("checkout", "-q", "next")
        cases = {
            "no record": None,
            "a record of another key": f"{self.base} {'0' * 64}\n",
            "a record not below HEAD": f"{elsewhere} {key}\n",
            "a record naming no commit here": f"{'1' * 40} {key}\n",
            "a record without its newline": f"{self.base} {key}",
            "a record with a short key": f"{self.base} {key[:63]}\n",
            "a record with two lines": f"{self.base} {key}\n{self.base} {key}\n",
            "a record in upper case": f"{self.base} {key.upper()}\n",
            "an empty record": "",
        }
        for label, text in cases.items():
            with self.subTest(label):
                (self.state / SCANNED).unlink(missing_ok=True)
                if text is not None:
                    (self.state / SCANNED).write_text(text)
                self.assertEqual(self.whole_tree("mid-slice", key), "run\n")
        self.record(self.base, key)
        for label, mode, given in (("a near mode", "mid-slice ", key), ("an unknown mode", "light", key),
                                   ("an empty mode", "", key), ("the hook's fallback key", "mid-slice", "none"),
                                   ("another key given", "mid-slice", "f" * 64), ("a key in upper case", "docs",
                                                                                   key.upper())):
            with self.subTest(label):
                self.assertEqual(self.whole_tree(mode, given), "run\n")
        r = subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--whole-tree", "mid-slice"],
                           cwd=self.clone, env=self.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "run\n"))  # a missing argument: the pass runs

    def test_a_failing_decision_runs(self) -> None:  # must-not-pass: an error inside the decision runs the pass
        import contextlib
        import io

        key = self.key()
        self.record(self.base, key)
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(self.cp, "whole_tree", side_effect=RuntimeError("x")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(self.cp.print_whole_tree(["mid-slice", key]), 0)
        self.assertEqual(out.getvalue(), "run\n")
        self.assertIn("could not be read", err.getvalue())

    def test_each_scanner_and_list_changes_the_key(self) -> None:  # must-not-pass: a change runs the pass
        seen = {self.key()}
        for path in self.cp.SCANNER_FILES:
            with self.subTest(path):
                self.write(path, f"{path} changed\n")
                self.commit(f"S9: {path}")
                seen.add(self.key())
                self.assertEqual(len(seen), 1 + self.cp.SCANNER_FILES.index(path) + 1)
        other = Path(self.tmp.name) / "other.txt"
        other.write_text("ACME\n")
        for label, change in (("the denylist changed", lambda: self.denylist.write_text("# none\nACME\n")),
                              ("the denylist removed", self.denylist.unlink),
                              ("the variable names another file", lambda: self.env.update(
                                  FT_PRIVACY_DENYLIST=str(other)))):
            with self.subTest(label):
                before = self.key()
                change()
                self.assertNotEqual(self.key(), before)

    def test_the_default_denylist_path_is_read(self) -> None:  # the scanner's own path when the variable is unset
        home = Path(self.tmp.name) / "home"
        (home / ".config/finzytrack").mkdir(parents=True)
        self.env.pop("FT_PRIVACY_DENYLIST")
        self.env["HOME"] = str(home)
        before = self.key()
        (home / ".config/finzytrack/privacy-denylist.txt").write_text("ACME\n")
        self.assertNotEqual(self.key(), before)

    def test_another_python_version_changes_the_key(self) -> None:  # must-not-pass (S1044 verifier V3)
        import platform

        cwd = os.getcwd()
        os.chdir(self.clone)
        try:
            with unittest.mock.patch.dict(os.environ, {"FT_PRIVACY_DENYLIST": str(self.denylist)}):
                before = self.cp.scanner_key()
                with unittest.mock.patch.object(platform, "python_version", return_value="3.99.0"):
                    after = self.cp.scanner_key()
                self.assertEqual(self.cp.scanner_key(), before)
        finally:
            os.chdir(cwd)
        self.assertEqual(before, self.key())
        self.assertNotEqual(after, before)

    def test_the_key_reads_the_denylist_the_scan_reads(self) -> None:
        import privacy_scan

        home = Path(self.tmp.name) / "home"
        for env in ({"FT_PRIVACY_DENYLIST": str(self.denylist), "HOME": str(home)}, {"HOME": str(home)},
                    {"FT_PRIVACY_DENYLIST": "", "HOME": str(home)}):
            with self.subTest(env), unittest.mock.patch.dict(os.environ, env, clear=False):
                if "FT_PRIVACY_DENYLIST" not in env:
                    os.environ.pop("FT_PRIVACY_DENYLIST", None)
                self.assertEqual(Path(self.cp.denylist_path()), privacy_scan.denylist_path())

    def test_a_missing_scanner_file_is_a_distinct_key(self) -> None:
        before = self.key()
        self.git("rm", "-q", "corpora/MANIFEST.tsv")
        self.git("commit", "-q", "-m", "S9: gone")
        self.assertNotEqual(self.key(), before)

    def test_documents_and_code_elsewhere_keep_the_key(self) -> None:  # the narrowing itself
        before = self.key()
        for path in ("design/notes.md", "backend/src/app.py", "scripts/tests/test_privacy_scan.py", "corpora/x.csv"):
            self.write(path, "x\n")
        self.commit("S9: elsewhere")
        self.assertEqual(self.key(), before)

    def test_the_scanner_files_are_the_scanners_and_their_lists(self) -> None:  # the population, by behaviour
        """Every repository file the two whole-tree checks read besides the tree itself: the scanners, every module
        they import from scripts/, the detect-secrets environment's definition, and the MANIFEST; the denylist is
        read from outside the repository and keyed separately."""
        imported = set()
        for scanner in ("privacy_scan.py", "check_staged.py"):
            text = (SCRIPTS / scanner).read_text()
            imported |= {f"scripts/{m}.py" for m in re.findall(r"^import (\w+)$", text, re.M)
                         if (SCRIPTS / f"{m}.py").exists()}
            imported |= {f"scripts/{m}.py" for m in re.findall(r"^from (\w+) import", text, re.M)
                         if (SCRIPTS / f"{m}.py").exists()}
        expected = {"scripts/privacy_scan.py", "scripts/check_staged.py", *imported,
                    "scripts/secrets-scan/proven_scan.py", "scripts/secrets-scan/pyproject.toml",
                    "scripts/secrets-scan/uv.lock", "corpora/MANIFEST.tsv"}
        self.assertEqual(set(self.cp.SCANNER_FILES), expected)
        self.assertEqual(sorted(p.name for p in (SCRIPTS / "secrets-scan").iterdir() if p.is_file()
                                and not p.name.startswith(".")), ["proven_scan.py", "pyproject.toml", "uv.lock"])


class ScannedRecord(ScannerKeyed):
    """`check_push.py --still HEAD --scan-key KEY`: the record of a passing whole-tree pass is written only when this
    run's log holds both whole-tree checks, passed, and the tree did not change."""

    def log(self, checks: list[tuple[str, str]], run: str = "r1") -> None:
        import json
        import time

        (self.state / "last-run-pre-push.json").write_text(json.dumps(
            {"run": run, "at": time.time(), "checks": [{"label": label, "status": status, "seconds": 1.0,
                                                         "usual": None, "size_dependent": False}
                                                        for label, status in checks]}))

    def still(self, *extra: str, run: str = "r1") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPTS / "check_push.py"), "--still", self.base, *extra],
                              cwd=self.clone, env={**self.env, "FT_GATE_RUN": run}, capture_output=True, text=True)

    def recorded(self) -> str | None:
        p = self.state / SCANNED
        return p.read_text() if p.exists() else None

    def test_both_whole_tree_checks_passed_records_head_and_key(self) -> None:
        key = self.key()
        for extra in ((), ("--record", "mid-slice"), ("--record", "full")):
            with self.subTest(extra):
                (self.state / SCANNED).unlink(missing_ok=True)
                self.log([("invariants", "failed"), *((label, "passed") for label in WHOLE_TREE)])
                r = self.still(*extra, "--scan-key", key)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.recorded(), f"{self.base} {key}\n")

    def test_no_record_unless_both_passed_in_this_run(self) -> None:  # must-not-pass
        key = self.key()
        passed = [(label, "passed") for label in WHOLE_TREE]
        cases = {
            "the privacy scan failed": ([(WHOLE_TREE[0], "passed"), (WHOLE_TREE[1], "failed")], key, "r1"),
            "the staged-file guard hung": ([(WHOLE_TREE[0], "hung"), (WHOLE_TREE[1], "passed")], key, "r1"),
            "the privacy scan did not run": ([(WHOLE_TREE[0], "passed")], key, "r1"),
            "neither ran": ([("invariants", "passed")], key, "r1"),
            "the scan passed, then failed again": ([*passed, (WHOLE_TREE[1], "failed")], key, "r1"),
            "the log of another run": (passed, key, "r2"),
            "the hook's fallback key": (passed, "none", "r1"),
            "a malformed key": (passed, key[:63], "r1"),
        }
        for label, (checks, given, run) in cases.items():
            with self.subTest(label):
                (self.state / SCANNED).write_text("old\n")
                self.log(checks, run="r1")
                r = self.still("--scan-key", given, run=run)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.recorded(), "old\n")

    def test_a_tree_or_head_that_changed_writes_no_record(self) -> None:  # must-not-pass
        key = self.key()
        self.log([(label, "passed") for label in WHOLE_TREE])
        self.write("README.md", "changed\n")
        self.assertEqual(self.still("--scan-key", key).returncode, 1)
        self.assertIsNone(self.recorded())
        self.commit("S9: moved")
        self.assertEqual(self.still("--scan-key", key).returncode, 1)
        self.assertIsNone(self.recorded())

    def test_a_misspelt_option_is_refused(self) -> None:
        self.assertEqual(self.still("--scan-keys", self.key()).returncode, 1)


_SEGMENT = re.compile(r"(?:^|[/\\])design(?=[/\\]|$)")  # `design` as a whole path segment
# read on the code's tokens joined without spaces (`REPO.rglob(`, `parents[3].rglob(`, `os.walk(`)
_PY_WALK = re.compile(r"(?:REPO|ROOT|REPO_ROOT|repo_root|parents\[\d+\])\)?\.(?:rglob|glob|iterdir|walk)\(|os\.walk\(")
_JS_STRING = re.compile(r"""(["'`])((?:\\.|(?!\1).)*)\1""")
_JS_WALK = re.compile(r"\breaddirSync\(|\bglobSync\(|\bwalk\(|\bls-files\b")


def python_names_design(text: str) -> set[str]:
    """How Python code can reach the design folder, as far as this scan sees: a string (an f-string's literal parts
    included) holding `design` as a path segment (`"design"` in a `/` join, `"../../design"`, `f"{REPO}/design/x"`), a
    string holding `ls-files`, a name REPO, ROOT, REPO_ROOT, repo_root or `parents[n]` followed by `.rglob(`,
    `.glob(`, `.iterdir(` or `.walk(`, and `os.walk(`. Comments and bare string statements (docstrings) are skipped.
    Stated limit (S0172 round 2): a walk from a root bound under another name, a case variant of design, and non-code files are not seen; a reviewer adding a folder walk in package code checks it by hand."""
    hits: set[str] = set()
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return {"unparsable"}
    statement_start = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.ENCODING)
    prev, code = tokenize.NEWLINE, []
    for tok in tokens:
        if tok.type == tokenize.STRING:
            body = re.sub(r"^[rbuRBUfF]*", "", tok.string).strip("\"'")
            if prev not in statement_start and _SEGMENT.search(body):
                hits.add("design segment")
            if prev not in statement_start and "ls-files" in body:
                hits.add("walk")
        elif tok.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
            if _SEGMENT.search(tok.string):
                hits.add("design segment")
        elif tok.type != tokenize.COMMENT:
            code.append(tok.string)
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            prev = tok.type
    if _PY_WALK.search("".join(code)):
        hits.add("walk")
    return hits


def script_names_design(text: str) -> set[str]:
    """The same for TypeScript, JavaScript, Vue and Rust, as far as this scan sees: a quoted string holding `design` as
    a path segment (or after a `${...}/`), a string holding `?raw`, and the calls `readdirSync(`, `globSync(`, `walk(`
    and `ls-files`. Lines that start a comment are skipped. Stated limit (S0172 round 2): a walk from a root bound under another name, a case variant of design, and non-code files are not seen; a reviewer adding a folder walk in package code checks it by hand."""
    hits: set[str] = set()
    for line in text.split("\n"):
        if line.lstrip().startswith(("//", "*", "/*")):
            continue
        for m in _JS_STRING.finditer(line):
            if _SEGMENT.search(m.group(2)) or re.search(r"\}/design(?=[/\\]|$)", m.group(2)):
                hits.add("design segment")
            if "?raw" in m.group(2):
                hits.add("?raw")
        if _JS_WALK.search(line):
            hits.add("walk")
    return hits


class DocsSelectionInventory(unittest.TestCase):
    """The docs mode's selection, by which checks read which paths (the S0172 journal): package code (backend, engine,
    frontend, shell; tests included) that can reach the design folder is in the reviewed lists below, with the paths
    it reads; each path it reads is one `check_push.doc_path` refuses (S0172 round 1, F2). Stated limit: a path built
    from parts that never spell `design` as a segment (`"des" + "ign"`, a variable from the environment), or reached
    through a script the test runs, is not seen (the scripts under `scripts/` that package tests run read only
    Python: `check_engine_boundary.py`, `check_money_dates.py`). Markdown outside design/ needs no scan: only the
    closed list `check_push.ROOT_DOCS` is a document there."""

    # file -> the design paths it reads (the generators only write theirs; `check_generated.py`, a docs-mode check,
    # compares them)
    READERS = {
        "backend/scripts/gen_engine_job_texts.py": (),
        # S0228: `query.schema`'s data is generated from the mirror surface spec; a test holds it to the spec
        "backend/scripts/gen_query_surface.py": ("design/specs/mirror/surface.toml",),
        "backend/tests/query/test_query_ops.py": ("design/specs/mirror/surface.toml",),
        "backend/tests/mirror/test_price_asof.py": ("design/specs/mirror/surface.toml",),  # S2527: its SQL helpers
        "backend/scripts/gen_statecharts.py": (),
        "backend/tests/architecture/test_tla_mapping.py": ("design/backlog.md",),
        # S0333: a planned job's backlog row must exist (`app.mcp.jobs.PLANNED`)
        "backend/tests/mcp/test_tool_guidance.py": ("design/backlog.md",),
        "backend/tests/content/test_gen_demo_script.py": ("design/demo", "design/s0027-case-probe"),
        # S2500 fix round 2: the issue codes are B-core B.3's list, read from the spec
        "backend/tests/recipes/test_codes.py": ("design/specs/verticals/b-dashboards-core.md",),
        # S2500 fix round 3: the count limits are B-core B.1's table, read from the spec
        "backend/tests/recipes/test_limits.py": ("design/specs/verticals/b-dashboards-core.md",),
        "backend/tests/platform/test_engine_job_texts_spec.py": ("design/specs/engine-jobs.md",
                                                                 "design/generated/engine-job-texts.md"),
        "backend/tests/platform/test_save_job.py": ("design/specs/engine-jobs.md",
                                                    "design/generated/engine-job-texts.md"),
        "engine/tests/mirror/test_surface.py": ("design/specs/mirror/surface.toml",),
        # S0203: "Still working…" is engine-jobs §11's msg:still_working
        "frontend/tests/unit/components/queryState.test.ts": ("design/generated/engine-job-texts.md",),
    }
    # Hits read by hand that reach nothing in design/: each walk starts inside its own package folder.
    NOT_READERS = {
        "backend/tests/temp_guard.py": "os.walk over the run's own temp folder (S0193)",
        "backend/tests/workspaces/assess_support.py": "os.walk over the test's temp folder (S0173)",
        "backend/tests/platform/test_secrets_file.py": "os.walk over the test's own app folder (S1506)",
        "backend/tests/recipes/test_run.py": "rglob over the package backend/src/app/recipes (S2514)",
        "engine/scripts/probe_windows_share_save.py": "os.walk over the probe's own scratch folder",
        "engine/src/ledger_engine/ledger/fingerprint.py": "os.walk over a ledger's documents root (corpora or temp)",
        "engine/tests/ledger/save_support.py": "os.walk over the test's temp folder",
        "engine/tests/mirror/test_publish.py": "os.walk over a temp or cache folder the test made",
        "engine/tests/temp_guard.py": "os.walk over the run's own temp folder (S0193)",
        "frontend/tests/unit/app/galleryBuild.test.ts": "walks the gallery build's own output folder",
        "frontend/tests/unit/app/e2ePorts.test.ts": "readdirSync under frontend/e2e (S0305)",
        "frontend/tests/unit/boundaries.test.ts": "a `?raw` import as a planted lint case (a string, not an import)",
        "frontend/tests/unit/gates.test.ts": "globSync with cwd = frontend/",
        "frontend/tests/tempGuard.ts": "readdirSync over the run's own temp folder (S0193)",
        "frontend/tests/unit/rawColours.test.ts": "readdirSync under frontend/src",
        "frontend/tests/unit/keysRule.test.ts": "readdirSync under frontend/src and its own temp tree (S0295)",
        "frontend/tests/unit/oneWay.test.ts": "readdirSync under frontend/src (S1041: the import pins)",
        "frontend/tests/unit/features/activity/rows.test.ts": "an `import.meta.glob` `?raw` of frontend/src (S0269)",
        "frontend/tests/unit/app/heavyRunWorkers.test.ts": "readdirSync of its own scratch folder (S1002)",
        "frontend/tests/unit/sfcScriptCap.test.ts": "readdirSync under frontend/src (S1049: the SFC script cap)",
        "frontend/tests/unit/api/afterWriteCallers.test.ts": "globSync of src/, cwd frontend/ (S1057)",
    }

    def test_every_package_file_that_can_reach_design_is_reviewed(self) -> None:
        files = subprocess.run(["git", "ls-files", "-z", "--", "backend", "engine", "frontend", "shell"], cwd=REPO,
                               capture_output=True, check=True).stdout.decode().split("\0")
        found = set()
        for rel in files:
            if rel.endswith((".py", ".pyi")):
                hits = python_names_design((REPO / rel).read_text(encoding="utf-8", errors="replace"))
            elif re.search(r"\.(?:ts|mts|cts|tsx|js|mjs|cjs|vue|rs)$", rel):
                hits = script_names_design((REPO / rel).read_text(encoding="utf-8", errors="replace"))
            else:
                continue
            if hits:
                found.add(rel)
        self.assertEqual(sorted(found), sorted({*self.READERS, *self.NOT_READERS}))

    def test_the_scan_sees_each_way_to_name_the_folder(self) -> None:  # the verifier's F2 mutants and their family
        for label, text in (
                ("an f-string path (verifier F2)", 'def t():\n    assert Path(f"{REPO}/design/capabilities.toml")\n'),
                ("a / join (verifier F2)", 'X = REPO / "design" / "x.md"\n'),
                ("no slash after it", "X = os.path.join(REPO, '../../design')\n"),
                ("a Windows separator", 'X = "..\\\\design\\\\x"\n'),
                ("a walk from the root", "for p in REPO.rglob('*.md'):\n    pass\n"),
                ("os.walk", "for d, _, f in os.walk(top):\n    pass\n"),
                ("git ls-files", 'subprocess.run(["git", "ls-files"])\n')):
            with self.subTest(label):
                self.assertNotEqual(python_names_design(text), set())
        for label, text in (("a ?raw import", "import spec from '../../../design/x.md?raw'\n"),
                            ("a template path", "const p = `${root}/../design`\n"),
                            ("a walk", "const all = readdirSync(root)\n")):
            with self.subTest(label):
                self.assertNotEqual(script_names_design(text), set())
        for label, text in (("a docstring", '"""See `design/specs/x.md`."""\nX = 1\n'),
                            ("a comment", "X = 1  # design/specs/x.md\n"),
                            ("another word", 'X = "designer/x"\nY = "redesign"\n')):
            with self.subTest(label):
                self.assertEqual(python_names_design(text), set())

    def test_each_path_a_package_reads_is_not_a_doc_path(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        for rel, paths in self.READERS.items():
            for path in paths:
                with self.subTest(rel=rel, path=path):
                    self.assertFalse(check_push.doc_path(path))
                    self.assertFalse(check_push.doc_path(path + "/x.md"))

    def test_the_rule_on_its_own(self) -> None:  # S0172 round 1 (F1): design/ and the closed root list only
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        for path in ("design/journal/S1.md", "design/capabilities.toml", "design/specs/write-path/intent-table.toml",
                     "README.md", "CLAUDE.md", "SECURITY.md"):
            self.assertTrue(check_push.doc_path(path), path)
        for path in ("design/backlog.md", "design/INVARIANTS.md", "frontend/CLAUDE.md", "frontend/src/x/PATCHES.md",
                     "corpora/ledgers/parity/documents/docs/Assets/Bank/Checking/2024-02-01.notes.md",
                     "formal/tla/engine-jobs/MAPPING.md", "engine/CLAUDE.md", "backend/CLAUDE.md",
                     ".claude/agents/verifier.md", "scripts/windows_hand_check/README.md", "corpora/README.md",
                     "NOTES.md", "CHANGELOG.md", "docs/README.md",
                     "backend/src/a.py", "design/x.py.md/../a.py", "scripts/x.py", "design.md/x.py", "a.mdx",
                     "design/demo", "Design/Backlog.md", "", "design/"):
            self.assertFalse(check_push.doc_path(path), path)


# S1080 (BL-1183): how package code names a path outside its own folder, as far as this scan sees
_TOPS = ("engine", "backend", "frontend", "shell", "contracts", "corpora", "formal", "scripts", "design", ".claude",
         ".github", ".githooks")
# S1080 fix round 2 (V2-3): the folder each package's runner starts in (the hook's `cd`), where a run-time relative read
# starts; the package folder for the others
_RUNNER_FOLDER = {"shell": "shell/src-tauri"}
_CALL = re.compile(r"\b(?:join|resolve|Path|URL|joinpath)\(")
_CODE = re.compile(r"\.(?:py|pyi|ts|mts|cts|tsx|js|mjs|cjs|vue|rs|json|toml)$")


def _candidates(body: str, rel: str, joined: bool, imported: bool = False) -> list[str]:
    """The repository paths a string may name: `./` and `../` resolved from the file's folder and from its package's
    folder (the folder the package's runner starts in; S1080 fix round 1, V1-2); after a `${...}/` or a leading `/`,
    from the root; a glob read as its folder up to the first wildcard (V1-2); a bare top-level folder name only inside
    a path join (a `/` operator beside it, or a `join(`, `resolve(`, `Path(`, `URL(` call on its line), read as that
    folder."""
    body = body.replace("\\", "/").strip()
    if "}/" in body:
        body = body.rsplit("}/", 1)[1]
    cut = re.search(r"[*?\[{]", body)
    if cut:
        body = body[:cut.start()]
        body = body[:body.rfind("/") + 1] if "/" in body else ""
        if not body:
            return []
    if body.startswith(("./", "../")):
        # an import specifier resolves from its file only; any other string may be read from the runner's folder
        bases = [posixpath.dirname(rel)] + ([] if imported else [_RUNNER_FOLDER.get(rel.split("/")[0],
                                                                                     rel.split("/")[0])])
        paths = [posixpath.normpath(posixpath.join(base, body)) + ("/" if body.endswith("/") else "")
                 for base in bases]
        paths = [p for p in paths if not p.startswith("..") and p not in (".", "./")]
    else:
        paths = [body.lstrip("/")]
    out = []
    for path in paths:
        top = path.split("/")[0].lower()
        if top not in _TOPS or any(c in path for c in " <>|:;,'\"`"):
            continue
        if "/" not in path:
            if joined:
                out.append(path + "/")
            continue
        out.append(path)
    return out


def package_paths(rel: str, text: str) -> set[str]:
    """Every repository path the file's strings may name (`_candidates`); comments and Python docstrings skipped."""
    found: set[str] = set()
    if rel.endswith((".py", ".pyi")):
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
        except (tokenize.TokenError, SyntaxError):
            return {"<unparsable>"}
        lines = text.split("\n")
        statement_start = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.ENCODING)
        prev = tokenize.NEWLINE
        for i, tok in enumerate(tokens):
            if tok.type == tokenize.STRING and prev not in statement_start or \
                    tok.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
                body = re.sub(r"^[rbuRBUfF]*", "", tok.string).strip("\"'") if tok.type == tokenize.STRING \
                    else tok.string
                near = [t.string for t in (tokens[i - 1] if i else None, tokens[i + 1] if i + 1 < len(tokens)
                                           else None) if t is not None]
                joined = "/" in near or bool(_CALL.search(lines[tok.start[0] - 1]))
                found.update(_candidates(body, rel, joined))
            if tok.type not in (tokenize.NL, tokenize.COMMENT):
                prev = tok.type
        return found
    for line in text.split("\n"):
        if line.lstrip().startswith(("//", "*", "/*", "#")):
            continue
        joined = bool(_CALL.search(line))
        for m in _JS_STRING.finditer(line):
            before = line[:m.start()].rstrip()
            imported = before.endswith(("from", "import", "import(", "require(")) or \
                before.endswith(("vi.mock(", "vi.importActual(")) or rel.endswith(".vue") and "import" in before
            found.update(_candidates(m.group(2), rel, joined, imported))
    return found


class ShellRunnerFolder(unittest.TestCase):  # S1080 fix round 2 (V2-3; the verifier's test)
    """The shell's runner starts in shell/src-tauri (`cd shell/src-tauri && cargo test`), so a Rust read relative to
    the crate root is read from there."""

    def test_a_rust_read_from_the_crate_root_is_seen(self) -> None:
        found = package_paths("shell/src-tauri/src/a.rs",
                              'let s = std::fs::read_to_string("../../frontend/dist/index.html").unwrap();\n')
        self.assertIn("frontend/dist/index.html", found, found)


class RecordFailsClosed(unittest.TestCase):  # S1080 fix round 1 (V1-3; the verifier's test)
    def test_an_unreadable_selection_needs_every_parts_checks(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        with unittest.mock.patch.object(check_push, "selected_parts", side_effect=OSError("x")):
            needs = set(check_push.record_needs("full", "0" * 40) or ())
        for checks in check_push.PART_CHECKS.values():
            self.assertLessEqual(set(checks), needs)


class PartsReachInventory(unittest.TestCase):
    """S1080 (BL-1183; IMP-0152: "with a test that the dependency list is complete"): (1) every tracked top-level
    folder has its own rule in `check_push.REACH` (none falls to the default); (2) every path a package's code names
    outside its own folder reaches that package's suites (`check_push.parts_for` selects the package when it changes),
    or the file is reviewed below. Stated limit: a path built from parts that never spell a top-level folder at the
    start of a string (a variable from the environment, `"eng" + "ine"`), a walk from a root bound under another name,
    and a bare folder name outside a path join are not seen; CI runs every suite, so such a miss is caught there."""

    # file -> the paths in another package it reads, read by hand (each must select the file's package through
    # `check_push.CROSS_READS`)
    READS = {
        "engine/tests/test_decision_names.py": ("backend/src/app/platform/observability/redaction.py",),
        "backend/tests/api/test_boot_fixtures.py": ("frontend/tests/unit/fixtures/boot-answers.json",),
        "backend/tests/api/test_quit_fixtures.py": ("frontend/tests/unit/fixtures/quit-answers.json",),
        "backend/tests/api/test_switch_fixtures.py": ("frontend/tests/unit/fixtures/switch-answers.json",),
        "backend/tests/api/test_workspaces_fixtures.py": ("frontend/tests/unit/fixtures/workspaces-answers.json",),
        "backend/tests/recipes/test_themes.py": ("frontend/src/app/theme.css",),
        "frontend/vite.config.ts": ("shell/src-tauri/tauri.conf.json",),  # the CSP, also vitest's config
        "frontend/tests/unit/app/csp.test.ts": ("shell/src-tauri/tauri.conf.json",),
        "frontend/tests/unit/app/perfBuild.test.ts": ("shell/src-tauri/tauri.conf.json",),  # fix round 1's scan
        "frontend/e2e/perf/transactions.spec.ts": ("shell/src-tauri/tauri.conf.json",),  # e2e: CI's, not the hook's
    }
    # file -> why its naming of another folder reads nothing a package suite depends on
    NOT_READS = {
        "engine/scripts/gen_txn_flags.py": "a generator: writes frontend's flags.gen.ts, which check_generated compares",
        "shell/src-tauri/tauri.conf.json": "frontend/dist, the built bundle (untracked); the packaged build is CI's",
        "shell/package_app.py": "the packaging tool (its tests are meta-tests, which always run)",
        "shell/sidecar/build_sidecar.py": "the sidecar build (its tests are meta-tests, which always run)",
    }

    def hits(self) -> dict[str, set[str]]:
        """Each package file naming a path outside its folder whose change would not run the file's package, read
        without CROSS_READS (so every read of another package's file is found and must be reviewed); a bare folder
        stands for any file in it."""
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        files = subprocess.run(["git", "ls-files", "-z", "--", *check_push.PARTS], cwd=REPO, capture_output=True,
                               check=True).stdout.decode().split("\0")
        out: dict[str, set[str]] = {}
        reviewed_design = {*DocsSelectionInventory.READERS, *DocsSelectionInventory.NOT_READERS}
        with unittest.mock.patch.object(check_push, "CROSS_READS", {}):
            for rel in files:
                if not _CODE.search(rel):
                    continue
                part = rel.split("/")[0]
                for path in package_paths(rel, (REPO / rel).read_text(encoding="utf-8", errors="replace")):
                    if path.lower().startswith(part + "/"):
                        continue
                    if path.lower().startswith("design/") and rel in reviewed_design:
                        continue  # the docs mode's inventory reviews it (test_design_readers_select_their_package)
                    if part not in check_push.parts_for([path + "any-file" if path.endswith("/") else path]):
                        out.setdefault(rel, set()).add(path)
        return out

    def test_every_top_level_folder_has_a_rule(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        tracked = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True,
                                 check=True).stdout.decode().split("\0")
        folders = {p.split("/")[0] for p in tracked if "/" in p}
        self.assertEqual(sorted(f for f in folders if f.lower() not in check_push.REACH), [])
        for part in check_push.PARTS:
            self.assertIn(part, check_push.REACH[part])

    def test_every_path_a_package_names_outside_its_folder_reaches_it(self) -> None:
        found = self.hits()
        self.assertEqual(sorted(found), sorted({*self.READS, *self.NOT_READS}),
                         {k: sorted(v) for k, v in found.items()})

    def test_each_reviewed_read_selects_its_package(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        for rel, paths in self.READS.items():
            for path in paths:
                with self.subTest(rel=rel, path=path):
                    self.assertTrue((REPO / path).exists(), path)
                    self.assertIn(rel.split("/")[0], check_push.parts_for([path]))

    def test_design_readers_select_their_package(self) -> None:  # the docs mode's inventory, read for the parts
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        for rel, paths in DocsSelectionInventory.READERS.items():
            for path in paths:
                with self.subTest(rel=rel, path=path):
                    self.assertIn(rel.split("/")[0], check_push.parts_for([path]))

    def test_the_scan_sees_each_way_to_name_a_path(self) -> None:  # its own must-not-pass cases
        for label, rel, text, want in (
                ("a / join", "backend/tests/t.py", 'X = ROOT / "frontend" / "x.json"\n', "frontend/"),
                ("a path string", "engine/tests/t.py", 'X = REPO / "backend/src/a.py"\n', "backend/src/a.py"),
                ("an f-string", "engine/tests/t.py", 'X = f"{REPO}/backend/src/a.py"\n', "backend/src/a.py"),
                ("os.path.join", "engine/tests/t.py", "X = os.path.join(ROOT, 'backend')\n", "backend/"),
                ("a relative TS import", "frontend/tests/unit/a.test.ts",
                 "import x from '../../../contracts/openapi.json'\n", "contracts/openapi.json"),
                ("a template", "frontend/tests/unit/a.test.ts", "const p = `${root}/backend/src/a.py`\n",
                 "backend/src/a.py"),
                ("a Rust include", "shell/src-tauri/src/a.rs", 'const X: &str = include_str!("../../../corpora/x");\n',
                 "corpora/x"),
                ("a JSON path", "engine/pyrightconfig.json", '  "extraPaths": ["src", "../scripts/oracle"],\n',
                 "scripts/oracle"),
                # S1080 fix round 1 (V1-2): from the package folder, the runner's working folder
                ("a read relative to the package folder", "backend/tests/recipes/t.py",
                 'CSS = Path("../frontend/src/app/theme.css")\n', "frontend/src/app/theme.css"),
                ("a TS read relative to the package folder", "frontend/tests/unit/a.test.ts",
                 "const c = readFileSync('../shell/src-tauri/tauri.conf.json')\n", "shell/src-tauri/tauri.conf.json"),
                # a glob, read as its folder up to the first wildcard
                ("a glob from the root", "backend/tests/t.py", 'F = sorted(REPO.glob("frontend/src/**/*.vue"))\n',
                 "frontend/src/"),
                ("a relative glob", "frontend/tests/unit/a.test.ts",
                 "const m = import.meta.glob('../../../shell/src-tauri/**/*.json')\n", "shell/src-tauri/")):
            with self.subTest(label):
                self.assertIn(want, package_paths(rel, text))
        for label, rel, text in (("a docstring", "engine/t.py", '"""See `backend/src/a.py`."""\nX = 1\n'),
                                 ("a comment", "engine/t.py", "X = 1  # backend/src/a.py\n"),
                                 ("a bare word", "backend/t.py", 'Source = Literal["backend", "shell"]\n'),
                                 ("inside the package", "frontend/src/a.ts", "import x from '../shell/pages'\n"),
                ("a relative import, from its file only", "frontend/src/app/g/a.vue",
                 "import X from '../shell/NoticeBand.vue'\n"),
                ("a dynamic import", "frontend/src/app/g/a.ts", "const m = await import('../shell/pages')\n")):
            with self.subTest(label):
                self.assertEqual({p for p in package_paths(rel, text) if not p.startswith(rel.split("/")[0] + "/")},
                                 set())


# The stub check timer for HookModes: it records each `run` label, runs only `true` and `false` (the canary), and
# passes every other check without running it.
STUB_TIMER = '''import os, subprocess, sys
args = sys.argv[1:]
with open(os.environ["FT_TEST_GATE_LOG"], "a") as f:
    f.write(("run\\t" + args[2] if args[0] == "run" else args[0]) + "\\n")
cmd = [a for a in args[3:] if a != "--size-dependent"]
sys.exit(subprocess.run(cmd).returncode if args[0] == "run" and cmd in (["true"], ["false"]) else 0)
'''
# What a mid-slice push runs (BL-0308, the brief's list): the labels of the pre-push hook's `run` lines.
MID_SLICE_CHECKS = [
    "canary",
    "staged-file guard (pushed commits <range>)",
    "privacy scan (pushed commits and messages <range>)",
    "deferred backlog items (pushed commits <range>)",
    "staged-file guard (all tracked files)",
    "privacy scan (all tracked files)",
    "invariants",
    "workflow files parse",
    "cargo 14-day rule (new entries verified)",
    "vue-tsc",  # S1005: the frontend's types (S1500's landing escape, the second of IMP-0053's class; IMP-0132)
    "check times",
    "tree unchanged during the checks",
]
# What a docs push runs (S0172, BL-0317): the mid-slice set but the frontend's types (no package check), and the checks
# that read documents, before the report.
DOCS_ONLY_CHECKS = ["check-script meta-tests", "capability map", "generated artifacts", "write corpus", "oracle tests"]
DOCS_CHECKS = [x for x in MID_SLICE_CHECKS[:-2] if x != "vue-tsc"] + DOCS_ONLY_CHECKS + MID_SLICE_CHECKS[-2:]
# Checks a green record does not require in the log: the canary (its own run), the range checks (named per range), the
# report and the last tree check (the record step itself)
NOT_REQUIRED = {"canary", "check times", "tree unchanged during the checks"}
# The privacy and real-data guards and the preconditions' last check: never skipped (INV-23, INV-24)
GUARDS = ["staged-file guard (pushed commits <range>)", "privacy scan (pushed commits and messages <range>)",
          "staged-file guard (all tracked files)", "privacy scan (all tracked files)",
          "tree unchanged during the checks"]


def hook_labels(text: str) -> list[str]:
    """Every check the hook can run, in order: the labels of its `run` lines and the canary."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if "gate_timer.py run pre-push canary false" in s:
            out.append("canary")
        elif s.startswith("run "):
            label = s.split('"')[1]
            out.append(label.replace("${range#tag }", "<range>").replace("$range", "<range>"))
    return out


class HookModes(Scratch):
    """The real pre-push hook's bytes, run in the scratch clone with a stub check timer: which checks each mode runs."""

    def setUp(self) -> None:
        super().setUp()
        self.git("config", "finzytrack.allowPush", "true")
        hook = (REPO / ".githooks/pre-push").read_bytes()
        self.write(".githooks/pre-push", hook)
        self.write("scripts/check_push.py", (SCRIPTS / "check_push.py").read_bytes())
        self.write("scripts/git_env.py", (SCRIPTS / "git_env.py").read_bytes())  # S0229: the hook clears git's variables
        self.write("scripts/gate_timer.py", STUB_TIMER)
        self.write("scripts/heavy_gate.py", (SCRIPTS / "heavy_gate.py").read_bytes())  # S1000: the real gate, below
        self.write("scripts/machine_clock.py", (SCRIPTS / "machine_clock.py").read_bytes())  # S1033: its clock
        for gate in ("backend/pyproject.toml", "engine/pyproject.toml", "shell/src-tauri/Cargo.toml",
                     "frontend/package.json"):  # every package section of the hook is entered
            self.write(gate, "\n")
        self.commit("the hook and its scripts")
        self.git("push", "-q", "origin", "next")
        self.log = Path(self.tmp.name) / "gate.log"
        # macOS `mktemp -d` ignores TMPDIR, and a sandboxed run may not write its default folder: the hook's report
        # folder comes from a shim in the scratch folder (the report folder is not what these tests test)
        shim = Path(self.tmp.name) / "bin"
        shim.mkdir()
        (shim / "mktemp").write_text(f'#!/bin/sh\nexec /usr/bin/mktemp -d "{self.tmp.name}/reports.XXXXXX"\n')
        (shim / "mktemp").chmod(0o755)
        readings = Path(self.tmp.name) / "readings"  # S1000: the heavy-run gate in a folder of its own, quiet
        readings.write_text("0.5 80\n")
        self.hook_env = {**self.env, "FT_TEST_GATE_LOG": str(self.log), "PATH": f"{shim}:{self.env['PATH']}",
                         "FT_HEAVY_GATE_DIR": str(Path(self.tmp.name) / "heavy-gate"),
                         "FT_HEAVY_GATE_READINGS": str(readings), "FT_HEAVY_GATE_INTERVAL_S": "0",
                         # S1080 fix round 2 (V2-6): a fixed core count, never the machine's (a 2-core machine would
                         # leave the hook's run one worker, under MIN_WORKERS)
                         "FT_HEAVY_GATE_CPUS": "4",
                         "FT_HEAVY_GATE_SPACING_S": "0", "FT_PRIVACY_DENYLIST": str(Path(self.tmp.name) / "deny.txt")}
        self.all_checks = hook_labels(hook.decode("ascii"))
        # every check of a branch push (a pushed tag's message scan runs only when a tag is pushed)
        self.everything = [x for x in self.all_checks if x != "privacy scan (pushed tag message <range>)"]

    def push(self, message: str, stdin: str | None = None) -> tuple[int, list[str], str]:
        self.write("work.txt", message)
        msg = Path(self.tmp.name) / "msg.txt"
        msg.write_text(message)
        self.git("add", "-A")
        self.git("commit", "-q", "--cleanup=verbatim", "-F", str(msg))
        return self.run_hook(stdin)

    def run_hook(self, stdin: str | None = None) -> tuple[int, list[str], str]:
        self.log.write_text("")
        r = subprocess.run(["bash", ".githooks/pre-push", "origin", str(self.origin)], cwd=self.clone,
                           env=self.hook_env,
                           input=self.push_line() if stdin is None else stdin, capture_output=True, text=True)
        labels = [re.sub(r"(?:[0-9a-f]{40}\.\.)?[0-9a-f]{40}", "<range>", line[4:])
                  for line in self.log.read_text().splitlines() if line.startswith("run\t")]
        return r.returncode, labels, r.stderr

    def test_the_hook_reads_its_labels(self) -> None:  # the static list below is the hook's own
        for label in MID_SLICE_CHECKS:
            self.assertIn(label, self.all_checks)
        self.assertGreater(len(self.all_checks), len(MID_SLICE_CHECKS) + 20)

    def docs_push(self, path: str = "design/notes.md") -> tuple[int, list[str], str]:
        state = self.clone / ".git" / "finzytrack"
        state.mkdir(parents=True, exist_ok=True)
        (state / "green-push").write_text(self.head() + "\n")
        self.write(path, "notes\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"S9: notes\n\n{TRAILERS}")
        return self.run_hook()

    def test_a_docs_push_runs_exactly_the_docs_checks(self) -> None:  # S0172 (BL-0317)
        code, labels, err = self.docs_push()
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, DOCS_CHECKS, err)
        self.assertIn("only documents changed", err)

    def test_a_push_with_code_since_the_record_runs_every_check(self) -> None:  # must-not-pass (S0172)
        # S1080: a gate tool reaches every part (an engine change no longer runs the shell's suite)
        code, labels, err = self.docs_push("scripts/a_gate_tool.py")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, self.everything)

    def test_the_record_requires_exactly_what_each_mode_runs(self) -> None:  # S0172: the record step's list
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        def required(labels: list[str]) -> list[str]:
            return [x for x in labels if x not in NOT_REQUIRED and "<range>" not in x]

        self.assertEqual(sorted(check_push.RECORD_NEEDS["full"]), sorted(required(self.everything)))
        # BL-1023: a docs push runs the whole-tree pass only after a scanner change, so its record does not need it
        self.assertEqual(sorted(check_push.RECORD_NEEDS["docs"]),
                         sorted(x for x in required(DOCS_CHECKS) if x not in WHOLE_TREE))
        self.assertEqual(set(check_push.WHOLE_TREE_CHECKS), set(WHOLE_TREE))
        self.assertLessEqual(set(WHOLE_TREE), set(check_push.RECORD_NEEDS["full"]))
        self.assertEqual(set(check_push.RECORD_NEEDS), {"full", "docs"})

    # S1080 (BL-1183): each part's checks in the hook, written from the hook's package sections (the oracle for the
    # part selection's runs; `check_push.PART_CHECKS` must equal it)
    PARTS = {
        "backend": ["ruff format (backend)", "ruff lint (backend)", "pyright", "import contracts",
                    "declared dependencies", "backend tests"],
        "engine": ["ruff format (engine)", "ruff lint (engine)", "pyright (engine)", "import contracts (engine)",
                   "engine tests"],
        "shell": ["rustfmt", "clippy", "shell unit tests"],
        "frontend": ["prettier (frontend)", "eslint (frontend)", "frontend unit tests",
                     "unused code and dependencies (knip)"],
    }

    def parts_push(self, *paths: str) -> tuple[int, list[str], str]:
        """An unmarked push of these paths, with this clone's green record at the commit before."""
        state = self.clone / ".git" / "finzytrack"
        state.mkdir(parents=True, exist_ok=True)
        (state / "green-push").write_text(self.head() + "\n")
        for path in paths:
            self.write(path, "changed\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"S9: lands\n\n{TRAILERS}")
        return self.run_hook()

    def test_the_part_checks_are_the_hooks_sections(self) -> None:
        import check_push

        self.assertEqual({k: list(v) for k, v in check_push.PART_CHECKS.items()}, self.PARTS)
        for checks in self.PARTS.values():
            for label in checks:
                self.assertIn(label, self.all_checks)

    def test_a_full_push_runs_the_selected_parts_only(self) -> None:  # S1080 (BL-1183, IMP-0152)
        for label, paths, selected in (("the screen", ("frontend/src/x.ts",), {"frontend"}),
                                       ("the shell", ("shell/src-tauri/src/x.rs",), {"shell"}),
                                       ("the server", ("backend/src/x.py",), {"backend", "frontend"}),
                                       ("the agents' files", (".claude/agents/x.md",), set())):
            with self.subTest(label):
                code, labels, err = self.parts_push(*paths)
                self.assertEqual(code, 0, err)
                skipped = {c for part, checks in self.PARTS.items() if part not in selected for c in checks}
                self.assertEqual(labels, [x for x in self.everything if x not in skipped], err)
                for guard in GUARDS:  # the privacy and real-data guards run whatever the parts (INV-23, INV-24)
                    self.assertIn(guard, labels)
                for always in ("invariants", "vue-tsc", "check-script meta-tests", "capability map",
                               "generated artifacts", "oracle tests", "enforcement tests ran"):
                    self.assertIn(always, labels)

    def test_an_engine_change_runs_every_suite_but_the_shells(self) -> None:  # must-not-pass
        code, labels, err = self.parts_push("engine/src/x.py")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, [x for x in self.everything if x not in self.PARTS["shell"]])

    def test_a_gate_change_runs_every_check(self) -> None:  # must-not-pass: the hook's own tools reach every part
        code, labels, err = self.parts_push("scripts/a_gate_tool.py")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, self.everything)

    def test_a_failing_or_odd_parts_step_runs_every_part(self) -> None:  # must-not-pass: the hook's default
        real = (SCRIPTS / "check_push.py").read_text()
        for label, step in (("it prints one part and fails", 'print("frontend"); sys.exit(1)'),
                            ("it prints none and fails", 'print("none"); sys.exit(1)'),
                            ("it prints a near value", 'print(" frontend"); sys.exit(0)'),
                            ("it prints an unknown part", 'print("frontend screens"); sys.exit(0)'),
                            ("it prints a part twice", 'print("frontend frontend"); sys.exit(0)'),
                            ("it prints two lines", 'print("frontend"); print("none"); sys.exit(0)'),
                            ("it prints nothing", "sys.exit(0)")):
            with self.subTest(label):
                wrapped = real.replace('if __name__ == "__main__":\n',
                                       'if __name__ == "__main__" and sys.argv[1:2] == ["--parts"]:\n    '
                                       + step + '\nif __name__ == "__main__":\n', 1)
                self.assertNotEqual(wrapped, real)
                self.write("scripts/check_push.py", wrapped)
                code, labels, err = self.parts_push("frontend/src/x.ts")
                self.assertEqual(code, 0, err)
                self.assertEqual(labels, self.everything)

    def test_a_push_at_the_green_commit_reuses_it(self) -> None:  # IMP-0157 item 3: the gate run, then the push
        state = self.clone / ".git" / "finzytrack"
        self.write("frontend/src/x.ts", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"S9: lands\n\n{TRAILERS}")
        state.mkdir(parents=True, exist_ok=True)
        (state / "green-push").write_text(self.head() + "\n")
        code, labels, err = self.run_hook()
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, DOCS_CHECKS, err)  # nothing changed since the record: the docs mode, as before

    def test_a_marked_push_runs_exactly_the_mid_slice_checks(self) -> None:
        code, labels, err = self.push(f"S9: work\n\nbody\n\n{MARK}\n{TRAILERS}\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, MID_SLICE_CHECKS, err)
        self.assertIn("mid-slice", err)

    # The tests below pass on the base too (it runs everything on every push): they guard the default.
    def test_an_unmarked_push_runs_every_check(self) -> None:  # @regression-guard (must-not-pass: the landing push)
        code, labels, err = self.push(f"S9: lands\n\nbody\n\n{TRAILERS}\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, self.everything)

    def test_a_malformed_mark_runs_every_check(self) -> None:  # @regression-guard (must-not-pass)
        for label, message in (("a near value", f"S9: work\n\n{TRAILERS}\nGate: midslice\n"),
                               ("the mark in the body", f"S9: work\n\n{MARK}\n\nbody\n\n{TRAILERS}\n"),
                               ("the mark in the subject", f"{MARK}\n\n{TRAILERS}\n")):
            with self.subTest(label):
                code, labels, err = self.push(message)
                self.assertEqual(code, 0, err)
                self.assertEqual(labels, self.everything)

    def test_a_tag_push_at_a_marked_head_runs_every_check(self) -> None:  # @regression-guard
        self.push(f"S9: work\n\n{MARK}\n")
        self.git("tag", "-a", "-m", "t", "v9")
        tag = self.git("rev-parse", "v9").strip()
        code, labels, err = self.run_hook(self.push_line() + f"refs/tags/v9 {tag} refs/tags/v9 {ZERO}\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(set(labels), set(self.all_checks))

    def test_the_guards_run_in_both_modes(self) -> None:  # @regression-guard (must-not-pass: INV-23, INV-24)
        for label, message in (("mid-slice", f"S9: work\n\n{MARK}\n"), ("full", f"S9: lands\n\n{TRAILERS}\n")):
            with self.subTest(label):
                code, labels, err = self.push(message)
                self.assertEqual(code, 0, err)
                for guard in GUARDS:
                    self.assertIn(guard, labels)

    def test_the_preconditions_refuse_before_any_check_in_both_modes(self) -> None:  # @regression-guard
        for label, message in (("mid-slice", f"S9: work\n\n{MARK}\n"), ("full", f"S9: lands\n\n{TRAILERS}\n")):
            with self.subTest(label):
                self.push(message)
                self.write("untracked.txt", "not pushed\n")
                code, labels, err = self.run_hook()
                self.assertEqual((code, labels), (1, []), err)
                self.assertIn("refused before the checks ran", err)
                (self.clone / "untracked.txt").unlink()
                code, labels, err = self.run_hook(self.push_line(local_sha=self.git("rev-parse", "HEAD~1").strip()))
                self.assertEqual((code, labels), (1, []), err)

    def light_record(self) -> None:
        """This clone's record of a passing whole-tree pass at HEAD, with the scanner key as the hook computes it."""
        r = subprocess.run(["python3", "scripts/check_push.py", "--scan-key"], cwd=self.clone, env=self.hook_env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        state = self.clone / ".git" / "finzytrack"
        state.mkdir(parents=True, exist_ok=True)
        (state / SCANNED).write_text(f"{self.head()} {r.stdout.strip()}\n")

    def test_a_light_push_after_a_passing_whole_tree_pass_skips_it(self) -> None:  # BL-1023 (OQ-6 B (1))
        self.light_record()
        code, labels, err = self.push(f"S9: work\n\nbody\n\n{MARK}\n{TRAILERS}\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, [x for x in MID_SLICE_CHECKS if x not in WHOLE_TREE], err)
        self.assertIn("the whole-tree privacy and staged-file pass is skipped", err)
        self.light_record()
        code, labels, err = self.docs_push()
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, [x for x in DOCS_CHECKS if x not in WHOLE_TREE], err)

    def test_a_full_push_runs_the_whole_tree_pass_whatever_the_record(self) -> None:  # must-not-pass
        self.light_record()
        code, labels, err = self.push(f"S9: lands\n\nbody\n\n{TRAILERS}\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(labels, self.everything)

    def test_a_push_that_changes_a_scanner_or_a_list_runs_it(self) -> None:  # must-not-pass
        import check_push

        for path in check_push.SCANNER_FILES:
            with self.subTest(path):
                self.light_record()
                p = self.clone / path
                self.write(path, (p.read_bytes() if p.exists() else b"") + b"\n# changed\n")
                code, labels, err = self.push(f"S9: work\n\n{MARK}\n")
                self.assertEqual(code, 0, err)
                self.assertEqual(labels, MID_SLICE_CHECKS, err)
        with self.subTest("the owner's denylist"):
            self.light_record()
            Path(self.hook_env["FT_PRIVACY_DENYLIST"]).write_text("ACME\n")
            code, labels, err = self.push(f"S9: work again\n\n{MARK}\n")
            self.assertEqual(code, 0, err)
            self.assertEqual(labels, MID_SLICE_CHECKS, err)

    def test_the_range_guards_run_in_every_mode_whatever_the_record(self) -> None:  # must-not-pass (INV-23, INV-24)
        for label, message in (("mid-slice", f"S9: work\n\n{MARK}\n"), ("full", f"S9: lands\n\n{TRAILERS}\n")):
            with self.subTest(label):
                self.light_record()
                code, labels, err = self.push(message)
                self.assertEqual(code, 0, err)
                for guard in GUARDS:
                    if guard not in WHOLE_TREE:
                        self.assertIn(guard, labels)
        self.light_record()
        code, labels, err = self.docs_push()
        self.assertEqual(code, 0, err)
        for guard in GUARDS:
            if guard not in WHOLE_TREE:
                self.assertIn(guard, labels)

    def test_a_failing_or_odd_whole_tree_step_runs_the_pass(self) -> None:  # must-not-pass: the hook's default
        real = (SCRIPTS / "check_push.py").read_text()
        for label, step in (("it prints skip and fails", 'print("skip"); sys.exit(1)'),
                            ("it prints a near value", 'print(" skip"); sys.exit(0)'),
                            ("it prints skip twice", 'print("skip"); print("skip"); sys.exit(0)'),
                            ("it prints nothing", "sys.exit(0)")):
            with self.subTest(label):
                wrapped = real.replace('if __name__ == "__main__":\n',
                                       'if __name__ == "__main__" and sys.argv[1:2] == ["--whole-tree"]:\n    '
                                       + step + '\nif __name__ == "__main__":\n', 1)
                self.assertNotEqual(wrapped, real)
                self.write("scripts/check_push.py", wrapped)
                self.light_record()
                code, labels, err = self.push(f"S9: work {label}\n\n{MARK}\n")
                self.assertEqual(code, 0, err)
                self.assertEqual(labels, MID_SLICE_CHECKS, err)

    def test_a_failing_or_odd_mode_step_runs_every_check(self) -> None:  # @regression-guard (the hook's default)
        real = (SCRIPTS / "check_push.py").read_text()
        for label, mode_step in (("it prints mid-slice and fails", 'print("mid-slice"); sys.exit(1)'),
                                 ("it prints a near value", 'print(" mid-slice"); sys.exit(0)'),
                                 ("it prints two lines", 'print("mid-slice"); print("full"); sys.exit(0)'),
                                 ("it prints nothing", "sys.exit(0)"),
                                 # S0172: the docs mode, failing or misspelled, runs everything too
                                 ("it prints docs and fails", 'print("docs"); sys.exit(1)'),
                                 ("it prints a near docs", 'print("docs "); sys.exit(0)'),
                                 ("it prints docs twice", 'print("docs"); print("docs"); sys.exit(0)')):
            with self.subTest(label):
                wrapped = real.replace('if __name__ == "__main__":\n',
                                       'if __name__ == "__main__" and sys.argv[1:2] == ["--mode"]:\n    '
                                       + mode_step + '\nif __name__ == "__main__":\n', 1)
                self.assertNotEqual(wrapped, real)
                self.write("scripts/check_push.py", wrapped)
                code, labels, err = self.push(f"S9: work\n\n{MARK}\n")
                self.assertEqual(code, 0, err)
                self.assertEqual(labels, self.everything)


class HookFiles(unittest.TestCase):
    """The hooks call the gate in the right order (the logic itself is tested above)."""

    def setUp(self) -> None:
        self.pre_push = (REPO / ".githooks/pre-push").read_text()

    def test_pre_push_refuses_before_any_check_and_scans_each_range(self) -> None:
        text = self.pre_push
        gate = text.index("scripts/check_push.py")
        self.assertLess(gate, text.index("\nrun "))
        self.assertLess(text.index('refs="$(cat)"'), gate)
        self.assertIn('python3 scripts/check_push.py "$remote_name" "$remote_url")"; then', text)
        self.assertIn("  exit 1\nfi", text[gate:gate + 400])
        self.assertIn('python3 scripts/check_staged.py --range "$range"', text)
        self.assertIn('python3 scripts/privacy_scan.py --range "$range" --quiet', text)
        self.assertIn('done <<< "$ranges"', text)
        self.assertIn('python3 scripts/check_push.py "$remote_name" "$remote_url"', text)
        self.assertIn('python3 scripts/privacy_scan.py --tag-message "${range#tag }" --quiet', text)
        self.assertIn("git ls-files -z | xargs -0 python3 scripts/check_staged.py --paths", text)
        self.assertLess(text.index("export GIT_NO_REPLACE_OBJECTS=1"), gate)
        still = text.index('python3 scripts/check_push.py --still "$head_at_start"')
        self.assertEqual(text[still:].count("\nrun "), 0)  # the last check
        self.assertLess(text.index('head_at_start="$(git rev-parse HEAD)"'), text.index("\nrun "))

    def test_the_whole_tree_pass_is_decided_after_the_mode_and_fails_closed(self) -> None:  # BL-1023
        text = self.pre_push
        key = text.index('if ! scan_key="$(python3 scripts/check_push.py --scan-key)"; then scan_key="none"; fi\n')
        mode = text.index('if ! mode="$(printf \'%s\\n\' "$refs" | python3 scripts/check_push.py --mode)"; then '
                          'mode="full"; fi\n')
        decide = text.index('if ! whole_tree="$(python3 scripts/check_push.py --whole-tree "$mode" "$scan_key")"; '
                            'then whole_tree="run"; fi\n')
        block = text.index('if [[ "$whole_tree" != "skip" ]]; then\n  run "staged-file guard (all tracked files)" ')
        self.assertLess(key, text.index("\nrun "))  # read before any check
        self.assertLess(mode, decide)
        self.assertLess(decide, block)
        self.assertEqual(text.count("python3 scripts/check_push.py --whole-tree"), 1)
        self.assertEqual(text.count("--mode)"), 1)
        after = text[block:].split("\n")
        self.assertTrue(after[1].startswith('  run "staged-file guard (all tracked files)" '))
        self.assertTrue(after[2].startswith('  run "privacy scan (all tracked files)" python3 scripts/privacy_scan.py '
                                            "--all"))
        self.assertEqual(after[3], "fi")
        self.assertIn('--config "$config_at_start" --scan-key "$scan_key"\n', text)

    def test_pre_push_lints_the_whole_tree_and_runs_every_oracle_test(self) -> None:
        for line in ('.venv/bin/ruff format --check --config ruff.toml .', '.venv/bin/ruff check --config ruff.toml .',
                     'node_modules/.bin/eslint --max-warnings 0 .', 'node_modules/.bin/prettier --check .',
                     'python scripts/run_meta_tests.py --start scripts/oracle/tests --junit "$reports/oracle.xml"\n'):
            self.assertIn(line, self.pre_push)
        self.assertNotIn("-s scripts/oracle/tests -p", self.pre_push)  # no per-file subset
        self.assertNotIn("--start scripts/oracle/tests -p", self.pre_push)

    def test_every_runner_writes_its_report_and_the_ran_check_follows_the_last(self) -> None:  # S0105, BL-0078
        sys.path.insert(0, str(SCRIPTS))
        import check_invariants

        text = self.pre_push
        self.assertIn('reports="$(mktemp -d)"\n', text)
        check = text.index('run "enforcement tests ran" python3 scripts/check_invariants.py --ran "$reports"')
        for report, _, _ in check_invariants.REPORTS.values():
            with self.subTest(report=report):
                written = text.index(f"$reports/{report}")
                self.assertLess(text.index('reports="$(mktemp -d)"'), written)
                self.assertLess(written, check)
        for runner in ('run "check-script meta-tests"', 'run "oracle tests"', 'run "backend tests"',
                       'run "engine tests"', 'run "frontend unit tests"'):
            self.assertLess(text.index(runner), check, runner)
        self.assertLess(check, text.index('run "check times"'))
        self.assertIn("--junitxml='$reports/backend.xml'", text)
        self.assertIn("--junitxml='$reports/engine.xml'", text)
        self.assertIn("--reporter=default --reporter=junit --outputFile.junit='$reports/frontend.xml'", text)
        # S1080: the proof excuses only the reports of the parts this push did not run
        self.assertIn('run "enforcement tests ran" python3 scripts/check_invariants.py --ran "$reports" --parts "$parts"\n',
                      text)
        self.assertIn('python3 scripts/run_meta_tests.py --junit "$reports/scripts.xml"\n', text)

    def test_the_manual_ci_can_run_a_milestone_exit(self) -> None:  # S0031, M6
        ci = (REPO / ".github/workflows/ci.yml").read_text()
        self.assertEqual(ci.count("      milestone_exit:\n"), 2)  # workflow_dispatch and workflow_call
        step = ci[ci.index("- name: Invariants"):]
        step = step[:step.index("\n      - ")]
        self.assertIn("FT_MILESTONE_EXIT: ${{ inputs.milestone_exit }}", step)
        self.assertIn("run: python3 scripts/check_invariants.py", step)

    def test_commit_msg_scans_the_message_and_hooks_ignore_replacements(self) -> None:
        hook = REPO / ".githooks/commit-msg"
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertIn('python3 scripts/privacy_scan.py --message "$1" --quiet', hook.read_text())
        for name in ("commit-msg", "pre-commit", "pre-push"):
            self.assertIn("export GIT_NO_REPLACE_OBJECTS=1", (REPO / ".githooks" / name).read_text(), name)

    def test_pre_merge_commit_runs_pre_commit(self) -> None:
        hook = REPO / ".githooks/pre-merge-commit"
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertIn('exec "$(dirname "$0")/pre-commit" "$@"', hook.read_text())


BACKEND_PYTEST = REPO / "backend/.venv/bin/pytest"
VITEST = REPO / "frontend/node_modules/.bin/vitest"


class RunnersRefuseWhatAStaticScanMisses(unittest.TestCase):
    """S0031 verifier R2-1, R2-2: an empty parameter set and `.only` in any spelling fail the run."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @unittest.skipUnless(BACKEND_PYTEST.is_file(), "needs the backend venv (cd backend && uv sync --locked)")
    def test_an_empty_parameter_set_fails_collection(self) -> None:
        for values in ("[]", "[*[]]", "(*(),)", "list()"):
            with self.subTest(values=values):
                (self.dir / "test_e.py").write_text(
                    "import pytest\n\n\n" + "@" + f"pytest.mark.parametrize('x', {values})\ndef test_x(x):\n    pass\n")
                r = subprocess.run([str(BACKEND_PYTEST), "-q", "-c", str(REPO / "backend/pyproject.toml"), "--rootdir",
                                    str(self.dir), str(self.dir / "test_e.py")], capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0, r.stdout)

    @unittest.skipUnless(VITEST.is_file(), "needs the frontend packages (cd frontend && pnpm install --frozen-lockfile)")
    def test_only_in_any_spelling_fails_the_vitest_run_of_the_pre_push_hook(self) -> None:
        for body in ("test('a', { only: true }, () => {})", "test.only('a', () => {})", "describe.only('d', () => { test('a', () => {}) })",
                     "const t = test\nconst { only: solo } = t\nsolo('a', () => {})"):
            with self.subTest(body=body):
                (self.dir / "x.test.js").write_text(body + "\ntest('b', () => {})\n")
                r = subprocess.run([str(VITEST), "run", "--globals", "--root", str(self.dir), "--allowOnly=false"],
                                   cwd=REPO / "frontend", capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0, r.stdout[-400:])
        (self.dir / "x.test.js").write_text("test('a', () => {})\n")
        r = subprocess.run([str(VITEST), "run", "--globals", "--root", str(self.dir), "--allowOnly=false"],
                           cwd=REPO / "frontend", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-400:])

    def test_the_pre_push_vitest_run_refuses_only(self) -> None:
        self.assertIn("node_modules/.bin/vitest run --allowOnly=false", (REPO / ".githooks/pre-push").read_text())

    def test_the_backend_pytest_config_fails_an_empty_parameter_set(self) -> None:
        import tomllib

        cfg = tomllib.loads((REPO / "backend/pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]
        self.assertEqual(cfg.get("empty_parameter_set_mark"), "fail_at_collect")


class ReportsProveTheFileRan(unittest.TestCase):
    """S0105 (BL-0078): the runners' real JUnit reports, read by `check_invariants.py --ran`, name each enforcement
    file, and what the static scan misses fails: a conftest hook that deselects or marks the file's tests, a skip
    reached by string indirection."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def ran(self, files: list[str]) -> list[str]:
        """check_invariants.ran_problems for one enforced invariant naming `files`, with the reports in self.dir."""
        sys.path.insert(0, str(SCRIPTS))
        import check_invariants

        paths = ", ".join(f"`{f}`" for f in files)
        text = f"### INV-01: Ran\n- **Rule:** r\n- **Why:** w\n- **Enforced by:** {paths}\n- **Status:** enforced\n"
        return check_invariants.ran_problems(text, self.dir / "reports", self.dir)

    def put(self, rel: str, text: str) -> None:
        (self.dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / rel).write_text(text)

    @unittest.skipUnless(BACKEND_PYTEST.is_file(), "needs the backend venv (cd backend && uv sync --locked)")
    def test_one_pytest_run_maps_a_file_and_fails_a_deselected_and_a_hook_skipped_one(self) -> None:  # BL-0078
        # one run over three planted files (pytest's start-up is the cost): resolved, since under a symlinked
        # temporary folder pytest names the tests from another root
        backend = (self.dir / "backend").resolve()
        ok, gone, marked, part = (f"backend/tests/platform/test_{n}.py" for n in ("ok", "gone", "marked", "part"))
        body = "import pytest\n\n\nclass TestB:\n    @pytest.mark.parametrize('n', [1, 2])\n    def test_x(self, n):\n        pass\n"
        for rel in (ok, gone, marked):
            self.put(rel, body)
        self.put(part, "def test_inv():\n    assert False\n\n\ndef test_other():\n    pass\n")  # round 1 F1
        self.put("backend/tests/conftest.py", "import pytest\n\n\ndef pytest_collection_modifyitems(config, items):\n"
                 "    items[:] = [i for i in items if 'test_gone' not in i.nodeid and 'test_inv' not in i.nodeid]\n"
                 "    for i in items:\n"
                 "        if 'test_marked' in i.nodeid:\n            i.add_marker(getattr(pytest.mark, 'sk' + 'ip')())\n")
        (self.dir / "reports").mkdir()
        subprocess.run([str(BACKEND_PYTEST), "-q", "-c", str(REPO / "backend/pyproject.toml"), "--rootdir", str(backend),
                        f"--junitxml={self.dir / 'reports/backend.xml'}", "tests"],
                       cwd=backend, capture_output=True, text=True, check=False,
                       env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})  # the venv's plugins: start-up only
        problems = self.ran([ok, gone, marked, part])
        self.assertEqual([p.split(":")[0] for p in problems], [gone, marked, part], problems)  # the classname maps
        self.assertIn("ran no test", problems[0])
        self.assertIn("skipped 2 of 2", problems[1])
        self.assertIn("1 of its 2 tests did not run", problems[2])

    @unittest.skipUnless(VITEST.is_file(), "needs the frontend packages (cd frontend && pnpm install --frozen-lockfile)")
    def test_one_vitest_run_maps_a_file_and_fails_a_skip_by_indirection(self) -> None:  # BL-0078
        front = self.dir / "frontend"
        ok, skipped = "frontend/tests/unit/ok.test.ts", "frontend/tests/unit/later.test.ts"
        self.put(ok, "test('a', () => {})\n")
        self.put(skipped, "const t = test\nt['sk' + 'ip']('a', () => {})\n")
        (self.dir / "reports").mkdir()
        subprocess.run([str(VITEST), "run", "--globals", "--root", str(front), "--allowOnly=false",
                        "--reporter=junit", f"--outputFile.junit={self.dir / 'reports/frontend.xml'}"],
                       cwd=REPO / "frontend", capture_output=True, text=True, check=False)
        problems = self.ran([ok, skipped])
        self.assertEqual([p.split(":")[0] for p in problems], [skipped], problems)



class Floor(unittest.TestCase):
    """S0031 verifier F6: the floor is the commit that started v0.4 from an empty tree, below HEAD."""

    def test_the_floor_is_the_empty_tree_start_of_next(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import check_push

        def git(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)

        self.assertEqual(git("log", "-1", "--format=%s", check_push.FLOOR).stdout.strip(),
                         "next: start v0.4 from an empty tree; .gitignore first")
        self.assertEqual(git("ls-tree", "--name-only", check_push.FLOOR).stdout.split(), [".gitignore"])
        self.assertEqual(git("merge-base", "--is-ancestor", check_push.FLOOR, "HEAD").returncode, 0)

    def test_the_split_ranges_cover_exactly_the_whole_range(self) -> None:  # S0105, BL-0080: how it runs, not what
        sys.path.insert(0, str(SCRIPTS))
        import git_range

        whole = f"{FLOOR()}..{known_tip()}"
        parts = history_parts()
        self.assertEqual(len(parts), HISTORY_PARTS)
        self.assertEqual(parts[0].split("..")[0], FLOOR())
        self.assertEqual(parts[-1].split("..")[1], known_tip())
        for a, b in zip(parts, parts[1:]):
            self.assertEqual(a.split("..")[1], b.split("..")[0])  # contiguous
        self.assertEqual({(x.path, x.mode, x.sha) for p in parts for x in git_range.changed_blobs(p)},
                         {(x.path, x.mode, x.sha) for x in git_range.changed_blobs(whole)})
        self.assertEqual(sorted(m for p in parts for m in git_range.commit_messages(p)),
                         sorted(git_range.commit_messages(whole)))

    def test_each_part_has_exactly_one_scanning_class(self) -> None:  # S0105 part B round 1, F3
        parts = sorted(c.PART for c in _HistoryPart.__subclasses__() if issubclass(c, unittest.TestCase))
        self.assertEqual(parts, list(range(HISTORY_PARTS)))


# S0031 verifier R2-4: the known history from the floor passes the range scan. 796353ab is the commit the round-2
# verifier read; every older finding is in privacy_scan.HISTORY_BASELINE. S0105 (BL-0080): the range is scanned in
# HISTORY_PARTS contiguous parts, one test class each, so the parallel runner spreads them (the whole range was the
# meta-tests' long pole); Floor.test_the_split_ranges_cover_exactly_the_whole_range proves the parts cover exactly
# the same blobs and messages.
HISTORY_PARTS = 3


def known_tip() -> str:
    """796353ab, read in full from git at run time (a full commit name in this file is a 40-hex value the privacy
    scan's entropy rule refuses); an ambiguous or missing name fails the test."""
    return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", "796353ab^{commit}"],
                          capture_output=True, text=True, check=True).stdout.strip()

def FLOOR() -> str:  # noqa: N802 (a constant read from check_push)
    sys.path.insert(0, str(SCRIPTS))
    import check_push

    return check_push.FLOOR


def history_parts() -> list[str]:
    """FLOOR..known_tip() cut at commits of its first-parent line into HISTORY_PARTS contiguous ranges."""
    line = subprocess.run(["git", "-C", str(REPO), "rev-list", "--first-parent", "--reverse", f"{FLOOR()}..{known_tip()}"],
                          capture_output=True, text=True, check=True).stdout.split()
    cuts = [FLOOR()] + [line[len(line) * i // HISTORY_PARTS - 1] for i in range(1, HISTORY_PARTS)] + [known_tip()]
    return [f"{a}..{b}" for a, b in zip(cuts, cuts[1:])]


class _HistoryPart:
    PART = 0

    def test_this_part_of_the_known_history_passes_the_range_scan(self) -> None:
        r = subprocess.run([sys.executable, str(SCRIPTS / "privacy_scan.py"), "--range", history_parts()[self.PART],
                            "--quiet"], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])


class FloorHistoryPart1(_HistoryPart, unittest.TestCase):
    PART = 0


class FloorHistoryPart2(_HistoryPart, unittest.TestCase):
    PART = 1


class FloorHistoryPart3(_HistoryPart, unittest.TestCase):
    PART = 2


if __name__ == "__main__":
    unittest.main()
