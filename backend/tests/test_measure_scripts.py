"""Every measurement script under `backend/scripts/` runs on a tiny input (S0106, BL-0235).

Nothing ran these scripts, so they could break unseen (`engine/scripts/measure_save.py` did, from S0087 to S0106).
Each runs end to end in its own interpreter, from `backend/` as its usage line says, on a small ledger or a small
mirror in a scratch folder, and must print its JSON report. The cases are checked against the folder, so a new
`measure_*.py` without a case fails here. The mirror is the read tests' synthetic one, built from the DDL snapshot
(`tests.mirror.support.make_mirror`): the sidecar's scripts never need the engine's code for it.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from tests.mirror.support import make_mirror

BACKEND = Path(__file__).resolve().parents[1]
SCRIPTS = BACKEND / "scripts"
ENGINE_VENV = BACKEND.parent / "engine" / ".venv"

LEDGER = b"""option "operating_currency" "USD"
2020-01-01 open Assets:Bank:Checking USD
2020-01-01 open Expenses:Food:Groceries USD
2020-01-01 open Income:Salary USD
2020-01-05 * "Salary"
  Assets:Bank:Checking  1000 USD
  Income:Salary
2020-01-06 * "Food"
  Expenses:Food:Groceries  12 USD
  Assets:Bank:Checking
"""


def bare_env(tmp_path: Path) -> dict[str, str]:
    """A script's environment: nothing of the caller's but what the OS needs to start Python. Windows needs
    `SYSTEMROOT` (without it Winsock cannot load and `asyncio` fails to import) and takes its temp folder from `TEMP`
    and `TMP` (S0131)."""
    if sys.platform == "win32":
        return {
            "PATH": os.environ["PATH"],
            "SYSTEMROOT": os.environ["SYSTEMROOT"],
            "TEMP": str(tmp_path),
            "TMP": str(tmp_path),
        }
    return {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)}


def run(script: str, *args: str, tmp_path: Path, scripts: Path = SCRIPTS) -> dict[str, object]:
    done = subprocess.run(  # noqa: S603 (fixed argv: a script of this repository)
        [sys.executable, "-I", str(scripts / script), *args],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
        env=bare_env(tmp_path),
    )
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads(done.stdout)
    assert isinstance(report, dict)
    return cast("dict[str, object]", report)


def mirror_reads(tmp_path: Path) -> None:
    mirror = make_mirror(tmp_path / "m.db")
    report = run("measure_mirror_reads.py", str(mirror), "--runs", "1", "--indexes", tmp_path=tmp_path)
    assert "queries" in report, report
    assert "queries_with_indexes" in report, report


def health(tmp_path: Path) -> None:
    mirror = make_mirror(tmp_path / "m.db")
    args = ("--size", "demo", "--loads", "1", "--idle", "5", "--reads-mirror", str(mirror), "--read-threads", "2")
    report = run("measure_health.py", *args, tmp_path=tmp_path)
    for key in ("health_ms_idle", "health_ms_reads_only", "health_ms_during_load", "reads_done"):
        assert key in report, report
    # S0204 (BL-0126): the first workspace route called over HTTP while the sidecar serves /health
    args = ("--size", "demo", "--loads", "1", "--idle", "5", "--reads-route", "--read-threads", "2")
    report = run("measure_health.py", *args, tmp_path=tmp_path)
    for key in ("health_ms_route_only", "route_ms_route_only", "route_ms_during_load", "route_calls"):
        assert key in report, report
    calls = cast("dict[str, int]", report["route_calls"])
    assert calls["route_only"] > 0, report
    # S0228 (BL-0365): query.sql's capped answer called over HTTP while the sidecar serves /health
    report = run("measure_health.py", *args, "--route-op", "sql", tmp_path=tmp_path)
    assert report["route_op"] == "sql", report
    assert cast("dict[str, int]", report["route_calls"])["route_only"] > 0, report
    # S0232 (BL-0384): the same query as an outside agent's tool call over `POST /mcp`
    report = run("measure_health.py", *args, "--route-op", "mcp-sql", tmp_path=tmp_path)
    assert report["route_op"] == "mcp-sql", report
    assert cast("dict[str, int]", report["route_calls"])["route_only"] > 0, report


def protocol(tmp_path: Path) -> None:
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "main.beancount").write_bytes(LEDGER)
    for extra in ((), ("--warm",)):  # the product's path, and warm engines
        args = (str(folder / "main.beancount"), "--runs", "1", "--pings", "3", *extra)
        report = run("measure_protocol.py", *args, tmp_path=tmp_path)
        for key in ("path", "ping_ms", "save", "save_until_published_ms", "refused_after_decode"):
            assert key in report, report
        saves = report["save"]
        assert isinstance(saves, list), report
        assert saves, report
        outcomes = [s["outcome"] for s in cast("list[dict[str, object]]", saves)]
        assert outcomes == ["saved"] * len(outcomes), report


LAYOUTS = ("one", "files12", "meta20")
JOBS = ("preview", "save", "rebuild")


def write(tmp_path: Path) -> None:
    """S0119: one write on the product's path (the preview, its confirm, the rebuild until the publish) in each
    layout derived from the ledger: one file, the same entries in 12 files under the root, and the 20 MB recipe."""
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "main.beancount").write_bytes(LEDGER)
    args = [str(folder / "main.beancount"), "--runs", "1"]
    for layout in LAYOUTS:
        args += ["--layout", layout]
    report = run("measure_write.py", *args, tmp_path=tmp_path)
    for key in ("path", "producer", "layouts", "runs", "summary"):
        assert key in report, report
    layouts = cast("dict[str, dict[str, object]]", report["layouts"])
    assert set(layouts) == set(LAYOUTS), report
    assert layouts["one"]["files"] == 1, layouts
    assert layouts["files12"]["files"] == 13, layouts  # the root and 12 files under it, one glob include
    for name in LAYOUTS:
        assert layouts[name]["transactions"] == 2, layouts
    # the recipe: five metadata lines on every transaction, nothing else changed
    assert layouts["meta20"]["lines"] == cast("int", layouts["one"]["lines"]) + 5 * 2, layouts
    runs = cast("list[dict[str, object]]", report["runs"])
    assert sorted(str(r["layout"]) for r in runs) == sorted(LAYOUTS), report
    for r in runs:
        assert r["outcome"] == "published", r
        for job in JOBS:
            assert cast("float", r[f"{job}_ms"]) > 0, r
            peak = r[f"{job}_peak_rss_mb"]  # measured on every OS (Windows' working set since S0150)
            assert isinstance(peak, float), r
            assert peak > 0, r
        assert cast("float", r["total_ms"]) >= cast("float", r["confirm_to_published_ms"]) > 0, r
        assert "load_average" in r, r
        assert r["large_files"] == 0, r  # S0120: the tip's list, by count (no path in the report)
    summary = cast("dict[str, dict[str, object]]", report["summary"])
    assert set(summary) == set(LAYOUTS), report
    for name in LAYOUTS:
        for key in (*(f"{j}_ms" for j in JOBS), "confirm_to_published_ms", "total_ms"):
            assert key in summary[name], summary


def agent_freshness(tmp_path: Path) -> None:
    """S0248 (shared-layer §4.5): the freshness check's cost on an agent's ledger read, against the check alone and an
    agent's app read."""
    report = run("measure_agent_freshness.py", "--size", "demo", "--calls", "2", tmp_path=tmp_path)
    for key in ("check_alone_ms", "agent_ledger_read_ms", "agent_app_read_ms"):
        assert cast("dict[str, int]", report[key])["count"] == 2, report


