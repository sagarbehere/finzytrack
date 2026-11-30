"""The quit's routes (`app.api.quit`; S0189, BL-0154).

Spec: ARCHITECTURE §4.2 (`/api/app/…`: app scope, `quiesce`), §5 ("Exit: graceful `POST /api/app/quiesce`, then
terminate"), §9.8 (the update's quiesce); failure-modes S7 ("the window's unsaved guard (W7), then the quiesce of M7
(Quit anyway while a save runs), then SIGTERM"); engine-jobs §9.3 steps 2-3 (the same quiesce as §9.1 step 2 with no
target; creates, copies and confirmed saves kept and finishing; Quit anyway removes queued work and ends a running job
before or after its commit point; a quit during a switch's or the boot's `recover_all` asks its own confirmation),
§4 ("Quit anyway" is the one case where we end a writing job past its commit point), §11's "quitting during a save"
row; S0179's "What the switch's mock-up needs" (the quit's row). The races (a switch under way, a broken switch, the
boot) go through the product's switch, record, registry and scheduler over the fake engine (`test_switch_flow.Rig`).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import pytest

from app.api.boot import boot_router
from app.api.quit import quit_router
from app.api.switch import switch_router
from app.boot.core import Ended
from app.boot.sequence import Boot
from app.platform.engine_jobs.quit import Quit
from app.platform.engine_jobs.scheduler import Done, Failed, JobTicket
from app.platform.errors import ErrorCode
from app.workspaces.open_record import CurrentClosed, Serving, Shut
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from app.workspaces.switch import Broken, Ending, Idle, NotOpened, Opening, Quiescing, Recovering
from tests.api.support import FixedEngine, RecordingLog, SequentialIds, body, client, create_app
from tests.platform.fake_job_engine import BLOCK
from tests.platform.test_engine_scheduler import DEADLINE, wait_until
from tests.workspaces.test_switch_flow import CREATE, KA, KB, SAVE_A, Rig, blocking_work, opened_a
from tests.workspaces.test_switch_flow import rig as rig  # the fixture

pytestmark = pytest.mark.cap("CAP-DATA-ENGINE-JOBS")

SAVE_LINE = "The change being saved may be undone the next time Finzytrack starts."
# The owner's sentence (2026-11-30, S0190).
REOPEN_LINE = "Open Finzytrack again before you use your ledger files in another program."
RECOVERY_LINE = "Finzytrack will finish undoing interrupted saves the next time it starts."
FINISHING = "Finishing your last change…"
CHANGED_LEAD = "What you confirmed has changed since you looked at it, so Finzytrack did not do it."
"""`CONFIRMATION_CHANGED`'s message (the error registry), the lead of a Quit anyway asked again (S0195 round 1)."""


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


def app_of(rig: Rig) -> Any:
    container = Container(rig)
    return create_app(lambda: container, routers=(boot_router(), switch_router(), quit_router()))


def get(rig: Rig) -> dict[str, Any]:
    answer = client(app_of(rig)).request("GET", "/api/app/quiesce")
    assert answer.status_code == 200, answer.text
    return body(answer)["data"]


def post(rig: Rig, path: str = "/api/app/quiesce") -> dict[str, Any]:
    answer = client(app_of(rig)).request("POST", path)
    assert answer.status_code == 200, answer.text
    return body(answer)["data"]


FACTS = ("saving", "waiting", "recovering", "making")


def anyway(rig: Rig, shown: dict[str, Any] | None = None) -> dict[str, Any]:
    """Quit anyway on the confirmation `shown` (an earlier answer), or on the one a read now gives."""
    shown = shown if shown is not None else get(rig)
    answer = client(app_of(rig)).request("POST", "/api/app/quiesce/anyway", json={name: shown[name] for name in FACTS})
    assert answer.status_code == 200, answer.text
    return body(answer)["data"]


def phase(rig: Rig) -> str:
    return str(get(rig)["phase"])


def code_of(out: object) -> str:
    assert isinstance(out, Failed), out
    return out.error.code


# -- the routes -------------------------------------------------------------------------------------------------------


def test_the_quits_routes_are_app_scoped_and_write_nothing_of_their_own(rig: Rig) -> None:
    """ADR-0018: app-scoped endpoints do not live under `/api/w/{ws}/`; ADR-0038: every operation declares its scope;
    the quit writes no ledger or config byte itself (Quit anyway ends the engine, whose save's journal the next start
    recovers)."""
    rig.build()
    paths = app_of(rig).openapi()["paths"]
    for path, method in (
        ("/api/app/quiesce", "get"),
        ("/api/app/quiesce", "post"),
        ("/api/app/quiesce/anyway", "post"),
    ):
        op = paths[path][method]
        assert (op["x-ft-scope"], op["x-ft-writes"]) == ("app", "none")


