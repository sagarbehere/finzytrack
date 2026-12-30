"""`reconcile.propose_check`: propose recording what a statement says an account held at the end of a day, one
`balance` check per commodity, with an optional `pad` (S2000; A-accounts AC4, B.2's Proposes row, B.4's `balance.add`
row, §2 "Add balance check…", Finance meaning 8; ADR-0028; shared-layer §2.4, §2.7).

TODO(BL-0600): the design places `reconcile.*` in `app.importing` (T12); like `reconcile.status` (`app.accounts.
reconcile`), this operation lives here until that move.

It plans and answers a `Proposal` (`app.ops.proposal`); it writes nothing (INV-13): the plan is kept in the bounded
`PlanStore`, and only `changes.apply` naming it may save it. In order, on one pinned generation:

1. **The input's shape** (`ProposeCheck`, refused `VALIDATION_FAILED` at the field; a `pad_from` that is the account
   itself at `/pad_from`, red team RF2-3): the account; `day_end`, the day
   whose end the check states (a real date with a next day); 1 to `MAX_AMOUNTS` amounts, each a number in plain
   notation (`app.ops.fields.AmountInput`) with its commodity, each commodity once; `pad_from` (optional); `reason`.
2. **The accounts (INV-15)**: `account` and `pad_from` must be accounts the ledger declares (an `open`, the mirror's
   `m_accounts`), compared exactly (`listing.known_accounts`); else `ACCOUNT_UNKNOWN {accounts}`. Nothing is opened
   here.
3. **Pad on a parent**: with `pad_from`, an account with a sub-account the pad could reach (`CheckFacts.children`:
   one not closed by the pad's day, opened then or later, or one with postings or checks but no `open`) is refused
   `VALIDATION_FAILED` at `/pad_from`, "<account> has accounts under it. Check and pad the sub-account the difference
   belongs to." (owner, 2026-12-16: "No Pad on a parent (Recommended)": Beancount books a parent's pad on the parent
   itself; 2026-12-17: "Count only open ones (Recommended)" and "Use proposed (Recommended)"). Then **Pad and
   securities** (BL-0645, conventions §1; owner, 2026-12-13: "Not on security accounts (Recommended)", and
   2026-12-16: "Refuse Pad for a security (Recommended)"): with `pad_from`, refused `PAD_NOT_OFFERED` before anything
   is planned when the account or an account under it (one closed by the pad's day, the only kind left) holds or
   allows a security (`why: holds_security`, over the `open`s and postings of the whole subtree) or the check names
   one (`checks_security`; `app.domain.securities.pad_refusal`). A check without a pad is never refused for it (a
   brokerage's units are checked like money, MR2-1). What the pad fills is read after the plan (step 5).
4. **The request** (`engine_request`): the check dated `day_end + 1` (ADR-0028: a `balance` states the balance at the
   start of its day; Finzytrack does the plus one, never the user); each number written with at least its
   commodity's scale (`app.domain.check_scale`, Finance meaning 8: money at its ISO 4217 minor unit, a security at the
   ledger's display scale, else 2; `6992.5` EUR is written `6992.50`, `6992.505` kept, nothing rounded); a number
   the scale would take past the engine's 64 digits is refused at its field (`VALIDATION_FAILED`,
   `/amounts/<i>/number`; verifier V3); the pad's source or null. The engine's `balance.add` producer
   (`ledger_engine.ledger.core.balance_add`) writes the pad the day before and reads every text back with Beancount;
   its refusal of a request is answered `VALIDATION_FAILED` (`app.platform.engine_jobs.preview.refusal_of`).
5. **The plan**: an agent's or the assistant's propose takes the one AI preview slot, else `BUSY` (as
   `transactions.add`); the engine's preview of `balance.add` on the pinned generation, with **the agreement rule**
   (`when_agrees`, S2003; ADR-0076 decision 5; A-accounts AI path item 6): an AI caller's plan (an AI app's or the
   assistant's) whose new errors include Beancount's `BalanceError` on the check it adds is refused
   `CHECK_DOES_NOT_AGREE` and no plan is kept (a failing check, "Save anyway", is the window's), then the
   reconciled-balance guard (`app.ops.guard`: a pad, or a check placed between an older pad and the check it served, can
   make another check fail; S0239), the account kinds (S0256) and Finzytrack's advice (`advise`). **What the pads fill**
   (owner, 2026-12-16: "Ask Beancount, then refuse/advise (Recommended)", round 3 "Warn from Beancount's own pad entries
   (Recommended)" and "Refuse, same as a new pad (Recommended)"; red team RF-1, RF2-1, RF2-2, verifier X1): Beancount's
   pad fills the next failing check of every commodity on the account and the accounts under it, until the account's
   next pad, so the engine answers Beancount's own padding entries that the plan's pad makes, or that an older pad makes
   for a check the plan adds (protocol v7, `PreviewPad`), with or without `pad_from`. Every fill but the new pad's fill
   of a new check is beyond what was asked (`app.domain.securities.pad_fills_beyond`): a security refuses
   (`PAD_NOT_OFFERED {why: pads_security}` for the new pad, `EARLIER_PAD_FILLS_SECURITY` naming the older pad) and no
   plan is kept; any other is advice naming the fill (`PadFillsMore`, `EarlierPadFills`).
6. **The answer**: the kept plan's Proposal with the summary in Finzytrack's own words (`describe`: no account or ledger
   text). Accounting is advice (ADR-0067): a check that does not agree (from the window only, step 5), a pad that fills
   nothing, a check before the account opens are Beancount's errors in `new_errors`, to acknowledge, never refusals
   ("Save anyway" keeps a failing check as a reminder). **A second check of one account, commodity and day** (the
   account itself already has a `balance` of that commodity on the check's date, `CheckFacts.existing`), which Beancount
   accepts silently when it agrees, is Finzytrack's own advice (type `BalanceCheckExists`), as is a fill beyond what was
   asked (`PadFillsMore`, `EarlierPadFills`, step 5): each listed with the new errors, marked `advice` (the ledger gets
   no error), bound into the plan by the preview's `advise`, so `ack_required` is true and the apply asks for its key
   (owner, 2026-12-16: "Advice, 'Save anyway?' (Recommended)"; integrity blocks, accounting advises). Advice names a
   check by the end of the day it confirms (conventions §1), its `date` field the written date.

**Stated limits.** As `transactions.add`'s: a caller that leaves does not stop the engine's job; an account declared
in NFD cannot be checked through this operation (the engine's names rule; refuse first). A check of a parent no `open`
names is refused `ACCOUNT_UNKNOWN` (INV-15), though Beancount's own check would read it over the subtree.
"""

