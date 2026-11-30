"""The frontend's `GET /api/boot` fixtures are this backend's answers (S0175 verifier F6).

The boot screens show the server's words only, and their tests and the acceptance flows that cannot reach a state
through the harness's sidecar serve these answers (`frontend/tests/unit/fixtures/boot-answers.json`, read by
`frontend/tests/unit/fixtures/boot.ts`). This test builds each answer through the route, from the boot states S0173
defines, and requires the file to hold exactly them, so a changed text or detail in the backend fails here until the
file is regenerated: `uv run python -m tests.api.test_boot_fixtures` (from `backend/`) prints the file's content,
then the frontend's Prettier formats it (`npx prettier --write tests/unit/fixtures/boot-answers.json` from
`frontend/`), so the file is compared as JSON, not as text. An offer's `confirm` id (S0191) is a digest, which the
privacy scan reads as a possible secret; the file holds `<confirm id>` in its place (the screens treat it as opaque).
"""

from __future__ import annotations

import errno
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from app.boot.core import (
    AppConfigInvalid,
    AppConfigUnreadable,
    Blocked,
    Ended,
    NewerAppState,
    OpenFailed,
    Opening,
    Recovering,
    WorkspaceOpened,
    boot_end,
)
from app.platform.engine import JournalFile
from app.platform.engine_jobs.opening import EncryptedFile, NotOpened
from app.platform.engine_jobs.recovery import Blocking, Journal
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.engine_jobs.scheduler import Failed
from app.platform.errors import EngineUnavailableDetails, ErrorCode, error
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Look, Newer, WorkspaceProbe
from tests.api.test_boot_route import LINEAGE, boot_answer

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

# POSIX text on every OS, so the answers equal the committed file on the Windows job too (S0175 round 2, R2-F3).
FOLDER = PurePosixPath("/books/Personal")
REGISTRY = str(PurePosixPath("/appdata/workspaces.json"))


KEY = "aaaaaaaaaaaaaaaa"


def ended(workspace: object, engine: EngineUnavailableDetails | None = None) -> Ended:
    """A boot end for the registered folder (its key known, as the real boot's: S0195, a press names it)."""
    return Ended(str(FOLDER), workspace, engine, key=KEY)  # pyright: ignore[reportArgumentType]


FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "tests" / "unit" / "fixtures" / "boot-answers.json"


def answers() -> dict[str, Any]:
    ledger = str(FOLDER / "main.beancount")
    journal = Journal(
        "/app/local/k/journal", "j1.open", True, "k", LINEAGE, (JournalFile(ledger, "k1", created=False),)
    )
    engine_failed = Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("cannot_start")))
    return {
        "RECOVERING": boot_answer(Recovering()),
        "READY": boot_answer(ended(WorkspaceOpened("aaaaaaaaaaaaaaaa", "READY", recorded=True))),
        # S0184 (BL-0154): the boot's open
        "OPENING": boot_answer(Opening(str(FOLDER), (undone_notice("Personal"),))),
        "WARMING": boot_answer(ended(WorkspaceOpened("aaaaaaaaaaaaaaaa", "WARMING", recorded=True))),
        "NOT_OPENED": boot_answer(ended(OpenFailed(EncryptedFile(str(FOLDER / "secret.beancount.gpg"))))),
        "LEDGER_CHANGING": boot_answer(ended(OpenFailed(NotOpened(error(ErrorCode.LEDGER_CHANGING))))),
        "READY_AFTER_UNDO": boot_answer(
            Ended(
                str(FOLDER),
                WorkspaceOpened("aaaaaaaaaaaaaaaa", "READY", recorded=True),
                None,
                notices=(undone_notice("Personal"),),
            )
        ),
        "NO_WORKSPACE": boot_answer(Ended(None, None, None)),
        "LEDGER_UNAVAILABLE": boot_answer(ended(LedgerUnavailable("folder_missing", str(FOLDER)))),
        "WS_CONFIG_INVALID": boot_answer(
            ended(ConfigInvalid("not-json", str(FOLDER / ".finzytrack" / "workspace.json")))
        ),
        "NEWER_WORKSPACE": boot_answer(ended(Newer(2, 2))),
        "RECOVERY_BLOCKED": boot_answer(ended(Blocked(Blocking(journal, "stopped", "kept_copy", path=ledger)))),
        "ENGINE_UNAVAILABLE": boot_answer(boot_end(engine_failed, str(FOLDER), WorkspaceProbe(Look("missing")))),
        # S0183 (BL-0341): a refused workspace registry, the app's own phase
        "APP_CONFIG_INVALID": boot_answer(Ended(str(FOLDER), None, None, AppConfigInvalid(REGISTRY, "not-json", None))),
        "NEWER_APP_STATE": boot_answer(Ended(str(FOLDER), None, None, NewerAppState(REGISTRY, 2, 2))),
        "APP_CONFIG_UNREADABLE": boot_answer(
            Ended(str(FOLDER), None, None, AppConfigUnreadable(REGISTRY, errno.EACCES))
        ),
    }


CONFIRM_ID = "<confirm id>"


def masked(value: Any) -> Any:
    """`value` with every offer's `confirm` id replaced by `CONFIRM_ID` (the module's docstring)."""
    if isinstance(value, dict):
        return {k: CONFIRM_ID if k == "confirm" else masked(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [masked(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def rendered() -> str:
    return json.dumps(masked(answers()), indent=2, ensure_ascii=False) + "\n"


def test_the_frontends_boot_fixtures_are_the_backends_answers() -> None:
    assert json.loads(FIXTURES.read_text(encoding="utf-8")) == json.loads(rendered()), (
        "frontend/tests/unit/fixtures/boot-answers.json differs from the backend's answers; regenerate it with "
        "`uv run python -m tests.api.test_boot_fixtures > ../frontend/tests/unit/fixtures/boot-answers.json`, then "
        "Prettier on it"
    )


if __name__ == "__main__":  # pragma: no cover (the regeneration command in the docstring)
    sys.stdout.write(rendered())
