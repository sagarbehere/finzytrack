"""The quit's routes (engine-jobs §9.3 steps 2-3, §11; ARCHITECTURE.md §4.2, §5, §9.8; failure-modes S7; S0189,
BL-0154).

- `POST /api/app/quiesce` begins the quit (the shell calls it after the window's unsaved guard and before its SIGTERM;
  the updater before an install): from then on no new ledger work is taken (`ENGINE_UNAVAILABLE {closing}`), work
  that loses nothing is dropped, and confirmed saves, creates, copies and a switch's or the boot's recover-all are
  left to finish. Pressed again it changes nothing.
- `GET /api/app/quiesce` answers the quit's state without waiting.
- `POST /api/app/quiesce/anyway` is Quit anyway (it also begins the quit): queued work is removed (nothing of it
  written) and the running job is ended, before or past its commit point; the next start's recover-all finds what it
  left.

Every answer is `QuitData`: `phase` (`IDLE` before any quit, `FINISHING` while work that must finish is queued or
running, `DONE` once none is: the shell may stop the sidecar), `text` ("Finishing your last change…", or "Checking
for unfinished saves…" with only a recover-all left), `quit_anyway` (offered while finishing), `confirm` (Quit
anyway's confirmation, each sentence only when its fact holds: "Quit now? The change being saved may be undone the
next time Finzytrack starts. N more changes waiting to be saved will not be saved. Your ledger stays safe." while a
save runs; "Quit now? Finzytrack will finish undoing interrupted saves the next time it starts." while a recover-all
runs or waits) and the facts they come from. A step that did not run (an internal error, logged) answers `INTERNAL`.
The screens are slice 10's, after the owner's mock-up (ADR-0071).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.platform.engine_jobs.text import QuitView


class QuitData(BaseModel, frozen=True):
    """The quit's state (the module's docstring). `saving`: a save runs; `waiting`: saves waiting to be saved;
    `recovering`: a recover-all runs or waits; `making`: creates and copies running or waiting."""

    phase: Literal["IDLE", "FINISHING", "DONE"]
    text: str | None
    confirm: str | None
    quit_anyway: bool
    saving: bool
    waiting: int
    recovering: bool
    making: int


def quit_data(view: QuitView) -> QuitData:
    """The answer for `view` (pure)."""
    facts = view.facts
    return QuitData(
        phase=view.phase,
        text=view.text,
        confirm=view.confirm,
        quit_anyway=view.phase == "FINISHING",
        saving=facts.saving,
        waiting=facts.waiting,
        recovering=facts.recovering,
        making=facts.making,
    )


def quit_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/app/quiesce", openapi_extra=declare("app"))
    async def quit_state(request: Request) -> Envelope[QuitData]:
        port = context_of(request).container.quit
        return ok(request, quit_data(await run_in_threadpool(port.view)))

    @router.post("/api/app/quiesce", openapi_extra=declare("app"))
    async def quiesce(request: Request) -> Envelope[QuitData]:
        port = context_of(request).container.quit
        return ok(request, quit_data(await run_in_threadpool(port.begin)))

    @router.post("/api/app/quiesce/anyway", openapi_extra=declare("app"))
    async def quit_anyway(request: Request) -> Envelope[QuitData]:
        port = context_of(request).container.quit
        return ok(request, quit_data(await run_in_threadpool(port.anyway)))

    return router
