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

**Pad** (`pad_refused`; A-accounts §2; owner, 2026-12-16: "Refuse Pad for a security (Recommended)"): Beancount's pad
fills whatever its next check names, so a pad is refused when the account's subtree holds or allows a security, **or
when any commodity the check names is one**: a pad on an empty account checked for 25 VTI would create 25 VTI from
equity with no cost (verifier V1, S2000 round 1).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping

from app.domain.cash_codes import CASH

__all__ = ["holds_or_allows_security", "is_security", "pad_refused"]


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


def pad_refused(
    allowed: Iterable[str],
    posted: Iterable[str],
    checked: Iterable[str],
    marks: Mapping[str, bool],
    operating: Collection[str],
) -> bool:
    """Whether a pad is refused on a check of `checked` (the module's Pad rule): `allowed` and `posted` are the codes of
    the account's whole subtree, `checked` the commodities the check names."""
    return holds_or_allows_security(allowed, posted, marks, operating) or any(
        is_security(code, marks, operating) for code in checked
    )
