"""A tabular rule (CSV now, spreadsheets with A-import slice I2): v0.3's rule format read unchanged, as format 1, with
two keys added for the statement check (`design/specs/verticals/A-import.md` B.2 "Rules"; inventory V 3.10;
CAP-IMP-RULES-TABULAR). Pure: `read_rule` takes the mapping a rule file's YAML gives; finding, loading and saving the
files is the RuleStore's (slice I11).

The keys, as v0.3 read them (defaults in brackets):
- `name` (required, text);
- `separator` [`,`], one character, not a quote, a line break, a digit, the decimal mark, `.`, an apostrophe or a
  space (each is written inside numbers; a tab is allowed). A rule with a `,` decimal mark that states no separator
  loads (a v0.3 XLS rule has none, and a sheet's cells are typed), but the CSV reader refuses it
  (`importing.core.csv_rows.open_csv`): read with the default `,`, a CSV file's unquoted amounts split in two and can
  read short (S0296 fix rounds 1 and 2, V4, R2-7);
- `encoding` [`utf-8`], a text encoding Python knows;
- `skip_lines_start`, `skip_lines_end` [0]: the file's first and last physical lines, cut off before the CSV reader
  reads the rest (owner, 2026-12-11: "Count physical lines (Recommended)"; `importing.core.csv_rows`); the same lines
  v0.3 skipped unless a quoted cell in them spans lines (v0.3 counted CSV rows: such a header needs its count raised);
- `date_format` [`%Y-%m-%d`] (`app.domain.parse.date_format`); `decimal_separator` [`.`], `.` or `,`;
- `columns` (required): 1-based column numbers: `date` (required), either `amount` or both `amount_debit` and
  `amount_credit`, and optional `payee`, `narration`, `memo`; no two of the number columns (date, the amounts,
  balance) share a column;
- `default_account`, `default_currency`: optional text, checked against the ledger later (anchor checks, slice I4b;
  the currency exactly as the rule writes it, S1520);
  a rule without a currency has none (v0.3 assumed USD; F7). A statement is read with `for_statement(rule,
  currency)`: the rule with the statement's currency (the caller's, the anchor account's, when the rule states none;
  S1503), so the spreadsheet's money floor (`open_spreadsheet`) and the reader's minor-unit check (`read_rows`) take
  it from one value, `TabularRule.currency_unit`;
- `negate_amounts` [false]: every amount's sign is flipped (a card file that prints purchases as positive).
Added (A-import B.2; D2):
- `sign` [`as_written`]: `as_written` or `flip`, the same switch as `negate_amounts`; a rule giving both must agree;
  it turns only amounts that carry no Dr or Cr word: a word names its side as written (Dr is money out, Cr money in),
  so `flip` reads a card's plain purchases as money out and its `1,000.00 Cr` payments as money in (owner,
  2026-12-13: "(b) for F1"; S0321 fix round 1). A flip goes with one `amount` column only: with `amount_debit` and
  `amount_credit`, or with a `dr_cr` column, the columns already name each amount's side, so the rule is refused,
  naming `sign` (or `negate_amounts` when only that key asks for the flip). A v0.3 rule with debit and credit columns
  and `negate_amounts: true` (v0.3 then read every debit as money in) is refused the same way, never read silently
  (owner, 2026-12-13: "Rules should refuse split on flip ie Option B"; S0321 fix round 2, BL-0538);
- `columns.balance`: the running balance after each row, read for the statement check only;
- `balance_sign` [`as_written`]: `flip` for a file whose Balance column counts the other way from its amounts.
- `column_count` (none): the number of cells in the bank's export, which the user confirms once per bank (owner,
  2026-12-10: "B: Rule states its columns (Recommended)"); at least the rule's rightmost mapped column. A rule
  without it reads no lines: the reader answers the proposal to confirm (`app.importing.core.tabular`). The key is
  `column_count`, not `columns`, which names the column mapping in v0.3's format.
- `columns.dr_cr` with `dr_cr_values: {debit: [...], credit: [...]}` (BL-0502; owner, 2026-12-10: "Rule states it
  (Recommended)"): for an export that writes every amount unsigned and says in a column of its own whether the row is
  a debit or a credit. Only with one `amount` column. The column is not one the rule maps for anything else; the
  values are the exact cell texts that mean debit and credit, compared after trimming spaces and ignoring case (case
  never changes what a bank's indicator means; a case-only difference would list every row for no safety), each set
  non-empty and the two disjoint. No spelling is built in and nothing is inferred: the reader lists a row whose cell
  holds any other value (`app.importing.core.tabular`). Each needs the other.

For spreadsheets (A-import slice I2; S0296), as v0.3's XLS rules:
- `sheet_index` [0]: the sheet by its place, counted from 0 (the first sheet); `sheet_name`: the sheet by its name,
  exactly as the workbook names it. A rule giving both reads the name, as v0.3 did, and warns that the index is not
  read. A CSV file has no sheet: both keys are read and not used.

How the matcher reads the rule's lines (A-import B.2 "Matching", I5; JA-16, JB-18; S1510): `match_window_days` [3],
from 0 to 30, the days either side of a line within which a ledger posting or another file's line of the same amount
is its candidate (the narrow window; a shared id is looked for 30 days either side whatever this says); and
`payee_alike` [80], from 0 to 100, the percent at which two payees are "alike" (Reconcile's "Probably the same line";
in an import the likeness is only shown). Both are whole numbers (`app.domain.match.Thresholds`).

Which files a rule fits (A-import IC1, Flow 1 step 2; S1509, BL-1500): `match: {file_name, header}`, at least one,
each a text or a list of texts. `file_name` is a shell pattern (`*`, `?`, `[...]`) on the file's own name, in any case
(`HDFC_*.csv` fits `hdfc_march.CSV`); `header` is a text found, in any case and with each run of spaces as one,
inside one of the rule's header lines (its first `skip_lines_start` lines), so it needs `skip_lines_start` of at least
1. A list fits when one of its items does; when both keys are given, both must fit (`app.importing.rules.choice`). A
key `match` does not know is a warning and is not read, as at the top level; a `match` left with neither key is
invalid. Each key takes at most 16 texts of at most 256 characters (S1509 RT-3: every rule's `match` is tried on every
call). A rule with no `match` fits no file by itself: it is chosen by its name.

A value of the wrong type or out of range makes the rule invalid, naming the key (`RuleInvalid`). A key the format
does not know is a warning and is not read (CAP-IMP-RULES-TABULAR: "typo warnings first"), so a rule with a typo
still reads; v0.3 ignored such keys silently. Values are taken as YAML types them: a number written in quotes is text
and refused (v0.3's reader converted it). A whole number is at most 1,000,000 (`MAX_WHOLE`), far past any statement.

**A text UTF-8 cannot write** (half of a surrogate pair, which YAML's `"\\ud800"` gives) makes the rule invalid wherever
a key reads it, as a text or in a list of texts (BL-1565, S1532): neither the ledger's mirror nor an answer can hold
one. It is looked for once, before any key is read. What no key reads refuses nothing, and a refusal names its place by
the format's own keys, never by the file's text.
"""