from __future__ import annotations

import datetime
import hashlib
from collections.abc import Sequence
from typing import Any, Final, Self

from pydantic import BaseModel, Field, field_validator

from app.builders.balance import add_request, day_after
from app.domain.check_scale import at_scale, check_scale
from app.domain.errors import DomainError, Issue
from app.domain.securities import is_security, pad_fills_beyond, pad_refusal
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import CheckFacts
from app.ops.context import OpContext, unavailable
from app.ops.fields import MAX_AMOUNT_DIGITS, AmountInput, CivilDateInput
from app.ops.guard import BALANCE_ERROR, account_kinds, breaks_reconciled
from app.ops.op import Op
from app.ops.proposal import Proposal, proposal_from
from app.platform.callers import Caller, is_ai_caller
from app.platform.engine import PreviewError, PreviewPad
from app.platform.errors import (
    AccountUnknownDetails,
    EarlierPadFillsSecurityDetails,
    ErrorCode,
    MirrorUnavailableDetails,
    PadNotOfferedDetails,
    error,
)
from app.platform.plans import Binding, BrokenBalance
from app.workspaces.writes import Previewed

__all__ = [
    "MAX_AMOUNTS",
    "OPERATIONS",
    "PROPOSE_CHECK",
    "CheckAmount",
    "ProposeCheck",
    "advice",
    "advice_entry",
    "describe",
    "engine_request",
    "own_check_fails",
    "pad_advice",
    "same_day_advice",
    "when_agrees",
]

NAME: Final = "reconcile.propose_check"
VERSION: Final = 1
MUTATOR: Final = "balance.add"
MAX_AMOUNTS: Final = 100
"""The most commodities one check names, as the engine's `balance_add.MAX_AMOUNTS` (a bound on the request)."""
MAX_NAME: Final = 200
"""The longest account or commodity, as the engine's `balance_add.NAME`."""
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
            " difference came from; leave it out unless the user asked for it. Offered only on an account with no"
            " accounts under it; check and pad the sub-account the difference belongs to."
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

        def digits(code: str) -> int:
            money = not is_security(code, facts.is_currency, facts.operating)
            return check_scale(code, facts.precision.get(code), money=money)

        scaled = [a.model_copy(update={"number": at_scale(a.number, digits(a.commodity))}) for a in self.amounts]
        long = [i for i, a in enumerate(scaled) if sum(c.isdigit() for c in a.number) > MAX_AMOUNT_DIGITS]
        if long:
            message = f"written at its commodity's scale, the amount would have more than {MAX_AMOUNT_DIGITS} digits"
            raise error(
                ErrorCode.VALIDATION_FAILED,
                issues=tuple(Issue(path=f"/amounts/{i}/number", message=message) for i in long),
            )
        return self.model_copy(update={"amounts": scaled})


