"""The tabular reader: a rule's rows into lines, every row in a bucket (A-import slice I1; ADR-0027 "one tabular
reader on the kernel parsers"; INV-14; CAP-IMP-CSV, CAP-IMP-BUCKETS; inventory V 3.12-3.18 and F1, F6).

**The rule states its columns** (owner, 2026-12-10: "B: Rule states its columns (Recommended)"): a rule's
`column_count` is the exact number of cells of every row of the bank's export, a trailing separator's empty cell
included (owner, 2026-12-10: "Exact count (Recommended)"), confirmed by the user once per bank. The reader takes it
as given and guesses nothing about a file's layout. `read_rows(open_rows, rule)` answers:
- **`ColumnsNotConfirmed`** when the rule has no `column_count` (a v0.3 rule, a seed, a new rule): no row is read, so
  nothing can be read wrong; the answer carries the proposal to confirm (`proposal`): the title row's number of cells
  with its titles, never widened to the rows' (the title row is the last skipped row with at least two cells holding
  a letter, its last filled cell reaching the rule's rightmost mapped column; never a row of asterisks; each cut line is
  read alone, so a title cell holding a quoted line break splits the title row, A-import IR12 r), else the
  number of cells most rows holding a digit have (the smaller on a tie), never below the rule's rightmost mapped
  column (owner, 2026-12-10: "Yes, B as chosen; no heuristic (Recommended)"; S0282 V5-F1: a proposal widened to the
  rows' width read shifted amounts). Both count every cell, empty trailing ones included, as the check does (S0282
  round 7): a row one cell off the count is listed, so a padded row is no longer read past a shift (V6-F1). An export
  whose rows end with a separator its title row lacks (Chase) lists every row on its first import, naming both
  counts, until the user sets the rows' count (the cost the owner accepted).
  Confirming writes `column_count` into the rule (the Import screen and the rule editor, A-import slices I10 and I13);
  a count the user changes by hand is taken as given;
- else the outcomes, one per row the source gives, numbered from 1 in the file's order. `open_rows(skip_start,
  skip_end)` (`app.importing.core.rows`) gives the rows already cut: **the skip counts cut physical lines before the
  CSV reader sees the file** (owner, 2026-12-11: "Count physical lines (Recommended)"; `csv_rows`), so a quote opened
  in the header ends with its line and never swallows a transaction. Each cut line is one row (`header` or
  `footer`), each CSV record of the body one row: a row number is the file's physical line number until the first
  body cell that holds a line break (a row the reader lists itself), and one less per extra line after it. A
  spreadsheet program counts the same rows only while no cut line holds part of a quoted cell spanning lines (it
  shows such a cell as one row, the reader one row per line; S0290 verifier F4). `open_rows` is called twice (a
  first pass finds how the file's debits are written; the second must see as many rows, else `ValueError`, S0282
  R3-03). Both passes are linear in the rows and the source holds back only the last `skip_lines_end` lines.

**No row that may move money is set aside unasked** (INV-14 "ambiguity goes to the user"; owner, 2026-12-10). Each
row is decided in this order:
1. a cut line: `header` (the first `skip_lines_start` lines) or `footer` (the last `skip_lines_end`), carrying its
   text as the file has it, its line break dropped, for the window (`raw_line`, A-import T15). One kind is listed
   instead: a line with the **data row's shape**, read alone as one row (`csv_rows`: leniently, so a stray quote does
   not hide it), exactly `column_count` cells and a date in the rule's `date_format` in its date column, and a digit
   in an amount cell: it is read by the steps below exactly as a body row, and whatever they answer is listed: a line
   as `skipped_row_reads_as_line`, a rejection with its own column and reason (owner, 2026-12-11: "Data-row shape
   (Recommended)"; it replaces round 8's "Stop guessing (Recommended)", which listed only a row that read as a line,
   so a skip count one off set aside a reversal or an unknown Dr/Cr value silently, S0282 R8V-F1). A shaped line
   with no digit in an amount cell (a balance line, a fee waiver written Nil or WAIVED, a reversal marker, a dated
   preamble or footer line) stays `header` or `footer`; the body lists some of these as `amount_missing`; none
   carries an amount (S0282 RT10-F1). A cut line holds no line break, so round 8's check of a skipped cell holding a
   line break and a date is gone with the rows a header quote swallowed (S0290). Nothing else is guessed: a damaged
   transaction line (any other number of cells, an impossible date, its amount lost) inside a miscounted header or
   footer is two faults at once and stays `header` or `footer` (A-import IR12 p); the Import page shows the
   set-aside rows with their text. **The row after a header that ends inside a quote** is listed, whatever it would
   read as and whichever part it is in (`header_ends_in_quote`; owner, 2026-12-11: "Boundary check (Recommended)":
   "If the cut header lines, read as CSV, end inside an open quote, the first body row is listed (the footer side
   already refuses)"): a header count one line too large has cut only the first line of a transaction whose quoted
   cell spans lines, and its next line, read alone, can realign into a line with the wrong date or half its payee
   (S0290 RT11-F1, RT11-F2, verifier F1). The source says where the header ends inside a quote (`SourceRow.quote_open`,
   `csv_rows`); the false alarm is a stray quote never closed in the last header lines (a title cell
   `"Statement March,,,`), which lists the first transaction for the user to confirm, the cost the owner accepted.
   That row may be a real transaction or part of a cut row, so the debit-sign check of step 8 reads the file's debits
   with its vote and without it and lists whatever either reading lists (owner, 2026-12-11: "Both ways, union
   (Recommended)"; S0290 RT12-F1, V3-F1);
2. every cell empty: `blank`;
3. a cell holding a line break: listed (`cell_has_line_break`), whatever the column: a quote closed late swallows the
   rows between into one cell, and a real multi-line narration is rare (owner, 2026-12-10: "B: Simplify by policy
   (Recommended)"); a quote still open at the end of the file makes it unreadable (`csv_rows`);
4. no digit in any cell: `no_amount` (a legend, a disclaimer, a note): with no digit the row has no date and no
   amount, whatever its width;
5. any number of cells but `column_count`: listed (`row_width`, the message naming the row's count and the rule's
   only; owner, 2026-12-10: "Drop the hint"),
   before the no-amount step below (S0282 RT5-F4): a separator inside a cell has shifted the row, one was lost, or
   the row is cut short (owner, 2026-12-10: "so malformed rows are detected", round 5's "Yes, B as chosen", and round
   7's "Exact count (Recommended)": empty cells beyond the count are cells, so a lost separator in an export that
   ends each row with one is listed, S0282 RT7-F1). An export that drops a row's empty last cells is listed the same
   way (A-import IR12 e);
6. no digit in any amount cell (`amount`, or both `amount_debit` and `amount_credit`): with no readable date, not a
   transaction (`no_amount`); with a readable date, empty amount cells (or placeholders) and a Balance cell that reads
   as a number (S0282 RT8-F3), `no_amount` keeping that balance (an opening or closing balance line, for the
   statement check); such a row whose Balance cell holds a digit but does not read (or has more decimals than the
   statement's currency, step 8b) is listed at the Balance column with that cell's own reason (S1503 verifier V-4);
   any other dated row is listed (`amount_missing`) (owner, 2026-12-10: "List it; balance-only rows quiet
   (Recommended)");
7. the date: empty or not readable in the rule's `date_format`: listed at the date column;
8. the amount: not readable: listed at its column. With a `dr_cr` column (BL-0502; owner, 2026-12-10: "Rule states
   it (Recommended)"), the rule's `dr_cr_values` say which of its texts mean debit and credit (trimmed, any case); a
   row whose cell holds any other text, or none, is listed (`dr_cr_unknown`); a debit is money out (-), a credit money
   in (+), each taken by its size, and a sign written on the amount that contradicts its debit or credit is listed
   (`amount_sign_contradicts_dr_cr`). Without one, a single amount column is read with its signs as written, as the
   rule says, like its `date_format` and decimal mark (A-import IR12 c). **A Dr or Cr word names its side as
   written** in every layout and under any rule `sign`: Dr is money out, Cr money in, as the ledger counts it; the
   rule's `flip` turns only amounts that carry no such word (owner, 2026-12-13: "(b) for F1", which replaced
   2026-12-12's "list, never read", S0321 fix round 1: a card CSV printing purchases plain and payments
   `1,000.00 Cr` reads under `flip`). A rule flips only a single amount column with no `dr_cr` column: with debit and
   credit columns or an indicator, `read_rule` refuses a flip (owner, 2026-12-13: Option B). With debit and
   credit columns, a cell that holds text with no digit and is no placeholder (`-`, a dash, NIL, N.A., N/A) is listed
   (`amount_not_a_number`: a shifted payee landed there, S0282 RT4-F1); a debit is money out (-), a credit money in (+),
   each taken by its size; a sign that contradicts its column is listed (`amount_sign_contradicts_column`). With
   either, when the file's debits mix amounts written with a minus, in parentheses or with Dr and amounts written
   without (S0282 RT5-F6; the body's rows of `column_count` cells say how, never a cut line), the fewer kind is listed
   (`debit_sign_mixed`), and both kinds when they are as many (owner, 2026-12-10: "List it when signs are mixed
   (Recommended)"); the row after a header that ends inside a quote may be part of a cut row or a real transaction,
   so the debits are read with its vote and without it and whatever either reading lists is listed (nothing with
   one kind is that kind, the minus kind with the other is both; owner, 2026-12-11: "Both ways, union
   (Recommended)"; S0290 RT12-F1, V3-F1); when both cells hold an amount, a zero in one gives the other (L4-03), and
   two non-zero amounts are listed (`amount_debit_and_credit`); a row whose only amount is a zero is a
   zero line, at the scale written (owner, 2026-12-11: "Write the 0 line"; S0289);
8b. the amount against its currency (S1503, the broad review's B-8): the statement's currency is the rule's
   `default_currency`, which `for_statement` sets from the caller's (the anchor account's) when the rule states none
   (BL-1500), so a spreadsheet's money floor and this check read one currency (`TabularRule.currency_unit`); an
   amount with more decimals than its ISO 4217 minor unit (or than two, for a 0-decimal currency), or a non-zero digit
   past it, is listed at its column (`amount_minor_unit`), never rounded: a US file whose `1,234` reads 1.234 under a
   rule whose decimal mark is `,` (`app.domain.minor_units.fits_minor_unit`, the rule the OFX reader applies). A
   Balance cell that does not fit is unreadable with the same reason (the statement check's break; on a balance-only
   row, the row is listed with the Balance cell's own reason). A currency with no
   minor unit, one ISO 4217 does not list, or none at all, checks nothing (A-import IR12 a);
8c. a payee, narration or memo cell longer than 1,024 characters (`TEXT_LIMIT`): listed at its column
   (`field_long`), never cut, as the OFX reader lists its long fields (S1500 security red team RS-3; S1509, BL-1500);
9. otherwise a line: the amount in the file's sign (`statement_amount`) and in the ledger's (`amount`, flipped when
   the rule's `sign` is `flip`; an amount whose side a word names is the ledger's, so in a flipped file's own sign
   it counts the other way: a card's `1,000.00 Cr` payment is +1000.00 and -1000.00 in its statement); the payee,
   narration and memo cells trimmed; the balance cell read when the rule maps one (`Line.balance`), times
   `balance_sign`.

Stated limits: a row that gained a separator and lost one keeps `column_count` cells and reads with its cells
shifted (A-import IR12 d); a damaged row (without the data row's shape, or one that lost its amount) in a
miscounted header or footer is set aside (IR12 p), and so is a transaction with a quoted line break whose every
line a miscounted count cuts, each line read alone (IR12 r, the owner's "Stated limit (Recommended)"); of a quoted
cell of three or more lines whose first line the header cuts, only the next row is listed and its last line may
read as a line (IR12 r); a title cell holding a quoted line break makes the proposal too small, taken from one of the
split title row's lines, the last that holds two cells with a letter and reaches the rule's rightmost mapped column
(the cell's last line when it reaches it, else its first; S0290 V3-F2, V4-F2; IR12 r; loud: confirming it lists
every row for its width; S0290 fix round 2 reverted the join of round 1, which read a stray preamble quote into the
title row, V2-F1). Signs are flipped with `app.domain.money.negated` (`copy_negate`) and sizes taken with
`copy_abs`, exact at any number of digits.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Final, cast

from app.domain.minor_units import fits_minor_unit
from app.domain.money import negated
from app.domain.parse import (
    AMOUNT_NOT_A_NUMBER,
    Unreadable,
    WrittenSign,
    has_digit,
    parse_amount,
    parse_date,
    parse_signed_amount,
)
from app.domain.text import UntrustedText
from app.importing.core.buckets import (
    RAW_LIMIT,
    Line,
    NotTransaction,
    NotTransactionWhy,
    Rejected,
    RowOutcome,
    raw_text,
)
from app.importing.core.rows import Faults, OpenRows, Part, SourceRow
from app.importing.rules.model import DebitCredit, Sign, TabularRule

__all__ = [
    "AMOUNT_MINOR_UNIT",
    "AMOUNT_MISSING",
    "CELL_HAS_LINE_BREAK",
    "DEBIT_AND_CREDIT",
    "DEBIT_SIGN_MIXED",
    "DR_CR_UNKNOWN",
    "FIELD_LONG",
    "HEADER_ENDS_IN_QUOTE",
    "ROW_WIDTH_WHY",
    "SIGN_CONTRADICTS_COLUMN",
    "SIGN_CONTRADICTS_DR_CR",
    "SKIPPED_READS_AS_LINE",
    "TEXT_LIMIT",
    "ColumnsNotConfirmed",
    "read_rows",
    "row_text",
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
AMOUNT_MINOR_UNIT: Final = Unreadable(
    "amount_minor_unit",
    "The amount has more decimals than its currency has. Check the rule's decimal separator, or the cell's number "
    "format in a spreadsheet.",
)
CELL_HAS_LINE_BREAK: Final = Unreadable(
    "cell_has_line_break", "A cell holds a line break: a quote in the file may be closed too late."
)
ROW_WIDTH_WHY: Final = "row_width"
DR_CR_UNKNOWN: Final = Unreadable(
    "dr_cr_unknown", "The debit/credit column holds a value the rule does not name as a debit or a credit."
)
SIGN_CONTRADICTS_DR_CR: Final = Unreadable(
    "amount_sign_contradicts_dr_cr",
    "The amount's sign contradicts the row's debit/credit column (such as a minus on a credit).",
)
SKIPPED_READS_AS_LINE: Final = Unreadable(
    "skipped_row_reads_as_line", "The rule skips this row, but it reads as a transaction."
)
FIELD_LONG: Final = Unreadable(
    "field_long", "The payee, narration or memo is longer than 1,024 characters, which no statement line is."
)
TEXT_LIMIT: Final = 1024
"""The longest payee, narration or memo a line takes (step 8c), as the OFX reader's `TEXT_LIMIT`."""
HEADER_ENDS_IN_QUOTE: Final = Unreadable(
    "header_ends_in_quote",
    "The rule's header lines end inside a quote, so this row may be the rest of a row the header cut off.",
)
_DASHES: Final = frozenset("-\N{EN DASH}\N{EM DASH}")
_PLACEHOLDER_WORDS: Final = frozenset({"NIL", "N.A.", "N/A"})


