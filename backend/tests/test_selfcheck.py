"""The packaged build's engine self-check (`app.selfcheck`; S0038; ADR-0054 decisions 1 and 5, ADR-0056).

The packaged `--smoke-test` (`shell/src-tauri/src/smoke.rs`) and the sidecar build (`shell/sidecar/build_sidecar.py`)
run it inside the bundled interpreter and judge its report: a real handshake and ping with the packaged engine, the
main side's view (no engine code), and the engine side's path (no main-side site-packages). It reports facts and
never raises on a broken engine, so the judges see the failure. Here the backend's interpreter and the engine venv's
site-packages stand for the bundle's two sides (as in `tests/platform/test_engine_packaged.py`).
"""

from __future__ import annotations

import json
import ntpath
import os
import posixpath
import site
import subprocess
import sys
from pathlib import Path
from typing import Literal

import pytest

from app import selfcheck
from app.mirror.files import MirrorUnavailable
from app.mirror.run_apart import NoAnswer
from app.mirror.schema_only import Unchecked

REPO = Path(__file__).resolve().parents[1].parent
ENGINE_VENV = REPO / "engine" / ".venv"


def engine_site() -> Path:
    found = [p for p in (ENGINE_VENV / "lib").glob("python3.*/site-packages") if p.is_dir()]
    found += [p for p in [ENGINE_VENV / "Lib" / "site-packages"] if p.is_dir()]
    if len(found) != 1:
        pytest.fail("engine/.venv is missing: run `uv sync --locked` in engine/ (the engine tests need it)")
    return found[0]


def resolved(paths: object) -> set[str]:
    assert isinstance(paths, list)
    return {str(Path(str(p)).resolve()) for p in paths}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]


def test_a_working_engine_is_reported_with_both_views() -> None:
    report = selfcheck.report(Path(sys.executable), engine_site())
    assert report["error"] is None, report
    handshake = report["handshake"]
    assert isinstance(handshake, dict)
    assert handshake["beancount_version"] == "3.2.3"
    assert handshake["protocol"] == 7
    assert report["pong"] is True
    assert report["site"] == str(engine_site())
    assert report["main_finds"] == {"beancount": False, "beanquery": False, "ledger_engine": False}
    assert report["engine_finds_app"] is False
    # Windows lists the interpreter's prefix too, which the report drops (S0114); elsewhere the prefix is not listed
    prefix = Path(sys.prefix).resolve()
    want = {str(Path(p).resolve()) for p in site.getsitepackages() if Path(p).resolve() != prefix}
    assert resolved(report["main_sites"]) == want
    assert not resolved(report["engine_path"]) & resolved(report["main_sites"])
    assert str(engine_site().resolve()) in resolved(report["engine_path"])
    assert str(engine_site().resolve()) not in resolved(report["main_path"])


def test_a_failed_view_probe_is_named_while_the_engine_works(monkeypatch: pytest.MonkeyPatch) -> None:
    """S0038 verifier F2: a working engine whose path probe fails still reports why (a regression guard: it kills
    the mutant that drops `view_error` from `error`)."""

    def failed_view(_python: Path, _site: Path) -> tuple[list[str] | None, bool | None, str | None]:
        return None, None, "engine view: TimeoutExpired"

    monkeypatch.setattr(selfcheck, "engine_view", failed_view)
    report = selfcheck.report(Path(sys.executable), engine_site())
    assert report["pong"] is True
    assert report["error"] == "engine view: TimeoutExpired"


def test_a_missing_engine_is_reported_not_raised(tmp_path: Path) -> None:
    report = selfcheck.report(Path(sys.executable), tmp_path / "missing")
    assert report["pong"] is False
    assert report["handshake"] is None
    assert isinstance(report["error"], str)
    assert "start_failed" in report["error"]


def test_the_module_prints_one_json_report_for_the_packaged_layout() -> None:
    """Outside a bundle the packaged engine site does not exist: the report says so on one line."""
    out = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "app.selfcheck"], capture_output=True, text=True, timeout=60, check=True
    )
    lines = out.stdout.splitlines()
    assert len(lines) == 1, out.stdout
    report = json.loads(lines[0])
    assert report["site"] == str(Path(sys.prefix).parent / "engine" / "site-packages")
    assert report["pong"] is False


