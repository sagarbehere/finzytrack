"""The answer of a `propose` operation, as a shape (`design/specs/shared-layer.md` §2.4 item 3; S0228).

Shape only: no operation answers it yet and no route exports it. The propose path that fills it (protocol v3's
splices, `net_effect` and `entries`; the plan store's new fields; the guard's `breaks_reconciled`) is S-W1 (BL-0013),
which may change these fields before the first propose operation exports them.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel

from app.ops.envelope import ft_type

__all__ = ["FileDiff", "NetEffect", "NewLedgerError", "Proposal"]


class NetEffect(BaseModel, frozen=True):
    """How much one account's balance in one commodity changes if the plan is applied (computed in the engine with
    `Decimal`, §2.4 item 1). Example: a 45.00 USD dinner paid by card is `Expenses:Food +45.00 USD` and
    `Liabilities:Card -45.00 USD`."""

    account: Annotated[str, ft_type("AccountName")]
    commodity: str
    delta: Annotated[str, ft_type("Money")]


class FileDiff(BaseModel, frozen=True):
    """One ledger file's change, as unified-diff hunks derived from the plan's splices."""

    path: Annotated[str, ft_type("UntrustedText")]
    hunks: list[Annotated[str, ft_type("UntrustedText")]]


class NewLedgerError(BaseModel, frozen=True):
    """A ledger error the plan would add (ADR-0067: advice, never a block), keyed for the acknowledgement."""

    key: str
    message: Annotated[str, ft_type("UntrustedText")]


class Proposal(BaseModel, frozen=True):
    """A plan the server keeps (§2.4 item 3): nothing changes until `changes.apply` names `plan_id` and
    `preview_hash`."""

    plan_id: str
    preview_hash: str
    summary: str
    net_effect: list[NetEffect]
    diff: list[FileDiff]
    new_errors: list[NewLedgerError]
    ack_required: bool
    warnings: list[str]
    breaks_reconciled: list[str]
    expires_at: str