def _width(cells: int, columns: int) -> Unreadable:
    """A row of `cells` cells against the rule's `columns`: the two counts only (owner, 2026-12-10: "Drop the hint":
    "Always say only 'the row has N cells, the rule says M'. The user works out the fix in the rule editor."; S0282
    R7V-F2: round 7's "change the rule's column count to N" read every amount wrong on unquoted grouped amounts)."""
    return Unreadable(ROW_WIDTH_WHY, f"The row has {cells} cell{'' if cells == 1 else 's'}; the rule says {columns}.")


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


def read_rows(open_rows: OpenRows, rule: TabularRule) -> Iterator[RowOutcome] | ColumnsNotConfirmed:
    """The proposal when the rule states no `column_count`, else one outcome per row (module docstring). `rule` is the
    one the source was opened with, `for_statement`'s when the caller knows the statement's currency."""
    if rule.column_count is None:
        return _proposal(open_rows(rule.skip_start, rule.skip_end), rule)
    return _read(open_rows, rule, rule.column_count)


def _read(open_rows: OpenRows, rule: TabularRule, columns: int) -> Iterator[RowOutcome]:
    count, listed = _survey(open_rows(rule.skip_start, rule.skip_end), rule, columns)
    number = 0
    for number, (source, boundary) in enumerate(_after_quote(open_rows(rule.skip_start, rule.skip_end)), 1):
        if boundary:
            yield Rejected(
                number,
                rule.columns.date,
                HEADER_ENDS_IN_QUOTE.why,
                HEADER_ENDS_IN_QUOTE.message,
                _text(source, rule),
            )
            continue
        match source.part:
            case Part.HEADER:
                yield _skipped(number, source, rule, columns, NotTransactionWhy.HEADER)
            case Part.FOOTER:
                yield _skipped(number, source, rule, columns, NotTransactionWhy.FOOTER)
            case Part.BODY:
                yield _read_row(number, source.cells or (), rule, columns, listed, source.faults)
    if number != count:
        msg = f"open_rows gave {count} rows, then {number}: it must give the same rows each time (S0282 R3-03)"
        raise ValueError(msg)


