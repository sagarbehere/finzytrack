"""The session store's drafts made by an edit (`app.platform.sessions`, "Hand lines"; S1526, I6 part P6; BL-1551;
shared-layer §2.8), over real files in a temporary folder, with Import's family.

Spec: a draft an edit makes is read from the log alone, whatever the import's size, in the order made, and stays through
every fold. The snapshot states how large the log is after a fold, so a log that lost one of the lines the fold kept is
damage, never an import with fewer lines. A crash between the fold's snapshot and the log's rewrite is no damage.

Must not pass: a kept line lost and not noticed; a session called damaged that a crash or an earlier build left as it
is."""

from __future__ import annotations

import errno
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.platform import sessions
from app.platform.adapters import session_files
from app.platform.sessions import EDITS, SESSION, SessionStore, Unreadable, View, draft_target
from tests.platform.session_segments_support import as_format, begun, made, never, ok, rows, seen, setting, state
from tests.platform.session_segments_support import store as store
from tests.platform.session_store_support import WINDOW, echo, root, uid
from tests.platform.steps import Step

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.cap("CAP-IMP-SESSION-PERSIST")]


def hand(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    return store.hand_lines(WINDOW, session_id, lambda d: d, never)


def fold(store: SessionStore, folder: Path, session_id: str) -> None:
    assert store._fold(folder, seen(store, session_id), never, None) is not None  # pyright: ignore[reportPrivateUsage]


@pytest.fixture
def folded(store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    """Two drafts made by edits, one edited, between edits of a source's: folded, so the log holds only theirs."""
    monkeypatch.setattr(SessionStore, "_maybe_fold", lambda *_a: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    session_id, _ = begun(store, rows(0, 3, pad=50))
    for step in (made("h1", payee="A"), setting("d1", payee="X"), made("h2", payee="B"), setting("h1", payee="C")):
        ok(store.stage(WINDOW, session_id, uid(), step))
    folder = root(tmp_path) / session_id
    fold(store, folder, session_id)
    assert len((folder / EDITS).read_bytes().splitlines()) == 3
    return folder, session_id


def test_they_are_read_from_the_log_alone(
    store: SessionStore, folded: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_file(*_a: Any) -> Any:
        raise AssertionError

    monkeypatch.setattr(sessions, "_records", no_file)
    assert [(d["draft_id"], d["payee"]) for d in hand(store, folded[1])] == [("h1", "C"), ("h2", "B")]


def test_an_edit_makes_a_draft_only_by_saying_so(store: SessionStore, folded: tuple[Path, str]) -> None:
    ok(store.stage(WINDOW, folded[1], uid(), setting("nobody", payee="?")))
    assert [d["draft_id"] for d in hand(store, folded[1])] == ["h1", "h2"]


def without(at: int) -> Callable[[list[bytes]], list[bytes]]:
    return lambda lines: lines[:at] + lines[at + 1 :]


def without_all(lines: list[bytes]) -> list[bytes]:
    return lines[3:]


@pytest.mark.parametrize("later", [0, 1, 3], ids=["just folded", "a call since", "three calls since"])
@pytest.mark.parametrize("lost", [without(0), without(1), without(2), without_all], ids=["1st", "2nd", "3rd", "all"])
def test_a_lost_line_a_fold_kept_is_damage_to_every_read_and_call(
    store: SessionStore, folded: tuple[Path, str], later: int, lost: Callable[[list[bytes]], list[bytes]]
) -> None:
    folder, session_id = folded
    for i in range(later):
        ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee=f"P{i}")))
    lines = (folder / EDITS).read_bytes().splitlines(keepends=True)
    (folder / EDITS).write_bytes(b"".join(lost(lines)))
    held = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    for call in (
        lambda: store.view(WINDOW, session_id),
        lambda: hand(store, session_id),
        lambda: store.stage(WINDOW, session_id, uid(), setting("d0", payee="Z")),
    ):
        with pytest.raises(Unreadable):
            call()
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == held
    assert store.remove_damaged(WINDOW, session_id)  # the window's way out


def test_a_crash_before_the_log_is_written_again_is_no_damage(
    store: SessionStore, folded: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fold's snapshot is in place and the old log still there: read, called and folded on, with nothing lost and
    no edit applied twice."""
    folder, session_id = folded
    ok(store.stage(WINDOW, session_id, uid(), setting("h2", payee="D")))
    ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="E")))
    before, real = state(store, session_id), session_files.replace

    def crashed(where: Path, name: str, data: Any) -> None:
        if name == EDITS:
            raise OSError(errno.EIO, "crashed")
        real(where, name, data)

    for calls in range(3):
        with monkeypatch.context() as m:
            m.setattr(session_files, "replace", crashed)
            with pytest.raises(OSError, match="crashed"):
                fold(store, folder, session_id)
        assert state(store, session_id) == before
        for i in range(calls):
            ok(store.stage(WINDOW, session_id, uid(), setting("d2", payee=f"P{i}")))
        before = state(store, session_id)
    fold(store, folder, session_id)
    assert state(store, session_id) == before


@pytest.mark.inv("INV-17")
def test_an_earlier_builds_folded_session_reads_whatever_its_log_holds(
    store: SessionStore, folded: tuple[Path, str]
) -> None:
    """Format 5 did not state the size: nothing is said of the kept lines until this build's next fold."""
    folder, session_id = folded
    as_format(5, folder)
    before = state(store, session_id)
    ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="Z")))
    assert state(store, session_id)[2] == before[2]
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert (json.loads((folder / SESSION).read_bytes())["format"], v.kept) == (sessions.FORMAT, None)
    fold(store, folder, session_id)
    assert seen(store, session_id).kept is not None


@pytest.mark.parametrize("kept", [[1], [1, 2, 3], ["1", 2], [True, 2], [-1, 2], 7, {}], ids=str)
def test_a_size_of_another_shape_is_damage(store: SessionStore, folded: tuple[Path, str], kept: Any) -> None:
    folder, session_id = folded
    value = json.loads((folder / SESSION).read_bytes())
    value["kept"] = kept
    (folder / SESSION).write_bytes(json.dumps(value).encode())
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


def test_a_call_that_lands_while_all_is_read_is_read_whole_or_not_at_all(
    store: SessionStore, folded: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """F1: one call that edits a source's draft and one made by an edit, landing after the log was first read, its
    snapshot refused by the disk, so nothing says that the read met it. Must not pass: half of the call."""
    _, session_id = folded
    (source,) = seen(store, session_id).sources
    both = tuple((draft_target(d), {"set": {"payee": "both"}}) for d in ("d0", "h1"))
    real_lines, real_replace = SessionStore._lines, session_files.replace  # pyright: ignore[reportPrivateUsage]
    landed: list[bool] = []

    def full(where: Path, name: str, data: Any) -> None:
        if name == SESSION:
            raise OSError(errno.ENOSPC, "full")
        real_replace(where, name, data)

    def lines(self: SessionStore, *a: Any, **k: Any) -> Any:
        yield from real_lines(self, *a, **k)
        if not landed:
            landed.append(True)
            with monkeypatch.context() as m:
                m.setattr(session_files, "replace", full)
                ok(store.stage(WINDOW, session_id, uid(), Step("edited", echo, edits=both)))

    monkeypatch.setattr(SessionStore, "_lines", lines)
    got = store.drafts(WINDOW, session_id, [source.source_id], lambda d: d, never, hand=True)
    assert landed
    assert len({d["payee"] == "both" for d in got if d["draft_id"] in ("d0", "h1")}) == 1