CASES: dict[str, Callable[[Path], None]] = {
    "measure_agent_freshness.py": agent_freshness,
    "measure_mirror_reads.py": mirror_reads,
    "measure_health.py": health,
    "measure_protocol.py": protocol,
    "measure_write.py": write,
}


NEEDS_ENGINE = pytest.mark.skipif(not ENGINE_VENV.is_dir(), reason="needs the engine's environment (engine/.venv)")
MARKS: dict[str, tuple[pytest.MarkDecorator, ...]] = {
    "measure_agent_freshness.py": (NEEDS_ENGINE,),
    "measure_health.py": (NEEDS_ENGINE,),
    "measure_protocol.py": (NEEDS_ENGINE,),
    "measure_write.py": (NEEDS_ENGINE,),
}


def test_every_measurement_script_has_a_case() -> None:
    """Must not pass: a `measure_*.py` in the folder that no case runs."""
    assert {p.name for p in SCRIPTS.glob("measure_*.py")} == set(CASES)


@pytest.mark.parametrize("name", [pytest.param(n, marks=MARKS.get(n, ())) for n in sorted(CASES)])
def test_measurement_script_runs(name: str, tmp_path: Path) -> None:
    """Every case runs (S0106 verifier F2: a case without its own test function never ran)."""
    CASES[name](tmp_path)


