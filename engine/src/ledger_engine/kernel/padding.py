"""Beancount's padding, read as it states it: the one reader of "which `pad` fills which `balance`" (S1070, broad
review BR-8: the mirror's pad pairing and the contract's fills read it two ways, with two place rules). Pure.

Beancount's `pad` (`beancount.ops.pad`, 3.2.3) adds, for each check it fills, a transaction flagged `P` (`PADDING`)
dated the pad's day, whose metadata is a copy of the pad's and whose two postings (the pad's account, then its source)
carry the check's metadata, in the check's commodity. So each padding transaction states five facts: its pad's place
(`filename` and `lineno`, as written: a user's own `lineno:` or `filename:` line is a place like any other,
`place.key`), date, account and source, and its check's place and commodity. Nothing else is read, and nothing is
worked out from Beancount's rule (which pad is active, which check fails).

- **Its pads** (`Padding.pads`): every `pad` that matches all four of the pad's facts. They are alike in everything a
  fill names; none means the transaction is no pad's (a transaction the ledger itself flags `P`), and it is not read.
- **Its checks** (`Padding.checks`): every `balance` at the check's place, in its commodity. One, or several alike in
  account and date: the check is told (`Padding.check`). None (no balance stands there: a plugin rebuilt it), or
  several that differ (two checks share one place: a user's `lineno:` or `filename:` line, a plugin's checks): it is
  not told, and `check` is None. A reader that needs it refuses (`ledger.core.pads.FillsUnknown`); it is never guessed.

**Beancount's shape** (`Padding.exact`): exactly two postings, first the pad's account, then its source, and a `pad` at
the transaction's place with its date, account and source. A transaction flagged `P` at a pad's place in any other shape
(a plugin reordered, added or removed a posting, or changed what the pad states; a user's own `P` transaction whose
`lineno:` line claims a pad's place) is read too, with the pads at that place dated its day (else every pad there) and
the checks at its first posting's place in that posting's commodity, but not as Beancount's statement: the mirror pairs
it by place as v0.2.2 did, and a fill the plan needs from it is unknown (`ledger.core.pads.FillsUnknown`; verifier round
2, V2-3). A transaction flagged `P` at no pad's place is no padding.

Its readers: the mirror's `balance_assertions.pad_date` (`mirror.core.rows.pad_pairing`) and the write contract's
fills (`ledger.core.pads.plan_fills`). The padding flag is read nowhere else
(`tests/architecture/test_kernel_homes.py`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from ledger_engine.kernel import place
from ledger_engine.ledger import beancount_port as port

__all__ = ["PADDING", "Padding", "read"]

PADDING: Final = "P"
"""Beancount's flag on the transactions its `pad` adds (`beancount.core.flags.FLAG_PADDING`)."""


@dataclass(frozen=True, slots=True)
class Padding:
    """One padding transaction of a load, with every `pad` and every `balance` its stated facts match (the module's
    docstring)."""

    transaction: port.Transaction
    pads: tuple[port.Pad, ...]
    checks: tuple[port.Balance, ...]
    exact: bool
    """Beancount's shape (the module's docstring); False: read by place only."""
    placed: tuple[port.Pad, ...]
    """Every `pad` at the transaction's place, whatever its date and accounts: the pads a change that needs this
    padding may be about when it is not Beancount's shape (verifier round 4, V4-1)."""

    @property
    def into(self) -> port.Posting:
        """The posting on the pad's own account (the first: `beancount.ops.pad`)."""
        return self.transaction.postings[0]

    @property
    def pad(self) -> port.Pad:
        """Its pad: the first of `pads`. For Beancount's shape all of them are alike in place, date, account and
        source; for another shape they are alike in place and, when any is dated the padding's day, in date, and may
        differ in account and source (the mirror shows this first one, v0.2.2's answer)."""
        return self.pads[0]

    @property
    def check(self) -> port.Balance | None:
        """Its check, when told: the first of `checks` when every one has the same account and date (what a fill
        names), else None (none, or two that differ)."""
        if not self.checks:
            return None
        first = self.checks[0]
        if any((c.account, c.date) != (first.account, first.date) for c in self.checks[1:]):
            return None
        return first


def read(entries: Iterable[port.Directive]) -> tuple[Padding, ...]:
    """Every padding transaction of `entries` (a load's, in its order), with its pads and checks."""
    loaded = list(entries)
    pads: dict[place.Key, list[port.Pad]] = {}
    checks: dict[tuple[place.Key, str], list[port.Balance]] = {}
    for e in loaded:
        if isinstance(e, port.Pad) and (at := place.key(e.meta)) is not None:
            pads.setdefault(at, []).append(e)
        elif isinstance(e, port.Balance) and (at := place.key(e.meta)) is not None:
            checks.setdefault((at, e.amount.currency), []).append(e)
    out: list[Padding] = []
    for e in loaded:
        if not isinstance(e, port.Transaction) or e.flag != PADDING or not e.postings:
            continue
        at = place.key(e.meta)
        placed = tuple([] if at is None else pads.get(at, []))
        if not placed:
            continue  # no pad's: a transaction the ledger flags `P` itself
        into = e.postings[0]
        stated = len(e.postings) == 2 and tuple(
            p for p in placed if (p.date, p.account, p.source_account) == (e.date, into.account, e.postings[1].account)
        )
        spot = place.key(into.meta)
        currency = None if into.units is None else into.units.currency
        found = () if spot is None or currency is None else tuple(checks.get((spot, currency), ()))
        dated = tuple(p for p in placed if p.date == e.date)  # Beancount dates the padding its pad's day
        out.append(Padding(e, stated or dated or placed, found, bool(stated), placed))
    return tuple(out)
