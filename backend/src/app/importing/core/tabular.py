"""The tabular reader: a rule's rows into lines, every row in a bucket (A-import slice I1; ADR-0027 "one tabular
reader on the kernel parsers"; INV-14; CAP-IMP-CSV, CAP-IMP-BUCKETS; inventory V 3.12-3.18 and F1, F6).

`read_rows(rows, rule)` takes a file's rows in order (`csv_rows` for CSV; slice I2 gives a spreadsheet's) and yields
one outcome per row, numbered from 1, as it reads (a stream: it holds back only the last `skip_lines_end` rows, to
know which are the footer). **A row that may move money is a line or listed as could not be read; it is never set
aside unasked** (INV-14 "ambiguity goes to the user"; owner, 2026-12-10). Each row is decided in this order:
1. within the first `skip_lines_start` rows: `header`; within the last `skip_lines_end`: `footer`; but a skipped row
   that reads whole as a line (its date and its amount read) is rejected (`skipped_row_reads_as_line`), so a skip
   count one too large never hides a transaction (S0282 RT-F3); so is one with a cell that holds rows (step 3);
2. every cell empty: `blank`;
3. a cell holding a line break followed by text the rule's date format reads: rejected (`cell_holds_rows`): a quote
   the file did not close where it should have has swallowed the rows after it (S0282 V-01, RT-F1);
4. more non-empty cells than the reference row (the last skipped row when it has more than one cell, a column
   header; else the first row after the skipped ones; trailing empty cells do not count): rejected (`row_width`): an
   unquoted separator has shifted the columns, so the amount column holds another cell (S0282 RT-F2);
5. no digit in any amount cell (`amount`, or both `amount_debit` and `amount_credit`): with no readable date, not a
   transaction (`no_amount`: a column title row, a note); with a readable date, empty amount cells and a number in
   the Balance column, `no_amount` keeping that balance (an opening or closing balance line, for the statement
   check); any other dated row is rejected (`amount_missing`: blank, `n/a`, or text a shift put there) (owner,
   2026-12-10: "List it; balance-only rows quiet (Recommended)");
6. the date: empty or not readable in the rule's `date_format`: rejected at the date column;
7. the amount: not readable: rejected at its column. With debit and credit columns, a cell with no digit counts as
   empty; a debit is money out (-), a credit money in (+), each taken by its size; a sign that contradicts its
   column is rejected (`amount_sign_contradicts_column`: a credit written negative, in parentheses or Dr, a debit
   written `+` or Cr; a debit written `-` or Dr agrees); when both cells hold an amount, a zero in one gives the
   other (`5,000.00` debit and `0.00` credit is -5000.00, where v0.3 read +0.00: L4-03), and two non-zero amounts
   are rejected (`amount_debit_and_credit`);
8. otherwise a line: the amount in the file's sign (`statement_amount`) and in the ledger's (`amount`, flipped when
   the rule's `sign` is `flip`); the payee, narration and memo cells trimmed (empty when the rule maps none); the
   balance cell read when the rule maps one (`Line.balance`), times `balance_sign`.
A missing cell (a row shorter than a column) is an empty cell. Signs are flipped with `copy_negate` and sizes taken
with `copy_abs`, exact at any number of digits (S0282 RT-F8).
"""

from __future__ import annotations

import csv
import io
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.domain.parse import Unreadable, has_digit, parse_amount, parse_date, parse_signed_amount
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.rules.model import DebitCredit, Sign, TabularRule

__all__ = [
    "AMOUNT_MISSING",
    "CELL_HOLDS_ROWS",
    "DEBIT_AND_CREDIT",
    "ROW_WIDTH",
    "SIGN_CONTRADICTS_COLUMN",
    "SKIPPED_READS_AS_LINE",
    "read_rows",
]

DEBIT_AND_CREDIT: Final = Unreadable(
    "amount_debit_and_credit", "The row has an amount in both the debit and the credit column."
)
SIGN_CONTRADICTS_COLUMN: Final = Unreadable(
    "amount_sign_contradicts_column", "The amount's sign contradicts its column (such as a negative credit)."
)
AMOUNT_MISSING: Final = Unreadable("amount_missing", "The row has a date but no amount.")
CELL_HOLDS_ROWS: Final = Unreadable(
    "cell_holds_rows", "A cell holds a line break and then a date: a quote in the file may not be closed."
)
ROW_WIDTH: Final = Unreadable(
    "row_width", "The row has more cells than the header: a separator inside a cell may have shifted its columns."
)
SKIPPED_READS_AS_LINE: Final = Unreadable(
    "skipped_row_reads_as_line", "The rule skips this row, but it reads as a transaction."
)
_PLACEHOLDERS: Final = frozenset("-\N{EN DASH}\N{EM DASH}")


@dataclass(slots=True)
class _Width:
    """The reference width: the last skipped row's cell count when it is a header, else the first row after it."""

    cells: int = 0
    known: bool = False


def read_rows(rows: Iterable[Sequence[str]], rule: TabularRule) -> Iterator[RowOutcome]:
    """One outcome per row of `rows`, in order (module docstring)."""
    held: deque[tuple[int, Sequence[str]]] = deque()
    width = _Width()
    for number, cells in enumerate(rows, 1):
        if number <= rule.skip_start:
            # the last skipped row is the column header when it has more than one cell; a one-cell preamble is not
            width.cells, width.known = (len(cells), True) if sum(1 for c in cells if c.strip()) > 1 else (0, False)
            yield _skipped(number, cells, rule, NotTransactionWhy.HEADER)
            continue
        held.append((number, cells))
        if len(held) > rule.skip_end:
            row, body = held.popleft()
            if not width.known:
                width.cells, width.known = len(body), True
            yield _read_row(row, body, rule, width.cells)
    for row, cells in held:
        yield _skipped(row, cells, rule, NotTransactionWhy.FOOTER)


