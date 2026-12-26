"""The app factory (ARCHITECTURE.md §2.3: `create_app(container_factory) -> FastAPI`; ADR-0038).

Builds the FastAPI app around the given routers (the product's by default) and the registry's operations
(S0228): the caller gate (S0194: only the
window's own requests, by `Host` and shell token, reach anything), the edge middleware, the error handlers,
the error envelope as every operation's `default` answer, `Cache-Control: no-store` on every answer (S1038,
`app.api.no_store`), and the route-scope check, which refuses a misdeclared route, and a hand route that is not on
the list it is given (the product's `HAND_ROUTES` unless named; S1038 fix round 1), here. It does no I/O and
serves nothing itself; `app.main` serves it with uvicorn (S0048). FastAPI's own documentation pages and
`/openapi.json` route are off: the contract is exported offline (`app.api.contract`).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from importlib.metadata import version

from fastapi import APIRouter, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.telemetry import TelemetryConfig
from starlette.exceptions import HTTPException

from app.api.callers import CallerGate, Callers
from app.api.container import ContainerFactory
from app.api.errors import Edge, error_envelope_model, on_domain_error, on_http_error, on_validation_error
from app.api.mcp_route import mcp_router
from app.api.no_store import NoStore
from app.api.ops_routes import ops_routers
from app.api.routes import HAND_ROUTE_KEYS, MethodPath, RouteScopeError, product_routers, route_scope_problems
from app.domain.errors import DomainError
from app.ops.registry import Registry

DISTRIBUTION = "finzytrack-backend"


def no_telemetry() -> TelemetryConfig:
    """FastAPI's built-in OpenTelemetry (since 0.13x) records request bodies, exception messages and stack traces, and
    `FASTAPI_OTEL_AUTO_CONFIGURE=true` in the environment would add OTLP exporters. Finzytrack sends no data anywhere
    the user did not ask for, and logs only through its own redacted log (ARCHITECTURE.md §6A), so all of it is off
    explicitly, whatever the environment says (S0046)."""
    return {"tracing": False, "metrics": False, "logs": False, "operation_spans": False, "auto_configure": False}


def create_app(
    container_factory: ContainerFactory,
    routers: Sequence[APIRouter] | None = None,
    *,
    callers: Callers,
    ops: Registry,
    strict_ops: bool = False,
    fresh_agents: bool = True,
    hand_routes: Collection[MethodPath] = HAND_ROUTE_KEYS,
) -> FastAPI:
    """`callers` has no default: an app is never built without saying who may call it (S0194, `app.api.callers`).
    `ops` neither: every operation of the registry is served at its generated route (S0228, `app.api.ops_routes`), and
    an app is never built without saying which (an empty `Registry(())` serves none). `strict_ops` (tests): an
    operation's undeclared error code raises instead of answering `INTERNAL`. `fresh_agents` (S0248, shared-layer §4.5):
    an agent's ledger read checks the ledger on disk first (`app.mcp.server`); only tests whose workspaces have no
    engine turn it off. `hand_routes` (S1038 fix round 1): the routes besides the registry's this app may serve, by
    method and path; the product's list unless a caller with routers of its own names theirs (the tests' apps)."""
    app = FastAPI(
        title="Finzytrack",
        version=version(DISTRIBUTION),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,  # `/health/` is ROUTE_NOT_FOUND in the envelope, not a redirect (verifier F5)
        separate_input_output_schemas=False,  # one schema per model (ADR-0038 amendment)
        telemetry=no_telemetry(),
    )
    error_envelope = error_envelope_model()
    default = {"model": error_envelope, "description": "An error, in the envelope (ARCHITECTURE.md §6)."}
    chosen = (
        *(product_routers() if routers is None else routers),
        *ops_routers(ops, strict=strict_ops),
        # S0232: `POST /mcp`, the agents' route; S0248: freshness first, the answers signed (`callers`)
        mcp_router(ops, callers, strict=strict_ops, fresh=fresh_agents),
    )
    for router in chosen:
        app.include_router(router, responses={"default": default})
    app.add_exception_handler(DomainError, on_domain_error)
    app.add_exception_handler(RequestValidationError, on_validation_error)
    app.add_exception_handler(HTTPException, on_http_error)
    app.add_middleware(Edge, container_factory=container_factory)
    # Outside the edge, so it runs before the edge reads anything (S0194, BL-0115); only NoStore wraps it
    app.add_middleware(CallerGate, callers=callers)
    # Outside the gate, so its refusals say it too; it only adds a header to the answer's start (S1038 fix round 1)
    app.add_middleware(NoStore)
    problems = route_scope_problems(app, ops, hand_routes)
    if problems:
        raise RouteScopeError("\n".join(problems))
    return app
