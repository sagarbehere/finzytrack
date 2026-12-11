"""Amounts and dates as statement files write them: the kernel's parsers for import (L3-11; ADR-0027 "one tabular
reader on the kernel parsers"; `design/specs/verticals/A-import.md` F6 and B.7 slice I1).

One amount parser and one date parser for every source the import reads (a rule's CSV cells now; spreadsheet cells,
OFX and an agent's `import.stage_rows` rows later), so every source reads every sign form alike. Each returns the
value or an `Unreadable` whose message quotes nothing of the text: the reason may reach an agent, which never gets a
file's own text back (A-import T15).

**Amounts** (`parse_amount`): the number as written, exact (`Decimal` from its digits, never a float) and with its
written scale (`"1,234.50"` is `1234.50`, INV-06). The rule names the decimal mark (`.` or `,`); the other marks
group digits: `,`, `'`, U+2019 and spaces after a `.` mark, `.`, `'`, U+2019 and spaces after a `,` mark. Groups
are checked: the last group before the decimal mark has three digits, the groups between two or three (so Indian
`1,23,456.00` and `1,234,567.00` both read), the first one to three. So `12,50` under a `.` rule is refused,
never read as 1250.
The sign may be written one way, never two:
- a leading `-` (also the minus sign U+2212, the en dash U+2013, the small and fullwidth hyphen-minus) or `+`;
- a trailing `-` (`1.234,56-`);
- parentheses around the amount (`(12.00)`, accounting style);
- `Dr` or `Cr` before or after it, any case, with an optional dot (`1,234.00 Dr` is -1234.00, `500 Cr` is +500):
  a debit is money out of the statement's account, on a bank and on a card statement alike.
A currency symbol (`$`, `₹`, `€`, any of Unicode's currency signs), an ISO 4217 code in capitals (`INR`) or `Rs`
(any case, the same code as `INR`) may stand before or after the number, outside or inside the sign; it is not read
(stated limit: a currency named in a cell is not compared with the account's; A-import D10 refuses a foreign-
currency line where the file says so in a currency column or an OFX field). Refused, each with its reason: no digit
at all, scientific notation (`1.23E+05`: the file has lost digits), two signs, two different currency codes, more
than two currency marks, marks that do not fit the decimal mark, any other character (so `500 DBT` and `CHQ 000101`
are refused: neither word is a currency). A zero is never negative (`-0.00` is `0.00`).

**Dates** (`date_format`, then `parse_date`): a rule's `date_format` in strftime's tokens, read once into a
`DateFormat`. Tokens: `%Y` (four digits), `%y` (two digits: 00-69 are 2000-2069, 70-99 are 1970-1999, as v0.3 read
them), `%m` and `%d` (one or two digits, exactly two when another number token is beside it with nothing between, on
either side: `%Y%m%d` never reads `2026125`), `%b` (Jan to Dec) and `%B` (January to December), any case, `%H`,
`%M`, `%S` (two digits; the time is checked and dropped), `%%`. Every other character must be in the text as
written. A format names one year, one month and one day. The date must exist: `31/02/2026` is refused, never read as
some day in March (L3-11).

**Writing a date** (`write_date`): a day written in a rule's format, so that `parse_date` reads it back to that day
(a spreadsheet's date cell is a day, not text; A-import slice I2, S0296): `%Y` four digits, `%m` and `%d` two, `%b`
and `%B` the English month name, `%H`, `%M` and `%S` the time given (else zeros). A day the format cannot write
(`%y` outside 1970-2069) gives None, so nothing guesses a century.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal

__all__ = [
    "AMOUNT_CURRENCIES",
    "AMOUNT_EMPTY",
    "AMOUNT_NOT_A_NUMBER",
    "AMOUNT_SCIENTIFIC",
    "AMOUNT_SEPARATORS",
    "AMOUNT_TWO_SIGNS",
    "DATE_EMPTY",
    "DATE_NOT_IN_FORMAT",
    "DATE_NO_SUCH_DAY",
    "DateFormat",
    "DecimalMark",
    "Unreadable",
    "WrittenSign",
    "date_format",
    "has_digit",
    "parse_amount",
    "parse_date",
    "parse_signed_amount",
    "write_date",
]

type DecimalMark = Literal[".", ","]


class WrittenSign(StrEnum):
    """How an amount's sign is written: none, a minus (or parentheses), a plus, Dr or Cr."""

    NONE = "none"
    MINUS = "minus"
    PLUS = "plus"
    DR = "dr"
    CR = "cr"

    @property
    def negative(self) -> bool:
        return self in (WrittenSign.MINUS, WrittenSign.DR)


