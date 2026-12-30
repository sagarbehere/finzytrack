"""Helpers other test modules use, moved out of `tests.api.test_boot_route` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any

from app.api.boot import boot_router
from app.api.health import health_router
from app.workspaces.access import Unknown
from app.workspaces.format.manifest import LineageId
from tests.api.support import FakeContainer, FixedAccess, FixedBoot, body, client, create_app

LINEAGE = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")


def boot_answer(state: object) -> dict[str, Any]:
    container = FakeContainer(FixedAccess(Unknown()), boot=FixedBoot(state))  # pyright: ignore[reportArgumentType]
    app = create_app(lambda: container, routers=(health_router(), boot_router()))
    response = client(app).get("/api/boot")
    assert response.status_code == 200, response.text
    answer = body(response)
    assert answer["meta"]["workspace_id"] is None  # app-scoped
    return answer["data"]
