"""The answer of a `propose` operation (`design/specs/shared-layer.md` §2.4 item 3; S0228, S0230; answered since S0236
by `transactions.add`).

A `Proposal` says what a plan the server keeps would do, and nothing changes until `changes.apply` names `plan_id` and
`preview_hash` (INV-13; `changes.apply` is S-W1b). Every field is the kept plan's, made by the engine (protocol v3,
S0235): `net_effect` (each balance it moves), `entries` (the transactions it adds), `diff` (per-file hunks from its
splices, `app.workspaces.diff`), `new_errors` (Beancount's errors the change adds, and Finzytrack's own advice on
it, each marked `advice`, S2000: advice, never a block, ADR-0067, acknowledged to save anyway, so `ack_required` is
true exactly when there is one).

`entries` (S0230; §2.4 item 1): every entry the plan adds, changes or removes. It is the source of the review's entry
table (D2) and of "find the change that wrote this row" (D3): `key_digest` is the entry's key digest
(`entry_keys.digest`), `content_hash` the mirror's transaction hash (`surface.toml`; null when no one loaded
transaction stands at the entry's place: a plugin dropped or copied it), so a row on any screen finds its change. A
changed entry carries in `old` only the fields that changed (the others null). Since protocol v6 (S0268; mapped here
since S0267, BL-0474) each entry's `change` is the engine's: an undo lists the transaction it takes out as `removed`
(as the ledger booked it) and the one it puts back as `added`. No operation answered here plans a `changed` entry
yet: one is refused as a bug of ours until `EntryOld` carries what the trail's old values carry (BL-0473, M4's
`txn.edit`). `entries` is null when the engine lists none: exact or absent, never partial (a plan that touches an
entry that is not a transaction, BL-0475, or a list the change's record could not hold, S0268).

Every ledger text (an account name, a payee, a narration, a tag, a link, an error's message, a file's path or its
hunks) is `UntrustedText` (INV-09), as in `accounts.list` and `transactions.list`, so the MCP adapter wraps it for
agents; amounts are `Money` (INV-06), dates `CivilDate` (INV-07): the shared fields of `app.ops.fields` (S0236 folds
this module's own copies into them).

`breaks_reconciled` (S0239; the reconciled-balance guard, §3.4, `app.ops.guard`): the balance assertions that passed
before the change and fail after it, each with the numbers the review shows ("Checking at the end of 2026-11-30: the
statement says 4,210.00 (your ledger agreed); after this change your ledger has 4,150.00: to agree, it would need +60.00
EUR"; shared-layer §3.4, S-U2 as amended by S0306). Each is also a new error,
whose key the apply must acknowledge, so `ack_required` is true whenever the list is not empty. No direction is read
from the account's kind (S0306, BL-0520, MR14): the window words the gap from the figures, the same for every kind.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.ops.fields import CivilDate, Money, Untrusted
from app.platform.engine_jobs.save_text import large_file_tip
from app.workspaces.diff import hunks
from app.workspaces.writes import Previewed

__all__ = [
    "BrokenBalanceItem",
    "EntryOld",
    "EntryPosting",
    "FileDiff",
    "NetEffect",
    "NewLedgerError",
    "Proposal",
    "ProposalEntry",
    "proposal_from",
]


class NetEffect(BaseModel, frozen=True, extra="forbid"):
    """How much one account's balance in one commodity changes if the plan is applied (computed in the engine with
    `Decimal`, §2.4 item 1). Example: a 45.00 USD dinner paid by card is `Expenses:Food +45.00 USD` and
    `Liabilities:Card -45.00 USD`."""

    account: Untrusted
    commodity: str
    delta: Money


class EntryPosting(BaseModel, frozen=True, extra="forbid"):
    """One posting of an entry, as the review's table shows it: the units amount as the ledger's text (INV-06), as
    Beancount booked it (an amount left out shows the amount it filled in); both null when the posting has none."""

    account: Untrusted
    amount: Money | None
    commodity: str | None


class EntryOld(BaseModel, frozen=True, extra="forbid"):
    """A changed entry's earlier values: only the fields that changed are set; the others are null (every field is
    named: an answer's model carries no defaults, ADR-0038 amendment)."""

    date: CivilDate | None
    flag: str | None
    payee: Untrusted | None
    narration: Untrusted | None
    postings: list[EntryPosting] | None


class ProposalEntry(BaseModel, frozen=True, extra="forbid"):
    """One entry the plan adds, changes or removes (the module's docstring). Example: adding a 45.00 USD dinner paid by
    card is `{change: added, flag: *, payee: "Corner Bistro", narration: "Dinner", postings: [Expenses:Food 45.00 USD,
    Liabilities:Card -45.00 USD], old: null, date: 2026-12-03}`."""

    change: Literal["added", "changed", "removed"]
    key_digest: str
    content_hash: str | None
    date: CivilDate
    flag: str
    payee: Untrusted | None
    narration: Untrusted
    tags: list[Untrusted]
    links: list[Untrusted]
    postings: list[EntryPosting]
    old: EntryOld | None


