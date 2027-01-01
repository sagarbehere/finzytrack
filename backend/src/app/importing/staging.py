"""What `import.stage_rows` asks, checked at the edge, and its rows read (A-import IC7, "The AI path", B.2; T6, T13,
JA-9, L4-09; S1518, I6 part P5). Pure: the operation (`app.importing.operations`) reads the import and stages the lines.

**Everything that decides what a row means is stated by the caller, and nothing is worked out** (the owner: "Whenever we
try to do something clever or make a guess about the data, edge cases come back to bite us"): the account, the currency,
the date order and the sign.

- **A row** (`read_rows`) is a date in the stated order with a four-digit year, its parts split by one of `-`, `/` and
  `.` and nothing around it, white space included; an amount as a plain number (`-?digits[.digits]`: no grouping, no
  `Dr`, no plus, no zeros in front) with no more decimals than the currency has; and up to four texts of at most 1,024
  characters. One that is not is listed with its reason, quoting nothing of it, and never repaired. A row of another
  shape (an unknown field, a JSON number) refuses the call.
- **A balance** (`Balance`) is a plain number in the rows' own sign and what the statement calls it: `you_owe` or
  `you_have` (owner, 2026-12-29: "Ask what the statement says (recommended)"). Without that word it is refused, unless
  it is zero, which has no side. What contradicts the sign is `app.importing.core.statement.check_stated`'s to say.
- **A batch** names its import, that import's revision and the source; a call without `source_id` starts a statement.
- **Bounds** (INV-10): the API's 1 MiB request guard holds the rows and their texts; an amount has at most 64 digits.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Final, Literal, Self

from pydantic import BaseModel, Field, StrictInt, model_validator

from app.domain.minor_units import fits_minor_unit, minor_unit
from app.domain.money import negated, plain
from app.domain.parse import (
    AMOUNT_EMPTY,
    AMOUNT_TOO_LONG,
    DATE_EMPTY,
    DATE_NOT_IN_FORMAT,
    DateFormat,
    Unreadable,
    date_format,
    parse_amount,
    parse_date,
)
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, Rejected
from app.importing.core.statement import StatedBalance
from app.importing.core.tabular import TEXT_LIMIT
from app.importing.edits import MAX_ACCOUNT, Text
from app.ops.fields import MAX_REASON, AmountInput, CivilDateInput, RequestId, SessionId

__all__ = ["Balance", "Row", "StageRows", "StatedStatement", "read_rows"]

type DateOrder = Literal["year_month_day", "day_month_year", "month_day_year"]

_SEPARATORS: Final = "-/."
_TEXTS: Final = ("payee", "narration", "memo", "reference")

DATE_NOT_IN_ORDER: Final = Unreadable(
    DATE_NOT_IN_FORMAT.why,
    "The date is not written in the order you gave, with a four-digit year, one of - / . between its parts "
    "and nothing around it.",
)
AMOUNT_NOT_PLAIN: Final = Unreadable(
    "amount_not_a_number", "The amount is not a plain number, such as 1234.50 or -1234.50."
)
AMOUNT_MINOR_UNIT: Final = Unreadable("amount_minor_unit", "The amount has more decimals than its currency has.")


class Row(BaseModel, frozen=True, extra="forbid"):
    """One line of the statement, its date and amount as text."""

    date: Text | None = Field(default=None, description="In the order date_order says, such as 2026-03-04.")
    amount: Text | None = Field(
        default=None,
        description=(
            "A plain number, such as 1234.50 or -1234.50: no thousands separator, currency, Dr or Cr. Never just drop "
            "a Dr or Cr, or the column an amount stands in: write what it says as the sign. With sign as_ledger, "
            "500 Dr (a debit, money out) is -500 and 500 Cr is 500; with flip, 500 Dr is 500 and 500 Cr is -500."
        ),
    )
    payee: Text | None = None
    narration: Text | None = None
    memo: Text | None = None
    reference: Text | None = Field(
        default=None, description="The statement's reference for the line: shown, never used to find duplicates."
    )


class Balance(BaseModel, frozen=True, extra="forbid"):
    amount: AmountInput = Field(description="A plain number with the plus or minus of the same convention as the rows.")
    statement_says: Literal["you_owe", "you_have"] | None = Field(
        default=None,
        description=(
            "What the statement itself calls this balance: money you owe (amount due, overdrawn) or money you have "
            "(in credit). An available balance or available credit is what you may still spend, and can count a "
            "borrowing limit: it is not the balance, so never send it. Read the word from the statement, never from "
            "the kind of account. Required unless the balance is zero."
        ),
    )

    @model_validator(mode="after")
    def _says(self) -> Self:
        if self.statement_says is None and Decimal(self.amount) != 0:  # exact: `AmountInput`'s plain text
            msg = "say what the statement calls this balance: statement_says is you_owe or you_have"
            raise ValueError(msg)
        return self

    def stated(self) -> StatedBalance:
        owed = None if self.statement_says is None else self.statement_says == "you_owe"
        return StatedBalance(Decimal(self.amount), owed)  # exact: as above


class StatedStatement(BaseModel, frozen=True, extra="forbid"):
    """The statement's balances."""

    opening: Balance | None = None
    closing: Balance | None = None
    as_of: CivilDateInput | None = Field(default=None, description="The closing balance's date, YYYY-MM-DD.")

    @model_validator(mode="after")
    def _a_balance(self) -> Self:
        if self.opening is None and self.closing is None:
            msg = "give the opening or the closing balance, or leave statement out"
            raise ValueError(msg)
        return self


