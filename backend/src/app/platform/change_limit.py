"""An AI app's changes per hour (S1008, BL-0518 K2; `design/specs/verticals/S-K-ai-app-keys.md` §6, technical review
T3; the owner, 2026-12-13: "As recommended for Q1 to Q5": 60 by default, Q3; no burst limit, Q4).

**What counts** is decided by the caller (`app.workspaces.applies.WorkspaceApplies.apply`): each AI app's
`changes.apply` that reaches its plan's claim, whatever its outcome. The apply asks `reserve` after the confirm's checks
and just before the claim, and gives the place back (`release`) when it loses the claim; a refusal reserves nothing.

**The window** is the last `WINDOW_S` seconds, sliding, per key id, on a monotonic clock, in memory: a restart starts
every count again (stated, design §13 item 4). Stated: on macOS the monotonic clock stops while the computer sleeps, so
an hour that holds a sleep lasts longer (stricter, never looser).

**`reserve(key_id)`**, under the store's one lock (concurrent applies cannot overshoot): the key's entry in force now
(`AgentKeys.in_force`: listed, not revoked, not blocked, held to the more restricted version while a change of it is
written, so a lowered level or limit holds at once); none is `AGENT_NO_KEY` and a level other than `change` is
`AGENT_READ_ONLY` (INV-22: a key revoked or set to "Read only" since the dispatch claims nothing); then the times older
than the window are dropped and, when `per_hour` or more are left, `AGENT_CHANGE_LIMIT` with the minutes until one
more may start (rounded up, 1 to 60); else the time now is kept and answered as the `Reservation`.

**A repeat at the last place** (S1008 fix round 1, security red team F1): two applies of one plan by the same app,
one place left. The first reserves it; the second, past the confirm before the first has claimed, is refused. Its
apply then waits for the first to try its claim (`wait_for_plan`, on the first's completion, `Reservation.settle`) and
answers the first's change by its repeat rule, so the app is not told "limit reached" for a change being saved. The
wait has no time backstop: the holder's path from its reservation to `settle` is a few in-memory steps (the change id,
the memory's `queued`, the claim), with `settle` in a `finally`, so it always ends soon. Stated (verifier round 2,
V2-3): a place that frees in the instant between the retry's refusal and its scan (the hour slides, or another plan's
apply gives its place back), taken by the same plan's first apply after the scan, still leaves the retry told the
limit for a change that apply saves (design §13 item 20).

**Bound** (INV-10): a key's times grow only by a reservation, which is made only while fewer than its `per_hour` in
force are kept, so a key never holds more than `PER_HOUR_MOST` times (the highest limit a key may have), and no time
is dropped before it leaves the window (a limit lowered and raised again within the hour forgets none); only the keys
the list admits are kept: each `reserve` drops the times of every key `in_force` no longer answers and of every key
with none left in the window. Nothing here logs (INV-23).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final

from app.domain.errors import DomainError
from app.platform.agent_keys import KeyEntry
from app.platform.errors import AgentChangeLimitDetails, AgentReadOnlyDetails, ErrorCode, error

__all__ = ["WINDOW_S", "ChangesPerHour", "PlanRef", "Reservation"]

WINDOW_S: Final = 3600.0
"""The window of the changes per hour, in seconds: the last hour, sliding."""

type InForce = Callable[[str], KeyEntry | None]
type Monotonic = Callable[[], float]


type PlanRef = tuple[str, str]
"""The plan an apply is for: its workspace's key and the plan's id."""


@dataclass(frozen=True, slots=True, eq=False)
class Reservation:
    """One counted change of the key `key_id` for the plan `plan`, made at `at` (the monotonic clock); compared by
    identity, so `release` gives back exactly this one. `claimed` is set once its apply has tried the plan's claim,
    won or lost (`settle`), so another apply of the same plan can wait for that answer (`wait_for_plan`)."""

    key_id: str
    plan: PlanRef
    at: float
    claimed: threading.Event = field(default_factory=threading.Event, repr=False)

    def settle(self) -> None:
        """The apply holding this place has tried the plan's claim (won or lost): it wakes any apply waiting for it."""
        self.claimed.set()


class ChangesPerHour:
    """The changes per hour of every AI app key (the module's docstring)."""

    __slots__ = ("_in_force", "_lock", "_monotonic", "_times")

    def __init__(self, in_force: InForce, monotonic: Monotonic = time.monotonic) -> None:
        self._in_force = in_force
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._times: dict[str, list[Reservation]] = {}  # by key id, oldest first; read and changed under the lock

    def reserve(self, key_id: str, plan: PlanRef) -> Reservation | DomainError:
        """One change of the key `key_id` for `plan` counted now, or why not (the module's docstring); in memory, no
        wait."""
        with self._lock:
            now = self._monotonic()
            self._trim(now)
            entry = self._in_force(key_id)
            if entry is None:
                return error(ErrorCode.AGENT_NO_KEY)
            if entry.may != "change":
                return error(ErrorCode.AGENT_READ_ONLY, AgentReadOnlyDetails(name=entry.name, may="read"))
            times = self._times.get(key_id, [])
            if len(times) >= entry.per_hour:
                # one more may start once only per_hour - 1 are left: when the (len - per_hour)th oldest leaves
                frees = times[len(times) - entry.per_hour].at + WINDOW_S
                minutes = min(60, max(1, -int((now - frees) // 60)))  # whole minutes, rounded up
                details = AgentChangeLimitDetails(name=entry.name, per_hour=entry.per_hour, minutes=minutes)
                return error(ErrorCode.AGENT_CHANGE_LIMIT, details)
            reservation = Reservation(key_id, plan, now)
            self._times[key_id] = [*times, reservation]  # fewer than per_hour <= PER_HOUR_MOST (the bound)
            return reservation

    def release(self, reservation: Reservation) -> None:
        """Give back a reservation whose apply lost its plan's claim (another apply's change is the answer)."""
        with self._lock:
            times = self._times.get(reservation.key_id)
            if times is not None:
                kept = [t for t in times if t is not reservation]
                if kept:
                    self._times[reservation.key_id] = kept
                else:
                    del self._times[reservation.key_id]

    def wait_for_plan(self, key_id: str, plan: PlanRef) -> None:
        """S1008 fix round 1 (red team F1): wait until the apply that holds a place of the key `key_id` for the same
        `plan` has tried its claim, so a repeat of that apply refused at the limit answers its change (`_repeat`),
        never "limit reached" for a change about to be saved. Waits on that apply's own completion (`settle`, which
        `WorkspaceApplies.apply` calls once its claim is tried, whatever happens, a few in-memory steps after its
        reservation), never on a time; returns at once when no unsettled place holds that plan."""
        with self._lock:
            holder = next((t for t in self._times.get(key_id, ()) if t.plan == plan and not t.claimed.is_set()), None)
        if holder is not None:
            holder.claimed.wait()

    def held(self) -> Mapping[str, int]:
        """How many changes each key has in the window as last trimmed (the tests' look at the bound)."""
        with self._lock:
            return {k: len(v) for k, v in self._times.items()}

    def _trim(self, now: float) -> None:
        """Inside the lock: the times of the window only, of the keys the list admits only (INV-10)."""
        oldest = now - WINDOW_S
        kept: dict[str, list[Reservation]] = {}
        for key_id, times in self._times.items():
            left = [t for t in times if t.at > oldest]
            if left and self._in_force(key_id) is not None:
                kept[key_id] = left
        self._times = kept
