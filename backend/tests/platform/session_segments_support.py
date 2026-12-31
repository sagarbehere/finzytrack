"""Helpers other test modules use, moved out of `tests.platform.test_session_segments` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import set_fields
from app.importing.session_family import FAMILY
from app.platform import sessions, staged
from app.platform.adapters import session_files
from app.platform.callers import Caller
from app.platform.sessions import (
    EDITS,
    SESSION,
    Answered,
    NewSource,
    SessionStore,
    View,
    draft_target,
)
from tests.platform.session_store_support import WINDOW, Clock, echo, root, uid
from tests.platform.steps import Step

type State = tuple[int, list[tuple[Any, list[dict[str, Any]]]], list[dict[str, Any]]]


def open_store(base: Path) -> SessionStore:
    return SessionStore(base / "local" / "k", FAMILY, Clock().now)


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return open_store(tmp_path)


def rows(start: int, n: int, pad: int = 0) -> list[dict[str, Any]]:
    return [{"draft_id": f"d{i}", "payee": f"Payee {i}", "memo": "m" * pad} for i in range(start, start + n)]


def batch(source_id: str, made: list[dict[str, Any]], *, append: bool = True, **meta: Any) -> sessions.Step:
    source = NewSource(source_id, {"batches": 1, **meta}, iter(made), append=append)
    return Step("source_added", echo, source=source)


def begun(store: SessionStore, made: list[dict[str, Any]], owner: Caller = WINDOW) -> tuple[str, str]:
    """A session with one source of these drafts: (session id, source id)."""
    session_id, source_id = uid(), uid()
    out = store.create(owner, session_id, uid(), batch(source_id, made, append=False))
    assert isinstance(out, Answered), out
    return session_id, source_id


def setting(draft: str, **fields: Any) -> sessions.Step:
    return Step("edited", echo, edits=((draft_target(draft), set_fields(fields)),))


def made(draft: str, **fields: Any) -> sessions.Step:
    """An edit that makes a draft of its own, in no source (Import's lines by hand)."""
    return Step("edited", echo, edits=((draft_target(draft), {"add": fields}),))


def ok(out: Any) -> Answered:
    assert isinstance(out, Answered), out
    return out


def seen(store: SessionStore, session_id: str, viewer: Caller = WINDOW) -> View:
    v = store.view(viewer, session_id)
    assert isinstance(v, View), v
    return v


def never() -> bool:
    return False


def state(store: SessionStore, session_id: str) -> State:
    """Everything a caller can read of the session: its revision, each source's facts and drafts (the pages and the
    whole read agree), and its hand lines."""
    v = seen(store, session_id)
    sources: list[tuple[Any, list[dict[str, Any]]]] = []
    for s in v.sources:
        whole = store.drafts(WINDOW, session_id, [s.source_id], lambda d: d, never)
        assert store.page(WINDOW, session_id, s.source_id, 0, 10**6) == whole
        assert len(whole) == s.drafts
        sources.append((dict(s.meta), whole))
    return v.revision, sources, store.hand_lines(WINDOW, session_id, lambda d: d, never)


def bounded(monkeypatch: pytest.MonkeyPatch, size: int) -> None:
    """Import's byte bound set to `size` for the test."""
    bounds = tuple(replace(b, max_bytes=size) if b.family == "import" else b for b in staged.BOUNDS)
    monkeypatch.setattr(staged, "BOUNDS", bounds)


def held_bytes(tmp_path: Path, session_id: str, store: SessionStore) -> int:
    log = (root(tmp_path) / session_id / EDITS).stat().st_size
    return log + sum(s.size for s in seen(store, session_id).sources)


def files_of(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def append_only(store: SessionStore) -> tuple[str, str]:
    return begun(store, rows(0, 30, pad=100))


def append_then_fold(store: SessionStore) -> tuple[str, str]:
    """The next line passes the drafts' size (a hand line among the edits), so the call folds after it is applied."""
    session_id, source_id = begun(store, rows(0, 3, pad=230))
    ok(store.stage(WINDOW, session_id, uid(), made("hand", payee="Cash")))
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="Edited")))
    assert seen(store, session_id).folded_through == 0
    return session_id, source_id


def as_format(written: int, folder: Path) -> None:
    """The session's files as S1515's build (3), S1516's (4) or S1517's (5) wrote them: as this build's, under their
    number, without the log's size after a fold."""
    value = json.loads((folder / SESSION).read_bytes())
    value["format"] = written
    del value["kept"]
    (folder / SESSION).write_bytes(json.dumps(value).encode())


def as_format_2(folder: Path, *, line_only: bool = False) -> None:
    """The session's files as S1035's build wrote them: one drafts file a source, named by `gen`, with its counts beside
    it, and `u` (the edits' bytes) in a line. `line_only`: a crash left the snapshot behind its last line."""

    def old(s: dict[str, Any]) -> dict[str, Any]:
        [[number, drafts, size]] = s["segments"]
        return {"id": s["id"], "meta": s["meta"], "drafts": drafts, "size": size, "gen": number}

    path = folder / SESSION
    value = json.loads(path.read_bytes())
    del value["kept"]
    value["format"], value["sources"] = 2, [old(s) for s in value["sources"]]
    lines = [json.loads(t) for t in (folder / EDITS).read_bytes().splitlines()]
    for line in lines:
        if "s" in line:
            line["s"] = old(line["s"])
        if "t" in line:
            line["u"] = 42
    if line_only:
        value["revision"] -= 1
        value["sources"].pop()
    path.write_bytes(json.dumps(value).encode())
    (folder / EDITS).write_bytes(b"".join(json.dumps(x).encode() + b"\n" for x in lines))


def no_sync(_what: Any) -> None:
    """A sync that does nothing."""


def counted(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """The bytes of drafts written, and no syncs (the cost here is what is written, not the disk's speed)."""
    written = {"bytes": 0}
    real = session_files.write_new

    def counting(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = never) -> None:
        def each() -> Iterator[bytes]:
            for chunk in chunks:
                written["bytes"] += len(chunk) if name.endswith(".jsonl") else 0
                yield chunk

        real(folder, name, each(), stop)

    monkeypatch.setattr(session_files, "write_new", counting)
    monkeypatch.setattr(session_files, "full_sync", no_sync)
    monkeypatch.setattr(session_files, "sync_folder", no_sync)
    return written
