"""Meta-tests for the dev launcher (S0216, BL-0380; shared-layer.md §8 row 1; INV-24, INV-23, ADR-0072's amendment "git
is never required").

The refusal of the owner's live data folder, and only it, sits beside the folders that must pass (EP-29); the live data
folder is always a fake one here (`FT_LIVE_DATA` and a fake home), never the real one. INV-24 names this file, so
nothing here skips; the end-to-end tests (the real sidecar, engine and Vite) are `test_dev_launch_e2e.py`.
"""

from __future__ import annotations

import io
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "scripts" / "oracle"))

import copies  # noqa: E402
import git_env  # noqa: E402
import dev_launch  # noqa: E402



class FakeLiveMixin(unittest.TestCase):
    """A fake live data folder (through `FT_LIVE_DATA`) and a fake home (so the default under home is a fake too)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        top = Path(self.tmp.name).resolve()
        self.top = top
        self.live, self.home, self.legacy = top / "live", top / "home", top / "legacy"
        for d in (self.live, self.home, self.legacy):
            d.mkdir()
        self.old = {k: os.environ.get(k) for k in ("FT_LIVE_DATA", "FT_LEGACY_ROOT")}
        os.environ.update({"FT_LIVE_DATA": str(self.live), "FT_LEGACY_ROOT": str(self.legacy)})
        patcher = mock.patch.object(copies, "_homes", lambda: [self.home])
        patcher.start()
        self.addCleanup(patcher.stop)
        # The default live folder under the (fake) home, by the guard's own list: no folder name written here
        [self.home_live] = [r for r, why in copies._forbidden_roots() if why == copies.LIVE_DATA and r.parent == self.home]
        self.home_live.mkdir()

    def tearDown(self) -> None:
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()


class RefuseLiveDataTest(FakeLiveMixin):
    def test_the_live_folder_a_folder_inside_and_a_folder_around_it_are_refused(self) -> None:
        for live in (self.live, self.home_live):
            inside = live / "data" / "ledgers"
            inside.mkdir(parents=True)
            for bad in (live, inside, live / "not-yet-made", live.parent):
                with self.subTest(bad=bad):
                    self.assertIsNotNone(copies.refuse_live_data(bad))

    def test_a_link_to_it_and_another_case_are_refused(self) -> None:
        link = self.top / "link"
        link.symlink_to(self.live)
        self.assertIsNotNone(copies.refuse_live_data(link))
        self.assertIsNotNone(copies.refuse_live_data(link / "sub"))
        self.assertIsNotNone(copies.refuse_live_data(Path(str(self.live).upper())))
        self.assertIsNotNone(copies.refuse_live_data(Path(str(self.home_live / "x").swapcase())))

    def test_only_it_a_plain_folder_a_folder_under_git_a_non_git_folder_the_repo_and_the_legacy_worktree_pass(
        self,
    ) -> None:
        plain, under_git = self.top / "plain", self.top / "under-git"
        plain.mkdir()
        under_git.mkdir()
        subprocess.run(["git", "init", "-q", str(under_git)], check=True, env=git_env.isolated())  # noqa: S603, S607
        for ok in (plain, under_git, under_git / "books", self.top / "new", self.legacy, copies.REPO, self.home / "x"):
            with self.subTest(ok=ok):
                self.assertIsNone(copies.refuse_live_data(ok))

    def test_git_is_never_run_or_read(self) -> None:
        plain = self.top / "plain"
        (plain / ".finzytrack").mkdir(parents=True)
        (plain / ".finzytrack" / "workspace.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(subprocess, "run") as run, mock.patch.object(subprocess, "Popen") as popen, \
                mock.patch.object(dev_launch.harness, "require_backend_python"), \
                mock.patch.object(dev_launch.shutil, "which", return_value="/bin/node"), \
                mock.patch.object(dev_launch, "VITE", Path(__file__)):
            plan = dev_launch.make_plan(
                dev_launch.parse(["--workspace", str(plain), "--app-dir", str(self.top / "app")]))
        self.assertEqual(plan.workspace, plain)
        run.assert_not_called()
        popen.assert_not_called()


class PlanTest(FakeLiveMixin):
    def workspace(self, name: str = "ws") -> Path:
        ws = self.top / name
        (ws / ".finzytrack").mkdir(parents=True)
        (ws / ".finzytrack" / "workspace.json").write_text("{}", encoding="utf-8")
        return ws

    def refused(self, argv: list[str]) -> str:
        err = io.StringIO()
        with mock.patch.object(subprocess, "Popen") as popen, mock.patch.object(sys, "stderr", err):
            self.assertEqual(dev_launch.main(argv), 2)
        popen.assert_not_called()  # refused before anything starts
        return err.getvalue()

    def test_a_workspace_or_an_app_dir_at_in_or_around_the_live_folder_is_refused_before_anything_starts(self) -> None:
        ws = self.workspace()
        ledger = self.top / "main.beancount"
        ledger.write_text("", encoding="utf-8")
        app = ["--app-dir", str(self.top / "app")]
        for argv in (["--workspace", str(self.live), *app],
                     ["--workspace", str(self.live / "ws"), *app],
                     ["--workspace", str(self.top), *app],
                     ["--from-ledger", str(ledger), "--workspace", str(self.home_live / "new"), *app],
                     ["--workspace", str(ws), "--app-dir", str(self.live / "app")],
                     ["--workspace", str(ws), "--app-dir", str(self.top)]):
            with self.subTest(argv=argv):
                self.assertIn("live data folder", self.refused(argv))

    def test_a_source_ledger_in_the_live_folder_is_read_not_refused(self) -> None:
        # The copy job only reads it (INV-26); the owner's ledger is the point of the copy-in
        ledger = self.live / "main.beancount"
        ledger.write_text("", encoding="utf-8")
        with mock.patch.object(dev_launch.harness, "require_backend_python"), \
                mock.patch.object(dev_launch.shutil, "which", return_value="/bin/node"), \
                mock.patch.object(dev_launch, "VITE", Path(__file__)):
            plan = dev_launch.make_plan(dev_launch.parse(
                ["--from-ledger", str(ledger), "--workspace", str(self.top / "new"), "--app-dir", str(self.top / "a")]))
        self.assertEqual(plan.from_ledger, ledger)

    def test_a_folder_that_is_not_a_workspace_is_refused_with_the_copy_in_command(self) -> None:
        plain = self.top / "plain"
        plain.mkdir()
        self.assertIn("--from-ledger", self.refused(["--workspace", str(plain), "--app-dir", str(self.top / "a")]))

    def test_the_copy_in_needs_a_file_and_a_new_or_empty_folder(self) -> None:
        (self.top / "books").mkdir()
        ledger = self.top / "books" / "main.beancount"
        ledger.write_text("", encoding="utf-8")
        full = self.top / "full"
        full.mkdir()
        (full / "x").write_text("", encoding="utf-8")
        app = ["--app-dir", str(self.top / "a")]
        self.assertIn("is not a file", self.refused(["--from-ledger", str(self.top), "--workspace", str(self.top / "n"),
                                                     *app]))
        self.assertIn("not an empty folder", self.refused(["--from-ledger", str(ledger), "--workspace", str(full),
                                                           *app]))
        self.assertIn("without --from-ledger", self.refused(["--from-ledger", str(ledger), "--workspace",
                                                             str(self.workspace()), *app]))


class SourceFolderTest(FakeLiveMixin):
    """S0216 round 1, F3 (the verifier's proposed test, widened): the ledger's folder is only read, so a new workspace
    at, inside or around it is refused before anything starts."""

    refused = PlanTest.refused

    def test_a_new_workspace_at_inside_or_around_the_ledgers_folder_is_refused_before_anything_starts(self) -> None:
        books = self.top / "books"
        books.mkdir()
        (books / "main.beancount").write_text("", encoding="utf-8")
        link = self.top / "books-link"
        link.symlink_to(books)
        empty_parent = self.top / "outer"
        (empty_parent / "books").mkdir(parents=True)
        (empty_parent / "books" / "main.beancount").write_text("", encoding="utf-8")
        for source, workspace in ((books / "main.beancount", books / "v04"),
                                  (books / "main.beancount", books / "deep" / "v04"),
                                  (books / "main.beancount", link / "v04"),
                                  (books / "main.beancount", Path(str(books).upper()) / "v04"),
                                  (link / "main.beancount", books / "v04")):
            with self.subTest(workspace=workspace):
                err = self.refused(["--from-ledger", str(source), "--workspace", str(workspace),
                                    "--app-dir", str(self.top / "a")])
                self.assertIn("your ledger's folder", err)
        # around it: a folder that contains the ledger's folder (refused before the empty-folder check could)
        err = self.refused(["--from-ledger", str(empty_parent / "books" / "main.beancount"), "--workspace",
                            str(empty_parent), "--app-dir", str(self.top / "a")])
        self.assertIn("your ledger's folder", err)

    def test_a_ledger_file_reached_through_a_link_keeps_its_real_folder_out(self) -> None:
        """S0216 round 2, F-R2-1 (the verifier's repro): the folder is the file's own, through a link to the file."""
        books, elsewhere = self.top / "books", self.top / "elsewhere"
        books.mkdir()
        elsewhere.mkdir()
        (books / "main.beancount").write_text("", encoding="utf-8")
        (elsewhere / "main.beancount").symlink_to(books / "main.beancount")
        err = self.refused(["--from-ledger", str(elsewhere / "main.beancount"), "--workspace", str(books / "v04"),
                            "--app-dir", str(self.top / "a")])
        self.assertIn("your ledger's folder", err)

    @unittest.skipUnless(sys.platform == "darwin", "macOS firmlink spelling")
    def test_the_firmlink_spelling_and_dot_dot_are_the_same_folder(self) -> None:
        """S0216 round 2, F-R2-3 (the verifier's repro D)."""
        # Under a folder of its own, so the folder around it holds no (fake) live folder, whose refusal comes first
        books = self.top / "outer" / "books"
        books.mkdir(parents=True)
        (books / "main.beancount").write_text("", encoding="utf-8")
        data = Path(str(Path("/", "System", "Volumes", "Data")) + os.path.realpath(books))
        for ws in (data / "v04", self.top / "outer" / "x" / ".." / "books" / "v04", data.parent):
            with self.subTest(ws=ws):
                err = self.refused(["--from-ledger", str(books / "main.beancount"), "--workspace", str(ws),
                                    "--app-dir", str(self.top / "a")])
                self.assertIn("your ledger's folder", err)

    def test_a_sibling_folder_is_accepted(self) -> None:
        books = self.top / "books"
        books.mkdir()
        (books / "main.beancount").write_text("", encoding="utf-8")
        with mock.patch.object(dev_launch.harness, "require_backend_python"), \
                mock.patch.object(dev_launch.shutil, "which", return_value="/bin/node"), \
                mock.patch.object(dev_launch, "VITE", Path(__file__)):
            plan = dev_launch.make_plan(dev_launch.parse(
                ["--from-ledger", str(books / "main.beancount"), "--workspace", str(self.top / "books-v04"),
                 "--app-dir", str(self.top / "a")]))
        self.assertEqual(plan.workspace, self.top / "books-v04")


class TokenTest(unittest.TestCase):
    """The token is only in the sidecar's and Vite's environments, each under its own variable (ADR-0040, INV-23)."""

    def plan(self) -> dev_launch.Plan:
        root = Path("/nowhere")
        return dev_launch.Plan(root / "ws", root / "main.beancount", root / "a" / "app-local-data", root / "a" / "c",
                               browser=True)

    def test_no_command_line_holds_the_token(self) -> None:
        token = "t" * 43
        plan = self.plan()
        for argv in (dev_launch.sidecar_argv(plan, 51234), dev_launch.copy_in_argv(plan)):
            self.assertNotIn(token, " ".join(argv))
        side = dev_launch.sidecar_argv(plan, 51234)
        self.assertIn("--port", side)
        self.assertEqual(side[side.index("--port") + 1], "0")

    def test_each_environment_holds_only_its_own_variable_and_nothing_inherits_one(self) -> None:
        token = "t" * 43
        with mock.patch.dict(os.environ, {"FT_SHELL_TOKEN": "x" * 43, "FT_DEV_SHELL_TOKEN": "y" * 43,
                                          "FT_DEV_SIDECAR_PORT": "1"}):
            side, vite, plain = (
                dev_launch.sidecar_env(token), dev_launch.vite_env(token, 43123, 51234), dev_launch._clean_env())
        self.assertEqual([k for k, v in side.items() if token in v], ["FT_SHELL_TOKEN"])
        self.assertEqual([k for k, v in vite.items() if token in v], ["FT_DEV_SHELL_TOKEN"])
        self.assertEqual(vite["FT_DEV_SIDECAR_PORT"], "43123")
        self.assertEqual(vite["FT_DEV_VITE_PORT"], "51234")
        self.assertFalse({"FT_SHELL_TOKEN", "FT_DEV_SHELL_TOKEN", "FT_DEV_SIDECAR_PORT", "FT_DEV_VITE_PORT"} & set(plain))
        self.assertNotIn("FT_DEV_SHELL_TOKEN", side)
        self.assertNotIn("FT_SHELL_TOKEN", vite)

    def test_the_variable_names_are_the_plugins_and_the_sidecars(self) -> None:
        plugin = (REPO / "frontend" / "scripts" / "dev-launch.mjs").read_text(encoding="utf-8")
        self.assertIn(f"export const TOKEN_VAR = '{dev_launch.VITE_TOKEN_VAR}'", plugin)
        self.assertIn(f"export const PORT_VAR = '{dev_launch.VITE_PORT_VAR}'", plugin)
        self.assertIn(f"export const UI_PORT_VAR = '{dev_launch.VITE_UI_PORT_VAR}'", plugin)
        self.assertEqual(dev_launch.SIDECAR_TOKEN_VAR, "FT_SHELL_TOKEN")

    def test_the_sidecar_is_told_the_pages_origin_s0253(self) -> None:
        """BL-0411: the change links an apply answers are made under the page's origin, `--ui-origin`."""
        side = dev_launch.sidecar_argv(self.plan(), 51234)
        self.assertEqual(side[side.index("--ui-origin") + 1], "http://127.0.0.1:51234")
        self.assertEqual(dev_launch.page_url(51234), side[side.index("--ui-origin") + 1] + "/")
        with self.assertRaises(dev_launch.Refused):
            dev_launch.sidecar_argv(self.plan(), 8001)

    def test_the_pages_port_is_picked_by_the_system_on_loopback_and_free_s0253(self) -> None:
        port = dev_launch.free_port()
        self.assertGreater(port, 1024)
        self.assertNotEqual(port, 8001)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", port))  # nothing holds it: Vite can listen on it

    def test_the_page_address_is_loopback_with_no_token_and_never_the_owners_port(self) -> None:
        self.assertEqual(dev_launch.page_url(51234), "http://127.0.0.1:51234/")
        with self.assertRaises(dev_launch.Refused):
            dev_launch.page_url(8001)


def reap_group(proc: subprocess.Popen[str]) -> None:
    """Cleanup for a helper the test started in a process group of its own: SIGKILL to its group (its own children
    included) while the leader is unreaped, then reap it, so no helper outlives a test, even a failed or hung one."""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()
    for pipe in (proc.stdout, proc.stderr):
        if pipe is not None:
            pipe.close()


def sleeper_with_grandchild() -> list[str]:
    """A process that starts a grandchild in its own group, prints the grandchild's pid, and sleeps."""
    code = ("import subprocess,sys,time\n"
            "g=subprocess.Popen([sys.executable,'-c','import time; time.sleep(600)'])\n"
            "print(g.pid,flush=True)\ntime.sleep(600)\n")
    return [sys.executable, "-c", code]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def gone(pid: int, timeout: float = 20.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end and alive(pid):
        threading.Event().wait(0.05)
    return not alive(pid)


class ProcessTest(unittest.TestCase):
    def test_stop_group_ends_the_child_and_its_own_children(self) -> None:
        proc = dev_launch.spawn(sleeper_with_grandchild(), stdout=subprocess.PIPE)
        self.addCleanup(reap_group, proc)
        assert proc.stdout is not None
        grandchild = int(proc.stdout.readline())
        dev_launch.stop_group(proc)
        self.assertIsNotNone(proc.returncode)
        self.assertTrue(gone(grandchild), "the grandchild in the group was not stopped")
        proc.stdout.close()

    def test_a_child_that_exits_is_named_and_a_living_one_is_not(self) -> None:
        live = dev_launch.spawn([sys.executable, "-c", "import time; time.sleep(600)"])
        self.addCleanup(reap_group, live)
        dead = dev_launch.spawn([sys.executable, "-c", "pass"])
        self.addCleanup(reap_group, dead)
        try:
            self.assertEqual(dev_launch.watch({"the backend": live, "Vite": dead}, tick=0.05), "Vite")
        finally:
            dev_launch.stop_group(live)
            dead.wait()

    def test_a_child_that_exits_stops_the_other_and_the_launcher_says_so(self) -> None:
        """`run` with a sidecar that answers and a Vite that dies at once: exit 1, the sidecar stopped."""
        out = io.StringIO()
        started: list[subprocess.Popen[str]] = []
        real_spawn = dev_launch.spawn

        def spawn(argv: list[str], **kwargs: object) -> subprocess.Popen[str]:
            proc = real_spawn([sys.executable, "-c", "import time; time.sleep(600)"], stdout=subprocess.PIPE)
            self.addCleanup(reap_group, proc)
            started.append(proc)
            return proc

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dev_launch, "spawn", spawn), \
                mock.patch.object(dev_launch.harness, "read_handshake", return_value=(43123, "v")), \
                mock.patch.object(dev_launch.harness, "probe"), \
                mock.patch.object(dev_launch.Pump, "port", return_value=43124), \
                mock.patch.object(dev_launch, "free_port", return_value=43124), \
                mock.patch.object(dev_launch, "vite_argv", return_value=["node"]):
            plan = dev_launch.Plan(Path(tmp) / "ws", None, Path(tmp) / "a" / "d", Path(tmp) / "a" / "c", browser=False)
            threading.Timer(0.5, lambda: os.killpg(started[1].pid, signal.SIGKILL)).start()
            self.assertEqual(dev_launch.run(plan, out=out), 1)
        self.assertIn("Vite stopped by itself", out.getvalue())
        self.assertTrue(all(p.poll() is not None for p in started))
        for p in started:
            assert p.stdout is not None
            p.stdout.close()


    def test_a_vite_on_another_port_than_the_sidecar_was_told_is_refused_and_both_stop_s0253(self) -> None:
        """The links the sidecar makes must name the page: a Vite listening elsewhere is refused, never served."""
        started: list[subprocess.Popen[str]] = []
        real_spawn = dev_launch.spawn
        told: list[list[str]] = []

        def spawn(argv: list[str], **kwargs: object) -> subprocess.Popen[str]:
            told.append(argv)
            proc = real_spawn([sys.executable, "-c", "import time; time.sleep(600)"], stdout=subprocess.PIPE)
            self.addCleanup(reap_group, proc)
            started.append(proc)
            return proc

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dev_launch, "spawn", spawn), \
                mock.patch.object(dev_launch.harness, "read_handshake", return_value=(43123, "v")), \
                mock.patch.object(dev_launch.harness, "probe"), \
                mock.patch.object(dev_launch.Pump, "port", return_value=43125), \
                mock.patch.object(dev_launch, "free_port", return_value=43124), \
                mock.patch.object(dev_launch, "vite_argv", return_value=["node"]):
            plan = dev_launch.Plan(Path(tmp) / "ws", None, Path(tmp) / "a" / "d", Path(tmp) / "a" / "c", browser=False)
            with self.assertRaises(dev_launch.Refused):
                dev_launch.run(plan, out=io.StringIO())
        self.assertEqual(told[0][told[0].index("--ui-origin") + 1], "http://127.0.0.1:43124")
        self.assertTrue(all(p.poll() is not None for p in started))
        for p in started:
            assert p.stdout is not None
            p.stdout.close()


class SecondInterruptTest(unittest.TestCase):
    def test_a_signal_while_a_child_starts_is_raised_once_the_child_is_recorded(self) -> None:
        """S0216 round 2, F-R2-5: the window between the child's start and its place in the run's list."""
        kids: dict[str, subprocess.Popen[str]] = {}
        real_spawn = dev_launch.spawn

        def spawn(argv: list[str], **kwargs: object) -> subprocess.Popen[str]:
            proc = real_spawn([sys.executable, "-c", "import time; time.sleep(600)"])
            self.addCleanup(reap_group, proc)
            os.kill(os.getpid(), signal.SIGINT)  # handled at once, inside the window
            return proc

        old = signal.signal(signal.SIGINT, dev_launch._on_stop_signal)
        try:
            with mock.patch.object(dev_launch, "spawn", spawn), self.assertRaises(KeyboardInterrupt):
                dev_launch.spawn_into(kids, "sidecar", ["x"])
        finally:
            signal.signal(signal.SIGINT, old)
        self.assertIn("sidecar", kids)
        dev_launch.stop_sidecar(kids["sidecar"], io.StringIO())
        # The child got no blocked signals from the launcher: SIGTERM ended it
        self.assertEqual(kids["sidecar"].returncode, -signal.SIGTERM)

    def test_an_interrupt_during_the_vite_kill_still_stops_the_sidecar(self) -> None:
        """S0216 round 2, F-R2-5 (the verifier's repro): a further interrupt that lands inside the stop (here right
        after Vite's stop) never leaves the sidecar running."""
        started: list[subprocess.Popen[str]] = []

        def spawn(argv: list[str], **kwargs: object) -> subprocess.Popen[str]:
            p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],  # noqa: S603
                                 start_new_session=True, text=True, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
            started.append(p)
            self.addCleanup(reap_group, p)
            return p

        real_stop_vite = dev_launch.stop_vite

        def stop_vite(proc: subprocess.Popen[str]) -> None:
            real_stop_vite(proc)
            raise KeyboardInterrupt  # the next Ctrl-C or SIGHUP lands right here

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dev_launch, "spawn", spawn), \
                mock.patch.object(dev_launch, "stop_vite", stop_vite), \
                mock.patch.object(dev_launch.harness, "read_handshake", return_value=(43123, "v")), \
                mock.patch.object(dev_launch.harness, "probe"), \
                mock.patch.object(dev_launch.Pump, "port", return_value=43124), \
                mock.patch.object(dev_launch, "free_port", return_value=43124), \
                mock.patch.object(dev_launch, "vite_argv", return_value=["node"]), \
                mock.patch.object(dev_launch, "watch", side_effect=KeyboardInterrupt):
            plan = dev_launch.Plan(Path(tmp) / "ws", None, Path(tmp) / "a" / "d", Path(tmp) / "a" / "c", browser=False)
            self.assertEqual(dev_launch.run(plan, out=io.StringIO()), 0)
        alive = [p for p in started if p.poll() is None]
        for p in started:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            assert p.stdout is not None
            p.stdout.close()
        self.assertEqual(alive, [], "a child outlived the launcher's stop")

    def test_a_second_ctrl_c_ends_a_slow_sidecar_at_once(self) -> None:
        """A sidecar that does not end on SIGTERM (here: one that ignores it) is ended at once by a second Ctrl-C."""
        code = "import signal,sys,time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('up',flush=True)\ntime.sleep(600)\n"
        proc = dev_launch.spawn([sys.executable, "-c", code], stdout=subprocess.PIPE)
        self.addCleanup(reap_group, proc)
        assert proc.stdout is not None
        proc.stdout.readline()
        out = io.StringIO()
        timer = threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGINT))
        timer.start()
        try:
            dev_launch.stop_sidecar(proc, out)
        finally:
            timer.cancel()
            proc.stdout.close()
        self.assertEqual(proc.returncode, -signal.SIGKILL)
        self.assertIn("stopped the backend at once", out.getvalue())

    def test_writes_to_a_closed_output_never_raise(self) -> None:
        class Dead(io.StringIO):
            def write(self, s: str) -> int:
                raise OSError(5, "Input/output error")

        with mock.patch.object(dev_launch, "_detach_terminal") as detach:
            dev_launch.say(Dead(), "x\n")
        detach.assert_called_once()


if __name__ == "__main__":
    unittest.main()
