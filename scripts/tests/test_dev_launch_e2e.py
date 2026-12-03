"""End-to-end test of the dev launcher (S0216, BL-0380; shared-layer.md §8 row 1): the real sidecar, its engine and Vite
from this checkout, on a synthetic ledger copied in through the product's copy job, in temp folders with a fake live
data folder. Kept apart from `test_dev_launch.py`, which INV-24 names and which therefore skips nothing: this file
skips when the venvs or `frontend/node_modules` are missing (CI's repo-checks job has no Node)."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import dev_launch  # noqa: E402
from test_dev_launch import FakeLiveMixin, gone  # noqa: E402

BACKEND_PY = REPO / "backend" / ".venv" / "bin" / "python"
ENGINE_PY = REPO / "engine" / ".venv" / "bin" / "python"
HAVE_STACK = BACKEND_PY.is_file() and ENGINE_PY.is_file() and dev_launch.VITE.is_file()
TOKEN = re.compile(r"__FT_SHELL__', \{ value: Object\.freeze\(\{ token: \"([A-Za-z0-9_-]{32,128})\" \}\)")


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


def descendants(pid: int) -> list[int]:
    """Every process below `pid` now, by parent links (`ps`), the sidecar's engine and Vite's helpers included."""
    rows = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True).stdout  # noqa: S607
    parent = {int(a): int(b) for a, b in (r.split() for r in rows.splitlines() if r.strip())}
    found: set[int] = set()
    frontier = {pid}
    while frontier:
        frontier = {child for child, par in parent.items() if par in frontier} - found
        found |= frontier
    return sorted(found)


def kill_groups(pids: list[int]) -> None:
    """Cleanup for the children a test recorded: any still alive (orphaned by a launcher that failed) is SIGKILLed by
    its own process group, never the test's own group."""
    own = os.getpgid(0)
    for pid in pids:
        try:
            group = os.getpgid(pid)
            if group != own:
                os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass


def reap_tree(proc: subprocess.Popen[str]) -> None:
    """Cleanup for the launcher a test started: every process below it is SIGKILLed by its process group (the sidecar,
    its engine and Vite each lead one), then the launcher's own group; only processes this test started are touched."""
    own = os.getpgid(0)
    for pid in descendants(proc.pid) if proc.poll() is None else []:
        try:
            group = os.getpgid(pid)
        except ProcessLookupError:
            continue
        if group != own:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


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
        self.addCleanup(reap_tree, proc)
        try:
            vite_port, side_port = self.wait_running(proc, log_path)
            # The copy: through the job (its manifest, a lineage id), the source and its folder unchanged
            manifest = json.loads((workspace / ".finzytrack" / "workspace.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["ledger"], {"root": "main.beancount"})
            self.assertEqual((workspace / "main.beancount").read_text(encoding="utf-8"), LEDGER)
            self.assertEqual(tree(source_dir), before)
            # The page holds the token, put there by the plugin, for any loopback client (the stated limit, F1)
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
            kids = descendants(proc.pid)
            self.addCleanup(kill_groups, kids)
        finally:
            if proc.poll() is None:
                os.kill(proc.pid, signal.SIGINT)  # Ctrl-C
            code = proc.wait(timeout=120)
        self.assertEqual(code, 0, log_path.read_text(encoding="utf-8")[-2000:])
        self.assertTrue(closed(vite_port) and closed(side_port), "a child still listens after the stop")
        self.assertEqual([k for k in kids if not gone(k)], [], "a child of the launcher outlived it")
        # The token in no output line and no log file
        self.assertNotIn(token, log_path.read_text(encoding="utf-8"))
        for f in app.rglob("*"):
            if f.is_file() and f.suffix in (".jsonl", ".log", ".txt", ".json"):
                self.assertNotIn(token, f.read_text(encoding="utf-8", errors="replace"), f)
        self.assertEqual(tree(source_dir), before)

    def start(self, stdout: object) -> subprocess.Popen[str]:
        books = self.top / "books"
        books.mkdir()
        (books / "main.beancount").write_text(LEDGER, encoding="utf-8")
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, str(REPO / "scripts" / "dev_launch.py"), "--from-ledger", str(books / "main.beancount"),
             "--workspace", str(self.top / "ws"), "--app-dir", str(self.top / "app"), "--no-browser"],
            stdout=stdout, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, text=True,
            env={**os.environ, "NODE_DISABLE_COMPILE_CACHE": "1"})
        self.addCleanup(reap_tree, proc)
        return proc

    def assert_all_stopped(self, ports: tuple[int, int], kids: list[int]) -> None:
        self.assertTrue(all(closed(p) for p in ports), "a child still listens after the stop")
        self.assertEqual([k for k in kids if not gone(k)], [], "a child of the launcher outlived it")

    def test_sigterm_stops_every_child(self) -> None:
        log_path = self.top / "launcher.out"
        with log_path.open("w", encoding="utf-8") as log:
            proc = self.start(log)
        try:
            ports = self.wait_running(proc, log_path)
            kids = descendants(proc.pid)
            self.addCleanup(kill_groups, kids)
        finally:
            if proc.poll() is None:
                os.kill(proc.pid, signal.SIGTERM)
            code = proc.wait(timeout=120)
        self.assertEqual(code, 0, log_path.read_text(encoding="utf-8")[-2000:])
        self.assertIn("dev_launch: stopped", log_path.read_text(encoding="utf-8"))
        self.assert_all_stopped(ports, kids)

    def test_a_closed_terminal_stops_every_child(self) -> None:
        """S0216 round 1, F2 (the verifier's repro): the launcher's output on a terminal that is gone, then SIGHUP, as
        when its window is closed. Every write fails from then on; the children still stop."""
        import pty

        master, slave = pty.openpty()
        try:
            proc = self.start(slave)
        finally:
            os.close(slave)
        text, ports = "", None
        end = time.monotonic() + 300
        ready = re.compile(r"127\.0\.0\.1:(\d+)/ \(backend on port (\d+)\)")
        try:
            while ports is None and time.monotonic() < end and proc.poll() is None:
                try:
                    text += os.read(master, 4096).decode(errors="replace")
                except OSError:
                    break
                m = ready.search(text)
                if m:
                    ports = (int(m.group(1)), int(m.group(2)))
            self.assertIsNotNone(ports, text[-2000:])
            assert ports is not None
            kids = descendants(proc.pid)
            self.addCleanup(kill_groups, kids)
        finally:
            os.close(master)  # the terminal window goes away
            if proc.poll() is None:
                os.kill(proc.pid, signal.SIGHUP)
            code = proc.wait(timeout=120)
        self.assertEqual(code, 0)
        self.assert_all_stopped(ports, kids)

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
