"""An AI app's changes per hour (S1008, BL-0518 K2; `app.platform.change_limit`).

Spec: `design/specs/verticals/S-K-ai-app-keys.md` §6 ("a reservation under a lock (four calls at once cannot
overshoot), released when the claim is lost"; "Window: the last 60 minutes, sliding, per key id; ... monotonic clock,
in memory"; "Refusal ..., a tool error, not retryable; a registry message with name and minutes as details"; "Range 1
to 1000"), §3 (a level or limit change holds in memory at once), INV-10 (bounded), INV-22 (a key not admitted is
refused). The store is asked with the key's in-force entry (`AgentKeys.in_force`), given here by a dict.
"""

from __future__ import annotations

import sys
import threading
import uuid
from dataclasses import dataclass, field, replace

import pytest

from app.domain.errors import DomainError
from app.platform.agent_keys import PER_HOUR_MOST, KeyEntry
from app.platform.change_limit import WINDOW_S, ChangesPerHour, PlanRef, Reservation
from app.platform.errors import AgentChangeLimitDetails, AgentReadOnlyDetails, ErrorCode

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS"), pytest.mark.inv("INV-10")]

KEY = "AbCdEfGh-_1"
OTHER = "ZyXwVuTs012"


def plan() -> PlanRef:
    """A plan of its own for each reservation (an apply's workspace key and plan id)."""
    return ("000000000000000a", uuid.uuid4().hex)


def entry(key_id: str = KEY, *, per_hour: int = 3, may: str = "change", name: str = "Tallyfox") -> KeyEntry:
    return KeyEntry(key_id, name, may, per_hour, "2026-12-17T00:00:00+00:00", None, None, None, "0" * 64)  # pyright: ignore[reportArgumentType]


@dataclass
class Rig:
    keys: dict[str, KeyEntry] = field(default_factory=lambda: {KEY: entry()})
    now: float = 1000.0

    def __post_init__(self) -> None:
        self.limit = ChangesPerHour(self.keys.get, lambda: self.now)

    def set(self, **kw: object) -> None:
        self.keys[KEY] = replace(self.keys[KEY], **kw)

    def reserve(self, key_id: str = KEY) -> Reservation:
        got = self.limit.reserve(key_id, plan())
        assert isinstance(got, Reservation), got
        return got

    def refusal(self, key_id: str = KEY) -> DomainError:
        got = self.limit.reserve(key_id, plan())
        assert isinstance(got, DomainError), got
        return got


@pytest.fixture
def rig() -> Rig:
    return Rig()


@pytest.mark.error_code("AGENT_CHANGE_LIMIT")
def test_the_limit_refuses_the_next_change_and_says_in_how_many_minutes_one_frees(rig: Rig) -> None:
    """Must not pass: a fourth change in the hour for a key of 3 per hour."""
    rig.reserve()
    rig.now += 600
    rig.reserve()
    rig.reserve()
    rig.now += 60.5
    refused = rig.refusal()
    assert refused.code == ErrorCode.AGENT_CHANGE_LIMIT
    # the first change was at 1000; it stops counting at 4600; now is 1660.5: 2939.5 s, 49 minutes (rounded up)
    assert refused.details == AgentChangeLimitDetails(name="Tallyfox", per_hour=3, minutes=49)


def test_the_window_slides(rig: Rig) -> None:
    for _ in range(3):
        rig.reserve()
        rig.now += 10
    rig.now += WINDOW_S - 30 - 0.001
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT
    rig.now += 0.001  # an hour after the first: it no longer counts
    rig.reserve()
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT


def test_the_minutes_are_at_least_one(rig: Rig) -> None:
    for _ in range(3):
        rig.reserve()
    rig.now += WINDOW_S - 1
    refused = rig.refusal()
    assert isinstance(refused.details, AgentChangeLimitDetails)
    assert refused.details.minutes == 1


def test_a_released_reservation_frees_its_place(rig: Rig) -> None:
    rig.reserve()
    lost = rig.reserve()
    rig.reserve()
    rig.limit.release(lost)
    rig.reserve()
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT


def test_a_lowered_limit_holds_at_once_and_a_raised_one_forgets_no_change(rig: Rig) -> None:
    """Design §3: a limit change holds in memory at once. Must not pass: a limit lowered then raised within the hour
    forgetting the changes it made (60 made, lowered to 1, raised to 60: 59 more)."""
    rig.set(per_hour=60)
    for _ in range(60):
        rig.reserve()
    rig.set(per_hour=1)
    refused = rig.refusal()
    assert refused.details == AgentChangeLimitDetails(name="Tallyfox", per_hour=1, minutes=60)
    rig.set(per_hour=60)
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT
    rig.set(per_hour=61)
    rig.reserve()
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT


def test_a_lowered_limit_waits_for_enough_changes_to_leave_the_hour(rig: Rig) -> None:
    """Ten changes a minute apart, then the limit lowered to 4: one more may start when only 3 are left in the hour,
    so when the seventh (at minute 6) leaves it."""
    rig.set(per_hour=10)
    for _ in range(10):
        rig.reserve()
        rig.now += 60
    rig.set(per_hour=4)
    # now is minute 10 after the first; the seventh change (minute 6) leaves at minute 66: 56 minutes
    assert rig.refusal().details == AgentChangeLimitDetails(name="Tallyfox", per_hour=4, minutes=56)


