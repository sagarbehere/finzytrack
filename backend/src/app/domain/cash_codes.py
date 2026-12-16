"""The codes that count as money in the mirror's `commodities.is_currency` when no other rule decides: every ISO 4217
code that was ever a country's money, current or historic (ADR-0025; owner, 2026-10-29; BL-0120). Metals (`XAU`),
funds (`BOV`, `CLF`) and accounting units (`XDR`) are not money; withdrawn currencies (`BEF`, `DEM`) are.

The sidecar's twin of the engine's `ledger_engine.mirror.core.iso4217.CASH` (the sidecar never imports the engine,
ADR-0054), copied code for code; `tests/domain/test_securities.py::test_the_money_codes_are_the_mirrors` reads the
engine's list from its source and fails when the two differ, so an update of the engine's list (its generator,
`engine/scripts/gen_iso4217.py`) is copied here in the same change. The security predicate reads it for a code the
mirror has no row for yet (`app.domain.securities`; conventions §1; verifier V2, S2000 round 1), so a code counts the
same before and after its first posting. The amount parser's currency words are another list (`app.domain.minor_units`:
ISO 4217 List One, metals included, minor units).
"""

from __future__ import annotations

from typing import Final

__all__ = ["CASH"]

# 277 codes, as the engine's `_CASH_CODES` (a literal: module state the globals check reads as constant).
# fmt: off
CASH: Final = frozenset({
    "ADP", "AED", "AFA", "AFN", "ALK", "ALL", "AMD", "ANG", "AOA", "AOK", "AON", "AOR", "ARA", "ARP", "ARS", "ARY",
    "ATS", "AUD", "AWG", "AYM", "AZM", "AZN", "BAD", "BAM", "BBD", "BDT", "BEC", "BEF", "BEL", "BGJ", "BGK", "BGL",
    "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BOP", "BRB", "BRC", "BRE", "BRL", "BRN", "BRR", "BSD", "BTN", "BUK",
    "BWP", "BYB", "BYN", "BYR", "BZD", "CAD", "CDF", "CHF", "CLP", "CNY", "COP", "CRC", "CSD", "CSJ", "CSK", "CUC",
    "CUP", "CVE", "CYP", "CZK", "DDM", "DEM", "DJF", "DKK", "DOP", "DZD", "ECS", "EEK", "EGP", "ERN", "ESA", "ESB",
    "ESP", "ETB", "EUR", "FIM", "FJD", "FKP", "FRF", "GBP", "GEK", "GEL", "GHC", "GHP", "GHS", "GIP", "GMD", "GNE",
    "GNF", "GNS", "GQE", "GRD", "GTQ", "GWE", "GWP", "GYD", "HKD", "HNL", "HRD", "HRK", "HTG", "HUF", "IDR", "IEP",
    "ILP", "ILR", "ILS", "INR", "IQD", "IRR", "ISJ", "ISK", "ITL", "JMD", "JOD", "JPY", "KES", "KGS", "KHR", "KMF",
    "KPW", "KRW", "KWD", "KYD", "KZT", "LAJ", "LAK", "LBP", "LKR", "LRD", "LSL", "LSM", "LTL", "LTT", "LUC", "LUF",
    "LUL", "LVL", "LVR", "LYD", "MAD", "MDL", "MGA", "MGF", "MKD", "MLF", "MMK", "MNT", "MOP", "MRO", "MRU", "MTL",
    "MTP", "MUR", "MVQ", "MVR", "MWK", "MXN", "MXP", "MYR", "MZE", "MZM", "MZN", "NAD", "NGN", "NIC", "NIO", "NLG",
    "NOK", "NPR", "NZD", "OMR", "PAB", "PEH", "PEI", "PEN", "PES", "PGK", "PHP", "PKR", "PLN", "PLZ", "PTE", "PYG",
    "QAR", "RHD", "ROK", "ROL", "RON", "RSD", "RUB", "RUR", "RWF", "SAR", "SBD", "SCR", "SDD", "SDG", "SDP", "SEK",
    "SGD", "SHP", "SIT", "SKK", "SLE", "SLL", "SOS", "SRD", "SRG", "SSP", "STD", "STN", "SUR", "SVC", "SYP", "SZL",
    "THB", "TJR", "TJS", "TMM", "TMT", "TND", "TOP", "TPE", "TRL", "TRY", "TTD", "TWD", "TZS", "UAH", "UAK", "UGS",
    "UGW", "UGX", "USD", "UYN", "UYP", "UYU", "UZS", "VEB", "VED", "VEF", "VES", "VNC", "VND", "VUV", "WST", "XAF",
    "XCD", "XCG", "XOF", "XPF", "YDD", "YER", "YUD", "YUM", "YUN", "ZAL", "ZAR", "ZMK", "ZMW", "ZRN", "ZRZ", "ZWC",
    "ZWD", "ZWG", "ZWL", "ZWN", "ZWR",
})
# fmt: on
