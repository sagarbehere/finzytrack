"""Which call of an operation is the window's newest (`Op.newest_only`; A-import B.4, T7; S1537).

`note(key)` is asked on the event loop when the dispatcher takes a call in, before any worker thread starts, so the
order is the order the server took the window's calls in, never the order their threads happen to run. It answers the
call's own question, `replaced()`: has a call with the same key been taken in since? The key is the operation's name.

**The window only.** Its editor shows one result, so a newer call says the older one's is not wanted. An AI app says no
such thing by calling twice: it may want both answers, two of its chats call under one key, and its calls pass a worker
thread before they are taken in, so their order here would be the threads'. Its calls are never noted; they are bounded
as every AI app's call is (`app.mcp.server.AGENT_CALLS`, 4 at once).

**Bound and eviction** (INV-10; `app.platform.state_registry`): one weakly held mark per operation with a window's call
at work. The call's own question holds its mark; when the call ends the mark goes, and its entry with it. An older
call that still works then finds no mark of its own, which is the same answer: it was replaced."""

from __future__ import annotations

from collections.abc import Callable
from weakref import WeakValueDictionary

__all__ = ["NewestCalls"]


class _Mark:
    __slots__ = ("__weakref__",)


class NewestCalls:
    """The newest call per key (the module's docstring), held by the workspace's container."""

    __slots__ = ("_newest",)

    def __init__(self) -> None:
        self._newest: WeakValueDictionary[str, _Mark] = WeakValueDictionary()

    def note(self, key: str) -> Callable[[], bool]:
        mark = _Mark()
        self._newest[key] = mark
        return lambda: self._newest.get(key) is not mark

    def __len__(self) -> int:
        return len(self._newest)