def _after_quote(rows: Iterable[SourceRow]) -> Iterator[tuple[SourceRow, bool]]:
    """Each row with whether it is the row after a header that ends inside a quote, the row the read lists
    (`header_ends_in_quote`) and the survey reads both with and without (module docstring, steps 1 and 8)."""
    quote_open = False  # the header so far ends inside a quote
    for source in rows:
        yield source, quote_open and source.part is not Part.HEADER
        quote_open = source.part is Part.HEADER and source.quote_open


def _proposal(rows: Iterable[SourceRow], rule: TabularRule) -> ColumnsNotConfirmed:
    """The column count to confirm: the title row's number of cells, never widened; else the number of cells most rows
    holding a digit have, the smaller on a tie; never below the rule's rightmost mapped column (module docstring)."""
    title: tuple[int, Sequence[str]] | None = None
    widths: Counter[int] = Counter()
    for number, source in enumerate(rows, 1):
        cells = source.cells
        if cells is None:
            continue
        if source.part is Part.HEADER:
            if sum(1 for c in cells if _has_letter(c)) >= 2 and _last_filled(cells) >= rule.columns.highest:
                title = (number, cells)
        elif source.part is Part.BODY and any(has_digit(c) for c in cells):
            widths[len(cells)] += 1
    if title is not None:
        row, cells = title  # at least the rule's columns: its last filled cell reaches them
        return ColumnsNotConfirmed(len(cells), tuple(UntrustedText(c.strip()) for c in cells), row)
    if not widths:
        return ColumnsNotConfirmed(None, (), None)
    most = max(widths.values())
    common = min(w for w, n in widths.items() if n == most)
    return ColumnsNotConfirmed(max(common, rule.columns.highest), (), None)


