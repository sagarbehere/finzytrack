"""Helpers other test modules use, moved out of `tests.recipes.test_store_operations` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.mirror.query import QueryRunner
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import FakeContainer, FixedAccess, client, create_app
from tests.mcp.support import Agent
from tests.ops.dispatcher_support import Everyone
from tests.recipes.store_support import pack

K = WorkspaceKey("000000000000000c")


class Rig:
    """An open workspace with a dashboards folder and no published mirror; the pin and the runner fail if asked."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        mirror = tmp / "mirror"
        mirror.mkdir()
        self.workspace = tmp / "ws"
        self.folder = self.workspace / ".finzytrack" / "dashboards"
        self.folder.mkdir(parents=True)
        self.container = FakeContainer(FixedAccess(Open(K)))
        ledger = OpenedLedger(str(self.workspace / "main.beancount"), None, str(self.workspace))
        self.ws = WorkspaceContainer(K, str(mirror), GenerationFloors(Everyone()), ledger=ledger)
        self.container.containers[K] = self.ws
        self.container.agents = True

        def refuse(*_args: object, **_kwargs: object) -> Any:
            msg = "a store read touched the mirror (T18, F1)"
            raise AssertionError(msg)

        monkeypatch.setattr(WorkspaceContainer, "pinned", refuse)
        for name in ("run_user_sql", "run_sql", "query"):
            if hasattr(QueryRunner, name):
                monkeypatch.setattr(QueryRunner, name, refuse)
        monkeypatch.setattr(QueryRunner, "__init__", refuse)
        monkeypatch.setattr("app.recipes.operations.from_data", lambda *_args: pack())  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]

    def write(self, name: str, doc: object, indent: int | None = 2) -> Path:
        path = self.folder / name
        path.write_bytes(doc if isinstance(doc, bytes) else json.dumps(doc, indent=indent).encode())
        return path

    def call(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        app = client(create_app(lambda: self.container), raise_app_exceptions=False)
        url = f"/api/w/{K}/ops/{op}"
        if op == "dashboards.validate":
            return app.request("POST", url, json=payload or {})
        return app.request("GET", url, params=payload or {})

    def agent(self) -> Agent:
        return Agent(create_app(lambda: self.container, routers=()))
