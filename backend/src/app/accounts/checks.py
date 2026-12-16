"""`reconcile.propose_check`: propose recording what a statement says an account held at the end of a day, one
`balance` check per commodity, with an optional `pad` (S2000; A-accounts AC4, B.2's Proposes row, B.4's `balance.add`
row, §2 "Add balance check…", Finance meaning 8; ADR-0028; shared-layer §2.4, §2.7).

TODO(BL-0600): the design places `reconcile.*` in `app.importing` (T12); like `reconcile.status` (`app.accounts.
reconcile`), this operation lives here until that move.

It plans and answers a `Proposal` (`app.ops.proposal`); it writes nothing (INV-13): the plan is kept in the bounded
`PlanStore`, and only `changes.apply` naming it may save it. In order, on one pinned generation:

1. **The input's shape** (`ProposeCheck`, refused `VALIDATION_FAILED` at the field): the account; `day_end`, the day
   whose end the check states (a real date with a next day); 1 to `MAX_AMOUNTS` amounts, each a number in plain
   notation (`app.ops.fields.AmountInput`) with its commodity, each commodity once; `pad_from` (optional); `reason`.
2. **The accounts (INV-15)**: `account` and `pad_from` must be accounts the ledger declares (an `open`, the mirror's
   `m_accounts`), compared exactly (`listing.known_accounts`); else `ACCOUNT_UNKNOWN {accounts}`. Nothing is opened
   here.
3. **Pad** (BL-0645, conventions §1; owner, 2026-12-13: "Not on security accounts (Recommended)", and 2026-12-16:
   "Refuse Pad for a security (Recommended)"): with `pad_from`, an account that holds or allows a security, or a
   parent above one (over the `open`s and the postings of the account and every account under it), or a check that
   names a security (`app.domain.securities.pad_refused`), is refused `PAD_NOT_OFFERED {why: holds_security}`:
   Beancount pads whatever its next check names, a security's units too, with no cost. A check without a pad is never
   refused for it (a brokerage's units are checked like money, MR2-1).
4. **The request** (`engine_request`): the check dated `day_end + 1` (ADR-0028: a `balance` states the balance at the
   start of its day; Finzytrack does the plus one, never the user); each number written with at least its
   commodity's scale (`app.domain.check_scale`, Finance meaning 8: `6992.5` EUR is written `6992.50`, `6992.505`
   kept, nothing rounded); a number the scale would take past the engine's 64 digits is refused at its field
   (`VALIDATION_FAILED`, `/amounts/<i>/number`; verifier V3); the pad's source or null. The engine's `balance.add`
   producer
   (`ledger_engine.ledger.core.balance_add`) writes the pad the day before and reads every text back with Beancount;
   its refusal of a request is answered `VALIDATION_FAILED` (`app.platform.engine_jobs.preview.refusal_of`).
5. **The plan**: an agent's or the assistant's propose takes the one AI preview slot, else `BUSY` (as
   `transactions.add`); the engine's preview of `balance.add` on the pinned generation, with the reconciled-balance
   guard (`app.ops.guard`: a pad, or a check placed between an older pad and the check it served, can make another
   check fail; S0239) and the account kinds (S0256).
6. **The answer**: the kept plan's Proposal with the summary in Finzytrack's own words (`describe`: no account or
   ledger text). Accounting is advice (ADR-0067): a check that does not agree, a pad that fills nothing, a check
   before the account opens are Beancount's errors in `new_errors`, to acknowledge, never refusals ("Save anyway"
   keeps a failing check as a reminder). **A second check of one account, commodity and day** (the account itself
   already has a `balance` of that commodity on the check's date, `CheckFacts.existing`), which Beancount accepts
   silently when it agrees, is Finzytrack's own advice (`advice`, type `BalanceCheckExists`): one new error per such
   commodity, bound into the plan (`Binding.advice`), so `ack_required` is true and the apply asks for its key (owner,
   2026-12-16: "Advice, 'Save anyway?' (Recommended)"; integrity blocks, accounting advises).

**Stated limits.** As `transactions.add`'s: a caller that leaves does not stop the engine's job; an account declared
in NFD cannot be checked through this operation (the engine's names rule; refuse first). A check of a parent no `open`
names is refused `ACCOUNT_UNKNOWN` (INV-15), though Beancount's own check would read it over the subtree.
"""

from __future__ import annotations

import datetime
import hashlib
from typing import Any, Final, Self

from pydantic import BaseModel, Field, field_validator

