"""The tabular reader: a rule's rows into lines, every row in a bucket (A-import slice I1; ADR-0027 "one tabular
reader on the kernel parsers"; INV-14; CAP-IMP-CSV, CAP-IMP-BUCKETS; inventory V 3.12-3.18 and F1, F6).

**The rule states its columns** (owner, 2026-12-10: "B: Rule states its columns (Recommended)"): a rule's
`column_count` is the number of cells in the bank's export, confirmed by the user once per bank. The reader takes it
as given and guesses nothing about a file's layout. `read_rows(open_rows, rule)` answers:
- **`ColumnsNotConfirmed`** when the rule has no `column_count` (a v0.3 rule, a seed, a new rule): no row is read, so
  nothing can be read wrong; the answer carries the proposal to confirm (`proposal`): the title row's width with its
  titles, never widened (the title row is the last skipped row with at least two cells holding a letter, reaching the
  rule's rightmost mapped column; never a row of asterisks), else the most common number of cells of the rows that
  hold a digit (the smaller count on a tie), never below the rule's rightmost mapped column (owner, 2026-12-10: "Yes, B
  as chosen; no heuristic (Recommended)"; S0282 V5-F1: a proposal widened to the rows' width read shifted amounts).
  Confirming writes `column_count` into the rule (the Import screen and the rule editor, A-import slices I10 and I13);
  a count the user changes by hand is taken as given;
- else the outcomes, one per row of the file `open_rows()` gives, numbered from 1. `open_rows` is called twice (a
  first pass finds how the file's debits are written; the second must see as many rows, else `ValueError`, S0282
  R3-03). Both passes are linear in the rows and hold back only the last `skip_lines_end` rows.

**No row that may move money is set aside unasked** (INV-14 "ambiguity goes to the user"; owner, 2026-12-10). Each
row is decided in this order:
1. within the first `skip_lines_start` rows: `header`; within the last `skip_lines_end`: `footer`; but a skipped row
   that reads whole as a line is listed (`skipped_row_reads_as_line`), one with a date in the rule's format (even one
   that does not exist) and a digit in an amount cell is listed with its reason, and one whose cell holds a line
   break and a date in the rule's format is listed (`cell_has_line_break`: a swallowed row);
2. every cell empty: `blank`;
3. a cell holding a line break: listed (`cell_has_line_break`), whatever the column: a quote closed late swallows the
   rows between into one cell, and a real multi-line narration is rare (owner, 2026-12-10: "B: Simplify by policy
   (Recommended)"); a quote still open at the end of the file makes it unreadable (`csv_rows`);
4. no digit in any cell: `no_amount` (a legend, a disclaimer, a note): with no digit the row has no date and no
   amount, whatever its width;
5. a value beyond the rule's `column_count`, or fewer cells than `column_count`: listed (`row_width`), before the
   no-amount step below (S0282 RT5-F4): a separator inside a cell has shifted the row, one was lost, or the row is cut
   short (owner, 2026-12-10: "so malformed rows are detected", and round 5's "Yes, B as chosen"). Empty cells beyond
   `column_count` are padding and read. An export that drops a row's empty last cells is listed the same way, with
   the advice to export it again with every column (A-import IR12 e);
6. a cell that is only `Dr` or `Cr` (any case, a dot allowed) in a column the rule does not map: listed
   (`sign_marker_unmapped`): the row's sign is written there, and the rule cannot read it (BL-0502; S0282 V5-F2);
7. no digit in any amount cell (`amount`, or both `amount_debit` and `amount_credit`): with no readable date, not a
   transaction (`no_amount`); with a readable date, empty amount cells (or placeholders) and a number in the Balance
   column, `no_amount` keeping that balance (an opening or closing balance line, for the statement check); any other
   dated row is listed (`amount_missing`) (owner, 2026-12-10: "List it; balance-only rows quiet (Recommended)");
8. the date: empty or not readable in the rule's `date_format`: listed at the date column;
9. the amount: not readable: listed at its column. With debit and credit columns, a cell that holds text with no
   digit and is no placeholder (`-`, a dash, NIL, N.A., N/A) is listed (`amount_not_a_number`: a shifted payee
   landed there, S0282 RT4-F1); a debit is money out (-), a credit money in (+), each taken by its size; a sign that
   contradicts its column is listed (`amount_sign_contradicts_column`); when the file's debits mix amounts written
   with a minus, in parentheses or with Dr and amounts written without (S0282 RT5-F6), the fewer kind is listed
   (`debit_sign_mixed`), and both kinds when they are as many (owner, 2026-12-10: "List it when signs are mixed
   (Recommended)"); when both cells hold an amount, a zero in one gives the other (L4-03), and two non-zero amounts
   are listed (`amount_debit_and_credit`);
10. otherwise a line: the amount in the file's sign (`statement_amount`) and in the ledger's (`amount`, flipped when
    the rule's `sign` is `flip`); the payee, narration and memo cells trimmed; the balance cell read when the rule
    maps one (`Line.balance`), times `balance_sign`.

Stated limit (A-import IR12 d): a shift that moves a value into a column that is empty on that row, leaving no value
beyond `column_count`, reads wrong (an empty last column such as `Ref` taking a shifted amount). Signs are
flipped with `copy_negate` and sizes taken with `copy_abs`, exact at any number of digits.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.domain.parse import (
    AMOUNT_NOT_A_NUMBER,
    DATE_NO_SUCH_DAY,
    Unreadable,
    WrittenSign,
    has_digit,
    parse_amount,
    parse_date,
    parse_signed_amount,
)
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.rules.model import DebitCredit, Sign, TabularRule

__all__ = [
    "AMOUNT_MISSING",
    "CELL_HAS_LINE_BREAK",
    "DEBIT_AND_CREDIT",
    "DEBIT_SIGN_MIXED",
    "ROW_WIDTH_WHY",
    "SIGN_CONTRADICTS_COLUMN",
    "SIGN_MARKER_UNMAPPED",
    "SKIPPED_READS_AS_LINE",
    "ColumnsNotConfirmed",
    "read_rows",
]

DEBIT_AND_CREDIT: Final = Unreadable(
    "amount_debit_and_credit", "The row has an amount in both the debit and the credit column."
)
SIGN_CONTRADICTS_COLUMN: Final = Unreadable(
    "amount_sign_contradicts_column", "The amount's sign contradicts its column (such as a negative credit)."
)
DEBIT_SIGN_MIXED: Final = Unreadable(
    "debit_sign_mixed",
    "The file's debits are written both with and without a minus; this one may be a reversal (money back in).",
)
AMOUNT_MISSING: Final = Unreadable("amount_missing", "The row has a date but no amount.")
CELL_HAS_LINE_BREAK: Final = Unreadable(
    "cell_has_line_break", "A cell holds a line break: a quote in the file may be closed too late."
)
ROW_WIDTH_WHY: Final = "row_width"
SIGN_MARKER_UNMAPPED: Final = Unreadable(
    "sign_marker_unmapped",
    "A column the rule does not read says Dr or Cr: the row's sign may be written there, which the rule cannot read"
    " yet (BL-0502, a Dr/Cr indicator column).",
)
SKIPPED_READS_AS_LINE: Final = Unreadable(
    "skipped_row_reads_as_line", "The rule skips this row, but it reads as a transaction."
)
_DASHES: Final = frozenset("-\N{EN DASH}\N{EM DASH}")
_PLACEHOLDER_WORDS: Final = frozenset({"NIL", "N.A.", "N/A"})
_SIGN_MARKERS: Final = frozenset({"DR", "CR", "DR.", "CR."})


def _beyond(columns: int) -> Unreadable:
    return Unreadable(
        ROW_WIDTH_WHY,
        f"The row has a value beyond the rule's {columns} columns: a separator inside a cell may have shifted it.",
    )


def _short(columns: int) -> Unreadable:
    return Unreadable(
        ROW_WIDTH_WHY,
        f"The row has fewer cells than the rule's {columns} columns: a separator may be lost or the row cut short. If"
        " the bank's export leaves out empty cells at the end of a row, export the file again with every column.",
    )


@dataclass(frozen=True, slots=True)
class ColumnsNotConfirmed:
    """The rule states no `column_count`: no row is read. `proposal` is the count to confirm (None for a file with no
    row to propose from); `titles` are the title row's cells when the proposal comes from it, else empty; `title_row`
    is that row's number."""

    proposal: int | None
    titles: tuple[UntrustedText, ...]
    title_row: int | None


