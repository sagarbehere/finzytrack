"""The answer of a `propose` operation, as a shape (`design/specs/shared-layer.md` §2.4 item 3; S0228).

Shape only: no operation answers it yet and no route exports it. The propose path that fills it (protocol v3's
splices, `net_effect` and `entries`; the plan store's new fields; the guard's `breaks_reconciled`) is S-W1 (BL-0013),
which may change these fields before the first propose operation exports them.

`entries` (S0230; §2.4 item 1): every entry the plan adds, changes or removes, made in the engine from the
`IntendedChange`. It is the source of the review's entry table (D2) and of "find the change that wrote this row" (D3):
`key_digest` is the entry's key digest (`entry_keys.digest`), `content_hash` the mirror's transaction hash
(`surface.toml`), so a row on any screen finds its change. A changed entry carries in `old` only the fields that
changed (the others null), which the table shows struck through over the new values.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel

from app.ops.envelope import ft_type

__all__ = ["EntryOld", "EntryPosting", "FileDiff", "NetEffect", "NewLedgerError", "Proposal", "ProposalEntry"]


class NetEffect(BaseModel, frozen=True):
    """How much one account's balance in one commodity changes if the plan is applied (computed in the engine with
    `Decimal`, §2.4 item 1). Example: a 45.00 USD dinner paid by card is `Expenses:Food +45.00 USD` and
    `Liabilities:Card -45.00 USD`."""

    account: Annotated[str, ft_type("AccountName")]
    commodity: str
    delta: Annotated[str, ft_type("Money")]


class EntryPosting(BaseModel, frozen=True, extra="forbid"):
    """One posting of an entry, as the review's table shows it: the units amount as the ledger's text (INV-06)."""

    account: Annotated[str, ft_type("AccountName")]
    amount: Annotated[str, ft_type("Money")]
    commodity: str


class EntryOld(BaseModel, frozen=True, extra="forbid"):
    """A changed entry's earlier values: only the fields that changed are set; the others are null (every field is
    named: an answer's model carries no defaults, ADR-0038 amendment)."""

    date: Annotated[str | None, ft_type("CivilDate")]
    flag: str | None
    payee: Annotated[str | None, ft_type("UntrustedText")]
    narration: Annotated[str | None, ft_type("UntrustedText")]
    postings: list[EntryPosting] | None


class ProposalEntry(BaseModel, frozen=True, extra="forbid"):
    """One entry the plan adds, changes or removes (the module's docstring). Example: adding a 45.00 USD dinner paid by
    card is `{change: added, date: 2026-12-03, flag: *, payee: "Corner Bistro", narration: "Dinner", postings:
    [Expenses:Food 45.00 USD, Liabilities:Card -45.00 USD], old: null}`."""

    change: Literal["added", "changed", "removed"]
    key_digest: str
    content_hash: str
    date: Annotated[str, ft_type("CivilDate")]
    flag: str
    payee: Annotated[str | None, ft_type("UntrustedText")]
    narration: Annotated[str, ft_type("UntrustedText")]
    postings: list[EntryPosting]
    old: EntryOld | None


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
    entries: list[ProposalEntry]
    diff: list[FileDiff]
    new_errors: list[NewLedgerError]
    ack_required: bool
    warnings: list[str]
    breaks_reconciled: list[str]
    expires_at: str
