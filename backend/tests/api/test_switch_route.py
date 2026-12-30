"""The switch's routes (`app.api.switch`; S0188, BL-0102, BL-0154, BL-0028).

Spec: ARCHITECTURE §4.2 (`/api/workspaces/…`: app scope, "`{key}/open` (the switch, ADR-0063)"); ADR-0018 (app-scoped
endpoints do not live under `/api/w/{ws}/`); ADR-0063 decision 1 ("Example: in headless mode, tab 1 shows *Personal*;
tab 2 switches to *Business*. Tab 1's next save names *Personal* and is refused ... It never writes to *Business*");
INV-28 ("a switch in one tab must never retarget another tab's in-flight request"); engine-jobs §9.1 (Stay, Cancel,
Retry, Back), §11 ("Switch cancelled."); S0179's "What the switch's mock-up needs" (each state's text and actions).
"""

from __future__ import annotations

import errno
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.api.boot import boot_router
from app.api.switch import switch_data, switch_router
from app.boot.core import Blocked, OpenFailed, WorkspaceOpened
from app.boot.switching import SwitchView
from app.main import REGISTRY
from app.platform.engine_jobs import save_text
from app.platform.engine_jobs.opening import EncryptedFile
from app.platform.engine_jobs.quit import Quit
from app.platform.engine_jobs.recovery import NotRecovered
from app.platform.engine_jobs.scheduler import Failed
from app.platform.engine_jobs.text import SWITCH_BROKEN, JobText
from app.platform.errors import EngineStoppedDetails, ErrorCode, error
from app.workspaces.access import Unknown
from app.workspaces.format.assess import LedgerUnavailable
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
from tests.api.support import (
    FakeContainer,
    FixedAccess,
    FixedEngine,
    IdleSwitch,
    RecordingLog,
    SequentialIds,
    body,
    client,
    create_app,
    probe_router,
)
from tests.workspaces.switch_flow_support import KA, KB, LISTENER_CALLS, UNKNOWN_KEY, Fault, Rig, opened_a
from tests.workspaces.switch_flow_support import rig as rig  # the fixture

pytestmark = pytest.mark.cap("CAP-WS-SWITCH")

A = Target(KA, "/w/A", "A")
B = Target(KB, "/w/B", "B")


@dataclass
class Container:
    rig: Rig
    app_version: str = "9.9.9"
    ids: SequentialIds = field(default_factory=SequentialIds)
    log: RecordingLog = field(default_factory=RecordingLog)
    engine: FixedEngine = field(default_factory=FixedEngine)

    @property
    def workspaces(self) -> Any:
        return self.rig.record

    @property
    def boot(self) -> Any:
        return self.rig

    @property
    def switch(self) -> Any:
        return self.rig.switcher

    @property
    def quit(self) -> Any:
        return Quit(self.rig.jobs)


def app_of(rig: Rig, calls: list[str] | None = None) -> Any:
    container = Container(rig)
    return create_app(
        lambda: container, routers=(boot_router(), switch_router(), probe_router(calls if calls is not None else []))
    )


def data_of(view: SwitchView) -> dict[str, Any]:
    return switch_data(view).model_dump(mode="json")


def ending(end: object, previous: Target | None = A, notices: tuple[str, ...] = ()) -> SwitchView:
    return SwitchView(SwitchState(Idle(Ending(B, previous, end, notices)), 1), None, None)  # type: ignore[arg-type]


# -- the routes through the app -----------------------------------------------------------------------------------