def _skipped(row: int, cells: Sequence[str], rule: TabularRule, why: NotTransactionWhy) -> RowOutcome:
    """A header or footer row: set aside, unless it reads whole as a line (step 1)."""
    read = _read_row(row, cells, rule, None)
    if isinstance(read, Line):
        return _rejected(row, rule.columns.date, SKIPPED_READS_AS_LINE, cells, rule)
    if isinstance(read, Rejected) and read.why == CELL_HOLDS_ROWS.why:
        return read
    return NotTransaction(row, why)


def _read_row(row: int, cells: Sequence[str], rule: TabularRule, width: int | None) -> RowOutcome:
    cols = rule.columns

    def cell(column: int | None) -> str:
        return cells[column - 1].strip() if column is not None and column <= len(cells) else ""

    if not any(c.strip() for c in cells):
        return NotTransaction(row, NotTransactionWhy.BLANK)
    for n, text in enumerate(cells, 1):
        if _holds_rows(text, rule):
            return _rejected(row, n, CELL_HOLDS_ROWS, cells, rule)
    used = max(n for n, text in enumerate(cells, 1) if text.strip())
    if width is not None and used > width:
        return _rejected(row, width + 1, ROW_WIDTH, cells, rule)
    match cols.amount:
        case DebitCredit(debit=debit, credit=credit):
            amount_columns = (debit, credit)
        case single:
            amount_columns = (single,)
    when = parse_date(cell(cols.date), rule.date_format)
    balance = _balance(cell(cols.balance), rule) if cols.balance is not None else None
    if not any(has_digit(cell(c)) for c in amount_columns):
        if not isinstance(when, date):
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
        if balance is not None and not any(_filled(cell(c)) for c in amount_columns):
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT, balance)
        return _rejected(row, amount_columns[0], AMOUNT_MISSING, cells, rule)
    if isinstance(when, Unreadable):
        return _rejected(row, cols.date, when, cells, rule)
    amount, column = _amount([cell(c) for c in amount_columns], amount_columns, rule)
    if isinstance(amount, Unreadable):
        return _rejected(row, column, amount, cells, rule)
    return Line(
        row=row,
        date=when,
        amount=_negated(amount) if rule.sign is Sign.FLIP else amount,
        statement_amount=amount,
        payee=UntrustedText(cell(cols.payee)),
        narration=UntrustedText(cell(cols.narration)),
        memo=UntrustedText(cell(cols.memo)),
        balance=balance,
    )


def _holds_rows(text: str, rule: TabularRule) -> bool:
    """Whether a cell holds a line break followed by a line whose first field is a date in the rule's format."""
    if "\n" not in text and "\r" not in text:
        return False
    return any(
        isinstance(parse_date(line.split(rule.separator, 1)[0], rule.date_format), date)
        for line in text.splitlines()[1:]
    )


def _filled(text: str) -> bool:
    """A cell with anything but spaces and dash placeholders in it."""
    return any(not c.isspace() and c not in _PLACEHOLDERS for c in text)


def _amount(texts: list[str], columns: tuple[int, ...], rule: TabularRule) -> tuple[Decimal | Unreadable, int]:
    """The row's amount in the file's own sign, and its column (or the column at fault)."""
    if len(columns) == 1:
        return parse_amount(texts[0], rule.decimal_mark), columns[0]
    (debit_text, credit_text), (debit_column, credit_column) = texts, columns
    debit = parse_signed_amount(debit_text, rule.decimal_mark) if has_digit(debit_text) else None
    credit = parse_signed_amount(credit_text, rule.decimal_mark) if has_digit(credit_text) else None
    if isinstance(debit, Unreadable):
        return debit, debit_column
    if isinstance(credit, Unreadable):
        return credit, credit_column
    if debit is not None and debit[1] > 0 and debit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, debit_column
    if credit is not None and credit[1] < 0 and credit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, credit_column
    out = debit[0] if debit is not None else None
    into = credit[0] if credit is not None else None
    if out is not None and into is not None and out != 0 and into != 0:
        return DEBIT_AND_CREDIT, debit_column
    if into is not None and (into != 0 or out is None or out == 0):
        return into.copy_abs(), credit_column
    if out is not None:
        return _negated(out.copy_abs()), debit_column
    msg = "no amount cell holds a digit"  # read_row's no_amount step took that row
    raise AssertionError(msg)


def _negated(value: Decimal) -> Decimal:
    """`-value` exactly (`copy_negate`), except that a zero stays a zero without a sign."""
    return value.copy_negate() if value != 0 else value


def _balance(text: str, rule: TabularRule) -> Decimal | Unreadable | None:
    if not has_digit(text):
        return None
    balance = parse_amount(text, rule.decimal_mark)
    if isinstance(balance, Unreadable) or rule.balance_sign is Sign.AS_WRITTEN:
        return balance
    return _negated(balance)


def _rejected(row: int, column: int, why: Unreadable, cells: Sequence[str], rule: TabularRule) -> Rejected:
    out = io.StringIO()
    csv.writer(out, delimiter=rule.separator, lineterminator="").writerow(cells)
    return Rejected(row, column, why.why, why.message, UntrustedText(out.getvalue()))
