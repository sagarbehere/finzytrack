"""The minor unit of each ISO 4217 currency: how many decimals its amounts are posted with (S0304 fix round 2; A-import
IR14 b; red team N1, N2).

A stated fact, transcribed by hand from ISO 4217 List One ("Current currency & funds code list", the column
"Minor unit"), as the maintenance agency (SIX Group) publishes it, with the amendments to 2025 (`XCG` added, `HRK`,
`SLL`, `ZWL` and `CUC` withdrawn). Codes without a minor unit in the list ("N.A.": precious metals, `XDR`, `XSU`,
`XUA`, test and no-currency codes) and codes not in it (a commodity of a ledger, a withdrawn currency) have none here:
`minor_unit` gives None, and nothing is checked against it.

The import reads an amount against its statement's currency: one written with more decimals than the currency posts
is not read (a thousands separator read as a decimal mark writes three, `1,500`).
"""

from __future__ import annotations

from typing import Final

__all__ = ["minor_unit"]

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
})
# fmt: on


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
