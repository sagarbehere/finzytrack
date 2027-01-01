"""Fakes and test-only routes for the API skeleton's tests (S0046).

The product has no workspace route yet, so these tests mount their own: a probe under `/api/w/{ws}/` that records
every call that reaches it, and app-scoped routes that fail on purpose. The container is the edge's port
(`app.api.ApiContainer`); each fake records what the edge asked of it.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app.api import create_app as product_create_app
from app.api.callers import TOKEN_HEADER, Callers
from app.api.envelope import Envelope, ok
from app.api.health import health_router
from app.api.routes import declare, hand_route_keys
from app.api.workspace import open_workspace, workspace_router
from app.boot.core import BootState, Recovering
from app.boot.switching import SwitchView
from app.main import REGISTRY
from app.mcp.bridge import BridgeCommand
from app.mirror.apart import SqlChildren
from app.ops.registry import Registry
from app.platform.agent_keys import KeyEntry, May
from app.platform.engine_jobs.queue import QueueState, QuitFacts
from app.platform.engine_jobs.text import QuitView, quit_view
from app.platform.engine_supervision import Idle, SupervisionState
from app.platform.errors import ErrorCode, error
from app.platform.observability import Event
from app.platform.observability.events import RECIPE_PART_FAILED
from app.workspaces.access import Access, Current, NotOpen, Open, WorkspaceKey
from app.workspaces.switch import initial as initial_switch

VERSION = "9.9.9-test"

PORT = 47_001
TOKEN = "test-shell-token-" + "0" * 24
AGENT_TOKEN = "test-agent-token-" + "1" * 24
AGENT_KEY_ID = "testkey0001"
AGENT_KEY = f"ftk_{AGENT_KEY_ID}_{'k' * 43}"
"""The AI app key the tests' agents send (S0331): `FakeKeys` admits it, as a container's keys would."""
CALLERS = Callers.loopback(PORT, TOKEN, AGENT_TOKEN)
"""The callers the tests' apps admit (S0194): `Client` sends this Host and token on every request; an agent's client
(`tests.mcp.support.Agent`) sends the agent token to `POST /mcp` (S0232)."""


def hand_routes_of(routers: Sequence[APIRouter]) -> frozenset[tuple[str, str]]:
    """The product's hand routes (`hand_route_keys()`) and every API route of `routers` by method and path: the list a
    test app that serves probe routes of its own names (S1038 fix round 1: `create_app` refuses an unlisted one)."""
    probe = FastAPI()
    for router in routers:
        probe.include_router(router)
    served = {
        (method, ctx.path or "")
        for ctx in iter_route_contexts(probe.routes)
        if isinstance(ctx.original_route, APIRoute)
        for method in ctx.methods or ()
    }
    return hand_route_keys() | served


def create_app(
    container_factory: Any,
    routers: Sequence[APIRouter] | None = None,
    *,
    ops: Registry | None = None,
    fresh_agents: bool = False,
) -> FastAPI:
    """`app.api.create_app` admitting the tests' `Client` (S0194; `tests/api/test_callers.py` tests the gate), serving
    the product's operations (`app.main.REGISTRY`, S0228) unless `ops` names others, with a strict dispatcher: an
    operation's undeclared error code fails the test (shared-layer §2.1). `fresh_agents` (S0248): an agent's ledger
    read checks the ledger on disk first, as the product does; off here, since these apps' workspaces have no engine
    to ask (`tests/mcp/test_freshness.py` turns it on, `tests/test_main.py` runs the product's). Routers of the test's
    own are listed as hand routes (`hand_routes_of`); the product's list holds the rest."""
    return product_create_app(
        container_factory,
        routers,
        callers=CALLERS,
        ops=REGISTRY if ops is None else ops,
        strict_ops=True,
        fresh_agents=fresh_agents,
        hand_routes=None if routers is None else hand_routes_of(routers),
    )


class SequentialIds:
    """Request ids `req-1`, `req-2`, … (EP-10: ids are injected)."""

    def __init__(self) -> None:
        self._next = iter(range(1, 1_000_000))

    def new_id(self) -> str:
        return f"req-{next(self._next)}"


class FixedAccess:
    """Answers every key with one outcome, and records the keys it was asked for."""

    def __init__(self, outcome: Access) -> None:
        self.outcome = outcome
        self.asked: list[str] = []

    def access(self, key: str) -> Access:
        self.asked.append(key)
        return self.outcome


@dataclass(frozen=True)
class FixedBoot:
    """A boot whose state is fixed (the edge only reads it)."""

    fixed: BootState

    def state(self) -> BootState:
        return self.fixed


@dataclass
class FixedEngine:
    """The engine client's status port (`app.api.EngineStatusSource`): one fixed state; counts the looks."""

    fixed: SupervisionState = field(default_factory=Idle)
    looks: int = 0

    def fresh_state(self) -> SupervisionState:
        self.looks += 1
        return self.fixed


@dataclass
class RecordingLog:
    lines: list[tuple[Event, dict[str, object]]] = field(default_factory=lambda: [])
    failures_expected: bool = False
    """Without it, a fault contained to one part of an answer (S2524) fails the call: no test passes over a bug."""

    def __call__(self, event: Event, /, **fields: object) -> None:
        self.lines.append((event, fields))
        if event is RECIPE_PART_FAILED and not self.failures_expected:
            raise AssertionError(fields["exception"])


@dataclass
class IdleSwitch:
    """The switch's port with no switch ever (`app.api.container.SwitchPort`); a request is refused as under way."""

    def view(self) -> SwitchView:
        return SwitchView(initial_switch(), None, None)

    def request(self, key: str, *, retry: bool = False, confirm: str | None = None) -> SwitchView:
        raise error(ErrorCode.OPEN_UNDER_WAY)

    def stay(self) -> SwitchView:
        return self.view()

    def cancel(self) -> SwitchView:
        return self.view()


@dataclass
class IdleQuit:
    """The quit's port with no quit begun (`app.api.container.QuitPort`); its actions answer the same idle state."""

    def view(self) -> QuitView:
        return quit_view(QueueState())

    def begin(self) -> QuitView:
        return self.view()

    def anyway(self, confirmed: QuitFacts) -> QuitView:
        return self.view()


class EmptyListing:
    """The switcher list's port with no registered workspace (`app.api.container.ListingPort`)."""

    def listing(self) -> tuple[()]:
        return ()


class FakeSwitch:
    """`app.ops.ports.AgentSwitchPort` over a `FakeContainer`'s `agents`: a failed write leaves agents off."""

    def __init__(self, container: FakeContainer) -> None:
        self.container = container

    def allowed(self) -> bool:
        return self.container.agents

    def turn(self, *, on: bool) -> bool:
        if self.container.switch_fails:
            self.container.agents = False
            return False
        self.container.agents = on
        return True


@dataclass
class FakeKeys:
    """`app.ops.ports.AgentKeysPort`'s agent half (S0331): admits `AGENT_KEY` only, as a key named "Tests" that may
    change, and records each use (`uses`); the key operations' tests take a real `AgentKeys` (`FakeContainer.keys`)."""

    uses: list[tuple[str, str | None]] = field(default_factory=lambda: [])
    checked: list[str] = field(default_factory=lambda: [])
    gone: str | None = None
    """S1006: "revoked", "blocked" or "removed": the test key is no longer admitted (as `AgentKeys.admits` says)."""
    extra: str | None = None
    """S1006: a second key id the list admits (another AI app), for the identity tests."""

    level: May = "change"
    """S1008 (K2): the test key's level in force ("read": a "Read only" key)."""

    def check(self, text: str) -> KeyEntry | None:
        self.checked.append(text)
        if text != AGENT_KEY:
            return None
        return self.in_force(AGENT_KEY_ID)

    def in_force(self, key_id: str) -> KeyEntry | None:
        """S1008: the key's entry when the list admits it now (`AgentKeys.in_force`): the test key at `level`, or the
        `extra` key (S1006), which may change."""
        if key_id == AGENT_KEY_ID and self.gone is None:
            return KeyEntry(
                AGENT_KEY_ID, "Tests", self.level, 60, "2026-12-14T00:00:00+00:00", None, None, None, "0" * 64
            )
        if self.extra is not None and key_id == self.extra:
            return KeyEntry(key_id, "Other", "change", 60, "2026-12-14T00:00:00+00:00", None, None, None, "0" * 64)
        return None

    def admits(self, key_id: str) -> bool:
        """S1006 (BL-0552): whether the list admits the key now (the dispatcher's check again)."""
        return self.in_force(key_id) is not None

    def note_use(self, key_id: str, seen_as: str | None) -> bool:
        self.uses.append((key_id, seen_as))
        return False

    def save_uses(self) -> bool:
        return True


@dataclass
class FakeContainer:
    workspaces: FixedAccess
    boot: FixedBoot = field(default_factory=lambda: FixedBoot(Recovering()))
    app_version: str = VERSION
    ids: SequentialIds = field(default_factory=SequentialIds)
    log: RecordingLog = field(default_factory=RecordingLog)
    engine: FixedEngine = field(default_factory=FixedEngine)
    switch: IdleSwitch = field(default_factory=IdleSwitch)
    quit: IdleQuit = field(default_factory=IdleQuit)
    listing: Any = field(default_factory=EmptyListing)
    containers: dict[str, Any] = field(default_factory=lambda: {})
    agents: bool = False  # the user's "Allow AI agents" (S0232): off, as the product's default
    switch_fails: bool = False  # S0248: the switch's write fails (agents then off, as `AgentSwitch.turn`)
    bridge: BridgeCommand = field(default_factory=lambda: BridgeCommand("/opt/ft/bin/python3", "/opt/ft/app data"))
    keys: Any = field(default_factory=FakeKeys)  # S0323: a key route's test's `AgentKeys`; S0331: else `FakeKeys`
    sql_children: SqlChildren = field(default_factory=SqlChildren)  # S2504 round 2: a recipe check's SQL children
    ai: Any = None  # S1508: an `ai.provider.*` test's `AiProvider`; else none (INTERNAL)

    @property
    def agent_keys(self) -> Any:
        """The AI app keys (S0323; `app.agents.operations` since S1038): the store a test put in `keys`."""
        return self.keys

    def agents_allowed(self) -> bool:
        """Whether outside agents may call (S0232, `app.ops.dispatcher`'s caller policy)."""
        return self.agents

    def agent_key_may(self, key_id: str) -> May | None:
        """The level of the key the list (`keys`: `FakeKeys`, or a test's real `AgentKeys`) admits now, or None
        (S1006; S1008)."""
        entry: KeyEntry | None = self.keys.in_force(key_id)
        return None if entry is None else entry.may

    @property
    def agent_switch(self) -> FakeSwitch:
        """The switch's port over `agents` (S0248; `app.agents.operations` since S1038)."""
        return FakeSwitch(self)

    def workspace(self, key: str, /) -> Any:
        """The open workspace's container (S0204): the one a test put in `containers` for `key`, else none."""
        return self.containers.get(key)

    def ai_provider(self) -> Any:
        """The app's AI provider (S1508): the one a test put in `ai`, else none."""
        return self.ai

    def current_workspace(self) -> Current:
        """The open workspace as the fake gate's fixed answer says (S0228, `workspaces.current`)."""
        match self.workspaces.outcome:
            case Open(key=key):
                return Current(key, switching=False)
            case NotOpen(open_workspace=key, switching=switching):
                return Current(key, switching=switching)
            case _:
                return Current(None, switching=False)


class Probe(BaseModel):
    ws: str


class Counted(BaseModel):
    n: int


def probe_router(calls: list[str]) -> APIRouter:
    """`GET /api/w/{ws}/probe` and `POST /api/w/{ws}/save`: each records that it ran. Hand routes declare no write
    (S1038, BL-1036: a route that writes is a registry operation), so the POST probes declare `none`; they probe the
    gate, which runs for every workspace route whatever it declares."""
    router = workspace_router()

    @router.get("/probe", openapi_extra=declare("ledger"))
    async def probe(request: Request, ws: Annotated[WorkspaceKey, Depends(open_workspace)]) -> Envelope[Probe]:
        calls.append(f"probe {ws}")
        return ok(request, Probe(ws=ws))

    @router.post("/save", openapi_extra=declare("ledger"))
    async def save(request: Request, ws: Annotated[WorkspaceKey, Depends(open_workspace)]) -> Envelope[Probe]:
        calls.append(f"save {ws}")
        return ok(request, Probe(ws=ws))

    @router.post("/body", openapi_extra=declare("ledger"))
    async def with_body(request: Request, payload: Counted) -> Envelope[Counted]:
        calls.append("body")
        return ok(request, payload)

    @router.post("/plain", openapi_extra=declare("ledger"))
    async def plain(request: Request) -> Envelope[Counted]:
        """Takes no workspace parameter: the router's gate must still run."""
        calls.append("plain")
        return ok(request, Counted(n=1))

    return router


class Boom(RuntimeError):
    pass


LEDGER_TEXT = "Expenses:Groceries 12.30 USD"


def failing_router(raise_this: Callable[[], BaseException] | None = None) -> APIRouter:
    """App-scoped routes that fail on purpose: an unexpected exception, a registry error, a validation error."""
    router = APIRouter(prefix="/api/test")

    @router.get("/boom", openapi_extra=declare("app"))
    async def boom() -> Envelope[Counted]:
        raise (raise_this or (lambda: Boom(LEDGER_TEXT)))()

    @router.get("/count", openapi_extra=declare("app"))
    async def count(request: Request, n: Annotated[int, Query()]) -> Envelope[Counted]:
        return ok(request, Counted(n=n))

    @router.get("/odd", openapi_extra=declare("app"))
    async def odd(request: Request, n: Annotated[int, Query(alias="a/b~c")]) -> Envelope[Counted]:
        return ok(request, Counted(n=n))

    @router.get("/unauthorized", openapi_extra=declare("app"))
    async def unauthorized() -> Envelope[Counted]:
        raise HTTPException(401)

    @router.get("/stream", openapi_extra=declare("app"), response_class=StreamingResponse)
    async def stream() -> StreamingResponse:
        async def chunks() -> AsyncIterator[bytes]:
            yield b"partial answer"
            raise Boom(LEDGER_TEXT)

        return StreamingResponse(chunks())

    @router.get("/refuse/{code}", openapi_extra=declare("app"))
    async def refuse(code: ErrorCode) -> Envelope[Counted]:
        raise error(code)

    return router


def make_app(
    outcome: Access, *, routers: Sequence[APIRouter] | None = None, calls: list[str] | None = None
) -> tuple[FastAPI, FakeContainer]:
    container = FakeContainer(FixedAccess(outcome))
    chosen = routers if routers is not None else (health_router(), probe_router(calls if calls is not None else []))
    return create_app(lambda: container, routers=chosen), container


class Client:
    """A synchronous client over the app in process (httpx's ASGI transport; no server, no socket).

    By default an exception that leaves the app reaches the test: the edge itself answers every failure, so one that
    escapes is a bug in the edge, or (the container factory failing) the edge re-raising after its answer."""

    def __init__(self, app: FastAPI, *, raise_app_exceptions: bool = True, cookies: dict[str, str] | None = None):
        self.app = app
        self.raise_app_exceptions = raise_app_exceptions
        self.cookies = cookies

    def request(self, method: str, url: str, **kw: Any) -> httpx.Response:
        async def go() -> httpx.Response:
            transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=self.raise_app_exceptions)
            async with httpx.AsyncClient(
                transport=transport,
                base_url=f"http://127.0.0.1:{PORT}",
                headers={TOKEN_HEADER: TOKEN},
                cookies=self.cookies,
            ) as c:
                return await c.request(method, url, **kw)

        return asyncio.run(go())

    def get(self, url: str, **kw: Any) -> httpx.Response:
        return self.request("GET", url, **kw)


def client(app: FastAPI, **kw: Any) -> Client:
    return Client(app, **kw)


def body(response: httpx.Response) -> dict[str, Any]:
    return json.loads(response.text)
