"""A workspace with a real session store for Import's session operations (S0307): the transactions rig's mirror and
gate, and a container whose app folder is the test's own (`local/<key>/import-sessions/`)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from app.importing.core.session import SOURCE_NAME
from app.importing.session_family import FAMILY
from app.platform.callers import Caller
from app.platform.clock import FrozenClock
from app.platform.sessions import Answered, NewSource, SessionStore, View
from app.workspaces.containers import Checks, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import AGENT_KEY_ID, body, client, create_app
from tests.mcp.support import Agent
from tests.platform.steps import Step
from tests.transactions.support import GEN1, GEN2, K, Rig, T

WINDOW = Caller("window")
AGENT = Caller("agent", "Tests", None, AGENT_KEY_ID)  # S1006: the test key's app, as `tests.mcp.support.Agent` is
T0 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
ROOT = "/books/main.beancount"


def uid() -> str:
    return str(uuid.uuid4())


def echo(v: View) -> dict[str, Any]:
    return {"revision": v.revision}


class SessionRig(Rig):
    def __init__(
        self,
        tmp: Path,
        txns: list[T] | None = None,
        accounts: Sequence[tuple[str, str | None, str, str | None]] | None = None,
        meta: Mapping[str, Mapping[str, Any]] | None = None,
        currencies: Mapping[str, Sequence[str]] | None = None,
        commodities: Sequence[str] = (),
        operating: Sequence[str] = (),
        extra: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    ) -> None:
        """`accounts` are `m_accounts` rows (name, kind, open, close); `meta` the `open` metadata of some of them and
        `currencies` the currencies their `open` lists (none: any); `commodities` the codes the ledger has and
        `operating` its operating currencies; `extra` as `write_mirror`'s."""
        options = {"key": "operating_currency", "value_json": json.dumps(list(operating))}
        super().__init__(
            tmp,
            txns or [],
            accounts=accounts,
            commodities=[(code, None) for code in commodities],
            extra={**(extra or {}), **({"m_ledger_options": [options]} if operating else {})},
        )
        for name in (GEN1, GEN2):
            con = sqlite3.connect(self.folder / name)
            try:
                for account, values in (meta or {}).items():
                    con.execute("UPDATE m_accounts SET metadata_json = ? WHERE name = ?", (json.dumps(values), account))
                for account, codes in (currencies or {}).items():
                    con.execute(
                        "UPDATE m_accounts SET currencies_json = ? WHERE name = ?", (json.dumps(list(codes)), account)
                    )
                con.commit()
            finally:
                con.close()
        self.app_local = tmp / "app"
        self.workspace = tmp / "workspace"  # the workspace folder: its `.finzytrack/rules/` (S1509)
        checks = Checks(jobs=cast("Any", None), clock=FrozenClock(T0), app_local_data=self.app_local)
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1", str(self.workspace)), checks
        )
        self.container.agents = True

    @property
    def store(self) -> SessionStore:
        return SessionStore(self.app_local / "local" / K, FAMILY, FrozenClock(T0).now)

    @property
    def sessions_dir(self) -> Path:
        return self.app_local / "local" / K / "import-sessions"

    def session(self, owner: Caller = WINDOW, n: int = 2) -> str:
        session_id = uid()
        drafts = ({"draft_id": f"d{i}", "payee": f"P{i}"} for i in range(n))
        out = self.store.create(
            owner,
            session_id,
            uid(),
            Step("source_added", echo, source=NewSource(uid(), {SOURCE_NAME: "statement.csv"}, drafts)),
        )
        assert isinstance(out, Answered)
        return session_id

    def post(self, op: str, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{op}", json=payload)

    def ok(self, op: str, payload: Any) -> Any:
        r = self.post(op, payload)
        assert r.status_code == 200, r.text
        return body(r)["data"]

    def agent(self) -> Agent:
        return Agent(create_app(lambda: self.container, routers=()))

    def rule(self, file: str, text: str) -> None:
        """A rule file in the workspace's `.finzytrack/rules/` (S1509)."""
        folder = self.workspace / ".finzytrack" / "rules"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / file).write_text(text, encoding="utf-8")

    def files(self) -> dict[str, bytes]:
        """Every file under the sessions folder and its bytes (a call that changes nothing leaves them alike)."""
        if not self.sessions_dir.exists():
            return {}
        return {
            str(p.relative_to(self.sessions_dir)): p.read_bytes() for p in self.sessions_dir.rglob("*") if p.is_file()
        }