@pytest.mark.inv("INV-28")
@pytest.mark.inv("INV-31")
def test_a_switch_through_the_routes_opens_b_and_tab_one_s_save_naming_a_is_refused_never_written_to_b(
    rig: Rig,
) -> None:
    """INV-28's two-tab flow (BL-0028): tab 2 switches to B; tab 1's next save names A and is refused
    `WORKSPACE_NOT_OPEN`, served nowhere; a save naming B is served in B."""
    opened_a(rig)
    calls: list[str] = []
    app = app_of(rig, calls)
    tab1, tab2 = client(app), client(app)
    assert tab1.request("POST", f"/api/w/{KA}/save").status_code == 200  # before the switch: served in A
    started = tab2.request("POST", f"/api/workspaces/{KB}/open", json={})
    assert started.status_code == 200, started.text
    answer = body(started)
    assert answer["meta"]["workspace_id"] is None  # app-scoped
    assert answer["data"]["target"]["key"] == KB
    assert answer["data"]["previous"]["key"] == KA
    assert rig.switcher.wait(20) is not None
    done = body(tab2.get("/api/switch"))["data"]
    assert done["phase"] == "IDLE"
    assert done["end"]["outcome"] == "OPENED"
    assert done["end"]["workspace"]["phase"] == "READY"
    refused = tab1.request("POST", f"/api/w/{KA}/save")
    assert refused.status_code == 409
    assert body(refused)["error"]["code"] == "WORKSPACE_NOT_OPEN"
    assert body(refused)["error"]["details"] == {"open_workspace": KB, "switching": False}
    assert tab2.request("POST", f"/api/w/{KB}/save").status_code == 200
    assert calls == [f"save {KA}", f"save {KB}"], "tab 1's save after the switch was served somewhere"


@pytest.mark.error_code("SWITCH_BROKEN")
@pytest.mark.inv("INV-28")
def test_a_broken_switch_through_the_routes_says_it_did_not_finish_refuses_a_new_one_and_the_gate_refuses_a(
    rig: Rig,
) -> None:
    """S0188 round 2, fail-stop: the close's listener raises after A closed. `GET /api/switch` says the switch did not
    finish (no outcome, no actions), Stay changes nothing, a new switch is refused `SWITCH_BROKEN`, and tab 1's save
    naming A is refused by the gate from the record (`WORKSPACE_NOT_OPEN {switching: true}`), served nowhere."""
    opened_a(rig)
    fault = Fault(1)  # the quiesce's `workspace_closing` is call 0; the close's `workspace_closed` is call 1
    rig.record._listeners = (fault.wrap(rig.jobs, LISTENER_CALLS, "listener"),)  # pyright: ignore[reportPrivateUsage]
    calls: list[str] = []
    tab = client(app_of(rig, calls))
    assert tab.request("POST", f"/api/workspaces/{KB}/open", json={}).status_code == 200
    assert isinstance(rig.switcher.wait(20), Broken)
    state = body(tab.get("/api/switch"))["data"]
    assert state["phase"] == "BROKEN"
    assert state["end"] == {
        "outcome": "BROKEN",
        "message": SWITCH_BROKEN,
        "workspace": None,
        "actions": [],
        "acted": None,
    }
    assert body(tab.request("POST", "/api/switch/stay"))["data"] == state
    assert body(tab.request("POST", "/api/switch/cancel"))["data"] == state
    again = tab.request("POST", f"/api/workspaces/{KA}/open", json={})
    assert again.status_code == 409
    error = body(again)["error"]
    assert error["code"] == "SWITCH_BROKEN"
    assert f"{error['message']} {error['next_step']}" == SWITCH_BROKEN
    refused = tab.request("POST", f"/api/w/{KA}/save")
    assert refused.status_code == 409
    assert body(refused)["error"]["code"] == "WORKSPACE_NOT_OPEN"
    assert body(refused)["error"]["details"] == {"open_workspace": None, "switching": True}
    assert calls == []


@pytest.mark.error_code("OPEN_UNDER_WAY")
def test_a_switch_while_another_runs_is_refused_open_under_way() -> None:
    container = FakeContainer(FixedAccess(Unknown()), switch=IdleSwitch())
    app = create_app(lambda: container, routers=(switch_router(),))
    r = client(app).request("POST", f"/api/workspaces/{KB}/open")
    assert r.status_code == 409
    error = body(r)["error"]
    assert error["code"] == "OPEN_UNDER_WAY"
    assert error["retryable"] is True
    assert error["message"] == "Finzytrack is already opening a workspace."


