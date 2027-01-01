"""The app's own ports an app operation's `run` reaches through `OpContext.app` (S1038, BL-1036; shared-layer §2.1).

An app operation (scope `app`) acts on the app folder's files and the app's services, never on a workspace: the AI
apps' switch (`agents.json`, `app.platform.agent_access.AgentSwitch`), their keys (`agent_keys.json`,
`app.platform.agent_keys.AgentKeys`) and Claude Desktop's config for this install (`app.mcp.bridge.BridgeCommand`,
reached here as a port, since a slice sits below `app.mcp`). The user container provides them (`app.main`), and so
does the edge's container (`app.api.container.ApiContainer`, which takes these protocols from here); the dispatcher
hands its host to the context as `app`, so an operation never sees a FastAPI or MCP object.
"""

from __future__ import annotations

from typing import Protocol

from app.mirror.apart import SqlChildren
from app.platform.agent_keys import KeyEntry, KeysState, May, Outcome
from app.platform.observability.events import EventSink

__all__ = ["AgentKeysPort", "AgentSwitchPort", "AppPorts", "DesktopConfigPort"]


class AgentSwitchPort(Protocol):
    """ "Allow AI agents" (`app.platform.agent_access.AgentSwitch`, S0248): `allowed` in memory, `turn` writes."""

    def allowed(self) -> bool: ...

    def turn(self, *, on: bool) -> bool: ...


class AgentKeysPort(Protocol):
    """The AI app keys (`app.platform.agent_keys.AgentKeys`, S0323): reads in memory, changes write."""

    def state(self) -> KeysState: ...

    def blocked(self, key_id: str) -> bool: ...

    def check(self, text: str) -> KeyEntry | None:
        """S0331: the key's entry when the list admits it now; in memory, no wait (the MCP route, on the loop)."""
        ...

    def admits(self, key_id: str) -> bool:
        """S1006: whether the list admits the key now, by its id; in memory, no wait (the dispatcher's re-check)."""
        ...

    def note_use(self, key_id: str, seen_as: str | None) -> bool:
        """S0331: an admitted call's use, in memory; True when `save_uses` should run (on a worker)."""
        ...

    def save_uses(self) -> bool: ...

    def create(self, name: str, may: May, per_hour: int = ...) -> Outcome: ...

    def change(
        self, key_id: str, *, name: str | None = None, may: May | None = None, per_hour: int | None = None
    ) -> Outcome: ...

    def revoke(self, key_id: str) -> Outcome: ...

    def remove(self, key_id: str) -> Outcome: ...


class DesktopConfigPort(Protocol):
    """Claude Desktop's config for this install (`app.mcp.bridge.BridgeCommand.desktop_config`), as JSON text; with an
    AI app's key, the key in the server's `env`."""

    def desktop_config(self, key: str | None = None) -> str: ...


class AppPorts(Protocol):
    """What an app operation may reach (the module's docstring); `sql_children`, the processes a recipe's SQL is
    checked and run in, any operation (S2504 round 2, RT2-L2; S2514)."""

    @property
    def sql_children(self) -> SqlChildren: ...

    @property
    def log(self) -> EventSink:
        """Where a fault contained to one part of an answer is told (`app.recipes.usecases.contained`, S2524)."""
        ...

    @property
    def agent_switch(self) -> AgentSwitchPort: ...

    @property
    def agent_keys(self) -> AgentKeysPort: ...

    @property
    def bridge(self) -> DesktopConfigPort: ...
