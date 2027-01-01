"""`reconcile.propose_check_edit` and `reconcile.propose_check_delete`: propose changing a balance check's day, amount
or pad, or deleting it with or without its pad (S2006; A-accounts AC4b, B.2's Proposes row, B.4's `balance.*` row,
§1 "Balance checks", MR5-2, MR5-5; ADR-0028, ADR-0067, ADR-0076; shared-layer §2.4).

TODO(BL-0600): beside `reconcile.propose_check` (`app.accounts.checks`) until the move T12 plans.

Each plans and answers a `Proposal`; it writes nothing (INV-13). In order, on one pinned generation:

1. **The target** (A-accounts B.2 "References", [T15]): `{kind: balance, account, date, key_digest}` as
   `accounts.get` gives it. The generation's check with that digest (`listing.check_targets`) gives the guard's tuple
   (its amount as written and commodity) sent with it; none is `TARGET_CHANGED`, two `TARGET_AMBIGUOUS`.
2. **Its pad** (S2006's M2; mirror README "Pad pairing"): the `pad` whose padding transaction Beancount put at the
   check's place, **when that pad is on the check's own account**; never a guess from position, date or amount. A pad
   Beancount reports unused belongs to no check. A check filled by a pad of an account above it has no pad of its own:
   asking to remove or delete "its pad" is refused at the field, and that pad is never touched.
3. **The result** (`edit`): the day (`set.day_end`, else the check's; the check dated the day after, ADR-0028), the
   number (`set.number` at the commodity's scale, `app.domain.check_scale`, S2000's rule; else the number as written,
   its bytes kept), the pad: `pad` absent keeps its own pad, rewritten dated the new `day_end` when the day changes
   (S2006's M3, Add's shape); `"remove"` removes it; `{source}` gives it that source (dated the new `day_end`), or adds
   one. An edit that changes nothing is `NOTHING_TO_CHANGE`.
4. **The Pad rules on the result** (BL-0646's Edit half; S2006's M5): when the result has a pad of the check's own
   account (kept, moved, added or re-sourced), S2000's rules run as for Add: a source that is the account itself or not
   declared (`VALIDATION_FAILED` at `/pad/source`, `ACCOUNT_UNKNOWN`), a pad on a parent (`VALIDATION_FAILED` at
   `/pad`), an account or check that holds or allows a security (`PAD_NOT_OFFERED`). Removing a pad and deleting are
   never refused for Pad.
5. **The plan**: an AI caller's propose takes the one AI preview slot; the engine's preview of `balance.edit` or
   `balance.delete` (`app.builders.balance`), with the agreement rule for an AI's edit (`checks.when_agrees`: the edited
   check must agree, ADR-0076 item 6), the reconciled-balance guard, the account kinds and **what the pads fill after
   the change** (S2006's M4, `changed_fills`): Beancount's padding of the plan's load for every pad on the account or
   an account above it, against the generation's own (`listing.padding_of`, Beancount's result before). Every fill that
   is new or different is beyond what was asked, except the check's own pad filling the edited check; S2000's owner
   picks apply: a security refuses (`PAD_NOT_OFFERED {pads_security}` for a pad the plan writes,
   `EARLIER_PAD_FILLS_SECURITY` for any other) and no plan is kept; any other fill is advice naming it
   (`PadFillsMore` for a pad the plan writes, `EarlierPadFills` for another). **A fill that is gone** (the
   generation's padding has it, the plan's has no fill of that pad, commodity and check; red team round 1, F1) is
   advice too, `EarlierPadFills` ("… no longer adds …"), except the check's own pad's fill of the check as it was; it
   is never refused, a security's included (taking a fill away creates nothing). The check's own pad counts as one pad
   before and after the edit, so a fill it keeps after a move is not also counted gone. A day change onto a day that
   has a check of the commodity already is `BalanceCheckExists` advice (`checks.same_day_advice`).
6. **The answer**: the kept plan's Proposal with the summary in Finzytrack's own words and A-accounts D6 (a)'s line:
   until AC8 the review cannot list a check or a pad, so it says so and shows the file change (`entries` is null).

**The own pad is sent to the engine only when the change touches it** (moved, re-sourced, removed or deleted): a
pad kept as it is is never found, so a plugin's pad (no file holds it) or one written twice alike does not block an
amount edit (verifier round 1, V3; red team F4).

**Two pads Finzytrack cannot tell apart** (fix round 2; owner, 2026-12-30: "option 2"; red team RT2-1, RT2-2,
verifier V2-1): Beancount's fills name a pad by its date, account and source alone. A change that touches the own pad
(moves, re-sources, removes, adds or deletes it) is refused, `PAD_AMBIGUOUS` naming the date and source, when another
pad of the account has the own pad's date and source before the change, or the date and source the change gives it;
otherwise step 5 would take that pad's fills for the own pad's (a twin taking over a removed pad's fills unseen, an
unchanged fill said gone). It runs after step 4's rules. A change that leaves the own pad as it is still plans: the
pad stays the one Beancount pairs (the later of the two) and a twin stays unused, so every fill keeps its pad.

**Stated limits.** A pad Beancount reports unused stays when its check is deleted (it belongs to no check; its error
stays as it was). A check whose own pad no file holds (a plugin's) cannot have that pad moved, changed or deleted
(`TARGET_NOT_EDITABLE`); nor can one that shares its date and source with another pad of the account
(`PAD_AMBIGUOUS`). A check of a commodity whose amount is written as an expression cannot have its number changed
(`TARGET_NOT_EDITABLE`); its day can. An account whose name is not in Unicode's NFC form is refused by the
engine's name rule (`text_rules.name_safe`; `VALIDATION_FAILED`, as `account.edit` refuses it; red team round 1, F3).
When the own pad moves, its fill of a check of another commodity moves with it to the pad's new day, and that fill is
advised as the plan's (`PadFillsMore`): the padding entry is dated the pad's day, so it is a different fill.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Literal

from pydantic import BaseModel, Field, model_validator

from app.accounts.checks import (
    ADVICE_EARLIER,
    ADVICE_PAD,
    MAX_NAME,
    MAX_TEXT,
    advice_entry,
    same_day_advice,
    signed,
    when_agrees,
)
from app.builders.balance import (
    NO_NEXT_DAY,
    CheckRef,
    NewPad,
    PadRef,
    day_after_or_none,
    day_before,
    delete_request,
    edit_request,
)
from app.domain.check_scale import at_scale, check_scale
from app.domain.errors import DomainError, Issue
from app.domain.securities import is_security, pad_refusal
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import CheckFacts, CheckTarget, PaddingEntry, PadOf
from app.mirror.reader import Reader
from app.ops.context import OpContext, unavailable
from app.ops.fields import MAX_AMOUNT_DIGITS, AmountInput, CivilDateInput
from app.ops.guard import account_kinds, breaks_reconciled
from app.ops.op import Op
from app.ops.proposal import Proposal, proposal_from
from app.platform.callers import is_ai_caller
from app.platform.engine import PreviewError, PreviewPad
from app.platform.errors import (
    AccountUnknownDetails,
    EarlierPadFillsSecurityDetails,
    ErrorCode,
    MirrorUnavailableDetails,
    PadAmbiguousDetails,
    PadNotOfferedDetails,
    TargetsDetails,
    error,
)
from app.platform.plans import Binding, BrokenBalance
from app.workspaces.writes import Previewed

__all__ = [
    "OPERATIONS",
    "PROPOSE_CHECK_DELETE",
    "PROPOSE_CHECK_EDIT",
    "CheckTargetInput",
    "EditSet",
    "PadSource",
    "ProposeCheckDelete",
    "ProposeCheckEdit",
    "changed_fills",
]

EDIT_NAME: Final = "reconcile.propose_check_edit"
DELETE_NAME: Final = "reconcile.propose_check_delete"
VERSION: Final = 1
EDIT_MUTATOR: Final = "balance.edit"
DELETE_MUTATOR: Final = "balance.delete"
NOT_LISTED: Final = "The review shows this as a change to the ledger file: it cannot list balance checks or pads yet."
"""A-accounts D6 (a) (ADR-0072 amendment of 2026-12-27; the owner's "No list, say so"): until AC8 lists entries that
are not transactions, the review shows the file change and says so (BL-2001)."""
DIGEST_PATTERN: Final = r"^[0-9a-f]{64}$"


class CheckTargetInput(BaseModel, frozen=True, extra="forbid"):
    """A balance check, as `accounts_get` gives it in a check's `target`."""

    kind: Literal["balance"]
    account: str = Field(min_length=1, max_length=MAX_NAME)
    date: CivilDateInput = Field(description="The check's own date (the day after the end it states).")
    key_digest: str = Field(pattern=DIGEST_PATTERN)


class EditSet(BaseModel, frozen=True, extra="forbid"):
    """What changes: the day whose end the check states, and its amount (signed as the ledger stores it)."""

    day_end: CivilDateInput | None = None
    number: AmountInput | None = None


class PadSource(BaseModel, frozen=True, extra="forbid"):
    """The account the check's pad fills any difference from."""

    source: str = Field(min_length=1, max_length=MAX_NAME)


class ProposeCheckEdit(BaseModel, frozen=True, extra="forbid"):
    """A balance check changed. Example: the check at the end of 2026-11-30 moved to the end of 2026-12-31 at 7010.50:
    `{target: {kind: balance, account: "Assets:Bank:Checking", date: "2026-12-01", key_digest: "…"}, set: {day_end:
    "2026-12-31", number: "7010.50"}}` (its pad, if it has one, moves with it)."""

    target: CheckTargetInput
    set: EditSet = Field(default_factory=EditSet)
    pad: Literal["remove"] | PadSource | None = Field(
        default=None,
        description=(
            'Leave out to keep the check\'s own pad (it moves with the day); "remove" to remove it; {source} to pad'
            " any difference from that account (Beancount's pad, dated the day the check states). Leave a pad out"
            " unless the user asked for it."
        ),
    )
    reason: str | None = Field(default=None, max_length=MAX_TEXT)

    @model_validator(mode="after")
    def _asks_something(self) -> ProposeCheckEdit:
        if self.set.day_end is None and self.set.number is None and self.pad is None:
            msg = "an edit changes the day, the amount or the pad"
            raise ValueError(msg)
        return self


class ProposeCheckDelete(BaseModel, frozen=True, extra="forbid"):
    """A balance check deleted; `with_pad` deletes its own pad too ("Also delete its pad")."""

    target: CheckTargetInput
    with_pad: bool = Field(description="Also delete the check's own pad. Required: true or false.")
    reason: str | None = Field(default=None, max_length=MAX_TEXT)


def _field(path: str, message: str) -> DomainError:
    return error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path=path, message=message),))