from __future__ import annotations

import codecs
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Final, TypeGuard, cast

from app.domain.match import PAYEE_ALIKE, WIDE_WINDOW_DAYS, WINDOW_DAYS, Thresholds
from app.domain.minor_units import minor_unit
from app.domain.parse import DateFormat, DecimalMark, Unreadable, date_format

__all__ = [
    "Columns",
    "DebitCredit",
    "DrCrValues",
    "Match",
    "RuleInvalid",
    "RuleRead",
    "RuleWarning",
    "Sign",
    "TabularRule",
    "folded_line",
    "for_statement",
    "read_rule",
    "shown",
]


class Sign(StrEnum):
    AS_WRITTEN = "as_written"
    FLIP = "flip"


@dataclass(frozen=True, slots=True)
class DebitCredit:
    """Two amount columns: money out (`debit`) and money in (`credit`)."""

    debit: int
    credit: int


@dataclass(frozen=True, slots=True)
class DrCrValues:
    """The texts of the `dr_cr` column that mean debit (money out) and credit (money in), trimmed and case-folded."""

    debit: frozenset[str]
    credit: frozenset[str]

    def side(self, text: str) -> int | None:
        """The side a `dr_cr` cell's text names: -1 debit, 1 credit, None neither (trimmed, any case); the one home of
        this comparison (the CSV reader and the spreadsheet's sign check, S0296 R4-2)."""
        folded = text.strip().casefold()
        return -1 if folded in self.debit else 1 if folded in self.credit else None


