"""The switcher list's rule: each registered workspace's status, read-only (S0196, BL-0342).

Spec: the S0196 brief's status rule, from ADR-0018 (no server-side "current workspace": Open now is the
open-workspace record's serving key), engine-jobs §8.1 "Afterwards" (what blocks an open: `blocking_for` by key and
lineage; a run that never listed or failed blocks every open), §9.1 step 1 (the read-only assessment comes before the
latest report, so Unavailable before Blocked), INV-29 (the list writes nothing: no folder created, nothing changed);
the owner's words on the switch mock-up (2026-11-30, "The rest looks good": Open now, Available, Unavailable,
Blocked); the registry's order (`recent`: the last opened first).
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.platform.engine import JournalFile, UnlistedFolder
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import EngineUnavailableDetails, ErrorCode, error
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import Row, WorkspaceKey
from app.workspaces.listing import Listed, listing, reachable, status_of
from app.workspaces.open_record import Closing, NotRun, OpenRecord, RecoveryRan, Serving, Shut
from app.workspaces.text import STATUSES, status_text

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

KA = WorkspaceKey("aaaaaaaaaaaaaaaa")
KB = WorkspaceKey("bbbbbbbbbbbbbbbb")
LIN_A = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")
LIN_B = LineageId("0192f3a4-5b6c-7d8e-9f00-000000000000")
CLEAN: Outcome = Done(Report(listed=True))
NO_MODES = "POSIX mode bits, as a normal user"


def row(key: str = KA, folder: str = "/books/a", *, lineage: str = LIN_A, when: int = 1, **kw: object) -> Row:
    return Row(
        WorkspaceKey(key),
        folder,
        folder,
        LineageId(lineage),
        kw.pop("ledger", None),  # type: ignore[arg-type]
        datetime(2026, 11, when, tzinfo=UTC),
        **kw,  # type: ignore[arg-type]
    )


def journal(*, key: str | None = "cccccccccccccccc", lineage: str | None = None, readable: bool = True) -> Journal:
    files = (JournalFile("/elsewhere/main.beancount", "k1", created=False),)
    return Journal("/app/local/k/journal", "j1.open", readable, key, lineage, files)


def blocked_by(j: Journal) -> Outcome:
    return Done(Report(listed=True, blocking=(Blocking(j, "stopped"),)))


def status(r: Row, *, serving: str | None = None, recovered: Outcome | None = CLEAN, ok: bool = True) -> str:
    return status_of(r, serving=serving, recovered=recovered, reachable=ok)


# -- the rule --------------------------------------------------------------------------------------------------------


def test_the_serving_workspace_is_open_now_and_nothing_else_is() -> None:
    assert status(row(), serving=KA) == "open_now"
    assert status(row(KB, lineage=LIN_B), serving=KA) == "available"


def test_open_now_wins_over_what_a_look_or_the_report_would_say() -> None:
    """The open workspace is not looked at again: it is open."""
    assert status(row(), serving=KA, ok=False, recovered=blocked_by(journal(key=KA))) == "open_now"


@pytest.mark.parametrize(
    "phase",
    [Closing(KA, "READY"), Shut(NotRun(), switching=False), Shut(RecoveryRan(1, CLEAN), switching=True)],
    ids=["closing", "shut", "switching"],
)
def test_never_open_now_for_a_record_that_is_not_serving_it(phase: object) -> None:
    """Must not pass: Open now for a closing workspace or with none open (ADR-0018: the record's serving key only)."""
    record = OpenRecord(phase, 1, CLEAN)  # type: ignore[arg-type]
    (only,) = listing((row(),), record, lambda _r: True)
    assert only.status == "available"


def test_a_folder_it_cannot_look_at_is_unavailable() -> None:
    assert status(row(), ok=False) == "unavailable"


def test_unavailable_comes_before_blocked_as_the_switch_judges_a_target() -> None:
    """§9.1 step 1: the read-only assessment of the folder comes before the latest report."""
    assert status(row(), ok=False, recovered=blocked_by(journal(key=KA))) == "unavailable"


def test_blocked_by_its_own_key() -> None:
    assert status(row(), recovered=blocked_by(journal(key=KA))) == "blocked"


def test_blocked_by_its_lineage_under_another_key() -> None:
    """A journal of the same lineage (the folder moved or copied, §8.1) blocks it."""
    assert status(row(), recovered=blocked_by(journal(key="dddddddddddddddd", lineage=LIN_A))) == "blocked"


def test_blocked_by_a_journal_whose_record_cannot_be_read() -> None:
    assert status(row(), recovered=blocked_by(journal(key=None, readable=False))) == "blocked"


def test_not_blocked_by_another_workspace_s_journal() -> None:
    """Must not pass: Blocked for a workspace the report does not block (INV-32 as reworded 2026-11-29)."""
    assert status(row(), recovered=blocked_by(journal(key=KB, lineage=LIN_B))) == "available"


@pytest.mark.parametrize(
    "recovered",
    [
        Done(Report(listed=False, why_not_listed="unavailable")),
        Done(Report(listed=True, unlisted=(UnlistedFolder("/app/local/k/journal", 13),))),
        Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("cannot_start"))),
        Done("not a report"),
    ],
    ids=["never-listed", "unlisted-folder", "no-engine", "not-a-report"],
)
def test_a_run_that_did_not_list_or_failed_blocks_every_row(recovered: Outcome) -> None:
    """Fail closed, as the record's own check (§8.1: a run that never listed blocks every open)."""
    assert status(row(), recovered=recovered) == "blocked"