def _target(reader: Reader, t: CheckTargetInput) -> CheckTarget:
    found = reader.check_targets(t.account, t.date, t.key_digest)
    if isinstance(found, MirrorUnavailable):
        raise unavailable(found)
    match found:
        case ():
            raise error(ErrorCode.TARGET_CHANGED, TargetsDetails(()))
        case (one,):
            return one
        case _:
            raise error(ErrorCode.TARGET_AMBIGUOUS, TargetsDetails(()))


def _own_pad(account: str, check: CheckTarget) -> PadOf | None:
    own = [p for p in check.pads if p.account == account]
    return own[0] if own else None


def _no_pad_of_its_own(path: str, account: str, check: CheckTarget) -> DomainError:
    other = next((p.account for p in check.pads if p.account != account), None)
    if other is None:
        return _field(path, "This check has no pad of its own.")
    return _field(
        path,
        f"This check is filled by a pad of {other}, the account above it. Finzytrack changes only a pad on the"
        " check's own account.",
    )


type PadId = tuple[str, str, str]
"""A pad as a fill names it: its date, account and source."""
OWN: Final = "the check's own pad"


def _pad_id(account: str, pad: PadOf | None) -> PadId | None:
    return None if pad is None else (pad.date, account, pad.source)


def _editable(pad: PadOf) -> PadRef:
    if pad.key_digest is None:  # no file holds it (a plugin's)
        raise error(ErrorCode.TARGET_NOT_EDITABLE, TargetsDetails(()))
    return PadRef(pad.date, pad.key_digest, pad.source)


