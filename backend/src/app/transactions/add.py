"""`transactions.add`, the first `propose` operation (S0236, BL-0400; `design/specs/shared-layer.md` §2.4, §2.7;
ADR-0073 decisions 1 and 2: the operation first, its MCP tool from the same declaration).

It plans adding one transaction and answers a `Proposal` (`app.ops.proposal`); it writes nothing (INV-13): the plan is
kept in the bounded `PlanStore`, and only `changes.apply` naming it may save it (S-W1b). In order, on one generation:

1. **The input's shape** (`AddTransaction`, refused `VALIDATION_FAILED` at the field): a real date; the flag `*`
   (default) or `!`; payee (optional) and narration; tags and links, each once; 2 or more postings, each a non-empty
   account with an amount and its commodity, or neither, at most one without; an amount in plain notation, at most 64
   digits, never a negative zero (`app.ops.fields.AmountInput`). No count of postings, tags or links and no length of
   a text or a name (the owner's Q3, 2026-12-10, "Remove all four (Recommended)"; BL-0493, S1021): the local API's
   1 MiB request guard is the only bound before Beancount's own rules (a text near it costs a few seconds per
   preview: Beancount's lexer takes time with the square of one string's length, S1021 D4; an add whose every
   posting draws its own Beancount error costs time and mirror bytes in proportion to its postings, never their
   square: S1022). The engine's producer (`ledger_engine.ledger.core.txn_add`, an adapter over the engine's one
   transaction builder `txn_build` since S1021) holds these rules and more (Beancount reading the text back as the
   request, each amount as written, the invisible-character and NFC rules for names) and is the authority; its
   refusal of a request is answered `VALIDATION_FAILED` too (`app.platform.engine_jobs.preview.refusal_of`).
2. **The accounts (INV-15)**: every posting's account must be one the ledger declares (an `open`, the mirror's
   `m_accounts`, which holds what a plugin such as `auto_accounts` opens) in the generation the call pinned
   (`OpContext.read()`), compared exactly (`app.ops.declared.require_declared`, the one check every propose calls
   since S1013); else
   `ACCOUNT_UNKNOWN {accounts}` and nothing is planned. Finzytrack never creates an account here. Whether an account is
   open on the date, and whether the transaction balances, is accounting: Beancount's error, listed in the answer's
   `new_errors` to acknowledge, never a refusal (ADR-0067).
3. **The plan**: an agent's or the assistant's propose first takes the one AI preview slot, else `BUSY` at once
   (S0236 round 1, SR-F1: the window's jobs wait behind at most one AI preview); then the engine's preview of `txn.add`
   on that same generation's number
   (`WorkspaceContainer.preview`, `app.workspaces.writes.WorkspacePreviews`); a publish in between is the engine's
   `stale` (`WORKSPACE_NOT_READY`, try again), so the accounts checked are the accounts of the ledger planned on.
4. **The answer** (`proposal_of`): the kept plan's id and hash, the summary in Finzytrack's own words (`describe`: no
   ledger text, so an agent reads nothing injected there), `net_effect`, the added entry, the diff hunks per file
   (`app.workspaces.diff`), the new errors (`ack_required` exactly when there is one), the reconciled balances it
   breaks (S0239: `app.ops.guard`, run on the pinned generation, the preview's baseline, before the plan is kept, so
   the plan's hash binds them), the large-file tip, and `expires_at`. The answer's `ledger_version` is the pinned
   generation's.

**Stated limits.** A caller that leaves before the answer does not stop the engine's job; its plan is kept unused until
it expires (shared-layer §2.4). The store holds a few plans for every caller together (`PlanPolicy.max_plans`): an
agent's proposals can let the window's older plans go (per-caller quotas are S-W1b's, shared-layer §2.4 item 2). An
account declared in NFD (or with any character the names' rule refuses) cannot be posted to through this operation
(refuse first, IMP-0075).
"""

from __future__ import annotations

from typing import Final, Literal, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from app.domain.errors import DomainError
from app.ops.context import OpContext
from app.ops.declared import require_declared
from app.ops.fields import MAX_REASON, AmountInput, CivilDateInput
from app.ops.guard import account_kinds, breaks_reconciled
from app.ops.op import Op, WrongTool
from app.ops.proposal import Proposal, proposal_from
from app.platform.callers import is_ai_caller
from app.platform.errors import ErrorCode, error
from app.platform.plans import Binding
from app.workspaces.writes import Previewed

__all__ = ["ADD", "AddTransaction", "PostingInput", "describe", "proposal_of"]

NAME: Final = "transactions.add"
VERSION: Final = 1
MUTATOR: Final = "txn.add"


class PostingInput(BaseModel, frozen=True, extra="forbid"):
    """One posting: the account, and the amount with its commodity, or neither (Beancount fills in the amount)."""

    account: str = Field(min_length=1)
    amount: AmountInput | None = None
    commodity: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _together(self) -> Self:
        if (self.amount is None) != (self.commodity is None):
            msg = "a posting has an amount with its commodity, or neither"
            raise ValueError(msg)
        return self