def engine_request(inp: ProposeCheck) -> dict[str, object]:
    """The `balance.add` producer's request (`app.builders.balance.add_request`); `inp` already scaled."""
    return add_request(inp.account, inp.check_date(), [(a.number, a.commodity) for a in inp.amounts], inp.pad_from)


ADVICE_EXISTS: Final = "BalanceCheckExists"
"""The type of the advice that a check repeats one of the same account, commodity and day (step 6)."""
ADVICE_PAD: Final = "PadFillsMore"
"""The type of the advice that the pad fills a commodity or an account the check does not name (step 5)."""


def advice_entry(kind: str, about: tuple[str, ...], message: str, account: str, date: str) -> PreviewError:
    """One piece of Finzytrack's advice, keyed by a SHA-256 of what it is about (stable for one plan; never a
    Beancount error's key, whose input is a JSON array, `entry_keys.error_key`)."""
    text = "\0".join(("finzytrack-advice", kind, *about))
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return PreviewError(key, kind, message, None, None, account, date, advice=True)


def advice(inp: ProposeCheck, existing: tuple[str, ...]) -> tuple[PreviewError, ...]:
    """Step 6's advice: one for each commodity in `existing`, named by the end of the day the check confirms
    (conventions §1; red team RF-4), its `date` the check's written date."""
    return same_day_advice(inp.account, inp.day_end, existing)


def same_day_advice(account: str, day_end: str, existing: Sequence[str]) -> tuple[PreviewError, ...]:
    """`advice`'s rule for any check that lands on a day of `account` holding one of `existing` already (also an
    edit's day change, S2006)."""
    date = day_after(day_end)
    return tuple(
        advice_entry(
            ADVICE_EXISTS,
            (account, date, code),
            f"This account already has a balance check of {code} at the end of {day_end}. Saving adds a second one.",
            account,
            date,
        )
        for code in existing
    )


ADVICE_EARLIER: Final = "EarlierPadFills"
"""The type of the advice that an older pad of the account (or of an account above it) fills a check this plan adds
(step 5; verifier X1)."""


def signed(amount: str) -> str:
    return amount if amount.startswith("-") else f"+{amount}"


