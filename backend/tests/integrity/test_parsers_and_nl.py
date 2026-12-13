"""P1 integrity tests for the kernel parsers (L3-11) and NL transaction checks (L6-12), both due by M6.

review:27 §1(d), Appendix B (both in M6).

L3-11. Spec: review:L3 L3-11 (the legacy parsers turned "1,234.00 Dr" into +1234, a Unicode minus sign
(U+2212) before 45.00 into +45, "1.23E+05" into 1.2305, dropped "1.234,56-", and accepted 2026-02-31); its fix:
one `parse_amount` with explicit
negative styles (`dr_cr_suffix`, `trailing_minus`, `parentheses`) and strict calendar validation, the written scale
kept (INV-06); review:L4 §1.5 (a debit is money out: negative on the anchor; formats are explicit, never a candidate
list; an invalid date is a rejected row with its reason). Built by S0282 and ported by S0289: `app.domain.parse`'s
`parse_amount(text, decimal_mark)` and `parse_date(text, date_format(fmt))` return the value or an `Unreadable`; every
sign form is read without a rule key (A-import F6), so the planned style object and its declared negative styles are
gone, and `1.234,56-` under a `,` rule reads -1234.56 whether or not a trailing minus was declared (owner, 2026-12-11:
"Read it (Recommended)"; S0289 journal). The exponent case may parse exactly or be refused, but never mean 1.2305; the
build refuses it.

L6-12. Spec: review:L6 L6-12 (residuals summed across currencies: -100 USD / +100 EUR passed and +10 AAPL / -1500 USD
was reported unbalanced; the default currency was the alphabetically first commodity, e.g. AAPL), its fix: residuals
per currency with costs and prices from the kernel, the default currency from the Ledger Profile; ADR-0052 (the
operating currency is a fact in the ledger); ADR-0033 (AI ledger changes are previewed plans). Assumed, not decided:
`app.importing.core.nl.check(draft, profile) -> Check` with `.balanced` and `.residuals` (currency -> Decimal), and
`app.importing.core.nl.from_model(payload, profile)` turning the model's JSON into a Draft.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.domain.parse import (
    AMOUNT_SCIENTIFIC,
    AMOUNT_SEPARATORS,
    AMOUNT_TWO_SIGNS,
    DATE_NO_SUCH_DAY,
    DateFormat,
    DecimalMark,
    Unreadable,
    date_format,
    parse_amount,
    parse_date,
)
from tests.integrity.planned import planned


@pytest.mark.parametrize(
    ("text", "decimal_mark", "expected"),
    [
        ("1,234.00 Dr", ".", Decimal("-1234.00")),
        ("1,234.00 Cr", ".", Decimal("1234.00")),
        ("\N{MINUS SIGN}45.00", ".", Decimal("-45.00")),
        ("(45.00)", ".", Decimal("-45.00")),
        # S0289, the owner's call (2026-12-11, "Read it (Recommended)"): every sign form is read without a rule key,
        # so the planned case "trailing minus not declared: refused" reads -1234.56 like the declared one. Still never
        # positive or dropped.
        ("1.234,56-", ",", Decimal("-1234.56")),
        ("10.50", ".", Decimal("10.50")),
        ("12,50", ".", AMOUNT_SEPARATORS),  # under a '.' rule a ',' groups three digits: refused, never 1250
        ("-1,234.00 Dr", ".", AMOUNT_TWO_SIGNS),  # two signs: refused, never one picked
    ],
)
def test_amounts_keep_every_sign_form_and_their_written_scale(
    text: str, decimal_mark: DecimalMark, expected: Decimal | Unreadable
) -> None:
    """@regression-guard (S0289: the planned test ported to the API S0282 built; it passes on the base's product)."""
    got = parse_amount(text, decimal_mark)
    assert got == expected
    if isinstance(expected, Decimal):
        assert isinstance(got, Decimal)
        assert got.as_tuple().exponent == expected.as_tuple().exponent  # 10.50 stays 10.50 (INV-06)


def test_impossible_dates_are_refused_and_month_names_parse() -> None:
    """@regression-guard (S0289: the planned test ported to the API S0282 built; it passes on the base's product)."""

    def read(text: str, fmt: str) -> date | Unreadable:
        parsed = date_format(fmt)
        assert isinstance(parsed, DateFormat), parsed
        return parse_date(text, parsed)

    assert read("05-Oct-2026", "%d-%b-%Y") == date(2026, 10, 5)
    for text, fmt in (("2026-02-31", "%Y-%m-%d"), ("31/09/2026", "%d/%m/%Y")):
        assert read(text, fmt) == DATE_NO_SUCH_DAY
    exponent = parse_amount("1.23E+05", ".")
    assert exponent in (AMOUNT_SCIENTIFIC, Decimal("123000"))  # never 1.2305


def _nl_draft(from_model: Any, payload: dict[str, Any], profile: Any) -> Any:
    return from_model(payload, profile)


@pytest.mark.fixme(id="L6-12", due="L-A", reason="capability not built")
def test_nl_transaction_checks_are_per_currency_and_default_to_the_profile_currency() -> None:
    check = planned("app.importing.core.nl", "check")
    from_model = planned("app.importing.core.nl", "from_model")
    ledger_profile = planned("app.accounts.core", "LedgerProfile")
    profile = ledger_profile.for_test(operating_currencies=("INR",), commodities=("AAPL", "EUR", "INR", "USD"))
    fx = {
        "date": "2026-03-04",
        "postings": [
            {"account": "Assets:Usd", "amount": "-100", "currency": "USD"},
            {"account": "Assets:Eur", "amount": "100", "currency": "EUR"},
        ],
    }
    buy = {
        "date": "2026-03-04",
        "postings": [
            {
                "account": "Assets:Broker:AAPL",
                "amount": "10",
                "currency": "AAPL",
                "cost": {"number": "150", "currency": "USD"},
            },
            {"account": "Assets:Broker:Cash", "amount": "-1500", "currency": "USD"},
        ],
    }
    no_currency = {
        "date": "2026-03-04",
        "postings": [{"account": "Expenses:Food", "amount": "250"}, {"account": "Assets:Bank", "amount": "-250"}],
    }

    unbalanced = check(_nl_draft(from_model, fx, profile), profile)
    assert not unbalanced.balanced
    assert unbalanced.residuals == {"USD": Decimal("-100"), "EUR": Decimal("100")}
    assert check(_nl_draft(from_model, buy, profile), profile).balanced  # 10 AAPL at cost 150 USD = 1500 USD
    draft = _nl_draft(from_model, no_currency, profile)
    assert {p.units.currency for p in draft.postings} == {"INR"}  # the profile's, never the first commodity (AAPL)
