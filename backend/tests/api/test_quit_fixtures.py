"""The frontend's `GET /api/app/quiesce` fixtures are this backend's answers (S0195; as `test_boot_fixtures.py`).

The quit screen shows the server's words only; its tests serve these answers
(`frontend/tests/unit/fixtures/quit-answers.json`, read by `frontend/tests/unit/fixtures/quit.ts`), built with the
route's own wording (`app.api.quit.quit_data`) from the quit's views (`text.quit_view`'s cases, S0189, S0190).
Regenerate: `uv run python -m tests.api.test_quit_fixtures > ../frontend/tests/unit/fixtures/quit-answers.json`
(from `backend/`), then the frontend's Prettier on it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from app.api.quit import quit_data
from app.platform.engine_jobs.queue import QuitFacts
from app.platform.engine_jobs.text import CLOSING, QUIT_FINISHING, QUIT_RECOVERING, QuitView, quit_confirm

pytestmark = pytest.mark.cap("CAP-WS-SWITCH")

FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "tests" / "unit" / "fixtures" / "quit-answers.json"


def finishing(facts: QuitFacts, *, pressed: bool = False) -> Any:
    only_recovery = facts.recovering and not (facts.saving or facts.waiting or facts.making)
    text = QUIT_RECOVERING if only_recovery else QUIT_FINISHING
    view = QuitView("FINISHING", text, quit_confirm(facts), facts)
    return quit_data(view, pressed=pressed).model_dump(mode="json")


def answers() -> dict[str, Any]:
    none = QuitFacts(saving=False, waiting=0, recovering=False, making=0)
    return {
        "IDLE": quit_data(QuitView("IDLE", None, None, none)).model_dump(mode="json"),
        "FINISHING_SAVE": finishing(QuitFacts(saving=True, waiting=2, recovering=False, making=0)),
        "FINISHING_SAVE_CHANGED": finishing(QuitFacts(saving=True, waiting=1, recovering=False, making=0)),
        # Quit anyway's answer when the confirmation it confirmed no longer holds: the same state, with the lead
        "ANYWAY_CHANGED": finishing(QuitFacts(saving=True, waiting=1, recovering=False, making=0), pressed=True),
        "FINISHING_WAITING": finishing(QuitFacts(saving=False, waiting=2, recovering=False, making=0)),
        "FINISHING_RECOVERY": finishing(QuitFacts(saving=False, waiting=0, recovering=True, making=0)),
        "DONE": quit_data(QuitView("DONE", CLOSING, None, none)).model_dump(mode="json"),
    }


def rendered() -> str:
    return json.dumps(answers(), indent=2, ensure_ascii=False) + "\n"


def test_the_frontends_quit_fixtures_are_the_backends_answers() -> None:
    assert json.loads(FIXTURES.read_text(encoding="utf-8")) == json.loads(rendered()), (
        "frontend/tests/unit/fixtures/quit-answers.json differs from the backend's answers; regenerate it with "
        "`uv run python -m tests.api.test_quit_fixtures > ../frontend/tests/unit/fixtures/quit-answers.json`, "
        "then Prettier on it"
    )


if __name__ == "__main__":  # pragma: no cover (the regeneration command in the docstring)
    sys.stdout.write(rendered())
