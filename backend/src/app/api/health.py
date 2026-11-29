"""`GET /health`: the process answers, and says how the ledger engine is (failure-modes M2, M3, E1, E4; BL-0094; the
M1a exit's "answers under 100 ms during a 54k load").

It does no ledger work and starts no engine. The engine's status is the client's supervision state made current at
the read (`EngineClient.fresh_state`): an engine that died since the last request is a stop, an `Unavailable` engine
whose window has let a stop go is no longer unavailable; during a call in flight it is the published state at once
(`working`). The look runs on a worker thread (EP-25: it may take the client's locks for a moment, ask the OS whether
the engine exited and write the stop's log line); the loop only awaits it. `ready` is said for a running, idle engine
only.

The live status is this route's. `GET /api/boot`'s `engine` is the boot's own fact (what its recover-all met) and
changes only when the boot runs again (S0177 journal).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.platform.engine import ended_by_system
from app.platform.engine_supervision import (
    Busy,
    Closed,
    Crashed,
    Finishing,
    Handshaking,
    Idle,
    Incompatible,
    Ready,
    Restarting,
    Starting,
    StopKind,
    SupervisionState,
    Unavailable,
)

type EngineState = Literal["idle", "starting", "ready", "working", "stopped", "unavailable", "incompatible", "closed"]
type StopCause = Literal["crashed", "killed_by_system", "protocol_violation", "start_failed"]


class EngineStatus(BaseModel, frozen=True):
    """The ledger engine as the sidecar sees it now. `state`: `idle` (no engine runs; the next job starts one),
    `starting`, `ready` (running and idle), `working` (a request in flight), `stopped` (it stopped by itself below the
    restart bound; the next job starts it again), `unavailable` (it stopped too often; not restarted until the restart
    window lets a stop go, or Try again), `incompatible` (a damaged install), `closed` (Finzytrack is closing). For
    `stopped` and `unavailable`: `stop`, how the last stop happened (`killed_by_system`: a SIGKILL Finzytrack did not
    send, often the system for lack of memory), and the engine's `exit_code` or `signal` when it was read."""

    state: EngineState
    stop: StopCause | None = Field(description="How the last stop happened (stopped, unavailable); else null.")
    exit_code: int | None = Field(description="The stopped engine's exit code, when it exited with one.")
    signal: int | None = Field(description="The signal that ended the stopped engine, when one did (POSIX).")


class HealthData(BaseModel, frozen=True):
    status: Literal["ok"]
    version: str
    engine: EngineStatus


def _stop(state: EngineState, last: StopKind, returncode: int | None) -> EngineStatus:
    cause: StopCause = "killed_by_system" if last == "crashed" and ended_by_system(returncode) else last
    return EngineStatus(
        state=state,
        stop=cause,
        exit_code=returncode if returncode is not None and returncode >= 0 else None,
        signal=-returncode if returncode is not None and returncode < 0 else None,
    )


def engine_status(state: SupervisionState) -> EngineStatus:
    """The status for a supervision state (pure)."""
    match state:
        case Crashed(last=last, returncode=returncode):
            return _stop("stopped", last, returncode)
        case Unavailable(last=last, returncode=returncode):
            return _stop("unavailable", last, returncode)
        case _:
            return EngineStatus(state=_plain(state), stop=None, exit_code=None, signal=None)


def _plain(state: SupervisionState) -> EngineState:
    match state:
        case Idle():
            return "idle"
        case Starting() | Handshaking() | Restarting():
            return "starting"
        case Ready():
            return "ready"
        case Busy() | Finishing():
            return "working"
        case Incompatible():
            return "incompatible"
        case Closed():
            return "closed"
        case Crashed() | Unavailable():  # pragma: no cover (`engine_status` words a stop itself)
            return "stopped" if isinstance(state, Crashed) else "unavailable"


def health_router() -> APIRouter:
    router = APIRouter()

    @router.get("/health", openapi_extra=declare("app"))
    async def health(request: Request) -> Envelope[HealthData]:
        container = context_of(request).container
        state = await run_in_threadpool(container.engine.fresh_state)
        return ok(request, HealthData(status="ok", version=container.app_version, engine=engine_status(state)))

    return router
