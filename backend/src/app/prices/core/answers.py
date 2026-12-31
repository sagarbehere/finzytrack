"""What every price source's reader answers with: a price as the source states it, or a refusal (I-investments B.5,
[T10]; EP-06, EP-13; S3008).

A provider's answer is untrusted: it is read as JSON with exact numbers, every figure, day and currency is taken only
from where the source states it, and anything else is `Refused`. A refusal carries its reason and the source, never the
provider's text, so `words` are ours alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, DecimalException
from typing import Final, Literal, cast

__all__ = [
    "MAX_ROWS",
    "Label",
    "Quote",
    "Refused",
    "SourcePrice",
    "Why",
    "find_words",
    "read_json",
    "record",
    "status_refusal",
    "words",
]

MAX_ROWS: Final = 20_000
"""The most rows (days, or schemes found) of one answer: 50 years of trading days are about 12,600."""

type Label = Literal["Yahoo Finance", "mfapi.in"]

type Why = Literal[
    "symbol_form",
    "text_form",
    "unknown",
    "unreachable",
    "timed_out",
    "down",
    "refused",
    "too_large",
    "changed",
    "currency",
    "day",
    "no_price",
]


@dataclass(frozen=True, slots=True)
class SourcePrice:
    """The price of one unit: `number`, exactly as the source gave it, in `currency`, for the civil day `day`."""

    day: date
    number: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class Quote:
    """A symbol's latest price. `decimals` is how many of its decimals the source says are meant (Yahoo's `priceHint`),
    None when it does not say; the number is never rounded to it here (S3008, "Open for P3")."""

    price: SourcePrice
    decimals: int | None


@dataclass(frozen=True, slots=True)
class Refused:
    """No price, and why; `label` is the source, or None when nothing was asked."""

    why: Why
    label: Label | None = None


def read_json(body: bytes) -> object:
    """The answer's JSON, its fractions as exact `Decimal`s, or None when it is not JSON a reader can hold (another
    encoding than UTF-8, `NaN`, nesting too deep, a number no `Decimal` has). A JSON `null` is None too: both are an
    answer no reader knows."""
    try:
        return json.loads(body.decode("utf-8"), parse_float=Decimal, parse_constant=_no_constant)
    except (ValueError, RecursionError, DecimalException):
        return None


def _no_constant(name: str) -> object:
    raise ValueError(name)


def record(value: object) -> dict[str, object]:
    """`value` when it is a JSON object, else an empty one: every field a reader asks it for is then absent."""
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def status_refusal(status: int) -> Why | None:
    """What an HTTP status says of the whole answer; None for 200, the only one whose body holds prices."""
    if status == 200:
        return None
    if status in (401, 403, 429, 999) or 300 <= status < 400:  # 999: Yahoo's own "refused"
        return "refused"
    return "down" if status == 408 or 500 <= status < 600 else "changed"


def _what(refused: Refused) -> str:
    source = refused.label or "The price source"
    match refused.why:
        case "symbol_form":
            return "This price symbol cannot be looked up."
        case "text_form":
            return "This text cannot be looked up."
        case "unknown":
            return f"{source} does not know this symbol."
        case "unreachable":
            return f"Could not reach {source}."
        case "timed_out":
            return f"{source} did not answer in time."
        case "down":
            return f"{source} is not working now."
        case "refused":
            return f"{source} refused the request."
        case "too_large":
            return f"{source} sent too much to read."
        case "changed":
            return f"{source} answered in a way Finzytrack cannot read."
        case "currency":
            return f"{source} does not give this price in a currency Finzytrack can use."
        case "day":
            return f"{source} does not say which day this price is for."
        case "no_price":
            return f"{source} has no price for this symbol."


def words(refused: Refused) -> str:
    """What happened, that nothing was changed, and what to do (EP-27), where a price was asked for."""
    match refused.why:
        case "symbol_form":
            step = "Use a Yahoo symbol (VOO), or amfi: and the scheme code (amfi:120503)."
        case "text_form":
            step = "Type the fund's name, at most 100 characters."
        case "unknown":
            step = "Check the price symbol."
        case "unreachable" | "timed_out" | "down":
            step = "Try again later."
        case "refused" | "too_large" | "changed" | "currency" | "day" | "no_price":
            step = "Try again later, or type the price with Set price…."
    return f"{_what(refused)} Nothing was changed. {step}"


def find_words(refused: Refused) -> str:
    """`words` in Find by fund name, where the way on is the scheme code on the statement (I-investments §6,
    [V7UX-7])."""
    match refused.why:
        case "text_form":
            return words(refused)
        case "too_large":
            step = "Type more of the fund's name."
        case _:
            step = "Type the AMFI scheme code from your statement."
    return f"{_what(refused)} Nothing was changed. {step}"