@NEEDS_ENGINE
def test_measure_write_reports_a_run_that_does_not_publish(tmp_path: Path) -> None:
    """S0119 verifier F1. Must not pass: a run that does not publish ends the script without its report, or is counted
    in the summary. S0120: a file over 16 MiB no longer stops the engine, so the run that does not publish is a preview
    whose plan is not the expected one (the inserted transaction's account is not open: a new error); a job that does
    not answer within `--deadline` ends its run."""
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "main.beancount").write_bytes(LEDGER.replace(b"2020-01-01 open Expenses:Food:Groceries USD\n", b""))
    report = run("measure_write.py", str(folder / "main.beancount"), tmp_path=tmp_path)
    (r,) = cast("list[dict[str, object]]", report["runs"])
    assert str(r["outcome"]).startswith("preview: an unexpected plan: 1 new errors"), r
    assert "preview_ms" in r, r  # the figures measured before the end stay in the run
    assert report["summary"] == {"one": {"published": 0, "not_published": 1}}, report
    (folder / "main.beancount").write_bytes(LEDGER)
    report = run("measure_write.py", str(folder / "main.beancount"), "--deadline", "0.000001", tmp_path=tmp_path)
    (r,) = cast("list[dict[str, object]]", report["runs"])
    assert str(r["outcome"]).startswith("not measured: open: no answer"), r
    assert report["summary"] == {"one": {"published": 0, "not_published": 1}}, report


@NEEDS_ENGINE
def test_measure_write_publishes_a_file_over_16_mib_and_reports_it_large(tmp_path: Path) -> None:
    """S0120 (ADR-0008 amendment of 2026-11-15). Must not pass: a single file over the old 16 MiB line fails its
    preview (S0119: the engine was stopped as a protocol violation), or its plan does not list it for the tip. The
    file: 17 MB of comments before the tiny ledger."""
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "main.beancount").write_bytes((b";" + b"x" * 99 + b"\n") * 170_000 + LEDGER)
    report = run("measure_write.py", str(folder / "main.beancount"), tmp_path=tmp_path)
    (r,) = cast("list[dict[str, object]]", report["runs"])
    assert r["outcome"] == "published", r
    assert r["large_files"] == 1, r
    assert cast("float", r["plan_mb"]) > 16 * 1024 * 1024 / 1e6, r
    assert cast("dict[str, dict[str, object]]", report["summary"])["one"]["published"] == 1, report


def test_a_script_that_fails_fails_its_case(tmp_path: Path) -> None:
    """Must not pass: a measurement script that exits non-zero, run as the cases run it, goes unnoticed."""
    (tmp_path / "measure_broken.py").write_text('import sys\nprint("{}")\nsys.exit(1)\n')
    with pytest.raises(AssertionError, match="assert 1 == 0"):
        run("measure_broken.py", tmp_path=tmp_path, scripts=tmp_path)


def test_measure_write_reports_an_unsampled_peak_as_none_never_zero() -> None:
    """S0150 (the 2026-11-23 run 18). Must not pass: a job whose engine no sample read reports a peak of 0.0, which
    reads as a measurement."""
    spec = importlib.util.spec_from_file_location("measure_write", SCRIPTS / "measure_write.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    try:
        spec.loader.exec_module(module)
        assert module.peak_mb({}, "save") is None
        assert module.peak_mb({"save": 123_456_789}, "save") == 123.5
    finally:
        del sys.modules[spec.name]


def test_measure_health_writes_a_count_whole_or_not_at_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-1020's must-not-pass: the reads' count file is never seen created but empty. A reader that looks at the
    count's name at the moment its number is being written finds no file (the number goes to a temporary name),
    never "" (`int("")` failed the measuring process, the flake of 2026-12-18)."""
    spec = importlib.util.spec_from_file_location("measure_health", SCRIPTS / "measure_health.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    target = tmp_path / "count-1"
    seen: list[str | None] = []
    real = Path.write_text

    def write_text(self: Path, data: str, *args: object, **kwargs: object) -> int:
        seen.append(target.read_text() if target.exists() else None)  # the reader's look, between create and write
        with self.open("w") as handle:  # created: the window the reader once fell into
            seen.append(target.read_text() if target.exists() else None)
            return handle.write(data)

    try:
        spec.loader.exec_module(module)
        monkeypatch.setattr(Path, "write_text", write_text)
        module.write_whole(target, "17")
        monkeypatch.setattr(Path, "write_text", real)
        assert seen == [None, None]
        assert target.read_text() == "17"
        assert [p.name for p in tmp_path.iterdir()] == ["count-1"]  # no temporary name left behind
    finally:
        del sys.modules[spec.name]
