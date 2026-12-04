"""What a prepared plan does to the books, read from the contract's own load of the candidate (protocol v3;
shared-layer §2.4 item 1; S0235). Pure: it reads only what it is given.

- **`net_effect`**: per account and commodity, how much the balance changes if the plan is saved: the sum of the
  posting units over **every** transaction of the candidate's load, minus the same sum over the baseline generation's
  postings (the published mirror's `m_postings`, `mirror.store.SqliteStore.sums`), zero changes left out, ordered
  by account then commodity. The whole ledger is summed, not only the planned entries, so what Beancount itself
  changes as a result is counted too. Example: adding a 45.00 USD dinner paid by card gives `Expenses:Food +45.00
  USD` and `Liabilities:Card -45.00 USD`; if the dinner is dated before a `pad` and the `balance` it pads to, the pad's
  own transaction changes by 45.00 USD as well, and its two accounts are listed (shared-layer §3.4). Every sum is in
  the mirror's exact context (`rows.EXACT`: 64 digits, a result that would round raises), so the numbers are exact or
  there are none (the contract's step refuses, INV-06, INV-22). A posting without units, or with a number that is not
  a `Decimal`, counts on neither side, as the mirror stores no amount for it.
- **`added`**: every transaction the plan adds, as the mirror will show it: found in the candidate's parse at the line
  its insert splice put it on (`Applied.splices`, code points of the new text), with the digest of its parsed key
  (`entry_keys.digest`, the mirror's `transaction_key_digest`, S0234), and from the candidate's load at that place
  (`rows.place`) its booked postings (an amount left out shows the amount Beancount filled in, in the mirror's
  notation `rows.number`) and its `content_hash` (`rows.content_hash`, the mirror's). When no single loaded
  transaction stands at the place (a plugin removed or copied it), the hash is None and the postings are the parsed
  ones (an amount left out is None). **Exact or absent:** None when the plan does anything else than add
  transactions (a replace, a removal, a non-transaction entry), never a partial list (BL-0401 adds changed and
  removed entries).

**Stated limits** (S0235 round 1, the verifier's questions): `net_effect` is the whole ledger's difference, so a plugin
whose output depends on something other than the entries (the date it runs, as a forecast plugin's) can show changes
the plan did not cause; and each delta keeps the scale its sum has, so two legs of one transaction can show different
scales (`45.00` and `-45` when the other leg was written `-45`).
"""

from __future__ import annotations

import datetime
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.mirror.core import rows

type Sums = dict[tuple[str, str], Decimal]


@dataclass(frozen=True, slots=True)
class Delta:
    """One account's change in one commodity, in the mirror's plain notation (`rows.number`)."""

    account: str
    commodity: str
    delta: str


@dataclass(frozen=True, slots=True)
class Leg:
    """One posting of an added transaction: its account, and its units' number (`rows.number`) and commodity, None
    when it has none."""

    account: str
    amount: str | None
    commodity: str | None


@dataclass(frozen=True, slots=True)
class Added:
    """A transaction the plan adds (the module's docstring)."""

    key_digest: str
    content_hash: str | None
    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[Leg, ...]


def _units(p: port.Posting) -> tuple[str, Decimal] | None:
    """The posting's commodity and number when it has a `Decimal` number (what the mirror stores as its amount)."""
    number = getattr(p.units, "number", None)
    currency = getattr(p.units, "currency", None)
    if not isinstance(number, Decimal) or not isinstance(currency, str):
        return None
    return currency, number


def add_to(into: Sums, account: str, currency: str, number: Decimal) -> None:
    """`into[(account, currency)] += number` in the exact context (raises `decimal.Inexact` rather than round)."""
    key = (account, currency)
    into[key] = rows.EXACT.add(into.get(key, Decimal(0)), number)


def sums_of_rows(found: Iterable[tuple[object, object, object]]) -> Sums:
    """The baseline's sums from the mirror's `(account, currency, amount)` rows; a row without an amount counts
    nothing. A value that is not text raises `TypeError`, an amount that is not a number `decimal.InvalidOperation`."""
    out: Sums = {}
    for account, currency, amount in found:
        if amount is None:
            continue
        if not isinstance(account, str) or not isinstance(currency, str) or not isinstance(amount, str):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        add_to(out, account, currency, rows.EXACT.create_decimal(amount))  # exact: `amount` is text (checked above)
    return out


