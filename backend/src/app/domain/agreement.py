"""What the ledger needs to agree with a balance check of a number: the reconciliation gap of one check that is not in
the ledger yet, pure (S2009; A-accounts Finance meaning 8 [T7, L3-05, L3-09], UX-D8, MR3-4, MR3-6; BL-2002; EP-32).

Used by `reconcile.check_draft`, the read behind Add balance check's live line:

- **the check as it will be written** (`app.domain.check_scale`): `291.5` CHF is written `291.50` (BL-2002, S2000
  RF2-5), so its tolerance is the written number's; typed decimals are kept, nothing is rounded;
- **needs** is the check less the ledger, exact: the signed change the ledger needs to agree ("to agree, your ledger
  needs +60.00 EUR" when it is 60.00 short, UX-D8), never read from the account's kind (MR14); a zero has no sign.

**Not here yet: "agrees".** Beancount's verdict is its comparison `abs(ledger - check) > tolerance`, the
`balance-check` concept, whose home in the main sidecar is the owner's choice (ADR-0024's amendment of 2026-12-14 left
it out; BL-0602; `design/inbox/20270101-agrees-comparison-home.md`). TODO(BL-0602): the verdict, once decided.

And two rules of what the dialog offers: **`offered`**, the commodities a check of the account is offered in (its own
`open`'s, then those it holds by the day, then any typed: MR3-4, S2009 I1), and **`pending_lines`**, the pending (`!`)
transactions the ledger's figure counts, each by its net on the account and the accounts under it (MR3-6: "Your
ledger's 6,835.00 EUR counts City Gym -45.00 EUR (2026-11-29), still pending"); a transaction whose postings there
cancel out (a transfer between two sub-accounts) changes no figure and is not listed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.domain.check_scale import at_scale
from app.domain.money import exact_context

__all__ = ["MAX_PENDING", "Gap", "PendingLine", "PendingPosting", "gap", "offered", "pending_lines"]

MAX_PENDING: Final = 20
"""The most pending transactions `pending_lines` lists (newest first); it counts them all."""


@dataclass(frozen=True, slots=True)
class Gap:
    """A check of one commodity as it will be written (`written`, plain decimal text) and the change the ledger needs
    to agree with it (`needs`, check less ledger, exact)."""

    written: str
    needs: Decimal


def gap(ledger: Decimal, number: str, scale: int) -> Gap:
    """The check of `number` (plain decimal text, signed as stored) written at `scale`, against `ledger` (the
    account's balance with its sub-accounts at the check, exact)."""
    written = at_scale(number, scale)
    exact = exact_context()
    needs = exact.subtract(exact.create_decimal(written), ledger)  # exact: plain decimal text
    return Gap(written, needs if needs != 0 else needs.copy_abs())


def offered(declared: Iterable[str], held: Iterable[str], typed: Iterable[str]) -> tuple[str, ...]:
    """The commodities a check of the account is offered in, each once: its own `open`'s (`declared`, so a new
    account is checked for its opening), those it or an account under it holds by the day's end (`held`, a zero
    holding included), then any the caller typed."""
    return tuple(dict.fromkeys([*declared, *held, *typed]))


@dataclass(frozen=True, slots=True)
class PendingPosting:
    """One posting of a pending transaction on the account or an account under it: its transaction (`txn`, the load's
    ordinal), the transaction's date, payee and narration, and the posting's commodity and amount (plain text)."""

    txn: int
    date: str
    payee: str | None
    narration: str | None
    commodity: str
    amount: str


@dataclass(frozen=True, slots=True)
class PendingLine:
    """A pending transaction the ledger's figure counts: its date, payee, narration and net amount on the account."""

    date: str
    payee: str | None
    narration: str | None
    amount: Decimal


def pending_lines(postings: Sequence[PendingPosting], commodity: str) -> tuple[tuple[PendingLine, ...], int]:
    """The pending transactions with a non-zero net in `commodity` on the account, newest first (by date, then the
    load's order), at most `MAX_PENDING` of them, and how many there are."""
    exact = exact_context()
    nets: dict[int, tuple[PendingPosting, Decimal]] = {}
    for p in postings:
        if p.commodity != commodity:
            continue
        first, total = nets.get(p.txn, (p, Decimal(0)))
        nets[p.txn] = (first, exact.add(total, exact.create_decimal(p.amount)))  # exact: the mirror's text
    lines = [
        (p.date, txn, PendingLine(p.date, p.payee, p.narration, total))
        for txn, (p, total) in nets.items()
        if total != 0
    ]
    lines.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return tuple(line for _, _, line in lines[:MAX_PENDING]), len(lines)
