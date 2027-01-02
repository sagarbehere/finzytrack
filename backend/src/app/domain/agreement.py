"""The difference between a balance check of a number and the ledger, for a check not in the ledger yet, pure
(S2009; A-accounts Finance meaning 8 [L3-05, L3-09], MR3-4, MR3-6; BL-2002; EP-32).

Used by `reconcile.check_draft`, the read behind Add balance check:

- **the check as it will be written** (`app.domain.check_scale`): `291.5` CHF is written `291.50` (BL-2002, S2000
  RF2-5); typed decimals are kept, nothing is rounded;
- **difference** is the written check less the ledger, exact, its sign the numbers' own (MR14: never read from the
  account's kind); a zero has no sign. It is a plain difference, never a verdict: whether the check agrees is
  Beancount's, told at the save (owner, 2027-01-02: "1: No verdict before Save",
  `design/inbox/answered/20270101-agrees-comparison-home.md`), so a difference within the tolerance (0.004 against a
  check written `6855.00`) is not "what the ledger needs".

And the rules of what the dialog offers: **`offered`** and **`outside_open`**, the commodities a check of the account
is offered in (those its own `open` names, else those it holds by the day, then any typed: MR3-4, S2009 I1 as amended
in fix round 1), and **`pending_lines`**, the pending (`!`)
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

__all__ = ["MAX_PENDING", "Gap", "PendingLine", "PendingPosting", "gap", "offered", "outside_open", "pending_lines"]

MAX_PENDING: Final = 20
"""The most pending transactions `pending_lines` lists (newest first); it counts them all."""


@dataclass(frozen=True, slots=True)
class Gap:
    """A check of one commodity as it will be written (`written`, plain decimal text) and its difference from the
    ledger (`difference`, check less ledger, exact)."""

    written: str
    difference: Decimal


def gap(ledger: Decimal, number: str, scale: int) -> Gap:
    """The check of `number` (plain decimal text, signed as stored) written at `scale`, against `ledger` (the
    account's balance with its sub-accounts at the check, exact)."""
    written = at_scale(number, scale)
    exact = exact_context()
    difference = exact.subtract(exact.create_decimal(written), ledger)  # exact: plain decimal text
    return Gap(written, difference if difference != 0 else difference.copy_abs())


def offered(declared: Sequence[str], held: Iterable[str], typed: Iterable[str]) -> tuple[str, ...]:
    """The commodities a check of the account is offered in, each once. When its own `open` names commodities
    (`declared`), those only: Beancount refuses a balance check in any other ("Invalid currency"), so a commodity held
    only by an account under it is not offered (S2009 fix round 1, RTF-2; a typed one outside is `outside_open`'s).
    When it names none (any commodity), those it or an account under it holds by the day's end (`held`, a zero
    holding included), then any the caller typed."""
    if declared:
        return tuple(dict.fromkeys(declared))
    return tuple(dict.fromkeys([*held, *typed]))


def outside_open(declared: Sequence[str], typed: Sequence[str]) -> tuple[int, ...]:
    """The places in `typed` of the commodities the account's own `open` does not allow (none when it allows any)."""
    if not declared:
        return ()
    return tuple(i for i, code in enumerate(typed) if code not in declared)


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
