#!/usr/bin/env python3
"""Measure how fast the main sidecar answers `GET /health`, idle and during a 54k load (the M1a exit; S0048).

usage (cwd = backend/):
    .venv/bin/python scripts/measure_health.py [--loads 3] [--size 54k]

Everything happens in a fresh temp folder (honours TMPDIR) on an OS-assigned loopback port (INV-24): the script
generates the demo ledger at the given size, starts the sidecar with its engine from `../engine/.venv`, and probes
`/health` with a new connection each time, 10 ms apart (as a health probe does): first idle, then while
`bean-check` from the engine's environment loads the ledger again and again in its own process, with Beancount's
pickle cache off (the engine never uses it, ADR-0040). That is the load the engine does for a save or a mirror
build, in the engine's process, not the sidecar's (ADR-0054; one load at a time, ADR-0064). It
prints a JSON report of the latencies in milliseconds (count, median, p95, p99, max) and the load times, and
removes the folder. It reports and never fails: the M1a exit's "under 100 ms" is read off the report.

With `--reads-mirror MIRROR` (a mirror file the engine built: `engine/scripts/measure_mirror_build.py`), the sidecar
does read work of its own (BL-0114, S0106): this script starts the sidecar as `app.main.main` in a process of its own
that also runs `--read-threads` worker threads (default 4), each running the mirror's reads and user queries
(`app.mirror.reader.Reader`, `app.mirror.query.QueryRunner`) back to back over a copy of MIRROR, as the reads will run
behind a route (ARCHITECTURE.md §2.5: on worker threads). The report gains a phase with the reads and no load
(`health_ms_reads_only`), the reads run through the load phase too, and `reads_done` counts the reads of each phase.
Limit: these reads run beside the server, so a route's own work on the event loop is not in them.

With `--reads-route` (S0204, BL-0126) the sidecar opens the generated ledger as its workspace (`--workspace`, a manifest
written beside it in the temp folder) and `--read-threads` threads of this process call the first workspace route,
`GET /api/w/{key}/ops/ledger.errors`, back to back over keep-alive connections: the request, the gate, the read on the
sidecar's worker thread and the answer's JSON (encoded on that thread). The report gains `health_ms_route_only` (the
route's reads, no load), the route's own latencies (`route_ms_route_only`, `route_ms_during_load`) and how many route
calls each phase made (`route_calls`). `--route-op sql` (S0228, BL-0365) makes the threads call `query.sql` instead
(`POST /api/w/{key}/ops/query.sql`, `SELECT * FROM postings`: the capped 10,000-row answer whose JSON held `/health`
for about 94 ms when it was encoded on the event loop, S0106 verifier attack 10); the report names it (`route_op`).
`--route-op mcp-sql` (S0232, BL-0384) makes them call the same query as an outside agent would: the sidecar starts
with agents allowed (`agents.json` in its own temp app folder), and the threads read the agent token from its run file
(`mcp.json`) and call the `query_sql` tool over `POST /mcp` through the signed exchange (S0248 round 1,
`app.mcp.bridge.post_signed`: each call a hello and a call on a new connection), whose answer wraps every text cell
(`app.mcp.encoding`). Since S0311 (BL-0395) one agent `query.sql` runs at a time: a thread answered `BUSY` asks
again and counts no latency, so with several threads the route's latencies are those of the calls that ran.
"""

from __future__ import annotations

import argparse
import contextlib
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
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from app.api.callers import TOKEN_HEADER
from app.main import main as sidecar_main
from app.mcp.bridge import post_signed
from app.mirror.query import QueryRunner, UserSql
from app.mirror.reader import Reader
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.clock import SystemClock
from app.platform.agent_keys import AgentKeys, Created

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
ENGINE_VENV = REPO / "engine" / ".venv"
TOKEN_VAR = "FT_SHELL_TOKEN"  # noqa: S105 (a variable name)
ANCHOR = "2026-03-31"
# Probes are spaced, as a health probe is; unspaced, each new connection's TIME_WAIT uses up the loopback's
# ephemeral ports within seconds (EADDRNOTAVAIL). The spacing waits between probes, never inside one.
PACE_S = 0.01
AS_SIDECAR = "--as-sidecar-with-reads"
# The reads each worker thread runs in turn: the app's own reads and typical user queries over the compatibility
# views, the last one as large as the QueryRunner's caps let it be (the measure_mirror_reads.py mix).
USER_SQL = (
    "SELECT year_month, account, SUM(CAST(amount AS REAL)) FROM postings"
    " WHERE account LIKE 'Expenses:%' GROUP BY year_month, account",
    "SELECT * FROM account_balances",
    "SELECT * FROM postings",
)