def test_before_any_quit_the_quiesce_is_idle_and_offers_nothing(rig: Rig) -> None:
    opened_a(rig)
    data = get(rig)
    assert data == {
        "phase": "IDLE",
        "text": None,
        "confirm": None,
        "lead": None,
        "quit_anyway": False,
        "saving": False,
        "waiting": 0,
        "recovering": False,
        "making": 0,
    }


def test_a_quit_with_nothing_to_finish_is_done_at_once(rig: Rig) -> None:
    opened_a(rig)
    data = post(rig)
    assert data["phase"] == "DONE"
    assert data["text"] == "Finzytrack is closing."  # the closing card's words are the server's (S0195 round 1, V4)
    assert data["quit_anyway"] is False
    assert data["confirm"] is None


def test_a_quit_while_a_confirmed_save_runs_finishes_it_then_is_done(rig: Rig) -> None:
    """§9.3 step 3, §11: "Finishing your last change…" with Quit anyway, whose confirmation names what is lost; the
    save finishes with its own answer and only then is the quit done (the shell's signal to stop the sidecar)."""
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    waiting = rig.jobs.submit(SAVE_A, blocking_work("ok"))
    assert isinstance(waiting, JobTicket)
    data = post(rig)
    assert data["phase"] == "FINISHING"
    assert data["text"] == FINISHING
    assert data["lead"] is None  # a first confirmation has no lead (S0195 round 1, the owner's answer)
    assert get(rig)["lead"] is None
    assert data["quit_anyway"] is True
    assert data["confirm"] == (
        f"Quit now? {SAVE_LINE} 1 more change waiting to be saved will not be saved. {REOPEN_LINE}"
    )
    assert (data["saving"], data["waiting"], data["recovering"], data["making"]) == (True, 1, False, 0)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    assert waiting.wait(DEADLINE) == Done("done")
    wait_until(lambda: phase(rig) == "DONE")


def test_quit_anyway_cuts_the_running_save_answers_the_waiting_one_as_never_run_and_is_done(rig: Rig) -> None:
    """§9.3 step 3: "Quit anyway removes queued saves, creates and copies (nothing written) and ends a running job,
    before or after its commit point"."""
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    waiting = rig.jobs.submit(SAVE_A, blocking_work("ok"))
    assert isinstance(waiting, JobTicket)
    assert post(rig)["phase"] == "FINISHING"
    data = anyway(rig)
    assert data["phase"] == "DONE"
    assert code_of(waiting.wait(DEADLINE)) == ErrorCode.ENGINE_UNAVAILABLE
    assert code_of(save.wait(DEADLINE)) == ErrorCode.ENGINE_UNAVAILABLE  # before its commit point: nothing written
    assert any(reason == "quit_anyway" for _, reason in rig.engine.ends)


def test_quit_anyway_before_any_quit_cuts_nothing_and_begins_nothing(rig: Rig) -> None:
    """Must-not-pass (round 1, RT-F1, RT-F4's first half): before the quit began no confirmation was offered, so a
    press confirms nothing: the running save is not cut, the quit does not begin, and the answer is `IDLE`."""
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    shown = get(rig)
    assert shown["phase"] == "IDLE"
    assert anyway(rig, shown)["phase"] == "IDLE"
    assert anyway(rig, {**shown, "waiting": 0, "saving": True})["phase"] == "IDLE"
    assert not any(reason == "quit_anyway" for _, reason in rig.engine.ends)
    assert not rig.jobs.quitting()
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")


