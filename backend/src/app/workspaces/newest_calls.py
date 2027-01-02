"""Which call of an operation is a caller's newest (`Op.newest_only`; A-import B.4 "A superseded rules.try", T7; S1537).

`note(key)` is asked on the event loop when the dispatcher takes a call in, before any worker thread starts, so the
order is the order the server took the calls in, never the order their threads happen to run. It answers the call's own
question, `replaced()`: has a call with the same key been taken in since? The key is the operation and who calls
(`Caller.identity`), so another caller's call replaces nothing.

**Bound and eviction** (INV-10; `app.platform.state_registry`): one weakly held mark per operation and caller with a
call at work. The call's own question holds its mark; when the call ends the mark goes, and its entry with it. An older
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
        self._newest: WeakValueDictionary[tuple[str | None, ...], _Mark] = WeakValueDictionary()

    def note(self, key: tuple[str | None, ...]) -> Callable[[], bool]:
        mark = _Mark()
        self._newest[key] = mark
        return lambda: self._newest.get(key) is not mark

    def __len__(self) -> int:
        return len(self._newest)