def probe_once(port: int, token: str) -> float:
    """One `GET /health` on a new connection, with the run's shell token (S0194); milliseconds until the whole answer
    was read."""
    began = time.perf_counter()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("GET", "/health", headers={TOKEN_HEADER: token})
        response = conn.getresponse()
        response.read()
        if response.status != 200:
            msg = f"/health answered {response.status}"
            raise RuntimeError(msg)
    finally:
        conn.close()
    return (time.perf_counter() - began) * 1000


def summary(samples: list[float]) -> dict[str, float | int]:
    ordered = sorted(samples)

    def at(q: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 2)

    return {
        "count": len(ordered),
        "median": round(statistics.median(ordered), 2),
        "p95": at(0.95),
        "p99": at(0.99),
        "max": round(ordered[-1], 2),
    }


# -- the sidecar with reads of its own (a process of its own) ---------------------------------------------------------


def read_calls(mirror: str) -> list[Callable[[], object]]:
    runner = QueryRunner(mirror)
    reader = Reader(mirror)
    calls: list[Callable[[], object]] = [reader.info, lambda: reader.ledger_errors(200)]
    calls += [lambda q=q: runner.run_user_sql(UserSql(q), {}) for q in USER_SQL]
    return calls


def write_whole(path: Path, text: str) -> None:
    """`text` at `path`, whole or not at all for a reader that waits for the name to appear (BL-1020): written under a
    temporary name in the same folder, then renamed into place, so the reader never finds the file created but its
    number not yet written."""
    part = path.with_name(path.name + ".part")
    part.write_text(text)
    os.replace(part, path)


def sidecar_with_reads(argv: list[str]) -> int:
    """`AS_SIDECAR MIRROR THREADS CONTROL -- <app.main's arguments>`: the read threads, then the sidecar's own main on
    this thread. The threads read while `CONTROL/on` exists; when it is gone they write the count of reads since it
    appeared to `CONTROL/count-<n>` (n = 1, 2, ...), which the measuring process waits for."""
    mirror, threads, control = argv[0], int(argv[1]), Path(argv[2])
    rest = argv[argv.index("--") + 1 :]
    done = [0] * threads
    stop = threading.Event()

    def read(i: int) -> None:
        calls = read_calls(mirror)
        while not stop.is_set():
            if not (control / "on").exists():
                stop.wait(0.005)
                continue
            for call in calls:
                call()
                done[i] += 1

    def report() -> None:
        phase = 0
        while not stop.is_set():
            while not (control / "on").exists():
                stop.wait(0.005)
            start = sum(done)
            while (control / "on").exists():
                stop.wait(0.005)
            phase += 1
            write_whole(control / f"count-{phase}", str(sum(done) - start))

    for i in range(threads):
        threading.Thread(target=read, args=(i,), name=f"measure-read-{i}", daemon=True).start()
    threading.Thread(target=report, name="measure-report", daemon=True).start()
    try:
        return sidecar_main(rest)
    finally:
        stop.set()


# -- the first workspace route, called over HTTP (S0204, BL-0126) ------------------------------------------------------

LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"


def as_workspace(ledger: Path) -> None:
    """The generated ledger's folder made a workspace: its manifest, in the script's own temp folder."""
    (ledger / ".finzytrack").mkdir()
    (ledger / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}',
        encoding="utf-8",
    )


