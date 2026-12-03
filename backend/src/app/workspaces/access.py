"""Whether a request naming a workspace may be served: the open-workspace gate's answer (ADR-0018, ADR-0063; INV-28).

An instance has at most one open workspace (INV-31). A request names its workspace by registry key in the path; the
gate answers for that key alone, from the caller's own registry, and the API edge (`app.api.workspace`) turns the
answer into a served request or a refusal. No request finds its target from this state: the gate only says yes or
why not, it never names another workspace to serve instead.

`access` must not do I/O or wait: it reads the registry and the open-workspace record, both in memory. The product's
gate is `app.workspaces.open_workspace.OpenWorkspace` (S0179) over the workspace registry
(`app.workspaces.registry.WorkspaceRegistry`, S0182). `NoWorkspaces` is the answer of an instance with no registered
workspace and no record, for tests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.workspaces.format.registry import WorkspaceKey

__all__ = ["Access", "Current", "NoWorkspaces", "NotOpen", "Open", "Unknown", "WorkspaceAccess", "WorkspaceKey"]


@dataclass(frozen=True, slots=True)
class Open:
    """The workspace is the open one and can serve: the request is served in it."""

    key: WorkspaceKey


@dataclass(frozen=True, slots=True)
class Unknown:
    """No workspace with this key is registered: `404 WORKSPACE_UNKNOWN`."""


@dataclass(frozen=True, slots=True)
class NotOpen:
    """Registered, but not the open one, or a switch is closing it: `409 WORKSPACE_NOT_OPEN` (ADR-0063)."""

    open_workspace: WorkspaceKey | None
    switching: bool


type Access = Open | Unknown | NotOpen
"""No "not ready" answer since S0205 (owner, 2026-12-01: "W1: refuse the open (Recommended)"; ADR-0015 amendment): an
open whose mirror could not be published is refused, so the open workspace is always served. `WORKSPACE_NOT_READY
{WARMING}` is the save's and the preview's own answer while the published generation is stale (publish.md §7)."""


@dataclass(frozen=True, slots=True)
class Current:
    """The instance's open workspace (`key`; None: none is) and whether a switch or an open is under way
    (`switching`): what an agent asks first (`workspaces.current`, S0228; shared-layer §4.2). It names a workspace to
    address, never one a request is served in instead of the one it names (ADR-0018). During the boot's own open the
    record alone answers `switching` False; the user container asks the boot too (`app.boot.sequence.current_workspace`,
    BL-0385, S0230)."""

    key: WorkspaceKey | None
    switching: bool


class WorkspaceAccess(Protocol):
    def access(self, key: str) -> Access: ...


class NoWorkspaces:
    """The gate of an instance with no registered workspace (tests; the product's is `OpenWorkspace`, S0179)."""

    __slots__ = ()  # stateless: kept for the process's life, so it holds nothing (INV-10, S0093)

    def access(self, key: str) -> Access:
        return Unknown()
