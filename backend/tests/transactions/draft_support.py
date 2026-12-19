"""A workspace with a real draft store for the Transactions drafts operations (S1012): Import's session rig with the
draft family's folder, `local/<key>/transactions-drafts/`."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, override

from app.platform.clock import FrozenClock
from app.platform.plans import PlanCaller
from app.platform.sessions import SessionStore
from app.transactions.drafts import FAMILY, FOLDER
from tests.importing.session_support import T0, SessionRig
from tests.mcp.support import Agent, data_of, error_of
from tests.transactions.support import K

WS = "000000000000000a"
"""The workspace the MCP tests name (the rig's key)."""
TARGET = {"id": "t1", "content_hash": "h1", "key_digest": "k1"}


def uid() -> str:
    return str(uuid.uuid4())


def step(label: str = "Delete · 1 txn", **action: Any) -> dict[str, Any]:
    """A step as a stage call sends it: a delete of one target unless `action` says otherwise."""
    return {"label": label, "scope": {"kind": "targets", "targets": [TARGET]}, "action": action or {"kind": "delete"}}


class DraftRig(SessionRig):
    @property
    @override
    def store(self) -> SessionStore:
        return SessionStore(self.app_local / "local" / K, FAMILY, FrozenClock(T0).now)

    @property
    @override
    def sessions_dir(self) -> Path:
        return self.app_local / "local" / K / FOLDER

    def stage(self, **payload: Any) -> Any:
        """The window's stage call (`request_id` made when not given); the HTTP response."""
        return self.post("transactions.drafts.stage", {"request_id": uid(), **payload})

    def staged(self, **payload: Any) -> dict[str, Any]:
        r = self.stage(**payload)
        assert r.status_code == 200, r.text
        return r.json()["data"]

    def client_post_raw(self, op: str, text: str) -> Any:
        """A POST whose body is sent as written (a JSON escape no client library would make, such as a lone
        surrogate)."""
        from tests.api.support import client, create_app

        app = create_app(lambda: self.container)
        headers = {"content-type": "application/json"}
        return client(app, raise_app_exceptions=False).request(
            "POST", f"/api/w/{K}/ops/{op}", content=text, headers=headers
        )

    def draft(self, **params: Any) -> Any:
        return self.get("transactions.drafts.get", **params)["data"]

    def agent_call(self, agent: Agent, tool: str, **args: Any) -> Any:
        return agent.call(tool, {"workspace": WS, **args})

    def agent_ok(self, agent: Agent, tool: str, **args: Any) -> Any:
        return data_of(self.agent_call(agent, tool, **args))

    def agent_error(self, agent: Agent, tool: str, **args: Any) -> Any:
        return error_of(self.agent_call(agent, tool, **args))


__all__ = ["TARGET", "WS", "DraftRig", "PlanCaller", "step", "uid"]
