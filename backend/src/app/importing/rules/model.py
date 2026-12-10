"""A tabular rule (CSV now, spreadsheets with A-import slice I2): v0.3's rule format read unchanged, as format 1, with
two keys added for the statement check (`design/specs/verticals/A-import.md` B.2 "Rules"; inventory V 3.10;
CAP-IMP-RULES-TABULAR). Pure: `read_rule` takes the mapping a rule file's YAML gives; finding, loading and saving the
files is the RuleStore's (slice I11).

The keys, as v0.3 read them (defaults in brackets):
- `name` (required, text);
- `separator` [`,`], one character, not a quote, a line break, a digit, the decimal mark, `.`, an apostrophe or a
  space (each is written inside numbers; a tab is allowed); `encoding` [`utf-8`], a
  text encoding Python knows;
- `skip_lines_start`, `skip_lines_end` [0]: rows of the file, counted as v0.3 counted them (`importing.core.csv_rows`);
- `date_format` [`%Y-%m-%d`] (`app.domain.parse.date_format`); `decimal_separator` [`.`], `.` or `,`;
- `columns` (required): 1-based column numbers: `date` (required), either `amount` or both `amount_debit` and
  `amount_credit`, and optional `payee`, `narration`, `memo`; no two of the number columns (date, the amounts,
  balance) share a column;
- `default_account`, `default_currency`: optional text, checked against the ledger later (anchor checks, slice I4b);
  a rule without a currency has none (v0.3 assumed USD; F7);
- `negate_amounts` [false]: every amount's sign is flipped (a card file that prints purchases as positive).
Added (A-import B.2; D2):
- `sign` [`as_written`]: `as_written` or `flip`, the same switch as `negate_amounts`; a rule giving both must agree;
- `columns.balance`: the running balance after each row, read for the statement check only;
- `balance_sign` [`as_written`]: `flip` for a file whose Balance column counts the other way from its amounts.
- `column_count` (none): the number of cells in the bank's export, which the user confirms once per bank (owner,
  2026-12-10: "B: Rule states its columns (Recommended)"); at least the rule's rightmost mapped column. A rule
  without it reads no lines: the reader answers the proposal to confirm (`app.importing.core.tabular`). The key is
  `column_count`, not `columns`, which names the column mapping in v0.3's format.

A value of the wrong type or out of range makes the rule invalid, naming the key (`RuleInvalid`). A key the format
does not know is a warning and is not read (CAP-IMP-RULES-TABULAR: "typo warnings first"), so a rule with a typo
still reads; v0.3 ignored such keys silently. Values are taken as YAML types them: a number written in quotes is text
and refused (v0.3's reader converted it).
"""

from __future__ import annotations

import codecs
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

from app.domain.parse import DateFormat, DecimalMark, Unreadable, date_format

__all__ = ["Columns", "DebitCredit", "RuleInvalid", "RuleRead", "RuleWarning", "Sign", "TabularRule", "read_rule"]


class Sign(StrEnum):
    AS_WRITTEN = "as_written"
    FLIP = "flip"


@dataclass(frozen=True, slots=True)
class DebitCredit:
    """Two amount columns: money out (`debit`) and money in (`credit`)."""

    debit: int
    credit: int


@dataclass(frozen=True, slots=True)
class Columns:
    """1-based column numbers. `amount` is one column, or the debit and credit pair."""

    date: int
    amount: int | DebitCredit
    payee: int | None
    narration: int | None
    memo: int | None
    balance: int | None

    @property
    def mapped(self) -> frozenset[int]:
        """The columns the rule maps."""
        amount = (self.amount.debit, self.amount.credit) if isinstance(self.amount, DebitCredit) else (self.amount,)
        return frozenset(
            c for c in (self.date, *amount, self.payee, self.narration, self.memo, self.balance) if c is not None
        )

    @property
    def highest(self) -> int:
        """The rightmost column the rule maps."""
        return max(self.mapped)


@dataclass(frozen=True, slots=True)
class TabularRule:
    name: str
    separator: str
    encoding: str
    skip_start: int
    skip_end: int
    date_format: DateFormat
    decimal_mark: DecimalMark
    columns: Columns
    default_account: str | None
    default_currency: str | None
    sign: Sign
    balance_sign: Sign
    column_count: int | None = None


@dataclass(frozen=True, slots=True)
class RuleWarning:
    key: str
    message: str


@dataclass(frozen=True, slots=True)
class RuleRead:
    rule: TabularRule
    warnings: tuple[RuleWarning, ...]


@dataclass(frozen=True, slots=True)
class RuleInvalid:
    """The rule cannot be used: `key` names the key (`columns.date` for a column), `why` says what is wrong."""

    key: str
    why: str


_KEYS: Final = frozenset(
    {
        "name",
        "separator",
        "encoding",
        "skip_lines_start",
        "skip_lines_end",
        "date_format",
        "decimal_separator",
        "columns",
        "default_account",
        "default_currency",
        "negate_amounts",
        "sign",
        "balance_sign",
        "column_count",
    }
)
_NUMBER_MARKS: Final = frozenset("'\N{RIGHT SINGLE QUOTATION MARK}")
_COLUMN_KEYS: Final = ("date", "amount", "amount_debit", "amount_credit", "payee", "narration", "memo", "balance")
_NUMBER_COLUMNS: Final = ("date", "amount", "amount_debit", "amount_credit", "balance")


class _Invalid(Exception):
    def __init__(self, key: str, why: str) -> None:
        super().__init__(key)
        self.key = key
        self.why = why


def read_rule(data: Mapping[str, object]) -> RuleRead | RuleInvalid:
    """The rule a rule file's YAML gives, with its warnings; or the first key that makes it unusable."""
    try:
        return _read(data)
    except _Invalid as bad:
        return RuleInvalid(bad.key, bad.why)