@dataclass(frozen=True, slots=True)
class Columns:
    """1-based column numbers. `amount` is one column, or the debit and credit pair; `dr_cr` the column that says
    whether a one-column amount is a debit or a credit (BL-0502)."""

    date: int
    amount: int | DebitCredit
    payee: int | None
    narration: int | None
    memo: int | None
    balance: int | None
    dr_cr: int | None = None

    @property
    def mapped(self) -> frozenset[int]:
        """The columns the rule maps."""
        amount = (self.amount.debit, self.amount.credit) if isinstance(self.amount, DebitCredit) else (self.amount,)
        return frozenset(
            c
            for c in (self.date, *amount, self.payee, self.narration, self.memo, self.balance, self.dr_cr)
            if c is not None
        )

    @property
    def highest(self) -> int:
        """The rightmost column the rule maps."""
        return max(self.mapped)


@dataclass(frozen=True, slots=True)
class Match:
    """Which files a rule fits (module docstring): file-name patterns and header texts, each folded for comparing in
    any case (header texts with each run of spaces as one); either may be empty, never both."""

    file_names: frozenset[str]
    headers: frozenset[str]


def folded_line(text: str) -> str:
    """A text as `match.header` compares it: each run of spaces one space, trimmed, in any case."""
    return " ".join(text.split()).casefold()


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
    dr_cr_values: DrCrValues | None = None
    sheet: int | str = 0
    """A spreadsheet's sheet: its place from 0, or its name (`sheet_index`, `sheet_name`)."""
    match: Match | None = None
    """Which files the rule fits (module docstring); None: it is chosen by its name only."""
    thresholds: Thresholds = field(default_factory=Thresholds)
    """`match_window_days` and `payee_alike` (module docstring)."""

    @property
    def currency_unit(self) -> int | None:
        """The decimals the rule's currency has (ISO 4217's minor unit), or None: no currency, one with no minor unit,
        or a code ISO 4217 does not list (`inr`: a currency is written in capitals, by Beancount and by OFX; it is
        never guessed). The one home of "the currency's decimals" for a rule's readers (S1503 verifier V-1)."""
        return minor_unit(self.default_currency) if self.default_currency is not None else None


def for_statement(rule: TabularRule, currency: str | None) -> TabularRule:
    """`rule` as one statement is read with (module docstring): its `default_currency` the statement's `currency` when
    the caller knows it (the anchor account's); None keeps the rule's. A currency other than the rule's own is a
    `ValueError` (the anchor check refuses that file before it is read)."""
    if currency is None or rule.default_currency == currency:
        return rule
    if rule.default_currency is not None:
        msg = f"the statement's currency {currency} is not the rule's {rule.default_currency}"
        raise ValueError(msg)
    return replace(rule, default_currency=currency)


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
        "dr_cr_values",
        "sheet_index",
        "sheet_name",
        "match",
        "match_window_days",
        "payee_alike",
    }
)
_NOT_TEXT: Final = "This holds half a character (such as \\ud800), which is not text. Write the character itself."
_MATCH_KEYS: Final = ("file_name", "header")
_TEXT_SUBKEYS: Final = (
    ("match", "file_name"),
    ("match", "header"),
    ("dr_cr_values", "debit"),
    ("dr_cr_values", "credit"),
)
"""The keys that read a text inside a mapping (`columns` reads only numbers)."""
MAX_WHOLE: Final = 1_000_000
"""The largest whole number a rule may state: a column, a count of lines or cells, a sheet's place (S1537, V-4)."""
MATCH_TEXTS: Final = 16
MATCH_TEXT: Final = 256
_NUMBER_MARKS: Final = frozenset("'\N{RIGHT SINGLE QUOTATION MARK}")
_COLUMN_KEYS: Final = (
    "date",
    "amount",
    "amount_debit",
    "amount_credit",
    "payee",
    "narration",
    "memo",
    "balance",
    "dr_cr",
)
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


