"""The scope declaration every operation carries (ADR-0038: `x-ft-scope`, `x-ft-writes`; ADR-0018).

`x-ft-scope` says what the operation reads: `app` (app-level state; never under `/api/w/{ws}/`), or, for a workspace
route, `config` (the workspace's tool state), `ledger` (the ledger, through the mirror or the engine) or `trail` (the
workspace's change log, Activity; S1057, BL-1043: such a read also pins a ledger read, so its answer carries the ledger
version). `x-ft-writes` says what a successful call changes: `ledger` (a save: the ledger and its record in the log),
`config`, `trail` (the change log only: Mark as reviewed, Set aside) or `none`; the frontend's query keys and its one
refresh after a write (`frontend/src/api/afterWrite.ts`) are generated from both (ARCHITECTURE.md §3.2, §4.1; ADR-0037
amendment of 2026-12-29). Only a workspace route reads or writes a ledger or a change log.
"""

from __future__ import annotations

from typing import Literal

type Scope = Literal["app", "config", "ledger", "trail"]
type Writes = Literal["ledger", "config", "trail", "none"]

SCOPES = frozenset({"app", "config", "ledger", "trail"})  # the values of `Scope` (a test holds them equal)
WRITES = frozenset({"ledger", "config", "trail", "none"})  # the values of `Writes`


class LedgerWriteFromAppScope(ValueError):
    """Only a workspace route can write a ledger or its change log: both belong to the workspace named in the path."""


def declare(scope: Scope, writes: Writes = "none") -> dict[str, str]:
    """The `openapi_extra` of a route: `@router.get(path, openapi_extra=declare("ledger"))`."""
    if scope == "app" and writes in ("ledger", "trail"):
        raise LedgerWriteFromAppScope(writes)
    return {"x-ft-scope": scope, "x-ft-writes": writes}