def test_main_finds_reports_what_this_process_finds(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Must not pass: a main side that can import Beancount is reported as such, for the judges to refuse."""
    # the venv installs ledger_engine through a .pth, so its source folder is added too
    monkeypatch.setattr(sys, "path", [str(engine_site()), str(REPO / "engine" / "src"), *sys.path])
    report = selfcheck.report(Path(sys.executable), tmp_path / "missing")
    assert report["main_finds"] == {"beancount": True, "beanquery": True, "ledger_engine": True}


def test_engine_finds_app_reports_an_engine_site_that_holds_the_main_sidecar() -> None:
    """Must not pass: an engine whose site holds `app` is reported as such (here: this venv's own site-packages)."""
    own = next(Path(p) for p in site.getsitepackages() if Path(p).name.lower() == "site-packages")  # not the prefix
    report = selfcheck.report(Path(sys.executable), own)
    assert report["engine_finds_app"] is True
    assert str(own.resolve()) in resolved(report["engine_path"])


# S0114 (owner, 2026-11-13: "Fix the check now (Recommended)"): `main_sites` are the main side's real site-packages
# folders. Windows' `site.getsitepackages()` lists the interpreter's prefix too, and every standard-library folder
# lies inside it, so the judges refused every Windows build (S0112 verifier F1).
WIN_PREFIX = "C:\\Apps\\Finzytrack\\sidecar\\python"
UNIX_PREFIX = "/opt/finzytrack/lib/finzytrack/sidecar/python"


def windows(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(path))


def unix(path: str) -> str:
    return posixpath.normcase(posixpath.normpath(path))


def test_windows_main_sites_drop_the_prefix_and_keep_the_real_site_packages() -> None:
    sites = [WIN_PREFIX, ntpath.join(WIN_PREFIX, "Lib", "site-packages")]
    assert selfcheck.main_site_packages(sites, [WIN_PREFIX, WIN_PREFIX], windows) == [sites[1]]


def test_unix_main_sites_keep_every_real_site_packages() -> None:
    sites = [posixpath.join(UNIX_PREFIX, d, "python3.13", "site-packages") for d in ("lib64", "lib")]
    assert selfcheck.main_site_packages(sites, [UNIX_PREFIX], unix) == sites


def test_main_sites_must_not_drop_a_real_site_packages() -> None:
    """Must not pass: only the prefix itself goes, compared as the OS compares paths; a folder inside it (the real
    site-packages, in any case or spelling), and another folder, stay, so the judges still refuse an engine path that
    holds one of them."""
    kept = [
        ntpath.join(WIN_PREFIX, "Lib", "site-packages"),
        ntpath.join(WIN_PREFIX.upper(), "LIB", "SITE-PACKAGES"),
        WIN_PREFIX + "\\Lib\\..\\Lib\\site-packages",
        "D:\\elsewhere\\site-packages",
    ]
    assert selfcheck.main_site_packages([WIN_PREFIX, *kept], [WIN_PREFIX], windows) == kept
    # the prefix in another spelling (case, separator, trailing separator) is still the prefix
    for spelling in (WIN_PREFIX.lower(), WIN_PREFIX.replace("\\", "/"), WIN_PREFIX + "\\"):
        assert selfcheck.main_site_packages([spelling, kept[0]], [WIN_PREFIX], windows) == [kept[0]], spelling
    # a prefix is never a site-packages folder; with nothing else listed nothing is left, which the judges refuse
    assert selfcheck.main_site_packages([WIN_PREFIX], [WIN_PREFIX], windows) == []


def test_the_report_names_the_real_site_packages_on_a_windows_shaped_interpreter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The report itself (what both judges read): `getsitepackages()` shaped as on Windows, here with this OS's
    separators."""
    real = os.path.join(sys.prefix, "Lib", "site-packages")
    monkeypatch.setattr(site, "getsitepackages", lambda: [sys.prefix, real])
    report = selfcheck.report(Path(sys.executable), tmp_path / "missing")
    assert report["main_sites"] == [real]


# S0153 (BL-0263, phase 1): a failed view probe reports why, not only the exception's name. The AppImage's probe
# exits non-zero and nobody has seen its error output; the report now carries it on the same one line.
VIEW_FAILED = "engine view: CalledProcessError "


def detail_of(error: object, head: str = VIEW_FAILED) -> dict[str, object]:
    assert isinstance(error, str), error
    assert "\n" not in error, "the smoke line must stay one line"
    assert "\r" not in error, "the smoke line must stay one line"
    assert error.startswith(head), error
    detail = json.loads(error.removeprefix(head))
    assert isinstance(detail, dict)
    return detail  # pyright: ignore[reportUnknownVariableType]


def test_a_failed_view_probe_reports_its_exit_code_and_error_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real probe process fails (exit 3, two lines on stderr, some stdout): the report names the old reason
    first, so the packaged run's known reason still matches, and then the exit code and both outputs."""
    probe = "sys.stdout.write('half a view'); sys.stderr.write('first line\\nview-broke here\\n'); raise SystemExit(3)"
    monkeypatch.setattr(selfcheck, "ENGINE_VIEW", probe)
    report = selfcheck.report(Path(sys.executable), engine_site())
    assert report["pong"] is True  # the engine itself works; only the view failed
    detail = detail_of(report["error"])
    assert detail["exit"] == 3
    assert detail["stderr"] == "first line\nview-broke here\n"
    assert detail["stdout"] == "half a view"
    argv = detail["argv"]
    assert isinstance(argv, list)
    assert len(argv) >= 3  # pyright: ignore[reportUnknownArgumentType]
    assert argv[-1] == selfcheck.mask_home(str(engine_site()), selfcheck.home_folder())
    assert isinstance(detail["env"], dict)
    assert isinstance(detail["cwd"], str)


def test_a_hung_view_probe_reports_its_output_so_far(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    probe = "sys.stderr.write('stuck'); sys.stderr.flush(); import time; time.sleep(30)"
    monkeypatch.setattr(selfcheck, "ENGINE_VIEW", probe)
    monkeypatch.setattr(selfcheck, "VIEW_HANG_SECONDS", 2.0)
    report = selfcheck.report(Path(sys.executable), tmp_path / "missing")
    assert isinstance(report["error"], str)
    assert "start_failed" in report["error"]  # no engine there: the start's error comes first, as before
    _path, _app, error = selfcheck.engine_view(Path(sys.executable), tmp_path)
    detail = detail_of(error, "engine view: TimeoutExpired ")
    assert detail["exit"] is None
    assert detail["stderr"] == "stuck"


def test_a_view_probe_with_unreadable_output_reports_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(selfcheck, "ENGINE_VIEW", "print('not json')")
    _path, _app, error = selfcheck.engine_view(Path(sys.executable), tmp_path)
    detail = detail_of(error, "engine view: JSONDecodeError ")
    assert detail["exit"] == 0
    assert detail["stdout"].strip() == "not json"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]


def test_a_working_view_probe_reports_no_detail() -> None:
    path, app, error = selfcheck.engine_view(Path(sys.executable), engine_site())
    assert error is None
    assert path is not None
    assert app is False


def test_the_detail_keeps_only_the_end_of_long_output() -> None:
    long = "x" * 10_000 + "THE END"
    detail = json.loads(selfcheck.view_failure_detail(["py"], 1, long, long, {}, "/", None))
    for key in ("stdout", "stderr"):
        assert len(detail[key]) == selfcheck.VIEW_TAIL
        assert detail[key].endswith("THE END")


def test_the_detail_masks_the_home_folder_everywhere(tmp_path: Path) -> None:
    """Must not pass: the home folder in the argv, the working folder, a variable or either output is written `~`."""
    home = str(tmp_path / "someone")
    detail_text = selfcheck.view_failure_detail(
        [f"{home}/app/python3.13", "-c", "code", f"{home}/app/engine"],
        1,
        f"out {home}/x",
        f"Fatal: {home}/lib not found",
        {"PYTHONPATH": f"{home}/lib", "APPIMAGE": f"{home}/Finzytrack.AppImage"},
        f"{home}/work",
        home,
    )
    assert home not in detail_text
    detail = json.loads(detail_text)
    assert detail["argv"] == ["~/app/python3.13", "-c", "code", "~/app/engine"]
    assert detail["cwd"] == "~/work"
    assert detail["stderr"] == "Fatal: ~/lib not found"
    assert detail["stdout"] == "out ~/x"
    assert detail["env"] == {"APPIMAGE": "~/Finzytrack.AppImage", "PYTHONPATH": "~/lib"}


def test_no_home_folder_masks_nothing() -> None:
    """A home of `/` or none would turn every path into nonsense: nothing is masked then."""
    for home in (None, "", "/", "\\"):
        assert selfcheck.mask_home("/usr/lib/x", home) == "/usr/lib/x"


def test_the_detail_lists_only_the_variables_that_steer_python_the_loader_or_the_appimage() -> None:
    """Must not pass: an unrelated variable (a token, the path, the home) is never listed, in any case."""
    env = {
        "PYTHONHOME": "/a",
        "PYTHONPATH": "/b",
        "pythonhashseed": "1",
        "LD_LIBRARY_PATH": "/c",
        "DYLD_LIBRARY_PATH": "/d",
        "APPDIR": "/e",
        "APPIMAGE": "/f",
        "ARGV0": "g",
        "OWD": "/h",
        "FT_DEBUG": "1",
        "API_TOKEN": "secret-value",
        "PATH": "/usr/bin",
        "HOME": "/i",
        "MY_PYTHONHOME": "/j",
    }
    detail = json.loads(selfcheck.view_failure_detail(["py"], 1, "", "", env, "/", None))
    assert set(detail["env"]) == {
        "PYTHONHOME",
        "PYTHONPATH",
        "pythonhashseed",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "APPDIR",
        "APPIMAGE",
        "ARGV0",
        "OWD",
        "FT_DEBUG",
    }


# S0153 phase 2 (BL-0263). The packaged run on 3179ff4b showed the AppImage's launcher setting `PYTHONHOME` and
# `PYTHONPATH` to its own mount; the view probe inherited them and its interpreter could not find `encodings`, while
# the engine (started with `engine_env`, which drops every `PYTHON*` variable) handshaked. The probe now runs with the
# engine's environment rule.
def test_a_view_probe_under_a_launchers_python_variables_still_sees_the_engines_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Must not pass on 3179ff4b: a parent with a `PYTHONHOME` and `PYTHONPATH` that break any Python started without
    `-E` (as the AppImage's launcher sets them) still gets a working view probe and a clean report."""
    monkeypatch.setenv("PYTHONHOME", str(tmp_path / "launcher-mount" / "usr"))
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path / 'launcher-mount' / 'share' / 'pyshared'}{os.pathsep}")
    path, app, error = selfcheck.engine_view(Path(sys.executable), engine_site())
    assert error is None, error
    assert path is not None
    assert app is False
    report = selfcheck.report(Path(sys.executable), engine_site())
    assert report["error"] is None, report["error"]
    assert report["pong"] is True


def test_a_view_probe_writing_non_utf8_output_reports_its_exit_and_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """S0153 round 1, V1-2: bytes that are not UTF-8 are decoded with replacement, so the report says the probe
    exited 1 with its stderr, never that it did not exit."""
    probe = "sys.stderr.buffer.write(b'Fatal: /opt/caf\\xe9/lib not found\\n'); sys.stderr.flush(); raise SystemExit(1)"
    monkeypatch.setattr(selfcheck, "ENGINE_VIEW", probe)
    _path, _app, error = selfcheck.engine_view(Path(sys.executable), engine_site())
    detail = detail_of(error)
    assert detail["exit"] == 1
    assert detail["stderr"] == "Fatal: /opt/caf\ufffd/lib not found\n"


def test_the_detail_shows_the_probes_own_environment_and_working_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S0153 round 1, V1-3: the env listed is the one the probe ran under (the engine's rule: no `PYTHON*` from the
    parent, `PYTHONHASHSEED=0`), a loader variable kept, and the working folder is this process's."""
    monkeypatch.setenv("PYTHONFOO", "bar")
    monkeypatch.setenv("LD_FOO", "baz")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(selfcheck, "ENGINE_VIEW", "raise SystemExit(2)")
    _path, _app, error = selfcheck.engine_view(Path(sys.executable), engine_site())
    detail = detail_of(error)
    env = detail["env"]
    assert isinstance(env, dict)
    assert env.get("LD_FOO") == "baz"  # pyright: ignore[reportUnknownMemberType]
    assert env.get("PYTHONHASHSEED") == "0"  # pyright: ignore[reportUnknownMemberType]
    assert "PYTHONFOO" not in env
    assert detail["cwd"] == selfcheck.mask_home(str(tmp_path.resolve()), selfcheck.home_folder())


def test_a_listed_variable_named_like_a_secret_shows_only_its_name() -> None:
    """S0153 round 1, V1-4. Must not pass: the value of a listed variable whose name holds TOKEN, SECRET, KEY or
    PASSWORD (any case) is never written."""
    env = {
        "FT_SHELL_TOKEN": "x1x",
        "PYTHON_KEYRING": "x2x",
        "ld_secret_dir": "x3x",  # a fake value  privacy-scan: allow secret-entropy
        "APPIMAGE_Password": "x4x",  # a fake value  privacy-scan: allow secret-entropy
        "PYTHONPATH": "/b",
    }
    text = selfcheck.view_failure_detail(["py"], 1, "", "", env, "/", None)
    for value in ("x1x", "x2x", "x3x", "x4x"):
        assert value not in text
    assert json.loads(text)["env"] == {
        "APPIMAGE_Password": "<hidden>",
        "FT_SHELL_TOKEN": "<hidden>",
        "PYTHONPATH": "/b",
        "PYTHON_KEYRING": "<hidden>",
        "ld_secret_dir": "<hidden>",
    }


def test_a_home_reached_through_a_link_is_masked_in_its_real_spelling(tmp_path: Path) -> None:
    """S0153 round 1, V1-1. Must not pass: a home that is a symbolic link leaks through its real path (what
    `os.getcwd()` and a resolved path give)."""
    real = tmp_path / "data" / "someone"
    real.mkdir(parents=True)
    link = tmp_path / "home_someone"
    link.symlink_to(real, target_is_directory=True)
    real_text = str(real.resolve())
    assert selfcheck.mask_home(f"{real_text}/work", str(link)) == "~/work"
    assert selfcheck.mask_home(f"{link}/work", str(link)) == "~/work"


def test_a_windows_home_is_masked_in_any_case_and_with_either_slash() -> None:
    """S0153 round 1, V1-1. Must not pass: Windows paths ignore case and take both slashes, so each spelling of the
    home is masked there; elsewhere the case is kept, since another case is another folder."""
    home = ntpath.join("C:\\", "Users", "Someone")  # built at run time: no home-shaped literal (INV-23's scan)
    forward = home.replace("\\", "/")

    def win(text: str, home: str) -> str:
        return selfcheck.mask_home(text, home, windows=True, real=str)

    assert win(home.lower() + r"\AppData\python.exe", home) == r"~\AppData\python.exe"
    assert win(f"Fatal: {forward}/AppData/x", home) == "Fatal: ~/AppData/x"
    assert win(home.upper(), home) == "~"
    assert win(forward.lower() + "/x", forward) == "~/x"
    posix_home = posixpath.join("/", "Users", "Someone")
    posix = selfcheck.mask_home(posix_home.lower() + "/x", posix_home, windows=False, real=str)
    assert posix == posix_home.lower() + "/x"


def test_a_sql_check_child_that_does_not_answer_is_the_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """S2504 round 2 (V2-F3): the packaged self-check runs the SQL-check child; an answer other than the probe's is the
    report's `error`, which both judges fail on (`smoke.rs`, `build_sidecar.py`)."""
    assert selfcheck.sql_child_error() is None

    def silent(_statements: object) -> list[Unchecked]:
        return [Unchecked("not_checked")] * 2

    monkeypatch.setattr(selfcheck, "prepare_apart", silent)
    error = selfcheck.sql_child_error()
    assert error is not None
    assert error.startswith("sql child: ")


@pytest.mark.parametrize("reason", ["not_a_mirror", "out_of_memory", "not_published"])
def test_a_run_child_that_gives_another_reason_is_the_reports_error(
    monkeypatch: pytest.MonkeyPatch, reason: Literal["not_a_mirror", "out_of_memory", "not_published"]
) -> None:
    """V4-F6: only "there is no such file" shows that the child looked for the one it was given."""

    def another(*_: object, **__: object) -> MirrorUnavailable:
        return MirrorUnavailable(reason, "")

    monkeypatch.setattr(selfcheck.RunSql, "query", another)
    error = selfcheck.sql_child_error()
    assert error is not None
    assert reason in error


def test_a_run_child_that_does_not_answer_is_the_reports_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """S2514: a dashboard's statements run in a child of the same interpreter, on another entry."""

    def silent(*_: object, **__: object) -> NoAnswer:
        return NoAnswer("failed")

    monkeypatch.setattr(selfcheck.RunSql, "query", silent)
    error = selfcheck.sql_child_error()
    assert error is not None
    assert error.startswith("sql child: ")
    assert "NoAnswer" in error