def day_before(day: str) -> str:
    """The day whose end a check dated `day` confirms (ADR-0028; conventions §1 names a check by it)."""
    return (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()


def pad_advice(
    fills: list[PreviewPad], marks: dict[str, bool], operating: tuple[str, ...]
) -> tuple[PreviewError, ...] | DomainError:
    """Step 5: each fill beyond the check (`pad_fills_beyond`), as Beancount's own padding entry says it. A security
    refuses the plan: `PAD_NOT_OFFERED {why: pads_security}` for the new pad, `EARLIER_PAD_FILLS_SECURITY` naming the
    older pad (its date, account and source) for an older one. Any other is one advice each, naming the fill truthfully:
    the pad, the account, the signed amount, the source, and the check it meets by the end of the day it confirms."""
    for f in fills:
        if not is_security(f.commodity, marks, operating):
            continue
        if f.new_pad:
            return error(ErrorCode.PAD_NOT_OFFERED, PadNotOfferedDetails("pads_security"))
        return error(
            ErrorCode.EARLIER_PAD_FILLS_SECURITY,
            EarlierPadFillsSecurityDetails(f.pad_date, f.account, f.source, f.commodity),
        )
    out: list[PreviewError] = []
    for f in fills:
        about = (f.pad_date, f.account, f.source, f.amount, f.commodity, f.check_account, f.check_date)
        end = day_before(f.check_date)
        if f.new_pad:
            words = (
                f"The pad also adds {signed(f.amount)} {f.commodity} to {f.account} from {f.source}, to meet the"
                f" {f.commodity} balance check of {f.check_account} at the end of {end}."
            )
            out.append(advice_entry(ADVICE_PAD, about, words, f.account, f.pad_date))
        elif f.check_account != f.account:  # a parent's pad: Beancount books it on the parent (verifier F1, RF3-3)
            amount = f"{signed(f.amount)} {f.commodity}"
            words = (
                f"An earlier pad of the parent account {f.account}, dated {f.pad_date} from {f.source}, adds {amount}"
                f" to {f.account} itself for this {f.commodity} balance check at the end of {end}. It does not change"
                f" {f.check_account}; {f.account} then holds {amount} that no account"
                " under it holds."
            )
            out.append(advice_entry(ADVICE_EARLIER, about, words, f.account, f.pad_date))
        else:
            words = (
                f"An earlier pad of {f.account}, dated {f.pad_date} from {f.source}, adds {signed(f.amount)}"
                f" {f.commodity} to meet this {f.commodity} balance check at the end of {end}."
            )
            out.append(advice_entry(ADVICE_EARLIER, about, words, f.account, f.pad_date))
    return tuple(out)


def own_check_fails(errors: Sequence[PreviewError], account: str, date: str) -> bool:
    """Whether Beancount fails a check the plan adds (step 5's agreement rule): a new `BalanceError` (the amount differs
    beyond the tolerance, a currency the account's `open` does not allow, or an account with no `open`) that names the
    check's account and written date. One that names no account, or no date, is read as the new check's whatever its
    other field says (INV-22: fail closed). Finzytrack's advice is never Beancount's failure; Beancount's other errors
    (an unused pad, a check before the account opens: `ValidationError`) and a `BalanceError` of another account or day
    (an older check the plan breaks: the reconciled-balance guard's flag, ADR-0076 decision 3) are not this check
    failing."""
    return any(
        e.type == BALANCE_ERROR
        and not e.advice
        and (e.account is None or e.date is None or (e.account == account and e.date == date))
        for e in errors
    )


def when_agrees(caller: Caller, account: str, date: str, errors: Sequence[PreviewError]) -> DomainError | None:
    """The reconcile family's agreement rule (S2003; ADR-0076 decision 5: "`check: anyway` (a failing check, ADR-0067's
    "Save anyway") is window only"; A-accounts AI path item 6: an AI records a check "when the ledger already agrees"):
    an AI caller's plan (an AI app's or the built-in assistant's) that adds a check Beancount fails is refused
    `CHECK_DOES_NOT_AGREE`; the window's is never refused here (its "Save anyway?"). Run in the preview's guard on
    Beancount's new errors, so no plan is kept and no AI can apply one; the save's gate (the ledger set's full
    fingerprint, ADR-0008 step 4) keeps a check that agreed at the propose agreeing at the save.
    `reconcile.propose_fix` (`check: when_agrees`, not built) uses this rule too."""
    if not is_ai_caller(caller) or not own_check_fails(errors, account, date):
        return None
    return error(ErrorCode.CHECK_DOES_NOT_AGREE)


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
    if inp.pad_from == inp.account:  # red team RF2-3: its padding would cancel on the one account
        message = "a pad must come from another account than the one checked"
        raise error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="/pad_from", message=message),))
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
    if inp.pad_from is not None and facts.children:  # owner, 2026-12-16: "No Pad on a parent (Recommended)"
        message = f"{inp.account} has accounts under it. Check and pad the sub-account the difference belongs to."
        raise error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="/pad_from", message=message),))
    if inp.pad_from is not None:
        refusal = pad_refusal(facts.allowed, facts.posted, checked, facts.is_currency, facts.operating)
        if refusal is not None:
            raise error(ErrorCode.PAD_NOT_OFFERED, PadNotOfferedDetails(refusal))
    scaled = inp.with_scales(facts)
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    binding = Binding(
        op=f"{NAME}@{VERSION}",
        proposer=ctx.caller,
        reason=inp.reason,
        summary=describe(inp),
    )
    same_day = advice(inp, facts.existing)

    def advise(pads: tuple[PreviewPad, ...]) -> tuple[PreviewError, ...] | DomainError:
        """Steps 5 and 6 on the plan Beancount loaded (`pads`: Beancount's own padding entries that the plan's pads
        make, or that older pads make for its checks; with or without `pad_from`, verifier X1), on the pinned
        generation's marks."""
        fills = pad_fills_beyond(pads)
        if not fills:
            return same_day
        marks = reader.currency_marks([f.commodity for f in fills])
        if isinstance(marks, MirrorUnavailable):  # as the guard's (`app.ops.guard`): fail closed
            return error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable(marks).answer))
        padded = pad_advice(fills, marks, facts.operating)
        return padded if isinstance(padded, DomainError) else (*same_day, *padded)

    def guard(errors: tuple[PreviewError, ...]) -> tuple[BrokenBalance, ...] | DomainError:
        """Step 5 on Beancount's new errors: an AI caller's failing check is refused (`when_agrees`, S2003), then the
        reconciled-balance guard on the pinned generation (S0239)."""
        refused = when_agrees(ctx.caller, scaled.account, scaled.check_date(), errors)
        return refused if refused is not None else breaks_reconciled(errors, reader.passed_assertions)

    kept = ctx.ws.preview(
        generation,
        MUTATOR,
        engine_request(scaled),
        ai=is_ai_caller(ctx.caller),
        binding=binding,
        guard=guard,
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
        advise=advise,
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
        " its diff and any new ledger errors. An AI's check that the ledger does not agree with is refused"
        " (CHECK_DOES_NOT_AGREE). changes_apply applies it."
    ),
    input=ProposeCheck,
    output=Proposal,
    errors=(
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.PAD_NOT_OFFERED,
        ErrorCode.EARLIER_PAD_FILLS_SECURITY,
        ErrorCode.CHECK_DOES_NOT_AGREE,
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
    ),
    run=propose_check,
    use_for=("reconcile.check",),
    not_for=("reconcile.status",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (PROPOSE_CHECK,)
