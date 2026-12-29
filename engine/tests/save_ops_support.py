"""Helpers other test modules use, moved out of `tests.test_save_ops` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel.ledger_set import encode
from ledger_engine.ledger import overlay
from ledger_engine.ledger.policy import DesktopPolicy
from ledger_engine.mirror import publish as pb
from ledger_engine.protocol.server import Engine
from tests.fs.real_volume import app_identity
from tests.mirror.publish_support import publish_job

PRE = b"2026-01-01 open Assets:Cash\n"


POST = "2026-01-01 open Assets:Cash\n2026-01-01 open Expenses:Food\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Channel:
    """The protocol channel: what the engine sent, and `proceed` for the request's gate when `proceed` is set."""

    def __init__(self, rid: int, *, proceed: bool) -> None:
        self.sent: list[dict[str, Any]] = []
        self._rid = rid
        self._proceed = proceed

    def send(self, raw: bytes) -> None:
        self.sent.append(json.loads(raw))

    def read_line(self) -> bytes:
        if not self._proceed:
            return b""
        return json.dumps({"v": 7, "id": self._rid, "op": "save", "control": "proceed"}).encode() + b"\n"


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    return save_setup(tmp_path)


def save_setup(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    """The ledger, the app folder and a save's params, with the open's publish done through the real port (macOS, Linux
    and, since S0150, Windows). A plain function too, for a test whose skip must come first: `unittest.skipUnless` on a
    plain function fires only when the function is called, after its fixtures (S0113 round 2)."""
    ledger = tmp_path / "L"
    ledger.mkdir()
    main = ledger / "main.bean"
    main.write_bytes(PRE)
    ald = tmp_path / "app"
    (ald / "locks").mkdir(parents=True)
    return main, ald, published_save(main, ald, POST)


def published_save(main: Path, ald: Path, post: str) -> dict[str, Any]:
    """A save's params for the ledger at `main` (its whole text to `post`), after the open's publish into the cache
    beside `ald` (`engine`'s default), so the save's gate finds the ledger's generation."""
    loaded = overlay.load(str(main), {}, DesktopPolicy())
    assert isinstance(loaded, overlay.Loaded)
    cache = ald.parent / "cache"
    cache.mkdir(exist_ok=True)
    published = publish_job(for_this_os(), cache, main, ledger=loaded.fingerprint.ledger_set)  # the gate reads it
    assert isinstance(published, pb.Published), published
    return {
        "session": "s1",
        "job": "j7",
        "workspace_key": "k1",
        "lineage": "lin1",
        "root": str(main),
        "changes": [{"path": str(main), "pre": sha(main.read_bytes()), "post": post}],
        "fingerprint": encode(loaded.fingerprint).decode("ascii"),
        "app_local_data": str(ald),
        "confine": None,
    }


def engine(ald: Path | None, cache: Path | None = None) -> Engine:
    """An engine holding the lock under `ald`, started with the app cache `cache` (default: `ald`'s sibling `cache`,
    the setup's; S0087: the cache is anchored at the start, never named by a request)."""
    if cache is None and ald is not None:
        cache = ald.parent / "cache"
    e = Engine(
        engine_lock_held=None if ald is None else str(ald / "locks" / "engine.lock"),
        app_folder_id=None if ald is None else app_identity(ald),
        app_cache=None if cache is None else str(cache),
    )
    assert json.loads(e.handle(b'{"v":7,"id":0,"op":"handshake","params":{}}'))["ok"]
    return e


def request(op: str, params: dict[str, Any], rid: int = 1) -> bytes:
    return json.dumps({"v": 7, "id": rid, "op": op, "params": params}).encode()


def recorded_folder(folder: Path) -> dict[str, Any]:
    """A save's `confine` for `folder`: its real path and its mark as the port gives it (what a test copy records)."""
    path = os.path.realpath(folder)
    m = for_this_os().open_dir(path).mark()
    return {"path": path, "volume": m.volume, "fs_type": m.fs_type, "born": m.born}