def get_json(port: int, token: str, path: str) -> tuple[int, dict[str, object]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        conn.request("GET", path, headers={TOKEN_HEADER: token})
        response = conn.getresponse()
        return response.status, cast("dict[str, object]", json.loads(response.read()))
    finally:
        conn.close()


def opened_key(port: int, token: str) -> str:
    """The registry key of the workspace the boot opened, once the boot has ended READY."""
    pause = threading.Event()
    while True:
        _, answer = get_json(port, token, "/api/boot")
        data = cast("dict[str, object]", answer["data"])
        workspace = cast("dict[str, object] | None", data["workspace"])
        phase = None if workspace is None else workspace["phase"]
        if workspace is not None and phase == "READY":
            return str(workspace["key"])
        if phase not in (None, "OPENING"):
            msg = f"the workspace did not open: {phase}"
            raise RuntimeError(msg)
        pause.wait(0.1)


SQL_BODY = json.dumps({"sql": "SELECT * FROM postings"})
"""`query.sql`'s measured query: every posting, capped at the runner's 10,000 rows (BL-0365, BL-0126's 94 ms case)."""


BUSY_ANSWER = b'\\"code\\":\\"BUSY\\"'
"""The `BUSY` tool error's code as the answer's bytes hold it (inside the JSON text of its content)."""


def mcp_body(key: str) -> str:
    """The same query as the `query_sql` tool's call (S0232)."""
    arguments = {"workspace": key, "sql": "SELECT * FROM postings"}
    params = {"name": "query_sql", "arguments": arguments}
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
    return json.dumps(message)


@contextmanager
def route_reads(
    port: int, token: str, key: str, threads: int, op: str = "errors", app_key: str | None = None
) -> Generator[list[float]]:
    """`threads` threads calling the route (`op`: `ledger.errors`, `query.sql`, or `query_sql` over `/mcp` with the
    agent token as `token`) back to back while the block runs; yields their latencies (ms)."""
    stop = threading.Event()
    latencies: list[float] = []
    failures: list[int] = []

    def call() -> None:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)  # one keep-alive connection per thread
        try:
            while not stop.is_set():
                began = time.perf_counter()
                if op == "mcp-sql":  # S0248 round 1: the agent's signed exchange (`app.mcp.bridge.post_signed`)
                    signed = post_signed(port, token, mcp_body(key).encode(), key=app_key)  # S0331: its key
                    if signed is not None and BUSY_ANSWER in signed:
                        continue  # S0311: one agent query at a time; another thread's runs, this one asks again
                    latencies.append((time.perf_counter() - began) * 1000)
                    if signed is None or not signed.endswith(b',"isError":false}}'):
                        failures.append(0)
                        return
                    continue
                if op == "sql":
                    headers = {TOKEN_HEADER: token, "Content-Type": "application/json"}
                    conn.request("POST", f"/api/w/{key}/ops/query.sql", body=SQL_BODY, headers=headers)
                else:
                    conn.request("GET", f"/api/w/{key}/ops/ledger.errors?limit=100", headers={TOKEN_HEADER: token})
                response = conn.getresponse()
                answer = response.read()
                latencies.append((time.perf_counter() - began) * 1000)
                if response.status != 200 or not answer:
                    failures.append(response.status)
                    return
        finally:
            conn.close()

    workers = [threading.Thread(target=call, name=f"measure-route-{i}") for i in range(threads)]
    for w in workers:
        w.start()
    try:
        yield latencies
    finally:
        stop.set()
        for w in workers:
            w.join()
    if failures:
        msg = f"the route answered {failures[0]}: nothing was measured"
        raise RuntimeError(msg)


# -- the measuring process ---------------------------------------------------------------------------------------------