def _has_letter(text: str) -> bool:
    return any(c.isalpha() for c in text)


def _survey(rows: Iterable[SourceRow], rule: TabularRule, columns: int) -> tuple[int, _Listed]:
    """The first pass: the rows' count and how the file's debits are written, over the data rows that fit. The row
    after a header that ends inside a quote may be a real transaction or part of a cut row, so the debits are read
    with its vote and without it, and whatever either reading lists is listed (owner, 2026-12-11: "Both ways, union
    (Recommended)"; S0290 RT12-F1, V3-F1)."""
    signs: Counter[bool] = Counter()  # debits written with a minus (True) or not (False)
    boundary_vote: bool | None = None  # the boundary row's debit, when it has one
    number = 0
    for source, boundary in _after_quote(rows):
        number += 1
        if source.part is not Part.BODY:
            continue  # only the body's rows vote
        body = source.cells or ()
        if source.faults or _width_fault(body, columns) is not None:
            continue  # listed for a faulty cell or its width; it does not vote
        minus = _debit_minus(body, rule)
        if minus is None:
            continue
        if boundary:
            boundary_vote = minus
        else:
            signs[minus] += 1
    without_it = _listed(signs)
    if boundary_vote is None:
        return number, without_it
    signs[boundary_vote] += 1
    return number, _union(without_it, _listed(signs))


