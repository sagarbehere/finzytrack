"""The product's routes and the route-scope check (ADR-0018 consequences, ADR-0038; INV-28).

`route_scope_problems` holds every route of an app to its declaration (`app.api.scope.declare`):

- every route is an API route (a mount or a plain route would bypass the envelope and the declarations);
- it declares `x-ft-scope` (`app`, `config`, `ledger` or `trail`) and `x-ft-writes` (`ledger`, `config`, `trail` or
  `none`);
- a path under `/api/w/{ws}/` is a workspace route: scope `config`, `ledger` or `trail`, a `GatedRoute` (from
  `workspace_router()`), so the gate runs before the body is read and before any dependency;
- any other path is an app route: scope `app`, not under `/api/w/`, no `{ws}`, neither a `GatedRoute` nor depending on
  `open_workspace`, never writing a ledger or a change log;
- a GET or HEAD writes nothing;
- **a route that writes is a registry operation** (S1038, BL-1036, Θ2 P1; the G2 broad review's R-14 guard; the
  owner's OQ-1 B, 2026-12-18: "every durable action is a registry operation, marked window-only or AI-allowed"): a
  route declaring `x-ft-writes` other than `none` is refused unless it is the route of an operation of the app's
  registry (its class a `RegistryRoute` naming that very operation), where the registry's caller rules hold (`agents`;
  a config write an AI may make is a propose that `changes.apply` applies). The one exception is listed by method and
  path with its backlog row (`WRITING_HAND_ROUTES`: the switch's open, until BL-1133); health, boot and the quit write
  nothing, so they need no entry. An operation's route is the one the registry made for it, and only that one: a
  `RegistryRoute` naming an operation of `ops`, at the operation's path (`op_path`), with its one method, whose endpoint
  is the dispatcher's endpoint made for that operation (`endpoint_op`); a route class that borrows an operation at
  another path, method or handler is a hand route (fix round 1, the red team's L-1);
- **every hand route is on the named list** (fix round 1, the verifier's F1; the brief): a route that is not an
  operation's, by method and path, is refused unless it is on `hand_routes` (the product's, `hand_route_keys()`, unless
  the caller names another list: tests serving probe routes name theirs), so a new hand route, writing or not, is a
  reviewed change of `HAND_ROUTES`. The check walks the whole built app, so `POST /mcp`, which `create_app` adds
  itself, is held to it too.

`create_app` runs it and refuses to build an app that breaks it, so a misdeclared route is never served or exported.

**The product's hand routes** (`HAND_ROUTES`): every route the product serves outside the registry, each with why it
stays (health and boot, which answer before any workspace or operation; `POST /mcp`, the AI apps' way in, whose tools
are the registry's operations; the quit, the switch and the switcher's list until BL-1133). `create_app` holds the
whole app to it by default; only a caller that names another list (the tests' apps with probe routes, through
`tests.api.support`) serves others.

**Stated limit:** the check trusts a listed hand route's declaration; a listed hand route that writes but declares
`none` is caught by review, not here (an unlisted one is refused whatever it declares).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Final

from fastapi import APIRouter, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.api.boot import boot_router
from app.api.health import health_router
from app.api.ops_routes import RegistryRoute, endpoint_op, op_path
from app.api.quit import quit_router
from app.api.scope import SCOPES, WRITES, declare
from app.api.switch import switch_router
from app.api.workspace import PREFIX, GatedRoute, open_workspace
from app.api.workspaces import workspaces_router
from app.ops.registry import Registry

__all__ = [
    "HAND_ROUTES",
    "WRITING_HAND_ROUTES",
    "MethodPath",
    "RouteScopeError",
    "declare",
    "hand_route_keys",
    "product_routers",
    "route_scope_problems",
]

type MethodPath = tuple[str, str]

HAND_ROUTES: Final[tuple[tuple[str, str, str], ...]] = (
    ("GET", "/health", "the sidecar's health, before any workspace (S0046)"),
    ("GET", "/api/boot", "the boot's state, before any workspace (S0173)"),
    ("POST", "/mcp", "the AI apps' way in (S0232): MCP's own transport, whose tools are the registry's operations"),
    ("GET", "/api/app/quiesce", "the quit (S0189); an operation with BL-1133"),
    ("POST", "/api/app/quiesce", "the quit (S0189); an operation with BL-1133"),
    ("POST", "/api/app/quiesce/anyway", "the quit (S0189); an operation with BL-1133"),
    ("POST", "/api/workspaces/{key}/open", "the switch (S0188); an operation with BL-1133"),
    ("GET", "/api/switch", "the switch (S0188); an operation with BL-1133"),
    ("POST", "/api/switch/stay", "the switch (S0188); an operation with BL-1133"),
    ("POST", "/api/switch/cancel", "the switch (S0188); an operation with BL-1133"),
    ("GET", "/api/workspaces", "the switcher's list (S0196); `workspaces.list` with BL-1133"),
)
"""Every hand route the product serves (the module's docstring): its method, its path and why it is not an
operation."""


WRITING_HAND_ROUTES: Final[frozenset[MethodPath]] = frozenset({("POST", "/api/workspaces/{key}/open")})
"""The hand routes that may declare a write until BL-1133 makes them operations (the module's docstring)."""


def hand_route_keys() -> frozenset[MethodPath]:
    """`HAND_ROUTES` by method and path: the list `route_scope_problems` and `create_app` hold the product to."""
    return frozenset((method, path) for method, path, _why in HAND_ROUTES)


class RouteScopeError(ValueError):
    """An app with a misdeclared route; the message lists every problem."""


def product_routers() -> tuple[APIRouter, ...]:
    """Every router the product serves (S0046: `/health`; S0173: `/api/boot`; S0188: the switch's; S0189: the quit's;
    S0196: the switcher's list; S0204's load errors and S0205's focus check are operations since S0228, served by
    `app.api.ops_routes` from the registry, as every operation is)."""
    return (
        health_router(),
        boot_router(),
        switch_router(),
        quit_router(),
        workspaces_router(),
    )  # S1038: the AI apps' switch and keys are operations (`app.agents`), no longer routes here


def _gated(dependant: Dependant) -> bool:
    return any(d.call is open_workspace or _gated(d) for d in dependant.dependencies)


def route_scope_problems(app: FastAPI, ops: Registry, hand_routes: Collection[MethodPath] | None = None) -> list[str]:
    """Every route as the app serves it: an included router's routes with its prefix and dependencies (FastAPI
    includes routers lazily, so `app.routes` alone does not show them; `iter_route_contexts` is how its own OpenAPI
    generator walks them). `ops`: the registry the app serves, whose operations' routes alone may write;
    `hand_routes`: the hand routes it may serve besides them (the product's, `hand_route_keys()`, unless named)."""
    listed = hand_route_keys() if hand_routes is None else hand_routes
    out: list[str] = []
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            out.append(f"{ctx.path!r}: not an API route (outside the envelope and the declarations)")
            continue
        out.extend(_problems(ctx))
        if not _is_operation(ctx, ops):
            out.extend(_hand_route(ctx, listed))
    return out


def _is_operation(ctx: RouteContext, ops: Registry) -> bool:
    """The route the registry made for one of `ops`'s operations (the module's docstring; fix round 1, L-1)."""
    route = ctx.original_route
    if not isinstance(route, RegistryRoute) or route.op is None:
        return False
    op = route.op
    if not any(op is registered for registered in ops.ops):
        return False
    return ctx.path == op_path(op) and set(ctx.methods or ()) == {op.method} and endpoint_op(route.endpoint) is op


def _hand_route(ctx: RouteContext, hand_routes: Collection[MethodPath]) -> list[str]:
    """A route that is not an operation's: on the list (F1), and writing nothing unless `WRITING_HAND_ROUTES` names it
    (S1038; the module's docstring)."""
    methods = ctx.methods or set()
    path = ctx.path or ""
    where = f"{' '.join(sorted(methods))} {path}"
    out: list[str] = []
    if not all((m, path) in hand_routes for m in methods):
        out.append(f"{where}: a hand route not on HAND_ROUTES (make it an operation, or list it with its reason)")
    extra: dict[str, object] = ctx.openapi_extra or {}
    writes = extra.get("x-ft-writes")
    if writes not in (None, "none") and not (methods and all((m, path) in WRITING_HAND_ROUTES for m in methods)):
        out.append(
            f"{where}: a route that writes is a registry operation (OQ-1 B), not a hand route (x-ft-writes {writes})"
        )
    return out


def _problems(ctx: RouteContext) -> list[str]:
    path = ctx.path or ""
    methods = ctx.methods or set()
    where = f"{' '.join(sorted(methods))} {path}"
    extra: dict[str, object] = ctx.openapi_extra or {}
    scope, writes = extra.get("x-ft-scope"), extra.get("x-ft-writes")
    out: list[str] = []
    if not isinstance(scope, str) or scope not in SCOPES:  # a list would be unhashable (S1038 red team)
        out.append(f"{where}: x-ft-scope must be app, config, ledger or trail, not {scope!r}")
    if not isinstance(writes, str) or writes not in WRITES:
        out.append(f"{where}: x-ft-writes must be ledger, config, trail or none, not {writes!r}")
    workspace_path = path == PREFIX or path.startswith(PREFIX + "/")
    dependant: Dependant | None = ctx.dependant
    gate_first = isinstance(ctx.original_route, GatedRoute)
    gated = gate_first or (dependant is not None and _gated(dependant))
    if workspace_path:
        if scope == "app":
            out.append(f"{where}: a workspace path must be declared config, ledger or trail")
        if not gate_first:
            out.append(f"{where}: a workspace route must be a GatedRoute (workspace_router()): the gate runs first")
    else:
        if scope in ("config", "ledger", "trail"):
            out.append(f"{where}: only a workspace path ({PREFIX}/…) may be declared {scope}")
        if path.startswith("/api/w/"):
            out.append(f"{where}: only workspace routes live under /api/w/")
        if "{ws}" in path:
            out.append(f"{where}: an app route must not take a workspace key ({{ws}})")
        if gated:
            out.append(f"{where}: an app route must not pass the workspace gate")
        if writes == "ledger":
            out.append(f"{where}: an app route cannot write a ledger")
        if writes == "trail":
            out.append(f"{where}: an app route cannot write the change log (it is a workspace's)")
    out.extend(
        f"{where}: {method} must not write (x-ft-writes {writes})"
        for method in sorted(methods & {"GET", "HEAD"})
        if writes not in (None, "none")
    )
    return out
