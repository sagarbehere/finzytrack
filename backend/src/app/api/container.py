"""What the API edge needs from the composition root, per request (ARCHITECTURE.md §2.3, `create_app`).

The edge asks the factory for the caller's container once per request: on the desktop one container serves every
request; a hosted build would return the calling user's (ADR-0041, don't foreclose). `{ws}` resolves only through
this container's gate (INV-28); a workspace route then reads through the open workspace's container (`workspace`).
`app.main.UserContainer` implements it (L1-07, S0204).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from app.boot.listing import Listing
from app.boot.sequence import BootStatus
from app.boot.switching import SwitchView
from app.mcp.bridge import BridgeCommand
from app.platform.agent_keys import KeyEntry, KeysState, May, Outcome
from app.platform.ai_provider import AiProvider
from app.platform.engine_jobs.queue import QuitFacts
from app.platform.engine_jobs.text import QuitView
from app.platform.engine_supervision import SupervisionState
from app.platform.ids import Ids
from app.platform.observability import EventSink
from app.workspaces.access import Current, WorkspaceAccess, WorkspaceKey
from app.workspaces.containers import WorkspaceContainer


class EngineStatusSource(Protocol):
    """What `/health` reads (BL-0094): the engine client's supervision state made current, never waiting for a call
    in flight and never starting an engine (`app.platform.adapters.engine_client.EngineClient.fresh_state`)."""

    def fresh_state(self) -> SupervisionState: ...


class SwitchPort(Protocol):
    """What the switch's routes need (`app.api.switch`; the shell is `app.boot.switching.Switcher`, S0188)."""

    def view(self) -> SwitchView: ...

    def request(self, key: str, *, retry: bool = False, confirm: str | None = None) -> SwitchView: ...

    def stay(self) -> SwitchView: ...

    def cancel(self) -> SwitchView: ...


class QuitPort(Protocol):
    """What the quit's routes need (`app.api.quit`; `app.platform.engine_jobs.quit.Quit`, S0189)."""

    def view(self) -> QuitView: ...

    def begin(self) -> QuitView: ...

    def anyway(self, confirmed: QuitFacts) -> QuitView: ...


class ListingPort(Protocol):
    """What the switcher's list needs (`app.api.workspaces`; `app.boot.listing.WorkspaceLister`, S0196)."""

    def listing(self) -> Listing: ...


class AgentSwitchPort(Protocol):
    """What the switch's routes need (`app.api.agents`; `app.platform.agent_access.AgentSwitch`, S0248)."""

    def allowed(self) -> bool: ...

    def turn(self, *, on: bool) -> bool: ...


class AgentKeysPort(Protocol):
    """What the AI app keys' routes need (`app.api.agent_keys`; `app.platform.agent_keys.AgentKeys`, S0323)."""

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


class ApiContainer(Protocol):
    @property
    def app_version(self) -> str: ...

    @property
    def ids(self) -> Ids: ...

    @property
    def workspaces(self) -> WorkspaceAccess: ...

    @property
    def log(self) -> EventSink: ...

    @property
    def boot(self) -> BootStatus: ...

    @property
    def engine(self) -> EngineStatusSource: ...

    @property
    def switch(self) -> SwitchPort: ...

    @property
    def quit(self) -> QuitPort: ...

    @property
    def listing(self) -> ListingPort: ...

    @property
    def agent_switch(self) -> AgentSwitchPort:
        """ "Allow AI agents" (S0248): its `allowed()` is in memory, no wait; its `turn` writes (a worker thread)."""
        ...

    @property
    def agent_keys(self) -> AgentKeysPort:
        """The AI app keys (S0323): `state` and `blocked` in memory, no wait; the changes write (a worker thread)."""
        ...

    @property
    def bridge(self) -> BridgeCommand:
        """How Claude Desktop starts the bridge for this install (S0248, the setup the switch shows)."""
        ...

    def workspace(self, key: str, /) -> WorkspaceContainer | None:
        """The open workspace's container when `key` names it (S0204; `app.workspaces.containers.WorkspaceSlot`);
        must not do I/O or wait (the workspace routes ask it on the event loop)."""
        ...

    def current_workspace(self) -> Current:
        """The open workspace as the gate serves it now (S0228, `workspaces.current`); in memory, no wait."""
        ...

    def agents_allowed(self) -> bool:
        """Whether the user allows outside agents (S0232, `app.platform.agent_access`); in memory, no wait."""
        ...

    def agent_key_may(self, key_id: str, /) -> May | None:
        """The level of the key `key_id` when the AI app keys admit it now, else None (S1006; S1008,
        `AgentKeys.in_force`); in memory, no wait."""
        ...

    def ai_provider(self) -> AiProvider | None:
        """The app's AI provider (S1508, `app.platform.ai_provider`; the `ai.provider.*` operations); in memory."""
        ...


type ContainerFactory = Callable[[], ApiContainer]


@dataclass(slots=True)
class RequestContext:
    """One request's own state at the edge, kept in its ASGI scope: never shared between requests."""

    request_id: str
    container: ApiContainer
    workspace_id: WorkspaceKey | None = None  # set by the workspace gate when it serves the request
