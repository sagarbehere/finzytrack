"""`reconcile.check_draft`: what Add balance check shows before anything is saved: the ledger's figure at the end of a
day, a typed number as the save writes it and its difference from the ledger, the account's check before it,
the pending lines the figure counts, and whether Pad is offered (S2009; A-accounts UI2b: §2 "Add balance check…",
MR3-4, MR3-5, MR3-6, MR2-13, UX-D7, UX-D8, JR2-J1; Finance meaning 8; BL-2002, BL-0646).

TODO(BL-0600): `reconcile.*` moves to `app.importing` with `reconcile.status` and `reconcile.propose_check`.

A query: it keeps no plan, takes no AI preview slot and writes nothing (INV-13). In order, on one pinned generation:

1. **The input's shape** (`CheckDraftInput`, refused `VALIDATION_FAILED` at the field, as `reconcile.propose_check`
   refuses it: one cap per input, IMP-0146): the account; `day_end`, a real date with a next day; 0 to
   `MAX_AMOUNTS` typed amounts, each commodity once, each a number in plain notation that, written at its scale, has
   at most `MAX_AMOUNT_DIGITS` digits.
2. **The account (INV-15)**: one the ledger declares (`listing.known_accounts`), else `ACCOUNT_UNKNOWN`. What
   Beancount would refuse of the check is refused at its field (`VALIDATION_FAILED`; fix round 1, RTF-2, RTF-3): a
   check dated before the account's `open` ("This account opens on 2026-01-01.", Beancount's inactive account), and a
   typed commodity its own `open` does not allow ("This account's open line allows only EUR.", Beancount's invalid
   currency). `reconcile.propose_check` still plans either as a Beancount error to acknowledge (ADR-0067): the read
   tells it before anything is typed.
3. **The fields** (`app.domain.agreement.offered`, MR3-4, S2009 I1 as amended in fix round 1): the commodities the
   account's own `open` names, only those; when it names none (any commodity), those it or an account under it holds
   at the end of the day (a zero holding included), then any typed; none is guessed (an `open` allowing any commodity
   with nothing posted offers none until one is typed). Each field says
   whether its commodity is a security (`units`: "Units (VOO)", conventions §1's rule, `app.domain.securities`) and:
   - `ledger`: the account's balance with its sub-accounts at the end of the day, pending lines counted (TS32's
     running sums, as `accounts.balances`' `units`: Beancount's figure for a check dated the next day); `0` for a
     commodity it holds none of then;
   - `scale`: the decimals a check of it is written with (`app.domain.check_scale`, Finance meaning 8; BL-2002);
   - `typed`: for a typed amount, the check as the save writes it and its `difference` from the ledger, the check
     less the ledger, exact (`app.domain.agreement.gap`): a plain difference, never a verdict;
   - `previous`: the account's own newest check in that commodity dated before the new check's date (the end of an
     earlier day), with Beancount's verdict, its difference `off_by` (ledger less check, as `accounts.get` serves it,
     so the window says it with the panel's words; None when the mirror holds none) and the account its padding came
     from: the advice "This would hide a difference…" and "The check of … fails…" (MR3-5) are said from it;
   - `pending`: the pending (`!`) transactions on or before the day with a non-zero net on the account, newest first,
     at most `MAX_PENDING`, and `pending_count` (MR3-6).
4. **Pad** (JR2-J1, BL-0646): `app.domain.securities.pad_withheld`, the one rule `reconcile.propose_check` refuses
   by, on a check of the fields, so the dialog never offers what the save refuses: `has_accounts_under_it` when a
   sub-account a pad could reach lies under the account (`CheckFacts.children`), then `holds_security` or
   `checks_security`. The cap at the written scale is `app.domain.check_scale.past_the_cap`, also the propose's.

**No "agrees"** (owner, 2027-01-02: "1: No verdict before Save";
`design/inbox/answered/20270101-agrees-comparison-home.md`): the read says no verdict on a typed check; Beancount's
comes at the save (`reconcile.propose_check`'s new errors, "Save anyway"), and ADR-0024 is unchanged. So
`difference` is told as a difference between two figures, never as what the ledger needs: 0.004 off a check written
`6855.00` is within Beancount's tolerance.

**Stated limits.** The figures are the ledger as it
stands: a pad already in the ledger that would fill the new check (Beancount's pad fills the next failing check) is
not applied here; `reconcile.propose_check` names it as advice when the check is proposed ("An earlier pad … adds …").
A check on a parent or a sub-account is not the `previous` of this account's check.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Final, Literal

from pydantic import BaseModel, Field, field_validator

from app.builders.balance import NO_NEXT_DAY, day_after, day_after_or_none, day_before
from app.domain.agreement import gap, offered, outside_open, pending_lines
from app.domain.check_scale import at_scale, check_scale, past_the_cap
from app.domain.errors import Issue
from app.domain.money import exact_context, plain
from app.domain.securities import is_security, pad_withheld
from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, unavailable
from app.ops.fields import MAX_AMOUNT_DIGITS, CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.platform.errors import AccountUnknownDetails, ErrorCode, error

from .checks import MAX_AMOUNTS, MAX_NAME, CheckAmount

__all__ = ["DRAFT", "NAME", "OPERATIONS", "CheckDraft", "CheckDraftInput", "check_draft"]

NAME: Final = "reconcile.check_draft"


class CheckDraftInput(BaseModel, frozen=True, extra="forbid"):
    """A balance check being typed. Example: Checking at the end of 2026-11-30, the bank says 6,895.00 EUR:
    `{account: "Assets:Bank:Checking", day_end: "2026-11-30", amounts: [{number: "6895.00", commodity: "EUR"}]}`."""

    account: str = Field(min_length=1, max_length=MAX_NAME, description="The account the check is for.")
    day_end: CivilDateInput = Field(
        description="The day whose end the check states (YYYY-MM-DD); the check is written dated the next day."
    )
    amounts: list[CheckAmount] = Field(
        default_factory=list[CheckAmount],
        max_length=MAX_AMOUNTS,
        description="Optional: the amounts typed so far, one per commodity, signed as the ledger stores them.",
    )

    @field_validator("day_end")
    @classmethod
    def _has_next_day(cls, day: str) -> str:
        if day_after_or_none(day) is None:
            raise ValueError(NO_NEXT_DAY)
        return day

    @field_validator("amounts")
    @classmethod
    def _each_commodity_once(cls, amounts: list[CheckAmount]) -> list[CheckAmount]:
        if len({a.commodity for a in amounts}) != len(amounts):
            msg = "each commodity is checked once"
            raise ValueError(msg)
        return amounts


class TypedCheck(BaseModel, frozen=True):
    """A typed amount as the save writes it (at least its commodity's scale, nothing rounded) and its difference from
    the ledger, the check less the ledger ("+60.00": the check is 60.00 above the ledger). A difference, not a
    verdict: whether the check agrees is Beancount's, at the save."""

    written: Money
    difference: Money


class PreviousCheck(BaseModel, frozen=True):
    """The account's newest check in the commodity before this one: the day whose end it states, its amount as
    written, Beancount's verdict, Beancount's difference `off_by` (the ledger less the check, as `accounts.get` serves
    it; null: the mirror holds none), and the account a pad filled it from (null: not padded)."""

    day_end: CivilDate
    amount: Money
    passes: bool
    off_by: Money | None
    padded_from: Untrusted | None


class PendingLine(BaseModel, frozen=True):
    """A pending transaction the ledger's figure counts, with its net amount on the account."""

    date: CivilDate
    payee: Untrusted | None
    narration: Untrusted | None
    amount: Money


class DraftField(BaseModel, frozen=True):
    """One commodity the check is offered in (the module's docstring, step 3)."""

    commodity: str
    units: bool = Field(description="True for a security (its field reads 'Units'), false for money.")
    ledger: Money = Field(description="The account's balance with its sub-accounts at the end of the day.")
    scale: int = Field(description="The least number of decimals a check of this commodity is written with.")
    typed: TypedCheck | None
    previous: PreviousCheck | None
    pending: list[PendingLine]
    pending_count: int


class PadOffer(BaseModel, frozen=True):
    """Whether Pad is offered on this check, and why not: `has_accounts_under_it` (check and pad the sub-account),
    `holds_security` (the account or one under it holds or allows a security), `checks_security` (the check names
    one)."""

    offered: bool
    why: Literal["has_accounts_under_it", "holds_security", "checks_security"] | None


class CheckDraft(BaseModel, frozen=True):
    """What Add balance check shows before saving (the module's docstring); `check_date` is the date the check is
    written with, the day after `day_end`."""

    account: Untrusted
    day_end: CivilDate
    check_date: CivilDate
    fields: list[DraftField]
    pad: PadOffer


def check_draft(ctx: OpContext, inp: CheckDraftInput) -> CheckDraft:
    reader = ctx.read().reader
    known = reader.known_accounts([inp.account])
    if isinstance(known, MirrorUnavailable):
        raise unavailable(known)
    if inp.account not in known:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails((inp.account,)))
    check_date = day_after(inp.day_end)
    rows = reader.draft_rows(inp.account, inp.day_end, check_date)
    if isinstance(rows, MirrorUnavailable):
        raise unavailable(rows)
    if rows.opens is not None and check_date < rows.opens:  # Beancount's "inactive account" (fix round 1, RTF-3)
        raise error(
            ErrorCode.VALIDATION_FAILED,
            issues=(Issue(path="/day_end", message=f"This account opens on {rows.opens}."),),
        )
    outside = outside_open(rows.declared, [a.commodity for a in inp.amounts])
    if outside:  # Beancount's "Invalid currency" (fix round 1, RTF-2)
        message = f"This account's open line allows only {', '.join(rows.declared)}."
        raise error(
            ErrorCode.VALIDATION_FAILED,
            issues=tuple(Issue(path=f"/amounts/{i}/commodity", message=message) for i in outside),
        )
    typed = {a.commodity: a.number for a in inp.amounts}
    codes = offered(rows.declared, (c for c, _ in rows.held), typed)
    facts = reader.check_facts(inp.account, codes, check_date)
    if isinstance(facts, MirrorUnavailable):
        raise unavailable(facts)

    def units(code: str) -> bool:
        return is_security(code, facts.is_currency, facts.operating)

    def scale(code: str) -> int:
        return check_scale(code, facts.precision.get(code), money=not units(code))

    long = [i for i, a in enumerate(inp.amounts) if past_the_cap(at_scale(a.number, scale(a.commodity)))]
    if long:
        message = f"written at its commodity's scale, the amount would have more than {MAX_AMOUNT_DIGITS} digits"
        raise error(
            ErrorCode.VALIDATION_FAILED,
            issues=tuple(Issue(path=f"/amounts/{i}/number", message=message) for i in long),
        )
    held = dict(rows.held)
    fields: list[DraftField] = []
    for code in codes:
        ledger = exact_context().create_decimal(held.get(code, "0"))  # exact: the mirror's plain decimal text
        lines, count = pending_lines(rows.pending, code)
        before = rows.previous.get(code)
        fields.append(
            DraftField(
                commodity=code,
                units=units(code),
                ledger=held.get(code, "0"),
                scale=scale(code),
                typed=None if code not in typed else _typed(ledger, typed[code], scale(code)),
                previous=None
                if before is None
                else PreviousCheck(
                    day_end=day_before(before.date),
                    amount=before.amount,
                    passes=before.passed,
                    off_by=before.off_by,
                    padded_from=None if before.pad_source is None else before.pad_source.text,
                ),
                pending=[
                    PendingLine(date=line.date, payee=line.payee, narration=line.narration, amount=plain(line.amount))
                    for line in lines
                ],
                pending_count=count,
            )
        )
    withheld = pad_withheld(facts.children, facts.allowed, facts.posted, codes, facts.is_currency, facts.operating)
    pad = PadOffer(offered=withheld is None, why=withheld)
    return CheckDraft(account=inp.account, day_end=inp.day_end, check_date=check_date, fields=fields, pad=pad)


def _typed(ledger: Decimal, number: str, digits: int) -> TypedCheck:
    g = gap(ledger, number, digits)
    return TypedCheck(written=g.written, difference=plain(g.difference))


DRAFT = Op(
    name=NAME,
    version=1,
    kind="query",
    scope="ledger",
    transport="post",
    summary=(
        "Per commodity: the account's balance at the end of a day (sub-accounts and pending lines counted), a typed"
        " amount as written and its difference from it, the previous check, pending lines; and whether a pad is"
        " offered. Writes nothing."
    ),
    input=CheckDraftInput,
    output=CheckDraft,
    errors=(ErrorCode.ACCOUNT_UNKNOWN,),
    run=check_draft,
    use_for=("reconcile.check_draft",),
    not_for=("reconcile.check",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (DRAFT,)