def _listed(signs: Counter[bool]) -> _Listed:
    """Which debits a vote lists: the fewer kind when the debits are mixed, both kinds when they are as many."""
    with_minus, without = signs[True], signs[False]
    if not with_minus or not without:
        return _Listed.NONE
    if with_minus < without:
        return _Listed.MINUS
    if without < with_minus:
        return _Listed.UNSIGNED
    return _Listed.BOTH


def _union(a: _Listed, b: _Listed) -> _Listed:
    """The debits either of two readings lists (NONE with X is X; MINUS with UNSIGNED is BOTH)."""
    if a is _Listed.NONE or a is b:
        return b
    if b is _Listed.NONE:
        return a
    return _Listed.BOTH


def _last_filled(cells: Sequence[str]) -> int:
    """The 1-based column of a row's last non-empty cell (0 when none)."""
    return max((n for n, c in enumerate(cells, 1) if c.strip()), default=0)


def _debit_minus(cells: Sequence[str], rule: TabularRule) -> bool | None:
    """Whether the row's debit is written with a minus (or in parentheses, or Dr); None when it has no non-zero
    debit. A debit is the debit column's amount, or the amount of a row the `dr_cr` column calls a debit."""
    amount = rule.columns.amount
    if isinstance(amount, DebitCredit):
        text = _cell(cells, amount.debit)
    elif _dr_cr(cells, rule) is _Side.DEBIT:
        text = _cell(cells, amount)
    else:
        return None
    if not has_digit(text):
        return None
    read = parse_signed_amount(text, rule.decimal_mark)
    if isinstance(read, Unreadable) or read[0] == 0 or read[1] in (WrittenSign.PLUS, WrittenSign.CR):
        return None
    return read[1].negative  # a minus, parentheses or Dr (S0282 RT5-F6)