@pytest.mark.error_code("WORKSPACE_UNKNOWN")
def test_a_switch_to_an_unknown_key_is_refused_through_the_route(rig: Rig) -> None:
    opened_a(rig)
    r = client(app_of(rig)).request("POST", f"/api/workspaces/{UNKNOWN_KEY}/open")
    assert r.status_code == 404
    assert body(r)["error"]["code"] == "WORKSPACE_UNKNOWN"


@pytest.mark.error_code("APP_CONFIG_INVALID")
def test_a_switch_on_a_refused_registry_is_refused_through_the_route(rig: Rig) -> None:
    from app.boot.core import AppConfigInvalid, Ended

    rig.build(boot_state=Ended(None, None, None), app_problem=AppConfigInvalid("/x/workspaces.json", "not-json", None))
    r = client(app_of(rig)).request("POST", f"/api/workspaces/{KB}/open")
    assert r.status_code == 409
    assert body(r)["error"]["code"] == "APP_CONFIG_INVALID"


def test_a_key_that_is_not_a_registry_key_is_a_validation_failure(rig: Rig) -> None:
    opened_a(rig)
    r = client(app_of(rig)).request("POST", "/api/workspaces/..%2Fetc/open")
    assert r.status_code in (400, 404, 422)
    assert body(r)["error"]["code"] in ("VALIDATION_FAILED", "ROUTE_NOT_FOUND")


def test_stay_and_cancel_through_the_routes_answer_the_state(rig: Rig) -> None:
    opened_a(rig)
    app = app_of(rig)
    idle = body(client(app).request("POST", "/api/switch/stay"))["data"]
    assert idle["phase"] == "IDLE"
    assert body(client(app).request("POST", "/api/switch/cancel"))["data"]["phase"] == "IDLE"


@dataclass
class Asking:
    """The switch's port, recording each request's `retry` and `confirm`."""

    rig: Rig
    asked: list[bool] = field(default_factory=lambda: [])
    confirmed: list[str | None] = field(default_factory=lambda: [])

    def view(self) -> SwitchView:
        return self.rig.switcher.view()

    def request(self, key: str, *, retry: bool = False, confirm: str | None = None) -> SwitchView:
        self.asked.append(retry)
        self.confirmed.append(confirm)
        return self.rig.switcher.request(key, retry=retry, confirm=confirm)

    def stay(self) -> SwitchView:
        return self.rig.switcher.stay()

    def cancel(self) -> SwitchView:
        return self.rig.switcher.cancel()


def test_the_retry_body_reaches_the_switch(rig: Rig) -> None:
    opened_a(rig)
    port = Asking(rig)
    container = FakeContainer(FixedAccess(Unknown()), switch=port)  # type: ignore[arg-type]
    app = create_app(lambda: container, routers=(switch_router(),))
    assert client(app).request("POST", f"/api/workspaces/{KB}/open", json={"retry": True}).status_code == 200
    assert rig.switcher.wait(20) is not None
    assert client(app).request("POST", f"/api/workspaces/{KA}/open").status_code == 200
    assert rig.switcher.wait(20) is not None
    assert port.asked == [True, False]


@pytest.mark.error_code("CONFIRMATION_CHANGED")
def test_S0191_the_confirm_id_reaches_the_switch_and_an_unknown_one_is_confirmation_changed(rig: Rig) -> None:
    opened_a(rig)
    port = Asking(rig)
    container = FakeContainer(FixedAccess(Unknown()), switch=port)  # type: ignore[arg-type]
    app = create_app(lambda: container, routers=(switch_router(),))
    r = client(app).request("POST", f"/api/workspaces/{KB}/open", json={"confirm": "0" * 64})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CONFIRMATION_CHANGED"
    assert port.confirmed == ["0" * 64]
    assert rig.switcher.view().state.serials == 0, "nothing started"