def _distinct(reader: Reader, was: PadId | None, now: PadId | None) -> None:
    """Fix round 2 (owner, 2026-12-30: "option 2"; red team RT2-1, RT2-2, verifier V2-1): a fill names its pad by date,
    account and source alone, so a change that touches the own pad is refused when another pad of the account has the
    own pad's date and source before the change (`was`: any pad but itself) or after it (`now`: any pad at all, a
    plugin's included); step 5 could not tell their fills apart. Only a change that touches the own pad comes here, so
    `now` always differs from `was` (another date or source, or None for a removal or delete). A change that leaves
    the own pad as it is never comes here: the pad stays the one Beancount pairs and a twin stays unused, so every
    fill keeps its pad."""
    for pad, itself in ((was, 1), (now, 0)):
        if pad is None:
            continue
        date, account, source = pad
        count = reader.pad_count(account, date, source)
        if isinstance(count, MirrorUnavailable):
            raise unavailable(count)
        if count > itself:
            raise error(ErrorCode.PAD_AMBIGUOUS, PadAmbiguousDetails(date, account, source))


def _fill_key(f: PreviewPad) -> PaddingEntry:
    return (f.pad_date, f.account, f.source, f.amount, f.commodity, f.check_account, f.check_date)


def changed_fills(
    pads: tuple[PreviewPad, ...], before: frozenset[PaddingEntry], asked: Callable[[PreviewPad], bool]
) -> list[PreviewPad]:
    """S2006's M4: the plan's padding entries (the engine's watched fills) that the generation did not have exactly
    (`before`: the pad's date, account and source, the amount and commodity, the check's account and date), except
    the ones `asked` (the check's own pad filling the edited check)."""
    return [f for f in pads if _fill_key(f) not in before and not asked(f)]