def test_no_recover_all_yet_blocks_nothing() -> None:
    assert status(row(), recovered=None) == "available"


def test_every_status_has_its_words_in_one_home() -> None:
    """The owner's words on the switch mock-up (2026-11-30)."""
    assert {s: status_text(s) for s in STATUSES} == {
        "open_now": "Open now",
        "available": "Available",
        "unavailable": "Unavailable",
        "blocked": "Blocked",
    }


def test_the_list_is_the_registry_s_rows_last_opened_first() -> None:
    rows = (row(KA, when=1), row(KB, "/books/b", lineage=LIN_B, when=3), row("eeeeeeeeeeeeeeee", "/c", when=2))
    record = OpenRecord(Serving(KA, "READY"), 1, CLEAN)
    out = listing(rows, record, lambda _r: True)
    assert [x.row.key for x in out] == [KB, "eeeeeeeeeeeeeeee", KA]
    assert out[2] == Listed(rows[0], "open_now")


def test_the_serving_row_is_not_looked_at() -> None:
    """The look is for the others only (one `stat` per folder, never for the open workspace)."""
    looked: list[str] = []

    def look(r: Row) -> bool:
        looked.append(r.key)
        return True

    rows = (row(KA), row(KB, "/books/b", lineage=LIN_B))
    listing(rows, OpenRecord(Serving(KA, "WARMING"), 1, CLEAN), look)
    assert looked == [KB]


# -- the look (I/O, read-only) ---------------------------------------------------------------------------------------


def tree(root: Path) -> list[tuple[str, int]]:
    return sorted((str(p.relative_to(root)), p.stat().st_mtime_ns) for p in root.rglob("*"))


def test_a_folder_is_reachable(tmp_path: Path) -> None:
    folder = tmp_path / "Books"
    folder.mkdir()
    assert reachable(row(folder=str(folder))) is True


def test_a_missing_folder_is_not_reachable_and_is_never_made(tmp_path: Path) -> None:
    before = tree(tmp_path)
    assert reachable(row(folder=str(tmp_path / "Gone" / "Books"))) is False
    assert tree(tmp_path) == before


def test_a_file_in_place_of_the_folder_is_not_reachable(tmp_path: Path) -> None:
    (tmp_path / "Books").write_text("x")
    assert reachable(row(folder=str(tmp_path / "Books"))) is False


def test_a_missing_external_ledger_root_file_is_not_reachable(tmp_path: Path) -> None:
    """`Row.ledger` is the external ledger's root file (ADR-0017): it must be a file there."""
    folder = tmp_path / "Books"
    folder.mkdir()
    ledger = tmp_path / "Elsewhere" / "main.beancount"
    assert reachable(row(folder=str(folder), ledger=str(ledger))) is False
    ledger.parent.mkdir()
    ledger.mkdir()
    assert reachable(row(folder=str(folder), ledger=str(ledger))) is False  # a folder where the file should be
    ledger.rmdir()
    ledger.write_text("x")
    assert reachable(row(folder=str(folder), ledger=str(ledger))) is True


NO_LINKS = "this system does not let the test make a symlink"


def _link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as e:  # Windows without the right to make links
        raise pytest.skip.Exception(NO_LINKS) from e


def test_a_link_to_a_folder_is_reachable_as_the_open_follows_it(tmp_path: Path) -> None:
    """@regression-guard (round 1, V3; the base follows links): the look follows a link, as the open's probe does, so
    a workspace reached by a link is Available. Kills the `os.lstat` mutant of `_there`."""
    target = tmp_path / "Real"
    target.mkdir()
    _link(tmp_path / "Books", target)
    assert reachable(row(folder=str(tmp_path / "Books"))) is True


def test_a_link_whose_target_is_gone_is_not_reachable(tmp_path: Path) -> None:
    """@regression-guard (round 1, V3): a dangling link (its drive unplugged, its folder moved) is Unavailable, never
    Available because the link itself exists."""
    _link(tmp_path / "Books", tmp_path / "Gone")
    assert reachable(row(folder=str(tmp_path / "Books"))) is False


def test_a_path_the_system_refuses_is_not_reachable() -> None:
    """A path with a NUL (JSON can hold one) makes `stat` raise ValueError: Unavailable, never an error of the list."""
    assert reachable(row(folder="/books/a\x00b")) is False


def test_a_folder_it_may_not_read_is_not_reachable(tmp_path: Path) -> None:
    if sys.platform == "win32" or os.geteuid() == 0:
        raise pytest.skip.Exception(NO_MODES)
    folder = tmp_path / "Books"
    folder.mkdir()
    folder.chmod(0)
    try:
        assert reachable(row(folder=str(folder))) is False
    finally:
        folder.chmod(0o700)


def test_the_look_writes_nothing_in_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / "main.beancount").write_text("x")
    before = tree(tmp_path)
    assert reachable(row(folder=str(folder))) is True
    assert tree(tmp_path) == before