def _refuse_unwritable(data: Mapping[str, object]) -> None:
    """Refuse a text UTF-8 cannot write where a key reads one (module docstring), naming the key as the format does."""
    for key, value in data.items():
        if key in _KEYS and not _writable(value):
            raise _Invalid(key, _NOT_TEXT)
    for key, sub in _TEXT_SUBKEYS:
        inner = data.get(key)
        if isinstance(inner, Mapping) and not _writable(cast("Mapping[object, object]", inner).get(sub)):
            raise _Invalid(f"{key}.{sub}", _NOT_TEXT)


def _number(value: object, least: int = 0, most: int = MAX_WHOLE) -> TypeGuard[int]:
    """Whether a value is a whole number a rule may state."""
    return isinstance(value, int) and not isinstance(value, bool) and least <= value <= most


def shown(key: object) -> str:
    """A key of the file, or a file's name, as it is told: a `?` for each half of a character, which
    no answer can hold."""
    try:
        text = str(key)
    except ValueError:  # a number of thousands of digits, which Python does not write
        return "?"
    return text.encode("utf-8", "replace").decode("utf-8")


def _writable(value: object) -> bool:
    """Whether UTF-8 can write a text, or every text of a list; True for anything else."""
    texts = cast("list[object]", value) if isinstance(value, list) else [value]
    try:
        for text in texts:
            if isinstance(text, str):
                text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _read(data: Mapping[str, object]) -> RuleRead:
    _refuse_unwritable(data)
    warnings = [
        RuleWarning(shown(k), f"The key '{shown(k)}' is not a rule key, so it is not read.")
        for k in data
        if k not in _KEYS
    ]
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
    except (LookupError, ValueError):  # unknown; `undefined` refuses every text; a NUL (S1509 RT-1)
        raise _Invalid("encoding", "This is not a text encoding Finzytrack knows.") from None
    fmt = date_format(_text(data, "date_format", "%Y-%m-%d"))
    if isinstance(fmt, Unreadable):
        raise _Invalid("date_format", fmt.message)
    mark = _text(data, "decimal_separator", ".")
    if mark not in (".", ","):
        raise _Invalid("decimal_separator", "The decimal separator must be '.' or ','.")
    decimal_mark: DecimalMark = "." if mark == "." else ","
    if (
        (separator == decimal_mark and "separator" in data)  # unstated: a sheet needs none; `open_csv` refuses it
        or separator == "."
        or separator in _NUMBER_MARKS
        or (separator.isspace() and separator != "\t")
    ):
        raise _Invalid(
            "separator", "The separator cannot be a mark written inside numbers: amounts would split in two."
        )
    sign = _sign(data)
    columns = _columns(data, warnings)
    if sign is Sign.FLIP and (isinstance(columns.amount, DebitCredit) or columns.dr_cr is not None):
        raise _Invalid(
            "sign" if "sign" in data else "negate_amounts",
            "A sign flip works only with one amount column: debit and credit columns, or a debit/credit column, "
            "already say which amounts are money out and which are money in.",
        )
    balance_sign = Sign(_choice(data, "balance_sign"))
    if "balance_sign" in data and columns.balance is None:
        warnings.append(RuleWarning("balance_sign", "balance_sign has no effect without a balance column."))
    skip_start = _count(data, "skip_lines_start")
    return RuleRead(
        TabularRule(
            name=name,
            separator=separator,
            encoding=codecs.lookup(encoding).name,
            skip_start=skip_start,
            skip_end=_count(data, "skip_lines_end"),
            date_format=fmt,
            decimal_mark=decimal_mark,
            columns=columns,
            default_account=_optional_text(data, "default_account"),
            default_currency=_optional_text(data, "default_currency", as_written=True),
            sign=sign,
            balance_sign=balance_sign,
            column_count=_column_count(data, columns),
            dr_cr_values=_dr_cr_values(data, columns),
            sheet=_sheet(data, warnings),
            match=_match(data, skip_start, warnings),
            thresholds=Thresholds(
                _whole(data, "match_window_days", WINDOW_DAYS, WIDE_WINDOW_DAYS),
                _whole(data, "payee_alike", PAYEE_ALIKE, 100),
            ),
        ),
        tuple(warnings),
    )