def _which(pad: PadId, commodity: str, check_account: str, check_date: str, own: PadId | None) -> tuple[object, ...]:
    """Which fill an entry is, whatever its amount: the pad (the check's own counted as one pad before and after the
    edit, which may move it or change its source), the commodity and the check."""
    return (OWN if pad == own else pad, commodity, check_account, check_date)


def lost_fills(
    pads: tuple[PreviewPad, ...],
    before: frozenset[PaddingEntry],
    own: tuple[PadId | None, PadId | None],
    asked: Callable[[PaddingEntry], bool],
) -> list[PaddingEntry]:
    """S2006's M4, the other half (red team round 1, F1): the generation's padding entries that the plan's padding has
    no fill for at all (the same pad, commodity and check; a fill whose amount changed is `changed_fills`'), except the
    ones `asked` (the check's own pad filling the edited or deleted check). `own` is the check's own pad before and
    after the change (None: none), so a fill the own pad keeps after a move is never counted gone."""
    was, now = own
    after = {_which((f.pad_date, f.account, f.source), f.commodity, f.check_account, f.check_date, now) for f in pads}
    return [
        e for e in sorted(before) if _which((e[0], e[1], e[2]), e[4], e[5], e[6], was) not in after and not asked(e)
    ]


def fill_advice(
    fills: list[PreviewPad], marks: dict[str, bool], operating: tuple[str, ...]
) -> tuple[PreviewError, ...] | DomainError:
    """Each changed fill as advice in true words, or the refusal of a fill of a security (the module's step 5)."""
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
        amount = f"{signed(f.amount)} {f.commodity}"
        end = day_before(f.check_date)
        kind = ADVICE_PAD if f.new_pad else ADVICE_EARLIER
        if f.check_account != f.account:  # a parent's pad: Beancount books it on the parent (S2000 F1, RF3-3)
            words = (
                f"After this change, the pad of the parent account {f.account}, dated {f.pad_date} from {f.source},"
                f" adds {amount} to {f.account} itself for the {f.commodity} balance check of {f.check_account} at the"
                f" end of {end}. It does not change {f.check_account}; {f.account} then holds {amount} that no account"
                " under it holds."
            )
        else:
            words = (
                f"After this change, the pad of {f.account}, dated {f.pad_date} from {f.source}, adds {amount} to meet"
                f" the {f.commodity} balance check at the end of {end}."
            )
        out.append(advice_entry(kind, about, words, f.account, f.pad_date))
    return tuple(out)


