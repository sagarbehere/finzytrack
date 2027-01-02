"""Whether an account holds or allows a security: the one predicate of conventions §1 (I-investments [JR2-J1],
[JR2-T12], [R15-T4], [R15-Q1]; owner, 2026-12-15: "Currency rule (Recommended)"; BL-0645; S2000).

**A security** is any commodity that may be one: a code whose commodity row says `is_currency` false (the mirror's
mark, ADR-0025), or a code with no row that is neither one of the ledger's operating currencies nor a code that was
ever a country's money in ISO 4217 (`app.domain.cash_codes.CASH`, the mirror's own list, so a code counts the same
before and after its first posting; verifier V2, S2000 round 1). So a new EUR account, whose EUR has no row until
something is posted or a `commodity` line declares it, holds money, as does one in a withdrawn currency (`BEF`); an
`open` that names gold (`XAU`) or an unrowed fund code (`ZEN-MULTIASSET-G`) allows a security. A row's mark always
wins over the code's look.

**Holds or allows**: an account holds a security when it, or any account under it, has a posting in one on any date;
it allows one when its `open` names one. The callers gather the codes (`allowed`, `posted`) for the accounts they mean:
- Pad (A-accounts §2 "Add balance check…"; `reconcile.propose_check`): "not offered on such an account or on any
  parent above one", so both the postings and the `open`s of the account's whole subtree;
- the metadata scope (`app.domain.account_keys`' `cash_only`, AC1d's G5): its complement for one account, so its own
  `open` and the postings of its subtree.
Accounts and Investments call this one predicate (EP-23); nothing else reads a code's look.

**Pad** (`pad_refusal`; A-accounts §2; owner, 2026-12-16: "Refuse Pad for a security (Recommended)"): Beancount's pad
fills whatever its next check names, so a pad is refused when the account's subtree holds or allows a security, **or
when any commodity the check names is one**: a pad on an empty account checked for 25 VTI would create 25 VTI from
equity with no cost (verifier V1, S2000 round 1).

**What a pad fills** (`pad_fills_beyond`; owner, 2026-12-16: "Ask Beancount, then refuse/advise (Recommended)", and
in round 3 "Warn from Beancount's own pad entries (Recommended)" and "Refuse, same as a new pad (Recommended)"; red
team RF-1, RF2-1, verifier X1): Beancount's `pad` stays active on its account until the account's next `pad`, and
fills the next failing check of **every** commodity on the account and the accounts under it, not only the
commodities the new check names. So what a pad fills is read from Beancount's own padding entries in the load of the
plan (the engine's `ledger.core.pads`), never predicted or read from summed balances: a fill other than the new pad's
fill of a check the plan adds is beyond what was asked (a new pad taking over a later check, or an older pad filling
the new check when none was asked). The operation refuses a fill of a security and advises on any other.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Literal, Protocol

from app.domain.cash_codes import CASH

__all__ = [
    "PadFill",
    "PadRefusal",
    "PadWithheld",
    "holds_or_allows_security",
    "is_security",
    "pad_fills_beyond",
    "pad_refusal",
    "pad_withheld",
]


def is_security(code: str, marks: Mapping[str, bool], operating: Collection[str]) -> bool:
    """Whether `code` may be a security (the module's first rule): `marks` is the mirror's `is_currency` for the codes
    it has a row for, `operating` the ledger's operating currencies."""
    mark = marks.get(code)
    if mark is not None:
        return not mark
    return code not in operating and code not in CASH


def holds_or_allows_security(
    allowed: Iterable[str], posted: Iterable[str], marks: Mapping[str, bool], operating: Collection[str]
) -> bool:
    """Whether any code the `open`s name (`allowed`) or the postings hold (`posted`) is a security (the module's
    second rule; the caller chooses whose `open`s and postings)."""
    return any(is_security(code, marks, operating) for codes in (allowed, posted) for code in codes)


type PadRefusal = Literal["holds_security", "checks_security"]
type PadWithheld = Literal["has_accounts_under_it", "holds_security", "checks_security"]


def pad_refusal(
    allowed: Iterable[str],
    posted: Iterable[str],
    checked: Iterable[str],
    marks: Mapping[str, bool],
    operating: Collection[str],
) -> PadRefusal | None:
    """Why a pad is refused on a check of `checked` before it is planned (the module's Pad rule), or None: `allowed`
    and `posted` are the codes of the account's whole subtree (`holds_security`), `checked` the commodities the check
    names (`checks_security`). What the plan's pad fills is `pad_fills_beyond`'s, after the plan."""
    if holds_or_allows_security(allowed, posted, marks, operating):
        return "holds_security"
    if any(is_security(code, marks, operating) for code in checked):
        return "checks_security"
    return None


def pad_withheld(
    children: bool,
    allowed: Iterable[str],
    posted: Iterable[str],
    checked: Iterable[str],
    marks: Mapping[str, bool],
    operating: Collection[str],
) -> PadWithheld | None:
    """Why Pad is not offered on a check, in the one order `reconcile.propose_check` refuses it and
    `reconcile.check_draft` tells it (S2009 fix round 1, F4): `has_accounts_under_it` when a sub-account a pad could
    reach lies under the account (`children`; owner, 2026-12-16: "No Pad on a parent (Recommended)"), then
    `pad_refusal`'s reasons; None: offered."""
    if children:
        return "has_accounts_under_it"
    return pad_refusal(allowed, posted, checked, marks, operating)


class PadFill(Protocol):
    """What `pad_fills_beyond` reads of one of Beancount's padding entries: whether the plan inserted its pad and its
    check (the sidecar's `PreviewPad`, protocol v7)."""

    @property
    def new_pad(self) -> bool: ...

    @property
    def new_check(self) -> bool: ...


def pad_fills_beyond[F: PadFill](fills: Iterable[F]) -> list[F]:
    """Of the padding entries of a balance check's plan (Beancount's own, the module's last rule), those beyond what
    was asked: every fill except the new pad's fill of a check the plan adds (a new pad filling an older check, or an
    older pad filling a new check), in the order given."""
    return [f for f in fills if not (f.new_pad and f.new_check)]