def _match(data: Mapping[str, object], skip_start: int, warnings: list[RuleWarning]) -> Match | None:
    """The rule's `match` (module docstring), or None when the rule has none."""
    if "match" not in data:
        return None
    raw = data["match"]
    if not isinstance(raw, Mapping):
        raise _Invalid("match", "match needs file_name, header or both, each a text or a list of texts.")
    keys = cast("Mapping[object, object]", raw)
    warnings.extend(
        RuleWarning(f"match.{shown(k)}", f"The key '{shown(k)}' is not a match key, so it is not read.")
        for k in keys
        if k not in _MATCH_KEYS
    )
    if not any(k in keys for k in _MATCH_KEYS):
        raise _Invalid("match", "match needs file_name, header or both, each a text or a list of texts.")
    file_names = _match_texts(keys, "file_name")
    headers = frozenset(folded_line(t) for t in _match_texts(keys, "header"))
    if headers and skip_start == 0:
        raise _Invalid(
            "match.header",
            "match.header is looked for in the rule's header lines: set skip_lines_start to at least 1.",
        )
    return Match(file_names, headers)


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
        RuleWarning(f"columns.{shown(k)}", f"The column '{shown(k)}' is not a rule column, so it is not read.")
        for k in cols
        if k not in _COLUMN_KEYS
    )
    numbers: dict[str, int | None] = {}
    for key in _COLUMN_KEYS:
        value = cols.get(key)
        if value is not None and not _number(value, 1):
            raise _Invalid(f"columns.{key}", "A column is a whole number from 1 (the leftmost column) to 1,000,000.")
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
    dr_cr = numbers["dr_cr"]
    if dr_cr is not None:
        if isinstance(amount, DebitCredit):
            raise _Invalid(
                "columns.dr_cr",
                "A debit/credit column goes with one amount column, not with amount_debit and amount_credit.",
            )
        if dr_cr in (numbers[k] for k in _COLUMN_KEYS if k != "dr_cr"):
            raise _Invalid("columns.dr_cr", "The debit/credit column must be a column the rule reads for nothing else.")
    return Columns(
        date=date,
        amount=amount,
        payee=numbers["payee"],
        narration=numbers["narration"],
        memo=numbers["memo"],
        balance=numbers["balance"],
        dr_cr=dr_cr,
    )


def _match_texts(keys: Mapping[object, object], key: str) -> frozenset[str]:
    """`match.<key>`'s texts: at most `MATCH_TEXTS`, each at most `MATCH_TEXT` characters (S1509 RT-3: the choice reads
    every rule on every call, so a rule's texts bound its cost)."""
    if key not in keys:
        return frozenset()
    texts = _texts(keys[key], f"match.{key}")
    if len(texts) > MATCH_TEXTS or any(len(t) > MATCH_TEXT for t in texts):
        raise _Invalid(
            f"match.{key}", f"match.{key} takes at most {MATCH_TEXTS} texts of at most {MATCH_TEXT} characters each."
        )
    return texts