def gone_advice(gone: list[PaddingEntry]) -> tuple[PreviewError, ...]:
    """Each fill the change takes away, as advice in true words: never refused, even of a security (removing a pad's
    fill creates nothing; the module's step 5)."""
    out: list[PreviewError] = []
    for e in gone:
        pad_date, account, source, number, commodity, check_account, check_date = e
        amount = f"{signed(number)} {commodity}"
        end = day_before(check_date)
        if check_account != account:  # a parent's pad: Beancount booked it on the parent
            words = (
                f"After this change, the pad of the parent account {account}, dated {pad_date} from {source}, no"
                f" longer adds {amount} to {account} itself for the {commodity} balance check of {check_account} at"
                f" the end of {end}."
            )
        else:
            words = (
                f"After this change, the pad of {account}, dated {pad_date} from {source}, no longer adds {amount} to"
                f" meet the {commodity} balance check at the end of {end}."
            )
        out.append(advice_entry(ADVICE_EARLIER, (*e, "gone"), words, account, pad_date))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Asked:
    """What a change asks of the pads (step 5's exceptions): the check's own pad before and after it (None: none),
    and the check it fills before (its date) and after (its date; None: deleted), of the check's commodity."""

    account: str
    commodity: str
    own: tuple[PadId | None, PadId | None]
    dates: tuple[str, str | None]

    def now(self, f: PreviewPad) -> bool:
        """The own pad after the change filling the edited check: what the edit asks for."""
        _, pad = self.own
        date = self.dates[1]
        return (
            pad is not None
            and date is not None
            and (f.pad_date, f.account, f.source) == pad
            and (f.check_account, f.check_date, f.commodity) == (self.account, date, self.commodity)
        )

    def was(self, e: PaddingEntry) -> bool:
        """The own pad before the change filling the check as it was: what the change takes away as asked."""
        pad, _ = self.own
        pad_date, pad_account, source, _, commodity, check_account, check_date = e
        return (
            pad is not None
            and (pad_date, pad_account, source) == pad
            and (check_account, check_date, commodity) == (self.account, self.dates[0], self.commodity)
        )


def _advise(
    reader: Reader, operating: tuple[str, ...], asked: Asked, same_day: tuple[PreviewError, ...]
) -> Callable[[tuple[PreviewPad, ...]], tuple[PreviewError, ...] | DomainError]:
    def advise(pads: tuple[PreviewPad, ...]) -> tuple[PreviewError, ...] | DomainError:
        """Step 5 on Beancount's padding of the plan, against the pinned generation's own (fail closed)."""
        before = reader.padding_of(asked.account)  # the pads on it or above it: the engine's `watch`
        if isinstance(before, MirrorUnavailable):
            return error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable(before).answer))
        changed = changed_fills(pads, before, asked.now)
        gone = gone_advice(lost_fills(pads, before, asked.own, asked.was))
        if not changed:
            return (*same_day, *gone)
        marks = reader.currency_marks([f.commodity for f in changed])
        if isinstance(marks, MirrorUnavailable):
            return error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable(marks).answer))
        advised = fill_advice(changed, marks, operating)
        return advised if isinstance(advised, DomainError) else (*same_day, *advised, *gone)

    return advise


def _facts(reader: Reader, account: str, commodity: str, date: str) -> CheckFacts:
    facts = reader.check_facts(account, [commodity], date)
    if isinstance(facts, MirrorUnavailable):
        raise unavailable(facts)
    return facts


def _scaled(number: str, commodity: str, facts: CheckFacts) -> str:
    money = not is_security(commodity, facts.is_currency, facts.operating)
    out = at_scale(number, check_scale(commodity, facts.precision.get(commodity), money=money))
    if sum(c.isdigit() for c in out) > MAX_AMOUNT_DIGITS:
        msg = f"written at its commodity's scale, the amount would have more than {MAX_AMOUNT_DIGITS} digits"
        raise _field("/set/number", msg)
    return out


def _pad_rules(reader: Reader, account: str, source: str, commodity: str, facts: CheckFacts) -> None:
    """Step 4 (S2000's rules for a pad on the result)."""
    if source == account:
        raise _field("/pad/source", "a pad must come from another account than the one checked")
    known = reader.known_accounts([source])
    if isinstance(known, MirrorUnavailable):
        raise unavailable(known)
    if source not in known:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails((source,)))
    if facts.children:  # owner, 2026-12-16: "No Pad on a parent (Recommended)"
        raise _field(
            "/pad", f"{account} has accounts under it. Check and pad the sub-account the difference belongs to."
        )
    refusal = pad_refusal(facts.allowed, facts.posted, [commodity], facts.is_currency, facts.operating)
    if refusal is not None:
        raise error(ErrorCode.PAD_NOT_OFFERED, PadNotOfferedDetails(refusal))


