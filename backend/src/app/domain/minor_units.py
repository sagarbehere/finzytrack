"""The minor unit of each ISO 4217 currency: how many decimals its amounts are posted with (S0304 fix round 2; A-import
IR14 b; red team N1, N2).

A stated fact, transcribed by hand from ISO 4217 List One ("Current currency & funds code list", the column
"Minor unit"), as the maintenance agency (SIX Group) publishes it, with the amendments to 2025 (`XCG` added). The one
list of currency words in the kernel (`ISO_4217_CODES`; the amount parser's currency words are these, S0304 fix round
3, verifier R3-2). Whether a code is money is another list, the mirror's (`app.domain.cash_codes`; S2000 round 1).
It holds:
- every code of List One with its minor unit;
- List One's codes with no minor unit ("N.A.": precious metals, `XDR`, `XSU`, `XUA`, the bond units, `XTS`, `XXX`):
  currency words, but `minor_unit` gives None and nothing is checked against them;
- four codes withdrawn since 2021 (`CUC` 2021, `HRK` 2023, `SLL` 2024, `ZWL` 2024) with their last minor unit from
  List Three ("historic denominations"): a statement or ledger a user keeps from before may name them, and reading
  it must not turn its code into an unknown word. Older withdrawn codes are not listed.
A code not here (a commodity of a ledger, an older withdrawn currency) has no minor unit: nothing is checked.

The import reads an amount against its statement's currency: one written with more decimals than the currency posts
is not read (a thousands separator read as a decimal mark writes three, `1,500`). `fits_minor_unit` is that rule, for
every reader (the OFX reader's TRNAMT and BALAMT, S0304; the tabular reader's amounts and Balance cells for CSV, XLS
and XLSX, S1503, the broad review's B-8): an amount fits when it has at most the unit's decimals, or two when the unit
is smaller (a 0-decimal currency written `1500.00`), and every decimal past the unit is a zero; with no unit, any
amount fits.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

__all__ = ["ISO_4217_CODES", "fits_minor_unit", "minor_unit"]

# fmt: off
_ZERO: Final = frozenset({
    "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "UYI", "VND", "VUV", "XAF", "XOF",
    "XPF",
})
_THREE: Final = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})
_FOUR: Final = frozenset({"CLF", "UYW"})
_TWO: Final = frozenset({
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN", "BAM", "BBD", "BDT", "BGN", "BMD", "BND",
    "BOB", "BOV", "BRL", "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHE", "CHF", "CHW", "CNY", "COP", "COU",
    "CRC", "CUP", "CVE", "CZK", "DKK", "DOP", "DZD", "EGP", "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS",
    "GIP", "GMD", "GTQ", "GYD", "HKD", "HNL", "HTG", "HUF", "IDR", "ILS", "INR", "IRR", "JMD", "KES", "KGS", "KHR",
    "KPW", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD", "LSL", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU",
    "MUR", "MVR", "MWK", "MXN", "MXV", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR", "NZD", "PAB", "PEN", "PGK",
    "PHP", "PKR", "PLN", "QAR", "RON", "RSD", "RUB", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD", "SHP", "SLE", "SOS",
    "SRD", "SSP", "STN", "SVC", "SYP", "SZL", "THB", "TJS", "TMT", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH", "USD",
    "USN", "UYU", "UZS", "VED", "VES", "WST", "XCD", "XCG", "YER", "ZAR", "ZMW", "ZWG",
    # withdrawn, kept with their last unit (module docstring)
    "CUC", "HRK", "SLL", "ZWL",
})
_NO_UNIT: Final = frozenset({
    "XAG", "XAU", "XBA", "XBB", "XBC", "XBD", "XDR", "XPD", "XPT", "XSU", "XTS", "XUA", "XXX",
})
# fmt: on
ISO_4217_CODES: Final = _TWO | _ZERO | _THREE | _FOUR | _NO_UNIT
"""Every code above: the kernel's one list of currency codes (module docstring)."""


def minor_unit(code: str) -> int | None:
    """The decimals ISO 4217 gives `code`, or None when it gives none or does not list it (module docstring)."""
    if code in _TWO:
        return 2
    if code in _ZERO:
        return 0
    if code in _THREE:
        return 3
    if code in _FOUR:
        return 4
    return None


def fits_minor_unit(amount: Decimal, unit: int | None) -> bool:
    """Whether `amount`, with its written scale, fits a currency of `unit` decimals (module docstring)."""
    if unit is None:
        return True
    exponent = amount.as_tuple().exponent
    if not isinstance(exponent, int):  # an infinity or a NaN is no amount
        return False
    decimals = max(0, -exponent)
    past = decimals - unit  # the written decimals past the unit: the last ones of the coefficient
    return decimals <= max(unit, 2) and (past <= 0 or not any(amount.as_tuple().digits[-past:]))
