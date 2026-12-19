"""Who proposed or applied a change, as the changes operations answer it (S0238; moved here in S0267 so that
`changes.propose_undo`'s answer shares it)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.ops.fields import Untrusted
from app.platform.plans import PlanCaller

__all__ = ["Party", "party_of"]


class Party(BaseModel, frozen=True, extra="forbid"):
    """Who proposed or applied a change: the window, an outside AI app or the assistant, with its name and its
    conversation, if any. An AI app's name is its key's at the change (S1006, K1c; before keys, the name it claimed),
    and `key` the key's id: who it is, whatever its name (`changes.list`'s `key` filter finds its changes)."""

    kind: Literal["window", "agent", "assistant"]
    client: Untrusted | None
    conversation: Untrusted | None
    key: str | None = Field(
        description="An AI app's key id (who it is, whatever its name; changes.list's key filter). null: the window, "
        "the assistant, or a change recorded before keys.",
    )


def party_of(c: PlanCaller) -> Party:
    return Party(kind=c.kind, client=c.client, conversation=c.conversation, key=c.key)
