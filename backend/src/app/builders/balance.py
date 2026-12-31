"""The requests of the engine's `balance.*` producers (`ledger_engine.ledger.core.balance_add`, `balance_edit`; S2000,
S2006; A-accounts B.4): every key present, dates as `YYYY-MM-DD`, numbers in plain notation already at their scale.

A check is dated the day after the end it states (ADR-0028), so its callers pass the check's own date (`day_after`
of the user's `day_end`); a pad Finzytrack writes is dated the day before its check (`day_before`), Add's shape.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

__all__ = [
    "NO_NEXT_DAY",
    "CheckRef",
    "NewPad",
    "PadRef",
    "add_request",
    "day_after",
    "day_after_or_none",
    "day_before",
    "delete_request",
    "edit_request",
]


def day_after(day: str) -> str:
    """The date of a check that states the balance at the end of `day` (ADR-0028)."""
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()


NO_NEXT_DAY: Final = "the check is dated the next day, and this day has none"
"""The field message for a check asked at the end of the calendar's last day (`day_after_or_none` is None)."""


def day_after_or_none(day: str) -> str | None:
    """`day_after`, or None for the calendar's last day, which has no day after (an `as_of` there cuts nothing; a check
    cannot state its end)."""
    date = datetime.date.fromisoformat(day)
    return None if date == datetime.date.max else (date + datetime.timedelta(days=1)).isoformat()


def day_before(day: str) -> str:
    """The end of the day a check dated `day` states, and the date of the pad Finzytrack writes for it."""
    return (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()


@dataclass(frozen=True, slots=True)
class CheckRef:
    """A check as the generation holds it: its date, key digest, number as written and commodity (the guard's tuple
    with the reference, A-accounts [T15])."""

    date: str
    key_digest: str
    number: str
    commodity: str


@dataclass(frozen=True, slots=True)
class PadRef:
    """The check's own pad as the generation holds it: its date, key digest and source."""

    date: str
    key_digest: str
    source: str


@dataclass(frozen=True, slots=True)
class NewPad:
    """A pad after an edit: its date and source."""

    date: str
    source: str


def add_request(account: str, date: str, amounts: Sequence[tuple[str, str]], pad_from: str | None) -> dict[str, object]:
    """`balance.add`'s request: one check per `(number, commodity)` dated `date`, and a pad from `pad_from`."""
    return {
        "account": account,
        "date": date,
        "amounts": [{"number": n, "commodity": c} for n, c in amounts],
        "pad_from": pad_from,
    }


def _check(c: CheckRef) -> dict[str, object]:
    return {"date": c.date, "key_digest": c.key_digest, "number": c.number, "commodity": c.commodity}


def _pad(p: PadRef | None) -> dict[str, object] | None:
    return None if p is None else {"date": p.date, "key_digest": p.key_digest, "source": p.source}


def edit_request(
    account: str, check: CheckRef, date: str, number: str, pad: PadRef | None, new_pad: NewPad | None
) -> dict[str, object]:
    """`balance.edit`'s request: the check (and its own pad as read) after the edit."""
    return {
        "account": account,
        "check": _check(check),
        "new": {"date": date, "number": number},
        "pad": _pad(pad),
        "new_pad": None if new_pad is None else {"date": new_pad.date, "source": new_pad.source},
    }


def delete_request(account: str, check: CheckRef, pad: PadRef | None) -> dict[str, object]:
    """`balance.delete`'s request: the check, and its own pad when it goes too."""
    return {"account": account, "check": _check(check), "pad": _pad(pad)}