class _Listed(StrEnum):
    """Which debits the survey lists: none, those written with a minus, those without, or both kinds."""

    NONE = "none"
    MINUS = "minus"
    UNSIGNED = "unsigned"
    BOTH = "both"


def read_rows(
    open_rows: Callable[[], Iterable[Sequence[str]]], rule: TabularRule
) -> Iterator[RowOutcome] | ColumnsNotConfirmed:
    """The proposal when the rule states no `column_count`, else one outcome per row (module docstring)."""
    if rule.column_count is None:
        return _proposal(open_rows(), rule)
    return _read(open_rows, rule, rule.column_count)


def _read(open_rows: Callable[[], Iterable[Sequence[str]]], rule: TabularRule, columns: int) -> Iterator[RowOutcome]:
    count, listed = _survey(open_rows(), rule, columns)
    held: deque[tuple[int, Sequence[str]]] = deque()
    number = 0
    for number, cells in enumerate(open_rows(), 1):
        if number <= rule.skip_start:
            yield _skipped(number, cells, rule, NotTransactionWhy.HEADER)
            continue
        held.append((number, cells))
        if len(held) > rule.skip_end:
            yield _read_row(*held.popleft(), rule, columns, listed)
    for row, cells in held:
        yield _skipped(row, cells, rule, NotTransactionWhy.FOOTER)
    if number != count:
        msg = f"open_rows gave {count} rows, then {number}: it must give the same rows each time (S0282 R3-03)"
        raise ValueError(msg)


