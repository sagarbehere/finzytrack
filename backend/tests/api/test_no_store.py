"""Every answer of the sidecar is `Cache-Control: no-store` (S1038 fix round 1; the verifier's F2, the red team's I-1;
`app.api.no_store`): one place, around the whole app, so a route or a handler that says otherwise is overruled.
The operations' answers and refusals are held in `tests/agents/`; this file holds the middleware's own rule."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.health import health_router
from app.api.routes import declare
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, client, create_app


async def _cacheable(request: Request) -> JSONResponse:
    return JSONResponse({}, headers={"Cache-Control": "max-age=600"})


def test_a_route_that_asks_to_be_cached_is_answered_no_store_once() -> None:
    probe = APIRouter()
    probe.add_api_route("/api/app/cacheable", _cacheable, methods=["GET"], openapi_extra=declare("app"))
    container = FakeContainer(FixedAccess(Unknown()))
    c = client(create_app(lambda: container, routers=(health_router(), probe)))
    r = c.get("/api/app/cacheable")
    assert r.status_code == 200
    assert r.headers.get_list("cache-control") == ["no-store"]
    assert c.get("/health").headers.get_list("cache-control") == ["no-store"]
    assert c.get("/api/app/nowhere").headers.get_list("cache-control") == ["no-store"]