from app.domain.check_scale import at_scale, check_scale
from app.domain.errors import DomainError, Issue
from app.domain.securities import pad_refused
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import CheckFacts
from app.ops.context import OpContext, unavailable
from app.ops.fields import MAX_AMOUNT_DIGITS, AmountInput, CivilDateInput
from app.ops.guard import account_kinds, breaks_reconciled
from app.ops.op import Op
from app.ops.proposal import Proposal, proposal_from
from app.platform.engine import PreviewError
from app.platform.errors import AccountUnknownDetails, ErrorCode, PadNotOfferedDetails, error
from app.platform.plans import Binding
from app.workspaces.writes import Previewed

__all__ = ["MAX_AMOUNTS", "OPERATIONS", "PROPOSE_CHECK", "CheckAmount", "ProposeCheck", "describe", "engine_request"]

NAME: Final = "reconcile.propose_check"
VERSION: Final = 1
MUTATOR: Final = "balance.add"
MAX_AMOUNTS: Final = 100
"""The most commodities one check names, as the engine's `balance_add.MAX_AMOUNTS` (a bound on the request)."""
MAX_NAME: Final = 200
"""The longest account or commodity, as the engine's `txn_add.NAME`."""
MAX_TEXT: Final = 1000


class CheckAmount(BaseModel, frozen=True, extra="forbid"):
    """What the statement says the account held of one commodity, with its sign as the ledger stores it (MR14:
    never read from the account's kind): `{number: "-1212.65", commodity: "EUR"}` for a card that owes 1,212.65."""

    number: AmountInput
    commodity: str = Field(min_length=1, max_length=MAX_NAME)


class ProposeCheck(BaseModel, frozen=True, extra="forbid"):
    """A balance check to record (the module's docstring, step 1). Example: the end of 2026-11-30, the bank says
    6,992.50 EUR, any difference padded from Equity:Adjustments: `{account: "Assets:Bank:Checking", day_end:
    "2026-11-30", amounts: [{number: "6992.50", commodity: "EUR"}], pad_from: "Equity:Adjustments"}`."""

    account: str = Field(min_length=1, max_length=MAX_NAME, description="The account the statement is for.")
    day_end: CivilDateInput = Field(
        description=(
            "The day whose end the statement's balance is for (YYYY-MM-DD). The check is written dated the next day,"
            " as Beancount reads a balance at the start of its day."
        )
    )
    amounts: list[CheckAmount] = Field(
        min_length=1,
        max_length=MAX_AMOUNTS,
        description=(
            "What the account held at the end of that day, one amount per commodity, signed as the ledger stores it."
        ),
    )
    pad_from: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_NAME,
        description=(
            "Optional: an account to fill any difference from (Beancount's pad), dated day_end. It hides where a"
            " difference came from; leave it out unless the user asked for it."
        ),
    )
    reason: str | None = Field(default=None, max_length=MAX_TEXT)
    """Why the change is proposed, in the caller's words (S0238): untrusted text, never sent to the engine."""

    @field_validator("day_end")
    @classmethod
    def _has_next_day(cls, day: str) -> str:
        if datetime.date.fromisoformat(day) == datetime.date.max:
            msg = "the check is dated the next day, and this day has none"
            raise ValueError(msg)
        return day

    @field_validator("amounts")
    @classmethod
    def _each_commodity_once(cls, amounts: list[CheckAmount]) -> list[CheckAmount]:
        if len({a.commodity for a in amounts}) != len(amounts):
            msg = "each commodity is checked once"
            raise ValueError(msg)
        return amounts

    def check_date(self) -> str:
        """The `balance` entry's date: the day after `day_end` (ADR-0028)."""
        return (datetime.date.fromisoformat(self.day_end) + datetime.timedelta(days=1)).isoformat()

    def accounts(self) -> list[str]:
        return [self.account] if self.pad_from is None else [self.account, self.pad_from]

    def with_scales(self, facts: CheckFacts) -> Self:
        """The same check with each number at its commodity's scale (step 4); `VALIDATION_FAILED` at the amount whose
        written number would have more digits than the engine takes."""
        scaled = [
            a.model_copy(
                update={"number": at_scale(a.number, check_scale(a.commodity, facts.precision.get(a.commodity)))}
            )
            for a in self.amounts
        ]
        long = [i for i, a in enumerate(scaled) if sum(c.isdigit() for c in a.number) > MAX_AMOUNT_DIGITS]
        if long:
            message = f"written at its commodity's scale, the amount would have more than {MAX_AMOUNT_DIGITS} digits"
            raise error(
                ErrorCode.VALIDATION_FAILED,
                issues=tuple(Issue(path=f"/amounts/{i}/number", message=message) for i in long),
            )
        return self.model_copy(update={"amounts": scaled})


def engine_request(inp: ProposeCheck) -> dict[str, object]:
    """The `balance.add` producer's request (`balance_add`'s docstring): every key present; `inp` already scaled."""
    return {
        "account": inp.account,
        "date": inp.check_date(),
        "amounts": [{"number": a.number, "commodity": a.commodity} for a in inp.amounts],
        "pad_from": inp.pad_from,
    }