def _proposal(rows: Iterable[Sequence[str]], rule: TabularRule) -> ColumnsNotConfirmed:
    """The column count to confirm: the title row's width, never widened; else the most common number of cells of the
    rows holding a digit, the smaller on a tie; never below the rule's rightmost mapped column (module docstring)."""
    title: tuple[int, Sequence[str]] | None = None
    widths: Counter[int] = Counter()
    held: deque[Sequence[str]] = deque()
    for number, cells in enumerate(rows, 1):
        if number <= rule.skip_start:
            if sum(1 for c in cells if _has_letter(c)) >= 2 and _last_filled(cells) >= rule.columns.highest:
                title = (number, cells)
            continue
        held.append(cells)
        if len(held) > rule.skip_end:
            body = held.popleft()
            if any(has_digit(c) for c in body):
                widths[len(body)] += 1
    if title is not None:
        row, cells = title
        width = _last_filled(cells)  # at least the rule's columns: the title row reaches them
        return ColumnsNotConfirmed(width, tuple(UntrustedText(c.strip()) for c in cells[:width]), row)
    if not widths:
        return ColumnsNotConfirmed(None, (), None)
    most = max(widths.values())
    common = min(w for w, n in widths.items() if n == most)
    return ColumnsNotConfirmed(max(common, rule.columns.highest), (), None)


def _has_letter(text: str) -> bool:
    return any(c.isalpha() for c in text)


def _survey(rows: Iterable[Sequence[str]], rule: TabularRule, columns: int) -> tuple[int, _Listed]:
    """The first pass: the rows' count and how the file's debits are written, over the data rows that fit."""
    signs: Counter[bool] = Counter()  # debits written with a minus (True) or not (False)
    held: deque[Sequence[str]] = deque()
    number = 0
    for number, cells in enumerate(rows, 1):
        if number <= rule.skip_start:
            continue
        held.append(cells)
        if len(held) <= rule.skip_end:
            continue
        body = held.popleft()
        if _shape_fault(body, rule, columns) is not None:
            continue  # listed for its width or a sign marker; it does not vote
        minus = _debit_minus(body, rule)
        if minus is not None:
            signs[minus] += 1
    with_minus, without = signs[True], signs[False]
    if not with_minus or not without:
        return number, _Listed.NONE
    if with_minus < without:
        return number, _Listed.MINUS
    if without < with_minus:
        return number, _Listed.UNSIGNED
    return number, _Listed.BOTH


