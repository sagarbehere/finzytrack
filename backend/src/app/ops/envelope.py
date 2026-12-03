"""The one envelope of every answer, as data (ADR-0038; ARCHITECTURE.md §4.1; `app.api.envelope` re-exports it).

It lives here, below the edge, because the operations dispatcher (`app.ops.dispatcher`) builds every operation's
answer itself, on the worker thread that ran it, for the HTTP edge and the MCP adapter alike (S0228;
`design/specs/shared-layer.md` §2.3). Response models carry no defaults, so every field is required in the generated
types (ADR-0038 amendment).
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

__all__ = ["Envelope", "Meta", "ft_type"]


def ft_type(name: str) -> object:
    """The `x-ft-type` annotation of an edge field (ADR-0038; ARCHITECTURE.md §4.1): the contract names the domain type
    the frontend brands it as (BL-0107; the frontend's brands and `decode.gen.ts` since S0206)."""
    return Field(json_schema_extra={"x-ft-type": name})


class Meta(BaseModel, frozen=True):
    request_id: str
    workspace_id: Annotated[str | None, ft_type("WorkspaceKey")]
    ledger_version: Annotated[str | None, ft_type("LedgerVersion")]
    config_version: str | None


class Envelope[T](BaseModel, frozen=True):
    data: T
    meta: Meta
