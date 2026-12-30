"""The folder identity op on the protocol (`ledger_engine.protocol.identify`; engine-jobs §6.3; ADR-0017; S0184),
on the real file system (fresh `tmp_path` folders).

Spec: `identify` answers the canonical path and the `path_key` of a folder, as §6.3 defines them ("the identity of
every fingerprint entry, journal match and registry deduplication"); the sidecar's open chooses the registry key from
it, so another spelling of one folder (a link to it, another case on a case-insensitive volume) gets the same key. It
writes nothing, and only an engine that holds the engine lock answers it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.ledger import paths
from tests.save_ops_support import Channel, engine, request

pytestmark = pytest.mark.inv("INV-29")


def call(ald: Path | None, path: str) -> dict[str, Any]:
    return json.loads(engine(ald).handle(request("identify", {"path": path}, 2), Channel(2, proceed=False)))


@pytest.fixture
def ald(tmp_path: Path) -> Path:
    path = tmp_path / "app"
    (path / "locks").mkdir(parents=True)
    (tmp_path / "cache").mkdir()
    return path


def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(root.rglob("*"))}


def test_identify_answers_the_folders_canonical_path_and_its_path_key(ald: Path, tmp_path: Path) -> None:
    books = tmp_path / "Books"
    books.mkdir()
    reply = call(ald, str(books))
    assert reply["ok"], reply
    expected = paths.identify(for_this_os(), str(books))
    assert reply["result"] == {"canonical": expected.canonical, "key": expected.key}


def test_a_link_to_the_folder_has_the_folders_identity(ald: Path, tmp_path: Path) -> None:
    books = tmp_path / "Books"
    books.mkdir()
    link = tmp_path / "Link"
    link.symlink_to(books, target_is_directory=True)
    direct, through = call(ald, str(books)), call(ald, str(link))
    assert direct["ok"], direct
    assert through["ok"], through
    assert through["result"] == direct["result"]


def test_identify_writes_nothing(ald: Path, tmp_path: Path) -> None:
    books = tmp_path / "Books"
    (books / ".finzytrack").mkdir(parents=True)
    (books / "main.beancount").write_bytes(b"2026-01-01 open Assets:Cash\n")
    before = snapshot(tmp_path)
    assert call(ald, str(books))["ok"]
    assert snapshot(tmp_path) == before


def test_only_an_engine_holding_the_engine_lock_answers_it(tmp_path: Path) -> None:
    books = tmp_path / "Books"
    books.mkdir()
    reply = call(None, str(books))
    assert not reply["ok"]
    assert reply["error"]["key"] == "engine.no_engine_lock"


def test_a_relative_path_is_refused(ald: Path) -> None:
    reply = call(ald, "Books")
    assert not reply["ok"]
    assert reply["error"]["key"] == "protocol.invalid_params"