def test_quit_anyway_on_a_confirmation_that_became_untrue_answers_the_new_one_and_cuts_nothing(rig: Rig) -> None:
    """Round 1, RT-F1, through the route: the screen read "1 more change waiting to be saved will not be saved."; the
    first save ended and the waiting one started before the press. The press cuts nothing and answers the
    confirmation of now; pressing on that one cuts."""
    opened_a(rig)
    first = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(first, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    second = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(second, JobTicket)
    shown = post(rig)
    assert "1 more change waiting to be saved will not be saved." in shown["confirm"]
    assert shown["lead"] is None
    rig.engine.release()
    assert first.wait(DEADLINE) == Done("done")
    wait_until(lambda: (r := rig.jobs.status().queue.running) is not None and r.job.id == second.id)
    data = anyway(rig, shown)
    assert data["phase"] == "FINISHING"
    assert data["confirm"] == f"Quit now? {SAVE_LINE} {REOPEN_LINE}"
    # S0195 round 1 (owner, 2026-11-30: "I agree with your recommendations"): the answer says why it asks again, in
    # CONFIRMATION_CHANGED's own words; a read of the quit afterwards does not (it is the press's answer only)
    assert data["lead"] == CHANGED_LEAD
    assert get(rig)["lead"] is None
    assert second.outcome is None
    assert not any(reason == "quit_anyway" for _, reason in rig.engine.ends)
    done = anyway(rig, data)
    assert done["phase"] == "DONE"
    assert done["lead"] is None
    assert code_of(second.wait(DEADLINE)) == ErrorCode.ENGINE_UNAVAILABLE  # before its commit point
    assert any(reason == "quit_anyway" for _, reason in rig.engine.ends)


CONFIRMED = b'{"saving": true, "waiting": 0, "recovering": false, "making": 0}'


@pytest.mark.parametrize(
    ("headers", "content"),
    [({}, None), ({"Content-Type": "text/plain"}, CONFIRMED), ({}, CONFIRMED)],
    ids=["no body", "text/plain body", "JSON body with no Content-Type"],
)
def test_a_cross_origin_simple_request_to_quit_anyway_is_refused_and_cuts_nothing(
    rig: Rig, headers: dict[str, str], content: bytes | None
) -> None:
    """Round 1, RT-F4 (the red team's repro): a page of any origin can send a "simple" POST (no body, a text/plain
    body, or a body with no Content-Type, as a typeless Blob sends) without a CORS preflight. Quit anyway now needs the
    confirmed facts as `application/json` (FastAPI's strict content type, on by default, refuses a body with no
    Content-Type), which a browser sends cross-origin only after a preflight the app never allows (it has no CORS
    middleware): none of these shapes reaches it, and the running save goes on. The token and Host check are
    BL-0115's."""
    opened_a(rig)
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    assert post(rig)["phase"] == "FINISHING"
    answer = client(app_of(rig)).request(
        "POST",
        "/api/app/quiesce/anyway",
        headers={"Origin": "https://evil.example", **headers},
        content=content,
    )
    assert answer.status_code == 422, answer.text
    assert not any(reason == "quit_anyway" for _, reason in rig.engine.ends)
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")


@pytest.mark.parametrize("path", ["/api/app/quiesce", "/api/app/quiesce/anyway"])
def test_a_quit_step_that_did_not_run_answers_internal_and_claims_no_quit(
    rig: Rig, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0189's internal-error rule: a raise in the quit's table step is logged by the scheduler and the call answers
    that it did not run; the route says only that something went wrong (`INTERNAL`), never `FINISHING` or `DONE`, and
    the next read tells what is true."""
    opened_a(rig)
    monkeypatch.setattr(rig.jobs, "quit", lambda: False)

    def did_not_run(confirmed: object) -> bool:
        return False

    monkeypatch.setattr(rig.jobs, "quit_anyway", did_not_run)
    facts = {"saving": False, "waiting": 0, "recovering": False, "making": 0}
    answer = client(app_of(rig)).request("POST", path, json=facts)
    assert answer.status_code == 500, answer.text
    assert body(answer)["error"]["code"] == "INTERNAL"
    assert phase(rig) == "IDLE"


# -- the races --------------------------------------------------------------------------------------------------------


def test_a_switch_asked_for_while_quitting_is_refused_and_a_stays_open(rig: Rig) -> None:
    """A switch would close A for nothing: the app is closing (`ENGINE_UNAVAILABLE {closing}`, refused before
    anything)."""
    opened_a(rig)
    post(rig)
    answer = client(app_of(rig)).request("POST", f"/api/workspaces/{KB}/open", json={})
    assert answer.status_code == 503, answer.text
    error = body(answer)["error"]
    assert error["code"] == "ENGINE_UNAVAILABLE"
    assert error["details"] == {"reason": "closing"}
    assert rig.record.record().phase == Serving(KA, "READY")
    assert isinstance(rig.switcher.state().phase, Idle)


def test_a_quit_during_the_switchs_quiesce_lets_as_save_finish_and_the_switch_ends_not_opened(rig: Rig) -> None:
    """One confirmed save, both waits: the switch's quiesce and the quit keep it; once it is done, the switch closes A
    and its recover-all is refused (the app is closing), so the switch ends "not opened", never broken; nothing is
    recorded (the registry's last opened stays A)."""
    opened_a(rig)
    before = rig.registry_bytes()
    save = rig.jobs.submit(SAVE_A, blocking_work())
    assert isinstance(save, JobTicket)
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Quiescing))
    data = post(rig)
    assert data["phase"] == "FINISHING"
    assert data["confirm"] == f"Quit now? {SAVE_LINE} {REOPEN_LINE}"
    rig.engine.release()
    assert save.wait(DEADLINE) == Done("done")
    end = rig.switcher.wait(DEADLINE)
    assert isinstance(end, Ending), end
    assert isinstance(end.end, NotOpened)
    wait_until(lambda: phase(rig) == "DONE")
    assert rig.registry_bytes() == before


def test_a_quit_during_the_switchs_recover_all_asks_the_recovery_confirmation_and_quit_anyway_ends_it(
    rig: Rig,
) -> None:
    """§9.3 step 3: a quit during a switch's `recover_all` asks its own confirmation; Quit anyway ends it (the next
    start runs it again). The switch meets the refusal as a value and ends "not opened", never broken."""
    opened_a(rig)
    rig.engine.scripted.setdefault("recover_list", []).append(BLOCK)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Recovering) and rig.jobs.status().queue.running is not None)
    data = post(rig)
    assert data["phase"] == "FINISHING"
    assert data["text"] == "Checking for unfinished saves…"
    assert data["confirm"] == f"Quit now? {RECOVERY_LINE} {REOPEN_LINE}"
    assert data["recovering"] is True
    assert anyway(rig, data)["phase"] == "DONE"
    end = rig.switcher.wait(DEADLINE)
    assert isinstance(end, Ending), end  # never broken: the refusals are values
    assert isinstance(end.end, NotOpened)
    assert any(reason == "quit_anyway" for _, reason in rig.engine.ends)
    assert isinstance(rig.record.record().phase, Shut)