def _describe_edit(day_end: str, new_day_end: str, number_changes: bool, pad: str) -> str:
    parts: list[str] = []
    if new_day_end != day_end:
        parts.append(f"move it to the end of {new_day_end}")
    if number_changes:
        parts.append("change its amount")
    if pad:
        parts.append(pad)
    return f"Change the balance check at the end of {day_end}: {', '.join(parts)}. {NOT_LISTED}"


def _keep(kept: Previewed | DomainError, summary: str) -> Proposal:
    if isinstance(kept, DomainError):
        raise kept
    return proposal_from(kept, summary)


def _binding(ctx: OpContext, name: str, reason: str | None, summary: str) -> Binding:
    return Binding(op=f"{name}@{VERSION}", proposer=ctx.caller, reason=reason, summary=summary)


def propose_check_edit(ctx: OpContext, inp: ProposeCheckEdit) -> Proposal:
    pinned = ctx.read()
    reader = pinned.reader
    t = inp.target
    account = t.account
    check = _target(reader, t)
    own = _own_pad(account, check)
    day_end = day_before(t.date)
    new_day_end = inp.set.day_end or day_end
    new_date = t.date if inp.set.day_end is None else day_after_or_none(inp.set.day_end)
    if new_date is None:
        raise _field("/set/day_end", NO_NEXT_DAY)
    facts = _facts(reader, account, check.commodity, new_date)
    number = check.amount if inp.set.number is None else _scaled(inp.set.number, check.commodity, facts)
    number_changes = number != check.amount  # the same digits and scale: `130.0` and `130.00` are two tolerances
    day_changes = new_date != t.date
    new_pad: NewPad | None
    pad_words = ""
    if inp.pad == "remove":
        if own is None:
            raise _no_pad_of_its_own("/pad", account, check)
        new_pad, pad_words = None, "remove its pad"
    elif isinstance(inp.pad, PadSource):
        same = own is not None and own.source == inp.pad.source and not day_changes
        new_pad = NewPad(own.date, own.source) if same and own is not None else NewPad(new_day_end, inp.pad.source)
        if own is None:
            pad_words = "add a pad"
        elif (own.date, own.source) != (new_pad.date, new_pad.source):
            pad_words = "change its pad" if own.source != new_pad.source else "move its pad"
    elif own is not None:
        new_pad = NewPad(new_day_end, own.source) if day_changes else NewPad(own.date, own.source)
        if day_changes and own.date != new_day_end:
            pad_words = "move its pad"
    else:
        new_pad = None
    pad_changes = (None if own is None else (own.date, own.source)) != (
        None if new_pad is None else (new_pad.date, new_pad.source)
    )
    if not (day_changes or number_changes or pad_changes):
        raise error(ErrorCode.NOTHING_TO_CHANGE)
    # A pad the edit leaves as it is is not sent, so never touched: a plugin's (no file holds it) or one written
    # twice alike does not block an amount edit (verifier round 1, V3; red team F4).
    pad_ref = _editable(own) if own is not None and pad_changes else None
    sent_pad = new_pad if pad_changes else None
    if new_pad is not None:
        _pad_rules(reader, account, new_pad.source, check.commodity, facts)
    was, now = _pad_id(account, own), None if new_pad is None else (new_pad.date, account, new_pad.source)
    if pad_changes:
        _distinct(reader, was, now)
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    summary = _describe_edit(day_end, new_day_end, number_changes, pad_words)
    same_day = same_day_advice(account, new_day_end, facts.existing) if day_changes else ()

    asked = Asked(account, check.commodity, (was, now), (t.date, new_date))

    def guard(errors: tuple[PreviewError, ...]) -> tuple[BrokenBalance, ...] | DomainError:
        refused = when_agrees(ctx.caller, account, new_date, errors)
        return refused if refused is not None else breaks_reconciled(errors, reader.passed_assertions)

    ref = CheckRef(t.date, t.key_digest, check.amount, check.commodity)
    kept = ctx.ws.preview(
        generation,
        EDIT_MUTATOR,
        edit_request(account, ref, new_date, number, pad_ref, sent_pad),
        ai=is_ai_caller(ctx.caller),
        binding=_binding(ctx, EDIT_NAME, inp.reason, summary),
        guard=guard,
        kinds=lambda names: account_kinds(names, reader.account_kinds),
        advise=_advise(reader, facts.operating, asked, same_day),
    )
    return _keep(kept, summary)


