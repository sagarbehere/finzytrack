"""The tabular reader: a rule's rows into lines, every row in a bucket (A-import slice I1; ADR-0027 "one tabular
reader on the kernel parsers"; INV-14; CAP-IMP-CSV, CAP-IMP-BUCKETS; inventory V 3.12-3.18 and F1, F6).

`read_rows(open_rows, rule)` reads a file's rows twice through `open_rows()`, which gives them in order each time
(`csv_rows` over the file's bytes for CSV; slice I2 gives a spreadsheet's). The first pass surveys the file: the
header's titled width, its **usual cell count** and how its debits are written. The second pass must see as many rows
as the first, else `ValueError` (a caller that hands one iterator twice; S0282 R3-03). The second yields one outcome
per row, numbered from 1, as it reads. Both passes are linear in the rows and hold back only the last
`skip_lines_end` rows, to know which are the footer.

**No row that may move money is set aside unasked** (INV-14 "ambiguity goes to the user"; owner, 2026-12-10): a data
row with a digit in an amount cell, or with a readable date, is a line or listed as could not be read; so is a
skipped row with a date in the rule's format and a digit in an amount cell. Each row is decided in this order:
1. within the first `skip_lines_start` rows: `header`; within the last `skip_lines_end`: `footer`; but a skipped row
   that reads whole as a line is listed (`skipped_row_reads_as_line`), and one with a date in the rule's format (even
   one that does not exist) and a digit in an amount cell is listed with its reason (S0282 RT-F3, F4);
2. every cell empty: `blank`;
3. a data row's cell holding a line break: listed (`cell_has_line_break`), whatever the column: a quote closed late
   swallows the rows between into one cell, and a real multi-line narration is rare (owner, 2026-12-10: "B: Simplify
   by policy (Recommended)"); in a skipped row only when the cell also holds a date in the rule's format (a
   swallowed row; a multi-line address in a preamble stays a header; R3-02); a quote still open at the end of the
   file makes it unreadable (`csv_rows`);
4. no digit in any cell: `no_amount` (a legend, a disclaimer, "Page one"); such rows set no count;
5. a value past the header's titled columns: listed (`row_width`; owner, 2026-12-10: "(a) Trust the header
   (Recommended)"); a cell count other than the file's usual one: listed (`row_width`): an unquoted separator has
   shifted the columns, or the row is cut short (same answer). Counts include trailing empty cells, on every row
   alike;
6. no digit in any amount cell (`amount`, or both `amount_debit` and `amount_credit`): with no readable date, not a
   transaction (`no_amount`: a column title row, a note); with a readable date, empty amount cells and a number in
   the Balance column, `no_amount` keeping that balance (an opening or closing balance line, for the statement
   check); any other dated row is listed (`amount_missing`) (owner, 2026-12-10: "List it; balance-only rows quiet
   (Recommended)");
7. the date: empty or not readable in the rule's `date_format`: listed at the date column;
8. the amount: not readable: listed at its column. With debit and credit columns, a cell with no digit counts as
   empty; a debit is money out (-), a credit money in (+), each taken by its size; a sign that contradicts its
   column is listed (`amount_sign_contradicts_column`: a credit written with a minus, in parentheses or Dr, a debit
   written `+` or Cr); when the file's debits mix amounts written with a minus (or in parentheses) and amounts
   written without, the fewer kind is listed (`debit_sign_mixed`: a minus on a debit is often a reversal, money back
   in), and both kinds when they are as many (owner, 2026-12-10: "List it when signs are mixed (Recommended)"); a
   file whose debits all carry a minus reads normally; when both cells hold an amount, a zero in one gives the other
   (`5,000.00` debit and `0.00` credit is -5000.00, where v0.3 read +0.00: L4-03), and two non-zero amounts are
   listed (`amount_debit_and_credit`);
9. otherwise a line: the amount in the file's sign (`statement_amount`) and in the ledger's (`amount`, flipped when
   the rule's `sign` is `flip`); the payee, narration and memo cells trimmed (empty when the rule maps none); the
   balance cell read when the rule maps one (`Line.balance`), times `balance_sign`.

The header is the last skipped row when it has more than one cell; its titled width is its last non-empty cell. The
usual cell count is the count held by more than half of the data rows that hold a digit. When exactly two counts are
held by as many rows, the one whose rows hold nothing past the header's titled columns wins (padding against a
shift; RT3-F4), else the header's own count when it is one of the two; any other split refuses the file
(`UnreadableFile`): the reader cannot tell which rows are shifted. With a header, a usual count other than the
header's refuses the file when its rows hold values past the titled columns (most rows shifted the same way, such as
amounts with an unquoted thousands comma); when they hold nothing there, it is padding and reads. Without a header,
the majority alone decides (stated limit: most rows shifted alike then read wrong; A-import IR12). A shift absorbed
by an empty last titled column (an empty `Ref` taking the shifted amount) leaves the row within the header and reads
wrong (stated limit, IR12). The file is also refused when every data row has fewer cells than the rule's highest
column (the rule's `separator` does not split this file). A missing cell (a row of the usual count shorter than a
mapped column) is an empty cell. Signs are flipped with `copy_negate` and sizes taken with `copy_abs`, exact at any
number of digits.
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
    DATE_NO_SUCH_DAY,
    Unreadable,
    WrittenSign,
    has_digit,
    parse_amount,
    parse_date,
    parse_signed_amount,
)
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome, UnreadableFile
from app.importing.rules.model import DebitCredit, Sign, TabularRule

__all__ = [
    "AMOUNT_MISSING",
    "CELL_HAS_LINE_BREAK",
    "DEBIT_AND_CREDIT",
    "DEBIT_SIGN_MIXED",
    "ROW_WIDTH_WHY",
    "SIGN_CONTRADICTS_COLUMN",
    "SKIPPED_READS_AS_LINE",
    "beyond_header",
    "read_rows",
    "row_width",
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
SKIPPED_READS_AS_LINE: Final = Unreadable(
    "skipped_row_reads_as_line", "The rule skips this row, but it reads as a transaction."
)
_PLACEHOLDERS: Final = frozenset("-\N{EN DASH}\N{EM DASH}")


def row_width(cells: int, usual: int) -> Unreadable:
    """The `row_width` reason, naming the row's cell count and the file's usual one (no file content)."""
    return Unreadable(
        ROW_WIDTH_WHY,
        f"The row has {cells} cells where the file's rows have {usual}: a separator inside a cell, or a cell left out, "
        "has shifted its columns.",
    )


def beyond_header(titled: int) -> Unreadable:
    """The `row_width` reason for a value past the header's titled columns (owner, 2026-12-10)."""
    return Unreadable(
        ROW_WIDTH_WHY,
        f"The row has a value beyond the header's {titled} titled columns: a separator inside a cell may have "
        "shifted its columns.",
    )