class AddTransaction(BaseModel, frozen=True, extra="forbid"):
    """One transaction to add (the module's docstring, step 1). Example: a 45.00 USD dinner paid by card,
    `{date: "2026-12-03", payee: "Corner Bistro", narration: "Dinner", postings: [{account: "Expenses:Food", amount:
    "45.00", commodity: "USD"}, {account: "Liabilities:Card"}]}`."""

    date: CivilDateInput
    flag: Literal["*", "!"] = "*"
    payee: str | None = None
    narration: str
    tags: list[str] = Field(default_factory=list[str])
    links: list[str] = Field(default_factory=list[str])
    postings: list[PostingInput] = Field(min_length=2)
    reason: str | None = Field(default=None, max_length=MAX_REASON)
    """Why the change is proposed, in the caller's words (an agent: the user's request; S0238). Untrusted text, never
    sent to the engine: bound into the plan's preview hash and kept in the activity trail (shared-layer §2.4 item 2)."""

    @field_validator("tags", "links")
    @classmethod
    def _once(cls, names: list[str]) -> list[str]:
        if len(set(names)) != len(names):
            msg = "each is given once"
            raise ValueError(msg)
        return names

    @field_validator("postings")
    @classmethod
    def _one_left_out(cls, postings: list[PostingInput]) -> list[PostingInput]:
        if sum(1 for p in postings if p.amount is None) > 1:
            msg = "at most one posting may leave its amount out"
            raise ValueError(msg)
        return postings


def engine_request(inp: AddTransaction) -> dict[str, object]:
    """The `txn.add` producer's request (`txn_add`'s docstring): every key present, the amounts as written."""
    return {
        "date": inp.date,
        "flag": inp.flag,
        "payee": inp.payee,
        "narration": inp.narration,
        "tags": list(inp.tags),
        "links": list(inp.links),
        "postings": [{"account": p.account, "amount": p.amount, "commodity": p.commodity} for p in inp.postings],
    }


def describe(inp: AddTransaction) -> str:
    """The plain-language summary, from the input and in Finzytrack's own words only (shared-layer §2.1: "never from an
    LLM"): no payee, narration or account, which are the caller's or the ledger's text."""
    return f"Add 1 transaction dated {inp.date} with {len(inp.postings)} postings."


def proposal_of(kept: Previewed, inp: AddTransaction) -> Proposal:
    """The answer for a kept plan (the module's docstring, step 4; `app.ops.proposal.proposal_from`). `ValueError`
    when it lists an entry it does not add (protocol v6, S0268; `txn.add` only adds, so such an entry is a bug of ours,
    never shown as an addition), or as `proposal_from`."""
    if any(e.change != "added" for e in kept.entries or ()):
        msg = "an added transaction's plan lists an entry it does not add"
        raise ValueError(msg)
    return proposal_from(kept, describe(inp))


def add(ctx: OpContext, inp: AddTransaction) -> Proposal:
    pinned = ctx.read()
    require_declared(pinned.reader, (p.account for p in inp.postings))  # INV-15's one check (S1013)
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    binding = Binding(op=f"{NAME}@{VERSION}", proposer=ctx.caller, reason=inp.reason, summary=describe(inp))
    reader = pinned.reader
    kept = ctx.ws.preview(
        generation,
        MUTATOR,
        engine_request(inp),
        ai=is_ai_caller(ctx.caller),
        binding=binding,
        guard=lambda errors: breaks_reconciled(errors, reader.passed_assertions),  # the pinned generation's (S0239)
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
    )
    if isinstance(kept, DomainError):
        raise kept
    return proposal_of(kept, inp)


EDITS: Final = frozenset({"id", "transaction_id", "content_hash", "key_digest", "target"})
"""S0333 (shared-layer §4.6 item 2): an add whose input has one of these keys names an existing transaction (the
identity fields `transactions.list` answers, or an edit's target), so the caller wanted to change one:
`EDIT_SENT_TO_ADD`, whose next step says what to do, before the input is validated."""


ADD = Op(
    name=NAME,
    version=VERSION,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose adding one transaction. Nothing is written: the answer is a plan with its diff, net effect and any "
        "new ledger errors. changes_apply applies it by naming plan_id and preview_hash."
    ),
    input=AddTransaction,
    output=Proposal,
    errors=(
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.WORKSPACE_NOT_READY,
        ErrorCode.WRITES_PAUSED,
        ErrorCode.LEDGER_CHANGING,
        ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
        ErrorCode.WRITE_REFUSED_CHECK_FAILED,
        ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
        ErrorCode.LEDGER_FILE_TOO_LARGE,
        ErrorCode.CHANGE_TOO_LARGE,
        ErrorCode.ENGINE_QUEUE_FULL,
        ErrorCode.ENGINE_STOPPED,
        ErrorCode.ENGINE_UNAVAILABLE,
        ErrorCode.JOB_CANCELLED,
        ErrorCode.BUSY,
        ErrorCode.EDIT_SENT_TO_ADD,
    ),
    run=add,
    use_for=("txn.add",),
    not_for=("txn.change",),
    wrong_tool=(WrongTool(EDITS, ErrorCode.EDIT_SENT_TO_ADD, "txn.change"),),
)
