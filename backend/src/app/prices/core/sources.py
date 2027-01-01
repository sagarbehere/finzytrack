"""The table of price sources, and which one a holding's `fetch-symbol` names (I-investments B.5; EP-05; S3008).

`amfi:<scheme code>` is an Indian mutual fund on mfapi.in; anything else is a Yahoo symbol, sent as written. A symbol is
what leaves this computer, so its form is a short closed alphabet: text with a space, a colon, a slash, an at sign or
another such character, or longer than 32 characters (a sentence, a ledger account, an address) is refused before a
request is built. Stated limit: one short word or number is a symbol by its form, whatever it means (a surname, an
account number), and is sent when it stands in `fetch-symbol`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from app.prices.core.answers import Label, Refused

__all__ = ["AMFI", "SOURCES", "YAHOO", "Route", "Source", "route"]


@dataclass(frozen=True, slots=True)
class Source:
    """One source: `id` is what a written price's `source` says; `sends` is all that leaves this computer."""

    id: Literal["yahoo", "amfi"]
    version: int
    label: Label
    host: str
    symbol: str
    sends: str
    description: str


YAHOO: Final = Source(
    id="yahoo",
    version=1,
    label="Yahoo Finance",
    host="query1.finance.yahoo.com",
    symbol="a Yahoo symbol: VOO, ^GSPC, INR=X",
    sends="the symbol; for past prices, the first day needed and today",
    description="Prices of shares, funds and exchange rates, in the currency Yahoo states (unofficial address)",
)
AMFI: Final = Source(
    id="amfi",
    version=1,
    label="mfapi.in",
    host="api.mfapi.in",
    symbol="amfi: and the AMFI scheme code: amfi:120503",
    sends="the scheme code; in Find by fund name, the text typed",
    description="NAVs of Indian mutual funds, in INR, from a third-party service (not AMFI)",
)
SOURCES: Final = (YAHOO, AMFI)

_YAHOO_SYMBOL: Final = re.compile(r"[A-Za-z0-9^][A-Za-z0-9.^=&-]{0,31}")
_AMFI_SYMBOL: Final = re.compile(r"amfi:[ ]?([0-9]{1,10})", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Route:
    """`symbol` as its source takes it: for mfapi.in, the scheme code alone."""

    source: Source
    symbol: str


def route(fetch_symbol: str) -> Route | Refused:
    text = fetch_symbol.strip()
    scheme = _AMFI_SYMBOL.fullmatch(text)
    if scheme is not None:
        return Route(AMFI, scheme.group(1))
    return Route(YAHOO, text) if _YAHOO_SYMBOL.fullmatch(text) else Refused("symbol_form")
