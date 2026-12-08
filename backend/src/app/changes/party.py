"""Who proposed or applied a change, as the changes operations answer it (S0238; moved here in S0267 so that
`changes.propose_undo`'s answer shares it)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.ops.fields import Untrusted
from app.platform.plans import PlanCaller

__all__ = ["Party", "party_of"]


class Party(BaseModel, frozen=True, extra="forbid"):
    """Who proposed or applied a change: the window, an outside agent or the assistant, with its name as it claimed it
    and its conversation, if any."""

    kind: Literal["window", "agent", "assistant"]
    client: Untrusted | None
    conversation: Untrusted | None


def party_of(c: PlanCaller) -> Party:
    return Party(kind=c.kind, client=c.client, conversation=c.conversation)
