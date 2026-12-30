"""An AI app's applies of one plan racing at its limit's last place (S1008 fix round 1, red team F1; verifier round 2,
V2-1 and V2-2; `app.workspaces.applies` step 2a, `app.platform.change_limit.ChangesPerHour.wait_for_plan`).

Spec: design S-K §6 "As built": a retry refused at the limit while another apply of the same plan holds a place it
has not yet tried to claim with waits for that claim, on that apply's completion (`Reservation.settle`, "called once
the claim is tried whatever happens"), and answers by its repeat rule; T3: "the app is never pushed to re-propose a
saved change". The tests are the verifier's (round 2), adopted: each holds the first apply at a named point and lets
it go from a named event, never from a time.
"""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable
from typing import override

import pytest

from app.domain.errors import DomainError
from app.platform.change_limit import ChangesPerHour, PlanRef, Reservation
from app.platform.errors import ErrorCode
from app.workspaces.applies import Applied
from tests.workspaces.applies_support import AGENT, APP_KEY, ApplyRig, applied, limited
from tests.workspaces.applies_support import rig as rig  # the fixture
from tests.workspaces.writes_support import DEADLINE, W1

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS"), pytest.mark.inv("INV-22")]

type Answers = dict[str, Applied | DomainError | BaseException]


def run(answers: Answers, name: str, fn: Callable[[], Applied | DomainError]) -> threading.Thread:
    """`fn` on a thread of its own; its answer, or what it raised, in `answers[name]`."""

    def go() -> None:
        try:
            answers[name] = fn()
        except BaseException as e:  # noqa: BLE001 (a test's record of what the apply raised)
            answers[name] = e

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


class HolderFailedError(RuntimeError):
    """A bug of ours in the holder's claim (the test's)."""


class HoldFirst(ChangesPerHour):
    """The first reservation's apply is held just after `reserve` until `go_on`; later ones run free. `waiting` is
    set once `waiters` applies have entered `wait_for_plan`."""

    def __init__(self, r: ApplyRig, waiters: int = 1) -> None:
        super().__init__(r.keys.get, lambda: r.now)
        self.calls = 0
        self.entered = 0
        self.expected = waiters
        self.first_in = threading.Event()
        self.go_on = threading.Event()
        self.waiting = threading.Event()
        self.count = threading.Lock()

    @override
    def reserve(self, key_id: str, plan: PlanRef) -> Reservation | DomainError:
        with self.count:
            self.calls += 1
            n = self.calls
        out = super().reserve(key_id, plan)
        if n == 1:
            self.first_in.set()
            assert self.go_on.wait(DEADLINE)
        return out

    @override
    def wait_for_plan(self, key_id: str, plan: PlanRef) -> None:
        with self.count:
            self.entered += 1
            if self.entered >= self.expected:
                self.waiting.set()
        super().wait_for_plan(key_id, plan)


