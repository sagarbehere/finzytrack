"""The product's routes and the route-scope check (ADR-0018 consequences, ADR-0038; INV-28).

`route_scope_problems` holds every route of an app to its declaration (`app.api.scope.declare`):

- every route is an API route (a mount or a plain route would bypass the envelope and the declarations);
- it declares `x-ft-scope` (`app`, `config` or `ledger`) and `x-ft-writes` (`ledger`, `config` or `none`);
- a path under `/api/w/{ws}/` is a workspace route: scope `config` or `ledger`, a `GatedRoute` (from
  `workspace_router()`), so the gate runs before the body is read and before any dependency;
- any other path is an app route: scope `app`, not under `/api/w/`, no `{ws}`, neither a `GatedRoute` nor depending on
  `open_workspace`, never writing a ledger;
- a GET or HEAD writes nothing;
- **a route that writes is a registry operation** (S1038, BL-1036, Θ2 P1; the G2 broad review's R-14 guard; the
  owner's OQ-1 B, 2026-12-18: "every durable action is a registry operation, marked window-only or AI-allowed"): a
  route declaring `x-ft-writes` other than `none` is refused unless it is the route of an operation of the app's
  registry (its class a `RegistryRoute` naming that very operation), where the registry's caller rules hold (`agents`;
  a config write an AI may make is a propose that `changes.apply` applies). The one exception is listed by method and
  path with its backlog row (`WRITING_HAND_ROUTES`: the switch's open, until BL-1133); health, boot and the quit write
  nothing, so they need no entry.

`create_app` runs it and refuses to build an app that breaks it, so a misdeclared route is never served or exported.

**The product's hand routes** (`HAND_ROUTES`): every route the product serves outside the registry, each with why it
stays (health and boot, which answer before any workspace or operation; the quit, the switch and the switcher's list
until BL-1133); `tests/api/test_route_scope.py` holds `product_routers()` to it, so a new hand route is a reviewed
change of this list. The check above does not ask it, since tests build apps with probe routes of their own.

**Stated limit:** the check trusts a route's declaration; a hand route that writes but declares `none` is caught by
the list (in the product) and by review, not here.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.api.boot import boot_router
from app.api.health import health_router
from app.api.ops_routes import RegistryRoute
from app.api.quit import quit_router
from app.api.scope import SCOPES, WRITES, declare
from app.api.switch import switch_router
from app.api.workspace import PREFIX, GatedRoute, open_workspace
from app.api.workspaces import workspaces_router
from app.ops.registry import Registry

__all__ = [
    "HAND_ROUTES",
    "WRITING_HAND_ROUTES",
    "RouteScopeError",
    "declare",
    "product_routers",
    "route_scope_problems",
]

type MethodPath = tuple[str, str]

HAND_ROUTES: Final[tuple[tuple[str, str, str], ...]] = (
    ("GET", "/health", "the sidecar's health, before any workspace (S0046)"),
    ("GET", "/api/boot", "the boot's state, before any workspace (S0173)"),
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


def route_scope_problems(app: FastAPI, ops: Registry) -> list[str]:
    """Every route as the app serves it: an included router's routes with its prefix and dependencies (FastAPI
    includes routers lazily, so `app.routes` alone does not show them; `iter_route_contexts` is how its own OpenAPI
    generator walks them). `ops`: the registry the app serves, whose operations' routes alone may write."""
    out: list[str] = []
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            out.append(f"{ctx.path!r}: not an API route (outside the envelope and the declarations)")
            continue
        out.extend(_problems(ctx))
        out.extend(_hand_write(ctx, ops))
    return out


def _hand_write(ctx: RouteContext, ops: Registry) -> list[str]:
    """S1038: a route that declares a write is the route of an operation of `ops` (the module's docstring)."""
    extra: dict[str, object] = ctx.openapi_extra or {}
    writes = extra.get("x-ft-writes")
    if writes in (None, "none"):
        return []
    route = ctx.original_route
    op = route.op if isinstance(route, RegistryRoute) else None
    if op is not None and any(op is registered for registered in ops.ops):
        return []
    methods = ctx.methods or set()
    path = ctx.path or ""
    if methods and all((m, path) in WRITING_HAND_ROUTES for m in methods):
        return []
    where = f"{' '.join(sorted(methods))} {path}"
    return [f"{where}: a route that writes is a registry operation (OQ-1 B), not a hand route (x-ft-writes {writes})"]


def _problems(ctx: RouteContext) -> list[str]:
    path = ctx.path or ""
    methods = ctx.methods or set()
    where = f"{' '.join(sorted(methods))} {path}"
    extra: dict[str, object] = ctx.openapi_extra or {}
    scope, writes = extra.get("x-ft-scope"), extra.get("x-ft-writes")
    out: list[str] = []
    if scope not in SCOPES:
        out.append(f"{where}: x-ft-scope must be app, config or ledger, not {scope!r}")
    if writes not in WRITES:
        out.append(f"{where}: x-ft-writes must be ledger, config or none, not {writes!r}")
    workspace_path = path == PREFIX or path.startswith(PREFIX + "/")
    dependant: Dependant | None = ctx.dependant
    gate_first = isinstance(ctx.original_route, GatedRoute)
    gated = gate_first or (dependant is not None and _gated(dependant))
    if workspace_path:
        if scope == "app":
            out.append(f"{where}: a workspace path must be declared config or ledger")
        if not gate_first:
            out.append(f"{where}: a workspace route must be a GatedRoute (workspace_router()): the gate runs first")
    else:
        if scope in ("config", "ledger"):
            out.append(f"{where}: only a workspace path ({PREFIX}/…) may be declared {scope}")
        if path.startswith("/api/w/"):
            out.append(f"{where}: only workspace routes live under /api/w/")
        if "{ws}" in path:
            out.append(f"{where}: an app route must not take a workspace key ({{ws}})")
        if gated:
            out.append(f"{where}: an app route must not pass the workspace gate")
        if writes == "ledger":
            out.append(f"{where}: an app route cannot write a ledger")
    out.extend(
        f"{where}: {method} must not write (x-ft-writes {writes})"
        for method in sorted(methods & {"GET", "HEAD"})
        if writes not in (None, "none")
    )
    return out
