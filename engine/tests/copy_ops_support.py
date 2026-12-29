"""Helpers other test modules use, moved out of `tests.test_copy_ops` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, override

import pytest

from tests.save_ops_support import Channel as SaveChannel
from tests.save_ops_support import engine, request

WS_JSON = (
    '{"format": 1, "min_reader": 1, "lineage_id": "7e1c3b52-6a0e-4f43-9d2c-8f1b2c3d4e5f",'
    ' "ledger": {"root": "main.beancount"}}\n'
)


class Channel(SaveChannel):
    """The protocol channel, with `proceed` for a `copy`'s gate."""

    @override
    def read_line(self) -> bytes:
        line = super().read_line()
        return line.replace(b'"op": "save"', b'"op": "copy"')


@pytest.fixture
def ald(tmp_path: Path) -> Path:
    out = tmp_path / "app"
    (out / "locks").mkdir(parents=True)
    return out


def params(target: Path, source: Path, ald: Path, locks: list[str] | None = None) -> dict[str, Any]:
    return {
        "job": "j8",
        "target": str(target),
        "source": str(source),
        "manifest": [{"path": "workspace.json", "text": WS_JSON}],
        "app_local_data": str(ald),
        "legacy_locks": locks or [],
    }


def copy(ald: Path, p: dict[str, Any], *, proceed: bool = True) -> tuple[dict[str, Any], list[Any]]:
    channel = Channel(1, proceed=proceed)
    reply = json.loads(engine(ald).handle(request("copy", p), channel))
    return reply, [m.get("phase") or m.get("event") for m in channel.sent]