@pytest.mark.parametrize(
    "body",
    [
        {"confirm": "/L/accounts.beancount"},  # a path is never an id
        {"confirm": "A" * 64},
        {"confirm": "0" * 63},
        {"confirm": ""},
    ],
)
def test_S0191_a_confirm_that_is_not_an_id_is_refused_by_the_model(rig: Rig, body: dict[str, str]) -> None:
    opened_a(rig)
    port = Asking(rig)
    container = FakeContainer(FixedAccess(Unknown()), switch=port)  # type: ignore[arg-type]
    app = create_app(lambda: container, routers=(switch_router(),))
    assert client(app).request("POST", f"/api/workspaces/{KB}/open", json=body).status_code == 422
    assert port.asked == []


def test_the_routes_are_app_scoped_and_only_the_open_writes(rig: Rig) -> None:
    from app.api.contract import export_openapi

    paths = export_openapi(REGISTRY)["paths"]
    open_op = paths["/api/workspaces/{key}/open"]["post"]
    assert (open_op["x-ft-scope"], open_op["x-ft-writes"]) == ("app", "config")
    for path, method in (("/api/switch", "get"), ("/api/switch/stay", "post"), ("/api/switch/cancel", "post")):
        op = paths[path][method]
        assert (op["x-ft-scope"], op["x-ft-writes"]) == ("app", "none")


# -- the answer's words for each state (S0179's mock-up list) ------------------------------------------------------


def test_the_idle_answer_names_no_switch() -> None:
    data = data_of(SwitchView(SwitchState(Idle(None), 0), None, None))
    assert data == {
        "phase": "IDLE",
        "target": None,
        "previous": None,
        "text": None,
        "job": None,
        "stay": False,
        "end": None,
        "notices": [],
    }


def test_assessing_and_closing_offer_stay_and_closing_shows_the_switching_text() -> None:
    assessing = data_of(SwitchView(SwitchState(Assessing(1, B, A, retry=False), 1), None, None))
    assert (assessing["phase"], assessing["stay"], assessing["text"]) == ("ASSESSING", True, None)
    closing = data_of(SwitchView(SwitchState(Quiescing(1, B, A), 1), None, "Just a moment… switching workspaces."))
    assert (closing["phase"], closing["stay"], closing["text"]) == (
        "CLOSING",
        True,
        "Just a moment… switching workspaces.",
    )
    assert closing["target"] == {"key": KB, "name": "B", "path": "/w/B"}


def test_recovering_and_opening_show_the_jobs_text_and_cancel_and_no_stay() -> None:
    job = JobText("Waiting for: Updating your views…", cancel=True)
    rec = data_of(SwitchView(SwitchState(Recovering(1, B, A, 7), 1), job, None))
    assert (rec["phase"], rec["stay"], rec["job"]) == (
        "RECOVERING",
        False,
        {"text": "Waiting for: Updating your views…", "cancel": True},
    )
    opening = data_of(SwitchView(SwitchState(Opening(1, B, A, 8, ("undid",)), 1), None, None))
    assert opening["phase"] == "OPENING"
    assert opening["notices"] == [{"key": "recovery.undone", "text": "undid"}]


def test_an_opened_end_is_ready_and_offers_nothing() -> None:
    """S0205 (ADR-0015 amendment): an open is READY or refused; there is no WARMING phase."""
    data = data_of(ending(Opened(KB, recorded=True)))
    assert data["end"]["outcome"] == "OPENED"
    assert data["end"]["workspace"]["phase"] == "READY"
    assert data["end"]["actions"] == []


