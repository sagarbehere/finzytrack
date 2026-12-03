"""The dev launcher's copy-in (S0216, BL-0380; `scripts/copy_in.py`): a ledger copied into a new workspace folder by the
product's `copy` job (engine-jobs §8.2, S0081), with the real engine, on synthetic ledgers in temp folders. Written from
the slice's brief: the source and its folder are only read; the new folder is a workspace (its manifest, the ledger's
root); a running Finzytrack on the same app folder refuses the copy (ADR-0062 decision 3); a v0.3 install's write lock
is named, so a held one refuses the copy with ADR-0062's words (INV-26)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from app.platform.adapters.app_folder import AppFolder, prepare
from app.platform.adapters.instance_lock import InstanceLock, take_instance_lock
from tests.windows_pending import POSIX_SUPERVISION

BACKEND = Path(__file__).resolve().parents[1]
ENGINE_VENV = BACKEND.parent / "engine" / ".venv"
SCRIPT = BACKEND / "scripts" / "copy_in.py"

pytestmark = pytest.mark.skipif(not ENGINE_VENV.is_dir(), reason="needs the engine's environment (engine/.venv)")

LEDGER = """option "operating_currency" "USD"
2020-01-01 open Assets:Cash USD
2020-01-01 open Expenses:Food USD
2020-01-02 * "Shop" "lunch"
  Expenses:Food  10.50 USD
  Assets:Cash
"""


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("copy_in", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tree(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
        for p in sorted(folder.rglob("*"))
    }


def run(source: Path, target: Path, app: Path) -> subprocess.CompletedProcess[str]:
    (app / "cache").mkdir(parents=True, exist_ok=True)
    return subprocess.run(  # noqa: S603 (this interpreter and the script under test)
        [
            sys.executable,
            "-I",
            str(SCRIPT),
            "--source",
            str(source),
            "--target",
            str(target),
            "--app-local-data",
            str(app / "data"),
            "--app-cache",
            str(app / "cache"),
            "--engine-venv",
            str(ENGINE_VENV),
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


@pytest.fixture
def books(tmp_path: Path) -> Path:
    folder = tmp_path / "books"
    folder.mkdir()
    (folder / "main.beancount").write_text(LEDGER, encoding="utf-8")
    return folder


def test_a_ledger_is_copied_into_a_new_workspace_and_its_folder_is_only_read(books: Path, tmp_path: Path) -> None:
    before = tree(books)
    target = tmp_path / "ws"
    done = run(books / "main.beancount", target, tmp_path / "app")
    assert (done.returncode, done.stdout) == (0, f"Copied into {target}.\n"), done.stderr
    manifest = json.loads((target / ".finzytrack" / "workspace.json").read_text(encoding="utf-8"))
    assert manifest["ledger"] == {"root": "main.beancount"}
    assert (target / "main.beancount").read_text(encoding="utf-8") == LEDGER
    assert tree(books) == before


def test_a_folder_that_is_not_empty_is_not_copied_into(books: Path, tmp_path: Path) -> None:
    target = tmp_path / "ws"
    target.mkdir()
    (target / "notes.txt").write_text("mine", encoding="utf-8")
    done = run(books / "main.beancount", target, tmp_path / "app")
    assert done.returncode == 2
    assert done.stdout.startswith("Not copied") or "empty" in done.stdout, done.stdout
    assert tree(target) == {"notes.txt": hashlib.sha256(b"mine").hexdigest()}


def test_a_running_finzytrack_on_the_same_app_folder_refuses_the_copy(books: Path, tmp_path: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    folder = prepare(app / "data")
    assert isinstance(folder, AppFolder)
    held = take_instance_lock(folder)
    assert isinstance(held, InstanceLock)
    try:
        done = run(books / "main.beancount", tmp_path / "ws", app)
    finally:
        held.release()
    assert (done.returncode, done.stdout) == (2, "Not copied: Finzytrack is already running.\n")
    assert not (tmp_path / "ws").exists()


def v03_install(tmp_path: Path) -> Path:
    """v0.3's layout: `<root>/config/config.yaml`, the ledger in `<root>/data/ledgers/`, the lock
    `<root>/data/.write.lock`."""
    root = tmp_path / "v03"
    (root / "config").mkdir(parents=True)
    (root / "config" / "config.yaml").write_text('ledger_file: "./data/ledgers/main.beancount"\n', encoding="utf-8")
    (root / "data" / "ledgers").mkdir(parents=True)
    (root / "data" / "ledgers" / "main.beancount").write_text(LEDGER, encoding="utf-8")
    (root / "data" / ".write.lock").write_bytes(b"")
    return root


def test_the_v03_lock_is_named_only_for_v03s_layout(tmp_path: Path) -> None:
    module = load_script()
    root = v03_install(tmp_path)
    source = root / "data" / "ledgers" / "main.beancount"
    assert module.legacy_locks(source) == (str(root / "data" / ".write.lock"),)
    (root / "config" / "config.yaml").unlink()
    assert module.legacy_locks(source) == ()  # a folder named data alone is not v0.3
    assert module.legacy_locks(tmp_path / "books" / "main.beancount") == ()


@pytest.mark.skipif(sys.platform == "win32", reason=POSIX_SUPERVISION)
def test_a_held_v03_lock_refuses_the_copy_with_adr_0062s_words(tmp_path: Path) -> None:
    if sys.platform == "win32":  # the mark skips it there; this line keeps the Windows type check
        return
    import fcntl  # POSIX only

    root = v03_install(tmp_path)
    before = tree(root)
    with (root / "data" / ".write.lock").open("rb+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # as the old app holds it while it saves
        done = run(root / "data" / "ledgers" / "main.beancount", tmp_path / "ws", tmp_path / "app")
    assert done.returncode == 2
    assert "Quit the old Finzytrack first" in done.stdout, done.stdout
    assert tree(root) == before


def test_a_free_v03_lock_lets_the_copy_run_and_the_install_stays_as_it_was(tmp_path: Path) -> None:
    root = v03_install(tmp_path)
    before = tree(root)
    target = tmp_path / "ws"
    done = run(root / "data" / "ledgers" / "main.beancount", target, tmp_path / "app")
    assert (done.returncode, done.stdout) == (0, f"Copied into {target}.\n"), done.stderr
    assert tree(root) == before


def test_a_target_at_inside_or_around_the_sources_folder_is_refused_and_nothing_is_written(
    books: Path, tmp_path: Path
) -> None:
    """S0216 round 1, F3: the source's folder is only read, so the copy never goes into it (nor around it)."""
    link = tmp_path / "books-link"
    link.symlink_to(books)
    before = tree(books)
    for target in (books / "v04", books / "deep" / "v04", link / "v04", tmp_path):
        done = run(books / "main.beancount", target, tmp_path / "app")
        assert done.returncode == 2, target
        assert "your ledger's folder, which is only read" in done.stdout, done.stdout
        assert tree(books) == before