ADVICE_EXISTS: Final = "BalanceCheckExists"
"""The type of the advice that a check repeats one of the same account, commodity and day (step 6)."""


def advice(inp: ProposeCheck, existing: tuple[str, ...]) -> tuple[PreviewError, ...]:
    """Step 6's advice: one for each commodity in `existing`, keyed by a SHA-256 of what it is about (stable for one
    check; never a Beancount error's key, whose input is a JSON array, `entry_keys.error_key`)."""
    date = inp.check_date()
    out: list[PreviewError] = []
    for code in existing:
        about = "\0".join(("finzytrack-advice", ADVICE_EXISTS, inp.account, date, code))
        out.append(
            PreviewError(
                key=hashlib.sha256(about.encode("utf-8")).hexdigest(),
                type=ADVICE_EXISTS,
                message=f"This account already has a balance check of {code} on {date}. Saving adds a second one.",
                path=None,
                line=None,
                account=inp.account,
                date=date,
            )
        )
    return tuple(out)


def describe(inp: ProposeCheck) -> str:
    """The plain-language summary, in Finzytrack's own words only (shared-layer §2.1): no account or commodity, which
    are the caller's or the ledger's text."""
    n = len(inp.amounts)
    what = f"{n} commodity" if n == 1 else f"{n} commodities"
    pad = ", with a pad" if inp.pad_from is not None else ""
    return f"Add a balance check at the end of {inp.day_end} ({what}){pad}."


def proposal_of(kept: Previewed, inp: ProposeCheck) -> Proposal:
    """The answer for a kept plan. `ValueError` when it lists a transaction it changes rather than adds (a check and a
    pad only add entries; protocol v6, S0268), or as `proposal_from`."""
    if any(e.change != "added" for e in kept.entries or ()):
        msg = "a balance check's plan lists an entry it does not add"
        raise ValueError(msg)
    return proposal_from(kept, describe(inp))


def propose_check(ctx: OpContext, inp: ProposeCheck) -> Proposal:
    pinned = ctx.read()
    reader = pinned.reader
    names = inp.accounts()
    known = reader.known_accounts(names)
    if isinstance(known, MirrorUnavailable):
        raise unavailable(known)
    unknown = tuple(dict.fromkeys(n for n in names if n not in known))
    if unknown:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails(unknown))
    checked = [a.commodity for a in inp.amounts]
    facts = reader.check_facts(inp.account, checked, inp.check_date())
    if isinstance(facts, MirrorUnavailable):
        raise unavailable(facts)
    if inp.pad_from is not None and pad_refused(
        facts.allowed, facts.posted, checked, facts.is_currency, facts.operating
    ):
        raise error(ErrorCode.PAD_NOT_OFFERED, PadNotOfferedDetails("holds_security"))
    scaled = inp.with_scales(facts)
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    binding = Binding(
        op=f"{NAME}@{VERSION}",
        proposer=ctx.caller.as_plan(),
        reason=inp.reason,
        summary=describe(inp),
        advice=advice(inp, facts.existing),
    )
    kept = ctx.ws.preview(
        generation,
        MUTATOR,
        engine_request(scaled),
        ai=ctx.caller.kind != "window",
        binding=binding,
        guard=lambda errors: breaks_reconciled(errors, reader.passed_assertions),  # the pinned generation's (S0239)
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
    )
    if isinstance(kept, DomainError):
        raise kept
    return proposal_of(kept, scaled)


PROPOSE_CHECK = Op(
    name=NAME,
    version=VERSION,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose recording a balance check: what a statement says an account held at the end of a day, one check per"
        " commodity, optionally with a pad that fills any difference. Nothing is written: the answer is a plan with"
        " its diff and any new ledger errors (a check that does not agree is listed). changes_apply applies it."
    ),
    input=ProposeCheck,
    output=Proposal,
    errors=(
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.PAD_NOT_OFFERED,
        ErrorCode.WORKSPACE_NOT_READY,
        ErrorCode.WRITES_PAUSED,
        ErrorCode.LEDGER_CHANGING,
        ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
        ErrorCode.WRITE_REFUSED_CHECK_FAILED,
        ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
        ErrorCode.LEDGER_FILE_TOO_LARGE,
        ErrorCode.ENGINE_QUEUE_FULL,
        ErrorCode.ENGINE_STOPPED,
        ErrorCode.ENGINE_UNAVAILABLE,
        ErrorCode.JOB_CANCELLED,
        ErrorCode.BUSY,
    ),
    run=propose_check,
    use_for=("reconcile.check",),
    not_for=("reconcile.status",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (PROPOSE_CHECK,)