def test_a_holder_that_raises_before_its_claim_still_wakes_the_waiter(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (V2-1): `settle` only on the normal path, so a retry waiting on a holder whose claim raised waits
    forever. The holder settles in its `finally`; the retry wakes and, nothing claimed, answers the limit. The
    holder's place stays counted (fail closed: nothing gives it back after a raise)."""
    limited(rig, 1)
    p = rig.propose()
    held = HoldFirst(rig)
    rig.applies = dataclasses.replace(rig.applies, limit=held)
    real_claim = rig.services.plans.claim
    claims = [0]

    def claim(workspace: str, plan_id: str, change_id: str) -> str | None:
        claims[0] += 1
        if claims[0] == 1:
            raise HolderFailedError
        return real_claim(workspace, plan_id, change_id)

    monkeypatch.setattr(rig.services.plans, "claim", claim)
    answers: Answers = {}
    a = run(answers, "A", lambda: rig.apply(p, applier=AGENT))
    assert held.first_in.wait(DEADLINE)
    b = run(answers, "B", lambda: rig.apply(p, applier=AGENT))
    assert held.waiting.wait(DEADLINE)  # B was refused and waits on A (A holds the place, unsettled)
    held.go_on.set()
    a.join(DEADLINE)
    b.join(DEADLINE)
    assert not a.is_alive()
    assert not b.is_alive(), "a waiter hung on a holder that raised"
    assert isinstance(answers["A"], HolderFailedError)
    out = answers["B"]
    assert isinstance(out, DomainError), out
    assert out.code == ErrorCode.AGENT_CHANGE_LIMIT  # nothing was claimed
    assert held.held() == {APP_KEY: 1}


def test_two_waiters_on_one_holder_both_answer_its_change(rig: ApplyRig) -> None:
    limited(rig, 1)
    rig.script_saved()
    p = rig.propose()
    held = HoldFirst(rig, waiters=2)
    rig.applies = dataclasses.replace(rig.applies, limit=held)
    answers: Answers = {}
    a = run(answers, "A", lambda: rig.apply(p, applier=AGENT))
    assert held.first_in.wait(DEADLINE)
    b = run(answers, "B", lambda: rig.apply(p, applier=AGENT))
    c = run(answers, "C", lambda: rig.apply(p, applier=AGENT))
    assert held.waiting.wait(DEADLINE)  # both refused, both waiting on A
    held.go_on.set()
    for t in (a, b, c):
        t.join(DEADLINE)
        assert not t.is_alive()
    one = applied(answers["A"])
    for name in ("B", "C"):
        out = answers[name]
        assert isinstance(out, Applied), (name, out)
        assert out.change_id == one.change_id
    assert rig.saves() == 1
    assert held.held() == {APP_KEY: 1}


def test_a_holder_that_loses_its_claim_to_the_window_lets_the_waiter_answer_the_windows_change(
    rig: ApplyRig,
) -> None:
    """The window (no key, no limit) claims the plan while A holds the place: A gives the place back, and the waiting
    retry B answers the window's change."""
    limited(rig, 1)
    p = rig.propose()
    held = HoldFirst(rig)
    rig.applies = dataclasses.replace(rig.applies, limit=held)
    answers: Answers = {}
    a = run(answers, "A", lambda: rig.apply(p, applier=AGENT))
    assert held.first_in.wait(DEADLINE)
    b = run(answers, "B", lambda: rig.apply(p, applier=AGENT))
    assert held.waiting.wait(DEADLINE)  # B refused, waiting on A (unsettled)
    rig.memory.queued(W1, "window-change")
    assert rig.services.plans.claim(W1, p.plan_id, "window-change") == "window-change"
    assert b.is_alive()  # still waiting on A
    held.go_on.set()
    a.join(DEADLINE)
    b.join(DEADLINE)
    assert not a.is_alive()
    assert not b.is_alive()
    for name in ("A", "B"):
        out = answers[name]
        assert isinstance(out, Applied), (name, out)
        assert out.change_id == "window-change"
    assert held.held() == {}  # A's place given back


class HoldUntilWaiting(ChangesPerHour):
    """A is held after its reservation; B's `wait_for_plan` lets A go (from another thread) only once B is in it, then
    waits; after the wait, A's place must be settled (the wait was on A's completion, not a no-op)."""

    def __init__(self, r: ApplyRig) -> None:
        super().__init__(r.keys.get, lambda: r.now)
        self.first: Reservation | None = None
        self.first_in = threading.Event()
        self.go_on = threading.Event()
        self.settled_after_wait: list[bool] = []

    @override
    def reserve(self, key_id: str, plan: PlanRef) -> Reservation | DomainError:
        out = super().reserve(key_id, plan)
        if self.first is None and isinstance(out, Reservation):
            self.first = out
            self.first_in.set()
            assert self.go_on.wait(DEADLINE)
        return out

    @override
    def wait_for_plan(self, key_id: str, plan: PlanRef) -> None:
        threading.Thread(target=self.go_on.set, daemon=True).start()
        super().wait_for_plan(key_id, plan)
        assert self.first is not None
        self.settled_after_wait.append(self.first.claimed.is_set())


def test_the_retry_waits_for_the_first_apply_and_answers_its_change(rig: ApplyRig) -> None:
    """Red team F1, deterministic (V2-2): A is let go only from inside B's wait, so B's answer comes from waiting on
    A's claim, never from a `_repeat` that happened to run after it."""
    limited(rig, 1)
    rig.script_saved()
    p = rig.propose()
    held = HoldUntilWaiting(rig)
    rig.applies = dataclasses.replace(rig.applies, limit=held)
    answers: Answers = {}
    a = run(answers, "A", lambda: rig.apply(p, applier=AGENT))
    assert held.first_in.wait(DEADLINE)
    b = run(answers, "B", lambda: rig.apply(p, applier=AGENT))
    a.join(DEADLINE)
    b.join(DEADLINE)
    assert not a.is_alive()
    assert not b.is_alive()
    one = applied(answers["A"])
    out = answers["B"]
    assert isinstance(out, Applied), out
    assert out.change_id == one.change_id
    assert held.settled_after_wait == [True]  # B returned from its wait only once A had tried its claim
    assert rig.saves() == 1
    assert held.held() == {APP_KEY: 1}