def _last_filled(cells: Sequence[str]) -> int:
    """The 1-based column of a row's last non-empty cell (0 when none)."""
    return max((n for n, c in enumerate(cells, 1) if c.strip()), default=0)


def _debit_minus(cells: Sequence[str], rule: TabularRule) -> bool | None:
    """Whether the row's debit is written with a minus (or in parentheses, or Dr); None when it has no non-zero
    debit."""
    if not isinstance(rule.columns.amount, DebitCredit):
        return None
    text = _cell(cells, rule.columns.amount.debit)
    if not has_digit(text):
        return None
    read = parse_signed_amount(text, rule.decimal_mark)
    if isinstance(read, Unreadable) or read[0] == 0 or read[1] in (WrittenSign.PLUS, WrittenSign.CR):
        return None
    return read[1].negative  # a minus, parentheses or Dr (S0282 RT5-F6)


def _cell(cells: Sequence[str], column: int | None) -> str:
    return cells[column - 1].strip() if column is not None and column <= len(cells) else ""


def _skipped(row: int, cells: Sequence[str], rule: TabularRule, why: NotTransactionWhy) -> RowOutcome:
    """A header or footer row: set aside, unless it may move money or a cell holds a line break and a date (steps 1
    and 3)."""
    for n, text in enumerate(cells, 1):
        if ("\n" in text or "\r" in text) and _holds_date(text, rule):
            return _rejected(row, n, CELL_HAS_LINE_BREAK, cells, rule)
    read = _read_fields(row, cells, rule, _Listed.NONE)
    if isinstance(read, Line):
        return _rejected(row, rule.columns.date, SKIPPED_READS_AS_LINE, cells, rule)
    when = parse_date(_cell(cells, rule.columns.date), rule.date_format)
    dated = isinstance(when, date) or when == DATE_NO_SUCH_DAY
    if isinstance(read, Rejected) and dated and any(has_digit(_cell(cells, c)) for c in _amount_columns(rule)):
        return read
    return NotTransaction(row, why)


def _read_row(row: int, cells: Sequence[str], rule: TabularRule, columns: int, listed: _Listed) -> RowOutcome:
    if not any(c.strip() for c in cells):
        return NotTransaction(row, NotTransactionWhy.BLANK)
    line_break = _line_break(row, cells, rule)
    if line_break is not None:
        return line_break
    if not any(has_digit(c) for c in cells):
        return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
    fault = _shape_fault(cells, rule, columns)
    if fault is not None:
        return _rejected(row, fault[0], fault[1], cells, rule)
    return _read_fields(row, cells, rule, listed)


def _shape_fault(cells: Sequence[str], rule: TabularRule, columns: int) -> tuple[int, Unreadable] | None:
    """Steps 5 and 6: a value beyond `column_count`, fewer cells than it, or a Dr/Cr marker in an unmapped column;
    the column at fault and why."""
    if _last_filled(cells) > columns:
        return columns + 1, _beyond(columns)
    if len(cells) < columns:
        return len(cells) + 1, _short(columns)
    mapped = rule.columns.mapped
    for n, text in enumerate(cells[:columns], 1):
        if n not in mapped and text.strip().upper() in _SIGN_MARKERS:
            return n, SIGN_MARKER_UNMAPPED
    return None


def _line_break(row: int, cells: Sequence[str], rule: TabularRule) -> Rejected | None:
    for n, text in enumerate(cells, 1):
        if "\n" in text or "\r" in text:
            return _rejected(row, n, CELL_HAS_LINE_BREAK, cells, rule)
    return None


