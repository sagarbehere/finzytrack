"""The kernel's answer book: a repeated `request_id` of a stage that keeps no answers of its own (shared-layer §2.8,
B-J13; S0307 fix round 1, F9: owner, 2026-12-12, "Add request_id (Recommended)": `changes.set_aside_damaged` and
`changes.mark_reviewed` take one like every stage, and a repeat answers the first result).

A stage on staged state keeps its answers with its state (the session store's answer files, `Op.own_answers`). Any
other stage is answered from this book: one entry per call key (the workspace, the caller, the operation, the
`request_id`), holding the digest of the call's request and its result once it has one. A repeat answers it without
running again; a repeat that comes while the first runs awaits the same result; a repeat whose request differs is
refused (`ReusedKey`, `REQUEST_ID_REUSED`; S0307 fix round 3, RT2-3); a call that failed leaves no entry, so its
retry runs.

**Bound and eviction** (INV-10; `app.platform.state_registry`): at most `MAX_ANSWERS` entries, the oldest going first.
One book for the app's run, shared by every open of every workspace (the slot's, as the session queues are), since a
retry may come after a switch away and back. **Stated limit:** it is memory only, so a repeat after the app restarted
runs again. Both stages that use it change nothing on a repeat by their effect (a moved record is not there to move
again; a marked change stays marked), so such a repeat answers what it finds (`moved: 0`), never a second effect.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable
from typing import Any, Final

__all__ = ["MAX_ANSWERS", "ReusedKey", "StageAnswers"]

MAX_ANSWERS: Final = 256
"""The most answers the book holds (a retry follows its lost answer within moments; 256 calls is far more)."""


class ReusedKey(Exception):
    """A call's key (its request id) was used before for another request (another body): nothing runs (RT2-3)."""


class StageAnswers:
    """The answer book (the module's docstring). Used only on the event loop's thread."""

    __slots__ = ("_entries",)

    def __init__(self) -> None:
        self._entries: OrderedDict[Hashable, tuple[str, asyncio.Future[Any]]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    async def once[T](self, key: Hashable, body: str, work: Callable[[], Awaitable[T]]) -> T:
        """`work`'s result for `key`: the first call's, run once (the module's docstring); `ReusedKey` when the first
        call's `body` (its request's digest) is another."""
        earlier = self._entries.get(key)
        if earlier is not None:
            first_body, first = earlier
            if first_body != body:
                raise ReusedKey
            return await asyncio.shield(first)
        task: asyncio.Future[T] = asyncio.ensure_future(work())
        self._entries[key] = (body, task)
        task.add_done_callback(lambda done: self._forget_failed(key, done))
        while len(self._entries) > MAX_ANSWERS:
            self._entries.popitem(last=False)
        return await asyncio.shield(task)

    def _forget_failed(self, key: Hashable, done: asyncio.Future[Any]) -> None:
        entry = self._entries.get(key)
        if (done.cancelled() or done.exception() is not None) and entry is not None and entry[1] is done:
            del self._entries[key]
