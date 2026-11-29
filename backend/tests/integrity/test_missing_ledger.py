"""P1 integrity test L10.M-1 (review:27 §1(d); review:L10-verif M-1), at the boot, the first open built (S0173).

Spec: ADR-0019 ("Never an auto-created ledger. A missing ledger is `LEDGER_UNAVAILABLE`"), INV-29 ("a missing ledger is
never created implicitly"), INV-30 (opening never writes the folder; "N times leaves the folder's bytes unchanged").
The boot is asked to open a workspace whose ledger file was moved away (or a sync client is mid-replace), or whose
whole folder is gone: `GET /api/boot` answers `LEDGER_UNAVAILABLE`, and the parent folder is byte-identical
afterwards, folders included. The switch's open runs the same assessment (BL-0102). Interface:
`app.boot.sequence.Boot` with the real probe (`app.workspaces.probe`), served by `app.api.create_app`.

Tagged `closes("L10.M-1")`: the row is closed by this test between the slice's hand-off and its landing
(`scripts/tests/test_check_invariants.py`, `p1_closing`).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.api import create_app
from app.boot.sequence import Boot
from app.platform.engine_jobs.recovery import Report
from app.platform.engine_jobs.scheduler import Done
from app.workspaces.access import Unknown
from app.workspaces.probe import probe_workspace
from tests.api.support import FakeContainer, FixedAccess, RecordingLog, client

pytestmark = [pytest.mark.inv("INV-29"), pytest.mark.inv("INV-30"), pytest.mark.cap("CAP-DATA-BOOT")]

DEADLINE = 10.0
LEDGER = 'option "operating_currency" "USD"\n2026-01-01 open Assets:Checking USD\n'
MANIFEST = (
    '{"format": 1, "min_reader": 1, "lineage_id": "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6", '
    '"ledger": {"root": "main.beancount"}}\n'
)


def tree(root: Path) -> dict[str, bytes | None]:
    """Every path under `root`, folders included (as None), with each file's bytes."""
    return {p.relative_to(root).as_posix(): None if p.is_dir() else p.read_bytes() for p in sorted(root.rglob("*"))}


def workspace(parent: Path) -> Path:
    folder = parent / "W"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(MANIFEST)
    (folder / "main.beancount").write_text(LEDGER)
    return folder


def boot_answer(target: Path) -> dict[str, object]:
    boot = Boot(target, probe=probe_workspace, log=RecordingLog())
    boot.start(Done(Report(listed=True)))  # the boot's recover-all found nothing to recover
    assert boot.wait(DEADLINE) is not None
    container = FakeContainer(FixedAccess(Unknown()), boot=boot)  # pyright: ignore[reportArgumentType]
    return client(create_app(lambda: container)).get("/api/boot").json()["data"]


@pytest.mark.closes("L10.M-1")
@pytest.mark.parametrize(
    ("case", "reason"),
    [("ledger file deleted", "ledger_missing"), ("folder moved away", "folder_missing")],
)
def test_a_missing_ledger_is_unavailable_and_never_created(tmp_path: Path, case: str, reason: str) -> None:
    books = tmp_path / "books"
    folder = workspace(books)
    if case == "ledger file deleted":
        (folder / "main.beancount").unlink()
    else:
        shutil.rmtree(folder)
    before = tree(books)

    answer = boot_answer(folder)

    workspace_answer = answer["workspace"]
    assert isinstance(workspace_answer, dict)
    assert workspace_answer["phase"] == "LEDGER_UNAVAILABLE"
    assert workspace_answer["problem"]["details"]["reason"] == reason
    assert tree(books) == before  # nothing created, written, renamed or removed (INV-29, INV-30)
    assert not (folder / "main.beancount").exists()


def test_a_workspace_that_may_open_is_assessed_n_times_and_stays_byte_identical(tmp_path: Path) -> None:
    """INV-30's "N times": every boot of a complete workspace only looks at it."""
    books = tmp_path / "books"
    folder = workspace(books)
    before = tree(books)
    for _ in range(5):
        answer = boot_answer(folder)
        workspace_answer = answer["workspace"]
        assert isinstance(workspace_answer, dict)
        assert workspace_answer["phase"] == "READY"
    assert tree(books) == before
