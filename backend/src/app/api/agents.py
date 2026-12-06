"""The "Allow AI agents" switch's routes (S0248, BL-0392; `design/specs/shared-layer.md` §4.2; ADR-0021; the owner,
2026-12-03: agent access "Off until switched on (Recommended)").

- `GET /api/app/agents` answers the switch in force and the one-time setup for Claude Desktop: its config with the
  bridge's command for this install (this interpreter, run `-I -m app.mcp.bridge --app-local-data <the app folder>`,
  `app.mcp.bridge.desktop_config`), as JSON text the window shows with a Copy button.
- `POST /api/app/agents` with `{"allowed": true | false}` (a JSON boolean, nothing else) turns it on or off: the file
  `agents.json` is written whole (`app.platform.agent_access.AgentSwitch.turn`, on a worker thread) and the switch in
  memory follows, so the next agent call sees it at once. A write that failed answers `AGENT_SWITCH_NOT_SAVED`, and
  agents are off (INV-22).

Only the window reaches them: the caller gate admits the agent token on `POST /mcp` only (`app.api.callers`), so an
agent can never turn itself on. The answer holds the interpreter's and the app folder's paths (the user's own, for the
config they paste); nothing here is logged.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, StrictBool

from app.api.container import ApiContainer
from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.platform.errors import ErrorCode, error

URL = "/api/app/agents"


class AgentsData(BaseModel, frozen=True):
    """The switch in force, and Claude Desktop's config for this install (JSON text, to paste in its config file)."""

    allowed: bool
    desktop_config: str


class AgentsChoice(BaseModel, frozen=True, extra="forbid"):
    """The user's choice: allow outside AI agents, or not."""

    allowed: StrictBool


def _data(container: ApiContainer) -> AgentsData:
    """The answer, on a worker thread (the config's JSON is built there, never on the event loop)."""
    return AgentsData(allowed=container.agent_switch.allowed(), desktop_config=container.bridge.desktop_config())


def _turn(container: ApiContainer, on: bool) -> AgentsData:
    """The switch turned and the answer, on a worker thread (the file's write blocks)."""
    if not container.agent_switch.turn(on=on):
        raise error(ErrorCode.AGENT_SWITCH_NOT_SAVED)
    return _data(container)


def agents_router() -> APIRouter:
    router = APIRouter()

    @router.get(URL, openapi_extra=declare("app"))
    async def agents(request: Request) -> Envelope[AgentsData]:
        return ok(request, await run_in_threadpool(_data, context_of(request).container))

    @router.post(URL, openapi_extra=declare("app", "config"))
    async def turn(request: Request, body: AgentsChoice) -> Envelope[AgentsData]:
        return ok(request, await run_in_threadpool(_turn, context_of(request).container, body.allowed))

    return router
