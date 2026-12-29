"""The buckets (INV-14; CAP-IMP-BUCKETS; `design/specs/verticals/A-import.md` B.2 "The buckets"): every row of a
file lands in exactly one of three, and the counts add up.

- `Line`: a row that is a transaction to import.
- `NotTransaction`: a row that holds no money, recognised and named: `header` and `footer` (the lines the rule's
  `skip_lines_start` and `skip_lines_end` cut off, one row each, unless the reader lists them; each carries its text
  for the window),
  `blank` (every cell empty),
  `no_amount` (no digit in any amount cell and no readable date: a column title row, a note; or a date, empty amount
  cells and a Balance cell that reads as a number: an opening or closing balance line, whose balance it keeps).
- `Rejected`: a row with an amount that cannot be read as a line, with the column and the reason. Its `raw_line` is
  the row as the file has it, for the window only (A-import T15): an agent gets the row, the column and the reason,
  which quote nothing of the file.

`tally` counts a reader's outcomes: `rows == lines + len(not_transactions) + len(rejected)`, and the rows are
numbered 1 to `rows` with none missing or repeated (it refuses a stream that breaks this, so a reader that drops or
doubles a row fails loudly).
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.domain.parse import Unreadable
from app.domain.text import UntrustedText

__all__ = [
    "CUT_SHORT",
    "RAW_LIMIT",
    "Buckets",
    "Line",
    "NotTransaction",
    "NotTransactionWhy",
    "Rejected",
    "RowOutcome",
    "UnreadableFile",
    "raw_text",
    "tally",
]

RAW_LIMIT: Final = 128 * 1024
"""Characters of a row's text kept for the window (A-import T15; the CSV cell limit's number, A-import B.3)."""
CUT_SHORT: Final = " [cut short]"
"""What ends a row's text cut at `RAW_LIMIT`."""


class NotTransactionWhy(StrEnum):
    HEADER = "header"
    FOOTER = "footer"
    BLANK = "blank"
    NO_AMOUNT = "no_amount"


@dataclass(frozen=True, slots=True)
class Line:
    """A transaction row. `amount` is in the ledger's sign (after the rule's `sign`), `statement_amount` in the
    file's own sign (what the statement check adds up, A-import D2). `balance` is the row's Balance cell (times the
    rule's `balance_sign`): `None` when the rule has no balance column or the cell has no digit, an `Unreadable` when
    it cannot be read (a break for the statement check, never a reason to reject the line; A-import B.2).
    `reference` is the bank's own id for the line when the file states one (OFX's FITID, S0304), for exact matching
    later (A-import "Already in your ledger"); None from the tabular reader. The matcher keys it as an OFX id
    (`v1:ofx:`), but never for a row an AI app sent, whose word for an id is not the bank's
    (`app.importing.matching.stated_keys`; S1518). So a rule's `reference` column, when built, must key its value by its
    own kind (S1510 DR-9), added to `app.domain.match.BANK_KINDS` (fix round 6: only a bank kind makes a line
    identical)."""

    row: int
    date: date
    amount: Decimal
    statement_amount: Decimal
    payee: UntrustedText
    narration: UntrustedText
    memo: UntrustedText
    balance: Decimal | Unreadable | None
    reference: UntrustedText | None = None


@dataclass(frozen=True, slots=True)
class NotTransaction:
    """A row that holds no money. `balance` is set on a `no_amount` row with a date, empty amount cells and a Balance
    cell that reads as a number (an opening or closing balance line): the statement check reads it (owner,
    2026-12-10). A Balance cell that does not read is no balance: that row is listed (S0282 RT8-F3). `raw_line` is set
    on a `header` or `footer` row: the row as the file has it, for the window only (A-import Flow 1 step 3, T15: an
    agent gets the count and the row numbers, never the text; S0282 R8V-F2). It has no bound of its own: the rule's
    skip counts say how many lines, and a line is as long as the file makes it (a body cell has `csv_rows`'s cell
    limit)."""

    row: int
    why: NotTransactionWhy
    balance: Decimal | None = None
    raw_line: UntrustedText | None = None


@dataclass(frozen=True, slots=True)
class Rejected:
    """A row that could not be read: `column` is the 1-based column of the cell at fault (None for a row an AI app sent,
    which has named fields and no columns: `app.importing.staging`, S1518), `why` and `message` say what is wrong
    (`app.domain.parse`'s reasons, and `app.importing.core.tabular`'s own)."""

    row: int
    column: int | None
    why: str
    message: str
    raw_line: UntrustedText


type RowOutcome = Line | NotTransaction | Rejected


@dataclass(frozen=True, slots=True)
class Buckets:
    rows: int
    lines: int
    not_transactions: tuple[NotTransaction, ...]
    rejected: tuple[Rejected, ...]


def tally(outcomes: Iterable[RowOutcome]) -> Buckets:
    """The counts of a reader's outcomes; a `ValueError` when its rows are not 1, 2, 3, … in order."""
    rows = lines = 0
    not_transactions: list[NotTransaction] = []
    rejected: list[Rejected] = []
    for outcome in outcomes:
        rows += 1
        if outcome.row != rows:
            msg = f"row {outcome.row} where row {rows} was expected: a row was dropped or counted twice"
            raise ValueError(msg)
        match outcome:
            case Line():
                lines += 1
            case NotTransaction():
                not_transactions.append(outcome)
            case Rejected():
                rejected.append(outcome)
    return Buckets(rows, lines, tuple(not_transactions), tuple(rejected))


class UnreadableFile(Exception):
    """The file cannot be read as the rule says; `message` says why, quoting nothing of the file."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def raw_text(pieces: Iterable[str]) -> UntrustedText:
    """A row's text for the window only (A-import T15), written piece by piece up to `RAW_LIMIT` characters, then
    marked `CUT_SHORT`: it stops there, so a row of many long pieces is never built whole (S0296 RT-1)."""
    out = io.StringIO()
    for piece in pieces:
        out.write(piece)
        if out.tell() > RAW_LIMIT:
            return UntrustedText(out.getvalue()[:RAW_LIMIT] + CUT_SHORT)
    return UntrustedText(out.getvalue())