class FileDiff(BaseModel, frozen=True, extra="forbid"):
    """One ledger file's change: its path, and unified-diff hunks derived from the plan's splices (each hunk one
    string, its `@@ -a,b +c,d @@` header line then its lines, as `diff -u` writes them)."""

    path: Untrusted
    hunks: list[Untrusted]


class NewLedgerError(BaseModel, frozen=True, extra="forbid"):
    """What a save must acknowledge (ADR-0067: never a block), keyed for the acknowledgement: either a ledger error the
    plan would add (`advice` false: Beancount's type and message), or Finzytrack's own advice on the plan (`advice`
    true, S2000: the ledger gets no error; its type is Finzytrack's, `BalanceCheckExists` "this account already has a
    check of that commodity at the end of that day", `PadFillsMore` "the pad also fills a commodity or an account the
    check does not name"), and the account and date of the entry it names when that entry has them (a balance
    assertion does; a transaction names no one account: null)."""

    key: str
    type: str
    message: Untrusted
    account: Untrusted | None
    date: CivilDate | None
    advice: bool


class BrokenBalanceItem(BaseModel, frozen=True, extra="forbid"):
    """A balance assertion that passed before the change and fails after it (§3.4): the key of its new error (to
    acknowledge), the assertion's account, date and commodity, `expected` (the assertion's amount: what the statement
    said, which the books matched), `actual` (the balance after the change, as Beancount computes it: the account and
    its sub-accounts at the start of that day) and `off_by` (`actual - expected`). Example: `{account:
    Assets:Checking, commodity: EUR, expected: 4210.00, actual: 4150.00, off_by: -60.00, date: 2026-11-30}`. The three
    amounts are null together when Beancount's 28 digits may have rounded them (S0239 round 1): the assertion is listed
    with no numbers, never rounded ones. The account and commodity are the ledger's text (untrusted, INV-09)."""

    key: str
    account: Untrusted
    date: CivilDate
    commodity: Untrusted
    expected: Money | None
    actual: Money | None
    off_by: Money | None


class Proposal(BaseModel, frozen=True, extra="forbid"):
    """A plan the server keeps (the module's docstring): nothing changes until `changes.apply` names `plan_id` and
    `preview_hash`. `summary` is Finzytrack's own words (no ledger text); a warning may name a ledger file (untrusted);
    `expires_at` is the latest the plan is kept (the store's time to live; newer plans can let it go sooner, INV-10)."""

    plan_id: str
    preview_hash: str
    summary: str
    net_effect: list[NetEffect]
    entries: list[ProposalEntry] | None
    diff: list[FileDiff]
    new_errors: list[NewLedgerError]
    ack_required: bool
    breaks_reconciled: list[BrokenBalanceItem]
    warnings: list[Untrusted]
    expires_at: datetime


def proposal_from(kept: Previewed, summary: str) -> Proposal:
    """The answer for a kept plan, with `summary` in Finzytrack's own words (S0236's `transactions.add`, shared since
    S0267 with `changes.propose_undo`): every field the plan's (the module's docstring), each entry with the engine's
    `change` (protocol v6). `ValueError` when the plan's splices do not hold together with its files, or it lists a
    `changed` entry (BL-0473): a bug of ours, no diff or entry is shown that is not the plan's."""
    if kept.expires_at is None:
        msg = "a kept plan has its expiry"
        raise ValueError(msg)
    if kept.breaks_reconciled is None:  # a plan made with no guard is never shown as "breaks nothing" (S0239)
        msg = "a proposed plan carries the reconciled-balance guard's list"
        raise ValueError(msg)
    if any(e.change == "changed" for e in kept.entries or ()):  # BL-0473: `EntryOld` cannot show it faithfully yet
        msg = "a proposed plan lists a changed entry, which no operation answered here plans yet"
        raise ValueError(msg)
    tip = large_file_tip(kept.large_files)
    return Proposal(
        plan_id=kept.plan_id,
        preview_hash=kept.preview_hash,
        summary=summary,
        net_effect=[NetEffect(account=d.account, commodity=d.commodity, delta=d.delta) for d in kept.net_effect],
        entries=None
        if kept.entries is None
        else [
            ProposalEntry(
                change=e.change,
                key_digest=e.key_digest,
                content_hash=e.content_hash,
                date=e.date,
                flag=e.flag,
                payee=e.payee,
                narration=e.narration,
                tags=list(e.tags),
                links=list(e.links),
                postings=[EntryPosting(account=p.account, amount=p.amount, commodity=p.commodity) for p in e.postings],
                old=None,
            )
            for e in kept.entries
        ],
        diff=[
            FileDiff(path=f.path, hunks=hunks(f.text, splices))
            for f, splices in zip(kept.files, kept.splices, strict=True)
        ],
        new_errors=[
            NewLedgerError(key=e.key, type=e.type, message=e.message, account=e.account, date=e.date, advice=e.advice)
            for e in kept.new_errors
        ],
        ack_required=bool(kept.new_errors),
        breaks_reconciled=[
            BrokenBalanceItem(
                key=b.key,
                account=b.account,
                date=b.date,
                commodity=b.commodity,
                expected=b.expected,
                actual=b.actual,
                off_by=b.off_by,
            )
            for b in kept.breaks_reconciled
        ],
        warnings=[] if tip is None else [tip],
        expires_at=kept.expires_at,
    )
