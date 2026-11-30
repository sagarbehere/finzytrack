"""The frontend's `GET /api/workspaces` fixtures are this backend's answers (S0196; as `test_switch_fixtures.py` does).

The switcher shows the server's words only (its status words, the app problem's words); its unit tests and the
acceptance flows that cannot reach a state through the harness's sidecar serve these answers
(`frontend/tests/unit/fixtures/workspaces-answers.json`, read by `frontend/tests/unit/fixtures/workspaces.ts`). This
test builds each answer with the route's own wording (`app.api.workspaces.workspaces_data`) and requires the file to
hold exactly them, so a changed text in the backend fails here until the file is regenerated:
`uv run python -m tests.api.test_workspaces_fixtures > ../frontend/tests/unit/fixtures/workspaces-answers.json` (from
`backend/`), then the frontend's Prettier on it.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from app.api.workspaces import workspaces_data
from app.boot.core import NewerAppState
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import Row, WorkspaceKey
from app.workspaces.listing import Listed

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "tests" / "unit" / "fixtures" / "workspaces-answers.json"
# POSIX text on every OS, so the answers equal the committed file on the Windows job too (as the switch's fixtures).
BOOKS = PurePosixPath("/books")


def row(key: str, name: str, *, pinned: bool = False, named: str | None = None) -> Row:
    folder = str(BOOKS / name)
    lineage = LineageId(f"0192f3a4-5b6c-7d8e-9f00-{key[:12]}")
    return Row(WorkspaceKey(key), folder, folder, lineage, None, datetime(2026, 11, 29, tzinfo=UTC), pinned, named)


PERSONAL = row("aaaaaaaaaaaaaaaa", "Personal", pinned=True)
BUSINESS = row("bbbbbbbbbbbbbbbb", "Business")
ARCHIVE = row("cccccccccccccccc", "Archive")
FAMILY = row("dddddddddddddddd", "Family", pinned=True, named="Family 2025")


def answers() -> dict[str, Any]:
    def dump(listing: Any) -> Any:
        return workspaces_data(listing).model_dump(mode="json")

    return {
        "FOUR": dump(
            (
                Listed(PERSONAL, "open_now"),
                Listed(BUSINESS, "available"),
                Listed(ARCHIVE, "unavailable"),
                Listed(FAMILY, "blocked"),
            )
        ),
        "NONE_OPEN": dump((Listed(BUSINESS, "available"), Listed(PERSONAL, "available"))),
        "EMPTY": dump(()),
        "APP_PROBLEM": dump(NewerAppState(str(PurePosixPath("/app/workspaces.json")), 2, 2)),
    }


def rendered() -> str:
    return json.dumps(answers(), indent=2, ensure_ascii=False) + "\n"


def test_the_frontends_workspaces_fixtures_are_the_backends_answers() -> None:
    assert json.loads(FIXTURES.read_text(encoding="utf-8")) == json.loads(rendered()), (
        "frontend/tests/unit/fixtures/workspaces-answers.json differs from the backend's answers; regenerate it with "
        "`uv run python -m tests.api.test_workspaces_fixtures > "
        "../frontend/tests/unit/fixtures/workspaces-answers.json`, then Prettier on it"
    )


if __name__ == "__main__":  # pragma: no cover (the regeneration command in the docstring)
    sys.stdout.write(rendered())