def _cell(cells: Sequence[str], column: int | None) -> str:
    return cells[column - 1].strip() if column is not None and column <= len(cells) else ""


def _skipped(row: int, source: SourceRow, rule: TabularRule, columns: int, why: NotTransactionWhy) -> RowOutcome:
    """A header or footer row (step 1): listed when it has the data row's shape and money where the rule reads it, as
    the body lists it; else set aside with its text."""
    cells = source.cells
    if (
        cells is not None
        and _data_row_shape(cells, rule, columns)
        and any(has_digit(_cell(cells, c)) for c in _amount_columns(rule))
    ):
        outcome = _read_row(row, cells, rule, columns, _Listed.NONE, source.faults)
        if isinstance(outcome, Line):
            return Rejected(
                row, rule.columns.date, SKIPPED_READS_AS_LINE.why, SKIPPED_READS_AS_LINE.message, _text(source, rule)
            )
        if isinstance(outcome, Rejected):
            return Rejected(outcome.row, outcome.column, outcome.why, outcome.message, _text(source, rule))
    return NotTransaction(row, why, raw_line=_text(source, rule))


def row_text(source: SourceRow, rule: TabularRule) -> UntrustedText:
    """A row's text (`_text`): a cut line as the file has it, else its cells written as one CSV row with the rule's
    separator; the header lines a rule's `match.header` is looked for in (S1509)."""
    return _text(source, rule)


def _text(source: SourceRow, rule: TabularRule) -> UntrustedText:
    """A cut row's text as the file has it; a row with no text of its own (a sheet's) written back as one CSV row."""
    if source.text is not None:
        return UntrustedText(source.text)
    return _raw_line(source.cells or (), rule)


def _data_row_shape(cells: Sequence[str], rule: TabularRule, columns: int) -> bool:
    """Exactly `column_count` cells and a date in the rule's format in its date column (owner, 2026-12-11: "Data-row
    shape (Recommended)")."""
    return len(cells) == columns and isinstance(parse_date(_cell(cells, rule.columns.date), rule.date_format), date)


def _read_row(
    row: int, cells: Sequence[str], rule: TabularRule, columns: int, listed: _Listed, faults: Faults = ()
) -> RowOutcome:
    if faults:  # a cell its source cannot vouch for: listed at the first such column (step 0, S0296)
        column, why = min(faults, key=lambda fault: fault[0])
        return _rejected(row, column, why, cells, rule)
    if not any(c.strip() for c in cells):
        return NotTransaction(row, NotTransactionWhy.BLANK)
    line_break = _line_break(row, cells, rule)
    if line_break is not None:
        return line_break
    if not any(has_digit(c) for c in cells):
        return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
    fault = _width_fault(cells, columns)
    if fault is not None:
        return _rejected(row, fault[0], fault[1], cells, rule)
    return _read_fields(row, cells, rule, listed)


