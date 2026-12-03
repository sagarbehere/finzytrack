"""The workspace gate's rule as a value: served, or the refusal (ADR-0018, ADR-0063; INV-28).

The gate's answer (`app.workspaces.access.Access`) for the key a request names becomes the admitted key or the
refusal. The HTTP edge asks it before anything of a route runs (`app.api.workspace.GatedRoute`); the dispatcher asks
it again for every operation, before the run and after it (S0204: a read that ended after its workspace's open ended
is refused). Pure: no I/O, no wait.
"""

from __future__ import annotations

from app.platform.errors import ErrorCode, WorkspaceNotOpenDetails, error
from app.workspaces.access import Access, NotOpen, Open, Unknown, WorkspaceKey

__all__ = ["GateAnsweredForAnotherWorkspace", "served"]


class GateAnsweredForAnotherWorkspace(RuntimeError):
    """The gate answered "open" for a key other than the one the request named."""


def served(access: Access, ws: str) -> WorkspaceKey:
    """The key `ws` when the gate's answer `access` serves it; else raises the refusal: not registered is
    `WORKSPACE_UNKNOWN`; registered but not open, or a switch closing it, is `WORKSPACE_NOT_OPEN {open_workspace,
    switching}` (never redirected to the open one). An "open" for another key is a bug, answered `INTERNAL`."""
    match access:
        case Open(key=key) if key == ws:
            return key
        case Open():
            raise GateAnsweredForAnotherWorkspace
        case Unknown():
            raise error(ErrorCode.WORKSPACE_UNKNOWN)
        case NotOpen(open_workspace=open_key, switching=switching):
            raise error(ErrorCode.WORKSPACE_NOT_OPEN, WorkspaceNotOpenDetails(open_key, switching))