def test_the_overlap_predicate_accepts_a_sibling_and_refuses_the_folder_itself(books: Path, tmp_path: Path) -> None:
    """The predicate only (the copy into a sibling runs in the first test of this file)."""
    module = load_script()
    assert not module.overlaps_source_folder(books / "main.beancount", tmp_path / "books-v04")
    assert not module.overlaps_source_folder(books / "main.beancount", tmp_path / "book")
    assert module.overlaps_source_folder(books / "main.beancount", books)


def test_another_case_of_the_sources_folder_is_the_same_folder(books: Path, tmp_path: Path) -> None:
    """S0216 round 2, F-R2-2: case is ignored (macOS' default disks), as the launcher ignores it."""
    module = load_script()
    assert module.overlaps_source_folder(books / "main.beancount", Path(str(books).upper()) / "v04")
    done = run(books / "main.beancount", Path(str(books).swapcase()) / "v04", tmp_path / "app")
    assert done.returncode == 2
    assert "your ledger's folder, which is only read" in done.stdout, done.stdout


def test_a_ledger_file_reached_through_a_link_keeps_its_real_folder_out(books: Path, tmp_path: Path) -> None:
    """S0216 round 2, F-R2-1 (the verifier's repro): the folder is the ledger file's own, through a link to the file."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "main.beancount").symlink_to(books / "main.beancount")
    before = tree(books)
    done = run(elsewhere / "main.beancount", books / "v04", tmp_path / "app")
    assert done.returncode == 2, done.stdout
    assert "your ledger's folder, which is only read" in done.stdout
    assert tree(books) == before


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS firmlink spelling of the data volume")
def test_the_firmlink_spelling_is_the_same_folder(books: Path) -> None:
    """S0216 round 2, F-R2-3 (the verifier's repro B): compared by folder identity too, as the launcher compares."""
    module = load_script()
    data = Path(str(Path("/", "System", "Volumes", "Data")) + os.path.realpath(books))
    assert data.is_dir()
    assert module.overlaps_source_folder(books / "main.beancount", data / "v04")


def test_the_refusal_comes_before_the_app_folder_is_touched(books: Path, tmp_path: Path) -> None:
    """S0216 round 2, F-R2-2: refused before `prepare` makes the app folder (nothing is written anywhere)."""
    app = tmp_path / "app"
    done = run(books / "main.beancount", books / "v04", app)
    assert done.returncode == 2
    assert not (app / "data").exists()