@dataclass(frozen=True, slots=True)
class Unreadable:
    """Why a text is not an amount or a date: a stable code and a plain message that quotes none of the text."""

    why: str
    message: str


AMOUNT_EMPTY: Final = Unreadable("amount_empty", "There is no amount.")
AMOUNT_NOT_A_NUMBER: Final = Unreadable("amount_not_a_number", "The amount is not a number.")
AMOUNT_SCIENTIFIC: Final = Unreadable(
    "amount_scientific", "The amount is in scientific notation (such as 1.23E+05), so the file has lost its digits."
)
AMOUNT_TWO_SIGNS: Final = Unreadable("amount_two_signs", "The amount has more than one sign (such as a minus and Dr).")
AMOUNT_SEPARATORS: Final = Unreadable(
    "amount_separators", "The amount's separators do not fit the rule's decimal separator."
)
AMOUNT_CURRENCIES: Final = Unreadable("amount_currencies", "The amount names two different currency codes.")
DATE_EMPTY: Final = Unreadable("date_empty", "There is no date.")
DATE_NO_SUCH_DAY: Final = Unreadable("date_no_such_day", "There is no such date (such as 31 February).")
DATE_NOT_IN_FORMAT: Final = Unreadable("date_not_in_format", "The date does not fit the rule's date format.")

_MINUS: Final = frozenset("-\u2212\u2013\ufe63\uff0d")
_GROUPS_AFTER_DOT: Final = frozenset(",'\u2019 \u00a0\u2007\u2009\u202f")
_GROUPS_AFTER_COMMA: Final = frozenset(".'\u2019 \u00a0\u2007\u2009\u202f")
_DR_CR_START: Final = re.compile(r"(?i)^(dr|cr)\.?(?![a-z])")
_DR_CR_END: Final = re.compile(r"(?i)(?<![a-z])(dr|cr)\.?$")
_ISO_4217: Final = frozenset(
    [
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BOV",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHE",
        "CHF",
        "CHW",
        "CLF",
        "CLP",
        "CNY",
        "COP",
        "COU",
        "CRC",
        "CUC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MXV",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SLL",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "USN",
        "UYI",
        "UYU",
        "UYW",
        "UZS",
        "VED",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XAG",
        "XAU",
        "XBA",
        "XBB",
        "XBC",
        "XBD",
        "XCD",
        "XCG",
        "XDR",
        "XOF",
        "XPD",
        "XPF",
        "XPT",
        "XSU",
        "XTS",
        "XUA",
        "XXX",
        "YER",
        "ZAR",
        "ZMW",
        "ZWG",
        "ZWL",
    ]
)
"""The currency codes of ISO 4217 (the list of 2026-01): a code in an amount cell is one of these, so a word such as
`DBT`, `CHQ` or `REF` beside a number is never taken for a currency and dropped (S0282 red team RT-F4)."""
_CODE_START: Final = re.compile(r"^([A-Z]{3}|[Rr][Ss]\.?)(?![A-Za-z])")
_CODE_END: Final = re.compile(r"(?<![A-Za-z])([A-Z]{3}|[Rr][Ss]\.?)$")
_EXPONENT: Final = re.compile(r"\d[eE][+\-\u2212]?\d")


def has_digit(text: str) -> bool:
    """Whether a cell holds a number at all: a cell with no digit (empty, `-`, `n/a`, a column title) has no amount."""
    return any(c.isdigit() for c in text)


def parse_amount(text: str, decimal_mark: DecimalMark) -> Decimal | Unreadable:
    """The amount `text` writes, exact and with its written scale, or why it cannot be read (module docstring)."""
    read = parse_signed_amount(text, decimal_mark)
    return read if isinstance(read, Unreadable) else read[0]


def parse_signed_amount(text: str, decimal_mark: DecimalMark) -> tuple[Decimal, WrittenSign] | Unreadable:
    """As `parse_amount`, with the sign as written (`WrittenSign`). A debit and a credit column use it to refuse a sign
    that contradicts the column, and to find the debits written with a minus (S0282 RT-F5; owner, 2026-12-10)."""
    if not has_digit(text):
        return AMOUNT_EMPTY
    if _EXPONENT.search(text):
        return AMOUNT_SCIENTIFIC
    peeled = _peel(text.strip())
    if isinstance(peeled, Unreadable):
        return peeled
    body, sign = peeled
    number = _number(body, decimal_mark)
    if isinstance(number, Unreadable):
        return number
    value = Decimal(number)  # exact: digits, one '.' and nothing else, built by _number
    # copy_negate is exact at any length; unary minus rounds to the context's 28 digits (RT-F8)
    return (value.copy_negate() if sign.negative and value != 0 else value), sign