def test_S0212_an_opened_switch_end_carries_the_drive_notices(monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-0166: a switched-to workspace shows its notice as the boot's does; the notices of the latest switch's
    recover-all stay apart (`notices`)."""
    monkeypatch.setattr(save_text, "on_windows", lambda: False)
    data = data_of(ending(Opened(KB, recorded=True, drives=("best_effort",))))
    want = [{"key": "save.best_effort_drive", "text": save_text.BEST_EFFORT_DRIVE}]
    assert data["end"]["workspace"]["drive_notices"] == want
    assert data["notices"] == []
    failed = data_of(ending(NotOpened(OpenFailed(EncryptedFile("/w/B/x.gpg")))))["end"]["workspace"]
    assert failed["drive_notices"] == []


def test_a_stayed_end_offers_nothing() -> None:
    assert data_of(ending(Stayed()))["end"] == {
        "outcome": "STAYED",
        "message": None,
        "workspace": None,
        "actions": [],
        "acted": None,
    }


def test_a_target_that_needs_the_user_shows_its_problem_with_stay_and_retry() -> None:
    problem = LedgerUnavailable("ledger_missing", "/w/B/main.beancount", errno.ENOENT)
    end = data_of(ending(NeedsUser(problem)))["end"]
    assert end["outcome"] == "NEEDS_USER"
    assert end["actions"] == ["retry", "stay"]
    assert end["workspace"]["phase"] == "LEDGER_UNAVAILABLE"
    assert end["workspace"]["problem"]["code"] == "LEDGER_UNAVAILABLE"


def test_a_cancelled_switch_says_so_with_retry_and_back() -> None:
    end = data_of(ending(Cancelled()))["end"]
    assert end == {
        "outcome": "CANCELLED",
        "message": "Switch cancelled.",
        "workspace": None,
        "actions": ["back", "retry"],
        "acted": None,
    }


def test_a_failed_or_blocked_end_shows_the_open_s_problem_and_back_only_with_a_previous_workspace() -> None:
    failed = data_of(ending(NotOpened(OpenFailed(EncryptedFile("/w/B/x.gpg")))))["end"]
    assert failed["workspace"]["phase"] == "NOT_OPENED"
    assert failed["workspace"]["problem"]["code"] == "WORKSPACE_NOT_OPENED"
    assert failed["actions"] == ["back", "retry"]
    blocked = data_of(ending(NotOpened(Blocked(NotRecovered(None, None, "no_report"))), previous=None))["end"]
    assert blocked["workspace"]["phase"] == "RECOVERY_BLOCKED"
    assert blocked["actions"] == ["retry"]


@pytest.mark.error_code("ENGINE_STOPPED")
def test_a_switchs_open_whose_engine_stopped_has_the_opens_cause() -> None:
    """S0210 (BL-0236, BL-0237): the switch's end shows the open's problem in the boot's words, the open's cause for
    an engine that died while it opened the ledger included."""
    crashed = OpenFailed(Failed(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails("crashed"))))
    problem = data_of(ending(NotOpened(crashed)))["end"]["workspace"]["problem"]
    assert problem["code"] == "ENGINE_STOPPED"
    assert problem["cause"].startswith("Beancount itself may be unable to read something in the ledger")
    assert problem["retryable"] is True


def test_the_opened_answer_is_the_boots_own_wording() -> None:
    from app.api.boot import workspace_answer

    data = data_of(ending(Opened(KB, recorded=False)))
    want = workspace_answer("/w/B", WorkspaceOpened(KB, recorded=False), None).model_dump(mode="json")
    assert data["end"]["workspace"] == want


def test_S0195_every_end_with_a_workspace_names_the_targets_registry_key() -> None:
    """The screens press Retry with the target's key; the end's workspace names it as the boot's answer does."""
    opened = data_of(ending(Opened(KB, recorded=False)))["end"]["workspace"]
    failed = data_of(ending(NotOpened(OpenFailed(EncryptedFile("/w/B/x.gpg")))))["end"]["workspace"]
    needs = data_of(ending(NeedsUser(LedgerUnavailable("folder_missing", "/w/B"))))["end"]["workspace"]
    assert (opened["key"], failed["key"], needs["key"]) == (KB, KB, KB)
