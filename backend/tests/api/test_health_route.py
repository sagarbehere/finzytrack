"""`GET /health`: the process answers, and says how the ledger engine is (failure-modes M2, M3, E1, E4; BL-0094).

Spec (BL-0094): what `/health` reports about the engine comes from the client's supervision table, made current at the
read (`EngineClient.fresh_state`: an engine that died since the last request is a stop, an `Unavailable` engine whose
window let a stop go is no longer unavailable), without starting an engine and without waiting for a call in flight.
A stop says how the engine ended: its kind, `killed_by_system` for a SIGKILL we did not send (engine-jobs §5.3, E4),
and the exit code or signal, which are numbers and safe outside debug mode. The status never says `ready` for an
engine that is not running.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.api import create_app
from app.api.health import health_router
from app.platform.engine import EngineFailure, EngineInfo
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
    SupervisionState,
    Unavailable,
)
from app.workspaces.access import Unknown
from tests.api.support import VERSION, FakeContainer, FixedAccess, FixedEngine, body, client

INFO = EngineInfo(protocol=2, engine_version="0.4.0", beancount_version="3.2.0")
T = 1000.0


def health(state: SupervisionState) -> tuple[dict[str, Any], FixedEngine]:
    engine = FixedEngine(state)
    container = FakeContainer(FixedAccess(Unknown()), engine=engine)
    response = client(create_app(lambda: container, routers=(health_router(),))).get("/health")
    assert response.status_code == 200, response.text
    data = body(response)["data"]
    assert (data["status"], data["version"]) == ("ok", VERSION)
    return data["engine"], engine


def status(state: str, stop: str | None = None, exit_code: int | None = None, sig: int | None = None) -> object:
    return {"state": state, "stop": stop, "exit_code": exit_code, "signal": sig}


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (Idle(), status("idle")),
        (Idle((T,)), status("idle")),  # after our own end: no engine runs, the next job starts one
        (Starting(()), status("starting")),
        (Handshaking((), 7), status("starting")),
        (Restarting((T,), "crashed"), status("starting")),
        (Ready((), 7, INFO), status("ready")),
        (Busy((), 7, INFO), status("working")),
        (Finishing((), 7, INFO, "bad reply"), status("working")),
        (Crashed((T,), "crashed", -9), status("stopped", "killed_by_system", None, 9)),
        (Crashed((T,), "crashed", -11), status("stopped", "crashed", None, 11)),
        (Crashed((T,), "crashed", 3), status("stopped", "crashed", 3, None)),
        (Crashed((T,), "crashed"), status("stopped", "crashed")),
        (Crashed((T,), "protocol_violation"), status("stopped", "protocol_violation")),
        (Crashed((T,), "start_failed"), status("stopped", "start_failed")),
        (Unavailable((T, T, T), "crashed", -9), status("unavailable", "killed_by_system", None, 9)),
        (Unavailable((T, T, T), "start_failed"), status("unavailable", "start_failed")),
        (Incompatible(EngineFailure("incompatible", "protocol 3")), status("incompatible")),
        (Closed(), status("closed")),
    ],
    ids=lambda v: type(v).__name__ if not isinstance(v, dict) else "",
)
def test_health_reports_the_engines_fresh_state(state: SupervisionState, expected: object) -> None:
    engine, fake = health(state)
    assert engine == expected
    assert fake.looks == 1, "the route read a state it did not make current"


def test_only_a_running_idle_engine_is_ready() -> None:
    """Must-not-pass (BL-0094): `ready` is said for `Ready` alone; every state without a running engine, or with its
    request in flight, says something else."""
    states: list[SupervisionState] = [
        Idle(),
        Starting(()),
        Handshaking((), 7),
        Restarting((T,), None),
        Busy((), 7, INFO),
        Finishing((), 7, INFO, "x"),
        Crashed((T,), "crashed", -9),
        Unavailable((T, T, T), "crashed"),
        Incompatible(EngineFailure("incompatible", "x")),
        Closed(),
    ]
    for state in states:
        assert health(state)[0]["state"] != "ready", state


def test_a_signal_other_than_sigkill_or_an_exit_code_is_never_killed_by_the_system() -> None:
    """Must-not-pass for E4's cause: only SIGKILL we did not send reads as the system's (engine-jobs §5.3)."""
    for code in (-6, -11, -15, 0, 1, 9, 137):
        assert health(Crashed((T,), "crashed", code))[0]["stop"] == "crashed", code
