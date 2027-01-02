"""A workspace with a real session store for Import's session operations (S0307): the transactions rig's mirror and
gate, and a container whose app folder is the test's own (`local/<key>/import-sessions/`).

**One app per test** (S1522): building the app (`create_app`: every operation's route and tool) took 360 ms of CPU
where a small call took 2, and a rig built one per call. Inside `one_app_per_test`, which this folder's `conftest.py`
opens around each test, a `SessionRig` keeps its app: one for the window's calls, one for its AI apps'. An app holds
nothing from call to call but the count of agent calls running (`app.mcp.server.McpServer`): the container, with the
queues, the kept answers and the store, is the rig's own, asked for at each call, and always outlived the app. So a
kept app changes no outcome. **A test whose story has the app started again** (another build, a file changed while it
was not running) says so with `SessionRig.restart_app`, though the next call would answer the same today: an app that
learned to keep something would then still be tested as started afresh. Elsewhere (the Transactions draft's rig, a
child process) a rig builds an app per call, as before.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, override

from fastapi import FastAPI

from app.importing.core.session import SOURCE_NAME
from app.importing.session_family import FAMILY
from app.platform.callers import Caller
from app.platform.clock import FrozenClock
from app.platform.sessions import Answered, NewSource, SessionStore, View
from app.workspaces.containers import Checks, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import AGENT_KEY_ID, Client, body, client, create_app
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


class KeptApps:
    """The apps the rigs of one test keep. Closed, it holds none, and a rig of that test that is called again fails
    rather than build one nobody closes. There is nothing else to end: an app is served here without a lifespan, as the
    product serves it (`app.main.server_config`), and opens no file, thread or socket of its own."""

    def __init__(self) -> None:
        self.closed = False
        self._apps: dict[tuple[int, str], tuple[SessionRig, FastAPI]] = {}  # the rig held, so its id stays its own

    def of(self, rig: SessionRig, kind: Literal["window", "agent"]) -> FastAPI:
        if self.closed:
            msg = "this rig's test has ended, and its app was closed with it"
            raise RuntimeError(msg)
        key = (id(rig), kind)
        if key not in self._apps:
            self._apps[key] = (rig, rig.build_app(kind))
        return self._apps[key][1]

    def drop(self, rig: SessionRig) -> None:
        self._apps = {k: v for k, v in self._apps.items() if v[0] is not rig}

    def close(self) -> None:
        self.closed = True
        self._apps.clear()


_open: list[KeptApps] = []


@contextmanager
def one_app_per_test() -> Generator[KeptApps]:
    """Rigs made inside keep their apps (the module's docstring); closed at the end, on an error too."""
    kept = KeptApps()
    _open.append(kept)
    try:
        yield kept
    finally:
        _open.remove(kept)
        kept.close()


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
        self._kept = _open[-1] if _open else None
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

    def build_app(self, kind: Literal["window", "agent"]) -> FastAPI:
        """A new app over the rig's container: the product's routes for the window, `/mcp` and the operations for an AI
        app."""
        return create_app(lambda: self.container, routers=None if kind == "window" else ())

    def _app(self, kind: Literal["window", "agent"]) -> FastAPI:
        return self.build_app(kind) if self._kept is None else self._kept.of(self, kind)

    def restart_app(self) -> None:
        """The next call, the window's or a new `agent()`'s, meets an app built afresh. The container is the same one:
        a workspace opened again is a new `WorkspaceContainer` in `container.containers`."""
        if self._kept is not None:
            self._kept.drop(self)

    @property
    def http(self) -> Client:
        return client(self._app("window"), raise_app_exceptions=False)

    @override
    def request(self, op: str, **params: Any) -> Any:
        return self.http.get(f"/api/w/{K}/ops/{op}", params=params)

    def post(self, op: str, payload: Any) -> Any:
        return self.http.request("POST", f"/api/w/{K}/ops/{op}", json=payload)

    def post_text(self, op: str, text: str) -> Any:
        """A POST whose JSON body is `text` as written (an escape no JSON writer would make)."""
        headers = {"content-type": "application/json"}
        return self.http.request("POST", f"/api/w/{K}/ops/{op}", content=text, headers=headers)

    def ok(self, op: str, payload: Any) -> Any:
        r = self.post(op, payload)
        assert r.status_code == 200, r.text
        return body(r)["data"]

    def agent(self) -> Agent:
        return Agent(self._app("agent"))

    def rule(self, file: str, text: str) -> None:
        """A rule file in the workspace's `.finzytrack/rules/` (S1509)."""
        folder = self.workspace / ".finzytrack" / "rules"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / file).write_bytes(text.encode())  # the same bytes on every OS: no "\r\n" on Windows

    def files(self) -> dict[str, bytes]:
        """Every file under the sessions folder and its bytes (a call that changes nothing leaves them alike)."""
        if not self.sessions_dir.exists():
            return {}
        return {
            str(p.relative_to(self.sessions_dir)): p.read_bytes() for p in self.sessions_dir.rglob("*") if p.is_file()
        }