def propose_check_delete(ctx: OpContext, inp: ProposeCheckDelete) -> Proposal:
    pinned = ctx.read()
    reader = pinned.reader
    t = inp.target
    check = _target(reader, t)
    own = _own_pad(t.account, check)
    if inp.with_pad and own is None:
        raise _no_pad_of_its_own("/with_pad", t.account, check)
    pad_ref = _editable(own) if inp.with_pad and own is not None else None
    was = _pad_id(t.account, own)
    if pad_ref is not None:
        _distinct(reader, was, None)
    facts = _facts(reader, t.account, check.commodity, t.date)
    generation = pinned.number
    if generation is None:
        raise error(ErrorCode.INTERNAL)
    pad = " and its pad" if pad_ref is not None else ""
    asked = Asked(t.account, check.commodity, (was, None if pad_ref is not None else was), (t.date, None))
    summary = f"Delete the balance check at the end of {day_before(t.date)}{pad}. {NOT_LISTED}"

    def guard(errors: tuple[PreviewError, ...]) -> tuple[BrokenBalance, ...] | DomainError:
        return breaks_reconciled(errors, reader.passed_assertions)

    ref = CheckRef(t.date, t.key_digest, check.amount, check.commodity)
    kept = ctx.ws.preview(
        generation,
        DELETE_MUTATOR,
        delete_request(t.account, ref, pad_ref),
        ai=is_ai_caller(ctx.caller),
        binding=_binding(ctx, DELETE_NAME, inp.reason, summary),
        guard=guard,
        kinds=lambda names: account_kinds(names, reader.account_kinds),
        advise=_advise(reader, facts.operating, asked, ()),
    )
    return _keep(kept, summary)


_ERRORS: Final = (
    ErrorCode.TARGET_CHANGED,
    ErrorCode.TARGET_AMBIGUOUS,
    ErrorCode.TARGET_NOT_EDITABLE,
    ErrorCode.NOTHING_TO_CHANGE,
    ErrorCode.PAD_AMBIGUOUS,
    ErrorCode.PAD_NOT_OFFERED,
    ErrorCode.EARLIER_PAD_FILLS_SECURITY,
    ErrorCode.PAD_FILLS_UNKNOWN,
    ErrorCode.MIRROR_UNAVAILABLE,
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
)

PROPOSE_CHECK_EDIT = Op(
    name=EDIT_NAME,
    version=VERSION,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose changing a balance check: its day, amount or pad. The target is a check's target from accounts_get."
        " Nothing is written: the answer is a plan with its diff, new ledger errors and advice. An AI's edited check"
        " must agree with the ledger (CHECK_DOES_NOT_AGREE). changes_apply applies it."
    ),
    input=ProposeCheckEdit,
    output=Proposal,
    errors=(
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.CHECK_DOES_NOT_AGREE,
        ErrorCode.TARGET_CHANGED,
        ErrorCode.TARGET_AMBIGUOUS,
        ErrorCode.TARGET_NOT_EDITABLE,
        ErrorCode.NOTHING_TO_CHANGE,
        ErrorCode.PAD_AMBIGUOUS,
        ErrorCode.PAD_NOT_OFFERED,
        ErrorCode.EARLIER_PAD_FILLS_SECURITY,
        ErrorCode.PAD_FILLS_UNKNOWN,
        ErrorCode.MIRROR_UNAVAILABLE,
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
    run=propose_check_edit,
    use_for=("reconcile.check_edit",),
    not_for=("reconcile.check",),
)

PROPOSE_CHECK_DELETE = Op(
    name=DELETE_NAME,
    version=VERSION,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose deleting a balance check, and with with_pad its own pad. The target is a check's target from"
        " accounts_get. Nothing is written: the answer is a plan with its diff, any new ledger errors (a check its pad"
        " no longer fills) and Finzytrack's advice (what a pad then fills, or no longer fills). changes_apply applies"
        " it."
    ),
    input=ProposeCheckDelete,
    output=Proposal,
    errors=_ERRORS,
    run=propose_check_delete,
    use_for=("reconcile.check_delete",),
    not_for=("reconcile.check",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (PROPOSE_CHECK_EDIT, PROPOSE_CHECK_DELETE)