def _dr_cr_values(data: Mapping[str, object], columns: Columns) -> DrCrValues | None:
    """The `dr_cr` column's debit and credit texts (BL-0502): both sets, non-empty and disjoint, or neither key."""
    if "dr_cr_values" not in data:
        if columns.dr_cr is not None:
            raise _Invalid("dr_cr_values", "With a debit/credit column, the rule needs dr_cr_values: debit and credit.")
        return None
    if columns.dr_cr is None:
        raise _Invalid("dr_cr_values", "dr_cr_values needs columns.dr_cr, the column they are written in.")
    raw = data["dr_cr_values"]
    if not isinstance(raw, Mapping):
        raise _Invalid("dr_cr_values", "dr_cr_values needs debit and credit, each a text or a list of texts.")
    values = cast("Mapping[object, object]", raw)
    if set(values) != {"debit", "credit"}:
        raise _Invalid("dr_cr_values", "dr_cr_values needs exactly debit and credit, each a text or a list of texts.")
    debit, credit = _texts(values["debit"], "dr_cr_values.debit"), _texts(values["credit"], "dr_cr_values.credit")
    if debit & credit:
        raise _Invalid("dr_cr_values", "A text cannot mean both debit and credit (case is ignored).")
    return DrCrValues(debit, credit)


def _texts(value: object, key: str) -> frozenset[str]:
    items = cast("list[object]", value) if isinstance(value, list) else [value]
    texts = [v.strip().casefold() for v in items if isinstance(v, str)]
    if not items or len(texts) != len(items) or not all(texts):
        raise _Invalid(key, f"{key} must be a text, or a list of texts, none of them empty.")
    return frozenset(texts)


def _sheet(data: Mapping[str, object], warnings: list[RuleWarning]) -> int | str:
    """The rule's sheet: `sheet_name` when given (v0.3: the name overrides the index), else `sheet_index`, else 0."""
    index = _count(data, "sheet_index")
    name = data.get("sheet_name")
    if name is None:
        return index
    if not isinstance(name, str) or not name.strip():
        raise _Invalid("sheet_name", "sheet_name must be the sheet's name as the workbook writes it.")
    if "sheet_index" in data:
        warnings.append(RuleWarning("sheet_index", "sheet_index is not read: sheet_name names the sheet."))
    return name


def _column_count(data: Mapping[str, object], columns: Columns) -> int | None:
    if "column_count" not in data:
        return None
    value = data["column_count"]
    if not _number(value, columns.highest):
        raise _Invalid(
            "column_count",
            f"column_count must be a whole number of cells, at least {columns.highest} (the rule's columns) and at "
            "most 1,000,000.",
        )
    return value


def _text(data: Mapping[str, object], key: str, default: str) -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise _Invalid(key, f"{key} must be text.")
    return value


def _optional_text(data: Mapping[str, object], key: str, *, as_written: bool = False) -> str | None:
    """The key's text without the spaces around it, or, `as_written`, with them."""
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _Invalid(key, f"{key} must be text.")
    return value if as_written else value.strip()


def _count(data: Mapping[str, object], key: str) -> int:
    value = data.get(key, 0)
    if not _number(value):
        raise _Invalid(key, f"{key} must be a whole number from 0 to 1,000,000.")
    return value


def _whole(data: Mapping[str, object], key: str, default: int, top: int) -> int:
    value = data.get(key, default)
    if not _number(value, 0, top):
        raise _Invalid(key, f"{key} must be a whole number from 0 to {top}.")
    return value


def _choice(data: Mapping[str, object], key: str) -> str:
    value = data.get(key, Sign.AS_WRITTEN.value)
    if value not in (Sign.AS_WRITTEN.value, Sign.FLIP.value):
        raise _Invalid(key, f"{key} must be as_written or flip.")
    return str(value)
