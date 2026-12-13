"""The open workspace's session queues: one queue per staged session (A-import B.2 "Concurrency", T7, JB-3;
shared-layer §2.8; S0307).

Calls on one session run one at a time, in arrival order: each awaits its turn on the event loop (an
`asyncio.Lock`, which wakes its waiters first come, first served), so **a waiting call holds no worker thread** and a
burst of cell edits parks none. A call names its keys (`stage_keys`): the session's, and for a call that adds to its
owner's count (a create) the owner's creation key, so two creates of one caller cannot both
pass its bound. Keys are taken in sorted order, so two calls never wait on each other.

**A caller that leaves** (T7): the call's turn and run are a task of their own, which the caller only awaits
(shielded), so a call already queued still runs to its end and is applied; the session is the record, and a retry
with the same `request_id` gets its answer.

**Bound and eviction** (INV-10; `app.platform.state_registry`): one entry per key with a call queued or running, and
one task per such call: an entry is removed when its last call ends (the next call makes it again). The map is the
app's, given to every open's container and keyed by workspace (S0307 fix round 1, RT-2), so it outlives an open; it
is bounded by the calls in flight, not by the sessions or the opens.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable

__all__ = ["SessionQueues", "creation_key", "session_key"]


def session_key(family: str, session_id: str) -> str:
    return f"{family}:s:{session_id}"


def creation_key(family: str, kind: str, client: str | None) -> str:
    """The key of an owner's count (`app.platform.staged.count_key`): the window, or an AI caller's claimed client."""
    return f"{family}:n:{kind}:{client or ''}"


class _Entry:
    __slots__ = ("calls", "lock")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.calls = 0


class SessionQueues:
    """The queue map (the module's docstring). Used only on the event loop's thread."""

    __slots__ = ("_entries", "_running")

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._running: set[asyncio.Future[object]] = set()

    def keys(self) -> frozenset[str]:
        """The keys with a call queued or running (tests and the state scan)."""
        return frozenset(self._entries)

    async def run[T](self, keys: Iterable[str], work: Callable[[], Awaitable[T]]) -> T:
        """`work` run in its turn on every key; the caller awaits it shielded (a caller that leaves, above)."""
        task: asyncio.Future[T] = asyncio.ensure_future(self._turn(sorted(set(keys)), work))
        self._running.add(task)  # pyright: ignore[reportArgumentType]
        task.add_done_callback(self._running.discard)
        return await asyncio.shield(task)

    async def _turn[T](self, keys: list[str], work: Callable[[], Awaitable[T]]) -> T:
        counted: list[tuple[str, _Entry]] = []
        acquired: list[_Entry] = []
        try:
            for key in keys:
                entry = self._entries.get(key)
                if entry is None:
                    entry = self._entries[key] = _Entry()
                entry.calls += 1
                counted.append((key, entry))
                await entry.lock.acquire()
                acquired.append(entry)
            return await work()
        finally:
            for entry in reversed(acquired):
                entry.lock.release()
            for key, entry in counted:
                entry.calls -= 1
                if entry.calls == 0 and self._entries.get(key) is entry:
                    del self._entries[key]
