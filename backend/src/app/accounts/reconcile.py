"""`reconcile.status`: how far each account is reconciled, per commodity (S0328; A-accounts RC1, B.2's
`reconcile.status` row, Finance meaning 7, the marker table of §1; T8, JB-6, MR3-4, MR5-1, MR2-5, MR2-10, D20).

TODO(BL-0600): the design places `reconcile.*` in `app.importing` (T12, owner "Inside Import (Recommended)"); that
package is on `next` and `lane/import`, not on this lane, so this read lives here until the next merge of `next` into
`lane/accounts` and moves there then (a file move and the registry's import).

**A query with no effect** (T8): it reads the pinned mirror generation, writes nothing, and computes no verdict.
Every "passes" and "fails" is Beancount's own (`balance_assertions.passed`); a padded check that passes counts like
any other (MR5-1), its pad and the amount padded named (`pad`).

Per account the ledger names (declared, or a parent of a declared one; a check on an account no `open` names is
listed nowhere, as `account=` answers it ACCOUNT_UNKNOWN) holding a `balance` check dated on or before `as_of + 1` (a
check dated 2026-12-01 confirms the end of 2026-11-30, so `as_of` 2026-11-30 reads it; later ones are ignored), and per
commodity it or an account below it has a check in or holds a non-zero amount of (of its own) at the end of `as_of`:
- `reconciled_through`: the day the newest passing check confirms (its date less one day); `through_check` names it;
- `newest_failing`: the newest failing check, `older_failing` how many older ones also fail (any failing check makes
  the commodity `fails`, MR2-5, even one older than the newest passing check, which keeps its date);
- `transactions_since`, `pending_after_through`: the transactions dated after `reconciled_through` up to `as_of` with
  a posting in the account or below it in that commodity, and how many of them are pending (`!`; MR2-10, D20);
  Beancount's padding transactions are not counted (the user never wrote them; RF-2);
- `state`, by Beancount's subtree rule (owner, 2026-12-14: "For RC1, APply Beancount's own subtree rule"): `fails`
  when a check of it fails on the account or below it (`failing_below` counts the accounts below), `never_checked`
  when an account, it or below it, holds it with no check on itself or above it up to the account
  (`unchecked_holders`: "VTI: no check"), else `reconciled`. The dates and checks named are the account's own: a
  commodity checked only on sub-accounts reads `reconciled` with no date here (the sub-account's mark has it).
The account's `state` (MR3-4, owner: "✓ only if all checked"): `fails` when one commodity fails, `reconciled` when
every listed commodity is, else `not_reconciled` (the marker's ○ naming the unchecked ones). An account with no check
is not listed: the window shows ○ for it when it has bank ids (the marker table) and nothing otherwise.

Example (Finance meaning 7 and 10): Checking has `2026-11-01 balance … 5000.00 EUR` (passes) and
`2026-12-01 balance … 6992.00 EUR` (fails, Beancount's difference -157.00). With `as_of` 2026-11-30 its EUR reads
`fails`: through 2026-10-31, newest failing the 2026-12-01 check, off by -157.00 (the ledger needs +157.00), 7
transactions since, 1 pending. With `as_of` 2026-11-29 the 2026-12-01 check is ignored: `reconciled` through
2026-10-31.

`in_progress` (a reconciliation the caller started, MR2-14) is RC2a's, with the reconcile sessions (BL-0601).
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.accounts.operations import NAME_MAX, DirectiveRef, PadFill
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import CheckRow, MarkPage, Step, Subtree
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.errors import AccountUnknownDetails, ErrorCode, error

__all__ = ["OPERATIONS", "STATUS", "AccountMark", "CommodityMark", "StatusInput"]

STATUS_NAME: Final = "reconcile.status"

type CommodityState = Literal["fails", "reconciled", "never_checked"]
type AccountState = Literal["fails", "reconciled", "not_reconciled"]


class StatusInput(PageInput, frozen=True, extra="forbid"):
    """Which accounts (every account with a check, or one account, with `subtree` also those below it) and the day
    whose end the marks are read at (none: every check and every line)."""

    account: str | None = Field(
        default=None, min_length=1, max_length=NAME_MAX, description="Only this account (its full name)."
    )
    subtree: bool = Field(default=False, description="With account: also the accounts below it.")
    as_of: CivilDateInput | None = Field(
        default=None,
        description=(
            "Read the marks at the end of this day (YYYY-MM-DD): checks dated after the next day are ignored; none:"
            " every check."
        ),
    )

    @model_validator(mode="after")
    def _subtree(self) -> Self:
        if self.subtree and self.account is None:
            msg = "subtree needs an account"
            raise ValueError(msg)
        return self


class ThroughCheck(BaseModel, frozen=True):
    """The newest passing check: its reference (null: no file holds it), its amount as written and the padding that
    fed it (a padded check counts as reconciled; the amount padded is shown)."""

    target: DirectiveRef | None
    amount: Money
    pad: PadFill | None


class FailingCheck(BaseModel, frozen=True):
    """The newest failing check: the day whose end it checks, its amount (`expected`) and Beancount's difference
    (`off_by`, the ledger's balance minus the check: -157.00 means the ledger needs +157.00)."""

    target: DirectiveRef | None
    day_end: CivilDate
    expected: Money
    off_by: Money


class CommodityMark(BaseModel, frozen=True):
    """One commodity of an account: its state and what the marker's detail says."""

    commodity: str
    state: CommodityState
    reconciled_through: CivilDate | None = Field(
        description="The last day the ledger agrees with a passing check (the day before the check's date)."
    )
    through_check: ThroughCheck | None
    newest_failing: FailingCheck | None
    older_failing: int = Field(description="How many older checks also fail.")
    transactions_since: int | None = Field(
        description="Transactions after reconciled_through, up to as_of, in this account or below it and commodity."
    )
    pending_after_through: int | None = Field(description="How many of those are pending (!).")
    failing_below: int = Field(
        description="How many accounts below this one have a failing check in it (each makes it fail here too)."
    )
    unchecked_holders: int = Field(
        description=(
            "How many accounts, this one or below it, hold it with no check in it on themselves or on an account"
            " above them up to this one (each leaves it never_checked)."
        )
    )


class AccountMark(BaseModel, frozen=True):
    """One account with a balance check: `fails` when a commodity fails, `reconciled` when every commodity listed is,
    else `not_reconciled` (a commodity it holds has no check)."""

    account: Untrusted
    state: AccountState
    commodities: list[CommodityMark]


def _day_after(date: str) -> str | None:
    day = dt.date.fromisoformat(date)
    return None if day == dt.date.max else (day + dt.timedelta(days=1)).isoformat()


def _day_before(date: str) -> str:
    return (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat()


def _ref(account: str, check: CheckRow) -> DirectiveRef | None:
    if check.key_digest is None:
        return None
    return DirectiveRef(kind="balance", account=account, date=check.date, key_digest=check.key_digest)


def commodity_mark(account: str, commodity: str, checks: tuple[CheckRow, ...], page: MarkPage) -> CommodityMark:
    """The mark of one commodity from the account's checks (newest first) and its subtree, each verdict Beancount's:
    Beancount's subtree rule (owner, 2026-12-14: "For RC1, APply Beancount's own subtree rule"): `fails` when a check
    of it fails on the account or below it, `never_checked` when an account here or below holds it with no check on
    itself or above it up to the account, else `reconciled`. The dates, the checks named and what follows are the
    account's own checks' (a sub-account's are on its own mark)."""
    mine = [c for c in checks if c.commodity == commodity]
    passing = next((c for c in mine if c.passed), None)
    failing = [c for c in mine if not c.passed]
    below = page.subtree[account].get(commodity, Subtree(0, 0))
    state: CommodityState = (
        "fails" if failing or below.failing else "never_checked" if below.unchecked else "reconciled"
    )
    since = None if passing is None else page.since[(account, commodity)]
    newest = failing[0] if failing else None
    return CommodityMark(
        commodity=commodity,
        state=state,
        reconciled_through=None if passing is None else _day_before(passing.date),
        through_check=None
        if passing is None
        else ThroughCheck(
            target=_ref(account, passing),
            amount=passing.amount,
            pad=None
            if passing.padding is None
            else PadFill(date=passing.padding.date, source=passing.padding.source.text, units=passing.padding.units),
        ),
        newest_failing=None
        if newest is None or newest.off_by is None
        else FailingCheck(
            target=_ref(account, newest),
            day_end=_day_before(newest.date),
            expected=newest.amount,
            off_by=newest.off_by,
        ),
        older_failing=max(len(failing) - 1, 0),
        transactions_since=None if since is None else since.transactions,
        pending_after_through=None if since is None else since.pending,
        failing_below=below.failing,
        unchecked_holders=below.unchecked,
    )


def account_mark(account: str, page: MarkPage) -> AccountMark:
    checks = page.checks[account]
    commodities = sorted({c.commodity for c in checks} | page.subtree[account].keys())
    marks = [commodity_mark(account, c, checks, page) for c in commodities]
    states = {m.state for m in marks}
    state: AccountState = (
        "fails" if "fails" in states else "reconciled" if states == {"reconciled"} else "not_reconciled"
    )
    return AccountMark(account=account, state=state, commodities=marks)


def _cursor(key: str, row: int, *, digest: str, generation: str, forward: bool) -> str:
    text = encode_cursor(Cursor(STATUS_NAME, digest, generation, "next" if forward else "prev", (key,), row))
    if len(text) > MAX_CURSOR_CHARS:  # the key is bounded (`listing.NAME_KEY_CHARS`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def status_page(ctx: OpContext, inp: StatusInput) -> Page[AccountMark]:
    pinned = ctx.read()
    digest = filters_digest({"account": inp.account, "subtree": inp.subtree, "as_of": inp.as_of})
    step = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=STATUS_NAME, filters=digest, generation=pinned.generation)
        match cursor.keys:
            case (str() as key,) if isinstance(cursor.row_id, int):
                step = Step(key, cursor.row_id, forward=cursor.direction == "next")
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    cut = None if inp.as_of is None else _day_after(inp.as_of)
    read = pinned.reader.mark_page(step, inp.limit, account=inp.account, subtree=inp.subtree, cut=cut, end=inp.as_of)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    if read is None:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails((inp.account or "",)))
    rows = read.accounts
    first, last = (rows[0], rows[-1]) if rows else (None, None)
    return Page[AccountMark](
        items=[account_mark(name, read) for name, _, _ in rows],
        next_cursor=_cursor(last[1], last[2], digest=digest, generation=pinned.generation, forward=True)
        if last is not None and read.after
        else None,
        prev_cursor=_cursor(first[1], first[2], digest=digest, generation=pinned.generation, forward=False)
        if first is not None and read.before
        else None,
        total=None,
    )


STATUS = Op(
    name=STATUS_NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "How far each account is reconciled, per commodity, from Beancount's own verdicts on its balance checks:"
        " the last day a passing check confirms (a padded check counts, with the amount padded), the newest failing"
        " check with Beancount's difference (the ledger's balance minus the check) and how many older ones fail,"
        " and the transactions since (how many pending; Beancount's padding not counted). An account is reconciled"
        " only when every commodity it or an account below it holds is covered by a passing check on the holder or"
        " above it, and no check in it fails there (Beancount's subtree rule). Only accounts with a check are listed;"
        " as_of reads the marks at the end of that day. Writes nothing."
    ),
    input=StatusInput,
    output=Page[AccountMark],
    errors=(ErrorCode.ACCOUNT_UNKNOWN, ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=status_page,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (STATUS,)