def test_a_quit_during_the_switchs_open_ends_the_open_and_is_done_at_once(rig: Rig) -> None:
    """The open loses nothing (the next start opens again): the quit ends it; the switch ends "not opened"."""
    opened_a(rig)
    rig.engine.scripted.setdefault("open", []).append(BLOCK)
    rig.switcher.request(KB)
    wait_until(lambda: isinstance(rig.phase(), Opening) and rig.jobs.status().queue.running is not None)
    assert post(rig)["phase"] == "DONE"
    end = rig.switcher.wait(DEADLINE)
    assert isinstance(end, Ending), end  # never broken: the refusals are values
    assert isinstance(end.end, NotOpened)
    assert not isinstance(rig.record.record().phase, Serving)


def test_a_quit_while_the_boots_recover_all_runs_keeps_it_and_quit_anyway_ends_the_boot_with_nothing_opened(
    rig: Rig,
) -> None:
    """§9.3 step 3: the boot's `recover_all` is kept until Quit anyway; the boot then ends with nothing opened and the
    registry unchanged."""
    rig.build()
    before = rig.registry_bytes()
    rig.engine.scripted.setdefault("recover_list", []).append(BLOCK)
    run = rig.record.begin_recovery()
    assert isinstance(run, int)
    rig.boot = Boot(
        rig.a,
        probe=probe_workspace,
        log=rig.log,
        on_recovered=partial(rig.record.finish_recovery, run),
        key=KA,
        rows=rig.registry.rows(),
        opener=rig.opener,
        window_ended=rig.jobs.exclusive_ended,
    )
    rig.boot.start(rig.jobs.start(hold_window=True))
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    data = post(rig)
    assert data["confirm"] == f"Quit now? {RECOVERY_LINE} {REOPEN_LINE}"
    assert anyway(rig, data)["phase"] == "DONE"
    end = rig.boot.wait(DEADLINE)
    assert isinstance(end, Ended)
    assert not isinstance(rig.record.record().phase, Serving)
    assert rig.registry_bytes() == before


def test_a_broken_switch_marks_nothing_of_the_quit_and_a_job_held_behind_its_window_needs_quit_anyway(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fail-stop marks only the switch (ADR-0063 amendment of 2026-11-30): the quit reads only the queue. A create
    queued behind the broken switch's window never starts, so the quit stays finishing until Quit anyway, which
    answers it as never run (a stated limit; nothing is lost)."""
    opened_a(rig)
    real = OpenWorkspace.handle

    def handle(self: OpenWorkspace, event: Any) -> Any:
        if isinstance(event, CurrentClosed) and threading.current_thread().name == "switch":
            msg = "injected at the close"
            raise RuntimeError(msg)
        return real(self, event)

    monkeypatch.setattr(OpenWorkspace, "handle", handle)
    rig.switcher.request(KB)
    assert isinstance(rig.switcher.wait(DEADLINE), Broken)
    assert rig.jobs.status().queue.exclusive  # the window the switch opened stays held
    create = rig.jobs.submit(CREATE, blocking_work("ok"))
    assert isinstance(create, JobTicket)
    data = post(rig)
    assert data["phase"] == "FINISHING"
    assert data["making"] == 1
    assert anyway(rig, data)["phase"] == "DONE"
    assert code_of(create.wait(DEADLINE)) == ErrorCode.ENGINE_UNAVAILABLE
    assert isinstance(rig.switcher.state().phase, Broken)
