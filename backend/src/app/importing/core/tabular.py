"""The tabular reader: a rule's rows into lines, every row in a bucket (A-import slice I1; ADR-0027 "one tabular
reader on the kernel parsers"; INV-14; CAP-IMP-CSV, CAP-IMP-BUCKETS; inventory V 3.12-3.18 and F1, F6).

`read_rows(rows, rule)` takes a file's rows in order (`csv_rows` for CSV; slice I2 gives a spreadsheet's) and yields
one outcome per row, numbered from 1, as it reads (a stream: it holds back only the last `skip_lines_end` rows, to
know which are the footer). Each row is decided in this order:
1. within the first `skip_lines_start` rows: not a transaction, `header`; within the last `skip_lines_end`: `footer`;
2. every cell empty: `blank`;
3. no digit in any amount cell (`amount`, or both `amount_debit` and `amount_credit`): `no_amount`. A row with no
   number where the money goes moves no money: a column title row, the bank's own "beginning balance" row, a note.
   (v0.3 dropped these silently, with every other row it could not read; V 3.13);
4. the date: empty or not readable in the rule's `date_format` → rejected at the date column;
5. the amount: not readable → rejected at its column. With debit and credit columns, a cell with no digit counts as
   empty; a debit is money out (-), a credit money in (+), each taken by its size whatever sign the cell writes (as
   v0.3); when both cells hold an amount, a zero in one gives the other (`5,000.00` debit and `0.00` credit is
   -5000.00, where v0.3 read +0.00: L4-03), and two non-zero amounts are rejected (`amount_debit_and_credit`);
6. otherwise a line: the amount in the file's sign (`statement_amount`) and in the ledger's (`amount`, flipped when
   the rule's `sign` is `flip`); the payee, narration and memo cells trimmed (empty when the rule maps none); the
   balance cell read when the rule maps one (`Line.balance`), times `balance_sign`.
A missing cell (a row shorter than a column) is an empty cell.
"""

from __future__ import annotations

import csv
import io
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal
from typing import Final

from app.domain.parse import Unreadable, has_digit, parse_amount, parse_date
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.rules.model import DebitCredit, Sign, TabularRule

__all__ = ["DEBIT_AND_CREDIT", "read_rows"]

DEBIT_AND_CREDIT: Final = Unreadable(
    "amount_debit_and_credit", "The row has an amount in both the debit and the credit column."
)


def read_rows(rows: Iterable[Sequence[str]], rule: TabularRule) -> Iterator[RowOutcome]:
    """One outcome per row of `rows`, in order (module docstring)."""
    held: deque[tuple[int, Sequence[str]]] = deque()
    number = 0
    for number, cells in enumerate(rows, 1):
        if number <= rule.skip_start:
            yield NotTransaction(number, NotTransactionWhy.HEADER)
            continue
        held.append((number, cells))
        if len(held) > rule.skip_end:
            yield _read_row(*held.popleft(), rule)
    for row, _ in held:
        yield NotTransaction(row, NotTransactionWhy.FOOTER)


def _read_row(row: int, cells: Sequence[str], rule: TabularRule) -> RowOutcome:
    cols = rule.columns

    def cell(column: int | None) -> str:
        return cells[column - 1].strip() if column is not None and column <= len(cells) else ""

    if not any(c.strip() for c in cells):
        return NotTransaction(row, NotTransactionWhy.BLANK)
    match cols.amount:
        case DebitCredit(debit=debit, credit=credit):
            amount_columns = (debit, credit)
        case single:
            amount_columns = (single,)
    if not any(has_digit(cell(c)) for c in amount_columns):
        return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
    when = parse_date(cell(cols.date), rule.date_format)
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
        balance=_balance(cell(cols.balance), rule) if cols.balance is not None else None,
    )


def _amount(texts: list[str], columns: tuple[int, ...], rule: TabularRule) -> tuple[Decimal | Unreadable, int]:
    """The row's amount in the file's own sign, and its column (or the column at fault)."""
    if len(columns) == 1:
        return parse_amount(texts[0], rule.decimal_mark), columns[0]
    (debit_text, credit_text), (debit_column, credit_column) = texts, columns
    debit = parse_amount(debit_text, rule.decimal_mark) if has_digit(debit_text) else None
    credit = parse_amount(credit_text, rule.decimal_mark) if has_digit(credit_text) else None
    if isinstance(debit, Unreadable):
        return debit, debit_column
    if isinstance(credit, Unreadable):
        return credit, credit_column
    if debit is not None and credit is not None and debit != 0 and credit != 0:
        return DEBIT_AND_CREDIT, debit_column
    if credit is not None and (credit != 0 or debit is None or debit == 0):
        return abs(credit), credit_column
    if debit is not None:
        return _negated(abs(debit)), debit_column
    msg = "no amount cell holds a digit"  # read_row's no_amount bucket took that row
    raise AssertionError(msg)


def _negated(value: Decimal) -> Decimal:
    """`-value`, except that a zero stays a zero without a sign (`-0.00` would be written as such)."""
    return -value if value != 0 else value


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
