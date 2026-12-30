"""The change log's own scope, `trail` (S1057, BL-1043; owner, 2026-12-29: "Declared scope + afterWrite (Rec.)";
ADR-0037 amendment of 2026-12-29).

A write declares what it changes (`x-ft-writes`): `trail` for a write that changes only Finzytrack's change log (Mark as
reviewed, Set aside damaged records). A read declares what it reads (`x-ft-scope`): `trail` for the change log's reads
(`changes.list`, `changes.get`), which also pin a ledger read, so they carry `meta.ledger_version`, and an AI app's
call of one checks the ledger on disk first, as a `ledger` read does. The window's one refresh after a write
(`frontend/src/api/afterWrite.ts`) reads these declarations; nothing is guessed from a route's name.
"""

from __future__ import annotations

from typing import Annotated, Any, get_args

import pytest
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.api import export_openapi
from app.api.envelope import Envelope, ok
from app.api.health import health_router
from app.api.routes import RouteScopeError
from app.api.scope import SCOPES, WRITES, Scope, Writes, declare
from app.api.workspace import open_workspace, workspace_router
from app.main import REGISTRY
from app.mcp.server import reads_ledger
from app.ops.fields import RequestId
from app.ops.op import NoInput, Op, query, stage
from app.ops.registry import Registry, RegistryError
from app.platform.errors import ErrorCode
from app.workspaces.access import Unknown, WorkspaceKey
from tests.api.support import Counted, FakeContainer, FixedAccess, create_app


class Out(BaseModel, frozen=True):
    n: int


class Staged(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: RequestId


def run(ctx: Any, inp: Any) -> Out:
    return Out(n=1)


def trail_stage(**kw: Any) -> Op[Any, Any]:
    fields: dict[str, Any] = {
        "name": "area.verb",
        "version": 1,
        "scope": "ledger",
        "summary": "s",
        "input": Staged,
        "output": Out,
        "errors": (ErrorCode.REQUEST_ID_REUSED,),
        "run": run,
        "writes": "trail",
    }
    fields.update(kw)
    return stage(**fields)


def problems(*ops: Op[Any, Any]) -> str:
    with pytest.raises(RegistryError) as e:
        Registry(ops)
    return str(e.value)


# -- the declarations -------------------------------------------------------------------------------------------------


def test_trail_is_a_scope_and_a_write() -> None:
    assert set(get_args(Scope.__value__)) == SCOPES == {"app", "config", "ledger", "trail"}
    assert set(get_args(Writes.__value__)) == WRITES == {"ledger", "config", "trail", "none"}


def test_declare_refuses_a_trail_write_or_read_from_the_app_scope() -> None:
    """The change log is the workspace's: an app route can neither read nor write it."""
    with pytest.raises(ValueError, match="trail"):
        declare("app", writes="trail")
    assert declare("trail") == {"x-ft-scope": "trail", "x-ft-writes": "none"}
    assert declare("ledger", writes="trail") == {"x-ft-scope": "ledger", "x-ft-writes": "trail"}


# -- the registry -----------------------------------------------------------------------------------------------------


def test_a_workspace_stage_declares_a_trail_write_and_an_ai_may_call_it() -> None:
    """Set aside damaged records is offered to AI apps (S0307); its write is the log's, no ledger or config byte."""
    declared = trail_stage()
    Registry((declared,))
    assert (declared.kind, declared.method, declared.writes) == ("stage", "POST", "trail")


@pytest.mark.parametrize("kind", ["query", "propose"])
def test_only_a_stage_declares_a_trail_write(kind: Any) -> None:
    declared = Op("area.verb", 1, kind, "ledger", "s", NoInput, Out, (), run, declared_writes="trail")
    assert "only a stage declares" in problems(declared)


def test_an_app_stage_cannot_declare_a_trail_write() -> None:
    assert "the change log is a workspace's" in problems(trail_stage(scope="app", agents=False, errors=()))


# -- the routes (INV-28) ----------------------------------------------------------------------------------------------


async def _handler(request: Request) -> Envelope[Counted]:
    return ok(request, Counted(n=1))


async def _ws_handler(request: Request, ws: Annotated[WorkspaceKey, Depends(open_workspace)]) -> Envelope[Counted]:
    del ws
    return ok(request, Counted(n=1))


def _build(router: APIRouter) -> Any:
    container = FakeContainer(FixedAccess(Unknown()))
    return create_app(lambda: container, routers=(health_router(), router))


@pytest.mark.inv("INV-28")
def test_a_workspace_route_may_read_the_trail() -> None:
    r = workspace_router()
    r.add_api_route("/x", _ws_handler, methods=["GET"], openapi_extra=declare("trail"))
    _build(r)


@pytest.mark.inv("INV-28")
def test_an_app_path_declared_trail_is_refused() -> None:
    r = APIRouter()
    r.add_api_route(
        "/api/app/x", _handler, methods=["GET"], openapi_extra={"x-ft-scope": "trail", "x-ft-writes": "none"}
    )
    with pytest.raises(RouteScopeError, match="may be declared trail"):
        _build(r)


@pytest.mark.inv("INV-28")
def test_an_app_route_that_writes_the_trail_is_refused() -> None:
    r = APIRouter()
    r.add_api_route(
        "/api/app/x", _handler, methods=["POST"], openapi_extra={"x-ft-scope": "app", "x-ft-writes": "trail"}
    )
    with pytest.raises(RouteScopeError, match="cannot write the change log"):
        _build(r)


# -- the product's declarations (the inventory, from S-U2 Part A: the two log-only writes and the log's two reads) ----


def _declared() -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for path, item in export_openapi(REGISTRY)["paths"].items():
        for method, operation in item.items():
            out[f"{method.upper()} {path}"] = (operation["x-ft-scope"], operation["x-ft-writes"])
    return out


def test_the_log_only_writes_declare_the_trail() -> None:
    writes = {k for k, (_, w) in _declared().items() if w == "trail"}
    assert writes == {
        "POST /api/w/{ws}/ops/changes.mark_reviewed",
        "POST /api/w/{ws}/ops/changes.set_aside_damaged",
    }


def test_the_logs_reads_declare_the_trail() -> None:
    reads = {k for k, (s, _) in _declared().items() if s == "trail"}
    assert reads == {"GET /api/w/{ws}/ops/changes.list", "GET /api/w/{ws}/ops/changes.get"}


def test_the_apply_still_declares_the_ledger() -> None:
    """A save writes the ledger and its record in the log: the new ledger version tells both (ADR-0037 amendment)."""
    assert _declared()["POST /api/w/{ws}/ops/changes.apply"] == ("ledger", "ledger")


# -- what a trail read keeps of a ledger read -------------------------------------------------------------------------


def test_an_ai_apps_trail_read_checks_the_ledger_on_disk_first() -> None:
    """`changes.list` shows the files changed outside Finzytrack: an AI app's read of it checks the disk first, as
    before S1057 (S0248, §4.5)."""
    assert reads_ledger(REGISTRY.get("changes.list"))
    assert reads_ledger(REGISTRY.get("changes.get"))
    assert not reads_ledger(REGISTRY.get("changes.mark_reviewed"))


def test_a_trail_query_built_for_the_test_reads_like_a_ledger_query() -> None:
    q = query(name="area.read", version=1, scope="trail", summary="s", input=NoInput, output=Out, errors=(), run=run)
    assert reads_ledger(q)
