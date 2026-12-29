"""An import's totals and counts (`import.drafts.totals`; A-import B.2, Part A item 5; B-J17; S1517, I6 part P3). Pure:
the operation (`app.importing.operations`) reads the lines.

- **Per source, in its one currency** (a source states one, and every line of it is in it): the money in, the money out
  (without a minus, A-J17) and the net, over every line of the source, those left out included, because that is the
  figure the statement check adds up (A-J29; here in the ledger's sign); and the same three over the lines to save. No
  sum over sources: two files of one account can hold the same lines, and two currencies have no sum (S1515, E13).
- **Each line in exactly one count** (A-J23): to decide (it needs review), left out, or to save (every other line).
  `kept` says how many of the lines to save were kept by a decision.
- **Exact** (INV-06): `app.domain.money.exact_sum`, which never rounds.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.domain.money import exact_sum, negated, plain
from app.importing.core.session import shown_status

__all__ = ["Counted", "amounts", "counted"]


@dataclass(frozen=True, slots=True)
class Counted:
    """What the totals read of a line."""

    source_id: str
    amount: Decimal
    count: Literal["to_decide", "left_out", "to_save"]
    kept: bool


def counted(draft: Mapping[str, Any]) -> Counted:
    status = shown_status(draft)
    decision = status["decision"]
    count = "left_out" if decision == "leave_out" else "to_decide" if "review" in status["needs"] else "to_save"
    amount = Decimal(draft["anchor"]["amount"])  # exact: the draft's amount text (`plain`)
    return Counted(draft["source_id"], amount, count, decision == "keep")


def amounts(lines: Iterable[Counted]) -> dict[str, str]:
    """The money in, out and net of `lines`, all of one source."""
    figures = [x.amount for x in lines]
    return {
        "money_in": plain(exact_sum(a for a in figures if a > 0)),
        "money_out": plain(negated(exact_sum(a for a in figures if a < 0))),
        "net": plain(exact_sum(figures)),
    }