class _Listed(StrEnum):
    """Which debits the survey lists: none, those written with a minus, those without, or both kinds."""

    NONE = "none"
    MINUS = "minus"
    UNSIGNED = "unsigned"
    BOTH = "both"


@dataclass(frozen=True, slots=True)
class _Survey:
    rows: int  # the rows the first pass read, which the second must read again
    usual: int | None
    titled: int | None  # the header's titled width: its last non-empty cell
    listed: _Listed


def read_rows(open_rows: Callable[[], Iterable[Sequence[str]]], rule: TabularRule) -> Iterator[RowOutcome]:
    """One outcome per row of the file `open_rows()` gives, in order (module docstring)."""
    survey = _survey(open_rows(), rule)
    held: deque[tuple[int, Sequence[str]]] = deque()
    number = 0
    for number, cells in enumerate(open_rows(), 1):
        if number <= rule.skip_start:
            yield _skipped(number, cells, rule, NotTransactionWhy.HEADER)
            continue
        held.append((number, cells))
        if len(held) > rule.skip_end:
            yield _read_row(*held.popleft(), rule, survey)
    for row, cells in held:
        yield _skipped(row, cells, rule, NotTransactionWhy.FOOTER)
    if number != survey.rows:
        msg = f"open_rows gave {survey.rows} rows, then {number}: it must give the same rows each time (S0282 R3-03)"
        raise ValueError(msg)