def _peel(text: str) -> tuple[str, WrittenSign] | Unreadable:
    """The number left after taking off the currency marks and the sign around it, and the sign taken. Peeling goes from
    both ends until nothing more comes off, so `$(1,234.00)` and `(1,234.00) USD` read alike. It stops at a
    second sign or a third currency mark, each already a refusal, so its rounds are few and the cost is linear in
    the cell, however many marks a hostile cell repeats (S0282 V-02)."""
    signs: list[WrittenSign] = []
    codes: set[str] = set()
    marks = 0
    while True:
        if len(signs) > 1:
            return AMOUNT_TWO_SIGNS
        if marks > 2:
            return AMOUNT_NOT_A_NUMBER
        if len(codes) > 1:
            return AMOUNT_CURRENCIES
        before = text
        text = text.strip()
        if text[:1] and unicodedata.category(text[0]) == "Sc":
            text = text[1:]
            marks += 1
        elif text[-1:] and unicodedata.category(text[-1]) == "Sc":
            text = text[:-1]
            marks += 1
        elif (m := _CODE_START.match(text)) and _is_code(m.group(1)):
            text = text[m.end() :]
            marks += 1
            codes.add(_code(m.group(1)))
        elif (m := _CODE_END.search(text)) and _is_code(m.group(1)):
            text = text[: m.start()]
            marks += 1
            codes.add(_code(m.group(1)))
        elif m := _DR_CR_START.match(text):
            signs.append(WrittenSign.DR if m.group(1).lower() == "dr" else WrittenSign.CR)
            text = text[m.end() :]
        elif m := _DR_CR_END.search(text):
            signs.append(WrittenSign.DR if m.group(1).lower() == "dr" else WrittenSign.CR)
            text = text[: m.start()]
        elif text[:1] in _MINUS and text[:1]:
            signs.append(WrittenSign.MINUS)
            text = text[1:]
        elif text[:1] == "+":
            signs.append(WrittenSign.PLUS)
            text = text[1:]
        elif text[-1:] in _MINUS and text[-1:]:
            signs.append(WrittenSign.MINUS)
            text = text[:-1]
        elif text.startswith("(") and text.endswith(")") and len(text) > 1:
            signs.append(WrittenSign.MINUS)
            text = text[1:-1]
        if text == before:
            return text, (signs[0] if signs else WrittenSign.NONE)


def _is_code(word: str) -> bool:
    return word in _ISO_4217 or word.rstrip(".").lower() == "rs"


def _code(word: str) -> str:
    """The code a currency mark names: `Rs`, in any case, is the rupee's `INR` (S0282 RT2-F5)."""
    return "INR" if word.rstrip(".").lower() == "rs" else word


def _number(body: str, decimal_mark: DecimalMark) -> str | Unreadable:
    """`body` as plain `digits[.digits]`, its groups checked against the decimal mark; or why not."""
    groups = _GROUPS_AFTER_DOT if decimal_mark == "." else _GROUPS_AFTER_COMMA
    if any(not (c.isascii() and c.isdigit()) and c != decimal_mark and c not in groups for c in body):
        return AMOUNT_NOT_A_NUMBER
    whole, mark, fraction = body.partition(decimal_mark)
    if decimal_mark in fraction or any(c in groups for c in fraction):
        return AMOUNT_SEPARATORS
    if mark and not fraction and not whole:
        return AMOUNT_NOT_A_NUMBER
    used = {c for c in whole if c in groups}
    if len(used) > 1:
        return AMOUNT_SEPARATORS
    if used:
        parts = whole.split(used.pop())
        if not (1 <= len(parts[0]) <= 3 and len(parts[-1]) == 3 and all(len(p) in (2, 3) for p in parts[1:-1])):
            return AMOUNT_SEPARATORS
        whole = "".join(parts)
    if not whole and not fraction:
        return AMOUNT_NOT_A_NUMBER
    return f"{whole or '0'}.{fraction}" if fraction else whole


_MONTHS: Final = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_NUMBER_TOKENS: Final = frozenset("YymdHMS")
_SUPPORTED: Final = frozenset("YymdbBHMS%")


@dataclass(frozen=True, slots=True)
class DateFormat:
    """A rule's date format, read once (`date_format`); `text` is the format as the rule writes it."""

    text: str
    pattern: re.Pattern[str] = field(repr=False, compare=False)
    tokens: tuple[str, ...] = field(repr=False, compare=False)