def reads_phase(control: Path | None, on: bool, phase: int) -> int | None:
    """Turn the sidecar's reads on, or off and return how many ran since they were turned on."""
    if control is None:
        return None
    if on:
        (control / "on").write_text("")
        return None
    (control / "on").unlink()
    count = control / f"count-{phase}"
    wait = threading.Event()
    while not count.exists():
        wait.wait(0.01)
    return int(count.read_text())


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [AS_SIDECAR]:
        return sidecar_with_reads(argv[1:])
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--loads", type=int, default=3, help="how many full loads to probe through")
    ap.add_argument("--size", default="54k", choices=["demo", "5k", "54k"])
    ap.add_argument("--idle", type=int, default=500, help="probes before the load (and with the reads alone)")
    ap.add_argument("--reads-mirror", type=Path, help="a mirror file the sidecar reads during the measurement")
    ap.add_argument("--reads-route", action="store_true", help="threads call the first workspace route during it")
    ap.add_argument("--read-threads", type=int, default=4)
    ap.add_argument(
        "--route-op", choices=["errors", "sql", "mcp-sql"], default="errors", help="the route --reads-route calls"
    )
    args = ap.parse_args(argv)
    if args.reads_route and args.reads_mirror is not None:
        ap.error("--reads-route and --reads-mirror measure different things: choose one")
    root = Path(tempfile.mkdtemp(prefix="ft-measure-health-"))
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
        sidecar_args = ["--app-local-data", str(local), "--app-cache", str(cache), "--port", "0",
                        "--engine-venv", str(ENGINE_VENV), "--shell-token-env", TOKEN_VAR]  # fmt: skip
        if args.reads_route:
            as_workspace(ledger)
            sidecar_args += ["--workspace", str(ledger)]
        app_key: str | None = None
        if args.route_op == "mcp-sql":
            (local / "agents.json").write_text('{"format": 1, "allowed": true}')  # S0232: this run's own app folder
            made = AgentKeys.load(AppFolder.of(local), SystemClock()).create("Measure", "read")  # S0331: a key
            if not isinstance(made, Created):
                msg = f"no AI app key could be made: {made}"
                raise RuntimeError(msg)
            app_key = made.key
        token = secrets.token_urlsafe(32)  # this run's shell token, in the sidecar's environment only (S0194)
        control: Path | None = None
        if args.reads_mirror is None:
            argv_sidecar = [sys.executable, "-m", "app.main", *sidecar_args]
        else:
            control = root / "control"
            control.mkdir()
            mirror = root / "mirror.db"
            shutil.copyfile(args.reads_mirror, mirror)  # the reads open a copy, never the file given
            argv_sidecar = [sys.executable, str(Path(__file__).resolve()), AS_SIDECAR, str(mirror),
                            str(args.read_threads), str(control), "--", *sidecar_args]  # fmt: skip
        sidecar = subprocess.Popen(  # noqa: S603 (fixed argv: the sidecar under measurement)
            argv_sidecar,
            cwd=BACKEND, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={**os.environ, TOKEN_VAR: token},
        )  # fmt: skip
        if sidecar.stdout is None:
            msg = "the sidecar has no stdout pipe"
            raise RuntimeError(msg)
        port = int(json.loads(sidecar.stdout.readline().removeprefix("FT_READY "))["port"])
        for _ in range(20):  # warm-up: imports, first connections
            probe_once(port, token)
        pause = threading.Event()  # never set: its wait is the pause between two probes
        report: dict[str, object] = {"size": args.size}

        def probe_for(count: int) -> list[float]:
            samples: list[float] = []
            for _ in range(count):
                samples.append(probe_once(port, token))
                pause.wait(PACE_S)
            return samples

        key = opened_key(port, token) if args.reads_route else None
        report["health_ms_idle"] = summary(probe_for(args.idle))
        route: contextlib.AbstractContextManager[list[float] | None] = contextlib.nullcontext()
        if key is not None:
            report["route_op"] = args.route_op
            caller = token
            if args.route_op == "mcp-sql":
                caller = str(json.loads((local / "mcp.json").read_text(encoding="utf-8"))["token"])
            with route_reads(port, caller, key, args.read_threads, args.route_op, app_key) as route_only:
                report["health_ms_route_only"] = summary(probe_for(args.idle))
            report["route_ms_route_only"] = summary(route_only)
            route = route_reads(port, caller, key, args.read_threads, args.route_op, app_key)
        reads_done: dict[str, int | None] = {}
        if control is not None:
            reads_phase(control, on=True, phase=1)
            report["health_ms_reads_only"] = summary(probe_for(args.idle))
            reads_done["reads_only"] = reads_phase(control, on=False, phase=1)

        loads: list[float] = []
        failed: list[int] = []  # each load's exit code: a load that failed measured nothing
        during: list[float] = []
        done = threading.Event()

        bean_check = ENGINE_VENV / ("Scripts/bean-check.exe" if os.name == "nt" else "bin/bean-check")

        def load_repeatedly() -> None:
            try:
                for _ in range(args.loads):
                    began = time.perf_counter()
                    checked = subprocess.run(  # noqa: S603 (fixed argv: Beancount's checker from the engine's venv)
                        [str(bean_check), "--no-cache", str(ledger / "main.beancount")],
                        check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )  # fmt: skip
                    loads.append(round(time.perf_counter() - began, 2))
                    failed.append(checked.returncode)
            except OSError:
                failed.append(-1)  # the checker could not start: nothing measured (S0131: it looped on Windows)
            finally:
                done.set()

        reads_phase(control, on=True, phase=2)
        with route as route_during:
            loader = threading.Thread(target=load_repeatedly)
            loader.start()
            while not done.is_set():
                during.append(probe_once(port, token))
                done.wait(PACE_S)
            loader.join()
        if key is not None and route_during is not None:
            report["route_ms_during_load"] = summary(route_during)
            report["route_calls"] = {
                "route_only": cast("dict[str, int]", report["route_ms_route_only"])["count"],
                "during_load": len(route_during),
            }
        if any(failed):
            msg = f"bean-check did not load the ledger (exit codes {failed}): nothing was measured"
            raise RuntimeError(msg)
        if control is not None:
            reads_done["during_load"] = reads_phase(control, on=False, phase=2)
            report["read_threads"] = args.read_threads
            report["reads_done"] = reads_done
        report["health_ms_during_load"] = summary(during)
        report["load_seconds"] = loads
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