def _survey(rows: Iterable[Sequence[str]], rule: TabularRule) -> _Survey:
    """The first pass: the header's titled width, the usual cell count and the debits' signs, over the data rows
    that hold a digit (module docstring)."""
    widths: Counter[int] = Counter()
    beyond: Counter[int] = Counter()  # per cell count: rows with a value past the header's titled columns
    header: Sequence[str] | None = None
    titled: int | None = None
    signs: dict[int, Counter[bool]] = {}  # per cell count: debits written with a minus (True) or not (False)
    held: deque[Sequence[str]] = deque()
    number = 0
    for number, cells in enumerate(rows, 1):
        if number <= rule.skip_start:
            # the last skipped row is the column header when it has more than one cell; a one-cell preamble is not
            if number == rule.skip_start and sum(1 for c in cells if c.strip()) > 1:
                header, titled = cells, _last_filled(cells)
            continue
        held.append(cells)
        if len(held) <= rule.skip_end:
            continue
        body = held.popleft()
        if not any(has_digit(c) for c in body):
            continue  # no digit, no vote: a legend, a note, a blank row
        widths[len(body)] += 1
        if titled is not None and _last_filled(body) > titled:
            beyond[len(body)] += 1
        minus = _debit_minus(body, rule)
        if minus is not None:
            signs.setdefault(len(body), Counter())[minus] += 1
    if not widths:
        return _Survey(number, None, titled, _Listed.NONE)
    usual = _usual(widths, beyond, len(header) if header is not None else None)
    if usual is None:
        msg = (
            "The rows do not share a usual number of cells (no count is held by more than half of them): check the "
            "rule's separator and skip counts."
        )
        raise UnreadableFile(msg)
    if header is not None and usual != len(header) and beyond[usual]:
        msg = (
            f"Most rows have {usual} cells with values beyond the header's {titled} titled columns: check the rule's "
            "separator (amounts written with a thousands comma and no quotes split in two)."
        )
        raise UnreadableFile(msg)
    if max(widths) < _highest_column(rule):
        msg = "Every row has fewer cells than the rule's columns: check the rule's separator."
        raise UnreadableFile(msg)
    kinds = signs.get(usual, Counter())
    with_minus, without = kinds[True], kinds[False]
    if not with_minus or not without:
        listed = _Listed.NONE
    elif with_minus < without:
        listed = _Listed.MINUS
    elif without < with_minus:
        listed = _Listed.UNSIGNED
    else:
        listed = _Listed.BOTH
    return _Survey(number, usual, titled, listed)


def _last_filled(cells: Sequence[str]) -> int:
    """The 1-based column of a row's last non-empty cell (0 when none)."""
    return max((n for n, c in enumerate(cells, 1) if c.strip()), default=0)


def _usual(widths: Counter[int], beyond: Counter[int], header: int | None) -> int | None:
    """The count held by more than half of the voting rows; when exactly two counts are held by as many rows, the one
    whose rows hold nothing past the header's titled columns, else the header's own count when it is one of them;
    else none (module docstring)."""
    ranked = widths.most_common()
    (top, count) = ranked[0]
    if count * 2 > widths.total():
        return top
    tied = [w for w, c in ranked if c == count]
    if len(tied) != 2:
        return None
    empty = [w for w in tied if not beyond[w]]
    if len(empty) == 1:
        return empty[0]
    return header if header in tied else None


def _debit_minus(cells: Sequence[str], rule: TabularRule) -> bool | None:
    """Whether the row's debit is written with a minus (or in parentheses); None when it has no non-zero debit."""
    if not isinstance(rule.columns.amount, DebitCredit):
        return None
    text = _cell(cells, rule.columns.amount.debit)
    if not has_digit(text):
        return None
    read = parse_signed_amount(text, rule.decimal_mark)
    if isinstance(read, Unreadable) or read[0] == 0 or read[1] in (WrittenSign.PLUS, WrittenSign.CR):
        return None
    return read[1] is WrittenSign.MINUS


def _highest_column(rule: TabularRule) -> int:
    cols = rule.columns
    amount = (cols.amount.debit, cols.amount.credit) if isinstance(cols.amount, DebitCredit) else (cols.amount,)
    return max(c for c in (cols.date, *amount, cols.payee, cols.narration, cols.memo, cols.balance) if c is not None)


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


def _read_row(row: int, cells: Sequence[str], rule: TabularRule, survey: _Survey) -> RowOutcome:
    if not any(c.strip() for c in cells):
        return NotTransaction(row, NotTransactionWhy.BLANK)
    line_break = _line_break(row, cells, rule)
    if line_break is not None:
        return line_break
    if not any(has_digit(c) for c in cells):
        return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
    if survey.titled is not None and _last_filled(cells) > survey.titled:
        return _rejected(row, survey.titled + 1, beyond_header(survey.titled), cells, rule)
    if survey.usual is not None and len(cells) != survey.usual:
        return _rejected(row, min(len(cells), survey.usual) + 1, row_width(len(cells), survey.usual), cells, rule)
    return _read_fields(row, cells, rule, survey.listed)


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
    """Steps 5-8: the date, the amount and the other fields of a row."""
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
    """A cell with anything but spaces and dash placeholders in it."""
    return any(not c.isspace() and c not in _PLACEHOLDERS for c in text)


def _amount(
    texts: list[str], columns: tuple[int, ...], rule: TabularRule, listed: _Listed
) -> tuple[Decimal | Unreadable, int]:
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
    if debit is not None and debit[1] in (WrittenSign.PLUS, WrittenSign.CR) and debit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, debit_column
    if credit is not None and credit[1].negative and credit[0] != 0:
        return SIGN_CONTRADICTS_COLUMN, credit_column
    if debit is not None and debit[0] != 0 and listed is not _Listed.NONE:
        minus = debit[1] is WrittenSign.MINUS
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
