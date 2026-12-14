#!/usr/bin/env python3
"""Measure what the agents' freshness check costs an agent's ledger read (S0248, BL-0392; shared-layer §4.5).

usage (cwd = backend/):
    .venv/bin/python scripts/measure_agent_freshness.py [--size demo|5k|54k] [--calls 30]

Everything happens in a fresh temp folder (honours TMPDIR) on an OS-assigned loopback port (INV-24): the script
generates the demo ledger at the given size, makes it a workspace, starts the sidecar on it with its engine from
`../engine/.venv` and agents allowed (`agents.json` in its own temp app folder), waits for the open, then calls, one
after another, `--calls` times each:
- `workspace.version` as the window does (`GET /api/w/{key}/ops/workspace.version`): the check alone, nothing changed
  on disk (the engine's fresh shortcut);
- `ledger_errors` as an agent (`POST /mcp`, the signed exchange with the run file's token, S0248 round 1: a hello and
  a call on one new connection): the check, then the read;
- `workspaces_current` as an agent: an app read, no check (the MCP path's own cost).
It prints a JSON report of each one's latencies in milliseconds (count, median, p95, max) and the load average, and
removes the folder. The freshness check's cost per agent read is about `ledger_errors` less `workspaces_current`.
It reports and never fails.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

from app.api.callers import TOKEN_HEADER
from app.mcp.bridge import post_signed
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.clock import SystemClock
from app.platform.agent_keys import AgentKeys, Created

BACKEND = Path(__file__).resolve().parents[1]
ENGINE_VENV = BACKEND.parent / "engine" / ".venv"
TOKEN_VAR = "FT_SHELL_TOKEN"  # noqa: S105 (a variable name)
ANCHOR = "2026-03-31"
LINEAGE = "00000000-0000-4000-8000-0000000000f5"


def request(port: int, method: str, path: str, token: str, body: bytes | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
    try:
        conn.request(method, path, body=body, headers={TOKEN_HEADER: token, "content-type": "application/json"})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def signed(port: int, token: str, body: bytes, app_key: str) -> tuple[int, bytes]:
    """An agent's call through the signed exchange (S0248 round 1): 200 and the answer, or 0 when it failed."""
    answer = post_signed(port, token, body, key=app_key)  # S0331: an AI app's calls carry its key
    return (0, b"") if answer is None else (200, answer)


def opened_key(port: int, token: str) -> str:
    pause = threading.Event()
    while True:
        _, raw = request(port, "GET", "/api/boot", token)
        data = cast("dict[str, object]", json.loads(raw)["data"])
        workspace = cast("dict[str, object] | None", data["workspace"])
        phase = None if workspace is None else workspace["phase"]
        if workspace is not None and phase == "READY":
            return str(workspace["key"])
        if phase not in (None, "OPENING"):
            msg = f"the workspace did not open: {phase}"
            raise RuntimeError(msg)
        pause.wait(0.1)


def timed(calls: int, run: Callable[[], tuple[int, bytes]]) -> list[float]:
    samples: list[float] = []
    for _ in range(calls):
        began = time.perf_counter()
        status, answer = run()
        samples.append((time.perf_counter() - began) * 1000)
        if status != 200 or b'"isError":true' in answer:
            msg = f"a call failed: {status}"
            raise RuntimeError(msg)
    return samples


def summary(samples: list[float]) -> dict[str, float | int]:
    ordered = sorted(samples)
    return {
        "count": len(ordered),
        "median": round(statistics.median(ordered), 2),
        "p95": round(ordered[max(0, round(0.95 * len(ordered)) - 1)], 2),
        "max": round(ordered[-1], 2),
    }


def tool_call(name: str, arguments: dict[str, object]) -> bytes:
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return json.dumps(message).encode()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--size", default="demo", choices=["demo", "5k", "54k"])
    ap.add_argument("--calls", type=int, default=30)
    args = ap.parse_args(argv)
    root = Path(tempfile.mkdtemp(prefix="ft-measure-freshness-"))
    sidecar: subprocess.Popen[str] | None = None
    try:
        ledger, local, cache = root / "ledger", root / "local", root / "cache"
        local.mkdir()
        cache.mkdir()
        subprocess.run(  # noqa: S603 (fixed argv: this interpreter running the repo's generator)
            [sys.executable, str(BACKEND / "scripts/gen_demo.py"), "--size", args.size, "--out", str(ledger),
             "--anchor", ANCHOR],
            cwd=BACKEND, check=True, stdout=subprocess.DEVNULL,
        )  # fmt: skip
        (ledger / ".finzytrack").mkdir()
        (ledger / ".finzytrack" / "workspace.json").write_text(
            f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}',
            encoding="utf-8",
        )
        (local / "agents.json").write_text('{"format": 1, "allowed": true}', encoding="utf-8")
        made = AgentKeys.load(AppFolder.of(local), SystemClock()).create("Measure", "read")  # S0331: a key
        if not isinstance(made, Created):
            msg = f"no AI app key could be made: {made}"
            raise RuntimeError(msg)  # noqa: TRY004 (a refused outcome, not a wrong type)
        token = secrets.token_urlsafe(32)  # this run's shell token, in the sidecar's environment only (S0194)
        sidecar = subprocess.Popen(  # noqa: S603 (fixed argv: the sidecar under measurement)
            [sys.executable, "-m", "app.main", "--app-local-data", str(local), "--app-cache", str(cache),
             "--port", "0", "--engine-venv", str(ENGINE_VENV), "--shell-token-env", TOKEN_VAR,
             "--workspace", str(ledger)],
            cwd=BACKEND, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={**os.environ, TOKEN_VAR: token},
        )  # fmt: skip
        if sidecar.stdout is None:
            msg = "the sidecar has no stdout pipe"
            raise RuntimeError(msg)
        port = int(json.loads(sidecar.stdout.readline().removeprefix("FT_READY "))["port"])
        key = opened_key(port, token)
        agent = str(json.loads((local / "mcp.json").read_text(encoding="utf-8"))["token"])
        version = f"/api/w/{key}/ops/workspace.version"
        errors = tool_call("ledger_errors", {"workspace": key, "limit": 1})
        current = tool_call("workspaces_current", {})
        report: dict[str, object] = {"size": args.size}
        for label, run in (
            ("check_alone_ms", lambda: request(port, "GET", version, token)),
            ("agent_ledger_read_ms", lambda: signed(port, agent, errors, made.key)),
            ("agent_app_read_ms", lambda: signed(port, agent, current, made.key)),
        ):
            timed(3, run)  # warm-up
            report[label] = summary(timed(args.calls, run))
        report["load_average"] = None if sys.platform == "win32" else [round(x, 2) for x in os.getloadavg()]
        report["python"] = sys.version.split()[0]
        report["platform"] = sys.platform
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
        return 0
    finally:
        if sidecar is not None and sidecar.poll() is None:
            sidecar.terminate()
            sidecar.wait(timeout=60)
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