def _holds_date(text: str, rule: TabularRule) -> bool:
    """Whether a cell holds a date in the rule's format in any of its fields (a swallowed row's date)."""
    return any(
        isinstance(parse_date(field, rule.date_format), date)
        for line in text.splitlines()
        for field in line.split(rule.separator)
    )


def _amount_columns(rule: TabularRule) -> tuple[int, ...]:
    match rule.columns.amount:
        case DebitCredit(debit=debit, credit=credit):
            return (debit, credit)
        case single:
            return (single,)


def _read_fields(row: int, cells: Sequence[str], rule: TabularRule, listed: _Listed) -> RowOutcome:
    """Steps 7-9: the date, the amount and the other fields of a row."""
    cols = rule.columns
    amount_columns = _amount_columns(rule)
    when = parse_date(_cell(cells, cols.date), rule.date_format)
    balance = _balance(_cell(cells, cols.balance), rule) if cols.balance is not None else None
    if not any(has_digit(_cell(cells, c)) for c in amount_columns):
        if not isinstance(when, date):
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
        if balance is not None and not any(_filled(_cell(cells, c)) for c in amount_columns):
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT, balance)
        return _rejected(row, amount_columns[0], AMOUNT_MISSING, cells, rule)
    if isinstance(when, Unreadable):
        return _rejected(row, cols.date, when, cells, rule)
    amount, column = _amount([_cell(cells, c) for c in amount_columns], amount_columns, rule, listed)
    if isinstance(amount, Unreadable):
        return _rejected(row, column, amount, cells, rule)
    return Line(
        row=row,
        date=when,
        amount=_negated(amount) if rule.sign is Sign.FLIP else amount,
        statement_amount=amount,
        payee=UntrustedText(_cell(cells, cols.payee)),
        narration=UntrustedText(_cell(cells, cols.narration)),
        memo=UntrustedText(_cell(cells, cols.memo)),
        balance=balance,
    )


def _filled(text: str) -> bool:
    """A cell with anything in it but spaces or a placeholder (`-`, a dash, NIL, N.A., N/A)."""
    word = text.strip()
    return bool(word) and word.upper() not in _PLACEHOLDER_WORDS and any(c not in _DASHES for c in word)


def _amount(
    texts: list[str], columns: tuple[int, ...], rule: TabularRule, listed: _Listed
) -> tuple[Decimal | Unreadable, int]:
    """The row's amount in the file's own sign, and its column (or the column at fault)."""
    if len(columns) == 1:
        return parse_amount(texts[0], rule.decimal_mark), columns[0]
    (debit_text, credit_text), (debit_column, credit_column) = texts, columns
    for text, column in ((debit_text, debit_column), (credit_text, credit_column)):
        if not has_digit(text) and _filled(text):
            return AMOUNT_NOT_A_NUMBER, column  # text where an amount goes: a shifted payee (RT4-F1)
    debit = parse_signed_amount(debit_text, rule.decimal_mark) if has_digit(debit_text) else None
    credit = parse_signed_amount(credit_text, rule.decimal_mark) if has_digit(credit_text) else None
    if isinstance(debit, Unreadable):
        return debit, debit_column
    if isinstance(credit, Unreadable):
        return credit, credit_column
    if debit is not None and debit[1] in (WrittenSign.PLUS, WrittenSign.CR) and debit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, debit_column
    if credit is not None and credit[1].negative and credit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, credit_column
    if debit is not None and debit[0] != 0 and listed is not _Listed.NONE:
        minus = debit[1].negative
        if listed is _Listed.BOTH or minus == (listed is _Listed.MINUS):
            return DEBIT_SIGN_MIXED, debit_column
    out = debit[0] if debit is not None else None
    into = credit[0] if credit is not None else None
    if out is not None and into is not None and out != 0 and into != 0:
        return DEBIT_AND_CREDIT, debit_column
    if into is not None and (into != 0 or out is None or out == 0):
        return into.copy_abs(), credit_column
    if out is not None:
        return _negated(out.copy_abs()), debit_column
    msg = "no amount cell holds a digit"  # read_fields' no_amount step took that row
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
