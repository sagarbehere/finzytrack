"""An import's totals and counts (`import.drafts.totals`; A-import B.2, Part A item 5; B-J17; S1517, I6 part P3). Pure:
the operation (`app.importing.operations`) reads the lines.

- **Per source, in its one currency** (a source states one, and every line of it is in it): the money in, the money out
  (without a minus, A-J17) and the net, over every line of the source, those left out included, because that is the
  figure the statement check adds up (A-J29; here in the ledger's sign); and the same three over the lines to save. No
  sum over sources: two files of one account can hold the same lines, and two currencies have no sum (S1515, E13).
- **The lines by hand** (S1526) are a group of their own, in no file's figures, which are the statement's. They can be
  on several accounts and in several currencies, so there is one sum for each account and currency (`by_hand`); one
  whose account, currency or amount is not stated is in no sum, and counted.
- **Each line in exactly one count** (A-J23): to decide (it needs review), left out, or to save (every other line).
  `kept` says how many of the lines to save were kept by a decision.
- **The chips' counts** (S1521, I6 part P4): how many lines are under each filter of `import.drafts.list`. They overlap,
  so they do not add up. Both they and the counts above follow from `app.importing.core.session.filters_of`, which the
  filter reads too.
- **Exact** (INV-06): `app.domain.money.exact_sum`, which never rounds.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.domain.money import exact_sum, negated, plain
from app.importing.core.session import Filter, filters_of, kinds_known, shown_status

__all__ = ["Counted", "amounts", "by_hand", "counted", "opening_of"]


@dataclass(frozen=True, slots=True)
class Counted:
    """What the totals read of a line. `source_id` is None for one by hand, whose account, currency and amount can
    be."""

    source_id: str | None
    account: str | None
    currency: str | None
    amount: Decimal | None
    count: Literal["to_decide", "left_out", "to_save"]
    kept: bool
    filters: frozenset[Filter]
    kinds_known: bool


def counted(draft: Mapping[str, Any]) -> Counted:
    filters = filters_of(draft)
    count = "left_out" if "left_out" in filters else "to_decide" if "review" in filters else "to_save"
    own: Mapping[str, str | None] = draft["anchor"]
    amount = None if own["amount"] is None else Decimal(own["amount"])  # exact: the draft's amount text (`plain`)
    kept = shown_status(draft)["decision"] == "keep"
    known = kinds_known(draft["status"]["match"])
    return Counted(draft["source_id"], own["account"], own["currency"], amount, count, kept, filters, known)


def by_hand(lines: Iterable[Counted]) -> tuple[dict[tuple[str, str], list[Counted]], int]:
    """The lines by hand by account and currency, in the order first met, and how many state not all of the three."""
    groups: dict[tuple[str, str], list[Counted]] = {}
    left = 0
    for x in lines:
        if x.source_id is not None:
            continue
        if x.account is None or x.currency is None or x.amount is None:
            left += 1
        else:
            groups.setdefault((x.account, x.currency), []).append(x)
    return groups, left


def amounts(lines: Iterable[Counted]) -> dict[str, str]:
    """The money in, out and net of `lines`, all of one account and currency."""
    figures = [x.amount for x in lines if x.amount is not None]
    return {
        "money_in": plain(exact_sum(a for a in figures if a > 0)),
        "money_out": plain(negated(exact_sum(a for a in figures if a < 0))),
        "net": plain(exact_sum(figures)),
    }


def opening_of(statement: Mapping[str, Any], net: str) -> str | None:
    """A source's opening in the ledger's sign, or None. A file read before S1517 kept it in the file's own sign only:
    its closing, else its lines' sum, kept in both signs, says whether the two differ; when both are zero, nothing does
    (fix round 1, V3). An opening of zero has no sign to know (BL-1557)."""
    if "opening_ledger_sign" in statement:
        return statement["opening_ledger_sign"]
    opening: str | None = statement["opening"]
    if opening is None:
        return None
    if Decimal(opening) == 0:  # exact: the statement's amount text (`plain`)
        return opening
    for own, ledger in ((statement["closing"], statement["closing_ledger_sign"]), (statement["lines_sum"], net)):
        value = Decimal(own)  # exact: the statement's amount text (`plain`)
        if value != 0:
            same = value == Decimal(ledger)  # exact: as above
            return opening if same else plain(negated(Decimal(opening)))  # exact: as above
    return None
