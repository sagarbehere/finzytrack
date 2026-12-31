"""The open workspace's bounded cache of recipe checks (B-core B.3 "Which stages run where": list and get "read from a
bounded cache keyed by `(file sha256, catalog version)` and registered in the workspace's state registry"; INV-10,
INV-11; IMP-0146; S2505, BC4).

A value is what `dashboards.list` and `dashboards.get` read from one file's bytes (`app.recipes.usecases.store`): its
check, its id and title. The key is exact (the file's bytes and the catalog's version), so a hit gives the answer a
fresh check would; what a check answers by the machine's load is never put here (the store's rule).

**Bound and eviction** (`app.platform.state_registry`): at most `MAX_ENTRIES` values and `MAX_BYTES` of the recipes'
bytes they were read from and of the parts' own issues (a value's weight; its objects are a small multiple of it), the
least recently
used going first; a value heavier than `MAX_BYTES` alone is not kept. It lives in the open workspace's container, so a
switch drops it with the container. One lock; two calls that miss on one key both check (no single flight: a check
is bounded, and a list reads its files one at a time).
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Final

__all__ = ["MAX_BYTES", "MAX_ENTRIES", "RecipeCache"]

MAX_ENTRIES: Final = 512
"""The most checks kept: every file the folder may hold (256) and the shipped pack, so a list of a full folder of
small dashboards re-checks none of them (S2505 verifier F4); the bytes bound below is the one that binds first for
larger ones (a stated limit: past 8 MiB of recipes, each list re-checks some)."""
MAX_BYTES: Final = 8 * 1024 * 1024
"""The most recipe bytes the kept checks were read from (a recipe is at most 512 KiB; 0.3's largest is 45 KB)."""

type Key = tuple[str, str]


class RecipeCache:
    """The bounded map (the module's docstring)."""

    __slots__ = ("_bytes", "_entries", "_lock", "max_bytes", "max_entries")

    def __init__(self, max_entries: int = MAX_ENTRIES, max_bytes: int = MAX_BYTES) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._entries: OrderedDict[Key, tuple[object, int]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: Key) -> object | None:
        with self._lock:
            found = self._entries.get(key)
            if found is None:
                return None
            self._entries.move_to_end(key)
            return found[0]

    def put(self, key: Key, value: object, weight: int) -> None:
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._bytes -= old[1]
            if weight > self.max_bytes:
                return
            self._entries[key] = (value, weight)
            self._bytes += weight
            while len(self._entries) > self.max_entries or self._bytes > self.max_bytes:
                _, (_, gone) = self._entries.popitem(last=False)
                self._bytes -= gone

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    @property
    def weight(self) -> int:
        with self._lock:
            return self._bytes
