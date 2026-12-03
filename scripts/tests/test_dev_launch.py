"""Meta-tests for the dev launcher (S0216, BL-0380; shared-layer.md §8 row 1; INV-24, INV-23, ADR-0072's amendment "git
is never required").

The refusal of the owner's live data folder, and only it, sits beside the folders that must pass (EP-29); the live data
folder is always a fake one here (`FT_LIVE_DATA` and a fake home), never the real one. The end-to-end test starts the
real sidecar, its engine and Vite from this checkout on a synthetic ledger copied in through the product's copy job.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import re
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
import dev_launch  # noqa: E402

BACKEND_PY = REPO / "backend" / ".venv" / "bin" / "python"
ENGINE_PY = REPO / "engine" / ".venv" / "bin" / "python"
HAVE_STACK = BACKEND_PY.is_file() and ENGINE_PY.is_file() and dev_launch.VITE.is_file()
TOKEN = re.compile(r"__FT_SHELL__', \{ value: Object\.freeze\(\{ token: \"([A-Za-z0-9_-]{32,128})\" \}\)")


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
        subprocess.run(["git", "init", "-q", str(under_git)], check=True)  # noqa: S603, S607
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
        ledger = self.top / "main.beancount"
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


class TokenTest(unittest.TestCase):
    """The token is only in the sidecar's and Vite's environments, each under its own variable (ADR-0040, INV-23)."""

    def plan(self) -> dev_launch.Plan:
        root = Path("/nowhere")
        return dev_launch.Plan(root / "ws", root / "main.beancount", root / "a" / "app-local-data", root / "a" / "c",
                               browser=True)

    def test_no_command_line_holds_the_token(self) -> None:
        token = "t" * 43
        plan = self.plan()
        for argv in (dev_launch.sidecar_argv(plan), dev_launch.copy_in_argv(plan)):
            self.assertNotIn(token, " ".join(argv))
        self.assertIn("--port", dev_launch.sidecar_argv(plan))
        self.assertEqual(dev_launch.sidecar_argv(plan)[dev_launch.sidecar_argv(plan).index("--port") + 1], "0")

    def test_each_environment_holds_only_its_own_variable_and_nothing_inherits_one(self) -> None:
        token = "t" * 43
        with mock.patch.dict(os.environ, {"FT_SHELL_TOKEN": "x" * 43, "FT_DEV_SHELL_TOKEN": "y" * 43,
                                          "FT_DEV_SIDECAR_PORT": "1"}):
            side, vite, plain = dev_launch.sidecar_env(token), dev_launch.vite_env(token, 43123), dev_launch._clean_env()
        self.assertEqual([k for k, v in side.items() if token in v], ["FT_SHELL_TOKEN"])
        self.assertEqual([k for k, v in vite.items() if token in v], ["FT_DEV_SHELL_TOKEN"])
        self.assertEqual(vite["FT_DEV_SIDECAR_PORT"], "43123")
        self.assertFalse({"FT_SHELL_TOKEN", "FT_DEV_SHELL_TOKEN", "FT_DEV_SIDECAR_PORT"} & set(plain))
        self.assertNotIn("FT_DEV_SHELL_TOKEN", side)
        self.assertNotIn("FT_SHELL_TOKEN", vite)

    def test_the_variable_names_are_the_plugins_and_the_sidecars(self) -> None:
        plugin = (REPO / "frontend" / "scripts" / "dev-launch.mjs").read_text(encoding="utf-8")
        self.assertIn(f"export const TOKEN_VAR = '{dev_launch.VITE_TOKEN_VAR}'", plugin)
        self.assertIn(f"export const PORT_VAR = '{dev_launch.VITE_PORT_VAR}'", plugin)
        self.assertEqual(dev_launch.SIDECAR_TOKEN_VAR, "FT_SHELL_TOKEN")

    def test_the_page_address_is_loopback_with_no_token_and_never_the_owners_port(self) -> None:
        self.assertEqual(dev_launch.page_url(51234), "http://127.0.0.1:51234/")
        with self.assertRaises(dev_launch.Refused):
            dev_launch.page_url(8001)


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
        assert proc.stdout is not None
        grandchild = int(proc.stdout.readline())
        dev_launch.stop_group(proc)
        self.assertIsNotNone(proc.returncode)
        self.assertTrue(gone(grandchild), "the grandchild in the group was not stopped")
        proc.stdout.close()

    def test_a_child_that_exits_is_named_and_a_living_one_is_not(self) -> None:
        live = dev_launch.spawn([sys.executable, "-c", "import time; time.sleep(600)"])
        dead = dev_launch.spawn([sys.executable, "-c", "pass"])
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
            started.append(proc)
            return proc

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(dev_launch, "spawn", spawn), \
                mock.patch.object(dev_launch.harness, "read_handshake", return_value=(43123, "v")), \
                mock.patch.object(dev_launch.harness, "probe"), \
                mock.patch.object(dev_launch.VitePump, "port", return_value=43124), \
                mock.patch.object(dev_launch, "vite_argv", return_value=["node"]):
            plan = dev_launch.Plan(Path(tmp) / "ws", None, Path(tmp) / "a" / "d", Path(tmp) / "a" / "c", browser=False)
            threading.Timer(0.5, lambda: os.killpg(started[1].pid, signal.SIGKILL)).start()
            self.assertEqual(dev_launch.run(plan, out=out), 1)
        self.assertIn("Vite stopped by itself", out.getvalue())
        self.assertTrue(all(p.poll() is not None for p in started))
        for p in started:
            assert p.stdout is not None
            p.stdout.close()


def get(port: int, path: str, headers: dict[str, str], method: str = "GET", body: bytes | None = None
        ) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def closed(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def tree(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
            for p in sorted(folder.rglob("*"))}


LEDGER = (
    'option "operating_currency" "USD"\n\n'
    "2024-01-01 open Assets:Bank:Checking USD\n"
    "2024-01-01 open Expenses:Food USD\n\n"
    '2024-01-05 * "Grocer" "Weekly shop"\n'
    "  Expenses:Food          12.50 USD\n"
    "  Assets:Bank:Checking\n"
)


@unittest.skipUnless(HAVE_STACK, "needs backend/.venv, engine/.venv and frontend/node_modules")
class EndToEndTest(FakeLiveMixin):
    """`--from-ledger` then the app, as the owner runs it, on a synthetic ledger in temp folders."""

    def test_copy_in_then_the_app_through_vite_then_a_clean_stop(self) -> None:
        source_dir = self.top / "books"
        source_dir.mkdir()
        (source_dir / "main.beancount").write_text(LEDGER, encoding="utf-8")
        before = tree(source_dir)
        workspace, app = self.top / "ws-v04", self.top / "app"
        log_path = self.top / "launcher.out"
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(  # noqa: S603
                [sys.executable, str(REPO / "scripts" / "dev_launch.py"), "--from-ledger",
                 str(source_dir / "main.beancount"), "--workspace", str(workspace), "--app-dir", str(app),
                 "--no-browser"],
                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, text=True,
                # Node would leave its compile cache in the run's temp folder (BL-0346's check); the owner's runs keep it
                env={**os.environ, "NODE_DISABLE_COMPILE_CACHE": "1"})
        try:
            vite_port, side_port = self.wait_running(proc, log_path)
            # The copy: through the job (its manifest, a lineage id), the source and its folder unchanged
            manifest = json.loads((workspace / ".finzytrack" / "workspace.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["ledger"], {"root": "main.beancount"})
            self.assertEqual((workspace / "main.beancount").read_text(encoding="utf-8"), LEDGER)
            self.assertEqual(tree(source_dir), before)
            # The page holds the token, put there by the plugin; nothing else gives it out
            status, _, page = get(vite_port, "/", {})
            self.assertEqual(status, 200)
            m = TOKEN.search(page.decode())
            self.assertIsNotNone(m, page[:400])
            assert m is not None
            token = m.group(1)
            auth = {"X-FT-Token": token}
            # /health, /api and /mcp reach the sidecar through Vite's proxy
            status, _, body = get(vite_port, "/health", auth)
            self.assertEqual((status, json.loads(body)["data"]["status"]), (200, "ok"))
            status, _, body = get(vite_port, "/api/boot", auth)
            self.assertEqual(status, 200)
            self.assertIn("app", json.loads(body)["data"])
            status, headers, body = get(vite_port, "/mcp", {**auth, "Content-Type": "application/json"}, "POST", b"{}")
            self.assertIn("application/json", headers.get("content-type", ""), "/mcp was served by Vite, not proxied")
            self.assertIn("error", json.loads(body))
            # The sidecar's gate still decides: no token, refused
            status, _, body = get(vite_port, "/api/boot", {})
            self.assertEqual((status, json.loads(body)["error"]["code"]), (403, "CALLER_NOT_ALLOWED"))
            # Vite's own guards: a foreign Host refused (allowedHosts default), no CORS for another origin
            status, _, _ = get(vite_port, "/", {"Host": "evil.example"})
            self.assertEqual(status, 403)
            status, headers, _ = get(vite_port, "/", {"Origin": "http://localhost:9999"})
            self.assertNotIn("access-control-allow-origin", headers)
        except BaseException:
            proc.kill()
            raise
        finally:
            if proc.poll() is None:
                os.kill(proc.pid, signal.SIGINT)  # Ctrl-C
            code = proc.wait(timeout=120)
        self.assertEqual(code, 0, log_path.read_text(encoding="utf-8")[-2000:])
        self.assertTrue(closed(vite_port) and closed(side_port), "a child still listens after the stop")
        # The token in no output line and no log file
        self.assertNotIn(token, log_path.read_text(encoding="utf-8"))
        for f in app.rglob("*"):
            if f.is_file() and f.suffix in (".jsonl", ".log", ".txt", ".json"):
                self.assertNotIn(token, f.read_text(encoding="utf-8", errors="replace"), f)
        self.assertEqual(tree(source_dir), before)

    def wait_running(self, proc: subprocess.Popen[str], log: Path, timeout: float = 300.0) -> tuple[int, int]:
        ready = re.compile(r"running at http://127\.0\.0\.1:(\d+)/ \(backend on port (\d+)\)")
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            m = ready.search(log.read_text(encoding="utf-8"))
            if m:
                return int(m.group(1)), int(m.group(2))
            if proc.poll() is not None:
                self.fail(f"the launcher exited ({proc.returncode}): {log.read_text(encoding='utf-8')[-2000:]}")
            threading.Event().wait(0.1)
        self.fail(f"not running after {timeout} s: {log.read_text(encoding='utf-8')[-2000:]}")


if __name__ == "__main__":
    unittest.main()