def sums_of_entries(entries: Iterable[port.Directive]) -> Sums:
    """The candidate's sums: every posting of every loaded transaction, as `sums_of_rows` counts the mirror's."""
    out: Sums = {}
    for entry in entries:
        if not isinstance(entry, port.Transaction):
            continue
        for p in entry.postings:
            units = _units(p)
            if units is not None:
                add_to(out, p.account, units[0], units[1])
    return out


def net_effect(
    baseline: Mapping[tuple[str, str], Decimal], candidate: Mapping[tuple[str, str], Decimal]
) -> tuple[Delta, ...]:
    """Candidate minus baseline per account and commodity, the changed ones only, by account then commodity."""
    out: list[Delta] = []
    for account, currency in sorted(set(baseline) | set(candidate)):
        change = rows.EXACT.subtract(
            candidate.get((account, currency), Decimal(0)), baseline.get((account, currency), Decimal(0))
        )
        if not change.is_zero():
            out.append(Delta(account, currency, str(rows.number(change))))
    return tuple(out)


def _legs(t: port.Transaction) -> tuple[Leg, ...]:
    out: list[Leg] = []
    for p in t.postings:
        units = _units(p)
        out.append(Leg(p.account, None, None) if units is None else Leg(p.account, rows.number(units[1]), units[0]))
    return tuple(out)


def _inserted_lines(text: str, splices: Sequence[se.Splice]) -> list[tuple[int, int]]:
    """The 1-based lines of the new text that each insert splice (an empty old span) began, first and last: a line
    belongs to the splice when it starts inside it. The first is the line of the splice's first character, or the next
    one when the splice starts in the middle of an old line (an insert at the end of a file without a final newline
    first ends that old last line: S0235 round 1, V-F1); the last is the line of its last character."""
    out: list[tuple[int, int]] = []
    for s in splices:
        if s.start == s.end and s.new:
            first = text.count("\n", 0, s.at) + 1
            if s.at > 0 and text[s.at - 1] != "\n":
                first += 1
            out.append((first, text.count("\n", 0, s.at + len(s.new) - 1) + 1))
    return out


def added(
    intent: sd.IntendedChange,
    new_texts: Mapping[str, bytes],
    splices: Mapping[str, Sequence[se.Splice]],
    parses: Mapping[str, Sequence[port.Directive]],
    loaded: Sequence[port.Directive],
) -> tuple[Added, ...] | None:
    """The transactions the plan adds (the module's docstring), or None. `new_texts`, `splices` and `parses` are per
    file the candidate's bytes, the splices made and its parsed entries; `loaded` is the candidate's load. Raises
    `ValueError` when the inserted entries found are not the intended ones (the contract's step then refuses)."""
    if intent.replaces or intent.removes:
        return None
    at_place: dict[rows.Place, list[port.Transaction]] = {}
    for entry in loaded:
        place = rows.place(entry.meta) if isinstance(entry, port.Transaction) else None
        if place is not None:
            at_place.setdefault(place, []).append(entry)  # pyright: ignore[reportArgumentType] (a Transaction)
    out: list[Added] = []
    for path in sorted({i.path for i in intent.inserts}):
        ranges = _inserted_lines(new_texts[path].decode("utf-8"), splices.get(path, ()))
        found = [e for e in parses[path] if any(a <= int(e.meta["lineno"]) <= b for a, b in ranges)]
        want = Counter(i.key for i in intent.inserts if i.path == path)
        if Counter(entry_keys.entry_key(e) for e in found) != want:
            msg = "the inserted entries found are not the intended ones"
            raise ValueError(msg)
        for entry in found:
            if not isinstance(entry, port.Transaction):
                return None
            booked = at_place.get((path, int(entry.meta["lineno"])), [])
            shown = booked[0] if len(booked) == 1 else entry
            out.append(
                Added(
                    key_digest=entry_keys.digest(entry_keys.entry_key(entry)),
                    content_hash=rows.content_hash(booked[0]) if len(booked) == 1 else None,
                    date=shown.date,
                    flag=str(shown.flag),
                    payee=shown.payee,
                    narration=shown.narration or "",
                    tags=tuple(sorted(shown.tags or ())),
                    links=tuple(sorted(shown.links or ())),
                    postings=_legs(shown),
                )
            )
    return tuple(out)