def _width_fault(cells: Sequence[str], columns: int) -> tuple[int, Unreadable] | None:
    """Step 5: any number of cells but `column_count`; the column at fault (the first cell beyond the count, or the
    first missing one) and why."""
    if len(cells) == columns:
        return None
    return min(len(cells), columns) + 1, _width(len(cells), columns)


def _line_break(row: int, cells: Sequence[str], rule: TabularRule) -> Rejected | None:
    for n, text in enumerate(cells, 1):
        if "\n" in text or "\r" in text:
            return _rejected(row, n, CELL_HAS_LINE_BREAK, cells, rule)
    return None


def _amount_columns(rule: TabularRule) -> tuple[int, ...]:
    match rule.columns.amount:
        case DebitCredit(debit=debit, credit=credit):
            return (debit, credit)
        case single:
            return (single,)


def _read_fields(row: int, cells: Sequence[str], rule: TabularRule, listed: _Listed) -> RowOutcome:
    """Steps 6-9: the date, the amount and the other fields of a row."""
    cols = rule.columns
    amount_columns = _amount_columns(rule)
    when = parse_date(_cell(cells, cols.date), rule.date_format)
    balance = _balance(_cell(cells, cols.balance), rule) if cols.balance is not None else None
    if not any(has_digit(_cell(cells, c)) for c in amount_columns):
        if not isinstance(when, date):
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT)
        if balance is not None and not any(_filled(_cell(cells, c)) for c in amount_columns):
            if isinstance(balance, Unreadable):  # a balance line whose Balance does not read: its own reason (V-4)
                return _rejected(row, cast("int", cols.balance), balance, cells, rule)
            return NotTransaction(row, NotTransactionWhy.NO_AMOUNT, balance)
        return _rejected(row, amount_columns[0], AMOUNT_MISSING, cells, rule)
    if isinstance(when, Unreadable):
        return _rejected(row, cols.date, when, cells, rule)
    amount, column = _amount(cells, amount_columns, rule, listed)
    if isinstance(amount, Unreadable):
        return _rejected(row, column, amount, cells, rule)
    if not fits_minor_unit(amount, rule.currency_unit):  # step 8b
        return _rejected(row, column, AMOUNT_MINOR_UNIT, cells, rule)
    long = next((c for c in (cols.payee, cols.narration, cols.memo) if len(_cell(cells, c)) > TEXT_LIMIT), None)
    if long is not None:  # step 8c
        return _rejected(row, long, FIELD_LONG, cells, rule)
    return Line(
        row=row,
        date=when,
        amount=negated(amount) if rule.sign is Sign.FLIP else amount,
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


class _Side(StrEnum):
    """What a row's `dr_cr` cell says, by the rule's `dr_cr_values`."""

    DEBIT = "debit"
    CREDIT = "credit"
    UNKNOWN = "unknown"


def _dr_cr(cells: Sequence[str], rule: TabularRule) -> _Side | None:
    """The side the row's `dr_cr` cell names; None when the rule has no `dr_cr` column."""
    values, column = rule.dr_cr_values, rule.columns.dr_cr
    if values is None or column is None:
        return None
    side = values.side(_cell(cells, column))
    return _Side.UNKNOWN if side is None else _Side.DEBIT if side < 0 else _Side.CREDIT


def _amount(
    cells: Sequence[str], columns: tuple[int, ...], rule: TabularRule, listed: _Listed
) -> tuple[Decimal | Unreadable, int]:
    """The row's amount in the file's own sign, and its column (or the column at fault)."""
    if len(columns) == 1:
        side = _dr_cr(cells, rule)
        if side is None:
            return _single(_cell(cells, columns[0]), rule), columns[0]
        return _indicated(cells, columns[0], side, rule, listed)
    texts = [_cell(cells, c) for c in columns]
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
    if debit is not None and _mixed(debit, listed):
        return DEBIT_SIGN_MIXED, debit_column
    if debit is not None and credit is not None and debit[0] != 0 and credit[0] != 0:
        return DEBIT_AND_CREDIT, debit_column
    if credit is not None and (credit[0] != 0 or debit is None or debit[0] == 0):
        return credit[0].copy_abs(), credit_column
    if debit is not None:
        return negated(debit[0].copy_abs()), debit_column
    msg = "no amount cell holds a digit"  # read_fields' no_amount step took that row
    raise AssertionError(msg)


def _single(text: str, rule: TabularRule) -> Decimal | Unreadable:
    """A single amount column's amount in the file's sign: its signs as written, a Dr or Cr word naming its side
    (`_side_as_written`)."""
    read = parse_signed_amount(text, rule.decimal_mark)
    if isinstance(read, Unreadable):
        return read
    return _side_as_written(read[0], read[1], rule)


def _side_as_written(amount: Decimal, sign: WrittenSign, rule: TabularRule) -> Decimal:
    """A single amount column's amount in the file's sign, given in the ledger's (money out negative) when a Dr or Cr
    word names its side: the word means the same in every reader and rule (Dr is money out, Cr money in), so the rule's
    `sign` never turns it; under `flip` the file counts it the other way, which `_read_fields`' flip undoes (owner,
    2026-12-13: "(b) for F1", which replaced 2026-12-12's "list, never read"; S0321 fix round 1). An amount with no
    word is the file's own and is returned as it is. A zero has no side. Only a single column needs this: a rule with
    debit and credit columns or a `dr_cr` column never flips (`read_rule` refuses it; S0321 fix round 2)."""
    named = sign in (WrittenSign.DR, WrittenSign.CR)
    return negated(amount) if named and rule.sign is Sign.FLIP else amount


def _indicated(
    cells: Sequence[str], column: int, side: _Side, rule: TabularRule, listed: _Listed
) -> tuple[Decimal | Unreadable, int]:
    """A one-column amount whose debit or credit the `dr_cr` column states (BL-0502): by its size, money out for a
    debit and in for a credit (a rule with a `dr_cr` column never flips: `read_rule` refuses it); a written sign that
    contradicts the side is listed, as in a debit or credit column."""
    dr_cr = cast("int", rule.columns.dr_cr)
    if side is _Side.UNKNOWN:
        return DR_CR_UNKNOWN, dr_cr
    read = parse_signed_amount(_cell(cells, column), rule.decimal_mark)
    if isinstance(read, Unreadable):
        return read, column
    value, sign = read
    if value != 0 and (sign.negative if side is _Side.CREDIT else sign in (WrittenSign.PLUS, WrittenSign.CR)):
        return SIGN_CONTRADICTS_DR_CR, column
    if side is _Side.CREDIT:
        return value.copy_abs(), column
    if _mixed(read, listed):
        return DEBIT_SIGN_MIXED, column
    return negated(value.copy_abs()), column


def _mixed(debit: tuple[Decimal, WrittenSign], listed: _Listed) -> bool:
    """Whether a debit is of the kind the survey lists (owner, 2026-12-10: "List it when signs are mixed")."""
    if debit[0] == 0 or listed is _Listed.NONE:
        return False
    return listed is _Listed.BOTH or debit[1].negative == (listed is _Listed.MINUS)


def _balance(text: str, rule: TabularRule) -> Decimal | Unreadable | None:
    if not has_digit(text):
        return None
    balance = parse_amount(text, rule.decimal_mark)
    if isinstance(balance, Unreadable):
        return balance
    if not fits_minor_unit(balance, rule.currency_unit):  # step 8b: a break with its reason, never a rounded balance
        return AMOUNT_MINOR_UNIT
    return balance if rule.balance_sign is Sign.AS_WRITTEN else negated(balance)


def _rejected(row: int, column: int, why: Unreadable, cells: Sequence[str], rule: TabularRule) -> Rejected:
    return Rejected(row, column, why.why, why.message, _raw_line(cells, rule))


def _raw_line(cells: Sequence[str], rule: TabularRule) -> UntrustedText:
    """The row as the file has it, for the window only (A-import T15), bounded by `raw_text` (`RAW_LIMIT`, the number
    `csv_rows` keeps of a cut line), written cell by cell."""
    return raw_text(_raw_cells(cells, rule))


def _raw_cells(cells: Sequence[str], rule: TabularRule) -> Iterator[str]:
    for n, cell in enumerate(cells):
        if n:
            yield rule.separator
        if cell:  # one cell alone: `csv` writes an empty one as `""`, a row's empty cell as nothing
            piece = io.StringIO()
            csv.writer(piece, delimiter=rule.separator, lineterminator="").writerow([cell[: RAW_LIMIT + 1]])
            yield piece.getvalue()