def _read(data: Mapping[str, object]) -> RuleRead:
    warnings = [RuleWarning(k, f"The key '{k}' is not a rule key, so it is not read.") for k in data if k not in _KEYS]
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise _Invalid("name", "The rule needs a name.")
    separator = _text(data, "separator", ",")
    if len(separator) != 1 or separator in '"\r\n':
        raise _Invalid("separator", "The separator must be one character other than a quote or a line break.")
    if separator.isdigit():
        raise _Invalid("separator", "The separator cannot be a digit.")
    encoding = _text(data, "encoding", "utf-8")
    try:
        "a".encode(encoding)
    except LookupError:
        raise _Invalid("encoding", "This is not a text encoding Finzytrack knows.") from None
    fmt = date_format(_text(data, "date_format", "%Y-%m-%d"))
    if isinstance(fmt, Unreadable):
        raise _Invalid("date_format", fmt.message)
    mark = _text(data, "decimal_separator", ".")
    if mark not in (".", ","):
        raise _Invalid("decimal_separator", "The decimal separator must be '.' or ','.")
    decimal_mark: DecimalMark = "." if mark == "." else ","
    if (
        separator == decimal_mark
        or separator == "."
        or separator in _NUMBER_MARKS
        or (separator.isspace() and separator != "\t")
    ):
        raise _Invalid(
            "separator", "The separator cannot be a mark written inside numbers: amounts would split in two."
        )
    sign = _sign(data)
    columns = _columns(data, warnings)
    balance_sign = Sign(_choice(data, "balance_sign"))
    if "balance_sign" in data and columns.balance is None:
        warnings.append(RuleWarning("balance_sign", "balance_sign has no effect without a balance column."))
    return RuleRead(
        TabularRule(
            name=name,
            separator=separator,
            encoding=codecs.lookup(encoding).name,
            skip_start=_count(data, "skip_lines_start"),
            skip_end=_count(data, "skip_lines_end"),
            date_format=fmt,
            decimal_mark=decimal_mark,
            columns=columns,
            default_account=_optional_text(data, "default_account"),
            default_currency=_optional_text(data, "default_currency"),
            sign=sign,
            balance_sign=balance_sign,
            column_count=_column_count(data, columns),
        ),
        tuple(warnings),
    )


def _sign(data: Mapping[str, object]) -> Sign:
    negate = data.get("negate_amounts", False)
    if not isinstance(negate, bool):
        raise _Invalid("negate_amounts", "negate_amounts must be true or false.")
    if "sign" not in data:
        return Sign.FLIP if negate else Sign.AS_WRITTEN
    sign = Sign(_choice(data, "sign"))
    if "negate_amounts" in data and (sign is Sign.FLIP) != negate:
        raise _Invalid("sign", "sign and negate_amounts disagree; keep one of them.")
    return sign


def _columns(data: Mapping[str, object], warnings: list[RuleWarning]) -> Columns:
    raw = data.get("columns")
    if not isinstance(raw, Mapping):
        raise _Invalid("columns", "The rule needs its columns: at least the date and the amount.")
    cols = cast("Mapping[object, object]", raw)  # a YAML mapping: its keys are not known to be text
    warnings.extend(
        RuleWarning(f"columns.{k}", f"The column '{k}' is not a rule column, so it is not read.")
        for k in cols
        if k not in _COLUMN_KEYS
    )
    numbers: dict[str, int | None] = {}
    for key in _COLUMN_KEYS:
        value = cols.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise _Invalid(f"columns.{key}", "A column is a whole number from 1 (the leftmost column).")
        numbers[key] = value
    date = numbers["date"]
    if date is None:
        raise _Invalid("columns.date", "The rule needs the date column.")
    single, debit, credit = numbers["amount"], numbers["amount_debit"], numbers["amount_credit"]
    amount: int | DebitCredit
    if single is not None and debit is None and credit is None:
        amount = single
    elif single is None and debit is not None and credit is not None:
        amount = DebitCredit(debit, credit)
    elif single is not None:
        raise _Invalid("columns.amount", "Use either amount or amount_debit with amount_credit, not both.")
    else:
        raise _Invalid("columns.amount", "The rule needs amount, or both amount_debit and amount_credit.")
    used = [numbers[k] for k in _NUMBER_COLUMNS if numbers[k] is not None]
    if len(used) != len(set(used)):
        raise _Invalid("columns", "The date, amount and balance columns must be different columns.")
    return Columns(
        date=date,
        amount=amount,
        payee=numbers["payee"],
        narration=numbers["narration"],
        memo=numbers["memo"],
        balance=numbers["balance"],
    )


def _column_count(data: Mapping[str, object], columns: Columns) -> int | None:
    if "column_count" not in data:
        return None
    value = data["column_count"]
    if isinstance(value, bool) or not isinstance(value, int) or value < columns.highest:
        raise _Invalid(
            "column_count",
            f"column_count must be a whole number of cells, at least {columns.highest} (the rule's columns).",
        )
    return value


def _text(data: Mapping[str, object], key: str, default: str) -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise _Invalid(key, f"{key} must be text.")
    return value


def _optional_text(data: Mapping[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _Invalid(key, f"{key} must be text.")
    return value.strip()


def _count(data: Mapping[str, object], key: str) -> int:
    value = data.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _Invalid(key, f"{key} must be a whole number from 0.")
    return value


def _choice(data: Mapping[str, object], key: str) -> str:
    value = data.get(key, Sign.AS_WRITTEN.value)
    if value not in (Sign.AS_WRITTEN.value, Sign.FLIP.value):
        raise _Invalid(key, f"{key} must be as_written or flip.")
    return str(value)