def date_format(text: str) -> DateFormat | Unreadable:
    """The date format `text`, or why a rule cannot use it (module docstring)."""
    tokens: list[str] = []  # each a directive letter, or "" for a literal piece
    literals: list[str] = []
    i = 0
    while i < len(text):
        if text[i] != "%":
            tokens.append("")
            literals.append(text[i])
            i += 1
            continue
        letter = text[i + 1 : i + 2]
        if letter not in _SUPPORTED or not letter:
            return Unreadable("format_directive", f"The date format has a directive it cannot read: %{letter}.")
        if letter == "%":
            tokens.append("")
            literals.append("%")
        else:
            tokens.append(letter)
            literals.append("")
        i += 2
    letters = [t for t in tokens if t]
    years, months, days = (sum(t in kind for t in letters) for kind in ("Yy", "mbB", "d"))
    if (years, months, days) != (1, 1, 1) or len(letters) != len(set(letters)):
        return Unreadable("format_fields", "The date format must name the year, the month and the day once each.")
    pattern = ""
    for n, (token, literal) in enumerate(zip(tokens, literals, strict=True)):
        if not token:
            pattern += re.escape(literal)
            continue
        # a number token beside another number token (either side, nothing between) has its full width: never guessed
        follows_number = (n + 1 < len(tokens) and tokens[n + 1] in _NUMBER_TOKENS) or (
            n > 0 and tokens[n - 1] in _NUMBER_TOKENS
        )
        pattern += {
            "Y": r"(\d{4})",
            "y": r"(\d{2})",
            "m": r"(\d{2})" if follows_number else r"(\d{1,2})",
            "d": r"(\d{2})" if follows_number else r"(\d{1,2})",
            "H": r"(\d{2})",
            "M": r"(\d{2})",
            "S": r"(\d{2})",
            "b": r"([A-Za-z]{3})",
            "B": r"([A-Za-z]+)",
        }[token]
    return DateFormat(text, re.compile(pattern, re.ASCII), tuple(letters))


def parse_date(text: str, fmt: DateFormat) -> date | Unreadable:
    """The civil date `text` writes in `fmt`, or why it cannot be read (module docstring)."""
    text = text.strip()
    if not text:
        return DATE_EMPTY
    m = fmt.pattern.fullmatch(text)
    if m is None:
        return DATE_NOT_IN_FORMAT
    year = month = day = 0
    for token, value in zip(fmt.tokens, m.groups(), strict=True):
        match token:
            case "Y":
                year = int(value)
            case "y":
                year = int(value) + (2000 if int(value) < 70 else 1900)
            case "m":
                month = int(value)
            case "d":
                day = int(value)
            case "b":
                month = next((n for n, name in enumerate(_MONTHS, 1) if name[:3] == value.lower()), -1)
            case "B":
                month = next((n for n, name in enumerate(_MONTHS, 1) if name == value.lower()), -1)
            case "H":
                if int(value) > 23:
                    return DATE_NOT_IN_FORMAT
            case _:  # "M" or "S"
                if int(value) > 59:
                    return DATE_NOT_IN_FORMAT
    if month == -1:  # a month name that is not one
        return DATE_NOT_IN_FORMAT
    try:
        return date(year, month, day)
    except ValueError:
        return DATE_NO_SUCH_DAY


def write_date(day: date, fmt: DateFormat, clock: tuple[int, int, int] = (0, 0, 0)) -> str | None:
    """`day` written in `fmt` (with `clock`'s hour, minute and second where `fmt` names them), or None when `fmt`
    cannot write it so that `parse_date` reads it back to `day` (module docstring)."""
    if isinstance(day, datetime):
        msg = "write_date takes a day; a date and time gives its day first (app.domain.dates.wall_day)"
        raise TypeError(msg)
    hour, minute, second = clock
    fields = {
        "Y": f"{day.year:04d}",
        "y": f"{day.year % 100:02d}",
        "m": f"{day.month:02d}",
        "d": f"{day.day:02d}",
        "b": _MONTHS[day.month - 1][:3].capitalize(),
        "B": _MONTHS[day.month - 1].capitalize(),
        "H": f"{hour:02d}",
        "M": f"{minute:02d}",
        "S": f"{second:02d}",
        "%": "%",
    }
    out: list[str] = []
    i = 0
    text = fmt.text
    while i < len(text):
        if text[i] == "%":
            out.append(fields[text[i + 1]])  # a DateFormat holds only known directives
            i += 2
        else:
            out.append(text[i])
            i += 1
    written = "".join(out)
    return written if parse_date(written, fmt) == day else None