def test_each_key_has_its_own_count(rig: Rig) -> None:
    rig.keys[OTHER] = entry(OTHER, per_hour=1, name="Ledger helper")
    for _ in range(3):
        rig.reserve()
    rig.reserve(OTHER)
    assert rig.refusal(OTHER).details == AgentChangeLimitDetails(name="Ledger helper", per_hour=1, minutes=60)


@pytest.mark.error_code("AGENT_NO_KEY")
def test_a_key_the_list_does_not_admit_now_is_refused(rig: Rig) -> None:
    """INV-22: revoked, blocked or removed since the dispatch (`in_force` answers None): nothing reserved."""
    del rig.keys[KEY]
    assert rig.refusal().code == ErrorCode.AGENT_NO_KEY


@pytest.mark.error_code("AGENT_READ_ONLY")
@pytest.mark.parametrize("may", ["read", "other"])
def test_a_key_not_allowed_to_change_now_is_refused(rig: Rig, may: str) -> None:
    """Design §5: the level in force now; a level set to "Read only" since the dispatch stops the apply."""
    rig.set(may=may)
    refused = rig.refusal()
    assert refused.code == ErrorCode.AGENT_READ_ONLY
    assert refused.details == AgentReadOnlyDetails(name="Tallyfox", may="read")
    rig.set(may="change")
    rig.reserve()


@pytest.mark.parametrize("threads", [4, 32])
def test_concurrent_reservations_never_overshoot(threads: int) -> None:
    """Must not pass: more reservations than the limit when calls race (design §6: "four calls at once cannot
    overshoot"). Every thread starts at one barrier."""
    rig = Rig()
    rig.set(per_hour=3)
    barrier = threading.Barrier(threads)
    got: list[object] = []
    lock = threading.Lock()

    def go() -> None:
        barrier.wait(30)
        out = rig.limit.reserve(KEY, plan())
        with lock:
            got.append(out)

    workers = [threading.Thread(target=go) for _ in range(threads)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(30)
    assert len(got) == threads
    assert sum(isinstance(g, Reservation) for g in got) == 3


def test_the_times_kept_are_bounded(rig: Rig) -> None:
    """INV-10: at most `PER_HOUR_MOST` times per key, and only the keys the list holds."""
    rig.set(per_hour=PER_HOUR_MOST)
    rig.keys[OTHER] = entry(OTHER, per_hour=5)
    for _ in range(PER_HOUR_MOST):
        rig.reserve()
    rig.reserve(OTHER)
    assert rig.refusal().code == ErrorCode.AGENT_CHANGE_LIMIT
    assert rig.limit.held() == {KEY: PER_HOUR_MOST, OTHER: 1}
    del rig.keys[OTHER]  # removed: its times go at the next reservation of any key
    rig.now += WINDOW_S
    rig.reserve()
    assert rig.limit.held() == {KEY: 1}


def test_a_key_the_list_no_longer_admits_leaves_no_times_behind(rig: Rig) -> None:
    """INV-10: a removed (or revoked, or blocked) key's times go at the next reservation of any key, within the hour."""
    rig.keys[OTHER] = entry(OTHER, per_hour=5)
    rig.reserve(OTHER)
    rig.reserve()
    assert rig.limit.held() == {KEY: 1, OTHER: 1}
    del rig.keys[OTHER]
    rig.reserve()
    assert rig.limit.held() == {KEY: 2}


def test_racing_reservations_are_counted_one_at_a_time() -> None:
    """Must not pass: reservations that each read the count before another adds to it (no lock). Many threads reserve
    at once with the interpreter switching threads as often as it can, so an unlocked read-then-write would lose
    places (more reservations than the limit)."""
    rig = Rig()
    rig.set(per_hour=400)
    threads, each = 16, 60
    barrier = threading.Barrier(threads)
    got: list[int] = []
    lock = threading.Lock()

    def go() -> None:
        barrier.wait(30)
        mine = sum(isinstance(rig.limit.reserve(KEY, plan()), Reservation) for _ in range(each))
        with lock:
            got.append(mine)

    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        workers = [threading.Thread(target=go) for _ in range(threads)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(60)
    finally:
        sys.setswitchinterval(interval)
    assert len(got) == threads
    assert sum(got) == 400
    assert rig.limit.held() == {KEY: 400}


# -- an apply of the same plan waiting at the last place (S1008 fix round 1, red team F1) ---------------------------


def test_wait_for_plan_returns_at_once_when_no_place_holds_that_plan(rig: Rig) -> None:
    rig.reserve()
    rig.limit.wait_for_plan(KEY, ("000000000000000a", "no such plan"))  # returns: nothing to wait for
    settled = rig.limit.reserve(KEY, ("000000000000000a", "p1"))
    assert isinstance(settled, Reservation)
    settled.settle()
    rig.limit.wait_for_plan(KEY, ("000000000000000a", "p1"))  # returns: its claim is tried already


def test_wait_for_plan_waits_for_the_holder_of_that_plan_to_try_its_claim(rig: Rig) -> None:
    """The waiter wakes on the holder's `settle`, never on a time: until then it waits."""
    held = rig.limit.reserve(KEY, ("000000000000000a", "p1"))
    assert isinstance(held, Reservation)
    woke = threading.Event()
    waiter = threading.Thread(
        target=lambda: (rig.limit.wait_for_plan(KEY, ("000000000000000a", "p1")), woke.set()), daemon=True
    )
    waiter.start()
    assert not woke.wait(0.2)  # still waiting: the holder has not tried its claim
    held.settle()
    assert woke.wait(30)
    waiter.join(30)
