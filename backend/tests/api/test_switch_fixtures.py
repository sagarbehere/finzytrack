"""The frontend's `GET /api/switch` fixtures are this backend's answers (S0195; as `test_boot_fixtures.py` does).

The switch screens show the server's words only; their unit tests and the acceptance flows that cannot reach a state
through the harness's sidecar serve these answers (`frontend/tests/unit/fixtures/switch-answers.json`, read by
`frontend/tests/unit/fixtures/switch.ts`). This test builds each answer with the route's own wording
(`app.api.switch.switch_data`) from the switch table's states (S0188, S0191), and requires the file to hold exactly
them, so a changed text in the backend fails here until the file is regenerated:
`uv run python -m tests.api.test_switch_fixtures > ../frontend/tests/unit/fixtures/switch-answers.json` (from
`backend/`), then the frontend's Prettier on it. An offer's `confirm` id is held as `<confirm id>`, as the boot's.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from app.api.switch import switch_data
from app.boot.core import Blocked, OpenFailed
from app.boot.switching import SwitchView
from app.platform.engine import EntrySeen, InspectedFile, JournalFile, KeptCopySeen
from app.platform.engine_jobs.opening import NotOpened as OpenNotOpened
from app.platform.engine_jobs.recovery import Blocking, Journal
from app.platform.engine_jobs.recovery_actions import Acted
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.text import (
    STILL_WORKING,
    SWITCH_FINISHING,
    SWITCHING,
    JobText,
    phase_text,
    waiting_for,
)
from app.platform.errors import ErrorCode, error
from app.workspaces.format.assess import LedgerUnavailable
from app.workspaces.format.registry import WorkspaceKey
from app.workspaces.switch import (
    Assessing,
    Broken,
    Cancelled,
    Ending,
    Idle,
    NeedsUser,
    NotOpened,
    Opened,
    Opening,
    Quiescing,
    Recovering,
    Stayed,
    SwitchState,
    Target,
)
from tests.api.test_boot_fixtures import masked

pytestmark = pytest.mark.cap("CAP-WS-SWITCH")

KA = WorkspaceKey("aaaaaaaaaaaaaaaa")
KB = WorkspaceKey("bbbbbbbbbbbbbbbb")
# POSIX text on every OS, so the answers equal the committed file on the Windows job too.
HOME = str(PurePosixPath("/books/Personal"))
BUSINESS = PurePosixPath("/books/Business")
A = Target(KA, HOME, "Personal")
B = Target(KB, str(BUSINESS), "Business")
LEDGER = str(BUSINESS / "2026.bean")
KEPT = str(BUSINESS / "2026.bean.kept-s1-j7")

FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "tests" / "unit" / "fixtures" / "switch-answers.json"


def view(phase: object, job: JobText | None = None, closing: str | None = None) -> SwitchView:
    return SwitchView(SwitchState(phase, 1), job, closing)  # type: ignore[arg-type]


def ended(end: object, previous: Target | None = A, notices: tuple[str, ...] = (), acted: Acted | None = None) -> Any:
    return switch_data(view(Idle(Ending(B, previous, end, notices, acted)))).model_dump(mode="json")  # type: ignore[arg-type]


def under_way(phase: object, job: JobText | None = None, closing: str | None = None) -> Any:
    return switch_data(view(phase, job, closing)).model_dump(mode="json")


def kept_blocking() -> Blocking:
    journal = Journal("/app/local/k/journal", "s1-j7", True, KB, "lin1", (JournalFile(LEDGER, LEDGER, False),))
    kept = (KeptCopySeen("2026.bean.kept-s1-j7", KEPT, EntrySeen("file", "b" * 64, 48190)),)
    inspection = (InspectedFile(LEDGER, False, True, EntrySeen("file", "a" * 64, 48213), kept, None),)
    return Blocking(journal, "stopped", "kept_copy", LEDGER, None, None, None, inspection)


def answers() -> dict[str, Any]:
    undone = undone_notice("Business")
    blocked = NotOpened(Blocked(kept_blocking()))
    return {
        "IDLE": under_way(Idle(None)),
        "ASSESSING": under_way(Assessing(1, B, A, False)),
        "CLOSING": under_way(Quiescing(1, B, A), closing=SWITCHING),
        "CLOSING_FINISHING": under_way(Quiescing(1, B, A), closing=SWITCH_FINISHING),
        "RECOVERING_QUEUED": under_way(Recovering(1, B, None, 7), JobText(waiting_for(phase_text("saving")), True)),
        "RECOVERING_RUNNING": under_way(Recovering(1, B, None, 7), JobText(STILL_WORKING, False)),
        "OPENING": under_way(Opening(1, B, A, 8, (undone,)), JobText(phase_text("reading"), True)),
        "OPENED": ended(Opened(KB, "WARMING", recorded=True), notices=(undone,)),
        "OPENED_KEPT": ended(Opened(KB, "WARMING", recorded=True), acted=Acted("keep", "done", None, None)),
        "STAYED": ended(Stayed()),
        "CANCELLED": ended(Cancelled()),
        "NOT_OPENED": ended(NotOpened(OpenFailed(OpenNotOpened(error(ErrorCode.LEDGER_CHANGING))))),
        "NOT_OPENED_FROM_NONE": ended(NotOpened(OpenFailed(OpenNotOpened(error(ErrorCode.LEDGER_CHANGING)))), None),
        "NEEDS_USER": ended(NeedsUser(LedgerUnavailable("folder_missing", str(BUSINESS)))),
        "BLOCKED": ended(blocked),
        "BLOCKED_REFUSED": ended(blocked, acted=Acted("keep", "refused", "changed", None)),
        "BLOCKED_UNKNOWN": ended(blocked, acted=Acted("keep", "unknown", None, None)),
        "BLOCKED_AT_NEEDS_USER": ended(NeedsUser(Blocked(kept_blocking()))),
        "BROKEN": under_way(Broken(B, A, (undone,))),
    }


def rendered() -> str:
    return json.dumps(masked(answers()), indent=2, ensure_ascii=False) + "\n"


def test_the_frontends_switch_fixtures_are_the_backends_answers() -> None:
    assert json.loads(FIXTURES.read_text(encoding="utf-8")) == json.loads(rendered()), (
        "frontend/tests/unit/fixtures/switch-answers.json differs from the backend's answers; regenerate it with "
        "`uv run python -m tests.api.test_switch_fixtures > ../frontend/tests/unit/fixtures/switch-answers.json`, "
        "then Prettier on it"
    )


if __name__ == "__main__":  # pragma: no cover (the regeneration command in the docstring)
    sys.stdout.write(rendered())