class StageRows(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId | None = Field(
        default=None, description="Your open import to add to; leave it out to start a new import."
    )
    expected_revision: StrictInt | None = Field(
        default=None,
        ge=1,
        le=10**15,
        description="With session_id: the import's session_revision as you last read it. Another one adds nothing.",
    )
    source_id: SessionId | None = Field(
        default=None,
        description=(
            "The statement to add this batch to: the source_id its first batch answered. Leave it out for a "
            "statement's first batch."
        ),
    )
    anchor_account: Annotated[Text, Field(min_length=1, max_length=MAX_ACCOUNT)] = Field(
        description="The statement's account: an Assets or Liabilities account your ledger has."
    )
    currency: Annotated[Text, Field(min_length=1, max_length=24)] = Field(
        description="The statement's currency, such as EUR."
    )
    date_order: DateOrder = Field(description="The order in which the rows' dates are written.")
    sign: Literal["as_ledger", "flip"] = Field(
        description=(
            "What a plus means in the rows and balances. as_ledger: money into the account, so money you owe is "
            "negative. flip: the other way round, as a card statement that prints purchases and the amount due "
            "without a minus."
        )
    )
    rows: list[Row] = Field(min_length=1, description="The lines, in the statement's order.")
    statement: StatedStatement | None = Field(
        default=None,
        description=(
            "The statement's balances, sent once, with its last batch: they are checked over all its rows, and it "
            "then takes no more. Leave it out when the statement prints none: nothing then checks the sign. Nor does "
            "anything when a row could not be read."
        ),
    )
    reason: str | None = Field(
        default=None, max_length=MAX_REASON, description="Why you add these rows, kept with the import."
    )

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if (self.session_id is None) != (self.expected_revision is None):
            msg = "give session_id and expected_revision together"
            raise ValueError(msg)
        if self.source_id is not None and self.session_id is None:
            msg = "a source_id needs the session_id of its import"
            raise ValueError(msg)
        return self


def read_rows(rows: Iterable[Row], start: int, *, order: DateOrder, currency: str, flip: bool) -> list[Line | Rejected]:
    """Each row's outcome, numbered from `start`."""
    tokens = [f"%{'Y' if part == 'year' else part[0]}" for part in order.split("_")]  # %Y, %m and %d as stated
    formats = {s: f for s in _SEPARATORS if isinstance(f := date_format(s.join(tokens)), DateFormat)}
    unit = minor_unit(currency)
    return [_read_row(n, row, formats, unit, flip=flip) for n, row in enumerate(rows, start)]


def _read_row(
    number: int, row: Row, formats: Mapping[str, DateFormat], unit: int | None, *, flip: bool
) -> Line | Rejected:
    day = _date(row.date or "", formats)
    if isinstance(day, Unreadable):
        return _rejected(number, day)
    amount = _amount(row.amount or "", unit)
    if isinstance(amount, Unreadable):
        return _rejected(number, amount)
    texts = {name: getattr(row, name) or "" for name in _TEXTS}
    long = next((name for name, text in texts.items() if len(text) > TEXT_LIMIT), None)
    if long is not None:
        return _rejected(number, Unreadable("field_long", f"The {long} is longer than 1,024 characters."))
    return Line(
        row=number,
        date=day,
        amount=negated(amount) if flip else amount,
        statement_amount=amount,
        payee=UntrustedText(texts["payee"]),
        narration=UntrustedText(texts["narration"]),
        memo=UntrustedText(texts["memo"]),
        balance=None,
        reference=UntrustedText(texts["reference"]) if texts["reference"] else None,
    )


def _date(text: str, formats: Mapping[str, DateFormat]) -> date | Unreadable:
    if not text.strip():
        return DATE_EMPTY
    if text != text.strip():  # `parse_date` takes white space around a file's cell; here the date is as stated
        return DATE_NOT_IN_ORDER
    fmt = next((f for s, f in formats.items() if s in text), None)
    day = DATE_NOT_IN_FORMAT if fmt is None else parse_date(text, fmt)
    return DATE_NOT_IN_ORDER if day == DATE_NOT_IN_FORMAT else day


def _amount(text: str, unit: int | None) -> Decimal | Unreadable:
    if not text.strip():
        return AMOUNT_EMPTY
    amount = parse_amount(text, ".")
    if amount == AMOUNT_TOO_LONG:
        return AMOUNT_TOO_LONG
    # the kernel's parser reads more than a plain number: only a text that is the number as we write it is taken
    if isinstance(amount, Unreadable) or plain(amount.copy_abs()) != text.removeprefix("-"):
        return AMOUNT_NOT_PLAIN
    return amount if fits_minor_unit(amount, unit) else AMOUNT_MINOR_UNIT


def _rejected(number: int, why: Unreadable) -> Rejected:
    return Rejected(number, None, why.why, why.message, UntrustedText(""))
